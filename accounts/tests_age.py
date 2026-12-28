from datetime import date
from unittest.mock import patch

from django.test import Client, TestCase
from django.urls import reverse

from videos.models import RecruitBlock, RecruitPreference
from .models import CustomUser, Match, Profile
from .tests_profile import full_form, member


class AgeTests(TestCase):
    def test_calendar(self):
        user = CustomUser(birth_date=date(1992, 2, 29))
        for day, label in [
            (date(2024, 2, 28), "31歳"), (date(2024, 2, 29), "32歳"),
            (date(2024, 3, 1), "32歳"), (date(2025, 2, 28), "32歳"),
            (date(2025, 3, 1), "33歳"),
        ]:
            with patch("accounts.models.timezone.localdate", return_value=day):
                self.assertEqual(user.age_label, label)
        for value in (None, "invalid", date.max):
            user.birth_date = value
            self.assertEqual(user.age_label, "年齢未設定")

    def test_visibility(self):
        viewer, owner = member("ageviewer"), member("ageowner")
        Profile.objects.filter(user=owner).update(show_age=True)
        detail = reverse("accounts:user_detail", args=[owner.username])
        listing = reverse("accounts:user_list")
        label = owner.age_label
        for path in (detail, listing):
            self.assertNotIn(label.encode(), Client().get(path).content)
        self.client.force_login(viewer)

        def check():
            for path in (detail, listing):
                response = self.client.get(path)
                self.assertContains(response, label)
                self.assertIn("no-store", response["Cache-Control"])
                self.assertNotContains(response, "1995-03-05")
                self.assertNotContains(response, "birth_date")
            api = self.client.get(reverse("user_messages:unread_count"))
            self.assertNotContains(api, "1995-03-05")
            self.assertNotContains(api, "birth_date")

        check()
        match = Match.objects.create(user1=viewer, user2=owner)
        check()
        match.delete()
        check()
        for a, b in ((viewer, owner), (owner, viewer)):
            block = RecruitBlock.objects.create(blocker=a, blocked=b)
            self.assertEqual(self.client.get(detail).status_code, 404)
            self.assertNotContains(self.client.get(listing), label)
            block.delete()
        pref = RecruitPreference.objects.create(user=owner, restricted=True)
        self.assertNotContains(self.client.get(detail), label)
        pref.delete()
        with patch("accounts.profile_visibility.cache") as counter:
            counter.add.return_value = False
            counter.incr.return_value = 61
            self.assertNotContains(self.client.get(detail), label)
            counter.incr.side_effect = ValueError
            self.assertNotContains(self.client.get(detail), label)
        owner.birth_date = None
        owner.save(update_fields=["birth_date"])
        self.assertContains(self.client.get(detail), "年齢未設定")
        owner.is_active = False
        owner.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(detail).status_code, 404)
        owner.delete()
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_verified_edit(self):
        owner = member("verifiedage")
        owner.verification_status = "verified"
        owner.save(update_fields=["verification_status"])
        self.client.force_login(owner)
        data = full_form(owner.username) | {"birth_date": "2000-01-01", "birth_date_input": "20000101"}
        self.assertEqual(self.client.post(reverse("accounts:profile_edit"), data).status_code, 302)
        owner.refresh_from_db()
        self.assertEqual(owner.birth_date, date(1995, 3, 5))
        self.assertTrue(owner.is_verified)
