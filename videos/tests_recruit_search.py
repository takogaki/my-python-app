from datetime import datetime, timedelta, timezone as utc

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Recruit, RecruitBlock, RecruitParticipant
from .tests import make_recruit, make_user


class RecruitSearchTests(TestCase):
    def setUp(self):
        self.owner = make_user("search_owner")
        self.viewer = make_user("search_viewer")
        self.client.force_login(self.viewer)

    def search(self, **filters):
        return self.client.get(reverse("feed"), {"mode": "recruits", "search_version": "1", **filters})

    def ids(self, **filters):
        return [recruit.pk for recruit in self.search(**filters).context["page"]]

    def test_keywords_categories_and_public_areas_combine(self):
        target = make_recruit(self.owner, title="Search Tokyo", description="COFFEE #fixture", category="cafe",
                              prefecture="東京都", municipality="131041")
        make_recruit(self.owner, title="Coffee", category="sports", prefecture="東京都")
        make_recruit(self.owner, title="Tokyo Coffee", category="cafe", prefecture="大阪府")
        self.assertEqual(self.ids(q="cOffee　fixture", category=["drink", "cafe"], municipality=["131041"]), [target.pk])
        self.assertEqual(self.ids(prefecture=["東京都"], municipality=["131041"], q="tokyo"), [target.pk])
        self.assertContains(self.search(q="search"), "を解除")

    def test_budget_states_and_event_capacity_do_not_redefine_capacity(self):
        free = make_recruit(self.owner, host_attends=True, max_people=2, budget_state="fixed", budget_yen=0)
        paid = make_recruit(self.owner, host_attends=False, max_people=3, budget_state="fixed", budget_yen=1000)
        undecided = make_recruit(self.owner, budget_state="undecided")
        legacy = make_recruit(self.owner)
        self.assertEqual(set(self.ids(people=["small"])), {free.pk, paid.pk})
        self.assertEqual(self.ids(budget=["1000"]), [paid.pk])
        self.assertEqual(self.ids(budget=["free"]), [free.pk])
        self.assertEqual(self.ids(budget=["undecided"]), [undecided.pk])
        self.assertEqual(self.ids(sort="budget")[:2], [free.pk, paid.pk])
        self.assertIsNone(legacy.event_capacity)
        self.assertEqual(free.remaining_count, 2)

    def test_stable_20_per_page_and_no_private_data(self):
        fixtures = [make_recruit(self.owner, title=f"Synthetic {i}", place="HiddenVenue-Unique",
                                 latitude=35.123456, longitude=139.123456) for i in range(25)]
        Recruit.objects.filter(user=self.owner).update(created_at=timezone.now())
        self.assertEqual(self.ids(page=1), [item.pk for item in fixtures[-20:]][::-1])
        self.assertEqual(self.ids(page=2), [item.pk for item in fixtures[:-20]][::-1])
        self.assertEqual(self.ids(q="HiddenVenue-Unique"), [])
        response = self.search()
        self.assertNotContains(response, "35.123456")
        self.assertIn("no-store", response["Cache-Control"])
        RecruitBlock.objects.create(blocker=self.owner, blocked=self.viewer)
        self.assertEqual(self.search().context["page"].paginator.count, 0)

    def test_japan_date_and_time_filters_and_validation(self):
        tomorrow = timezone.localdate() + timedelta(days=2)
        start = datetime(tomorrow.year, tomorrow.month, tomorrow.day, 15, 30, tzinfo=utc.utc)
        event = make_recruit(self.owner, start_time=start)
        selected_day = (tomorrow + timedelta(days=1)).isoformat()
        self.assertEqual(self.ids(day="date", date_from=selected_day, time=["late"]), [event.pk])
        self.assertEqual(self.ids(day="date", date_from=tomorrow.isoformat()), [])
        response = self.search(day="period", date_from="invalid")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)

    def test_verification_is_an_explicit_new_requirement(self):
        application = make_recruit(self.owner, verified_only=True)
        normal = make_recruit(self.owner)
        self.assertEqual(self.ids(verified_only="on"), [application.pk])
        self.assertEqual(self.ids(eligible="on"), [normal.pk])
        self.client.post(reverse("apply_recruit", args=[application.pk]))
        self.assertFalse(application.participants.exists())
        response = self.client.post(reverse("recruit_create"), {"category": "cafe", "title": "限定", "verified_only": "on"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Recruit.objects.filter(title="限定").exists())

    @override_settings(RECRUIT_SHARE_MEETING_DETAILS=True)
    def test_online_information_requires_current_approved_participation(self):
        now = timezone.now()
        secret = "https://example.invalid/synthetic-private-join"
        recruit = make_recruit(self.owner, event_format="online", online_join_details=secret,
                               start_time=now + timedelta(hours=1), end_time=now + timedelta(hours=2),
                               meeting_release="approval")
        self.assertEqual(self.ids(event_format=["online"]), [recruit.pk])
        self.assertEqual(self.ids(q="synthetic-private-join"), [])
        meeting = reverse("recruit_meeting", args=[recruit.pk])
        self.assertEqual(self.client.get(meeting).status_code, 404)
        participation = RecruitParticipant.objects.create(recruit=recruit, user=self.viewer, status="approved")
        response = self.client.get(meeting)
        self.assertContains(response, secret)
        self.assertNotContains(response, f'href="{secret}"')
        self.assertIn("no-store", response["Cache-Control"])
        with self.settings(RECRUIT_SHARE_MEETING_DETAILS=False):
            self.assertEqual(self.client.get(meeting).status_code, 404)
        self.assertNotContains(self.client.get(reverse("recruit_detail", args=[recruit.pk])), secret)
        participation.status = "cancelled"
        participation.save(update_fields=["status"])
        self.assertEqual(self.client.get(meeting).status_code, 404)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(meeting), secret)
