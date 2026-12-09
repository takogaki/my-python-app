import logging
import sys

from django.core import mail
from django.test import RequestFactory, SimpleTestCase, override_settings

from .error_notifications import SafeAdminEmailHandler


class ErrorNotificationTests(SimpleTestCase):
    @override_settings(ADMINS=[("SPIRYTUS", "ops@example.test")])
    def test_error_email_omits_request_and_exception_payloads(self):
        request = RequestFactory().post(
            "/private/account/?email=private-query",
            {"csrfmiddlewaretoken": "private-csrf", "password": "private-password"},
            HTTP_COOKIE="sessionid=private-cookie",
            HTTP_AUTHORIZATION="Bearer private-auth",
        )
        try:
            raise ValueError("private-exception postgresql://private-database")
        except ValueError:
            record = logging.LogRecord(
                "django.request", logging.ERROR, __file__, 1, "private-message", (), sys.exc_info(),
            )
        record.request = request
        record.status_code = 500
        SafeAdminEmailHandler().emit(record)
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ["ops@example.test"])
        self.assertIn("ValueError", email.body)
        self.assertIn("HTTP status: 500", email.body)
        self.assertIn("test_error_email_omits_request_and_exception_payloads", email.body)
        self.assertNotIn("private-", email.body + email.subject)
        self.assertFalse(email.alternatives)

    @override_settings(
        ADMINS=[("SPIRYTUS", "ops@example.test")],
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        EMAIL_HOST="127.0.0.1",
        EMAIL_PORT=2525,
    )
    def test_smtp_connection_failure_does_not_escape_error_handler(self):
        from unittest.mock import patch

        record = logging.LogRecord("django.request", logging.ERROR, __file__, 1, "test", (), None)
        with patch("django.core.mail.backends.smtp.EmailBackend.connection_class",
                   side_effect=ConnectionRefusedError) as connection:
            SafeAdminEmailHandler().emit(record)
        connection.assert_called_once()

    @override_settings(
        ADMINS=[("SPIRYTUS", "ops@example.test")],
        ERROR_NOTIFICATION_ENVIRONMENT="staging",
    )
    def test_response_without_exception_reports_diagnostic_metadata(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from unittest.mock import patch
        from django.urls import resolve

        request = RequestFactory().get(
            "/feed/?token=private-query",
            HTTP_RNDR_ID="private-invalid-header",
        )
        request.resolver_match = resolve("/feed/")
        record = logging.LogRecord("django.request", logging.ERROR, __file__, 1, "private-message", (), None)
        record.request = request
        record.status_code = 500
        record.created = 0
        output = StringIO()
        handler = SafeAdminEmailHandler()
        with patch.dict("os.environ", {"RENDER_GIT_COMMIT": "a" * 40, "RENDER": "true"}), redirect_stderr(output):
            handler.emit(record)
            handler.emit(record)
        expected = (
            "Occurred at: 1970-01-01T00:00:00.000+00:00",
            "Environment: staging",
            "Commit: " + "a" * 40,
            "HTTP status: 500",
            "HTTP method: GET",
            "Route: feed/",
            "Request ID: " + request._error_notification_id,
            "Origin: response without recorded exception",
            "Exception: unavailable",
            "Occurrences in this notification: 1",
        )
        self.assertEqual(len(mail.outbox), 2)
        for field in expected:
            self.assertIn(field, output.getvalue())
            for message in mail.outbox:
                self.assertIn(field, message.body)
        self.assertNotIn("private-", output.getvalue())
        self.assertNotIn("private-", mail.outbox[0].body)
