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
