"""Report allowlisted diagnostic metadata as plain text."""
import os
import re
import sys
import traceback
from datetime import datetime, timezone
from uuid import uuid4

from django.conf import settings
from django.core.signals import got_request_exception
from django.utils.log import AdminEmailHandler


def exception_lines(exc_info):
    exception_type, _, stack = exc_info
    lines = [f"Exception: {exception_type.__name__}"]
    for frame, line_number in traceback.walk_tb(stack):
        module = frame.f_globals.get("__name__", "?")
        filename = os.path.basename(frame.f_code.co_filename)
        lines.append(f"  {module}.{frame.f_code.co_name}:{line_number} ({filename})")
    return lines


def capture_request_exception(sender, request, **kwargs):
    # Django's fallback from a broken error handler can later log only the response.
    exc_info = sys.exc_info()
    if exc_info[0] is not None:
        request._error_notification_exception = exception_lines(exc_info)


RECRUIT_SAVE_STAGES = {
    "lookup", "validate", "write_recruit", "save_conditions",
    "save_image", "save_image_reference", "update_participation", "notify", "commit",
}


def capture_recruit_save_failure(request, operation, stage, *, cleanup_pending=False):
    # django.request reports the resulting 503 once. Capture frames while the
    # original exception is active and never attach its message or locals.
    if operation in {"create", "edit"} and stage in RECRUIT_SAVE_STAGES:
        request._recruit_save_failure = (operation, stage, cleanup_pending)
        capture_request_exception(None, request)


class SafeAdminEmailHandler(AdminEmailHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        got_request_exception.connect(
            capture_request_exception, dispatch_uid="spirytus.error_notification_exception",
        )

    def emit(self, record):
        exception = record.exc_info
        lines = [
            f"Occurred at: {datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec='milliseconds')}",
            f"Environment: {settings.ERROR_NOTIFICATION_ENVIRONMENT}",
            f"Logger: {record.name}",
            f"Level: {record.levelname}",
        ]
        commit = os.environ.get("RENDER_GIT_COMMIT", "")
        lines.append(f"Commit: {commit if re.fullmatch(r'[a-f0-9]{40}', commit) else 'unavailable'}")

        status = getattr(record, "status_code", None)
        if type(status) is int:
            lines.append(f"HTTP status: {status}")
        request = getattr(record, "request", None)
        if request is not None:
            method = request.method
            if method in {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT"}:
                lines.append(f"HTTP method: {method}")
            match = getattr(request, "resolver_match", None)
            route = match.route if match else None
            lines.append(f"Route: {route if route is not None else 'unresolved'}")
            request_id = getattr(request, "_error_notification_id", None)
            if request_id is None:
                render_id = request.META.get("HTTP_RNDR_ID", "")
                if os.environ.get("RENDER") == "true" and re.fullmatch(
                    r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}(?:-[a-f0-9]{12})?", render_id,
                ):
                    request_id = render_id
                else:
                    request_id = str(uuid4())
                request._error_notification_id = request_id
            lines.append(f"Request ID: {request_id}")

        failure = getattr(request, "_recruit_save_failure", None)
        if failure is not None:
            operation, stage, cleanup_pending = failure
            lines.append(f"Recruitment operation: {operation}")
            lines.append(f"Save stage: {stage}")
            if cleanup_pending:
                lines.append("New image cleanup: unconfirmed")

        captured = getattr(request, "_error_notification_exception", None)
        if captured or (exception and exception[0]):
            lines.append("Origin: exception")
            lines.extend(exception_lines(exception) if exception and exception[0] else captured)
        else:
            if status == 500:
                lines.append("Origin: response without recorded exception")
            lines.append("Exception: unavailable")
            lines.append(f"Log source: {record.module}.{record.funcName}:{record.lineno}")
        lines.append("Occurrences in this notification: 1")

        # One sanitized line for Render even when the SMTP service is unavailable.
        try:
            print(" | ".join(lines), file=sys.stderr, flush=True)
        except OSError:
            pass
        self.send_mail(
            self.format_subject(f"{record.levelname}: {record.name}"),
            "\n".join(lines),
            fail_silently=True,
        )
