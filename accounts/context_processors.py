import logging

from django.core.cache import cache
from django.contrib.sessions.models import Session
from django.db import InterfaceError, OperationalError
from django.db.models import Q
from django.utils import timezone
from django_redis.exceptions import ConnectionInterrupted
from redis.exceptions import RedisError

from .models import CustomUser
from notifications.access import visible_notifications
from notifications.models import Notification

logger = logging.getLogger("myproject.optional_statistics")
STATISTICS_TTL = 60


def _statistics(request, key, load):
    if not hasattr(request, "_display_statistics"):
        request._display_statistics = {}
    results = request._display_statistics
    if key in results:
        return results[key]

    cache_available = True
    try:
        value = cache.get(key)
    except (ConnectionInterrupted, RedisError) as error:
        logger.warning("Statistics cache read unavailable for %s (%s)", key, type(error).__name__)
        cache_available = False
        value = None

    if value is None:
        try:
            value = load()
        except (OperationalError, InterfaceError) as error:
            logger.warning("Statistics database read unavailable for %s (%s)", key, type(error).__name__)
        else:
            if cache_available:
                try:
                    cache.set(key, value, STATISTICS_TTL)
                except (ConnectionInterrupted, RedisError) as error:
                    logger.warning("Statistics cache write unavailable for %s (%s)", key, type(error).__name__)
    results[key] = value
    return value


def _active_visitors_and_members():
    sessions = Session.objects.filter(expire_date__gt=timezone.now()).only("session_data")
    visitor_count = 0
    user_ids = set()
    for session in sessions.iterator():
        visitor_count += 1
        user_id = session.get_decoded().get("_auth_user_id")
        if user_id is not None:
            user_ids.add(user_id)
    logged_in_count = CustomUser.objects.filter(
        id__in=user_ids, is_superuser=False, is_active=True,
    ).count()
    return visitor_count, logged_in_count


def user_count(request):
    count = _statistics(request, "user_count", lambda: CustomUser.objects.filter(is_active=True).count())
    return {"user_count": count}


def visitor_counts(request):
    counts = _statistics(request, "visitor_counts:v1", _active_visitors_and_members)
    visitors, members = counts if counts is not None else (None, None)
    return {"active_visitors_count": visitors, "logged_in_users_count": members}


def notification_unread_count(request):

    if not request.user.is_authenticated:
        return {
            "notification_unread_total": 0
        }

    notification_unread_total = visible_notifications(Notification.objects.filter(
        recipient=request.user,
        is_read=False,
    ), request.user.pk).filter(Q(actor__isnull=True) | Q(actor__is_superuser=False)).count()

    return {
        "notification_unread_total": notification_unread_total
    }
