# ChatGPT と Codex の引き継ぎ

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


## 募集検索 v1.0（2026-12-28）

実装基準SHA `bc80493b80b6405bad405e7e282e3a932d201ffa`。Feedの mode=recruits を募集カード画面の入口とする。公開の検索条件をGETに保持し、検索基盤は videos/recruit_search.py にある。合意済みの追補に従い距離検索は提供保留。


## 募集検索 v1.0 最終レビュー対応

募集のみからカテゴリーチップ、地域・日時・対象条件、詳細ダイアログを利用できる。地域指定、保存済み、おすすめの既存検索導線を維持。


## 募集検索 v1.0 本番公開準備

最終実装の起点92edc36b6bb2ddc1d4194a448f8b9f4699525533。階層検索、個人検索履歴、限定募集の資格喪失対策を隔離実装。


## 募集検索 v1.0 最終品質修正・ステージング準備

実装SHA `c4ccee217d28b96714057102294ef89f58d10f81`。最新優先の状態。本レビューで基本検索・本人確認資格の実装が承認された。品質修正後のステージング配備は未承認。詳細はDEPLOYMENTと共有ZIP。


## 募集検索 v1.0 ステージング環境整備

募集検索の品質承認済み。ステージングDB停止、Redis接続先未確認。保守候補はDBに依存しない起動設定とセットでレビューする。


## 募集検索v1.0 ステージング構築の状態

ステージング配備承認は条件付き。旧無料DBは停止・読取不可で既存データの要否は未確定。別候補のRedis遮断は隔離試験済み。


## 募集検索v1.0 ステージング稼働

募集検索v1.0のステージング配備成功。架空ユーザーの応募試験は既存プロフィール画像要件で停止し、回避せず隔離結果と分けた。


## 募集検索v1.0 最終動作検証

本番反映保留。390pxの階層検索は実ステージングで確認済み。プロフィール画像と実応募・決裁、資格変更は保留。


## 募集検索v1.0 最終残件判断

本番反映保留。検証プロフィール画像の正規保存・配信経路をステージングで確認できず。実応募・承認・取消・資格失効復旧は未完了。

## 2026-12-31 ブロック安全性 Phase 1

Phase 1 の実装コミットは `299cf7601e43f6daac074880a3f3e2674cd80944`。基準の GitHub main と Render Live は `0373ddc73b8f559b66367ea03c54f60c76dcc0b4`。UI共通化は独立して承認待ち。ローカルの合成検証と本番反映を区別すること。Phase 2 と解除時の追加仕様は [設計案](BLOCK_PHASE2_DESIGN.md) を参照。
