from unittest.mock import patch

from django.contrib.sessions.backends.db import SessionStore
from django.core.cache import cache
from django.db import InterfaceError, OperationalError
from django.test import RequestFactory, TestCase
from redis.exceptions import ConnectionError

from .context_processors import user_count, visitor_counts
from .models import CustomUser


class DisplayStatisticsTests(TestCase):
    def setUp(self):
        self.addCleanup(cache.clear)
        cache.clear()

    def test_counts_use_one_session_scan_and_are_cached_between_requests(self):
        user = CustomUser.objects.create_user(username="statistics-user", is_active=True)
        for _ in range(2):
            session = SessionStore()
            session["_auth_user_id"] = str(user.pk)
            session.create()

        request = RequestFactory().get("/")
        with self.assertNumQueries(3):
            self.assertEqual(user_count(request), {"user_count": 1})
            self.assertEqual(visitor_counts(request), {
                "active_visitors_count": 2, "logged_in_users_count": 1,
            })
        with self.assertNumQueries(0), patch(
            "accounts.context_processors.cache.get", side_effect=AssertionError,
        ):
            user_count(request)
            visitor_counts(request)
        with self.assertNumQueries(0):
            user_count(RequestFactory().get("/"))
            visitor_counts(RequestFactory().get("/"))

    def test_redis_and_database_failure_are_optional_and_recovery_is_not_cached(self):
        for error in (OperationalError, InterfaceError):
            with (
                self.subTest(error=error),
                patch("accounts.context_processors.cache.get", side_effect=ConnectionError("private")),
                patch("accounts.context_processors.CustomUser.objects.filter", side_effect=error("private")),
                patch("accounts.context_processors.Session.objects.filter", side_effect=error("private")),
                self.assertLogs("myproject.optional_statistics", "WARNING") as logs,
            ):
                request = RequestFactory().get("/")
                self.assertEqual(user_count(request), {"user_count": None})
                self.assertEqual(visitor_counts(request), {
                    "active_visitors_count": None, "logged_in_users_count": None,
                })
            self.assertIn(error.__name__, " ".join(logs.output))
            self.assertNotIn("private", " ".join(logs.output))
        with patch("accounts.context_processors.cache.get", side_effect=ConnectionError("private")):
            self.assertEqual(user_count(RequestFactory().get("/")), {"user_count": 0})

    def test_normal_page_displays_unavailable_when_statistics_fail(self):
        with (
            patch("accounts.context_processors.CustomUser.objects.filter", side_effect=OperationalError),
            patch("accounts.context_processors.Session.objects.filter", side_effect=InterfaceError),
        ):
            self.assertContains(self.client.get("/blog/"), "取得できません", status_code=200)
