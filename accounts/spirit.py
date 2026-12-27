from datetime import datetime, time
from django.conf import settings
from django.db import connection, transaction
from django.db.models import F, Sum
from django.db.models.functions import Coalesce
from .models import SpiritEntry, SpiritRule, SpiritAdjustment
from django.utils import timezone

from blog.models import PostLike
from diary.models import LikeRecord
from videos.models import PostVideoLike

from .models import CustomUser, Profile, ProfileCompletionGrant
from .profile_progress import profile_progress


def profile_reward_amount():
    rule = SpiritRule.resolve("profile.complete", default_amount=getattr(settings, "PROFILE_COMPLETION_SPIRIT", 50))
    if rule.pk is not None:
        return rule.unit_amount
    value = rule.amount
    if type(value) is not int or not 0 < value <= 2147483647:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured("PROFILE_COMPLETION_SPIRIT must be a positive integer.")
    return value


def lock_profile_owner(user_id):
    if not connection.features.has_select_for_update:
        CustomUser.objects.filter(pk=user_id).update(last_login=F("last_login"))
    return CustomUser.objects.select_for_update(
        no_key=connection.features.has_select_for_no_key_update
    ).get(pk=user_id)


def grant_if_complete(profile):
    """Call inside the profile save transaction with the account row locked."""
    if profile_progress(profile).missing:
        return None
    amount = profile_reward_amount()
    if not amount:
        return None
    grant, created = ProfileCompletionGrant.objects.get_or_create(
        user_id=profile.user_id, defaults={"amount": amount},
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


LABELS = {"feed": "Feed", "blog": "掲示板", "diary": "日記"}
REASONS = {"post": "投稿", "comment": "コメント", "like": "いいね"}


def legacy_likes(user):
    return {
        "feed": PostVideoLike.objects.filter(post__user=user, user__isnull=False,
                                             legacy_units=None).exclude(user=user),
        "blog": PostLike.objects.filter(post__author=user, legacy_units=None),
        "diary": LikeRecord.objects.filter(page__author=user).annotate(
            units=Coalesce("legacy_units", "like_count")).filter(units__gt=0),
    }


def content_rows(user):
    legacy = legacy_likes(user)
    amounts = {(r["source"], r["reason"]): r["total"] for r in
               SpiritEntry.objects.filter(user=user).values("source", "reason").annotate(total=Sum("amount"))}
    for row in SpiritAdjustment.objects.filter(user=user).values("source", "category").annotate(total=Sum("amount")):
        key = row["source"], row["category"]
        amounts[key] = amounts.get(key, 0) + row["total"]
    result = []
    for key, label in LABELS.items():
        old = legacy[key].aggregate(n=Sum("units"))["n"] or 0 if key == "diary" else legacy[key].count()
        posts = amounts.get((key, "post"), 0)
        likes = old + amounts.get((key, "like"), 0)
        comments = amounts.get((key, "comment"), 0)
        result.append((label, posts + likes + comments, posts, likes, comments))
    return result


def received_spirit(user):
    return tuple(row[3] for row in content_rows(user))


def spirit_breakdown(user, rows=None):
    from random_call.history import granted_total

    corrections = dict(SpiritAdjustment.objects.filter(user=user, source__in=("call", "profile"))
                       .values("source").annotate(n=Sum("amount")).values_list("source", "n"))
    feed, blog, diary = (row[1] for row in rows or content_rows(user))
    return {
        "feed_spirit": feed,
        "blog_spirit": blog,
        "diary_spirit": diary,
        "call_spirit": granted_total(user.pk) + corrections.get("call", 0),
        "profile_spirit": (ProfileCompletionGrant.objects.filter(user=user).aggregate(total=Sum("amount"))["total"] or 0) + corrections.get("profile", 0),
    }


def call_time(row):
    if row.granted_at:
        return row.granted_at
    if row.session_id:
        return row.session.ended_at or row.session.created_at
    return timezone.make_aware(datetime.combine(row.day, time.min))


def reward_history(user):
    from random_call.models import CallSpiritGrant

    call = [
        (call_time(row), "ランダム通話", row.amount)
        for row in CallSpiritGrant.objects.filter(user=user).select_related("session").order_by("-day", "-pk")[:30]
    ]
    profile = [(row.created_at, row.reason, row.amount) for row in ProfileCompletionGrant.objects.filter(user=user)]
    events = [(e.created_at, f"{LABELS[e.source]}・{REASONS[e.reason]} {e.invalid_reason if e.amount < 0 else ''}", e.amount)
              for e in SpiritEntry.objects.filter(user=user).order_by("-created_at", "-pk")[:30]]
    events.extend((e.created_at, e.get_action_display(), e.amount)
                  for e in SpiritAdjustment.objects.filter(user=user).order_by("-pk")[:30])
    for source, qs in legacy_likes(user).items():
        events.extend((e.created_at, LABELS[source] + "・旧いいね", getattr(e, "units", 1))
                      for e in qs.order_by("-created_at")[:30])
    return sorted(call + profile + events, key=lambda item: item[0], reverse=True)[:30]
