from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

from PIL import Image
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DataError
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Recruit
from .tests import make_user


class RecruitCreationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("create_owner")
        self.client.force_login(self.owner)
        self.url = reverse("recruit_create")
        self.payload = {"title": "カフェ仲間募集", "category": "cafe", "creation_token": str(uuid4())}

    def test_minimal_creation_and_retry(self):
        first = self.client.post(self.url, self.payload)
        recruit = Recruit.objects.get(user=self.owner)
        self.assertRedirects(first, reverse("recruit_detail", args=[recruit.pk]))
        self.assertEqual(recruit.max_people, 2)
        self.assertIsNone(recruit.start_time)
        self.assertEqual(recruit.prefecture, "")
        self.assertEqual(self.client.post(self.url, self.payload).url, first.url)
        self.assertEqual(Recruit.objects.filter(user=self.owner).count(), 1)

    def test_validation_retains_entered_values_and_does_not_save(self):
        for fields in (
            {"max_people": "101"}, {"start_time": "invalid"}, {"latitude": "NaN", "longitude": "35"},
            {"latitude": "91", "longitude": "35"}, {"latitude": "35"},
            {"required_tags": ["999999999"]}, {"category": "invalid"},
        ):
            with self.subTest(fields=fields):
                response = self.client.post(self.url, self.payload | fields)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.context["draft_fields"]["title"], [self.payload["title"]])
                self.assertFalse(Recruit.objects.filter(user=self.owner).exists())

    def test_db_failure_rolls_back_conditions_and_token_can_be_retried(self):
        with patch("videos.views.save_recruit_conditions", side_effect=DataError):
            self.assertContains(self.client.post(self.url, self.payload), "もう一度", status_code=503)
        self.assertFalse(Recruit.objects.filter(user=self.owner).exists())
        self.assertEqual(self.client.post(self.url, self.payload).status_code, 302)

    @override_settings(RECRUIT_PHOTO_UPLOAD_ENABLED=True)
    def test_storage_failure_rolls_back_recruit(self):
        sample = BytesIO()
        Image.new("RGB", (16, 16)).save(sample, "PNG")
        payload = self.payload | {"image": SimpleUploadedFile("sample.png", sample.getvalue(), "image/png")}
        storage = Recruit._meta.get_field("image").storage
        with patch.object(storage, "save", side_effect=OSError):
            self.assertContains(self.client.post(self.url, payload), "写真はもう一度選択", status_code=503)
        self.assertFalse(Recruit.objects.filter(user=self.owner).exists())

    def test_pending_creator_and_applicant(self):
        self.owner.verification_status = "pending"
        self.owner.save(update_fields=["verification_status"])
        self.assertEqual(self.client.post(self.url, self.payload).status_code, 302)
        recruit = Recruit.objects.get(user=self.owner)
        applicant = make_user("pending_applicant")
        applicant.verification_status = "pending"
        applicant.save(update_fields=["verification_status"])
        self.client.force_login(applicant)
        self.client.post(reverse("apply_recruit", args=[recruit.pk]))
        self.assertTrue(recruit.participants.filter(user=applicant, status="pending").exists())

    def test_required_audience_is_hidden_from_guest_and_nonmatching_viewer(self):
        self.assertEqual(self.client.post(self.url, self.payload | {
            "audience_mode": "required", "target_gender": "female",
        }).status_code, 302)
        recruit = Recruit.objects.get(user=self.owner)
        detail = reverse("recruit_detail", args=[recruit.pk])
        feed = reverse("feed")
        self.assertContains(self.client.get(feed, {"mode": "recruits"}), recruit.title)
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.client.logout()
        self.assertNotContains(self.client.get(feed, {"mode": "recruits"}), recruit.title)
        viewer = make_user("nonmatching_viewer")
        viewer.gender = "M"
        viewer.save(update_fields=["gender"])
        self.client.force_login(viewer)
        self.assertNotContains(self.client.get(feed, {"mode": "recruits"}), recruit.title)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.post(reverse("apply_recruit", args=[recruit.pk])).status_code, 404)
        self.assertFalse(recruit.participants.exists())
