"""Cross-feature checks for the approved default rules, using synthetic users."""
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from blog.models import Comment, Post, PostLike
from diary.models import Page
from random_call.history import settle
from random_call.models import CallSession
from videos.models import PostVideo, PostVideoComment, PostVideoLike
from videos.tests import make_recruit

from .spirit import reward_history, spirit_breakdown
from .tests_profile import full_form, member


class ReleaseLedgerTests(TestCase):
    def setUp(self):
        self.owner = member("ledger_owner")
        self.actor = member("ledger_actor")
        self.client.force_login(self.actor)

    def balance(self, expected):
        self.assertEqual(sum(spirit_breakdown(self.owner).values()), expected)
        self.assertEqual(sum(r[2] for r in reward_history(self.owner)), expected)

    def test_approved_sources_one_balance(self):
        owner, actor = self.owner, self.actor
        make_recruit(owner)
        Page.objects.create(author=owner, is_public=False, title="private")
        self.balance(0)
        feed = PostVideo.objects.create(user=owner, caption="sample")
        self.balance(1)
        PostVideoLike.objects.create(user=actor, post=feed)
        self.balance(2)
        PostVideoComment.objects.create(user=actor, post=feed, text="reply")
        self.balance(3)
        board = Post.objects.create(author=owner, body="sample")
        self.balance(4)
        PostLike.objects.create(user=actor, post=board)
        self.balance(5)
        Comment.objects.create(author=actor, post=board, body="reply")
        self.balance(6)
        diary = Page.objects.create(author=owner, is_public=True, title="public")
        self.balance(7)
        url = reverse("diary:like_diary", args=[diary.pk])
        for n in range(10):
            for _ in range(2):
                response = self.client.post(url, {"expected_count": n})
                self.assertEqual(response.json()["user_like_count"], n + 1)
                self.balance(8 + n)
        self.assertTrue(self.client.post(url, {"expected_count": 10}).json()["limit_reached"])
        self.balance(17)
        for duration, expected in [(59999, 17), (60000, 18)]:
            call = CallSession.objects.create(id=uuid4(), caller=owner, callee=actor,
                                              connected_ms=duration)
            settle(call.pk, "ended")
            settle(call.pk, "ended")
            self.balance(expected)
        self.client.force_login(owner)
        for _ in range(2):
            response = self.client.post(reverse("accounts:profile_edit"), full_form(owner.username))
            self.assertEqual(response.status_code, 302)
            self.balance(68)
        self.assertEqual(spirit_breakdown(owner), {
            "feed_spirit": 3, "blog_spirit": 3, "diary_spirit": 11,
            "call_spirit": 1, "profile_spirit": 50,
        })

    def test_direct_counter_changes_cannot_bypass_the_ledger(self):
        from django.db import IntegrityError, transaction
        from diary.models import LikeRecord

        page = Page.objects.create(author=self.owner, is_public=True)
        row = LikeRecord.objects.create(page=page, user=self.actor, like_count=1)
        self.balance(2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            LikeRecord.objects.filter(pk=row.pk).update(like_count=2)
        row.like_count = 3
        with self.assertRaises(IntegrityError), transaction.atomic():
            LikeRecord.objects.bulk_update([row], ["like_count"])
        page.refresh_from_db()
        row.refresh_from_db()
        self.assertEqual((page.likes, row.like_count), (1, 1))
        self.balance(2)
        # Exercise the database trigger separately from the public manager.
        with self.assertRaises(IntegrityError), transaction.atomic():
            LikeRecord._base_manager.filter(pk=row.pk).update(like_count=11)
