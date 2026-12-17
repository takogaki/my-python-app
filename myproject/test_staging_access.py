import base64

from asgiref.testing import ApplicationCommunicator
from channels.testing import WebsocketCommunicator
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from advertisements.models import Advertisement
from advertisements.utils import get_random_advertisements
from myproject.staging_access import StagingAccess


class StagingAccessTests(SimpleTestCase):
    host = b"staging.onrender.com"
    credentials = (b"authorization", b"Basic " + base64.b64encode(b"tester:synthetic-password"))

    def gate(self):
        async def app(scope, receive, send):
            if scope["type"] == "websocket":
                await receive()
                await send({"type": "websocket.accept"})
            else:
                await send({"type": "http.response.start", "status": 200, "headers": []})
                await send({"type": "http.response.body", "body": b"protected"})

        return StagingAccess(app, self.host.decode(), "synthetic-password")

    async def request(self, path, *headers):
        client = ApplicationCommunicator(self.gate(), {
            "type": "http", "path": path, "method": "GET",
            "headers": [(b"host", self.host), *headers],
        })
        return await client.receive_output(), await client.receive_output()

    async def test_gate_precedes_all_http_routes(self):
        for path in ("/feed/", "/api/", "/admin/", "/media/test.png", "/service-worker.js"):
            response, body = await self.request(path)
            self.assertEqual(response["status"], 401)
            self.assertIn((b"x-robots-tag", b"noindex, nofollow, noarchive"), response["headers"])
            self.assertNotIn(b"protected", body["body"])
        response, body = await self.request("/_stage/health")
        self.assertEqual((response["status"], body["body"]), (200, b""))
        response, _ = await self.request("/feed/", self.credentials)
        self.assertEqual(response["status"], 200)
        self.assertIn((b"cache-control", b"private, no-store"), response["headers"])

    async def test_websocket_requires_valid_gate_cookie_and_origin(self):
        response, _ = await self.request("/feed/", self.credentials)
        cookie = dict(response["headers"])[b"set-cookie"].split(b";", 1)[0]
        for grant, origin, expected in (
            (b"", b"https://staging.onrender.com", False),
            (cookie, b"https://other.onrender.com", False),
            (cookie, b"https://staging.onrender.com", True),
        ):
            client = WebsocketCommunicator(self.gate(), "/ws/test/", headers=[
                (b"host", self.host), (b"origin", origin), (b"cookie", grant),
            ])
            connected, _ = await client.connect()
            self.assertEqual(connected, expected)


class StagingAdTests(TestCase):
    @override_settings(EXTERNAL_ADS_ENABLED=False)
    def test_stage_omits_advertiser_markup_and_script(self):
        Advertisement.objects.create(name="fixture", placement="feed", html='<img src="https://ad.example/a">')
        with self.assertNumQueries(0):
            self.assertEqual(get_random_advertisements("feed"), [])
        response = self.client.get(reverse("feed"))
        self.assertNotContains(response, "googlesyndication.com")
        self.assertNotContains(response, "ad.example")


class StageDirectRedisSettingsTests(SimpleTestCase):
    def run_staging_settings(self, assertion, **overrides):
        import os
        import subprocess
        import sys

        env = os.environ.copy()
        env.pop("CLOUDINARY_URL", None)
        env.pop("STAGING_REDIS_URL", None)
        env.pop("STAGING_REDIS_HOST", None)
        env.update({
            "DJANGO_ENV": "production",
            "DJANGO_DEBUG": "False",
            "STAGING_HOST": "fixture.onrender.com",
            "DJANGO_SECRET_KEY": "synthetic-settings-test",
            "DATABASE_URL": "postgresql://fixture@localhost/fixture",
            "CLOUDINARY_CLOUD_NAME": "fixture",
            "CLOUDINARY_API_KEY": "synthetic-key",
            "CLOUDINARY_API_SECRET": "synthetic-secret",
            "STAGE_ACCESS_PASSWORD": "synthetic-password",
            "REDIS_URL": "redis://unreachable.example.test:6379/1",
        })
        env.update(overrides)
        return subprocess.run(
            [sys.executable, "-c", "from myproject import release_staging_settings as s;" + assertion],
            env=env, capture_output=True, check=False, timeout=15,
        )

    def test_stage_does_not_inherit_redis_endpoint_for_direct_consumers(self):
        result = self.run_staging_settings(
            "assert s.REDIS_URL is None;"
            "assert s.CACHES['default']['BACKEND'].endswith('LocMemCache');"
            "assert s.CHANNEL_LAYERS['default']['BACKEND'].endswith('InMemoryChannelLayer')",
        )
        self.assertEqual(result.returncode, 0, "Staging settings failed to isolate direct Redis consumers.")

    def test_dedicated_endpoint_configures_every_backend(self):
        result = self.run_staging_settings(
            "assert s.REDIS_URL == s.CACHES['default']['LOCATION'];"
            "assert s.CHANNEL_LAYERS['default']['CONFIG']['hosts'] == [s.REDIS_URL]",
            STAGING_REDIS_URL="rediss://stage.example.test:6380/0",
            STAGING_REDIS_HOST="stage.example.test",
        )
        self.assertEqual(result.returncode, 0, "Dedicated staging Redis settings did not load.")

    def test_shared_and_mismatched_hosts_are_rejected(self):
        for url, expected in (
            ("rediss://unreachable.example.test:6380/2", "unreachable.example.test"),
            ("rediss://UNREACHABLE.EXAMPLE.TEST.:6380/2", "unreachable.example.test"),
            ("rediss://stage.example.test:6380/0", "other.example.test"),
        ):
            with self.subTest(expected=expected):
                result = self.run_staging_settings(
                    "assert False", STAGING_REDIS_URL=url, STAGING_REDIS_HOST=expected,
                )
                self.assertIn(b"Staging Redis must match its dedicated host", result.stderr)
