import os
from urllib.parse import urlsplit

from django.conf import settings
from django.core.checks import Error, Tags, register


def _cloudinary_configured():
    storage = settings.CLOUDINARY_STORAGE
    if all(storage.get(key) for key in ("CLOUD_NAME", "API_KEY", "API_SECRET")):
        return True
    try:
        url = urlsplit(os.environ.get("CLOUDINARY_URL", ""))
    except ValueError:
        return False
    return url.scheme == "cloudinary" and bool(url.username and url.password and url.hostname)


@register(Tags.security, deploy=True)
def check_blog_release_settings(app_configs, **kwargs):
    """Prevent publishing with the local database, cache, or media backend."""
    required = {
        "E001": (settings.DJANGO_ENV != "production" or settings.DEBUG,
                 "Set DJANGO_ENV=production and DJANGO_DEBUG=False."),
        "E002": (not os.environ.get("DJANGO_SECRET_KEY", "").strip(),
                 "Set DJANGO_SECRET_KEY in the hosting environment."),
        "E003": (not os.environ.get("DATABASE_URL", "").strip()
                 or settings.DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql",
                 "Set DATABASE_URL to the approved PostgreSQL database."),
        "E004": (not getattr(settings, "REDIS_URL", "")
                 or settings.CACHES["default"]["BACKEND"] != "django_redis.cache.RedisCache",
                 "Set REDIS_URL to the shared Redis service."),
        "E005": (not _cloudinary_configured() or settings.USE_LOCAL_MEDIA
                 or settings.STORAGES["default"]["BACKEND"] != "cloudinary_storage.storage.MediaCloudinaryStorage",
                 "Configure Cloudinary for production media."),
    }
    return [Error(message, id=f"blog.{code}") for code, (failed, message) in required.items() if failed]
