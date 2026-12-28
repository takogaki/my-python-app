"""Release checks with synthetic users, rooms and independent Channels clients."""
import os
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from channels.db import database_sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils.timezone import now

from accounts.models import Profile
from accounts.routing import websocket_urlpatterns as notifications
from myproject.preview import permitted, preview_sockets
from random_call.urls import urlpatterns as calls
from videochat.models import VideoRoom
from videochat.routing import websocket_urlpatterns as live
from videochat.urls import urlpatterns as rooms

from .views import notify_inbox


class PreviewTests(TestCase):
    @override_settings(DJANGO_ENV="development")
    def test_environment(self):
        user = SimpleNamespace(is_authenticated=True, pk=7, is_staff=False)
        with patch.dict(os.environ, {}, clear=True):
            os.environ.update(DJANGO_ENV="development", SPIRYTUS_LOCAL_PREVIEW="1")
            self.assertTrue(permitted(user, False))
            for value in ("production", "staging", "prod", "", None):
                with self.settings(DJANGO_ENV=value):
                    self.assertFalse(permitted(user, False))
            for marker in ("RENDER", "RENDER_EXTERNAL_HOSTNAME", "STAGING_HOST"):
                with patch.dict(os.environ, {marker: "1", "RANDOM_CALL_PUBLIC": "1"}):
                    self.assertFalse(permitted(user, True))
                    self.assertFalse(permitted(AnonymousUser(), False))
                    with patch.dict(os.environ, {"RANDOM_CALL_TEST_USER_IDS": "bad, 7"}):
                        self.assertTrue(permitted(user, True))
                        self.assertFalse(permitted(user, False))
                    user.is_staff = True
                    self.assertTrue(permitted(user, False))
                    user.is_staff = False

    @override_settings(DJANGO_ENV="development")
    def test_explicit_local_opt_in(self):
        user = SimpleNamespace(is_authenticated=True, pk=7, is_staff=False)
        for env in ({}, {"DJANGO_ENV": "development"}, {"SPIRYTUS_LOCAL_PREVIEW": "1"},
                    {"DJANGO_ENV": "unknown", "SPIRYTUS_LOCAL_PREVIEW": "1"},
                    {"DJANGO_ENV": "development", "SPIRYTUS_LOCAL_PREVIEW": "true"}):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                for call in (True, False):
                    self.assertFalse(permitted(user, call))
                    self.assertFalse(permitted(AnonymousUser(), call))
                self.assertTrue(permitted(SimpleNamespace(is_authenticated=True, is_staff=True), False))
                os.environ["RANDOM_CALL_TEST_USER_IDS"] = "7"
                self.assertTrue(permitted(user, True))
                self.assertFalse(permitted(user, False))

    @patch.dict(os.environ, {}, clear=True)
    async def test_empty_environment_sockets(self):
        from unittest.mock import AsyncMock
        app, send = AsyncMock(), AsyncMock()
        for path in ("/ws/live/demo/", "/ws/random-call/", "/ws/random-call/filtered/"):
            await preview_sockets(app)({"path": path, "user": AnonymousUser()}, None, send)
            send.assert_called_with({"type": "websocket.close", "code": 4403})
        app.assert_not_called()

    @patch.dict(os.environ, {}, clear=True)
    def test_empty_environment_http(self):
        for route in ("random_call:index", "videochat:start"):
            self.assertEqual(self.client.get(reverse(route)).status_code, 404)

    @patch.dict(os.environ, {"RENDER": "true", "RANDOM_CALL_TEST_USER_IDS": ""})
    def test_all_http_routes(self):
        user = get_user_model().objects.create_user(
            username="viewer", is_active=True, agreed_terms_at=now()
        )
        Profile.objects.update_or_create(user=user, defaults={"profile_image": "demo.png"})
        values = dict(room_slug="demo", room_id=1, user_id=1, call_id=UUID(int=1))
        for signed_in in (False, True):
            if signed_in:
                self.client.force_login(user)
            for namespace, routes in (("videochat", rooms), ("random_call", calls)):
                for route in routes:
                    kwargs = {key: values[key] for key in route.pattern.converters}
                    url = reverse(f"{namespace}:{route.name}", kwargs=kwargs)
                    with self.subTest(url=url, signed_in=signed_in):
                        if route.name == "room_list":
                            self.assertRedirects(self.client.get(url), reverse("feed"),
                                                 fetch_redirect_response=False)
                        else:
                            self.assertEqual(self.client.get(url).status_code, 404)
                        self.assertEqual(self.client.post(url).status_code, 404)


class SocketReviewTests(TransactionTestCase):
    def setUp(self):
        users = get_user_model().objects
        self.staff = users.create_user(username="host", is_staff=True, is_active=True)
        self.viewer = users.create_user(username="viewer", is_staff=True, is_active=True, birth_date="1995-03-05")

    @patch.dict(os.environ, {"RENDER": "true"})
    async def test_room_access(self):
        from uuid import uuid4
        room = await VideoRoom.objects.acreate(
            host=self.staff, room_slug="demo", is_live=True, password=uuid4().hex
        )

        async def check(user, session, expected):
            ws = WebsocketCommunicator(preview_sockets(URLRouter(live)), "/ws/live/demo/")
            ws.scope.update(user=user, session=session)
            try:
                accepted, _ = await ws.connect()
                self.assertEqual(accepted, expected)
            finally:
                await ws.disconnect()

        await check(AnonymousUser(), {}, False)
        await check(self.viewer, {}, False)
        await check(self.viewer, {"room_auth_demo": True}, True)
        await check(self.staff, {}, True)
        room.is_closed = True
        await room.asave(update_fields=["is_closed"])
        await check(self.staff, {}, False)

    async def test_two_sessions_and_unrelated_recipient(self):
        clients = []
        try:
            for user in (self.viewer, self.viewer, self.staff):
                client = WebsocketCommunicator(URLRouter(notifications), "/ws/notifications/")
                client.scope["user"] = user
                clients.append(client)
                self.assertTrue((await client.connect())[0])
            await database_sync_to_async(notify_inbox)(self.viewer.pk)
            for client in clients[:2]:
                payload = await client.receive_json_from()
                self.assertEqual(payload["event"], "inbox_changed")
                self.assertNotIn("birth_date", str(payload))
                self.assertNotIn("1995-03-05", str(payload))
            self.assertTrue(await clients[2].receive_nothing(timeout=0.2))
        finally:
            for client in clients:
                await client.disconnect()
