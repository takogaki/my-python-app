"""Local recruitment tests with isolated database, cache, and storage."""

import os
from unittest.mock import patch

with patch("dotenv.load_dotenv"):
    from .settings import *  # noqa: F403

SECRET_KEY = "local-recruit-test-key"
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
SECURE_SSL_REDIRECT = False
ALLOWED_HOSTS = ["testserver", "127.0.0.1"]
INSTALLED_APPS = [app for app in INSTALLED_APPS if app != "daphne"]

# Optional dedicated, local PostgreSQL cluster for transactional concurrency tests.
if socket_path := os.environ.get("RECRUIT_TEST_PG_SOCKET"):
    if not socket_path.startswith(("/tmp/", "/private/tmp/")):
        raise ValueError("Use a PostgreSQL socket in a temporary test directory.")
    DATABASES["default"] = {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": socket_path,
        "PORT": 55481,
        "NAME": "postgres",
        "TEST": {"NAME": "test_spirytus_recruit"},
    }

if redis_socket := os.environ.get("RECRUIT_TEST_REDIS_SOCKET"):
    if not redis_socket.startswith(("/tmp/", "/private/tmp/")):
        raise ValueError("Use a Redis socket in a temporary test directory.")
    redis_url = f"unix://{redis_socket}"
    CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": redis_url},
    }
    CHANNEL_LAYERS = {
        "default": {"BACKEND": "channels_redis.core.RedisChannelLayer", "CONFIG": {"hosts": [redis_url]}},
    }
