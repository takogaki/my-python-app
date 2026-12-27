# システム構成

## 2026-12-27 16:33 JST　ステージング配備前の再確認

fix/spirit-prestage-nine ｜ 実装 0c1ed9fb840281c593cce8fcc4eaf2f39e461753

RewardSourceの標準Managerで一括作成もトランザクション内の個別saveに統一。PostgreSQLでは報酬操作に共有、退会時の削除対象収集前に排他のトランザクション助言ロックを使用。実行者の行ロックをFOR NO KEY UPDATEにし外部キー参照と両立。

以下は以前の記録。

## SPIRIT正式仕様　2026-12-23 18:26 JST　未配備

integration/spirit-formal ｜ 実装 c024785da7540cd0f8d8cb43858cb84b8673dcfc

accounts/moderation.py が元記録をロックし、受取人・全額・直前操作・UUIDを照合。SpiritAdjustmentの符号付き差分を共通内訳に合算。通話や投稿の上限は元付与を基準とする。

以下は従来の記録。矛盾する仕様は上記を優先する。

## 2026-12-23 13:31 JST　配備前検証（保留）

fix/spirit-audit-8 ｜ 検証基準 7fec8144ba92cd9a8cb26dbf9553554bcda32983

提案のみ。公開範囲、運営表示制限、付与の取消を独立管理。原取引ごとに理由・責任者・操作キーを記録し、誤取消は対応する逆仕訳を一度だけ相殺する。

## SPIRIT 横断修正候補　2026-12-23 JST

fix/spirit-audit-8 ｜ 実装 e977382c187518db759a128badb8115442025d71 ｜ ローカル限定

SpiritRuleで単価・上限を解決。反応保存時に対象をロックして再確認し、退会による削除を通常取消と区別。通話の確定付与をセッションから分離。

以下は従来の記録・規則。

## SPIRIT 開発候補（2026-12-23 JST）

RewardSource.save と同期シグナルを同一トランザクションで処理。SpiritEntryの符号付き合計に旧いいね・CallSpiritGrant・ProfileCompletionGrantを各1回加える。取消は元行を残して逆符号の行を作成。bulk_create / update はシグナルを通らないため報酬対象の通常書込に使用しない。

実装コミット `0bef6fcaf3d3f61ba3421afacb92ba8d4fa916c6`。以下の過去記録とは基準が異なる。

## 共通テーマ修正候補

2026-12-20 17:07 JST ・ローカル実装 8803cc7b5810039e224139647aae4ea7757d59ce

共通mainの先頭で色を判定し、HTML・Body・main・適格な画面枠を合成する。詳しくはTHEME_SYSTEM.md。

## 実機承認・配色と募集チャット

2026-12-20 12:33 JST ・実装 9d99e52af424cd544199928388ee11513f88148b

base/theme.html でページの色を解決し共通CSSへ継承。詳細はTHEME_SYSTEM.md。募集チャットの画像は受信イベントから共通生成。

## Header・Footer 最終レビュー

2026-12-20 08:39 JST ・実装 ba1a3b8872b2a73f49453f1223e76da6bd4c4431

notification.js はDOM要素ごとに件数を検証。pagehideで通信とタイマーを破棄し、履歴復帰で再開。LIVEはASGIの公開制限を通過後、消費側でDBとセッションを確認してからグループへ参加。

## 共通ナビ Phase 2

2026-12-20 08:22 JST ・実装 192b2e39f351ad3183974c8e365f8bfd0a21250c

ITEMS は閲覧6件と作成ボタン、ACTIONS は4カードの表示内容とルートを定義。creation.js がネイティブ dialog の開閉・フォーカス復帰を制御。共通CSSで7等分。

## 共通ナビ（隔離作業）

2026-12-20 07:59 JST ・実装 0c97224cdb3ee0e0eaf373cc1307916eb333db1d

diary_base から topbar と navigation を include。navigation_items が resolver_match を判定。通知Socketは共通JSで管理し、HTTPでのDM変更もDB確定後に本人グループへ通知する。

## 2026-12-15 募集統合検証

専用ステージング設定でだけFeedの動画保存を有効化し、形式検査は保存前。募集のエラー描画もDBに失敗した場合はリクエストコンテキストを使わない503を返す。

## 2026-12-14 募集レビュー追加修正

作成と編集で保存後の新規画像の回収処理を共有する。編集は行ロック、基本項目、条件M2M、通知行、画像参照を同じトランザクションに含める。新規写真は検証と条件保存の後に保存。例外時はトランザクション終了後にDB参照を照会する。

## 2026-12-14 募集作成レビュー候補

`RecruitFieldsForm` が作成・編集で共通の基本入力を検証し、`read_recruit_audience` がプロフィール条件を検証する。作成は募集行・関連行・画像参照を同一DBトランザクションで保存する。外部画像の保存はDBと独立し、失敗時には参照を再照会して削除を試みる。

確認日時 2026-12-12 16:21 JST。GitHub `main` `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`。ローカル `security/p0-fixes` `3ae6c9914f8be893d3883f60359c83accae66707` と作業ツリーは別基準。

- HTTP は `myproject/urls.py` からアプリURLconf、View、ORM、テンプレートへ進む。フォーム送信や fetch により投稿・コメント・通知などを操作する。共通レイアウトは `templates/base/`、共通資材は `static/spirytus/`、画面別資材は `<app>/static/<app>/`。
- Python、Django 5.2.19、Channels 4.3.2 / Daphne 4.2.2、channels-redis 4.3.0、redis 5.2.0、django-redis 5.4.0、psycopg2-binary 2.9.11、WhiteNoise 6.5.0、Pillow 13.0.0、Cloudinary 1.47.0、django-csp 4.0。バージョンは main の requirements.txt。フロントはテンプレート・JavaScript・CSS。
- ASGI は HTTP とセッション認証付き WebSocket を分岐。通知、DM、募集チャット、ランダム通話、LIVE を接続する。Redis URL がある構成ではチャンネル層・キャッシュに Redis を利用し、ローカルではインメモリ構成を選択できる。複数プロセスでの共有状態は Redis を前提に検証する。
- 通話のメディアはブラウザー WebRTC、シグナリングを Channels が担当する。ランダム通話は構成に応じて Cloudflare TURN を利用する。作業ツリーの LIVE は LiveKit のトークン・参加者制御・ジョブ処理を追加中。main の LIVE を LiveKit 構成として扱わない。
- DBはローカルSQLite／配備構成のPostgreSQL。静的資材はWhiteNoise、投稿画像は設定に応じてCloudinary。SMTPは登録・通知・障害連絡。Stripeの設定項目は存在し、決済の現行利用は未確認。
- Django セッション・CSRF・認可、閲覧範囲、所有者・参加者・スタッフの判定を用途ごとに用いる。認証と認可の監査方針は [SECURITY.md](SECURITY.md)。
- PWA は manifest と Service Worker、アプリ導線とインストール案内を持つ。iOS/Android実端末、オフライン時の機能範囲、インストール条件は今回未検証。ネイティブのビルド・署名・ストア配布・専用SDKは確認できず、対応状況は未確認。


### 募集応募の修正（2026-12-15 JST）

HTTPSの応募POSTでは、Originが省略された場合にDjangoが同一オリジンのRefererを検証する。募集詳細のブラウザー向けポリシーで同一オリジンの送信を許可する。


### 募集の総合改善（2026-12-16 JST）

募集日時欄を作成・編集で共有。募集通知は既存Notificationに永続化し、コミット後に既存ユーザー通知WebSocketへ未読更新イベントを送る。
