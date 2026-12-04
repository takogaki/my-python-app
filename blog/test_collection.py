from io import BytesIO
from struct import pack
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import Profile
from accounts.spirit import received_spirit
from notifications.models import Notification

from .models import Comment, Post, PrivatePost, PrivateVideo
from .templatetags.blog_media import blog_image_srcset
from .tests import IsolatedBlogTestCase


def photo(size=(48, 24)):
    output = BytesIO()
    Image.new("RGB", size, "blue").save(output, "PNG")
    return SimpleUploadedFile("test.png", output.getvalue(), "image/png")


def video():
    # Minimal MP4 box fixture for storage and HTTP range handling.
    data = pack(">I4s8s", 16, b"ftyp", b"isom0000")
    data += pack(">I4s4s", 12, b"moov", b"0000") + pack(">I4s4s", 12, b"mdat", b"0000")
    return SimpleUploadedFile("test.mp4", data, "video/mp4")


class CollectionTests(IsolatedBlogTestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user(username="collection-owner", is_active=True, agreed_terms_at=timezone.now())
        cls.other = users.create_user(username="collection-other", is_active=True, agreed_terms_at=timezone.now())
        for user in (cls.owner, cls.other):
            Profile.objects.update_or_create(user=user, defaults={"profile_image": "profiles/test.png"})

    def setUp(self):
        super().setUp()
        self.client.force_login(self.owner)
        self.frontpage = reverse("blog:frontpage")

    def create_entry(self, **data):
        response = self.client.post(self.frontpage, {"visibility": "private", **data})
        self.assertEqual(response.status_code, 302, response.context["form"].errors if response.context and "form" in response.context else None)
        return PrivatePost.objects.get()

    def test_private_images_never_reach_public_storage_or_queries(self):
        with patch("blog.views._save_post_with_images") as public_upload:
            entry = self.create_entry(title="限定コレクション", images=[photo(), photo((24, 48))])
        public_upload.assert_not_called()
        self.assertFalse(Post.objects.exists())
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(received_spirit(self.owner), (0, 0, 0))
        self.assertNotContains(self.client.get(self.frontpage), entry.title)
        self.assertContains(self.client.get(reverse("accounts:mypage") + "?tab=private"), entry.title)
        detail = self.client.get(entry.get_absolute_url())
        self.assertContains(detail, entry.title)
        self.assertNotContains(detail, "data-share-url")
        self.assertIn("no-store", detail.headers["Cache-Control"])
        self.assertEqual(detail.headers["Referrer-Policy"], "no-referrer")
        image = reverse("blog:private_image", args=[entry.images.first().pk])
        self.assertContains(self.client.get(detail.request["PATH_INFO"]), image)
        original = self.client.get(image)
        self.assertTrue(original.content.startswith(b"\x89PNG"))
        self.assertIn("no-store", original.headers["Cache-Control"])
        self.assertEqual(self.client.get(image + "?thumbnail=1").headers["Content-Type"], "image/webp")

        other = Client()
        for sign_in in (False, True):
            if sign_in:
                other.force_login(self.other)
            for url in (image, image + "?thumbnail=1", entry.get_absolute_url(),
                        reverse("blog:private_edit", args=[entry.pk]), reverse("blog:private_publish", args=[entry.pk])):
                self.assertEqual(other.get(url).status_code, 404)
            self.assertEqual(other.post(reverse("blog:private_delete", args=[entry.pk])).status_code, 404)
            self.assertEqual(other.post(reverse("blog:private_publish", args=[entry.pk]), {"confirm": "publish"}).status_code, 404)
        public_profile = other.get(reverse("accounts:user_detail", args=[self.owner.username]))
        self.assertNotContains(public_profile, "?tab=private")
        self.assertNotContains(public_profile, entry.title)

    def test_private_choice_requires_login_and_media(self):
        self.assertNotContains(self.client.get(self.frontpage), 'name="video_type"')
        self.assertContains(self.client.post(self.frontpage, {"title": "文", "body": "本文", "visibility": "private"}), "画像または動画URL")
        self.assertContains(self.client.post(self.frontpage, {"visibility": "private", "video_url": "https://youtube.com.attacker.example/v"}), "対応する動画サービス")
        self.assertContains(self.client.post(self.frontpage, {"title": "ライブ", "body": "本文", "video_type": "live"}), "ライブ配信として投稿することはできません")
        self.client.logout()
        self.assertContains(self.client.post(self.frontpage, {"visibility": "private", "images": photo()}), "ログインが必要")
        self.assertFalse(PrivatePost.objects.exists())
        self.assertFalse(Post.objects.exists())

    def test_edit_and_explicit_publication(self):
        entry = self.create_entry(video_url="https://www.youtube.com/watch?v=test", body="非公開メモ")
        edit = reverse("blog:private_edit", args=[entry.pk])
        self.assertRedirects(self.client.post(edit, {
            "title": "変更後", "body": "メモ", "video_url": entry.video_url, "owner": self.other.pk,
        }), entry.get_absolute_url())
        entry.refresh_from_db()
        self.assertEqual(entry.owner_id, self.owner.pk)
        self.assertEqual(entry.title, "変更後")
        self.assertContains(self.client.get(entry.get_absolute_url()), "YouTube 動画")
        publish = reverse("blog:private_publish", args=[entry.pk])
        self.assertContains(self.client.get(publish), "全体に公開しますか")
        self.assertEqual(self.client.post(publish).status_code, 200)
        self.assertFalse(Post.objects.exists())
        response = self.client.post(publish, {"confirm": "publish"})
        public = Post.objects.get()
        self.assertRedirects(response, public.get_absolute_url())
        self.assertEqual(public.author, self.owner)
        self.assertEqual(public.video_type, "normal")
        self.assertFalse(PrivatePost.objects.exists())
        self.assertEqual(self.client.post(publish, {"confirm": "publish"}).status_code, 404)
        self.assertEqual(received_spirit(self.owner), (0, 0, 0))

    def test_private_video_range_and_delete(self):
        entry = PrivatePost.objects.create(owner=self.owner, title="保存済み動画")
        existing = video()
        PrivateVideo.objects.create(post=entry, data=existing.read(), size=existing.size)
        path = reverse("blog:private_video", args=[entry.pk])
        self.assertContains(self.client.get(entry.get_absolute_url()), path)
        partial = self.client.get(path, HTTP_RANGE="bytes=4-7")
        self.assertEqual(partial.status_code, 206)
        self.assertEqual(partial.content, b"ftyp")
        self.assertEqual(self.client.get(path, HTTP_RANGE="bytes=999-").status_code, 416)
        self.assertEqual(Client().get(path).status_code, 404)
        self.assertEqual(self.client.post(reverse("blog:private_delete", args=[entry.pk])).status_code, 302)
        self.assertEqual(self.client.get(path).status_code, 404)

    @override_settings(BLOG_PRIVATE_MEDIA_QUOTA_BYTES=1)
    def test_quota_and_invalid_video_are_rejected(self):
        self.assertContains(self.client.post(self.frontpage, {"visibility": "private", "images": photo()}), "保存容量を超えています")
        self.assertFalse(PrivatePost.objects.exists())

    def test_new_video_file_is_rejected_in_public_private_comments_and_edit(self):
        page = self.client.get(self.frontpage)
        self.assertNotContains(page, 'name="video_type"')
        self.assertNotContains(page, 'name="video_file"')
        for visibility in ("public", "private"):
            response = self.client.post(self.frontpage, {
                "visibility": visibility, "video_file": video(), "body": "本文",
                "video_url": "https://www.youtube.com/watch?v=test",
            })
            self.assertContains(response, "動画ファイルはアップロードできません")
        self.assertFalse(Post.objects.exists())
        self.assertFalse(PrivatePost.objects.exists())

        public = Post.objects.create(author=self.owner, title="公開", body="本文")
        entry = self.create_entry(video_url="https://www.youtube.com/watch?v=test")
        for path, data in (
            (public.get_absolute_url(), {"body": "コメント", "video_file": video()}),
            (reverse("blog:private_edit", args=[entry.pk]), {
                "title": "変更後", "video_url": entry.video_url, "video_file": video(),
            }),
        ):
            self.assertContains(self.client.post(path, data), "動画ファイルはアップロードできません")
        entry.refresh_from_db()
        self.assertEqual(entry.title, "動画の投稿")
        self.assertFalse(public.comments.exists())

    def test_saved_public_video_can_still_play(self):
        with TemporaryDirectory() as root:
            storage = FileSystemStorage(location=root, base_url="/media/")
            field = Post._meta.get_field("video_file")
            with patch.object(field, "storage", storage):
                entry = Post.objects.create(author=self.owner, title="保存済み", body="本文", video_file=video())
                self.assertTrue(storage.exists(entry.video_file.name))
                self.assertContains(self.client.get(entry.get_absolute_url()), entry.video_file.url)

    def test_cloudinary_variants_preserve_original_url_and_skip_protected_sources(self):
        src = "https://res.cloudinary.com/demo/image/upload/v123/foo/bar.jpg"
        variants = blog_image_srcset(src)
        self.assertIn("c_limit,w_480/f_auto/q_auto/v123/foo/bar.jpg 480w", variants)
        self.assertIn("1600w", variants)
        self.assertEqual(blog_image_srcset(src.replace("/upload/", "/authenticated/")), "")
        self.assertEqual(blog_image_srcset(src.replace("/v123/", "/s--sig--/v123/")), "")
        self.assertEqual(blog_image_srcset("/media/test.png"), "")


@override_settings(ADMINS=[("Admin", "moderation@example.invalid")], SERVER_EMAIL="test@example.invalid")
class FirstReportMailTests(IsolatedBlogTestCase):
    def setUp(self):
        super().setUp()
        self.reporter = get_user_model().objects.create_user(username="new-reporter", is_active=True, agreed_terms_at=timezone.now())
        Profile.objects.update_or_create(user=self.reporter, defaults={"profile_image": "profiles/test.png"})
        self.client.force_login(self.reporter)
        self.post = Post.objects.create(title="通報対象", body="確認")
        self.comment = Comment.objects.create(post=self.post, body="コメント")
        self.reply = Comment.objects.create(post=self.post, parent=self.comment, body="返信")

    def test_first_report_notifies_once_per_target_after_commit(self):
        for index, (target, route, label) in enumerate((
            (self.post, "post", "投稿"), (self.comment, "comment", "コメント"), (self.reply, "comment", "返信"),
        ), start=1):
            url = reverse(f"blog:report_{route}", args=[target.pk])
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(url, {"stage": "preview", "reason": "spam"})
                self.client.post(url, {"reason": "spam", "details": "確認"})
                self.client.post(url, {"reason": "spam"})
            self.assertEqual(len(mail.outbox), index)
            self.assertEqual(mail.outbox[-1].to, ["moderation@example.invalid"])
            self.assertIn(f"通報対象: {label}", mail.outbox[-1].body)
            self.assertIn("現在の通報件数: 1", mail.outbox[-1].body)
            self.assertIn(reverse(f"admin:blog_{route}_change", args=[target.pk]), mail.outbox[-1].body)
            self.assertNotIn(self.reporter.username, mail.outbox[-1].body)
            self.assertEqual(target.reports.count(), 1)

    def test_email_error_keeps_report_and_does_not_retry_duplicate(self):
        url = reverse("blog:report_post", args=[self.post.pk])
        with patch("blog.views.mail_admins", side_effect=OSError) as send:
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(url, {"reason": "spam"})
                self.client.post(url, {"reason": "spam"})
        send.assert_called_once()
        self.assertEqual(self.post.reports.count(), 1)
