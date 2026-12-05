from django.contrib import admin

from .models import CallReport


@admin.register(CallReport)
class CallReportAdmin(admin.ModelAdmin):
    list_display = ("created_at", "call_started_at", "session", "reporter", "target", "reason", "reviewed")
    list_filter = ("reviewed", "reason")
    list_select_related = ("session", "reporter", "target")
    readonly_fields = ("created_at", "call_started_at", "session", "reporter", "target", "reason")

    @admin.display(description="通話日時", ordering="session__created_at")
    def call_started_at(self, report):
        return report.session.created_at

    def has_add_permission(self, request):
        return False
