from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from redis import Redis
from redis.exceptions import RedisError

from random_call.history import settle
from random_call.matching import PRUNE, QUEUE, key
from random_call.models import CallSession


class Command(BaseCommand):
    help = "Finalize random calls left by interrupted workers."

    def handle(self, **options):
        cutoff = timezone.now() - timedelta(minutes=2)
        stale = CallSession.objects.filter(ended_at__isnull=True, updated_at__lt=cutoff)
        for call_id in stale.values_list("pk", flat=True).iterator():
            settle(call_id, "worker_timeout", stale_before=cutoff)
        if settings.REDIS_URL:
            try:
                with Redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=3) as redis:
                    cursor = 0
                    while True:
                        cursor, waiting = redis.zscan(QUEUE, cursor, count=256)
                        for start in range(0, len(waiting), 256):
                            ids = [member for member, _ in waiting[start:start + 256]]
                            redis.eval(PRUNE, 3, QUEUE, key("owner", ""), key("filters", ""), *ids)
                        if not cursor:
                            break
            except RedisError as error:
                raise CommandError("Could not prune the random-call Redis queue.") from error
