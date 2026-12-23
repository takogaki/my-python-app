from django.conf import settings
from django.db import models


class CallSession(models.Model):
    id = models.UUIDField(primary_key=True, editable=False)
    caller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    callee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)
    ended_at = models.DateTimeField(null=True, db_index=True)
    end_reason = models.CharField(max_length=24, blank=True)
    caller_ready_at = models.DateTimeField(null=True)
    callee_ready_at = models.DateTimeField(null=True)
    confirmed_at = models.DateTimeField(null=True)
    connected_ms = models.PositiveIntegerField(default=0)


class CallSpiritGrant(models.Model):
    session = models.ForeignKey(CallSession, null=True, on_delete=models.SET_NULL, related_name="grants")
    granted_at = models.DateTimeField(null=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day = models.DateField(db_index=True)
    amount = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "user"], name="unique_call_spirit_grant")
        ]
        indexes = [models.Index(fields=["user", "day"])]


class CallReport(models.Model):
    class Reason(models.TextChoices):
        ABUSE = "abuse", "暴言・誹謗中傷"
        SEXUAL = "sexual", "性的・わいせつな行為"
        THREAT = "threat", "脅迫"
        HARASSMENT = "harassment", "迷惑行為"
        SPAM = "spam", "勧誘・営業"
        FRAUD = "fraud", "詐欺行為"
        PRIVACY = "privacy", "個人情報の要求"
        IMPERSONATION = "impersonation", "なりすまし"
        OTHER = "other", "その他"

    session = models.ForeignKey(CallSession, on_delete=models.CASCADE)
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    target = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    reason = models.CharField(max_length=20, choices=Reason.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "reporter"], name="unique_call_report")
        ]


class CallPreference(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    filters = models.JSONField(default=dict)
