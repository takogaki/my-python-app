"""Isolated tests. Optional Redis and PostgreSQL use local Unix sockets only."""
import os
from pathlib import Path
from tempfile import gettempdir
from unittest.mock import patch

with patch("dotenv.load_dotenv"):
    from myproject.settings import *  # noqa: F403


def temporary_path(name):
    value = os.environ.get(name)
    if value and not Path(value).resolve().is_relative_to(Path(gettempdir()).resolve()):
        # macOS may use a per-user temporary directory as well as /tmp.
        if not Path(value).resolve().is_relative_to(Path("/tmp").resolve()):
            raise ValueError(f"{name} must use an isolated temporary path.")
    return value


SECRET_KEY = "random-call-local-test-only"
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SESSION_ENGINE = "django.contrib.sessions.backends.db"
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
REDIS_URL = ""
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
DATABASES = {"default": {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": temporary_path("RANDOM_CALL_BROWSER_DB") or ":memory:",
    "OPTIONS": {"timeout": 10, "transaction_mode": "IMMEDIATE"},
}}
if redis_socket := temporary_path("RANDOM_CALL_TEST_REDIS_SOCKET"):
    REDIS_URL = f"unix://{redis_socket}"
    CHANNEL_LAYERS = {"default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [REDIS_URL], "prefix": "random-call-local-test"},
    }}
if postgres_socket := temporary_path("RANDOM_CALL_TEST_PG_SOCKET"):
    DATABASES["default"] = {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": postgres_socket,
        "PORT": 55481,
        "NAME": "postgres",
        "TEST": {"NAME": "test_random_call"},
    }

if resume_origin := os.environ.get("RANDOM_CALL_BROWSER_PEER_BASE"):
    from urllib.parse import urlsplit

    origin = urlsplit(resume_origin)
    if origin.scheme != "http" or origin.hostname not in ("localhost", "127.0.0.1") or not origin.port:
        raise ValueError("Use a loopback origin for the browser worker test.")
    directives = CONTENT_SECURITY_POLICY["DIRECTIVES"].copy()
    directives["connect-src"] += (f"ws://{origin.netloc}",)
    CONTENT_SECURITY_POLICY = {"DIRECTIVES": directives}
