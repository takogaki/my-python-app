import re

from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from .models import Recruit, RecruitPreference
from .tests import make_recruit, make_user


class RecruitApplyFormTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("apply_fixture_owner")
        self.member = make_user("apply_fixture_member")

    def login(self, user):
        client = Client(enforce_csrf_checks=True)
        form = client.get(reverse("accounts:login"), secure=True)
        response = client.post(reverse("accounts:login"), {
            "username": user.username, "password": "test-password",
            "csrfmiddlewaretoken": self.token(form.content),
        }, secure=True, HTTP_ORIGIN="https://testserver")
        self.assertEqual(response.status_code, 302)
        return client

    @staticmethod
    def token(html):
        return re.search(rb'name="csrfmiddlewaretoken" value="([^"]+)"', html).group(1).decode()

    def test_https_detail_form_works_without_origin_and_keeps_csrf_protection(self):
        owner = self.login(self.owner)
        create_url = reverse("recruit_create")
        form = owner.get(create_url, secure=True)
        result = owner.post(create_url, {
            "title": "公開フォーム試験", "category": "cafe",
            "csrfmiddlewaretoken": self.token(form.content),
        }, secure=True, HTTP_ORIGIN="https://testserver")
        self.assertEqual(result.status_code, 302)
        recruit = Recruit.objects.get(user=self.owner)
        detail_url = reverse("recruit_detail", args=[recruit.pk])
        applicant = self.login(self.member)
        detail = applicant.get(detail_url, secure=True)
        self.assertEqual(detail.headers["Referrer-Policy"], "same-origin")
        button = re.search(rb'<form id="apply-form"[^>]*action="([^"]+)".*?</form>', detail.content, re.S)
        self.assertIsNotNone(button)
        target, data = button.group(1).decode(), {"csrfmiddlewaretoken": self.token(button.group())}
        for headers in ({}, {"HTTP_REFERER": "https://example.test/"}):
            response = applicant.post(target, data, secure=True, **headers)
            self.assertContains(response, "アクセスできません", status_code=403)
        self.assertFalse(recruit.participants.exists())

        response = applicant.post(target, data, secure=True, HTTP_REFERER="https://testserver" + detail_url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, detail_url)
        self.assertContains(applicant.get(detail_url, secure=True), "応募しました")
        self.assertTrue(recruit.participants.filter(user=self.member, status="pending").exists())
        self.assertContains(owner.get(reverse("recruit_participants", args=[recruit.pk]), secure=True), self.member.username)
        applicant.post(target, data, secure=True, HTTP_REFERER="https://testserver" + detail_url)
        self.assertEqual(recruit.participants.count(), 1)

    def test_applicant_restriction_hides_button_and_remains_enforced(self):
        recruit = make_recruit(self.owner, audience_mode="none")
        RecruitPreference.objects.create(user=self.member, restricted=True)
        self.client.force_login(self.member)
        response = self.client.get(reverse("recruit_detail", args=[recruit.pk]))
        self.assertNotContains(response, 'id="apply-form"')
        self.assertContains(response, "現在、新規応募はできません。")
        self.assertEqual(self.client.post(reverse("apply_recruit", args=[recruit.pk])).status_code, 403)
        self.assertFalse(recruit.participants.exists())
