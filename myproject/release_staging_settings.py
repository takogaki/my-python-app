"""Render staging settings. Use only with dedicated synthetic data stores."""

import os
import re
import tempfile
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"Missing staging setting {name}")
    return value


STAGING_HOST = required("STAGING_HOST")
if not re.fullmatch(r"[a-z0-9-]+\.onrender\.com", STAGING_HOST):
    raise ImproperlyConfigured("STAGING_HOST must be the dedicated Render service hostname.")
if os.environ.get("DJANGO_ENV") != "production" or os.environ.get("DJANGO_DEBUG") != "False":
    raise ImproperlyConfigured("Staging requires production security settings with DEBUG disabled.")
for name in ("DJANGO_SECRET_KEY", "DATABASE_URL", "CLOUDINARY_CLOUD_NAME",
             "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"):
    required(name)
if os.environ.get("CLOUDINARY_URL"):
    raise ImproperlyConfigured("Use dedicated, explicit Cloudinary variables for staging.")

# A local standalone candidate may be nested under a checkout with a .env file.
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
from .settings import *  # noqa: E402,F403

STAGING_ACCESS_PASSWORD = required("STAGE_ACCESS_PASSWORD")
EXTERNAL_ADS_ENABLED = False
STAGING_FEED_MEDIA = True
STAGING_LOCAL_MEDIA = True
STAGING_MEDIA_ROOT = tempfile.mkdtemp(prefix="spirytus-private-media-")
STORAGES = {**STORAGES, "default": {"BACKEND": "myproject.staging_blog_storage.StagingBlogStorage"}}
def dedicated_redis_url(inherited_url):
    """Select the explicitly provisioned staging endpoint, or remain local."""
    url = os.environ.get("STAGING_REDIS_URL", "").strip()
    expected_host = os.environ.get("STAGING_REDIS_HOST", "").strip().lower().rstrip(".")
    if not url and not expected_host:
        return None
    try:
        endpoint = urlsplit(url)
        endpoint_host = (endpoint.hostname or "").rstrip(".")
        inherited_host = (urlsplit(inherited_url or "").hostname or "").rstrip(".")
        port = endpoint.port
    except ValueError:
        raise ImproperlyConfigured("Invalid staging Redis endpoint.") from None
    if (
        not expected_host or endpoint_host != expected_host
        or endpoint_host == inherited_host
        or endpoint.scheme not in ("redis", "rediss")
        or (endpoint.scheme == "redis" and not re.fullmatch(r"red-[a-z0-9-]+", expected_host))
        or endpoint.query or endpoint.fragment or port == 0
    ):
        raise ImproperlyConfigured("Staging Redis must match its dedicated host and backend policy.")
    return url


REDIS_URL = dedicated_redis_url(REDIS_URL)
# This free service runs one Daphne process. Do not depend on the expired staging
# Upstash endpoint; the staging rate limits and Channels still run within that process.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "spirytus-stage"}}
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
if REDIS_URL:
    CACHES = {"default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "spirytus-stage",
        "OPTIONS": {"SOCKET_CONNECT_TIMEOUT": 2, "SOCKET_TIMEOUT": 2},
    }}
    CHANNEL_LAYERS = {"default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [REDIS_URL], "prefix": "spirytus-stage"},
    }}

MIDDLEWARE = [*MIDDLEWARE, "myproject.staging_storage.StagingUploadScope"]
RECRUIT_SHARE_MEETING_DETAILS = False
CONTENT_SECURITY_POLICY = {
    "DIRECTIVES": {
        directive: tuple(
            source for source in sources
            if not any(domain in source for domain in (
                "googlesyndication.com", "adtrafficquality.google", "a8.net", "the-spirytus-sns.com",
                "res.cloudinary.com",
            ))
        )
        for directive, sources in CONTENT_SECURITY_POLICY["DIRECTIVES"].items()
    }
}
if not re.fullmatch(r"[a-z0-9-]+", CLOUDINARY_PUBLIC_CLOUD_NAME):
    raise ImproperlyConfigured("Invalid staging Cloudinary cloud name.")
CONTENT_SECURITY_POLICY["DIRECTIVES"]["img-src"] += (
    f"https://res.cloudinary.com/{CLOUDINARY_PUBLIC_CLOUD_NAME}/",
)
CONTENT_SECURITY_POLICY["DIRECTIVES"]["connect-src"] += (f"wss://{STAGING_HOST}",)

ALLOWED_HOSTS = [STAGING_HOST]
CSRF_TRUSTED_ORIGINS = [f"https://{STAGING_HOST}"]
SITE_URL = f"https://{STAGING_HOST}"
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = f"no-reply@{STAGING_HOST}"
STRIPE_SECRET_KEY = None
STRIPE_WEBHOOK_SECRET = None

ERROR_NOTIFICATION_ENVIRONMENT = "staging"
