"""Shared matching values and discovery rules."""


from .profile_catalog import DRINKING, PREFECTURES, PURPOSES, SMOKING

FILTER_CHOICES = {
    "region": {area: area for area in PREFECTURES},
    "drinking": dict(DRINKING),
    "smoking": dict(SMOKING),
    "profile_purpose": PURPOSES,
}


def lifestyle_traits(profile, area):
    if profile is None or not profile.allow_matching:
        return {}
    values = {
        "region": area,
        "drinking": profile.drinking,
        "smoking": profile.smoking,
        "profile_purpose": profile.purpose,
    }
    return {key: value for key, value in values.items() if value in FILTER_CHOICES[key]}


def discover_people(queryset, user, filters):
    from videos.recruit_access import blocked_ids
    from videos.models import RecruitPreference

    queryset = queryset.filter(is_active=True, is_superuser=False).exclude(
        pk__in=RecruitPreference.objects.filter(restricted=True).values("user_id"),
    )
    if not user.is_authenticated:
        return queryset
    queryset = queryset.exclude(pk=user.pk).exclude(pk__in=blocked_ids(user.pk))
    profile = getattr(user, "profile", None)
    relative = set(filters) & {"job", "industry", "tags", "region", "age", "purpose"}
    if not relative:
        return queryset
    if not profile or not profile.allow_matching:
        return queryset.none()
    from .profile_progress import residence

    fields = {
        "job": ("profile__job_id", profile.job_id),
        "industry": ("profile__industry_id", profile.industry_id),
        "region": ("recruitpreference__residence_prefecture", residence(user) if "region" in relative else None),
        "purpose": ("profile__purpose", profile.purpose if profile.purpose in PURPOSES else None),
    }
    queryset = queryset.filter(profile__allow_matching=True)
    for kind in relative & fields.keys():
        key, value = fields[kind]
        if not value:
            return queryset.none()
        queryset = queryset.filter(**{key: value})
    if "tags" in relative:
        queryset = queryset.filter(
            profile__profile_tags__tag_id__in=profile.profile_tags.filter(level__in=(1, 2, 3)).values("tag_id"),
            profile__profile_tags__level__in=(1, 2, 3),
        )
    if "age" in relative:
        from datetime import date
        from django.utils import timezone

        age = user.get_age()
        if age is None or age < 18:
            return queryset.none()
        minimum = max(18, age // 10 * 10)
        maximum = age // 10 * 10 + 9
        today = timezone.localdate()
        def birthday(years_ago):
            year = today.year - years_ago
            try:
                return today.replace(year=year)
            except ValueError:  # Feb 29 in a non-leap birth year
                return date(year, 2, 28)
        queryset = queryset.filter(birth_date__gt=birthday(maximum + 1), birth_date__lte=birthday(minimum))
    return queryset.distinct()
