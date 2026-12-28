from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from blog.models import Post, PrivateImage, PrivatePost, PrivateVideo
from diary.models import Page
from notifications.models import Notification
from user_messages.models import Message
from videos.models import PostVideo, RecruitBlock, RecruitPreference

from .models import Footprint, Job, JobCategory, Profile, ProfileCompletionGrant, ProfileTag, SpiritTitle, Tag, TagCategory
from .profile_visibility import PUBLIC_PROFILE_LABELS
from .tests_profile import full_form, member


class PublicProfileTests(TestCase):
    def setUp(self):
        self.viewer = member("detail-viewer")
        self.owner = member("detail-owner")
        self.url = reverse("accounts:user_detail", args=[self.owner.username])
        self.client.force_login(self.viewer)

    def test_explicit_public_fields_and_no_indirect_disclosure(self):
        job_category = JobCategory.objects.create(name="internal-industry-marker")
        job = Job.objects.create(category=job_category, name="internal-job-marker")
        Profile.objects.filter(user=self.owner).update(
            bio="公開の自己紹介", show_bio=True, show_age=True, show_gender=True, show_region=True,
            job=job, industry=job_category, drinking="often", smoking="sometimes",
            purpose="dating", income="1000+", allow_matching=True,
        )
        RecruitPreference.objects.create(user=self.owner, residence_prefecture="東京都", residence_municipality="13101")
        SpiritTitle.objects.create(user=self.owner, slot1="公開称号")
        self.owner.verification_status = "verified"
        self.owner.email = "owner-private@example.test"
        self.owner.save(update_fields=["verification_status", "email"])
        response = self.client.get(self.url)
        for value in ("公開の自己紹介", "東京都", f"{self.owner.get_age()}歳", "女性", "公開称号", "本人確認済み"):
            self.assertContains(response, value)
        for value in ("internal-industry-marker", "internal-job-marker", "13101", "owner-private@example.test",
                      "1000万円以上", "ときどき吸う", "恋愛・出会い", "プロフィール達成率", "SPIRITを受け取る"):
            self.assertNotContains(response, value)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertNotIn("object", response.context)
        self.assertNotIn("score", response.context)

        Profile.objects.filter(user=self.owner).update(show_bio=False, show_age=False, show_gender=False, show_region=False)
        updated = self.client.get(self.url)
        for value in ("公開の自己紹介", "東京都", f"{self.owner.get_age()}歳", "女性", "基本プロフィール", "自己紹介"):
            self.assertNotContains(updated, value)
        self.assertNotContains(self.client.get(reverse("accounts:user_list")), "公開の自己紹介")

        Profile.objects.filter(user=self.owner).update(bio="   ", show_bio=True, show_age=True, show_gender=True, show_region=True)
        self.owner.birth_date = None
        self.owner.gender = ""
        self.owner.save(update_fields=["birth_date", "gender"])
        RecruitPreference.objects.filter(user=self.owner).update(residence_prefecture="legacy-private-address")
        response = self.client.get(self.url)
        self.assertContains(response, "年齢未設定")
        for value in ("自己紹介", "legacy-private-address"):
            self.assertNotContains(response, value)

    def test_shared_tags_require_both_public_and_active_valid_levels(self):
        category = TagCategory.objects.create(name="公開カテゴリ")
        shared = Tag.objects.create(category=category, name="共通公開タグ")
        invalid = Tag.objects.create(category=category, name="旧レベルタグ")
        retired = Tag.objects.create(category=category, name="無効タグ", is_active=False)
        closed_category = TagCategory.objects.create(name="無効カテゴリ", is_active=False)
        unavailable = Tag.objects.create(category=closed_category, name="無効カテゴリタグ")
        for profile in (self.owner.profile, self.viewer.profile):
            for tag, level in ((shared, 2), (invalid, 0), (retired, 2), (unavailable, 1)):
                ProfileTag.objects.create(profile=profile, tag=tag, level=level)

        response = self.client.get(self.url)
        self.assertEqual(response.context["shared_tags"], ["共通公開タグ"])
        self.assertContains(response, "共通する趣味・興味")
        for value in ("旧レベルタグ", "無効タグ", "無効カテゴリ", "相性 "):
            self.assertNotContains(response, value)

        Profile.objects.filter(user=self.viewer).update(show_tags=False, allow_matching=True)
        response = self.client.get(self.url)
        self.assertContains(response, "共通公開タグ")
        self.assertNotContains(response, "共通する趣味・興味")
        Profile.objects.filter(user=self.owner).update(show_tags=False, allow_matching=True)
        response = self.client.get(self.url)
        self.assertNotContains(response, "共通公開タグ")
        self.assertNotContains(response, "趣味・興味")

    def test_only_accessible_posts_contribute_media_and_counts(self):
        PostVideo.objects.create(user=self.owner, media_type="image", caption="public-feed-marker")
        blog = Post.objects.create(author=self.owner, title="public-blog-marker", body="visible")
        Post.objects.create(author=self.owner, title="hidden-blog-marker", body="hidden", is_hidden=True,
                            image="hidden-media-marker.png")
        private = PrivatePost.objects.create(owner=self.owner, title="private-blog-marker",
                                             video_url="https://example.test/private-video-marker")
        image = PrivateImage.objects.create(post=private, content_type="image/png", size=3, data=b"img", thumbnail=b"img")
        PrivateVideo.objects.create(post=private, size=3, data=b"vid")
        public_diary = Page.objects.create(author=self.owner, title="public-diary-marker", is_public=True)
        private_diary = Page.objects.create(author=self.owner, title="private-diary-marker")
        response = self.client.get(self.url)
        for text in ("public-feed-marker", blog.title, public_diary.title, blog.get_absolute_url()):
            self.assertContains(response, text)
        self.assertEqual(len(response.context["blog_posts"]), 1)
        self.assertEqual(len(response.context["public_pages"]), 1)
        for text in ("hidden-blog-marker", "hidden-media-marker", "private-blog-marker", "private-video-marker",
                     private.get_absolute_url(), reverse("blog:private_image", args=[image.pk]),
                     reverse("blog:private_video", args=[private.pk]), str(private_diary.pk)):
            self.assertNotContains(response, text)
        self.assertEqual(self.client.get(reverse("blog:private_image", args=[image.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("blog:private_video", args=[private.pk])).status_code, 404)

    def test_user_list_honors_field_visibility_and_retired_tags(self):
        group = TagCategory.objects.create(name="card-fixture")
        inactive = Tag.objects.create(category=group, name="retired-list-marker", is_active=False)
        visible = Tag.objects.create(category=group, name="public-list-marker")
        for tag in (inactive, visible):
            ProfileTag.objects.create(profile=self.owner.profile, tag=tag, level=2)
        Profile.objects.filter(user=self.owner).update(
            show_age=False, show_gender=False, show_bio=False, bio="hidden-list-marker",
            show_region=True, show_tags=True,
        )
        RecruitPreference.objects.create(user=self.owner, residence_prefecture="legacy-private-region")
        url = reverse("accounts:user_list")
        response = self.client.get(url)
        self.assertContains(response, visible.name)
        for value in (inactive.name, "hidden-list-marker", "legacy-private-region", f"{self.owner.get_age()}歳", "女性"):
            self.assertNotContains(response, value)
        Profile.objects.filter(user=self.owner).update(show_tags=False, show_region=False)
        RecruitPreference.objects.filter(user=self.owner).update(residence_prefecture="東京都")
        response = self.client.get(url)
        self.assertNotContains(response, visible.name)
        self.assertNotContains(response, "東京都")

    def test_user_list_bio_sheet_uses_only_public_nonblank_text_and_escapes_it(self):
        url = reverse("accounts:user_list")
        profile = Profile.objects.filter(user=self.owner)
        bio = "最初の行\n" + ("文字" * 80) + "\n<strong>本文の末尾</strong>"
        profile.update(bio=bio, show_bio=True)
        public = self.client.get(url)
        self.assertContains(public, 'aria-haspopup="dialog"')
        self.assertContains(public, 'class="discovery-bio-preview">最初の行\n')
        self.assertContains(public, 'class="discovery-bio-source">最初の行\n')
        self.assertContains(public, "&lt;strong&gt;本文の末尾&lt;/strong&gt;", count=1)
        self.assertNotContains(public, "<strong>本文の末尾</strong>")

        profile.update(show_bio=False)
        private = self.client.get(url)
        self.assertNotContains(private, "最初の行")
        self.assertNotContains(private, "本文の末尾")
        self.assertNotContains(private, "discovery-bio-trigger")

        profile.update(show_bio=True, bio="  \n\t")
        self.assertNotContains(self.client.get(url), "discovery-bio-trigger")
        profile.update(bio=bio)
        RecruitBlock.objects.create(blocker=self.owner, blocked=self.viewer)
        self.assertNotContains(self.client.get(url), "本文の末尾")

    def test_user_list_title_queries_do_not_grow_with_card_count(self):
        url = reverse("accounts:user_list")
        SpiritTitle.objects.create(user=self.owner, slot1="card-title-first")
        with CaptureQueriesContext(connection) as single:
            self.assertContains(self.client.get(url), "card-title-first")
        for index in range(5):
            user = member(f"title-user-{index}")
            SpiritTitle.objects.create(user=user, slot1=f"extra-card-title-{index}")
        with CaptureQueriesContext(connection) as many:
            self.assertContains(self.client.get(url), "extra-card-title-4")
        for queries in (single, many):
            self.assertEqual(sum('"accounts_spirittitle"' in query["sql"] for query in queries), 1)
        self.assertEqual(len(single), len(many))

    def test_existing_like_dm_and_footprint_permissions(self):
        dm = reverse("user_messages:send_message", args=[self.owner.username])
        self.assertNotContains(self.client.get(self.url), dm)
        self.assertEqual(self.client.post(dm, {"message": "未解放"}).status_code, 403)
        self.assertFalse(Message.objects.exists())
        self.assertEqual(Footprint.objects.filter(from_user=self.viewer, to_user=self.owner).count(), 1)
        self.client.get(self.url)
        self.assertEqual(Notification.objects.filter(type="footprint", recipient=self.owner).count(), 1)

        peer = Client()
        peer.force_login(self.owner)
        self.assertEqual(peer.post(reverse("accounts:like_user", args=[self.viewer.pk])).json()["status"], "liked")
        like_url = reverse("accounts:like_user", args=[self.owner.pk])
        self.assertEqual(self.client.post(like_url).json()["status"], "match")
        self.assertContains(self.client.get(self.url), dm)
        self.assertEqual(self.client.get(dm).status_code, 200)
        self.assertEqual(self.client.post(like_url).json()["status"], "unliked")
        self.assertNotContains(self.client.get(self.url), dm)
        self.assertEqual(self.client.get(dm).status_code, 403)

        RecruitBlock.objects.create(blocker=self.owner, blocked=self.viewer)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        guest_response = Client().get(self.url)
        self.assertContains(guest_response, "ログインしてLIKE")
        self.assertNotContains(guest_response, like_url)
        self.owner.is_active = False
        self.owner.save(update_fields=["is_active"])
        self.assertEqual(Client().get(self.url).status_code, 404)

    def test_bio_privacy_saves_without_changing_completion_items(self):
        self.client.force_login(self.owner)
        edit = reverse("accounts:profile_edit")
        self.assertEqual(self.client.post(edit, full_form(self.owner.username) | {"show_bio": "on"}).status_code, 302)
        self.assertTrue(Profile.objects.get(user=self.owner).show_bio)
        self.assertEqual(self.client.post(edit, full_form(self.owner.username)).status_code, 302)
        self.assertFalse(Profile.objects.get(user=self.owner).show_bio)

    def test_visibility_toggles_save_independently_of_full_profile_reward(self):
        from .profile_progress import profile_progress

        original = self.owner.profile
        industry = JobCategory.objects.create(name="情報通信業テスト")
        job = Job.objects.create(category=industry, name="設計職テスト")
        tag = Tag.objects.create(category=TagCategory.objects.create(name="登録カテゴリ"), name="読書テスト")
        form = full_form(self.owner.username)
        for key in ("decline_job", "decline_industry", "decline_tags"):
            form.pop(key)
        form.update(job=job.pk, industry=industry.pk, residence="東京都", drinking="sometimes",
                    smoking="never", income="500-699", purpose="work", tags=[tag.pk], allow_matching="on")
        self.client.force_login(self.owner)
        edit = reverse("accounts:profile_edit")
        first = self.client.post(edit, form)
        self.assertEqual(first.status_code, 302)
        original.refresh_from_db()
        self.assertEqual(profile_progress(original).percent, 100)
        self.assertFalse(any(getattr(original, key) for key in PUBLIC_PROFILE_LABELS))
        grant = ProfileCompletionGrant.objects.get(user=self.owner)
        self.assertEqual(grant.amount, 50)

        enabled = ("show_job", "show_industry", "show_drinking", "show_smoking", "show_income", "show_purpose",
                   "show_age", "show_tags", "show_region")
        self.assertEqual(self.client.post(edit, form | dict.fromkeys(enabled, "on")).status_code, 302)
        self.client.force_login(self.viewer)
        self.client.get(reverse("accounts:user_list"))
        response = self.client.get(self.url)
        self.assertEqual(dict(response.context["public_profile"]["facts"]), {
            "年齢": f"{self.owner.get_age()}歳", "居住地域": "東京都", "職業": job.name, "業種": industry.name, "飲酒": "ときどき飲む",
            "喫煙": "吸わない", "年収": "500〜699万円", "利用目的": "仕事相談",
        })
        self.assertNotContains(response, "女性")

        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(edit, form | {"show_gender": "on"}).status_code, 302)
        original.refresh_from_db()
        self.assertEqual(profile_progress(original).percent, 100)
        self.assertTrue(original.allow_matching)
        self.assertEqual(ProfileCompletionGrant.objects.filter(user=self.owner).count(), 1)
        self.client.force_login(self.viewer)
        response = self.client.get(self.url)
        self.assertEqual(response.context["public_profile"]["facts"], [("性別", "女性")])
        self.assertIn("no-store", response.headers["Cache-Control"])
        for text in (job.name, industry.name, "東京都", f"{self.owner.get_age()}歳", "ときどき飲む", "吸わない", "500〜699万円", "仕事相談"):
            self.assertNotContains(response, text)

    def test_declined_values_and_old_draft_are_handled(self):
        profile = self.owner.profile
        profile.show_job = profile.show_industry = profile.show_region = True
        profile.show_drinking = profile.show_smoking = profile.show_income = profile.show_purpose = True
        profile.drinking = profile.smoking = profile.income = profile.purpose = "declined"
        profile.declined_fields = ["job", "industry", "residence"]
        profile.save()
        RecruitPreference.objects.create(user=self.owner, residence_prefecture="東京都")
        response = self.client.get(self.url)
        self.assertEqual(response.context["public_profile"]["facts"], [])
        self.assertNotContains(response, "基本プロフィール")

        self.client.force_login(self.owner)
        session = self.client.session
        session[f"profile-editor-draft:{self.owner.pk}"] = {"show_demographics": True, "tag_levels": {}}
        session.save()
        edit = reverse("accounts:profile_edit")
        form = self.client.get(edit).context["profile_form"]
        self.assertIs(form["show_age"].value(), True)
        self.assertIs(form["show_gender"].value(), True)
        self.assertEqual(self.client.post(edit, {"action": "draft", "show_income": "on"}).status_code, 302)
        form = self.client.get(edit).context["profile_form"]
        self.assertIs(form["show_income"].value(), True)
        self.assertIs(form["show_age"].value(), False)
