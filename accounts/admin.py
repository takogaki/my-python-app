from django import forms
from django.contrib import admin
from django.db.models.deletion import Collector
from django.db import router
from .models import CustomUser, KYCSubmission, TagCategory, Profile, Tag, ProfileTag, JobCategory, Job, SpiritTitle, SpiritTitlePart


class ProfileCatalogForm(forms.ModelForm):
    def clean(self):
        data = super().clean()
        name = data.get("name")
        if not name:
            return data

        from django.db.models import Value
        from django.db.models.functions import Lower, Trim

        model = self._meta.model
        siblings = model.objects.exclude(pk=self.instance.pk)
        if "category" in self.fields:
            category = data.get("category")
            if category is None:
                return data
            siblings = siblings.filter(category=category)
        name_changed = not self.instance.pk or {"name", "category"}.intersection(self.changed_data)
        if name_changed and siblings.alias(normalized=Lower(Trim("name"))).filter(
            normalized=Lower(Trim(Value(name))),
        ).exists():
            self.add_error("name", "この名称はすでに登録されています。既存の選択肢を編集してください。")
        return data


class ProfileCatalogAdmin(admin.ModelAdmin):
    form = ProfileCatalogForm
    search_fields = ("name",)
    list_display = ("name", "order", "is_active", "registered_users")
    list_filter = ("is_active",)
    list_editable = ("order", "is_active")

    def get_queryset(self, request):
        from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Value
        from django.db.models.functions import Coalesce

        choice = OuterRef("pk")
        lookup = {
            Job: Q(job_id=choice),
            JobCategory: Q(job__category_id=choice) | Q(industry_id=choice),
            Tag: Q(profile_tags__tag_id=choice) | Q(tags__pk=choice),
            TagCategory: Q(profile_tags__tag__category_id=choice) | Q(tags__category_id=choice),
        }[self.model]
        users = Profile.objects.filter(lookup).order_by().annotate(group=Value(1)).values("group").annotate(
            total=Count("user_id", distinct=True),
        ).values("total")
        return super().get_queryset(request).annotate(
            usage_count=Coalesce(Subquery(users, output_field=IntegerField()), 0),
        )

    @admin.display(description="登録ユーザー数", ordering="usage_count")
    def registered_users(self, obj):
        return obj.usage_count

    def has_delete_permission(self, request, obj=None):
        return False


class ProfileCatalogItemAdmin(ProfileCatalogAdmin):
    list_display = ("name", "category", "order", "is_active", "registered_users")
    list_filter = ("is_active", "category")
    search_fields = ("name", "category__name")


admin.site.register([TagCategory, JobCategory], ProfileCatalogAdmin)
admin.site.register([Tag, Job], ProfileCatalogItemAdmin)
admin.site.register(ProfileTag)

# =========================
# 🔥 ユーザー完全削除（関連データごと）
# =========================
@admin.action(description="選択したユーザーと関連データを完全削除")
def delete_users_and_all_related_data(modeladmin, request, queryset):
    for user in queryset:
        using = router.db_for_write(user._meta.model)
        collector = Collector(using=using)
        collector.collect([user])
        collector.delete()


@admin.register(CustomUser)
class CustomUserAdmin(admin.ModelAdmin):
    list_display = (
        "username", "email", "is_supporter",
        "first_name", "last_name", "is_active", "is_staff"
    )
    search_fields = ["username", "email"]
    list_filter = ("is_supporter", "is_active")
    actions = [delete_users_and_all_related_data]
    readonly_fields = ("verification_status", "verified_at")

@admin.register(KYCSubmission)
class KYCSubmissionAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("user__username",)
    fields = ("user", "status", "rejection_reason", "created_at")
    readonly_fields = fields
    actions = None

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        # Intake must use the dedicated workflow and its deployment policy.
        return False


# =========================
# 🖼 Profile管理
# =========================
@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):

    list_display = (
        "user",
        "has_profile_image",
        "warning_mail_sent",
        "warning_sent_at",
        "delete_scheduled_at",
    )

    list_filter = (
        "warning_mail_sent",
    )

    search_fields = (
        "user__username",
        "user__email",
    )

    # 🔥 追加
    ordering = ("warning_sent_at", "user")

    # =========================
    # 画像有無
    # =========================
    def has_profile_image(self, obj):
        return bool(obj.profile_image)

    has_profile_image.boolean = True
    has_profile_image.short_description = "画像あり"

    # =========================
    # 削除予定日
    # =========================
    def delete_scheduled_at(self, obj):

        if obj.warning_sent_at:
            from datetime import timedelta
            return obj.warning_sent_at + timedelta(days=7)

        return "-"

    delete_scheduled_at.short_description = "削除予定日"

# =========================
# 🌟 SPIRIT称号パーツ管理
# =========================
@admin.register(SpiritTitlePart)
class SpiritTitlePartAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "slot",
        "text",
        "order",
        "is_active",
        "created_at",
    )

    list_filter = (
        "slot",
        "is_active",
    )

    search_fields = (
        "text",
    )

    ordering = (
        "slot",
        "order",
        "id",
    )


# =========================
# 🌟 SPIRIT称号管理
# =========================
@admin.register(SpiritTitle)
class SpiritTitleAdmin(admin.ModelAdmin):

    list_display = (
        "user",
        "slot1",
        "slot2",
        "slot3",
        "slot4",
        "slot5",
        "updated_at",
    )

    search_fields = (
        "user__username",
    )

    readonly_fields = (
        "updated_at",
    )