# 機能台帳

## 2026-12-27 16:33 JST　ステージング配備前の再確認

fix/spirit-prestage-nine ｜ 実装 0c1ed9fb840281c593cce8fcc4eaf2f39e461753

Feed・掲示板投稿、公開日記、対象の他者いいね・コメントは既存条件を適用。コメント自体へのいいね、保存、通報、DM、募集、マッチング、LIVE時間は専用付与なし。日記最大10、掲示板1、プロフィール初回50、称号500を継続。

以下は以前の記録。

## SPIRIT正式仕様　2026-12-23 18:26 JST　未配備

integration/spirit-formal ｜ 実装 c024785da7540cd0f8d8cb43858cb84b8673dcfc

正当な獲得は加算、通常のいいね取消は対応額を減算。他者退会・公開変更・一時非表示は維持。理由付き運営取消と誤取消復元は別権限。再表示・更新に付与なし。掲示板1回、日記10回、称号500を維持。

以下は従来の記録。矛盾する仕様は上記を優先する。

## 2026-12-23 13:31 JST　配備前検証（保留）

fix/spirit-audit-8 ｜ 検証基準 7fec8144ba92cd9a8cb26dbf9553554bcda32983

既定で投稿・他者コメントは投稿者へ各1。掲示板1回、日記10回まで。LIVE時間専用付与なし。通常会員の代理投稿とbulk_createで付与が異なる。運営AIは実経路未確認。

## SPIRIT 横断修正候補　2026-12-23 JST

fix/spirit-audit-8 ｜ 実装 e977382c187518db759a128badb8115442025d71 ｜ ローカル限定

掲示板は1人1回、日記は10回まで。有効な1回に1 SPIRIT。退会した人の反応は現存件数・人数から除き、残る人の確定分は保持。

以下は従来の記録・規則。

## 掲示板いいね表示の追補（2026-12-23）

掲示板は1投稿につき1人1件、取消可。本人の状態と全員の合計を分け、表示中15秒間隔・タブ復帰時に一覧と詳細を再取得する。日記は1人10回のまま。 実装 4307e576ba519b3e0ed802e9e96801f0c953fb13。

## SPIRIT 開発候補（2026-12-23 JST）

Feed・掲示板の新規投稿、他者からのコメントといいね、公開日記投稿と他者のいいねは標準各1。日記は1人10回。招待・募集・LIVE専用報酬なし。称号編集は残高500以上、5枠の有効パーツ限定。既存表示は維持。

実装コミット `0bef6fcaf3d3f61ba3421afacb92ba8d4fa916c6`。以下の過去記録とは基準が異なる。

## 共通テーマ修正候補

2026-12-20 17:07 JST ・ローカル実装 8803cc7b5810039e224139647aae4ea7757d59ce

上下バー、ブラウザ色、作成シートを同じページ背景に追従させる。

## 実機承認・配色と募集チャット

2026-12-20 12:33 JST ・実装 9d99e52af424cd544199928388ee11513f88148b

Headerは既存ロゴ・募集管理・通知・マイページ。Footerはみんなの日記、メッセージボックス、ユーザー一覧、＋、掲示板、Feed、LIVE一覧の順。＋のFeed投稿・日記作成を有効、ランダム通話とLIVE開始は準備中。 募集チャットは保存済みID単位で描画。

## Header・Footer 最終レビュー

2026-12-20 08:39 JST ・実装 ba1a3b8872b2a73f49453f1223e76da6bd4c4431

通知バッジの一部がない画面でも残りの通知を更新する。LIVE接続は配信中の部屋だけ許可し、保護された部屋では配信者以外に入室済みセッションが必要。

## 共通ナビ Phase 2

2026-12-20 08:22 JST ・実装 192b2e39f351ad3183974c8e365f8bfd0a21250c

日記、メール、ユーザー、作成、掲示板、Feed、LIVE。作成内のFeed投稿と日記作成は有効、ランダム通話とLIVE配信開始は準備中。未読と選択状態を維持。

## 共通ナビ（隔離作業）

2026-12-20 07:59 JST ・実装 0c97224cdb3ee0e0eaf373cc1307916eb333db1d

6等分フッター、詳細画面の選択表示、本人DM件数（0非表示・100以上99+）、ヘッダーの投稿・募集・通知、未ログイン時のログイン導線。

## 2026-12-15 募集統合検証

最小募集、認可、本人確認不要の募集・応募を維持。合成動画のステージング投稿のみ統合。

## 2026-12-14 募集レビュー追加修正

募集編集で条件や写真を保存できなかったときは、直前の入力を再表示して再試行できる。旧写真は保持し、新しい写真だけ再選択を案内する。写真選択欄で、住所・看板・目印など写り込みに関する注意を表示する。

## 2026-12-14 募集作成レビュー候補

募集作成がタイトルとカテゴリーから可能。写真・日時・地域は任意。人数は主催者を除く1〜100人で空欄時は2人。写真、公開プレビュー、下書き、地図手入力を維持。必須プロフィール条件は一覧と詳細でも適用する。

確認日時 2026-12-12 16:21 JST。GitHub `main` `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`。ローカル `security/p0-fixes` `3ae6c9914f8be893d3883f60359c83accae66707` と作業ツリーは別基準。

基準は GitHub main。表の「実装済み」はコード上の入口と処理の確認。「開発中」は作業ツリーにある追加差分。既定ブランチの各アプリのテスト実行は [TESTING.md](TESTING.md) を参照。各機能の実ブラウザー試験、現時点の本番反映、外部サービス連携試験は未確認。12月10日の過去の本番疎通範囲は [DEPLOYMENT.md](DEPLOYMENT.md)。モデル・ルートの一覧は [DATABASE.md](DATABASE.md)・[API_REFERENCE.md](API_REFERENCE.md)。

| 機能 | コード・範囲 | 状態と確認事項 |
| --- | --- | --- |
| 登録・ログイン・退会・パスワード | accounts の View/Form、CustomUser、/accounts/、Django auth | 実装済み。無効アカウント・退会の既存データとの整合、復旧メールを確認 |
| メール認証 | accounts の signup/activate、CustomUser、SMTP | 実装済み。送達・期限・トークン再使用を確認。ログインと連動 |
| 本人・年齢確認 | accounts KYCSubmission / VerificationLog、/accounts/kyc/ と運営審査 | main に実装済み。環境フラグがあり受付稼働は未確認。審査証跡・期限削除・AgeDocument は作業ツリーで開発中。書類の保管・閲覧権限が要検証 |
| マイページ・プロフィール・公開範囲 | accounts/profile系・templates/accounts、Profile・ProfileTag、/accounts/mypage/ と users/ | main に実装済み。公開範囲と探索カードを更新。作業ツリーにも編集・公開条件の変更。DM・募集・マッチへの波及を確認 |
| プロフィール達成率・報酬 | accounts/profile_progress 系、ProfileCompletionGrant、アカウントのマイページ | main にコードあり。作業ツリーに集計・報酬処理の変更。重複付与と欠落項目を確認 |
| ユーザー検索・タグ・職種 | accounts のユーザー一覧・タグ画面・カタログ、Tag/Job系 | 実装済み。非公開項目と検索条件の組み合わせ、既存選択肢の移行を確認 |
| Feed・投稿・コメント・保存・反応 | videos views/静的資材、PostVideo系、/feed/・/videos/ | 実装済み。JSコメント試験1件失敗。投稿ポリシー、公開状態、保存・SPIRIT連動を確認 |
| 掲示板・コメント・投稿保存 | blog views/forms/validators、Post・Comment・PostLike・SavedPost、/blog/ | 実装済み。掲示板系ブランチは main 到達済み。一時制限・投稿際のURLと画像扱い、既存投稿表示に注意 |
| 非公開コレクション | blog の private_*、PrivatePost / PrivateImage / PrivateVideo、/blog/ | main と collection に実装済み。本人限定のメディア取得・公開切替の試験が必要 |
| 募集・待機・参加・集合・チャット | videos/recruit_*、Recruit・RecruitParticipant・RecruitWaitlist・RecruitChat*、/videos/recruit/、WS | main に実装済み。Phase 5由来。作業ツリーに並行整理あり。集合場所の開示、応募・承認、通知、ブロックの整合性を確認 |
| 位置・距離・地図 | locations views/utils、UserLocation、/locations/ と募集位置UI | 距離・募集検索の入口を確認。Google Mapsの実通信・プロバイダ設定は未確認。位置の公開条件と精度を確認 |
| LIKE・相互マッチ | accounts views、UserLike・Match、/accounts/like/・matches/ | 実装済み。作業ツリーに対象条件・表示差分。相互成立とDMの認可を確認 |
| 足跡 | accounts の詳細と footprints、Footprint | 実装済み。閲覧者・訪問先の表示条件と重複集計を確認 |
| DM | user_messages views/consumers、Message、/user_messages/、WS | 実装済み。作業ツリーにアクセス制御差分。相手との関係・停止ユーザー・既読を HTTP/WS 双方で検証 |
| ランダム通話 | random_call views/consumers/config/turn、CallSession / CallPreference / CallReport、/random-call/、WS | main に実装済み、公開条件は環境依存。作業ツリーで選好と安全対策を並行変更。参加者限定・TURN・再接続は未確認 |
| LIVE配信 | videochat views/consumers、VideoRoom・JoinRequest・RoomParticipant、/videochat/、WS | main にルーム・視聴・参加を実装済み。共同操作とLiveKitはローカル開発中。権限・切断・ジョブ再試行要検証 |
| 通知・お知らせ | notifications、accounts/consumers、diary のお知らせ、Notification / SiteNotice、/notifications/ と WS | 実装済み。未読反映、リンク先アクセス、募集・マッチ連動を確認 |
| SPIRIT・称号 | accounts のユーザー・称号・達成報酬、Feed LIKE、通話報酬、マイページ | 実装済み。付与の原子性・重複、残高と表示の整合を確認 |
| 広告・収益化 | advertisements、Advertisement、管理画面とテンプレート、EXTERNAL_ADS設定 | 広告表示コードあり。配信の稼働・収益化・決済は未確認 |
| 通報・ブロック | blog Report/CommentReport、videos RecruitReport/RecruitBlock、random_call CallReport、該当画面の操作 | 機能別に実装済み。アプリ共通のブロック効力と対応状況は未確認。通報閲覧・通知と疎通を検証 |
| 運営機能 | 各 admin.py、Django /admin/、本人確認・通報・ユーザー・広告 | 実装済み。スタッフ権限の実割当は未確認 |
| 自動処理・定期実行 | 各 management/commands、障害メール、募集リマインダー | コマンドの存在を確認。Render cron等の実行設定は未確認。LiveKit outbox・審査書類削除は作業ツリー |
| SNS共有・外部埋め込み | videos の recruit_share、blog の動画埋め込み・検証 | ブラウザー共有・外部動画の入口を実装済み。SNSログイン・自動投稿は未確認。共有情報の公開条件に注意 |
| 日記・お知らせ・サイト導線 | diary Page・LikeRecord、/diary/、サイトお知らせ、問い合わせ・規約・robots/sitemap | 実装済み。公開範囲、匿名・会員の反応、問い合わせメールを確認 |
| PWA・ネイティブ | static/manifest.json、templates/service-worker.js、共通テンプレート | PWA資材あり。端末試験・ネイティブ配布は未確認 |
| 障害応答・通知 | myproject error_views / error_notifications / middleware | main に400/403/404/500応答と診断の実装あり。過去404の配備記録あり。実障害に対する通知到達は未確認 |

個別のコミット系統は [BRANCHES.md](BRANCHES.md)。各機能の旧ブランチでの完全な同等性は未確認。対照は対象の SHA を指定し、該当アプリのモデル・URL・テストを比較する。

## ブランチ別の追加機能のコード確認

代表的なモデル宣言・ルートの有無。— は記載した指標を確認できない状態。同じ宣言があっても仕様・動作・配備は個別に確認する。ローカルの既存先端は [BRANCHES.md](BRANCHES.md) のSHAに対応する。

| ブランチまたはSHA | 掲示板非公開コレクション | 募集待機 | プロフィール報酬 | 通話選好 | 審査書類分離 | LIVE LiveKit連携 | 独立障害画面 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `codex/spirytus-500-diagnostics` | あり | あり | あり | あり | — | — | — |
| `codex/spirytus-blog-collection` | あり | あり | — | — | — | — | — |
| `codex/spirytus-blog-release` | — | — | — | — | — | — | — |
| `codex/spirytus-dec06-hotfix` | あり | あり | あり | あり | — | — | — |
| `codex/spirytus-dec06-image-url` | あり | あり | あり | あり | — | — | — |
| `codex/spirytus-dec06-staging-media` | あり | あり | あり | あり | — | — | — |
| `codex/spirytus-isolate-error-pages` | あり | あり | あり | あり | — | — | あり |
| `codex/spirytus-pwa-install-prompt` | あり | あり | あり | あり | — | — | — |
| `main` | あり | あり | あり | あり | — | — | あり |
| `release/feed-recruit-phase5` | — | あり | — | — | — | — | — |
| `00a9072` | — | — | — | — | — | — | — |
| `3ae6c99` | — | — | — | — | — | — | — |
| `作業ツリー` | — | あり | あり | あり | あり | あり | — |


### 募集応募の修正（2026-12-15 JST）

募集対象が指定されていない場合、プロフィール任意項目や本人確認の未設定のみを理由に応募を拒否しない。


### 募集の総合改善（2026-12-16 JST）

Feedのカテゴリー切替、残り枠、応募締切、募集主の応募管理、通知から管理またはチャットへの導線、募集チャットの参加者表示を改善。
