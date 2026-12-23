"""Content rewards. Existing likes with NULL legacy_units retain native valuation."""
from hashlib import sha256
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.db.models.signals import post_save, pre_delete, pre_save
from django.utils import timezone

from blog.models import Post, Comment, PostLike
from diary.models import Page, LikeRecord
from videos.models import PostVideo, PostVideoComment, PostVideoLike
from .models import CustomUser, SpiritEntry, SpiritRule
from .spirit import lock_profile_owner

SOURCES = {
    PostVideo: ("feed", "post"), PostVideoComment: ("feed", "comment"),
    PostVideoLike: ("feed", "like"), Post: ("blog", "post"),
    Comment: ("blog", "comment"), PostLike: ("blog", "like"),
    Page: ("diary", "post"), LikeRecord: ("diary", "like"),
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
    rule = SpiritRule.objects.filter(code=code).first() or SpiritRule(
        code=code, daily_cap={"post": 30, "comment": 100}.get(reason, 0))
    if not rule.enabled or not rule.amount:
        return
    prior = SpiritEntry.objects.filter(actor_id=actor, source=source, reason=reason,
                                       reversal_of=None)
    if rule.daily_cap:
        used = prior.filter(created_at__date=timezone.localdate()).aggregate(n=Sum("amount"))["n"] or 0
        if used + rule.amount > rule.daily_cap:
            return
    fingerprint = ""
    if content.strip():
        fingerprint = sha256(" ".join(content.split()).casefold().encode()).hexdigest()
        recent = prior.filter(fingerprint=fingerprint, created_at__gte=timezone.now() -
                              timedelta(seconds=getattr(settings, "SPIRIT_REPEAT_SECONDS", 300)))
        if reason == "comment":
            recent = recent.filter(root=root)
        if recent.exists():
            return
    return SpiritEntry.objects.get_or_create(key=key, defaults=dict(
        user_id=owner, actor_id=actor, amount=rule.amount, source=source, reason=reason,
        target=target, root=root, fingerprint=fingerprint))[0]


@transaction.atomic
def invalidate(instance, why, deleting=()):
    rows = SpiritEntry.objects.select_for_update().filter(
        reversal_of=None, invalidated_at=None).order_by("pk")
    if SOURCES[type(instance)][1] == "post":
        rows = rows.filter(root=ref(instance))
    else:
        rows = rows.filter(target=ref(instance))
    for entry in rows.exclude(user_id__in=deleting):
        entry.invalidated_at = timezone.now()
        entry.invalid_reason = why
        entry.save(update_fields=["invalidated_at", "invalid_reason"])
        SpiritEntry.objects.create(user_id=entry.user_id, actor_id=None if deleting else entry.actor_id,
            source=entry.source, reason=entry.reason, target=entry.target, root=entry.root,
            key=f"reverse:{entry.key}", reversal_of=entry, amount=-entry.amount,
            invalid_reason=why)


def removing(sender, instance, **kwargs):
    origin = kwargs.get("origin")
    deleting = ()
    if isinstance(origin, CustomUser):
        deleting = (origin.pk,)
    elif getattr(origin, "model", None) is CustomUser:
        deleting = tuple(origin.values_list("pk", flat=True))
    source, kind = SOURCES[sender]
    if kind == "like":
        # Preserve the native credit and its offset in history as it leaves the old table.
        units = instance.legacy_units
        if units is None:
            units = instance.like_count if sender is LikeRecord else 1
        if units and instance.user_id:
            parent = instance.page if sender is LikeRecord else instance.post
            owner = parent.user_id if source == "feed" else parent.author_id
            if owner and owner not in deleting and (source != "feed" or instance.user_id != owner):
                entry, created = SpiritEntry.objects.get_or_create(
                    key=f"legacy:{ref(instance)}", defaults=dict(user_id=owner,
                    actor_id=None if deleting else instance.user_id, source=source, reason="like", amount=units,
                    target=ref(instance), root=ref(parent)))
                if created:
                    SpiritEntry.objects.filter(pk=entry.pk).update(created_at=instance.created_at)
    invalidate(instance, "取消・削除", deleting)


def prepare_like(sender, instance, raw, **kwargs):
    if raw:
        return
    if instance._state.adding:
        instance.legacy_units = 0
    elif sender is LikeRecord:
        old = sender.objects.select_for_update().get(pk=instance.pk)
        instance._previous = old.like_count
        if old.legacy_units is None:
            instance.legacy_units = old.like_count
            if kwargs.get("update_fields") is not None:
                sender.objects.filter(pk=instance.pk).update(legacy_units=old.like_count)


def saved(sender, instance, created, raw, **kwargs):
    if raw:
        return
    source, reason = SOURCES[sender]
    if getattr(instance, "is_hidden", False):
        invalidate(instance, "非表示")
        return
    if not created and sender is not LikeRecord:
        return
    parent = instance if reason == "post" else (
        instance.page if sender is LikeRecord else instance.post)
    if getattr(parent, "is_hidden", False):
        return
    if source == "diary" and not parent.is_public:
        if reason != "post" or not getattr(settings, "SPIRIT_PRIVATE_DIARY", False):
            return
    owner = parent.user_id if source == "feed" else parent.author_id
    actor = instance.user_id if source == "feed" or reason == "like" else instance.author_id
    content = ""
    if reason != "like":
        content = " ".join(str(getattr(instance, k, "") or "") for k in
                           ("title", "body", "caption", "text", "video_url", "reward_media"))
    first = getattr(instance, "_previous", 0)
    last = instance.like_count if sender is LikeRecord else 1
    for number in range(first + 1, last + 1):
        key = f"{ref(instance)}:{number}"
        nonce = getattr(instance, "reward_nonce", None)
        if nonce and reason != "like":
            key = f"{source}:{reason}:{actor}:" + sha256(nonce.encode()).hexdigest()
        award(owner=owner, actor=actor, source=source, reason=reason, root=ref(parent),
              target=ref(instance), key=key, content=content)


for model, (_, kind) in SOURCES.items():
    if kind == "like":
        pre_save.connect(prepare_like, sender=model)
    post_save.connect(saved, sender=model)
    pre_delete.connect(removing, sender=model)
