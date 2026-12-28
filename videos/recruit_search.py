"""Recruit-only listing. All predicates run on an authorized queryset."""
from collections import defaultdict
from datetime import date, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from django import forms
from django.core.paginator import Paginator
from django.db.models import Case, Count, Exists, F, IntegerField, OuterRef, Q, Value, When
from django.db.models.functions import Coalesce, ExtractHour, TruncDate
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.models import JobCategory, Tag
from advertisements.utils import get_random_advertisements
from .models import Recruit, RecruitParticipant
from .recruit_access import PREFECTURES, visible_recruits
from .recruit_areas import MUNICIPALITIES
from .recruit_categories import CATEGORY_CHOICES, SUBCATEGORY_CHOICES, SUBCATEGORY_LABELS
from .recruit_discovery import audience_visible_recruits, with_viewer_state
from .recruit_profile import AGE_BANDS
from .recruit_publication import MEETING_WITHOUT_END_DURATION


JST = ZoneInfo("Asia/Tokyo")
TIMES = {"morning": (6, 11), "noon": (12, 14), "afternoon": (15, 17), "night": (18, 23), "late": (0, 5)}
CAPACITIES = {"two": (2, 2), "small": (3, 5), "medium": (6, 10), "large": (11, 20), "larger": (21, 101)}
STATES = [("open", "募集中"), ("low", "残りわずか"), ("full", "満員"), ("closed", "募集終了"),
          ("ended", "開催終了"), ("cancel", "開催中止")]
SORTS = [("new", "新着順"), ("event", "開催日が近い順"), ("remaining", "残り募集枠が少ない順"),
         ("budget", "参加費が安い順"), ("people", "参加人数が多い順")]
DAYS = [("today", "今日"), ("tomorrow", "明日"), ("week", "今週"), ("weekend", "今週末"),
        ("next_week", "来週"), ("month", "今月"), ("date", "日付指定"), ("period", "期間指定"), ("unknown", "日時未定")]


class RecruitSearchForm(forms.Form):
    q = forms.CharField(max_length=120, required=False, label="キーワード", widget=forms.TextInput(attrs={"type": "search", "placeholder": "キーワードで探す"}))
    category = forms.MultipleChoiceField(choices=CATEGORY_CHOICES, required=False, label="大カテゴリー")
    subcategory = forms.MultipleChoiceField(choices=SUBCATEGORY_CHOICES, required=False, label="小カテゴリー")
    prefecture = forms.MultipleChoiceField(choices=[(p, p) for p in PREFECTURES], required=False, label="都道府県")
    municipality = forms.MultipleChoiceField(required=False, label="市区町村")
    event_format = forms.MultipleChoiceField(choices=Recruit.FORMAT_CHOICES, required=False, label="開催形式")
    day = forms.ChoiceField(choices=[("", "指定なし"), *DAYS], required=False, label="開催日")
    date_from = forms.DateField(required=False, label="開始日・指定日", widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(required=False, label="終了日", widget=forms.DateInput(attrs={"type": "date"}))
    time = forms.MultipleChoiceField(choices=list(zip(TIMES, ("朝", "昼", "夕方", "夜", "深夜"))), required=False, label="時間帯")
    gender = forms.MultipleChoiceField(choices=Recruit.GENDER_CHOICES[1:3], required=False, label="性別条件")
    age_min = forms.IntegerField(required=False, min_value=18, max_value=120, label="対象年齢（下限）")
    age_max = forms.IntegerField(required=False, min_value=18, max_value=120, label="対象年齢（上限）")
    job_category = forms.ModelMultipleChoiceField(queryset=JobCategory.objects.none(), required=False, label="職業")
    tag = forms.ModelMultipleChoiceField(queryset=Tag.objects.none(), required=False, label="趣味")
    verified_only = forms.BooleanField(required=False, label="本人確認済み限定の募集")
    eligible = forms.BooleanField(required=False, label="自分が参加可能な募集のみ")
    people = forms.MultipleChoiceField(choices=list(zip(CAPACITIES, ("2人", "3〜5人", "6〜10人", "11〜20人", "21人以上"))), required=False, label="イベント全体定員")
    people_min = forms.IntegerField(required=False, min_value=1, max_value=101, label="人数（下限）")
    people_max = forms.IntegerField(required=False, min_value=1, max_value=101, label="人数（上限）")
    budget = forms.MultipleChoiceField(choices=[("free", "無料"), ("1000", "1,000円以下"), ("3000", "3,000円以下"), ("5000", "5,000円以下"), ("10000", "10,000円以下"), ("undecided", "未定")], required=False, label="1人当たりの予算")
    budget_min = forms.IntegerField(required=False, min_value=0, max_value=2147483647, label="金額（下限）")
    budget_max = forms.IntegerField(required=False, min_value=0, max_value=2147483647, label="金額（上限）")
    status = forms.MultipleChoiceField(choices=STATES, required=False, label="募集状況")
    application = forms.MultipleChoiceField(choices=[("none", "未応募"), ("applied", "応募済み"), ("pending", "承認待ち"), ("approved", "参加確定"), ("rejected", "応募不承認")], required=False, label="自分の応募状況")
    sort = forms.ChoiceField(choices=SORTS, required=False, label="並び替え")

    def __init__(self, data):
        super().__init__(data)
        for name, model in (("job_category", JobCategory), ("tag", Tag)):
            self.fields[name].queryset = model.objects.filter(is_active=True).order_by("name")
        areas = {}
        for key, (prefecture, label) in MUNICIPALITIES.items():
            areas.setdefault(prefecture, []).append((key, label))
        self.fields["municipality"].choices = list(areas.items())

    def clean(self):
        data = super().clean()
        for low, high in (("date_from", "date_to"), ("age_min", "age_max"), ("people_min", "people_max"), ("budget_min", "budget_max")):
            if data.get(low) is not None and data.get(high) is not None and data[low] > data[high]:
                self.add_error(high, "上限は下限以上に設定してください。")
        if data.get("day") in ("date", "period") and not data.get("date_from"):
            self.add_error("date_from", "日付を指定してください。")
        if data.get("day") == "period" and not data.get("date_to"):
            self.add_error("date_to", "終了日を指定してください。")
        return data


def union(conditions):
    result = Q(pk__in=[])
    for condition in conditions:
        result |= condition
    return result


def public_city_condition(codes):
    by_prefecture = defaultdict(list)
    for code in codes:
        by_prefecture[MUNICIPALITIES[code][0]].append(code)
    return union(Q(prefecture=prefecture, municipality__in=values) for prefecture, values in by_prefecture.items())


def keywords(queryset, phrase):
    for word in phrase.split():
        folded = word.casefold()
        queryset = queryset.filter(
            Q(title__icontains=word) | Q(description__icontains=word) | Q(user__username__icontains=word)
            | Q(prefecture__in=[name for name in PREFECTURES if folded in name.casefold()])
            | Q(category__in=[key for key, label in CATEGORY_CHOICES if folded in label.casefold()])
            | Q(subcategory__in=[key for key, label in SUBCATEGORY_LABELS.items() if folded in label.casefold()])
            | public_city_condition(key for key, (_, label) in MUNICIPALITIES.items() if folded in label.casefold())
        )
    return queryset


def date_window(day, today, first, last):
    sunday = today + timedelta(days=6 - today.weekday())
    if day == "month":
        month_end = date(today.year + (today.month == 12), today.month % 12 + 1, 1) - timedelta(days=1)
        return today, month_end
    tomorrow = today + timedelta(days=1)
    return {
        "today": (today, today), "tomorrow": (tomorrow, tomorrow), "week": (today, sunday),
        "weekend": (sunday - timedelta(days=1), sunday),
        "next_week": (sunday + timedelta(days=1), sunday + timedelta(days=7)),
        "date": (first, first), "period": (first, last),
    }.get(day)


def interval_filter(field, low, high):
    condition = Q()
    if low is not None:
        condition &= Q(**{field + "__gte": low})
    if high is not None:
        condition &= Q(**{field + "__lte": high})
    return condition


def refine(queryset, filters, now):
    if formats := filters["event_format"]:
        queryset = queryset.filter(event_format__in=formats)
    if filters["prefecture"] or filters["municipality"]:
        city_parents = {MUNICIPALITIES[code][0] for code in filters["municipality"]}
        prefectures = set(filters["prefecture"]) - city_parents
        queryset = queryset.filter(Q(prefecture__in=prefectures) | public_city_condition(filters["municipality"]))
    if filters["category"] or filters["subcategory"]:
        child_parents = {key.rsplit("-", 1)[0] for key in filters["subcategory"]}
        categories = set(filters["category"]) - child_parents
        queryset = queryset.filter(Q(category__in=categories) | Q(subcategory__in=filters["subcategory"]))
    if day := filters["day"]:
        if day == "unknown":
            queryset = queryset.filter(start_time__isnull=True)
        elif window := date_window(day, now.astimezone(JST).date(), filters["date_from"], filters["date_to"]):
            queryset = queryset.annotate(event_day=TruncDate("start_time", tzinfo=JST)).filter(event_day__range=window)
    if times := filters["time"]:
        queryset = queryset.annotate(event_hour=ExtractHour("start_time", tzinfo=JST)).filter(
            union(Q(event_hour__range=TIMES[key]) for key in times)
        )
    if genders := filters["gender"]:
        queryset = queryset.filter(target_gender__in=genders)
    if filters["age_min"] is not None or filters["age_max"] is not None:
        low, high = filters["age_min"] or 18, filters["age_max"] or 120
        mask = sum(bit for bit, start, end in AGE_BANDS if start <= high and (end is None or end >= low))
        queryset = queryset.annotate(matching_age=F("required_age_bands").bitand(mask)).filter(matching_age__gt=0)
    current = Recruit.objects.filter(pk=OuterRef("pk"))
    if jobs := filters["job_category"]:
        queryset = queryset.filter(Exists(current.filter(
            Q(required_job_categories__in=jobs) | Q(preferred_job_categories__in=jobs)
            | Q(required_jobs__category__in=jobs) | Q(audience_industries__in=jobs)
        )))
    if tags := filters["tag"]:
        queryset = queryset.filter(Exists(current.filter(Q(required_tags__in=tags) | Q(preferred_tags__in=tags))))
    if filters["verified_only"]:
        queryset = queryset.filter(verified_only=True)
    if filters["people"] or filters["people_min"] is not None or filters["people_max"] is not None:
        people = union(Q(total_capacity__range=CAPACITIES[key]) for key in filters["people"])
        if filters["people_min"] is not None or filters["people_max"] is not None:
            people |= interval_filter("total_capacity", filters["people_min"], filters["people_max"])
        queryset = queryset.filter(people, host_attends__isnull=False)
    if filters["budget"] or filters["budget_min"] is not None or filters["budget_max"] is not None:
        budget = union(
            Q(budget_yen=0) if key == "free" else Q(budget_state="undecided") if key == "undecided"
            else Q(budget_yen__range=(1, int(key))) for key in filters["budget"]
        )
        if filters["budget_min"] is not None or filters["budget_max"] is not None:
            budget |= interval_filter("budget_yen", filters["budget_min"], filters["budget_max"]) & Q(budget_yen__isnull=False)
        queryset = queryset.filter(budget)
    return keywords(queryset, filters["q"])


def search_recruits(request):
    from .views import eligible_recruits

    user, now = request.user, timezone.now()
    personal_fields = ("eligible", "application")
    params = request.GET.copy()
    if request.method == "POST":
        # Public criteria can be bookmarked; personal criteria are scoped to this session and account.
        submitted = request.POST
        params = submitted.copy()
        for name in list(params):
            if name not in RecruitSearchForm.base_fields or name in personal_fields:
                params.pop(name)
        params["mode"] = "recruits"
        params["search_version"] = "1"
        if user.is_authenticated:
            personal = {name: submitted.getlist(name)[:5] for name in personal_fields if name in submitted}
            if personal:
                saved = request.session.get("recruit_personal_search", {})
                history = saved.get("history", {}) if saved.get("user") == user.pk else {}
                entry = uuid4().hex
                history = dict([*history.items(), (entry, personal)][-30:])
                request.session["recruit_personal_search"] = {"user": user.pk, "history": history}
                params["personal"] = entry
        return redirect(f"{reverse('feed')}?{params.urlencode()}")
    public_params = params.copy()
    saved = request.session.get("recruit_personal_search", {})
    if params.get("personal") and user.is_authenticated and saved.get("user") == user.pk:
        personal = saved.get("history", {}).get(params["personal"], {})
        for name, values in personal.items():
            if name in personal_fields:
                params.setlist(name, values)
    form = RecruitSearchForm(params)
    approved = RecruitParticipant.objects.filter(recruit_id=OuterRef("pk"), status="approved").order_by().values("recruit_id")
    visible = Q(is_active=True)
    if user.is_authenticated:
        visible |= Q(user=user)
    queryset = audience_visible_recruits(visible_recruits(Recruit.objects.filter(visible), user), user)
    ended = Q(end_time__lte=now) | Q(end_time__isnull=True, start_time__lte=now-MEETING_WITHOUT_END_DURATION)
    closed = Q(is_active=False) | Q(status="closed") | Q(expires_at__lte=now) | Q(start_time__lte=now)
    queryset = queryset.select_related("user", "user__profile").defer("place", "latitude", "longitude", "online_join_details").annotate(
        approved_total=Coalesce(approved.annotate(total=Count("pk")).values("total"), Value(0)),
        host_increment=Case(When(host_attends=True, then=Value(1)), default=Value(0), output_field=IntegerField()),
    ).annotate(remaining=F("max_people")-F("approved_total"), total_capacity=F("max_people")+F("host_increment"),
               total_confirmed=F("approved_total")+F("host_increment")).annotate(
        search_status=Case(When(status="cancel", then=Value("cancel")), When(ended, then=Value("ended")),
                           When(closed, then=Value("closed")), When(Q(status="full") | Q(remaining__lte=0), then=Value("full")),
                           When(remaining__lte=2, then=Value("low")), default=Value("open"))
    )
    criteria = Recruit.objects.filter(pk=OuterRef("pk"))
    queryset = queryset.annotate(
        lists_job_conditions=Q(has_job_requirements=True) | Exists(criteria.filter(
            Q(preferred_job_categories__isnull=False) | Q(audience_industries__isnull=False),
        )),
        lists_tag_conditions=Q(has_tag_requirements=True) | Exists(criteria.filter(preferred_tags__isnull=False)),
    )
    if user.is_authenticated:
        queryset = with_viewer_state(queryset, user)
    else:
        # The established anonymous listing exposes open, unrestricted recruitment only.
        queryset = queryset.filter(status="open", target_gender="all", search_status__in=("open", "low"))
    if form.is_valid():
        data = form.cleaned_data
        statuses = data["status"] or ["open"]
        if "open" in statuses:
            statuses = [*statuses, "low"]
        queryset = refine(queryset.filter(search_status__in=statuses), data, now)
        if applications := data["application"]:
            if not user.is_authenticated:
                queryset = queryset.none()
            else:
                condition = Q(viewer_status__in=[key for key in applications if key not in ("none", "applied")])
                if "none" in applications:
                    condition |= Q(viewer_status__isnull=True) | Q(viewer_status="cancelled")
                if "applied" in applications:
                    condition |= Q(viewer_status__in=("pending", "approved", "rejected"))
                queryset = queryset.filter(condition)
        if data["eligible"]:
            queryset = eligible_recruits(queryset, user).filter(search_status__in=("open", "low"))
        sort = data["sort"] or "new"
    else:
        queryset, sort = queryset.none(), "new"
    order = {"new": ["-created_at"], "event": [F("start_time").asc(nulls_last=True)],
             "remaining": [F("remaining").asc()], "budget": [F("budget_yen").asc(nulls_last=True)],
             "people": ["-total_confirmed"]}[sort]
    page = Paginator(queryset.order_by(*order, "-pk"), 20).get_page(request.GET.get("page"))
    icons = dict(zip((key for key, _ in CATEGORY_CHOICES), ("♧", "♨", "☕", "♬", "♟", "⚑", "△", "◇", "◎", "♫", "✧", "☷", "▤", "⌁", "⋯")))
    state_labels = dict(STATES)
    application_labels = dict(form.fields["application"].choices)
    for recruit in page:
        recruit.category_icon = icons.get(recruit.category, "⋯")
        recruit.search_status_label = state_labels[recruit.search_status]
        recruit.viewer_status_label = application_labels.get(getattr(recruit, "viewer_status", None), "")
    # Only explicitly public criteria are echoed into paging links.
    params = public_params
    for name in list(params):
        if name not in form.fields and name != "personal":
            params.pop(name)
    params["mode"] = "recruits"
    params["search_version"] = "1"
    chips = []
    for name, value in form.cleaned_data.items() if form.is_valid() else ():
        if value is None or value == "" or value is False or name == "sort":
            continue
        values = [value] if isinstance(value, (str, int, date)) else list(value)
        field = form.fields[name]
        options = {}
        if isinstance(field, forms.ChoiceField) and not isinstance(field, forms.ModelMultipleChoiceField):
            for key, label in field.choices:
                if isinstance(label, (list, tuple)):
                    options.update(label)
                else:
                    options[key] = label
        for selected in values:
            key = str(getattr(selected, "pk", selected))
            label = field.label if isinstance(selected, bool) else f"{field.label}：{options.get(key, selected)}"
            removal = params.copy()
            if isinstance(selected, bool):
                removal.pop(name, None)
            else:
                remaining = [v for v in params.getlist(name) if v != key]
                removal.setlist(name, remaining)
            # Removing a required half of a date filter resets the entire date interval.
            if name in ("day", "date_from", "date_to"):
                for date_field in ("day", "date_from", "date_to"):
                    removal.pop(date_field, None)
            chips.append((label, removal.urlencode()))
    if params.get("personal"):
        chips = [(label, query) for label, query in chips if not label.startswith(("自分が", "自分の"))]
    personal_search = bool(params.get("personal") or any(name in form.data for name in personal_fields))
    advertisements = [] if personal_search else list(get_random_advertisements("feed"))
    feed_items = []
    for index, recruit in enumerate(page, 1):
        feed_items.append({"type": "recruit", "data": recruit})
        if advertisements and index % 5 == 0:
            feed_items.append({"type": "ad", "data": advertisements[(index // 5 - 1) % len(advertisements)]})
    response = render(request, "videos/recruit_search.html", {
        "form": form, "page": page, "query": params.urlencode(), "chips": chips,
        "feed_mode": "recruits", "feed_items": feed_items, "hide_external_ads": personal_search,
        "return_to": f"{reverse('feed')}?{params.urlencode()}",
        "personal_search": personal_search,
        "category_tiles": [(key, label, icons[key], key in (form["category"].value() or [])) for key, label in CATEGORY_CHOICES],
    })
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "same-origin"
    return response
