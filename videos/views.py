import logging
import uuid
from urllib.parse import urlencode, urlsplit

from cloudinary import uploader
from cloudinary.exceptions import Error as CloudinaryError
from requests.exceptions import RequestException

from django import forms
from accounts.reward_source import coordinate_rewards
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse, HttpResponseNotFound, JsonResponse
from django.template.loader import render_to_string
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import Resolver404, resolve, reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.models import Job, JobCategory, Profile, Tag
from accounts.profile_catalog import available_choices, catalog_groups
from accounts.spirit import grant_if_complete, lock_profile_owner, schedule_celebration
from accounts.utils import save_page_log
from advertisements.utils import get_random_advertisements
from myproject.error_notifications import capture_recruit_save_failure
from myproject.staging_storage import StagingQuotaExceeded

from . import staging_media
from .context_processors import unread_recruit_messages
from .forms import RecruitFieldsForm, SearchableRecruitFieldsForm
from .models import (
    PostVideo, PostVideoComment, PostVideoImage, PostVideoLike, Recruit, RecruitBlock,
    RecruitChatMessage, RecruitChatRead, RecruitChatRoom, RecruitFavorite, RecruitParticipant,
    RecruitPreference, RecruitReport, RecruitWaitlist,
)
from .recruit_access import (
    PREFECTURES, accepting_applications, blocked_ids, can_access_private,
    is_blocked, lock_recruit, meeting_candidates, can_access_chat, signal_access_change, visible_recruits,
)
from .recruit_discovery import (
    audience_visible_recruits, discover_recruits, filter_recruits, limited_integer, with_profile_matches,
    with_target_requirements, with_viewer_state,
)
from .recruit_notifications import notify_meeting_released, notify_participants, notify_users
from .recruit_safety import within_limit
from .recruit_drafts import copy_public_fields, create_token, draft_fields
from .recruit_areas import checked_municipality
from .recruit_profile import (
    AGE_BANDS, MODE_CHOICES, RECRUIT_GENDERS, age_band_mask, audience_choices, audience_matches,
    choices_for_editor, demographic_allowed, read_audience,
)
from .recruit_publication import MEETING_RELEASE_CHOICES, can_view_meeting, has_meeting_window, meeting_is_released


User = get_user_model()
logger = logging.getLogger(__name__)

# =========================
# 🔐 募集参加条件チェック
# =========================
def can_apply_with_profile(user, recruit):
    if user.pk == recruit.user_id:
        return True
    if recruit.verified_only and not user.is_verified:
        return False
    if recruit.audience_mode in ("none", "preferred"):
        return True
    profile = getattr(user, "profile", None)
    if recruit.audience_mode == "required" and not audience_matches(user, recruit):
        return False
    if recruit.target_gender != "all" and (
        not demographic_allowed(profile, "gender") or recruit.target_gender != RECRUIT_GENDERS.get(user.gender)
    ):
        return False
    if recruit.required_age_bands and (
        not demographic_allowed(profile, "age") or not (recruit.required_age_bands & age_band_mask(user))
    ):
        return False
    if recruit.required_residence_prefecture:
        # An existing recruitment residence setting was supplied specifically for this purpose.
        residence = RecruitPreference.objects.filter(user=user).first()
        if not residence or not residence.residence_matching or residence.residence_prefecture != recruit.required_residence_prefecture:
            return False
        if recruit.required_residence_municipality and residence.residence_municipality != recruit.required_residence_municipality:
            return False

    categories = {category.pk for category in recruit.required_job_categories.all()}
    jobs = {job.pk for job in recruit.required_jobs.all()}
    tags = {tag.pk for tag in recruit.required_tags.all()}
    if not (categories or jobs or tags):
        return True

    try:
        profile = user.profile
    except Profile.DoesNotExist:
        return False
    if (categories or jobs) and not (
        profile.allow_matching and profile.job_id and (profile.job_id in jobs or profile.job.category_id in categories)
    ):
        return False
    return not tags or (
        (profile.show_tags or profile.allow_matching)
        and profile.profile_tags.filter(tag_id__in=tags, level__in=(1, 2, 3)).exists()
    )


def recruitment_restricted(user):
    return RecruitPreference.objects.filter(user=user, restricted=True).exists()

def eligible_recruits(queryset, user):
    if not user.is_authenticated or not user.is_active or recruitment_restricted(user):
        return queryset.none()
    now = timezone.now()
    if not user.is_verified:
        queryset = queryset.filter(verified_only=False)
    return audience_visible_recruits(visible_recruits(queryset, user), user).filter(
        status="open", is_active=True, approved_total__lt=F("max_people"),
    ).exclude(user=user).filter(
        Q(start_time__isnull=True) | Q(start_time__gt=now),
        Q(end_time__isnull=True) | Q(end_time__gt=now),
        Q(expires_at__isnull=True) | Q(expires_at__gt=now),
        Q(viewer_status__isnull=True) | Q(viewer_status="cancelled"),
    )


@never_cache
def feed(request):
    if request.user.is_authenticated:
        save_page_log(request, "feed")

    target_post_id = limited_integer(request.GET.get("post"), max_value=2147483647)
    mode = request.GET.get("mode", request.session.get("feed_mode", "all"))
    if target_post_id:
        mode = "posts"
    if mode not in ("all", "posts", "recruits", "nearby"):
        mode = "all"
    if "mode" in request.GET and request.session.get("feed_mode") != mode:
        request.session["feed_mode"] = mode

    if mode == "recruits" and request.user.is_authenticated:
        if request.GET.get("reuse") == "1":
            saved = request.session.get("recruit_search_filters", {})
            return redirect(f"{reverse('feed')}?{urlencode({'mode': 'recruits', **saved})}")
        if request.GET.get("remember") == "1":
            keys = (
                "prefecture", "municipality", "category", "day", "date", "capacity", "remaining",
                "tag", "job_category", "sort", "available", "eligible", "matching", "nearby", "favorites",
                "occupation_match", "industry_match", "tag_match",
            )
            request.session["recruit_search_filters"] = {
                key: request.GET[key][:40] for key in keys if request.GET.get(key)
            }

    legacy_search = any(key in request.GET for key in (
        "matching", "favorites", "capacity", "remaining", "available", "occupation_match", "industry_match", "tag_match",
    )) or request.GET.get("sort") == "match" or request.GET.get("day") == "now"
    # The old location picker submitted a municipality scoped to its prefecture.
    legacy_city = "search_version" not in request.GET and bool(
        request.GET.get("prefecture") and request.GET.get("municipality")
    ) and len(request.GET.getlist("prefecture")) == len(request.GET.getlist("municipality")) == 1
    if mode == "recruits" and not (legacy_search or legacy_city):
        from .recruit_search import search_recruits

        return search_recruits(request)

    recruit_only = mode in ("nearby", "recruits")
    filters = request.GET.copy()
    filters.pop("residence", None)
    if mode == "nearby" and request.GET.get("residence") == "1" and request.user.is_authenticated:
        residence = RecruitPreference.objects.filter(user=request.user).values(
            "residence_prefecture", "residence_municipality",
        ).first()
        if residence and residence["residence_prefecture"] in PREFECTURES:
            filters["prefecture"] = residence["residence_prefecture"]
            filters["municipality"] = residence["residence_municipality"]
    needs_area = mode == "nearby" and filters.get("prefecture") not in PREFECTURES

    posts = PostVideo.objects.none()
    if not recruit_only:
        post_likes = PostVideoLike.objects.filter(post_id=OuterRef("pk")).order_by().values("post_id")
        user_likes = User.objects.filter(pk=OuterRef("user_id")).order_by().values("pk")
        posts = (
            PostVideo.objects.select_related("user", "user__profile")
            .prefetch_related("images")
            .annotate(
                likes_total=Coalesce(Subquery(post_likes.annotate(total=Count("pk")).values("total")), Value(0)),
                user_likes=Coalesce(Subquery(user_likes.annotate(total=Count("received_likes")).values("total")), Value(0)),
            )
            .order_by("-created_at", "-pk")
        )
    recruits = Recruit.objects.none()
    if mode != "posts" and not needs_area:
        approved = RecruitParticipant.objects.filter(
            recruit_id=OuterRef("pk"), status="approved",
        ).order_by().values("recruit_id").annotate(total=Count("pk")).values("total")
        recruits = with_target_requirements(discover_recruits(request.user)).select_related(
            "user", "user__profile",
        ).defer(
            "place", "latitude", "longitude", "online_join_details",
        ).annotate(approved_total=Coalesce(Subquery(approved), Value(0)))
        if request.user.is_authenticated:
            recruits = with_viewer_state(recruits, request.user)
            if recruit_only:
                recruits = with_profile_matches(recruits, request.user)
        else:
            recruits = recruits.filter(status="open", target_gender="all")
        if recruit_only:
            recruits = filter_recruits(recruits, filters, request.user)
            if request.GET.get("eligible") == "1":
                recruits = eligible_recruits(recruits, request.user)
                if not getattr(request.user, "is_verified", False):
                    recruits = recruits.filter(verified_only=False)

    params = filters.copy()
    params.pop("page", None)
    params.pop("post", None)
    params["mode"] = mode
    recruit_order = ["-created_at", "-pk"]
    if recruit_only and request.GET.get("sort") == "event":
        recruit_order = [F("start_time").asc(nulls_last=True), "pk"]
    elif recruit_only and request.GET.get("sort") == "match" and request.user.is_authenticated:
        recruit_order = ["-profile_match_score", *recruit_order]
    requested_page = limited_integer(request.GET.get("page")) or 1
    if target_post_id:
        target = PostVideo.objects.filter(pk=target_post_id).values("pk", "created_at").first()
        if target:
            newer_posts = PostVideo.objects.filter(
                Q(created_at__gt=target["created_at"])
                | Q(created_at=target["created_at"], pk__gt=target_post_id)
            ).count()
            requested_page = newer_posts // 18 + 1
    recruit_page = Paginator(recruits.order_by(*recruit_order), 6 if mode == "all" else 18).get_page(requested_page)
    post_page = Paginator(posts, 18).get_page(requested_page)
    # An exhausted stream contributes no records on later mixed pages.
    page_count = max(recruit_page.paginator.num_pages, post_page.paginator.num_pages)
    page_number = min(requested_page, page_count)
    post_items = list(post_page) if post_page.number == page_number else []
    recruit_items = iter(recruit_page if recruit_page.number == page_number else [])
    liked_ids = set()
    if post_items and request.user.is_authenticated:
        liked_ids = set(PostVideoLike.objects.filter(user=request.user, post__in=post_items).values_list("post_id", flat=True))

    advertisements = list(get_random_advertisements("feed"))
    feed_items = []
    ad_index = 0

    def add_ad():
        nonlocal ad_index
        if advertisements:
            feed_items.append({"type": "ad", "data": advertisements[ad_index % len(advertisements)]})
            ad_index += 1

    for index, post in enumerate(post_items, 1):
        feed_items.append({"type": "post", "data": post})
        if index % 3 == 0:
            recruit = next(recruit_items, None)
            if recruit:
                feed_items.append({"type": "recruit", "data": recruit})
        if index % 5 == 0:
            add_ad()

    for index, recruit in enumerate(recruit_items, 1):
        feed_items.append({"type": "recruit", "data": recruit})
        if index % 5 == 0:
            add_ad()

    return render(request, "videos/feed.html", {
        "feed_items": feed_items,
        "staging_feed_media": staging_media.enabled(),
        "liked_ids": liked_ids,
        "is_feed": True,
        "feed_mode": mode,
        "focus_post": target_post_id,
        "feed_query": params.urlencode(),
        "previous_page": page_number - 1 if page_number > 1 else None,
        "next_page": page_number + 1 if page_number < page_count else None,
        "prefectures": PREFECTURES,
        "category_choices": Recruit.CATEGORY_CHOICES,
        "filters": filters,
        "recruit_only": recruit_only,
        "needs_area": needs_area,
        "filter_jobs": available_choices(JobCategory.objects.order_by("order", "pk")) if recruit_only else (),
        "filter_tags": catalog_groups("tag") if recruit_only else (),
    })


# =========================
# ⬆️ アップロード
# =========================
@login_required
def upload(request):
    if request.method != "POST":
        return render(request, "videos/upload.html")

    caption = request.POST.get("caption", "")
    media_type = request.POST.get("media_type") or "image"
    images = request.FILES.getlist("media")
    protected_media = staging_media.enabled()
    status = 400

    if media_type == "video":
        error = "動画アップロードは準備中です。画像またはテキストを投稿できます。"
    elif media_type != "image" or request.FILES.keys() - {"media"}:
        error = "画像またはテキストを投稿してください。"
    elif "\x00" in caption or len(caption) > 20000:
        error = "本文は20,000文字以内で入力してください。"
    elif not images and not caption.strip():
        error = "本文を入力するか、画像を選択してください。"
    elif protected_media and (len(images) > 6 or any(item.size > staging_media.MAX_BYTES for item in images)):
        error = "検証環境では画像は6枚まで、1枚20MBまでです。"
    else:
        assets = []
        saved = False
        try:
            validator = forms.ImageField(error_messages={"invalid_image": "有効な画像ファイルを選択してください。"})
            for image in images:
                validator.clean(image)
            for image in images:
                if protected_media:
                    asset = staging_media.save_original(image, "image")
                else:
                    asset = uploader.upload_resource(image, type="upload", resource_type="image")
                assets.append(asset)
            with transaction.atomic():
                # The existing image card also renders text-only posts.
                post = PostVideo(user=request.user, media_type="image", caption=caption)
                post.reward_nonce = request.POST.get("reward_nonce")
                post.reward_media = " ".join(f"{image.name}:{image.size}" for image in images)
                post.save()
                PostVideoImage.objects.bulk_create([
                    PostVideoImage(post=post, image=asset) for asset in assets
                ])
            saved = True
        except ValidationError as exc:
            error = exc.messages[0]
        except (DatabaseError, CloudinaryError, RequestException, OSError):
            logger.error("Feed post save failed")
            error = "投稿を保存できませんでした。少し待ってからお試しください。"
            status = 503
        finally:
            if not saved:
                for asset in assets:
                    try:
                        if protected_media and getattr(settings, "STAGING_LOCAL_MEDIA", False):
                            default_storage.delete(f"{asset.public_id}.{asset.format}")
                        else:
                            uploader.destroy(asset.public_id, type=asset.type, resource_type="image")
                    except (CloudinaryError, RequestException, OSError):
                        logger.error("Feed image cleanup failed")
        if saved:
            messages.success(request, "投稿しました。")
            return redirect("feed")

    return render(request, "videos/upload.html", {"error": error, "caption": caption}, status=status)


# =========================
# ❤️ Feedいいね
# =========================
@never_cache
@require_http_methods(["GET", "POST"])
def toggle_like(request, post_id):
    if not request.user.is_authenticated:
        return JsonResponse({
            "authenticated": False,
            "login_url": reverse("accounts:login"),
        }, status=401)

    desired = request.POST.get("liked", "1")
    if request.method == "POST" and desired not in ("0", "1"):
        return JsonResponse({"error": "いいねの状態を確認してください。"}, status=400)
    try:
        with transaction.atomic():
            posts = PostVideo.objects.filter(user__is_active=True)
            if request.method == "POST":
                coordinate_rewards()
                posts = posts.select_for_update(of=("self",))
            post = get_object_or_404(posts, pk=post_id)
            if is_blocked(request.user.pk, post.user_id):
                raise Http404
            likes = post.likes.filter(user=request.user)
            created = False
            if request.method == "POST":
                if not within_limit("feed-like", request.user.pk, 60, 60):
                    return JsonResponse({"error": "時間をおいて再度お試しください。"}, status=429)
                if desired == "1":
                    _, created = post.likes.get_or_create(user=request.user)
                else:
                    likes.delete()
            payload = {
                "authenticated": True,
                "liked": likes.exists(),
                "already_liked": not created and desired == "1",
                "count": post.likes.count(),
            }
    except DatabaseError:
        return JsonResponse({"error": "いいねの状態を確認できませんでした。"}, status=503)
    return JsonResponse(payload)


# =========================
# 💬 コメント取得
# =========================
def get_comments(request, post_id):
    comments = PostVideoComment.objects.filter(
        post_id=post_id
    ).select_related("user").order_by("-created_at")[:30]

    data = [
        {
            "user": c.user.username,
            "icon": c.user.get_profile_image(),
            "text": c.text,
            "profile_url": (
                "/accounts/mypage/"
                if request.user.is_authenticated and c.user == request.user
                else f"/accounts/users/{c.user.username}/"
            ),
        }
        for c in comments
    ]

    return JsonResponse({"comments": data})


# =========================
# 💬 コメント投稿
# =========================
@login_required
@require_POST
def add_comment(request, post_id):

    text = request.POST.get("text", "").strip()

    if not text:
        return JsonResponse({"error": "empty"}, status=400)
    if len(text) > 20000 or "\x00" in text:
        return JsonResponse({"error": "コメントは20,000文字以内で入力してください。"}, status=400)

    post = get_object_or_404(PostVideo, pk=post_id, user__is_active=True)
    if is_blocked(request.user.pk, post.user_id):
        raise Http404
    if not within_limit("feed-comment", request.user.pk, getattr(settings, "SPIRIT_COMMENT_PER_MINUTE", 30), 60):
        return JsonResponse({"error": "時間をおいて再度お試しください。"}, status=429)
    comment = PostVideoComment(
        user=request.user,
        post=post,
        text=text
    )

    comment.reward_nonce = request.POST.get("reward_nonce")
    comment.save()

    # 🔥 高速カウント
    count = PostVideoComment.objects.filter(post_id=post_id).count()

    return JsonResponse({
        "user": request.user.username,
        "icon": request.user.get_profile_image(),
        "text": comment.text,
        "count": count,
        "profile_url": "/accounts/mypage/",
    })

# =========================
# 🔥 ユーザーフィード
# =========================
def user_video_feed(request, username):
    if "\x00" in username or len(username) > User._meta.get_field("username").max_length:
        raise Http404
    user = get_object_or_404(User, username=username)
    queryset = (
        PostVideo.objects.filter(user=user)
        .select_related("user", "user__profile")
        .prefetch_related("images")
        .order_by("-created_at", "-pk")
    )
    paginator = Paginator(queryset, 18)
    start = limited_integer(request.GET.get("start")) or 0
    if "start" in request.GET:
        if start >= paginator.count:
            start = 0
        page_number = start // paginator.per_page + 1
    else:
        page_number = limited_integer(request.GET.get("page")) or 1

    page = paginator.get_page(page_number)
    posts = list(page)
    liked_ids = set()
    if posts and request.user.is_authenticated:
        liked_ids = set(
            PostVideoLike.objects.filter(user=request.user, post__in=posts)
            .values_list("post_id", flat=True)
        )
    return render(request, "videos/feed.html", {
        "staging_feed_media": staging_media.enabled(),
        "feed_items": [{"type": "post", "data": post} for post in posts],
        "liked_ids": liked_ids,
        "focus_post": posts[start % paginator.per_page].pk if start else None,
        "previous_page": page.previous_page_number() if page.has_previous() else None,
        "next_page": page.next_page_number() if page.has_next() else None,
    })

# =========================
# 🤝 新規募集作成
# =========================

def recruit_condition_selections(post, mode, recruit=None):
    selections = {}
    for field, model in (
        ("required_job_categories", JobCategory),
        ("required_jobs", Job),
        ("required_tags", Tag),
        ("preferred_job_categories", JobCategory),
        ("preferred_tags", Tag),
    ):
        values = set() if mode == "none" else {limited_integer(value) for value in post.getlist(field)}
        retained = getattr(recruit, field).values("pk") if recruit and values else ()
        if None in values or available_choices(model.objects.filter(pk__in=values), retained).count() != len(values):
            raise ValidationError("職業・趣味は一覧から選択してください。")
        selections[field] = values
    return selections


def read_recruit_audience(request, fields, recruit=None):
    audience, industries = read_audience(request.POST, recruit)
    mode = audience["audience_mode"]
    conditions = recruit_condition_selections(request.POST, mode, recruit)
    if mode in ("preferred", "required") and not (
        industries or any(value for key, value in audience.items() if key != "audience_mode")
        or fields["target_gender"] != "all" or fields["required_age_bands"]
        or fields["required_residence_prefecture"]
        or any(values for key, values in conditions.items() if mode == "preferred" or key.startswith("required_"))
    ):
        raise ValidationError("プロフィールの対象条件を選択してください。")
    return audience, industries, conditions


def save_recruit_conditions(recruit, conditions, industries):
    for field, ids in conditions.items():
        getattr(recruit, field).set(ids)
    recruit.audience_industries.set(industries)


def read_recruit_fields(request, *, new_recruit=False):
    post = request.POST
    form = RecruitFieldsForm(post, request.FILES, new_recruit=new_recruit)
    if not form.is_valid():
        raise ValidationError({
            name: [f"{form.fields[name].label}：{message}" if name in form.fields else message
                   for message in errors]
            for name, errors in form.errors.items()
        })
    fields = form.cleaned_data
    if fields["verified_only"] and not request.user.is_verified:
        raise ValidationError({"verified_only": "本人確認済みの募集主だけが設定できます。"})
    # Clients that predate these controls must not clear existing metadata on edit.
    if not new_recruit and "search_fields" not in post:
        for name in SearchableRecruitFieldsForm.base_fields:
            if name not in post:
                fields.pop(name, None)
    if not fields["image"]:
        fields.pop("image")
    residence = post.get("required_residence_prefecture", "")
    if residence and residence not in PREFECTURES:
        raise ValidationError("対象の居住都道府県を選択してください。")
    fields["required_residence_prefecture"] = residence
    fields["required_residence_municipality"] = checked_municipality(post.get("required_residence_municipality", ""), residence)
    selected_bands = set(post.getlist("required_age_bands"))
    if selected_bands - {str(bit) for bit, _, _ in AGE_BANDS}:
        raise ValidationError("募集の年齢層を選択肢から指定してください。")
    fields["required_age_bands"] = sum(bit for bit, _, _ in AGE_BANDS if str(bit) in selected_bands)
    if post.get("audience_mode") == "none":
        fields.update(target_gender="all", required_age_bands=0,
                      required_residence_prefecture="", required_residence_municipality="")
    return fields


def recruit_schedule_fields(recruit=None, draft=None, field_errors=None):
    draft = draft or {}
    field_errors = field_errors or {}
    fields = []
    for name, label in (("start_time", "開催日時"), ("end_time", "終了予定日時"), ("expires_at", "応募締切日時")):
        stored = getattr(recruit, name, None)
        initial = timezone.localtime(stored).replace(tzinfo=None).isoformat() if stored else ""
        fields.append((name, label, draft.get(name, [initial])[0], field_errors.get(name, ())))
    return fields


def recruit_form_context(recruit=None):
    context = {
        "category_choices": Recruit.CATEGORY_CHOICES,
        "gender_choices": Recruit.GENDER_CHOICES,
        "audience_modes": MODE_CHOICES,
        "selected_audience_mode": recruit.audience_mode if recruit else "none",
        "audience_choices": choices_for_editor(recruit),
        "audience_industry_ids": set(recruit.audience_industries.values_list("pk", flat=True)) if recruit else set(),
        "meeting_release_choices": MEETING_RELEASE_CHOICES,
        "meeting_sharing_enabled": settings.RECRUIT_SHARE_MEETING_DETAILS,
        "age_bands": [(bit, f"{lower}〜{upper}歳" if upper else f"{lower}歳以上",
                       bool(recruit and recruit.required_age_bands & bit)) for bit, lower, upper in AGE_BANDS],
        "prefectures": PREFECTURES,
        "hide_external_ads": True,
    }
    if recruit:
        context.update(
            recruit=recruit,
            required_category_ids=set(recruit.required_job_categories.values_list("pk", flat=True)),
            required_job_ids=set(recruit.required_jobs.values_list("pk", flat=True)),
            required_tag_ids=set(recruit.required_tags.values_list("pk", flat=True)),
            preferred_category_ids=set(recruit.preferred_job_categories.values_list("pk", flat=True)),
            preferred_tag_ids=set(recruit.preferred_tags.values_list("pk", flat=True)),
        )
    context["job_categories"] = catalog_groups(
        "job", context["audience_industry_ids"] | context.get("required_category_ids", set())
        | context.get("preferred_category_ids", set()), context.get("required_job_ids", ()),
    )
    context["tag_categories"] = catalog_groups(
        "tag", retained_items=context.get("required_tag_ids", set()) | context.get("preferred_tag_ids", set()),
    )
    return context


RECRUIT_SAVE_ERRORS = (DatabaseError, CloudinaryError, RequestException, OSError, StagingQuotaExceeded)


def cleanup_new_recruit_image(image):
    """Try cleanup only for a new, known image whose lack of references is confirmed."""
    if image is None:
        return True
    try:
        # A commit can succeed even when its acknowledgement is lost.
        if not Recruit.objects.filter(image=image.name).exists():
            image.delete(save=False)
        return True
    except RECRUIT_SAVE_ERRORS:
        return False


def render_recruit_save_failure(request, template, context):
    try:
        return render(request, template, context(), status=503)
    except DatabaseError:
        # An unavailable catalog or context processor must not mask the
        # original save failure. This page has no request context or DB reads.
        return HttpResponse(
            render_to_string("videos/recruit_save_unavailable.html"), status=503,
        )


@never_cache
@login_required
@sensitive_post_parameters("online_join_details")
def recruit_create(request):
    draft_key = f"recruit-draft:{request.user.pk}"
    def render_create(initial, token, errors=(), status=200, invalid_fields=(), field_errors=None):
        return render(request, "videos/recruit_create.html", {
            **recruit_form_context(), "draft_fields": initial, "creation_token": token,
            "photo_needs_reselection": settings.RECRUIT_PHOTO_UPLOAD_ENABLED and bool(request.FILES),
            "recruit_errors": errors, "invalid_fields": invalid_fields,
            "schedule_fields": recruit_schedule_fields(draft=initial, field_errors=field_errors),
        }, status=status)

    if request.method != "POST":
        initial = request.session.get(draft_key, {})
        copy_id = limited_integer(request.GET.get("copy"))
        if copy_id:
            source = get_object_or_404(Recruit, user=request.user, pk=copy_id)
            initial = copy_public_fields(source)
        return render_create(initial, uuid.uuid4())
    if request.POST.get("action") == "discard_draft":
        request.session.pop(draft_key, None)
        messages.success(request, "下書きを削除しました。")
        return redirect("recruit_management")
    if recruitment_restricted(request.user):
        return JsonResponse({"error": "現在、募集を新規作成できません。"}, status=403)
    if request.POST.get("action") == "draft":
        request.session[draft_key] = draft_fields(request.POST)
        messages.success(request, "下書きを保存しました。")
        return redirect("recruit_management")

    token = None
    saved_image = None
    stage = "lookup"
    try:
        token = create_token(request.POST.get("creation_token"))
        if token:
            duplicate = Recruit.objects.filter(user=request.user, creation_token=token).first()
            if duplicate:
                return redirect("recruit_detail", pk=duplicate.pk)
        stage = "validate"
        fields = read_recruit_fields(request, new_recruit=True)
        audience, industries, conditions = read_recruit_audience(request, fields)
        fields.update(audience)
        if not within_limit("create", request.user.pk, 5, 3600):
            return render_create(draft_fields(request.POST), token or uuid.uuid4(),
                                 ["募集の作成回数が上限に達しました。少し待ってからお試しください。"], 429)
        photo = fields.pop("image", None)
        stage = "write_recruit"
        with transaction.atomic():
            if token:
                recruit, created = Recruit.objects.get_or_create(user=request.user, creation_token=token, defaults=fields)
            else:
                recruit, created = Recruit.objects.create(user=request.user, **fields), True
            if created:
                stage = "save_conditions"
                save_recruit_conditions(recruit, conditions, industries)
                if photo:
                    stage = "save_image"
                    recruit.image.save(photo.name, photo.file, save=False)
                    saved_image = recruit.image
                    stage = "save_image_reference"
                    recruit.save(update_fields=["image"])
            stage = "commit"
    except ValidationError as error:
        return render_create(draft_fields(request.POST), token or uuid.uuid4(), error.messages, 400,
                             list(getattr(error, "error_dict", ())), getattr(error, "message_dict", {}))
    except RECRUIT_SAVE_ERRORS:
        cleanup_pending = stage == "save_image" or not cleanup_new_recruit_image(saved_image)
        capture_recruit_save_failure(request, "create", stage, cleanup_pending=cleanup_pending)
        return render_recruit_save_failure(request, "videos/recruit_create.html", lambda: {
            **recruit_form_context(),
            "draft_fields": draft_fields(request.POST),
            "creation_token": token or uuid.uuid4(),
            "schedule_fields": recruit_schedule_fields(draft=draft_fields(request.POST)),
            "recruit_errors": ["募集を保存できませんでした。時間をおいてもう一度お試しください。"],
            "photo_needs_reselection": settings.RECRUIT_PHOTO_UPLOAD_ENABLED and bool(request.FILES),
        })
    request.session.pop(draft_key, None)
    messages.success(request, "募集を作成しました。")
    return redirect("recruit_detail", pk=recruit.pk)


@never_cache
@login_required
@sensitive_post_parameters("online_join_details")
def recruit_edit(request, pk):
    queryset = Recruit.objects.filter(user=request.user)
    recruit = get_object_or_404(queryset, pk=pk)
    if recruit.status in ("closed", "cancel"):
        messages.error(request, "終了または中止した募集は編集できません。")
        return redirect("recruit_detail", pk=pk)
    draft_key = f"recruit-edit:{request.user.pk}:{pk}"
    if request.method != "POST":
        draft = request.session.pop(draft_key, {})
        return render(request, "videos/recruit_edit.html", {
            **recruit_form_context(recruit), "draft_fields": draft,
            "schedule_fields": recruit_schedule_fields(recruit, draft),
        })
    if not within_limit("edit", request.user.pk, 30, 3600):
        return JsonResponse({"error": "募集の編集回数が上限に達しました。"}, status=429)
    def render_invalid(errors, field_errors=None):
        draft = draft_fields(request.POST)
        request.session[draft_key] = draft
        return render(request, "videos/recruit_edit.html", {
            **recruit_form_context(original), "draft_fields": draft,
            "recruit_errors": errors, "schedule_fields": recruit_schedule_fields(original, draft, field_errors),
        }, status=400)

    original = recruit
    saved_image = None
    stage = "validate"
    try:
        fields = read_recruit_fields(request)
        photo = fields.pop("image", None)
        stage = "lookup"
        with transaction.atomic():
            recruit = lock_recruit(queryset, pk=pk)
            if recruit.status in ("closed", "cancel"):
                messages.error(request, "終了または中止した募集は編集できません。")
                return redirect("recruit_detail", pk=pk)
            try:
                stage = "validate"
                audience, industries, conditions = read_recruit_audience(request, fields, recruit)
                fields.update(audience)
            except ValidationError as error:
                return render_invalid(error.messages)
            approved_count = recruit.approved_count
            if fields["max_people"] < approved_count:
                request.session[draft_key] = draft_fields(request.POST)
                messages.error(request, f"参加確定の{approved_count}人より少ない人数には変更できません。")
                return redirect("recruit_edit", pk=pk)

            # Free-form legacy area data stays in storage and remains hidden.
            if not fields["prefecture"] and recruit.prefecture and not recruit.public_area:
                fields.pop("prefecture")
            time_changed = any(getattr(recruit, name) != fields[name] for name in ("start_time", "end_time"))
            location_changed = any(getattr(recruit, name) != fields[name] for name in ("place", "latitude", "longitude"))
            online_changed = any(name in fields and fields[name] != getattr(recruit, name)
                                 for name in ("event_format", "online_join_details"))
            was_full = recruit.status == "full"
            if location_changed or online_changed:
                fields["meeting_paused"] = True
            if time_changed or location_changed or online_changed or recruit.meeting_release != fields["meeting_release"]:
                fields["meeting_published"] = False
                fields["meeting_notification_sent"] = False
            if recruit.subcategory and "subcategory" not in fields and fields["category"] != recruit.category:
                fields["subcategory"] = ""
            for name, value in fields.items():
                setattr(recruit, name, value)
            recruit.status = "full" if approved_count >= recruit.max_people else "open"
            stage = "write_recruit"
            recruit.save(update_fields=[*fields, "status", "updated_at"])
            stage = "save_conditions"
            save_recruit_conditions(recruit, conditions, industries)
            stage = "update_participation"
            if time_changed:
                recruit.participants.filter(attendance_confirmed=True).update(attendance_confirmed=False)
            stage = "notify"
            if was_full and recruit.status == "open":
                notify_waitlist(recruit)
            if not recruit.is_moderated and (time_changed or location_changed or online_changed):
                changed = [label for condition, label in (
                    (time_changed, "開催日時"), (location_changed, "集合場所"),
                    (online_changed, "開催形式・オンライン参加情報"),
                ) if condition]
                notify_participants(recruit, f"参加予定の募集の{'・'.join(changed)}が変更されました。")
            if not was_full and recruit.status == "full":
                notify_users([recruit.user_id], "作成した募集が満員になりました。")
            if photo:
                stage = "save_image"
                recruit.image.save(photo.name, photo.file, save=False)
                saved_image = recruit.image
                stage = "save_image_reference"
                recruit.save(update_fields=["image"])
            stage = "commit"
    except ValidationError as error:
        return render_invalid(error.messages, getattr(error, "message_dict", {}))

    except RECRUIT_SAVE_ERRORS:
        cleanup_pending = stage == "save_image" or not cleanup_new_recruit_image(saved_image)
        capture_recruit_save_failure(request, "edit", stage, cleanup_pending=cleanup_pending)
        return render_recruit_save_failure(request, "videos/recruit_edit.html", lambda: {
            **recruit_form_context(original),
            "draft_fields": draft_fields(request.POST),
            "save_failed": True,
            "photo_needs_reselection": settings.RECRUIT_PHOTO_UPLOAD_ENABLED and bool(request.FILES),
            "schedule_fields": recruit_schedule_fields(original, draft_fields(request.POST)),
        })
    request.session.pop(draft_key, None)
    messages.success(request, "募集内容を更新しました。")
    return redirect("recruit_detail", pk=pk)


# =========================
# 🛑 募集終了
# =========================
@login_required
@require_POST
@transaction.atomic
def close_recruit(request, pk):

    recruit = lock_recruit(Recruit.objects.filter(user=request.user), pk=pk)

    # すでに終了
    if recruit.status == "closed":
        messages.warning(
            request,
            "この募集はすでに終了しています。"
        )
        return redirect(
            "recruit_management"
        )

    # 中止済み
    if recruit.status == "cancel":
        messages.warning(
            request,
            "中止された募集は「終了」に変更できません。"
            "再開してから終了してください。"
        )
        return redirect(
            "recruit_management"
        )

    recruit.status = "closed"
    recruit.is_active = False

    recruit.save(
        update_fields=[
            "status",
            "is_active",
            "updated_at",
        ]
    )

    signal_access_change(f"recruit_chat_{recruit.pk}")
    messages.success(
        request,
        "募集を終了しました。"
    )

    return redirect(
        "recruit_management"
    )

# =========================
# ❌ 募集中止
# =========================
@login_required
@require_POST
@transaction.atomic
def cancel_recruit(request, pk):

    recruit = lock_recruit(Recruit.objects.filter(user=request.user), pk=pk)

    if recruit.status in ["closed", "cancel"]:

        messages.warning(
            request,
            "この募集はすでに終了しています。"
        )

        return redirect(
            "recruit_detail",
            pk=recruit.pk
        )

    # =========================
    # 応募者処理
    # =========================
    participant_action = request.POST.get("participant_action", "keep")

    notify_participants(recruit, "応募または参加予定の募集が中止になりました。", ("approved", "pending"),
                        target_url=reverse("recruit_management"))
    if participant_action == "reset":

        # 応募者をキャンセル扱い
        RecruitParticipant.objects.filter(
            recruit=recruit,
        ).update(
            status="cancelled"
        )

        recruit.cancel_keep_participants = False

        message = (
            "募集を中止しました。"
            "応募者はリセットされました。"
        )

    else:

        # 応募者をそのまま保持
        recruit.cancel_keep_participants = True

        message = (
            "募集を中止しました。"
            "応募者情報を保持しています。"
        )

    # =========================
    # 募集を中止
    # =========================
    recruit.status = "cancel"
    recruit.is_active = False
    recruit.meeting_paused = True
    recruit.meeting_published = False
    recruit.meeting_notification_sent = False

    recruit.save(
        update_fields=[
            "status",
            "is_active",
            "cancel_keep_participants",
            "meeting_paused",
            "meeting_published",
            "meeting_notification_sent",
            "updated_at",
        ]
    )

    signal_access_change(f"recruit_chat_{recruit.pk}")
    messages.success(
        request,
        message,
    )

    return redirect(
        "recruit_detail",
        pk=recruit.pk
    )

# =========================
# 🔄 募集再開
# =========================
@login_required
@require_POST
@transaction.atomic
def reopen_recruit(request, pk):

    recruit = lock_recruit(Recruit.objects.filter(user=request.user), pk=pk)

    if recruit.status != "cancel" or recruit.is_moderated or recruitment_restricted(request.user):
        raise Http404

    # =========================
    # 応募者をリセットした中止だった場合
    # =========================
    if not recruit.cancel_keep_participants:

        RecruitParticipant.objects.filter(
            recruit=recruit,
        ).update(
            status="cancelled"
        )

    # =========================
    # 募集再開
    # =========================
    recruit.status = "full" if recruit.approved_count >= recruit.max_people else "open"
    recruit.is_active = True

    recruit.save(
        update_fields=[
            "status",
            "is_active",
            "updated_at",
        ]
    )

    # =========================
    # メッセージ
    # =========================
    if recruit.cancel_keep_participants:

        messages.success(
            request,
            "募集を再開しました。"
            "以前の応募者情報を保持しています。"
        )

    else:

        messages.success(
            request,
            "募集を再開しました。"
            "以前の応募者はリセットされ、新たに応募を受け付けます。"
        )

    return redirect(
        "recruit_management"
    )

# =========================
# 🤝 募集詳細
# =========================
@never_cache
@login_required
def recruit_detail(request, pk):
    user = request.user
    queryset = Recruit.objects.defer("place", "latitude", "longitude")
    recruit = get_object_or_404(queryset, pk=pk)
    if recruit.user_id != user.pk and not audience_visible_recruits(visible_recruits(queryset, user), user).filter(pk=pk).exists():
        raise Http404
    is_owner = user.is_authenticated and recruit.user_id == user.pk
    if not recruit.is_active and not is_owner:
        raise Http404

    apply_restricted = not is_owner and recruitment_restricted(user)
    participation = None
    if user.is_authenticated and not is_owner:
        participation = RecruitParticipant.objects.filter(recruit=recruit, user=user).first()

    share_available = recruit.is_active and not recruit.is_moderated and recruit.status in ("open", "full") and not recruit.deadline_passed(timezone.now())
    response = render(request, "videos/recruit_detail.html", {
        "recruit": recruit,
        "my_participation": participation,
        "share_available": share_available,
        "audience_traits": audience_choices(recruit),
        "audience_industries": recruit.audience_industries.all(),
        "is_waiting": user.is_authenticated and RecruitWaitlist.objects.filter(recruit=recruit, user=user).exists(),
        "can_wait": (user.is_authenticated and not is_owner and recruit.lifecycle_display == "満員"
                     and (not participation or participation.status == "cancelled")),
        "can_confirm_attendance": bool(participation and participation.status == "approved"
                                       and can_access_private(recruit, user, participation)),

        "hide_external_ads": True,
        "owner_participants": (
            recruit.participants.exclude(user_id__in=blocked_ids(user.pk)).select_related("user", "user__profile")
            if is_owner else RecruitParticipant.objects.none()
        ),
        "participation_suspended": bool(recruit.verified_only and participation
                                        and participation.status == "approved" and not user.is_verified),
        "meeting_available": can_view_meeting(recruit, user, participation),
        "meeting_override_allowed": is_owner and recruit.is_active and not recruit.is_moderated,
        "meeting_sharing_enabled": settings.RECRUIT_SHARE_MEETING_DETAILS,
        "meeting_window_ready": has_meeting_window(recruit, timezone.now()),
        "apply_restricted": apply_restricted,
        "can_apply": (
            user.is_authenticated and not is_owner and not apply_restricted and accepting_applications(recruit)
            and can_apply_with_profile(user, recruit)
        ),
        "report_reasons": RecruitReport.REASONS,
        "required_jobs": recruit.required_jobs.all(),
        "required_categories": recruit.required_job_categories.all(),
        "required_tags": recruit.required_tags.all(),
        "is_favorite": user.is_authenticated and RecruitFavorite.objects.filter(recruit=recruit, user=user).exists(),
    })
    # Some browsers omit Origin on same-origin form POSTs. Django then
    # requires an HTTPS Referer. Never send this page URL cross-origin.
    response["Referrer-Policy"] = "same-origin"
    return response


@never_cache
@require_safe
def share_recruit(request, pk):
    queryset = visible_recruits(Recruit.objects.filter(is_active=True, status__in=("open", "full")), request.user)
    queryset = audience_visible_recruits(queryset, request.user)
    if not request.user.is_authenticated:
        queryset = queryset.filter(status="open", target_gender="all")
    recruit = queryset.filter(pk=pk).only("category", "prefecture", "municipality", "start_time", "end_time").first()
    if not recruit or recruit.deadline_passed(timezone.now()):
        return HttpResponseNotFound()
    response = HttpResponse(render_to_string("videos/recruit_share.html", {"recruit": recruit}))
    response["Referrer-Policy"] = "no-referrer"
    return response


@never_cache
@require_safe
def recruit_meeting(request, pk):
    destination = request.headers.get("Sec-Fetch-Dest")
    if destination is not None and destination != "document":
        return HttpResponseNotFound()
    user = request.user
    try:
        recruit = meeting_candidates(Recruit.objects.filter(pk=pk), user).first()
    except DatabaseError:
        return HttpResponse("現在、集合場所を確認できません。時間をおいて再読み込みしてください。", status=503)
    if not recruit or (recruit.user_id != user.pk and (
        not meeting_is_released(recruit, timezone.now())
        or (recruit.verified_only and not can_access_private(recruit, user))
    )):
        return HttpResponseNotFound()

    location_query = recruit.place
    if recruit.latitude is not None and recruit.longitude is not None:
        location_query = f"{recruit.latitude},{recruit.longitude}"
    meeting_url = ""
    if location_query:
        query = urlencode({"api": 1, "query": location_query})
        meeting_url = f"https://www.google.com/maps/search/?{query}"
    response = HttpResponse(render_to_string("videos/recruit_meeting.html", {
        "place": recruit.place, "meeting_url": meeting_url, "recruit_id": recruit.pk,
        "online": recruit.event_format == "online", "online_join_details": recruit.online_join_details,
    }))
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Cross-Origin-Resource-Policy"] = "same-origin"
    response["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'self'; style-src 'self'; base-uri 'none'; frame-ancestors 'none'"
    )
    return response


@never_cache
@login_required
@require_POST
@transaction.atomic
def set_meeting_publication(request, pk):
    recruit = lock_recruit(Recruit.objects.filter(user=request.user, is_active=True, is_moderated=False), pk=pk)
    action = request.POST.get("action")
    if action not in ("publish", "pause"):
        return JsonResponse({"error": "公開操作を選択してください。"}, status=400)
    if action == "publish" and not settings.RECRUIT_SHARE_MEETING_DETAILS:
        return JsonResponse({"error": "参加者への集合場所公開は現在停止中です。"}, status=409)
    was_released = meeting_is_released(recruit, timezone.now())
    if action == "publish" and (recruit.meeting_release == "never" or not has_meeting_window(recruit, timezone.now())):
        return JsonResponse({"error": "公開方法または開催日時を確認してください。"}, status=400)
    recruit.meeting_paused = action == "pause"
    recruit.meeting_published = action == "publish" and recruit.meeting_release == "manual"
    recruit.save(update_fields=["meeting_paused", "meeting_published", "updated_at"])
    if not was_released:
        notify_meeting_released(recruit)
    return redirect("recruit_detail", pk=pk)


@login_required
@require_POST
@transaction.atomic
def apply_recruit(request, pk):
    if recruitment_restricted(request.user):
        return JsonResponse({"error": "現在、新規応募はできません。"}, status=403)
    if not within_limit("apply", request.user.pk, 25, 3600):
        return JsonResponse({"error": "応募回数が上限に達しました。"}, status=429)
    queryset = visible_recruits(Recruit.objects.filter(is_active=True), request.user)
    if not audience_visible_recruits(queryset, request.user).filter(pk=pk).exists():
        raise Http404
    recruit = lock_recruit(queryset, pk=pk)
    detail = redirect("recruit_detail", pk=pk)
    if recruit.user_id == request.user.pk or not accepting_applications(recruit) or recruit.remaining_count == 0:
        messages.error(request, "現在、この募集には応募できません。")
        return detail
    applicant = lock_profile_owner(request.user.pk)
    if not applicant.is_active or recruitment_restricted(applicant) or not can_apply_with_profile(applicant, recruit):
        messages.error(request, "この募集の参加条件を満たしていません。")
        return detail
    if RecruitParticipant.objects.filter(recruit=recruit, user=request.user).exclude(status="cancelled").exists():
        messages.warning(request, "この募集にはすでに応募しています。")
        return detail
    message = request.POST.get("message", "").strip()
    if len(message) > 200:
        messages.error(request, "応募メッセージは200文字以内で入力してください。")
        return detail
    RecruitParticipant.objects.update_or_create(
        recruit=recruit, user=request.user, defaults={"status": "pending", "message": message, "attendance_confirmed": False},
    )
    RecruitWaitlist.objects.filter(recruit=recruit, user=request.user).delete()
    notify_users([recruit.user_id], "募集に新しい応募がありました。",
                 target_url=reverse("recruit_participants", args=[recruit.pk]))
    messages.success(request, "応募しました。")
    return detail


# =========================
# 👥 募集応募者一覧
# =========================
@never_cache
@login_required
def recruit_participants(request, pk):

    recruit = get_object_or_404(
        Recruit,
        pk=pk,
        user=request.user,
    )

    participants = (
        RecruitParticipant.objects
        .filter(recruit=recruit)
        .annotate(viewer_blocked=Q(user_id__in=blocked_ids(request.user.pk)))
        .select_related("user", "user__profile")
        .order_by("created_at")
    )

    participants = list(participants)
    status_order = {"pending": 0, "approved": 1, "rejected": 2, "cancelled": 3}
    participants.sort(key=lambda participant: status_order.get(participant.status, 4))
    return render(
        request,
        "videos/recruit_participants.html",
        {
            "recruit": recruit,
            "participants": participants,
            "pending_total": sum(participant.status == "pending" for participant in participants),
            "approved_total": sum(participant.status == "approved" for participant in participants),
            "applications_open": accepting_applications(recruit),
            "chat_available": can_access_chat(recruit, request.user),
            "hide_external_ads": True,
            "report_reasons": RecruitReport.REASONS,
        },
    )


# =========================
# ✅ 応募者承認
# =========================
@login_required
@require_POST
@transaction.atomic
def approve_recruit_participant(request, pk):
    owner_recruits = Recruit.objects.filter(
        user=request.user, pk__in=RecruitParticipant.objects.filter(pk=pk).values("recruit")
    )
    recruit = lock_recruit(owner_recruits)
    participant = get_object_or_404(RecruitParticipant.objects.select_related("user"), pk=pk, recruit=recruit)
    applicant = lock_profile_owner(participant.user_id)
    if not applicant.is_active or is_blocked(request.user.pk, participant.user_id):
        raise Http404
    if (
        participant.status != "pending" or not accepting_applications(recruit)
        or recruit.remaining_count == 0
        or recruitment_restricted(applicant)
        or not can_apply_with_profile(applicant, recruit)
    ):
        messages.error(request, "現在、この応募は承認できません。")
    else:
        participant.status = "approved"
        participant.save(update_fields=["status", "updated_at"])
        if recruit.remaining_count == 0:
            recruit.status = "full"
            recruit.save(update_fields=["status", "updated_at"])
            notify_users([recruit.user_id], "作成した募集が満員になりました。")
        notify_users([participant.user_id], "募集への参加が承認されました。",
                     target_url=reverse("recruit_chat", args=[recruit.pk]))
        messages.success(request, "参加を承認しました。")
    return redirect("recruit_participants", pk=recruit.pk)


def notify_waitlist(recruit):
    if not accepting_applications(recruit):
        return
    candidates = RecruitWaitlist.objects.filter(
        recruit=recruit, notified=False, user__is_active=True,
    ).exclude(user_id__in=blocked_ids(recruit.user_id)).exclude(
        user_id__in=RecruitPreference.objects.filter(restricted=True).values("user_id"),
    )
    eligible = [entry.pk for entry in candidates.select_related("user", "user__profile", "user__profile__job")
                if can_apply_with_profile(entry.user, recruit)]
    recipients = list(candidates.filter(pk__in=eligible).values_list("user_id", flat=True))
    notify_users(recipients, "キャンセル待ちの募集に空きが出ました。募集詳細から応募できます。")
    candidates.filter(pk__in=eligible).update(notified=True)


@never_cache
@login_required
@require_POST
@transaction.atomic
def change_waitlist(request, pk):
    if not within_limit("waitlist", request.user.pk, 30, 3600):
        return JsonResponse({"error": "操作回数が上限に達しました。"}, status=429)
    if request.POST.get("action") == "leave":
        RecruitWaitlist.objects.filter(recruit_id=pk, user=request.user).delete()
        return redirect("recruit_detail", pk=pk)
    recruit = lock_recruit(visible_recruits(Recruit.objects.filter(is_active=True), request.user), pk=pk)
    now = timezone.now()
    if (request.POST.get("action") != "join" or recruit.status != "full"
        or recruit.user_id == request.user.pk or recruitment_restricted(request.user)
        or recruit.deadline_passed(now) or (recruit.start_time and recruit.start_time <= now)
        or (recruit.expires_at and recruit.expires_at <= now)
        or recruit.participants.filter(user=request.user).exclude(status="cancelled").exists()
        or not can_apply_with_profile(request.user, recruit)):
        raise Http404
    RecruitWaitlist.objects.get_or_create(recruit=recruit, user=request.user)
    messages.success(request, "キャンセル待ちに登録しました。")
    return redirect("recruit_detail", pk=pk)


@never_cache
@login_required
@require_POST
@transaction.atomic
def confirm_attendance(request, pk):
    recruit = lock_recruit(visible_recruits(Recruit.objects.filter(is_active=True), request.user), pk=pk)
    participant = get_object_or_404(RecruitParticipant, recruit=recruit, user=request.user, status="approved")
    if not can_access_private(recruit, request.user, participant):
        raise Http404
    action = request.POST.get("action")
    if action == "attending":
        if not participant.attendance_confirmed:
            participant.attendance_confirmed = True
            participant.save(update_fields=["attendance_confirmed", "updated_at"])
        return redirect("recruit_detail", pk=pk)
    if action == "withdraw":
        end_participation(recruit, participant, "cancelled")
        notify_users([recruit.user_id], "参加予定者が参加を取り消しました。")
        return redirect("recruit_management")
    return JsonResponse({"error": "参加意思を選択してください。"}, status=400)


def end_participation(recruit, participant, status):
    was_approved = participant.status == "approved"
    participant.status = status
    participant.attendance_confirmed = False
    participant.save(update_fields=["status", "attendance_confirmed", "updated_at"])
    if was_approved:
        signal_access_change(f"recruit_access_{participant.user_id}")
    if was_approved and recruit.status == "full" and recruit.remaining_count > 0:
        recruit.status = "open"
        recruit.save(update_fields=["status", "updated_at"])
        notify_waitlist(recruit)


@login_required
@require_POST
@transaction.atomic
def reject_recruit_participant(request, pk):
    owner_recruits = Recruit.objects.filter(
        user=request.user, pk__in=RecruitParticipant.objects.filter(pk=pk).values("recruit")
    )
    recruit = lock_recruit(owner_recruits)
    participant = get_object_or_404(RecruitParticipant, pk=pk, recruit=recruit)
    if participant.status in ("pending", "approved"):
        was_approved = participant.status == "approved"
        end_participation(recruit, participant, "rejected")
        if not is_blocked(request.user.pk, participant.user_id):
            notify_users([participant.user_id], (
                "募集への参加承認が取り消されました。" if was_approved else "募集への応募が見送られました。"
            ), target_url=reverse("recruit_management"))
        messages.success(request, "応募の拒否または参加承認の取り消しが完了しました。")
    return redirect("recruit_participants", pk=recruit.pk)


@login_required
@require_POST
@transaction.atomic
def withdraw_recruit(request, pk):
    recruit = lock_recruit(
        Recruit.objects.filter(pk__in=RecruitParticipant.objects.filter(user=request.user).values("recruit")),
        pk=pk,
    )
    participant = get_object_or_404(RecruitParticipant, recruit=recruit, user=request.user)
    if participant.status in ("pending", "approved"):
        end_participation(recruit, participant, "cancelled")
        if not is_blocked(request.user.pk, recruit.user_id):
            notify_users([recruit.user_id], "募集への応募または参加が取り消されました。",
                         target_url=reverse("recruit_participants", args=[recruit.pk]))
        messages.success(request, "応募または参加を取り消しました。")
    return redirect("recruit_management")


@login_required
@require_POST
def block_recruit_user(request, pk):
    recruit = get_object_or_404(Recruit, pk=pk)
    if recruit.user_id == request.user.pk:
        participant_id = request.POST.get("participant", "")
        if not participant_id.isascii() or not participant_id.isdecimal() or len(participant_id) > 18:
            raise Http404
        target = get_object_or_404(RecruitParticipant, recruit=recruit, pk=participant_id).user
    else:
        if not recruit.is_active:
            raise Http404
        target = recruit.user
    if target.pk == request.user.pk:
        raise Http404
    _, created = RecruitBlock.objects.get_or_create(blocker=request.user, blocked=target)
    if created:
        signal_access_change(f"recruit_access_{request.user.pk}", f"recruit_access_{target.pk}")
    messages.success(request, "募集でこのユーザーをブロックしました。")
    return redirect("recruit_management")


@login_required
@require_POST
def report_recruit(request, pk, message_id=None, participant_id=None):
    if not within_limit("report", request.user.pk, 10, 3600):
        return JsonResponse({"error": "通報回数が上限に達しました。"}, status=429)
    recruit = get_object_or_404(Recruit, pk=pk)
    chat_message = applicant = None
    if message_id is not None:
        if not recruit.is_active or not can_access_private(recruit, request.user):
            raise Http404
        chat_message = get_object_or_404(
            RecruitChatMessage.objects.exclude(user=request.user).exclude(user_id__in=blocked_ids(request.user.pk)),
            pk=message_id, room__recruit=recruit,
        )
    elif participant_id is not None:
        if recruit.user_id != request.user.pk:
            raise Http404
        applicant = get_object_or_404(RecruitParticipant, pk=participant_id, recruit=recruit)
    elif not recruit.is_active or recruit.user_id == request.user.pk:
        raise Http404

    reason = request.POST.get("reason")
    if reason not in dict(RecruitReport.REASONS):
        return JsonResponse({"error": "通報理由を選択してください。"}, status=400)
    RecruitReport.objects.get_or_create(
        recruit=recruit, reporter=request.user, chat_message=chat_message, applicant=applicant,
        defaults={"reason": reason, "detail": request.POST.get("detail", "").strip()[:500]},
    )
    messages.success(request, "通報を受け付けました。")
    if chat_message:
        return redirect("recruit_chat", pk=pk)
    if applicant:
        return redirect("recruit_participants", pk=pk)
    return redirect("feed")


@login_required
@require_POST
def set_recruit_favorite(request, pk):
    recruit = get_object_or_404(visible_recruits(Recruit.objects.filter(is_active=True), request.user), pk=pk)
    if request.POST.get("save") == "1":
        RecruitFavorite.objects.get_or_create(user=request.user, recruit=recruit)
    else:
        RecruitFavorite.objects.filter(user=request.user, recruit=recruit).delete()
    return_to = request.POST.get("return_to", "")
    try:
        url = urlsplit(return_to)
        if not (url.scheme or url.netloc) and resolve(url.path).func is feed:
            query = f"?{url.query}" if url.query else ""
            return redirect(f"{url.path}{query}#recruit-{pk}")
    except (Resolver404, ValueError):
        pass
    return redirect("recruit_detail", pk=pk)


@login_required
@require_POST
def recruit_notification_preference(request):
    RecruitPreference.objects.update_or_create(
        user=request.user, defaults={"mute_notifications": request.POST.get("mute") == "1"},
    )
    return redirect("recruit_management")


@login_required
@require_POST
@transaction.atomic
def recruit_residence(request):
    prefecture = request.POST.get("residence_prefecture", "")
    try:
        if prefecture and prefecture not in PREFECTURES:
            raise ValidationError("都道府県を選択してください。")
        municipality = checked_municipality(request.POST.get("residence_municipality", ""), prefecture)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return redirect("recruit_management")
    owner = lock_profile_owner(request.user.pk)
    RecruitPreference.objects.update_or_create(user=owner, defaults={
        "residence_prefecture": prefecture, "residence_municipality": municipality, "residence_matching": True,
    })
    profile = Profile.objects.filter(user=owner).first()
    if prefecture and profile and "residence" in profile.declined_fields:
        profile.declined_fields = [key for key in profile.declined_fields if key != "residence"]
        profile.save(update_fields=["declined_fields"])
    if profile:
        grant = grant_if_complete(profile)
        if grant:
            schedule_celebration(request.session, grant)
    messages.success(request, "募集用の居住エリアを保存しました。")
    return redirect("recruit_management")


@login_required
@require_POST
def unblock_recruit_user(request, user_id):
    RecruitBlock.objects.filter(blocker=request.user, blocked_id=user_id).delete()
    return redirect("recruit_management")


# =========================
# 💬 募集チャット
# =========================

@never_cache
@login_required
@transaction.atomic
def recruit_chat(request, pk):
    queryset = Recruit.objects.filter(is_active=True, is_moderated=False, status__in=("open", "full"))
    recruit = (
        lock_recruit(queryset, pk=pk) if request.method == "POST"
        else get_object_or_404(queryset, pk=pk)
    )
    if not can_access_chat(recruit, request.user):
        raise Http404

    # =========================
    # 💬 チャットルーム取得・作成
    # =========================
    room, created = RecruitChatRoom.objects.get_or_create(
        recruit=recruit
    )

    # =========================
    # 💬 メッセージ送信
    # =========================
    if request.method == "POST":

        text = request.POST.get(
            "text",
            ""
        ).strip()

        if text and within_limit("chat", request.user.pk, 20, 60):
            RecruitChatMessage.objects.create(
                room=room,
                user=request.user,
                text=text[:2000],
            )

        return redirect(
            "recruit_chat",
            pk=recruit.pk
        )

    # =========================
    # 💬 メッセージ取得
    # =========================
    chat_messages = list(room.messages.exclude(user_id__in=blocked_ids(request.user.pk))
                         .select_related("user", "user__profile").order_by("-created_at", "-pk")[:100])
    chat_messages.reverse()

    # =========================
    # 🔔 最後のメッセージを取得
    # =========================
    last_message = chat_messages[-1] if chat_messages else None

    # =========================
    # 🔥 このユーザーの既読位置を更新
    # =========================
    if last_message:

        RecruitChatRead.objects.update_or_create(
            room=room,
            user=request.user,
            defaults={
                "last_read_message": last_message,
            }
        )

    approved_ids = recruit.participants.filter(status="approved").values("user_id")
    members = User.objects.filter(
        Q(pk=recruit.user_id) | Q(pk__in=approved_ids), is_active=True,
    ).exclude(pk__in=blocked_ids(request.user.pk)).exclude(
        pk__in=blocked_ids(recruit.user_id),
    ).exclude(pk__in=RecruitPreference.objects.filter(restricted=True).values("user_id"))
    if recruit.verified_only:
        members = members.filter(Q(pk=recruit.user_id) | Q(verification_status="verified"))
    members = members.select_related("profile").order_by("username")

    return render(
        request,
        "videos/recruit_chat.html",
        {
            "recruit": recruit,
            "room": room,
            "chat_messages": chat_messages,
            "members": list(members),
            "hide_external_ads": True,
            "report_reasons": RecruitReport.REASONS,
        }
    )


@never_cache
@login_required
def recruit_management(request):

    def unread_counts(recruit_field):
        return Coalesce(Subquery(
            unread_recruit_messages(request.user).filter(room__recruit_id=OuterRef(recruit_field))
            .values("room__recruit_id").annotate(total=Count("pk", distinct=True)).values("total")
        ), Value(0))
    my_recruits = (
        Recruit.objects
        .filter(
            user=request.user,
        )
        .annotate(unread_count=unread_counts("pk"))
        .order_by("-created_at")
    )

    # =========================
    # 自分が応募した募集
    # =========================
    my_applications = (
        RecruitParticipant.objects
        .filter(user=request.user)
        .filter(recruit__is_moderated=False)
        .exclude(recruit__user_id__in=blocked_ids(request.user.pk))
        .annotate(unread_count=unread_counts("recruit_id"))
        .select_related(
            "recruit",
            "recruit__user",
        )
        .order_by("-created_at")
    )

    return render(
        request,
        "videos/recruit_management.html",
        {
            "my_recruits": my_recruits,
            "my_applications": my_applications,
            "has_recruit_draft": bool(request.session.get(f"recruit-draft:{request.user.pk}")),
            "residence": RecruitPreference.objects.filter(user=request.user).first(),
            "prefectures": PREFECTURES,
            "hide_external_ads": True,
            "mute_notifications": RecruitPreference.objects.filter(
                user=request.user, mute_notifications=True
            ).exists(),
            "recruit_blocks": RecruitBlock.objects.filter(blocker=request.user).select_related("blocked"),
        },
    )
