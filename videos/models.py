from accounts.reward_source import RewardSource
from django.conf import settings
from django.db import models
from cloudinary.models import CloudinaryField


# =========================
# 🎬 投稿（動画・画像統合）
# =========================
class PostVideo(RewardSource):

    MEDIA_TYPE_CHOICES = [
        ("video", "動画"),
        ("image", "画像"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="post_videos"
    )

    media_type = models.CharField(
        max_length=10,
        choices=MEDIA_TYPE_CHOICES
    )

    # 🔥 分離
    image = CloudinaryField(
        "image",
        blank=True,
        null=True
    )

    video = models.FileField(
        upload_to="videos/",
        blank=True,
        null=True
    )

    caption = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    views_count = models.PositiveIntegerField(default=0)
    likes_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["-created_at"]),
            models.Index(fields=["user"]),
        ]

    def __str__(self):
        return f"{self.user} - {self.id}"

    def like_count(self):
        return self.likes_count  # 🔥 DBカラム使う

    def comment_count(self):
        return self.comments.count()
    

from .recruit_publication import MEETING_RELEASE_CHOICES, MEETING_WITHOUT_END_DURATION

class PostVideoImage(models.Model):
    post = models.ForeignKey(
        PostVideo,
        on_delete=models.CASCADE,
        related_name="images"
    )

    image = CloudinaryField(
        "image"
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.post.id} - {self.id}"


# =========================
# ❤️ いいね（完全版）
# =========================
class PostVideoLike(RewardSource):

    # 🔐 ログインユーザー
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="liked_videos"
    )

    # 👤 未ログイン識別子
    guest_id = models.CharField(
        max_length=64,
        null=True,
        blank=True
    )

    post = models.ForeignKey(
        PostVideo,
        on_delete=models.CASCADE,
        related_name="likes"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    legacy_units = models.PositiveIntegerField(null=True, editable=False, default=0)

    class Meta:
        indexes = [
            models.Index(fields=["user"]),
            models.Index(fields=["guest_id"]),
            models.Index(fields=["post"]),
        ]

        # 🔥 制約（どちらか一方で一意）
        constraints = [
            models.UniqueConstraint(
                fields=["user", "post"],
                name="unique_user_like",
                condition=models.Q(user__isnull=False)
            ),
            models.UniqueConstraint(
                fields=["guest_id", "post"],
                name="unique_guest_like",
                condition=models.Q(guest_id__isnull=False)
            ),
        ]

    def __str__(self):
        return f"{self.user or self.guest_id} ❤️ {self.post.id}"


# =========================
# 💬 コメント
# =========================
class PostVideoComment(RewardSource):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE
    )

    post = models.ForeignKey(
        PostVideo,
        on_delete=models.CASCADE,
        related_name="comments"
    )

    text = models.TextField()

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["post"]),
        ]

    def __str__(self):
        return f"{self.user} - {self.post.id}"


# =========================
# 🔖 保存
# =========================
class PostVideoSave(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="saved_post_videos"
    )

    post = models.ForeignKey(
        PostVideo,
        on_delete=models.CASCADE,
        related_name="saved_by"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "post")

    def __str__(self):
        return f"{self.user} 🔖 {self.post.id}"
    
# =========================
# 🤝 募集
# =========================
from .recruit_publication import MEETING_RELEASE_CHOICES, MEETING_WITHOUT_END_DURATION


class Recruit(models.Model):

    from .recruit_categories import CATEGORY_CHOICES, SUBCATEGORY_CHOICES

    FORMAT_CHOICES = [("in_person", "対面開催"), ("online", "オンライン開催"), ("undecided", "開催形式未定")]
    BUDGET_CHOICES = [("", "予算未登録"), ("undecided", "予算未定"), ("fixed", "金額指定（0円は無料）")]

    subcategory = models.CharField(max_length=24, choices=SUBCATEGORY_CHOICES, blank=True, default="", db_default="")
    event_format = models.CharField(max_length=12, choices=FORMAT_CHOICES, blank=True, default="", db_default="")
    host_attends = models.BooleanField(null=True, blank=True)
    budget_state = models.CharField(max_length=10, choices=BUDGET_CHOICES, blank=True, default="", db_default="")
    budget_yen = models.PositiveIntegerField(null=True, blank=True)
    verified_only = models.BooleanField(default=False, db_default=False)

    @property
    def event_capacity(self):
        return self.max_people + self.host_attends if self.host_attends is not None else None

    @property
    def event_confirmed(self):
        return self.approved_count + self.host_attends if self.host_attends is not None else None

    STATUS_CHOICES = [
        ("open", "募集中"),
        ("full", "満員"),
        ("closed", "終了"),
        ("cancel", "中止"),
    ]

    GENDER_CHOICES = [
        ("all", "誰でも"),
        ("male", "男性のみ"),
        ("female", "女性のみ"),
        ("other", "その他"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recruits"
    )

    # 募集カテゴリ
    category = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES
    )

    # タイトル
    title = models.CharField(
        max_length=100
    )

    # 詳細
    description = models.TextField(
        blank=True
    )

    # 開催場所
    place = models.CharField(
        max_length=100,
        blank=True
    )

    # 都道府県
    prefecture = models.CharField(
        max_length=30,
        blank=True
    )

    # 開始時間
    start_time = models.DateTimeField(
        null=True,
        blank=True
    )

    # 終了時間
    end_time = models.DateTimeField(
        null=True,
        blank=True
    )

    # 募集終了期限
    expires_at = models.DateTimeField(
        null=True,
        blank=True
    )

    # 最大人数
    max_people = models.PositiveIntegerField(
        default=2
    )

    # 対象性別
    target_gender = models.CharField(
        max_length=20,
        choices=GENDER_CHOICES,
        default="all"
    )

    requires_verification = models.BooleanField(default=False)

    # 業界（例：建設業、看護師など）
    industry = models.CharField(
        max_length=50,
        blank=True
    )


    # =========================
    # 募集条件：職業・趣味
    # =========================

    # 職業の大分類（例：建築・建設）
    required_job_categories = models.ManyToManyField(
        "accounts.JobCategory",
        blank=True,
        related_name="recruit_requirements",
        verbose_name="募集対象の職業大分類",
    )

    # 個別の職業（例：施工管理・大工）
    required_jobs = models.ManyToManyField(
        "accounts.Job",
        blank=True,
        related_name="recruit_requirements",
        verbose_name="募集対象の職業",
    )

    # 趣味・タグ（既存のTagモデルを利用）
    required_tags = models.ManyToManyField(
        "accounts.Tag",
        blank=True,
        related_name="recruit_requirements",
        verbose_name="募集条件の趣味・タグ",
    )


    preferred_tags = models.ManyToManyField(
        "accounts.Tag", blank=True, related_name="preferred_recruits"
    )
    preferred_job_categories = models.ManyToManyField(
        "accounts.JobCategory", blank=True, related_name="preferred_recruits"
    )

    # 募集状態
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="open"
    )

    # 公開中か
    is_active = models.BooleanField(
        default=True
    )

    is_moderated = models.BooleanField(default=False)

    # 中止時に応募者を保持したか
    cancel_keep_participants = models.BooleanField(
        default=False
    )

    # 作成日時・更新日時
    created_at = models.DateTimeField(
        auto_now_add=True
    )

    # 更新日時
    updated_at = models.DateTimeField(
        auto_now=True
    )

    # 画像（任意）
    image = models.ImageField(
        upload_to="recruits/",
        blank=True,
        null=True
    )

    latitude = models.FloatField(
        null=True,
        blank=True,
        verbose_name="募集地点緯度"
    )

    longitude = models.FloatField(
        null=True,
        blank=True,
        verbose_name="募集地点経度"
    )

    creation_token = models.UUIDField(null=True, blank=True, editable=False)
    municipality = models.CharField(max_length=6, blank=True, db_index=True)
    required_residence_prefecture = models.CharField(max_length=30, blank=True)
    required_residence_municipality = models.CharField(max_length=6, blank=True)
    required_age_bands = models.PositiveSmallIntegerField(default=0)
    audience_mode = models.CharField(max_length=9, default="legacy")
    audience_industries = models.ManyToManyField("accounts.JobCategory", blank=True, related_name="+")
    audience_drinking = models.PositiveSmallIntegerField(default=0)
    audience_smoking = models.PositiveSmallIntegerField(default=0)
    audience_profile_purpose = models.PositiveSmallIntegerField(default=0)


    @property
    def public_municipality(self):
        from .recruit_areas import municipality_label
        return municipality_label(self.municipality, self.public_area)

    online_join_details = models.TextField(max_length=500, blank=True, default="", db_default="")

    meeting_release = models.CharField(max_length=8, choices=MEETING_RELEASE_CHOICES, default="manual")
    meeting_published = models.BooleanField(default=False)
    meeting_paused = models.BooleanField(default=False)
    meeting_notification_sent = models.BooleanField(default=False)

    @property
    def lifecycle_display(self):
        from django.utils import timezone
        now = timezone.now()
        if self.is_moderated:
            return "管理者による非公開"
        if self.status == "cancel":
            return "開催中止"
        if self.deadline_passed(now):
            return "開催終了"
        if self.start_time and self.start_time <= now:
            return "開催中"
        if self.status == "closed" or (self.expires_at and self.expires_at <= now) or (self.start_time and self.start_time <= now):
            return "募集終了"
        return self.get_status_display()

    def deadline_passed(self, now):
        cutoff = self.end_time or (self.start_time and self.start_time + MEETING_WITHOUT_END_DURATION)
        return cutoff is not None and cutoff <= now

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.subcategory and not self.subcategory.startswith(self.category + "-"):
            raise ValidationError({"subcategory": "大カテゴリーに対応する小カテゴリーを選んでください。"})
        if (self.budget_state == "fixed") != (self.budget_yen is not None):
            raise ValidationError({"budget_yen": "金額指定を選んだ場合だけ参加費を入力してください。"})
        if self.verified_only and self.user_id and not self.user.is_verified:
            raise ValidationError({"verified_only": "本人確認済みの募集主だけが設定できます。"})

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(budget_state="fixed", budget_yen__isnull=False)
                | models.Q(budget_state__in=("", "undecided"), budget_yen__isnull=True),
                name="recruit_valid_budget",
            ),
            models.UniqueConstraint(fields=["user", "creation_token"], name="unique_recruit_creation_token"),
        ]
        indexes = [
            models.Index(fields=["is_moderated", "is_active", "status", "-created_at"], name="recruit_discovery_idx"),
            models.Index(fields=["is_moderated", "is_active", "start_time"], name="recruit_upcoming_idx"),
        ]

    def __str__(self):
        return f"{self.user} - {self.title}"


    @property
    def public_area(self):
        from .recruit_access import PREFECTURES

        return self.prefecture if self.prefecture in PREFECTURES else ""

    @property
    def approved_count(self):
        if hasattr(self, "approved_total"):
            return self.approved_total
        return self.participants.filter(
            status="approved"
        ).count()


    @property
    def pending_count(self):
        return self.participants.filter(
            status="pending"
        ).count()


    @property
    def remaining_count(self):
        return max(
            self.max_people - self.approved_count,
            0
        )
            

# =========================
# 🙋 募集参加者
# =========================
class RecruitParticipant(models.Model):

    STATUS_CHOICES = [
        ("pending", "承認待ち"),
        ("approved", "参加確定"),
        ("rejected", "拒否"),
        ("cancelled", "キャンセル"),
    ]

    recruit = models.ForeignKey(
        Recruit,
        on_delete=models.CASCADE,
        related_name="participants"
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="joined_recruits"
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending"
    )

    message = models.CharField(
        max_length=200,
        blank=True
    )

    attendance_confirmed = models.BooleanField(default=False)
    reminder_sent_for = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["recruit", "user"],
                name="unique_recruit_participant"
            )
        ]

    def __str__(self):
        return f"{self.user} → {self.recruit.title} ({self.status})"


# =========================
# 💬 募集チャットルーム
# =========================
class RecruitChatRoom(models.Model):

    recruit = models.OneToOneField(
        Recruit,
        on_delete=models.CASCADE,
        related_name="chat_room"
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return f"Chat: {self.recruit.title}"


# =========================
# 💬 募集チャットメッセージ
# =========================
class RecruitChatMessage(models.Model):

    room = models.ForeignKey(
        RecruitChatRoom,
        on_delete=models.CASCADE,
        related_name="messages"
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recruit_chat_messages"
    )

    text = models.TextField()

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(
                fields=["room", "created_at"]
            ),
        ]

    def __str__(self):
        return f"{self.user.username}: {self.text[:30]}"
    
class RecruitChatRead(models.Model):

    room = models.ForeignKey(
        RecruitChatRoom,
        on_delete=models.CASCADE,
        related_name="read_states",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recruit_chat_read_states",
    )

    last_read_message = models.ForeignKey(
        RecruitChatMessage,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["room", "user"],
                name="unique_recruit_chat_read_state",
            )
        ]

    def __str__(self):
        return (
            f"{self.user.username} - "
            f"{self.room.recruit.title}"
        )

class RecruitBlock(models.Model):
    blocker = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    blocked = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["blocker", "blocked"], name="unique_recruit_block"),
        ]


class RecruitReport(models.Model):
    REASONS = [
        ("spam", "スパム・勧誘"),
        ("fraud", "詐欺・不審なリンク"),
        ("harassment", "迷惑行為・嫌がらせ"),
        ("privacy", "集合場所・個人情報の公開"),
        ("other", "その他"),
    ]

    recruit = models.ForeignKey(Recruit, on_delete=models.CASCADE)
    chat_message = models.ForeignKey(
        RecruitChatMessage, on_delete=models.CASCADE, null=True, blank=True
    )
    applicant = models.ForeignKey(
        RecruitParticipant, on_delete=models.CASCADE, null=True, blank=True
    )
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    reason = models.CharField(max_length=20, choices=REASONS)
    detail = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["recruit", "reporter"],
                condition=models.Q(chat_message__isnull=True, applicant__isnull=True),
                name="unique_recruit_report",
            ),
            models.UniqueConstraint(fields=["chat_message", "reporter"], name="unique_recruit_chat_report"),
            models.UniqueConstraint(fields=["applicant", "reporter"], name="unique_recruit_applicant_report"),
        ]


class RecruitFavorite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    recruit = models.ForeignKey(Recruit, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "recruit"], name="unique_recruit_favorite"),
        ]


class RecruitPreference(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    mute_notifications = models.BooleanField(default=False)
    residence_prefecture = models.CharField(max_length=30, blank=True)
    residence_matching = models.BooleanField(default=True)
    residence_municipality = models.CharField(max_length=6, blank=True)
    restricted = models.BooleanField(default=False)


class RecruitWaitlist(models.Model):
    recruit = models.ForeignKey(Recruit, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    notified = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["recruit", "user"], name="unique_recruit_waitlist"),
        ]
