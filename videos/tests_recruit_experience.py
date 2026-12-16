from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from notifications.models import Notification

from .models import Recruit, RecruitChatMessage, RecruitParticipant, RecruitPreference
from .recruit_access import accepting_applications
from .tests import make_recruit, make_user


class RecruitExperienceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("fixture_owner")
        self.member = make_user("fixture_member")
        self.other = make_user("fixture_second_member")
        self.pending = make_user("fixture_pending")

    def test_schedule_validation_and_exact_tokyo_edit(self):
        jst = ZoneInfo("Asia/Tokyo")
        start = (timezone.localtime(timezone.now(), jst) + timedelta(days=2)).replace(
            hour=23, minute=30, second=19, microsecond=0,
        )
        end = start + timedelta(hours=2)
        cutoff = start - timedelta(hours=1)
        create = reverse("recruit_create")
        self.client.force_login(self.owner)
        base = {"title": "架空の交流会", "category": "cafe"}
        with timezone.override(jst):
            for fields, error_id in (
                ({"start_time": "wrong"}, "start_time-errors"),
                ({"start_time": "2000-01-01T12:00"}, "start_time-errors"),
                ({"start_time": start.isoformat(), "end_time": cutoff.isoformat()}, "end_time-errors"),
                ({"start_time": start.isoformat(), "expires_at": end.isoformat()}, "expires_at-errors"),
            ):
                response = self.client.post(create, base | fields)
                self.assertContains(response, error_id, status_code=400)
                self.assertContains(response, base["title"], status_code=400)
            fields = {
                "start_time": start.replace(tzinfo=None).isoformat(),
                "end_time": end.replace(tzinfo=None).isoformat(),
                "expires_at": cutoff.replace(tzinfo=None).isoformat(),
            }
            result = self.client.post(create, base | fields)
            self.assertEqual(result.status_code, 302)
            recruit = Recruit.objects.get(user=self.owner)
            self.assertEqual((recruit.start_time, recruit.end_time, recruit.expires_at), (start, end, cutoff))
            edit = reverse("recruit_edit", args=[recruit.pk])
            self.assertContains(self.client.get(edit), fields["start_time"])
            self.assertContains(
                self.client.post(edit, base | fields | {"end_time": "wrong"}),
                fields["start_time"], status_code=400,
            )
            self.assertEqual(self.client.post(edit, base | fields).status_code, 302)
            recruit.refresh_from_db()
            self.assertEqual(recruit.start_time, start)
        for offset, allowed in ((-1, True), (0, False), (1, False)):
            with patch("videos.recruit_access.timezone.now", return_value=cutoff + timedelta(microseconds=offset)):
                self.assertEqual(accepting_applications(recruit), allowed)

    def test_notifications_link_to_authorized_workflow_and_do_not_repeat(self):
        recruit = make_recruit(self.owner, max_people=4)
        key = [recruit.pk]
        self.client.force_login(self.member)
        apply = reverse("apply_recruit", args=key)
        self.client.post(apply)
        self.client.post(apply)
        participant = RecruitParticipant.objects.get(recruit=recruit, user=self.member)
        owner_notice = Notification.objects.get(recipient=self.owner)
        self.assertEqual(owner_notice.target_url, reverse("recruit_participants", args=key))
        approval = reverse("approve_recruit_participant", args=[participant.pk])
        self.assertEqual(self.client.post(approval).status_code, 404)
        self.client.force_login(self.owner)
        with patch("videos.recruit_notifications.async_to_sync") as push, self.captureOnCommitCallbacks(execute=True):
            self.client.post(approval)
            self.client.post(approval)
        self.assertEqual(push.call_count, 1)
        notice = Notification.objects.get(recipient=self.member)
        self.assertEqual(notice.target_url, reverse("recruit_chat", args=key))
        self.client.force_login(self.member)
        self.assertRedirects(self.client.get(reverse("notifications:open_notification", args=[notice.pk])), notice.target_url)
        RecruitPreference.objects.create(user=self.owner, mute_notifications=True)
        self.client.post(reverse("withdraw_recruit", args=key))
        self.assertEqual(Notification.objects.filter(recipient=self.owner).count(), 1)

    def test_shared_chat_members_and_revoked_access(self):
        recruit = make_recruit(self.owner, max_people=4)
        room_url = reverse("recruit_chat", args=[recruit.pk])
        for user, status in ((self.member, "approved"), (self.other, "pending"), (self.pending, "pending")):
            RecruitParticipant.objects.create(recruit=recruit, user=user, status=status)
        self.client.force_login(self.owner)
        first = self.client.get(room_url)
        self.assertEqual(list(first.context["members"]), [self.member, self.owner])
        self.client.post(room_url, {"text": "架空の打ち合わせ"})
        second = RecruitParticipant.objects.get(recruit=recruit, user=self.other)
        self.client.post(reverse("approve_recruit_participant", args=[second.pk]))
        self.client.force_login(self.other)
        page = self.client.get(room_url)
        self.assertContains(page, "架空の打ち合わせ")
        self.assertEqual(len(page.context["members"]), 3)
        self.client.post(room_url, {"text": "確認しました"})
        self.client.force_login(self.pending)
        self.assertEqual(self.client.get(room_url).status_code, 404)
        self.client.force_login(self.other)
        self.client.post(reverse("withdraw_recruit", args=[recruit.pk]))
        self.assertEqual(self.client.get(room_url).status_code, 404)
        self.assertEqual(self.client.post(room_url, {"text": "拒否される投稿"}).status_code, 404)
        self.assertEqual(RecruitChatMessage.objects.filter(room__recruit=recruit).count(), 2)
