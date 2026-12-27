from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.exceptions import IrreversibleError
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone
from blog.models import Post, PostLike, Comment, CommentLike
from diary.models import Page, LikeRecord
from videos.models import PostVideo, PostVideoComment, PostVideoLike
from videos.tests import make_user
from .models import SpiritEntry, SpiritAdjustment, RetiredSpiritUsage, CustomUser
from .moderation import adjust
from .spirit import spirit_breakdown
from .test_formal import Fixtures


class Prestage(Fixtures, TestCase):
    def test_bulk_and_comment_like(self):
        p, = Post.objects.bulk_create([Post(author=self.a, title="bulk")])
        PostLike.objects.bulk_create([PostLike(post=p, user=self.b)])
        comment, = Comment.objects.bulk_create([Comment(post=p, author=self.b, body="bulk")])
        self.balance(4)
        CommentLike.objects.create(comment=comment, user=self.a)
        self.balance(4)
        self.assertEqual(sum(spirit_breakdown(self.b).values()), 0)

    def test_bulk_feed_diary(self):
        video, = PostVideo.objects.bulk_create([PostVideo(user=self.a)])
        PostVideoLike.objects.bulk_create([PostVideoLike(user=self.b, post=video)])
        PostVideoComment.objects.bulk_create([PostVideoComment(user=self.b, post=video, text="a")])
        page, = Page.objects.bulk_create([Page(author=self.a, is_public=True)])
        LikeRecord.objects.bulk_create([LikeRecord(user=self.b, page=page, like_count=2)])
        page.refresh_from_db()
        self.assertEqual((page.likes, page.liked_users.count()), (2, 1))
        self.balance(7)

    def test_batch_rollback_and_no_conflict_bypass(self):
        with self.assertRaises(ValueError):
            PostLike.objects.bulk_create([PostLike(post=self.post, user=self.b)], ignore_conflicts=True)
        from django.db import IntegrityError
        with self.assertRaises(IntegrityError):
            PostLike.objects.bulk_create([PostLike(post=self.post, user=self.b) for _ in range(2)])
        self.assertFalse(PostLike.objects.exists())
        self.balance(1)

    def test_admin_owner(self):
        for model, field in [(Post, "author"), (PostVideo, "user"), (Comment, "author")]:
            self.assertIn(field, admin.site._registry[model].get_readonly_fields(None, self.post))

    def test_owner_transfer(self):
        self.post.author = self.b
        with self.assertRaises(ValidationError):
            self.post.save()
        with self.assertRaises(ValidationError):
            Post.objects.filter(pk=self.post.pk).update(author_id=self.b.pk)
        self.balance(1)

    def test_stale_admin_edit(self):
        page = Page.objects.create(author=self.a, is_public=True)
        stale = Page.objects.get(pk=page.pk)
        LikeRecord.objects.create(user=self.b, page=page, like_count=1)
        stale.title = "edit"
        admin.site._registry[Page].save_model(None, stale, None, True)
        page.refresh_from_db()
        self.assertEqual((page.likes, page.title), (1, "edit"))


@skipUnlessDBFeature("has_select_for_update")
class Parallel(Fixtures, TransactionTestCase):
    def race(self, *ops):
        barrier = Barrier(len(ops))
        def run(op):
            try:
                with transaction.atomic():
                    with connections["default"].cursor() as cur:
                        cur.execute("SET LOCAL lock_timeout='5s'")
                    barrier.wait(timeout=10)
                    op()
                return "ok"
            except ValidationError:
                return "conflict"
            finally:
                connections.close_all()
        with ThreadPoolExecutor(len(ops)) as pool:
            return list(pool.map(run, ops))

    def test_same_uuid_other_target(self):
        pk = SpiritEntry.objects.get(target="blog.post:" + str(
            Post.objects.create(author=self.a, title="other").pk)).pk
        token = uuid4()
        self.assertCountEqual(self.race(lambda: self.act(operation=token),
                                        lambda: self.act(operation=token, pk=pk)), ["ok", "conflict"])
        self.assertEqual(SpiritAdjustment.objects.count(), 1)
        self.balance(1)

    def test_mutual(self):
        other = Post.objects.create(author=self.b, title="second")
        done = Barrier(2)
        def like(p, u):
            PostLike.objects.create(post=p, user=u)
            done.wait(timeout=5)
        self.assertEqual(self.race(lambda: like(self.post, self.b), lambda: like(other, self.a)), ["ok"]*2)
        self.balance(2)
        self.assertEqual(sum(spirit_breakdown(self.b).values()), 2)

    def test_cancel_departure_and_like(self):
        other = make_user("extra")
        PostLike.objects.create(post=self.post, user=self.b)
        pk = SpiritEntry.objects.get(reason="like").pk
        self.assertEqual(self.race(lambda: self.act(pk=pk),
                                   lambda: CustomUser.objects.filter(pk=self.b.pk).delete(),
                                   lambda: PostLike.objects.create(user=other, post=self.post)), ["ok"]*3)
        self.balance(2)
        self.assertIsNone(SpiritEntry.objects.get(pk=pk).actor_id)

    def test_admin_edit_parallel(self):
        page = Page.objects.create(author=self.a, is_public=True)
        page.title = "fresh"
        self.assertEqual(self.race(lambda: admin.site._registry[Page].save_model(None, page, None, True),
                                   lambda: LikeRecord.objects.create(page=page, user=self.b, like_count=1)), ["ok"]*2)
        page.refresh_from_db()
        self.assertEqual((page.likes, page.title), (1, "fresh"))
        self.balance(3)


class Reverse(Fixtures, TransactionTestCase):
    def test_history_only(self):
        conn = connections["default"]
        with self.assertRaises(IrreversibleError):
            MigrationExecutor(conn).migrate([("accounts", "0040_profile_item_visibility")])
        self.balance(1)

    def test_downgrade(self):
        SpiritEntry.objects.all().delete()
        conn = connections["default"]
        leaves = MigrationExecutor(conn).loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(conn).migrate(leaves))
        RetiredSpiritUsage.objects.create(actor=self.b, source="feed", reason="comment",
                                          day=timezone.localdate(), amount=3)
        with self.assertRaises(IrreversibleError):
            MigrationExecutor(conn).migrate([("accounts", "0042_alter_spiritrule_code_alter_spiritrule_daily_cap")])
        self.assertEqual(RetiredSpiritUsage.objects.get().amount, 3)
