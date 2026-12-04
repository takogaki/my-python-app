from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import SimpleTestCase, override_settings

from .staging_blog_storage import StagingBlogStorage


@override_settings(CLOUDINARY_PUBLIC_CLOUD_NAME="synthetic-staging")
class StagingBlogStorageTests(SimpleTestCase):
    def test_blog_upload_is_durable_and_never_overwrites(self):
        for folder in ("post_images", "comment_images"):
            with self.subTest(folder=folder), TemporaryDirectory() as root, self.settings(STAGING_MEDIA_ROOT=root):
                storage = StagingBlogStorage()
                key = storage.generate_filename(f"{folder}/test.jpg")
                with patch("cloudinary.uploader.upload", return_value={"public_id": key[:-4]}) as upload:
                    saved = storage.save(key, ContentFile(b"image"))
                self.assertEqual(saved, key[:-4])
                self.assertEqual(upload.call_args.kwargs, {
                    "public_id": saved, "resource_type": "image", "overwrite": False,
                })
                self.assertFalse(storage.exists(key))
            with TemporaryDirectory() as new_root, self.settings(STAGING_MEDIA_ROOT=new_root):
                self.assertIn(f"/synthetic-staging/image/upload/", StagingBlogStorage().url(saved))

    def test_profile_and_legacy_image_urls_use_only_staging_cloud(self):
        with TemporaryDirectory() as root, self.settings(STAGING_MEDIA_ROOT=root):
            storage = StagingBlogStorage()
            for name in ("profiles/portrait.jpg", "comment_images/reply", "post_images/photo"):
                self.assertTrue(storage.url(name).startswith("https://res.cloudinary.com/synthetic-staging/image/upload/"))
            private = "https://res.cloudinary.com/another-cloud/image/upload/profile.jpg"
            self.assertEqual(storage.url(private), "")
            stage = private.replace("another-cloud", "synthetic-staging")
            self.assertEqual(storage.url(stage), stage)
