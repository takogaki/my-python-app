import asyncio
import json
from contextlib import suppress
from urllib.parse import urlsplit

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings
from django.core.cache import cache
from django.core.mail import EmailMessage
from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction
from django.contrib.sessions.models import Session
from redis.exceptions import RedisError
from django_redis.exceptions import ConnectionInterrupted
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from .models import Recruit, RecruitChatMessage, RecruitChatRoom, RecruitPreference
from .recruit_safety import within_limit
from .recruit_access import blocked_ids, can_access_chat, is_blocked, lock_recruit


class RecruitChatConsumer(AsyncWebsocketConsumer):
    permission_interval = 30

    async def connect(self):
        self.recruit_id = int(self.scope["url_route"]["kwargs"]["recruit_id"])
        self.group_name = f"recruit_chat_{self.recruit_id}"
        self.viewer_group = f"recruit_access_{self.scope['user'].pk}"
        if not self.same_origin() or not await self.allowed():
            await self.close(code=4003)
            return
        self.joined_groups = []
        try:
            for group in (self.group_name, self.viewer_group):
                await self.channel_layer.group_add(group, self.channel_name)
                self.joined_groups.append(group)
        except (RedisError, OSError):
            await self.close(code=1013)
            return
        await self.accept()
        self.permission_task = asyncio.create_task(self.watch_permission())

    def same_origin(self):
        headers = dict(self.scope["headers"])
        try:
            origin = urlsplit(headers.get(b"origin", b"").decode("ascii"))
            host = headers.get(b"host", b"").decode("ascii")
            return origin.scheme in ("http", "https") and bool(host) and origin.netloc.lower() == host.lower()
        except (ValueError, UnicodeDecodeError):
            return False

    async def disconnect(self, close_code):
        task = getattr(self, "permission_task", None)
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        for group in getattr(self, "joined_groups", ()):
            with suppress(RedisError, OSError):
                await self.channel_layer.group_discard(group, self.channel_name)

    async def access_changed(self, event):
        if not await self.allowed():
            await self.close(code=4003)

    async def watch_permission(self):
        while True:
            await asyncio.sleep(self.permission_interval)
            if not await self.allowed():
                await self.close(code=4003)
                return

    async def receive(self, text_data=None, bytes_data=None):
        if not await self.allowed():
            await self.close(code=4003)
            return
        if not text_data or len(text_data) > 16000:
            return
        try:
            data = json.loads(text_data)
        except ValueError:
            return
        text = data.get("text") if isinstance(data, dict) else None
        if not isinstance(text, str) or not text.strip():
            return

        if not await database_sync_to_async(within_limit)("chat", self.scope["user"].pk, 20, 60):
            return
        event = await self.save_message(text.strip()[:2000])
        if not event:
            await self.close(code=4003)
            return
        try:
            await self.channel_layer.group_send(self.group_name, {"type": "chat.message", **event})
        except (RedisError, OSError):
            await self.close(code=1013)
            return
        with suppress(ConnectionInterrupted, RedisError, OSError):
            await self.notify_by_email()

    async def chat_message(self, event):
        if not await self.allowed():
            await self.close(code=4003)
            return
        if await database_sync_to_async(is_blocked)(self.scope["user"].pk, event["user_id"]):
            return
        payload = {key: value for key, value in event.items() if key != "type"}
        await self.send(text_data=json.dumps(payload, ensure_ascii=False))

    @database_sync_to_async
    def allowed(self):
        try:
            user = self.scope["user"]
            if not user.is_authenticated or not get_user_model().objects.filter(pk=user.pk, is_active=True).exists():
                return False
            session = self.scope.get("session")
            if session is not None and not Session.objects.filter(
                session_key=session.session_key, expire_date__gt=timezone.now(),
            ).exists():
                return False
            recruit = Recruit.objects.select_related("user").filter(
                pk=self.recruit_id, is_active=True, is_moderated=False, status__in=("open", "full"),
            ).first()
            return bool(recruit and can_access_chat(recruit, user))
        except DatabaseError:
            return False

    @database_sync_to_async
    def save_message(self, text):
        user = self.scope["user"]
        with transaction.atomic():
            try:
                recruit = lock_recruit(
                    Recruit.objects.filter(is_active=True, is_moderated=False, status__in=("open", "full")), pk=self.recruit_id,
                )
            except Http404:
                return None
            if not can_access_chat(recruit, user):
                return None
            room, _ = RecruitChatRoom.objects.get_or_create(recruit=recruit)
            message = RecruitChatMessage.objects.create(room=room, user=user, text=text)
        return {
            "id": message.pk,
            "username": user.username,
            "user_id": user.pk,
            "profile_image": user.get_profile_image(),
            "is_superuser": user.is_superuser,
            "text": message.text,
            "created_at": timezone.localtime(message.created_at).strftime("%Y/%m/%d %H:%M"),
        }

    @database_sync_to_async
    def notify_by_email(self):
        user = self.scope["user"]
        recruit = Recruit.objects.select_related("user").filter(
            pk=self.recruit_id, is_active=True, is_moderated=False, status__in=("open", "full")
        ).first()
        if not recruit or not can_access_chat(recruit, user):
            return
        if recruit.user_id == user.pk:
            participants = recruit.participants.filter(status="approved", user__is_active=True).exclude(
                user_id__in=blocked_ids(user.pk)
            )
            if recruit.verified_only:
                participants = participants.filter(user__verification_status="verified")
            recipients = list(participants.values_list("user_id", "user__email"))
        else:
            recipients = [(recruit.user_id, recruit.user.email)]
        muted = set(RecruitPreference.objects.filter(mute_notifications=True, user_id__in=[pk for pk, _ in recipients]).values_list("user_id", flat=True))
        emails = {
            email for recipient_id, email in recipients
            if email and recipient_id not in muted and cache.add(f"recruit-chat-email:{recruit.pk}:{recipient_id}", 1, timeout=600)
        }
        if not emails:
            return
        path = reverse("recruit_chat", kwargs={"pk": recruit.pk})
        site_url = getattr(settings, "SITE_URL", "").rstrip("/")
        body = "募集チャットに新着メッセージがあります。"
        if site_url:
            body += f"\n\n{site_url}{path}"
        EmailMessage("【SPIRYTUS】募集チャットのお知らせ", body, bcc=sorted(emails)).send(fail_silently=True)
