from contextlib import redirect_stderr
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.db import OperationalError
from django.test import Client, TestCase, override_settings

from .error_notifications import SafeAdminEmailHandler


@override_settings(DEBUG=False)
class IncidentRouteTests(TestCase):
    def test_representative_paths(self):
        for method, path, status in (
            ("post", "/xmlrpc.php", 404),
            ("get", "/wp-admin/", 404),
            ("get", "/wp-content/", 404),
            ("get", "/wp-includes/", 404),
            ("get", "/wp-login.php", 404),
            ("get", "/spirytus-missing.txt", 404),
            ("get", "/api/spirytus-missing/", 404),
            ("get", "/wp-includes/synthetic.php", 404),
            ("get", "/favicon.ico", 404),
            ("get", "/.well-known/synthetic", 404),
            ("get", "/feed", 301),
            ("get", "/feed/", 200),
            ("get", "/feed/synthetic", 404),
            ("get", "/media/synthetic.jpg", 404),
        ):
            with self.subTest(method=method, path=path):
                self.assertEqual(getattr(self.client, method)(path).status_code, status)


    @override_settings(ADMINS=[("SPIRYTUS", "ops@example.test")])
    def test_db_error_rendering_404_is_reported_as_exception(self):
        output = StringIO()
        client = Client(raise_request_exception=False)
        records = []
        emit = SafeAdminEmailHandler.emit

        def capture(handler, record):
            records.append(record)
            emit(handler, record)

        with (
            patch.object(SafeAdminEmailHandler, "emit", capture),
            patch("myproject.middleware.Session.objects.filter", side_effect=OperationalError("private synthetic detail")),
            patch("django.contrib.sessions.backends.db.SessionStore.create"),
            redirect_stderr(output),
        ):
            response = client.get("/spirytus-missing.txt")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(len(records), 1)
        self.assertIsNone(records[0].exc_info)
        self.assertEqual(records[0].funcName, "log_response")
        self.assertEqual(len(mail.outbox), 1)
        for payload in (output.getvalue(), mail.outbox[0].body):
            self.assertIn("Origin: exception", payload)
            self.assertIn("OperationalError", payload)
            self.assertIn("get_active_visitors_count", payload)
            self.assertNotIn("private synthetic detail", payload)

    def test_unsafe_request_with_missing_csrf_is_rejected(self):
        response = Client(enforce_csrf_checks=True).post("/accounts/contact-eden/")
        self.assertEqual(response.status_code, 403)
