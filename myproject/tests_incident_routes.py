from contextlib import redirect_stderr
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.exceptions import BadRequest, PermissionDenied
from django.db import InterfaceError, OperationalError
from django.urls import path

from .urls import handler400, handler403, handler404, handler500, urlpatterns as project_urls
from django.test import Client, TestCase, override_settings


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


    @override_settings(ROOT_URLCONF=__name__, ADMINS=[("SPIRYTUS", "ops@example.test")])
    def test_error_pages_do_not_access_database_cache_or_session(self):
        client = Client(raise_request_exception=False, enforce_csrf_checks=True)
        client.cookies["sessionid"] = "synthetic-existing-session"
        with (
            patch("django.contrib.sessions.backends.db.SessionStore.load", side_effect=AssertionError),
            patch("django.contrib.sessions.backends.db.SessionStore.save", side_effect=AssertionError),
            patch("accounts.context_processors.cache.get", side_effect=AssertionError),
            redirect_stderr(StringIO()) as logs,
            self.assertNumQueries(0),
        ):
            for route, status in (
                ("/wp-includes/missing.php", 404),
                ("/incident-bad-request/", 400),
                ("/incident-forbidden/", 403),
                ("/incident-server-error/", 500),
            ):
                with self.subTest(route=route):
                    if status != 404:
                        # The view errors below are generated without authenticating a user.
                        client.cookies.pop("sessionid", None)
                    response = client.get(route)
                    self.assertContains(response, f"{status} ", status_code=status)

            response = client.post("/accounts/contact-eden/")
            self.assertEqual(response.status_code, 403)

        self.assertEqual(len(mail.outbox), 1)
        for payload in (logs.getvalue(), mail.outbox[0].body):
            self.assertIn("Origin: exception", payload)
            self.assertIn("InterfaceError", payload)
            self.assertNotIn("private synthetic detail", payload)

    def test_visit_tracking_failure_does_not_change_successful_page(self):
        with patch(
            "django.contrib.sessions.backends.db.SessionStore.save",
            side_effect=OperationalError("private synthetic detail"),
        ), self.assertLogs("myproject.optional_statistics", "WARNING") as logs:
            self.assertEqual(self.client.get("/robots.txt").status_code, 200)
            self.assertEqual(self.client.get("/feed/").status_code, 200)
        self.assertIn("OperationalError", logs.output[0])
        self.assertNotIn("private synthetic detail", logs.output[0])


def bad_request_view(request):
    raise BadRequest("synthetic")


def forbidden_view(request):
    raise PermissionDenied("synthetic")


def server_error_view(request):
    raise InterfaceError("private synthetic detail")


urlpatterns = [
    *project_urls,
    path("incident-bad-request/", bad_request_view),
    path("incident-forbidden/", forbidden_view),
    path("incident-server-error/", server_error_view),
]
