from unittest.mock import patch

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .models import Recruit
from .tests import make_recruit, make_user


class RecruitPhotoPauseTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = make_user("photo_pause_owner")
        self.recruit = make_recruit(self.owner, title="既存写真付き募集")
        self.recruit.image.save("retained-fixture.jpg", ContentFile(b"fixture image"))
        self.existing_name = self.recruit.image.name
        self.client.force_login(self.owner)

    def test_direct_upload_is_rejected_without_storage_writes(self):
        field = Recruit._meta.get_field("image")
        with patch.object(field.storage, "save") as save, patch.object(field.storage, "delete") as delete:
            for url in (reverse("recruit_create"), reverse("recruit_edit", args=[self.recruit.pk])):
                with self.subTest(url=url):
                    response = self.client.post(url, {
                        "category": "cafe",
                        "title": "拒否される募集",
                        "image": SimpleUploadedFile("blocked.jpg", b"fixture", "image/jpeg"),
                    })
                    self.assertContains(response, "募集写真の添付は現在停止しています", status_code=400)
            save.assert_not_called()
            delete.assert_not_called()
        self.recruit.refresh_from_db()
        self.assertEqual(self.recruit.title, "既存写真付き募集")
        self.assertEqual(self.recruit.image.name, self.existing_name)
        self.assertFalse(Recruit.objects.filter(title="拒否される募集").exists())

    def test_photo_free_create_and_edit_preserve_existing_photo(self):
        response = self.client.post(reverse("recruit_create"), {"category": "cafe", "title": "写真なし募集"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Recruit.objects.get(title="写真なし募集").image)
        response = self.client.post(reverse("recruit_edit", args=[self.recruit.pk]), {
            "category": "cafe", "title": "更新後の募集",
        })
        self.assertEqual(response.status_code, 302)
        self.recruit.refresh_from_db()
        self.assertEqual(self.recruit.title, "更新後の募集")
        self.assertEqual(self.recruit.image.name, self.existing_name)
        with self.recruit.image.open() as retained:
            self.assertEqual(retained.read(), b"fixture image")

    def test_photo_url_and_controls_are_absent_from_recruit_surfaces(self):
        for url in (
            reverse("recruit_create"),
            reverse("recruit_edit", args=[self.recruit.pk]),
            reverse("recruit_detail", args=[self.recruit.pk]),
            reverse("share_recruit", args=[self.recruit.pk]),
            reverse("feed") + "?mode=recruits&all=1",
        ):
            with self.subTest(url=url):
                response = self.client.get(url, follow=True)
                self.assertNotContains(response, self.existing_name)
                self.assertNotContains(response, 'name="image"')
