from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from videos.tests import make_user

from .models import KYCSubmission


@override_settings(KYC_SUBMISSIONS_ENABLED=False)
class ProductionKYCIntakeTests(TestCase):
    def test_submissions_are_blocked_before_form_or_storage(self):
        url = reverse("accounts:kyc_submit")
        with patch("accounts.views.KYCForm") as form:
            for request in (self.client.get, self.client.post):
                self.assertEqual(request(url).status_code, 302)
            self.client.force_login(make_user("closed_kyc_intake"))
            for request in (self.client.get, self.client.post):
                self.assertEqual(request(url).status_code, 404)
            form.assert_not_called()
        self.assertFalse(KYCSubmission.objects.exists())


class KYCAdminMediaContainmentTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import Permission

        self.subject = make_user("review_subject")
        self.submission = KYCSubmission.objects.create(
            user=self.subject, id_image="kyc/id/fixture.png", selfie_image="kyc/selfie/fixture.png",
        )
        self.staff = make_user("review_staff")
        self.staff.is_staff = True
        self.staff.save(update_fields=["is_staff"])
        self.staff.user_permissions.add(Permission.objects.get(codename="view_kycsubmission"))

    def test_staff_record_listing_and_detail_never_render_document_urls(self):
        self.client.force_login(self.staff)
        storage = KYCSubmission._meta.get_field("id_image").storage
        with patch.object(storage, "url", side_effect=AssertionError("KYC URL must stay hidden")):
            for name, args in (
                ("admin:accounts_kycsubmission_changelist", []),
                ("admin:accounts_kycsubmission_change", [self.submission.pk]),
            ):
                response = self.client.get(reverse(name, args=args))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "fixture.png")

    def test_direct_admin_upload_cannot_bypass_intake(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        admin = make_user("review_superuser")
        admin.is_staff = True
        admin.is_superuser = True
        admin.save(update_fields=["is_staff", "is_superuser"])
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("admin:accounts_kycsubmission_add")).status_code, 403)
        url = reverse("admin:accounts_kycsubmission_change", args=[self.submission.pk])
        payload = {"status": "pending", "id_image": SimpleUploadedFile("replacement.png", b"test")}
        self.assertEqual(self.client.post(url, payload).status_code, 403)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.id_image.name, "kyc/id/fixture.png")


    def test_legacy_review_posts_cannot_change_verification(self):
        for reviewer in (self.staff, self.subject):
            self.client.force_login(reviewer)
            for decision in ("approve", "reject"):
                url = reverse(f"accounts:admin_kyc_{decision}", args=[self.submission.pk])
                self.assertEqual(self.client.post(url).status_code, 404)
        self.staff.is_superuser = True
        self.staff.save(update_fields=["is_superuser"])
        self.client.force_login(self.staff)
        for decision in ("approve", "reject"):
            url = reverse(f"accounts:admin_kyc_{decision}", args=[self.submission.pk])
            self.assertEqual(self.client.post(url).status_code, 404)
        self.submission.refresh_from_db()
        self.subject.refresh_from_db()
        self.assertEqual(self.submission.status, "pending")
        self.assertNotEqual(self.subject.verification_status, "verified")
