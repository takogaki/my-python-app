from django import forms
from django.contrib import admin
from django.db.models.deletion import Collector
from django.db import router
from .models import SpiritAdjustment, CustomUser, KYCSubmission, TagCategory, Profile, Tag, ProfileTag, JobCategory, Job, SpiritTitle, SpiritTitlePart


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
        collector = Collector(using=using, origin=user)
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
    readonly_fields = ("verification_status", "verified_at", "spirit_summary")

    @admin.display(description="SPIRIT 残高・内訳")
    def spirit_summary(self, obj):
        if not obj or not obj.pk:
            return "—"
        from .spirit import spirit_breakdown
        data = spirit_breakdown(obj)
        return f"合計 {sum(data.values())} ｜ " + " ｜ ".join(
            f"{key.removesuffix('_spirit')} {amount}" for key, amount in data.items())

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

from .models import SpiritEntry, SpiritRule


class SpiritRuleForm(forms.ModelForm):
    confirm_unlimited = forms.BooleanField(required=False, label="日次上限の解除を確認しました")

    class Meta:
        model = SpiritRule
        fields = ("code", "enabled", "amount", "daily_cap")

    def clean(self):
        values = super().clean()
        code = values.get("code", self.instance.code)
        if code.endswith(".like") and values.get("amount") != 1:
            self.add_error("amount", "いいねは1回1 SPIRITです。停止には有効設定を使ってください。")
        cap = values.get("daily_cap")
        clears_limit = (self.instance.pk and self.instance.daily_cap and cap is None
                         and code.endswith(".like"))
        if (code.endswith((".post", ".comment", ".like")) and
                (cap == 0 or clears_limit) and not values.get("confirm_unlimited")):
            self.add_error("daily_cap", "無制限にする場合は確認欄にチェックしてください。")
        return values


@admin.register(SpiritRule)
class SpiritRuleAdmin(admin.ModelAdmin):
    form = SpiritRuleForm

    def get_readonly_fields(self, request, obj=None):
        return ("code",) if obj else ()

    list_display = ("code", "enabled", "amount", "daily_cap", "limit_description")

    @admin.display(description="適用上限")
    def limit_description(self, obj):
        if obj.code == "call.minute":
            return obj.daily_cap or "環境設定"
        if obj.code == "profile.complete":
            return "一度のみ"
        return obj.effective_cap or "無制限"

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        # Removing a limited rule could silently re-enable an uncapped default.
        return False


@admin.register(SpiritEntry)
class SpiritEntryAdmin(admin.ModelAdmin):
    list_display = ("id", "created_at", "user_id", "actor_id", "source", "reason", "amount", "key", "invalid_reason")
    list_filter = ("source", "reason", "created_at", "invalid_reason")
    date_hierarchy = "created_at"
    search_fields = ("=user__id", "=actor__id", "key", "target")
    ordering = ("-created_at",)
    change_list_template = "admin/spirit_activity.html"

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        if not getattr(response, "context_data", None) or "cl" not in response.context_data:
            return response
        from django.conf import settings
        from django.db.models import Count, Sum, Q, Exists, OuterRef, F
        from django.db.models.functions import TruncDate
        from django.utils import timezone
        from datetime import timedelta
        rows = response.context_data["cl"].queryset.order_by()
        days = rows.annotate(day=TruncDate("created_at")).values("day", "source").annotate(
            gains=Sum("amount", filter=Q(amount__gt=0), default=0),
            losses=Sum("amount", filter=Q(amount__lt=0), default=0)).order_by("-day", "source")[:31]
        likes = SpiritEntry.objects.filter(reason="like", amount__gt=0, invalidated_at=None,
            actor__isnull=False, created_at__gte=timezone.now() - timedelta(days=1)).order_by()
        pairs = likes.values("user_id", "actor_id").annotate(n=Count("root", distinct=True)).filter(
            n__gte=getattr(settings, "SPIRIT_PAIR_ALERT", 5))
        alerts = pairs.filter(user_id__lt=F("actor_id")).filter(
            Exists(pairs.filter(user_id=OuterRef("actor_id"), actor_id=OuterRef("user_id"))))
        response.context_data.update(days=days, alerts=alerts[:50])
        return response

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False




class CorrectionForm(forms.Form):
    action = forms.ChoiceField(label="操作", choices=[("cancel", "不正確定取消"), ("restore", "誤取消の復元")])
    kind = forms.ChoiceField(label="元記録", choices=[
        ("entry", "SPIRIT付与"), ("call", "通話"), ("profile", "プロフィール"),
        ("feed", "旧Feedいいね"), ("blog", "旧掲示板いいね"), ("diary", "旧日記いいね"),
    ])
    pk = forms.IntegerField(label="元記録ID", min_value=1, max_value=2**63-1)
    recipient = forms.IntegerField(label="受取人ID", min_value=1)
    amount = forms.IntegerField(label="元の付与額（全額）", min_value=1)
    previous = forms.IntegerField(label="直前の処理ID（初回のみ空欄）", min_value=1, required=False)
    reason = forms.CharField(label="理由（個人情報を記載しない）", max_length=240, widget=forms.Textarea)
    operation = forms.UUIDField(widget=forms.HiddenInput)
    confirm = forms.BooleanField(label="対象と理由を確認しました")


@admin.register(SpiritAdjustment)
class AdjustmentAdmin(admin.ModelAdmin):
    list_display = ("id", "created_at", "target", "user_id", "action", "amount", "operator_id", "previous_id")
    search_fields = ("target", "=user__id")
    list_filter = ("action", "source")
    change_list_template = "admin/spirit_adjustments.html"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        from django.urls import path
        return [path("adjust/", self.admin_site.admin_view(self.adjust_view),
                     name="accounts_spiritadjustment_adjust")] + super().get_urls()

    def adjust_view(self, request):
        import uuid
        from django.core.exceptions import PermissionDenied, ValidationError
        from django.shortcuts import redirect
        from django.template.response import TemplateResponse
        from .moderation import adjust

        if not self.has_view_permission(request) or not any(
            request.user.has_perm("accounts." + a + "_spirit") for a in ("cancel", "restore")
        ):
            raise PermissionDenied
        form = CorrectionForm(request.POST if request.method == "POST" else None,
                              initial={"operation": uuid.uuid4()})
        if form.is_valid():
            data = form.cleaned_data.copy()
            data.pop("confirm")
            try:
                event = adjust(operator=request.user, **data)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                self.message_user(request, f"処理記録 #{event.pk} を確認しました。")
                return redirect("admin:accounts_spiritadjustment_changelist")
        return TemplateResponse(request, "admin/spirit_adjust.html", {
            **self.admin_site.each_context(request), "form": form, "title": "SPIRITの取消・復元",
        })
