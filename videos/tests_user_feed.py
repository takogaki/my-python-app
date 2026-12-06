from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile

from .models import PostVideo, PostVideoLike


class UserVideoFeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user(username="feed-author")
        cls.viewer = users.create_user(username="feed-viewer", is_active=True, agreed_terms_at=timezone.now())
        Profile.objects.update_or_create(user=cls.viewer, defaults={"profile_image": "profiles/person.jpg"})
        cls.empty = users.create_user(username="feed-empty")
        cls.posts = [
            PostVideo.objects.create(user=cls.owner, media_type="image", caption=f"Caption {index}")
            for index in range(20)
        ]
        PostVideoLike.objects.create(user=cls.viewer, post=cls.posts[-1])

    def test_invalid_start_returns_first_page_for_both_access_modes(self):
        url = reverse("video_feed_user", args=[self.owner.username])
        for authenticated in (False, True):
            if authenticated:
                self.client.force_login(self.viewer)
            for value in ("{{ start_index }}", "", "-1", "1.0", "9" * 5000, "20", "４"):
                with self.subTest(authenticated=authenticated, value=value[:30]):
                    response = self.client.get(url, {"start": value})
                    self.assertContains(response, "Caption 19")
                    self.assertIsNone(response.context["focus_post"])
                    self.assertEqual(self.posts[-1].pk in response.context["liked_ids"], authenticated)

    def test_valid_offset_across_page_boundary(self):
        response = self.client.get(reverse("video_feed_user", args=[self.owner.username]), {"start": "18"})
        self.assertContains(response, "Caption 1")
        self.assertEqual(response.context["focus_post"], self.posts[1].pk)
        self.assertContains(response, 'href="?page=1"')

    def test_no_posts_and_unknown_user(self):
        response = self.client.get(reverse("video_feed_user", args=[self.empty.username]), {"start": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["feed_items"], [])
        self.assertEqual(self.client.get(reverse("video_feed_user", args=["absent"])).status_code, 404)

    def test_comment_missing_post_returns_404(self):
        self.client.force_login(self.viewer)
        response = self.client.post(reverse("add_comment", args=[self.posts[-1].pk + 1]), {"text": "本文"})
        self.assertEqual(response.status_code, 404)
