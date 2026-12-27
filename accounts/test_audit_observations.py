"""Acceptance counterparts of the 16 historical observations in cc1643b."""

from uuid import uuid4
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from accounts.models import SpiritEntry, SpiritRule, SpiritTitle, UserLike, Match, SavedPost
from accounts.spirit import spirit_breakdown, reward_history
from blog.models import Post, Comment, PostLike, CommentLike, PrivatePost
from diary.models import Page, LikeRecord
from random_call.models import CallSession, CallSpiritGrant
from random_call.history import settle
from videos.models import PostVideo, PostVideoSave, RecruitParticipant
from videos.tests import make_user, make_recruit
from videochat.models import VideoRoom, RoomParticipant, JoinRequest
from user_messages.models import Message


class Audit(TestCase):
    def setUp(self):
        self.a, self.b, self.c = [make_user("audit_" + s) for s in "abc"]
        self.client.force_login(self.b)

    def total(self, user=None):
        return sum(spirit_breakdown(user or self.a).values())

    def leave(self):
        res = self.client.post(reverse("accounts:withdraw_execute"))
        self.assertEqual(res.status_code, 302)
        self.assertFalse(type(self.b).objects.filter(pk=self.b.pk).exists())

    def call(self, partner, seconds):
        session = CallSession.objects.create(
            id=uuid4(), caller=self.a, callee=partner, connected_ms=seconds * 1000
        )
        settle(session.pk, "ended")
        return session

    def test_01_partner_withdrawal_preserves_balance(self):
        # The synthetic opening balance isolates the title boundary.
        old = self.call(self.c, 0)
        CallSpiritGrant.objects.create(
            session=old,
            user=self.a,
            day=timezone.localdate() - timezone.timedelta(days=1),
            amount=499,
        )
        self.call(self.b, 60)
        visitor = Client()
        visitor.force_login(self.a)
        edit = reverse("accounts:spirit_title_edit")
        self.assertEqual((self.total(), visitor.get(edit).status_code), (500, 200))
        self.leave()
        self.assertEqual((self.total(), visitor.get(edit).status_code), (500, 200))
        self.assertTrue(SpiritTitle.objects.filter(user=self.a).exists())
        self.assertCountEqual([r[2] for r in reward_history(self.a)], [499, 1])

    def test_02_daily_total_after_partner_leaves(self):
        self.call(self.b, 1800)
        self.assertEqual(self.total(), 30)
        self.leave()
        self.assertEqual(self.total(), 30)
        self.call(self.c, 1800)
        self.assertEqual(self.total(), 30)

    def test_03_diary_counts_after_withdrawal(self):
        diary = Page.objects.create(author=self.a, title="one", is_public=True)
        url = reverse("diary:like_diary", args=[diary.pk])
        for n in range(3):
            self.assertEqual(
                self.client.post(url, {"expected": n}).json()["user_like_count"], n + 1
            )
        self.assertEqual(self.total(), 4)
        self.leave()
        diary.refresh_from_db()
        self.assertEqual(
            (diary.likes, diary.liked_users.count(), diary.like_records.count(), self.total()),
            (0, 0, 0, 4),
        )
        self.client.force_login(self.c)
        result = self.client.post(url, {"expected": 0}).json()
        self.assertEqual((result["likes"], result["unique_users"], self.total()), (1, 1, 5))

    def test_04_hidden_then_visible(self):
        p = Post.objects.create(author=self.a, title="public")
        PostLike.objects.create(post=p, user=self.b)
        Comment.objects.create(post=p, author=self.c, body="visible")
        self.assertEqual(self.total(), 3)
        p.is_hidden = True
        p.save()
        self.assertEqual(self.total(), 3)
        p.is_hidden = False
        p.save()
        self.assertEqual((self.total(), p.likes.count(), p.comments.count()), (3, 1, 1))
        self.assertEqual(sum(r[2] for r in reward_history(self.a)), 3)

    def test_05_diary_visibility_transition(self):
        p = Page.objects.create(author=self.a, title="one", is_public=True)
        p.is_public = False
        p.save()
        q = Page.objects.create(author=self.a, title="two", is_public=False)
        q.is_public = True
        q.save()
        self.assertEqual(self.total(), 1)
        self.assertEqual(SpiritEntry.objects.get(user=self.a).root, f"diary.page:{p.pk}")

    def test_06_unrewarded_paths(self):
        a, b = self.a, self.b
        UserLike.objects.create(from_user=a, to_user=b)
        Match.objects.create(user1=a, user2=b)
        Message.objects.create(sender=a, recipient=b, content="fixture")
        room = VideoRoom.objects.create(
            host=a, title="fixture", room_slug="audit-room", is_live=True
        )
        JoinRequest.objects.create(room=room, user=b, approved=True)
        RoomParticipant.objects.create(room=room, user=b, is_approved=True)
        room.is_closed = True
        room.save()
        rec = make_recruit(a)
        part = RecruitParticipant.objects.create(recruit=rec, user=b)
        part.status = "approved"
        part.save()
        PrivatePost.objects.create(owner=a, title="fixture")
        self.assertEqual((self.total(), self.total(b)), (0, 0))
        f = PostVideo.objects.create(user=a, caption="feed")
        p = Post.objects.create(author=a, title="board")
        comment = Comment.objects.create(post=p, author=a, body="self")
        CommentLike.objects.create(user=b, comment=comment)
        SavedPost.objects.create(user=b, post=p)
        PostVideoSave.objects.create(user=b, post=f)
        self.assertEqual((self.total(), self.total(b)), (2, 0))

    def test_07_reply_only_original_author(self):
        p = Post.objects.create(author=self.a, title="board")
        c = Comment.objects.create(post=p, author=self.b, body="root")
        Comment.objects.create(post=p, author=self.c, body="reply", parent=c, reply_target=c)
        self.assertEqual((self.total(), self.total(self.b), self.total(self.c)), (3, 0, 0))
        c.is_hidden = True
        c.save()
        self.assertEqual(self.total(), 3)

    def test_08_history_is_not_full_balance(self):
        SpiritRule.objects.create(code="feed.post", amount=1, daily_cap=0)
        for n in range(31):
            PostVideo.objects.create(user=self.a, caption=str(n))
        self.assertEqual((self.total(), sum(r[2] for r in reward_history(self.a))), (31, 30))

    def test_09_rules_prospective(self):
        rule = SpiritRule.objects.create(code="blog.comment", amount=4)
        p = Post.objects.create(author=self.a, title="board")
        like = Comment.objects.create(post=p, author=self.b, body="first")
        self.assertEqual(self.total(), 5)
        rule.amount = 2
        rule.save()
        like.delete()
        self.assertEqual(self.total(), 1)
        Comment.objects.create(post=p, author=self.b, body="second")
        self.assertEqual(self.total(), 3)

    def test_10_mixed_old_new_hidden(self):
        p = Post.objects.create(author=self.a, title="mixed")
        PostLike._base_manager.bulk_create([PostLike(post=p, user=self.b, legacy_units=None)])
        PostLike.objects.create(post=p, user=self.c)
        self.assertEqual(self.total(), 3)
        p.is_hidden = True
        p.save()
        self.assertEqual(self.total(), 3)
        p.delete()
        self.assertEqual(self.total(), 0)

    def test_11_side_features(self):
        from advertisements.models import Advertisement
        from notifications.models import Notification
        from locations.models import UserLocation

        UserLocation.objects.create(user=self.b, latitude=0, longitude=0)
        Advertisement.objects.create(name="fixture", placement="both")
        Notification.objects.create(recipient=self.a, actor=self.b, type="like", verb="fixture")
        self.assertEqual((self.total(), self.total(self.b)), (0, 0))

    def test_12_comment_retention_differs_by_app(self):
        from videos.models import PostVideoComment

        p = Post.objects.create(author=self.a, title="board")
        f = PostVideo.objects.create(user=self.a, caption="feed")
        Comment.objects.create(post=p, author=self.b, body="text")
        PostVideoComment.objects.create(post=f, user=self.b, text="text")
        self.assertEqual(self.total(), 4)
        self.leave()
        rows = spirit_breakdown(self.a)
        self.assertEqual((rows["blog_spirit"], rows["feed_spirit"]), (2, 2))

    def test_13_default_rule_keeps_cap(self):
        for n in range(31):
            PostVideo.objects.create(user=self.a, caption=f"fixture-{n}")
        self.assertEqual(self.total(), 30)
        SpiritRule.objects.create(code="feed.post")
        PostVideo.objects.create(user=self.a, caption="fixture-new")
        self.assertEqual(self.total(), 30)

    def test_14_cached_author_and_visibility(self):
        # Simulate two committed ORM operations on opposite sides of moderation.
        p = Post.objects.create(author=self.a, title="before")
        other = Post.objects.get(pk=p.pk)
        other.is_hidden = True
        other.save()
        self.assertEqual(self.total(), 1)
        PostLike.objects.create(post=p, user=self.b)
        self.assertTrue(Post.objects.get(pk=p.pk).is_hidden)
        self.assertEqual(self.total(), 1)

    def test_15_ledger_and_native_reconciliation(self):
        from accounts.models import ProfileCompletionGrant
        from django.db.models import Sum

        p = Post.objects.create(author=self.a, title="sample")
        PostLike._base_manager.bulk_create([PostLike(post=p, user=self.b, legacy_units=None)])
        like = PostLike.objects.create(post=p, user=self.c)
        self.call(self.c, 120)
        ProfileCompletionGrant.objects.create(user=self.a, amount=50)
        self.assertEqual(self.total(), 55)
        like.delete()
        self.assertEqual(self.total(), 54)
        self.assertEqual(sum(r[2] for r in reward_history(self.a)), 54)
        self.assertEqual(SpiritEntry.objects.filter(user=self.a).aggregate(n=Sum("amount"))["n"], 1)

    def test_16_private_board_published_once(self):
        item = PrivatePost.objects.create(owner=self.b, title="publication", body="sample")
        url = reverse("blog:private_publish", args=[item.pk])
        self.assertEqual(self.total(self.b), 0)
        self.assertEqual(self.client.post(url, {"confirm": "publish"}).status_code, 302)
        self.assertEqual(self.client.post(url, {"confirm": "publish"}).status_code, 404)
        self.assertEqual(self.total(self.b), 1)
