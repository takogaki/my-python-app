"""Send operational error locations without request data or exception messages."""

import traceback

from django.utils.log import AdminEmailHandler


class SafeAdminEmailHandler(AdminEmailHandler):
    def emit(self, record):
        exception = record.exc_info
        lines = [f"Logger: {record.name}", f"Level: {record.levelname}"]
        if exception and exception[0]:
            lines.append(f"Exception: {exception[0].__name__}")
            for frame, line_number in traceback.walk_tb(exception[2]):
                module = frame.f_globals.get("__name__", "?")
                lines.append(f"  {module}.{frame.f_code.co_name}:{line_number}")
        else:
            lines.append(f"Source: {record.module}.{record.funcName}:{record.lineno}")
        status = getattr(record, "status_code", None)
        if type(status) is int:
            lines.append(f"HTTP status: {status}")
        self.send_mail(
            self.format_subject(f"{record.levelname}: {record.name}"),
            "\n".join(lines),
            fail_silently=True,
        )
