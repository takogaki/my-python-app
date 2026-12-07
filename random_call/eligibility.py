from django.contrib.auth import get_user_model
from django.db.models import Q

from videos.models import RecruitBlock
from accounts.profile_matching import lifestyle_traits

from .config import account_allowed
from .preferences import GENDERS, InvalidPreferences, Traits, mutual, normalize


def account_eligible(user):
    return (
        user.is_authenticated and user.is_active and account_allowed(user.pk) and user.gender in GENDERS
        and not getattr(getattr(user, "recruitpreference", None), "restricted", False)
    )


def eligible_user(user):
    return account_eligible(user) and (user.get_age() or 0) >= 18


def has_call_access(user):
    if not eligible_user(user):
        return False
    if user.is_superuser:
        return True
    image = getattr(getattr(user, "profile", None), "profile_image", None)
    return bool(user.agreed_terms_at and image and "default" not in str(image))


def blocked_pair(first, second):
    return RecruitBlock.objects.filter(
        Q(blocker_id=first, blocked_id=second) | Q(blocked_id=first, blocker_id=second)
    ).exists()


def eligible_partners(user, candidates, *, include_tags=False):
    candidates = set(candidates) - {str(user.pk)}
    blocks = RecruitBlock.objects.filter(
        Q(blocker=user, blocked_id__in=candidates) | Q(blocked=user, blocker_id__in=candidates)
    ).values_list("blocker_id", "blocked_id")
    for first, second in blocks:
        candidates.discard(str(second if first == user.pk else first))
    users = get_user_model().objects.filter(
        pk__in=candidates, is_active=True, gender__in=GENDERS
    ).select_related("profile__job", "recruitpreference")
    if include_tags:
        users = users.prefetch_related("profile__profile_tags")
    return {str(peer.pk): peer for peer in users if has_call_access(peer)}


def traits(user):
    profile = getattr(user, "profile", None)
    job = profile.job if profile else None
    use_tags = profile and (profile.show_tags or profile.allow_matching)
    tags = frozenset(item.tag_id for item in profile.profile_tags.all() if item.level in (1, 2, 3)) if use_tags else frozenset()
    preference = getattr(user, "recruitpreference", None)
    return Traits(
        user.gender, user.get_age() or 0, job.pk if job else None, job.category_id if job else None, tags,
        industry=profile.industry_id if profile and profile.allow_matching else None,
        lifestyle=lifestyle_traits(profile, preference.residence_prefecture if preference else ""),
        use_gender=bool(profile and (profile.show_gender or profile.allow_matching)),
        use_age=bool(profile and (profile.show_age or profile.allow_matching)),
    )


def validated_preferences(user, raw):
    preferences = normalize(raw)
    user = get_user_model().objects.select_related("profile__job", "recruitpreference").get(pk=user.pk)
    own = traits(user)
    if preferences["same_industry"] and not own.industry:
        raise InvalidPreferences("業種を登録し、プロフィールの条件照合を許可してください。")
    if preferences["same_job"] and not own.job:
        raise InvalidPreferences("マイページで職業を登録してください。")
    if preferences["same_category"] and not own.category:
        raise InvalidPreferences("マイページで職業を登録すると同じ職業カテゴリで探せます。")
    if preferences["shared_tags"] and not own.tags:
        raise InvalidPreferences("マイページで趣味・関心タグを登録してください。")
    return preferences


def matching_partners(user_id, preferences, candidates):
    user = get_user_model().objects.filter(pk=user_id).select_related("profile__job", "recruitpreference").prefetch_related(
        "profile__profile_tags"
    ).first()
    if user is None or not has_call_access(user):
        return set()
    own = traits(user)
    return {
        user_id for user_id, peer in eligible_partners(user, candidates, include_tags=True).items()
        if mutual(preferences, candidates[user_id], own, traits(peer))
    }
