from accounts.reward_source import RewardSource
from django.db import models, transaction
from django.utils.text import slugify
from uuid import uuid4
from django.conf import settings
from django.urls import reverse
from .storage import public_video_storage


class ModeratedQuerySet(models.QuerySet):
    @transaction.atomic
    def update(self, **changes):
        if "is_hidden" not in changes:
            return super().update(**changes)
        # Bulk moderation must run the same lifecycle as the editor and admin.
        ids = list(self.select_for_update().order_by("pk").values_list("pk", flat=True))
        updated = super().update(**changes)
        from accounts.rewards import invalidate
        for obj in self.model.objects.filter(pk__in=ids, is_hidden=True).order_by("pk"):
            invalidate(obj, "非表示")
        return updated


class Post(RewardSource, models.Model):
    objects = ModeratedQuerySet.as_manager()
    VIDEO_TYPE_CHOICES = [
            ("normal", "通常動画"),
            ("live", "ライブ配信"),
        ]
    
    @property
    def is_effective_live(self):
        return (
            self.live_ended and
            (
                self.video_type == "live"
                or self.is_live_only_service()
            )
        )

    video_url = models.URLField(blank=True, null=True)
    video_file = models.FileField(upload_to="blog_videos/", storage=public_video_storage, blank=True, db_default="")
    video_type = models.CharField(
        max_length=10,
        choices=VIDEO_TYPE_CHOICES,
        default="normal",
    )

        # ライブ配信用（任意だが超おすすめ）
    live_ended = models.BooleanField(default=False)

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blog_posts",
        null=True,
        blank=True,
    )

    name = models.CharField(max_length=50, blank=True, null=True)
    title = models.CharField(max_length=255)
    slug = models.SlugField(unique=True, blank=True)
    body = models.TextField()
    posted_date = models.DateTimeField(auto_now_add=True)

    image = models.ImageField(upload_to="post_images/", null=True, blank=True)

    is_hidden = models.BooleanField(default=False)
    report_notice_level = models.IntegerField(default=0)
    first_report_notified = models.BooleanField(default=False, db_default=False)

    def is_live_only_service(self):
        if not self.video_url:
            return False

        live_services = [
            "pococha.com",
            "www.pococha.com",
            "17.live",
            "www.17.live",
            "live.nicovideo.jp",
            "www.live.nicovideo.jp",
            "nico.ms",
        ]

        return any(service in self.video_url for service in live_services)

    def save(self, *args, **kwargs):
        if not self.slug:
            limit = self._meta.get_field("slug").max_length
            suffix = uuid4().hex[:16]
            prefix = slugify(self.title)[:limit - len(suffix) - 1].rstrip("-_")
            self.slug = f"{prefix}-{suffix}" if prefix else suffix

        super().save(*args, **kwargs)

    def __str__(self):
        return self.title
    
    def get_absolute_url(self):
        return reverse("blog:post_detail", kwargs={"slug": self.slug})


# =========================
# 🖼️ Blog複数画像
# =========================
class PostImage(models.Model):

    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="images",
    )

    image = models.ImageField(
        upload_to="post_images/",
    )

    order = models.PositiveIntegerField(
        default=0,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.post.title} - {self.id}"


# =========================
# ❤️ Blogいいね
# =========================
class PostLike(RewardSource, models.Model):

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="liked_blog_posts",
    )

    post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="likes",
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    legacy_units = models.PositiveIntegerField(null=True, editable=False, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "post"],
                name="unique_blog_post_like",
            ),
        ]

        indexes = [
            models.Index(fields=["user"]),
            models.Index(fields=["post"]),
        ]

    def __str__(self):
        return f"{self.user} → {self.post}"


class Comment(RewardSource, models.Model):
    objects = ModeratedQuerySet.as_manager()
    VIDEO_TYPE_CHOICES = [
            ("normal", "通常動画"),
            ("live", "ライブ配信"),
        ]
    
    video_type = models.CharField(
        max_length=10,
        choices=VIDEO_TYPE_CHOICES,
        default="normal",
    )

    live_ended = models.BooleanField(
        default=False,
        help_text="ライブ配信が終了している場合にチェック"
    )

    def is_live_only_service(self):
        if not self.video_url:
            return False

        live_services = [
            "pococha.com",
            "www.pococha.com",
            "17.live",
            "www.17.live",
            "live.nicovideo.jp",
            "www.live.nicovideo.jp",
            "nico.ms",
        ]

        return any(service in self.video_url for service in live_services)

    post = models.ForeignKey(
        "Post",
        on_delete=models.CASCADE,
        related_name="comments"
    )

    # 表示名（自動で入る）
    name = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        verbose_name="表示名"
    )

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="comments",
    )

    body = models.TextField()

    posted_date = models.DateTimeField(
        auto_now_add=True
    )

    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="replies"
    )

    # Commentモデル
    reply_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="replied_comments"
    )

    reply_target = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="direct_replies",
    )
    reply_target_name = models.CharField(max_length=150, blank=True, db_default="")

    @property
    def reply_display_name(self):
        if self.reply_target_id:
            if self.reply_target.is_hidden:
                return "非表示のコメント"
            return self.reply_target.display_name

        if self.reply_target_name:
            return self.reply_target_name

        if self.reply_to:
            return self.reply_to.username if self.reply_to.is_active else "退会ユーザー"

        if self.parent_id:
            return self.parent.display_name

        return ""

    @property
    def display_name(self):
        if self.author:
            return self.author.username if self.author.is_active else "退会ユーザー"
        return self.name or "未ログインユーザー"

    image = models.ImageField(
        upload_to="comment_images/",
        null=True,
        blank=True
    )

    video_url = models.URLField(
        blank=True,
        null=True,
        help_text="動画URL（YouTube / TikTok / Instagram / X / Facebook）"
    )

    is_hidden = models.BooleanField(default=False)
    report_notice_level = models.IntegerField(default=0)
    first_report_notified = models.BooleanField(default=False, db_default=False)

    def save(self, *args, **kwargs):
        if self.author:
            self.name = self.author.username[:50]
        elif not self.name:
            self.name = "未ログインユーザー"
        super().save(*args, **kwargs)

    def __str__(self):
        return self.body[:20]

    @property
    def root_parent(self):
        """
        返信ツリーの最上位コメントを返す
        """
        comment = self
        while comment.parent:
            comment = comment.parent
        return comment

    class Meta:
        ordering = ["posted_date"]


class Report(models.Model):
    
    REPORT_REASON_CHOICES = [
        ("sexual", "卑猥な内容"),
        ("violent", "暴力・グロ"),
        ("harassment", "嫌がらせ"),
        ("spam", "スパム"),
        ("other", "その他"),
    ]

    post = models.ForeignKey("Post", on_delete=models.CASCADE, related_name="reports")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    reason = models.CharField(max_length=20, choices=REPORT_REASON_CHOICES)
    details = models.CharField(max_length=500, blank=True, db_default="")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.post} - {self.reason}"
    
    class Meta:
        unique_together = ("post", "reporter")  # 同じ人が何度も通報できない
    

class CommentReport(models.Model):
    REPORT_REASON_CHOICES = [
        ("sexual", "卑猥な内容"),
        ("violent", "暴力・グロ"),
        ("harassment", "嫌がらせ"),
        ("spam", "スパム"),
        ("other", "その他"),
    ]

    comment = models.ForeignKey("Comment", on_delete=models.CASCADE, related_name="reports")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    reason = models.CharField(max_length=20, choices=REPORT_REASON_CHOICES)
    details = models.CharField(max_length=500, blank=True, db_default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("comment", "reporter")  # 同じ人が何度も通報できない

class CommentLike(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name="likes")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "comment"], name="unique_blog_comment_like"),
        ]


class PrivatePost(models.Model):
    """Owner-only collection entries, isolated from all public Post relations."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=255)
    body = models.TextField(blank=True)
    video_url = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["owner", "-created_at", "-id"])]

    def get_absolute_url(self):
        return reverse("blog:private_detail", args=[self.pk])


class PrivateImage(models.Model):
    post = models.ForeignKey(PrivatePost, related_name="images", on_delete=models.CASCADE)
    content_type = models.CharField(max_length=20)
    size = models.PositiveIntegerField()
    data = models.BinaryField(editable=False)
    thumbnail = models.BinaryField(editable=False)

class PrivateVideo(models.Model):
    post = models.OneToOneField(PrivatePost, related_name="video", on_delete=models.CASCADE)
    size = models.PositiveIntegerField()
    data = models.BinaryField(editable=False)
