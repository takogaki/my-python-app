import json

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.urls import reverse

from accounts.models import Match
from notifications.access import deliver_chat_notification, handoff_contact
from notifications.models import Notification
from videos.recruit_access import contact_group, is_blocked, lock_contact_pair

from .models import Message

User = get_user_model()


def can_chat(sender, recipient):
    if sender.pk == recipient.pk or is_blocked(sender.pk, recipient.pk):
        return False
    if sender.is_superuser:
        return True
    if recipient.is_superuser and Message.objects.filter(sender=recipient, recipient=sender).exists():
        return True
    return Match.objects.filter(
        Q(user1=sender, user2=recipient) | Q(user1=recipient, user2=sender)
    ).exists()


@database_sync_to_async
@transaction.atomic
def store_message(sender, recipient, content):
    lock_contact_pair(sender.pk, recipient.pk)
    recipient = User.objects.filter(pk=recipient.pk, username=recipient.username).first()
    if recipient is None or not can_chat(sender, recipient):
        return None
    message = Message.objects.create(sender=sender, recipient=recipient, content=content)
    Notification.objects.create(
        recipient=recipient, actor=sender, type="message", verb="さんからメッセージが届きました",
    )
    return message


@database_sync_to_async
@transaction.atomic
def send_message_email(sender, recipient, text):
    lock_contact_pair(sender.pk, recipient.pk)
    if is_blocked(sender.pk, recipient.pk):
        return
    chat_url = settings.SITE_URL + reverse("user_messages:send_message", args=[sender.username])
    send_mail(
        subject="【SPIRYTUS】新しいメッセージがあります",
        message=(
            f"{sender.username}さんから新しいメッセージがあります。\n\n"
            f"「{text}」\n\n返信はこちら\n{chat_url}\n\n"
            "※このメールは自動送信です"
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[recipient.email],
        fail_silently=True,
    )


@database_sync_to_async
def get_image_url(user):
    try:
        return user.get_profile_image()
    except Exception:
        return settings.STATIC_URL + "accounts/img/default_avatar.png"


class ChatConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        user = self.scope["user"]
        if not user.is_authenticated:
            await self.close()
            return

        username = self.scope["url_route"]["kwargs"]["username"]
        self.recipient = await database_sync_to_async(User.objects.filter(username=username).first)()
        if not self.recipient or not await database_sync_to_async(can_chat)(user, self.recipient):
            await self.close()
            return

        self.room_group_name = contact_group(user.pk, self.recipient.pk)
        self.user_group = f"user_{user.pk}"
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.channel_layer.group_add(self.user_group, self.channel_name)
        # A block may have committed before this socket joined the group.
        if not await database_sync_to_async(can_chat)(user, self.recipient):
            await self.close()
            return
        await self.accept()

    async def disconnect(self, close_code):
        for group in (getattr(self, "room_group_name", None), getattr(self, "user_group", None)):
            if group:
                await self.channel_layer.group_discard(group, self.channel_name)

    async def contact_blocked(self, event):
        await self.close(code=4403)

    async def receive(self, text_data=None, bytes_data=None):
        if text_data is None:
            return
        try:
            data = json.loads(text_data)
        except ValueError:
            return
        content = data.get("message") if isinstance(data, dict) else None
        if not isinstance(content, str) or not content.strip():
            return

        sender, recipient = self.scope["user"], self.recipient
        message = await store_message(sender, recipient, content.strip())
        if message is None:
            await self.send(text_data=json.dumps({
                "type": "error", "message": "このユーザーにはメッセージを送信できません。",
            }))
            await self.close(code=4403)
            return

        image_url = await get_image_url(sender)
        await self.channel_layer.group_send(self.room_group_name, {
            "type": "chat_message", "id": message.pk, "message": message.content,
            "sender": sender.username, "image_url": image_url,
            "sent_at": message.sent_at.isoformat(), "is_read": message.is_read,
        })
        await self.channel_layer.group_send(f"user_{recipient.pk}", {
            "type": "chat_notification", "event": "message", "actor_id": sender.pk,
            "sender": sender.username, "message": message.content, "image_url": image_url,
        })
        await send_message_email(sender, recipient, message.content)

    async def chat_message(self, event):
        delivered = await handoff_contact(
            self.scope["user"].pk, self.recipient.pk, self.send,
            json.dumps({
                "type": "chat", "id": event["id"], "message": event["message"],
                "sender": event["sender"], "image_url": event["image_url"],
                "sent_at": event["sent_at"],
            }),
        )
        if not delivered:
            await self.close(code=4403)

    async def chat_notification(self, event):
        await deliver_chat_notification(self, event, json.dumps({
            "type": "notification", "event": event.get("event"),
            "sender": event.get("sender"), "message": event.get("message"),
            "image_url": event.get("image_url"),
        }))
