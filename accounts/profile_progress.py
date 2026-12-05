from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePosixPath

from PIL import Image

from .models import Profile
from .profile_catalog import DECLINED, DRINKING, INCOME, PREFECTURES, PURPOSES, SMOKING


@dataclass(frozen=True)
class ProfileItem:
    key: str
    label: str
    valid: Callable[[Profile], bool]


def valid_avatar(image):
    if not image or PurePosixPath(image.name).stem.lower() in {"default", "default_avatar", "default_profile"}:
        return False
    try:
        with image.storage.open(image.name, "rb") as source:
            with Image.open(source) as picture:
                picture.verify()
    except (FileNotFoundError, OSError, ValueError, Image.DecompressionBombError):
        return False
    return True


def selected(value, choices):
    return value == DECLINED or value in dict(choices)


PROFILE_ITEMS = (
    ProfileItem("username", "ユーザー名", lambda p: bool(p.user.username.strip())),
    ProfileItem("profile_image", "プロフィール画像", lambda p: valid_avatar(p.profile_image)),
    ProfileItem("bio", "自己紹介", lambda p: bool(p.bio.strip())),
    ProfileItem("job", "職業", lambda p: p.job_id is not None),
    ProfileItem("industry", "業種", lambda p: p.industry_id is not None),
    ProfileItem("tags", "趣味・興味", lambda p: p.pk is not None and p.profile_tags.filter(level__in=(1, 2, 3)).exists()),
    ProfileItem("residence", "居住地域", lambda p: residence(p.user) in PREFECTURES),
    ProfileItem("drinking", "飲酒", lambda p: selected(p.drinking, DRINKING)),
    ProfileItem("smoking", "喫煙", lambda p: selected(p.smoking, SMOKING)),
    ProfileItem("income", "年収", lambda p: selected(p.income, INCOME)),
    ProfileItem("purpose", "利用目的", lambda p: selected(p.purpose, PURPOSES.items())),
)
DECLINABLE = {"job", "industry", "tags", "residence"}


def residence(user):
    from videos.models import RecruitPreference
    return RecruitPreference.objects.filter(user_id=user.pk).values_list("residence_prefecture", flat=True).first() or ""


@dataclass(frozen=True)
class Progress:
    missing: tuple

    @property
    def total(self):
        return len(PROFILE_ITEMS)

    @property
    def completed(self):
        return self.total - len(self.missing)

    @property
    def percent(self):
        return 100 * self.completed // self.total


def profile_progress(profile):
    declined = DECLINABLE.intersection(profile.declined_fields)
    return Progress(tuple(item for item in PROFILE_ITEMS if item.key not in declined and not item.valid(profile)))
