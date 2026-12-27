"""Separate corrections from visibility, gross issuance and ordinary unlike."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from .models import SpiritAdjustment, SpiritEntry, ProfileCompletionGrant
from .rewards import ref


def entry_target(entry):
    return entry.key if entry.key.startswith("legacy:") else f"entry:{entry.pk}"


def latest(target):
    return SpiritAdjustment.objects.filter(target=target).order_by("-pk").first()


def close_adjustment(entry):
    # invalidate() holds the original row lock. Its normal debit replaces ours.
    target = entry_target(entry)
    prior = latest(target)
    if prior and prior.action == "cancel":
        SpiritAdjustment.objects.create(
            user_id=entry.user_id, previous=prior, target=target, source=entry.source,
            category=entry.reason, action="close", amount=-prior.amount,
            reason="元付与の取消と重なる減算を相殺",
        )


def resolve(kind, pk):
    from random_call.models import CallSpiritGrant
    from videos.models import PostVideoLike
    from blog.models import PostLike
    from diary.models import LikeRecord

    model = {"entry": SpiritEntry, "profile": ProfileCompletionGrant, "call": CallSpiritGrant,
             "feed": PostVideoLike, "blog": PostLike, "diary": LikeRecord}.get(kind)
    if not model:
        raise ValidationError("対象の種類が不正です。")
    row = model.objects.select_for_update().filter(pk=pk).first()
    if row is None:
        raise ValidationError("対象がありません。")
    if kind == "entry":
        if row.invalidated_at or row.reversal_of_id or row.amount <= 0:
            raise ValidationError("有効な元付与を選択してください。")
        return entry_target(row), row.user_id, row.source, row.reason, row.amount
    if kind in ("profile", "call"):
        return f"{kind}:{pk}", row.user_id, kind, kind, row.amount
    owner = (row.page.author_id if kind == "diary" else
             row.post.user_id if kind == "feed" else row.post.author_id)
    units = row.legacy_units
    if units is None:
        units = row.like_count if kind == "diary" else 1
    if not row.user_id or (kind == "feed" and row.user_id == owner):
        raise ValidationError("対象外の反応です。")
    return "legacy:" + ref(row), owner, kind, "like", units


@transaction.atomic
def adjust(*, operator, action, kind, pk, recipient, amount, reason, operation, previous=None):
    if (action not in ("cancel", "restore") or not operator.is_active or not operator.is_staff
            or not operator.has_perm(f"accounts.{action}_spirit")):
        raise PermissionDenied
    reason = reason.strip()
    if not reason or len(reason) > 240 or not operation:
        raise ValidationError("理由と操作キーが必要です。")
    from .reward_source import coordinate_rewards
    coordinate_rewards()
    target, user_id, source, category, units = resolve(kind, int(pk))
    if not user_id or user_id != recipient or units <= 0 or amount != units:
        raise ValidationError("受取人または元の付与額が一致しません。")
    prior = latest(target)
    existing = SpiritAdjustment.objects.filter(operation=operation).first()
    if existing:
        if (existing.operator_id, existing.action, existing.target, existing.reason,
                existing.previous_id) == (operator.pk, action, target, reason, previous):
            return existing
        raise ValidationError("操作キーが使用済みです。")
    if ((prior.pk if prior else None) != previous or
            (action == "restore") != bool(prior and prior.action == "cancel")
            or (prior and prior.action == "close")):
        raise ValidationError("最新の履歴と操作内容を確認してください。")
    # The operation UUID is global. Two *different* targets do not share a row lock.
    event, created = SpiritAdjustment.objects.get_or_create(
        operation=operation,
        defaults=dict(operator=operator, user_id=user_id, source=source, category=category,
                      target=target, previous=prior, action=action,
                      amount=units if action == "restore" else -units, reason=reason),
    )
    if not created:
        raise ValidationError("操作キーが使用済みです。")
    return event
