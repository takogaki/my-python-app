import os
import subprocess
import sys
from unittest import TestCase


class StagingRedisTests(TestCase):
    def test_staging_never_exposes_inherited_redis_endpoint(self):
        # Import in a fresh process so production and test settings stay untouched.
        env = {
            "PATH": os.defpath,
            "DJANGO_SETTINGS_MODULE": "myproject.release_staging_settings",
            "STAGING_HOST": "staging-fixture.onrender.com",
            "DJANGO_ENV": "production",
            "DJANGO_DEBUG": "False",
            "DJANGO_SECRET_KEY": "synthetic-test-fixture",
            "DATABASE_URL": "postgresql://fixture@127.0.0.1:1/fixture",
            "REDIS_URL": "redis://127.0.0.1:1/0",
            "CLOUDINARY_CLOUD_NAME": "synthetic",
            "CLOUDINARY_API_KEY": "fixture",
            "CLOUDINARY_API_SECRET": "fixture",
            "STAGE_ACCESS_PASSWORD": "synthetic-gate-fixture",
        }
        result = subprocess.run(
            [sys.executable, "-c",
             "from django.conf import settings; "
             "assert settings.REDIS_URL is None; "
             "assert settings.CACHES['default']['BACKEND'].endswith('.LocMemCache'); "
             "assert settings.CHANNEL_LAYERS['default']['BACKEND'].endswith('.InMemoryChannelLayer'); "
             "assert settings.EMAIL_BACKEND.endswith('.console.EmailBackend')"],
            env=env, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
