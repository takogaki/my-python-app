from uuid import UUID

from django.core.exceptions import ValidationError


DRAFT_FIELDS = {
    "search_fields", "subcategory", "event_format", "host_attends", "budget_state", "budget_yen", "verified_only",
    "title", "category", "description", "prefecture", "municipality", "place",
    "latitude", "longitude", "start_time", "end_time", "expires_at", "max_people",
    "target_gender", "industry", "meeting_release", "requires_verification",
    "required_age_bands", "required_residence_prefecture", "required_residence_municipality",
    "required_job_categories", "required_jobs", "required_tags",
    "preferred_job_categories", "preferred_tags",
    "audience_mode", "audience_industries", "audience_drinking", "audience_smoking", "audience_profile_purpose",
}


def draft_fields(post):
    result = {}
    for name in DRAFT_FIELDS.intersection(post):
        values = post.getlist(name)
        if name.startswith(("required_", "preferred_")) and not name.startswith("required_residence_"):
            result[name] = [value for value in values[:2000] if value.isascii() and value.isdecimal() and len(value) <= 10]
        elif name.startswith("audience_") and name != "audience_mode":
            result[name] = [value[:30] for value in values[:100]]
        else:
            result[name] = [values[-1][:10000 if name == "description" else 120]]
    return result


def create_token(value):
    if not value:
        return None
    try:
        return UUID(value)
    except ValueError as exc:
        raise ValidationError("入力画面を開き直してください。") from exc


def copy_public_fields(recruit):
    draft = {name: [str(getattr(recruit, name))] for name in (
        "title", "category", "description", "industry", "max_people", "target_gender",
    )}
    from .forms import SearchableRecruitFieldsForm

    for name in SearchableRecruitFieldsForm.base_fields:
        if name == "online_join_details":
            continue
        value = getattr(recruit, name)
        if value is not None:
            draft[name] = [str(value)]
    if recruit.target_gender != "all":
        draft["audience_mode"] = ["preferred" if recruit.audience_mode == "preferred" else "legacy"]
    draft["prefecture"] = [recruit.public_area]
    draft["municipality"] = [recruit.municipality if recruit.public_municipality else ""]
    return draft
