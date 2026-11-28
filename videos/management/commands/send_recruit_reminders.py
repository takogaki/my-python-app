from datetime import timedelta

from django.conf import settings
from django.db.models import F, Q
from django.core.management.base import BaseCommand
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from videos.models import Recruit, RecruitPreference
from videos.recruit_access import blocked_ids, lock_recruit
from videos.recruit_notifications import notify_meeting_released, notify_users
from videos.recruit_publication import RELEASE_HOURS


class Command(BaseCommand):
    help = "Send one generic reminder per approved user and event start time within 24 hours."

    def handle(self, *args, **options):
        now = timezone.now()
        upcoming = Recruit.objects.filter(
            is_active=True, is_moderated=False, user__is_active=True, status__in=("open", "full"),
            start_time__gt=now, start_time__lte=now + timedelta(hours=24),
        ).exclude(user_id__in=RecruitPreference.objects.filter(restricted=True).values("user_id"))
        sent = 0
        if settings.RECRUIT_SHARE_MEETING_DETAILS:
            self.notify_scheduled_releases(now)

        for recruit_id in upcoming.order_by("pk").values_list("pk", flat=True).iterator():
            with transaction.atomic():
                try:
                    recruit = lock_recruit(upcoming, pk=recruit_id)
                except Http404:
                    continue
                recipients = recruit.participants.filter(status="approved", user__is_active=True).exclude(
                    reminder_sent_for=recruit.start_time,
                ).exclude(user_id__in=blocked_ids(recruit.user_id)).exclude(
                    user_id__in=RecruitPreference.objects.filter(restricted=True).values("user_id"),
                )
                recipient_ids = list(recipients.values_list("user_id", flat=True))
                notify_users(recipient_ids, "参加予定の募集は24時間以内に開始します。募集詳細で参加意思を回答できます。")
                sent += recipients.update(reminder_sent_for=recruit.start_time)
        self.stdout.write(f"Reminder records processed: {sent}")


    def notify_scheduled_releases(self, now):
        due = Q()
        for policy, hours in RELEASE_HOURS.items():
            due |= Q(meeting_release=policy, start_time__lte=now + timedelta(hours=hours))
        candidates = Recruit.objects.filter(
            due, is_active=True, is_moderated=False, user__is_active=True,
            meeting_paused=False, meeting_notification_sent=False, status__in=("open", "full"),
            end_time__gt=now,
        ).filter(end_time__gt=F("start_time")).exclude(
            user_id__in=RecruitPreference.objects.filter(restricted=True).values("user_id"),
        )
        for recruit_id in candidates.order_by("pk").values_list("pk", flat=True).iterator():
            with transaction.atomic():
                try:
                    recruit = lock_recruit(candidates, pk=recruit_id)
                except Http404:
                    continue
                notify_meeting_released(recruit)
