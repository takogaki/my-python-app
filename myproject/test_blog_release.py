"""Release smoke tests for existing features that share blog deployment settings."""

from secrets import token_urlsafe
from datetime import date
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import get_commands
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import Match, Profile
from advertisements.models import Advertisement
from blog.checks import check_blog_release_settings
from blog.models import Post
from diary.models import LikeRecord, Page
from notifications.models import Notification
from user_messages.models import Message
from videochat.models import RoomParticipant, VideoRoom
from videos.models import PostVideo, PostVideoLike, Recruit, RecruitParticipant


class BlogReleaseConfigurationTests(SimpleTestCase):
    def test_cloudinary_does_not_override_django_collectstatic(self):
        self.assertEqual(get_commands()["collectstatic"], "django.contrib.staticfiles")


    @override_settings(DJANGO_ENV="production", DEBUG=False, REDIS_URL="", USE_LOCAL_MEDIA=True,
                       CLOUDINARY_STORAGE={})
    def test_deploy_check_rejects_local_backends(self):
        with patch.dict("os.environ", {"DJANGO_SECRET_KEY": "", "DATABASE_URL": "", "CLOUDINARY_URL": ""}):
            self.assertEqual(
                {error.id for error in check_blog_release_settings(None)},
                {"blog.E002", "blog.E003", "blog.E004", "blog.E005"},
            )


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "release-smoke"}},
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="release-smoke@example.invalid",
)
class ExistingFeatureReleaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.host = users.create_user(username="release-host", is_active=True, gender="M",
                                     birth_date=date(1990, 1, 1), agreed_terms_at=timezone.now())
        cls.viewer = users.create_user(username="release-viewer", is_active=True, gender="F",
                                       birth_date=date(1992, 1, 1), agreed_terms_at=timezone.now())
        for user in (cls.host, cls.viewer):
            Profile.objects.update_or_create(user=user, defaults={"profile_image": "profiles/release.png"})

    def test_signup_activation_and_login_use_existing_routes(self):
        media = self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media, STORAGES={
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
        }))
        content = BytesIO()
        Image.new("RGB", (32, 32), "white").save(content, format="PNG")
        password = token_urlsafe(24)
        email = "registration@example.invalid"

        def image():
            return SimpleUploadedFile("fixture.png", content.getvalue(), content_type="image/png")

        self.assertEqual(self.client.get(reverse("accounts:signup")).status_code, 200)
        signup = self.client.post(reverse("accounts:signup") + "?next=https://outside.example.invalid/", {
            "username": "release-signup", "email": email, "gender": "F",
            "birth_date_input": "19920101", "password1": password, "password2": password,
            "agree": "on", "profile_image": image(),
        })
        self.assertRedirects(signup, reverse("accounts:signup_done"), fetch_redirect_response=False)
        user = get_user_model().objects.get(email=email)
        self.assertFalse(user.is_active)
        self.assertFalse(self.client.login(username=user.username, password=password))
        self.assertEqual(len(mail.outbox), 1)
        activation = reverse("accounts:activate", args=[user.activation_token])
        self.assertIn(activation, mail.outbox[0].body)
        self.assertEqual(self.client.get(activation).status_code, 200)
        response = self.client.post(activation, {"profile_image": image()})
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertIsNone(user.activation_token)
        self.client.logout()
        login = reverse("accounts:login")
        self.assertEqual(self.client.get(login).status_code, 200)
        self.assertEqual(self.client.post(login, {"username": user.username, "password": password}).status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_feed_diary_ads_and_mypage_keep_existing_counts(self):
        feed_posts = [PostVideo.objects.create(user=self.host, media_type="image", caption=f"Feed {i}") for i in range(5)]
        diary = Page.objects.create(author=self.host, title="Release Diary", body="Fixture", is_public=True)
        Advertisement.objects.create(
            name="Release ad", html="<strong>Release ad marker</strong>", placement="both",
        )
        for i in range(5):
            Post.objects.create(title=f"Release post {i}", body="Fixture", author=self.host)
        self.client.force_login(self.viewer)
        self.assertContains(self.client.get(reverse("feed")), "Release ad marker")
        self.assertContains(self.client.get(reverse("blog:frontpage")), "Release ad marker")
        self.assertContains(self.client.get(reverse("diary:page_detail", args=[diary.pk])), "Release Diary")
        self.assertEqual(self.client.post(reverse("toggle_like", args=[feed_posts[-1].pk])).json()["count"], 1)
        self.assertEqual(self.client.post(reverse("diary:like_diary", args=[diary.pk])).json()["likes"], 1)
        self.assertEqual(PostVideoLike.objects.filter(user=self.viewer).count(), 1)
        self.assertEqual(LikeRecord.objects.filter(user=self.viewer).count(), 1)
        self.client.force_login(self.host)
        mypage = self.client.get(reverse("accounts:mypage"))
        self.assertEqual(mypage.status_code, 200)
        self.assertEqual((mypage.context["feed_spirit"], mypage.context["diary_spirit"]), (6, 2))

    def test_matching_preserves_dm_and_existing_notification_destinations(self):
        sender, recipient = Client(), Client()
        sender.force_login(self.host)
        recipient.force_login(self.viewer)
        conversation = reverse("user_messages:send_message", args=[self.viewer.username])
        self.assertEqual(sender.get(conversation).status_code, 403)
        self.assertEqual(sender.post(reverse("accounts:like_user", args=[self.viewer.pk])).json()["status"], "liked")
        self.assertEqual(recipient.post(reverse("accounts:like_user", args=[self.host.pk])).json()["status"], "match")
        self.assertEqual(Match.objects.filter(user1=self.host, user2=self.viewer).count(), 1)
        self.assertContains(sender.post(conversation, {"message": "Release DM marker"}), "Release DM marker")
        self.assertTrue(Message.objects.filter(sender=self.host, recipient=self.viewer, content="Release DM marker").exists())
        self.assertEqual(recipient.get(reverse("user_messages:message_box")).status_code, 200)
        notice = Notification.objects.filter(recipient=self.viewer, type="match").first()
        self.assertIsNotNone(notice)
        self.assertRedirects(
            recipient.get(reverse("accounts:notification_read", args=[notice.pk])),
            reverse("accounts:user_detail", args=[self.host.username]),
            fetch_redirect_response=False,
        )
        notice.refresh_from_db()
        self.assertTrue(notice.is_read)

    @patch.dict("os.environ", {"DJANGO_ENV": "development", "SPIRYTUS_LOCAL_PREVIEW": "1"})
    def test_recruit_application_random_call_page_and_legacy_live_keep_access(self):
        recruit = Recruit.objects.create(
            user=self.host, title="Release recruit", category="cafe", status="open", is_active=True,
        )
        room = VideoRoom.objects.create(host=self.host, title="Release LIVE", room_slug="release-live", is_live=True)
        self.assertEqual(self.client.get(reverse("random_call:index")).status_code, 302)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(reverse("random_call:index")).status_code, 200)
        self.assertContains(self.client.get(reverse("recruit_detail", args=[recruit.pk])), recruit.title)
        self.assertEqual(self.client.post(reverse("apply_recruit", args=[recruit.pk])).status_code, 302)
        self.assertTrue(RecruitParticipant.objects.filter(recruit=recruit, user=self.viewer, status="pending").exists())
        self.assertContains(self.client.get(reverse("videochat:room_list")), room.title)
        self.assertEqual(self.client.get(reverse("videochat:room_join", args=[room.room_slug])).status_code, 200)
        self.assertTrue(RoomParticipant.objects.filter(room=room, user=self.viewer).exists())
        self.assertEqual(self.client.get(reverse("videochat:room_manage", args=[room.room_slug])).status_code, 403)

    def test_postgresql_legacy_comment_delete_preserves_related_data(self):
        from django.db import connection

        from blog.models import Comment, CommentLike

        if connection.vendor != "postgresql":
            self.skipTest("PostgreSQL database-level delete actions protect production rollback.")
        post = Post.objects.create(title="Rollback check", body="Fixture", author=self.host)
        target = Comment.objects.create(post=post, author=self.host, body="Referenced comment")
        reply = Comment.objects.create(post=post, author=self.viewer, body="Retained reply", reply_target=target)
        notice = Notification.objects.create(
            recipient=self.viewer, actor=self.host, post=post, comment=target, type="comment", verb="Fixture",
        )
        CommentLike.objects.create(comment=target, user=self.viewer)
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM blog_comment WHERE id = %s", [target.pk])
        reply.refresh_from_db()
        notice.refresh_from_db()
        self.assertIsNone(reply.reply_target_id)
        self.assertIsNone(notice.comment_id)
        self.assertFalse(CommentLike.objects.filter(comment_id=target.pk).exists())
