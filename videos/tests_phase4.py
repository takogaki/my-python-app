from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier, Event
from unittest.mock import patch

from django.core.management import call_command
from django.db import OperationalError, close_old_connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from notifications.models import Notification

from .models import Recruit, RecruitBlock, RecruitParticipant
from .tests import PLACE, make_recruit, make_user


@override_settings(RECRUIT_SHARE_MEETING_DETAILS=True)
class MeetingWindowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user("phase4_owner")
        cls.member = make_user("phase4_member")
        cls.recruit = make_recruit(cls.owner)
        RecruitParticipant.objects.create(recruit=cls.recruit, user=cls.member, status="approved")

    def url(self, name):
        return reverse(name, kwargs={"pk": self.recruit.pk})

    def test_incomplete_or_invalid_schedule_for_all_modes(self):
        start, end = self.recruit.start_time, self.recruit.end_time
        self.client.force_login(self.member)
        for policy in ("manual", "approval", "24h", "3h", "1h", "never"):
            for begins, ends in ((None, None), (start, None), (None, end), (end, start), (start, start)):
                with self.subTest(policy=policy, begins=begins, ends=ends):
                    Recruit.objects.filter(pk=self.recruit.pk).update(
                        meeting_release=policy, meeting_published=True, start_time=begins, end_time=ends,
                    )
                    self.assertNotContains(self.client.get(self.url("recruit_meeting")), PLACE, status_code=404)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(self.url("recruit_meeting")), PLACE)

    def test_manual_activation_without_both_dates_is_rejected(self):
        Recruit.objects.filter(pk=self.recruit.pk).update(meeting_release="manual", end_time=None)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(self.url("set_meeting_publication"), {"action": "publish"}).status_code, 400)
        self.recruit.refresh_from_db()
        self.assertFalse(self.recruit.meeting_published)

    def test_deadline_and_extension_are_rechecked(self):
        self.client.force_login(self.member)
        end = self.recruit.end_time
        with patch("videos.views.timezone.now", return_value=end - timedelta(microseconds=1)):
            self.assertContains(self.client.get(self.url("recruit_meeting")), PLACE)
        with patch("videos.views.timezone.now", return_value=end):
            self.assertNotContains(self.client.get(self.url("recruit_meeting")), PLACE, status_code=404)
            Recruit.objects.filter(pk=self.recruit.pk).update(end_time=end + timedelta(hours=1))
            self.assertContains(self.client.get(self.url("recruit_meeting")), PLACE)

    def test_place_replacement_requires_explicit_resume_even_on_approval_mode(self):
        self.client.force_login(self.owner)
        edited_place = "架空の新しい集合場所"
        fields = {
            "title": "交流会", "category": "cafe", "place": edited_place,
            "meeting_release": "approval", "start_time": self.recruit.start_time.isoformat(),
            "end_time": self.recruit.end_time.isoformat(),
        }
        self.client.post(self.url("recruit_edit"), fields)
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(self.url("recruit_meeting")), edited_place, status_code=404)
        self.client.force_login(self.owner)
        self.client.post(self.url("set_meeting_publication"), {"action": "publish"})
        self.client.force_login(self.member)
        self.assertContains(self.client.get(self.url("recruit_meeting")), edited_place)

    def test_scheduled_notifications_never_publish_without_end(self):
        Recruit.objects.filter(pk=self.recruit.pk).update(
            meeting_release="24h", start_time=timezone.now() + timedelta(hours=1), end_time=None,
        )
        call_command("send_recruit_reminders", verbosity=0)
        self.assertFalse(Notification.objects.filter(recipient=self.member, verb__contains="集合案内").exists())


class MeetingConcurrentRevocationTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    @override_settings(RECRUIT_SHARE_MEETING_DETAILS=True)
    def test_committed_revocations_block_subsequent_readers(self):
        owner = make_user("phase4_concurrent_owner")
        member = make_user("phase4_concurrent_member")
        viewer = Client()
        viewer.force_login(member)

        for action in ("pause", "withdraw", "moderate", "block"):
            with self.subTest(action=action):
                recruit = make_recruit(owner)
                participant = RecruitParticipant.objects.create(
                    recruit=recruit, user=member, status="approved",
                )
                url = reverse("recruit_meeting", kwargs={"pk": recruit.pk})
                written, observed = Event(), Event()

                def revoke():
                    close_old_connections()
                    try:
                        with transaction.atomic():
                            if action == "pause":
                                Recruit.objects.filter(pk=recruit.pk).update(meeting_paused=True)
                            elif action == "withdraw":
                                RecruitParticipant.objects.filter(pk=participant.pk).update(status="cancelled")
                            elif action == "moderate":
                                Recruit.objects.filter(pk=recruit.pk).update(is_moderated=True)
                            else:
                                RecruitBlock.objects.create(blocker=owner, blocked=member)
                            written.set()
                            if not observed.wait(timeout=5):
                                raise TimeoutError("view did not finish")
                    finally:
                        close_old_connections()

                with ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(revoke)
                    self.assertTrue(written.wait(timeout=5))
                    try:
                        # A request before the commit can still read the previous allowed snapshot.
                        self.assertContains(viewer.get(url), PLACE)
                    finally:
                        observed.set()
                    future.result(timeout=5)
                response = viewer.get(url)
                self.assertNotContains(response, PLACE, status_code=404)
                self.assertIn("no-store", response.headers["Cache-Control"])

    @skipUnlessDBFeature("has_select_for_update")
    @override_settings(RECRUIT_SHARE_MEETING_DETAILS=True)
    def test_simultaneous_reminder_workers_and_retry_after_failed_transaction(self):
        owner = make_user("phase4_reminder_owner")
        member = make_user("phase4_reminder_member")
        recruit = make_recruit(owner, meeting_release="1h", start_time=timezone.now() + timedelta(minutes=30))
        participant = RecruitParticipant.objects.create(recruit=recruit, user=member, status="approved")
        with patch("videos.management.commands.send_recruit_reminders.notify_meeting_released", side_effect=OperationalError("fixture")):
            with self.assertRaises(OperationalError):
                call_command("send_recruit_reminders", stdout=StringIO())
        recruit.refresh_from_db()
        self.assertFalse(recruit.meeting_notification_sent)
        barrier = Barrier(2)

        def run(_):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                call_command("send_recruit_reminders", stdout=StringIO())
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(run, range(2)))
        self.assertEqual(Notification.objects.filter(recipient=member, verb__contains="集合案内").count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=member, verb__contains="24時間以内").count(), 1)
        participant.refresh_from_db()
        self.assertEqual(participant.reminder_sent_for, recruit.start_time)


class ReleaseAccountSmokeTests(TestCase):
    def test_signup_email_activation_login_and_logout(self):
        from io import BytesIO

        from django.contrib.auth import get_user_model
        from django.core import mail
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        def image():
            data = BytesIO()
            Image.new("RGB", (24, 24), "red").save(data, "JPEG")
            return SimpleUploadedFile("profile.jpg", data.getvalue(), "image/jpeg")

        username = "phasefourqa"
        password = "phase-four-qa-password-123"
        signup = reverse("accounts:signup") + "?next=https://elsewhere.invalid/release-check"
        with self.settings(DEFAULT_FROM_EMAIL="test@example.test"):
            response = self.client.post(signup, {
                "username": username, "email": "signup@example.test", "gender": "O",
                "birth_date_input": "19900101", "password1": password, "password2": password,
                "agree": "on", "profile_image": image(),
            })
        self.assertEqual(response.status_code, 302)
        user = get_user_model().objects.get(username=username)
        self.assertFalse(user.is_active)
        activate = reverse("accounts:activate", kwargs={"token": user.activation_token})
        self.assertTrue(any(activate in message.body for message in mail.outbox))
        self.assertEqual(self.client.get(activate).status_code, 200)
        self.assertEqual(self.client.post(activate, {"profile_image": image()})["Location"], "/")
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertIsNone(user.activation_token)
        self.assertEqual(self.client.get(reverse("accounts:mypage")).status_code, 200)
        self.client.get(reverse("accounts:logout"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.post(reverse("accounts:login"), {
            "username": username, "password": password,
        }).status_code, 302)
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))
