from datetime import timedelta
from unittest.mock import patch

from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import OperationalError
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from redis.exceptions import ConnectionError

from .consumers import RecruitChatConsumer
from .models import Recruit, RecruitParticipant
from .recruit_safety import clean_recruit_image, within_limit
from .tests import PLACE, make_recruit, make_user


@override_settings(RECRUIT_SHARE_MEETING_DETAILS=True)
class RecruitmentHardeningTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user("phase3_owner")
        cls.member = make_user("phase3_member")
        cls.recruit = make_recruit(cls.owner)
        RecruitParticipant.objects.create(recruit=cls.recruit, user=cls.member, status="approved")

    def setUp(self):
        cache.clear()

    def url(self, name):
        return reverse(name, kwargs={"pk": self.recruit.pk})

    def test_non_document_requests_do_not_get_meeting_details(self):
        self.client.force_login(self.member)
        for destination in ("empty", "iframe", "script"):
            response = self.client.get(self.url("recruit_meeting"), HTTP_SEC_FETCH_DEST=destination)
            self.assertNotContains(response, PLACE, status_code=404)
            self.assertIn("no-store", response.headers["Cache-Control"])
        response = self.client.get(self.url("recruit_meeting"), HTTP_SEC_FETCH_DEST="document")
        self.assertContains(response, PLACE)
        self.assertEqual(response.headers["Cross-Origin-Resource-Policy"], "same-origin")

    def test_meeting_returns_no_details_if_db_read_fails(self):
        self.client.force_login(self.member)
        with patch("videos.views.meeting_candidates", side_effect=OperationalError("fixture")):
            response = self.client.get(self.url("recruit_meeting"))
        self.assertNotContains(response, PLACE, status_code=503)
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_draft_is_private_and_discard_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        create = reverse("recruit_create")
        client.get(create)
        csrf = client.cookies["csrftoken"].value
        client.post(create, {"action": "draft", "place": PLACE}, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(client.get(create).context["draft_fields"]["place"], [PLACE])
        other = Client()
        other.force_login(self.member)
        self.assertEqual(other.get(create).context["draft_fields"], {})
        self.assertEqual(client.post(create, {"action": "discard_draft"}).status_code, 403)
        client.post(create, {"action": "discard_draft"}, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(client.get(create).context["draft_fields"], {})

    def test_cache_outage_disables_rate_limited_mutations(self):
        with patch("videos.recruit_safety.cache.add", side_effect=ConnectionError("fixture")):
            self.assertFalse(within_limit("create", self.owner.pk, 5, 60))

    def test_ended_chat_owner_keeps_read_access_to_own_location(self):
        Recruit.objects.filter(pk=self.recruit.pk).update(end_time=timezone.now() - timedelta(minutes=1))
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url("recruit_chat")).status_code, 404)
        self.assertContains(self.client.get(self.url("recruit_meeting")), PLACE)

    def test_admin_hide_pauses_meeting_logs_and_restore_requires_resume(self):
        self.owner.is_staff = self.owner.is_superuser = True
        self.owner.save(update_fields=["is_staff", "is_superuser"])
        request = RequestFactory().post("/admin/videos/recruit/")
        request.user = self.owner
        model_admin = admin.site.get_model_admin(Recruit)
        queryset = Recruit.objects.filter(pk=self.recruit.pk)
        model_admin.hide_recruits(request, queryset)
        self.recruit.refresh_from_db()
        self.assertTrue(self.recruit.meeting_paused)
        self.assertTrue(LogEntry.objects.filter(user=self.owner, object_id=str(self.recruit.pk)).exists())
        model_admin.restore_recruits(request, queryset)
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(self.url("recruit_meeting")), PLACE, status_code=404)

    def test_staff_admin_can_review_public_record_without_location(self):
        from django.contrib.auth.models import Permission

        self.member.is_staff = True
        self.member.save(update_fields=["is_staff"])
        self.member.user_permissions.add(Permission.objects.get(
            content_type__app_label="videos", codename="view_recruit",
        ))
        self.client.force_login(self.member)
        response = self.client.get(reverse("admin:videos_recruit_change", args=[self.recruit.pk]))
        self.assertContains(response, self.recruit.title)
        self.assertNotContains(response, PLACE)
        self.assertNotContains(response, str(self.recruit.latitude))

    def test_invalid_and_oversized_image_are_rejected(self):
        invalid = SimpleUploadedFile("photo.jpg", b"not a photo", "image/jpeg")
        with self.assertRaises(ValidationError):
            clean_recruit_image(invalid)
        invalid.size = 10 * 1024 * 1024 + 1
        with self.assertRaises(ValidationError):
            clean_recruit_image(invalid)


class RecruitmentSocketSessionTests(TransactionTestCase):
    async def test_socket_with_expired_session_cannot_connect_or_stay_connected(self):
        from django.contrib.sessions.backends.db import SessionStore
        from django.contrib.sessions.models import Session

        user = await database_sync_to_async(make_user)("phase3_socket")
        recruit = await database_sync_to_async(make_recruit)(user)
        session = SessionStore()
        await database_sync_to_async(session.create)()

        def make_socket():
            async def application(scope, receive, send):
                await RecruitChatConsumer.as_asgi()({
                    **scope, "user": user, "session": session,
                    "url_route": {"kwargs": {"recruit_id": recruit.pk}},
                }, receive, send)
            return WebsocketCommunicator(application, f"/ws/recruit/{recruit.pk}/", headers=[
                (b"host", b"testserver"), (b"origin", b"http://testserver"),
            ])

        with patch.object(RecruitChatConsumer, "permission_interval", 0.05):
            socket = make_socket()
            self.assertTrue((await socket.connect())[0])
            await Session.objects.filter(session_key=session.session_key).aupdate(
                expire_date=timezone.now() - timedelta(seconds=1),
            )
            self.assertEqual((await socket.receive_output(timeout=2))["code"], 4003)
            await socket.disconnect()
            reconnect = make_socket()
            self.assertFalse((await reconnect.connect())[0])
            await reconnect.disconnect()
