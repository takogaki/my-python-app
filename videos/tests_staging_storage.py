import asyncio
import tempfile

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import TestCase
from django.urls import reverse

from .models import PostVideo, RecruitBlock
from .tests import make_recruit, make_user


class StagingStorageTests(TestCase):
    def test_private_recruit_image_and_feed_video(self):
        with tempfile.TemporaryDirectory() as root, self.settings(
            STAGING_LOCAL_MEDIA=True, STAGING_FEED_MEDIA=True, STAGING_MEDIA_ROOT=root,
            RECRUIT_PHOTO_UPLOAD_ENABLED=True,
            STORAGES={**settings.STORAGES, "default": {"BACKEND": "myproject.staging_storage.StagingStorage"}},
        ):
            owner, viewer = make_user("storage_owner"), make_user("storage_viewer")
            name = "recruits/" + "a" * 32 + ".jpg"
            default_storage.save(name, ContentFile(b"fixture"))
            make_recruit(owner, image=name)
            url = reverse("stage_local_media", kwargs={"name": name})
            self.assertEqual(self.client.get(url).status_code, 302)
            self.client.force_login(viewer)
            response = self.client.get(url, HTTP_RANGE="bytes=1-3")
            self.assertEqual(response.status_code, 206)
            self.assertIn("no-store", response["Cache-Control"])
            async def read():
                return b"".join([chunk async for chunk in response.streaming_content])
            self.assertEqual(asyncio.run(read()), b"ixt")
            recruit = owner.recruits.get()
            recruit.is_active = False
            recruit.status = "closed"
            recruit.save(update_fields=["is_active", "status"])
            self.assertEqual(self.client.get(url).status_code, 404)
            self.client.force_login(owner)
            self.assertEqual(self.client.head(url).status_code, 200)
            recruit.is_active = True
            recruit.status = "open"
            recruit.save(update_fields=["is_active", "status"])
            self.client.force_login(viewer)
            RecruitBlock.objects.create(blocker=owner, blocked=viewer)
            self.assertEqual(self.client.get(url).status_code, 404)
            self.client.force_login(owner)
            video = "videos/" + "b" * 32 + ".mp4"
            default_storage.save(video, ContentFile(b"video"))
            post = PostVideo.objects.create(user=owner, media_type="video", video=video)
            self.assertEqual(self.client.head(reverse("stage_feed_original", args=["video", post.pk])).status_code, 200)
            self.assertEqual(self.client.get(default_storage.url(video)).status_code, 404)

    def test_recruit_image_checks_same_required_audience_as_detail(self):
        with tempfile.TemporaryDirectory() as root, self.settings(
            RECRUIT_PHOTO_UPLOAD_ENABLED=True,
            STAGING_LOCAL_MEDIA=True, STAGING_MEDIA_ROOT=root,
            STORAGES={**settings.STORAGES, "default": {"BACKEND": "myproject.staging_storage.StagingStorage"}},
        ):
            owner, viewer = make_user("audience_owner"), make_user("audience_viewer")
            viewer.gender = "M"
            viewer.save(update_fields=["gender"])
            name = "recruits/" + "c" * 32 + ".jpg"
            default_storage.save(name, ContentFile(b"fixture"))
            make_recruit(owner, image=name, audience_mode="required", target_gender="female")
            url = reverse("stage_local_media", kwargs={"name": name})
            self.client.force_login(viewer)
            self.assertEqual(self.client.head(url).status_code, 404)
            self.client.force_login(owner)
            self.assertEqual(self.client.head(url).status_code, 200)

    def test_sensitive_folders_reject_writes(self):
        with tempfile.TemporaryDirectory() as root, self.settings(
            STAGING_MEDIA_ROOT=root,
            STORAGES={**settings.STORAGES, "default": {"BACKEND": "myproject.staging_storage.StagingStorage"}},
        ):
            with self.assertRaises(ValueError):
                default_storage.save("kyc/id/fixture.jpg", ContentFile(b"fixture"))


    def test_storage_quota_fails_without_persisting_overflow(self):
        from myproject.staging_storage import StagingQuotaExceeded

        with tempfile.TemporaryDirectory() as root, self.settings(
            STAGING_MEDIA_ROOT=root, STAGING_MEDIA_QUOTA_BYTES=8,
            STORAGES={**settings.STORAGES, "default": {"BACKEND": "myproject.staging_storage.StagingStorage"}},
        ):
            default_storage.save("videos/first.mp4", ContentFile(b"123456"))
            with self.assertRaises(StagingQuotaExceeded):
                default_storage.save("videos/second.mp4", ContentFile(b"789"))
            self.assertFalse(default_storage.exists("videos/second.mp4"))
