from django.urls import path
from . import staging_media, views

urlpatterns = [
    # 動画フィードとアップロード
    path("feed/", views.feed, name="feed"),
    path("upload/", views.upload, name="video_upload"),

    path("stage-media/<str:kind>/<int:pk>/", staging_media.feed_original, name="stage_feed_original"),

    path("stage-local/<path:name>", staging_media.staging_local_media, name="stage_local_media"),

    # 🔥 いいねAPI
    path("like/<int:post_id>/", views.toggle_like, name="toggle_like"),

    # 🔥 コメントAPI
    path("comments/<int:post_id>/", views.get_comments, name="get_comments"),
    path("comment/add/<int:post_id>/", views.add_comment, name="add_comment"),

    # 🔥 ユーザーフィード
    path("user/<str:username>/", views.user_video_feed, name="video_feed_user"),

    # 🤝 新規募集作成
    path("recruit/create/", views.recruit_create, name="recruit_create"),

    # 🤝 募集詳細
    path("recruit/<int:pk>/", views.recruit_detail, name="recruit_detail"),

    #🤝 募集編集
    path("recruit/<int:pk>/edit/", views.recruit_edit, name="recruit_edit"),

    #🤝 募集削除
    path("recruit/<int:pk>/close/", views.close_recruit, name="close_recruit"),

    #🤝 募集キャンセル
    path("recruit/<int:pk>/cancel/", views.cancel_recruit, name="cancel_recruit"),

    # 🤝 募集再開
    path("recruit/<int:pk>/reopen/", views.reopen_recruit, name="reopen_recruit"),

    # 🤝 募集応募
    path("recruit/<int:pk>/apply/", views.apply_recruit, name="apply_recruit"),

    path("recruit/<int:pk>/share/", views.share_recruit, name="share_recruit"),
    path("recruit/<int:pk>/waitlist/", views.change_waitlist, name="change_waitlist"),
    path("recruit/<int:pk>/attendance/", views.confirm_attendance, name="confirm_attendance"),
    path("recruit/<int:pk>/meeting/publication/", views.set_meeting_publication, name="set_meeting_publication"),
    path("recruit/<int:pk>/meeting/", views.recruit_meeting, name="recruit_meeting"),
    path("recruit/<int:pk>/withdraw/", views.withdraw_recruit, name="withdraw_recruit"),
    path("recruit/<int:pk>/block/", views.block_recruit_user, name="block_recruit_user"),
    path("recruit/<int:pk>/report/", views.report_recruit, name="report_recruit"),

    path("recruit/<int:pk>/favorite/", views.set_recruit_favorite, name="set_recruit_favorite"),
    path("recruit/<int:pk>/chat/<int:message_id>/report/", views.report_recruit, name="report_recruit_message"),
    path("recruit/<int:pk>/participants/<int:participant_id>/report/", views.report_recruit, name="report_recruit_applicant"),
    path("recruit-management/residence/", views.recruit_residence, name="recruit_residence"),
    path("recruit-management/notifications/", views.recruit_notification_preference, name="recruit_notification_preference"),
    path("recruit-management/unblock/<int:user_id>/", views.unblock_recruit_user, name="unblock_recruit_user"),

    # =========================
    # 🤝 募集応募者管理
    # =========================
    path("recruit-management/", views.recruit_management, name="recruit_management"),

    path("recruit/<int:pk>/participants/", views.recruit_participants, name="recruit_participants"),

    path("recruit/participant/<int:pk>/approve/", views.approve_recruit_participant, name="approve_recruit_participant"),

    path("recruit/participant/<int:pk>/reject/", views.reject_recruit_participant, name="reject_recruit_participant"),

    #=========================
    # 🤝 募集チャット
    #=========================
    path("recruit/<int:pk>/chat/", views.recruit_chat, name="recruit_chat"),
]