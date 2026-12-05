"""Shared profile vocabulary. Job, JobCategory and Tag retain their existing IDs."""

DECLINED = "declined"
DECLINE_CHOICE = (DECLINED, "回答しない")
PREFECTURES = tuple("""
北海道 青森県 岩手県 宮城県 秋田県 山形県 福島県 茨城県 栃木県 群馬県 埼玉県 千葉県 東京都 神奈川県
新潟県 富山県 石川県 福井県 山梨県 長野県 岐阜県 静岡県 愛知県 三重県 滋賀県
京都府 大阪府 兵庫県 奈良県 和歌山県 鳥取県 島根県 岡山県 広島県 山口県 徳島県 香川県 愛媛県 高知県
福岡県 佐賀県 長崎県 熊本県 大分県 宮崎県 鹿児島県 沖縄県
""".split())
DRINKING = (("never", "飲まない"), ("sometimes", "ときどき飲む"), ("often", "飲む"))
SMOKING = (("never", "吸わない"), ("sometimes", "ときどき吸う"), ("often", "吸う"))
INCOME = (
    ("under300", "300万円未満"), ("300-499", "300〜499万円"),
    ("500-699", "500〜699万円"), ("700-999", "700〜999万円"), ("1000+", "1000万円以上"),
)
PURPOSES = {
    "chat": "気軽に雑談", "friends": "友達探し", "hobby": "趣味の交流",
    "work": "仕事相談", "industry": "同業者との情報交換", "dating": "恋愛・出会い",
}


def available_choices(queryset, retained=()):
    """Offer active entries and keep already-registered IDs editable."""
    from django.db.models import Q

    active = Q(is_active=True)
    if queryset.model.__name__ in ("Job", "Tag"):
        active &= Q(category__is_active=True)
    return queryset.filter(active | Q(pk__in=retained))


def catalog_groups(kind, retained_groups=(), retained_items=()):
    from django.db.models import Prefetch, Q
    from .models import Job, JobCategory, Tag, TagCategory

    group, item, relation = (JobCategory, Job, "jobs") if kind == "job" else (TagCategory, Tag, "tags")
    retained_categories = item.objects.filter(pk__in=retained_items).values("category_id")
    return group.objects.filter(
        Q(is_active=True) | Q(pk__in=retained_groups) | Q(pk__in=retained_categories)
    ).order_by("order", "pk").prefetch_related(
        Prefetch(relation, queryset=available_choices(item.objects.all(), retained_items)),
    )
