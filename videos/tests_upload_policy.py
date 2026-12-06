from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DataError
from django.test import TestCase
from django.urls import reverse

from .models import PostVideo, PostVideoImage
from .tests import make_user


class FeedUploadPolicyTests(TestCase):
    def setUp(self):
        self.user = make_user("media-policy")
        self.client.force_login(self.user)
        self.url = reverse("video_upload")

    def test_video_mode_and_video_disguised_as_image_never_reach_storage(self):
        for staging in (False, True):
            for kind in ("video", "image"):
                with self.subTest(staging=staging, kind=kind), self.settings(STAGING_FEED_MEDIA=staging):
                    media = SimpleUploadedFile("fake.png", b"video bytes", content_type="image/png")
                    with patch("videos.views.uploader.upload_resource") as cloud, patch(
                        "videos.staging_media.save_original"
                    ) as private:
                        response = self.client.post(self.url, {"media_type": kind, "media": media})
                    self.assertEqual(response.status_code, 400)
                    cloud.assert_not_called()
                    private.assert_not_called()
        self.assertFalse(PostVideo.objects.exists())

    def test_text_post_does_not_require_a_file(self):
        response = self.client.post(self.url, {"caption": "テキストだけの投稿"})
        self.assertEqual(response.status_code, 302)
        post = PostVideo.objects.get()
        self.assertContains(self.client.get(reverse("video_feed_user", args=[self.user.username])), post.caption)

    def test_multiple_images_and_failed_db_write(self):
        def images():
            buffer = BytesIO()
            Image.new("RGB", (3, 3)).save(buffer, format="PNG")
            return [SimpleUploadedFile(f"{i}.png", buffer.getvalue(), content_type="image/png") for i in range(2)]

        with TemporaryDirectory() as root, self.settings(
            STAGING_FEED_MEDIA=True,
            STAGING_LOCAL_MEDIA=True,
            STAGING_MEDIA_ROOT=root,
            STORAGES={**settings.STORAGES, "default": {"BACKEND": "myproject.staging_storage.StagingStorage"}},
        ):
            with patch("videos.views.PostVideoImage.objects.bulk_create", side_effect=DataError("test failure")):
                response = self.client.post(self.url, {"media": images()})
            self.assertEqual(response.status_code, 503)
            self.assertFalse(PostVideo.objects.exists())
            self.assertEqual(list(Path(root).rglob("*.png")), [])

            response = self.client.post(self.url, {"media": images()})
            self.assertEqual(response.status_code, 302)
            for image in PostVideoImage.objects.all():
                response = self.client.head(reverse("stage_feed_original", args=["image", image.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "image/png")
            self.assertEqual(PostVideoImage.objects.count(), 2)
