import logging

from django.conf import settings
from django.contrib.sessions.middleware import SessionMiddleware
from django.db import InterfaceError, OperationalError

logger = logging.getLogger("myproject.optional_statistics")


class VisitorSessionMiddleware(SessionMiddleware):
    """Count successful HTML visits without requiring a session on error paths."""

    def process_response(self, request, response):
        session = request.session
        track_visit = (
            request.method == "GET"
            and response.status_code == 200
            and response.get("Content-Type", "").startswith("text/html")
            and settings.SESSION_COOKIE_NAME not in request.COOKIES
            and not session.session_key
            and not session.modified
        )
        if not track_visit:
            return super().process_response(request, response)

        session["visitor"] = True
        try:
            return super().process_response(request, response)
        except (OperationalError, InterfaceError) as error:
            # Only this optional, newly created session is eligible for fallback.
            logger.warning("Visitor tracking unavailable (%s)", type(error).__name__)
            return response
