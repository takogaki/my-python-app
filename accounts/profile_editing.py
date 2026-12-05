"""Persist profile answers while the calling transaction holds the user lock."""

import logging

from notifications.models import Notification
from videos.models import RecruitPreference
from videos.recruit_access import blocked_ids

from .models import CustomUser, ProfileTag
from .profile_catalog import DECLINED

logger = logging.getLogger(__name__)


def apply_profile_changes(profile, form, previous_matching):
    data = form.cleaned_data
    profile.declined_fields = [item for item in ("job", "industry", "tags") if data[f"decline_{item}"]]
    if data["residence"] == DECLINED:
        profile.declined_fields.append("residence")
    profile.save()
    apply_residence(profile, data["residence"], previous_matching)
    tags = form.tag_levels
    profile.profile_tags.exclude(tag_id__in=tags).delete()
    added = []
    for tag_id, level in tags.items():
        _, created = ProfileTag.objects.update_or_create(
            profile=profile, tag_id=tag_id, defaults={"level": int(level)},
        )
        if created:
            added.append(tag_id)
    if added and profile.allow_matching:
        notify_profile_tag_matches(profile.user, added)


def apply_residence(profile, answer, previous_matching):
    area = "" if answer == DECLINED else answer
    preference = RecruitPreference.objects.filter(user_id=profile.user_id).first()
    if preference:
        changed_area = preference.residence_prefecture != area
        if changed_area or previous_matching != profile.allow_matching:
            values = {"residence_matching": profile.allow_matching}
            if changed_area:
                values.update(residence_prefecture=area, residence_municipality="")
            RecruitPreference.objects.filter(pk=preference.pk).update(**values)
    elif area:
        RecruitPreference.objects.create(
            user_id=profile.user_id, residence_prefecture=area, residence_matching=profile.allow_matching,
        )


def notify_profile_tag_matches(owner, added):
    recipients = CustomUser.objects.filter(
        profile__profile_tags__tag_id__in=added, profile__allow_matching=True,
        is_active=True, is_superuser=False,
    ).exclude(pk=owner.pk).exclude(pk__in=blocked_ids(owner.pk)).exclude(
        pk__in=Notification.objects.filter(actor=owner, type="tag_match", is_read=False).values("recipient_id"),
    ).distinct()
    Notification.objects.bulk_create([
        Notification(recipient=target, actor=owner, type="tag_match", verb="さんとタグが一致しました")
        for target in recipients
    ])


def discard_rolled_back_avatar(upload):
    # New uploads use unique names. Delete only a file that was actually written.
    if upload and upload._committed:
        try:
            upload.storage.delete(upload.name)
        except Exception:
            logger.exception("Could not remove a profile image after rollback")
