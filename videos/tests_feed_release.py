from django.test import TestCase
from django.urls import reverse

from .models import PostVideo, PostVideoLike, RecruitBlock, RecruitPreference
from .tests import make_recruit, make_user


class FeedReleaseTests(TestCase):
    def setUp(self):
        self.author = make_user("feed_author")
        self.reader = make_user("feed_reader")
        self.post = PostVideo.objects.create(user=self.author, media_type="image", caption="fixture post")
        self.client.force_login(self.reader)

    def test_nearby_filters_server_side_and_keeps_pagination(self):
        for index in range(19):
            make_recruit(self.author, prefecture="東京都", municipality="13101", title=f"Tokyo {index}")
        make_recruit(self.author, prefecture="大阪府", title="Osaka fixture")
        url = reverse("feed")
        self.assertContains(self.client.get(url, {"mode": "nearby"}), "都道府県を選択")
        response = self.client.get(url, {"mode": "nearby", "prefecture": "東京都", "municipality": "13101"})
        self.assertEqual(response.context["next_page"], 2)
        self.assertIn("municipality=13101", response.context["feed_query"])
        page_two = self.client.get(url + "?" + response.context["feed_query"] + "&page=2")
        self.assertEqual(len(page_two.context["feed_items"]), 1)
        self.assertEqual(page_two.context["feed_items"][0]["type"], "recruit")
        self.assertNotContains(response, "fixture post")
        self.assertNotContains(response, "Osaka fixture")
        RecruitPreference.objects.create(user=self.reader, residence_prefecture="東京都")
        response = self.client.get(url, {"mode": "nearby", "residence": "1"})
        self.assertEqual(response.context["filters"]["prefecture"], "東京都")

    def test_feed_author_overlay_keeps_avatar_and_profile_link(self):
        response = self.client.get(reverse("feed"), {"mode": "posts"})
        profile = reverse("accounts:user_detail", args=[self.author.username])
        self.assertContains(response, f'<a class="feed-post-author" href="{profile}">')
        self.assertContains(response, 'class="feed-post-avatar"')
        self.assertContains(response, f'<span class="feed-post-username">{self.author.username}</span>')

    def test_like_is_idempotent_and_blocked_contact_is_rejected(self):
        url = reverse("toggle_like", args=[self.post.pk])
        self.assertFalse(self.client.get(url).json()["liked"])
        self.assertEqual(self.client.post(url).json()["count"], 1)
        repeated = self.client.post(url).json()
        self.assertTrue(repeated["already_liked"])
        self.assertEqual(PostVideoLike.objects.filter(post=self.post).count(), 1)
        RecruitBlock.objects.create(blocker=self.author, blocked=self.reader)
        self.assertEqual(self.client.post(url).status_code, 404)


class LegacyRecruitVisibilityTests(TestCase):
    def test_anonymous_feed_and_share_keep_previous_public_audience(self):
        owner = make_user("legacy_owner")
        restricted = make_recruit(owner, target_gender="female")
        full = make_recruit(owner, status="full")
        public = make_recruit(owner, title="public legacy fixture")
        response = self.client.get(reverse("feed"), {"mode": "recruits"})
        self.assertEqual(
            [item["data"].pk for item in response.context["feed_items"] if item["type"] == "recruit"],
            [public.pk],
        )
        for recruit in (restricted, full):
            self.assertEqual(self.client.get(reverse("share_recruit", args=[recruit.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("recruit_detail", args=[public.pk])).status_code, 302)
        share = self.client.get(reverse("share_recruit", args=[public.pk]))
        self.assertNotContains(share, public.title)
