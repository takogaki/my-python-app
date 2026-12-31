# 開発状況とローカル作業

## 共通テーマ修正候補

2026-12-20 17:07 JST ・ローカル実装 8803cc7b5810039e224139647aae4ea7757d59ce

2026-12-20 12:44:54 JST に 536055808fd8497800b3e53b38df5e01eb055bff が本番Live。GitHub main は 1f827dc10b2d4f8bf82f339a8556d1d594b4c3e0 で同じツリー。後続の fix/global-adaptive-theme はローカルのみ。 本番ユーザー一覧の配色不一致を再現済み。

## 実機承認・配色と募集チャット

2026-12-20 12:33 JST ・実装 9d99e52af424cd544199928388ee11513f88148b

運営責任者が従来の実機デザインと操作性を承認。個別試験の全合格や追加配色の実機承認を意味しない。大規模変更には再承認が必要。 募集の自己表示修正・テーマ追従をローカル検証。未配備。

## Header・Footer 最終レビュー

2026-12-20 08:39 JST ・実装 ba1a3b8872b2a73f49453f1223e76da6bd4c4431

ローカルの回帰試験・追加試験・Chrome表示試験まで完了。実機、統合後の配備先、運営承認は未完了。

## 共通ナビ Phase 2

2026-12-20 08:22 JST ・実装 192b2e39f351ad3183974c8e365f8bfd0a21250c

Phase 2 の実装、隔離DB試験、Chrome表示確認まで完了。運営承認前で未配備。

## 共通ナビ（隔離作業）

2026-12-20 07:59 JST ・実装 0c97224cdb3ee0e0eaf373cc1307916eb333db1d

ローカル実装と隔離検証まで。一般公開前に投稿位置、スタッフ検証範囲と実機表示を確認する。

## 2026-12-15 募集統合検証

隔離PostgreSQL・Redis 228件成功、失敗・スキップ0。JavaScript 2件成功。候補は未push・未配備。

## 2026-12-14 募集レビュー追加修正

追加修正 `583288fdfdad15aa430e3cefa9e1f1dc858a3eb4` を隔離PostgreSQL・Redisで確認。Django 222件成功、失敗・スキップ0。JavaScript 2件成功。Render稼働環境は読み取り確認のみ。共有ZIPはローカル保管。

## 2026-12-14 募集作成レビュー候補

募集作成と対象の表示制御に対するローカルレビュー候補 `75fb2faa06043db4b9c0b87d873f8d805e771c67`。RenderとGmailの確認範囲で、申告された本番POSTの例外を特定できなかった。隔離で保存失敗を模擬し、修正後の503と再試行を確認した。本番・ステージングへの候補配備は承認待ち。

確認日時 2026-12-12 16:19 JST。GitHub `main` `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`。ローカル `security/p0-fixes` `3ae6c9914f8be893d3883f60359c83accae66707` と作業ツリーは別基準。

GitHub main はユーザー探索カード、公開自己紹介のシート表示、プロフィールの公開範囲を更新済み。統合済みの募集・Feed・掲示板修正は [CHANGELOG.md](CHANGELOG.md)。本番稼働SHAは [DEPLOYMENT.md](DEPLOYMENT.md)。

作業ツリーでは、本人確認書類の審査・保存期限、プロフィール達成報酬とマッチング、募集の参加・待機・集合情報、ランダム通話の選好と安全対策、LIVEの共同操作・LiveKit、DMのアクセス制御、エラー通知が並行変更されている。GitHub main と共有する機能は [FEATURES.md](FEATURES.md)。未コミット差分の採否、機能単位の完成条件、本番移行可否は未確認。既存作業を機能ごとに分離し、現在のmainとの重複を確認してから試験する。

以下は今回の監査前に存在した変更パスのうち、アプリとプロジェクト設定に属する共有用索引。未追跡の運用資料・バックアップ・差分バンドルの中身は共有しない。

### `accounts/`

既存作業と GitHub main の双方が変更したパス 23 件。

- `accounts/admin.py`（双方変更）
- `accounts/consumers.py`
- `accounts/context_processors.py`（双方変更）
- `accounts/forms.py`（双方変更）
- `accounts/models.py`（双方変更）
- `accounts/static/accounts/css/kyc.css`
- `accounts/static/accounts/css/profile_edit.css`（双方変更）
- `accounts/static/accounts/js/mypage.js`（双方変更）
- `accounts/static/accounts/js/profile_edit.js`（双方変更）
- `accounts/urls.py`（双方変更）
- `accounts/utils.py`（双方変更）
- `accounts/views.py`（双方変更）
- `accounts/age_review.py`
- `accounts/management/commands/grant_profile_completion.py`（双方変更）
- `accounts/management/commands/purge_age_documents.py`
- `accounts/migrations/0037_profile_allow_matching_profile_declined_fields_and_more.py`（双方変更）
- `accounts/migrations/0038_profile_catalog_availability.py`（双方変更）
- `accounts/migrations/0039_kycsubmission_document_batch_and_more.py`
- `accounts/profile_catalog.py`（双方変更）
- `accounts/profile_editing.py`（双方変更）
- `accounts/profile_matching.py`（双方変更）
- `accounts/profile_progress.py`（双方変更）
- `accounts/spirit.py`（双方変更）
- `accounts/static/accounts/css/choice_chips.css`（双方変更）
- `accounts/static/accounts/css/user_discovery.css`（双方変更）
- `accounts/static/accounts/js/choice_chips.js`（双方変更）
- `accounts/tests_age_documents.py`
- `accounts/tests_age_review.py`
- `accounts/tests_catalog_migration.py`（双方変更）
- `accounts/tests_profile.py`（双方変更）

### `blog/`

既存作業と GitHub main の双方が変更したパス 7 件。

- `blog/forms.py`（双方変更）
- `blog/models.py`（双方変更）
- `blog/static/blog/js/blog.js`（双方変更）
- `blog/tests.py`（双方変更）
- `blog/validators.py`（双方変更）
- `blog/views.py`（双方変更）
- `blog/abuse.py`（双方変更）
- `blog/templatetags/blog_urls.py`

### `diary/`

既存作業と GitHub main の双方が変更したパス 1 件。

- `diary/views.py`（双方変更）

### `locations/`

既存作業と GitHub main の双方が変更したパス 1 件。

- `locations/views.py`（双方変更）

### `notifications/`

既存作業と GitHub main の双方が変更したパス 2 件。

- `notifications/models.py`（双方変更）
- `notifications/views.py`（双方変更）

### `random_call/`

既存作業と GitHub main の双方が変更したパス 21 件。

- `random_call/admin.py`（双方変更）
- `random_call/consumers.py`（双方変更）
- `random_call/models.py`（双方変更）
- `random_call/routing.py`（双方変更）
- `random_call/static/random_call/css/random_call.css`（双方変更）
- `random_call/static/random_call/js/random_call.js`（双方変更）
- `random_call/templates/random_call/index.html`（双方変更）
- `random_call/tests.py`（双方変更）
- `random_call/urls.py`（双方変更）
- `random_call/views.py`（双方変更）
- `random_call/browser_smoke.py`（双方変更）
- `random_call/config.py`（双方変更）
- `random_call/eligibility.py`（双方変更）
- `random_call/history.py`（双方変更）
- `random_call/management/commands/finalize_random_calls.py`（双方変更）
- `random_call/matching.py`（双方変更）
- `random_call/migrations/0001_initial.py`（双方変更）
- `random_call/migrations/0002_callpreference.py`（双方変更）
- `random_call/preferences.py`（双方変更）
- `random_call/test_settings.py`（双方変更）
- `random_call/turn.py`（双方変更）

### `user_messages/`

既存作業と GitHub main の双方が変更したパス 2 件。

- `user_messages/consumers.py`（双方変更）
- `user_messages/tests.py`
- `user_messages/views.py`（双方変更）
- `user_messages/access.py`

### `videochat/`

既存作業と GitHub main の双方が変更したパス 2 件。

- `videochat/admin.py`
- `videochat/consumers.py`
- `videochat/management/commands/cleanup_rooms.py`
- `videochat/models.py`
- `videochat/routing.py`
- `videochat/static/videochat/css/live_room.css`
- `videochat/static/videochat/js/live_room.js`
- `videochat/static/videochat/js/live_watch.js`
- `videochat/templates/videochat/room_list.html`（双方変更）
- `videochat/templates/videochat/room_manage.html`
- `videochat/templates/videochat/room_start.html`
- `videochat/templates/videochat/room_watch.html`
- `videochat/urls.py`
- `videochat/views.py`（双方変更）
- `videochat/access.py`
- `videochat/collaboration.py`
- `videochat/livekit.py`
- `videochat/livekit_control.py`
- `videochat/management/commands/process_livekit_outbox.py`
- `videochat/management/commands/reconcile_livekit.py`
- `videochat/migration_test_settings.py`
- `videochat/migrations/0009_collaboration_state.py`
- `videochat/migrations/0010_livekit_control_plane.py`
- `videochat/static/videochat/js/livekit_media.js`
- `videochat/test_settings.py`
- `videochat/test_users.py`
- `videochat/tests_collaboration.py`
- `videochat/tests_js/livekit_media.test.cjs`
- `videochat/tests_live_authorization.py`
- `videochat/tests_livekit.py`
- `videochat/tests_livekit_control_plane.py`
- `videochat/tests_migrations.py`

### `videos/`

既存作業と GitHub main の双方が変更したパス 57 件。

- `videos/admin.py`（双方変更）
- `videos/consumers.py`（双方変更）
- `videos/context_processors.py`（双方変更）
- `videos/models.py`（双方変更）
- `videos/static/videos/css/feed.css`（双方変更）
- `videos/static/videos/js/feed.js`（双方変更）
- `videos/static/videos/js/recruit_chat.js`（双方変更）
- `videos/templates/videos/feed.html`（双方変更）
- `videos/templates/videos/recruit_chat.html`（双方変更）
- `videos/templates/videos/recruit_create.html`（双方変更）
- `videos/templates/videos/recruit_detail.html`（双方変更）
- `videos/templates/videos/recruit_edit.html`（双方変更）
- `videos/templates/videos/recruit_management.html`（双方変更）
- `videos/templates/videos/recruit_participants.html`（双方変更）
- `videos/tests.py`（双方変更）
- `videos/urls.py`（双方変更）
- `videos/views.py`（双方変更）
- `videos/management/commands/audit_recruit_locations.py`（双方変更）
- `videos/management/commands/send_recruit_reminders.py`（双方変更）
- `videos/migrations/0015_recruit_required_job_categories_and_more.py`（双方変更）
- `videos/migrations/0016_recruitblock_recruitfavorite_recruitpreference_and_more.py`（双方変更）
- `videos/migrations/0017_recruit_meeting_paused_recruit_meeting_published_and_more.py`（双方変更）
- `videos/migrations/0018_recruit_municipality_recruit_required_age_bands_and_more.py`（双方変更）
- `videos/migrations/0019_recruit_creation_token_and_more.py`（双方変更）
- `videos/migrations/0020_recruitparticipant_attendance_confirmed_and_more.py`（双方変更）
- `videos/migrations/0021_recruit_meeting_notification_sent.py`（双方変更）
- `videos/migrations/0022_recruit_audience_drinking_and_more.py`（双方変更）
- `videos/migrations/0023_recruitpreference_residence_matching.py`（双方変更）
- `videos/migrations/0024_alter_recruit_target_gender.py`（双方変更）
- `videos/recruit_access.py`（双方変更）
- `videos/recruit_areas.py`（双方変更）
- `videos/recruit_discovery.py`（双方変更）
- `videos/recruit_drafts.py`（双方変更）
- `videos/recruit_notifications.py`（双方変更）
- `videos/recruit_profile.py`（双方変更）
- `videos/recruit_publication.py`（双方変更）
- `videos/recruit_safety.py`（双方変更）
- `videos/static/videos/css/recruit_form.css`（双方変更）
- `videos/static/videos/data/municipalities.json`（双方変更）
- `videos/static/videos/js/recruit_areas.js`（双方変更）
- `videos/static/videos/js/recruit_conditions.js`（双方変更）
- `videos/static/videos/js/recruit_location.js`（双方変更）
- `videos/static/videos/js/recruit_meeting.js`（双方変更）
- `videos/static/videos/js/recruit_preview.js`（双方変更）
- `videos/static/videos/js/recruit_share.js`（双方変更）
- `videos/templates/videos/recruit_conditions.html`（双方変更）
- `videos/templates/videos/recruit_location_fields.html`（双方変更）
- `videos/templates/videos/recruit_meeting.html`（双方変更）
- `videos/templates/videos/recruit_preview_fields.html`（双方変更）
- `videos/templates/videos/recruit_report_form.html`（双方変更）
- `videos/templates/videos/recruit_share.html`（双方変更）
- `videos/tests_js/feed_comments.test.cjs`（双方変更）
- `videos/tests_phase2.py`（双方変更）
- `videos/tests_phase3.py`（双方変更）
- `videos/tests_phase4.py`（双方変更）
- `videos/tests_phase5.py`（双方変更）
- `videos/tests_user_feed.py`（双方変更）

### `myproject/`

既存作業と GitHub main の双方が変更したパス 6 件。

- `myproject/middleware.py`（双方変更）
- `myproject/settings.py`（双方変更）
- `myproject/error_notifications.py`（双方変更）
- `myproject/recruit_test_settings.py`（双方変更）
- `myproject/tests_error_notifications.py`（双方変更）
- `myproject/tests_http_validation.py`（双方変更）


### 募集応募の修正（2026-12-15 JST）

応募403をステージングで再現し、ローカル修正と隔離検証を完了。修正版のステージング反映待ち。


### 募集の総合改善（2026-12-16 JST）

日時フォーム、応募者管理、通知、チャット表示をローカルで修正。外部環境への反映は承認待ち。


### 本番反映の事前確認（2026-12-16 JST）

募集改善版はステージングで稼働。本番候補はローカルのみ。ステージング専用メディア、通常投稿アップロード差分を除外。


## 募集検索 v1.0（2026-12-28）

実装基準SHA `bc80493b80b6405bad405e7e282e3a932d201ffa`。検索v1.0の承認済み非距離部分を隔離実装。実端末確認、距離データの採否、ステージング配備承認は未完了。


## 募集検索 v1.0 最終レビュー対応

ローカル実装0d29d35c80ee8b53b082a7a92cd11ad179041d3e。レビュー対象07b98cca16945eeb48daa5e3d11046aaecf80288。実装起点f24d8d0a6127c9afb4f3df7fd2b947cd357e872e。


## 募集検索 v1.0 本番公開準備

アプリ実装c3f7eb3ebf9b83d66280d77a1be728b9f9ae9a56。GitHub main 6fd43a9c8ad7edeafdf92409ededb0670907a1ef、本番Live f24d8d0a6127c9afb4f3df7fd2b947cd357e872e、ステージングLive 31adddb7a986275f6c5c6e895b22ca20325def8aを読み取り確認。


## 募集検索 v1.0 最終品質修正・ステージング準備

実装SHA `c4ccee217d28b96714057102294ef89f58d10f81`。基本実装の承認を反映。品質修正はローカル。ステージング配備保留条件は停止DB、Redis直結先、ヘルスチェックと保守版の整合。


## 募集検索 v1.0 ステージング環境整備

保守候補の隔離試験を完了。Render設定・DB・Redis・配備は未変更。実環境検証は別承認。


## 募集検索v1.0 ステージング構築の状態

GitHub main 6fd43a9c8ad7edeafdf92409ededb0670907a1ef、本番Live f24d8d0a6127c9afb4f3df7fd2b947cd357e872e、ステージングLive 31adddb7a986275f6c5c6e895b22ca20325def8a。push・配備未実施。


## 募集検索v1.0 ステージング稼働

Renderステージングで承認済みSHAをLive確認。投入専用の一時起動設定を削除後、同一SHAで再配備。


## 募集検索v1.0 最終動作検証

本番への反映は未承認、最終判定は保留。実ステージングのライト390pxは確認。


## 募集検索v1.0 最終残件判断

実環境の画像・応募/承認・資格試験を通過していないため、本番反映は保留。

## 2026-12-31 ブロック安全性 Phase 1

Phase 1 は専用の隔離候補で実装・回帰検証済み。Phase 2 は設計レビュー待ち。Render本番とGitHub mainは基準SHAのまま。独立公開には承認および反映直前の稼働SHA照合が必要。
