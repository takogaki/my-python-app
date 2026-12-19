from unittest.mock import patch

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.auth import get_user_model
from django.utils.timezone import now
from accounts.models import Profile
from django.test import TestCase
from django.urls import resolve, reverse

from myproject.preview import preview_sockets
from .models import Message
from .templatetags.navigation import dm_total, navigation_items


class NavigationTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.user = users.create_user(username="reader", email="reader@example.invalid", is_active=True, agreed_terms_at=now())
        Profile.objects.update_or_create(user=self.user, defaults={"profile_image": "demo.png"})
        self.other = users.create_user(username="other", email="other@example.invalid")
        self.url = reverse("user_messages:unread_count")

    def test_counts(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.user)
        Message.objects.create(sender=self.user, recipient=self.other, content="test")
        for size in (0, 1, 101):
            Message.objects.bulk_create([
                Message(sender=self.other, recipient=self.user, content="test")
                for _ in range(size - dm_total(self.user))
            ])
            with self.assertNumQueries(1):
                self.assertEqual(dm_total(self.user), size)
            response = self.client.get(self.url, {"user": self.other.pk})
            self.assertEqual(response.json()["dm_count"], size)
            self.assertIn("no-store", response["Cache-Control"])

    def test_detail_read(self):
        self.client.force_login(self.user)
        msg = Message.objects.create(sender=self.other, recipient=self.user, content="test")
        layer = get_channel_layer()
        group = f"user_{self.user.pk}"
        async_to_sync(layer.group_add)(group, "nav.test")
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            response = self.client.get(reverse("user_messages:message_detail", args=[msg.pk]))
            self.assertEqual(response.status_code, 200)
        self.assertTrue(callbacks)
        self.assertEqual(async_to_sync(layer.receive)("nav.test")["event"], "inbox_changed")
        self.assertEqual(dm_total(self.user), 0)

    def test_current(self):
        for name, args, expected in [
            ("accounts:user_detail", ["other"], [2]),
            ("accounts:mypage", [], []),
            ("user_messages:message_detail", [1], [1]),
            ("blog:post_detail", ["demo"], [4]),
            ("feed", [], [5]),
            ("video_upload", [], [5]),
            ("video_feed_user", ["demo"], [5]),
            ("diary:page_create", [], [0]),
            ("diary:public_diary_list", [], [0]),
            ("live_directory", [], [6]),
            ("index", [], []),
        ]:
            items = navigation_items(resolve(reverse(name, args=args)))
            self.assertEqual([i for i, item in enumerate(items) if item[-1]], expected)

    @patch.dict("os.environ", {"RENDER": "1", "RANDOM_CALL_TEST_USER_IDS": ""})
    def test_preview(self):
        self.client.force_login(self.user)
        for name in ("random_call:index", "videochat:start"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 404)
        self.assertRedirects(self.client.get(reverse("videochat:room_list")), reverse("feed"),
                             fetch_redirect_response=False)

    @patch.dict("os.environ", {"RENDER": "1", "RANDOM_CALL_TEST_USER_IDS": ""})
    async def test_socket(self):
        from unittest.mock import AsyncMock
        app, send = AsyncMock(), AsyncMock()
        for path in ("/ws/live/demo/", "/ws/random-call/", "/ws/random-call/filtered/"):
            await preview_sockets(app)({"path": path, "user": self.user}, None, send)
            send.assert_called_with({"type": "websocket.close", "code": 4403})
        app.assert_not_called()


    def test_navigation_targets(self):
        self.client.force_login(self.user)
        for name in ("diary:public_diary_list", "feed", "live_directory", "diary:page_create", "blog:frontpage", "user_messages:message_box",
                     "accounts:user_list", "video_upload", "recruit_management", "accounts:mypage", "index"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'class="nav-item"', count=6)
                self.assertContains(response, 'class="nav-item nav-create"', count=1)

    def test_directory_has_no_room_access(self):
        from django.test.utils import CaptureQueriesContext
        from django.db import connection
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("live_directory"))
        self.assertContains(response, "LIVEは公開準備中です")
        self.assertNotContains(response, 'href="/videochat/')
        self.assertNotContains(response, "ログイン中")
        self.assertFalse(any("videochat_" in q["sql"].lower() for q in queries))
        for route in ("video_upload", "diary:page_create"):
            self.assertEqual(self.client.get(reverse(route)).status_code, 302)

    @patch.dict("os.environ", {"RENDER": "1"})
    def test_join_denied(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("videochat:room_join", args=["demo"])).status_code, 404)
