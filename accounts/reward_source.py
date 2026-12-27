"""Lifecycle coordination for reward-bearing rows in the default database."""
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, models, transaction


def coordinate_rewards(*, deleting_user=False):
    """Let writers overlap, but finish them before collecting withdrawal cascades."""
    if connection.vendor == "postgresql":
        if not connection.in_atomic_block:
            raise RuntimeError("A reward transaction is required")
        with connection.cursor() as cursor:
            if deleting_user:
                cursor.execute("SELECT pg_advisory_xact_lock(18731, 1)")
            else:
                cursor.execute("SELECT pg_advisory_xact_lock_shared(18731, 1)")


def attribution(model):
    return tuple(f for f in model._meta.fields if f.name in ("author", "user", "post", "page"))


class RewardQuerySet(models.QuerySet):
    def update(self, **kwargs):
        # QuerySet.update and bulk_update skip the page lock and reward signals.
        if self.model._meta.label_lower == "diary.likerecord" and "like_count" in kwargs:
            raise IntegrityError("日記のいいね回数は専用APIまたは個別のsave()で更新してください。")
        if any(f.name in kwargs or f.attname in kwargs for f in attribution(self.model)):
            raise ValidationError("報酬の帰属先は変更できません。")
        return super().update(**kwargs)

    @transaction.atomic
    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False, update_conflicts=False,
                    update_fields=None, unique_fields=None):
        # A database bulk INSERT does not emit the signals used by the reward ledger.
        if ignore_conflicts or update_conflicts or update_fields or unique_fields:
            raise ValueError("Reward sources require explicit conflict handling")
        if batch_size is not None and batch_size <= 0:
            raise ValueError("batch_size must be positive")
        rows = list(objs)
        coordinate_rewards()
        for obj in rows:
            obj.save(force_insert=True, using=self.db)
        return rows

    @transaction.atomic
    def delete(self):
        coordinate_rewards()
        return super().delete()


class RewardSource(models.Model):
    objects = RewardQuerySet.as_manager()

    class Meta:
        abstract = True

    @transaction.atomic
    def delete(self, *args, **kwargs):
        coordinate_rewards()
        return super().delete(*args, **kwargs)

    @transaction.atomic
    def save(self, *args, **kwargs):
        coordinate_rewards()
        # Diary reactions validate both foreign keys under the page lock in prepare_like.
        if (self.pk is not None and not kwargs.get("force_insert")
                and self._meta.label_lower != "diary.likerecord"):
            fields = attribution(type(self))
            current = type(self).objects.filter(pk=self.pk).values(
                *(f.attname for f in fields)
            ).first()
            if current and any(current[f.attname] != getattr(self, f.attname) for f in fields):
                raise ValidationError("報酬の帰属先は変更できません。")
        return super().save(*args, **kwargs)
