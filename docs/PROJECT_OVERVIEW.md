# SPIRYTUS プロジェクト概要

## 共通テーマ修正候補

2026-12-20 17:07 JST ・ローカル実装 8803cc7b5810039e224139647aae4ea7757d59ce

SPIRYTUSの共通Header・Footerはページ全体のテーマに自動追従する。新機能のたびに上下バーを個別に配色しない。通常の単色ページに追加のテーマ指定は不要。明示的な共通テーマ指定は特殊な背景だけに使用する。ページ別の例外を追加せず、共通テーマ基盤で対応する。

## 実機承認・配色と募集チャット

2026-12-20 12:33 JST ・実装 9d99e52af424cd544199928388ee11513f88148b

Headerは既存ロゴ・募集管理・通知・マイページ。Footerはみんなの日記、メッセージボックス、ユーザー一覧、＋、掲示板、Feed、LIVE一覧の順。＋のFeed投稿・日記作成を有効、ランダム通話とLIVE開始は準備中。 配色設定はTHEME_SYSTEM.md参照。

## Header・Footer 最終レビュー

2026-12-20 08:39 JST ・実装 ba1a3b8872b2a73f49453f1223e76da6bd4c4431

Phase 2の閲覧6項目と中央の作成シートを維持。LIVE案内と限定された配信ルームは別経路。

## 共通ナビ Phase 2

2026-12-20 08:22 JST ・実装 192b2e39f351ad3183974c8e365f8bfd0a21250c

Headerにブランド・募集・通知とマイページ。Footer中央の作成から行動を選び、左右の3項目ずつで閲覧画面を切り替える。

## 共通ナビ（隔離作業）

2026-12-20 07:59 JST ・実装 0c97224cdb3ee0e0eaf373cc1307916eb333db1d

共通画面から日記作成、掲示板、メール、ユーザーへ直接移動。通話・ライブは準備中。

## 2026-12-14 募集作成レビュー候補

募集はログイン済みのユーザーがカテゴリー・タイトルから作成できる。本人確認の有無は作成・応募の判定に使わず、アカウント・募集制限、定員、必須プロフィール条件を引き続き判定する。

確認日時 2026-12-12 16:21 JST。GitHub `main` `1bcaed675ebfd3014c13e7ae4a61d4c6a7a45fd5`。ローカル `security/p0-fixes` `3ae6c9914f8be893d3883f60359c83accae66707` と作業ツリーは別基準。

SPIRYTUS は、投稿、交流、募集、メッセージ、通話を一つのWebサービスで提供する。中心画面は Feed。Django のテンプレートとブラウザーJavaScriptで画面を提供し、リアルタイム機能は Channels を使用する。

| パス | 担当 |
| --- | --- |
| myproject/、manage.py | 設定、HTTP/ASGI/WSGIの入口、ミドルウェア、障害応答 |
| accounts/ | ユーザー、公開範囲、本人確認、訪問・LIKE・マッチ、SPIRIT |
| blog/、diary/ | 掲示板、投稿・コメント・通報・コレクション、日記・サイトお知らせ |
| videos/、locations/ | Feed・投稿メディア、募集・参加・チャット、位置と距離 |
| user_messages/、notifications/ | DM、通知、未読・開封 |
| random_call/、videochat/ | ランダム通話、LIVEルーム・参加 |
| advertisements/ | 広告配置・管理と外部広告表示の設定 |
| templates/、static/、各アプリ内 templates/・static/ | 共通画面、アプリ画面、CSS・JS・PWA |
| 各アプリの migrations/ と tests* | スキーマ履歴、テスト |
| docs/ | 設計・開発状況・運用・AI引き継ぎ |

[システム構成](ARCHITECTURE.md) · [機能台帳](FEATURES.md) · [AI引き継ぎ](AI_HANDOVER.md)
