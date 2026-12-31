# システム構成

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


## 募集検索 v1.0（2026-12-28）

実装基準SHA `bc80493b80b6405bad405e7e282e3a932d201ffa`。募集検索は既存の表示権限・ブロック・対象条件で絞ったQuerySetに、サーバー側の検索・算出列・安定したソートと20件のページングを適用する。


## 募集検索 v1.0 最終レビュー対応

ブラウザーは検索POSTから公開条件だけをGETへ引き継ぐ。参加可能・本人応募状態はアカウントIDで照合したセッションへ保存。カードの条件表示はSQL注釈。


## 募集検索 v1.0 本番公開準備

本人確認資格と参加承認履歴を分離し、限定募集の非公開リクエストとWebSocketは最新のDB状態を確認する。


## 募集検索 v1.0 最終品質修正・ステージング準備

実装SHA `c4ccee217d28b96714057102294ef89f58d10f81`。募集検索ページのbodyクラスで背景を指定し、共通テーマの--app-backgroundと算出トークンを利用する。配色の適用範囲は当該ページ。


## 募集検索 v1.0 ステージング環境整備

保守ASGIはDjango初期化の手前にあり、指定ステージングサービス・ホストの厳密なヘルスパスに空の正常応答。他の通信は遮断。


## 募集検索v1.0 ステージング構築の状態

専用設定はLocMemCache・InMemoryChannelLayerを維持し、直接クライアント向けREDIS_URLを無効化。単一プロセスの確認用。


## 募集検索v1.0 ステージング稼働

ステージングは既存のインメモリキャッシュと単一DaphneのChannel Layer。直接Redisと外部TURNを無効。


## 募集検索v1.0 最終動作検証

本番候補は既存本番SHAを含む開発候補を起点にし、ステージング実行設定と保守候補を除外する。


## 募集検索v1.0 最終残件判断

ステージングの一時メディアはプロセス別。プロフィール通常アップロードとローカルプロフィール配信に対応しない。

## 2026-12-31 ブロック安全性 Phase 1

`videos/recruit_access.py` に双方向判定、アカウント主キー順の行ロック、ブロック時のコミット後イベントを集約した。HTTP・ASGIの書き込みおよび通知の外部引渡しは同じペアロックを使用する。Redisの切断通知は即時性を補い、送信・受信時のDB照合が認可を担う。
