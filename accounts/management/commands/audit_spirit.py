"""Read-only impact preview. Do not print account or object identifiers."""
import json
from django.core.management.base import BaseCommand
from django.db.models import F, Sum, Count
from accounts.models import CustomUser, SpiritTitle, ProfileCompletionGrant, SpiritEntry
from accounts.spirit import spirit_breakdown
from blog.models import PostLike, Post
from diary.models import LikeRecord, GuestLikeRecord
from random_call.models import CallSpiritGrant
from videos.models import PostVideoLike


class Command(BaseCommand):
    help = "SPIRIT aggregate impact only. Run against an approved offline copy."

    def handle(self, **options):
        excess = LikeRecord.objects.filter(like_count__gt=10)
        losses = dict(excess.values("page__author_id").annotate(
            loss=Sum(F("like_count") - 10)).values_list("page__author_id", "loss"))
        unlocked = crossing = total = 0
        for user in CustomUser.objects.only("pk").iterator():
            balance = sum(spirit_breakdown(user).values())
            total += balance
            unlocked += balance >= 500
            crossing += balance >= 500 > balance - losses.get(user.pk, 0)
        self.stdout.write(json.dumps(dict(
            current_total=total, preserved_total=total, over_rows=excess.count(),
            affected_owners=len(losses), affected_actors=excess.values("user").distinct().count(),
            hypothetical_clip_delta=-sum(losses.values()), would_cross_500=crossing,
            unlocked=unlocked, titles=SpiritTitle.objects.exclude(
                slot1="", slot2="", slot3="", slot4="", slot5="").count(),
            guest_diary=GuestLikeRecord.objects.count(), guest_feed=PostVideoLike.objects.filter(user=None).count(),
            self_feed=PostVideoLike.objects.filter(user=F("post__user")).count(),
            self_blog=PostLike.objects.filter(user=F("post__author")).count(),
            self_diary=LikeRecord.objects.filter(user=F("page__author")).count(),
            hidden_blog=Post.objects.filter(is_hidden=True).count(),
            calls=CallSpiritGrant.objects.aggregate(n=Sum("amount"))["n"] or 0,
            profiles=ProfileCompletionGrant.objects.aggregate(n=Sum("amount"))["n"] or 0,
            duplicate_keys=SpiritEntry.objects.values("key").annotate(n=Count("id")).filter(n__gt=1).count(),
        )))
