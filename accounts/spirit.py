from django.db.models import Sum

from blog.models import PostLike
from diary.models import LikeRecord
from videos.models import PostVideoLike


def received_spirit(user):
    """Return current Feed, Blog and Diary contributions for a user."""
    return (
        PostVideoLike.objects.filter(post__user=user, user__isnull=False).exclude(user=user).count(),
        PostLike.objects.filter(post__author=user).count(),
        LikeRecord.objects.filter(page__author=user).aggregate(total=Sum("like_count"))["total"] or 0,
    )
