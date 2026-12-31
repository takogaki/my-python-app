# テスト方法と実施結果

## 共通テーマ修正候補

2026-12-20 17:07 JST ・ローカル実装 8803cc7b5810039e224139647aae4ea7757d59ce

隔離PostgreSQL・Redisで本番基準231+23+11=265、ステージング基準234+23+11=268件成功、失敗・スキップ0。中間版のChrome単色・動的配色試験40件成功。既存のテンプレート2件は単体レンダリング不能で外枠のみ測定。詳細は引き継ぎ資料THEME_AUDIT.md。

## 実機承認・配色と募集チャット

2026-12-20 12:33 JST ・実装 9d99e52af424cd544199928388ee11513f88148b

専用PostgreSQL 18.7・Redis 8.6.1の一時Unixソケット、Python 3.12.4、Django 5.2.19、Node 24.21.0。各ソケットはRECRUIT_TEST_PG_SOCKET、RECRUIT_TEST_REDIS_SOCKET、RANDOM_CALL_TEST_PG_SOCKET、RANDOM_CALL_TEST_REDIS_SOCKETで指定。実環境設定を引き継がない。
- python manage.py test user_messages videos accounts blog myproject diary --settings=myproject.recruit_test_settings で229成功
- python manage.py test random_call --settings=random_call.test_settings で23成功
- node --test user_messages/tests_js/*.cjs videos/tests_js/*.cjs で11成功（追加3）。総計263成功、失敗0、スキップ0。
- Chromeで320/375/390/430/768/1280、横844pxを試験。白黒赤青緑紫と任意色、透明・画像・グラデーションの代替色、戻る、再読込、バッジ、シート、主要色4.5対1以上を確認。DMと募集送信ボタンは高さ760/460で確認。
- 別枠の一時SQLiteとメモリチャネル、127.0.0.1限定HTTPSで架空2人のWSS、両側表示・連送・履歴・DB保存、投稿、日記、DM既読同期を確認。画像なしでの初回入室はプロフィール編集へ誘導されたため、入室後に試験画像を外して既定画像の送信を確認。

## Header・Footer 最終レビュー

2026-12-20 08:39 JST ・実装 ba1a3b8872b2a73f49453f1223e76da6bd4c4431

Phase 2記載の専用PostgreSQL 18.7・Redisソケット環境で実施。
- python manage.py test user_messages videos accounts blog myproject diary --settings=myproject.recruit_test_settings （226成功）
- python manage.py test random_call --settings=random_call.test_settings （23成功）
- node --test user_messages/tests_js/notification.test.cjs （6成功、Node 24.21.0）

失敗・スキップ0。独立した2接続と第三者の通知分離、公開制限、LIVE入室、JSの欠落・通信失敗・履歴復帰を検証。実機試験とは別。

## 共通ナビ Phase 2

2026-12-20 08:22 JST ・実装 192b2e39f351ad3183974c8e365f8bfd0a21250c

隔離PostgreSQL 18.7（専用Unixソケット、55481）とRedis（専用Unixソケット）を起動。RECRUIT_TEST_PG_SOCKET と RANDOM_CALL_TEST_PG_SOCKET にディレクトリ、RECRUIT_TEST_REDIS_SOCKET と RANDOM_CALL_TEST_REDIS_SOCKET にRedisソケットを設定。
- python manage.py test user_messages videos accounts blog myproject diary --settings=myproject.recruit_test_settings（222成功）
- python manage.py test random_call --settings=random_call.test_settings（23成功）

前回の行ロック・Redis依存によるスキップを再試験。Chromeは架空データと模擬通知で320、375、390、430、768、1280、844横向き、DMと募集チャットは390幅で高さ760→460。

## 共通ナビ（隔離作業）

2026-12-20 07:59 JST ・実装 0c97224cdb3ee0e0eaf373cc1307916eb333db1d

python manage.py test user_messages videos accounts blog myproject --settings=myproject.recruit_test_settings （220件、成功210、skip 10）。python manage.py test random_call --settings=random_call.test_settings （23件、成功17、skip 6）。SQLite・メモリ層。Chromeの架空メール画面で320/375/390/430/768/1280/844横向き、モーダル、入力時縮小、模擬通知とApp Badgeを検証。実機と実ネットワークは未確認。

## 2026-12-15 募集統合検証

隔離PostgreSQL 18.7・Redisで228件成功、失敗・スキップ0。node --test videos/tests_js/*.cjs は2件成功。makemigrations --check --dry-run は変更なし。障害は注入、一部は実コミットに例外を重ねて再現。実機、実サービス未検証。

## 2026-12-14 募集レビュー追加修正

隔離PostgreSQL・Redisで222件成功、失敗0、スキップ0。Django標準のマイグレーション差分確認とJavaScript 2件も成功。二重タップはJavaScriptイベント模擬、通信切断後は同じトークンの再送で模擬した。実機・実Cloudinary・位置情報拒否・実運用SMTP・実際の回線切断は未検証。

## 2026-12-14 募集作成レビュー候補

試験の入口は `python manage.py test --settings=myproject.recruit_test_settings`、`node --test videos/tests_js/*.cjs`、`python manage.py makemigrations --check --dry-run --settings=myproject.recruit_test_settings`。Chrome 390/360/1280pxで横はみ出しを確認し、隔離SQLite上でカテゴリーとタイトルからの公開を確認。隔離PostgreSQL 18.7・RedisでDjango 215件すべて成功・スキップ0。隔離SQLiteは215件中201件成功・14件スキップ。JavaScript 1件成功、マイグレーション差分なし。iOS Safari・Android実機、位置情報拒否の実ブラウザー操作、実Cloudinaryは未確認。

確認日時 2026-12-12 16:21 JST。GitHub `main` `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`。ローカル `security/p0-fixes` `3ae6c9914f8be893d3883f60359c83accae66707` と作業ツリーは別基準。

一時ディレクトリに GitHub main のアーカイブを展開し、既存Python環境の Django 5.2.19 を利用。実行環境から通常の環境変数を除外し、`myproject.recruit_test_settings` のインメモリSQLite、キャッシュ、チャンネル層を使用した。

| コマンド | 結果 |
| --- | --- |
| `python manage.py test accounts blog videos diary locations notifications user_messages random_call videochat advertisements myproject --settings=myproject.recruit_test_settings --noinput` | 209件検出、195件成功・14件スキップ、失敗0。Django system check 指摘なし |
| `node --test videos/tests_js/feed_comments.test.cjs` | 1件失敗。テスト側89行目の読み込みで `focusPost` 参照時に TypeError |

上記はmainの試験結果。ローカルの既存作業や他ブランチの機能試験、本番疎通には適用しない。スキップ条件の例は PostgreSQL 行ロックと隔離 Redis。PostgreSQL・Redis・ブラウザー等の構成はそれぞれ別途実行し、適用した設定・サービスの種類、テスト件数・スキップ理由、失敗内容、基準SHAを記録する。募集向け隔離設定、ランダム通話専用設定、リリースステージング設定はリポジトリの各 settings モジュールを参照。試験で実SMTP・実ストレージ・本番DBに接続しない。


### 募集応募の修正（2026-12-15 JST）

隔離PostgreSQL・RedisのDjangoテスト230件成功、失敗・スキップ各0。JavaScriptテスト2件成功。390×844pxのChromeで応募完了を確認。実端末は未確認。


### 募集の総合改善（2026-12-16 JST）

隔離PostgreSQL・Redisで233件成功。JavaScriptは2件成功。隔離Chromiumで7画面を5幅で確認。実端末、実SMTP、実Cloudinaryは未検証。


### 本番反映の事前確認（2026-12-16 JST）

本番候補を隔離PostgreSQL・Redisで検証。実配備後検証は本番が未反映のため対象外。試験条件と件数は同梱CODE_CHANGES.md。


## 募集検索 v1.0（2026-12-28）

実装基準SHA `bc80493b80b6405bad405e7e282e3a932d201ffa`。ローカルの隔離PostgreSQL 18.7・Redisで346件（成功341、失敗0、スキップ5）。SQLiteの新規回帰6件とNode.jsの既存18件成功。Chromeの静的画面確認は架空データと外部通信遮断、JavaScript無効で360/390/430/768/1280px。


## 募集検索 v1.0 最終レビュー対応

隔離PostgreSQL・Redisの全350件成功、スキップ0。SQLite募集100件（先行実行、93成功・7スキップ）、最終検索10件成功、既存JavaScript18件成功。Chrome JS有効のライト・ダーク各5幅で横はみ出しなし。


## 募集検索 v1.0 本番公開準備

隔離PostgreSQL/Redisの354件成功。SQLiteは105件中98成功・7スキップ（行ロック依存）。既存JS18件成功。保守候補へのHTTP・WS遮断と復帰を架空データで確認。


## 募集検索 v1.0 最終品質修正・ステージング準備

実装SHA `c4ccee217d28b96714057102294ef89f58d10f81`。隔離PostgreSQL・Redisで355件成功、スキップ0。JS18件成功。Chrome5幅のライト・ダーク、390/1280pxの検索・戻る・モーダル、390pxの独自背景を検証。実機・実環境は未実施。


## 募集検索 v1.0 ステージング環境整備

独立保守unittest 4件成功。隔離PostgreSQL・Redisで0026・0027適用、架空募集と承認・通知保持、保守時遮断、復帰後の失効認可を確認。Render未検証。


## 募集検索v1.0 ステージング構築の状態

架空の継承REDIS_URLがあってもステージング専用設定で直接接続先が無効であることをローカルで確認。Render検証と隔離試験は区別。


## 募集検索v1.0 ステージング稼働

実Renderで0026・0027、ヘルス・入口認証・架空データ・キーワード検索、Djangoログインを確認。隔離356件・JS18件・保守4件は前回の同候補の結果。


## 募集検索v1.0 最終動作検証

390×844・ライトで階層検索と絞り込み表示を確認。ダーク・実機・応募等は未実施で、前回の隔離結果と区別。


## 募集検索v1.0 最終残件判断

検索の既存成功ケースは再実行せず。ライト390pxは前回証跡。ダークは前回隔離のみ。実応募・承認・取消・資格回復・保守切替は未実施。

## 2026-12-31 ブロック安全性 Phase 1

隔離PostgreSQL 18.7、Redis 8.6.1、Django ASGI、ローカルメールバックエンドでPhase 1 とUI合成候補を検証。各Django 363件、Node.js 18件成功。ブロック確定を待つHTTP送信とASGI通知配信、既存ソケット、待機通知とメール、双方向、解除、第三者、履歴とSPIRITを確認。本番、外部SMTP、実機メディアは未確認。
