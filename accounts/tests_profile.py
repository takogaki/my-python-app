from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from io import BytesIO, StringIO
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import close_old_connections, connections
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from random_call.eligibility import matching_partners
from random_call.models import CallSession, CallSpiritGrant
from random_call.preferences import InvalidPreferences, normalize
from videos.models import Recruit, RecruitBlock, RecruitParticipant
from videos.recruit_profile import MASKS

from .models import CustomUser, Footprint, Job, JobCategory, Profile, ProfileCompletionGrant, ProfileTag, Tag, TagCategory
from .profile_progress import profile_progress
from .spirit import spirit_breakdown


def avatar():
    output = BytesIO()
    Image.new("RGB", (24, 24), "teal").save(output, format="PNG")
    return SimpleUploadedFile("avatar.png", output.getvalue(), content_type="image/png")


def member(name):
    user = CustomUser.objects.create_user(
        name, is_active=True, agreed_terms_at=timezone.now(), birth_date=date(1995, 3, 5), gender="F",
    )
    Profile.objects.update_or_create(user=user, defaults={"profile_image": avatar()})
    return user


def full_form(username):
    return {
        "username": username, "home_screen": "feed", "bio": "よろしくお願いします。",
        "decline_job": "on", "decline_industry": "on", "decline_tags": "on", "residence": "declined",
        "purpose": "declined", "drinking": "declined", "smoking": "declined", "income": "declined",
    }


class ProfileTests(TestCase):
    def setUp(self):
        self.user = member("profileowner")
        self.client.force_login(self.user)
        self.edit = reverse("accounts:profile_edit")
        self.mypage = reverse("accounts:mypage")

    def test_empty_partial_and_invalid_legacy_values(self):
        unsaved = Profile(user=CustomUser(username=" "))
        self.assertEqual(profile_progress(unsaved).percent, 0)
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(profile_progress(profile).completed, 2)
        profile.bio = "  "
        profile.drinking = "invented"
        profile.income = "0"
        profile.profile_image = "profiles/nonexistent.png"
        self.assertEqual(profile_progress(profile).completed, 1)

    def test_save_permanent_grant_and_celebration(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.edit, full_form(self.user.username))
        self.assertRedirects(response, self.mypage, fetch_redirect_response=False)
        progress = profile_progress(Profile.objects.get(user=self.user))
        self.assertEqual((progress.percent, progress.completed, progress.total), (100, 11, 11))
        self.assertFalse(Profile.objects.get(user=self.user).show_age)
        grant = ProfileCompletionGrant.objects.get(user=self.user)
        self.assertEqual(grant.amount, 50)
        self.assertContains(self.client.get(self.mypage), "100%")
        # The callback runs after TestCase's response has already saved the session.
        self.assertContains(self.client.get(self.mypage), "受領済み")
        self.client.post(self.edit, full_form(self.user.username) | {"bio": ""})
        self.assertEqual(profile_progress(Profile.objects.get(user=self.user)).percent, 90)
        self.client.post(self.edit, full_form(self.user.username))
        self.assertEqual(ProfileCompletionGrant.objects.count(), 1)

    def test_partial_save_and_invalid_choice_keep_valid_entered_values(self):
        partial = full_form(self.user.username) | {"income": ""}
        response = self.client.post(self.edit, partial)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ProfileCompletionGrant.objects.exists())
        response = self.client.post(self.edit, partial | {"bio": "保存前の文章", "drinking": "invalid"})
        self.assertContains(response, "保存前の文章")
        self.assertTrue(response.context["profile_form"]["drinking"].errors)
        self.assertEqual(Profile.objects.get(user=self.user).bio, partial["bio"])

    def test_catalog_choices_and_invalid_tag(self):
        industry = JobCategory.objects.create(name="建築")
        job = Job.objects.create(name="設計", category=industry)
        tag = Tag.objects.create(name="映画", category=TagCategory.objects.create(name="趣味"))
        selected = full_form(self.user.username) | {
            "job": job.pk, "industry": industry.pk, "tags": [tag.pk], f"level_{tag.pk}": 3,
            "decline_job": "", "decline_industry": "", "decline_tags": "", "income": "under300",
            "drinking": "never", "smoking": "never", "residence": "東京都", "purpose": "chat",
        }
        response = self.client.post(self.edit, selected | {f"level_{tag.pk}": 99})
        self.assertTrue(response.context["profile_form"]["tags"].errors)
        self.assertFalse(ProfileTag.objects.exists())
        self.assertEqual(self.client.post(self.edit, selected).status_code, 302)
        self.assertEqual(profile_progress(Profile.objects.get(user=self.user)).percent, 100)
        self.assertEqual(ProfileTag.objects.get().level, 3)

    def test_reward_error_rolls_back_profile_and_user(self):
        with patch("accounts.spirit.ProfileCompletionGrant.objects.get_or_create", side_effect=RuntimeError("test failure")):
            with self.assertRaisesRegex(RuntimeError, "test failure"):
                self.client.post(self.edit, full_form("newusername"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "profileowner")
        self.assertEqual(self.user.profile.bio, "")
        self.assertFalse(ProfileCompletionGrant.objects.exists())

    def test_other_profile_cannot_be_updated_and_private_values_are_hidden(self):
        other = member("otheruser")
        industry = JobCategory.objects.create(name="非公開業種テスト")
        tag = Tag.objects.create(name="非公開タグテスト", category=TagCategory.objects.create(name="趣味"))
        ProfileTag.objects.create(profile=other.profile, tag=tag)
        Profile.objects.filter(user=other).update(
            show_age=False, show_gender=False, show_tags=False, industry=industry, income="1000+",
        )
        response = self.client.get(reverse("accounts:user_detail", args=[other.username]))
        for private in ("非公開業種テスト", "非公開タグテスト", "1000万円以上", other.age_label, "女性"):
            self.assertNotContains(response, private)
        self.client.post(self.edit, full_form(self.user.username) | {"user": other.pk, "id": other.profile.pk})
        other.refresh_from_db()
        self.assertEqual(other.profile.bio, "")
        self.assertFalse(ProfileCompletionGrant.objects.filter(user=other).exists())

    def test_call_grant_and_profile_reward_share_total_and_title(self):
        other = member("participant")
        call = CallSession.objects.create(id=uuid4(), caller=self.user, callee=other)
        CallSpiritGrant.objects.create(session=call, user=self.user, day=timezone.localdate(), amount=450)
        self.client.post(self.edit, full_form(self.user.username))
        breakdown = spirit_breakdown(self.user)
        self.assertEqual((breakdown["call_spirit"], breakdown["profile_spirit"]), (450, 50))
        self.assertEqual(self.client.get(reverse("accounts:spirit_title_edit")).status_code, 200)

    def test_private_use_requires_permission_and_refreshes_call_candidates(self):
        other = member("participant")
        candidate = str(other.pk)
        no_filter = normalize({})
        condition = normalize({"mode": "exact", "drinking": ["never", "sometimes"]})
        Profile.objects.filter(user=other).update(drinking="never", show_age=False, show_gender=False)
        self.assertFalse(matching_partners(self.user.pk, condition, {candidate: no_filter}))
        Profile.objects.filter(user=other).update(allow_matching=True)
        self.assertEqual(matching_partners(self.user.pk, condition, {candidate: no_filter}), {candidate})
        Profile.objects.filter(user=other).update(drinking="often")
        self.assertFalse(matching_partners(self.user.pk, condition, {candidate: no_filter}))
        self.assertEqual(matching_partners(
            self.user.pk, normalize({"mode": "random", "drinking": ["never"]}), {candidate: no_filter},
        ), {candidate})
        with self.assertRaises(InvalidPreferences):
            normalize({"drinking": ["declined"]})

    def test_recruit_direct_post_checks_conditions_and_existing_approval_stays(self):
        owner = member("recruitowner")
        recruit = Recruit.objects.create(
            user=owner, title="交流会", category="cafe", start_time=timezone.now() + timedelta(days=1),
            audience_mode="required", audience_drinking=MASKS["drinking"]["never"],
        )
        apply = reverse("apply_recruit", args=[recruit.pk])
        Profile.objects.filter(user=self.user).update(drinking="never")
        self.client.post(apply)
        self.assertFalse(RecruitParticipant.objects.exists())
        Profile.objects.filter(user=self.user).update(allow_matching=True)
        self.assertContains(self.client.get(reverse("feed") + "?mode=recruits&eligible=1"), "交流会")
        self.client.post(apply)
        entry = RecruitParticipant.objects.get()
        entry.status = "approved"
        entry.save(update_fields=["status"])
        self.client.post(self.edit, full_form(self.user.username))
        entry.refresh_from_db()
        self.assertEqual(entry.status, "approved")

    def test_draft_retained_without_persisting_profile_or_awarding(self):
        draft = full_form("profileowner") | {"bio": "入力途中の文章", "action": "draft"}
        self.assertEqual(self.client.post(self.edit, draft).status_code, 302)
        self.assertContains(self.client.get(self.edit), "入力途中の文章")
        self.assertFalse(ProfileCompletionGrant.objects.exists())
        self.assertEqual(Profile.objects.get(user=self.user).bio, "")
        self.client.post(self.edit, {"action": "discard_draft"})
        self.assertNotContains(self.client.get(self.edit), "入力途中の文章")

    def test_uploaded_avatar_removes_metadata_and_counts_toward_completion(self):
        source = BytesIO()
        exif = Image.Exif()
        exif[270] = "private text"
        Image.new("RGB", (24, 24)).save(source, format="JPEG", exif=exif)
        response = self.client.post(self.edit, full_form(self.user.username) | {
            "profile_image": SimpleUploadedFile("avatar.jpg", source.getvalue(), content_type="image/jpeg"),
        })
        self.assertEqual(response.status_code, 302)
        profile = Profile.objects.get(user=self.user)
        with profile.profile_image.open("rb") as image, Image.open(image) as picture:
            self.assertFalse(picture.getexif())
        self.assertEqual(profile_progress(profile).percent, 100)

    def test_preferred_recruit_does_not_block_ineligible_profiles(self):
        owner = member("prefer-owner")
        recruit = Recruit.objects.create(
            user=owner, title="優先の交流会", category="cafe", target_gender="male",
            audience_mode="preferred", audience_drinking=MASKS["drinking"]["often"],
            start_time=timezone.now() + timedelta(days=1),
        )
        self.assertContains(self.client.get(reverse("feed") + "?mode=recruits&eligible=1"), recruit.title)
        self.client.post(reverse("apply_recruit", args=[recruit.pk]))
        self.assertTrue(RecruitParticipant.objects.filter(user=self.user, recruit=recruit).exists())

    def test_footprints_only_show_public_common_tags_and_allowed_visitors(self):
        other = member("visitor")
        tag = Tag.objects.create(name="映画", category=TagCategory.objects.create(name="趣味"))
        for user in (self.user, other):
            ProfileTag.objects.create(profile=user.profile, tag=tag, level=2)
        Footprint.objects.create(from_user=other, to_user=self.user)
        url = reverse("accounts:footprints")
        self.assertContains(self.client.get(url), "共通タグ 1個")
        Profile.objects.filter(user=other).update(show_tags=False, allow_matching=True)
        self.assertNotContains(self.client.get(url), "共通タグ 1個")
        RecruitBlock.objects.create(blocker=other, blocked=self.user)
        self.assertNotContains(self.client.get(url), other.username)

    def test_people_search_uses_both_permissions(self):
        other = member("samework")
        industry = JobCategory.objects.create(name="建築")
        Profile.objects.filter(user__in=(self.user, other)).update(industry=industry, allow_matching=True)
        url = reverse("accounts:user_list") + "?similar=industry"
        self.assertContains(self.client.get(url), other.username)
        Profile.objects.filter(user=other).update(allow_matching=False)
        self.assertNotContains(self.client.get(url), other.username)


class ConcurrentProfileTests(TransactionTestCase):
    def test_existing_claim_and_dry_run(self):
        user = member("claim-existing")
        self.client.force_login(user)
        mypage = reverse("accounts:mypage")
        Profile.objects.filter(user=user).update(
            bio="紹介文", declined_fields=["job", "industry", "tags", "residence"],
            drinking="declined", smoking="declined", income="declined", purpose="declined",
        )
        report = StringIO()
        call_command("grant_profile_completion", "--dry-run", stdout=report)
        self.assertIn("1 accounts, 50 SPIRIT", report.getvalue())
        self.assertFalse(ProfileCompletionGrant.objects.exists())
        claim = reverse("accounts:claim_profile_reward")
        self.assertEqual(self.client.get(claim).status_code, 405)
        self.assertEqual(self.client.post(claim).status_code, 302)
        self.assertContains(self.client.get(mypage), "プロフィール完成おめでとうございます！")
        self.assertNotContains(self.client.get(mypage), "プロフィール完成おめでとうございます！")


    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_posts_issue_exactly_one_grant(self):
        user = member("concurrent")
        barrier = Barrier(2)
        clients = [Client(), Client()]
        for client in clients:
            client.force_login(user)

        def submit(client):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return client.post(reverse("accounts:profile_edit"), full_form(user.username)).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(submit, clients)), [302, 302])
        self.assertEqual(ProfileCompletionGrant.objects.get(user=user).amount, 50)
        self.assertEqual(profile_progress(Profile.objects.get(user=user)).percent, 100)
        self.assertEqual(sum(
            "プロフィール完成おめでとうございます！" in client.get(reverse("accounts:mypage")).content.decode()
            for client in clients
        ), 1)


class ProfileCatalogQualityTests(TestCase):
    def test_retired_entries_are_preserved_but_cannot_be_newly_selected(self):
        from .forms import ProfileEditorForm
        from .profile_catalog import catalog_groups

        owner, newcomer = member("catalog-owner"), member("catalog-newcomer")
        category = JobCategory.objects.create(name="建設")
        job = Job.objects.create(name="設計", category=category)
        tag_group = TagCategory.objects.create(name="趣味")
        tag = Tag.objects.create(name="映画", category=tag_group)
        Profile.objects.filter(user=owner).update(job=job, industry=category)
        ProfileTag.objects.create(profile=owner.profile, tag=tag, level=2)
        JobCategory.objects.filter(pk=category.pk).update(is_active=False)
        TagCategory.objects.filter(pk=tag_group.pk).update(is_active=False)
        data = {"job": job.pk, "industry": category.pk, "tags": [tag.pk]}
        self.assertTrue(ProfileEditorForm(data, instance=Profile.objects.get(user=owner)).is_valid())
        self.assertEqual(set(ProfileEditorForm(data, instance=newcomer.profile).errors), {"job", "industry", "tags"})
        self.assertFalse(catalog_groups("job").exists())
        self.assertFalse(catalog_groups("tag").exists())
        with self.assertRaises(InvalidPreferences):
            normalize({"jobs": [job.pk]})
        with self.assertRaises(InvalidPreferences):
            normalize({"tags": [tag.pk]})

    def test_admin_counts_users_and_keeps_ids_when_renaming(self):
        from django.contrib.admin import site
        from django.db import IntegrityError, transaction

        owner = member("catalog-admin-count")
        group = JobCategory.objects.create(name="建設")
        job = Job.objects.create(name="Architect", category=group)
        Profile.objects.filter(user=owner).update(job=job, industry=group)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Job.objects.create(name=" architect ", category=group)
        with self.assertRaises(IntegrityError), transaction.atomic():
            JobCategory.objects.create(name=" 建設 ")
        job.name = "設計"
        job.save()
        self.assertEqual(Profile.objects.get(user=owner).job_id, job.pk)
        self.assertEqual(site.get_model_admin(JobCategory).get_queryset(None).get(pk=group.pk).usage_count, 1)
        self.assertEqual(site.get_model_admin(Job).get_queryset(None).get(pk=job.pk).usage_count, 1)
        hobby = Tag.objects.create(name="映画", category=TagCategory.objects.create(name="趣味"))
        owner.profile.tags.add(hobby)
        ProfileTag.objects.create(profile=owner.profile, tag=hobby)
        self.assertEqual(site.get_model_admin(Tag).get_queryset(None).get(pk=hobby.pk).usage_count, 1)
        self.assertEqual(site.get_model_admin(TagCategory).get_queryset(None).get(pk=hobby.category_id).usage_count, 1)

    def test_reward_claim_requires_post_and_csrf(self):
        owner = member("claim-method")
        self.client.force_login(owner)
        url = reverse("accounts:claim_profile_reward")
        self.assertEqual(self.client.get(url).status_code, 405)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(owner)
        self.assertEqual(protected.post(url).status_code, 403)
        self.assertFalse(ProfileCompletionGrant.objects.exists())

    def test_explicit_public_tag_search_does_not_find_hidden_tags(self):
        viewer, other = member("tag-viewer"), member("hidden-tag-owner")
        tag = Tag.objects.create(name="映画", category=TagCategory.objects.create(name="趣味"))
        for user in (viewer, other):
            ProfileTag.objects.create(profile=user.profile, tag=tag)
        Profile.objects.filter(user=other).update(show_tags=False, allow_matching=True)
        self.client.force_login(viewer)
        response = self.client.get(reverse("accounts:users_by_tag", args=[tag.pk]))
        self.assertTrue(response.context["empty_message"])
        detail = self.client.get(reverse("accounts:user_detail", args=[other.username]))
        self.assertNotContains(detail, "相性 ")

    def test_recruit_edit_retains_retired_conditions_by_field(self):
        from django.core.exceptions import ValidationError
        from django.http import QueryDict
        from videos.views import recruit_condition_selections, recruit_form_context
        from videos.recruit_profile import read_audience

        owner = member("old-recruit-owner")
        category = JobCategory.objects.create(name="建設")
        job = Job.objects.create(category=category, name="設計")
        recruit = Recruit.objects.create(user=owner, title="既存の募集", audience_mode="required")
        recruit.required_jobs.add(job)
        recruit.audience_industries.add(category)
        JobCategory.objects.filter(pk=category.pk).update(is_active=False)
        data = QueryDict(mutable=True)
        data.update({"required_jobs": str(job.pk), "audience_industries": str(category.pk), "audience_mode": "required"})
        self.assertEqual(recruit_condition_selections(data, "required", recruit)["required_jobs"], {job.pk})
        self.assertEqual(read_audience(data, recruit)[1], {category.pk})
        self.assertIn(category, recruit_form_context(recruit)["job_categories"])
        with self.assertRaises(ValidationError):
            recruit_condition_selections(data, "required")
        with self.assertRaises(ValidationError):
            read_audience(data)
        data["required_job_categories"] = str(category.pk)
        with self.assertRaises(ValidationError):
            recruit_condition_selections(data, "required", recruit)
