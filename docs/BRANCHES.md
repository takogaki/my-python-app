# ブランチ監査

## 共通テーマ修正候補

2026-12-20 17:07 JST ・ローカル実装 8803cc7b5810039e224139647aae4ea7757d59ce

2026-12-20 12:44:54 JST に 536055808fd8497800b3e53b38df5e01eb055bff が本番Live。GitHub main は 1f827dc10b2d4f8bf82f339a8556d1d594b4c3e0 で同じツリー。後続の fix/global-adaptive-theme はローカルのみ。

## 実機承認・配色と募集チャット

2026-12-20 12:33 JST ・実装 9d99e52af424cd544199928388ee11513f88148b

integration/header-footer-production の起点 34fe27b33a79426145690a22f2876cb58fb47377。GitHub main とRender本番は d4402b1563c63a2a934de34075809882a772c6b1。ステージングLiveは 3d911a28e79b6ad8be40b384b9685213be7f659d。両候補はローカルのみ。

## Header・Footer 最終レビュー

2026-12-20 08:39 JST ・実装 ba1a3b8872b2a73f49453f1223e76da6bd4c4431

feature/header-footer-improvement の最終レビュー起点 5ae08f5c32c4332eb3d0150b8fd5bb2068f2ca1c。release/feed-recruit-phase5 の取得先端 560ff9872f533611850914b0b14e7894e33ae817 はステージング稼働版より25コミット前。

## 共通ナビ Phase 2

2026-12-20 08:22 JST ・実装 192b2e39f351ad3183974c8e365f8bfd0a21250c

feature/header-footer-improvement を継続。Phase 2 基準 597293f313b76141a0bf510194bd191c0043367e。元ツリーは別基準。

## 共通ナビ（隔離作業）

2026-12-20 07:59 JST ・実装 0c97224cdb3ee0e0eaf373cc1307916eb333db1d

feature/header-footer-improvement は GitHub main d4402b1563c63a2a934de34075809882a772c6b1 起点の隔離作業。security/p0-fixes の未コミット作業は含まない。

## 2026-12-15 募集統合検証

ステージングLive 3c88058071cc470a830104ad7fd2c1a930d28fd6 起点の独立ブランチ。31e60bb まで早送りし fc5f9ff をマージ。views.pyのimportとuploadを解消。既存mainの探索画面2件も起点差分に含む。pushなし。

## 2026-12-14 募集レビュー追加修正

レビュー基準 `1bb98732a1ecc8bf2ee242a942b600e2ff57730a`、アプリ差分 `583288fdfdad15aa430e3cefa9e1f1dc858a3eb4`。現在の本番mainは `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`、ステージングLiveは `3c88058071cc470a830104ad7fd2c1a930d28fd6`。後者は候補の祖先。未統合のメディア修正 `fc5f9ff25d08eee38f3d4182527a32b2b7281ef4` との試験統合では `videos/views.py` が競合。掲示板ワークツリーには未コミットのステージング起動設定があり、候補に混ぜていない。

## 2026-12-14 募集作成レビュー候補

レビュー用ローカルブランチ `codex/recruit-create-stability` は `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5` 起点。アプリ差分の先端 `75fb2faa06043db4b9c0b87d873f8d805e771c67`。旧募集リリースブランチ `release/feed-recruit-phase5` は `560ff9872f533611850914b0b14e7894e33ae817`。候補は未push・未統合。

確認日時 2026-12-12 16:19 JST。GitHub `main` `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`。ローカル `security/p0-fixes` `3ae6c9914f8be893d3883f60359c83accae66707` と作業ツリーは別基準。

「遅れ/先行」は GitHub main に対するコミット数。到達判定はコミットの祖先関係。先端の更新日時はコミッター日時。GitHubの一覧は読み取り用bare取得の全 heads。ローカル追跡refは取得前の状態を記録。

| 所在 | ブランチ | 先端 | 更新日時 | 遅れ/先行 | 到達 | 用途 |
| --- | --- | --- | --- | --- | --- | --- |
| GitHub | `codex/spirytus-500-diagnostics` | `33c3932bc3fe4073334884218eada343ae20ba7a` | 2026-12-10T06:14:47+09:00 | 3/0 | 到達済み | Djangoエラーの診断通知 |
| GitHub | `codex/spirytus-blog-collection` | `06176a01ec4287d0b6b29575b52987809d064ba1` | 2026-12-04T22:58:51+09:00 | 9/0 | 到達済み | 掲示板メディア・通報通知・非公開コレクション |
| GitHub | `codex/spirytus-blog-release` | `74d35dea184eb7d9474ad19c5bb68aca57d30376` | 2026-11-28T19:49:11+09:00 | 20/0 | 到達済み | 掲示板の先行公開候補 |
| GitHub | `codex/spirytus-dec06-hotfix` | `8d0987977a0b76db6dc66d21796bc10022e2f37b` | 2026-12-06T09:06:10+09:00 | 6/0 | 到達済み | Feed・掲示板の障害修正 |
| GitHub | `codex/spirytus-dec06-image-url` | `d6da741462c46cc7e6508bbe4905dd592be0e7fa` | 2026-12-06T09:43:46+09:00 | 5/0 | 到達済み | 画像・テキスト投稿ポリシー |
| GitHub | `codex/spirytus-dec06-staging-media` | `fc5f9ff25d08eee38f3d4182527a32b2b7281ef4` | 2026-12-06T09:33:43+09:00 | 6/1 | 未到達 | ステージング動画の検証と失敗時の削除 |
| GitHub | `codex/spirytus-isolate-error-pages` | `3c88058071cc470a830104ad7fd2c1a930d28fd6` | 2026-12-10T23:24:39+09:00 | 2/0 | 到達済み | DB・キャッシュ障害時のエラー応答の分離 |
| GitHub | `codex/spirytus-pwa-install-prompt` | `59547c73d691244a8f78f5ca728eb944d9a887c2` | 2026-12-06T00:04:34+09:00 | 7/0 | 到達済み | PWA案内のセッション内頻度 |
| GitHub | `main` | `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5` | 2026-12-12T15:48:28+09:00 | 0/0 | 到達済み | GitHubの既定ブランチ |
| GitHub | `release/feed-recruit-phase5` | `560ff9872f533611850914b0b14e7894e33ae817` | 2026-11-29T16:07:52+09:00 | 11/0 | 到達済み | Feed・募集 Phase 5 とステージング |
| ローカル | `codex/spirytus-blog` | `00a9072735398840203e824cf1b0646da4b60277` | 2026-11-28T06:48:39+09:00 | 23/0 | 到達済み | 掲示板刷新と統合資料 |
| ローカル | `codex/spirytus-blog-collection` | `06176a01ec4287d0b6b29575b52987809d064ba1` | 2026-12-04T22:58:51+09:00 | 9/0 | 到達済み | 掲示板メディア・通報通知・非公開コレクション |
| ローカル | `codex/spirytus-blog-release` | `74d35dea184eb7d9474ad19c5bb68aca57d30376` | 2026-11-28T19:49:11+09:00 | 20/0 | 到達済み | 掲示板の先行公開候補 |
| ローカル | `main` | `3ae6c9914f8be893d3883f60359c83accae66707` | 2026-10-20T19:40:10+09:00 | 24/0 | 到達済み | 既定ブランチ（ローカルは古い） |
| ローカル | `security/p0-fixes` | `3ae6c9914f8be893d3883f60359c83accae66707` | 2026-10-20T19:40:10+09:00 | 24/0 | 到達済み | 作業ツリーで並行開発中。コミット先端は旧main |
| 追跡キャッシュ | `origin/codex/spirytus-blog-collection` | `06176a01ec4287d0b6b29575b52987809d064ba1` | 2026-12-04T22:58:51+09:00 | 9/0 | 到達済み | 掲示板メディア・通報通知・非公開コレクション |
| 追跡キャッシュ | `origin/codex/spirytus-blog-release` | `74d35dea184eb7d9474ad19c5bb68aca57d30376` | 2026-11-28T19:49:11+09:00 | 20/0 | 到達済み | 掲示板の先行公開候補 |
| 追跡キャッシュ | `origin/main` | `06176a01ec4287d0b6b29575b52987809d064ba1` | 2026-12-04T22:58:51+09:00 | 9/0 | 到達済み | 既定ブランチ（ローカルは古い） |

ローカル main は追跡キャッシュに対して遅れ/先行 15/0、現在の GitHub main に対して 24/0。同名のリモートを持つ開発ブランチに先行コミットなし。上流未設定の `codex/spirytus-blog` と `security/p0-fixes` の先端も GitHub main から到達可能。廃止予定は運営判断未確認。ステージ済み差分・stashなし。

主作業ツリーは監査前に追跡変更87件、未追跡106件。別ワークツリーの `codex/spirytus-blog-collection` は運用チェックリスト1件の変更とステージング用Pythonファイル3件の未追跡がある。公開共有は機能単位の要約を使用する。

コミット間では一時bare上で `git merge-tree --write-tree` を使用。作業ツリーの変更を含む統合は未検証。特に accounts のモデル・プロフィールUI・マイグレーション、blog の投稿Viewとメディア、videos の募集とFeed、myproject の設定と障害通知が並行変更の照合箇所。

### GitHub codex/spirytus-500-diagnostics

Djangoエラーの診断通知
共通祖先 33c3932bc3fe4073334884218eada343ae20ba7a。先端の親 0321f92a8b34600c00f65617ab5e80c795cb4435
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - myproject/error_notifications.py
  - myproject/release_staging_settings.py
  - myproject/settings.py
  - myproject/tests_error_notifications.py
  - myproject/tests_incident_routes.py
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。

### GitHub codex/spirytus-blog-collection

掲示板メディア・通報通知・非公開コレクション
共通祖先 06176a01ec4287d0b6b29575b52987809d064ba1。先端の親 f86382d81969ee87ca22e560ed27d5c3e59a2a7a
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - blog/forms.py
  - blog/private_posts.py
  - blog/templatetags/blog_media.py
  - blog/test_collection.py
  - blog/validators.py
  - blog/views.py
  - myproject/release_staging_settings.py
  - myproject/staging_blog_storage.py
  - myproject/staging_storage.py
  - myproject/test_staging_blog_storage.py
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。

### GitHub codex/spirytus-blog-release

掲示板の先行公開候補
共通祖先 74d35dea184eb7d9474ad19c5bb68aca57d30376。先端の親 80829295431c15566a3d94a17fd4cc56f473eb37
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - blog/tests.py
  - blog/views.py
  - templates/blog/composer_limit.html
  - templates/blog/frontpage.html
  - templates/blog/post_detail.html
  - templates/blog/rate_limited.html
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。

### GitHub codex/spirytus-dec06-hotfix

Feed・掲示板の障害修正
共通祖先 8d0987977a0b76db6dc66d21796bc10022e2f37b。先端の親 59547c73d691244a8f78f5ca728eb944d9a887c2
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - blog/abuse.py
  - blog/forms.py
  - blog/models.py
  - blog/static/blog/js/blog.js
  - blog/test_incidents.py
  - blog/utils.py
  - blog/validators.py
  - blog/views.py
  - diary/views.py
  - locations/views.py
  - myproject/error_notifications.py
  - myproject/settings.py
  - myproject/tests_error_notifications.py
  - myproject/tests_http_validation.py
  - templates/blog/frontpage.html
  - templates/blog/post_detail.html
  - user_messages/views.py
  - videos/static/videos/js/feed.js
  - videos/templates/videos/feed.html
  - videos/tests_user_feed.py
  - videos/views.py
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。

### GitHub codex/spirytus-dec06-image-url

画像・テキスト投稿ポリシー
共通祖先 d6da741462c46cc7e6508bbe4905dd592be0e7fa。先端の親 8d0987977a0b76db6dc66d21796bc10022e2f37b
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - blog/forms.py
  - blog/test_incidents.py
  - blog/validators.py
  - videos/templates/videos/upload.html
  - videos/tests_upload_policy.py
  - videos/views.py
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。

### GitHub codex/spirytus-dec06-staging-media

ステージング動画の検証と失敗時の削除。未到達の先端には検証、失敗時の片付け、テスト変更あり。main にも後続のステージングメディア変更があるため、採用する処理と回帰試験の比較が残る。
共通祖先 8d0987977a0b76db6dc66d21796bc10022e2f37b。先端の親 8d0987977a0b76db6dc66d21796bc10022e2f37b
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - videos/staging_media.py
  - videos/tests_staging_storage.py
  - videos/views.py
- main 未到達側の変更対象
  - videos/staging_media.py
  - videos/tests_staging_storage.py
  - videos/views.py
- 競合候補 videos/views.py
- ブランチ固有の今回の試験と残作業は未確認。

### GitHub codex/spirytus-isolate-error-pages

DB・キャッシュ障害時のエラー応答の分離
共通祖先 3c88058071cc470a830104ad7fd2c1a930d28fd6。先端の親 33c3932bc3fe4073334884218eada343ae20ba7a
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - accounts/context_processors.py
  - accounts/middleware.py
  - accounts/tests_display_statistics.py
  - myproject/error_views.py
  - myproject/middleware.py
  - myproject/settings.py
  - myproject/tests_incident_routes.py
  - myproject/urls.py
  - templates/base/diary_base.html
  - templates/error_page.html
  - user_messages/consumers.py
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。

### GitHub codex/spirytus-pwa-install-prompt

PWA案内のセッション内頻度
共通祖先 59547c73d691244a8f78f5ca728eb944d9a887c2。先端の親 e5160ccc58c59a0caaa8b91e6824624c5a2eef91
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - templates/base/diary_base.html
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。

### GitHub release/feed-recruit-phase5

Feed・募集 Phase 5 とステージング
共通祖先 560ff9872f533611850914b0b14e7894e33ae817。先端の親 7e712bf03135bcba5f8c8012f34f88b2b703e54f
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - videos/static/videos/css/feed.css
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。

### ローカル codex/spirytus-blog

掲示板刷新と統合資料
共通祖先 00a9072735398840203e824cf1b0646da4b60277。先端の親 3ae6c9914f8be893d3883f60359c83accae66707
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - .gitignore
  - accounts/context_processors.py
  - accounts/views.py
  - blog/abuse.py
  - blog/admin.py
  - blog/forms.py
  - blog/management/commands/create_blog_test_users.py
  - blog/migrations/0036_comment_reply_target.py
  - blog/migrations/0037_commentreport_details_report_details.py
  - blog/migrations/0038_commentlike.py
  - blog/migrations/0039_alter_commentreport_details_alter_report_details.py
  - blog/models.py
  - blog/navigation.py
  - blog/static/blog/css/social.css
  - blog/static/blog/js/blog.js
  - blog/templatetags/blog_media.py
  - blog/tests.py
  - blog/urls.py
  - blog/validators.py
  - blog/views.py
  - docs/blog-production-runbook.md
  - myproject/middleware.py
  - myproject/settings.py
  - myproject/urls.py
  - notifications/migrations/0006_notification_target_url.py
  - notifications/migrations/0007_notification_comment.py
  - notifications/models.py
  - notifications/views.py
  - templates/accounts/mypage.html
  - templates/blog/avatar.html
  - templates/blog/comment_item.html
  - templates/blog/frontpage.html
  - templates/blog/like_icon.html
  - templates/blog/media_dialog.html
  - templates/blog/pagination.html
  - templates/blog/post_card.html
  - templates/blog/post_detail.html
  - templates/blog/rate_limited.html
  - templates/blog/reply_pagination.html
  - templates/blog/report_confirm.html
  - templates/blog/report_menu.html
  - templates/blog/video_embed.html
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。

### ローカル codex/spirytus-blog-collection

掲示板メディア・通報通知・非公開コレクション
共通祖先 06176a01ec4287d0b6b29575b52987809d064ba1。先端の親 f86382d81969ee87ca22e560ed27d5c3e59a2a7a
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - blog/forms.py
  - blog/private_posts.py
  - blog/templatetags/blog_media.py
  - blog/test_collection.py
  - blog/validators.py
  - blog/views.py
  - myproject/release_staging_settings.py
  - myproject/staging_blog_storage.py
  - myproject/staging_storage.py
  - myproject/test_staging_blog_storage.py
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。

### ローカル codex/spirytus-blog-release

掲示板の先行公開候補
共通祖先 74d35dea184eb7d9474ad19c5bb68aca57d30376。先端の親 80829295431c15566a3d94a17fd4cc56f473eb37
共有履歴の起点候補（ブランチ作成日時は未確認） 00a9072 2026-11-28T06:48:39+09:00 Complete blog overhaul and document production integration

- 先端の変更対象
  - blog/tests.py
  - blog/views.py
  - templates/blog/composer_limit.html
  - templates/blog/frontpage.html
  - templates/blog/post_detail.html
  - templates/blog/rate_limited.html
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。

### ローカル security/p0-fixes

作業ツリーで並行開発中。コミット先端は旧main
共通祖先 3ae6c9914f8be893d3883f60359c83accae66707。先端の親 55f9be337277cd9d6acfceb9daae80f035d0eb7b
共有履歴の起点候補（ブランチ作成日時は未確認） なし

- 先端の変更対象
  - random_call/static/random_call/js/random_call.js
- main 未到達側の変更対象
- 先端は既定ブランチに到達済み。再マージ不要。
- ブランチ固有の今回の試験と残作業は未確認。


### 募集応募の修正（2026-12-15 JST）

codex/recruit-apply-fix はステージング 9030c8ddc0fdbbcfec57b67e359c442762933470 から分離。アプリ差分 a4b9de4270ddbd4e671f1cd8699aa37af014355d。


### 募集の総合改善（2026-12-16 JST）

開発は独立した codex/recruit-experience-improvement。GitHub mainと本番の確認SHAは 1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5。


### 本番反映の事前確認（2026-12-16 JST）

本番候補は独立ブランチ codex/recruit-production-integration。基準mainは 1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5。ステージングは 727ee115f120905ee029ef8f5023087d196be9ec。


## 募集検索 v1.0（2026-12-28）

実装基準SHA `bc80493b80b6405bad405e7e282e3a932d201ffa`。codex/feed-recruit-search-v1 は本番Live f24d8d0a6127c9afb4f3df7fd2b947cd357e872e を起点とするローカル候補。調査時のGitHub main は 6fd43a9c8ad7edeafdf92409ededb0670907a1ef、ステージングLiveは 31adddb7a986275f6c5c6e895b22ca20325def8a。


## 募集検索 v1.0 最終レビュー対応

codex/feed-recruit-search-v1でローカル改善。照合時のGitHub main、Render本番・ステージングLiveは前回どおり。GitHub比較上、ステージングと本番は分岐し、表示対象の差分にマイグレーションファイルなし。実配備時にDB履歴も再確認。


## 募集検索 v1.0 本番公開準備

候補ブランチcodex/feed-recruit-search-v1。安全な保守候補codex/feed-recruit-search-v1-rollbackのSHAは486a1745e4d8a2c74ecd011a1ee236dfe2d62635。


## 募集検索 v1.0 最終品質修正・ステージング準備

実装SHA `c4ccee217d28b96714057102294ef89f58d10f81`。今回の起点は96e14a49f87c1b597697231021709c1186747026。GitHub main 6fd43a9c8ad7edeafdf92409ededb0670907a1ef、本番Live f24d8d0a6127c9afb4f3df7fd2b947cd357e872e、ステージングLive 31adddb7a986275f6c5c6e895b22ca20325def8aを再確認。保守候補486a1745e4d8a2c74ecd011a1ee236dfe2d62635。


## 募集検索 v1.0 ステージング環境整備

機能基準9dc19e7ff6c664bb064509265aa07eef2337c0bb。旧保守486a1745e4d8a2c74ecd011a1ee236dfe2d62635保持。改良保守codex/feed-recruit-search-v1-staging-maintenance / 86a381084700bef1ce58a93b2e4d9431c1dc5546。


## 募集検索v1.0 ステージング構築の状態

アプリ基準4d6b6fd9200bb388de985557d59caf73a61d08d0、ステージング専用codex/feed-recruit-search-v1-staging-runtime / 78f41a816ccea3c75e2e4e28a8874e0275076d67、保守86a381084700bef1ce58a93b2e4d9431c1dc5546。


## 募集検索v1.0 ステージング稼働

開始60982e8d5c3567da91e8051f8b1140a3f23a06d5。実稼働78f41a816ccea3c75e2e4e28a8874e0275076d67。保守86a381084700bef1ce58a93b2e4d9431c1dc5546。対象3枝だけを通常push。


## 募集検索v1.0 最終動作検証

最終検証の起点83482ea8fb3c74698fe17703d824b457ffed9c10、ステージングLive 78f41a816ccea3c75e2e4e28a8874e0275076d67。mainは6fd43a9c8ad7edeafdf92409ededb0670907a1ef。本番Liveはf24d8d0a6127c9afb4f3df7fd2b947cd357e872e。


## 募集検索v1.0 最終残件判断

起点2438b1faa33f12c465429b9040586d17f7ca210e。ステージング78f41a816ccea3c75e2e4e28a8874e0275076d67、本番f24d8d0a6127c9afb4f3df7fd2b947cd357e872e、main 6fd43a9c8ad7edeafdf92409ededb0670907a1efを再照合。

## 2026-12-31 ブロック安全性 Phase 1

`codex/block-security-hardening` は `0373ddc73b8f559b66367ea03c54f60c76dcc0b4` から分岐。アプリは `299cf7601e43f6daac074880a3f3e2674cd80944`。UIとの検証用合成コミットは `e0e152b7549acca19b7f6d3d964fe1e46e3299ca`。マッチ取得でブロック除外とプロフィール一括取得を併用した。募集・ステージング・規約改定の確認済み参照とは機械的に合成可能。開発ブランチへの反映は未実施。
