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

    def test_personal_criteria_are_session_scoped_and_not_in_redirect(self):
        first = make_recruit(self.owner, title="Compatibility pending")
        second = make_recruit(self.owner, title="Compatibility open")
        RecruitParticipant.objects.create(recruit=first, user=self.viewer, status="pending")
        url = reverse("feed") + "?mode=recruits&search_version=1"
        submitted = self.client.post(url, {"eligible": "on", "q": "Compatibility"})
        self.assertEqual(submitted.status_code, 302)
        self.assertNotIn("eligible", submitted["Location"])
        self.assertEqual([r.pk for r in self.client.get(submitted["Location"]).context["page"]], [second.pk])
        self.client.logout()
        self.client.force_login(self.owner)
        self.assertEqual(set(r.pk for r in self.client.get(submitted["Location"]).context["page"]), {first.pk, second.pk})

    @override_settings(RECRUIT_SHARE_MEETING_DETAILS=True)
    def test_online_edit_pauses_existing_release_and_does_not_notify_secret(self):
        now = timezone.localtime()
        start, end = now + timedelta(hours=2), now + timedelta(hours=4)
        recruit = make_recruit(self.owner, start_time=start, end_time=end,
                               event_format="online", online_join_details="Old private value",
                               meeting_published=True, meeting_notification_sent=True)
        RecruitParticipant.objects.create(recruit=recruit, user=self.viewer, status="approved")
        self.client.force_login(self.owner)
        response = self.client.post(reverse("recruit_edit", args=[recruit.pk]), {
            "title": recruit.title, "category": recruit.category, "max_people": "2",
            "start_time": start.isoformat(), "end_time": end.isoformat(), "meeting_release": "approval",
            "event_format": "online", "online_join_details": "Replacement private value",
        })
        self.assertEqual(response.status_code, 302)
        recruit.refresh_from_db()
        self.assertTrue(recruit.meeting_paused)
        self.assertFalse(recruit.meeting_published)
        self.assertFalse(recruit.meeting_notification_sent)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(reverse("recruit_meeting", args=[recruit.pk])).status_code, 404)

    def test_eligible_and_apply_both_exclude_closed_window_or_previous_application(self):
        now = timezone.now()
        closed = make_recruit(self.owner, expires_at=now)
        pending = make_recruit(self.owner)
        RecruitParticipant.objects.create(recruit=pending, user=self.viewer, status="pending")
        available = make_recruit(self.owner)
        self.assertEqual(self.ids(eligible="on"), [available.pk])
        for recruit in (closed, pending, available):
            self.client.post(reverse("apply_recruit", args=[recruit.pk]))
        self.assertEqual(closed.participants.count(), 0)
        self.assertEqual(pending.participants.count(), 1)
        self.assertEqual(available.participants.count(), 1)

    def test_verified_creation_approval_and_lost_status_before_approval(self):
        self.owner.verification_status = "verified"
        self.owner.save(update_fields=["verification_status"])
        self.viewer.verification_status = "verified"
        self.viewer.save(update_fields=["verification_status"])
        self.client.force_login(self.owner)
        response = self.client.post(reverse("recruit_create"), {
            "category": "outdoor", "subcategory": "outdoor-2", "title": "Verified synthetic event",
            "verified_only": "on",
        })
        self.assertEqual(response.status_code, 302)
        recruit = Recruit.objects.get(title="Verified synthetic event")
        self.assertTrue(recruit.verified_only)
        self.client.force_login(self.viewer)
        self.client.post(reverse("apply_recruit", args=[recruit.pk]))
        participant = recruit.participants.get(user=self.viewer)
        approval = reverse("approve_recruit_participant", args=[participant.pk])
        self.assertEqual(self.client.post(approval).status_code, 404)
        self.viewer.verification_status = "unverified"
        self.viewer.save(update_fields=["verification_status"])
        self.client.force_login(self.owner)
        self.client.post(approval)
        participant.refresh_from_db()
        self.assertEqual(participant.status, "pending")
        self.viewer.verification_status = "verified"
        self.viewer.save(update_fields=["verification_status"])
        self.client.post(approval)
        participant.refresh_from_db()
        self.assertEqual(participant.status, "approved")

    def test_hierarchy_narrows_a_parent_without_losing_other_whole_parents(self):
        specific = make_recruit(self.owner, category="drink", subcategory="drink-1",
                                prefecture="東京都", municipality="131041")
        make_recruit(self.owner, category="drink", subcategory="drink-2",
                     prefecture="東京都", municipality="131130")
        other = make_recruit(self.owner, category="karaoke", prefecture="千葉県")
        self.assertEqual(set(self.ids(category=["drink", "karaoke"], subcategory=["drink-1"],
                                      prefecture=["東京都", "千葉県"], municipality=["131041"])),
                         {specific.pk, other.pk})
        self.assertEqual(len(self.ids(category=["drink"], prefecture=["東京都"])), 2)
        self.assertTrue(self.search(subcategory=["not-a-subcategory"]).context["form"].errors)

    def test_personal_history_is_immutable_across_subsequent_searches(self):
        event = make_recruit(self.owner)
        RecruitParticipant.objects.create(recruit=event, user=self.viewer, status="pending")
        url = reverse("feed") + "?mode=recruits&search_version=1"
        first = self.client.post(url, {"application": "pending"})["Location"]
        second = self.client.post(url, {"eligible": "on"})["Location"]
        self.assertNotEqual(first, second)
        self.assertEqual(self.client.get(second).context["page"].paginator.count, 0)
        self.assertEqual(self.client.get(first).context["page"].paginator.count, 1)
        self.client.logout()
        self.assertNotIn("recruit_personal_search", self.client.session)

    @override_settings(RECRUIT_SHARE_MEETING_DETAILS=True)
    def test_revocation_preserves_approval_and_blocks_direct_private_routes(self):
        from notifications.models import Notification

        now = timezone.now()
        recruit = make_recruit(self.owner, verified_only=True, event_format="online",
                               online_join_details="Synthetic invitation", meeting_release="approval",
                               start_time=now + timedelta(hours=1), end_time=now + timedelta(hours=2))
        self.viewer.verification_status = "verified"
        self.viewer.save(update_fields=["verification_status"])
        member = RecruitParticipant.objects.create(recruit=recruit, user=self.viewer, status="approved")
        meeting = reverse("recruit_meeting", args=[recruit.pk])
        chat = reverse("recruit_chat", args=[recruit.pk])
        self.assertContains(self.client.get(meeting), "Synthetic invitation")
        self.assertEqual(self.client.get(chat).status_code, 200)
        self.viewer.verification_status = "unverified"
        with self.captureOnCommitCallbacks(execute=True):
            self.viewer.save(update_fields=["verification_status"])
        self.assertTrue(Notification.objects.filter(recipient=self.owner, verb__contains="一時停止").exists())
        self.assertEqual(self.client.get(meeting).status_code, 404)
        self.assertEqual(self.client.get(chat).status_code, 404)
        self.assertEqual(self.client.post(chat, {"text": "Blocked"}).status_code, 404)
        member.refresh_from_db()
        self.assertEqual(member.status, "approved")
        self.assertEqual(recruit.approved_count, 1)
        self.viewer.verification_status = "verified"
        self.viewer.save(update_fields=["verification_status"])
        self.assertEqual(self.client.get(meeting).status_code, 200)
        member.status = "cancelled"
        member.save(update_fields=["status"])
        self.assertEqual(self.client.get(chat).status_code, 404)

    @override_settings(RECRUIT_SHARE_MEETING_DETAILS=True)
    def test_kyc_submission_status_sync_revokes_and_restores_recruit_access(self):
        from accounts.models import KYCSubmission
        from notifications.models import Notification

        now = timezone.now()
        recruit = make_recruit(self.owner, verified_only=True, event_format="online",
                               online_join_details="Synthetic review fixture", meeting_release="approval",
                               start_time=now + timedelta(hours=1), end_time=now + timedelta(hours=2))
        submission = KYCSubmission.objects.create(user=self.viewer, status="approved")
        member = RecruitParticipant.objects.create(recruit=recruit, user=self.viewer, status="approved")
        meeting = reverse("recruit_meeting", args=[recruit.pk])
        chat = reverse("recruit_chat", args=[recruit.pk])
        self.assertEqual(self.client.get(chat).status_code, 200)
        self.assertContains(self.client.get(meeting), "Synthetic review fixture")
        with self.captureOnCommitCallbacks(execute=True):
            submission.status = "rejected"
            submission.save(update_fields=["status"])
        self.assertEqual(self.client.get(chat).status_code, 404)
        self.assertEqual(self.client.get(meeting).status_code, 404)
        for recipient in (self.owner, self.viewer):
            self.assertTrue(Notification.objects.filter(recipient=recipient, verb__contains="一時停止").exists())
        self.assertFalse(Notification.objects.filter(verb__contains="Synthetic review fixture").exists())
        submission.status = "approved"
        submission.save(update_fields=["status"])
        member.refresh_from_db()
        self.assertEqual(member.status, "approved")
        self.assertEqual(self.client.get(chat).status_code, 200)
