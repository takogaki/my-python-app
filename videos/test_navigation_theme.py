from django.test import TestCase
from django.urls import reverse

from .tests import make_recruit, make_user


class NavigationThemeTests(TestCase):
    def test_recruit_detail_uses_one_theme_and_navigation(self):
        owner = make_user("nav_owner")
        recruit = make_recruit(owner)
        self.client.force_login(owner)
        response = self.client.get(reverse("recruit_detail", args=[recruit.pk]))
        self.assertTemplateUsed(response, "base/theme.html", count=1)
        self.assertContains(response, 'class="site-header"', count=1)
        self.assertContains(response, 'class="feed-footer"', count=1)
        self.assertContains(response, 'class="nav-item"', count=6)
        self.assertContains(response, 'class="nav-item nav-create"', count=1)
        self.assertContains(response, "accounts/css/user_link.css", count=1)
        self.assertContains(response, 'class="user-link"')

    def test_feed_does_not_require_a_surface_override(self):
        response = self.client.get(reverse("feed"))
        self.assertTemplateUsed(response, "base/theme.html", count=1)
        self.assertNotContains(response, "--app-background:")
