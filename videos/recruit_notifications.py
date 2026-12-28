from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

from notifications.models import Notification

from .models import RecruitPreference
from .recruit_access import blocked_ids


def notify_users(user_ids, message, *, target_url=""):
    """Store only application-defined text in the existing My Page inbox."""
    if not user_ids:
        return
    muted_ids = RecruitPreference.objects.filter(
        user_id__in=user_ids, mute_notifications=True
    ).values_list("user_id", flat=True)
    recipients = set(user_ids) - set(muted_ids)
    Notification.objects.bulk_create([
        Notification(recipient_id=user_id, type="system", verb=message, target_url=target_url)
        for user_id in recipients
    ])

    def refresh_badges():
        layer = get_channel_layer()
        if layer is not None:
            for user_id in recipients:
                async_to_sync(layer.group_send)(f"user_{user_id}", {"type": "recruit.notification"})

    if recipients:
        transaction.on_commit(refresh_badges, robust=True)


def notify_participants(recruit, message, statuses=("approved",), *, target_url="", private=False):
    participants = recruit.participants.filter(
        status__in=statuses, user__is_active=True,
    ).exclude(user_id__in=blocked_ids(recruit.user_id))
    if private and recruit.verified_only:
        participants = participants.filter(user__verification_status="verified")
    recipients = list(participants.values_list("user_id", flat=True))
    restricted = RecruitPreference.objects.filter(
        user_id__in=recipients, restricted=True,
    ).values_list("user_id", flat=True)
    notify_users(set(recipients) - set(restricted), message, target_url=target_url)



def notify_meeting_released(recruit):
    from django.conf import settings
    from django.utils import timezone
    from .recruit_publication import meeting_is_released

    if (
        settings.RECRUIT_SHARE_MEETING_DETAILS
        and not recruit.meeting_notification_sent
        and meeting_is_released(recruit, timezone.now())
        and (recruit.online_join_details if recruit.event_format == "online" else
             (recruit.place or (recruit.latitude is not None and recruit.longitude is not None)))
    ):
        notify_participants(recruit, "参加予定の募集の集合案内を確認できるようになりました。", private=True)
        recruit.meeting_notification_sent = True
        recruit.save(update_fields=["meeting_notification_sent"])
