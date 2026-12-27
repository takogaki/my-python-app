"""Read-only impact preview. Do not print account or object identifiers."""

import json
from django.core.management.base import BaseCommand
from django.db.models import F, Sum, Count, Q, OuterRef, Subquery
from django.db.models.functions import Coalesce
from accounts.models import CustomUser, SpiritTitle, ProfileCompletionGrant, SpiritEntry, SpiritRule, SpiritAdjustment
from accounts.spirit import spirit_breakdown
from blog.models import PostLike, Post
from diary.models import LikeRecord, GuestLikeRecord, Page
from random_call.models import CallSpiritGrant
from videos.models import PostVideoLike


def independent_breakdown(user):
    """Reconstruct from source facts, never the 30-row UI or a cached balance."""
    credits = {key: 0 for key in ("feed", "blog", "diary")}
    for source, amount in SpiritEntry.objects.filter(user=user).values_list("source", "amount"):
        credits[source] += amount
    credits["feed"] += (
        PostVideoLike.objects.filter(post__user=user, user__isnull=False, legacy_units=None)
        .exclude(user=user)
        .count()
    )
    credits["blog"] += PostLike.objects.filter(post__author=user, legacy_units=None).count()
    credits["diary"] += sum(
        count if legacy is None else legacy
        for count, legacy in LikeRecord.objects.filter(page__author=user).values_list(
            "like_count", "legacy_units"
        )
    )
    credits["call"] = sum(
        CallSpiritGrant.objects.filter(user=user).values_list("amount", flat=True)
    )
    credits["profile"] = sum(
        ProfileCompletionGrant.objects.filter(user=user).values_list("amount", flat=True)
    )
    for source, amount in SpiritAdjustment.objects.filter(user=user).values_list("source", "amount"):
        credits[source] += amount
    return {source + "_spirit": amount for source, amount in credits.items()}


class Command(BaseCommand):
    help = "SPIRIT aggregate impact only. Run against an approved offline copy."

    def handle(self, **options):
        excess = LikeRecord.objects.filter(like_count__gt=10)
        losses = dict(
            excess.values("page__author_id")
            .annotate(loss=Sum(F("like_count") - 10))
            .values_list("page__author_id", "loss")
        )
        guests = GuestLikeRecord.objects.filter(page_id=OuterRef("pk")).values("page_id").annotate(
            n=Sum("like_count")
        ).values("n")
        diary_mismatch = (
            Page.objects.annotate(live=Coalesce(Sum("like_records__like_count"), 0))
            .exclude(likes=F("live") + Coalesce(Subquery(guests), 0))
            .count()
        )
        users_mismatch = (
            Page.objects.annotate(
                members=Count("liked_users", distinct=True),
                records=Count(
                    "like_records__user", distinct=True, filter=Q(like_records__like_count__gt=0)
                ),
            )
            .exclude(members=F("records"))
            .count()
        )
        unlocked = crossing = total = verified = mismatch = 0
        for user in CustomUser.objects.only("pk").iterator():
            breakdown = spirit_breakdown(user)
            rebuilt = independent_breakdown(user)
            verified += sum(rebuilt.values())
            mismatch += breakdown != rebuilt
            balance = sum(breakdown.values())
            total += balance
            unlocked += balance >= 500
            crossing += balance >= 500 > balance - losses.get(user.pk, 0)
        self.stdout.write(
            json.dumps(
                dict(
                    current_total=total,
                    preserved_total=verified,
                    mismatched_users=mismatch,
                    diary_count_differences=diary_mismatch,
                    diary_member_differences=users_mismatch,
                    explicit_unlimited=SpiritRule.objects.filter(
                        Q(code__endswith=".post") | Q(code__endswith=".comment"),
                        daily_cap=0,
                    ).count(),
                    nonstandard_like_rules=SpiritRule.objects.filter(code__endswith=".like")
                    .exclude(amount__in=[0, 1])
                    .count(),
                    detached_calls=CallSpiritGrant.objects.filter(session=None).count(),
                    over_rows=excess.count(),
                    affected_owners=len(losses),
                    affected_actors=excess.values("user").distinct().count(),
                    hypothetical_clip_delta=-sum(losses.values()),
                    would_cross_500=crossing,
                    unlocked=unlocked,
                    titles=SpiritTitle.objects.exclude(
                        slot1="", slot2="", slot3="", slot4="", slot5=""
                    ).count(),
                    guest_diary=GuestLikeRecord.objects.count(),
                    guest_feed=PostVideoLike.objects.filter(user=None).count(),
                    self_feed=PostVideoLike.objects.filter(user=F("post__user")).count(),
                    self_blog=PostLike.objects.filter(user=F("post__author")).count(),
                    self_diary=LikeRecord.objects.filter(user=F("page__author")).count(),
                    hidden_blog=Post.objects.filter(is_hidden=True).count(),
                    calls=CallSpiritGrant.objects.aggregate(n=Sum("amount"))["n"] or 0,
                    profiles=ProfileCompletionGrant.objects.aggregate(n=Sum("amount"))["n"] or 0,
                    duplicate_keys=SpiritEntry.objects.values("key")
                    .annotate(n=Count("id"))
                    .filter(n__gt=1)
                    .count(),
                )
            )
        )
