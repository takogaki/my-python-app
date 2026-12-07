"""Additional recruitment criteria backed by the shared profile vocabulary."""

from django.core.exceptions import ValidationError
from django.db.models import Exists, F, IntegerField, OuterRef, Q
from django.db.models.functions import Cast

from accounts.profile_catalog import available_choices
from accounts.profile_matching import FILTER_CHOICES, lifestyle_traits

MODE_CHOICES = (
    ("none", "条件指定なし"), ("preferred", "該当者を優先"),
    ("required", "該当者のみ応募可能"), ("legacy", "条件ごとに必須・希望を指定"),
)
AGE_BANDS = ((1, 18, 24), (2, 25, 34), (4, 35, 44), (8, 45, 54), (16, 55, None))
RECRUIT_GENDERS = {"M": "male", "F": "female", "O": "other"}
# Keep these bit values stable when extending the vocabulary.
MASKS = {
    "drinking": {"never": 1, "sometimes": 2, "often": 4},
    "smoking": {"never": 1, "sometimes": 2, "often": 4},
    "profile_purpose": {"chat": 1, "friends": 2, "hobby": 4, "work": 8, "industry": 16, "dating": 32},
}
LABELS = {"drinking": "飲酒", "smoking": "喫煙", "profile_purpose": "利用目的"}
FIELD_NAMES = {key: f"audience_{key}" for key in MASKS}


def read_audience(post, recruit=None):
    from accounts.models import JobCategory
    from .recruit_discovery import limited_integer

    mode = post.get("audience_mode", "legacy")
    if mode not in dict(MODE_CHOICES):
        raise ValidationError("募集対象の指定方法を選択してください。")
    fields = {"audience_mode": mode}
    for key, bits in MASKS.items():
        values = set(post.getlist(FIELD_NAMES[key]))
        if values - bits.keys():
            raise ValidationError("募集対象に無効な条件が含まれています。")
        fields[FIELD_NAMES[key]] = sum(bits[value] for value in values)
    raw = post.getlist("audience_industries")
    industries = {limited_integer(value) for value in raw}
    retained = recruit.audience_industries.values("pk") if recruit and industries else ()
    if None in industries or available_choices(JobCategory.objects.filter(pk__in=industries), retained).count() != len(industries):
        raise ValidationError("募集対象に無効な業種が含まれています。")
    if mode in ("none", "legacy"):
        fields.update(dict.fromkeys(FIELD_NAMES.values(), 0))
        industries.clear()
    return fields, industries


def age_band_mask(user):
    age = user.get_age()
    if age is None:
        return 0
    return next((bit for bit, low, high in AGE_BANDS if low <= age and (high is None or age <= high)), 0)


def demographic_allowed(profile, field):
    # Preserve the eligibility rule for public information or matching consent.
    return not profile or profile.allow_matching or getattr(profile, f"show_{field}")


def demographic_match(queryset, user, profile, preference):
    gender = RECRUIT_GENDERS.get(user.gender) if demographic_allowed(profile, "gender") else None
    age = age_band_mask(user) if demographic_allowed(profile, "age") else 0
    area = preference.residence_prefecture if preference else ""
    municipality = preference.residence_municipality if preference else ""
    queryset = queryset.alias(viewer_age_match=F("required_age_bands").bitand(age))
    matches = (
        (Q(target_gender="all") | Q(target_gender=gender))
        & (Q(required_age_bands=0) | Q(viewer_age_match__gt=0))
        & (Q(required_residence_prefecture="") | Q(required_residence_prefecture=area))
        & (Q(required_residence_municipality="") | Q(required_residence_municipality=municipality))
    )
    return queryset, matches


def choices_for_editor(recruit):
    return [
        (FIELD_NAMES[key], LABELS[key], [
            (value, label, bool(recruit and getattr(recruit, FIELD_NAMES[key]) & MASKS[key][value]))
            for value, label in FILTER_CHOICES[key].items()
        ])
        for key in MASKS
    ]


def audience_choices(recruit):
    return [
        (label, text)
        for _, label, options in choices_for_editor(recruit)
        for _, text, selected in options if selected
    ]


def audience_matches(user, recruit):
    profile = getattr(user, "profile", None)
    values = lifestyle_traits(profile, "")
    if not all(
        not getattr(recruit, name) or getattr(recruit, name) & MASKS[key].get(values.get(key), 0)
        for key, name in FIELD_NAMES.items()
    ):
        return False
    industries = {industry.pk for industry in recruit.audience_industries.all()}
    return not industries or bool(profile and profile.allow_matching and profile.industry_id in industries)


def with_audience_match(queryset, profile):
    from .models import Recruit

    values = lifestyle_traits(profile, "")
    industry = profile.industry_id if profile and profile.allow_matching else None
    linked = Recruit.audience_industries.through.objects.filter(recruit_id=OuterRef("pk"))
    allowed = ~Q(Exists(linked)) | Q(Exists(linked.filter(jobcategory_id=industry)))
    for key, name in FIELD_NAMES.items():
        alias = f"{name}_fits"
        queryset = queryset.alias(**{alias: F(name).bitand(MASKS[key].get(values.get(key), 0))})
        allowed &= Q(**{name: 0}) | Q(**{f"{alias}__gt": 0})
    has_audience = Q(Exists(linked))
    for name in FIELD_NAMES.values():
        has_audience |= Q(**{f"{name}__gt": 0})
    return queryset.annotate(
        audience_match=Cast(Q(audience_mode__in=("required", "preferred")) & allowed, IntegerField()),
        has_additional_audience=has_audience,
    )
