from django import template

from user_messages.models import Message

register = template.Library()

ITEMS = (
    ("diary", "diary:page_create", "日記作成", "M14 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-9 M9 15l1-4 9-9 3 3-9 9z"),
    ("blog", "blog:frontpage", "掲示板", "M4 18V5a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2h-8l-6 4z M8 8h8 M8 12h5"),
    ("user_messages", "user_messages:message_box", "メール", "M4 5h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2z M3 7l9 6 9-6"),
    ("accounts", "accounts:user_list", "ユーザー", "M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M2 20q0-5 7-5t7 5 M16 4q6 4 0 8 M18 15q4 1 4 5"),
    ("", "", "ランダム通話", "M5 3h4l2 5-3 2q2 5 7 7l2-3 6 2v4q-1 3-7 1Q4 17 2 7q0-4 3-4z"),
    ("", "", "ライブ配信", "M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M7 7q-4 5 0 10 M17 7q4 5 0 10 M4 4q-6 8 0 16 M20 4q6 8 0 16"),
)


@register.simple_tag
def navigation_items(match):
    section = getattr(match, "namespace", "")
    if section == "accounts" and match.url_name not in {
        "user_list", "user_detail", "users_by_tag", "tag_match_users"
    }:
        section = ""
    return [(url, label, path, bool(url and section == key)) for key, url, label, path in ITEMS]


@register.simple_tag
def dm_total(user):
    if not user.is_authenticated:
        return 0
    return Message.objects.filter(recipient=user, is_read=False).count()


@register.filter
def capped(value):
    return "99+" if value and value > 99 else value or ""
