from django.db import transaction
from django.core.mail import EmailMessage
from django.shortcuts import render, redirect, get_object_or_404
from django.conf import settings
from .forms import ReplyMessageForm
from .models import Message
from accounts.models import CustomUser, Match
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.db.models import Max, Q, Count
from django.contrib.auth import get_user_model
from django.contrib import messages
from notifications.access import visible_notifications
from notifications.models import Notification
from videos.recruit_access import blocked_ids, is_blocked, lock_contact_pair
from datetime import timedelta
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.utils.timezone import now
from accounts.utils import save_page_log

User = get_user_model()



# =========================
# 🔴 SPIRYTUS総未読件数API
# =========================

def notify_inbox(user_id, actor_id=None):
    from asgiref.sync import async_to_sync
    from channels.layers import get_channel_layer

    def send():
        async_to_sync(get_channel_layer().group_send)(
            f"user_{user_id}", {"type": "chat_notification", "event": "inbox_changed", "actor_id": actor_id}
        )

    transaction.on_commit(send, robust=True)


@login_required
@never_cache
def unread_count(request):

    user = request.user

    # =========================
    # 💬 通常DM未読
    # =========================
    dm_unread_total = Message.objects.filter(
        recipient=user,
        is_read=False,
    ).exclude(sender_id__in=blocked_ids(user.pk)).count()

    # =========================
    # 🔔 通知未読
    # ※ message はDMと重複するため除外
    # =========================
    notifications = visible_notifications(Notification.objects.filter(
        recipient=user,
        is_read=False,
    ), user.pk).aggregate(
        app=Count("pk", filter=Q(type__in=[
            "tag_match",
            "footprint",
            "like",
            "match",
        ])),
        header=Count("pk", filter=Q(actor__isnull=True) | Q(actor__is_superuser=False)),
    )
    notification_unread_total = notifications["app"]

    # =========================
    # 💬 募集チャット未読
    # =========================
    from videos.context_processors import recruit_unread_count

    recruit_unread_total = recruit_unread_count(
        request
    )["recruit_unread_total"]

    # =========================
    # 🔴 総未読
    # =========================
    total = (
        dm_unread_total
        + notification_unread_total
        + recruit_unread_total
    )

    return JsonResponse({
        "count": total,
        "dm_count": dm_unread_total,
        "notification_count": notifications["header"],
        "recruit_count": recruit_unread_total,
    })


@never_cache
@login_required
def message_box(request):

    # =========================
    # 🔔 メッセージ通知を既読化
    # =========================
    visible_notifications(Notification.objects.filter(
        recipient=request.user,
        type="message",
        is_read=False
    ), request.user.pk).update(
        is_read=True
    )

    # =========================
    # ページログ保存
    # =========================
    save_page_log(request, "message_box")

    user = request.user

    # =========================
    # 💬 メッセージ一覧
    # =========================
    blocked = blocked_ids(user.pk)
    all_messages = Message.objects.filter(
        Q(sender=user) | Q(recipient=user)
    ).exclude(Q(sender_id__in=blocked) | Q(recipient_id__in=blocked)).order_by("-sent_at")

    conversations = {}

    for msg in all_messages:

        partner = (
            msg.recipient
            if msg.sender == user
            else msg.sender
        )

        # 匿名メッセージなど、相手が存在しない場合
        if partner is None:
            continue

        if partner.id not in conversations:

            conversations[partner.id] = {
                "user": partner,
                "last_message": msg,
                "unread_count": 0,
            }

        # 相手 → 自分 の未読メッセージ
        if (
            msg.recipient == user
            and not msg.is_read
        ):
            conversations[partner.id]["unread_count"] += 1

    # =========================
    # 💕 マッチ中ユーザー一覧
    # =========================
    matches = Match.objects.filter(
        Q(user1=user) | Q(user2=user)
    ).exclude(Q(user1_id__in=blocked) | Q(user2_id__in=blocked)).select_related(
        "user1",
        "user2"
    ).order_by("-created_at")

    matched_users = []

    for match in matches:

        partner = match.get_partner(user)

        if partner is not None:
            matched_users.append(partner)

    # =========================
    # コンテキスト
    # =========================
    context = {
        "conversations": conversations.values(),
        "matched_users": matched_users,
    }

    return render(
        request,
        "message/message_box.html",
        context
    )


@never_cache
@login_required
@transaction.atomic
def send_message(request, username):

    sender = request.user

    recipient = get_object_or_404(
        User,
        username=username
    )

    # =========================
    # 🚫 自分自身へのDM禁止
    # =========================
    if request.method == "POST" and sender.pk != recipient.pk:
        lock_contact_pair(sender.pk, recipient.pk)
    if is_blocked(sender.pk, recipient.pk):
        return HttpResponseForbidden("このユーザーとのDMは利用できません。")
    if sender.id == recipient.id:
        return render(
            request,
            "message/not_matched.html",
            {
                "target_user": recipient
            },
            status=403
        )

    # =========================
    # 👑 管理人判定
    # =========================
    sender_is_admin = sender.is_superuser
    recipient_is_admin = recipient.is_superuser

    # =========================
    # 🔐 DM送信権限
    # =========================

    # 👑 管理人 → 誰にでも送信可能
    if sender_is_admin:

        can_send = True

    # 👤 ユーザー → 管理人
    elif recipient_is_admin:

        # 管理人から過去に1通でも
        # メッセージを受け取っていれば返信可能
        admin_has_sent = Message.objects.filter(
            sender=recipient,
            recipient=sender
        ).exists()

        can_send = admin_has_sent

    # 👤 ユーザー → 一般ユーザー
    else:

        is_matched = Match.objects.filter(
            Q(user1=sender, user2=recipient) |
            Q(user1=recipient, user2=sender)
        ).exists()

        can_send = is_matched

    # =========================
    # ❌ DM権限なし
    # =========================
    if not can_send:

        return render(
            request,
            "message/not_matched.html",
            {
                "target_user": recipient
            },
            status=403
        )

    # =========================
    # 🔥 POST：メッセージ送信
    # =========================
    if request.method == "POST":

        content = request.POST.get(
            "message",
            ""
        ).strip()

        if content:

            Message.objects.create(
                sender=sender,
                recipient=recipient,
                content=content
            )
            notify_inbox(recipient.pk, sender.pk)

    # =========================
    # 🔔 メッセージ通知を既読化
    # =========================
    Notification.objects.filter(
        recipient=sender,
        type="message",
        actor=recipient,
        is_read=False
    ).update(
        is_read=True
    )

    # =========================
    # 🔥 相手から自分への未読を既読化
    # =========================
    changed = Message.objects.filter(
        sender=recipient,
        recipient=sender,
        is_read=False
    ).update(
        is_read=True,
        read_at=now()
    )
    if changed:
        notify_inbox(sender.pk)

    # =========================
    # 🔥 チャット履歴
    # =========================
    chat_messages = Message.objects.filter(
        Q(
            sender=sender,
            recipient=recipient
        ) |
        Q(
            sender=recipient,
            recipient=sender
        )
    ).order_by("sent_at")

    # =========================
    # 🔥 最後の既読メッセージ
    # =========================
    last_read_message = Message.objects.filter(
        sender=sender,
        recipient=recipient,
        is_read=True
    ).order_by("-sent_at").first()

    return render(
        request,
        "message/send_message.html",
        {
            "recipient": recipient,
            "messages": chat_messages,
            "last_read_message": last_read_message,
        }
    )




@never_cache
@login_required
@transaction.atomic
def index(request):
    user = request.user
    user_messages = Message.objects.filter(recipient=user).exclude(sender_id__in=blocked_ids(user.pk))

    form = ReplyMessageForm()

    if request.method == "POST" and 'reply_message' in request.POST:
        form = ReplyMessageForm(request.POST)
        if form.is_valid():
            reply_message = form.cleaned_data['reply_message']
            sender_username = request.POST.get("sender_username")
            sender = get_object_or_404(CustomUser, username=sender_username)
            lock_contact_pair(user.pk, sender.pk)
            if is_blocked(user.pk, sender.pk):
                return HttpResponseForbidden("このユーザーとのDMは利用できません。")

            # メール送信
            reply_message += "\n\n※このメールには返信できません。返信はサイト上でお願いします。"
            email = EmailMessage(
                subject=f"{user.username}さんからの返信",
                body=reply_message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[sender.email],
            )
            email.send()

            # メッセージをデータベースに保存
            Message.objects.create(
                sender=user,
                recipient=sender,
                content=reply_message,
            )
            notify_inbox(sender.pk, user.pk)

            return redirect("user_messages:success")

    return render(request, 'diary/index.html', {
        'user_messages': user_messages,  # メッセージをuser_messagesとして渡す
        'form': form
    })

@login_required
def success(request):
    """送信成功画面のビュー"""
    return render(request, "message/success.html")


@login_required
def failure(request):
    return render(request, "message/failure.html")




@never_cache
@login_required
def message_detail(request, pk):
    message = get_object_or_404(
        Message.objects.exclude(sender_id__in=blocked_ids(request.user.pk)),
        pk=pk,
        recipient=request.user   # ← 超重要（安全装置）
    )

    # 未読 → 既読
    if not message.is_read:
        message.is_read = True
        message.save(update_fields=["is_read"])
        notify_inbox(request.user.pk)

    return render(request, "message/message_detail.html", {
    "message": message,
})



@never_cache
@login_required
@transaction.atomic
def message_reply(request, pk):

    original = get_object_or_404(
        Message,
        pk=pk,
        recipient=request.user
    )

    # =========================
    # 🔐 相互LIKE（Match）確認
    # =========================
    other_user = original.sender
    if request.method == "POST":
        lock_contact_pair(request.user.pk, other_user.pk)
    if is_blocked(request.user.pk, other_user.pk):
        return HttpResponseForbidden("このユーザーとのDMは利用できません。")

    is_matched = Match.objects.filter(
        Q(user1=request.user, user2=other_user) |
        Q(user1=other_user, user2=request.user)
    ).exists()

    # =========================
    # ❌ 相互LIKE解除済み
    # =========================
    if not is_matched:
        return render(
            request,
            "message/not_matched.html",
            {
                "target_user": other_user,
                "reason": "unmatched",
            },
            status=200
        )

    # =========================
    # 🔥 返信処理
    # =========================
    if request.method == "POST":

        form = ReplyMessageForm(request.POST)

        if form.is_valid():

            reply = form.save(commit=False)

            reply.sender = request.user
            reply.recipient = other_user

            reply.save()

            return redirect(
                "user_messages:message_detail",
                pk=original.pk
            )

    else:
        form = ReplyMessageForm()

    return render(
        request,
        "user_messages/message_reply.html",
        {
            "form": form,
            "original": original,
        }
    )