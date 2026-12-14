from datetime import timedelta

from django.db.models import Exists, F, IntegerField, OuterRef, Q, Value
from django.db.models.functions import Cast
from django.utils import timezone
from django.utils.dateparse import parse_date

from accounts.models import Profile, ProfileTag
from accounts.profile_progress import residence

from .models import Recruit, RecruitFavorite, RecruitParticipant, RecruitPreference
from .recruit_areas import municipality_label
from .recruit_access import PREFECTURES, visible_recruits


def discover_recruits(user):
    now = timezone.now()
    queryset = visible_recruits(
        Recruit.objects.filter(is_active=True, status__in=("open", "full"))
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .filter(Q(end_time__isnull=True) | Q(end_time__gt=now))
        .filter(Q(start_time__isnull=True) | Q(start_time__gt=now)),
        user,
    )

    return audience_visible_recruits(queryset, user)


def audience_visible_recruits(queryset, user):
    from .recruit_profile import demographic_match, with_audience_match

    queryset = with_target_requirements(queryset)
    unrestricted = Q(audience_mode="none", target_gender="all") | Q(audience_mode="preferred")
    if not user.is_authenticated:
        return queryset.filter(unrestricted | Q(
            audience_mode="legacy", target_gender="all", required_age_bands=0,
            required_residence_prefecture="", has_job_requirements=False, has_tag_requirements=False,
        ))

    profile = Profile.objects.select_related("job").filter(user=user).first()
    preference = RecruitPreference.objects.filter(user=user, residence_matching=True).first()
    queryset, demographics = demographic_match(queryset, user, profile, preference)
    current = Recruit.objects.filter(pk=OuterRef("pk"))
    jobs = Q(has_job_requirements=False)
    if profile and profile.job_id and profile.allow_matching:
        jobs |= Q(Exists(current.filter(
            Q(required_jobs=profile.job_id) | Q(required_job_categories=profile.job.category_id),
        )))
    tags = Q(has_tag_requirements=False)
    if profile and (profile.show_tags or profile.allow_matching):
        tags |= Q(Exists(current.filter(required_tags__in=profile.profile_tags.filter(
            level__in=(1, 2, 3),
        ).values("tag_id"))))
    mandatory = demographics & jobs & tags & (
        Q(audience_mode="legacy") | Q(audience_mode="required", audience_match=1)
    )
    return with_audience_match(queryset, profile).filter(Q(user=user) | unrestricted | mandatory)


def with_profile_matches(queryset, user):
    profile = Profile.objects.select_related("job").filter(user=user).first()
    from .recruit_profile import demographic_match, with_audience_match
    preference = RecruitPreference.objects.filter(user=user, residence_matching=True).first()
    queryset, demographic = demographic_match(queryset, user, profile, preference)
    demographic &= (
        ~Q(target_gender="all") | ~Q(required_age_bands=0) | ~Q(required_residence_prefecture="")
    )

    tags = ProfileTag.objects.none().values("tag_id")
    if profile and (profile.show_tags or profile.allow_matching):
        tags = profile.profile_tags.filter(level__in=(1, 2, 3)).values("tag_id")
    category_ids = [profile.job.category_id] if profile and profile.job_id and profile.allow_matching else []
    job_ids = [profile.job_id] if category_ids else []
    industry_ids = [profile.industry_id] if profile and profile.allow_matching and profile.industry_id else []
    current = Recruit.objects.filter(pk=OuterRef("pk"))
    return with_audience_match(queryset, profile).annotate(
        tag_match=Exists(current.filter(Q(preferred_tags__in=tags) | Q(required_tags__in=tags))),
        job_match=Exists(current.filter(
            Q(preferred_job_categories__in=category_ids) | Q(required_job_categories__in=category_ids)
            | Q(required_jobs__in=job_ids)
        )),
        industry_match=Exists(current.filter(audience_industries__in=industry_ids)),
    ).annotate(
        profile_match_score=Cast("tag_match", IntegerField()) + Cast("job_match", IntegerField())
        + Cast("industry_match", IntegerField())
        + F("audience_match") * Cast("has_additional_audience", IntegerField()) + Cast(demographic, IntegerField()),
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
                condition |= Q(required_jobs__category=value) | Q(audience_industries=value)
            queryset = queryset.filter(Exists(Recruit.objects.filter(condition, pk=OuterRef("pk"))))

    if user.is_authenticated:
        if params.get("favorites") == "1":
            queryset = queryset.filter(is_favorite=True)
        if params.get("tag_match") == "1":
            queryset = queryset.filter(tag_match=True)
        if params.get("job_match") == "1":
            queryset = queryset.filter(Q(job_match=True) | Q(industry_match=True))
        if params.get("occupation_match") == "1":
            queryset = queryset.filter(job_match=True)
        if params.get("industry_match") == "1":
            queryset = queryset.filter(industry_match=True)
        if params.get("matching") == "1":
            queryset = queryset.filter(profile_match_score__gt=0)
        if params.get("nearby") == "1":
            area = residence(user)
            queryset = queryset.filter(prefecture=area) if area in PREFECTURES else queryset.none()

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
