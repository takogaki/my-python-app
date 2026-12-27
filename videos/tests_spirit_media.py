import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import Mock, patch

import cloudinary
from django.db import DatabaseError, close_old_connections, connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from accounts.spirit import received_spirit
from blog.models import Post, PostLike
from diary.models import LikeRecord, Page

from .models import PostVideo, PostVideoImage, PostVideoLike
from .tests import make_user


class SpiritTests(TestCase):
    def test_three_accounts_and_independent_blog_diary_totals(self):
        author, reader, third = (make_user(name) for name in ("spirit_a", "spirit_b", "spirit_c"))
        post = PostVideo.objects.create(user=author, media_type="image")
        url = reverse("toggle_like", args=[post.pk])
        self.assertEqual(self.client.post(url).status_code, 401)
        PostVideoLike.objects.create(post=post, user=author)
        PostVideoLike.objects.create(post=post, guest_id="local-fixture")
        self.assertEqual(received_spirit(author), (0, 0, 0))

        for actor, desired, expected in (
            (reader, "1", 1), (third, "1", 2), (reader, "0", 1),
            (reader, "0", 1), (reader, "1", 2), (reader, "1", 2),
        ):
            self.client.force_login(actor)
            self.assertEqual(self.client.post(url, {"liked": desired}).json()["liked"], desired == "1")
            self.assertEqual(received_spirit(author), (expected, 0, 0))
            self.assertEqual(received_spirit(actor), (0, 0, 0))

        self.assertEqual(self.client.post(url, {"liked": "invalid"}).status_code, 400)
        self.client.force_login(author)
        self.assertEqual(self.client.get(reverse("accounts:mypage")).context["total_spirit"], 3)
        post.delete()
        self.assertEqual(received_spirit(author), (0, 0, 0))
        blog = Post.objects.create(author=author, title="fixture blog", body="fixture")
        diary = Page.objects.create(author=author, title="fixture diary")
        PostLike.objects.create(post=blog, user=reader)
        LikeRecord._base_manager.bulk_create([LikeRecord(legacy_units=None, page=diary, user=reader, like_count=3)])
        self.assertEqual(received_spirit(author), (0, 1, 3))

    def test_write_rolls_back_if_count_fails(self):
        author, reader = (make_user(name) for name in ("rollback_a", "rollback_b"))
        post = PostVideo.objects.create(user=author, media_type="image")
        self.client.force_login(reader)
        with patch("django.db.models.query.QuerySet.count", side_effect=DatabaseError):
            self.assertEqual(self.client.post(reverse("toggle_like", args=[post.pk])).status_code, 503)
        self.assertFalse(PostVideoLike.objects.filter(post=post).exists())


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row locks required")
class SpiritConcurrencyTests(TransactionTestCase):
    def test_concurrent_same_intent_leaves_one_row(self):
        author, reader = (make_user(name) for name in ("parallel_a", "parallel_b"))
        post = PostVideo.objects.create(user=author, media_type="image")
        url = reverse("toggle_like", args=[post.pk])
        clients = [Client(), Client()]
        for client in clients:
            client.force_login(reader)
        ready = Barrier(2)

        def like(client):
            close_old_connections()
            try:
                ready.wait(timeout=5)
                return client.post(url, {"liked": "1"}).json()["count"]
            finally:
                close_old_connections()

        with ThreadPoolExecutor(2) as executor:
            self.assertEqual(list(executor.map(like, clients)), [1, 1])
        self.assertEqual(received_spirit(author), (1, 0, 0))


@override_settings(STAGING_FEED_MEDIA=True)
class ProtectedFeedMediaTests(TestCase):
    def test_legacy_image_is_rejected_and_protected_image_is_streamed(self):
        author = make_user("media_author")
        post = PostVideo.objects.create(user=author, media_type="image")
        asset = PostVideoImage.objects.create(post=post, image="image/authenticated/spirytus-stage-feed/fixture.jpg")
        url = reverse("stage_feed_original", args=["image", asset.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(author)
        upstream = Mock(status_code=200, headers={"Content-Length": "3"})
        upstream.iter_content.return_value = iter([b"abc"])
        with patch("videos.staging_media.cloud_original", return_value=upstream):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response["Cache-Control"])
            async def read():
                return b"".join([item async for item in response.streaming_content])
            self.assertEqual(asyncio.run(read()), b"abc")
        asset.image = cloudinary.CloudinaryResource("legacy", format="jpg", resource_type="image")
        asset.save()
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_video_range_is_forwarded_without_redirect(self):
        author = make_user("video_author")
        post = PostVideo.objects.create(user=author, media_type="video", video="spirytus-stage-feed/fixture.mp4")
        self.client.force_login(author)
        url = reverse("stage_feed_original", args=["video", post.pk])
        upstream = Mock(status_code=206, headers={"Content-Length": "2", "Content-Range": "bytes 0-1/8"})
        with patch("videos.staging_media.cloud_original", return_value=upstream) as backend:
            response = self.client.get(url, HTTP_RANGE="bytes=0-1")
            self.assertEqual(response.status_code, 206)
            self.assertEqual(response["Content-Range"], "bytes 0-1/8")
            backend.assert_called_once_with("spirytus-stage-feed/fixture.mp4", "video", "bytes=0-1", False)
        self.assertEqual(self.client.get(url, HTTP_RANGE="bytes=0-1,4-5").status_code, 416)
