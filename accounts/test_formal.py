from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from blog.models import Post, PostLike
from diary.models import Page, LikeRecord
from random_call.models import CallSession, CallSpiritGrant
from random_call.history import granted_total
from videos.tests import make_user
from .models import SpiritEntry, SpiritAdjustment, ProfileCompletionGrant
from .moderation import adjust
from .spirit import spirit_breakdown, reward_history
from .management.commands.audit_spirit import independent_breakdown


class Fixtures:
    def setUp(self):
        self.a, self.b, self.op = [make_user("formal_" + x) for x in ("owner", "actor", "staff")]
        self.op.is_staff = self.op.is_superuser = True
        self.op.save()
        self.post = Post.objects.create(author=self.a, title="sample")
        self.item = SpiritEntry.objects.get(user=self.a)

    def data(self, **changes):
        return dict(dict(action="cancel", kind="entry", pk=self.item.pk, recipient=self.a.pk,
                         amount=1, reason="verified", operation=uuid4()), **changes)

    def act(self, **changes):
        return adjust(operator=self.op, **self.data(**changes))

    def balance(self, expected):
        summary = spirit_breakdown(self.a)
        self.assertEqual(summary, independent_breakdown(self.a))
        self.assertEqual(sum(summary.values()), expected)
        self.assertEqual(sum(x[2] for x in reward_history(self.a)), expected)


class Formal(Fixtures, TestCase):
    def test_title_and_dashboard(self):
        ProfileCompletionGrant.objects.create(user=self.a, amount=499)
        self.client.force_login(self.a)
        url = reverse("accounts:spirit_title_edit")
        self.assertEqual(self.client.get(url).status_code, 200)
        ev = self.act()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.get(reverse("accounts:mypage")).context["total_spirit"], 499)
        self.act(previous=ev.pk, action="restore")
        self.assertEqual(self.client.get(url).status_code, 200)
        self.balance(500)

    def test_cancel_does_not_reopen_post_limit(self):
        from .models import SpiritRule
        SpiritRule.objects.create(code="blog.post", daily_cap=1)
        self.act()
        Post.objects.create(author=self.a, title="later")
        self.balance(0)

    def test_retry_and_stale(self):
        args = self.data()
        first = self.act(**args)
        self.assertEqual(self.act(**args), first)
        self.balance(0)
        restore = self.data(action="restore", previous=first.pk)
        self.act(**restore)
        self.act(**restore)
        self.act(**args)
        for changes in ({}, dict(action="restore", previous=first.pk)):
            with self.assertRaises(ValidationError):
                self.act(**changes)
        self.balance(1)
        self.assertEqual(SpiritAdjustment.objects.count(), 2)

    def test_validation_and_permissions(self):
        for changes in (dict(reason=" "), dict(amount=2), dict(recipient=self.b.pk), dict(action="restore")):
            with self.assertRaises(ValidationError):
                self.act(**changes)
        with self.assertRaises(PermissionDenied):
            adjust(operator=self.b, **self.data())
        self.b.is_staff = True
        self.b.save()
        self.b.user_permissions.add(Permission.objects.get(codename="cancel_spirit"))
        op = type(self.b).objects.get(pk=self.b.pk)
        event = adjust(operator=op, **self.data())
        with self.assertRaises(PermissionDenied):
            adjust(operator=op, **self.data(action="restore", previous=event.pk))
        self.assertEqual(event.operator, op)

    def test_admin_post_csrf_and_private_reason(self):
        url = reverse("admin:accounts_spiritadjustment_adjust")
        self.client.force_login(self.op)
        self.assertContains(self.client.get(url), "csrfmiddlewaretoken")
        guarded = Client(enforce_csrf_checks=True)
        guarded.force_login(self.op)
        self.assertEqual(guarded.post(url, self.data(confirm=True)).status_code, 403)
        payload = self.data(confirm=True, reason="moderator-only")
        for _ in range(2):
            self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertEqual(SpiritAdjustment.objects.count(), 1)
        self.assertNotIn("moderator-only", str(reward_history(self.a)))
        self.assertContains(self.client.get(reverse("admin:accounts_spiritadjustment_changelist")), "取消・復元")
        self.balance(0)

    def test_visibility_and_unlike_while_cancelled(self):
        like = PostLike.objects.create(post=self.post, user=self.b)
        pk = SpiritEntry.objects.get(reason="like").pk
        event = self.act(pk=pk)
        for state in (True, False):
            Post.objects.filter(pk=self.post.pk).update(is_hidden=state)
            self.balance(1)
        like.delete()
        self.balance(1)
        self.assertEqual(event.successor.action, "close")
        with self.assertRaises(ValidationError):
            self.act(pk=pk, action="restore", previous=event.pk)

    def test_legacy_withdrawal_restore(self):
        page = Page.objects.create(author=self.a, is_public=False, likes=3)
        like, = LikeRecord._base_manager.bulk_create([
            LikeRecord(page=page, user=self.b, like_count=3, legacy_units=None)])
        event = self.act(kind="diary", pk=like.pk, amount=3)
        self.b.delete()
        self.balance(1)
        row = SpiritEntry.objects.get(key=event.target)
        self.act(pk=row.pk, amount=3, previous=event.pk, action="restore")
        self.balance(4)

    def test_native_grants_keep_gross_limits(self):
        profile = ProfileCompletionGrant.objects.create(user=self.a, amount=50)
        session = CallSession.objects.create(id=uuid4(), caller=self.a, callee=self.b)
        call = CallSpiritGrant.objects.create(user=self.a, amount=30, session=session, day=timezone.localdate())
        self.balance(81)
        for kind, row in (("call", call), ("profile", profile)):
            ev = self.act(kind=kind, pk=row.pk, amount=row.amount)
            self.balance(81-row.amount)
            self.assertEqual(granted_total(self.a.pk, timezone.localdate()), 30)
            self.assertTrue(ProfileCompletionGrant.objects.filter(user=self.a).exists())
            self.act(kind=kind, pk=row.pk, amount=row.amount, previous=ev.pk, action="restore")
            self.balance(81)

    def test_legacy_unlike_does_not_double_debit(self):
        like, = PostLike._base_manager.bulk_create([PostLike(post=self.post, user=self.b, legacy_units=None)])
        self.act(kind="blog", pk=like.pk)
        like.delete()
        self.balance(1)


@skipUnlessDBFeature("has_select_for_update")
class Contention(Fixtures, TransactionTestCase):
    def test_concurrent_cancel_and_restore(self):
        for balance in (0, 1):
            barrier = Barrier(3)
            previous = SpiritAdjustment.objects.first() if balance else None

            def op(_):
                try:
                    barrier.wait(timeout=10)
                    return self.act(action="restore" if previous else "cancel",
                                    previous=previous.pk if previous else None).pk
                except ValidationError:
                    return None
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(3) as pool:
                self.assertEqual(sum(bool(x) for x in pool.map(op, range(3))), 1)
            self.balance(balance)
