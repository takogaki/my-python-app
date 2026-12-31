# accounts/views.py
import uuid, qrcode, base64
from io import BytesIO
from urllib.parse import urlencode
from django.shortcuts import render, redirect, get_object_or_404, redirect
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import DetailView, ListView
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.urls import reverse_lazy, reverse
from django.views import generic
from django.http import Http404, JsonResponse
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.contrib import messages
from django.conf import settings
from django.utils.http import urlencode, urlsafe_base64_encode, urlsafe_base64_decode, url_has_allowed_host_and_scheme
from django.utils import timezone
from datetime import date, timedelta

from diary.models import Page          # 日記
from blog.models import Comment, Post, PrivateImage, PrivatePost, PrivateVideo
from videos.models import PostVideo, RecruitParticipant
from videos.recruit_access import blocked_ids, is_blocked, lock_contact_pair
from accounts.models import SavedPost, JobCategory      # 保存した投稿
from user_messages.models import Message   # メッセージ（※名前は実物に合わせて）
from django.core.paginator import Paginator
from django.db.models import Count, Q, F, Exists, OuterRef, Subquery, Prefetch, Case, When
from django.utils.encoding import force_str, force_bytes
from django.utils.decorators import method_decorator
from .forms import ActivateProfileImageForm, CustomUserCreationForm, UserForm, ProfileEditorForm, ProfileForm, KYCForm, SpiritTitleForm
from notifications.access import visible_notifications
from notifications.models import Notification
from .models import CustomUser, UserLike, Match, VerificationLog, KYCSubmission, Footprint, Profile, ProfileTag, Tag, UserPageLog, SpiritTitle
from django.views.decorators.csrf import csrf_exempt
from collections import defaultdict
from itertools import groupby
from .utils import compatibility, save_page_log
from random_call.models import CallSession
from .profile_catalog import DECLINED, DRINKING, INCOME, PREFECTURES, PURPOSES, SMOKING, catalog_groups
from .profile_editing import apply_profile_changes, discard_rolled_back_avatar
from .profile_matching import discover_people
from .profile_progress import PROFILE_ITEMS, profile_progress, residence
from .profile_visibility import PUBLIC_PROFILE_LABELS, public_profile_values
from .spirit import (
    consume_celebration, grant_existing_profile, grant_if_complete, lock_profile_owner,
    content_rows, profile_reward_amount, reward_history, schedule_celebration, spirit_breakdown,
)
from django.contrib.auth import get_user_model, login, logout
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.views.decorators.cache import never_cache
from django.contrib.auth.views import LoginView

# 広告関連
from advertisements.utils import get_random_advertisements

User = get_user_model()


# =========================
# 既存機能（そのまま）
# =========================
def user_list(request):

    users = CustomUser.objects.filter(
        is_active=True,
        is_superuser=False
    )

    discovery_options = (
        ("job", "同じ職業"), ("industry", "同じ業種"), ("tags", "共通の趣味"),
        ("region", "同じ都道府県"), ("age", "同年代"), ("purpose", "同じ利用目的"),
    )
    discovery_filters = request.GET.getlist("similar")
    if request.user.is_authenticated:
        if request.GET.get("search") == "1":
            discovery_filters = [value for value, _ in discovery_options if value in discovery_filters]
            request.session["profile_search_filters"] = discovery_filters
        elif "similar" not in request.GET:
            discovery_filters = request.session.get("profile_search_filters", [])
    users = discover_people(users, request.user, discovery_filters).select_related(
        "profile", "spirit_title",
    ).annotate(
        discovery_region=Case(
            When(
                profile__show_region=True,
                recruitpreference__residence_prefecture__in=PREFECTURES,
                then=F("recruitpreference__residence_prefecture"),
            ),
        ),
    ).prefetch_related(
        Prefetch(
            "profile__profile_tags",
            queryset=ProfileTag.objects.filter(
                profile__show_tags=True, level__in=(1, 2, 3),
                tag__is_active=True, tag__category__is_active=True,
            ).select_related("tag").order_by("pk")[:2],
            to_attr="discovery_tags",
        ),
    )

    matched_user_ids = []
    liked_user_ids = []

    # ログイン中だけ取得
    if request.user.is_authenticated:

        matches = Match.objects.filter(
            Q(user1=request.user) | Q(user2=request.user)
        ).values_list("user1_id", "user2_id")
        matched_user_ids = [second if first == request.user.pk else first for first, second in matches]

        liked_user_ids = UserLike.objects.filter(
            from_user=request.user
        ).values_list("to_user_id", flat=True)

    # =========================
    # 📢 A8net広告
    # =========================
    advertisements = get_random_advertisements("user_list")

    # =========================
    # 📢 広告をランダム順にする
    # =========================
    import random

    advertisements = get_random_advertisements("user_list")
    random.shuffle(advertisements)

    return render(request, "accounts/user_list.html", {
        "users": users,
        "matched_user_ids": matched_user_ids,
        "liked_user_ids": list(liked_user_ids),
        "advertisements": advertisements,
        "discovery_filters": discovery_filters,
        "discovery_options": discovery_options,
    })

# ========================
# 足跡リスト
# ========================
@login_required
def footprint_list(request):
    user = request.user

    # =========================
    # 🔔 足あと未読を既読化
    # =========================
    visible_notifications(Notification.objects.filter(
        recipient=user,
        type="footprint",
        is_read=False
    ), user.pk).update(
        is_read=True
    )

    visitors = discover_people(CustomUser.objects.all(), user, ())
    own_tags = published_profile_tags(getattr(user, "profile", None)).values("tag_id")
    footprints = Footprint.objects.filter(to_user=user, from_user__in=visitors).select_related(
        "from_user__profile",
    ).annotate(common_tags=Count(
        "from_user__profile__profile_tags",
        filter=Q(
            from_user__profile__show_tags=True,
            from_user__profile__profile_tags__tag_id__in=own_tags,
            from_user__profile__profile_tags__level__in=(1, 2, 3),
            from_user__profile__profile_tags__tag__is_active=True,
            from_user__profile__profile_tags__tag__category__is_active=True,
        ),
    )).order_by("-created_at")

    # 🔥 マッチ
    matched_pairs = Match.objects.filter(
        Q(user1=user) | Q(user2=user)
    ).values_list("user1", "user2")

    matched_user_ids = set([
        u for pair in matched_pairs for u in pair if u != user.id
    ])

    # 🔥 いいね済み
    liked_user_ids = set(
        UserLike.objects.filter(from_user=user)
        .values_list("to_user", flat=True)
    )

    return render(request, "accounts/footprint_list.html", {
        "footprints": footprints,
        "matched_user_ids": matched_user_ids,
        "liked_user_ids": liked_user_ids,
    })

# =========================
# ★ ユーザープロフィール詳細ビュー
# （未ログイン閲覧対応版）
# =========================
def published_profile_tags(profile):
    if not profile or not profile.show_tags or "tags" in profile.declined_fields:
        return ProfileTag.objects.none()
    return profile.profile_tags.filter(
        level__in=(1, 2, 3), tag__is_active=True, tag__category__is_active=True,
    )


@method_decorator(never_cache, name="dispatch")
class UserDetailView(DetailView):
    model = User
    template_name = "accounts/user_detail.html"
    @transaction.atomic
    def get_object(self):

        user = get_object_or_404(
            User.objects.select_related("profile__job", "profile__industry", "spirit_title"),
            username=self.kwargs["username"],
            is_superuser=False,
            is_active=True
        )

        if self.request.user.is_authenticated and self.request.user.pk != user.pk:
            lock_contact_pair(self.request.user.pk, user.pk)
            if is_blocked(self.request.user.pk, user.pk):
                raise Http404

        # =========================
        # 🔥 足あと処理
        # （ログイン時のみ）
        # =========================
        if self.request.user.is_authenticated:

            if self.request.user != user:

                recent = Footprint.objects.filter(
                    from_user=self.request.user,
                    to_user=user,
                    created_at__gte=timezone.now() - timedelta(minutes=10)
                ).exists()

                if not recent:
                    Footprint.objects.update_or_create(
                        from_user=self.request.user,
                        to_user=user,
                        defaults={
                            "created_at": timezone.now()
                        }
                    )

                # =========================
                # 🔥 通知（6時間制限）
                # =========================
                recent_notify = Notification.objects.filter(
                    recipient=user,
                    actor=self.request.user,
                    type="footprint",
                    created_at__gte=timezone.now() - timedelta(hours=6)
                ).exists()

                if not recent_notify:

                    Notification.objects.create(
                        recipient=user,
                        actor=self.request.user,
                        type="footprint",
                        verb="さんがプロフィールを見ました"
                    )

        return user

    def get_context_data(self, **kwargs):
        user = self.object
        viewer = self.request.user
        profile = getattr(user, "profile", None)
        is_visitor = viewer.is_authenticated and viewer.pk != user.pk
        can_message = is_visitor and (
            viewer.is_superuser or Match.objects.filter(
                Q(user1=viewer, user2=user) | Q(user1=user, user2=viewer),
            ).exists()
        )

        bio, demographics, facts = public_profile_values(self.request, user, profile)

        shared_ids = set()
        public_tags = published_profile_tags(profile).order_by(
            "tag__category__order", "tag__category_id", "tag__order", "tag_id",
        ).values_list("tag_id", "tag__name", "tag__category_id", "tag__category__name")
        if is_visitor:
            shared_ids = set(published_profile_tags(getattr(viewer, "profile", None)).values_list("tag_id", flat=True))
        tag_groups = [
            (name, [(tag_name, tag_id in shared_ids) for tag_id, tag_name, _, _ in tags])
            for (_, name), tags in groupby(public_tags, key=lambda row: (row[2], row[3]))
        ]

        blog_posts = Post.objects.filter(author=user, is_hidden=False).order_by("-posted_date", "-pk")
        return {
            "public_profile": {
                "username": user.username,
                "avatar_url": user.get_profile_image(),
                "demographics": demographics,
                "facts": facts,
                "bio": bio,
                "title": user.spirit_title.get_title() if hasattr(user, "spirit_title") else "",
                "verified": user.is_verified,
                "supporter": user.is_supporter,
                "likes": user.received_likes_count,
            },
            "public_user_id": user.pk,
            "like_url": reverse("accounts:like_user", args=[user.pk]) if is_visitor else "",
            "is_liked": is_visitor and UserLike.objects.filter(from_user=viewer, to_user=user).exists(),
            "message_url": reverse("user_messages:send_message", args=[user.username]) if can_message else "",
            "show_message_hint": is_visitor and not can_message,
            "shared_tags": [name for _, tags in tag_groups for name, shared in tags if shared],
            "tag_groups": tag_groups,
            "public_pages": Page.objects.filter(author=user, is_public=True).order_by("-page_date"),
            "blog_posts": blog_posts.prefetch_related("images"),
            "video_posts": PostVideo.objects.filter(user=user).prefetch_related("images").order_by("-created_at", "-pk"),
        }


# =========================
# ★ 新規登録（メール認証付き）
# =========================
class SignUpView(generic.CreateView):
    form_class = CustomUserCreationForm
    template_name = "accounts/signup.html"
    success_url = reverse_lazy("accounts:signup_done")

    def form_valid(self, form):

        # ==================================================
        # ★ next を session に保存
        # ==================================================
        next_url = self.request.GET.get("next")

        if next_url:
            self.request.session["signup_next"] = next_url

        # ==================================================
        # 🔥 入力されたユーザー名・メールアドレス
        # ==================================================
        username = form.cleaned_data["username"]
        email = form.cleaned_data["email"]

        # ==================================================
        # 🔥 同じユーザー名の「未認証アカウント」を削除
        # ==================================================
        CustomUser.objects.filter(
            username=username,
            is_active=False,
        ).delete()

        # ==================================================
        # 🔥 同じメールアドレスの「未認証アカウント」を削除
        # ==================================================
        CustomUser.objects.filter(
            email=email,
            is_active=False,
        ).delete()

        # ==================================================
        # 🔥 新しい仮登録ユーザーを作成
        # ==================================================
        user = form.save(commit=False)

        user.is_active = False
        user.activation_token = uuid.uuid4()

        user.save()

        # ==================================================
        # 🔥 プロフィール画像を保存
        # ==================================================
        profile, created = Profile.objects.get_or_create(
            user=user
        )

        profile.profile_image = form.cleaned_data["profile_image"]
        profile.save()

        # ==================================================
        # 🔥 本登録URLを作成
        # ==================================================
        activation_url = self.request.build_absolute_uri(
            reverse(
                "accounts:activate",
                kwargs={
                    "token": user.activation_token
                }
            )
        )

        # ==================================================
        # 🔥 本登録メール送信
        # ==================================================
        send_mail(
            subject="【SPIRYTUS】本登録のご案内",
            message=f"""SPIRYTUSへの仮登録ありがとうございます。

以下の内容で登録されています。

ユーザー名：{user.username}
メールアドレス：{user.email}

━━━━━━━━━━━━━━━━━━

下記のリンクをクリックして、本登録を完了してください。

{activation_url}

━━━━━━━━━━━━━━━━━━

このメールに心当たりがない場合は、
このメールを破棄してください。

SPIRYTUS
""",
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
        )

        # ==================================================
        # 🔥 CreateViewのredirect用
        # ==================================================
        self.object = user

        return redirect(self.get_success_url())
    
# =========================
# 利用規約
# =========================
def terms(request):

    # signup=1 が付いているか
    show_signup_button = (
        request.GET.get("signup") == "1"
    )

    # 🔵 同意
    if request.method == "POST" and request.user.is_authenticated:

        request.user.agreed_terms_at = timezone.now()

        request.user.save(
            update_fields=["agreed_terms_at"]
        )

        return redirect("/")

    return render(
        request,
        "accounts/terms.html",
        {
            "show_signup_button": show_signup_button,
        }
    )
# =========================
# プライバシーポリシー
# =========================
def privacy(request):
    return render(request, "accounts/privacy.html")
# =========================
# ガイドライン
# =========================
def guideline(request):
    return render(request, "accounts/guideline.html")

# =========================
# 仮登録完了画面
# =========================
def signup_done(request):
    return render(request, "accounts/signup_done.html")


# =========================
# 本登録（画像設定）
# =========================
def activate(request, token):
    try:
        user = CustomUser.objects.get(
            activation_token=token,
            is_active=False
        )
    except CustomUser.DoesNotExist:
        return render(request, "accounts/activate_failed.html")

    profile = Profile.objects.filter(user=user).first() or Profile(user=user)
    if request.method == "GET":
        return render(request, "accounts/activate_success.html", {"form": ProfileForm(instance=profile)})

    form = ProfileForm(request.POST, request.FILES, instance=profile)

    if form.is_valid():
        form.save()

        user.is_active = True
        user.activation_token = None
        user.save(update_fields=["is_active", "activation_token"])

        login(request, user)

        next_url = request.session.pop("signup_next", None)
        if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
        ):
            return redirect(next_url)

        return redirect("/")

    return render(
        request,
        "accounts/activate_success.html",
        {"form": form}
    )

# =========================
# ★ カスタムログイン関数（セッションリセット付き）
# =========================
class CustomLoginView(LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("/accounts/mypage/")
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self):
        next_url = self.request.POST.get("next") or self.request.GET.get("next")

        # =========================
        # 🔥 安全なURLかチェック（重要）
        # =========================
        if next_url and url_has_allowed_host_and_scheme(
            url=next_url,
            allowed_hosts={self.request.get_host()},
            require_https=self.request.is_secure(),
        ):
            return next_url

        return "/accounts/mypage/"

# =========================
# ★ ログイン後リダイレクト
# =========================
def after_login_redirect(request):

    user = request.user

    # 自動最適化ON
    if user.auto_home_screen:
        screen = get_most_used_page(user)

    # 手動設定
    else:
        screen = user.home_screen
    if screen == "messages":
        return redirect("message_box")
    elif screen == "index":
        return redirect("index")
    elif screen == "mypage":
        return redirect("accounts:mypage")
    elif screen == "frontpage":
        return redirect("frontpage")
    elif screen == "roomlist":
        return redirect("room_list")
    return redirect("feed")

# =========================
# ★ 最も使われているページ取得
# =========================
def get_most_used_page(user):

    seven_days_ago = timezone.now() - timedelta(days=7)

    result = (
        UserPageLog.objects
        .filter(
            user=user,
            viewed_at__gte=seven_days_ago
        )
        .values("page_name")
        .annotate(total=Count("id"))
        .order_by("-total")
        .first()
    )

    if result:
        return result["page_name"]

    return "feed"


@login_required
def app_entry(request):

    screen = request.user.home_screen

    if screen == "messages":
        return redirect("user_messages:message_box")

    elif screen == "index":
        return redirect("index")

    elif screen == "mypage":
        return redirect("accounts:mypage")

    elif screen == "frontpage":
        return redirect("blog:frontpage")

    elif screen == "roomlist":
        return redirect("videochat:room_list")

    return redirect("feed")

# ========================
# ★ KYC申請（超重要）
# ========================
@login_required
def kyc_submit(request):
    if not settings.KYC_SUBMISSIONS_ENABLED:
        raise Http404

    user = request.user

    uid = request.GET.get("uid")
    is_qr = request.GET.get("qr") == "1"

    # =========================
    # 🔥 QRアクセス時（最重要）
    # =========================
    if is_qr:
        if str(user.id) != str(uid):

            # 🔥 今のURLをそのままnextへ
            login_url = reverse("accounts:login")
            next_url = request.get_full_path()

            messages.error(request, "別アカウントです。ログインし直してください")
            return redirect(f"{login_url}?next={next_url}")

    # =========================
    # 🔥 pendingブロック
    # =========================
    if KYCSubmission.objects.filter(user=user, status="pending").exists():
        messages.error(request, "現在確認中です。しばらくお待ちください。")
        return redirect("accounts:mypage")

    # =========================
    # 🔥 既存データ
    # =========================
    kyc = KYCSubmission.objects.filter(user=user).order_by("-created_at").first()

    # =========================
    # 🔥 QR生成
    # =========================
    qr_url = request.build_absolute_uri(
        f"/accounts/kyc/?uid={user.id}&qr=1"
    )

    qr = qrcode.make(qr_url)
    buffer = BytesIO()
    qr.save(buffer, format="PNG")
    qr_code = base64.b64encode(buffer.getvalue()).decode()

    # =========================
    # 🔥 form
    # =========================
    form = KYCForm(instance=kyc)

    # =========================
    # 🔥 POST
    # =========================
    if request.method == "POST":
        form = KYCForm(request.POST, request.FILES, instance=kyc)

        if form.is_valid():
            kyc = form.save(commit=False)
            kyc.user = user
            kyc.status = "pending"
            kyc.save()

            user.verification_status = "pending"
            user.verification_attempts += 1
            user.save(update_fields=[
                "verification_status",
                "verification_attempts"
            ])

            messages.success(request, "本人確認を送信しました。")

            if is_qr:
                return redirect("accounts:kyc_complete_mobile")

            return redirect("accounts:mypage")

    return render(request, "accounts/kyc_submit.html", {
        "form": form,
        "kyc": kyc,
        "qr_code": qr_code,
        "is_qr": is_qr,
    })

# =========================
# ★ 管理者 KYC一覧
# =========================
@login_required
def admin_kyc_list(request):
    if not request.user.is_superuser:
        return redirect("/")

    return redirect("admin:accounts_kycsubmission_changelist")

# =========================
# ★ 承認
# =========================
@login_required
@require_POST
def admin_kyc_approve(request, kyc_id):
    raise Http404


@login_required
@require_POST
def admin_kyc_reject(request, kyc_id):
    raise Http404


# =========================
# ★ KYC申請完了（スマホ専用）
# =========================
@login_required
def kyc_complete_mobile(request):
    return render(request, "accounts/kyc_complete_mobile.html")

# =========================
# ★ マイページ
# =========================
@never_cache
@login_required
def mypage(request):
    user = request.user

    profile, _ = Profile.objects.get_or_create(user=user)
    if request.GET.get("tab") == "private":
        cover = PrivateImage.objects.filter(post_id=OuterRef("pk")).order_by("pk").values("pk")[:1]
        entries = PrivatePost.objects.filter(owner=user).annotate(
            cover_id=Subquery(cover), has_video=Exists(PrivateVideo.objects.filter(post_id=OuterRef("pk"))),
        ).order_by("-created_at", "-pk")
        response = render(request, "blog/private_collection.html", {
            "entries": Paginator(entries, 24).get_page(request.GET.get("page")),
        })
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response

    diaries = Page.objects.filter(author=user).order_by("-page_date")
    blog_posts = Post.objects.filter(author=user).order_by("-posted_date")
    # 投稿（動画・画像）
    video_posts = (
        PostVideo.objects
        .filter(user=user)
        .order_by("-created_at")
    )

    # Blog画像
    blog_image_posts = (
        Post.objects
        .filter(author=user)
        .filter(
            Q(image__isnull=False, image__gt="")
            | Q(images__isnull=False)
        )
        .prefetch_related("images")
        .distinct()
        .order_by("-posted_date")
    )
    rows = content_rows(user)
    breakdown = spirit_breakdown(user, rows)
    total_spirit = sum(breakdown.values())
    progress = profile_progress(profile)
    celebration = consume_celebration(user, request.session)

    # =========================
    # 🌟 SPIRIT特典進行状況
    # =========================

    spirit_thresholds = [500]

    # 次に解放される特典の閾値を取得
    next_spirit_threshold = next(
        (
            threshold
            for threshold in spirit_thresholds
            if total_spirit < threshold
        ),
        None
    )

    if next_spirit_threshold is not None:

        spirit_remaining = max(
            next_spirit_threshold - total_spirit,
            0
        )

    else:

        # すべての現在設定された特典を解放済み
        spirit_remaining = 0
    # =========================
    # 🌟 SPIRIT称号解放判定
    # =========================
    can_edit_spirit_title = total_spirit >= 500

    profile_tags = ProfileTag.objects.filter(
        profile=profile
    ).select_related("tag__category")

    # =========================
    # 保存投稿
    # =========================
    saved_posts = (
        SavedPost.objects
        .filter(user=user)
        .select_related("post")
    )

    # =========================
    # 通知
    # 管理人（superuser）からの通知は表示しない
    # =========================
    notifications = visible_notifications(Notification.objects.filter(
        recipient=user,
        is_read=False
    ), user.pk).filter(
        Q(actor__isnull=True) | Q(actor__is_superuser=False)
    ).select_related("actor").order_by("-created_at")

    unread_count = notifications.count()

    # =========================
    # 🔔 交流メニュー未読件数
    # =========================

    base_unread = visible_notifications(Notification.objects.filter(
        recipient=user,
        is_read=False
    ), user.pk).filter(
        Q(actor__isnull=True) | Q(actor__is_superuser=False)
    )

    notification_counts = {
        "tag_match": base_unread.filter(type="tag_match").count(),
        "footprint": base_unread.filter(type="footprint").count(),
        "like": base_unread.filter(type="like").count(),
        "match": base_unread.filter(type="match").count(),
        "message": base_unread.filter(type="message").count(),
    }

    # =========================
    # 管理者用 通報
    # =========================
    reported_posts = Post.objects.none()
    reported_comments = Comment.objects.none()

    if user.is_superuser:
        reported_posts = (
            Post.objects
            .annotate(report_count=Count("reports"))
            .filter(report_count__gte=3)
            .order_by("-report_count")
        )

        reported_comments = (
            Comment.objects
            .annotate(report_count=Count("reports"))
            .filter(report_count__gte=3)
            .order_by("-report_count")
        )

    # =========================
    # ★ 完成度（ここ重要）
    # =========================
    return render(
        request,
        "accounts/mypage.html",
        {
            "diaries": diaries,
            "blog_posts": blog_posts,
            "video_posts": video_posts,
            "blog_image_posts": blog_image_posts,
            "profile_tags": profile_tags,
            "profile": profile,
            "notifications": notifications,
            "unread_count": unread_count,
            "saved_posts": saved_posts,
            "reported_posts": reported_posts,
            "reported_comments": reported_comments,
            "progress": progress,
            "reward_amount": profile_reward_amount(),
            "celebration": celebration,
            "reward_history": reward_history(user),
            "spirit_rows": rows,
            "call_count": CallSession.objects.filter(Q(caller=user) | Q(callee=user), connected_ms__gt=0).count(),
            "recruit_count": RecruitParticipant.objects.filter(user=user, status="approved").count(),
            "residence": residence(user),
            "lifestyle": (
                ("飲酒", dict(DRINKING).get(profile.drinking)),
                ("喫煙", dict(SMOKING).get(profile.smoking)),
                ("年収", dict(INCOME).get(profile.income)),
                ("利用目的", PURPOSES.get(profile.purpose)),
            ),
            # 🔔 追加
            "notification_counts": notification_counts,
            # 🌟 SPIRIT
            **breakdown,
            "total_spirit": total_spirit,
            "spirit_remaining": spirit_remaining,
            "next_spirit_threshold": next_spirit_threshold,
            "can_edit_spirit_title": can_edit_spirit_title,
        }
    )

# =========================
# ★ 管理人向けメッセージ
# =========================
@login_required
def admin_message_list(request):
    messages = Message.objects.filter(
        recipient=request.user
    ).exclude(sender_id__in=blocked_ids(request.user.pk)).order_by("-sent_at")

    return render(
        request,
        "accounts/admin_message_list.html",
        {"messages": messages}
    )

# =========================
# ★ 管理人向けメッセージ詳細ビュー未読 → 既読
# =========================
@login_required
def admin_message_detail(request, pk):
    message = get_object_or_404(
        Message.objects.exclude(sender_id__in=blocked_ids(request.user.pk)),
        pk=pk,
        recipient=request.user
    )

    # ★ ここが未読 → 既読
    if not message.is_read:
        message.is_read = True
        message.save(update_fields=["is_read"])

    return render(
        request,
        "accounts/admin_message_detail.html",
        {"message": message}
    )

# =========================
# ★ プロフィール編集ビュー（タグ処理完成版）
# =========================
def profile_draft_values(post):
    keys = (
        "username", "home_screen", "bio", "job", "industry", "residence",
        "drinking", "smoking", "income", "purpose",
    )
    toggles = (
        "decline_job", "decline_industry", "decline_tags", *PUBLIC_PROFILE_LABELS, "allow_matching",
    )
    draft = {key: post.get(key, "")[:2000] for key in keys}
    draft.update({key: key in post for key in toggles})
    draft["tag_levels"] = {
        value: post.get(f"level_{value}", "2")[:2] for value in post.getlist("tags")
        if value.isascii() and value.isdecimal() and len(value) <= 10
    }
    return draft


@never_cache
@login_required
def profile_edit(request):
    draft_key = f"profile-editor-draft:{request.user.pk}"
    if request.method == "POST" and request.POST.get("action") == "draft":
        request.session[draft_key] = profile_draft_values(request.POST)
        messages.success(request, "下書きを保存しました。画像は保存時に選択してください。")
        return redirect("accounts:profile_edit")
    if request.method == "POST" and request.POST.get("action") == "discard_draft":
        request.session.pop(draft_key, None)
        return redirect("accounts:profile_edit")
    draft = request.session.get(draft_key)
    if request.method == "POST":
        upload = None
        try:
            with transaction.atomic():
                owner = lock_profile_owner(request.user.pk)
                if not owner.is_active:
                    raise PermissionDenied
                profile, _ = Profile.objects.get_or_create(user=owner)
                previous_matching = profile.allow_matching
                profile_form = ProfileEditorForm(request.POST, request.FILES, instance=profile)
                user_form = UserForm(request.POST, instance=owner)
                user_valid = user_form.is_valid()
                if profile_form.is_valid() and user_valid:
                    user_form.save()
                    profile = profile_form.save(commit=False)
                    if "profile_image" in request.FILES:
                        upload = profile.profile_image
                    apply_profile_changes(profile, profile_form, previous_matching)
                    grant = grant_if_complete(profile)
                    if grant:
                        schedule_celebration(request.session, grant)
                    request.session.pop(draft_key, None)
                    messages.success(request, "プロフィールを保存しました。")
                    return redirect("accounts:mypage")
        except Exception:
            discard_rolled_back_avatar(upload)
            raise
        progress = profile_progress(Profile.objects.get(user=owner))
        messages.error(request, "入力内容を確認してください。画像を選んだ場合は再選択してください。")
    else:
        profile, _ = Profile.objects.get_or_create(user=request.user)
        progress = profile_progress(profile)
        initial = {"residence": residence(request.user)}
        if draft is not None:
            initial.update(draft, from_draft=True)
            if "show_demographics" in draft:
                initial.setdefault("show_age", draft["show_demographics"])
                initial.setdefault("show_gender", draft["show_demographics"])
            initial["tag_levels"] = {int(key): value for key, value in draft["tag_levels"].items()}
        profile_form = ProfileEditorForm(instance=profile, initial=initial)
        user_form = UserForm(instance=request.user, initial=initial)

    return render(request, "accounts/profile_edit.html", {
        "profile_form": profile_form,
        "user_form": user_form,
        "categories": catalog_groups("tag", retained_items=profile_form.retained_tag_levels),
        "selected_tags": profile_form.tag_levels,
        "progress": progress,
        "profile_draft": draft is not None,
        "missing_keys": {item.key for item in progress.missing},
        "completion_keys": {item.key for item in PROFILE_ITEMS},
        "visibility_fields": [profile_form[key] for key in PUBLIC_PROFILE_LABELS],
        "editor_groups": (
            ("基本プロフィール", (user_form["username"], profile_form["profile_image"], profile_form["residence"])),
            ("自己紹介", (profile_form["bio"],)),
            ("職業・趣味", (profile_form["job"], profile_form["industry"])),
            ("ライフスタイル", tuple(profile_form[key] for key in ("drinking", "smoking", "income", "purpose"))),
            ("公開・利用設定", (profile_form["allow_matching"], user_form["home_screen"])),
        ),
    })



@login_required
@require_POST
def claim_profile_reward(request):
    grant = grant_existing_profile(request.user.pk)
    if grant:
        schedule_celebration(request.session, grant)
    return redirect("accounts:mypage")


@login_required
@require_POST
@transaction.atomic
def profile_image_delete(request):
    owner = lock_profile_owner(request.user.pk)
    profile = Profile.objects.filter(user=owner).first()
    if profile and profile.profile_image:
        image = profile.profile_image
        profile.profile_image = None
        profile.save(update_fields=["profile_image"])
        transaction.on_commit(lambda: image.delete(save=False), robust=True)
    return redirect("accounts:mypage")


# ログアウト＆アカウント削除（退会）
@login_required
def withdraw_confirm(request):
    return render(request, "accounts/withdraw_confirm.html")

# =========================
# ★ ログアウト
# =========================
@never_cache
def logout_view(request):

    # 🔥 完全ログアウト
    logout(request)

    # 🔥 session完全破棄
    request.session.flush()

    response = redirect("accounts:login")

    # 🔥 キャッシュ禁止
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response["Pragma"] = "no-cache"
    response["Expires"] = "0"

    # 🔥 Cookie削除
    response.delete_cookie("sessionid")
    response.delete_cookie("csrftoken")

    return response


# 退会処理（POSTのみ）
@login_required
def withdraw_execute(request):
    if request.method == "POST":
        user = request.user
        logout(request)
        user.delete()
        return redirect("diary:index")

    return redirect("accounts:withdraw_confirm")


# =========================
# ★ タグでユーザーを絞り込むビュー
# =========================
@login_required
def users_by_tag(request, tag_id):

    users = discover_people(CustomUser.objects.all(), request.user, ()).filter(
        profile__show_tags=True,
        profile__profile_tags__tag_id=tag_id,
        profile__profile_tags__level__in=(1, 2, 3),
        is_active=True,
        is_superuser=False
    ).exclude(id=request.user.id).distinct()

    # 🔥 マッチ取得
    matches = Match.objects.filter(
        Q(user1=request.user) | Q(user2=request.user)
    )

    matched_user_ids = []
    for match in matches:
        if match.user1 == request.user:
            matched_user_ids.append(match.user2.id)
        else:
            matched_user_ids.append(match.user1.id)

    # 🔥 LIKE済み
    liked_user_ids = UserLike.objects.filter(
        from_user=request.user
    ).values_list("to_user_id", flat=True)

    # =========================
    # 🔥 タグ一致がない場合
    # =========================
    if not users.exists():

        fallback_users = discover_people(CustomUser.objects.all(), request.user, ()).filter(
            is_active=True,
            is_superuser=False
        ).exclude(id=request.user.id)[:50]

        users = sorted(
            fallback_users,
            key=lambda u: compatibility(request.user, u),
            reverse=True
        )

        empty_message = "同じタグのユーザーはいません。おすすめユーザーを表示しています"

    else:
        users = sorted(
            users,
            key=lambda u: compatibility(request.user, u),
            reverse=True
        )

        empty_message = None

    return render(request, "accounts/users_by_tag.html", {
        "users": users,
        "matched_user_ids": matched_user_ids,
        "liked_user_ids": list(liked_user_ids),
        "empty_message": empty_message,
    })

# =========================
# ★ タグ完全一致ユーザービュー（タグマッチング）
# =========================

@login_required
def tag_match_users(request):
    user = request.user

    # =========================
    # 🔔 タグ一致未読を既読化
    # =========================
    visible_notifications(Notification.objects.filter(
        recipient=user,
        type="tag_match",
        is_read=False
    ), user.pk).update(
        is_read=True
    )

    # =========================
    # 🔥 自分のタグ取得
    # =========================
    my_tags = ProfileTag.objects.filter(
        profile__user=user, profile__allow_matching=True, level__in=(1, 2, 3),
    ).values_list("tag_id", flat=True)

    # =========================
    # 🔥 タグ一致ユーザー
    # =========================
    if not my_tags:

        users = CustomUser.objects.none()

    else:

        users = discover_people(CustomUser.objects.all(), user, ()).filter(
            profile__allow_matching=True,
            profile__profile_tags__tag_id__in=my_tags,
            profile__profile_tags__level__in=(1, 2, 3),
            is_active=True,
            is_superuser=False,
        ).exclude(
            id=user.id
        ).annotate(
            common_tags=Count(
                "profile__profile_tags",
                filter=Q(
                    profile__profile_tags__tag_id__in=my_tags,
                    profile__profile_tags__level__in=(1, 2, 3),
                )
            )
        ).order_by(
            "-common_tags"
        ).distinct()

    # =========================
    # 🔥 マッチ済みユーザー
    # =========================
    matched_user_ids = Match.objects.filter(
        Q(user1=user) | Q(user2=user)
    ).values_list(
        "user1",
        "user2"
    )

    matched_user_ids = {
        uid
        for pair in matched_user_ids
        for uid in pair
        if uid != user.id
    }

    # =========================
    # ❤️ LIKE済み
    # =========================
    liked_user_ids = UserLike.objects.filter(
        from_user=user
    ).values_list(
        "to_user_id",
        flat=True
    )

    return render(
        request,
        "accounts/tag_users.html",
        {
            "users": users,
            "matched_user_ids": matched_user_ids,
            "liked_user_ids": liked_user_ids,
        }
    )

# =========================
# エラー時、管理人宛てにメッセージ送信
# =========================
@login_required
@transaction.atomic
def contact_eden(request):
    try:
        admin_user = User.objects.get(username="eden")
    except User.DoesNotExist:
        return render(request, "accounts/contact_error.html")

    if request.method == "POST":
        lock_contact_pair(request.user.pk, admin_user.pk)
        if is_blocked(request.user.pk, admin_user.pk):
            raise Http404
        content = request.POST.get("content")

        Message.objects.create(
            sender=request.user,
            recipient=admin_user,
            content=content,
            is_important=True,
        )

        # ② 管理人にメールを送る
        send_mail(
            subject="【Lino】管理人宛てメッセージが届きました",
            message=(
                f"送信者：{request.user.username}\n\n"
                f"{content}"
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[admin_user.email],
        )

        messages.success(request, "管理人にメッセージを送信しました")

        # ③ 送信完了ページへ
        return redirect("accounts:contact_eden_done")

    return render(request, "accounts/contact_eden.html")

@login_required
def contact_eden_done(request):
    return render(request, "accounts/contact_eden_done.html")




# 404エラーページから管理人宛てにメッセージ送信（匿名）
@transaction.atomic
def contact_eden_public(request):
    try:
        admin_user = User.objects.get(username="eden")
    except User.DoesNotExist:
        return render(request, "accounts/contact_error.html")

    if request.method == "POST":
        if request.user.is_authenticated:
            lock_contact_pair(request.user.pk, admin_user.pk)
            if is_blocked(request.user.pk, admin_user.pk):
                raise Http404
        content = request.POST.get("content", "")

        Message.objects.create(
            sender=None,  # ← 匿名
            recipient=admin_user,
            content=f"[404ページから]\n\n{content}",
            is_important=True,
        )

        send_mail(
            subject="【Lino】404ページから連絡がありました",
            message=content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[admin_user.email],
        )

        return render(request, "accounts/contact_eden_done.html")

    return redirect("/")


# matting用のユーザーリストビュー（自分以外全員表示）
@method_decorator(login_required, name="dispatch")
class UserListView(ListView):
    model = User
    template_name = "accounts/user_list.html"
    context_object_name = "users"

    def get_queryset(self):

        # マッチ判定
        match_qs = Match.objects.filter(
            Q(user1=self.request.user, user2=OuterRef("pk")) |
            Q(user2=self.request.user, user1=OuterRef("pk"))
        )

        # LIKE判定
        like_qs = UserLike.objects.filter(
            from_user=self.request.user,
            to_user=OuterRef("pk")
        )

        return User.objects.exclude(
            id=self.request.user.id
        ).annotate(
            is_match=Exists(match_qs),
            is_liked=Exists(like_qs)
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        matches = Match.objects.filter(
            Q(user1=self.request.user) | Q(user2=self.request.user)
        )

        matched_user_ids = set()

        for match in matches:
            if match.user1 == self.request.user:
                matched_user_ids.add(match.user2.id)
            else:
                matched_user_ids.add(match.user1.id)

        context["matched_user_ids"] = matched_user_ids

        return context
    
# =========================
# ★ LIKE機能（重要）
# ＝========================
@login_required
@transaction.atomic
def like_user(request, user_id, *, keep_existing=False):
    
    if request.method != "POST":
        return JsonResponse({"status": "error"})

    to_user = get_object_or_404(User, id=user_id)
    me = request.user

    if me == to_user:
        return JsonResponse({"status": "error"})
    lock_contact_pair(me.pk, to_user.pk)
    if is_blocked(me.pk, to_user.pk):
        return JsonResponse({"status": "error"}, status=403)

    # =========================
    # 🔥 既存LIKEチェック
    # =========================
    existing_like = UserLike.objects.filter(
        from_user=me,
        to_user=to_user
    ).first()

    # =========================
    # ❌ 既にLIKE → 取り消し
    # =========================
    if existing_like:
        if keep_existing:
            return JsonResponse({"status": "liked"})
        existing_like.delete()

        CustomUser.objects.filter(id=to_user.id).update(
            received_likes_count=F('received_likes_count') - 1
        )

        Match.objects.filter(
            Q(user1=me, user2=to_user) |
            Q(user1=to_user, user2=me)
        ).delete()

        Notification.objects.filter(
            recipient=to_user,
            actor=me,
            type="like"
        ).delete()

        return JsonResponse({"status": "unliked"})


    # =========================
    # ✅ 新規LIKE
    # =========================
    if keep_existing:
        _, created = UserLike.objects.get_or_create(from_user=me, to_user=to_user)
        if not created:
            return JsonResponse({"status": "liked"})
    else:
        UserLike.objects.create(from_user=me, to_user=to_user)

    CustomUser.objects.filter(id=to_user.id).update(
        received_likes_count=F('received_likes_count') + 1
    )

    # =========================
    # 🔥 マッチ判定
    # =========================
    is_match = UserLike.objects.filter(
        from_user=to_user,
        to_user=me
    ).exists()

    if is_match:
        user1 = min(me, to_user, key=lambda u: u.id)
        user2 = max(me, to_user, key=lambda u: u.id)

        Match.objects.get_or_create(
            user1=user1,
            user2=user2
        )

        Notification.objects.create(
            recipient=me,
            actor=to_user,
            type="match",
            verb="さんとマッチしました"
        )

        Notification.objects.create(
            recipient=to_user,
            actor=me,
            type="match",
            verb="さんとマッチしました"
        )

        request.session["matched_user"] = to_user.username

        return JsonResponse({
            "status": "match",
            "username": to_user.username
        })

    # =========================
    # 👍 LIKE通知
    # =========================
    Notification.objects.create(
        recipient=to_user,
        actor=me,
        type="like",
        verb="さんがライクしました"
    )

    return JsonResponse({"status": "liked"})

    
# like_meビュー（自分がLIKEされたユーザーのリスト）
@never_cache
@login_required
def liked_me(request):
    user = request.user

    # =========================
    # 🔔 ライク未読を既読化
    # =========================
    visible_notifications(Notification.objects.filter(
        recipient=user,
        type="like",
        is_read=False
    ), user.pk).update(
        is_read=True
    )

    # =========================
    # 🔥 ライクしてきたユーザー
    # =========================
    users = CustomUser.objects.filter(
        given_likes__to_user=user
    ).exclude(pk__in=blocked_ids(user.pk)).annotate(
        like_count=Count(
            "given_likes",
            filter=Q(given_likes__to_user=user)
        )
    ).order_by("-like_count", "-last_login").distinct()

    # =========================
    # 🔥 マッチユーザーID（最適化）
    # =========================
    match_user_ids = set(
        Match.objects.filter(
            Q(user1=user) | Q(user2=user)
        ).values_list("user1_id", "user2_id")
    )

    # flatten（超スマート）
    match_user_ids = {
        uid for pair in match_user_ids for uid in pair
    }
    match_user_ids.discard(user.id)

    return render(request, "accounts/liked_me.html", {
        "users": users,
        "match_user_ids": match_user_ids,
    })

# =========================
# ★ match_resultビュー
# 相互LIKE成立 → DM可能
# =========================
@never_cache
@login_required
def match_result(request):
    username = request.session.pop("matched_user", None)

    if not username:
        return redirect("accounts:user_list")

    matched_user = get_object_or_404(
        CustomUser,
        username=username
    )

    me = request.user
    if is_blocked(me.pk, matched_user.pk):
        return redirect("accounts:user_list")

    # =========================
    # 🔥 相互LIKE（Match）確認
    # =========================
    is_match = Match.objects.filter(
        Q(user1=me, user2=matched_user) |
        Q(user1=matched_user, user2=me)
    ).exists()

    # =========================
    # ❌ MatchしていなければDM不可
    # =========================
    if not is_match:
        return redirect(
            "accounts:user_detail",
            username=matched_user.username
        )

    # =========================
    # 💬 相互LIKE成立 → DM可能
    # =========================
    redirect_url = reverse(
        "user_messages:send_message",
        args=[matched_user.username]
    )

    return render(request, "accounts/match_result.html", {
        "user": matched_user,
        "redirect_url": redirect_url,
    })

    # =========================
    # 🔥 ここが最重要（完全修正）
    # =========================
    if not me.is_verified:
        redirect_url = reverse("accounts:kyc_submit")
    else:
        redirect_url = reverse(
            "user_messages:send_message",
            args=[matched_user.username]
        )

    return render(request, "accounts/match_result.html", {
        "user": matched_user,
        "redirect_url": redirect_url,
    })

# match_listビュー（自分がマッチしたユーザーのリスト）
@never_cache
@login_required
def match_list(request):
    user = request.user

    # =========================
    # 🔔 マッチ未読を既読化
    # =========================
    visible_notifications(Notification.objects.filter(
        recipient=user,
        type="match",
        is_read=False
    ), user.pk).update(
        is_read=True
    )

    blocked = blocked_ids(user.pk)
    matches = Match.objects.filter(
        Q(user1=user) | Q(user2=user)
    ).exclude(Q(user1_id__in=blocked) | Q(user2_id__in=blocked))

    users = []

    for match in matches:
        if match.user1 == user:
            users.append(match.user2)
        else:
            users.append(match.user1)

    return render(request, "accounts/match_list.html", {
        "users": users
    })


@login_required
def notification_read(request, id):
    from notifications.views import open_notification

    return open_notification(request, pk=id)


# =========================
# 🌟 SPIRIT称号編集
# =========================
@login_required
def spirit_title_edit(request):

    user = request.user

    total_spirit = sum(spirit_breakdown(user).values())

    # =========================
    # 🌟 500 SPIRIT未満は利用不可
    # =========================
    if total_spirit < 500:

        messages.warning(
            request,
            "称号変更は500 SPIRIT以上で利用できます。"
        )

        return redirect("accounts:mypage")

    # =========================
    # 🌟 称号取得・作成
    # =========================
    spirit_title, created = SpiritTitle.objects.get_or_create(
        user=user
    )

    if request.method == "POST":

        form = SpiritTitleForm(
            request.POST,
            instance=spirit_title
        )

        if form.is_valid():

            form.save()

            messages.success(
                request,
                "SPIRIT称号を保存しました。"
            )

            return redirect("accounts:spirit_title_edit")

    else:

        form = SpiritTitleForm(
            instance=spirit_title
        )

    return render(
        request,
        "accounts/spirit_title_edit.html",
        {
            "form": form,
            "spirit_title": spirit_title,
            "total_spirit": total_spirit,
        }
    )
