from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import skipUnless
from unittest.mock import AsyncMock, patch

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.core import mail
from django.db import close_old_connections, connection, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from accounts.models import Footprint, Match, UserLike
from accounts.spirit import spirit_breakdown
from accounts.tests_profile import member
from myproject.asgi import application
from notifications.access import handoff_contact
from notifications.models import Notification
from videos.recruit_access import block_contact, lock_contact_pair, unblock_contact
from videos.tests import make_recruit

from .consumers import send_message_email, store_message
from .models import Message


def login(user):
    client = Client()
    client.force_login(user)
    return client


def socket(client, path):
    name = settings.SESSION_COOKIE_NAME
    cookie = f"{name}={client.cookies[name].value}".encode()
    return WebsocketCommunicator(application, path, headers=[(b"cookie", cookie)])


class DirectBlockTests(TestCase):
    def setUp(self):
        self.a, self.b, self.third = (member(name) for name in ("audit-a", "audit-b", "audit-third"))
        self.a_client, self.b_client = login(self.a), login(self.b)
        self.match = Match.objects.create(user1=self.a, user2=self.b)
        Match.objects.create(user1=self.a, user2=self.third)
        self.message = Message.objects.create(sender=self.b, recipient=self.a, content="buried history")
        Footprint.objects.create(from_user=self.b, to_user=self.a)
        Notification.objects.create(actor=self.b, recipient=self.a, type="like", verb="synthetic")
        Notification.objects.create(actor=self.third, recipient=self.a, type="tag_match", verb="synthetic")
        UserLike.objects.create(from_user=self.b, to_user=self.a)

    def test_existing_matches_history_and_notifications_hidden_for_both_sides(self):
        balance = spirit_breakdown(self.a)
        other = Message.objects.create(sender=self.a, recipient=self.b, content="other history")
        for actor, recipient in ((self.a, self.b), (self.b, self.a)):
            if not UserLike.objects.filter(from_user=actor, to_user=recipient).exists():
                UserLike.objects.create(from_user=actor, to_user=recipient)
        block_contact(self.a.pk, self.b.pk)
        for client, viewer, target, incoming in (
            (self.a_client,self.a,self.b,self.message), (self.b_client,self.b,self.a,other),
        ):
            with self.subTest(viewer=viewer.username):
                chat = reverse("user_messages:send_message", args=[target.username])
                self.assertEqual(client.get(chat).status_code, 403)
                self.assertEqual(client.post(chat, {"message":"blocked contact"}).status_code, 403)
                self.assertEqual(client.get(reverse("user_messages:message_detail", args=[incoming.pk])).status_code,404)
                reply = reverse("user_messages:message_reply", args=[incoming.pk])
                self.assertEqual(client.post(reply,{"content":"blocked reply"}).status_code,403)
                for name in ("liked_me", "match_list"):
                    self.assertNotContains(client.get(reverse("accounts:"+name)), f'data-user-id="{target.pk}"')
                self.assertNotContains(client.get(reverse("user_messages:message_box")), incoming.content)
                self.assertEqual(client.get(reverse("user_messages:unread_count")).json()["dm_count"],0)
                self.assertEqual(
                    client.post(reverse("accounts:like_user",args=[target.pk])).status_code,403,
                )
        note = Notification.objects.get(actor=self.b,recipient=self.a)
        self.assertEqual(self.a_client.get(reverse("notifications:open_notification",args=[note.pk])).status_code,404)
        count = self.a_client.get(reverse("user_messages:unread_count")).json()
        self.assertEqual(count["notification_count"],1)
        self.assertContains(self.a_client.get(reverse("accounts:match_list")),f'data-user-id="{self.third.pk}"')
        self.assertEqual(self.a_client.get(reverse("user_messages:send_message",args=[self.third.username])).status_code,200)
        self.assertTrue(Match.objects.filter(pk=self.match.pk).exists())
        self.assertTrue(Footprint.objects.filter(from_user=self.b,to_user=self.a).exists())
        self.assertEqual(Message.objects.count(),2)
        self.assertEqual(UserLike.objects.count(),2)
        self.assertEqual(spirit_breakdown(self.a),balance)

    def test_blocked_likes_cannot_create_new_match_or_notifications(self):
        self.match.delete()
        block_contact(self.b.pk,self.a.pk)
        for client, target in ((self.a_client,self.b),(self.b_client,self.a)):
            self.assertEqual(client.post(reverse("accounts:like_user",args=[target.pk])).status_code,403)
        self.assertFalse(Match.objects.filter(user1=self.a,user2=self.b).exists())
        self.assertFalse(Notification.objects.filter(type="match").exists())

    def test_unblock_restores_existing_eligibility_only_when_no_reverse_block(self):
        block_contact(self.a.pk,self.b.pk)
        block_contact(self.b.pk,self.a.pk)
        unblock_contact(self.a.pk,self.b.pk)
        chat = reverse("user_messages:send_message",args=[self.b.username])
        self.assertEqual(self.a_client.get(chat).status_code,403)
        unblock_contact(self.b.pk,self.a.pk)
        self.assertContains(self.a_client.get(chat),self.message.content)
        self.match.delete()
        self.assertEqual(self.a_client.get(chat).status_code,403)

    def test_normal_recruit_block_entry_point_applies_the_common_policy(self):
        recruit = make_recruit(self.b)
        result = self.a_client.post(reverse("block_recruit_user",args=[recruit.pk]))
        self.assertEqual(result.status_code,302)
        self.assertEqual(self.b_client.post(
            reverse("user_messages:send_message",args=[self.a.username]), {"message":"blocked"},
        ).status_code,403)


class LiveBlockTests(TransactionTestCase):
    def setUp(self):
        self.a,self.b = member("socket-a"),member("socket-b")
        self.b.email="socket-b@example.test"
        self.b.save(update_fields=["email"])
        Match.objects.create(user1=self.a,user2=self.b)
        self.a_client,self.b_client=login(self.a),login(self.b)

    def test_open_sockets_disconnect_and_new_connections_fail(self):
        async_to_sync(self.check_revocation)()

    async def check_revocation(self):
        one=socket(self.a_client,f"/ws/chat/{self.b.username}/")
        two=socket(self.b_client,f"/ws/chat/{self.a.username}/")
        for ws in (one,two):
            self.assertTrue((await ws.connect())[0])
        try:
            await database_sync_to_async(block_contact)(self.a.pk,self.b.pk)
            for ws in (one,two):
                self.assertEqual((await ws.receive_output(timeout=3))["code"],4403)
            await one.send_json_to({"message":"post-block data"})
        finally:
            await one.disconnect()
            await two.disconnect()
        for client,target in ((self.a_client,self.b),(self.b_client,self.a)):
            ws=socket(client,f"/ws/chat/{target.username}/")
            try:
                self.assertFalse((await ws.connect())[0])
            finally:
                await ws.disconnect()
        self.assertFalse(await Message.objects.aexists())

    def test_dispatch_rechecks_previously_queued_notification_and_email(self):
        message=async_to_sync(store_message)(self.a,self.b,"queued payload")
        self.assertIsNotNone(message)
        block_contact(self.b.pk,self.a.pk)
        async_to_sync(self.check_queued)()
        with patch("user_messages.consumers.send_mail") as send:
            async_to_sync(send_message_email)(self.a,self.b,"queued payload")
            send.assert_not_called()
        self.assertTrue(Message.objects.filter(pk=message.pk).exists())

    async def check_queued(self):
        notices=socket(self.b_client,"/ws/notifications/")
        self.assertTrue((await notices.connect())[0])
        try:
            group=f"user_{self.b.pk}"
            layer=get_channel_layer()
            await layer.group_send(group,{"type":"chat_notification","event":"message","actor_id":self.a.pk,"message":"queued payload"})
            await layer.group_send(group,{"type":"chat_notification","event":"message","sender":self.a.username,"message":"legacy payload"})
            await layer.group_send(group,{"type":"chat_notification","event":"inbox_changed","actor_id":self.a.pk})
            await layer.group_send(group,{"type":"chat_notification","event":"inbox_changed"})
            event=await notices.receive_json_from(timeout=3)
            self.assertEqual(event["event"],"inbox_changed")
            self.assertIsNone(event["message"])
            self.assertTrue(await notices.receive_nothing())
            sender=AsyncMock()
            self.assertFalse(await handoff_contact(self.a.pk,self.b.pk,sender,"queued frame"))
            sender.assert_not_awaited()
        finally:
            await notices.disconnect()

    def test_unblocked_socket_still_sends_and_notifies(self):
        async_to_sync(self.check_allowed_delivery)()
        self.assertEqual(Message.objects.filter(content="allowed").count(),1)
        self.assertEqual(Notification.objects.filter(type="message").count(),1)
        self.assertEqual(len(mail.outbox),1)

    async def check_allowed_delivery(self):
        chat=socket(self.a_client,f"/ws/chat/{self.b.username}/")
        notices=socket(self.b_client,"/ws/notifications/")
        for ws in (chat,notices):
            self.assertTrue((await ws.connect())[0])
        try:
            await chat.send_json_to({"message":"allowed"})
            self.assertEqual((await chat.receive_json_from(timeout=3))["message"],"allowed")
            self.assertEqual((await notices.receive_json_from(timeout=3))["message"],"allowed")
        finally:
            await chat.disconnect()
            await notices.disconnect()

    @skipUnless(connection.vendor == "postgresql","Row locks require PostgreSQL")
    def test_waiting_sends_and_notification_delivery_observe_committed_block(self):
        http_waiting, delivery_waiting = Event(), Event()
        delivered = AsyncMock()

        def check_after_lock(operation, entered):
            close_old_connections()
            try:
                def mark_lock(execute, sql, params, many, context):
                    if "FOR UPDATE" in sql:
                        entered.set()
                    return execute(sql, params, many, context)

                with connection.execute_wrapper(mark_lock):
                    return operation()
            finally:
                close_old_connections()

        def send():
            return self.a_client.post(
                reverse("user_messages:send_message", args=[self.b.username]), {"message": "race"},
            ).status_code

        def deliver():
            return async_to_sync(handoff_contact)(self.a.pk, self.b.pk, delivered, "queued")

        with ThreadPoolExecutor(max_workers=2) as pool:
            with transaction.atomic():
                lock_contact_pair(self.a.pk, self.b.pk)
                block_contact(self.a.pk, self.b.pk)
                http = pool.submit(check_after_lock, send, http_waiting)
                dispatch = pool.submit(check_after_lock, deliver, delivery_waiting)
                self.assertTrue(http_waiting.wait(5))
                self.assertTrue(delivery_waiting.wait(5))
            self.assertEqual(http.result(timeout=5), 403)
            self.assertFalse(dispatch.result(timeout=5))
        delivered.assert_not_called()
        self.assertFalse(Message.objects.exists())
