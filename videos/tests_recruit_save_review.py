from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from io import BytesIO, StringIO
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from PIL import Image
from django.core import mail
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, OperationalError, close_old_connections, connection
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse

from redis.exceptions import ConnectionError as RedisConnectionError

from accounts.models import Tag, TagCategory

from .models import Recruit
from .tests import make_recruit, make_user
from .views import save_recruit_conditions


@override_settings(RECRUIT_PHOTO_UPLOAD_ENABLED=True)
class RecruitEditFailureTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("review_owner")
        self.recruit = make_recruit(self.owner, title="編集前")
        self.recruit.image.save("prior.jpg", ContentFile(b"old photo"))
        self.old_name = self.recruit.image.name
        self.storage = self.recruit.image.storage
        self.category = TagCategory.objects.create(name="検証条件")
        self.old_tag = Tag.objects.create(category=self.category, name="編集前タグ")
        self.new_tag = Tag.objects.create(category=self.category, name="編集後タグ")
        self.recruit.required_tags.add(self.old_tag)
        self.url = reverse("recruit_edit", args=[self.recruit.pk])
        self.client.force_login(self.owner)
        self.payload = {"title": "編集中", "category": "cafe", "required_tags": [self.new_tag.pk]}

    def photo(self):
        sample = BytesIO()
        Image.new("RGB", (16, 16)).save(sample, "PNG")
        return SimpleUploadedFile("replacement.png", sample.getvalue(), "image/png")

    def assert_preserved(self, response):
        self.assertContains(response, "募集の変更を保存できませんでした", status_code=503)
        self.assertEqual(response.context["draft_fields"]["title"], ["編集中"])
        self.assertEqual(response.context["draft_fields"]["required_tags"], [str(self.new_tag.pk)])
        self.recruit.refresh_from_db()
        self.assertEqual(self.recruit.title, "編集前")
        self.assertEqual(list(self.recruit.required_tags.all()), [self.old_tag])
        self.assertEqual(self.recruit.image.name, self.old_name)
        with self.storage.open(self.old_name) as prior:
            self.assertEqual(prior.read(), b"old photo")

    def test_first_db_write_failure_keeps_existing_photo_and_conditions(self):
        with patch.object(Recruit, "save", side_effect=DatabaseError("private-write-value")), patch.object(
            self.storage, "save", wraps=self.storage.save,
        ) as upload:
            self.assert_preserved(self.client.post(self.url, self.payload | {"image": self.photo()}))
        upload.assert_not_called()

    def test_condition_error_rolls_back_partial_changes_and_allows_retry(self):
        def save_then_fail(*args):
            save_recruit_conditions(*args)
            raise DatabaseError("private-condition-value")

        with patch("videos.views.save_recruit_conditions", side_effect=save_then_fail):
            self.assert_preserved(self.client.post(self.url, self.payload))
        self.assertEqual(self.client.post(self.url, self.payload).status_code, 302)
        self.recruit.refresh_from_db()
        self.assertEqual(self.recruit.title, "編集中")

    def test_image_storage_failure_reverts_fields_and_relations(self):
        with patch.object(self.storage, "save", side_effect=OSError("private-storage-value")):
            response = self.client.post(self.url, self.payload | {"image": self.photo()})
        self.assert_preserved(response)
        self.assertContains(response, "もう一度選択", status_code=503)

    def test_reference_write_failure_deletes_only_new_image(self):
        save = Recruit.save

        def fail_image_reference(instance, *args, **kwargs):
            if kwargs.get("update_fields") == ["image"]:
                raise DatabaseError("private-reference-value")
            return save(instance, *args, **kwargs)

        with patch.object(Recruit, "save", fail_image_reference), patch.object(
            self.storage, "delete", wraps=self.storage.delete,
        ) as delete:
            response = self.client.post(self.url, self.payload | {"image": self.photo()})
        self.assert_preserved(response)
        delete.assert_called_once()
        new_name = delete.call_args.args[0]
        self.assertNotEqual(new_name, self.old_name)
        self.assertFalse(self.storage.exists(new_name))

    def test_database_unavailable_during_error_render_uses_static_503(self):
        with patch("videos.views.save_recruit_conditions", side_effect=OperationalError), patch(
            "videos.views.recruit_form_context", side_effect=OperationalError,
        ):
            response = self.client.post(self.url, self.payload)
        self.assertContains(response, "現在、募集フォームを表示できません", status_code=503)
        self.assertNotContains(response, "編集中", status_code=503)
        self.recruit.refresh_from_db()
        self.assertEqual(self.recruit.title, "編集前")

    def test_response_lost_after_storage_save_preserves_old_image_and_reports_uncertainty(self):
        save = self.storage.save

        def save_without_response(*args, **kwargs):
            save(*args, **kwargs)
            raise OSError("simulated lost storage response")

        with patch.object(self.storage, "save", side_effect=save_without_response), patch.object(
            self.storage, "delete", wraps=self.storage.delete,
        ) as delete:
            response = self.client.post(self.url, self.payload | {"image": self.photo()})
        self.assert_preserved(response)
        delete.assert_not_called()
        self.assertEqual(response.wsgi_request._recruit_save_failure, ("edit", "save_image", True))

    def test_failed_image_cleanup_reports_uncertainty_without_deleting_prior_image(self):
        save = Recruit.save

        def fail_reference(instance, *args, **kwargs):
            if kwargs.get("update_fields") == ["image"]:
                raise DatabaseError
            return save(instance, *args, **kwargs)

        with patch.object(Recruit, "save", fail_reference), patch.object(
            self.storage, "delete", side_effect=OSError,
        ) as delete:
            response = self.client.post(self.url, self.payload | {"image": self.photo()})
        self.assert_preserved(response)
        delete.assert_called_once()
        self.assertNotEqual(delete.call_args.args[0], self.old_name)
        self.assertEqual(response.wsgi_request._recruit_save_failure, ("edit", "save_image_reference", True))

    def test_redis_disconnect_refuses_edit_without_writing(self):
        with patch("videos.recruit_safety.cache.add", side_effect=RedisConnectionError):
            self.assertEqual(self.client.post(self.url, self.payload).status_code, 429)
        self.recruit.refresh_from_db()
        self.assertEqual(self.recruit.title, "編集前")

    @override_settings(DEBUG=False, ADMINS=[("SPIRYTUS", "ops@example.test")])
    def test_handled_503_sends_one_correlated_sanitized_notification_per_operation(self):
        for operation, url in (("create", reverse("recruit_create")), ("edit", self.url)):
            with self.subTest(operation=operation):
                mail.outbox.clear()
                output = StringIO()
                request_id = str(uuid4())
                with patch.dict("os.environ", {"RENDER": "true", "RENDER_GIT_COMMIT": "a" * 40}), patch(
                    "videos.views.save_recruit_conditions", side_effect=DatabaseError("secret-storage-message"),
                ), redirect_stderr(output):
                    response = self.client.post(url, self.payload, HTTP_RNDR_ID=request_id)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(len(mail.outbox), 1)
                for text in (mail.outbox[0].body, output.getvalue()):
                    for value in (
                        "HTTP status: 503", "Request ID: " + request_id, "Commit: " + "a" * 40,
                        "Recruitment operation: " + operation, "Save stage: save_conditions",
                        "Exception: DatabaseError",
                    ):
                        self.assertIn(value, text)
                    self.assertNotIn("secret-storage-message", text)
                    self.assertNotIn("編集中", text)


class RecruitCreationReplayTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    @override_settings(RECRUIT_PHOTO_UPLOAD_ENABLED=True)
    def test_lost_database_commit_ack_preserves_image_and_reuses_token(self):
        cache.clear()
        owner = make_user("commit_ack_owner")
        self.client.force_login(owner)
        url = reverse("recruit_create")
        payload = {"title": "コミット照合", "category": "cafe", "creation_token": str(uuid4())}
        sample = BytesIO()
        Image.new("RGB", (16, 16)).save(sample, "PNG")
        commit = connection.commit

        def commit_then_disconnect():
            commit()
            raise OperationalError("simulated lost commit response")

        with patch.object(connection, "commit", side_effect=commit_then_disconnect):
            response = self.client.post(url, payload | {
                "image": SimpleUploadedFile("fixture.png", sample.getvalue(), "image/png"),
            })
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.wsgi_request._recruit_save_failure, ("create", "commit", False))
        recruit = Recruit.objects.get(user=owner)
        self.assertTrue(recruit.image.storage.exists(recruit.image.name))
        self.assertEqual(self.client.post(url, payload).url, reverse("recruit_detail", args=[recruit.pk]))
        self.assertEqual(Recruit.objects.filter(user=owner).count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_parallel_submission_and_retry_after_lost_response_keep_one_recruit(self):
        cache.clear()
        owner = make_user("review_parallel")
        url = reverse("recruit_create")
        payload = {"title": "重複しない募集", "category": "cafe", "creation_token": str(uuid4())}
        barrier = Barrier(2)

        def submit():
            close_old_connections()
            try:
                client = Client()
                client.force_login(owner)
                barrier.wait(timeout=10)
                response = client.post(url, payload)
                return response.status_code, response.url
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: submit(), range(2)))
        self.assertEqual(responses[0], responses[1])
        self.assertEqual(responses[0][0], 302)
        self.client.force_login(owner)
        self.assertEqual(self.client.post(url, payload).url, responses[0][1])
        self.assertEqual(Recruit.objects.filter(user=owner).count(), 1)
