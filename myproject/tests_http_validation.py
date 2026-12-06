from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile

from user_messages.models import Message


class HttpValidationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="validation-user", is_active=True, agreed_terms_at=timezone.now(),
        )
        Profile.objects.update_or_create(user=self.user, defaults={"profile_image": "profiles/person.jpg"})

    def test_location_rejects_non_objects_and_out_of_range_numbers(self):
        self.client.force_login(self.user)
        url = reverse("locations:update_location")
        for payload in ["[]", "null", '{"latitude":true,"longitude":0}', '{"latitude":0,"longitude":1e300}']:
            self.assertEqual(self.client.post(url, payload, content_type="application/json").status_code, 400)

    def test_notice_ids_reject_non_objects_and_malformed_ids(self):
        url = reverse("diary:mark_site_notices_read")
        for auth in (False, True):
            if auth:
                self.client.force_login(self.user)
            for payload in ["[]", '{"notice_ids":[{}]}', '{"notice_ids":[9223372036854775808]}']:
                self.assertEqual(self.client.post(url, payload, content_type="application/json").status_code, 400)

    def test_message_reply_without_match_renders_sender(self):
        sender = get_user_model().objects.create_user(username="former-match", is_active=True)
        message = Message.objects.create(sender=sender, recipient=self.user, content="本文")
        self.client.force_login(self.user)
        response = self.client.get(reverse("user_messages:message_reply", args=[message.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["target_user"], sender)
