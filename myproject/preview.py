"""Keep unreleased calls private on Render, including legacy routes."""
import os

from django.conf import settings
from django.http import Http404
from django.shortcuts import redirect
from django.utils.deprecation import MiddlewareMixin

from random_call.config import account_allowed


def permitted(user, random_call):
    if not os.environ.get("RENDER") and settings.DJANGO_ENV != "production":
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
