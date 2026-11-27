from urllib.parse import urlencode

from django.db.models import Q

from .models import Comment

COMMENTS_PER_PAGE = 20
REPLIES_PER_PAGE = 10


def reply_thread(target, post):
    seen = set()
    root = target
    while root.parent_id:
        if root.pk in seen:
            return None
        seen.add(root.pk)
        root = root.parent
        if root.post_id != post.pk or root.is_hidden:
            return None
    return root


def comment_page_number(post, root):
    newer = Comment.objects.filter(post=post, is_hidden=False, parent__isnull=True).filter(
        Q(posted_date__gt=root.posted_date) | Q(posted_date=root.posted_date, pk__gt=root.pk)
    ).count()
    return newer // COMMENTS_PER_PAGE + 1


def comment_url(post, comment):
    url = post.get_absolute_url()
    if comment is None or comment.is_hidden or comment.post_id != post.pk:
        return url
    root = reply_thread(comment, post)
    if root is None:
        return url

    query = {"comments_page": comment_page_number(post, root)}
    if comment.parent_id == root.pk:
        earlier = Comment.objects.filter(post=post, parent=root, is_hidden=False).filter(
            Q(posted_date__lt=comment.posted_date)
            | Q(posted_date=comment.posted_date, pk__lt=comment.pk)
        ).count()
        query.update(thread=root.pk, replies_page=earlier // REPLIES_PER_PAGE + 1)
    elif comment.pk != root.pk:
        # Legacy deeper threads are displayed at their root.
        comment = root
    return f"{url}?{urlencode(query)}#comment-{comment.pk}"
