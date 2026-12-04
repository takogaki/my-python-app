from django.conf import settings
from django.core.files.storage import FileSystemStorage


def public_video_storage():
    if getattr(settings, "STAGING_LOCAL_MEDIA", False):
        from myproject.staging_storage import StagingStorage

        return StagingStorage()
    if settings.USE_LOCAL_MEDIA:
        return FileSystemStorage()
    from cloudinary_storage.storage import VideoMediaCloudinaryStorage

    return VideoMediaCloudinaryStorage()
