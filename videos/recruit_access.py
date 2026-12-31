from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.db.models import Exists, F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import RecruitBlock, RecruitParticipant, RecruitPreference


from accounts.profile_catalog import PREFECTURES


def blocked_ids(user_id):
    blocks = RecruitBlock.objects.filter(blocker_id=user_id).values_list("blocked_id")
    reverse_blocks = RecruitBlock.objects.filter(blocked_id=user_id).values_list("blocker_id")
    return blocks.union(reverse_blocks)


def is_blocked(user_id, other_id):
    return RecruitBlock.objects.filter(
        Q(blocker_id=user_id, blocked_id=other_id)
        | Q(blocker_id=other_id, blocked_id=user_id)
    ).exists()


def contact_group(first_id, second_id):
    first_id, second_id = sorted((first_id, second_id))
    return f"chat_{first_id}_{second_id}"


def lock_contact_pair(first_id, second_id):
    """Inside an atomic block, serialize contact writes and delivery with block changes."""
    model = get_user_model()
    rows = model.objects.filter(pk__in=(first_id, second_id)).order_by("pk").select_for_update()
    list(rows.values_list("pk", flat=True))


@transaction.atomic
def block_contact(blocker_id, blocked_id):
    lock_contact_pair(blocker_id, blocked_id)
    _, created = RecruitBlock.objects.get_or_create(blocker_id=blocker_id, blocked_id=blocked_id)
    if created:
        def disconnect():
            layer = get_channel_layer()
            if layer is not None:
                async_to_sync(layer.group_send)(
                    contact_group(blocker_id, blocked_id), {"type": "contact_blocked"},
                )
        transaction.on_commit(disconnect, robust=True)
    return created


@transaction.atomic
def unblock_contact(blocker_id, blocked_id):
    lock_contact_pair(blocker_id, blocked_id)
    RecruitBlock.objects.filter(blocker_id=blocker_id, blocked_id=blocked_id).delete()


def visible_recruits(queryset, user):
    queryset = queryset.filter(is_moderated=False, user__is_active=True).exclude(
        user_id__in=RecruitPreference.objects.filter(restricted=True).values("user_id"),
    )
    if user.is_authenticated:
        # Use separate subqueries to keep the SQL portable across backends.
        return queryset.exclude(
            user_id__in=RecruitBlock.objects.filter(blocker=user).values("blocked_id")
        ).exclude(
            user_id__in=RecruitBlock.objects.filter(blocked=user).values("blocker_id")
        )
    return queryset


def can_access_private(recruit, user, participation=None):
    if not user.is_authenticated or not user.is_active:
        return False
    if recruit.user_id == user.pk:
        return True
    if recruit.is_moderated or not recruit.is_active or recruit.status not in ("open", "full"):
        return False
    if recruit.deadline_passed(timezone.now()) or not recruit.user.is_active:
        return False
    if RecruitPreference.objects.filter(user_id__in=(user.pk, recruit.user_id), restricted=True).exists():
        return False
    if is_blocked(user.pk, recruit.user_id):
        return False
    if recruit.verified_only:
        # The WebSocket scope can retain an old User instance for hours.
        fresh = get_user_model().objects.filter(pk=user.pk, is_active=True).first()
        if fresh is None or not fresh.is_verified:
            return False
        from .views import can_apply_with_profile
        if not can_apply_with_profile(fresh, recruit):
            return False
    if participation is not None:
        return participation.status == "approved"
    return RecruitParticipant.objects.filter(
        recruit=recruit, user=user, status="approved"
    ).exists()


def accepting_applications(recruit):
    now = timezone.now()
    return (
        recruit.is_active and not recruit.is_moderated and recruit.status == "open"
        and (recruit.expires_at is None or recruit.expires_at > now)
        and not recruit.deadline_passed(now)
        and (recruit.start_time is None or recruit.start_time > now)
    )


def lock_recruit(queryset, **lookup):
    # A real write acquires the SQLite write lock before any capacity reads.
    # PostgreSQL uses a row lock so unrelated recruitments can proceed.
    if not connection.features.has_select_for_update:
        if not queryset.filter(**lookup).update(status=F("status")):
            raise Http404
    options = {"of": ("self",)} if connection.features.has_select_for_update_of else {}
    return get_object_or_404(queryset.select_for_update(**options), **lookup)


def signal_access_change(*groups):
    from asgiref.sync import async_to_sync
    from channels.layers import get_channel_layer
    from django.db import transaction

    def send():
        layer = get_channel_layer()
        if layer is not None:
            for group in groups:
                async_to_sync(layer.group_send)(group, {"type": "access.changed"})

    # The periodic permission check remains in place if delivery fails.
    transaction.on_commit(send, robust=True)


def meeting_candidates(queryset, user):
    """Read membership, moderation and the meeting fields from one DB snapshot."""
    from django.conf import settings

    if not user.is_authenticated or not user.is_active:
        return queryset.none()
    if not settings.RECRUIT_SHARE_MEETING_DETAILS:
        return queryset.filter(user=user, user__is_active=True)

    approved = RecruitParticipant.objects.filter(user=user, status="approved").values("recruit_id")
    participants = visible_recruits(queryset, user).filter(
        is_active=True, status__in=("open", "full"), pk__in=approved,
    )
    verified = get_user_model().objects.filter(pk=user.pk, is_active=True, verification_status="verified")
    participants = participants.filter(Q(verified_only=False) | Exists(verified))
    restricted = RecruitPreference.objects.filter(user=user, restricted=True)
    return queryset.filter(
        Q(user=user, user__is_active=True)
        | (Q(pk__in=participants.values("pk")) & ~Q(Exists(restricted)))
    )


def can_access_chat(recruit, user):
    if recruit.deadline_passed(timezone.now()):
        return False
    if RecruitPreference.objects.filter(user=user, restricted=True).exists():
        return False
    return can_access_private(recruit, user)
