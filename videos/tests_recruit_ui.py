from django.test import TestCase
from django.urls import reverse

from .models import Recruit
from .tests import make_recruit, make_user


class RecruitFormUITests(TestCase):
    def setUp(self):
        self.owner = make_user("form_owner")
        self.client.force_login(self.owner)

    def test_all_existing_categories_are_native_choices_on_create_and_edit(self):
        create = self.client.get(reverse("recruit_create"))
        self.assertEqual(create.status_code, 200)
        for value, label in Recruit.CATEGORY_CHOICES:
            self.assertContains(create, f'name="category" value="{value}" data-label="{label}" required')
        recruit = make_recruit(self.owner, category="game")
        edit = self.client.get(reverse("recruit_edit", args=[recruit.pk]))
        self.assertContains(edit, 'name="category" value="game" data-label="ゲーム" required checked')
        self.assertNotContains(create, 'name="image"')
        self.assertNotContains(edit, 'name="image"')
        self.assertContains(create, 'name="action" value="draft" formnovalidate')

    def test_draft_retains_category_and_does_not_create_recruit(self):
        url = reverse("recruit_create")
        self.assertEqual(self.client.post(url, {"action": "draft", "title": "下書き", "category": "food"}).status_code, 302)
        self.assertFalse(Recruit.objects.filter(user=self.owner).exists())
        self.assertEqual(self.client.get(url).context["draft_fields"]["category"], ["food"])
