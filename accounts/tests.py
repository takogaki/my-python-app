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
