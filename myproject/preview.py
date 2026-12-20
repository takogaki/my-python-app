"""Keep unreleased calls private on Render, including legacy routes."""
import os

from django.conf import settings
from django.http import Http404
from django.shortcuts import redirect
from django.utils.deprecation import MiddlewareMixin

from random_call.config import account_allowed


def permitted(user, random_call):
    # Only the local development configuration bypasses preview restrictions.
    deployed = any(name in os.environ for name in (
        "RENDER", "RENDER_EXTERNAL_HOSTNAME", "RENDER_INTERNAL_HOSTNAME",
        "RENDER_SERVICE_ID", "STAGING_HOST",
    )) or getattr(settings, "STAGING_ACCESS_PASSWORD", None)
    # The global development default is not consent to expose preview routes.
    if (
        not deployed
        and not getattr(settings, "STAGING_HOST", None)
        and getattr(settings, "DJANGO_ENV", None) == "development"
        and os.environ.get("DJANGO_ENV") == "development"
        and os.environ.get("SPIRYTUS_LOCAL_PREVIEW") == "1"
    ):
        return True
    if not user.is_authenticated:
        return False
    return user.is_staff or bool(
        random_call and os.environ.get("RANDOM_CALL_TEST_USER_IDS") and account_allowed(user.pk)
    )


class PreviewMiddleware(MiddlewareMixin):
    def process_view(self, request, view, args, kwargs):
        section = request.resolver_match.namespace
        if section in {"videochat", "random_call"} and not permitted(request.user, section == "random_call"):
            if request.resolver_match.view_name == "videochat:room_list" and request.method == "GET":
                return redirect("feed")
            raise Http404


def preview_sockets(application):
    async def wrapped(scope, receive, send):
        path = scope["path"].lstrip("/")
        if path.startswith(("ws/random-call/", "ws/live/")) and not permitted(
            scope["user"], path.startswith("ws/random-call/")
        ):
            await send({"type": "websocket.close", "code": 4403})
            return
        await application(scope, receive, send)
    return wrapped
