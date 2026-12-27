from accounts.reward_source import coordinate_rewards
from django.shortcuts import render, get_object_or_404
from django.views.generic import View, CreateView, ListView, DetailView, UpdateView, DeleteView
from django.views.decorators.http import require_POST
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.urls import reverse_lazy
from cloudinary.exceptions import Error as CloudinaryError
from django.core import signing
from django.db import DatabaseError
from django.shortcuts import redirect
from .forms import PageForm, CreatePageForm
from .models import Page, LikeRecord, GuestLikeRecord, SiteNotice, SiteNoticeRead
from django.contrib.auth import get_user_model
from datetime import datetime
from zoneinfo import ZoneInfo
from accounts.models import CustomUser
from django.http import Http404, JsonResponse
from django.db.models import Count
from accounts.utils import save_page_log
import uuid
from django.db import transaction
from django.contrib import messages

User = get_user_model()
DIARY_LIKE_LIMIT = 10


class IndexView(View):
    def get(self, request):
        if request.user.is_authenticated:
            save_page_log(request, "index")

        datetime_now = datetime.now(
            ZoneInfo("Asia/Tokyo")
        ).strftime("%Y年%m月%d日 %H:%M:%S")

        # ==========================================
        # 🔔 すべてのお知らせ
        # ==========================================
        all_notices = SiteNotice.objects.all().order_by(
            "-published_at"
        )

        # ==========================================
        # 🔔 未読のお知らせ
        # ==========================================
        active_notices = SiteNotice.objects.filter(
            is_active=True
        ).order_by("-published_at")

        if request.user.is_authenticated:

            read_notice_ids = SiteNoticeRead.objects.filter(
                user=request.user
            ).values_list(
                "notice_id",
                flat=True
            )

            notices = active_notices.exclude(
                id__in=read_notice_ids
            )

        else:

            read_notice_ids = request.session.get(
                "read_site_notice_ids",
                []
            )

            notices = active_notices.exclude(
                id__in=read_notice_ids
            )

        return render(
            request,
            "diary/index.html",
            {
                "datetime_now": datetime_now,
                "notices": notices,
                "all_notices": all_notices,
            }
        )
    


@require_POST
def mark_site_notices_read(request):
    import json

    try:
        data = json.loads(request.body)
    except (ValueError, RecursionError):
        return JsonResponse({"success": False}, status=400)

    notice_ids = data.get("notice_ids") if isinstance(data, dict) else None
    if not isinstance(notice_ids, list) or len(notice_ids) > 1000:
        return JsonResponse({"success": False}, status=400)

    parsed_ids = set()
    for value in notice_ids:
        if isinstance(value, str) and 0 < len(value) <= 19 and value.isascii() and value.isdecimal():
            value = int(value)
        if type(value) is not int or not 1 <= value <= 9223372036854775807:
            return JsonResponse({"success": False}, status=400)
        parsed_ids.add(value)

    if request.user.is_authenticated:
        for notice in SiteNotice.objects.filter(pk__in=parsed_ids):
            SiteNoticeRead.objects.get_or_create(user=request.user, notice=notice)
    else:
        parsed_ids.update(request.session.get("read_site_notice_ids", []))
        request.session["read_site_notice_ids"] = list(
            SiteNotice.objects.filter(pk__in=parsed_ids).order_by("-pk").values_list("pk", flat=True)[:1000]
        )

    return JsonResponse(
        {"success": True}
    )

class PageCreateView(LoginRequiredMixin, CreateView):
    model = Page
    form_class = CreatePageForm
    template_name = "diary/page_form.html"

    def get_initial(self):
        return {
            "is_public": "0",
            "submission": signing.dumps([self.request.user.pk, uuid.uuid4().hex], salt="diary.create"),
        }

    def form_valid(self, form):
        user = self.request.user
        try:
            owner, key = signing.loads(form.cleaned_data["submission"], salt="diary.create")
        except signing.BadSignature:
            owner = None
        if owner != user.pk:
            form.add_error(None, "投稿情報を確認できません。画面を開き直してください。")
            return self.form_invalid(form)

        try:
            with transaction.atomic():
                # Serialize retries before the Cloudinary upload, even across workers.
                coordinate_rewards()
                User.objects.select_for_update().get(pk=user.pk)
                self.object = Page.objects.filter(pk=key, author=user).first()
                if self.object is None:
                    self.object = form.save(commit=False)
                    self.object.pk = uuid.UUID(key)
                    self.object.author = user
                    self.object.reward_nonce = key
                    self.object.save(force_insert=True)
        except (DatabaseError, CloudinaryError, OSError):
            form.add_error(None, "保存できませんでした。写真は再選択して、もう一度お試しください。")
            return self.form_invalid(form)

        messages.success(self.request, "投稿しました。")
        if self.object.is_public and self.request.GET.get("from") == "public":
            return redirect("diary:public_diary_list")
        return redirect("diary:page_list")


class PageListView(LoginRequiredMixin, ListView):
    model = Page
    template_name = "diary/page_list.html"
    context_object_name = "page_list"

    def get_queryset(self):
        return Page.objects.filter(
            author=self.request.user
        )


class PageDetailView(DetailView):
    model = Page
    template_name = "diary/page_detail.html"
    context_object_name = "page"

    def get_object(self):

        page = get_object_or_404(
            Page,
            pk=self.kwargs["pk"]
        )

        # 公開日記
        if page.is_public:
            return page

        # 非公開日記は本人だけ
        if self.request.user.is_authenticated and page.author == self.request.user:
            return page

        raise Http404()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["like_limit"] = DIARY_LIKE_LIMIT
        context["my_likes"] = 0
        if self.request.user.is_authenticated and self.object.author_id != self.request.user.pk:
            context["my_likes"] = self.object.like_records.filter(
                user=self.request.user
            ).values_list("like_count", flat=True).first() or 0
        context["remaining"] = max(0, DIARY_LIKE_LIMIT - context["my_likes"])
        context["previous_url"] = self.request.META.get("HTTP_REFERER")
        return context


class PageUpdateView(LoginRequiredMixin, UpdateView):
    @transaction.atomic
    def post(self, request, *args, **kwargs):
        coordinate_rewards()
        return super().post(request, *args, **kwargs)

    model = Page
    form_class = PageForm
    template_name = "diary/page_update.html"

    def get_queryset(self):
        pages = Page.objects.filter(author=self.request.user)
        return pages.select_for_update() if self.request.method == "POST" else pages

    def form_valid(self, form):

        if self.request.POST.get("picture-clear"):
            if form.instance.picture:
                form.instance.picture.delete(save=False)
            form.instance.picture = None

        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("diary:page_detail", kwargs={"pk": self.object.pk})
    
class PageDeleteView(LoginRequiredMixin, DeleteView):
    model = Page
    template_name = "diary/page_confirm_delete.html"
    success_url = reverse_lazy("diary:page_list")

    def get_queryset(self):
        return Page.objects.filter(author=self.request.user)


@login_required
def user_diary_list(request, user_id):
    user = get_object_or_404(CustomUser, id=user_id)

    diaries = Page.objects.filter(
        author=user,
        is_public=True
    )

    return render(request, "diary/user_diary_list.html", {
        "diaries": diaries,
        "user": user
    })


class UserDetailView(DetailView):
    model = User
    template_name = "accounts/user_detail.html"
    context_object_name = "user"

    def get_object(self):
        return get_object_or_404(
            User,
            username=self.kwargs['username']
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context["public_pages"] = Page.objects.filter(
            author=self.object,
            is_public=True
        )

        return context



@transaction.atomic
def like_diary(request, pk):

    if request.method != "POST":
        return JsonResponse(
            {"error": "Invalid request"},
            status=400
        )

    # ログインユーザーのみ
    if not request.user.is_authenticated:
        return JsonResponse(
            {
                "error": "ログインが必要です"
            },
            status=401
        )

    coordinate_rewards()
    # 対象の日記をロック
    page = get_object_or_404(
        Page.objects.select_for_update(),
        pk=pk
    )

    # 自分自身の日記にはいいね不可
    if page.author_id == request.user.pk:
        return JsonResponse(
            {
                "error": "自分の日記にはいいねできません"
            },
            status=403
        )

    if not page.is_public:
        raise Http404

    # An old client without a counter can only request the first like.
    expected = request.POST.get("expected_count", request.POST.get("expected", "0"))
    if not expected.isascii() or not expected.isdecimal() or len(expected) > 10:
        return JsonResponse({"error": "Invalid count"}, status=400)

    record = page.like_records.filter(user=request.user).first()
    count = record.like_count if record else 0
    accepted = count < DIARY_LIKE_LIMIT and int(expected) == count
    if accepted:
        count += 1
        if record is None:
            LikeRecord.objects.create(user=request.user, page=page, like_count=count)
        else:
            record.like_count = count
            record.save(update_fields=["like_count", "updated_at"])
        page.refresh_from_db(fields=["likes"])

    return JsonResponse({
        "likes": page.likes,
        "unique_users": page.liked_users.count(),
        "user_like_count": count,
        "already_liked": not accepted,
        "limit_reached": count >= DIARY_LIKE_LIMIT,
        "at_limit": count >= DIARY_LIKE_LIMIT,
        "remaining": max(0, DIARY_LIKE_LIMIT - count),
    })


class PublicDiaryListView(ListView):

    model = Page

    template_name = "diary/public_diary_list.html"

    context_object_name = "page_list"

    paginate_by = 20

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        for page in context["page_list"]:
            if page.picture:
                page.thumbnail = page.picture.build_url(
                    secure=True, width=1280, crop="limit", quality="auto", fetch_format="auto",
                )
        return context

    def get_queryset(self):

        return Page.objects.filter(
            is_public=True,
            author__is_active=True
        ).select_related(
            "author__profile", "author__spirit_title"
        ).annotate(member_count=Count("liked_users")).order_by("-created_at", "-pk")

index = IndexView.as_view()
page_create = PageCreateView.as_view()
page_list = PageListView.as_view()
page_detail = PageDetailView.as_view()
page_update = PageUpdateView.as_view()
page_delete = PageDeleteView.as_view()
public_diary_list = PublicDiaryListView.as_view()
