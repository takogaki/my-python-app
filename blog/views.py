import logging

from cloudinary.exceptions import Error as CloudinaryError
from requests import RequestException
from django.shortcuts import render, redirect, get_object_or_404
from django.http import Http404, JsonResponse
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import models, transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.contrib.auth import get_user_model
from .abuse import DUPLICATE_MESSAGE, LIMIT_MESSAGE, rate_limit, require_abuse_cache, reserve_content
from .navigation import COMMENTS_PER_PAGE, REPLIES_PER_PAGE, comment_page_number, reply_thread
from .forms import CommentForm, PostForm, ReportForm
from .utils import get_device_id
from .models import Post, PostImage, Comment, Report, CommentReport, PostLike, CommentLike
from django.contrib import messages
from accounts.models import SavedPost
from django.views.decorators.http import require_POST

from notifications.models import Notification
from urllib.parse import urlencode

# 広告関連
from advertisements.utils import get_random_advertisements


User = get_user_model()


def notify_admins(request, obj, level):
    admins = User.objects.filter(is_superuser=True)

    if level == 3:
        message = "通報が3件に達しました"
    elif level == 5:
        message = "通報が5件に達しました"
    else:
        return

    # 管理画面URL自動判定
    if isinstance(obj, Post):
        url = reverse("admin:blog_post_change", args=[obj.id])
        target_post = obj
    elif isinstance(obj, Comment):
        url = reverse("admin:blog_comment_change", args=[obj.id])
        target_post = obj.post
    else:
        return

    for admin in admins:
        Notification.objects.create(
            recipient=admin,
            actor=request.user,
            post=target_post,
            verb=message,
            target_url=url
        )

logger = logging.getLogger(__name__)


class PostImageUploadError(Exception):
    pass


def _save_post_with_images(post, images):
    uploaded = []
    try:
        with transaction.atomic():
            post.save()
            for order, image in enumerate(images):
                attachment = PostImage(post=post, order=order)
                try:
                    attachment.image.save(image.name, image, save=False)
                except (OSError, CloudinaryError, RequestException, ValueError) as error:
                    raise PostImageUploadError from error
                uploaded.append(attachment.image)
                attachment.save()
    except Exception:
        for image in uploaded:
            try:
                image.delete(save=False)
            except Exception:
                logger.exception("Failed to remove image after post creation failed")
        raise


def _limited(request, seconds, return_url, message=LIMIT_MESSAGE):
    response = render(
        request, "blog/rate_limited.html",
        {"return_url": return_url, "limit_message": message},
        status=429,
    )
    response["Retry-After"] = str(seconds)
    return response


def _render_composer(request, template_name, context, seconds, limit_message):
    if not limit_message:
        return render(request, template_name, context)

    context.update(limit_message=limit_message, reattach_images=bool(request.FILES))
    response = render(request, template_name, context, status=429)
    response["Retry-After"] = str(seconds)
    response["Cache-Control"] = "no-store"
    return response


def _related_count(queryset, foreign_key):
    totals = queryset.order_by().values(foreign_key).annotate(total=Count("pk")).values("total")
    return Coalesce(Subquery(totals), 0)


@require_abuse_cache()
def frontpage(request):

    form = PostForm(user=request.user)
    limit_message = None
    seconds = 0
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, user=request.user)
        seconds = rate_limit(request, "post")
        if seconds:
            limit_message = LIMIT_MESSAGE
        elif form.is_valid():
            post = form.save(commit=False)
            device_id = None
            if request.user.is_authenticated:
                post.author = request.user
                post.name = request.user.username[:50]
            else:
                device_id = get_device_id(request)
                post.name = f"未ログイン-{device_id[:6]}"

            images = form.cleaned_data["images"]
            seconds = reserve_content(
                request, "post", [post.title, post.body, post.video_type], post.video_url, images,
            )
            if seconds:
                limit_message = DUPLICATE_MESSAGE
            else:
                try:
                    _save_post_with_images(post, form.cleaned_data["images"])
                except PostImageUploadError:
                    logger.exception("Failed to save blog post image")
                    form.add_error("images", "画像を保存できませんでした。画像を選び直して再度お試しください。")
                else:
                    messages.success(request, "投稿しました。")
                    response = redirect("blog:frontpage")
                    if device_id and not request.COOKIES.get("device_id"):
                        response.set_cookie("device_id", device_id, max_age=60 * 60 * 24 * 365)
                    return response

    posts = (
        Post.objects.filter(is_hidden=False)
        .annotate(
            comment_count=_related_count(Comment.objects.filter(post_id=OuterRef("pk"), is_hidden=False), "post_id"),
            like_count=_related_count(PostLike.objects.filter(post_id=OuterRef("pk")), "post_id"),
        )
        .select_related("author__profile")
        .prefetch_related("images")
        .order_by("-posted_date", "-pk")
    )
    post_page = Paginator(posts, 20).get_page(request.GET.get("page"))
    posts = list(post_page)
    liked_ids = set()
    if request.user.is_authenticated:
        liked_ids = set(
            PostLike.objects.filter(user=request.user, post__in=posts)
            .values_list("post_id", flat=True)
        )

    frontpage_ads = get_random_advertisements("frontpage")
    ads_by_position = {4 + index * 5: ad for index, ad in enumerate(frontpage_ads)}

    return _render_composer(
        request,
        "blog/frontpage.html",
        {
            "posts": posts,
            "post_page": post_page,
            "form": form,
            "frontpage_ads": frontpage_ads,
            "ads_by_position": ads_by_position,
            "liked_ids": liked_ids,
            "composer_return_url": reverse("blog:frontpage"),
        },
        seconds, limit_message,
    )

# =======================
# 投稿詳細 + コメント
# =======================
def _with_comment_likes(queryset, user):
    likes = CommentLike.objects.filter(comment_id=OuterRef("pk"))
    return queryset.annotate(
        like_count=_related_count(likes, "comment_id"),
        is_liked=Exists(likes.filter(user=user)) if user.is_authenticated else Value(False),
    )


@require_abuse_cache()
def post_detail(request, slug):
    post = get_object_or_404(
        Post.objects.select_related("author__profile").prefetch_related("images")
        .annotate(like_count=Count("likes")),
        slug=slug,
        is_hidden=False,
    )

    is_saved = is_liked = False
    if request.user.is_authenticated:
        is_saved = SavedPost.objects.filter(user=request.user, post=post).exists()
        is_liked = PostLike.objects.filter(user=request.user, post=post).exists()

    target = root = None
    limit_message = None
    seconds = 0
    if request.method == "POST":
        seconds = rate_limit(request, "comment")
        if seconds:
            limit_message = LIMIT_MESSAGE
        form = CommentForm(request.POST, request.FILES, user=request.user, post=post)
        form.is_valid()
        target = form.cleaned_data.get("parent_id")
        if target:
            root = reply_thread(target, post)
            if root is None:
                form.add_error("parent_id", "このコメントには返信できません。")

        if not limit_message and not form.errors:
            comment = form.save(commit=False)
            comment.post = post
            device_id = None
            if request.user.is_authenticated:
                comment.author = request.user
            else:
                device_id = get_device_id(request)
                comment.name = f"未ログイン-{device_id[:6]}"

            if root:
                comment.parent = root
                comment.reply_target = target
                comment.reply_to = target.author
                comment.reply_target_name = target.display_name

            seconds = reserve_content(
                request, f"comment:{post.pk}", [comment.body, comment.video_type], comment.video_url,
                [comment.image.file] if comment.image else [],
            )
            if seconds:
                limit_message = DUPLICATE_MESSAGE
            else:
                with transaction.atomic():
                    comment.save()
                    recipient = target.author if target else post.author
                    if (
                        request.user.is_authenticated and recipient
                        and recipient.is_active and recipient != request.user
                    ):
                        Notification.objects.create(
                            recipient=recipient,
                            actor=request.user,
                            post=post,
                            comment=comment,
                            type="comment",
                            verb="さんが返信しました" if target else "さんがコメントしました",
                        )

                url = post.get_absolute_url()
                if root:
                    url += "?" + urlencode({
                        "comments_page": comment_page_number(post, root),
                        "thread": root.pk,
                        "replies_page": "last",
                    })
                response = redirect(f"{url}#comment-{comment.pk}")
                if device_id and not request.COOKIES.get("device_id"):
                    response.set_cookie("device_id", device_id, max_age=60 * 60 * 24 * 365)
                messages.success(request, "返信しました。" if root else "コメントを投稿しました。")
                return response

    else:
        form = CommentForm(user=request.user, post=post)
        if request.GET.get("reply"):
            try:
                target = form.fields["parent_id"].clean(request.GET["reply"])
            except ValidationError:
                pass
            if target:
                root = reply_thread(target, post)

    replies = Comment.objects.filter(post=post, is_hidden=False).select_related(
        "author__profile", "reply_to", "reply_target__author",
    ).order_by("posted_date", "pk")
    replies = _with_comment_likes(replies, request.user)
    roots = (
        Comment.objects.filter(post=post, parent__isnull=True, is_hidden=False)
        .select_related("author__profile")
        .annotate(reply_count=Count(
            "replies", filter=Q(replies__post=post, replies__is_hidden=False),
        ))
        .prefetch_related(models.Prefetch(
            "replies", queryset=replies[:REPLIES_PER_PAGE], to_attr="visible_replies",
        ))
        .order_by("-posted_date", "-pk")
    )
    roots = _with_comment_likes(roots, request.user)
    comment_page = Paginator(roots, COMMENTS_PER_PAGE).get_page(request.GET.get("comments_page"))
    selected_thread_id = request.GET.get("thread")
    for thread in comment_page:
        if str(thread.pk) == selected_thread_id:
            paginator = Paginator(replies.filter(parent=thread), REPLIES_PER_PAGE)
            number = request.GET.get("replies_page")
            thread.reply_page = paginator.get_page(paginator.num_pages if number == "last" else number)
            thread.visible_replies = thread.reply_page
            break

    return _render_composer(request, "blog/post_detail.html", {
        "post": post,
        "comment_page": comment_page,
        "replies_per_page": REPLIES_PER_PAGE,
        "form": form,
        "reply_target": target if root else None,
        "reply_thread": root,
        "is_saved": is_saved,
        "is_liked": is_liked,
        "composer_return_url": post.get_absolute_url(),
    }, seconds, limit_message)


# =======================
# 投稿作成（URLに残す場合）
# =======================
@login_required
def post_create(request):
    if request.method == "POST":
        return frontpage(request)
    return redirect("blog:frontpage")


@login_required
def end_live(request, slug):
    post = get_object_or_404(Post, slug=slug, author=request.user)

    if request.method == "POST":
        post.live_ended = True
        post.save()

    return redirect("blog:post_detail", slug=post.slug)



@login_required
def delete_post(request, slug):
    post = get_object_or_404(Post, slug=slug, author=request.user)

    if request.method == "POST":
        post.delete()

    return redirect("accounts:mypage")



@login_required
def delete_comment(request, pk):
    comment = get_object_or_404(Comment, pk=pk, post__author=request.user)

    if request.method == "POST":
        comment.delete()

    return redirect("accounts:mypage")


# =======================
# 投稿保存ビュー
# =======================
@login_required
def save_post(request, post_id):
    post = get_object_or_404(Post, id=post_id)

    # 自分の投稿は保存させない（保険）
    if post.author == request.user:
        messages.warning(request, "自分の投稿は保存できません")
        return redirect("blog:post_detail", slug=post.slug)

    SavedPost.objects.get_or_create(
        user=request.user,
        post=post
    )

    messages.success(request, "マイページに保存しました")
    return redirect("blog:post_detail", slug=post.slug)


@login_required
def toggle_save_post(request, post_id):
    post = get_object_or_404(Post, id=post_id)

    saved, created = SavedPost.objects.get_or_create(
        user=request.user,
        post=post
    )

    if not created:
        # すでに保存されていた → 解除
        saved.delete()

    return redirect("blog:post_detail", slug=post.slug)


def _report(request, target, report_model, label):
    detail_post = target if isinstance(target, Post) else target.post
    if request.method != "POST":
        return redirect(detail_post)

    preview = request.POST.get("stage") == "preview"
    seconds = rate_limit(request, "report_preview" if preview else "report")
    if seconds:
        return _limited(request, seconds, detail_post.get_absolute_url())

    form = ReportForm(request.POST, choices=report_model.REPORT_REASON_CHOICES)
    if not form.is_valid():
        messages.error(request, "通報理由を選択し、補足は500文字以内で入力してください。")
        return redirect(detail_post)

    if preview:
        return render(request, "blog/report_confirm.html", {
            "post": detail_post,
            "subject": label,
            "target": target,
            "report_url": request.path,
            "reason": form.cleaned_data["reason"],
            "reason_label": dict(report_model.REPORT_REASON_CHOICES)[form.cleaned_data["reason"]],
            "details": form.cleaned_data["details"],
        })

    with transaction.atomic():
        targets = type(target).objects.filter(pk=target.pk)
        # Acquire the target's write lock before counting reports, including on SQLite.
        if not targets.update(report_notice_level=F("report_notice_level")):
            raise Http404
        target.refresh_from_db(fields=["report_notice_level"])
        _, created = target.reports.get_or_create(
            reporter=request.user, defaults=form.cleaned_data,
        )
        if created:
            count = target.reports.count()
            if count >= 5 and target.report_notice_level < 2:
                notify_admins(request, target, 5)
                targets.update(report_notice_level=2)
            elif count >= 3 and target.report_notice_level < 1:
                notify_admins(request, target, 3)
                targets.update(report_notice_level=1)

    if created:
        messages.success(request, "通報を受け付けました。")
    else:
        messages.info(request, f"この{label}は通報済みです。")
    return redirect(detail_post)


@login_required
@require_abuse_cache()
def report_post(request, post_id):
    return _report(request, get_object_or_404(Post, pk=post_id), Report, "投稿")


@login_required
@require_abuse_cache()
def report_comment(request, comment_id):
    comment = get_object_or_404(Comment.objects.select_related("post"), pk=comment_id)
    return _report(request, comment, CommentReport, "コメント")


def _set_like(request, get_target):
    if not request.user.is_authenticated:
        return JsonResponse({
            "authenticated": False,
            "login_url": reverse("accounts:login"),
        }, status=401)

    seconds = rate_limit(request, "like")
    if seconds:
        return JsonResponse({"error": LIMIT_MESSAGE}, status=429, headers={"Retry-After": str(seconds)})

    desired = request.POST.get("liked", "true")
    if desired not in {"true", "false"}:
        return JsonResponse({"error": "Invalid like state"}, status=400)

    likes = get_target().likes
    if desired == "true":
        _, created = likes.get_or_create(user=request.user)
    else:
        created = False
        likes.filter(user=request.user).delete()

    return JsonResponse({
        "authenticated": True,
        "liked": desired == "true",
        "already_liked": desired == "true" and not created,
        "count": likes.count(),
    })


@require_POST
@require_abuse_cache(json_response=True)
def toggle_post_like(request, post_id):
    return _set_like(request, lambda: get_object_or_404(Post, pk=post_id, is_hidden=False))


@require_POST
@require_abuse_cache(json_response=True)
def toggle_comment_like(request, comment_id):
    def get_visible_comment():
        comment = get_object_or_404(
            Comment.objects.select_related("post", "parent"), pk=comment_id,
            is_hidden=False, post__is_hidden=False,
        )
        if reply_thread(comment, comment.post) is None:
            raise Http404
        return comment

    return _set_like(request, get_visible_comment)
