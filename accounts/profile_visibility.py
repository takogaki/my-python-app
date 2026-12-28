"""Publish only profile values with their own display permission."""

from .profile_catalog import DRINKING, INCOME, PREFECTURES, PURPOSES, SMOKING
from .profile_progress import residence

PUBLIC_PROFILE_LABELS = {
    "show_bio": "自己紹介を公開する",
    "show_gender": "性別を公開する",
    "show_age": "年齢（満年齢）をログインユーザーに公開する",
    "show_region": "居住地域（都道府県）を公開する",
    "show_job": "職業を公開する",
    "show_industry": "業種を公開する",
    "show_tags": "趣味・興味を公開する",
    "show_drinking": "飲酒を公開する",
    "show_smoking": "喫煙を公開する",
    "show_income": "年収を公開する",
    "show_purpose": "利用目的を公開する",
}


def visible_age(request, user):
    """Only for existing profile surfaces. Never use this to authorize actions."""
    viewer = getattr(request, "user", None)
    if not viewer or not viewer.is_authenticated or not viewer.is_active:
        return ""
    if not user or not user.is_active or not getattr(getattr(user, "profile", None), "show_age", False):
        return ""
    if viewer.pk != user.pk:
        if not hasattr(request, "_age_blocks"):
            from videos.models import RecruitBlock
            from django.db.models import Q

            pairs = RecruitBlock.objects.filter(
                Q(blocker_id=viewer.pk) | Q(blocked_id=viewer.pk)
            ).values_list("blocker_id", "blocked_id")
            request._age_blocks = {b if a == viewer.pk else a for a, b in pairs}
        if user.pk in request._age_blocks:
            return ""
    request._contains_age = True
    return user.age_label


def public_profile_values(request, user, profile):
    if profile is None:
        return "", [], []

    declined = set(profile.declined_fields)
    age, gender = visible_age(request, user), user.public_gender
    area = residence(user) if profile.show_region and "residence" not in declined else ""
    demographics = [(name, value) for name, value in (
        ("年齢", age), ("性別", gender), ("居住地域", area if area in PREFECTURES else ""),
    ) if value]
    facts = list(demographics)

    if profile.show_job and "job" not in declined and profile.job:
        facts.append(("職業", profile.job.name))
    if profile.show_industry and "industry" not in declined and profile.industry:
        facts.append(("業種", profile.industry.name))
    for name, label, choices in (
        ("drinking", "飲酒", DRINKING), ("smoking", "喫煙", SMOKING),
        ("income", "年収", INCOME), ("purpose", "利用目的", PURPOSES),
    ):
        if getattr(profile, f"show_{name}"):
            value = dict(choices).get(getattr(profile, name))
            if value:
                facts.append((label, value))

    return profile.bio.strip() if profile.show_bio else "", [value for _, value in demographics], facts
