from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.utils.http import url_has_allowed_host_and_scheme

from blog.navigation import comment_url

from .access import visible_notifications
from .models import Notification


@login_required
def open_notification(request, pk):
    notification = get_object_or_404(
        visible_notifications(Notification.objects.select_related("actor", "post", "comment"), request.user.pk),
        pk=pk, recipient=request.user,
    )
    if not notification.is_read:
        Notification.objects.filter(pk=notification.pk).update(is_read=True)

    if notification.target_url and url_has_allowed_host_and_scheme(
        notification.target_url, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    ):
        return redirect(notification.target_url)

    actor = notification.actor
    if notification.type == "message" and actor:
        return redirect("user_messages:send_message", username=actor.username)
    if notification.type in {"like", "footprint", "match"} and actor and not actor.is_superuser:
        return redirect("accounts:user_detail", username=actor.username)
    if notification.type == "comment" and notification.post and not notification.post.is_hidden:
        return redirect(comment_url(notification.post, notification.comment))
    return redirect("accounts:mypage")
