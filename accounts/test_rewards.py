from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, close_old_connections, transaction
from django.test import TestCase, TransactionTestCase, RequestFactory, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from blog.models import Post, Comment, PostLike
from diary.models import Page, LikeRecord
from diary.views import like_diary
from random_call.history import settle
from random_call.models import CallSession, CallSpiritGrant
from videos.models import PostVideo, PostVideoComment, PostVideoLike
from videos.tests import make_user
from .models import SpiritEntry, SpiritTitle, SpiritTitlePart, SpiritRule
from .spirit import reward_history, spirit_breakdown


class Rewards(TestCase):
    def setUp(self):
        self.a, self.b = make_user("local_a"), make_user("local_b")
        self.client.force_login(self.b)

    def total(self):
        return sum(spirit_breakdown(self.a).values())

    def test_feed_and_board(self):
        for model, likes, comments, who, body in [
            (Post, PostLike, Comment, "author", "body"),
            (PostVideo, PostVideoLike, PostVideoComment, "user", "text"),
        ]:
            post = model.objects.create(**{who: self.a})
            post.save()
            likes.objects.create(post=post, user=self.a)
            comments.objects.create(post=post, **{who: self.a, body: "self"})
            like = likes.objects.create(post=post, user=self.b)
            comment = comments.objects.create(post=post, **{who: self.b, body: "hello"})
            comment.save()
            comments.objects.create(post=post, **{who: self.b, body: "hello"})
            self.assertEqual(self.total(), 3)
            like.delete()
            self.assertEqual(self.total(), 2)
            comment.delete()
            self.assertEqual(self.total(), 1)
            post.delete()
            self.assertEqual(self.total(), 0)
            self.assertEqual(sum(r[2] for r in reward_history(self.a)), 0)

    def test_anonymous_and_hidden(self):
        guest = Post.objects.create(body="guest")
        Comment.objects.create(post=guest, author=self.b, body="test")
        post = Post.objects.create(author=self.a)
        Comment.objects.create(post=post, body="guest")
        self.assertEqual(self.total(), 1)
        post.is_hidden = True
        post.save()
        self.assertEqual(self.total(), 0)
        self.assertEqual(self.client.post(reverse("blog:toggle_post_like", args=[post.pk])).status_code, 404)
        self.assertFalse(SpiritEntry.objects.exclude(user=self.a).exists())

    def test_diary(self):
        page = Page.objects.create(author=self.a, is_public=True)
        url = reverse("diary:like_diary", args=[page.pk])
        page.save()
        for user, count in [(self.b, 10), (make_user("local_c"), 5), (make_user("local_d"), 7)]:
            self.client.force_login(user)
            for n in range(count):
                for retry in range(2):
                    data = self.client.post(url, {"expected": n}).json()
                    self.assertEqual(data["user_like_count"], n + 1)
                    self.assertEqual(data["already_liked"], bool(retry))
            if count == 10:
                self.assertTrue(self.client.post(url, {"expected": 10}).json()["at_limit"])
        self.assertEqual((data["unique_users"], data["likes"], self.total()), (3, 22, 23))
        self.assertEqual(sum(r[2] for r in reward_history(self.a)), 23)
        with self.assertRaises(IntegrityError), transaction.atomic():
            LikeRecord.objects.filter(page=page).update(like_count=11)
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(url).status_code, 401)
        self.client.force_login(self.b)
        page.is_public = False
        page.save(update_fields=["is_public"])
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_legacy(self):
        page = Page.objects.create(author=self.a, is_public=True)
        LikeRecord.objects.bulk_create([LikeRecord(legacy_units=None, page=page, user=self.b, like_count=4)])
        self.assertEqual(self.total(), 5)
        self.client.post(reverse("diary:like_diary", args=[page.pk]), {"expected": 4})
        self.assertEqual(self.total(), 6)
        self.assertEqual(sum(r[2] for r in reward_history(self.a)), 6)
        page.delete()
        self.assertEqual(sum(r[2] for r in reward_history(self.a)), 0)
        self.assertEqual(self.total(), 0)

    def test_rule_and_rollback(self):
        SpiritRule.objects.create(code="blog.post", amount=2, daily_cap=2)
        Post.objects.create(author=self.a, body="one")
        Post.objects.create(author=self.a, body="two")
        self.assertEqual(self.total(), 2)
        with patch("accounts.rewards.award", side_effect=IntegrityError), self.assertRaises(IntegrityError):
            PostVideo.objects.create(user=self.a)
        self.assertFalse(PostVideo.objects.exists())

    def test_title_and_admin(self):
        url = reverse("accounts:spirit_title_edit")
        call = CallSession.objects.create(id=uuid4(), caller=self.a, callee=self.b)
        CallSpiritGrant.objects.create(session=call, user=self.b, day=timezone.localdate(), amount=499)
        self.assertEqual(self.client.post(url, {"slot1": "x"}).status_code, 302)
        self.assertFalse(SpiritTitle.objects.exists())
        Post.objects.create(author=self.b)
        SpiritTitlePart.objects.create(slot=1, text="ok")
        SpiritTitlePart.objects.create(slot=1, text="off", is_active=False)
        for invalid in [{"slot1": "off"}, {"slot2": "ok"}, {"slot1": "x"}]:
            self.assertEqual(self.client.post(url, invalid).status_code, 200)
            self.assertEqual(SpiritTitle.objects.get().slot1, "")
        self.assertEqual(self.client.post(url, {"slot1": "ok"}).status_code, 302)
        self.assertEqual(SpiritTitle.objects.get().slot1, "ok")
        self.assertEqual(self.client.get(reverse("admin:accounts_spiritentry_changelist")).status_code, 302)

    def test_nonce_and_dashboard(self):
        from django.core.management import call_command
        from io import StringIO
        for caption in ("a", "b"):
            post = PostVideo(user=self.a, caption=caption)
            post.reward_nonce = "same"
            post.save()
        self.assertEqual(self.total(), 1)
        out = StringIO()
        call_command("audit_spirit", stdout=out)
        self.assertIn('"over_rows": 0', out.getvalue())
        self.b.is_staff = self.b.is_superuser = True
        self.b.save()
        self.assertContains(self.client.get(reverse("admin:accounts_spiritentry_changelist")), "相互いいね")
        self.assertContains(self.client.get(reverse("admin:accounts_customuser_change", args=[self.a.pk])), "合計 1")

    def test_user_cascade(self):
        from django.db import connection
        post = PostVideo.objects.create(user=self.a)
        PostVideoLike.objects.create(user=self.b, post=post)
        self.b.delete()
        connection.check_constraints()
        self.assertEqual(self.total(), 1)
        self.a.delete()
        connection.check_constraints()
        self.assertFalse(SpiritEntry.objects.exists())

    def test_disabled_rules(self):
        from .spirit import profile_reward_amount
        for code in ("call.minute", "profile.complete", "feed.like"):
            SpiritRule.objects.create(code=code, enabled=False)
        self.assertEqual(profile_reward_amount(), 0)
        call = CallSession.objects.create(id=uuid4(), caller=self.a, callee=self.b, connected_ms=60000)
        settle(call.pk, "ended")
        post = PostVideo.objects.create(user=self.a)
        PostVideoLike.objects.create(user=self.b, post=post)
        self.assertEqual(self.total(), 1)

    def test_pair_and_day(self):
        for i in range(5):
            call = CallSession.objects.create(id=uuid4(), caller=self.a, callee=self.b, connected_ms=60000 if i else 0)
            settle(call.pk, "disconnect")
            settle(call.pk, "ended")
            self.assertEqual(self.total(), min(i, 3))
        call = CallSession.objects.create(id=uuid4(), caller=self.a, callee=make_user("local_c"), connected_ms=3600000)
        settle(call.pk, "ended")
        self.assertEqual(self.total(), 30)


class ConcurrentDiary(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_last_slot(self):
        a, b = make_user("local_a"), make_user("local_b")
        page = Page.objects.create(author=a, is_public=True, likes=9)
        LikeRecord.objects.create(user=b, page=page, like_count=9)
        barrier = Barrier(6)

        def send(_):
            try:
                req = RequestFactory().post("/", {"expected": "9"})
                req.user = b
                barrier.wait(timeout=10)
                return like_diary(req, page.pk).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(list(pool.map(send, range(6))), [200] * 6)
        page.refresh_from_db()
        self.assertEqual((page.likes, page.like_records.get().like_count), (10, 10))
        self.assertEqual(spirit_breakdown(a)["diary_spirit"], 11)


class LegacyMigration(TransactionTestCase):
    def test_grandfathered_excess_is_preserved(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        from django.core.management import call_command
        from io import StringIO
        import json

        executor = MigrationExecutor(connection)
        targets = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(targets))
        a, b = make_user("old_owner"), make_user("old_reader")
        before = [("diary", "0016_sitenoticeread")]
        executor.migrate(before)
        apps = executor.loader.project_state(before).apps
        page = apps.get_model("diary", "Page").objects.create(author_id=a.pk, likes=12, is_public=True)
        apps.get_model("diary", "LikeRecord").objects.create(page=page, user_id=b.pk, like_count=12)
        MigrationExecutor(connection).migrate(targets)
        self.assertEqual(spirit_breakdown(a)["diary_spirit"], 12)
        out = StringIO()
        call_command("audit_spirit", stdout=out)
        audit = json.loads(out.getvalue())
        self.assertEqual((audit["affected_owners"], audit["over_rows"], audit["hypothetical_clip_delta"]), (1, 1, -2))
        with self.assertRaises(IntegrityError), transaction.atomic():
            LikeRecord.objects.update(like_count=13)
        self.assertEqual(LikeRecord.objects.get().like_count, 12)
