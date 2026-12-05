from .views import CustomLoginView
from django.contrib.auth.views import LogoutView
from django.urls import path
from .views import SignUpView, UserDetailView, UserListView, like_user
from . import views
from .views import mypage
from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

app_name = "accounts"

urlpatterns = [
    # 認証
    path("signup/", SignUpView.as_view(), name="signup"),
    path("signup/done/", views.signup_done, name="signup_done"),

    path("login/", CustomLoginView.as_view(), name="login"),
    path("logout/", views.logout_view, name="logout"),

    # ログイン後のリダイレクト先（★これが唯一の after-login）
    path("after-login/", views.after_login_redirect, name="after_login"),
    path("app/", views.app_entry, name="app_entry"),

    # 利用規約
    path('terms/', views.terms, name='terms'),
    # プライバシーポリシー
    path("privacy/", views.privacy, name="privacy"),
    # ガイドライン
    path("guideline/", views.guideline, name="guideline"),

    # =========================
    # 他人閲覧（プロフィール）
    # =========================
    path("users/", views.user_list, name="user_list"),
    path("users/<str:username>/", views.UserDetailView.as_view(), name="user_detail"),

    # =========================
    # 自分専用（mypage領域）
    # =========================
    path("mypage/", views.mypage, name="mypage"),
    
    # SPIRIT称号編集
    path("mypage/spirit-title/", views.spirit_title_edit, name="spirit_title_edit"),

    # メール認証（★これが唯一の activate）
    path("activate/<uuid:token>/", views.activate, name="activate"),

    path("mypage/profile/reward/", views.claim_profile_reward, name="claim_profile_reward"),

    # プロフィール設定
    path("mypage/profile/edit/", views.profile_edit, name="profile_edit"),
    path("profile/image/delete/", views.profile_image_delete, name="profile_image_delete"),

    # アカウント削除（退会）
    path("withdraw/", views.withdraw_confirm, name="withdraw_confirm"),
    path("withdraw/execute/", views.withdraw_execute, name="withdraw_execute"),

    # 管理人へ連絡
    path("contact-eden/", views.contact_eden, name="contact_eden"),
    path("contact-eden/done/", views.contact_eden_done, name="contact_eden_done"),
    # 404エラー未ログイン時
    path("contact-eden-public/", views.contact_eden_public, name="contact_eden_public"),

    # footprint（足跡）
    path("footprints/", views.footprint_list, name="footprints"),

    #likeユーザー
    path("liked/", views.liked_me, name="liked_me"),
    path("like/<int:user_id>/", views.like_user, name="like_user"),
    path("matches/", views.match_list, name="match_list"),
    path("match-result/", views.match_result, name="match_result"),

    #本人確認（KYC）
    path("kyc/", views.kyc_submit, name="kyc_submit"),
    path("admin/kyc/", views.admin_kyc_list, name="admin_kyc_list"),
    path("admin/kyc/<int:kyc_id>/approve/", views.admin_kyc_approve, name="admin_kyc_approve"),
    path("admin/kyc/<int:kyc_id>/reject/", views.admin_kyc_reject, name="admin_kyc_reject"),
    path("kyc/complete/mobile/", views.kyc_complete_mobile, name="kyc_complete_mobile"),

    # 通知
    path("notification/<int:id>/", views.notification_read, name="notification_read"),

    # タグでユーザーを絞り込む
    path("tag/<int:tag_id>/", views.users_by_tag, name="users_by_tag"),
    path("tag-users/", views.tag_match_users, name="tag_match_users"),

        # =========================
    # パスワードリセット
    # =========================

    path(
        "password-reset/",
        auth_views.PasswordResetView.as_view(
            template_name="accounts/password_reset.html",
            email_template_name="accounts/password_reset_email.html",
            subject_template_name="accounts/password_reset_subject.txt",
            success_url=reverse_lazy(
                "accounts:password_reset_done"
            ),
        ),
        name="password_reset",
    ),

    # メール送信完了
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="accounts/password_reset_done.html"
        ),
        name="password_reset_done",
    ),

    # 新しいパスワード設定
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
            success_url=reverse_lazy(
                "accounts:password_reset_complete"
            ),
        ),
        name="password_reset_confirm",
    ),

    # パスワード変更完了
    path(
        "reset/done/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="accounts/password_reset_complete.html"
        ),
        name="password_reset_complete",
    ),
]