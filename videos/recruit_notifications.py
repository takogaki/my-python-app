from notifications.models import Notification

from .models import RecruitPreference
from .recruit_access import blocked_ids


def notify_users(user_ids, message):
    """Store only application-defined text in the existing My Page inbox."""
    if not user_ids:
        return
    muted_ids = RecruitPreference.objects.filter(
        user_id__in=user_ids, mute_notifications=True
    ).values_list("user_id", flat=True)
    Notification.objects.bulk_create([
        Notification(recipient_id=user_id, type="system", verb=message)
        for user_id in set(user_ids) - set(muted_ids)
    ])


def notify_participants(recruit, message, statuses=("approved",)):
    recipients = list(recruit.participants.filter(
        status__in=statuses, user__is_active=True,
    ).exclude(user_id__in=blocked_ids(recruit.user_id)).values_list("user_id", flat=True))
    restricted = RecruitPreference.objects.filter(
        user_id__in=recipients, restricted=True,
    ).values_list("user_id", flat=True)
    notify_users(set(recipients) - set(restricted), message)



def notify_meeting_released(recruit):
    from django.conf import settings
    from django.utils import timezone
    from .recruit_publication import meeting_is_released

    if (
        settings.RECRUIT_SHARE_MEETING_DETAILS
        and not recruit.meeting_notification_sent
        and meeting_is_released(recruit, timezone.now())
        and (recruit.place or (recruit.latitude is not None and recruit.longitude is not None))
    ):
        notify_participants(recruit, "参加予定の募集の集合案内を確認できるようになりました。")
        recruit.meeting_notification_sent = True
        recruit.save(update_fields=["meeting_notification_sent"])
