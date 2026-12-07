from dataclasses import dataclass, field

from accounts.models import Job, JobCategory, Tag
from accounts.profile_catalog import PURPOSES, available_choices
from accounts.profile_matching import FILTER_CHOICES

GENDERS = ("M", "F", "O")
AGE_BANDS = {"18-24": (18, 24), "25-34": (25, 34), "35-44": (35, 44), "45+": (45, 150)}
ID_FIELDS = {"jobs": Job, "categories": JobCategory, "industries": JobCategory, "tags": Tag}
FLAGS = ("same_job", "same_category", "same_industry", "shared_tags", "auto_relax", "share_job")


class InvalidPreferences(ValueError):
    pass


def normalize(raw, *, check_catalog=True):
    if not isinstance(raw, dict) or raw.keys() - {*ID_FIELDS, *FLAGS, *FILTER_CHOICES, "gender", "age", "purpose", "mode"}:
        raise InvalidPreferences("条件の形式が正しくありません。")
    mode = raw.get("mode", "priority")
    if mode not in ("random", "priority", "exact"):
        raise InvalidPreferences("マッチング方式を選択してください。")
    result = {"mode": mode}
    for field, values in (
        ("gender", ("", *GENDERS)), ("age", ("", *AGE_BANDS)), ("purpose", ("", *PURPOSES)),
    ):
        value = raw.get(field, "")
        if value not in values:
            raise InvalidPreferences("選択できない条件が含まれています。")
        result[field] = value
    for key, choices in FILTER_CHOICES.items():
        values = raw.get(key, [])
        if not isinstance(values, list) or len(values) > 10 or any(
            not isinstance(value, str) or value not in choices for value in values
        ):
            raise InvalidPreferences("選択できない条件が含まれています。")
        result[key] = sorted(set(values))
    for field in FLAGS:
        value = raw.get(field, False)
        if type(value) is not bool:
            raise InvalidPreferences("条件の形式が正しくありません。")
        result[field] = value
    for field, model in ID_FIELDS.items():
        values = raw.get(field, [])
        if not isinstance(values, list) or len(values) > 10 or any(
            type(value) is not int or not 0 < value < 2**63 for value in values
        ):
            raise InvalidPreferences("各項目は10件まで選べます。")
        ids = set(values)
        if ids and check_catalog and available_choices(model.objects.filter(pk__in=ids)).count() != len(ids):
            raise InvalidPreferences("利用できない選択肢が含まれています。")
        result[field] = sorted(ids)
    if mode == "random":
        return {**normalize({}, check_catalog=False), "mode": "random"}
    if mode == "exact":
        result["auto_relax"] = False
    return result


@dataclass(frozen=True)
class Traits:
    gender: str
    age: int
    job: int | None = None
    category: int | None = None
    tags: frozenset = frozenset()
    industry: int | None = None
    lifestyle: dict = field(default_factory=dict)
    use_gender: bool = True
    use_age: bool = True


def relaxed(preferences):
    return {**preferences, "jobs": [], "categories": [], "tags": [],
            "same_job": False, "same_category": False, "shared_tags": False}


def accepts(preferences, own, other):
    gender, band = preferences["gender"], preferences["age"]
    if own.age < 18 or other.age < 18:
        return False
    if (gender and not other.use_gender) or (band and not other.use_age):
        return False
    if gender and gender != other.gender:
        return False
    if band:
        low, high = AGE_BANDS[band]
        if not low <= other.age <= high:
            return False
    for key in FILTER_CHOICES:
        if preferences.get(key) and other.lifestyle.get(key) not in preferences[key]:
            return False
    for key, flag, attr in (
        ("jobs", "same_job", "job"), ("categories", "same_category", "category"),
        ("industries", "same_industry", "industry"),
    ):
        chosen = set(preferences.get(key, ()))
        if preferences.get(flag):
            own_value = getattr(own, attr)
            if own_value is None:
                return False
            chosen.add(own_value)
        if (preferences.get(key) or preferences.get(flag)) and getattr(other, attr) not in chosen:
            return False
    tags = set(preferences["tags"])
    if preferences["shared_tags"]:
        if not own.tags:
            return False
        tags.update(own.tags)
    return not (preferences["tags"] or preferences["shared_tags"]) or bool(tags & other.tags)


def mutual(first, second, own, other):
    purpose_a, purpose_b = first["purpose"], second["purpose"]
    work = ("jobs", "categories", "same_job", "same_category")
    return (
        (second["share_job"] or not any(first[field] for field in work))
        and (first["share_job"] or not any(second[field] for field in work))
        and (not purpose_a or not purpose_b or purpose_a == purpose_b)
        and accepts(first, own, other) and accepts(second, other, own)
    )
