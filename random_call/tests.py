import asyncio
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import date, timedelta
from unittest import mock

from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.db import connection, connections
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from redis.asyncio import Redis

from .consumers import CLAIM, valid_signal
from .eligibility import eligible_partners, matching_partners, validated_preferences
from .history import record_media, settle
from .matching import QUEUE, MatchStore, effective_filters, key
from .models import CallPreference, CallReport, CallSession, CallSpiritGrant
from .turn import configuration, turn_ttl
from .preferences import InvalidPreferences, Traits, mutual, normalize
from accounts.models import Job, JobCategory, Profile, ProfileTag, Tag, TagCategory
from videos.models import RecruitBlock


REDIS_SOCKET = os.environ.get("RANDOM_CALL_TEST_REDIS_SOCKET")
REDIS_URL = f"unix://{REDIS_SOCKET}" if REDIS_SOCKET else ""
OFFER = {
    "type": "offer",
    "sdp": "v=0\r\no=- 0 0 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\n"
           "m=audio 9 UDP/TLS/RTP/SAVPF 111\r\nm=video 9 UDP/TLS/RTP/SAVPF 96\r\n",
}


class ProtocolTests(SimpleTestCase):
    def test_waiting_relative_filters_require_a_current_profile_value(self):
        other = Traits("F", 30, job=1, category=2, industry=3, tags=frozenset({4}))
        peer = normalize({"share_job": True})
        for explicit, flag, value in (
            ("jobs", "same_job", 1), ("categories", "same_category", 2),
            ("industries", "same_industry", 3), ("tags", "shared_tags", 4),
        ):
            with self.subTest(flag=flag):
                criteria = normalize({explicit: [value], flag: True}, check_catalog=False)
                self.assertFalse(mutual(criteria, peer, Traits("M", 30), other))
                self.assertTrue(mutual(criteria, peer, other, other))

    def test_symmetric_gender_matrix(self):
        for first in "MFO":
            for second in "MFO":
                for wanted_a in ("", "M", "F"):
                    for wanted_b in ("", "M", "F"):
                        with self.subTest(first=first, second=second, a=wanted_a, b=wanted_b):
                            a = normalize({"gender": wanted_a})
                            b = normalize({"gender": wanted_b})
                            own, other = Traits(first, 30), Traits(second, 30)
                            expected = (not wanted_a or wanted_a == second) and (not wanted_b or wanted_b == first)
                            self.assertEqual(mutual(a, b, own, other), expected)
                            self.assertEqual(mutual(b, a, other, own), expected)

    @override_settings(RANDOM_CALL_RELAX_SECONDS=30)
    def test_relaxation_requires_consent_and_time_and_keeps_safety_filters(self):
        filters = normalize({
            "jobs": [1], "shared_tags": True, "gender": "F", "age": "25-34", "purpose": "chat",
        }, check_catalog=False)
        for elapsed, manual, auto, allowed in [
            (29, True, False, False), (30, False, False, False),
            (30, True, False, True), (30, False, True, True),
        ]:
            effective, changed = effective_filters({
                "filters": {**filters, "auto_relax": auto}, "manual": manual,
            }, 100, 100 + elapsed)
            self.assertEqual(changed, allowed)
            self.assertEqual(effective["jobs"], [] if allowed else [1])
            self.assertEqual((effective["gender"], effective["age"], effective["purpose"]), ("F", "25-34", "chat"))

    def test_signal_roles_and_shapes(self):
        offer = OFFER
        self.assertTrue(valid_signal(offer, True))
        self.assertFalse(valid_signal(offer, False))
        self.assertFalse(valid_signal({"type": "offer", "sdp": 1}, True))
        self.assertFalse(valid_signal({**offer, "user_id": 5}, True))
        self.assertFalse(valid_signal({"type": "ice-candidate", "candidate": []}, False))
        candidate = {"type": "ice-candidate", "candidate": {
            "candidate": "candidate:1 1 UDP 1 example.local 1234 typ host", "sdpMid": "0",
        }}
        self.assertTrue(valid_signal(candidate, False))
        self.assertFalse(valid_signal(candidate, False, relay_only=True))
        candidate["candidate"]["candidate"] = "candidate:1 1 UDP 1 192.0.2.1 1234 typ relay"
        self.assertTrue(valid_signal(candidate, False, relay_only=True))



    @override_settings(DEBUG=False)
    def test_turn_fails_closed_without_a_server_key(self):
        with mock.patch.dict(os.environ, {"RANDOM_CALL_DEV_DIRECT": "1"}, clear=True):
            with self.assertRaises(ValueError):
                configuration()

    def test_turn_returns_only_short_lived_relay_settings(self):
        result = {"iceServers": [
            {"urls": ["stun:stun.cloudflare.com:3478"]},
            {"urls": ["turn:turn.cloudflare.com:53?transport=udp",
                      "turns:turn.cloudflare.com:443?transport=tcp"],
             "username": "short-user", "credential": "short-secret"},
        ]}
        with mock.patch.dict(os.environ, {"CLOUDFLARE_TURN_KEY_ID": "key",
                                          "CLOUDFLARE_TURN_API_TOKEN": "server-only"}):
            with mock.patch("random_call.turn.urlopen") as opener:
                opener.return_value.__enter__.return_value.read.return_value = json.dumps(result).encode()
                config = configuration()
                request = opener.call_args.args[0]
                self.assertEqual(json.loads(request.data), {"ttl": turn_ttl()})
                self.assertEqual(config["iceTransportPolicy"], "relay")
                self.assertEqual(config["iceServers"][0]["urls"], ["turns:turn.cloudflare.com:443?transport=tcp"])
                self.assertNotIn("server-only", json.dumps(config))


def member(name, gender, active=True):
    user = get_user_model().objects.create_user(
        name, gender=gender, is_active=active, agreed_terms_at=timezone.now(), birth_date=date(1997, 1, 1),
    )
    Profile.objects.update_or_create(user=user, defaults={"profile_image": "profiles/test.jpg"})
    return user


@mock.patch.dict(os.environ, {"DJANGO_ENV": "development", "SPIRYTUS_LOCAL_PREVIEW": "1"})
class DatabaseTests(TestCase):
    def setUp(self):
        self.first = member("first", "M")
        self.second = member("second", "O")
        self.third = member("third", "F")
        self.call = self.new_call()

    def new_call(self):
        return CallSession.objects.create(id=uuid.uuid4(), caller=self.first, callee=self.second)

    def test_live_profile_attributes_and_privacy(self):
        work = JobCategory.objects.create(name="建設")
        jobs = [Job.objects.create(name=name, category=work) for name in ("設計", "施工")]
        tag_category = TagCategory.objects.create(name="趣味")
        tags = [Tag.objects.create(name=name, category=tag_category) for name in ("映画", "音楽")]
        for user in (self.first, self.second):
            Profile.objects.filter(user=user).update(job=jobs[0], show_age=True)
            ProfileTag.objects.create(profile=user.profile, tag=tags[0])
        default = normalize({})
        candidate = str(self.second.pk)
        for raw in (
            {}, {"jobs": [jobs[0].pk]}, {"jobs": [job.pk for job in jobs]},
            {"tags": [tags[0].pk]}, {"tags": [tag.pk for tag in tags]},
            {"shared_tags": True}, {"same_job": True}, {"same_category": True},
            {"jobs": [jobs[0].pk], "tags": [tags[0].pk], "age": "25-34", "purpose": "chat"},
        ):
            own = normalize(raw)
            self.assertEqual(matching_partners(self.first.pk, own, {
                candidate: {**default, "share_job": True},
            }), {candidate})
        restricted = normalize({"jobs": [jobs[0].pk], "tags": [tags[0].pk]})
        self.assertFalse(matching_partners(self.first.pk, restricted, {candidate: default}))
        self.assertFalse(matching_partners(self.first.pk, default, {candidate: normalize({"gender": "F"})}))
        ProfileTag.objects.filter(profile__user=self.second).delete()
        self.assertFalse(matching_partners(self.first.pk, restricted, {candidate: {**default, "share_job": True}}))
        self.assertFalse(matching_partners(self.first.pk, normalize({"jobs": [jobs[0].pk]}), {
            str(self.third.pk): {**default, "share_job": True},
        }))
        self.second.birth_date = date(2015, 1, 1)
        self.second.save(update_fields=["birth_date"])
        self.assertFalse(matching_partners(self.first.pk, default, {candidate: default}))
        with self.assertRaises(InvalidPreferences):
            normalize({"jobs": [999999]})
        with self.assertRaises(InvalidPreferences):
            validated_preferences(self.third, {"same_job": True})

    def test_preferences_are_restored_and_reset_per_user(self):
        preferences = normalize({"gender": "F"})
        CallPreference.objects.create(user=self.first, filters=preferences)
        CallPreference.objects.create(user=self.second, filters=normalize({"gender": "M"}))
        self.client.force_login(self.first)
        response = self.client.get(reverse("random_call:index"))
        self.assertEqual(response.context["saved_filters"], preferences)
        self.assertEqual(self.client.post(reverse("random_call:reset_preferences")).status_code, 200)
        self.assertFalse(CallPreference.objects.filter(user=self.first).exists())
        self.assertTrue(CallPreference.objects.filter(user=self.second).exists())

    def test_inactive_blocked_and_self_are_not_eligible(self):
        candidates = [str(user.pk) for user in (self.first, self.second, self.third)]
        self.assertEqual(set(eligible_partners(self.first, candidates)), set(candidates[1:]))
        RecruitBlock.objects.create(blocker=self.second, blocked=self.first)
        self.third.is_active = False
        self.third.save()
        self.assertEqual(set(eligible_partners(self.first, candidates)), set())
        self.assertEqual(set(eligible_partners(self.second, [str(self.first.pk)])), set())

    def test_server_clock_pair_confirmation_and_interruption(self):
        start = timezone.now()
        with mock.patch("random_call.history.timezone.now") as now:
            now.return_value = start
            self.assertEqual(record_media(self.call.pk, 0, True), (False, 0))
            self.assertEqual(record_media(self.call.pk, 1, True), (True, 0))
            now.return_value = start + timedelta(seconds=5)
            self.assertEqual(record_media(self.call.pk, 0, True), (True, 5))
            self.assertEqual(record_media(self.call.pk, 1, False), (False, 5))
            now.return_value = start + timedelta(seconds=120)
            self.assertEqual(record_media(self.call.pk, 0, True), (False, 5))
            self.assertEqual(record_media(self.call.pk, 1, True), (True, 5))
        settle(self.call.pk, "ended")
        self.assertFalse(CallSpiritGrant.objects.exists())

    @override_settings(RANDOM_CALL_SPIRIT_SECONDS=60, RANDOM_CALL_SPIRIT_AMOUNT=1, RANDOM_CALL_SPIRIT_DAILY_CAP=3)
    def test_awards_both_once_and_caps_daily_total(self):
        self.call.connected_ms = 120000
        self.call.save()
        settle(self.call.pk, "ended")
        settle(self.call.pk, "worker_timeout")
        self.assertEqual(list(self.call.grants.values_list("amount", flat=True)), [2, 2])
        second = self.new_call()
        second.connected_ms = 120000
        second.save()
        settle(second.pk, "connection_lost")
        self.assertEqual(list(second.grants.values_list("amount", flat=True)), [1, 1])

    @override_settings(ALLOWED_HOSTS=["staging.example"], SECURE_SSL_REDIRECT=False)
    def test_call_page_adds_only_the_configured_origin_to_csp(self):
        self.client.force_login(self.first)
        with mock.patch.dict(os.environ, {"RANDOM_CALL_ALLOWED_ORIGINS": "https://staging.example"}):
            response = self.client.get(reverse("random_call:index"), HTTP_HOST="staging.example", secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("wss://staging.example", response["Content-Security-Policy"])
        self.assertNotIn(b'pwa-install-popup', response.content)

    def test_test_account_gate_applies_to_page_turn_and_matching(self):
        self.client.force_login(self.first)
        with mock.patch.dict(os.environ, {"RANDOM_CALL_TEST_USER_IDS": str(self.second.pk)}):
            self.assertEqual(self.client.get(reverse("random_call:index")).status_code, 403)
            self.assertEqual(self.client.post(reverse("random_call:turn", args=[self.call.pk])).status_code, 403)
            self.assertEqual(set(eligible_partners(self.second, [str(self.first.pk)])), set())

    def test_render_preview_restricts_legacy_call_to_staff(self):
        self.client.force_login(self.first)
        with mock.patch.dict(os.environ, {
            "RENDER": "true",
            "RANDOM_CALL_ENABLED": "1",
            "RANDOM_CALL_TEST_USER_IDS": str(self.second.pk),
        }):
            self.assertEqual(self.client.get(reverse("random_call:index")).status_code, 404)
            self.assertEqual(self.client.get(reverse("random_call:test")).status_code, 404)
            self.assertEqual(self.client.post(reverse("random_call:turn", args=[self.call.pk])).status_code, 404)
            self.first.is_staff = True
            self.first.save(update_fields=["is_staff"])
            self.assertTemplateUsed(self.client.get(reverse("random_call:index")), "random_call/legacy.html")
            self.assertTemplateUsed(self.client.get(reverse("random_call:test")), "random_call/test.html")
            self.assertEqual(self.client.post(reverse("random_call:turn", args=[self.call.pk])).status_code, 403)
            self.client.force_login(self.second)
            self.assertTemplateUsed(self.client.get(reverse("random_call:index")), "random_call/index.html")

    @override_settings(REDIS_URL="")
    def test_finalize_repeatedly_awards_once_on_settlement_day(self):
        ended = timezone.now()
        yesterday = ended - timedelta(days=1)
        CallSession.objects.filter(pk=self.call.pk).update(
            created_at=yesterday, updated_at=yesterday, connected_ms=60000
        )
        call_command("finalize_random_calls")
        call_command("finalize_random_calls")
        self.call.refresh_from_db()
        self.assertEqual(self.call.end_reason, "worker_timeout")
        self.assertCountEqual(self.call.grants.values_list("amount", "day"), [
            (1, timezone.localdate(ended)), (1, timezone.localdate(ended)),
        ])

    def test_report_admin_review_persists_and_nonstaff_are_denied(self):
        report = CallReport.objects.create(
            session=self.call, reporter=self.first, target=self.second, reason="threat"
        )
        url = reverse("admin:random_call_callreport_change", args=[report.pk])
        self.client.force_login(self.second)
        self.assertEqual(self.client.get(url).status_code, 302)
        admin = get_user_model().objects.create_superuser("report-auditor", is_active=True)
        self.client.force_login(admin)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, {"reviewed": "on", "_save": "Save"}).status_code, 302)
        report.refresh_from_db()
        self.assertTrue(report.reviewed)

    def test_safety_and_turn_reject_nonparticipants(self):
        urls = {action: reverse(f"random_call:{action}", args=[self.call.pk]) for action in ("safety", "turn")}
        self.assertEqual(self.client.post(urls["turn"]).status_code, 403)
        self.client.force_login(self.third)
        self.assertEqual(self.client.post(urls["turn"]).status_code, 403)
        self.assertEqual(self.client.post(urls["safety"], {"action": "block"}).status_code, 403)
        self.client.force_login(self.first)
        for _ in range(2):
            self.assertEqual(self.client.post(urls["safety"], {"action": "report", "reason": "threat"}).status_code, 200)
        self.assertEqual(CallReport.objects.get().target, self.second)
        self.assertEqual(self.client.post(urls["safety"], {"action": "like"}).status_code, 403)
        settle(self.call.pk, "ended")
        for _ in range(2):
            self.assertEqual(self.client.post(urls["safety"], {"action": "like"}).json()["status"], "liked")
        self.second.refresh_from_db()
        self.assertEqual(self.second.received_likes_count, 1)
        self.assertEqual(self.client.post(urls["safety"], {"action": "block"}).status_code, 200)
        self.assertTrue(RecruitBlock.objects.filter(blocker=self.first, blocked=self.second).exists())


@override_settings(SESSION_ENGINE="django.contrib.sessions.backends.db", SECURE_SSL_REDIRECT=False)
@mock.patch.dict(os.environ, {"DJANGO_ENV": "development", "SPIRYTUS_LOCAL_PREVIEW": "1"})
class SocketTests(TransactionTestCase):
    def setUp(self):
        if not REDIS_URL:
            self.skipTest("Start an isolated Redis and set RANDOM_CALL_TEST_REDIS_SOCKET.")
        if not REDIS_SOCKET.startswith(("/tmp/", "/private/tmp/")):
            self.fail("Use an isolated Unix socket in /tmp.")
        self.config = override_settings(REDIS_URL=REDIS_URL, CHANNEL_LAYERS={
            "default": {"BACKEND": "channels_redis.core.RedisChannelLayer",
                        "CONFIG": {"hosts": [REDIS_URL], "prefix": "random-call-integration"}},
        })
        self.config.enable()
        self.addCleanup(self.config.disable)
        self.cookies = {}
        for name, gender, active in [("a", "M", True), ("b", "O", True), ("c", "F", True), ("d", "M", False)]:
            user = member(name, gender, active)
            self.client.force_login(user)
            self.cookies[name] = f"{settings.SESSION_COOKIE_NAME}={self.client.cookies[settings.SESSION_COOKIE_NAME].value}".encode()
            # Keep separate valid sessions for each socket identity.
            self.client.cookies.clear()

    def socket(self, name=None, origin=b"https://the-spirytus-sns.com"):
        from myproject.asgi import application

        headers = [(b"origin", origin)]
        if name:
            headers.append((b"cookie", self.cookies[name]))
        return WebsocketCommunicator(application, "/ws/random-call/filtered/", headers=headers)

    async def test_auth_origin_duplicate_and_signal_isolation(self):
        for ws in (self.socket(), self.socket("d"), self.socket("a", b"https://other.example")):
            self.assertFalse((await ws.connect())[0])
            await ws.disconnect()

        first, second, third, duplicate = [self.socket(name) for name in ("a", "b", "c", "a")]
        for ws in (first, second, third):
            self.assertTrue((await ws.connect())[0])
            self.assertEqual((await ws.receive_json_from())["type"], "connected")
        self.assertTrue((await duplicate.connect())[0])
        self.assertEqual((await duplicate.receive_json_from())["type"], "error")
        await duplicate.disconnect()
        await first.send_json_to({"action": "find", "gender": "F"})
        self.assertTrue(await first.receive_nothing(timeout=.1))
        await first.send_json_to({"action": "find"})
        self.assertEqual((await first.receive_json_from())["type"], "waiting")
        await second.send_json_to({"action": "find"})
        first_call, second_call = await asyncio.gather(first.receive_json_from(), second.receive_json_from())
        call_id = first_call["call_id"]
        self.assertEqual(second_call["call_id"], call_id)
        self.assertTrue(second_call["is_initiator"])
        signal = {"action": "signal", "call_id": call_id, "data": OFFER}
        await third.send_json_to(signal)
        await second.send_json_to({**signal, "call_id": "forged"})
        self.assertTrue(await first.receive_nothing(timeout=.15))
        await second.send_json_to(signal)
        self.assertEqual((await first.receive_json_from())["data"], signal["data"])
        await first.send_json_to({"action": "leave", "call_id": call_id})
        self.assertEqual((await first.receive_json_from())["type"], "left")
        self.assertEqual((await second.receive_json_from())["type"], "partner_left")
        await second.send_json_to(signal)
        self.assertTrue(await first.receive_nothing(timeout=.15))
        await first.send_json_to({"action": "find"})
        self.assertEqual((await first.receive_json_from())["type"], "waiting")
        await first.send_json_to({"action": "cancel"})
        self.assertEqual((await first.receive_json_from())["type"], "cancelled")
        await asyncio.gather(*(ws.disconnect() for ws in (first, second, third)))

    async def test_resume_rebinds_and_stale_disconnect_cannot_end_call(self):
        first, second = self.socket("a"), self.socket("b")
        for socket in (first, second):
            self.assertTrue((await socket.connect())[0])
            await socket.receive_json_from()
        await first.send_json_to({"action": "find"})
        await first.receive_json_from()
        await second.send_json_to({"action": "find"})
        first_match = await first.receive_json_from()
        await second.receive_json_from()
        call_id = first_match["call_id"]
        resume_message = {"action": "resume", "call_id": call_id, "token": first_match["resume_token"]}

        replacement = self.socket("a")
        replacement.scope["query_string"] = b"resume=1"
        self.assertTrue((await replacement.connect())[0])
        await replacement.send_json_to(resume_message)
        self.assertEqual((await replacement.receive_json_from())["type"], "resumed")
        self.assertEqual((await second.receive_json_from())["type"], "peer_resumed")
        await first.disconnect(code=1000)
        await replacement.send_json_to({"action": "ping", "call_id": call_id, "ready": True})
        self.assertEqual((await replacement.receive_json_from())["call_id"], call_id)

        await replacement.disconnect(code=1006)
        await second.send_json_to({"action": "ping", "call_id": call_id, "ready": True})
        paused = await second.receive_json_from()
        self.assertEqual(paused["call_id"], call_id)
        self.assertTrue(paused["paused"])
        self.assertFalse(paused["ready"])
        await second.send_json_to({"action": "leave", "call_id": call_id})
        self.assertEqual((await second.receive_json_from())["type"], "left")

        rejected = self.socket("a")
        rejected.scope["query_string"] = b"resume=1"
        self.assertTrue((await rejected.connect())[0])
        await rejected.send_json_to(resume_message)
        self.assertEqual((await rejected.receive_output())["code"], 4403)
        await rejected.disconnect()
        await second.disconnect()

    async def test_waiting_filter_update_replaces_old_conditions(self):
        await Profile.objects.filter(user__username__in=("a", "b")).aupdate(show_gender=True)
        await get_user_model().objects.filter(username="b").aupdate(gender="M")
        first, second = self.socket("a"), self.socket("b")
        for socket in (first, second):
            self.assertTrue((await socket.connect())[0])
            await socket.receive_json_from()
        await first.send_json_to({"action": "find", "filters": {"gender": "F"}})
        self.assertEqual((await first.receive_json_from())["type"], "waiting")
        await second.send_json_to({"action": "find", "filters": {"gender": "M"}})
        self.assertEqual((await second.receive_json_from())["type"], "waiting")
        self.assertTrue(await first.receive_nothing(timeout=.1))
        await first.send_json_to({"action": "find", "filters": {"gender": "M"}})
        matches = await asyncio.gather(first.receive_json_from(), second.receive_json_from())
        self.assertEqual([item["type"] for item in matches], ["matched", "matched"])
        self.assertEqual(matches[0]["call_id"], matches[1]["call_id"])
        for match in matches:
            self.assertEqual(set(match["partner"]), {"name", "avatar", "tags", "category"})
        await first.disconnect()
        await second.disconnect()

    async def test_logout_during_waiting_closes_and_releases(self):
        socket = self.socket("a")
        self.assertTrue((await socket.connect())[0])
        self.assertEqual((await socket.receive_json_from())["type"], "connected")
        await socket.send_json_to({"action": "find"})
        self.assertEqual((await socket.receive_json_from())["type"], "waiting")
        session_key = self.cookies["a"].split(b"=", 1)[1].decode()
        await database_sync_to_async(Session.objects.filter(session_key=session_key).delete)()
        await socket.send_json_to({"action": "ping", "call_id": None, "ready": False})
        self.assertEqual((await socket.receive_output())["code"], 4403)
        await socket.disconnect()
        other = self.socket("b")
        self.assertTrue((await other.connect())[0])
        await other.receive_json_from()
        await other.send_json_to({"action": "find"})
        self.assertEqual((await other.receive_json_from())["type"], "waiting")
        await other.disconnect()

    async def test_atomic_concurrent_matching_and_stale_pruning(self):
        # Each reservation uses an independent Redis client, as with multiple workers.
        clients = [Redis.from_url(REDIS_URL, decode_responses=True) for _ in range(8)]
        users = [f"concurrent-{index}" for index in range(len(clients))]
        try:
            await clients[0].zadd(QUEUE, {"stale-user": 0})
            for user, client in zip(users, clients):
                self.assertEqual(await client.eval(CLAIM, 3, key("owner", user), key("busy", user), QUEUE, user, 30, user), 1)

            async def eligible(effective, waiting):
                await asyncio.sleep(.005)
                return set(waiting)

            calls = await asyncio.gather(*(
                MatchStore(client).find(user, user, eligible, normalize({}))
                for user, client in zip(users, clients)
            ))
            participants = [participant for call, _ in calls if call for participant in call["users"]]
            self.assertCountEqual(participants, users)
            self.assertEqual(await clients[0].zcard(QUEUE), 0)
        finally:
            await clients[0].delete(*(key(kind, user) for user in users for kind in ("owner", "busy", "last")))
            await asyncio.gather(*(client.aclose() for client in clients))


@override_settings(RANDOM_CALL_SPIRIT_SECONDS=60, RANDOM_CALL_SPIRIT_AMOUNT=1, RANDOM_CALL_SPIRIT_DAILY_CAP=3)
class ConcurrentSettlementTests(TransactionTestCase):
    def test_concurrent_duplicate_and_daily_cap(self):
        if connection.vendor != "postgresql":
            self.skipTest("Requires PostgreSQL row locks.")
        first, second = member("concurrent-a", "O"), member("concurrent-b", "O")
        calls = [
            CallSession.objects.create(
                id=uuid.uuid4(), caller=first, callee=second, connected_ms=120000,
            )
            for _ in range(2)
        ]
        barrier = Barrier(3, timeout=5)

        def finish(call_id):
            try:
                barrier.wait()
                settle(call_id, "ended")
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=3) as executor:
            outcomes = [executor.submit(finish, call.pk) for call in (*calls, calls[0])]
            for outcome in outcomes:
                outcome.result(timeout=10)
        for user in (first, second):
            grants = CallSpiritGrant.objects.filter(user=user).values_list("amount", flat=True)
            self.assertCountEqual(grants, [1, 2])
