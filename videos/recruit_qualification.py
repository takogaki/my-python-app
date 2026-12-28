"""Reflect persisted KYC changes in recruitment without mutating participation."""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import RecruitParticipant
from .recruit_access import blocked_ids, signal_access_change
from .recruit_notifications import notify_users


@receiver(pre_save, sender=get_user_model())
def remember_verification(sender, instance, using, update_fields=None, raw=False, **kwargs):
    instance._recruit_previous_verification = None
    if not raw and not instance._state.adding and (update_fields is None or "verification_status" in update_fields):
        instance._recruit_previous_verification = sender.objects.using(using).filter(pk=instance.pk).values_list(
            "verification_status", flat=True
        ).first()


@receiver(post_save, sender=get_user_model())
def signal_verification(sender, instance, using, **kwargs):
    previous = getattr(instance, "_recruit_previous_verification", None)
    if previous is None or (previous == "verified") == instance.is_verified:
        return
    user_id = instance.pk
    signal_access_change(f"recruit_access_{user_id}")

    def notify_loss():
        owners = set(RecruitParticipant.objects.filter(
            user_id=user_id, status="approved", recruit__verified_only=True,
            recruit__is_active=True, recruit__is_moderated=False, recruit__status__in=("open", "full"),
            recruit__user__is_active=True,
        ).exclude(recruit__user_id__in=blocked_ids(user_id)).values_list("recruit__user_id", flat=True))
        if owners:
            notify_users([user_id], "本人確認済み限定募集への参加資格が一時停止されました。")
            notify_users(owners, "承認済み参加者の募集参加資格が一時停止されました。")

    if not instance.is_verified:
        transaction.on_commit(notify_loss, using=using, robust=True)
