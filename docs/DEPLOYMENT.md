# 配備と外部依存

## 共通テーマ修正候補

2026-12-20 17:07 JST ・ローカル実装 8803cc7b5810039e224139647aae4ea7757d59ce

2026-12-20 12:44:54 JST に 536055808fd8497800b3e53b38df5e01eb055bff が本番Live。GitHub main は 1f827dc10b2d4f8bf82f339a8556d1d594b4c3e0 で同じツリー。後続の fix/global-adaptive-theme はローカルのみ。 新しいCSS参照nav=5をcollectstaticで照合する。

## 実機承認・配色と募集チャット

2026-12-20 12:33 JST ・実装 9d99e52af424cd544199928388ee11513f88148b

integration/header-footer-production の起点 34fe27b33a79426145690a22f2876cb58fb47377。GitHub main とRender本番は d4402b1563c63a2a934de34075809882a772c6b1。ステージングLiveは 3d911a28e79b6ad8be40b384b9685213be7f659d。両候補はローカルのみ。 自動配備は両方オフ。設定先release/feed-recruit-phase5はLiveより25コミット古い。本番だけを別途承認後に指定SHAで配備。異常時は直前正常版へ戻す。

## Header・Footer 最終レビュー

2026-12-20 08:39 JST ・実装 ba1a3b8872b2a73f49453f1223e76da6bd4c4431

2026-12-20 JST 照合。本番main d4402b1563c63a2a934de34075809882a772c6b1（2026-12-19 21:41:04 UTC）、ステージング 3d911a28e79b6ad8be40b384b9685213be7f659d（同日12:04:31 UTC）。既存ステージングの専用Redis判定と募集機能を残すため、稼働SHA起点でアプリ変更だけを移植する計画。配備なし。

## 共通ナビ Phase 2

2026-12-20 08:22 JST ・実装 192b2e39f351ad3183974c8e365f8bfd0a21250c

Render再照合。本番 d4402b1563c63a2a934de34075809882a772c6b1（2026-12-19 21:41:04 UTC）、ステージング 3d911a28e79b6ad8be40b384b9685213be7f659d（同日12:04:31 UTC）。Phase 2未配備。静的ファイルの参照版を更新。

## 共通ナビ（隔離作業）

2026-12-20 07:59 JST ・実装 0c97224cdb3ee0e0eaf373cc1307916eb333db1d

Render Live 照合時点の本番 d4402b1563c63a2a934de34075809882a772c6b1（2026-12-19 21:41:04 UTC）、ステージング 3d911a28e79b6ad8be40b384b9685213be7f659d（2026-12-19 12:04:31 UTC）。本変更の配備なし。追加環境変数なし。

## 2026-12-15 募集統合検証

本番Live 1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5、ステージングLive 3c88058071cc470a830104ad7fd2c1a930d28fd6。承認後に特定コミットでステージング手動配備。切り戻しは現Live、追加マイグレーション・環境変数なし。操作手順は同梱RELEASE_PLAN。

## 2026-12-14 募集レビュー追加修正

候補は未push・未配備。本番Live `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`、ステージングLive `3c88058071cc470a830104ad7fd2c1a930d28fd6`。設定・シークレット・料金の変更なし。ステージングは競合解消後に承認を受けて反映し、その後に実Cloudinaryと実機、Renderログとメールの相関を確認する。

## 2026-12-14 募集作成レビュー候補

2026-12-14にRenderで本番Live `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`、ステージングLive `3c88058071cc470a830104ad7fd2c1a930d28fd6` を照合。今回の候補は両環境に未配備。追加環境変数・依存・マイグレーションなし。本番への投稿・DB更新は実施していない。

確認日時 2026-12-12 16:21 JST。GitHub `main` `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`。ローカル `security/p0-fixes` `3ae6c9914f8be893d3883f60359c83accae66707` と作業ツリーは別基準。

GitHub の既定ブランチは main。Render の現在の接続ブランチ、Live SHA、環境変数、cron、プレビュー設定は未確認。2026-12-10 23:34:32 JST の既存配備記録では、当時の GitHub main と Render Live は `3c88058071cc470a830104ad7fd2c1a930d28fd6`。同日それ以前にはエラー診断の `33c3932bc3fe4073334884218eada343ae20ba7a` のLive記録がある。後日の main のSHAだけで本番を判定しない。

12月10日後段の記録で確認された範囲は、匿名GETのログイン・Feed・掲示板・募集・PWA資材の200、認証が必要な機能のログイン誘導、404画面。ログイン後の一連の操作と外部サービスの実通信は今回未確認。配備単位で Render のLive SHA・Live時刻・ヘルスチェック・適用マイグレーション・切り戻し先を記録する。

既存の運用手順は GitHub main の [掲示板統合手順](blog-production-runbook.md) と [運営チェックリスト](blog-release-operator-checklist.md)。バックアップ、Djangoの起動ランタイム、RenderのPre-Deployでのマイグレーション、静的資材、隔離ステージング、Cloudinary疎通、切り戻しは既存手順に従う。今回の文書作業で配備設定の変更は行わない。

| 設定名 | 用途・設定条件 |
| --- | --- |
| `DJANGO_ENV` / `DJANGO_DEBUG` / `DJANGO_SECRET_KEY` | 環境選択、デバッグ制御、Django署名。本番の署名鍵は秘密管理 |
| `RENDER_EXTERNAL_HOSTNAME` / `RENDER_INTERNAL_HOSTNAME` | Renderのホスト設定 |
| `DATABASE_URL` / `REDIS_URL` | PostgreSQL とキャッシュ／チャンネル層。必要な環境ごとに管理 |
| `CLOUDINARY_URL` | main のCloudinary連携。作業ツリーには `CLOUDINARY_CLOUD_NAME` / `CLOUDINARY_API_KEY` / `CLOUDINARY_API_SECRET` の個別設定方式あり |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` / `ADMIN_EMAIL` | メール送信と運営通知。使用環境で設定 |
| `BLOG_TRUSTED_PROXY_NETWORKS` | プロキシ信頼範囲。ネットワーク構成と照合 |
| `KYC_SUBMISSIONS_ENABLED` / `RECRUIT_SHARE_MEETING_DETAILS` / `PROFILE_COMPLETION_SPIRIT` | main の本人確認受付、集合情報共有、報酬の設定 |
| `RANDOM_CALL_ENABLED` / `RANDOM_CALL_PUBLIC` / `RANDOM_CALL_ALLOWED_ORIGINS` / `RANDOM_CALL_TEST_USER_IDS` | 通話の許可範囲と接続元。適用先の設定と照合 |
| `CLOUDFLARE_TURN_KEY_ID` / `CLOUDFLARE_TURN_API_TOKEN` | TURNを使用する場合の発行設定 |
| `LIVEKIT_ENABLED` / `LIVEKIT_URL` / `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` | ローカル開発中のLIVEプロバイダ。設定・ジョブ・監視は導入時に検証 |
| `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` | 設定参照あり。現行の決済利用・必要性は未確認 |

テストは合成データ・隔離DB／Redis／メディアを使用。本番は実データがあるため、接続環境と作業目的を別に扱う。


### 募集応募の修正（2026-12-15 JST）

応募修正のpushと環境反映は個別承認後。ステージング反映後は許可された架空のA/Bで応募POSTと募集主の応募者一覧を確認する。


### 募集の総合改善（2026-12-16 JST）

今回の変更はローカルまで。本番とステージングの稼働SHAは指示と一致。追加環境変数・依存ライブラリ・マイグレーションなし。


### 本番反映の事前確認（2026-12-16 JST）

本番Auto-DeployはOffを確認。GitHub mainとRender本番は基準SHA。本番候補は未push。配備条件と切り戻しは同梱RELEASE_PLAN.md。


## 募集検索 v1.0（2026-12-28）

実装基準SHA `bc80493b80b6405bad405e7e282e3a932d201ffa`。配備は別途承認。候補SHAを指定し、DBバックアップと0026・0027検証を行う。新列を使った後は、スキーマを維持したコード切り戻しを優先し、旧コードから新規投稿する場合の追加列のDB既定値も隔離環境で確認する。


## 募集検索 v1.0 最終レビュー対応

新データ作成後の旧コードへの開放状態での切り戻し不可。緊急時は外側で全サービスを保守状態にし、追加列を維持。本人確認限定を維持する安全版を検証してから開放する。


## 募集検索 v1.0 本番公開準備

承認前は配備不可。緊急時は保守候補を使い、旧Web/WSワーカーと別系統のジョブを停止・隔離してから通信を再開する。逆マイグレーションなし。


## 募集検索 v1.0 最終品質修正・ステージング準備

実装SHA `c4ccee217d28b96714057102294ef89f58d10f81`。本番・ステージングのAuto-DeployはOff。保守候補のHTTP 503は現行/_stage/healthと不整合。承認済みの別保守入口またはヘルス応答だけ分離した再承認候補が必要。旧ワーカーを排出し、逆マイグレーションなしで正常版に復帰する。


## 募集検索 v1.0 ステージング環境整備

Auto-Deploy Offを維持。入口を閉じ、旧HTTP/WS・ジョブを排出してから保守の稼働確認。DB列保持、復帰時は承認済みSHAと通常の起動設定へ戻す。詳細は共有資料。


## 募集検索v1.0 ステージング構築の状態

旧DBの必要性を確認できず変更保留。保守時は入口遮断と旧WS/ジョブ排出、DaphneのDB非依存起動が前提。


## 募集検索v1.0 ステージング稼働

Auto-Deploy Off。ステージングの正常起動は専用DB・設定モジュール・REDIS_URLなしを照合後にmigrate、Daphne。新規入口遮断と旧接続排出を確証できないため、実保守切替は見送った。


## 募集検索v1.0 最終動作検証

本番の現行SHAがmainより先行。現行本番の5コミットを保持した統合準備が必要。旧版への単純な切り戻しと逆マイグレーションを禁止。


## 募集検索v1.0 最終残件判断

開発候補から本番稼働先行5件を保持。ステージング用のRedis・保守差分を本番に混入しない。実環境で安全な遮断を確認できるまで保守切替なし。

## 2026-12-31 ブロック安全性 Phase 1

候補の単独配備に新規環境変数、静的資産更新、DB変更は不要。承認後に直前Liveと復旧候補を確定し、新旧ASGIワーカーの交代後に新規・既存DM接続の遮断を確認する。必要時は既存の本番設定で直前の正常SHAへ切り戻す。切り戻しは本修正前の認可に戻るため、発生した問題と再露出の影響を運営判断に含める。
