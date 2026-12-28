from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from asgiref.testing import ApplicationCommunicator

from .asgi import application
from .maintenance import HEALTH_PATH, STAGING_HOST, STAGING_SERVICE_ID
from .wsgi import application as wsgi_application


class MaintenanceTests(IsolatedAsyncioTestCase):
    async def check_http(self, expected, **overrides):
        scope = {"type": "http", "path": HEALTH_PATH, "method": "GET",
                 "headers": [(b"host", STAGING_HOST)]}
        request = ApplicationCommunicator(application, scope | overrides)
        start, body = await request.receive_output(), await request.receive_output()
        self.assertEqual(start["status"], expected)
        self.assertEqual(dict(start["headers"])[b"cache-control"], b"no-store")
        if expected == 200 or scope.get("method") == "HEAD":
            self.assertEqual(body["body"], b"")

    async def test_exact_staging_health_get_and_head(self):
        with patch.dict("os.environ", {"RENDER_SERVICE_ID": STAGING_SERVICE_ID}):
            await self.check_http(200)
            await self.check_http(200, method="HEAD")
            await self.check_http(200, headers=[(b"host", STAGING_HOST + b":443")])

    async def test_wrong_target_or_request_remains_unavailable(self):
        with patch.dict("os.environ", {"RENDER_SERVICE_ID": ""}, clear=True):
            await self.check_http(503)
        with patch.dict("os.environ", {"RENDER_SERVICE_ID": "production"}):
            await self.check_http(503)
        with patch.dict("os.environ", {"RENDER_SERVICE_ID": STAGING_SERVICE_ID}):
            await self.check_http(503, headers=[])
            await self.check_http(503, headers=[(b"host", b"example.invalid")])
            await self.check_http(503, headers=[(b"host", STAGING_HOST)] * 2)
            await self.check_http(503, method="POST")
            await self.check_http(503, query_string=b"probe=1")
            await self.check_http(503, raw_path=b"/_stage/%68ealth")
            for path in ("/", "/_stage/health/", "/videos/recruit/1/apply/", "/api/", "/admin/"):
                await self.check_http(503, path=path)

    async def test_websocket_health_path_still_closed(self):
        with patch.dict("os.environ", {"RENDER_SERVICE_ID": STAGING_SERVICE_ID}):
            ws = ApplicationCommunicator(application, {"type": "websocket", "path": HEALTH_PATH})
            await ws.send_input({"type": "websocket.connect"})
            self.assertEqual(await ws.receive_output(), {"type": "websocket.close", "code": 1013})

    def test_wsgi_keeps_entire_app_unavailable(self):
        statuses = []
        with patch.dict("os.environ", {"RENDER_SERVICE_ID": STAGING_SERVICE_ID}):
            response = wsgi_application({"REQUEST_METHOD": "HEAD", "PATH_INFO": HEALTH_PATH},
                                        lambda status, headers: statuses.append(status))
        self.assertEqual(statuses, ["503 Service Unavailable"])
        self.assertEqual(response, [b""])
