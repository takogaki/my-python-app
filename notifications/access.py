from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q

from videos.recruit_access import blocked_ids, is_blocked, lock_contact_pair


def visible_notifications(queryset, recipient_id):
    """System and moderation notices retain their existing recipient rules."""
    return queryset.exclude(Q(actor_id__in=blocked_ids(recipient_id)) & ~Q(type="system"))


@database_sync_to_async
def handoff_contact(first_id, second_id, send, payload):
    """Check under the same pair lock held by block creation through ASGI handoff."""
    with transaction.atomic():
        lock_contact_pair(first_id, second_id)
        if is_blocked(first_id, second_id):
            return False
        async_to_sync(send)(text_data=payload)
        return True


@database_sync_to_async
def notification_actor(event):
    """Legacy queued DM events identify the actor by username."""
    return get_user_model().objects.filter(username=event.get("sender")).values_list("pk", flat=True).first()


async def deliver_chat_notification(consumer, event, payload):
    actor_id = event.get("actor_id")
    if actor_id is None and event.get("event") == "message":
        actor_id = await notification_actor(event)
        if actor_id is None:
            return
    if actor_id is not None:
        await handoff_contact(actor_id, consumer.scope["user"].pk, consumer.send, payload)
    else:
        await consumer.send(text_data=payload)
