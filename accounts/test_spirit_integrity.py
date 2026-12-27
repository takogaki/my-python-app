"""Regression tests for withdrawal, ledger consistency, moderation and retries."""

import json
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.db import connections, transaction
from django.test import TestCase, TransactionTestCase, RequestFactory, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from blog.models import Post, Comment, PostLike
from blog.views import toggle_post_like
from diary.models import LikeRecord, Page
from random_call.history import settle, granted_total
from random_call.models import CallSession, CallSpiritGrant
from videos.models import PostVideo, PostVideoLike
from videos.tests import make_user

from .admin import SpiritRuleForm
from .models import CustomUser, RetiredSpiritUsage, SpiritEntry, SpiritRule
from .spirit import spirit_breakdown, reward_history


class IntegrityTests(TestCase):
    def setUp(self):
        self.a, self.b, self.c = [make_user("regression_" + key) for key in "abc"]

    def audit(self):
        out = StringIO()
        call_command("audit_spirit", stdout=out)
        return json.loads(out.getvalue())

    def test_multi_account_delete_legacy_and_increment(self):
        p = Page.objects.create(author=self.a, is_public=True, likes=3)
        p.liked_users.add(self.b)
        LikeRecord._base_manager.bulk_create(
            [LikeRecord(page=p, user=self.b, legacy_units=None, like_count=3)]
        )
        board = Post.objects.create(author=self.a)
        feed = PostVideo.objects.create(user=self.a)
        PostLike._base_manager.bulk_create([PostLike(post=board, user=self.b, legacy_units=None)])
        PostVideoLike._base_manager.bulk_create(
            [PostVideoLike(post=feed, user=self.c, legacy_units=None)]
        )
        self.client.force_login(self.b)
        url = reverse("diary:like_diary", args=[p.pk])
        self.assertEqual(self.client.post(url, {"expected": 3}).json()["likes"], 4)
        before = spirit_breakdown(self.a)
        self.assertEqual(before["diary_spirit"], 5)
        CustomUser.objects.filter(pk__in=[self.b.pk, self.c.pk]).delete()
        self.assertEqual(spirit_breakdown(self.a), before)
        p.refresh_from_db()
        self.assertEqual((p.likes, p.liked_users.count()), (0, 0))
        self.assertEqual(sum(row[2] for row in reward_history(self.a)), sum(before.values()))
        self.assertEqual(self.audit()["mismatched_users"], 0)
        self.assertFalse(SpiritEntry.objects.filter(reason="like", actor__isnull=False).exists())
        p.delete()
        self.assertEqual(spirit_breakdown(self.a)["diary_spirit"], 0)

    def test_receiver_deletion_does_not_free_actor_allowance(self):
        SpiritRule.objects.create(code="blog.comment", daily_cap=1)
        first = Post.objects.create(author=self.a)
        Comment.objects.create(author=self.b, post=first, body="first")
        self.a.delete()
        self.assertEqual(RetiredSpiritUsage.objects.get(actor=self.b).amount, 1)
        second = Post.objects.create(author=self.c)
        Comment.objects.create(author=self.b, post=second, body="next")
        self.assertEqual(spirit_breakdown(self.c)["blog_spirit"], 1)
        self.b.delete()
        self.assertFalse(RetiredSpiritUsage.objects.exists())

    def test_cascade_rollback_preserves_source(self):
        page = Page.objects.create(author=self.a, is_public=True)
        self.client.force_login(self.b)
        self.client.post(reverse("diary:like_diary", args=[page.pk]))
        with transaction.atomic():
            CustomUser.objects.filter(pk=self.b.pk).delete()
            transaction.set_rollback(True)
        page.refresh_from_db()
        self.assertEqual(
            (page.likes, page.liked_users.count(), page.like_records.count()), (1, 1, 1)
        )
        self.assertEqual(spirit_breakdown(self.a)["diary_spirit"], 2)

    def test_orphaned_call_grant_keeps_timestamp_and_cap(self):
        call = CallSession.objects.create(
            id=uuid4(), caller=self.b, callee=self.a, connected_ms=1800000
        )
        settle(call.pk, "ended")
        call.refresh_from_db()
        self.b.delete()
        row = CallSpiritGrant.objects.get(user=self.a)
        self.assertIsNone(row.session_id)
        self.assertEqual(row.granted_at, call.ended_at)
        self.assertEqual(reward_history(self.a)[0][0], call.ended_at)
        self.assertEqual(granted_total(self.a.pk, timezone.localdate()), 30)
        self.assertFalse(CallSession.objects.exists())

    def test_hidden_source_cannot_issue_with_cached_instance(self):
        post = Post.objects.create(author=self.a)
        Post.objects.filter(pk=post.pk).update(is_hidden=True)
        PostLike.objects.create(user=self.b, post=post)
        Comment.objects.create(author=self.c, post=post, body="stale")
        Post.objects.filter(pk=post.pk).update(is_hidden=False)
        self.assertEqual(spirit_breakdown(self.a)["blog_spirit"], 1)
        self.assertEqual(SpiritEntry.objects.filter(amount__lt=0).count(), 0)

    def test_repeated_bulk_moderation_and_normal_unlike(self):
        post = Post.objects.create(author=self.a)
        like = PostLike.objects.create(post=post, user=self.b)
        qs = Post.objects.filter(pk=post.pk)
        for hidden in (True, True, False, False, True):
            qs.update(is_hidden=hidden)
        like.delete()
        self.assertEqual(spirit_breakdown(self.a)["blog_spirit"], 1)
        self.assertEqual(SpiritEntry.objects.filter(amount__lt=0).count(), 1)

    def test_hidden_parent_rejects_new_reward(self):
        post = Post.objects.create(author=self.a)
        comment = Comment.objects.create(post=post, author=self.b, body="parent")
        Comment.objects.filter(pk=comment.pk).update(is_hidden=True)
        Comment.objects.create(post=post, parent=comment, author=self.c, body="new")
        self.assertEqual(spirit_breakdown(self.a)["blog_spirit"], 2)

    def test_rule_inheritance_and_deliberate_unlimited(self):
        data = dict(code="feed.post", amount=1, enabled=True, daily_cap="")
        form = SpiritRuleForm(data=data)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().effective_cap, 30)
        self.assertEqual(SpiritRule(code="blog.comment").effective_cap, 100)
        data.update(code="blog.post", daily_cap=0)
        self.assertFalse(SpiritRuleForm(data=data).is_valid())
        confirmed = SpiritRuleForm(data=dict(data, confirm_unlimited=True))
        self.assertTrue(confirmed.is_valid(), confirmed.errors)
        self.assertEqual(confirmed.save().effective_cap, 0)

    def test_legacy_rule_amount_reversed_at_original_value(self):
        # Existing non-standard credits must not be rewritten by the new rate.
        post = Post.objects.create(author=self.a)
        like = PostLike.objects.create(post=post, user=self.b)
        SpiritEntry.objects.filter(reason="like").update(amount=4)
        SpiritRule.objects.create(code="blog.like", amount=2)
        like.delete()
        self.assertTrue(SpiritEntry.objects.filter(amount=-4, reversal_of__amount=4).exists())
        PostLike.objects.create(post=post, user=self.b)
        self.assertEqual(spirit_breakdown(self.a)["blog_spirit"], 2)

    def test_admin_edit_validates_the_read_only_rule_code(self):
        from django.contrib import admin
        from .admin import SpiritRuleAdmin

        request = RequestFactory().get("/")
        request.user = self.a
        self.a.is_superuser = True
        rule = SpiritRule.objects.create(code="blog.like", daily_cap=3)
        model_admin = SpiritRuleAdmin(SpiritRule, admin.site)
        form = model_admin.get_form(request, rule)
        self.assertFalse(form({"amount": 1, "daily_cap": ""}, instance=rule).is_valid())
        self.assertFalse(model_admin.has_delete_permission(request, rule))

    def test_admin_cannot_clear_existing_like_limit_silently(self):
        rule = SpiritRule.objects.create(code="diary.like", daily_cap=2)
        data = dict(code=rule.code, amount=1, enabled=True, daily_cap="")
        self.assertFalse(SpiritRuleForm(data=data, instance=rule).is_valid())

    def test_like_amount_fixed_even_with_old_rule(self):
        SpiritRule.objects.create(code="blog.like", amount=4)
        post = Post.objects.create(author=self.a)
        first = PostLike.objects.create(post=post, user=self.b)
        self.assertEqual(spirit_breakdown(self.a)["blog_spirit"], 2)
        first.delete()
        self.assertEqual(spirit_breakdown(self.a)["blog_spirit"], 1)
        self.assertFalse(SpiritRuleForm(data=dict(code="feed.like", amount=4)).is_valid())

    def test_audit_detects_mismatch_without_changing_data(self):
        Page.objects.create(author=self.a, likes=9)
        with patch(
            "accounts.management.commands.audit_spirit.spirit_breakdown",
            return_value={"diary_spirit": 77},
        ):
            result = self.audit()
        self.assertEqual(result["diary_count_differences"], 1)
        self.assertGreater(result["mismatched_users"], 0)
        self.assertNotEqual(result["current_total"], result["preserved_total"])
        self.assertEqual(Page.objects.get().likes, 9)


@skipUnlessDBFeature("has_select_for_update")
class ParallelTests(TransactionTestCase):
    def setUp(self):
        self.owner, self.actor = make_user("thread_owner"), make_user("thread_actor")
        self.post = Post.objects.create(author=self.owner)

    def race(self, *operations):
        barrier = Barrier(len(operations))

        def run(op):
            try:
                barrier.wait(timeout=10)
                return op()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(len(operations)) as pool:
            return list(pool.map(run, operations))

    def like(self):
        request = RequestFactory().post("/", {"liked": "true"})
        request.user = self.actor
        return toggle_post_like(request, self.post.pk).status_code

    def test_identical_board_requests(self):
        self.assertEqual(self.race(self.like, self.like, self.like), [200] * 3)
        self.assertEqual(self.post.likes.count(), 1)
        self.assertEqual(spirit_breakdown(self.owner)["blog_spirit"], 2)

    def test_hide_and_like_preserve_committed_credit(self):
        self.race(
            lambda: PostLike.objects.create(post=self.post, user=self.actor),
            lambda: Post.objects.filter(pk=self.post.pk).update(is_hidden=True),
        )
        self.assertIn(spirit_breakdown(self.owner)["blog_spirit"], (1, 2))
        self.assertFalse(SpiritEntry.objects.filter(amount__lt=0).exists())


class DiarySourceTests(TestCase):
    def test_counter_and_actor_follow_orm_changes(self):
        author, reader = make_user("source_owner"), make_user("source_actor")
        page = Page.objects.create(author=author, is_public=True)
        record = LikeRecord.objects.create(page=page, user=reader, like_count=2)
        record.like_count += 1
        record.save(update_fields=["like_count"])
        record.save()
        page.refresh_from_db()
        self.assertEqual((page.likes, page.liked_users.count()), (3, 1))
        self.assertEqual(spirit_breakdown(author)["diary_spirit"], 4)
        record.delete()
        page.refresh_from_db()
        self.assertEqual((page.likes, page.liked_users.count()), (0, 0))
        self.assertEqual(spirit_breakdown(author)["diary_spirit"], 1)

    def test_like_record_cannot_be_moved(self):
        author, reader = make_user("transfer_owner"), make_user("transfer_actor")
        page = Page.objects.create(author=author, is_public=True)
        record = LikeRecord.objects.create(page=page, user=reader, like_count=1)
        record.user = author
        with self.assertRaises(ValueError):
            record.save()
        record.refresh_from_db()
        self.assertEqual(record.user_id, reader.pk)


class GrantMigrationTests(TransactionTestCase):
    def test_preexisting_grant_survives_migration_and_partner_delete(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        before = [("random_call", "0002_callpreference")]
        executor = MigrationExecutor(connection)
        targets = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(targets))
        owner, partner = make_user("old_caller"), make_user("old_callee")
        executor.migrate(before)
        apps = executor.loader.project_state(before).apps
        ended = timezone.now() - timezone.timedelta(days=2)
        call = apps.get_model("random_call", "CallSession").objects.create(
            id=uuid4(), caller_id=owner.pk, callee_id=partner.pk, ended_at=ended
        )
        apps.get_model("random_call", "CallSpiritGrant").objects.create(
            user_id=owner.pk, session=call, day=timezone.localdate(ended), amount=7
        )
        MigrationExecutor(connection).migrate(targets)
        partner.delete()
        self.assertEqual(granted_total(owner.pk), 7)
        self.assertEqual(reward_history(owner), [(ended, "ランダム通話", 7)])
        self.assertEqual(granted_total(owner.pk, timezone.localdate()), 0)
