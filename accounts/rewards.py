"""Content rewards. Existing likes with NULL legacy_units retain native valuation."""

from hashlib import sha256
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F, Sum, Value
from django.db.models.functions import Greatest
from django.db.models.signals import post_save, pre_delete, pre_save
from django.utils import timezone

from blog.models import Post, Comment, PostLike
from diary.models import Page, LikeRecord
from videos.models import PostVideo, PostVideoComment, PostVideoLike
from .models import CustomUser, SpiritEntry, SpiritRule, RetiredSpiritUsage
from .spirit import lock_profile_owner

SOURCES = {
    PostVideo: ("feed", "post"),
    PostVideoComment: ("feed", "comment"),
    PostVideoLike: ("feed", "like"),
    Post: ("blog", "post"),
    Comment: ("blog", "comment"),
    PostLike: ("blog", "like"),
    Page: ("diary", "post"),
    LikeRecord: ("diary", "like"),
}


def ref(obj):
    return f"{obj._meta.label_lower}:{obj.pk}"


@transaction.atomic
def award(*, owner, actor, source, reason, root, target, key, content=""):
    code = f"{source}.{reason}"
    if (source, reason) not in SOURCES.values():
        raise ValueError(code)
    if not actor or not owner or (reason != "post" and owner == actor):
        return
    lock_profile_owner(actor)
    rule = SpiritRule.resolve(code)
    amount = rule.unit_amount
    if not amount:
        return
    prior = SpiritEntry.objects.filter(
        actor_id=actor, source=source, reason=reason, reversal_of=None
    )
    if rule.effective_cap:
        today = timezone.localdate()
        used = prior.filter(created_at__date=today).aggregate(n=Sum("amount"))["n"] or 0
        retired = (
            RetiredSpiritUsage.objects.filter(
                actor_id=actor,
                source=source,
                reason=reason,
                day=today,
            )
            .values_list("amount", flat=True)
            .first()
            or 0
        )
        if used + retired + amount > rule.effective_cap:
            return
    fingerprint = ""
    if content.strip():
        fingerprint = sha256(" ".join(content.split()).casefold().encode()).hexdigest()
        recent = prior.filter(
            fingerprint=fingerprint,
            created_at__gte=timezone.now()
            - timedelta(seconds=getattr(settings, "SPIRIT_REPEAT_SECONDS", 300)),
        )
        if reason == "comment":
            recent = recent.filter(root=root)
        if recent.exists():
            return
    return SpiritEntry.objects.get_or_create(
        key=key,
        defaults=dict(
            user_id=owner,
            actor_id=actor,
            amount=amount,
            source=source,
            reason=reason,
            target=target,
            root=root,
            fingerprint=fingerprint,
        ),
    )[0]


@transaction.atomic
def invalidate(instance, why):
    rows = (
        SpiritEntry.objects.select_for_update()
        .filter(reversal_of=None, invalidated_at=None)
        .order_by("pk")
    )
    if SOURCES[type(instance)][1] == "post":
        rows = rows.filter(root=ref(instance))
    else:
        rows = rows.filter(target=ref(instance))
    for entry in rows:
        from .moderation import close_adjustment
        close_adjustment(entry)
        entry.invalidated_at = timezone.now()
        entry.invalid_reason = why
        entry.save(update_fields=["invalidated_at", "invalid_reason"])
        SpiritEntry.objects.create(
            user_id=entry.user_id,
            actor_id=entry.actor_id,
            source=entry.source,
            reason=entry.reason,
            target=entry.target,
            root=entry.root,
            key=f"reverse:{entry.key}",
            reversal_of=entry,
            amount=-entry.amount,
            invalid_reason=why,
        )


def retain_daily_usage(sender, instance, origin, **kwargs):
    """A recipient leaving must not reopen the sender's daily issuance quota."""
    if not instance.actor_id or instance.amount <= 0 or instance.actor_id == instance.user_id:
        return
    if not isinstance(origin, CustomUser) and getattr(origin, "model", None) is not CustomUser:
        return
    day = timezone.localdate(instance.created_at)
    if day != timezone.localdate() or instance.key.startswith("legacy:"):
        return
    if (
        getattr(origin, "model", None) is CustomUser
        and origin.filter(pk=instance.actor_id).exists()
    ):
        return
    lock_profile_owner(instance.actor_id)
    usage, created = RetiredSpiritUsage.objects.get_or_create(
        actor_id=instance.actor_id,
        source=instance.source,
        reason=instance.reason,
        day=day,
        defaults={"amount": instance.amount},
    )
    if not created:
        RetiredSpiritUsage.objects.filter(pk=usage.pk).update(amount=F("amount") + instance.amount)


def removing(sender, instance, **kwargs):
    origin = kwargs.get("origin")
    deleting = ()
    if isinstance(origin, CustomUser):
        deleting = (origin.pk,)
    elif getattr(origin, "model", None) is CustomUser:
        deleting = tuple(origin.values_list("pk", flat=True))
    source, kind = SOURCES[sender]
    if sender is LikeRecord and instance.page.author_id not in deleting:
        # Re-read after obtaining the same page lock as the like endpoint.
        Page.objects.select_for_update().get(pk=instance.page_id)
        current = LikeRecord.objects.filter(pk=instance.pk).first()
        if current is None:
            return
        instance = current
        # Remove only this reaction; do not rewrite historic guest or unexplained totals.
        Page.objects.filter(pk=instance.page_id).update(
            likes=Greatest(F("likes") - instance.like_count, Value(0))
        )
        instance.page.liked_users.remove(instance.user_id)
    if kind == "like":
        # Serialize legacy corrections with removal before materializing the old credit.
        locked = sender.objects.select_for_update().filter(pk=instance.pk).first()
        if locked is None:
            return
        instance = locked
        # Preserve the native credit and its offset in history as it leaves the old table.
        units = instance.legacy_units
        if units is None:
            units = instance.like_count if sender is LikeRecord else 1
        if units and instance.user_id:
            parent = instance.page if sender is LikeRecord else instance.post
            owner = parent.user_id if source == "feed" else parent.author_id
            if owner and owner not in deleting and (source != "feed" or instance.user_id != owner):
                entry, created = SpiritEntry.objects.get_or_create(
                    key=f"legacy:{ref(instance)}",
                    defaults=dict(
                        user_id=owner,
                        actor_id=None if deleting else instance.user_id,
                        source=source,
                        reason="like",
                        amount=units,
                        target=ref(instance),
                        root=ref(parent),
                    ),
                )
                if created:
                    SpiritEntry.objects.filter(pk=entry.pk).update(created_at=instance.created_at)
    if deleting:
        # User cascades destroy sources, not the surviving recipient's credit.
        # Actor FKs on existing entries are anonymized by SET_NULL.
        return
    invalidate(instance, "取消・削除")


def prepare_like(sender, instance, raw, **kwargs):
    if raw:
        return
    if instance._state.adding:
        instance.legacy_units = 0
    elif sender is LikeRecord:
        old = sender.objects.select_for_update().get(pk=instance.pk)
        if old.page_id != instance.page_id or old.user_id != instance.user_id:
            raise ValueError("Cannot transfer an existing diary like")
        instance._previous = old.like_count
        if old.legacy_units is None:
            instance.legacy_units = old.like_count
            if kwargs.get("update_fields") is not None:
                sender.objects.filter(pk=instance.pk).update(legacy_units=old.like_count)


def lock_parent(sender, instance, raw, **kwargs):
    if raw:
        return
    if sender is LikeRecord:
        instance.page = Page.objects.select_for_update().get(pk=instance.page_id)
    elif sender in (PostLike, Comment):
        instance.post = Post.objects.select_for_update().get(pk=instance.post_id)
    else:
        instance.post = PostVideo.objects.select_for_update().get(pk=instance.post_id)


def saved(sender, instance, created, raw, **kwargs):
    if raw:
        return
    source, reason = SOURCES[sender]
    fields = kwargs.get("update_fields")
    if fields and sender in (Post, Comment) and "is_hidden" not in fields:
        return
    if sender is LikeRecord:
        if not created and fields and "like_count" not in fields:
            return
        # Page is locked by lock_parent. Apply only the new delta, including ORM writes.
        delta = instance.like_count - getattr(instance, "_previous", 0)
        if delta > 0:
            Page.objects.filter(pk=instance.page_id).update(likes=F("likes") + delta)
            instance.page.liked_users.add(instance.user_id)
    if getattr(instance, "is_hidden", False):
        return
    if not created and sender is not LikeRecord:
        return
    parent = (
        instance if reason == "post" else (instance.page if sender is LikeRecord else instance.post)
    )
    if getattr(parent, "is_hidden", False):
        return
    if sender is Comment and instance.parent_id:
        if not Comment.objects.filter(pk=instance.parent_id, post=parent, is_hidden=False).exists():
            return
    if source == "diary" and not parent.is_public:
        if reason != "post" or not getattr(settings, "SPIRIT_PRIVATE_DIARY", False):
            return
    owner = parent.user_id if source == "feed" else parent.author_id
    actor = instance.user_id if source == "feed" or reason == "like" else instance.author_id
    content = ""
    if reason != "like":
        content = " ".join(
            str(getattr(instance, k, "") or "")
            for k in ("title", "body", "caption", "text", "video_url", "reward_media")
        )
    first = getattr(instance, "_previous", 0)
    last = instance.like_count if sender is LikeRecord else 1
    for number in range(first + 1, last + 1):
        key = f"{ref(instance)}:{number}"
        nonce = getattr(instance, "reward_nonce", None)
        if nonce and reason != "like":
            key = f"{source}:{reason}:{actor}:" + sha256(nonce.encode()).hexdigest()
        award(
            owner=owner,
            actor=actor,
            source=source,
            reason=reason,
            root=ref(parent),
            target=ref(instance),
            key=key,
            content=content,
        )


pre_delete.connect(retain_daily_usage, sender=SpiritEntry)

for model, (_, kind) in SOURCES.items():
    if kind != "post":
        pre_save.connect(lock_parent, sender=model)
    if kind == "like":
        pre_save.connect(prepare_like, sender=model)
    post_save.connect(saved, sender=model)
    pre_delete.connect(removing, sender=model)
