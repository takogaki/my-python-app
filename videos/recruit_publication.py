from datetime import timedelta

from django.conf import settings
from django.utils import timezone


MEETING_RELEASE_CHOICES = [
    ("manual", "募集者による手動公開"),
    ("approval", "参加承認直後"),
    ("24h", "開催24時間前"),
    ("3h", "開催3時間前"),
    ("1h", "開催1時間前"),
    ("never", "公開しない"),
]
MEETING_WITHOUT_END_DURATION = timedelta(hours=24)
RELEASE_HOURS = {"24h": 24, "3h": 3, "1h": 1}


def has_meeting_window(recruit, now):
    return bool(
        recruit.start_time and recruit.end_time
        and recruit.start_time < recruit.end_time and now < recruit.end_time
    )


def meeting_is_released(recruit, now):
    if (not recruit.is_active or recruit.is_moderated or recruit.status not in ("open", "full")
            or recruit.meeting_paused or not has_meeting_window(recruit, now)):
        return False
    if recruit.meeting_release == "manual":
        return recruit.meeting_published
    if recruit.meeting_release == "approval":
        return True
    hours = RELEASE_HOURS.get(recruit.meeting_release)
    return bool(hours and recruit.start_time and now >= recruit.start_time - timedelta(hours=hours))


def can_view_meeting(recruit, user, participation=None):
    from .recruit_access import can_access_private

    if not can_access_private(recruit, user, participation):
        return False
    return recruit.user_id == user.pk or (
        settings.RECRUIT_SHARE_MEETING_DETAILS and meeting_is_released(recruit, timezone.now())
    )
