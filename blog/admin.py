from django.contrib import admin
from django.db.models import Count
from .models import Post, Comment, Report, CommentReport


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, *('author',)) if obj else fields

    list_display = (
        "id",
        "title",
        "video_type",
        "live_ended",
        "is_hidden",
    )
    list_filter = ("video_type", "live_ended")

    fields = (
        "author",
        "body",
        "video_url",
        "video_type",
        "live_ended",
        "image",
        "is_hidden",
    )

    actions = ["hide_posts", "unhide_posts"]

    @admin.action(description="選択した投稿を非表示にする")
    def hide_posts(self, request, queryset):
        updated = 0
        for item in queryset:
            item.is_hidden = True
            item.save(update_fields=["is_hidden"])
            updated += 1
        self.message_user(request, f"{updated}件の投稿を非表示にしました")

    @admin.action(description="選択した投稿を再表示する")
    def unhide_posts(self, request, queryset):
        updated = queryset.update(is_hidden=False)
        self.message_user(request, f"{updated}件の投稿を再表示しました")


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, *('author', 'post', 'parent', 'reply_to')) if obj else fields

    list_display = (
        "id",
        "post",
        "display_author",   # ← ★ authorの代替
        "name",
        "parent",
        "display_reply_to", # ← ★ reply_toの代替
        "posted_date",
        "is_hidden", 
    )

    list_filter = ("posted_date", "is_hidden")
    search_fields = ("body", "name", "author__username")

    fields = (
        "post",
        "author",
        "name",
        "parent",
        "reply_to",
        "body",
        "video_url",
        "image",
        "is_hidden",
    )

    readonly_fields = ("posted_date",)

    actions = ["hide_comments", "unhide_comments"]

    @admin.action(description="選択したコメントを非表示にする")
    def hide_comments(self, request, queryset):
        updated = 0
        for item in queryset:
            item.is_hidden = True
            item.save(update_fields=["is_hidden"])
            updated += 1
        self.message_user(request, f"{updated}件のコメントを非表示にしました")

    @admin.action(description="選択したコメントを再表示する")
    def unhide_comments(self, request, queryset):
        updated = queryset.update(is_hidden=False)
        self.message_user(request, f"{updated}件のコメントを再表示しました")

    # ===== 表示用メソッド =====

    def display_author(self, obj):
        return obj.author.username if obj.author else obj.name

    display_author.short_description = "投稿者"

    def display_reply_to(self, obj):
        return obj.reply_to.username if obj.reply_to else "-"

    display_reply_to.short_description = "返信先"


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "post",
        "reported_user",
        "reporter",
        "reason",
        "created_at",
        "report_count",
    )

    list_select_related = ("post__author", "reporter")
    list_filter = ("reason", "created_at")
    search_fields = ("details", "reporter__username")
    readonly_fields = ("post", "reporter", "reason", "details", "created_at")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(total_reports=Count("post__reports"))

    def reported_user(self, obj):
        return obj.post.author
    reported_user.short_description = "通報されたユーザー"

    def report_count(self, obj):
        return obj.total_reports
    report_count.short_description = "通報件数"


@admin.register(CommentReport)
class CommentReportAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "comment",
        "reported_user",
        "reporter",
        "reason",
        "created_at",
        "report_count",
    )

    list_select_related = ("comment__author", "reporter")
    list_filter = ("reason", "created_at")
    search_fields = ("details", "reporter__username")
    readonly_fields = ("comment", "reporter", "reason", "details", "created_at")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(total_reports=Count("comment__reports"))

    def reported_user(self, obj):
        return obj.comment.author
    reported_user.short_description = "通報されたユーザー"

    def report_count(self, obj):
        return obj.total_reports
    report_count.short_description = "通報件数"