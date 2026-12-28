from django.contrib import admin
from django.db import transaction
from django.db.models import Q

from .recruit_access import PREFECTURES, signal_access_change
from .models import PostVideo, PostVideoLike, PostVideoComment, PostVideoSave, Recruit, RecruitParticipant, RecruitPreference, RecruitReport


# =========================
# 🎬 投稿
# =========================
@admin.register(PostVideo)
class PostVideoAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, *('user',)) if obj else fields

    list_display = ("id", "user", "media_type", "created_at", "like_count_display")
    list_filter = ("media_type", "created_at")
    search_fields = ("user__username", "caption")
    ordering = ("-created_at",)

    def like_count_display(self, obj):
        return obj.likes.count()
    like_count_display.short_description = "いいね数"


# =========================
# ❤️ いいね
# =========================
@admin.register(PostVideoLike)
class PostVideoLikeAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, *('user', 'post')) if obj else fields

    list_display = ("id", "user", "post", "created_at")
    search_fields = ("user__username",)
    list_filter = ("created_at",)


# =========================
# 💬 コメント
# =========================
@admin.register(PostVideoComment)
class PostVideoCommentAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, *('user', 'post')) if obj else fields

    list_display = ("id", "user", "post", "short_text", "created_at")
    search_fields = ("user__username", "text")
    list_filter = ("created_at",)

    def short_text(self, obj):
        return obj.text[:20]  # 長すぎ防止
    short_text.short_description = "コメント"


# =========================
# 🔖 保存
# =========================
@admin.register(PostVideoSave)
class PostVideoSaveAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "post", "created_at")
    search_fields = ("user__username",)

# =========================
# 🤝 募集
# =========================
class RecruitPublicReviewFilter(admin.SimpleListFilter):
    title = "公開内容の確認"
    parameter_name = "public_review"

    def lookups(self, request, model_admin):
        return (("image", "公開写真あり"), ("area", "公開都道府県の再設定候補"))

    def queryset(self, request, queryset):
        if self.value() == "image":
            return queryset.exclude(Q(image="") | Q(image__isnull=True))
        if self.value() == "area":
            return queryset.exclude(prefecture__in=("", *PREFECTURES))
        return queryset


@admin.register(Recruit)
class RecruitAdmin(admin.ModelAdmin):

    actions = ("hide_recruits", "restore_recruits")
    readonly_fields = ("max_people", "status", "is_active", "is_moderated", "place", "latitude", "longitude")

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        private = self.get_exclude(request, obj)
        return tuple(field for field in fields if field not in private)

    def get_exclude(self, request, obj=None):
        fields = ("image", "online_join_details")
        return fields if request.user.is_superuser else (*fields, "place", "latitude", "longitude")

    @admin.action(description="選択した募集をモデレーションで非公開にする")
    def hide_recruits(self, request, queryset):
        with transaction.atomic():
            targets = list(queryset.exclude(is_moderated=True).select_for_update())
            if targets:
                queryset.filter(pk__in=[recruit.pk for recruit in targets]).update(
                    is_moderated=True, meeting_paused=True, meeting_published=False,
                )
                for recruit in targets:
                    self.log_change(request, recruit, "募集を非公開にし、集合場所の公開を停止")
                signal_access_change(*(f"recruit_chat_{recruit.pk}" for recruit in targets))

    @admin.action(description="選択した募集のモデレーション非公開を解除する")
    def restore_recruits(self, request, queryset):
        with transaction.atomic():
            targets = list(queryset.filter(is_moderated=True).select_for_update())
            if targets:
                queryset.filter(pk__in=[recruit.pk for recruit in targets]).update(is_moderated=False)
                for recruit in targets:
                    self.log_change(request, recruit, "募集のモデレーション非公開を解除")

    list_display = (
        "id",
        "user",
        "title",
        "category",
        "start_time",
        "max_people",
        "status",
        "is_active",
        "is_moderated",
        "created_at",
    )

    list_filter = (
        RecruitPublicReviewFilter,
        "category",
        "status",
        "is_active",
        "is_moderated",
        "created_at",
    )

    search_fields = (
        "title",
        "description",
        "user__username",
    )

    ordering = (
        "-created_at",
    )


# =========================
# 🙋 募集参加者
# =========================
@admin.register(RecruitParticipant)
class RecruitParticipantAdmin(admin.ModelAdmin):

    readonly_fields = ("recruit", "user", "status", "message", "reminder_sent_for")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    list_display = (
        "id",
        "recruit",
        "user",
        "status",
        "created_at",
    )

    list_filter = (
        "status",
        "created_at",
    )

    search_fields = (
        "user__username",
        "recruit__title",
    )

    ordering = (
        "-created_at",
    )

@admin.register(RecruitReport)
class RecruitReportAdmin(admin.ModelAdmin):
    list_display = ("id", "recruit_id", "reason", "created_at")
    list_filter = ("reason", "created_at")
    readonly_fields = ("recruit", "reporter", "chat_message", "applicant", "reason", "detail", "created_at")

    def has_add_permission(self, request):
        return False


@admin.register(RecruitPreference)
class RecruitPreferenceAdmin(admin.ModelAdmin):
    search_fields = ("user__username",)
    list_display = ("user", "restricted")
    list_filter = ("restricted",)
    raw_id_fields = ("user",)
    readonly_fields = ("mute_notifications",)
