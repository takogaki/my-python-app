from io import BytesIO
from unittest.mock import patch

from PIL import Image

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DataError
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile

from .models import Comment, Post, PostImage


def png(name):
    data = BytesIO()
    Image.new("RGB", (3, 3)).save(data, format="PNG")
    return SimpleUploadedFile(name, data.getvalue(), content_type="image/png")


class ProductionIncidentRegressionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.url = reverse("blog:frontpage")
        self.data = {"title": "a" * 255, "body": "本文", "video_type": "normal"}

    def test_long_title_slug_and_display_name(self):
        user = get_user_model().objects.create_user(username="u" * 100, is_active=True, agreed_terms_at=timezone.now())
        Profile.objects.update_or_create(user=user, defaults={"profile_image": "profiles/person.jpg"})
        self.client.force_login(user)
        for body in ["最初の投稿", "別の投稿"]:
            response = self.client.post(self.url, {**self.data, "body": body})
            self.assertRedirects(response, self.url)
        first, second = Post.objects.order_by("pk")
        self.assertEqual(first.title, self.data["title"])
        self.assertEqual(first.name, user.username[:50])
        self.assertLessEqual(len(first.slug), 50)
        self.assertLessEqual(len(second.slug), 50)
        self.assertNotEqual(first.slug, second.slug)
        response = self.client.post(first.get_absolute_url(), {"body": "コメント", "video_type": "normal"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Comment.objects.get().name, user.username[:50])

    def test_title_validation_and_input_retention(self):
        response = self.client.post(self.url, {**self.data, "title": "長" * 256})
        self.assertContains(response, "タイトルは255文字以内", status_code=200)
        self.assertContains(response, "長" * 256, status_code=200)
        self.assertFalse(Post.objects.exists())

    @patch("blog.abuse.time")
    def test_anonymous_limits_hold_across_cookie_and_forwarded_header_changes(self, clock):
        clock.time.return_value = 120
        for number in range(5):
            response = self.client.post(
                self.url, {**self.data, "body": str(number)},
                HTTP_X_FORWARDED_FOR=f"198.51.100.{number}",
            )
            self.assertEqual(response.status_code, 302)
            self.client.cookies.clear()
        response = self.client.post(self.url, self.data, HTTP_X_FORWARDED_FOR="198.51.100.10")
        self.assertContains(response, "短時間に操作が集中", status_code=429)
        self.assertContains(response, self.data["title"], status_code=429)
        self.assertTrue(response["Retry-After"].isdigit())
        self.assertEqual(Post.objects.count(), 5)

    def test_normalized_duplicate_is_rejected(self):
        self.assertEqual(self.client.post(self.url, {**self.data, "body": "Ａ  B"}).status_code, 302)
        response = self.client.post(self.url, {**self.data, "body": "a b"})
        self.assertContains(response, "同じ内容", status_code=429)
        self.assertEqual(Post.objects.count(), 1)

    @override_settings(BLOG_TRUSTED_PROXY_NETWORKS=("192.0.2.0/24",))
    def test_trusted_proxy_uses_nearest_untrusted_hop(self):
        from django.test import RequestFactory

        from .abuse import _anonymous_address

        request = RequestFactory().get(
            "/", REMOTE_ADDR="192.0.2.10",
            HTTP_X_FORWARDED_FOR="198.51.100.55, 203.0.113.20, 192.0.2.11",
        )
        self.assertEqual(str(_anonymous_address(request)), "203.0.113.20")
        request.META["REMOTE_ADDR"] = "203.0.113.21"
        self.assertEqual(str(_anonymous_address(request)), "203.0.113.21")

    def test_anonymous_external_video_validation(self):
        invalid = (
            "https://youtube.com.example.org/",
            "https://name:password@youtube.com/",
            "https://www.youtube.com:99999/",
            "javascript:alert(1)",
        )
        for url in invalid:
            with self.subTest(url=url):
                response = self.client.post(self.url, {**self.data, "video_url": url})
                self.assertEqual(response.status_code, 200)
        response = self.client.post(self.url, {**self.data, "video_url": "https://www.youtube.com/watch?v=abc"})
        self.assertEqual(response.status_code, 302)

    def test_attachment_must_contain_a_real_image(self):
        fake = SimpleUploadedFile("fake.png", b"not an image", content_type="image/png")
        response = self.client.post(self.url, {**self.data, "images": [fake]})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Post.objects.exists())

    def test_second_image_storage_failure_rolls_back_and_removes_first_file(self):
        storage = PostImage._meta.get_field("image").storage
        original_save = storage.save

        def save_first_only(name, *args, **kwargs):
            if name.endswith("second.png"):
                raise OSError("storage unavailable")
            return original_save(name, *args, **kwargs)

        with patch.object(storage, "save", side_effect=save_first_only):
            response = self.client.post(self.url, {**self.data, "images": [png("first.png"), png("second.png")]})
        self.assertContains(response, "画像を保存できませんでした", status_code=200)
        self.assertFalse(Post.objects.exists())
        self.assertFalse(PostImage.objects.exists())
        self.assertFalse(storage.exists("post_images/first.png"))

    def test_attachment_database_failure_removes_stored_file(self):
        storage = PostImage._meta.get_field("image").storage
        with patch.object(PostImage, "save", side_effect=DataError("database write failed")):
            response = self.client.post(self.url, {**self.data, "images": [png("database.png")]})
        self.assertContains(response, self.data["title"], status_code=503)
        self.assertFalse(Post.objects.exists())
        self.assertFalse(storage.exists("post_images/database.png"))

    def test_reply_rejects_malformed_missing_and_foreign_parent(self):
        post = Post.objects.create(title="Post", body="本文")
        other = Post.objects.create(title="Other", body="本文")
        comment = Comment.objects.create(post=other, body="別投稿")
        for parent in ["invalid", "9" * 100, str(comment.pk), str(comment.pk + 1)]:
            response = self.client.post(post.get_absolute_url(), {
                "body": "保持する入力", "video_type": "normal", "parent_id": parent,
            })
            self.assertContains(response, "返信先のコメントを表示できません", status_code=200)
            self.assertContains(response, "保持する入力", status_code=200)
        self.assertEqual(Comment.objects.count(), 1)


class SlugConcurrencyTests(TransactionTestCase):
    def test_same_title_can_be_saved_concurrently_and_existing_slug_survives(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        from django.db import close_old_connections, connection

        if connection.vendor != "postgresql":
            self.skipTest("Requires PostgreSQL concurrent transactions.")
        existing = Post.objects.create(title="前の投稿", slug="existing-post", body="テスト")
        barrier = Barrier(2)
        title = "同名🙂 " + "a" * 200

        def create():
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return Post.objects.create(title=title, body="合成データ").slug
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as workers:
            attempts = [workers.submit(create) for _ in range(2)]
            slugs = [attempt.result(timeout=10) for attempt in attempts]
        self.assertEqual(len(set(slugs)), 2)
        self.assertTrue(all(len(slug) <= 50 for slug in slugs))
        existing.refresh_from_db()
        self.assertEqual(existing.slug, "existing-post")


class BlogMediaPolicyTests(TestCase):
    def test_video_files_and_unsupported_urls_are_rejected_for_signed_in_users(self):
        cache.clear()
        user = get_user_model().objects.create_user(
            username="blog-media-policy", is_active=True, agreed_terms_at=timezone.now(),
        )
        Profile.objects.update_or_create(user=user, defaults={"profile_image": "profiles/person.jpg"})
        self.client.force_login(user)
        url = reverse("blog:frontpage")
        data = {"title": "動画URL検証", "body": "合成データ"}
        for request_data in (
            {**data, "video_file": SimpleUploadedFile("clip.mp4", b"fixture")},
            {**data, "video_url": "https://example.org/synthetic.mp4"},
        ):
            response = self.client.post(url, request_data)
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(Post.objects.exists())
        response = self.client.post(url, {**data, "video_url": "https://www.youtube.com/watch?v=synthetic"})
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get(Post.objects.get().get_absolute_url()), "youtube.com")
