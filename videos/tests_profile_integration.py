from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounts.models import JobCategory, ProfileTag, Tag, TagCategory

from .models import Recruit
from .tests import PLACE, make_user


class RecruitmentProfileIntegrationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("integration-owner")
        self.applicant = make_user("integration-applicant")
        self.industry = JobCategory.objects.create(name="建設・建築")
        self.tag = Tag.objects.create(
            category=TagCategory.objects.create(name="趣味"),
            name="カラオケ",
        )
        self.fields = {
            "title": "プロフィール条件を指定した募集",
            "category": "cafe",
            "place": PLACE,
            "audience_industries": [self.industry.pk],
            "required_tags": [self.tag.pk],
        }

    def create(self, mode):
        self.client.force_login(self.owner)
        create = reverse("recruit_create")
        self.assertContains(self.client.get(create), self.tag.name)
        self.assertContains(self.client.get(create), self.industry.name)
        self.assertEqual(self.client.post(create, self.fields | {"audience_mode": mode}).status_code, 302)
        return Recruit.objects.get(title=self.fields["title"])

    def test_required_conditions_use_current_consent_and_keep_meeting_private(self):
        recruit = self.create("required")
        edit = self.client.get(reverse("recruit_edit", args=[recruit.pk]))
        self.assertContains(edit, self.tag.name)
        self.assertEqual(edit.context["selected_audience_mode"], "required")
        self.assertEqual(edit.context["audience_industry_ids"], {self.industry.pk})
        self.client.force_login(self.applicant)
        feed = reverse("feed")
        apply = reverse("apply_recruit", args=[recruit.pk])
        self.client.post(apply)
        self.assertFalse(recruit.participants.exists())
        self.assertNotContains(self.client.get(feed, {"mode": "recruits", "eligible": 1}), recruit.title)

        profile = self.applicant.profile
        profile.industry = self.industry
        profile.allow_matching = True
        profile.save(update_fields=["industry", "allow_matching"])
        ProfileTag.objects.create(profile=profile, tag=self.tag, level=2)
        results = self.client.get(feed, {"mode": "recruits", "eligible": 1, "industry_match": 1})
        self.assertContains(results, recruit.title)
        self.assertNotContains(results, PLACE)
        self.assertContains(self.client.get(feed, {
            "mode": "recruits", "job_category": self.industry.pk,
        }), recruit.title)
        self.client.post(apply)
        participation = recruit.participants.get(user=self.applicant)
        self.assertEqual(participation.status, "pending")
        self.assertEqual(self.client.get(reverse("recruit_meeting", args=[recruit.pk])).status_code, 404)

    def test_preferred_conditions_are_not_a_barrier_to_application(self):
        recruit = self.create("preferred")
        self.client.force_login(self.applicant)
        self.assertNotContains(self.client.get(reverse("feed"), {
            "mode": "recruits", "matching": 1,
        }), recruit.title)
        self.client.post(reverse("apply_recruit", args=[recruit.pk]))
        self.assertTrue(recruit.participants.filter(user=self.applicant, status="pending").exists())
