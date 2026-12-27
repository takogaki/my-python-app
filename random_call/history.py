import logging
from datetime import timedelta

from accounts.reward_source import coordinate_rewards
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .config import positive_setting, spirit_rules
from .models import CallSession, CallSpiritGrant

logger = logging.getLogger(__name__)
REPORT_FRESHNESS = timedelta(seconds=12)


def create_session(call):
    CallSession.objects.create(id=call["id"], caller_id=call["users"][0], callee_id=call["users"][1])


@transaction.atomic
def record_media(call_id, index, ready):
    call = CallSession.objects.select_for_update().get(pk=call_id)
    if call.ended_at:
        return False, call.connected_ms // 1000
    now = timezone.now()
    field = ("caller_ready_at", "callee_ready_at")[index]
    setattr(call, field, now if ready else None)
    confirmed = all(
        stamp is not None and now - stamp <= REPORT_FRESHNESS
        for stamp in (call.caller_ready_at, call.callee_ready_at)
    )
    if confirmed and call.confirmed_at and now - call.confirmed_at <= REPORT_FRESHNESS:
        call.connected_ms += max(0, int((now - call.confirmed_at).total_seconds() * 1000))
    call.confirmed_at = now if confirmed else None
    call.save(update_fields=[field, "confirmed_at", "connected_ms", "updated_at"])
    return confirmed, call.connected_ms // 1000


def pause_media(call_id):
    CallSession.objects.filter(pk=call_id, ended_at__isnull=True).update(
        caller_ready_at=None, callee_ready_at=None, confirmed_at=None, updated_at=timezone.now(),
    )


def granted_total(user, day=None):
    rows = CallSpiritGrant.objects.filter(user_id=user)
    if day is not None:
        rows = rows.filter(day=day)
    return rows.aggregate(total=Sum("amount"))["total"] or 0


@transaction.atomic
def settle(call_id, reason, *, stale_before=None):
    coordinate_rewards()
    call = CallSession.objects.select_for_update().filter(pk=call_id).first()
    if call is None or call.ended_at or (stale_before is not None and call.updated_at >= stale_before):
        return
    call.ended_at = timezone.now()
    call.end_reason = reason
    call.save(update_fields=["ended_at", "end_reason"])
    seconds, amount, cap = spirit_rules()
    earned = call.connected_ms // (seconds * 1000) * amount
    if not earned:
        return
    # Lock both user rows in stable order so parallel settlements share the cap.
    users = list(get_user_model().objects.select_for_update().filter(
        pk__in=(call.caller_id, call.callee_id)
    ).order_by("pk"))
    day = timezone.localdate(call.ended_at)
    prior_pair = CallSession.objects.filter(
        caller_id__in=(call.caller_id, call.callee_id),
        callee_id__in=(call.caller_id, call.callee_id),
        ended_at__date=day,
        grants__isnull=False,
    ).exclude(pk=call.pk).distinct().count()
    if prior_pair >= positive_setting("RANDOM_CALL_SPIRIT_PAIR_CAP", 3):
        logger.info("random_call repeated pair reward limit reached")
        return
    for user in users:
        grant = min(earned, cap - granted_total(user.pk, day))
        if grant > 0:
            CallSpiritGrant.objects.create(session=call, user=user, day=day, amount=grant, granted_at=call.ended_at)


def summary(call_id, user):
    today = granted_total(user, timezone.localdate())
    if not call_id:
        return {"seconds": 0, "spirit": 0, "today": today}
    call = CallSession.objects.filter(pk=call_id).first()
    if call is None or user not in (call.caller_id, call.callee_id):
        return {"seconds": 0, "spirit": 0, "today": today}
    grant = call.grants.filter(user_id=user).first()
    return {
        "seconds": call.connected_ms // 1000,
        "spirit": grant.amount if grant else 0,
        "today": today,
        "finalized": call.ended_at is not None,
    }
