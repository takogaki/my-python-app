# URL・API・WebSocket

## 2026-12-27 16:33 JST　ステージング配備前の再確認

fix/spirit-prestage-nine ｜ 実装 0c1ed9fb840281c593cce8fcc4eaf2f39e461753

公開URL・レスポンス変更なし。標準objects.bulk_createは通常の保存処理を経由。競合無視とupsertは明示拒否。管理操作で別対象への同一UUIDはValidationErrorとして扱い再確認を促す。

以下は以前の記録。

## SPIRIT正式仕様　2026-12-23 18:26 JST　未配備

integration/spirit-formal ｜ 実装 c024785da7540cd0f8d8cb43858cb84b8673dcfc

admin:accounts_spiritadjustment_adjust は管理者向け。GET表示、CSRF付きPOSTにaction、kind、pk、recipient、amount、previous、reason、operation、confirmを指定。日記JSはexpected_countを送信しサーバーはexpectedも許容。

以下は従来の記録。矛盾する仕様は上記を優先する。

## 2026-12-23 13:31 JST　配備前検証（保留）

fix/spirit-audit-8 ｜ 検証基準 7fec8144ba92cd9a8cb26dbf9553554bcda32983

今回API変更なし。本番との差にGET /blog/like/counts/（id 1〜20個、非表示除外）、likedによる状態指定がある。日記はexpected_countとexpectedを受理。旧JSとの混在を要検証。

## SPIRIT 横断修正候補　2026-12-23 JST

fix/spirit-audit-8 ｜ 実装 e977382c187518db759a128badb8115442025d71 ｜ ローカル限定

新URLなし。日記いいねPOSTはexpected_countとexpectedに対応。古い回数の再送は加算しない。remaining・at_limit・limit_reachedをクライアントで確認。

以下は従来の記録・規則。

## 掲示板いいね表示の追補（2026-12-23）

GET blog:post_like_counts は id を1〜20件受け取り、公開投稿ごとの全体件数countと本人の状態likedを返す。非表示は除外。no-store。 実装 4307e576ba519b3e0ed802e9e96801f0c953fb13。

## SPIRIT 開発候補（2026-12-23 JST）

diary:like_diary POST はログイン必須。expected に画面の現在回数を指定（省略は0）。不一致・上限は200で加算なし。likes, unique_users, user_like_count, remaining, at_limit, already_liked を返す。非公開404、公開自己403、未ログイン401。投稿・コメントの reward_nonce は再送時に同値を使う。

実装コミット `0bef6fcaf3d3f61ba3421afacb92ba8d4fa916c6`。以下の過去記録とは基準が異なる。

## 共通テーマ修正候補

2026-12-20 17:07 JST ・ローカル実装 8803cc7b5810039e224139647aae4ea7757d59ce

テーマの追加API、WebSocket仕様変更なし。

## 実機承認・配色と募集チャット

2026-12-20 12:33 JST ・実装 9d99e52af424cd544199928388ee11513f88148b

募集WSの既存idを履歴のdata-message-idと照合。user_idで自他判定、usernameで代替テキスト、profile_imageで画像を描画。HTTP・WS契約変更なし。

## Header・Footer 最終レビュー

2026-12-20 08:39 JST ・実装 ba1a3b8872b2a73f49453f1223e76da6bd4c4431

既存のURL・JSON項目を維持。LIVEのWSパスは先頭から照合。入室条件不成立時はグループ参加前に拒否。公開案内 /live/ に配信情報なし。

## 共通ナビ Phase 2

2026-12-20 08:22 JST ・実装 192b2e39f351ad3183974c8e365f8bfd0a21250c

GET /live/（live_directory）は匿名閲覧可能な案内専用TemplateView。既存videochatの一覧と分離。API・WebSocketの変更なし。

## 共通ナビ（隔離作業）

2026-12-20 07:59 JST ・実装 0c97224cdb3ee0e0eaf373cc1307916eb333db1d

user_messages:unread_count はログイン必須かつ no-store。従来の count に dm_count、notification_count、recruit_count を追加。/ws/notifications/ の notification に event=inbox_changed を追加。件数は本人のHTTP応答を採用。

## 2026-12-15 募集統合検証

編集・作成の再描画もDB障害になった場合、リクエストコンテキストなしの503を返す。既存URLと同じ。専用ステージング以外では動画アップロード停止を維持。

## 2026-12-14 募集レビュー追加修正

募集編集POSTの保存障害はHTTP 503で編集画面を再表示する。成功時の詳細へのリダイレクト、入力エラー経路、既存URL、既存フォームのフィールドを維持。ステージングの募集写真の直接配信にも必須プロフィール条件を適用する。

## 2026-12-14 募集作成レビュー候補

作成POSTは成功時に詳細へリダイレクトし、入力不正は400、作成レート超過は429、DB・画像保存エラーは503で入力フォームを再表示する。URLとフィールド名は維持する。必須条件に合わない閲覧者の募集詳細は404。応募のPOSTは従来どおりバックエンドで応募可否を照合する。

確認日時 2026-12-12 16:19 JST。GitHub `main` `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`。ローカル `security/p0-fixes` `3ae6c9914f8be893d3883f60359c83accae66707` と作業ツリーは別基準。

Django URLconf を静的抽出。HTTP のマウント先は `myproject/urls.py`、WebSocket は `myproject/asgi.py`。HTTPメソッド、応答、認可はリンク先の View とテストで確認してから変更する。共通のJSONレスポンス仕様は未確認。

- 公開系は Feed、掲示板、公開共有リンク、PWA資材、robots/sitemap。閲覧条件は投稿の公開状態・ユーザー・環境に依存する。
- 状態変更では CSRF、ログイン、オーナー・相手・参加者・運営権限を View と Consumer の双方で照合する。
- WebSocket はセッション認証を ASGI で束ねる。通知は本人向け、DMは相手との会話、募集チャットは募集参加者、ランダム通話・LIVEはルームと参加状態の検証が必要。

## accounts

**GitHub main · `accounts/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'signup/'` | `SignUpView.as_view()` |
| `'signup/done/'` | `views.signup_done` |
| `'login/'` | `CustomLoginView.as_view()` |
| `'logout/'` | `views.logout_view` |
| `'after-login/'` | `views.after_login_redirect` |
| `'app/'` | `views.app_entry` |
| `'terms/'` | `views.terms` |
| `'privacy/'` | `views.privacy` |
| `'guideline/'` | `views.guideline` |
| `'users/'` | `views.user_list` |
| `'users/<str:username>/'` | `views.UserDetailView.as_view()` |
| `'mypage/'` | `views.mypage` |
| `'mypage/spirit-title/'` | `views.spirit_title_edit` |
| `'activate/<uuid:token>/'` | `views.activate` |
| `'mypage/profile/reward/'` | `views.claim_profile_reward` |
| `'mypage/profile/edit/'` | `views.profile_edit` |
| `'profile/image/delete/'` | `views.profile_image_delete` |
| `'withdraw/'` | `views.withdraw_confirm` |
| `'withdraw/execute/'` | `views.withdraw_execute` |
| `'contact-eden/'` | `views.contact_eden` |
| `'contact-eden/done/'` | `views.contact_eden_done` |
| `'contact-eden-public/'` | `views.contact_eden_public` |
| `'footprints/'` | `views.footprint_list` |
| `'liked/'` | `views.liked_me` |
| `'like/<int:user_id>/'` | `views.like_user` |
| `'matches/'` | `views.match_list` |
| `'match-result/'` | `views.match_result` |
| `'kyc/'` | `views.kyc_submit` |
| `'admin/kyc/'` | `views.admin_kyc_list` |
| `'admin/kyc/<int:kyc_id>/approve/'` | `views.admin_kyc_approve` |
| `'admin/kyc/<int:kyc_id>/reject/'` | `views.admin_kyc_reject` |
| `'kyc/complete/mobile/'` | `views.kyc_complete_mobile` |
| `'notification/<int:id>/'` | `views.notification_read` |
| `'tag/<int:tag_id>/'` | `views.users_by_tag` |
| `'tag-users/'` | `views.tag_match_users` |
| `'password-reset/'` | `auth_views.PasswordResetView.as_view` |
| `'password-reset/done/'` | `auth_views.PasswordResetDoneView.as_view` |
| `'reset/<uidb64>/<token>/'` | `auth_views.PasswordResetConfirmView.as_view` |
| `'reset/done/'` | `auth_views.PasswordResetCompleteView.as_view` |

**GitHub main · `accounts/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'ws/notifications/$'` | `NotificationConsumer.as_asgi()` |

**ローカル作業ツリー · `accounts/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'signup/'` | `SignUpView.as_view()` |
| `'signup/done/'` | `views.signup_done` |
| `'login/'` | `CustomLoginView.as_view()` |
| `'logout/'` | `views.logout_view` |
| `'after-login/'` | `views.after_login_redirect` |
| `'app/'` | `views.app_entry` |
| `'terms/'` | `views.terms` |
| `'privacy/'` | `views.privacy` |
| `'guideline/'` | `views.guideline` |
| `'users/'` | `views.user_list` |
| `'users/<str:username>/'` | `views.UserDetailView.as_view()` |
| `'mypage/'` | `views.mypage` |
| `'mypage/spirit-title/'` | `views.spirit_title_edit` |
| `'activate/<uuid:token>/'` | `views.activate` |
| `'mypage/profile/reward/'` | `views.claim_profile_reward` |
| `'mypage/profile/edit/'` | `views.profile_edit` |
| `'profile/image/delete/'` | `views.profile_image_delete` |
| `'withdraw/'` | `views.withdraw_confirm` |
| `'withdraw/execute/'` | `views.withdraw_execute` |
| `'contact-eden/'` | `views.contact_eden` |
| `'contact-eden/done/'` | `views.contact_eden_done` |
| `'contact-eden-public/'` | `views.contact_eden_public` |
| `'footprints/'` | `views.footprint_list` |
| `'liked/'` | `views.liked_me` |
| `'like/<int:user_id>/'` | `views.like_user` |
| `'matches/'` | `views.match_list` |
| `'match-result/'` | `views.match_result` |
| `'kyc/'` | `views.kyc_submit` |
| `'admin/kyc/'` | `views.admin_kyc_list` |
| `'admin/kyc/<int:kyc_id>/review/'` | `views.admin_age_review` |
| `'admin/kyc/document/<uuid:document_id>/'` | `views.age_document` |
| `'admin/kyc/<int:kyc_id>/approve/'` | `views.admin_kyc_approve` |
| `'admin/kyc/<int:kyc_id>/reject/'` | `views.admin_kyc_reject` |
| `'kyc/complete/mobile/'` | `views.kyc_complete_mobile` |
| `'notification/<int:id>/'` | `views.notification_read` |
| `'tag/<int:tag_id>/'` | `views.users_by_tag` |
| `'tag-users/'` | `views.tag_match_users` |
| `'password-reset/'` | `auth_views.PasswordResetView.as_view` |
| `'password-reset/done/'` | `auth_views.PasswordResetDoneView.as_view` |
| `'reset/<uidb64>/<token>/'` | `auth_views.PasswordResetConfirmView.as_view` |
| `'reset/done/'` | `auth_views.PasswordResetCompleteView.as_view` |

**ローカル作業ツリー · `accounts/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'ws/notifications/$'` | `NotificationConsumer.as_asgi()` |

## blog

**GitHub main · `blog/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'private/<int:pk>/'` | `views.private_detail` |
| `'private/<int:pk>/edit/'` | `views.private_edit` |
| `'private/<int:pk>/delete/'` | `views.private_delete` |
| `'private/<int:pk>/publish/'` | `views.private_publish` |
| `'private/<int:pk>/video/'` | `views.private_video` |
| `'private/images/<int:pk>/'` | `views.private_image` |
| `''` | `views.frontpage` |
| `'posts/create/'` | `views.post_create` |
| `'posts/<slug:slug>/'` | `views.post_detail` |
| `'posts/<slug:slug>/end-live/'` | `views.end_live` |
| `'post/<slug:slug>/delete/'` | `views.delete_post` |
| `'comment/<int:pk>/delete/'` | `views.delete_comment` |
| `'posts/<int:post_id>/save/'` | `views.save_post` |
| `'posts/<int:post_id>/toggle-save/'` | `views.toggle_save_post` |
| `'report/<int:post_id>/'` | `views.report_post` |
| `'comment/report/<int:comment_id>/'` | `views.report_comment` |
| `'like/<int:post_id>/'` | `views.toggle_post_like` |
| `'comment/<int:comment_id>/like/'` | `views.toggle_comment_like` |

**ローカル作業ツリー · `blog/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `''` | `frontpage` |
| `'posts/create/'` | `views.post_create` |
| `'posts/<slug:slug>/'` | `views.post_detail` |
| `'posts/<slug:slug>/end-live/'` | `views.end_live` |
| `'post/<slug:slug>/delete/'` | `views.delete_post` |
| `'comment/<int:pk>/delete/'` | `views.delete_comment` |
| `'posts/<int:post_id>/save/'` | `views.save_post` |
| `'posts/<int:post_id>/toggle-save/'` | `views.toggle_save_post` |
| `'report/<int:post_id>/'` | `views.report_post` |
| `'comment/report/<int:comment_id>/'` | `views.report_comment` |
| `'like/<int:post_id>/'` | `views.toggle_post_like` |

## diary

**GitHub main · `diary/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `''` | `views.index` |
| `'notices/mark-read/'` | `views.mark_site_notices_read` |
| `'page/create/'` | `views.page_create` |
| `'pages/'` | `views.page_list` |
| `'page/<uuid:pk>/'` | `views.page_detail` |
| `'page/<uuid:pk>/update/'` | `views.page_update` |
| `'page/<uuid:pk>/delete/'` | `views.page_delete` |
| `'user/<int:user_id>/diaries/'` | `views.user_diary_list` |
| `'like/<uuid:pk>/'` | `views.like_diary` |
| `'public/'` | `views.public_diary_list` |

**ローカル作業ツリー · `diary/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `''` | `views.index` |
| `'notices/mark-read/'` | `views.mark_site_notices_read` |
| `'page/create/'` | `views.page_create` |
| `'pages/'` | `views.page_list` |
| `'page/<uuid:pk>/'` | `views.page_detail` |
| `'page/<uuid:pk>/update/'` | `views.page_update` |
| `'page/<uuid:pk>/delete/'` | `views.page_delete` |
| `'user/<int:user_id>/diaries/'` | `views.user_diary_list` |
| `'like/<uuid:pk>/'` | `views.like_diary` |
| `'public/'` | `views.public_diary_list` |

## locations

**GitHub main · `locations/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'update/'` | `views.update_location` |
| `'nearby-recruits/'` | `views.nearby_recruits` |

**ローカル作業ツリー · `locations/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'update/'` | `views.update_location` |
| `'nearby-recruits/'` | `views.nearby_recruits` |

## notifications

**GitHub main · `notifications/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'open/<int:pk>/'` | `views.open_notification` |

**ローカル作業ツリー · `notifications/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'open/<int:pk>/'` | `views.open_notification` |

## random_call

**GitHub main · `random_call/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `''` | `views.random_call` |
| `'preferences/reset/'` | `views.reset_preferences` |
| `'test/'` | `views.random_call_test` |
| `'<uuid:call_id>/turn/'` | `views.turn_credentials` |
| `'<uuid:call_id>/safety/'` | `views.safety_action` |
| `'<uuid:call_id>/summary/'` | `views.call_summary` |

**GitHub main · `random_call/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'^ws/random-call/$'` | `OriginValidator` |
| `'^ws/random-call/filtered/$'` | `OriginValidator` |

**ローカル作業ツリー · `random_call/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `''` | `views.random_call` |
| `'preferences/reset/'` | `views.reset_preferences` |
| `'test/'` | `views.random_call` |
| `'<uuid:call_id>/turn/'` | `views.turn_credentials` |
| `'<uuid:call_id>/safety/'` | `views.safety_action` |
| `'<uuid:call_id>/summary/'` | `views.call_summary` |

**ローカル作業ツリー · `random_call/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'^ws/random-call/$'` | `OriginValidator` |

## user_messages

**GitHub main · `user_messages/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'send_message/<str:username>/'` | `views.send_message` |
| `'unread-count/'` | `views.unread_count` |
| `'success/'` | `views.success` |
| `'message_box/'` | `views.message_box` |
| `'failure/'` | `views.failure` |
| `'<int:pk>/'` | `views.message_detail` |
| `'<int:pk>/reply/'` | `views.message_reply` |

**GitHub main · `user_messages/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'ws/chat/(?P<username>[^/]+)/$'` | `ChatConsumer.as_asgi()` |

**ローカル作業ツリー · `user_messages/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'send_message/<str:username>/'` | `views.send_message` |
| `'unread-count/'` | `views.unread_count` |
| `'success/'` | `views.success` |
| `'message_box/'` | `views.message_box` |
| `'failure/'` | `views.failure` |
| `'<int:pk>/'` | `views.message_detail` |
| `'<int:pk>/reply/'` | `views.message_reply` |

**ローカル作業ツリー · `user_messages/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'ws/chat/(?P<username>[^/]+)/$'` | `ChatConsumer.as_asgi()` |

## videochat

**GitHub main · `videochat/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `''` | `views.room_list` |
| `'start/'` | `views.start_room` |
| `'<slug:room_slug>/start/'` | `views.room_start` |
| `'join/<slug:room_slug>/'` | `views.room_join` |
| `'password/<slug:room_slug>/'` | `views.room_password` |
| `'<slug:room_slug>/manage/'` | `views.room_manage` |
| `'<slug:room_slug>/approve/<int:user_id>/'` | `views.approve_participant` |
| `'<slug:room_slug>/request-participation/'` | `views.request_participation` |
| `'<slug:room_slug>/end/'` | `views.room_end` |
| `'force-close/<int:room_id>/'` | `views.force_close` |
| `'videochat/<slug:room_slug>/heartbeat/'` | `views.room_heartbeat` |

**GitHub main · `videochat/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'ws/live/(?P<room_slug>[-\\w]+)/$'` | `LiveRoomConsumer.as_asgi()` |

**ローカル作業ツリー · `videochat/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'<slug:room_slug>/livekit-token/'` | `views.livekit_token` |
| `''` | `views.room_list` |
| `'start/'` | `views.start_room` |
| `'<slug:room_slug>/start/'` | `views.room_start` |
| `'join/<slug:room_slug>/'` | `views.room_join` |
| `'password/<slug:room_slug>/'` | `views.room_password` |
| `'<slug:room_slug>/manage/'` | `views.room_manage` |
| `'<slug:room_slug>/approve/<int:user_id>/'` | `views.approve_participant` |
| `'<slug:room_slug>/reject/<int:user_id>/'` | `views.reject_participant` |
| `'<slug:room_slug>/revoke/<int:user_id>/'` | `views.revoke_participant` |
| `'<slug:room_slug>/request-participation/'` | `views.request_participation` |
| `'<slug:room_slug>/leave-participation/'` | `views.leave_participation` |
| `'<slug:room_slug>/end/'` | `views.room_end` |
| `'force-close/<int:room_id>/'` | `views.force_close` |
| `'videochat/<slug:room_slug>/heartbeat/'` | `views.room_heartbeat` |

**ローカル作業ツリー · `videochat/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'^ws/live/(?P<room_slug>[-\\w]+)/$'` | `live_same_origin` |

## videos

**GitHub main · `videos/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'feed/'` | `views.feed` |
| `'upload/'` | `views.upload` |
| `'stage-media/<str:kind>/<int:pk>/'` | `staging_media.feed_original` |
| `'stage-local/<path:name>'` | `staging_media.staging_local_media` |
| `'like/<int:post_id>/'` | `views.toggle_like` |
| `'comments/<int:post_id>/'` | `views.get_comments` |
| `'comment/add/<int:post_id>/'` | `views.add_comment` |
| `'user/<str:username>/'` | `views.user_video_feed` |
| `'recruit/create/'` | `views.recruit_create` |
| `'recruit/<int:pk>/'` | `views.recruit_detail` |
| `'recruit/<int:pk>/edit/'` | `views.recruit_edit` |
| `'recruit/<int:pk>/close/'` | `views.close_recruit` |
| `'recruit/<int:pk>/cancel/'` | `views.cancel_recruit` |
| `'recruit/<int:pk>/reopen/'` | `views.reopen_recruit` |
| `'recruit/<int:pk>/apply/'` | `views.apply_recruit` |
| `'recruit/<int:pk>/share/'` | `views.share_recruit` |
| `'recruit/<int:pk>/waitlist/'` | `views.change_waitlist` |
| `'recruit/<int:pk>/attendance/'` | `views.confirm_attendance` |
| `'recruit/<int:pk>/meeting/publication/'` | `views.set_meeting_publication` |
| `'recruit/<int:pk>/meeting/'` | `views.recruit_meeting` |
| `'recruit/<int:pk>/withdraw/'` | `views.withdraw_recruit` |
| `'recruit/<int:pk>/block/'` | `views.block_recruit_user` |
| `'recruit/<int:pk>/report/'` | `views.report_recruit` |
| `'recruit/<int:pk>/favorite/'` | `views.set_recruit_favorite` |
| `'recruit/<int:pk>/chat/<int:message_id>/report/'` | `views.report_recruit` |
| `'recruit/<int:pk>/participants/<int:participant_id>/report/'` | `views.report_recruit` |
| `'recruit-management/residence/'` | `views.recruit_residence` |
| `'recruit-management/notifications/'` | `views.recruit_notification_preference` |
| `'recruit-management/unblock/<int:user_id>/'` | `views.unblock_recruit_user` |
| `'recruit-management/'` | `views.recruit_management` |
| `'recruit/<int:pk>/participants/'` | `views.recruit_participants` |
| `'recruit/participant/<int:pk>/approve/'` | `views.approve_recruit_participant` |
| `'recruit/participant/<int:pk>/reject/'` | `views.reject_recruit_participant` |
| `'recruit/<int:pk>/chat/'` | `views.recruit_chat` |

**GitHub main · `videos/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'ws/recruit/(?P<recruit_id>\\d+)/$'` | `RecruitChatConsumer.as_asgi()` |

**ローカル作業ツリー · `videos/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'feed/'` | `views.feed` |
| `'upload/'` | `views.upload` |
| `'like/<int:post_id>/'` | `views.toggle_like` |
| `'comments/<int:post_id>/'` | `views.get_comments` |
| `'comment/add/<int:post_id>/'` | `views.add_comment` |
| `'user/<str:username>/'` | `views.user_video_feed` |
| `'recruit/create/'` | `views.recruit_create` |
| `'recruit/<int:pk>/'` | `views.recruit_detail` |
| `'recruit/<int:pk>/edit/'` | `views.recruit_edit` |
| `'recruit/<int:pk>/close/'` | `views.close_recruit` |
| `'recruit/<int:pk>/cancel/'` | `views.cancel_recruit` |
| `'recruit/<int:pk>/reopen/'` | `views.reopen_recruit` |
| `'recruit/<int:pk>/apply/'` | `views.apply_recruit` |
| `'recruit/<int:pk>/share/'` | `views.share_recruit` |
| `'recruit/<int:pk>/waitlist/'` | `views.change_waitlist` |
| `'recruit/<int:pk>/attendance/'` | `views.confirm_attendance` |
| `'recruit/<int:pk>/meeting/publication/'` | `views.set_meeting_publication` |
| `'recruit/<int:pk>/meeting/'` | `views.recruit_meeting` |
| `'recruit/<int:pk>/withdraw/'` | `views.withdraw_recruit` |
| `'recruit/<int:pk>/block/'` | `views.block_recruit_user` |
| `'recruit/<int:pk>/report/'` | `views.report_recruit` |
| `'recruit/<int:pk>/favorite/'` | `views.set_recruit_favorite` |
| `'recruit/<int:pk>/chat/<int:message_id>/report/'` | `views.report_recruit` |
| `'recruit/<int:pk>/participants/<int:participant_id>/report/'` | `views.report_recruit` |
| `'recruit-management/residence/'` | `views.recruit_residence` |
| `'recruit-management/notifications/'` | `views.recruit_notification_preference` |
| `'recruit-management/unblock/<int:user_id>/'` | `views.unblock_recruit_user` |
| `'recruit-management/'` | `views.recruit_management` |
| `'recruit/<int:pk>/participants/'` | `views.recruit_participants` |
| `'recruit/participant/<int:pk>/approve/'` | `views.approve_recruit_participant` |
| `'recruit/participant/<int:pk>/reject/'` | `views.reject_recruit_participant` |
| `'recruit/<int:pk>/chat/'` | `views.recruit_chat` |

**ローカル作業ツリー · `videos/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'ws/recruit/(?P<recruit_id>\\d+)/$'` | `RecruitChatConsumer.as_asgi()` |

## myproject

**GitHub main · `myproject/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'robots.txt'` | `TemplateView.as_view` |
| `'sitemap.xml'` | `sitemap` |
| `'service-worker.js'` | `TemplateView.as_view` |
| `''` | `RedirectView.as_view` |
| `'feed/'` | `feed` |
| `'index/'` | `index` |
| `'user_messages/'` | `include('user_messages.urls')` |
| `'admin/'` | `admin.site.urls` |
| `'diary/'` | `include('diary.urls')` |
| `'blog/'` | `include('blog.urls')` |
| `'accounts/'` | `include('accounts.urls')` |
| `'accounts/'` | `include('django.contrib.auth.urls')` |
| `'videochat/'` | `include('videochat.urls')` |
| `'notifications/'` | `include('notifications.urls')` |
| `'videos/'` | `include('videos.urls')` |
| `'locations/'` | `include('locations.urls')` |
| `'random-call/'` | `include('random_call.urls')` |
| `'^media/(?P<path>.+)$'` | `serve_development_asset` |
| `'^static/(?P<path>.+)$'` | `serve_development_asset` |

**GitHub main · `myproject/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |

**ローカル作業ツリー · `myproject/urls.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |
| `'robots.txt'` | `TemplateView.as_view` |
| `'sitemap.xml'` | `sitemap` |
| `'service-worker.js'` | `TemplateView.as_view` |
| `''` | `RedirectView.as_view` |
| `'feed/'` | `feed` |
| `'index/'` | `index` |
| `'user_messages/'` | `include('user_messages.urls')` |
| `'admin/'` | `admin.site.urls` |
| `'diary/'` | `include('diary.urls')` |
| `'blog/'` | `include('blog.urls')` |
| `'accounts/'` | `include('accounts.urls')` |
| `'accounts/'` | `include('django.contrib.auth.urls')` |
| `'videochat/'` | `include('videochat.urls')` |
| `'notifications/'` | `include('notifications.urls')` |
| `'videos/'` | `include('videos.urls')` |
| `'locations/'` | `include('locations.urls')` |
| `'random-call/'` | `include('random_call.urls')` |

**ローカル作業ツリー · `myproject/routing.py`**

| パターン（モジュール相対） | View / Consumer / include |
| --- | --- |


### 募集応募の修正（2026-12-15 JST）

募集詳細は Referrer-Policy: same-origin。応募POSTは詳細と同じ募集対象の可視性を適用し、非対象への応答は404。利用制限中の応募は403。


### 募集の総合改善（2026-12-16 JST）

募集編集の入力検証失敗はフォームをHTTP 400で再表示。既存URLとPOSTキーは維持。通知WebSocketに内容を含まない recruit_notification を追加。
