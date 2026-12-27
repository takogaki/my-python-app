# ChatGPT と Codex の引き継ぎ

## 2026-12-27 16:33 JST　ステージング配備前の再確認

fix/spirit-prestage-nine ｜ 実装 0c1ed9fb840281c593cce8fcc4eaf2f39e461753

9項目の事前確認を実施。実際の運営AI実行元は未特定。専用Redis分離、通話停止、募集画像の対象判定を維持。ステージングのLiveと設定ブランチは異なる。起動前にDEPLOYMENTを確認。

以下は以前の記録。

## SPIRIT正式仕様　2026-12-23 18:26 JST　未配備

integration/spirit-formal ｜ 実装 c024785da7540cd0f8d8cb43858cb84b8673dcfc

日記本番版の4競合を隔離統合。正式仕様を実装し合成DB移行・復旧を確認。本番は認可済み内部から読取照合済み。運営AIの実経路、独立レビュー、ステージング、実機は未確認。以下の同日13時以前の記録は当時の判定。

以下は従来の記録。矛盾する仕様は上記を優先する。

## 2026-12-23 13:31 JST　配備前検証（保留）

fix/spirit-audit-8 ｜ 検証基準 7fec8144ba92cd9a8cb26dbf9553554bcda32983

本番反映保留。外部接続制限で本番DB照合不能。運営AI実経路、再表示仕様、日記4ファイルの競合解決が残る。合成DBの成功から本番残高の一致は判断できない。

## SPIRIT 横断修正候補　2026-12-23 JST

fix/spirit-audit-8 ｜ 実装 e977382c187518db759a128badb8115442025d71 ｜ ローカル限定

監査起点 cc1643b1ac8848cc7ecdcb02dc5a564ee1460cda。日記の本番版を取り込み、退会時の残高保全と日次枠を修正。TESTINGとDEPLOYMENTを確認後、再表示時の扱いを運営と確認する。

以下は従来の記録・規則。

## SPIRIT 開発候補（2026-12-23 JST）

独立クローン。accounts/rewards.py と accounts/spirit.py が入口。非公開投稿・AI・返信先・非表示復帰の方針、Render稼働SHA、実データ影響は未確認。公開前に再照合する。

実装コミット `0bef6fcaf3d3f61ba3421afacb92ba8d4fa916c6`。以下の過去記録とは基準が異なる。

## 共通テーマ修正候補

2026-12-20 17:07 JST ・ローカル実装 8803cc7b5810039e224139647aae4ea7757d59ce

2026-12-20 12:44:54 JST に 536055808fd8497800b3e53b38df5e01eb055bff が本番Live。GitHub main は 1f827dc10b2d4f8bf82f339a8556d1d594b4c3e0 で同じツリー。後続の fix/global-adaptive-theme はローカルのみ。 本番配備の承認範囲は前版まで。

## 実機承認・配色と募集チャット

2026-12-20 12:33 JST ・実装 9d99e52af424cd544199928388ee11513f88148b

integration/header-footer-production の起点 34fe27b33a79426145690a22f2876cb58fb47377。GitHub main とRender本番は d4402b1563c63a2a934de34075809882a772c6b1。ステージングLiveは 3d911a28e79b6ad8be40b384b9685213be7f659d。両候補はローカルのみ。 運営責任者が従来の実機デザインと操作性を承認。個別試験の全合格や追加配色の実機承認を意味しない。大規模変更には再承認が必要。 本番にはintegration/header-footer-productionだけを使う。実機一時環境は停止済み。

## Header・Footer 最終レビュー

2026-12-20 08:39 JST ・実装 ba1a3b8872b2a73f49453f1223e76da6bd4c4431

通知は static/spirytus/js/notification.js、公開制限は myproject/preview.py と videochat/consumers.py。欠落バッジ以外の更新と入室認証を確認。TESTINGの隔離試験後、実機・配備先の検証が残る。ステージング稼働SHAに注意。

## 共通ナビ Phase 2

2026-12-20 08:22 JST ・実装 192b2e39f351ad3183974c8e365f8bfd0a21250c

templates/base/navigation.html と user_messages/templatetags/navigation.py が入口。作成から投稿と日記へ遷移し、LIVEは公開準備中を表示。既存通知・権限を継承。TESTINGの再現手順、KNOWN_ISSUESの実機確認を参照。

## 共通ナビ（隔離作業）

2026-12-20 07:59 JST ・実装 0c97224cdb3ee0e0eaf373cc1307916eb333db1d

入口は templates/base/diary_base.html。ログイン済みでメールを開き、DM詳細を既読にして別タブのバッジ消去を確認する。既存Channelsと未読APIに依存。TESTINGの隔離試験後、実機・Redis環境での追試が必要。

## 2026-12-15 募集統合検証

統合検証ブランチは codex/recruit-staging-integration。ステージングLiveから開始し、統合アプリSHAは 28de60cb6da5d98670bdde74553e2dffb03cd3ea。同時投稿・編集障害・メディア保護を隔離検証済み。計画と承認条件はDEPLOYMENTを参照。

## 2026-12-14 募集レビュー追加修正

募集レビュー追加修正の基準 `1bb98732a1ecc8bf2ee242a942b600e2ff57730a`、アプリ差分 `583288fdfdad15aa430e3cefa9e1f1dc858a3eb4`、ブランチ `codex/recruit-create-stability`。編集POSTの503、既存画像の保持、新画像の条件付き回収、通知とRenderログの照合を隔離検証済み。ステージング用メディア差分との競合はBRANCHESを参照。候補は未push・未配備。

## 2026-12-14 募集作成レビュー候補

募集のレビュー候補は `codex/recruit-create-stability` のアプリ差分 `75fb2faa06043db4b9c0b87d873f8d805e771c67`。基準はGitHub main `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`。入口は `/videos/recruit/create/`。有効な最小入力はカテゴリーとタイトル。400・429・503の再表示、本人確認状態に依存しない応募、必須条件のFeed・近隣・詳細・共有制御を確認する。実障害の例外は未特定。隔離試験はTESTING、配備状態はDEPLOYMENTを参照。

確認日時 2026-12-12 16:21 JST。GitHub `main` `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`。ローカル `security/p0-fixes` `3ae6c9914f8be893d3883f60359c83accae66707` と作業ツリーは別基準。

SPIRYTUSは、Feed、掲示板、募集、プロフィール、DM、通話・LIVEを提供するDjangoサービス。用途・実装の根拠はGitHubの対象ブランチと完全なSHA。管理文書の作成時点の確認済み情報と、最新取得結果を照合してから設計・修正指示を作成する。

## 現況

- GitHub main の最新変更は、ユーザー探索カードの動きと公開自己紹介の表示。12月10日のRender Liveの記録は [DEPLOYMENT.md](DEPLOYMENT.md)。現在稼働中のブランチとSHAは未確認。
- 現在のローカル開発は `security/p0-fixes` の未コミット差分が中心。本人確認書類、プロフィール、募集、ランダム通話、LIVE・LiveKit、DM等が含まれる。別ワークツリーの掲示板コレクションにもステージング作業がある。
- Django隔離試験は成功195・スキップ14。FeedのJS試験は `focusPost` で失敗。旧鍵類の失効確認と、現稼働SHAの確認を優先。次の作業は [ROADMAP.md](ROADMAP.md)。
- `accounts/models.py` やプロフィール公開範囲はマッチ・募集・DMに影響。 `videos/views.py` と募集関連モジュールは Feed・参加・集合情報・チャットへ影響。 `myproject/settings.py` と ASGI は全アプリと外部サービスに影響。本人確認書類・非公開メディア、通報、位置は特に権限を確認する。

## 引き継ぎ方法

1. GitHubへの閲覧権限があるChatGPT環境で、対象refと完全SHA、最新のこのファイルを取得する。既定ブランチ以外の調査では、対象refの取得可否とSHAを明示する。
2. 直接参照できない場合、Codexが [BRANCHES.md](BRANCHES.md) と [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) を基に、日時・起点・先端・差分の機能要約・対象パス・試験・残作業を共有する。未コミット・未push・stash・Render画面の状態も同様に要約する。共有前に秘密値・ユーザー識別子・非公開データ・機密ログを除く。
3. ChatGPTからCodexへの指示に、対象SHA、入口、期待動作、既存制約、影響範囲、受入テスト、更新対象文書を含める。作業後、Codexが差分・試験結果・未確認事項を同じ形式で返し、運営責任者が採否と配備を決める。

## 文書索引

- [開発ルール](../AGENTS.md) · [概要](PROJECT_OVERVIEW.md) · [構成](ARCHITECTURE.md)
- [全ブランチ](BRANCHES.md) · [機能台帳](FEATURES.md) · [開発状況](DEVELOPMENT_STATUS.md)
- [DB設計](DATABASE.md) · [APIとURL](API_REFERENCE.md) · [変更履歴](CHANGELOG.md)
- [ロードマップ](ROADMAP.md) · [既知の問題](KNOWN_ISSUES.md) · [セキュリティ](SECURITY.md)
- [配備](DEPLOYMENT.md) · [テスト](TESTING.md)

禁止事項はAGENTSに従う。既存の作業を保全し、機密情報の共有、承認のない配備・履歴操作は行わない。


### 募集応募の修正（2026-12-15 JST）

応募POSTの403を再現した。修正コードは a4b9de4270ddbd4e671f1cd8699aa37af014355d。ステージング稼働は確認時点で 9030c8ddc0fdbbcfec57b67e359c442762933470。


### 募集の総合改善（2026-12-16 JST）

ステージング基準 d044f7166db89837e822fd164ec33a48c55a039c。アプリ完了 d42ca2ef764c06c145e5f47406b850b575072b67。ローカル検証済み。反映は別途承認。


### 本番反映の事前確認（2026-12-16 JST）

本番反映の条件付き承認を受け、選択統合をローカルで準備。本番とステージングの接続先の実照合およびCloudinary旧資産の確認が残る。
