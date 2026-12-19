import json
import logging
import re
import time

from channels.auth import get_user
from channels.db import database_sync_to_async
from channels.exceptions import ChannelFull
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings
from django.db import DatabaseError
from django.core import signing
from django.utils.crypto import salted_hmac
from redis.asyncio import Redis
from redis.exceptions import RedisError

from .config import enabled, reconnect_seconds, unavailable_in_staging
from .eligibility import eligible_partners, has_call_access, matching_partners, validated_preferences
from .history import create_session, pause_media, record_media, settle, summary
from .matching import END_OWNED, EXTEND_CALL, LEASE, QUEUE, RELEASE, RENEW, MatchBusy, MatchStore, key, resume_call
from .models import CallPreference, CallSession
from .preferences import PURPOSES, InvalidPreferences
from .turn import development_direct_enabled

logger = logging.getLogger(__name__)
MAX_MESSAGE = 32768
CANDIDATE = re.compile(
    r"^candidate:[^\s]+ [12] (?:udp|tcp) \d{1,10} \S+ \d{1,5} typ (?:host|srflx|prflx|relay)(?: [^\r\n]+)?$",
    re.IGNORECASE,
)

CLAIM = """
if redis.call('EXISTS', KEYS[1], KEYS[2]) > 0 then return 0 end
redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
redis.call('ZREM', KEYS[3], ARGV[3])
return 1
"""

LIMIT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return count
"""


def relay_candidate(line):
    return len(line) <= 2000 and CANDIDATE.fullmatch(line) is not None and line.split()[7].lower() == "relay"


def valid_signal(data, initiator, *, relay_only=False):
    if not isinstance(data, dict):
        return False
    kind = data.get("type")
    if kind in ("offer", "answer"):
        sdp = data.get("sdp")
        if (
            (kind == "offer") != initiator or data.keys() != {"type", "sdp"}
            or not isinstance(sdp, str) or len(sdp) > 24000 or "\x00" in sdp
        ):
            return False
        lines = sdp.splitlines()
        if len(lines) < 5 or lines[0] != "v=0":
            return False
        session_header, _, _ = sdp.replace("\r\n", "\n").partition("\nm=")
        media = [line.partition(" ")[0] for line in lines if line.startswith("m=")]
        return (
            media == ["m=audio", "m=video"]
            and lines[1].startswith("o=") and lines[2].startswith("s=")
            and "\nt=" in session_header
            and (not relay_only or all(
                relay_candidate(line[2:]) for line in lines if line.startswith("a=candidate:")
            ))
        )
    if kind == "ice-candidate":
        candidate = data.get("candidate")
        if not isinstance(candidate, dict) or data.keys() != {"type", "candidate"}:
            return False
        line = candidate.get("candidate")
        index = candidate.get("sdpMLineIndex")
        mid = candidate.get("sdpMid")
        fragment = candidate.get("usernameFragment")
        return (
            candidate.keys() <= {"candidate", "sdpMLineIndex", "sdpMid", "usernameFragment"}
            and isinstance(line, str) and len(line) <= 2000 and CANDIDATE.fullmatch(line) is not None
            and (not relay_only or relay_candidate(line))
            and (index is None or (type(index) is int and 0 <= index < 16))
            and (mid is None or (isinstance(mid, str) and 0 < len(mid) <= 32))
            and (index is not None or mid is not None)
            and (fragment is None or (isinstance(fragment, str) and len(fragment) <= 256))
        )
    return (
        kind == "camera" and data.keys() == {"type", "enabled"} and type(data["enabled"]) is bool
        or kind == "restart" and not initiator and data.keys() == {"type"}
    )


class RandomCallConsumer(AsyncJsonWebsocketConsumer):
    redis = None
    claimed = False
    user_id = None
    resume_pending = False
    terminal = False

    async def connect(self):
        if unavailable_in_staging():
            await self.close(code=4403)
            return
        if not enabled() or not await self.authenticate():
            await self.close(code=4403)
            return
        redis_url = getattr(settings, "REDIS_URL", None)
        if not redis_url:
            await self.close(code=1011)
            return
        self.redis = Redis.from_url(redis_url, decode_responses=True, socket_timeout=3)
        try:
            if await self.limited("connect", 20, 60):
                await self.close(code=4429)
                return
            if self.scope.get("query_string") == b"resume=1":
                self.resume_pending = True
                await self.accept()
                return
            self.claimed = bool(await self.redis.eval(
                CLAIM, 3, self.owner, self.busy, QUEUE, self.channel_name, LEASE, self.user_id
            ))
            if not self.claimed:
                await self.accept()
                await self.send_json({"type": "error", "message": "別の画面でランダム通話を利用中です。"})
                await self.close(code=4409)
                return
            await self.accept()
            await self.send_json({"type": "connected"})
        except RedisError:
            await self.unavailable()

    def resume_claim(self, call_id):
        return [self.user_id, call_id, salted_hmac(
            "random-call-session", self.scope["session"].session_key or ""
        ).hexdigest()]

    async def resume(self, content):
        token = content.get("token")
        call_id = content.get("call_id")
        if (
            content.get("action") != "resume" or not isinstance(token, str) or len(token) > 1024
            or not isinstance(call_id, str) or not await self.authenticate()
        ):
            await self.close(code=4403)
            return
        try:
            payload = signing.loads(token, salt="random-call-resume")
        except signing.BadSignature:
            payload = None
        if payload != self.resume_claim(call_id):
            await self.close(code=4403)
            return

        async def permitted(partner):
            return (
                partner in await database_sync_to_async(eligible_partners)(self.user, [partner])
                and await CallSession.objects.filter(pk=call_id, ended_at__isnull=True).aexists()
            )

        call = await resume_call(self.redis, self.user_id, self.channel_name, call_id, permitted)
        if not call:
            await self.close(code=4403)
            return
        self.claimed = True
        self.resume_pending = False
        index = call["users"].index(self.user_id)
        await database_sync_to_async(pause_media)(call_id)
        await self.send_json({"type": "resumed", "call_id": call_id})
        await self.channel_layer.send(call["channels"][1 - index], {
            "type": "peer_resumed", "call_id": call_id,
        })

    async def peer_resumed(self, event):
        active = await self.active_call()
        if active and active[1]["id"] == event["call_id"]:
            await self.send_json({"type": "peer_resumed", "call_id": event["call_id"]})

    async def authenticate(self):
        # Re-fetch the Django session instead of using the cached socket scope.
        session = self.scope["session"]
        session._session_cache = await database_sync_to_async(session.load)()
        user = await get_user(self.scope)
        if not await database_sync_to_async(has_call_access)(user) or self.user_id not in (None, str(user.pk)):
            return False
        self.user = user
        self.user_id = str(user.pk)
        return True

    @property
    def owner(self):
        return key("owner", self.user_id)

    @property
    def busy(self):
        return key("busy", self.user_id)

    async def limited(self, action, maximum, window):
        return await self.redis.eval(LIMIT, 1, key(action, self.user_id), window) > maximum

    async def unavailable(self):
        logger.warning("random_call signaling storage unavailable")
        await self.close(code=1011)

    async def disconnect(self, code):
        if self.redis is None:
            return
        try:
            if self.claimed:
                active = await self.active_call()
                try:
                    if self.terminal or code not in (1001, 1006, 1011, 1012, 1013, 4000):
                        await self.end(active, notify_self=False)
                    elif active and await self.redis.get(self.owner) == self.channel_name:
                        await database_sync_to_async(pause_media)(active[1]["id"])
                finally:
                    await self.release(disconnect=True)
        except (RedisError, ChannelFull, DatabaseError):
            logger.warning("random_call disconnect cleanup deferred to leases")
        finally:
            await self.redis.aclose()

    async def release(self, disconnect=False):
        await self.redis.eval(
            RELEASE, 4, self.owner, QUEUE, key("filters", self.user_id), key("scan", self.user_id),
            self.channel_name, self.user_id, int(disconnect)
        )

    async def receive(self, text_data=None, bytes_data=None, **kwargs):
        if not text_data or bytes_data is not None or len(text_data.encode()) > MAX_MESSAGE:
            await self.close(code=1009)
            return
        try:
            content = json.loads(text_data)
        except (ValueError, RecursionError):
            await self.close(code=1007)
            return
        if not isinstance(content, dict):
            await self.close(code=1007)
            return
        try:
            if self.claimed:
                await self.receive_json(content)
            elif self.resume_pending:
                await self.resume(content)
        except (RedisError, ChannelFull, DatabaseError):
            await self.unavailable()

    async def active_call(self):
        raw = await self.redis.get(self.busy)
        if raw:
            call = json.loads(raw)
            if self.channel_name in call["channels"]:
                return raw, call

    async def receive_json(self, content, **kwargs):
        if await self.limited("messages", 250, 10):
            await self.close(code=4429)
            return
        if not enabled() or not await self.authenticate():
            self.terminal = True
            await self.close(code=4403)
            return
        if not await self.redis.eval(
            RENEW, 2, self.owner, key("presence", self.user_id),
            self.channel_name, 10, reconnect_seconds()
        ):
            await self.close(code=4000)
            return
        action = content.get("action")
        if action == "find" and content.keys() <= {"action", "filters", "relax", "search_id"}:
            if not await self.limited("find", 12, 60):
                search_id = content.get("search_id", "")
                if isinstance(search_id, str) and (not search_id or re.fullmatch(r"[0-9a-f-]{36}", search_id)):
                    await self.find(content.get("filters", {}), content.get("relax") is True, search_id)
            else:
                await self.send_json({"type": "error", "message": "少し待ってからお試しください。"})
            return
        active = await self.active_call()
        if action == "cancel" and content.keys() == {"action"}:
            await self.release()
            await self.end(await self.active_call())
            await self.send_json({"type": "cancelled"})
            return
        if action == "ping" and content.keys() == {"action", "call_id", "ready"}:
            health = await self.check_pair(active) if active else None
            call_id = active[1]["id"] if health else None
            ready, seconds = False, 0
            if call_id and content["call_id"] is None:
                await self.call_matched({"call_id": call_id})
            if call_id and content["call_id"] == call_id and type(content["ready"]) is bool:
                index = active[1]["channels"].index(self.channel_name)
                partner_busy = key("busy", active[1]["users"][1 - index])
                if await self.redis.eval(EXTEND_CALL, 2, self.busy, partner_busy, active[0], reconnect_seconds() + 15):
                    ready, seconds = await database_sync_to_async(record_media)(
                        call_id, index, content["ready"] and health == "live"
                    )
            await self.send_json({
                "type": "pong", "call_id": call_id, "requested_id": content["call_id"],
                "ready": ready, "seconds": seconds, "paused": health == "paused",
                "waiting": not active and await self.redis.zscore(QUEUE, self.user_id) is not None,
            })
            return
        if not active or content.get("call_id") != active[1]["id"]:
            return
        if action == "leave" and content.keys() == {"action", "call_id"}:
            await self.end(active)
        elif action == "signal" and content.keys() == {"action", "call_id", "data"}:
            _, call = active
            index = call["channels"].index(self.channel_name)
            allowed = valid_signal(
                content["data"], index == 0, relay_only=not development_direct_enabled()
            )
            if allowed and await self.check_pair(active) == "live":
                await self.channel_layer.send(call["channels"][1 - index], {
                    "type": "call_signal", "call_id": call["id"],
                    "sender": self.channel_name, "data": content["data"],
                })

    async def find(self, raw, manual_relax, search_id):
        if await self.active_call():
            return
        try:
            preferences = await database_sync_to_async(validated_preferences)(self.user, raw)
        except InvalidPreferences as error:
            await self.release()
            await self.send_json({"type": "error", "message": str(error)})
            return
        if getattr(self, "saved_filters", None) != preferences:
            await CallPreference.objects.aupdate_or_create(user=self.user, defaults={"filters": preferences})
            self.saved_filters = preferences

        async def eligible(effective, candidates):
            return await database_sync_to_async(matching_partners)(self.user.pk, effective, candidates)

        try:
            call, loosened = await MatchStore(self.redis).find(
                self.user_id, self.channel_name, eligible, preferences, manual_relax, search_id
            )
        except MatchBusy:
            await self.send_json({"type": "error", "message": "混み合っています。もう一度お試しください。"})
            return
        if call:
            partner = call["users"][1]
            first, second = call["criteria"]
            if partner not in await eligible(first, {partner: second}):
                await self.end(await self.active_call(), reason="connection_lost")
                return
            await database_sync_to_async(create_session)(call)
            logger.info("random_call matched")
            await self.channel_layer.send(call["channels"][1], {"type": "call_matched", "call_id": call["id"]})
            await self.call_matched({"call_id": call["id"]})
        else:
            await self.send_json({"type": "waiting", "relaxed": loosened})

    async def check_pair(self, active):
        raw, call = active
        index = call["channels"].index(self.channel_name)
        partner = call["users"][1 - index]
        if time.time() >= call["expires_at"]:
            await self.end(active, reason="time_limit")
            return False
        peer_channel = call["channels"][1 - index]
        if partner not in await database_sync_to_async(eligible_partners)(self.user, [partner]):
            await self.end(active, reason="connection_lost")
            return None
        peer_busy = await self.redis.get(key("busy", partner))
        if peer_busy == raw and await self.redis.get(key("presence", partner)) == peer_channel:
            return "live" if await self.redis.get(key("owner", partner)) == peer_channel else "paused"
        if (await self.active_call() or (None,))[0] != raw:
            return "paused" if await self.active_call() else None
        await self.end(active, reason="connection_lost")
        return None

    async def call_matched(self, event):
        if not await self.authenticate():
            await self.close(code=4403)
            return
        active = await self.active_call()
        if (
            active and active[1]["id"] == event["call_id"] and await self.check_pair(active)
            and await CallSession.objects.filter(pk=event["call_id"], ended_at__isnull=True).aexists()
        ):
            _, call = active
            index = call["channels"].index(self.channel_name)
            partner = await database_sync_to_async(self.partner_profile)(
                self.user, call["users"][1 - index], all(call.get("sharing", [])) and bool(call.get("sharing"))
            )
            await self.send_json({
                "type": "matched", "partner": partner, "call_id": call["id"], "is_initiator": index == 0,
                "purpose": PURPOSES.get(call.get("purpose"), ""),
                "search_id": call.get("searches", ["", ""])[index],
                "relaxed": call.get("relaxed", [False, False])[index],
                "resume_token": signing.dumps(self.resume_claim(call["id"]), salt="random-call-resume"),
            })

    @staticmethod
    def partner_profile(own, user_id, share_job):
        from django.contrib.auth import get_user_model
        from accounts.models import ProfileTag

        user = get_user_model().objects.filter(pk=user_id, is_active=True).select_related(
            "profile__job__category"
        ).first()
        if user is None:
            return {}
        own_tags = ProfileTag.objects.filter(
            profile__user=own, profile__show_tags=True, level__in=(1, 2, 3),
        ).values("tag_id")
        common = list(ProfileTag.objects.filter(
            profile__user=user, profile__show_tags=True, tag_id__in=own_tags, level__in=(1, 2, 3),
        )
                      .order_by("tag__name").values_list("tag__name", flat=True)[:5])
        own_job = getattr(getattr(own, "profile", None), "job", None) if share_job else None
        job = getattr(getattr(user, "profile", None), "job", None)
        category = job.category.name if own_job and job and own_job.category_id == job.category_id else ""
        return {
            "tags": common, "category": category,
            "name": user.get_short_name() or user.username,
            "avatar": user.get_profile_image(),
        }

    async def call_signal(self, event):
        if not await self.authenticate():
            await self.close(code=4403)
            return
        active = await self.active_call()
        if active and active[1]["id"] == event["call_id"]:
            _, call = active
            index = call["channels"].index(self.channel_name)
            if event["sender"] == call["channels"][1 - index] and await self.check_pair(active) == "live":
                await self.send_json({
                    "type": "signal", "call_id": call["id"], "data": event["data"],
                })

    async def end(self, active, notify_self=True, reason="ended"):
        if not active:
            return
        raw, call = active
        index = call["channels"].index(self.channel_name)
        if await self.redis.eval(
            END_OWNED, 3, self.busy, key("busy", call["users"][1 - index]), self.owner, raw, self.channel_name
        ):
            await database_sync_to_async(settle)(call["id"], reason)
            logger.info("random_call ended reason=%s", reason)
            event = {"type": "call_ended", "call_id": call["id"], "reason": reason}
            if notify_self:
                await self.call_ended({**event, "mine": True})
            await self.channel_layer.send(call["channels"][1 - index], event)

    async def call_ended(self, event):
        await self.send_json({
            "type": "left" if event.get("mine") else "partner_left",
            "call_id": event["call_id"], "reason": event["reason"],
            **await database_sync_to_async(summary)(event["call_id"], int(self.user_id)),
        })
