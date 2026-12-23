from django.db import transaction


class RewardSource:
    """Keep source writes and synchronous reward signals in one transaction."""
    @transaction.atomic
    def save(self, *args, **kwargs):
        return super().save(*args, **kwargs)
