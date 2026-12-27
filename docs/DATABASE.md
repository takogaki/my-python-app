# データベース設計

## 2026-12-27 16:33 JST　ステージング配備前の再確認

fix/spirit-prestage-nine ｜ 実装 0c1ed9fb840281c593cce8fcc4eaf2f39e461753

未配備のaccounts 0041、0043、0044に逆移行拒否条件を追加。0045はCustomUserのManager変更と関連4アプリの依存・降格保護。実テーブルの列追加なし。本番・ステージングから10本。履歴と日次枠を保持するため強制逆移行は禁止。

以下は以前の記録。

## SPIRIT正式仕様　2026-12-23 18:26 JST　未配備

integration/spirit-formal ｜ 実装 c024785da7540cd0f8d8cb43858cb84b8673dcfc

accounts 0044 でSpiritAdjustmentを追加。元付与を改変せず操作UUID・初回対象・直前処理の後続を一意化。履歴ありの逆移行を拒否。受取人退会で削除、操作者退会で参照をNULL化する。

以下は従来の記録。矛盾する仕様は上記を優先する。

## 2026-12-23 13:31 JST　配備前検証（保留）

fix/spirit-audit-8 ｜ 検証基準 7fec8144ba92cd9a8cb26dbf9553554bcda32983

本番ツリーからaccounts 0041–43、blog 0043、diary 0017–18、random_call 0003、videos 0025を合成PG18で適用。残高500、0、12、0で不変。退会後の孤立15件を保護。実DB件数は不明。

## SPIRIT 横断修正候補　2026-12-23 JST

fix/spirit-audit-8 ｜ 実装 e977382c187518db759a128badb8115442025d71 ｜ ローカル限定

accounts 0043 で上限の空欄継承とRetiredSpiritUsageを追加。random_call 0003 でgranted_atを補完しsessionをSET_NULL化。切断済み付与がある場合は逆移行を拒否。

以下は従来の記録・規則。

## SPIRIT 開発候補（2026-12-23 JST）

accounts 0041–0042 が SpiritEntry と SpiritRule を追加。blog 0043、videos 0025、diary 0017 は legacy_units（旧行NULL、新規ORM 0）。diary 0018 は PostgreSQL / SQLite の上限トリガー。旧10超は維持し、新規超過・減少・超過分増加を拒否。

実装コミット `0bef6fcaf3d3f61ba3421afacb92ba8d4fa916c6`。以下の過去記録とは基準が異なる。

## 共通テーマ修正候補

2026-12-20 17:07 JST ・ローカル実装 8803cc7b5810039e224139647aae4ea7757d59ce

変更なし。新規マイグレーション不要。

## 実機承認・配色と募集チャット

2026-12-20 12:33 JST ・実装 9d99e52af424cd544199928388ee11513f88148b

モデル・移行追加なし。空の隔離DBでmigrate、migrate --check、makemigrations --check --dry-runを確認。Redisのキー設計変更なし。

## Header・Footer 最終レビュー

2026-12-20 08:39 JST ・実装 ba1a3b8872b2a73f49453f1223e76da6bd4c4431

モデル・マイグレーション変更なし。LIVE接続時にroom_slugと配信状態で1件検索。セッションの読み込みが必要な場合は別途アクセスが発生し得る。

## 共通ナビ Phase 2

2026-12-20 08:22 JST ・実装 192b2e39f351ad3183974c8e365f8bfd0a21250c

Phase 2 のモデル・移行なし。LIVE案内は配信テーブルを参照しない。DM初期件数は従来通り本人1 COUNT。

## 共通ナビ（隔離作業）

2026-12-20 07:59 JST ・実装 0c97224cdb3ee0e0eaf373cc1307916eb333db1d

スキーマ・移行なし。既存 Message の recipient / is_read 複合索引を使える条件で、認証済み共通フッターの初期値を1 COUNTで取得。

## 2026-12-15 募集統合検証

追加マイグレーションなし。コミット応答消失の模擬で実コミット済み画像を保持し、同一トークンの再送で募集1件を確認。

## 2026-12-14 募集レビュー追加修正

追加マイグレーションなし。編集の募集行、条件M2M、参加意思、通知は同一トランザクション。画像の外部保存はDB外で、失敗後に参照がないと確認した新規画像のみ削除候補とする。既存列とユーザーデータは変更不要。

## 2026-12-14 募集作成レビュー候補

新規マイグレーションなし。既存の募集作成トークン一意制約（ユーザー・トークン）を再利用する。旧 `Recruit.requires_verification` は保存データと列を保持し、応募・表示判定では参照しない。

確認日時 2026-12-12 16:19 JST。GitHub `main` `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`。ローカル `security/p0-fixes` `3ae6c9914f8be893d3883f60359c83accae66707` と作業ツリーは別基準。

Django ORM と各アプリの migrations がスキーマの根拠。main と作業ツリーのモデル宣言を併記。抽象ユーザーの継承フィールド、実DBの適用状況、制約・インデックスの全内容はモデルの Meta と migrations を参照。PostgreSQL と SQLite の動作差を試験する。個人情報や実データは掲載しない。

主要な関連は CustomUser/Profile を中心に、UserLike・Match・Footprint・Message・Notification がユーザーへ、募集参加・待機・チャットが Recruit へ、Feed・掲示板の反応が各投稿へ、LIVEの参加状態が VideoRoom へ結び付く。ローカルの審査書類・LIVE制御用モデルを採用する際は、既存マイグレーションの枝分かれとデータ移行を確認する。

## accounts

**GitHub main**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `CustomUser` | — | `home_screen`, `auto_home_screen`, `birth_date`, `gender`, `is_active`, `activation_token`, `is_supporter`, `agreed_terms_at`, `terms_version`, `verification_status`, `verification_attempts`, `verified_at`, `received_likes_count` |
| `UserPageLog` | `user` → `CustomUser` (ForeignKey) | `page_name`, `viewed_at` |
| `TagCategory` | — | `is_active`, `name`, `order` |
| `Tag` | `category` → `TagCategory` (ForeignKey) | `is_active`, `name`, `order` |
| `JobCategory` | — | `is_active`, `name`, `order` |
| `Job` | `category` → `JobCategory` (ForeignKey) | `is_active`, `name`, `order` |
| `Profile` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField), `tags` → `'Tag'` (ManyToManyField), `job` → `'Job'` (ForeignKey), `industry` → `JobCategory` (ForeignKey) | `profile_image`, `warning_mail_sent`, `warning_sent_at`, `bio`, `drinking`, `smoking`, `income`, `purpose`, `declined_fields`, `show_bio`, `show_age`, `show_gender`, `show_job`, `show_industry`, `show_drinking`, `show_smoking`, `show_income`, `show_purpose`, `show_tags`, `show_region`, `allow_matching` |
| `ProfileTag` | `profile` → `Profile` (ForeignKey), `tag` → `'Tag'` (ForeignKey) | `level` |
| `KYCSubmission` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField) | `id_image`, `selfie_image`, `status`, `rejection_reason`, `created_at` |
| `VerificationLog` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `status`, `created_at` |
| `UserLike` | `from_user` → `settings.AUTH_USER_MODEL` (ForeignKey), `to_user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `created_at`, `is_read` |
| `Match` | `user1` → `settings.AUTH_USER_MODEL` (ForeignKey), `user2` → `settings.AUTH_USER_MODEL` (ForeignKey) | `created_at` |
| `Footprint` | `from_user` → `settings.AUTH_USER_MODEL` (ForeignKey), `to_user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `created_at` |
| `SavedPost` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `Post` (ForeignKey) | `saved_at` |
| `SpiritTitle` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField) | `slot1`, `slot2`, `slot3`, `slot4`, `slot5`, `updated_at` |
| `SpiritTitlePart` | — | `slot`, `text`, `order`, `is_active`, `created_at` |
| `ProfileCompletionGrant` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField) | `amount`, `reason`, `created_at`, `celebrated_at` |

**ローカル作業ツリー**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `CustomUser` | — | `home_screen`, `auto_home_screen`, `birth_date`, `gender`, `is_active`, `activation_token`, `is_supporter`, `agreed_terms_at`, `terms_version`, `verification_status`, `verification_attempts`, `verified_at`, `received_likes_count` |
| `UserPageLog` | `user` → `CustomUser` (ForeignKey) | `page_name`, `viewed_at` |
| `TagCategory` | — | `is_active`, `name`, `order` |
| `Tag` | `category` → `TagCategory` (ForeignKey) | `is_active`, `name`, `order` |
| `JobCategory` | — | `is_active`, `name`, `order` |
| `Job` | `category` → `JobCategory` (ForeignKey) | `is_active`, `name`, `order` |
| `Profile` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField), `tags` → `'Tag'` (ManyToManyField), `job` → `'Job'` (ForeignKey), `industry` → `JobCategory` (ForeignKey) | `profile_image`, `warning_mail_sent`, `warning_sent_at`, `bio`, `drinking`, `smoking`, `income`, `purpose`, `declined_fields`, `show_demographics`, `show_tags`, `show_region`, `allow_matching` |
| `ProfileTag` | `profile` → `Profile` (ForeignKey), `tag` → `'Tag'` (ForeignKey) | `level` |
| `KYCSubmission` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField), `reviewed_by` → `settings.AUTH_USER_MODEL` (ForeignKey) | `id_image`, `selfie_image`, `status`, `rejection_reason`, `created_at`, `document_batch`, `reviewed_at` |
| `AgeDocument` | `submission` → `KYCSubmission` (ForeignKey) | `id`, `batch`, `kind`, `payload`, `created_at`, `deleted_at` |
| `VerificationLog` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `reviewer` → `settings.AUTH_USER_MODEL` (ForeignKey) | `status`, `reason`, `reference`, `created_at` |
| `UserLike` | `from_user` → `settings.AUTH_USER_MODEL` (ForeignKey), `to_user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `created_at`, `is_read` |
| `Match` | `user1` → `settings.AUTH_USER_MODEL` (ForeignKey), `user2` → `settings.AUTH_USER_MODEL` (ForeignKey) | `created_at` |
| `Footprint` | `from_user` → `settings.AUTH_USER_MODEL` (ForeignKey), `to_user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `created_at` |
| `SavedPost` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `Post` (ForeignKey) | `saved_at` |
| `SpiritTitle` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField) | `slot1`, `slot2`, `slot3`, `slot4`, `slot5`, `updated_at` |
| `SpiritTitlePart` | — | `slot`, `text`, `order`, `is_active`, `created_at` |
| `ProfileCompletionGrant` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField) | `amount`, `reason`, `created_at`, `celebrated_at` |

## advertisements

**GitHub main**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `Advertisement` | — | `name`, `html`, `placement`, `is_active`, `created_at` |

**ローカル作業ツリー**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `Advertisement` | — | `name`, `html`, `placement`, `is_active`, `created_at` |

## blog

**GitHub main**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `Post` | `author` → `settings.AUTH_USER_MODEL` (ForeignKey) | `video_url`, `video_file`, `video_type`, `live_ended`, `name`, `title`, `slug`, `body`, `posted_date`, `image`, `is_hidden`, `report_notice_level`, `first_report_notified` |
| `PostImage` | `post` → `Post` (ForeignKey) | `image`, `order`, `created_at` |
| `PostLike` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `Post` (ForeignKey) | `created_at` |
| `Comment` | `post` → `'Post'` (ForeignKey), `author` → `settings.AUTH_USER_MODEL` (ForeignKey), `parent` → `'self'` (ForeignKey), `reply_to` → `settings.AUTH_USER_MODEL` (ForeignKey), `reply_target` → `'self'` (ForeignKey) | `video_type`, `live_ended`, `name`, `body`, `posted_date`, `reply_target_name`, `image`, `video_url`, `is_hidden`, `report_notice_level`, `first_report_notified` |
| `Report` | `post` → `'Post'` (ForeignKey), `reporter` → `settings.AUTH_USER_MODEL` (ForeignKey) | `reason`, `details`, `created_at` |
| `CommentReport` | `comment` → `'Comment'` (ForeignKey), `reporter` → `settings.AUTH_USER_MODEL` (ForeignKey) | `reason`, `details`, `created_at` |
| `CommentLike` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `comment` → `Comment` (ForeignKey) | `created_at` |
| `PrivatePost` | `owner` → `settings.AUTH_USER_MODEL` (ForeignKey) | `title`, `body`, `video_url`, `created_at` |
| `PrivateImage` | `post` → `PrivatePost` (ForeignKey) | `content_type`, `size`, `data`, `thumbnail` |
| `PrivateVideo` | `post` → `PrivatePost` (OneToOneField) | `size`, `data` |

**ローカル作業ツリー**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `Post` | `author` → `settings.AUTH_USER_MODEL` (ForeignKey) | `video_url`, `video_type`, `live_ended`, `name`, `title`, `slug`, `body`, `posted_date`, `image`, `is_hidden`, `report_notice_level` |
| `PostImage` | `post` → `Post` (ForeignKey) | `image`, `order`, `created_at` |
| `PostLike` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `Post` (ForeignKey) | `created_at` |
| `Comment` | `post` → `'Post'` (ForeignKey), `author` → `settings.AUTH_USER_MODEL` (ForeignKey), `parent` → `'self'` (ForeignKey), `reply_to` → `settings.AUTH_USER_MODEL` (ForeignKey) | `video_type`, `live_ended`, `name`, `body`, `posted_date`, `image`, `video_url`, `is_hidden`, `report_notice_level` |
| `Report` | `post` → `'Post'` (ForeignKey), `reporter` → `settings.AUTH_USER_MODEL` (ForeignKey) | `reason`, `created_at` |
| `CommentReport` | `comment` → `'Comment'` (ForeignKey), `reporter` → `settings.AUTH_USER_MODEL` (ForeignKey) | `reason`, `created_at` |

## diary

**GitHub main**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `Page` | `author` → `settings.AUTH_USER_MODEL` (ForeignKey), `liked_users` → `settings.AUTH_USER_MODEL` (ManyToManyField) | `id`, `title`, `body`, `page_date`, `picture`, `created_at`, `updated_at`, `is_public`, `likes`, `picture` |
| `LikeRecord` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `page` → `Page` (ForeignKey) | `like_count`, `created_at`, `updated_at` |
| `GuestLikeRecord` | `page` → `Page` (ForeignKey) | `guest_id`, `like_count`, `created_at` |
| `SiteNotice` | — | `title`, `message`, `published_at`, `is_active`, `created_at` |
| `SiteNoticeRead` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `notice` → `SiteNotice` (ForeignKey) | `read_at` |

**ローカル作業ツリー**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `Page` | `author` → `settings.AUTH_USER_MODEL` (ForeignKey), `liked_users` → `settings.AUTH_USER_MODEL` (ManyToManyField) | `id`, `title`, `body`, `page_date`, `picture`, `created_at`, `updated_at`, `is_public`, `likes`, `picture` |
| `LikeRecord` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `page` → `Page` (ForeignKey) | `like_count`, `created_at`, `updated_at` |
| `GuestLikeRecord` | `page` → `Page` (ForeignKey) | `guest_id`, `like_count`, `created_at` |
| `SiteNotice` | — | `title`, `message`, `published_at`, `is_active`, `created_at` |
| `SiteNoticeRead` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `notice` → `SiteNotice` (ForeignKey) | `read_at` |

## locations

**GitHub main**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `UserLocation` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField) | `latitude`, `longitude`, `is_active`, `updated_at`, `created_at` |

**ローカル作業ツリー**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `UserLocation` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField) | `latitude`, `longitude`, `is_active`, `updated_at`, `created_at` |

## notifications

**GitHub main**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `Notification` | `recipient` → `settings.AUTH_USER_MODEL` (ForeignKey), `actor` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `'blog.Post'` (ForeignKey), `comment` → `'blog.Comment'` (ForeignKey) | `type`, `verb`, `target_url`, `is_read`, `created_at` |

**ローカル作業ツリー**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `Notification` | `recipient` → `settings.AUTH_USER_MODEL` (ForeignKey), `actor` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `'blog.Post'` (ForeignKey) | `type`, `verb`, `is_read`, `created_at` |

## random_call

**GitHub main**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `CallSession` | `caller` → `settings.AUTH_USER_MODEL` (ForeignKey), `callee` → `settings.AUTH_USER_MODEL` (ForeignKey) | `id`, `created_at`, `updated_at`, `ended_at`, `end_reason`, `caller_ready_at`, `callee_ready_at`, `confirmed_at`, `connected_ms` |
| `CallSpiritGrant` | `session` → `CallSession` (ForeignKey), `user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `day`, `amount` |
| `CallReport` | `session` → `CallSession` (ForeignKey), `reporter` → `settings.AUTH_USER_MODEL` (ForeignKey), `target` → `settings.AUTH_USER_MODEL` (ForeignKey) | `reason`, `created_at`, `reviewed` |
| `CallPreference` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField) | `filters` |

**ローカル作業ツリー**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `CallSession` | `caller` → `settings.AUTH_USER_MODEL` (ForeignKey), `callee` → `settings.AUTH_USER_MODEL` (ForeignKey) | `id`, `created_at`, `updated_at`, `ended_at`, `end_reason`, `caller_ready_at`, `callee_ready_at`, `confirmed_at`, `connected_ms` |
| `CallSpiritGrant` | `session` → `CallSession` (ForeignKey), `user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `day`, `amount` |
| `CallReport` | `session` → `CallSession` (ForeignKey), `reporter` → `settings.AUTH_USER_MODEL` (ForeignKey), `target` → `settings.AUTH_USER_MODEL` (ForeignKey) | `reason`, `created_at`, `reviewed` |
| `CallPreference` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField) | `filters` |

## user_messages

**GitHub main**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `Message` | `sender` → `User` (ForeignKey), `recipient` → `User` (ForeignKey) | `content`, `sent_at`, `is_read`, `read_at`, `is_important` |

**ローカル作業ツリー**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `Message` | `sender` → `User` (ForeignKey), `recipient` → `User` (ForeignKey) | `content`, `sent_at`, `is_read`, `read_at`, `is_important` |

## videochat

**GitHub main**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `VideoRoom` | `host` → `User` (ForeignKey) | `title`, `room_slug`, `password`, `is_live`, `is_closed`, `thumbnail`, `created_at`, `last_joined_at` |
| `JoinRequest` | `room` → `VideoRoom` (ForeignKey), `user` → `User` (ForeignKey) | `approved`, `requested_at` |
| `RoomParticipant` | `room` → `VideoRoom` (ForeignKey), `user` → `User` (ForeignKey) | `is_approved`, `joined_at` |

**ローカル作業ツリー**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `VideoRoom` | `host` → `User` (ForeignKey) | `title`, `room_slug`, `password`, `is_live`, `is_closed`, `thumbnail`, `created_at`, `last_joined_at`, `max_collaborators`, `media_session_id`, `livekit_room_name`, `livekit_room_sid`, `media_state`, `token_issuance_blocked_at`, `room_create_confirmed_at`, `media_started_at`, `end_requested_at`, `room_absent_confirmed_at`, `revocation_safety_deadline`, `media_ended_at`, `last_reconciled_at` |
| `JoinRequest` | `room` → `VideoRoom` (ForeignKey), `user` → `User` (ForeignKey) | `approved`, `request_type`, `status`, `decided_at`, `requested_at` |
| `RoomParticipant` | `room` → `VideoRoom` (ForeignKey), `user` → `User` (ForeignKey) | `is_approved`, `participation_type`, `status`, `permission_version`, `approved_at`, `ended_at`, `media_control_status`, `media_revocation_requested_at`, `media_revoked_at`, `joined_at` |
| `LiveKitParticipantIdentity` | `room` → `VideoRoom` (ForeignKey), `user` → `User` (ForeignKey), `room_participant` → `RoomParticipant` (ForeignKey) | `id`, `provider_identity`, `role`, `participation_type`, `permission_version`, `can_publish_audio`, `can_publish_video`, `can_subscribe`, `status`, `source`, `token_not_before_at`, `latest_token_expires_at`, `token_issue_count`, `last_seen_at`, `revoke_requested_at`, `revoked_at`, `created_at`, `updated_at` |
| `LiveKitControlOperation` | `room` → `VideoRoom` (ForeignKey), `target_identity` → `LiveKitParticipantIdentity` (ForeignKey) | `id`, `idempotency_key`, `operation_type`, `phase`, `status`, `priority`, `permission_version`, `requested_revoke_at`, `last_effective_revoke_at`, `attempt_count`, `next_attempt_at`, `lease_owner`, `lease_generation`, `lease_expires_at`, `last_error_kind`, `last_error_code`, `last_error_message`, `created_at`, `started_at`, `updated_at`, `completed_at` |
| `LiveKitProviderHealth` | — | `provider`, `status`, `last_success_at`, `last_failure_at`, `failure_started_at`, `consecutive_failures`, `consecutive_successes`, `publisher_tokens_blocked_at`, `recovered_at`, `worker_heartbeat_at`, `worker_id`, `last_reconciled_at`, `pending_operation_count`, `failed_operation_count`, `oldest_pending_at`, `last_error_kind`, `updated_at` |

## videos

**GitHub main**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `PostVideo` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `media_type`, `image`, `video`, `caption`, `created_at`, `views_count`, `likes_count` |
| `PostVideoImage` | `post` → `PostVideo` (ForeignKey) | `image`, `created_at` |
| `PostVideoLike` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `PostVideo` (ForeignKey) | `guest_id`, `created_at` |
| `PostVideoComment` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `PostVideo` (ForeignKey) | `text`, `created_at` |
| `PostVideoSave` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `PostVideo` (ForeignKey) | `created_at` |
| `Recruit` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `required_job_categories` → `'accounts.JobCategory'` (ManyToManyField), `required_jobs` → `'accounts.Job'` (ManyToManyField), `required_tags` → `'accounts.Tag'` (ManyToManyField), `preferred_tags` → `'accounts.Tag'` (ManyToManyField), `preferred_job_categories` → `'accounts.JobCategory'` (ManyToManyField), `audience_industries` → `'accounts.JobCategory'` (ManyToManyField) | `category`, `title`, `description`, `place`, `prefecture`, `start_time`, `end_time`, `expires_at`, `max_people`, `target_gender`, `requires_verification`, `industry`, `status`, `is_active`, `is_moderated`, `cancel_keep_participants`, `created_at`, `updated_at`, `image`, `latitude`, `longitude`, `creation_token`, `municipality`, `required_residence_prefecture`, `required_residence_municipality`, `required_age_bands`, `audience_mode`, `audience_drinking`, `audience_smoking`, `audience_profile_purpose`, `meeting_release`, `meeting_published`, `meeting_paused`, `meeting_notification_sent` |
| `RecruitParticipant` | `recruit` → `Recruit` (ForeignKey), `user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `status`, `message`, `attendance_confirmed`, `reminder_sent_for`, `created_at`, `updated_at` |
| `RecruitChatRoom` | `recruit` → `Recruit` (OneToOneField) | `created_at`, `updated_at` |
| `RecruitChatMessage` | `room` → `RecruitChatRoom` (ForeignKey), `user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `text`, `created_at` |
| `RecruitChatRead` | `room` → `RecruitChatRoom` (ForeignKey), `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `last_read_message` → `RecruitChatMessage` (ForeignKey) | `updated_at` |
| `RecruitBlock` | `blocker` → `settings.AUTH_USER_MODEL` (ForeignKey), `blocked` → `settings.AUTH_USER_MODEL` (ForeignKey) | — |
| `RecruitReport` | `recruit` → `Recruit` (ForeignKey), `chat_message` → `RecruitChatMessage` (ForeignKey), `applicant` → `RecruitParticipant` (ForeignKey), `reporter` → `settings.AUTH_USER_MODEL` (ForeignKey) | `reason`, `detail`, `created_at` |
| `RecruitFavorite` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `recruit` → `Recruit` (ForeignKey) | — |
| `RecruitPreference` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField) | `mute_notifications`, `residence_prefecture`, `residence_matching`, `residence_municipality`, `restricted` |
| `RecruitWaitlist` | `recruit` → `Recruit` (ForeignKey), `user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `notified` |

**ローカル作業ツリー**

| モデル | リレーション | その他の宣言フィールド |
| --- | --- | --- |
| `PostVideo` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `media_type`, `image`, `video`, `caption`, `created_at`, `views_count`, `likes_count` |
| `PostVideoImage` | `post` → `PostVideo` (ForeignKey) | `image`, `created_at` |
| `PostVideoLike` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `PostVideo` (ForeignKey) | `guest_id`, `created_at` |
| `PostVideoComment` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `PostVideo` (ForeignKey) | `text`, `created_at` |
| `PostVideoSave` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `post` → `PostVideo` (ForeignKey) | `created_at` |
| `Recruit` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `required_job_categories` → `'accounts.JobCategory'` (ManyToManyField), `required_jobs` → `'accounts.Job'` (ManyToManyField), `required_tags` → `'accounts.Tag'` (ManyToManyField), `preferred_tags` → `'accounts.Tag'` (ManyToManyField), `preferred_job_categories` → `'accounts.JobCategory'` (ManyToManyField), `audience_industries` → `'accounts.JobCategory'` (ManyToManyField) | `category`, `title`, `description`, `place`, `prefecture`, `start_time`, `end_time`, `expires_at`, `max_people`, `target_gender`, `requires_verification`, `industry`, `status`, `is_active`, `is_moderated`, `cancel_keep_participants`, `created_at`, `updated_at`, `image`, `latitude`, `longitude`, `creation_token`, `municipality`, `required_residence_prefecture`, `required_residence_municipality`, `required_age_bands`, `audience_mode`, `audience_drinking`, `audience_smoking`, `audience_profile_purpose`, `meeting_release`, `meeting_published`, `meeting_paused`, `meeting_notification_sent` |
| `RecruitParticipant` | `recruit` → `Recruit` (ForeignKey), `user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `status`, `message`, `attendance_confirmed`, `reminder_sent_for`, `created_at`, `updated_at` |
| `RecruitChatRoom` | `recruit` → `Recruit` (OneToOneField) | `created_at`, `updated_at` |
| `RecruitChatMessage` | `room` → `RecruitChatRoom` (ForeignKey), `user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `text`, `created_at` |
| `RecruitChatRead` | `room` → `RecruitChatRoom` (ForeignKey), `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `last_read_message` → `RecruitChatMessage` (ForeignKey) | `updated_at` |
| `RecruitBlock` | `blocker` → `settings.AUTH_USER_MODEL` (ForeignKey), `blocked` → `settings.AUTH_USER_MODEL` (ForeignKey) | — |
| `RecruitReport` | `recruit` → `Recruit` (ForeignKey), `chat_message` → `RecruitChatMessage` (ForeignKey), `applicant` → `RecruitParticipant` (ForeignKey), `reporter` → `settings.AUTH_USER_MODEL` (ForeignKey) | `reason`, `detail`, `created_at` |
| `RecruitFavorite` | `user` → `settings.AUTH_USER_MODEL` (ForeignKey), `recruit` → `Recruit` (ForeignKey) | — |
| `RecruitPreference` | `user` → `settings.AUTH_USER_MODEL` (OneToOneField) | `mute_notifications`, `residence_prefecture`, `residence_matching`, `residence_municipality`, `restricted` |
| `RecruitWaitlist` | `recruit` → `Recruit` (ForeignKey), `user` → `settings.AUTH_USER_MODEL` (ForeignKey) | `notified` |


### 募集の総合改善（2026-12-16 JST）

既存の募集日時フィールド、参加者、チャットルーム、メッセージ、既読、通知を使用。スキーマ変更やデータ移行なし。
