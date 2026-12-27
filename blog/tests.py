from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile
from advertisements.models import Advertisement

from notifications.models import Notification

from .models import Comment, CommentReport, Post, PostImage, PostLike, Report, CommentLike


class IsolatedBlogTestCase(TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(self.settings(CACHES={
            "default": {
                "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                "LOCATION": self.id(),
            },
        }))


class BlogConversationTests(IsolatedBlogTestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.author = users.create_user(username="author", is_active=True, agreed_terms_at=timezone.now())
        cls.member = users.create_user(username="member", is_active=True, agreed_terms_at=timezone.now())
        for user in (cls.author, cls.member):
            Profile.objects.update_or_create(user=user, defaults={"profile_image": "profiles/example.jpg"})
        cls.post = Post.objects.create(title="投稿", body="投稿本文", author=cls.author)
        cls.root = Comment.objects.create(post=cls.post, author=cls.author, body="親コメント")
        cls.url = cls.post.get_absolute_url()

    def test_reply_to_a_reply_uses_actual_comment_and_author(self):
        first = Comment.objects.create(
            post=self.post, parent=self.root, author=self.member, body="最初の返信",
        )
        self.client.force_login(self.author)
        response = self.client.post(self.url, {
            "parent_id": first.pk, "reply_to": self.author.pk,
            "body": "返信への返信", "video_type": "normal",
        })
        reply = Comment.objects.get(body="返信への返信")
        self.assertEqual(reply.parent, self.root)
        self.assertEqual(reply.reply_target, first)
        self.assertEqual(reply.reply_to, self.member)
        self.assertTrue(Notification.objects.filter(recipient=self.member, post=self.post).exists())
        self.assertRedirects(response, f"{self.url}?comments_page=1&thread={self.root.pk}&replies_page=last#comment-{reply.pk}")
        self.assertContains(self.client.get(self.url), "@member")

    def test_anonymous_target_is_identified_by_comment_even_with_same_name(self):
        first = Comment.objects.create(post=self.post, name="ゲスト", body="一人目")
        second = Comment.objects.create(post=self.post, name="ゲスト", body="二人目")
        response = self.client.post(self.url, {
            "parent_id": second.pk, "body": "ゲストへの返信", "video_type": "normal",
        })
        self.assertIn("device_id", response.cookies)
        reply = Comment.objects.get(body="ゲストへの返信")
        self.assertEqual(reply.reply_target, second)
        self.assertNotEqual(reply.parent, first)
        self.assertIsNone(reply.reply_to)
        self.assertContains(self.client.get(self.url), "@ゲスト")

    def test_invalid_reply_target_preserves_draft_without_creating_a_comment(self):
        other_post = Post.objects.create(title="別の投稿", body="別の本文")
        other_comment = Comment.objects.create(post=other_post, body="別のコメント")
        hidden = Comment.objects.create(post=self.post, body="非表示", is_hidden=True)
        for target in ("bad", "9" * 80, other_comment.pk, hidden.pk):
            with self.subTest(target=target):
                response = self.client.post(self.url, {
                    "parent_id": target, "body": "入力中の返信", "video_type": "normal",
                })
                self.assertContains(response, "返信先のコメントを表示できません。")
                self.assertContains(response, "入力中の返信")
        self.assertFalse(Comment.objects.filter(body="入力中の返信").exists())

    def test_deleted_and_inactive_reply_targets_render(self):
        target = Comment.objects.create(
            post=self.post, parent=self.root, author=self.member, body="返信先",
        )
        reply = Comment.objects.create(
            post=self.post, parent=self.root, reply_target=target, reply_to=self.member,
            reply_target_name=self.member.username, body="返信を保持",
        )
        self.member.is_active = False
        self.member.save(update_fields=["is_active"])
        self.assertContains(self.client.get(self.url), "@退会ユーザー")
        target.delete()
        self.member.delete()
        reply.refresh_from_db()
        self.assertIsNone(reply.reply_target)
        self.assertContains(self.client.get(self.url), "@member")

    def test_legacy_reply_uses_existing_recipient_or_parent(self):
        Comment.objects.create(post=self.post, parent=self.root, reply_to=self.member, body="旧返信")
        Comment.objects.create(post=self.post, parent=self.root, body="旧匿名返信")
        response = self.client.get(self.url)
        self.assertContains(response, "@member")
        self.assertContains(response, "@author")
        self.assertContains(response, "返信2件を表示")

    def test_invalid_form_preserves_target_and_no_script_reply_link_works(self):
        response = self.client.get(self.url, {"reply": self.root.pk})
        self.assertContains(response, "@author に返信中")
        response = self.client.post(self.url, {"parent_id": self.root.pk, "video_type": "normal"})
        self.assertContains(response, "@author に返信中")
        self.assertTrue(response.context["form"].errors)

    def test_large_threads_load_one_reply_page(self):
        for index in range(12):
            Comment.objects.create(post=self.post, parent=self.root, body=f"返信番号 [{index}]")
        response = self.client.get(self.url)
        self.assertContains(response, "返信12件を表示")
        self.assertContains(response, "返信番号 [9]")
        self.assertNotContains(response, "返信番号 [10]")
        response = self.client.get(self.url, {"thread": self.root.pk, "replies_page": 2})
        self.assertNotContains(response, "返信番号 [9]")
        self.assertContains(response, "返信番号 [11]")

    def test_post_card_renders_media_and_long_text_in_both_views(self):
        self.post.body = "長文" * 100
        self.post.video_url = "https://www.youtube.com/watch?v=test"
        self.post.save()
        PostImage.objects.create(post=self.post, image="post_images/example.jpg")
        for url in (self.url, reverse("blog:frontpage")):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "続きを読む")
                self.assertContains(response, "post_images/example.jpg")
                self.assertContains(response, "YouTube 動画")
                self.assertContains(response, "共有")

    def test_anonymous_post_creation_and_ad_placement(self):
        Advertisement.objects.create(
            name="掲示板広告", placement="frontpage", html='<span class="test-ad">広告素材</span>',
        )
        for index in range(3):
            Post.objects.create(title=f"投稿 {index}", body="本文")
        url = reverse("blog:frontpage")
        response = self.client.post(url, {
            "title": "ゲスト投稿", "body": "本文", "video_type": "normal",
        })
        self.assertRedirects(response, url)
        self.assertIn("device_id", response.cookies)
        post = Post.objects.get(title="ゲスト投稿")
        self.assertIsNone(post.author)
        self.assertTrue(post.name.startswith("未ログイン-"))
        self.assertContains(self.client.get(url), '<span class="test-ad">広告素材</span>', html=True)

    def test_like_and_report_keep_authentication_and_duplicate_protection(self):
        like_url = reverse("blog:toggle_post_like", args=[self.post.pk])
        report_url = reverse("blog:report_post", args=[self.post.pk])
        comment_report_url = reverse("blog:report_comment", args=[self.root.pk])
        self.assertEqual(self.client.post(like_url).status_code, 401)
        self.assertEqual(self.client.post(report_url).status_code, 302)
        self.assertFalse(Report.objects.exists())
        self.client.force_login(self.member)
        for _ in range(2):
            self.assertEqual(self.client.post(like_url).json()["count"], 1)
            self.client.post(report_url, {"reason": "spam"})
            self.client.post(comment_report_url, {"reason": "spam"})
        self.assertEqual(PostLike.objects.count(), 1)
        self.assertEqual(Report.objects.count(), 1)
        self.assertEqual(CommentReport.objects.count(), 1)


class BlogImageUploadTests(IsolatedBlogTestCase):
    def setUp(self):
        super().setUp()
        from tempfile import TemporaryDirectory

        media = self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(
            MEDIA_ROOT=media,
            MEDIA_URL="/media/",
            STORAGES={
                "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
            },
        ))
        self.url = reverse("blog:frontpage")

    @staticmethod
    def image(name="photo.png", image_format="PNG", content_type="image/png"):
        from io import BytesIO

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        buffer = BytesIO()
        Image.new("RGB", (8, 8), "#146252").save(buffer, image_format)
        return SimpleUploadedFile(name, buffer.getvalue(), content_type=content_type)

    def test_anonymous_image_only_post_stores_and_displays_file(self):
        response = self.client.post(self.url, {"images": self.image(), "video_type": "normal"})
        self.assertRedirects(response, self.url)
        post = Post.objects.get()
        self.assertFalse(post.body)
        self.assertIsNone(post.author)
        self.assertIn("device_id", response.cookies)
        attachment = post.images.get()
        self.assertTrue(attachment.image.storage.exists(attachment.image.name))
        for url in (self.url, post.get_absolute_url()):
            self.assertContains(self.client.get(url), attachment.image.url)

    def test_member_post_stores_multiple_images_in_order_and_keeps_video(self):
        user = get_user_model().objects.create_user(
            username="image-member", is_active=True, agreed_terms_at=timezone.now(),
        )
        Profile.objects.update_or_create(user=user, defaults={"profile_image": "profiles/example.jpg"})
        self.client.force_login(user)
        images = [self.image("first.png"), self.image("second.webp", "WEBP", "application/octet-stream")]
        for index, url in enumerate((self.url, reverse("blog:post_create"))):
            with self.subTest(url=url):
                for image in images:
                    image.seek(0)
                response = self.client.post(url, {
                    "title": f"画像付き {index}", "body": "説明", "images": images,
                    "video_url": "https://www.youtube.com/watch?v=test", "video_type": "normal",
                })
                self.assertRedirects(response, self.url)
                post = Post.objects.latest("pk")
                self.assertEqual(post.author, user)
                self.assertEqual(list(post.images.values_list("order", flat=True)), [0, 1])
                detail = self.client.get(post.get_absolute_url())
                self.assertContains(detail, "説明")
                self.assertContains(detail, "YouTube 動画")
                for attachment in post.images.all():
                    self.assertTrue(attachment.image.storage.exists(attachment.image.name))
                    self.assertContains(detail, attachment.image.url)

    def test_images_are_checked_by_content_and_count(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        cases = (
            ([SimpleUploadedFile("fake.png", b"not an image", content_type="image/png")], "画像"),
            ([self.image("photo.gif", "GIF", "image/png")], "JPEG・PNG・WEBP形式"),
            ([self.image(f"{number}.png") for number in range(11)], "最大10枚"),
            ([SimpleUploadedFile("large.png", b"x" * (10 * 1024 * 1024 + 1), "image/png")], "10MB以下"),
        )
        for images, message in cases:
            with self.subTest(message=message):
                response = self.client.post(self.url, {
                    "title": "画像付き", "body": "説明", "images": images, "video_type": "normal",
                })
                self.assertContains(response, message)
                self.assertIn("images", response.context["form"].errors)
        self.assertFalse(Post.objects.exists())

    def test_failed_second_upload_rolls_back_post_and_cleans_first_image(self):
        from unittest.mock import patch

        storage = PostImage._meta.get_field("image").storage
        save = storage.save

        def fail_second(name, content, *args, **kwargs):
            if name.endswith("second.png"):
                raise OSError("storage unavailable")
            return save(name, content, *args, **kwargs)

        with patch.object(storage, "save", side_effect=fail_second), self.assertLogs("blog.views", "ERROR"):
            response = self.client.post(self.url, {
                "title": "画像付き", "body": "説明", "video_type": "normal",
                "images": [self.image("first.png"), self.image("second.png")],
            })
        self.assertContains(response, "画像を保存できませんでした")
        self.assertContains(response, "説明")
        self.assertFalse(Post.objects.exists())
        self.assertFalse(PostImage.objects.exists())
        self.assertFalse(storage.exists("post_images/first.png"))

    def test_anonymous_legacy_create_still_requires_login(self):
        response = self.client.post(reverse("blog:post_create"), {
            "images": self.image(), "video_type": "normal",
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("accounts:login")))
        self.assertFalse(Post.objects.exists())

    def test_local_media_is_served_with_debug_disabled(self):
        from io import BytesIO
        from PIL import Image

        with self.settings(DEBUG=False):
            self.client.post(self.url, {"images": self.image("保存画像.png"), "video_type": "normal"})
            image_url = PostImage.objects.get().image.url
            response = self.client.get(image_url, HTTP_HOST="127.0.0.1:8001")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "image/png")
            self.assertEqual(Image.open(BytesIO(b"".join(response.streaming_content))).size, (8, 8))

    def test_local_media_is_not_served_for_non_loopback_hosts(self):
        self.client.post(self.url, {"images": self.image(), "video_type": "normal"})
        image_url = PostImage.objects.get().image.url
        with self.settings(ALLOWED_HOSTS=["example.com"]):
            response = self.client.get(image_url, HTTP_HOST="example.com")
            self.assertEqual(response.status_code, 404)

    def test_local_and_cloudinary_images_can_appear_on_the_same_post(self):
        from cloudinary.utils import cloudinary_url

        self.client.post(self.url, {"images": self.image(), "video_type": "normal"})
        post = Post.objects.get()
        public_id = "historic/photo"
        remote_url = "https://res.cloudinary.com/demo/image/upload/sample.jpg"
        PostImage.objects.create(post=post, image=public_id, order=1)
        PostImage.objects.create(post=post, image=remote_url, order=2)
        local_url = post.images.first().image.url
        legacy_url = cloudinary_url(public_id, cloud_name="demo", secure=True, resource_type="image")[0]
        with self.settings(CLOUDINARY_PUBLIC_CLOUD_NAME="demo"):
            for url in (self.url, post.get_absolute_url()):
                result = self.client.get(url)
                for image_url in (local_url, legacy_url, remote_url):
                    self.assertContains(result, f'src="{image_url}"')

    def test_comment_image_is_saved_with_safe_extension(self):
        post = Post.objects.create(title="投稿", body="本文")
        response = self.client.post(post.get_absolute_url(), {
            "body": "画像コメント", "image": self.image("renamed.html"), "video_type": "normal",
        })
        self.assertEqual(response.status_code, 302)
        comment = post.comments.get()
        self.assertTrue(comment.image.name.endswith(".png"))
        image = self.client.get(comment.image.url, HTTP_HOST="127.0.0.1:8001")
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image["Content-Type"], "image/png")
        self.assertTrue(b"".join(image.streaming_content).startswith(b"\x89PNG"))

class BlogModerationTests(IsolatedBlogTestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.admin = users.create_superuser(username="moderation-admin", is_active=True)
        cls.post = Post.objects.create(title="通報テスト", body="本文")
        cls.root = Comment.objects.create(post=cls.post, body="親コメント")
        cls.reply = Comment.objects.create(post=cls.post, parent=cls.root, body="返信")
        cls.reporters = []
        for index in range(6):
            user = users.create_user(username=f"reporter-{index}", is_active=True, agreed_terms_at=timezone.now())
            Profile.objects.update_or_create(user=user, defaults={"profile_image": "profiles/reporter.jpg"})
            cls.reporters.append(user)

    def test_thresholds_notify_once_for_post_comment_and_reply_without_hiding(self):
        from django.core import mail

        for target, kind in ((self.post, "post"), (self.root, "comment"), (self.reply, "comment")):
            with self.subTest(kind=kind, target=target.pk):
                Notification.objects.all().delete()
                url = reverse(f"blog:report_{kind}", args=[target.pk])
                for index, user in enumerate(self.reporters):
                    self.client.force_login(user)
                    data = {"reason": "other", "details": "確認用", "reporter": self.admin.pk}
                    self.assertRedirects(self.client.post(url, data), self.post.get_absolute_url())
                    self.client.post(url, data)
                    self.assertEqual(target.reports.count(), index + 1)
                    self.assertEqual(Notification.objects.count(), int(index >= 2) + int(index >= 4))
                target.refresh_from_db()
                self.assertEqual(target.report_notice_level, 2)
                self.assertFalse(target.is_hidden)
                self.assertEqual(target.reports.filter(details="確認用").count(), 6)
                self.assertFalse(target.reports.filter(reporter=self.admin).exists())
                self.assertEqual([notice.verb for notice in Notification.objects.order_by("pk")], [
                    "通報が3件に達しました", "通報が5件に達しました",
                ])
                notice = Notification.objects.last()
                self.assertEqual(notice.recipient, self.admin)
                notice_url = reverse("notifications:open_notification", args=[notice.pk])
                self.assertEqual(self.client.get(notice_url).status_code, 404)
                self.client.force_login(self.admin)
                self.assertRedirects(self.client.get(notice_url), reverse(f"admin:blog_{kind}_change", args=[target.pk]))
                report = target.reports.first()
                model = "report" if kind == "post" else "commentreport"
                admin_url = reverse(f"admin:blog_{model}_change", args=[report.pk])
                self.assertContains(self.client.get(admin_url), "確認用")
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_missing_and_get_report_requests_do_not_create_rows(self):
        from django.test import Client

        url = reverse("blog:report_post", args=[self.post.pk])
        self.assertEqual(self.client.post(url, {"reason": "spam"}).status_code, 302)
        self.client.force_login(self.reporters[0])
        self.client.get(url)
        self.client.post(url, {"reason": "unknown"})
        self.client.post(url, {"reason": "other", "details": "x" * 501})
        self.assertEqual(self.client.post(reverse("blog:report_post", args=[99999])).status_code, 404)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.reporters[0])
        self.assertEqual(csrf_client.post(url, {"reason": "spam"}).status_code, 403)
        self.assertFalse(self.post.reports.exists())

    def test_like_set_and_remove_are_idempotent_and_do_not_change_profile_likes(self):
        author = self.reporters[0]
        self.post = Post.objects.create(author=author, title="既存投稿")
        url = reverse("blog:toggle_post_like", args=[self.post.pk])
        for user in self.reporters[:2]:
            self.client.force_login(user)
            for _ in range(3):
                self.assertTrue(self.client.post(url, {"liked": "true"}).json()["liked"])
        self.assertEqual(self.post.likes.count(), 2)
        for _ in range(3):
            result = self.client.post(url, {"liked": "false", "user": author.pk}).json()
            self.assertFalse(result["liked"])
            self.assertEqual(result["count"], 1)
        self.assertEqual(self.client.post(url, {"liked": "invalid"}).status_code, 400)
        self.assertEqual(self.client.post(url, {"liked": "true"}).json()["count"], 2)
        for user in self.reporters[:2]:
            user.refresh_from_db()
            self.assertEqual(user.received_likes_count, 0)

    def test_report_preview_is_escaped_and_does_not_record_until_confirmed(self):
        self.client.force_login(self.reporters[0])
        for target, kind in ((self.post, "post"), (self.root, "comment"), (self.reply, "comment")):
            url = reverse(f"blog:report_{kind}", args=[target.pk])
            data = {"reason": "other", "details": '<script>alert("preview")</script>'}
            preview = self.client.post(url, {**data, "stage": "preview"})
            self.assertContains(preview, "通報内容の確認")
            self.assertContains(preview, "&lt;script&gt;")
            self.assertNotContains(preview, '<script>alert("preview")</script>')
            self.assertFalse(target.reports.exists())
            self.assertRedirects(self.client.post(url, data), self.post.get_absolute_url())
            self.assertEqual(target.reports.count(), 1)

    def test_failed_notification_rolls_back_report_and_threshold(self):
        from unittest.mock import patch

        self.post.reports.bulk_create([
            Report(post=self.post, reporter=user, reason="spam") for user in self.reporters[:2]
        ])
        self.client.force_login(self.reporters[2])
        url = reverse("blog:report_post", args=[self.post.pk])
        with patch("blog.views.notify_admins", side_effect=RuntimeError("notification failed")):
            with self.assertRaises(RuntimeError):
                self.client.post(url, {"reason": "spam"})
        self.post.refresh_from_db()
        self.assertEqual(self.post.reports.count(), 2)
        self.assertEqual(self.post.report_notice_level, 0)
        self.assertFalse(Notification.objects.exists())

    def test_deletion_requires_post_owner_even_for_comments(self):
        owner, visitor = self.reporters[:2]
        self.post = Post.objects.create(author=owner, title="所有者確認")
        self.root = Comment.objects.create(post=self.post, body="親コメント")
        Comment.objects.create(post=self.post, parent=self.root, body="返信")
        post_url = reverse("blog:delete_post", args=[self.post.slug])
        comment_url = reverse("blog:delete_comment", args=[self.root.pk])
        self.client.force_login(visitor)
        self.assertEqual(self.client.post(post_url).status_code, 404)
        self.assertEqual(self.client.post(comment_url).status_code, 404)
        self.client.force_login(owner)
        self.client.get(comment_url)
        self.assertTrue(Comment.objects.filter(pk=self.root.pk).exists())
        self.assertEqual(self.client.post(comment_url).status_code, 302)
        self.assertFalse(Comment.objects.filter(pk=self.root.pk).exists())
        self.assertRedirects(self.client.post(post_url), reverse("accounts:mypage"))

    def test_unsafe_video_urls_are_rejected_or_hidden_for_existing_rows(self):
        data = {"title": "リンク", "body": "動画", "video_type": "normal"}
        for url in ("ftp://example.org/video", "https://youtube.com@evil.example/video"):
            self.assertIn("video_url", self.client.post(
                reverse("blog:frontpage"), {**data, "video_url": url},
            ).context["form"].errors)
            self.assertIn("video_url", self.client.post(
                self.post.get_absolute_url(), {**data, "video_url": url},
            ).context["form"].errors)
        self.post.video_url = "javascript:alert(1)"
        self.post.save(update_fields=["video_url"])
        self.assertNotContains(self.client.get(self.post.get_absolute_url()), 'href="javascript:alert(1)"')

    def test_comment_list_queries_do_not_grow_per_comment(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        url = self.post.get_absolute_url()
        self.client.get(url)  # Establish the visitor session for both samples.
        with CaptureQueriesContext(connection) as before:
            self.client.get(url)
        for index in range(8):
            root = Comment.objects.create(post=self.post, author=self.reporters[0], body=f"親{index}")
            Comment.objects.create(post=self.post, parent=root, author=self.reporters[1], body="返信")
        with CaptureQueriesContext(connection) as after:
            self.client.get(url)
        self.assertEqual(len(after), len(before))


class BlogLikeAndAbuseTests(IsolatedBlogTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = []
        for name in ("abuse-author", "abuse-member", "another-member"):
            user = get_user_model().objects.create_user(
                username=name, is_active=True, agreed_terms_at=timezone.now(),
            )
            Profile.objects.update_or_create(user=user, defaults={"profile_image": "profiles/example.jpg"})
            cls.users.append(user)
        cls.post = Post.objects.create(title="投稿", body="本文", author=cls.users[0])
        cls.root = Comment.objects.create(post=cls.post, body="親", author=cls.users[0])
        cls.reply = Comment.objects.create(post=cls.post, parent=cls.root, body="返信")
        cls.url = cls.post.get_absolute_url()

    def test_root_reply_state_persists_for_each_user_without_changing_post_likes(self):
        self.client.force_login(self.users[1])
        for comment in (self.root, self.reply):
            endpoint = reverse("blog:toggle_comment_like", args=[comment.pk])
            self.assertEqual(self.client.post(endpoint, {"liked": "true", "user": self.users[0].pk}).json()["count"], 1)
            self.assertTrue(self.client.post(endpoint, {"liked": "true"}).json()["already_liked"])
        self.assertEqual(CommentLike.objects.filter(user=self.users[1]).count(), 2)
        self.assertFalse(PostLike.objects.exists())
        page = self.client.get(self.url, {"thread": self.root.pk})
        self.assertContains(page, 'aria-pressed="true"', count=2)
        self.client.force_login(self.users[2])
        self.assertNotContains(self.client.get(self.url), 'aria-pressed="true"')
        endpoint = reverse("blog:toggle_comment_like", args=[self.reply.pk])
        self.assertEqual(self.client.post(endpoint, {"liked": "true"}).json()["count"], 2)
        self.assertEqual(self.client.post(endpoint, {"liked": "false"}).json()["count"], 1)
        self.assertEqual(self.client.post(endpoint, {"liked": "false"}).json()["count"], 1)

    def test_like_requires_csrf_and_visible_target(self):
        endpoint = reverse("blog:toggle_comment_like", args=[self.reply.pk])
        self.assertEqual(self.client.post(endpoint).status_code, 401)
        self.client.force_login(self.users[1])
        self.assertEqual(self.client.get(endpoint).status_code, 405)
        self.assertEqual(self.client.post(endpoint, {"liked": "invalid"}).status_code, 400)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.users[1])
        self.assertEqual(csrf_client.post(endpoint).status_code, 403)
        Comment.objects.filter(pk=self.root.pk).update(is_hidden=True)
        self.assertEqual(self.client.post(endpoint).status_code, 404)
        Comment.objects.filter(pk=self.root.pk).update(is_hidden=False)
        Post.objects.filter(pk=self.post.pk).update(is_hidden=True)
        self.assertEqual(self.client.post(endpoint).status_code, 404)
        self.assertFalse(CommentLike.objects.exists())

    def test_authenticated_write_budgets_are_per_action_and_account(self):
        post_url = reverse("blog:frontpage")
        self.client.force_login(self.users[1])
        with self.settings(BLOG_RATE_LIMITS={"post": (1, 60), "comment": (1, 60)}):
            self.assertEqual(self.client.post(post_url, {"title": "新規", "body": "本文", "video_type": "normal"}).status_code, 302)
            limited = self.client.post(post_url, {"title": "別投稿", "body": "本文", "video_type": "normal"})
            self.assertContains(limited, "少し待って", status_code=429)
            self.assertGreater(int(limited["Retry-After"]), 0)
            self.assertEqual(self.client.post(self.url, {"body": "コメント", "video_type": "normal"}).status_code, 302)
            self.assertEqual(self.client.post(self.url, {"body": "連投", "video_type": "normal"}).status_code, 429)
            self.client.force_login(self.users[2])
            self.assertEqual(self.client.post(self.url, {"body": "別ユーザー", "video_type": "normal"}).status_code, 302)

    def test_anonymous_ip_cannot_bypass_limit_by_resetting_cookie_or_spoofing_forwarded_header(self):
        with self.settings(BLOG_RATE_LIMITS={"anonymous_post": (1, 60), "anonymous_comment": (1, 60)}):
            for index, client in enumerate((Client(), Client())):
                peer = {"REMOTE_ADDR": "192.0.2.10", "HTTP_X_FORWARDED_FOR": f"203.0.113.{index + 1}"}
                expected = 302 if index == 0 else 429
                self.assertEqual(client.post(reverse("blog:frontpage"), {
                    "title": f"匿名 {index}", "body": "本文", "video_type": "normal",
                }, **peer).status_code, expected)
                self.assertEqual(client.post(self.url, {
                    "body": f"匿名コメント {index}", "video_type": "normal",
                }, **peer).status_code, expected)

    def test_trusted_proxy_chain_uses_first_untrusted_hop_from_the_right(self):
        with self.settings(BLOG_TRUSTED_PROXY_NETWORKS=["10.0.0.0/24"], BLOG_RATE_LIMITS={"anonymous_comment": (1, 60)}):
            for index, response in enumerate(("302", "429", "302")):
                client_address = "203.0.113.1" if index < 2 else "203.0.113.2"
                result = self.client.post(self.url, {"body": f"コメント {index}", "video_type": "normal"},
                    REMOTE_ADDR="10.0.0.1", HTTP_X_FORWARDED_FOR=f"192.0.2.{index + 1}, {client_address}, 10.0.0.7")
                self.assertEqual(result.status_code, int(response))

    def test_duplicate_content_is_normalized_and_expires(self):
        from unittest.mock import patch

        post_url = reverse("blog:frontpage")
        data = {"title": "ＡＢＣ", "body": "同じ　本文", "video_type": "normal"}
        with self.settings(BLOG_DUPLICATE_SECONDS=90):
            with patch("blog.abuse.time.time", return_value=1000):
                self.assertEqual(self.client.post(post_url, data).status_code, 302)
                duplicate = self.client.post(post_url, {**data, "title": "abc", "body": "同じ 本文"})
                self.assertContains(duplicate, "同じ内容", status_code=429)
                self.assertEqual(duplicate["Retry-After"], "90")
                comment = {"body": "同じ 文", "video_type": "normal"}
                self.assertEqual(self.client.post(self.url, comment).status_code, 302)
                self.assertEqual(self.client.post(self.url, {**comment, "body": "同じ　文"}).status_code, 429)
            with patch("blog.abuse.time.time", return_value=1091):
                self.assertEqual(self.client.post(post_url, data).status_code, 302)

    def test_limited_post_keeps_draft_and_returns_by_get(self):
        post_url = reverse("blog:frontpage")
        data = {"title": "投稿の下書き", "body": "入力中の本文", "video_type": "normal"}
        self.client.force_login(self.users[1])
        self.assertEqual(self.client.post(post_url, data).status_code, 302)

        limited = self.client.post(post_url, data, HTTP_REFERER="https://outside.invalid/")
        self.assertContains(limited, "同じ内容", status_code=429)
        self.assertContains(limited, 'value="投稿の下書き"', status_code=429)
        self.assertContains(limited, "入力中の本文", status_code=429)
        self.assertContains(limited, f'<form method="get" action="{post_url}">', status_code=429)
        self.assertNotContains(limited, "outside.invalid", status_code=429)

        self.assertEqual(self.client.get(post_url).status_code, 200)
        self.assertEqual(Post.objects.filter(title=data["title"]).count(), 1)
        self.assertEqual(self.client.post(post_url, {**data, "body": "別の本文"}).status_code, 302)

    def test_limited_reply_keeps_draft_and_reply_target(self):
        self.client.force_login(self.users[1])
        data = {"body": "返信の下書き", "parent_id": self.root.pk, "video_type": "normal"}
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        limited = self.client.post(self.url, data)

        self.assertContains(limited, "返信の下書き", status_code=429)
        self.assertContains(limited, f'name="parent_id" value="{self.root.pk}"', status_code=429)
        self.assertContains(limited, f'<form method="get" action="{self.url}">', status_code=429)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(Comment.objects.filter(post=self.post, body=data["body"]).count(), 1)
        self.assertEqual(self.client.post(self.url, {**data, "body": "別の返信"}).status_code, 302)

    def test_like_and_report_quotas_apply_across_targets(self):
        self.client.force_login(self.users[1])
        with self.settings(BLOG_RATE_LIMITS={"report": (1, 300), "like": (1, 60)}):
            post_like = reverse("blog:toggle_post_like", args=[self.post.pk])
            comment_like = reverse("blog:toggle_comment_like", args=[self.root.pk])
            self.assertEqual(self.client.post(post_like).status_code, 200)
            limited = self.client.post(comment_like)
            self.assertEqual(limited.status_code, 429)
            self.assertIn("少し待って", limited.json()["error"])
            self.assertFalse(CommentLike.objects.exists())
            post_report = reverse("blog:report_post", args=[self.post.pk])
            comment_report = reverse("blog:report_comment", args=[self.root.pk])
            self.assertEqual(self.client.post(post_report, {"reason": "spam", "stage": "preview"}).status_code, 200)
            self.assertEqual(self.client.post(post_report, {"reason": "spam"}).status_code, 302)
            self.assertEqual(self.client.post(comment_report, {"reason": "spam"}).status_code, 429)
            self.assertEqual(Report.objects.count(), 1)
            self.assertFalse(CommentReport.objects.exists())


class BlogReleaseTests(IsolatedBlogTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.users = []
        for name in ("release-author", "release-reader", "release-replier"):
            user = get_user_model().objects.create_user(
                username=name, is_active=True, agreed_terms_at=timezone.now(),
            )
            Profile.objects.update_or_create(user=user, defaults={"profile_image": "profiles/example.jpg"})
            cls.users.append(user)
        cls.author, cls.reader, cls.replier = cls.users
        cls.post = Post.objects.create(title="公開前テスト", body="本文", author=cls.author)
        cls.url = cls.post.get_absolute_url()

    def test_post_like_total_is_shared_but_pressed_state_is_personal(self):
        endpoint = reverse("blog:toggle_post_like", args=[self.post.pk])
        listing = reverse("blog:frontpage")
        for user, expected in ((self.reader, 1), (self.replier, 2), (self.author, 3)):
            self.client.force_login(user)
            for _ in range(2):
                result = self.client.post(endpoint, {"liked": "true"}).json()
                self.assertEqual(result["count"], expected)
            self.assertEqual(self.post.likes.count(), expected)
            for url in (listing, self.url):
                self.assertContains(self.client.get(url), f'<span data-like-count>{expected}</span>')
        for _ in range(2):
            self.assertEqual(self.client.post(endpoint, {"liked": "false"}).json()["count"], 2)
        self.assertContains(self.client.get(listing), '<span data-like-count>2</span>')
        self.assertContains(Client().get(self.url), '<span data-like-count>2</span>')

    def test_post_like_refresh_scope_and_visibility(self):
        url = reverse("blog:post_like_counts")
        hidden = Post.objects.create(title="hidden", body="body", is_hidden=True)
        empty = Post.objects.create(title="empty", body="body")
        for actor in (self.reader, self.replier):
            self.post.likes.create(user=actor)
        params = {"id": [self.post.pk, hidden.pk, empty.pk]}
        expected = {str(self.post.pk): {"count": 2, "liked": False},
                    str(empty.pk): {"count": 0, "liked": False}}
        self.assertEqual(self.client.get(url, params).json(), expected)
        self.client.force_login(self.reader)
        expected[str(self.post.pk)]["liked"] = True
        result = self.client.get(url, params)
        self.assertEqual(result.json(), expected)
        self.assertIn("no-store", result["Cache-Control"])
        self.assertEqual(self.client.get(url, {"id": [1] * 21}).status_code, 400)
        self.assertEqual(self.client.get(url, {"id": "invalid"}).status_code, 400)
        self.assertEqual(self.client.post(url, params).status_code, 405)

    def test_mypage_spirit_follows_post_likes_excluding_self_like_and_deletion(self):
        from diary.models import LikeRecord, Page
        from videos.models import PostVideo, PostVideoLike

        feed = PostVideo.objects.create(user=self.author)
        PostVideoLike.objects.create(post=feed, user=self.reader)
        diary = Page.objects.create(author=self.author, title="日記", body="本文")
        LikeRecord._base_manager.bulk_create([LikeRecord(legacy_units=None, page=diary, user=self.reader, like_count=3)])
        root = Comment.objects.create(post=self.post, author=self.author, body="親")
        endpoint = reverse("blog:toggle_post_like", args=[self.post.pk])
        viewer = Client()
        viewer.force_login(self.author)
        mypage = reverse("accounts:mypage")

        def spirit(expected):
            page = viewer.get(mypage)
            self.assertEqual(page.status_code, 200)
            self.assertEqual(page.context["blog_spirit"], expected)
            self.assertEqual(page.context["feed_spirit"], 2)
            self.assertEqual(page.context["diary_spirit"], 3)
            self.assertEqual(page.context["total_spirit"], expected + 5)

        spirit(1)
        for user in self.users:
            self.client.force_login(user)
            for _ in range(2):
                response = self.client.post(endpoint, {"liked": "true"})
                self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.post(reverse("blog:toggle_comment_like", args=[root.pk])).status_code, 200)
        spirit(3)
        self.client.post(endpoint, {"liked": "false"})
        spirit(2)
        viewer.post(reverse("blog:delete_post", args=[self.post.slug]))
        spirit(0)
        self.assertFalse(Notification.objects.filter(type="like").exists())

    def test_mypage_notification_links_to_exact_paged_reply_and_marks_read(self):
        self.client.force_login(self.reader)
        self.client.post(self.url, {"body": "通知用コメント", "video_type": "normal"})
        root = self.post.comments.get()
        notice = Notification.objects.get(recipient=self.author)
        self.assertEqual(notice.comment, root)
        self.assertEqual(self.client.post(self.url, {"body": "通知用コメント", "video_type": "normal"}).status_code, 429)
        self.assertEqual(Notification.objects.count(), 1)
        for index in range(11):
            Comment.objects.create(post=self.post, parent=root, body=str(index))
        self.client.force_login(self.replier)
        self.client.post(self.url, {"body": "通知用の返信", "parent_id": root.pk, "video_type": "normal"})
        reply_notice = Notification.objects.get(recipient=self.reader)
        for index in range(21):
            Comment.objects.create(post=self.post, body=f"新しいスレッド {index}")

        link = reverse("accounts:notification_read", args=[reply_notice.pk])
        self.assertEqual(self.client.get(link).status_code, 404)
        self.client.force_login(self.reader)
        mypage = self.client.get(reverse("accounts:mypage"))
        self.assertContains(mypage, link)
        self.assertEqual(mypage.context["notification_unread_total"], 1)
        location = f"{self.url}?comments_page=2&thread={root.pk}&replies_page=2#comment-{reply_notice.comment_id}"
        response = self.client.get(link)
        self.assertRedirects(response, location)
        self.assertContains(self.client.get(location), f'id="comment-{reply_notice.comment_id}"')
        reply_notice.refresh_from_db()
        self.assertTrue(reply_notice.is_read)
        self.assertNotContains(self.client.get(reverse("accounts:mypage")), link)

        reply_notice.comment.delete()
        self.assertRedirects(self.client.get(link), self.url)
        self.post.is_hidden = True
        self.post.save(update_fields=["is_hidden"])
        self.assertRedirects(self.client.get(link), reverse("accounts:mypage"))
        self.post.delete()
        self.assertEqual(self.client.get(link).status_code, 404)

    def test_anonymous_and_self_comment_activity_does_not_emit_notifications(self):
        self.client.post(self.url, {"body": "匿名コメント", "video_type": "normal"})
        root = self.post.comments.get()
        self.client.force_login(self.reader)
        self.client.post(self.url, {"body": "匿名への返信", "parent_id": root.pk, "video_type": "normal"})
        self.client.force_login(self.author)
        self.client.post(self.url, {"body": "自分の投稿へのコメント", "video_type": "normal"})
        self.assertFalse(Notification.objects.exists())

    def test_redis_outage_blocks_writes_and_keeps_read_access(self):
        from unittest.mock import patch

        from redis.exceptions import ConnectionError

        self.client.force_login(self.reader)
        with (
            patch("blog.abuse.cache.add", side_effect=ConnectionError("unavailable")),
            patch("accounts.context_processors.cache.get", side_effect=ConnectionError("unavailable")),
        ):
            self.assertEqual(self.client.get(self.url).status_code, 200)
            html = self.client.post(self.url, {"body": "コメント", "video_type": "normal"})
            self.assertContains(html, "現在、送信を受け付けられません", status_code=503)
            json = self.client.post(reverse("blog:toggle_post_like", args=[self.post.pk]))
            self.assertEqual(json.status_code, 503)
            self.assertEqual(json["Retry-After"], "30")
            self.assertIn("現在、送信を受け付けられません", json.json()["error"])
        self.assertFalse(self.post.comments.exists())
        self.assertFalse(self.post.likes.exists())

    def test_new_schema_accepts_legacy_inserts_without_new_optional_fields(self):
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO blog_comment "
                "(post_id, body, posted_date, video_type, live_ended, is_hidden, report_notice_level) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [self.post.pk, "親", timezone.now(), "normal", False, False, 0],
            )
            comment = self.post.comments.get()
            self.assertEqual(comment.reply_target_name, "")
            cursor.execute(
                "INSERT INTO notifications_notification "
                "(recipient_id, actor_id, post_id, verb, type, is_read, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [self.author.pk, self.reader.pk, self.post.pk, "旧通知", "comment", False, timezone.now()],
            )
            for table, target_column, target_id in (
                ("blog_report", "post_id", self.post.pk),
                ("blog_commentreport", "comment_id", comment.pk),
            ):
                cursor.execute(
                    f"INSERT INTO {table} ({target_column}, reporter_id, reason, created_at) VALUES (%s, %s, %s, %s)",
                    [target_id, self.reader.pk, "spam", timezone.now()],
                )
        notice = Notification.objects.get()
        self.assertEqual(notice.target_url, "")
        self.assertIsNone(notice.comment_id)
        self.assertEqual(Report.objects.get().details, "")
        self.assertEqual(CommentReport.objects.get().details, "")
        self.client.force_login(self.author)
        self.assertRedirects(self.client.get(reverse("accounts:notification_read", args=[notice.pk])), self.url)
