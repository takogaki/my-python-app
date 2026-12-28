import asyncio
from io import BytesIO, StringIO
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from PIL import Image
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile, ProfileTag, Tag, TagCategory
from advertisements.models import Advertisement
from notifications.models import Notification

from .consumers import RecruitChatConsumer
from .models import PostVideo, Recruit, RecruitBlock, RecruitChatMessage, RecruitChatRoom, RecruitParticipant, RecruitReport
from .routing import websocket_urlpatterns
from .recruit_safety import clean_recruit_image


PLACE = "非公開施設・待ち合わせ限定"
LATITUDE = 35.712345
LONGITUDE = 139.912345


def make_user(username):
    user = get_user_model().objects.create_user(
        username=username, email=f"{username}@example.test", password="test-password",
        is_active=True, agreed_terms_at=timezone.now(),
    )
    Profile.objects.update_or_create(user=user, defaults={"profile_image": "profiles/person.jpg"})
    return user


def make_recruit(owner, **kwargs):
    values = {
        "user": owner, "category": "cafe", "title": "地域の交流会", "prefecture": "東京都",
        "place": PLACE, "latitude": LATITUDE, "longitude": LONGITUDE, "meeting_release": "approval",
        "start_time": timezone.now() + timedelta(days=2), "end_time": timezone.now() + timedelta(days=3),
    }
    return Recruit.objects.create(**(values | kwargs))


@override_settings(RECRUIT_SHARE_MEETING_DETAILS=True)
class RecruitmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user("owner")
        cls.applicant = make_user("applicant")
        cls.visitor = make_user("visitor")
        cls.recruit = make_recruit(cls.owner)

    def setUp(self):
        cache.clear()

    def url(self, name, pk=None):
        return reverse(name, kwargs={"pk": self.recruit.pk if pk is None else pk})

    def assert_no_private_data(self, response):
        self.assertNotContains(response, PLACE, status_code=response.status_code)
        self.assertNotContains(response, str(LATITUDE), status_code=response.status_code)
        self.assertNotContains(response, str(LONGITUDE), status_code=response.status_code)
        self.assertNotContains(response, "www.google.com/maps", status_code=response.status_code)

    def test_location_access_by_account_and_application_status(self):
        meeting = self.url("recruit_meeting")
        detail = self.url("recruit_detail")
        response = self.client.get(detail)
        self.assertEqual(response.status_code, 302)
        self.assert_no_private_data(response)
        self.client.force_login(self.visitor)
        response = self.client.get(detail)
        self.assertContains(response, "東京都")
        self.assert_no_private_data(response)
        for user in (None, self.visitor):
            if user:
                self.client.force_login(user)
            response = self.client.get(meeting)
            self.assertEqual(response.status_code, 404)
            self.assertIn("no-store", response.headers["Cache-Control"])
            self.assert_no_private_data(response)

        self.client.force_login(self.applicant)
        participant = RecruitParticipant.objects.create(recruit=self.recruit, user=self.applicant)
        for status in ("pending", "approved", "rejected", "cancelled"):
            with self.subTest(status=status):
                participant.status = status
                participant.save(update_fields=["status"])
                self.assert_no_private_data(self.client.get(detail))
                response = self.client.get(meeting)
                if status == "approved":
                    self.assertContains(response, PLACE)
                    self.assertContains(response, str(LATITUDE))
                    self.assertIn("no-store", response.headers["Cache-Control"])
                    self.assertIn("private", response.headers["Cache-Control"])
                    self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
                    self.assertIn("default-src 'none'", response.headers["Content-Security-Policy"])
                else:
                    self.assertEqual(response.status_code, 404)
                    self.assert_no_private_data(response)

        self.client.force_login(self.owner)
        self.assertContains(self.client.get(meeting), PLACE)
        with self.settings(RECRUIT_SHARE_MEETING_DETAILS=False):
            participant.status = "approved"
            participant.save(update_fields=["status"])
            self.assertContains(self.client.get(meeting), PLACE)
            self.client.force_login(self.applicant)
            self.assertEqual(self.client.get(meeting).status_code, 404)

    def test_id_tampering_block_and_moderator_hide(self):
        own_participation = RecruitParticipant.objects.create(recruit=self.recruit, user=self.applicant, status="approved")
        other = make_recruit(self.visitor)
        self.client.force_login(self.applicant)
        self.assertEqual(self.client.get(self.url("recruit_meeting", other.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url("reject_recruit_participant", own_participation.pk)).status_code, 404)
        self.assertContains(self.client.get(self.url("recruit_meeting")), PLACE)

        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(self.url("block_recruit_user"), {"participant": own_participation.pk}).status_code, 302)
        self.client.force_login(self.applicant)
        for name in ("recruit_detail", "recruit_meeting", "recruit_chat"):
            self.assertEqual(self.client.get(self.url(name)).status_code, 404)
        self.assertEqual(self.client.post(self.url("apply_recruit")).status_code, 404)
        response = self.client.get(reverse("feed"), {"mode": "recruits"})
        self.assertFalse(any(item["data"].pk == self.recruit.pk for item in response.context["feed_items"] if item["type"] == "recruit"))
        RecruitBlock.objects.all().delete()
        Recruit.objects.filter(pk=self.recruit.pk).update(is_moderated=True)
        self.assertEqual(self.client.get(self.url("recruit_meeting")).status_code, 404)

    def test_duplicate_application_profile_check_and_approval_revoke(self):
        tag_category = TagCategory.objects.create(name="趣味")
        tag = Tag.objects.create(category=tag_category, name="読書")
        self.recruit.required_tags.add(tag)
        self.client.force_login(self.applicant)
        self.client.post(self.url("apply_recruit"))
        self.assertFalse(self.recruit.participants.exists())

        ProfileTag.objects.create(profile=self.applicant.profile, tag=tag)
        post_login = {"message": "参加を希望します"}
        self.client.post(self.url("apply_recruit"), post_login)
        self.client.post(self.url("apply_recruit"), {"message": "重複"})
        participant = self.recruit.participants.get()
        self.assertEqual(participant.message, post_login["message"])
        self.assertEqual(Notification.objects.filter(recipient=self.owner, type="system").count(), 1)

        approve = self.url("approve_recruit_participant", participant.pk)
        self.assertEqual(self.client.post(approve).status_code, 404)
        self.client.force_login(self.owner)
        self.applicant.profile.profile_tags.all().delete()
        self.client.post(approve)
        participant.refresh_from_db()
        self.assertEqual(participant.status, "pending")
        ProfileTag.objects.create(profile=self.applicant.profile, tag=tag)
        self.client.post(approve)
        participant.refresh_from_db()
        self.assertEqual(participant.status, "approved")
        self.client.force_login(self.applicant)
        self.assertContains(self.client.get(self.url("recruit_meeting")), PLACE)
        self.client.force_login(self.owner)
        self.client.post(self.url("reject_recruit_participant", participant.pk))
        self.client.force_login(self.applicant)
        self.assertEqual(self.client.get(self.url("recruit_meeting")).status_code, 404)
        self.assertEqual(self.client.get(self.url("recruit_chat")).status_code, 404)

    def test_cancellation_releases_seat_and_prevents_private_access(self):
        Recruit.objects.filter(pk=self.recruit.pk).update(status="full", max_people=1)
        participant = RecruitParticipant.objects.create(recruit=self.recruit, user=self.applicant, status="approved")
        self.client.force_login(self.applicant)
        self.client.post(self.url("withdraw_recruit"))
        participant.refresh_from_db()
        self.recruit.refresh_from_db()
        self.assertEqual((participant.status, self.recruit.status), ("cancelled", "open"))
        self.assertEqual(self.client.get(self.url("recruit_meeting")).status_code, 404)
        self.client.post(self.url("apply_recruit"))
        self.assertEqual(self.recruit.participants.get(pk=participant.pk).status, "pending")

    def test_feed_mode_pagination_and_nearby_response(self):
        for i in range(20):
            PostVideo.objects.create(user=self.owner, media_type="image", caption=f"通常投稿 {i}")
            make_recruit(self.owner, title=f"募集 {i}")
        Advertisement.objects.create(name="Feed広告テスト", html="<a>広告テスト</a>", placement="feed")
        feed_url = reverse("feed")
        for mode, expected in (("posts", "post"), ("recruits", "recruit")):
            for page in (1, 2):
                response = self.client.get(feed_url, {"mode": mode, "page": page})
                self.assertEqual(response.status_code, 200)
                self.assert_no_private_data(response)
                self.assertEqual({i["type"] for i in response.context["feed_items"] if i["type"] != "ad"}, {expected})
                if page == 1:
                    self.assertContains(response, "Feed広告テスト")
        first_post = PostVideo.objects.order_by("created_at", "pk").first()
        deep_link = self.client.get(feed_url, {"post": first_post.pk})
        self.assertContains(deep_link, f'id="post-{first_post.pk}"')
        self.assertEqual(deep_link.context["feed_mode"], "posts")
        self.assertEqual(self.client.get(feed_url).context["feed_mode"], "recruits")
        location_url = reverse("locations:nearby_recruits")
        self.assertEqual(self.client.get(location_url).status_code, 302)
        self.client.force_login(self.visitor)
        response = self.client.get(location_url, {"prefecture": "東京都", "latitude": "0", "longitude": "0"})
        self.assert_no_private_data(response)
        self.assertTrue(response.json()["results"])
        self.assertEqual(set(response.json()["results"][0]), {"id", "title", "prefecture"})
        self.assertEqual(self.client.get(location_url).status_code, 400)

    def test_forms_and_private_responses(self):
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse("recruit_create")), "地図から選ぶ")
        self.assertContains(self.client.get(self.url("recruit_edit")), PLACE)
        self.assert_no_private_data(self.client.get(reverse("recruit_management")))
        fields = {"title": "手入力", "category": "cafe", "place": PLACE, "prefecture": "東京都"}
        response = self.client.post(reverse("recruit_create"), fields)
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(Recruit.objects.get(title="手入力").latitude)
        self.client.post(reverse("recruit_create"), fields | {"title": "不正座標", "latitude": "nan", "longitude": "1"})
        self.assertFalse(Recruit.objects.filter(title="不正座標").exists())
        self.client.post(self.url("recruit_edit"), fields | {"place": "", "latitude": "", "longitude": ""})
        self.recruit.refresh_from_db()
        self.assertEqual((self.recruit.place, self.recruit.latitude, self.recruit.longitude), ("", None, None))
        self.assertNotContains(self.client.get(self.url("recruit_edit")), "adsbygoogle.js")

    def test_preferred_conditions_favorites_reminders_and_reports(self):
        tag_category = TagCategory.objects.create(name="関心")
        tag = Tag.objects.create(category=tag_category, name="音楽")
        self.recruit.preferred_tags.add(tag)
        ProfileTag.objects.create(profile=self.applicant.profile, tag=tag)
        Recruit.objects.filter(pk=self.recruit.pk).update(start_time=timezone.now() + timedelta(hours=3))
        self.client.force_login(self.applicant)
        self.client.post(self.url("set_recruit_favorite"), {"save": "1"})
        response = self.client.get(reverse("feed"), {"mode": "recruits", "favorites": "1", "sort": "match"})
        self.assertContains(response, "プロフィールの趣味・興味が一致")
        self.assertContains(self.client.get(reverse("feed"), {
            "mode": "recruits", "matching": "1", "tag": tag.pk, "capacity": "2", "remaining": "2",
        }), self.recruit.title)
        self.assertNotContains(self.client.get(reverse("feed"), {
            "mode": "recruits", "remaining": "3",
        }), self.recruit.title)
        self.client.post(self.url("report_recruit"), {"reason": "privacy"})
        self.client.post(self.url("report_recruit"), {"reason": "privacy"})
        self.assertEqual(RecruitReport.objects.count(), 1)
        participant = RecruitParticipant.objects.create(recruit=self.recruit, user=self.applicant, status="approved")
        room = RecruitChatRoom.objects.create(recruit=self.recruit)
        chat_message = RecruitChatMessage.objects.create(room=room, user=self.owner, text=PLACE)
        self.assertContains(self.client.get(self.url("recruit_chat")), "通報する")
        message_url = reverse("report_recruit_message", kwargs={"pk": self.recruit.pk, "message_id": chat_message.pk})
        self.assertEqual(self.client.post(message_url, {"reason": "privacy"}).status_code, 302)
        self.assertTrue(RecruitReport.objects.filter(chat_message=chat_message).exists())
        self.assertEqual(self.client.get(reverse("recruit_management")).context["my_applications"][0].unread_count, 0)

        call_command("send_recruit_reminders", verbosity=0)
        call_command("send_recruit_reminders", verbosity=0)
        self.assertEqual(Notification.objects.filter(recipient=self.applicant, verb__contains="24時間").count(), 1)
        participant.refresh_from_db()
        self.assertIsNotNone(participant.reminder_sent_for)
        self.assertFalse(Notification.objects.filter(verb__contains=PLACE).exists())

    def test_upload_removes_source_picture_metadata(self):
        photo = Image.new("RGB", (24, 24))
        exif = photo.getexif()
        exif[270] = "private-image-description"
        buffer = BytesIO()
        photo.save(buffer, "JPEG", exif=exif)
        sanitized = clean_recruit_image(SimpleUploadedFile("original-place-name.jpg", buffer.getvalue()))
        self.assertNotIn("original", sanitized.name)
        with Image.open(sanitized) as result:
            self.assertEqual(len(result.getexif()), 0)
            self.assertEqual(result.size, (24, 24))

    def test_audit_returns_only_aggregate_counts(self):
        self.recruit.description = f"公開欄に {PLACE} を記載"
        self.recruit.save(update_fields=["description"])
        output = StringIO()
        call_command("audit_recruit_locations", stdout=output)
        self.assertIn("public_text_requiring_review: 1", output.getvalue())
        self.assertNotIn(PLACE, output.getvalue())

    def test_legacy_verification_flag_no_longer_blocks_application_and_csrf_is_required(self):
        self.recruit.requires_verification = True
        self.recruit.save(update_fields=["requires_verification"])
        self.client.force_login(self.applicant)
        checked = Client(enforce_csrf_checks=True)
        checked.force_login(self.applicant)
        self.assertEqual(checked.post(self.url("apply_recruit")).status_code, 403)
        self.client.post(self.url("apply_recruit"))
        self.assertTrue(self.recruit.participants.filter(user=self.applicant, status="pending").exists())


class RecruitmentTransactionTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("owner")
        self.first = make_user("first")
        self.second = make_user("second")
        self.recruit = make_recruit(self.owner, max_people=1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_simultaneous_approvals_respect_capacity(self):
        participants = [
            RecruitParticipant.objects.create(recruit=self.recruit, user=user)
            for user in (self.first, self.second)
        ]
        barrier = Barrier(2)

        def approve(participant_id):
            close_old_connections()
            try:
                client = Client()
                client.force_login(self.owner)
                barrier.wait(timeout=10)
                return client.post(reverse("approve_recruit_participant", kwargs={"pk": participant_id})).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(approve, [p.pk for p in participants])), [302, 302])
        self.assertEqual(self.recruit.participants.filter(status="approved").count(), 1)
        self.recruit.refresh_from_db()
        self.assertEqual(self.recruit.status, "full")

    async def test_existing_socket_cannot_receive_after_verification_loss(self):
        await Recruit.objects.filter(pk=self.recruit.pk).aupdate(verified_only=True)
        await type(self.first).objects.filter(pk=self.first.pk).aupdate(verification_status="verified")
        await RecruitParticipant.objects.acreate(recruit=self.recruit, user=self.first, status="approved")
        router = URLRouter(websocket_urlpatterns)

        def connect_as(user):
            async def app(scope, receive, send):
                await router({**scope, "user": user}, receive, send)
            return WebsocketCommunicator(app, f"/ws/recruit/{self.recruit.pk}/", headers=[
                (b"host", b"testserver"), (b"origin", b"http://testserver"),
            ])

        member, owner = connect_as(self.first), connect_as(self.owner)
        self.assertTrue((await member.connect())[0])
        self.assertTrue((await owner.connect())[0])
        await type(self.first).objects.filter(pk=self.first.pk).aupdate(verification_status="unverified")
        await owner.send_json_to({"text": "Protected message"})
        self.assertEqual((await member.receive_output())["type"], "websocket.close")
        await member.disconnect()
        await owner.disconnect()

    async def test_websocket_origin_permissions_and_revocation(self):
        participant = await RecruitParticipant.objects.acreate(recruit=self.recruit, user=self.first, status="pending")
        router = URLRouter(websocket_urlpatterns)

        def connect_as(user, origin=b"http://testserver"):
            async def application(scope, receive, send):
                await router({**scope, "user": user}, receive, send)
            return WebsocketCommunicator(application, f"/ws/recruit/{self.recruit.pk}/", headers=[
                (b"host", b"testserver"), (b"origin", origin),
            ])

        for rejected in (connect_as(AnonymousUser()), connect_as(self.first), connect_as(self.owner, b"https://other.test")):
            self.assertFalse((await rejected.connect())[0])
            await rejected.disconnect()

        await RecruitParticipant.objects.filter(pk=participant.pk).aupdate(status="approved")
        with patch.object(RecruitChatConsumer, "permission_interval", 0.1):
            member = connect_as(self.first)
            owner = connect_as(self.owner)
            self.assertTrue((await member.connect())[0])
            self.assertTrue((await owner.connect())[0])
            await owner.send_json_to({"text": PLACE})
            self.assertEqual((await member.receive_json_from())["text"], PLACE)
            self.assertEqual((await owner.receive_json_from())["text"], PLACE)
            for _ in range(20):
                if mail.outbox:
                    break
                await asyncio.sleep(0.05)
            self.assertEqual(len(mail.outbox), 1)
            self.assertNotIn(PLACE, mail.outbox[0].body)
            self.assertNotIn(self.recruit.title, mail.outbox[0].subject)

            await RecruitParticipant.objects.filter(pk=participant.pk).aupdate(status="rejected")
            self.assertEqual((await member.receive_output(timeout=2))["type"], "websocket.close")
            await owner.disconnect()
            await member.disconnect()
