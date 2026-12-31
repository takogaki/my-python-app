from contextlib import contextmanager
import logging
import re

from cloudinary.exceptions import Error as CloudinaryError
from requests import RequestException
from accounts.reward_source import coordinate_rewards
from django.shortcuts import render, redirect, get_object_or_404
from django.http import Http404, HttpResponse, JsonResponse
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError, models, transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.mail import mail_admins
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe
from django.conf import settings
from .abuse import (
    AbuseCacheUnavailable, CACHE_UNAVAILABLE_MESSAGE, DUPLICATE_MESSAGE, LIMIT_MESSAGE,
    rate_limit, require_abuse_cache, reserve_content,
)
from .navigation import COMMENTS_PER_PAGE, REPLIES_PER_PAGE, comment_page_number, reply_thread
from .forms import CommentForm, PostForm, PrivatePostEditForm, ReportForm
from .private_posts import create_private_post
from .utils import get_device_id
from .models import Post, PostImage, Comment, Report, CommentReport, PostLike, CommentLike, PrivatePost, PrivateImage, PrivateVideo
from django.contrib import messages
from accounts.models import SavedPost
from django.views.decorators.http import require_POST

from notifications.models import Notification
from videos.recruit_access import is_blocked, lock_contact_pair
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


@contextmanager
def _media_write():
    uploaded = []
    try:
        with transaction.atomic():
            yield uploaded
    except Exception:
        for field in uploaded:
            try:
                field.delete(save=False)
            except Exception:
                logger.exception("Failed to remove blog image after a write failure")
        raise


def _save_uploaded_image(field, image, uploaded):
    try:
        field.save(image.name, image, save=False)
    except (OSError, CloudinaryError, RequestException, ValueError) as error:
        raise PostImageUploadError from error
    uploaded.append(field)


def _save_post_with_images(post, images):
    with _media_write() as uploaded:
        post.save()
        for order, image in enumerate(images):
            attachment = PostImage(post=post, order=order)
            _save_uploaded_image(attachment.image, image, uploaded)
            attachment.save()


def _remember_device(request, response, device_id):
    if device_id and request.COOKIES.get("device_id") != device_id:
        response.set_cookie(
            "device_id", device_id, max_age=31536000,
            secure=settings.SESSION_COOKIE_SECURE, httponly=True, samesite="Lax",
        )


def _limited(request, seconds, return_url, message=LIMIT_MESSAGE):
    response = render(
        request, "blog/rate_limited.html",
        {"return_url": return_url, "limit_message": message},
        status=429,
    )
    response["Retry-After"] = str(seconds)
    return response


def _render_composer(request, template_name, context, seconds, limit_message, status):
    if limit_message:
        context["limit_message"] = limit_message
    if status != 200:
        context["reattach_images"] = bool(request.FILES)
    response = render(request, template_name, context, status=status)
    if request.method == "POST":
        response["Cache-Control"] = "no-store"
    if seconds:
        response["Retry-After"] = str(seconds)
    return response


def _composer_guard(check, *args):
    try:
        return check(*args), None
    except AbuseCacheUnavailable:
        logger.exception("Blog submission cache unavailable")
        return 30, CACHE_UNAVAILABLE_MESSAGE


def _related_count(queryset, foreign_key):
    totals = queryset.order_by().values(foreign_key).annotate(total=Count("pk")).values("total")
    return Coalesce(Subquery(totals), 0)


@require_abuse_cache()
def frontpage(request):

    form = PostForm(user=request.user)
    limit_message = None
    status, seconds = 200, 0
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, user=request.user)
        seconds, unavailable = _composer_guard(rate_limit, request, "post")
        if seconds:
            status = 503 if unavailable else 429
            limit_message = unavailable or LIMIT_MESSAGE
        elif form.is_valid():
            post = form.save(commit=False)
            post.reward_nonce = request.POST.get("reward_nonce")
            device_id = None
            if request.user.is_authenticated:
                post.author = request.user
                post.name = request.user.username[:50]
            else:
                device_id = get_device_id(request)
                post.name = f"未ログイン-{device_id[:6]}"

            images = form.cleaned_data["images"]
            private = form.cleaned_data["visibility"] == "private"
            seconds, unavailable = _composer_guard(
                reserve_content, request, "private_post" if private else "post",
                [post.title, post.body, post.video_type], post.video_url, images,
            )
            if seconds:
                status = 503 if unavailable else 429
                limit_message = unavailable or DUPLICATE_MESSAGE
            else:
                try:
                    if private:
                        entry = create_private_post(request.user, post, images)
                    else:
                        _save_post_with_images(post, images)
                except ValidationError as error:
                    form.add_error("images", error)
                except PostImageUploadError:
                    logger.exception("Failed to save blog media")
                    form.add_error("images", "画像を保存できませんでした。画像を選び直して再度お試しください。")
                except DatabaseError:
                    logger.exception("Failed to save blog post")
                    form.add_error(None, "投稿を保存できませんでした。少し待ってからお試しください。")
                    status = 503
                else:
                    messages.success(request, "投稿しました。")
                    response = redirect(entry if private else "blog:frontpage")
                    _remember_device(request, response, device_id)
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
        seconds, limit_message, status,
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
    status, seconds = 200, 0
    if request.method == "POST":
        seconds, unavailable = _composer_guard(rate_limit, request, "comment")
        if seconds:
            status = 503 if unavailable else 429
            limit_message = unavailable or LIMIT_MESSAGE
        form = CommentForm(request.POST, request.FILES, user=request.user, post=post)
        form.is_valid()
        target = form.cleaned_data.get("parent_id")
        if target:
            root = reply_thread(target, post)
            if root is None:
                form.add_error("parent_id", "このコメントには返信できません。")

        if not limit_message and not form.errors:
            comment = form.save(commit=False)
            comment.reward_nonce = request.POST.get("reward_nonce")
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

            image = form.cleaned_data["image"]
            seconds, unavailable = _composer_guard(
                reserve_content, request, f"comment:{post.pk}:{target.pk if target else 0}",
                [comment.body, comment.video_type], comment.video_url, [image] if image else [],
            )
            if seconds:
                status = 503 if unavailable else 429
                limit_message = unavailable or DUPLICATE_MESSAGE
            else:
                try:
                    with _media_write() as uploaded:
                        if image:
                            _save_uploaded_image(comment.image, image, uploaded)
                        coordinate_rewards()
                        get_object_or_404(Post.objects.select_for_update(), pk=post.pk, is_hidden=False)
                        if root:
                            get_object_or_404(Comment, pk=root.pk, post=post, is_hidden=False)
                            get_object_or_404(Comment, pk=target.pk, post=post, is_hidden=False)
                        comment.save()
                        recipient = target.author if target else post.author
                        if (
                            request.user.is_authenticated and recipient
                            and recipient.is_active and recipient != request.user
                        ):
                            lock_contact_pair(request.user.pk, recipient.pk)
                            if not is_blocked(request.user.pk, recipient.pk):
                                Notification.objects.create(
                                    recipient=recipient,
                                    actor=request.user,
                                    post=post,
                                    comment=comment,
                                    type="comment",
                                    verb="さんが返信しました" if target else "さんがコメントしました",
                                )
                except (PostImageUploadError, DatabaseError):
                    logger.exception("Failed to save blog comment")
                    form.add_error(None, "コメントを保存できませんでした。画像を選び直し、少し待ってからお試しください。")
                    status = 503
                else:
                    url = post.get_absolute_url()
                    if root:
                        url += "?" + urlencode({
                            "comments_page": comment_page_number(post, root),
                            "thread": root.pk,
                            "replies_page": "last",
                        })
                    response = redirect(f"{url}#comment-{comment.pk}")
                    _remember_device(request, response, device_id)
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
    }, seconds, limit_message, status)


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


def _schedule_first_report_mail(request, target, report):
    if isinstance(target, Post):
        kind, admin_url = "投稿", "admin:blog_post_change"
    else:
        kind = "返信" if target.parent_id else "コメント"
        admin_url = "admin:blog_comment_change"
    path = reverse(admin_url, args=[target.pk])
    origin = getattr(settings, "SITE_URL", "").rstrip("/")
    url = origin + path if origin else request.build_absolute_uri(path)
    author = target.author.get_username() if target.author_id else target.name or "未ログインユーザー"
    timestamp = timezone.localtime(report.created_at).strftime("%Y-%m-%d %H:%M:%S %Z")
    body = (
        f"通報対象: {kind}\n投稿者: {author}\n通報理由: {report.get_reason_display()}\n"
        f"補足: {report.details}\n通報日時: {timestamp}\n現在の通報件数: 1\n管理画面: {url}"
    )

    def send():
        try:
            mail_admins("掲示板に最初の通報が届きました", body)
        except Exception:
            # The report was committed. Do not turn a mail failure into a failed report.
            logger.warning("Could not send first blog report email (%s %s)", type(target).__name__, target.pk)

    transaction.on_commit(send)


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
        target.refresh_from_db(fields=["report_notice_level", "first_report_notified"])
        report, created = target.reports.get_or_create(
            reporter=request.user, defaults=form.cleaned_data,
        )
        if created:
            count = target.reports.count()
            if count == 1 and not target.first_report_notified:
                targets.update(first_report_notified=True)
                _schedule_first_report_mail(request, target, report)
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


@never_cache
@require_safe
def post_like_counts(request):
    """Refresh one page of public cards without exposing who liked them."""
    ids = request.GET.getlist("id")
    if not 1 <= len(ids) <= 20 or any(not re.fullmatch(r"[1-9][0-9]{0,17}", pk) for pk in ids):
        return JsonResponse({"error": "Invalid post ids"}, status=400)
    mine = Value(False)
    if request.user.is_authenticated:
        mine = Exists(PostLike.objects.filter(post_id=OuterRef("pk"), user=request.user))
    rows = Post.objects.filter(pk__in=ids, is_hidden=False).annotate(
        total=Count("likes"), mine=mine,
    ).values_list("pk", "total", "mine")
    return JsonResponse({str(pk): {"count": total, "liked": liked} for pk, total, liked in rows})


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
@transaction.atomic
def toggle_post_like(request, post_id):
    coordinate_rewards()
    return _set_like(request, lambda: get_object_or_404(Post.objects.select_for_update(), pk=post_id, is_hidden=False))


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


@never_cache
@require_safe
def private_detail(request, pk):
    entry = _owned_entry(request, pk)
    response = render(request, "blog/private_detail.html", {
        "entry": entry, "images": entry.images.only("pk").order_by("pk"),
        "has_video": PrivateVideo.objects.filter(post=entry).exists(),
    })
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


def _owned_entry(request, pk, lock=False):
    if not request.user.is_authenticated:
        raise Http404
    entries = PrivatePost.objects.select_for_update() if lock else PrivatePost.objects
    return get_object_or_404(entries, pk=pk, owner=request.user)


@never_cache
@require_safe
def private_image(request, pk):
    if not request.user.is_authenticated:
        raise Http404
    thumbnail = request.GET.get("thumbnail") == "1"
    fields = ("thumbnail",) if thumbnail else ("data", "content_type")
    image = get_object_or_404(PrivateImage.objects.only(*fields), pk=pk, post__owner=request.user)
    return HttpResponse(image.thumbnail if thumbnail else image.data,
                        content_type="image/webp" if thumbnail else image.content_type, headers={
        "X-Content-Type-Options": "nosniff",
        "Cross-Origin-Resource-Policy": "same-origin",
        "X-Robots-Tag": "noindex, nofollow",
    })


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def private_edit(request, pk):
    with transaction.atomic():
        entry = _owned_entry(request, pk, lock=request.method == "POST")
        form = PrivatePostEditForm(
            request.POST if request.method == "POST" else None,
            request.FILES if request.method == "POST" else None, instance=entry,
        )
        if request.method == "POST" and form.is_valid():
            form.save()
            return redirect(entry)
    return render(request, "blog/private_edit.html", {"form": form, "entry": entry})


@require_POST
def private_delete(request, pk):
    with transaction.atomic():
        _owned_entry(request, pk, lock=True).delete()
    return redirect(reverse("accounts:mypage") + "?tab=private")


@never_cache
@require_abuse_cache()
@require_http_methods(["GET", "HEAD", "POST"])
def private_publish(request, pk):
    try:
        with transaction.atomic():
            entry = _owned_entry(request, pk, lock=request.method == "POST")
            if request.method == "POST" and request.POST.get("confirm") == "publish":
                seconds = rate_limit(request, "post")
                if seconds:
                    return _limited(request, seconds, entry.get_absolute_url())
                post = Post(
                    title=entry.title, body=entry.body, video_url=entry.video_url,
                    author=request.user, name=request.user.username[:50],
                )
                extensions = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
                images = [
                    ContentFile(image.data, name=f"collection-{image.pk}.{extensions[image.content_type]}")
                    for image in entry.images.order_by("pk")
                ]
                if request.FILES or PrivateVideo.objects.filter(post=entry).exists():
                    return render(request, "blog/private_publish.html", {
                        "entry": entry,
                        "error": "動画ファイルを全体公開できません。保存済みの動画は引き続きプライベートで閲覧できます。",
                    }, status=400)
                seconds = reserve_content(
                    request, "post", [post.title, post.body, post.video_type], post.video_url,
                    images,
                )
                if seconds:
                    return _limited(request, seconds, entry.get_absolute_url(), DUPLICATE_MESSAGE)
                _save_post_with_images(post, images)
                entry.delete()
                return redirect(post)
    except PostImageUploadError:
        logger.exception("Failed to publish private collection image")
        return render(request, "blog/private_publish.html", {
            "entry": entry, "error": "画像を公開できませんでした。プライベート保存は維持されています。",
        }, status=503)
    return render(request, "blog/private_publish.html", {"entry": entry})


@never_cache
@require_safe
def private_video(request, pk):
    entry = _owned_entry(request, pk)
    video = get_object_or_404(PrivateVideo, post=entry)
    headers = {
        "Accept-Ranges": "bytes",
        "X-Content-Type-Options": "nosniff",
        "Cross-Origin-Resource-Policy": "same-origin",
        "X-Robots-Tag": "noindex, nofollow",
    }
    range_header = request.headers.get("Range")
    start, end = 0, video.size - 1
    if range_header:
        match = re.fullmatch(r"bytes=(\d{0,12})-(\d{0,12})", range_header)
        if match and any(match.groups()):
            lower, upper = match.groups()
            if lower:
                start = int(lower)
                end = min(end, int(upper)) if upper else end
            else:
                start = max(0, video.size - int(upper))
        if not match or not any(match.groups()) or start > end:
            headers["Content-Range"] = f"bytes */{video.size}"
            return HttpResponse(status=416, headers=headers)
        headers["Content-Range"] = f"bytes {start}-{end}/{video.size}"
    headers["Content-Length"] = str(end - start + 1)
    body = video.data[start:end + 1] if request.method == "GET" else b""
    return HttpResponse(body, status=206 if range_header else 200, content_type="video/mp4", headers=headers)
