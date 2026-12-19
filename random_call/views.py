import json
import logging
from datetime import timedelta
from urllib.parse import urlsplit

from asgiref.sync import async_to_sync
from channels.exceptions import ChannelFull
from channels.layers import get_channel_layer
from csp.decorators import csp_update
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from redis import Redis
from redis.exceptions import RedisError

from accounts.profile_catalog import catalog_groups
from videos.models import RecruitBlock
from videos.recruit_access import signal_access_change
from videos.recruit_safety import within_limit

from .config import allowed_origins, enabled, local_hostname, max_call_seconds, positive_setting, reconnect_seconds, relax_seconds, spirit_rules, unavailable_in_staging, use_legacy_call
from .consumers import LIMIT
from .eligibility import account_eligible, blocked_pair, eligible_user
from .history import settle, summary
from .matching import END_BY_ID, key
from .models import CallPreference, CallReport, CallSession
from .preferences import AGE_BANDS, PURPOSES
from accounts.profile_matching import FILTER_CHOICES
from .turn import configuration

logger = logging.getLogger(__name__)


def staging_call_unavailable():
    return HttpResponseForbidden("この検証環境ではランダム通話を利用できません。")


@login_required
@never_cache
def random_call(request):
    if unavailable_in_staging():
        return staging_call_unavailable()
    if use_legacy_call(request.user.pk):
        return render(request, "random_call/legacy.html")
    if not enabled():
        return HttpResponseForbidden("ランダム通話は現在停止中です。")
    if not eligible_user(request.user):
        return HttpResponseForbidden("ランダム通話には有効な本登録、登録年齢18歳以上、性別の設定が必要です。")
    seconds, amount, cap = spirit_rules()
    host = request.get_host().lower()
    origin = f"{request.scheme}://{host}"
    render_page = render
    if origin in allowed_origins() or (settings.DEBUG and local_hostname(urlsplit(origin).hostname)):
        scheme = "wss" if request.is_secure() else "ws"
        render_page = csp_update({"connect-src": [f"{scheme}://{host}"]})(render)
    profile = getattr(request.user, "profile", None)
    return render_page(request, "random_call/index.html", {
        "saved_filters": CallPreference.objects.filter(user=request.user).values_list("filters", flat=True).first() or {},
        "job_categories": catalog_groups("job"),
        "tag_categories": catalog_groups("tag"),
        "has_job": bool(profile and profile.job_id),
        "has_tags": bool(profile and profile.profile_tags.exists()),
        "has_industry": bool(profile and profile.industry_id and profile.allow_matching),
        "lifestyle_filters": (
            ("region", "都道府県", FILTER_CHOICES["region"]),
            ("drinking", "飲酒", FILTER_CHOICES["drinking"]),
            ("smoking", "喫煙", FILTER_CHOICES["smoking"]),
            ("profile_purpose", "プロフィールの利用目的", FILTER_CHOICES["profile_purpose"]),
        ),
        "age_bands": AGE_BANDS, "purposes": PURPOSES,
        "relax_seconds": relax_seconds(),
        "reasons": CallReport.Reason.choices,
        "reward_seconds": seconds, "reward_amount": amount, "reward_cap": cap,
        "max_call_minutes": max_call_seconds() // 60, "reconnect_seconds": reconnect_seconds(),
    })


def participant(request, call_id, recent=False):
    if not account_eligible(request.user):
        return None
    calls = CallSession.objects.filter(pk=call_id)
    if recent:
        calls = calls.filter(created_at__gte=timezone.now() - timedelta(days=positive_setting("RANDOM_CALL_REPORT_DAYS", 30)))
    call = calls.first()
    if call and request.user.pk in (call.caller_id, call.callee_id):
        return call


@require_POST
@never_cache
def turn_credentials(request, call_id):
    if unavailable_in_staging():
        return JsonResponse({}, status=403)
    call = participant(request, call_id)
    if not enabled() or not eligible_user(request.user) or call is None or call.ended_at:
        return JsonResponse({}, status=403)
    if not settings.REDIS_URL:
        return JsonResponse({}, status=503)
    try:
        with Redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=3) as redis:
            raw = redis.get(key("busy", request.user.pk))
            if not raw or json.loads(raw)["id"] != str(call_id) or blocked_pair(call.caller_id, call.callee_id):
                return JsonResponse({}, status=403)
            session = json.loads(raw)
            if any(
                redis.get(key("owner", uid)) != channel
                for uid, channel in zip(session["users"], session["channels"])
            ):
                return JsonResponse({}, status=403)
            if redis.eval(LIMIT, 1, key("turn-user", request.user.pk), 60) > 8:
                return JsonResponse({}, status=429)
            if redis.eval(LIMIT, 1, key("turn-call", f"{call_id}:{request.user.pk}"), max_call_seconds() + 300) > 2:
                return JsonResponse({}, status=429)
            if redis.eval(LIMIT, 1, key("turn-global", "all"), 3600) > positive_setting("RANDOM_CALL_TURN_HOURLY_CAP", 2000):
                return JsonResponse({}, status=429)
        hostname = urlsplit("//" + request.get_host()).hostname
        return JsonResponse(configuration(local_request=local_hostname(hostname)))
    except (RedisError, OSError, ValueError, KeyError, TypeError):
        logger.warning("random_call TURN configuration or issuance failed")
        return JsonResponse({}, status=503)


@require_POST
@never_cache
def safety_action(request, call_id):
    if unavailable_in_staging():
        return JsonResponse({}, status=403)
    action = request.POST.get("action")
    call = participant(request, call_id, recent=action != "block")
    if call is None:
        return JsonResponse({}, status=403)
    peer = call.callee_id if request.user.pk == call.caller_id else call.caller_id
    reason = request.POST.get("reason")
    if action == "report" and reason in CallReport.Reason.values:
        if not within_limit("random-call-report", request.user.pk, 10, 3600):
            return JsonResponse({}, status=429)
        CallReport.objects.get_or_create(
            session=call, reporter=request.user, defaults={"target_id": peer, "reason": reason}
        )
    elif action == "block":
        _, created = RecruitBlock.objects.get_or_create(blocker=request.user, blocked_id=peer)
        stop_blocked_call(call, request.user.pk, peer)
        if created:
            signal_access_change(f"recruit_access_{request.user.pk}", f"recruit_access_{peer}")
    elif action == "end":
        stop_blocked_call(call, request.user.pk, peer, reason="ended")
    elif action == "like":
        if not call.ended_at or blocked_pair(request.user.pk, peer):
            return JsonResponse({}, status=403)
        if not within_limit("random-call-like", request.user.pk, 20, 3600):
            return JsonResponse({}, status=429)
        from accounts.views import like_user

        with transaction.atomic():
            return like_user(request, peer, keep_existing=True)
    else:
        return JsonResponse({}, status=400)
    return JsonResponse({"ok": True})


def stop_blocked_call(call, user, peer, reason="blocked"):
    if call.ended_at or not settings.REDIS_URL:
        return
    own_busy = key("busy", user)
    try:
        with Redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=3) as redis:
            raw = redis.eval(END_BY_ID, 2, own_busy, key("busy", peer), str(call.pk))
            if not raw:
                return
            current = json.loads(raw)
        settle(call.pk, reason)
        channel_layer = get_channel_layer()
        for user_id, channel in zip(current["users"], current["channels"]):
            async_to_sync(channel_layer.send)(channel, {
                "type": "call_ended", "call_id": current["id"], "reason": reason,
                "mine": user_id == str(user),
            })
    except (RedisError, ChannelFull):
        logger.warning("random_call end notification deferred to heartbeat")


@never_cache
def call_summary(request, call_id):
    if unavailable_in_staging():
        return JsonResponse({}, status=403)
    if participant(request, call_id, recent=True) is None:
        return JsonResponse({}, status=403)
    return JsonResponse(summary(call_id, request.user.pk))


@require_POST
@never_cache
def reset_preferences(request):
    if unavailable_in_staging():
        return JsonResponse({}, status=403)
    if not enabled() or not eligible_user(request.user):
        return JsonResponse({}, status=403)
    if not within_limit("random-call-reset", request.user.pk, 12, 60):
        return JsonResponse({}, status=429)
    CallPreference.objects.filter(user=request.user).delete()
    return JsonResponse({"ok": True})


@login_required
@never_cache
def random_call_test(request):
    if unavailable_in_staging():
        return staging_call_unavailable()
    if use_legacy_call(request.user.pk):
        return render(request, "random_call/test.html")
    return random_call(request)
