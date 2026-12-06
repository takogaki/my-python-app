import hashlib
import ipaddress
import logging
import json
import time
import unicodedata

from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.crypto import salted_hmac
from django_redis.exceptions import ConnectionInterrupted
from redis.exceptions import RedisError


DEFAULT_LIMITS = {
    "post": (8, 60),
    "comment": (20, 60),
    "report": (10, 300),
    "report_preview": (30, 60),
    "like": (90, 60),
    "anonymous_post": (5, 60),
    "anonymous_comment": (10, 60),
}
DUPLICATE_SECONDS = 90
LIMIT_MESSAGE = "短時間に操作が集中しています。少し待ってからもう一度お試しください。"
DUPLICATE_MESSAGE = "同じ内容が続けて送信されました。内容を確認するか、少し待ってからお試しください。"


logger = logging.getLogger(__name__)
CACHE_UNAVAILABLE_MESSAGE = "現在、送信を受け付けられません。少し待ってからもう一度お試しください。"


class AbuseCacheUnavailable(Exception):
    pass


def _cache_call(method, *args, **kwargs):
    try:
        return method(*args, **kwargs)
    except (ConnectionInterrupted, RedisError) as error:
        raise AbuseCacheUnavailable from error


def require_abuse_cache(*, json_response=False):
    def decorator(view):
        @wraps(view)
        def handle(request, *args, **kwargs):
            try:
                return view(request, *args, **kwargs)
            except AbuseCacheUnavailable:
                logger.warning("Blog write paused because abuse protection cache is unavailable")
                if json_response:
                    response = JsonResponse({"error": CACHE_UNAVAILABLE_MESSAGE}, status=503)
                else:
                    response = render(request, "blog/rate_limited.html", {
                        "return_url": request.path,
                        "limit_message": CACHE_UNAVAILABLE_MESSAGE,
                    }, status=503)
                response["Retry-After"] = "30"
                return response
        return handle
    return decorator


def _anonymous_address(request):
    try:
        peer = ipaddress.ip_address(request.META.get("REMOTE_ADDR"))
    except ValueError:
        return "unknown"

    trusted = tuple(
        ipaddress.ip_network(network) for network in getattr(settings, "BLOG_TRUSTED_PROXY_NETWORKS", ())
    )
    if not any(peer in network for network in trusted):
        return peer

    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").rsplit(",", 16)
    if len(forwarded) <= 16:
        for item in reversed(forwarded):
            try:
                address = ipaddress.ip_address(item.strip())
            except ValueError:
                break
            if not any(address in network for network in trusted):
                return address
    return peer


def _actor(request):
    if request.user.is_authenticated:
        return f"user:{request.user.pk}"
    return f"anonymous:{_anonymous_address(request)}"


def _key(request, scope):
    digest = salted_hmac("blog.abuse", _actor(request)).hexdigest()
    return f"blog:abuse:{digest}:{scope}"


def rate_limit(request, action):
    if not request.user.is_authenticated:
        action = f"anonymous_{action}"
    limits = getattr(settings, "BLOG_RATE_LIMITS", {})
    maximum, seconds = limits.get(action, DEFAULT_LIMITS[action])
    if maximum <= 0 or seconds <= 0:
        return 0

    now = int(time.time())
    bucket, offset = divmod(now, seconds)
    key = _key(request, f"{action}:{bucket}")
    # Cache add and incr are atomic on both the Redis and local-memory backends.
    remaining = seconds - offset
    if _cache_call(cache.add, key, 1, timeout=remaining + 2):
        return 0
    try:
        count = _cache_call(cache.incr, key)
    except ValueError:
        # The bucket can expire between add and incr if the process was paused.
        return 0 if _cache_call(cache.add, key, 1, timeout=remaining + 2) else remaining
    return remaining if count > maximum else 0


def reserve_content(request, scope, texts, video_url, images):
    seconds = getattr(settings, "BLOG_DUPLICATE_SECONDS", DUPLICATE_SECONDS)
    if seconds <= 0:
        return 0

    normalized = [" ".join(unicodedata.normalize("NFKC", field).split()).casefold() for field in texts]
    attachments = []
    for image in images:
        digest = hashlib.sha256()
        for chunk in image.chunks():
            digest.update(chunk)
        image.seek(0)
        attachments.append(digest.hexdigest())
    payload = json.dumps([normalized, video_url or "", sorted(attachments)], ensure_ascii=False).encode()
    fingerprint = hashlib.sha256(payload).hexdigest()
    key = _key(request, f"duplicate:{scope}:{fingerprint}")
    return 0 if _cache_call(cache.add, key, 1, timeout=seconds) else seconds
