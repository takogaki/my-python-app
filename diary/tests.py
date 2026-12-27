import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from unittest.mock import patch

from cloudinary import CloudinaryImage
from cloudinary.exceptions import Error
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections, connection
from django.test import override_settings, Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from accounts.models import ProfileCompletionGrant, SpiritTitle
from accounts.spirit import spirit_breakdown
from accounts.tests_profile import member, avatar
from blog.models import Post, PostLike
from random_call.models import CallSession, CallSpiritGrant
from videos.models import PostVideo, PostVideoLike
from .models import Page, LikeRecord


@override_settings(SPIRIT_REPEAT_SECONDS=0)
class DiaryTests(TestCase):
    def setUp(self):
        self.owner = member("writer")
        self.reader = member("reader")
        self.client.force_login(self.owner)
        self.create = reverse("diary:page_create")
        self.public = reverse("diary:public_diary_list")
        self.mine = reverse("diary:page_list")
        self.data = dict(title="朝", body="非公開確認用の日の出-42", page_date="2026-01-01",
                         submission=self.client.get(self.create).context["form"]["submission"].value())

    def test_spirit_threshold_and_other_sources(self):
        author, reader = self.owner, self.reader
        page = Page.objects.create(author=author, is_public=True)
        old = Page.objects.create(author=author)
        LikeRecord._base_manager.bulk_create([LikeRecord(user=reader, page=old, like_count=7, legacy_units=None)])
        PostLike.objects.create(user=reader, post=Post.objects.create(author=author, title="test"))
        PostVideoLike.objects.create(user=reader, post=PostVideo.objects.create(user=author, media_type="image"))
        call = CallSession.objects.create(id=uuid.uuid4(), caller=author, callee=reader)
        CallSpiritGrant.objects.create(session=call, user=author, day=date.today(), amount=10)
        ProfileCompletionGrant.objects.create(user=author, amount=477)
        before = spirit_breakdown(author)
        self.assertEqual(before, dict(feed_spirit=2, blog_spirit=2, diary_spirit=8,
                                      call_spirit=10, profile_spirit=477))
        mypage = reverse("accounts:mypage")
        title = reverse("accounts:spirit_title_edit")
        self.assertFalse(self.client.get(mypage).context["can_edit_spirit_title"])
        self.assertRedirects(self.client.get(title), mypage, fetch_redirect_response=False)
        peer = Client()
        peer.force_login(reader)
        url = reverse("diary:like_diary", args=[page.pk])
        for repeat in (False, True):
            result = peer.post(url, {"like_count": 999}).json()
            self.assertEqual(result, dict(likes=1, unique_users=1, user_like_count=1, already_liked=repeat, limit_reached=False, at_limit=False, remaining=9))
        self.assertEqual(spirit_breakdown(author), dict(before, diary_spirit=9))
        context = self.client.get(mypage).context
        self.assertEqual((context["diary_spirit"], context["total_spirit"]), (9, 500))
        self.assertTrue(context["can_edit_spirit_title"])
        self.assertEqual(self.client.get(title).status_code, 200)
        self.assertEqual(old.like_records.get().like_count, 7)

    def test_ten_per_person_and_page(self):
        page = Page.objects.create(author=self.owner, is_public=True)
        url = reverse("diary:like_diary", args=[page.pk])
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(url, {"expected_count": "-1"}).status_code, 400)
        self.assertTrue(self.client.post(url, {"expected_count": 9}).json()["already_liked"])
        for n in range(10):
            for replay in (False, True):
                data = self.client.post(url, {"expected_count": n}).json()
                self.assertEqual((data["already_liked"], data["user_like_count"],
                                  data["unique_users"], data["limit_reached"]), (replay, n+1, 1, n == 9))
                self.assertEqual(spirit_breakdown(self.owner)["diary_spirit"], n+2)
        self.assertTrue(self.client.post(url, {"expected_count": 10}).json()["already_liked"])
        detail = self.client.get(reverse("diary:page_detail", args=[page.pk]))
        self.assertContains(detail, "上限に達しました")
        self.assertEqual(detail.context["my_likes"], 10)
        other = Page.objects.create(author=self.owner, is_public=True)
        self.client.post(reverse("diary:like_diary", args=[other.pk]))
        self.client.force_login(member("second"))
        self.assertEqual(self.client.post(url).json()["unique_users"], 2)
        self.assertEqual(spirit_breakdown(self.owner)["diary_spirit"], 14)

    def test_preserve_legacy_counts(self):
        self.client.force_login(self.reader)
        for n in (0, 7, 10):
            page = Page.objects.create(author=self.owner, is_public=True)
            LikeRecord.objects.create(user=self.reader, page=page, like_count=n)
            response = self.client.post(reverse("diary:like_diary", args=[page.pk]), {"expected_count": n})
            self.assertEqual(response.json()["user_like_count"], n + (n < 10))
        self.assertEqual(spirit_breakdown(self.owner)["diary_spirit"], 22)

    def test_access(self):
        page = Page.objects.create(author=self.owner, is_public=True)
        url = reverse("diary:like_diary", args=[page.pk])
        guest = Client()
        self.assertEqual(guest.post(url).status_code, 401)
        self.assertIn("next=", guest.get(self.create+"?from=public").url)
        self.assertEqual(self.client.post(url).status_code, 403)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.reader)
        self.assertEqual(csrf.post(url).status_code, 403)
        page.is_public = False
        page.save()
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(url).status_code, 404)
        for name in ("page_detail", "page_update", "page_delete"):
            self.assertEqual(self.client.get(reverse("diary:"+name, args=[page.pk])).status_code, 404)
        self.assertFalse(LikeRecord.objects.exists())
        self.assertEqual(spirit_breakdown(self.owner)["diary_spirit"], 1)

    def test_public_retry_and_edit_delete(self):
        for _ in range(2):
            response = self.client.post(self.create+"?from=public", dict(self.data, is_public="1"))
            self.assertRedirects(response, self.public)
        page = Page.objects.get()
        self.assertContains(self.client.get(self.public), page.title)
        update = reverse("diary:page_update", args=[page.pk])
        self.assertEqual(self.client.post(update, dict(self.data, title="夜")).status_code, 302)
        page.refresh_from_db()
        self.assertEqual(page.title, "夜")
        self.assertFalse(page.is_public)
        self.assertRedirects(self.client.post(reverse("diary:page_delete", args=[page.pk])), self.mine)
        self.assertFalse(Page.objects.exists())

    def test_private_default_and_safe_redirect(self):
        self.assertRedirects(self.client.post(self.create+"?from=public", self.data), self.mine)
        self.assertFalse(Page.objects.get().is_public)
        self.assertNotContains(self.client.get(self.public), "非公開確認用の日の出-42")
        self.set_token()
        self.assertRedirects(self.client.post(self.create+"?from=https://example.invalid",
                                              dict(self.data, is_public="1")), self.mine)

    def set_token(self):
        self.data["submission"] = self.client.get(self.create).context["form"]["submission"].value()

    def test_errors(self):
        for field, value in [("title", ""), ("body", ""), ("title", "a"*101), ("body", "b"*2001),
                             ("page_date", ""), ("picture", SimpleUploadedFile("bad.png", b"bad"))]:
            response = self.client.post(self.create, dict(self.data, **{field: value}))
            self.assertIn(field, response.context["form"].errors)
        self.client.post(self.create, dict(self.data, submission="bad"))
        self.assertFalse(Page.objects.exists())

    @patch("cloudinary.uploader.upload_resource")
    def test_photo_retry(self, upload):
        upload.side_effect = [Error("test"), CloudinaryImage("demo")]
        response = self.client.post(self.create, dict(self.data, picture=avatar()))
        self.assertContains(response, "保存できません")
        self.assertContains(response, "非公開確認用の日の出-42")
        self.assertFalse(Page.objects.exists())
        self.assertEqual(self.client.post(self.create, dict(self.data, picture=avatar())).status_code, 302)
        self.assertEqual(Page.objects.get().picture.public_id, "demo")

    @patch("cloudinary.utils.cloudinary_url", return_value=("https://example.invalid/demo.png", {}))
    def test_thumbnail_visibility(self, cloud_url):
        page = Page.objects.create(author=self.owner, picture="demo.png")
        self.assertNotContains(Client().get(self.public), "demo.png")
        self.assertEqual(Client().get(reverse("diary:page_detail", args=[page.pk])).status_code, 404)
        page.is_public = True
        page.save()
        self.assertContains(Client().get(self.public), "demo.png")
        self.assertEqual(cloud_url.call_args.kwargs["width"], 1280)

    def test_listing(self):
        SpiritTitle.objects.create(user=self.reader, slot1="旅行者")
        page = Page.objects.create(author=self.reader, title="旅", is_public=True, likes=3)
        page.liked_users.add(self.owner)
        with CaptureQueriesContext(connection) as small:
            response = self.client.get(self.public)
        for value in ("旅行者", reverse("accounts:user_detail", args=[self.reader.username]), "3回・1人"):
            self.assertContains(response, value)
        Page.objects.bulk_create([Page(author=self.reader, is_public=True, title="次") for _ in range(20)])
        with CaptureQueriesContext(connection) as large:
            response = self.client.get(self.public)
        self.assertLessEqual(len(large), len(small)+1)
        self.assertContains(response, "?page=2")
        self.assertEqual(len(response.context["page_list"]), 20)
        self.assertContains(self.client.get(self.public+"?page=2"), "旅")


class ConcurrentDiaryTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_parallel_likes(self):
        author, reader = member("author"), member("reader")
        page = Page.objects.create(author=author, is_public=True)
        url = reverse("diary:like_diary", args=[page.pk])
        barrier = Barrier(2)

        def submit(_):
            try:
                client = Client()
                client.force_login(reader)
                barrier.wait(timeout=10)
                return client.post(url, {"expected_count": expected}).json()["already_liked"]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            for expected in range(10):
                self.assertEqual(sorted(pool.map(submit, range(2))), [False, True])
        page.refresh_from_db()
        self.assertEqual((page.likes, page.liked_users.count(), page.like_records.count()), (10, 1, 1))
        self.assertEqual(spirit_breakdown(author)["diary_spirit"], 11)
