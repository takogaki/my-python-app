from django.utils import timezone
from django.contrib.auth.models import AbstractUser
from django.db import models
import uuid
from django.conf import settings
from django.templatetags.static import static
from blog.models import Post

from diary.models import Page, LikeRecord, GuestLikeRecord
from videos.models import PostVideo, PostVideoLike
from blog.models import Post, PostLike


# =========================
# 👤 ユーザー
# =========================
from django.contrib.auth.models import UserManager
from django.db import transaction
from .reward_source import coordinate_rewards


class WithdrawalQuerySet(models.QuerySet):
    @transaction.atomic
    def delete(self):
        coordinate_rewards(deleting_user=True)
        return super().delete()


class AccountManager(UserManager.from_queryset(WithdrawalQuerySet)):
    pass


class CustomUser(AbstractUser):
    objects = AccountManager()

    @transaction.atomic
    def delete(self, *args, **kwargs):
        coordinate_rewards(deleting_user=True)
        return super().delete(*args, **kwargs)


    HOME_CHOICES = [
        ("feed", "フィード"),
        ("messages", "メッセージ"),
        ("index", "ホーム"),
        ("mypage", "マイページ"),
        ("frontpage", "掲示板"),
        ("roomlist", "ビデオチャット"),
    ]

    # ユーザーが自分で選ぶ
    home_screen = models.CharField(
        max_length=20,
        choices=HOME_CHOICES,
        default="feed"
    )

    # 自動最適化を使うか
    auto_home_screen = models.BooleanField(default=False)

    GENDER_CHOICES = [
        ('M', '男性'),
        ('F', '女性'),
        ('O', 'その他'),
    ]

    birth_date = models.DateField(blank=True, null=True)
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES, blank=True, null=True)

    is_active = models.BooleanField(default=False)

    activation_token = models.UUIDField(
        default=uuid.uuid4,
        editable=False,
        null=True,
        blank=True
    )

    is_supporter = models.BooleanField(default=False)

    agreed_terms_at = models.DateTimeField(null=True, blank=True)
    terms_version = models.CharField(max_length=10, default="1.0")

    # 🔥 認証状態（これを基準にする）
    verification_status = models.CharField(
        max_length=20,
        choices=[
            ("unverified", "未確認"),
            ("pending", "確認中"),
            ("verified", "確認済み"),
            ("failed", "失敗"),
        ],
        default="unverified",
        db_index=True
    )

    verification_attempts = models.IntegerField(default=0)

    verified_at = models.DateTimeField(null=True, blank=True)

    received_likes_count = models.IntegerField(default=0)

    # =========================
    # 🔥 共通プロパティ（最重要）
    # =========================
    @property
    def is_verified(self):
        return self.verification_status == "verified"

    # =========================
    # 年齢
    # =========================
    def get_age(self):
        if not self.birth_date:
            return None
        today = timezone.localdate()
        age = today.year - self.birth_date.year
        if (today.month, today.day) < (self.birth_date.month, self.birth_date.day):
            age -= 1
        return age

    @property
    def profile_age_band(self):
        age = self.get_age()
        return f"{age // 10 * 10}代" if age is not None and age >= 0 else ""

    @property
    def public_age_band(self):
        profile = getattr(self, "profile", None)
        return self.profile_age_band if profile and profile.show_age else ""

    @property
    def public_gender(self):
        profile = getattr(self, "profile", None)
        return dict(self.GENDER_CHOICES).get(self.gender, "") if profile and profile.show_gender else ""

    # =========================
    # プロフ画像（統一）
    # =========================
    def get_profile_image(self):
        if hasattr(self, "profile") and self.profile.profile_image:
            return self.profile.profile_image.url
        return static("accounts/img/default_avatar.png")

    def __str__(self):
        return self.username
    
# ========================
# 👣 ユーザーログ
# =========================
class UserPageLog(models.Model):
    user = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE
    )

    page_name = models.CharField(max_length=30)

    viewed_at = models.DateTimeField(auto_now_add=True)

# =========================
# 🏷 タグ
# =========================
class TagCategory(models.Model):
    is_active = models.BooleanField(default=True, verbose_name="有効")
    name = models.CharField(max_length=50)
    order = models.IntegerField(default=0)

    class Meta:
        ordering = ("order", "pk")
        constraints = [models.UniqueConstraint(
            models.functions.Lower(models.functions.Trim("name")),
            condition=models.Q(is_active=True), name="accounts_tagcategory_active_name_unique",
        )]

    def __str__(self):
        return self.name


class Tag(models.Model):
    is_active = models.BooleanField(default=True, verbose_name="有効")
    name = models.CharField(max_length=50)
    category = models.ForeignKey(
        TagCategory,
        on_delete=models.CASCADE,
        related_name="tags"
    )

    order = models.PositiveIntegerField(default=0, verbose_name="表示順")

    class Meta:
        ordering = ("order", "pk")
        constraints = [models.UniqueConstraint(
            models.functions.Lower(models.functions.Trim("name")), models.F("category"),
            condition=models.Q(is_active=True), name="accounts_tag_active_name_unique",
        )]

    def __str__(self):
        return self.name
    

# =========================
# 💼 職業
# =========================
class JobCategory(models.Model):
    is_active = models.BooleanField(default=True, verbose_name="有効")

    name = models.CharField(
        max_length=50,
        verbose_name="職業大枠"
    )

    order = models.PositiveIntegerField(
        default=0,
        verbose_name="表示順"
    )

    class Meta:
        constraints = [models.UniqueConstraint(
            models.functions.Lower(models.functions.Trim("name")),
            condition=models.Q(is_active=True), name="accounts_jobcategory_active_name_unique",
        )]
        ordering = ["order", "id"]
        verbose_name = "職業カテゴリ"
        verbose_name_plural = "職業カテゴリ"

    def __str__(self):
        return self.name


class Job(models.Model):
    is_active = models.BooleanField(default=True, verbose_name="有効")

    category = models.ForeignKey(
        JobCategory,
        on_delete=models.CASCADE,
        related_name="jobs",
        verbose_name="職業カテゴリ"
    )

    name = models.CharField(
        max_length=50,
        verbose_name="職業"
    )

    order = models.PositiveIntegerField(
        default=0,
        verbose_name="表示順"
    )

    class Meta:
        constraints = [models.UniqueConstraint(
            models.functions.Lower(models.functions.Trim("name")), models.F("category"),
            condition=models.Q(is_active=True), name="accounts_job_active_name_unique",
        )]
        ordering = ["order", "id"]
        verbose_name = "職業"
        verbose_name_plural = "職業"

    def __str__(self):
        return f"{self.category.name} - {self.name}"


class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile"
    )

    profile_image = models.ImageField(upload_to="profiles/", blank=True, null=True)
    warning_mail_sent = models.BooleanField(default=False)

    warning_sent_at = models.DateTimeField(
        null=True,
        blank=True
    )

    tags = models.ManyToManyField("Tag", blank=True)

    bio = models.TextField(blank=True)

    drinking = models.CharField(max_length=20, blank=True)
    smoking = models.CharField(max_length=20, blank=True)

    job = models.ForeignKey(
        "Job",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="profiles",
        verbose_name="職業"
    )
    
    income = models.CharField(max_length=50, blank=True)
    industry = models.ForeignKey(JobCategory, on_delete=models.SET_NULL, null=True, blank=True)
    purpose = models.CharField(max_length=20, blank=True)
    declined_fields = models.JSONField(default=list, blank=True)
    show_bio = models.BooleanField(default=False)
    show_age = models.BooleanField(default=False, db_column="show_demographics")
    show_gender = models.BooleanField(default=False)
    show_job = models.BooleanField(default=False)
    show_industry = models.BooleanField(default=False)
    show_drinking = models.BooleanField(default=False)
    show_smoking = models.BooleanField(default=False)
    show_income = models.BooleanField(default=False)
    show_purpose = models.BooleanField(default=False)
    show_tags = models.BooleanField(default=True)
    show_region = models.BooleanField(default=False)
    allow_matching = models.BooleanField(default=False)

    def __str__(self):
        return self.user.username


class ProfileTag(models.Model):
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="profile_tags")
    tag = models.ForeignKey("Tag", on_delete=models.CASCADE)

    LEVEL_CHOICES = [
        (1, "少し"),
        (2, "普通"),
        (3, "かなり"),
    ]

    level = models.IntegerField(choices=LEVEL_CHOICES, default=2)

    class Meta:
        unique_together = ("profile", "tag")


# =========================
# 🔥 KYC
# =========================
class KYCSubmission(models.Model):

    STATUS_CHOICES = [
        ("pending", "確認中"),
        ("approved", "承認"),
        ("rejected", "却下"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="kyc"
    )

    id_image = models.ImageField(upload_to="kyc/id/")
    selfie_image = models.ImageField(upload_to="kyc/selfie/")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending", db_index=True)

    rejection_reason = models.TextField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user} - {self.status}"


class VerificationLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    status = models.CharField(max_length=50)
    created_at = models.DateTimeField(auto_now_add=True)


# =========================
# ❤️ LIKE
# =========================
class UserLike(models.Model):
    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="given_likes",
        on_delete=models.CASCADE
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="received_likes",
        on_delete=models.CASCADE
    )

    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        unique_together = ("from_user", "to_user")
        indexes = [
            models.Index(fields=["from_user"]),
            models.Index(fields=["to_user"]),
        ]

    def __str__(self):
        return f"{self.from_user} → {self.to_user}"

    def is_match(self):
        return UserLike.objects.filter(
            from_user=self.to_user,
            to_user=self.from_user
        ).exists()


# =========================
# 💕 マッチ
# =========================
class Match(models.Model):
    user1 = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="matches_as_user1")
    user2 = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="matches_as_user2")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user1", "user2")

    def __str__(self):
        return f"{self.user1} ❤️ {self.user2}"

    def get_partner(self, user):
        return self.user2 if self.user1 == user else self.user1


# =========================
# 👣 足跡
# =========================
class Footprint(models.Model):
    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="footprints_sent",
        on_delete=models.CASCADE
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="footprints_received",
        on_delete=models.CASCADE
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["to_user"]),
            models.Index(fields=["-created_at"]),
        ]

    def __str__(self):
            return f"{self.from_user} → {self.to_user}"

# =========================
# 💾 保存
# =========================
class SavedPost(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    post = models.ForeignKey(Post, on_delete=models.CASCADE)

    saved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "post")

    def __str__(self):
        return f"{self.user} - {self.post.id}"
    

# =========================
# 🌟 SPIRIT称号
# =========================
class SpiritTitle(models.Model):

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="spirit_title"
    )

    slot1 = models.CharField(max_length=30, blank=True, default="")
    slot2 = models.CharField(max_length=30, blank=True, default="")
    slot3 = models.CharField(max_length=30, blank=True, default="")
    slot4 = models.CharField(max_length=30, blank=True, default="")
    slot5 = models.CharField(max_length=30, blank=True, default="")

    updated_at = models.DateTimeField(auto_now=True)

    def get_title_parts(self):
        return [
            part
            for part in [
                self.slot1,
                self.slot2,
                self.slot3,
                self.slot4,
                self.slot5,
            ]
            if part
        ]

    def get_title(self):
        return " ".join(self.get_title_parts())

    def __str__(self):
        return f"{self.user.username} - {self.get_title()}"


# =========================
# 🌟 SPIRIT称号パーツ
# =========================
class SpiritTitlePart(models.Model):

    SLOT_CHOICES = [
        (1, "第1枠"),
        (2, "第2枠"),
        (3, "第3枠"),
        (4, "第4枠"),
        (5, "第5枠"),
    ]

    slot = models.PositiveSmallIntegerField(
        choices=SLOT_CHOICES,
        verbose_name="選択枠"
    )

    text = models.CharField(
        max_length=30,
        verbose_name="称号パーツ"
    )

    order = models.PositiveIntegerField(
        default=0,
        verbose_name="表示順"
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name="有効"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["slot", "order", "id"]
        indexes = [
            models.Index(fields=["slot", "is_active"]),
        ]

    def __str__(self):
        return f"{self.get_slot_display()}：{self.text}"

class ProfileCompletionGrant(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    amount = models.PositiveIntegerField()
    reason = models.CharField(max_length=40, default="プロフィール完成報酬", editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    celebrated_at = models.DateTimeField(null=True, editable=False)


class SpiritRule(models.Model):
    code = models.CharField(max_length=32, unique=True, choices=[
        (f"{source}.{reason}", f"{source} / {reason}")
        for source in ("feed", "blog", "diary")
        for reason in ("post", "comment", "like")
        if (source, reason) != ("diary", "comment")
    ] + [("call.minute", "通話 / 有効区間"), ("profile.complete", "プロフィール / 完成")])
    enabled = models.BooleanField(default=True)
    amount = models.PositiveSmallIntegerField(default=1)
    daily_cap = models.PositiveIntegerField(
        null=True, blank=True, default=None,
        help_text="空欄は標準上限（投稿30、コメント100、いいね無制限）。0は明示的な無制限。通話は空欄・0で環境設定。プロフィールは対象外。",
    )

    @classmethod
    def resolve(cls, code, *, default_amount=1):
        # Keep missing configuration distinct from a deliberate zero.
        return cls.objects.filter(code=code).first() or cls(code=code, amount=default_amount)

    @property
    def effective_cap(self):
        if self.daily_cap is not None:
            return self.daily_cap
        return {"post": 30, "comment": 100}.get(self.code.partition(".")[2], 0)

    @property
    def unit_amount(self):
        if not self.enabled or not self.amount:
            return 0
        return 1 if self.code.endswith(".like") else self.amount


class RetiredSpiritUsage(models.Model):
    """Gross usage retained only for a surviving actor when a recipient leaves."""
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    source = models.CharField(max_length=16)
    reason = models.CharField(max_length=16)
    day = models.DateField()
    amount = models.PositiveBigIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["actor", "source", "reason", "day"], name="retired_spirit_daily_usage",
        )]


class SpiritEntry(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                              related_name="+")
    source = models.CharField(max_length=16)
    reason = models.CharField(max_length=16)
    target = models.CharField(max_length=80, db_index=True)
    root = models.CharField(max_length=80, db_index=True)
    key = models.CharField(max_length=140, unique=True)
    amount = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    fingerprint = models.CharField(max_length=64, blank=True, db_index=True)
    invalidated_at = models.DateTimeField(null=True)
    invalid_reason = models.CharField(max_length=64, blank=True)
    reversal_of = models.OneToOneField("self", null=True, on_delete=models.CASCADE)

    class Meta:
        indexes = [models.Index(fields=["user", "source", "reason"]),
                   models.Index(fields=["actor", "created_at"])]


class SpiritAdjustment(models.Model):
    """Append-only moderation events. The original gross award never changes."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    operator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                 related_name="+")
    operation = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    target = models.CharField(max_length=160, db_index=True)
    source = models.CharField(max_length=16)
    category = models.CharField(max_length=16)
    action = models.CharField(max_length=10, choices=[
        ("cancel", "不正確定取消"), ("restore", "誤取消の復元"), ("close", "元付与消滅による相殺"),
    ])
    amount = models.IntegerField()
    reason = models.CharField(max_length=240)
    created_at = models.DateTimeField(auto_now_add=True)
    previous = models.OneToOneField("self", null=True, on_delete=models.CASCADE, related_name="successor")

    class Meta:
        permissions = [("cancel_spirit", "不正なSPIRITを取り消す"),
                       ("restore_spirit", "誤ったSPIRIT取消を復元する")]
        constraints = [
            models.UniqueConstraint(fields=["target"], condition=models.Q(previous=None),
                                    name="spirit_first_adjustment"),
            models.CheckConstraint(condition=(
                models.Q(action="cancel", amount__lt=0) |
                models.Q(action__in=["restore", "close"], amount__gt=0, previous__isnull=False)
            ), name="spirit_adjustment_sign"),
        ]
