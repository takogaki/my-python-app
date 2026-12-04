"""Durable storage for synthetic staging images, isolated from Feed storage."""

from urllib.parse import urlsplit

import cloudinary.uploader
from cloudinary.utils import cloudinary_url
from django.conf import settings

from .staging_storage import StagingStorage


class StagingBlogStorage(StagingStorage):
    cloud_image_folders = ("post_images/", "comment_images/", "profiles/")
    upload_folders = ("post_images/", "comment_images/")

    def _save(self, name, content):
        if not name.startswith(self.upload_folders):
            return super()._save(name, content)
        public_id = name.rsplit(".", 1)[0]
        result = cloudinary.uploader.upload(
            content, public_id=public_id, resource_type="image", overwrite=False,
        )
        return result["public_id"]

    def url(self, name):
        parts = urlsplit(name)
        cloud = settings.CLOUDINARY_PUBLIC_CLOUD_NAME
        if parts.scheme or parts.netloc:
            if (parts.scheme == "https" and parts.netloc == "res.cloudinary.com"
                    and parts.path.startswith(f"/{cloud}/image/upload/")):
                return name
            return ""
        if super().exists(name):
            return super().url(name)
        if name.startswith(self.cloud_image_folders):
            return cloudinary_url(name, cloud_name=cloud, resource_type="image", secure=True)[0]
        return super().url(name)

    def delete(self, name):
        if name.startswith(self.upload_folders) and not super().exists(name):
            cloudinary.uploader.destroy(name, resource_type="image")
            return
        super().delete(name)
