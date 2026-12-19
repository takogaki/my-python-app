from concurrent.futures import ThreadPoolExecutor
from io import BytesIO, StringIO
from threading import Barrier
from datetime import timedelta, timezone as tz
from unittest.mock import patch
from uuid import uuid4

from PIL import Image
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from notifications.models import Notification

from .models import Recruit, RecruitParticipant, RecruitPreference, RecruitWaitlist
from .tests import PLACE, make_recruit, make_user


@override_settings(RECRUIT_SHARE_MEETING_DETAILS=True)
class RecruitmentPhaseTwoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user("phase2_owner")
        cls.attendee = make_user("phase2_attendee")
        cls.viewer = make_user("phase2_viewer")
        cls.recruit = make_recruit(cls.owner, meeting_release="manual")
        cls.participant = RecruitParticipant.objects.create(
            recruit=cls.recruit, user=cls.attendee, status="approved",
        )

    def setUp(self):
        cache.clear()

    def url(self, name):
        return reverse(name, kwargs={"pk": self.recruit.pk})

    def assert_status(self, name, status):
        response = self.client.get(self.url(name))
        self.assertEqual(response.status_code, status)
        return response

    def test_manual_pause_and_global_kill_switch(self):
        self.client.force_login(self.attendee)
        self.assert_status("recruit_meeting", 404)
        self.assertEqual(self.client.post(self.url("set_meeting_publication"), {"action": "publish"}).status_code, 404)
        self.client.force_login(self.owner)
        self.assertContains(self.assert_status("recruit_meeting", 200), PLACE)
        self.client.post(self.url("set_meeting_publication"), {"action": "publish"})
        self.client.post(self.url("set_meeting_publication"), {"action": "publish"})
        self.assertEqual(Notification.objects.filter(recipient=self.attendee, verb__contains="集合案内").count(), 1)
        self.client.force_login(self.attendee)
        response = self.assert_status("recruit_meeting", 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        with self.settings(RECRUIT_SHARE_MEETING_DETAILS=False):
            self.assert_status("recruit_meeting", 404)
        self.client.force_login(self.owner)
        self.client.post(self.url("set_meeting_publication"), {"action": "pause"})
        self.client.force_login(self.attendee)
        self.assert_status("recruit_meeting", 404)
        self.assertNotContains(self.assert_status("recruit_detail", 200), PLACE)

    def test_timed_release_notifies_once_when_worker_runs(self):
        Recruit.objects.filter(pk=self.recruit.pk).update(
            meeting_release="1h", start_time=timezone.now() + timedelta(minutes=30),
        )
        for _ in range(2):
            call_command("send_recruit_reminders", stdout=StringIO())
        notices = Notification.objects.filter(recipient=self.attendee, verb__contains="集合案内")
        self.assertEqual(notices.count(), 1)
        self.assertNotIn(PLACE, notices.get().verb)

    def test_publication_permission_does_not_depend_on_page_cache(self):
        self.client.force_login(self.attendee)
        with patch("accounts.context_processors.cache.get", side_effect=ConnectionError("test cache outage")):
            self.assert_status("recruit_meeting", 404)
            Recruit.objects.filter(pk=self.recruit.pk).update(meeting_release="approval")
            self.assertContains(self.assert_status("recruit_meeting", 200), PLACE)

    def test_timed_release_boundary_and_timezone(self):
        at = timezone.now()
        self.client.force_login(self.attendee)
        for policy, hours in (("24h", 24), ("3h", 3), ("1h", 1)):
            with self.subTest(policy=policy):
                Recruit.objects.filter(pk=self.recruit.pk).update(
                    meeting_release=policy, start_time=(at + timedelta(hours=hours)).astimezone(tz(timedelta(hours=9))),
                )
                with patch("videos.recruit_publication.timezone.now", return_value=at - timedelta(microseconds=1)):
                    self.assert_status("recruit_meeting", 404)
                with patch("videos.recruit_publication.timezone.now", return_value=at):
                    self.assertContains(self.assert_status("recruit_meeting", 200), PLACE)
        Recruit.objects.filter(pk=self.recruit.pk).update(end_time=at)
        self.assert_status("recruit_meeting", 404)
        Recruit.objects.filter(pk=self.recruit.pk).update(end_time=None, start_time=None)
        self.assert_status("recruit_meeting", 404)

    def test_edit_resets_manual_publish_and_flags_public_address(self):
        self.client.force_login(self.owner)
        self.client.post(self.url("set_meeting_publication"), {"action": "publish"})
        fields = {"title": "会合", "category": "cafe", "place": PLACE + "変更", "prefecture": "東京都"}
        self.client.post(self.url("recruit_edit"), fields | {"description": "https://maps.app.goo.gl/test"})
        self.recruit.refresh_from_db()
        self.assertTrue(self.recruit.meeting_published)
        self.assertContains(self.client.get(self.url("recruit_edit")), "maps.app.goo.gl")
        self.client.post(self.url("recruit_edit"), fields)
        self.recruit.refresh_from_db()
        self.assertFalse(self.recruit.meeting_published)
        self.client.force_login(self.attendee)
        self.assert_status("recruit_meeting", 404)

    def test_municipality_and_private_residence_eligibility(self):
        Recruit.objects.filter(pk=self.recruit.pk).update(
            municipality="131041", required_residence_prefecture="東京都",
            required_residence_municipality="131041", required_age_bands=2,
        )
        self.client.force_login(self.viewer)
        feed = reverse("feed")
        params = {"mode": "recruits", "eligible": "1"}
        self.assertNotContains(self.client.get(feed, params), self.recruit.title)
        self.viewer.birth_date = timezone.localdate().replace(year=timezone.localdate().year - 30)
        self.viewer.save(update_fields=["birth_date"])
        self.viewer.profile.show_age = True
        self.viewer.profile.save(update_fields=["show_age"])
        RecruitPreference.objects.create(user=self.viewer, residence_prefecture="東京都", residence_municipality="131041")
        self.assertContains(self.client.get(feed, params | {"prefecture": "東京都", "municipality": "131041"}), self.recruit.title)
        self.assertNotContains(self.client.get(feed, params | {"prefecture": "東京都", "municipality": "131130"}), self.recruit.title)
        self.client.post(self.url("apply_recruit"))
        self.assertTrue(self.recruit.participants.filter(user=self.viewer, status="pending").exists())

    def test_draft_copy_and_duplicate_submit(self):
        self.client.force_login(self.owner)
        create = reverse("recruit_create")
        fields = {"title": "保存した募集", "place": PLACE, "category": "cafe", "creation_token": str(uuid4())}
        self.client.post(create, fields | {"action": "draft"})
        self.assertFalse(Recruit.objects.filter(title=fields["title"]).exists())
        self.assertEqual(self.client.get(create).context["draft_fields"]["title"], [fields["title"]])
        copy = self.client.get(create, {"copy": self.recruit.pk})
        self.assertNotContains(copy, PLACE)
        self.client.post(create, fields)
        self.client.post(create, fields)
        self.assertEqual(Recruit.objects.filter(title=fields["title"]).count(), 1)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(create, {"copy": self.recruit.pk}).status_code, 404)

    @override_settings(RECRUIT_PHOTO_UPLOAD_ENABLED=True)
    def test_creation_and_replacement_sanitize_uploaded_metadata(self):
        def photo(name):
            image = Image.new("RGB", (12, 12))
            exif = image.getexif()
            exif[270] = "private location"
            buffer = BytesIO()
            image.save(buffer, "JPEG", exif=exif)
            return SimpleUploadedFile(name, buffer.getvalue(), "image/jpeg")

        self.client.force_login(self.owner)
        fields = {"title": "画像付き募集", "category": "cafe", "image": photo("original-address.jpg")}
        self.assertEqual(self.client.post(reverse("recruit_create"), fields).status_code, 302)
        recruit = Recruit.objects.get(title=fields["title"])
        old_name = recruit.image.name
        with recruit.image.open() as stored, Image.open(stored) as sanitized:
            self.assertFalse(sanitized.getexif())
        edit = reverse("recruit_edit", kwargs={"pk": recruit.pk})
        self.assertEqual(self.client.post(edit, fields | {"image": photo("new-private-address.jpg")}).status_code, 302)
        recruit.refresh_from_db()
        self.assertNotEqual(recruit.image.name, old_name)
        with recruit.image.open() as stored, Image.open(stored) as sanitized:
            self.assertFalse(sanitized.getexif())

    def test_waitlist_privacy_attendance_and_single_notification(self):
        Recruit.objects.filter(pk=self.recruit.pk).update(max_people=1, status="full")
        self.client.force_login(self.viewer)
        for _ in range(2):
            self.assertEqual(self.client.post(self.url("change_waitlist"), {"action": "join"}).status_code, 302)
        self.assertEqual(RecruitWaitlist.objects.filter(recruit=self.recruit, user=self.viewer).count(), 1)
        self.assert_status("recruit_meeting", 404)
        self.assert_status("recruit_chat", 404)
        self.client.force_login(self.attendee)
        self.client.post(self.url("confirm_attendance"), {"action": "attending"})
        self.participant.refresh_from_db()
        self.assertTrue(self.participant.attendance_confirmed)
        for _ in range(2):
            self.client.post(self.url("withdraw_recruit"))
        self.assertEqual(Notification.objects.filter(recipient=self.viewer, verb__contains="空きが出ました").count(), 1)
        self.assertFalse(self.recruit.participants.filter(user=self.viewer).exists())

    def test_share_and_moderation_do_not_expose_private_fields(self):
        response = self.assert_status("share_recruit", 200)
        self.assertNotContains(response, PLACE)
        self.assertNotContains(response, self.recruit.title)
        Recruit.objects.filter(pk=self.recruit.pk).update(meeting_release="approval")
        self.client.force_login(self.attendee)
        RecruitPreference.objects.create(user=self.attendee, restricted=True)
        self.assert_status("recruit_meeting", 404)
        self.assert_status("recruit_chat", 404)
        Recruit.objects.filter(pk=self.recruit.pk).update(is_moderated=True)
        self.assert_status("share_recruit", 404)


class ConcurrentCancellationTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_withdrawal_notifies_waitlist_once(self):
        cache.clear()
        owner = make_user("parallel-owner")
        attendee = make_user("parallel-attendee")
        waiting = make_user("parallel-waiting")
        recruit = make_recruit(owner, max_people=1, status="full")
        participation = RecruitParticipant.objects.create(recruit=recruit, user=attendee, status="approved")
        RecruitWaitlist.objects.create(recruit=recruit, user=waiting)
        clients = [Client(), Client()]
        for client in clients:
            client.force_login(attendee)
        barrier = Barrier(2)

        def cancel(client):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return client.post(reverse("withdraw_recruit", kwargs={"pk": recruit.pk})).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(cancel, clients)), [302, 302])
        self.assertEqual(Notification.objects.filter(recipient=waiting, verb__contains="空きが出ました").count(), 1)
        participation.refresh_from_db()
        self.assertEqual(participation.status, "cancelled")
