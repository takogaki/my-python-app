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

    def test_like_is_idempotent_and_blocked_contact_is_rejected(self):
        url = reverse("toggle_like", args=[self.post.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).json()["count"], 1)
        repeated = self.client.post(url).json()
        self.assertTrue(repeated["already_liked"])
        self.assertEqual(PostVideoLike.objects.filter(post=self.post).count(), 1)
        RecruitBlock.objects.create(blocker=self.author, blocked=self.reader)
        self.assertEqual(self.client.post(url).status_code, 404)
