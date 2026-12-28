from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Q, Subquery
from django.utils import timezone

from .models import RecruitChatMessage, RecruitChatRead, RecruitPreference
from .recruit_publication import MEETING_WITHOUT_END_DURATION
from .recruit_access import blocked_ids


def unread_recruit_messages(user):
    read_time = RecruitChatRead.objects.filter(
        room_id=OuterRef("room_id"), user=user
    ).values("last_read_message__created_at")[:1]
    restricted = RecruitPreference.objects.filter(restricted=True).values("user_id")
    now = timezone.now()
    return (
        RecruitChatMessage.objects.filter(
            room__recruit__is_active=True, room__recruit__is_moderated=False, room__recruit__user__is_active=True,
            room__recruit__status__in=("open", "full"),
        )
        .filter(Q(room__recruit__user=user) | Q(
            room__recruit__participants__user=user,
            room__recruit__participants__status="approved",
        ))
        .filter(
            Q(room__recruit__end_time__gt=now)
            | Q(room__recruit__end_time__isnull=True, room__recruit__start_time__isnull=True)
            | Q(room__recruit__end_time__isnull=True, room__recruit__start_time__gt=now - MEETING_WITHOUT_END_DURATION)
        )
        .filter(Q(room__recruit__verified_only=False) | Q(room__recruit__user=user)
                | Exists(get_user_model().objects.filter(pk=user.pk, is_active=True, verification_status="verified")))
        .exclude(Exists(RecruitPreference.objects.filter(user=user, restricted=True)))
        .exclude(room__recruit__user_id__in=restricted)
        .exclude(room__recruit__user_id__in=blocked_ids(user.pk))
        .exclude(user_id__in=blocked_ids(user.pk))
        .exclude(user=user)
        .alias(read_time=Subquery(read_time))
        .filter(Q(read_time__isnull=True) | Q(created_at__gt=Subquery(read_time)))
        .order_by()
        .distinct()
    )


def recruit_unread_count(request):
    user = request.user
    total = 0
    if user.is_authenticated:
        total = unread_recruit_messages(user).count()
    return {"recruit_unread_total": total}
