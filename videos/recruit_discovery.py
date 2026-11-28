from datetime import timedelta

from django.db.models import Exists, F, OuterRef, Q, Value
from django.utils import timezone
from django.utils.dateparse import parse_date

from accounts.models import Profile, ProfileTag

from .models import Recruit, RecruitFavorite, RecruitParticipant
from .recruit_areas import municipality_label
from .recruit_access import PREFECTURES, visible_recruits


def discover_recruits(user):
    now = timezone.now()
    return visible_recruits(
        Recruit.objects.filter(is_active=True, status__in=("open", "full"))
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .filter(Q(end_time__isnull=True) | Q(end_time__gt=now))
        .filter(Q(start_time__isnull=True) | Q(start_time__gt=now)),
        user,
    )


def with_profile_matches(queryset, user):
    profile = Profile.objects.select_related("job").filter(user=user).first()
    tags = ProfileTag.objects.filter(profile=profile).values("tag_id") if profile else ProfileTag.objects.none().values("tag_id")
    category_ids = [profile.job.category_id] if profile and profile.job_id else []
    job_ids = [profile.job_id] if profile and profile.job_id else []
    current = Recruit.objects.filter(pk=OuterRef("pk"))
    return queryset.annotate(
        tag_match=Exists(current.filter(Q(preferred_tags__in=tags) | Q(required_tags__in=tags))),
        job_match=Exists(current.filter(
            Q(preferred_job_categories__in=category_ids)
            | Q(required_job_categories__in=category_ids) | Q(required_jobs__in=job_ids)
        )),
    )


def with_viewer_state(queryset, user):
    return queryset.annotate(
        is_favorite=Exists(RecruitFavorite.objects.filter(user=user, recruit_id=OuterRef("pk"))),
        viewer_status=RecruitParticipant.objects.filter(
            recruit_id=OuterRef("pk"), user=user
        ).values("status")[:1],
    )


def with_target_requirements(queryset):
    current = Recruit.objects.filter(pk=OuterRef("pk"))
    return queryset.annotate(
        has_job_requirements=Exists(current.filter(
            Q(required_jobs__isnull=False) | Q(required_job_categories__isnull=False)
        )),
        has_tag_requirements=Exists(current.filter(required_tags__isnull=False)),
    )


def limited_integer(value, max_value=2147483647):
    if value and value.isascii() and value.isdecimal() and len(value) <= 10:
        number = int(value)
        if 1 <= number <= max_value:
            return number
    return None


def filter_recruits(queryset, params, user):
    area = params.get("prefecture")
    category = params.get("category")
    if area in PREFECTURES:
        queryset = queryset.filter(prefecture=area)
    municipality = params.get("municipality", "")
    if municipality_label(municipality, area):
        queryset = queryset.filter(municipality=municipality)
    if category in dict(Recruit.CATEGORY_CHOICES):
        queryset = queryset.filter(category=category)
    if params.get("available") == "1":
        queryset = queryset.filter(status="open", approved_total__lt=F("max_people"))
    if capacity := limited_integer(params.get("capacity")):
        queryset = queryset.filter(max_people__gte=capacity)
    if remaining := limited_integer(params.get("remaining")):
        queryset = queryset.filter(max_people__gte=F("approved_total") + Value(remaining), status="open")

    for parameter, required, preferred in (
        ("tag", "required_tags", "preferred_tags"),
        ("job_category", "required_job_categories", "preferred_job_categories"),
    ):
        if value := limited_integer(params.get(parameter)):
            condition = Q(**{required: value}) | Q(**{preferred: value})
            if parameter == "job_category":
                condition |= Q(required_jobs__category=value)
            queryset = queryset.filter(Exists(Recruit.objects.filter(condition, pk=OuterRef("pk"))))

    if user.is_authenticated:
        if params.get("favorites") == "1":
            queryset = queryset.filter(is_favorite=True)
        if params.get("tag_match") == "1":
            queryset = queryset.filter(tag_match=True)
        if params.get("job_match") == "1":
            queryset = queryset.filter(job_match=True)
        if params.get("matching") == "1":
            queryset = queryset.filter(Q(tag_match=True) | Q(job_match=True))

    today = timezone.localdate()
    day = params.get("day")
    if day == "now":
        return queryset.filter(start_time__gte=timezone.now(), start_time__date=today)
    if day == "today":
        return queryset.filter(start_time__date=today)
    if day == "tomorrow":
        return queryset.filter(start_time__date=today + timedelta(days=1))
    if day == "week":
        return queryset.filter(start_time__date__range=(today, today + timedelta(days=6 - today.weekday())))
    try:
        date = parse_date(params.get("date", ""))
    except ValueError:
        date = None
    return queryset.filter(start_time__date=date) if date else queryset
