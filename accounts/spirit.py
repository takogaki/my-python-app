from django.conf import settings
from django.db import connection, transaction
from django.db.models import F, Sum
from django.utils import timezone

from blog.models import PostLike
from diary.models import LikeRecord
from videos.models import PostVideoLike

from .models import CustomUser, Profile, ProfileCompletionGrant
from .profile_progress import profile_progress


def profile_reward_amount():
    value = getattr(settings, "PROFILE_COMPLETION_SPIRIT", 50)
    if type(value) is not int or not 0 < value <= 2147483647:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured("PROFILE_COMPLETION_SPIRIT must be a positive integer.")
    return value


def lock_profile_owner(user_id):
    if not connection.features.has_select_for_update:
        CustomUser.objects.filter(pk=user_id).update(last_login=F("last_login"))
    return CustomUser.objects.select_for_update().get(pk=user_id)


def grant_if_complete(profile):
    """Call inside the profile save transaction with the account row locked."""
    if profile_progress(profile).missing:
        return None
    grant, created = ProfileCompletionGrant.objects.get_or_create(
        user_id=profile.user_id, defaults={"amount": profile_reward_amount()},
    )
    return grant if created else None


@transaction.atomic
def grant_existing_profile(user_id):
    owner = lock_profile_owner(user_id)
    if not owner.is_active:
        return None
    profile = Profile.objects.filter(user=owner).first()
    return grant_if_complete(profile) if profile else None


def schedule_celebration(session, grant):
    def remember():
        session["profile_reward_celebration"] = grant.pk

    transaction.on_commit(remember)


def consume_celebration(user, session):
    grant_id = session.pop("profile_reward_celebration", None)
    if grant_id is None:
        return None
    grants = ProfileCompletionGrant.objects.filter(user=user, pk=grant_id)
    if grants.filter(celebrated_at__isnull=True).update(celebrated_at=timezone.now()):
        return grants.values_list("amount", flat=True).get()
    return None


def received_spirit(user):
    """Return current Feed, Blog and Diary contributions for a user."""
    return (
        PostVideoLike.objects.filter(post__user=user, user__isnull=False).exclude(user=user).count(),
        PostLike.objects.filter(post__author=user).count(),
        LikeRecord.objects.filter(page__author=user).aggregate(total=Sum("like_count"))["total"] or 0,
    )


def spirit_breakdown(user):
    from random_call.history import granted_total

    feed, blog, diary = received_spirit(user)
    return {
        "feed_spirit": feed,
        "blog_spirit": blog,
        "diary_spirit": diary,
        "call_spirit": granted_total(user.pk),
        "profile_spirit": ProfileCompletionGrant.objects.filter(user=user).aggregate(total=Sum("amount"))["total"] or 0,
    }


def reward_history(user):
    from random_call.models import CallSpiritGrant

    call = [
        (row.session.ended_at or row.session.created_at, "ランダム通話", row.amount)
        for row in CallSpiritGrant.objects.filter(user=user).select_related("session").order_by("-day", "-pk")[:30]
    ]
    profile = [(row.created_at, row.reason, row.amount) for row in ProfileCompletionGrant.objects.filter(user=user)]
    return sorted(call + profile, reverse=True)[:30]
