from datetime import timedelta
from django.utils import timezone

from .models import UserPageLog


def save_page_log(request, page_name):

    recent = UserPageLog.objects.filter(
        user=request.user,
        page_name=page_name,
        viewed_at__gte=timezone.now() - timedelta(minutes=30)
    ).exists()

    if not recent:
        UserPageLog.objects.create(
            user=request.user,
            page_name=page_name
        )

def profile_completion(profile):
    from .profile_progress import profile_progress
    return profile_progress(profile).percent


def compatibility(user1, user2):

    if not all(
        getattr(user, "profile", None) and user.profile.allow_matching and user.profile.show_tags
        for user in (user1, user2)
    ):
        return 0

    tags1 = {
        pt.tag_id: pt.level
        for pt in user1.profile.profile_tags.filter(level__in=(1, 2, 3))
    }

    tags2 = {
        pt.tag_id: pt.level
        for pt in user2.profile.profile_tags.filter(level__in=(1, 2, 3))
    }

    score = 0

    for tag_id in tags1:
        if tag_id in tags2:
            score += 10

            diff = abs(tags1[tag_id] - tags2[tag_id])
            score += max(0, 3 - diff)  # ← マイナス防止

    return score
