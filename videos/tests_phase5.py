from django.test import TestCase, override_settings
from django.urls import reverse

from .models import RecruitParticipant
from .tests import PLACE, make_recruit, make_user


@override_settings(RECRUIT_SHARE_MEETING_DETAILS=False)
class MeetingDisabledLaunchTests(TestCase):
    def test_owner_and_approved_viewer_see_the_correct_launch_state(self):
        owner = make_user("phase5_owner")
        member = make_user("phase5_member")
        recruit = make_recruit(owner, meeting_release="manual")
        RecruitParticipant.objects.create(recruit=recruit, user=member, status="approved")
        def url(name):
            return reverse(name, kwargs={"pk": recruit.pk})

        notice = "参加者への集合場所公開は現在停止中です。"

        self.client.force_login(owner)
        self.assertContains(self.client.get(reverse("recruit_create")), notice)
        self.assertNotContains(self.client.get(reverse("recruit_create")), "承認後に共有")
        detail = self.client.get(url("recruit_detail"))
        self.assertContains(detail, notice)
        self.assertNotContains(detail, 'name="action" value="publish"')
        self.assertContains(self.client.get(url("recruit_meeting")), PLACE)
        self.assertEqual(self.client.post(url("set_meeting_publication"), {"action": "publish"}).status_code, 409)
        recruit.refresh_from_db()
        self.assertFalse(recruit.meeting_published)

        self.client.force_login(member)
        detail = self.client.get(url("recruit_detail"))
        self.assertContains(detail, notice)
        self.assertNotContains(detail, "集合場所を確認する")
        self.assertNotContains(self.client.get(url("recruit_meeting")), PLACE, status_code=404)
