# SPIRYTUS 掲示板の本番統合手順

掲示板、共通通知、Django設定の変更をRenderに反映する手順です。実行対象のサービス、PostgreSQL、Key Value、Cloudinary、担当者、承認済みのリリースを最初に記録します。

## 掲示板の先行公開候補

取得した `origin/main` は `3ae6c99` です。ローカル候補 `codex/spirytus-blog-release` はこのコミットを親に持つ掲示板差分 `00a9072` と公開準備の修正で構成します。開発中のLiveKitコード・依存・配信側マイグレーションは含めません。掲示板の公開日程は既存の配信機能の回帰確認で判断し、新しい配信機能の完成を条件にしません。

本番の公開承認前に、次を確認してください。

- 公開済み `key.pem` の用途と使用先を確認し、現在信頼される鍵なら交換・失効を完了します。公開済みの開発鍵も、利用・信頼が残っていれば同様に対応します。
- Renderで対象サービス、連携ブランチ、稼働中ビルド、Build・Pre-deploy・Start Command、環境変数の有無、ヘルスチェック、Auto-Deployの現在値を確認します。確認時に値や認証情報をログへ出さないでください。確認済みの実環境と未確認の値は [公開作業チェックシート](blog-release-operator-checklist.md) を参照してください。
- Auto-Deployは運用者が `Off` に設定済みです。公開前に、候補をテスト専用のRenderサービス・PostgreSQL・Redis・Cloudinaryで確認します。設定変更と `main` への反映は承認後に実施します。 [Renderの自動デプロイ設定](https://render.com/docs/deploys)


## 公開前に解消する項目

2026年11月28日の確認では、次の6ファイルが公開GitHubリポジトリの `main` とローカルの `origin/main` に同一のGitオブジェクトとして存在します。パスはリポジトリ直下です。

| ファイル | 確認結果 |
|---|---|
| `cert.key` | `cert.crt` と一致。localhost用の期限切れダミー証明書。 |
| `localhost.key` | `localhost.crt` と一致。localhost用の期限切れダミー証明書。 |
| `localhost+1-key.pem` | `localhost+1.pem` と一致。localhost・127.0.0.1用のmkcert開発証明書。2027年5月19日まで。 |
| `localhost-key.pem` | `localhost.pem` と一致。localhost・IPv4/IPv6ループバック用のmkcert開発証明書。2027年5月19日まで。 |
| `key.pem` | 暗号化された秘密鍵。対応証明書、用途、現在の使用状況は未確認。 |
| `blog_post_backup_202512091257.json` | 作業ツリーと確認したGit履歴上の唯一の版がいずれも0バイトです。今回確認した版に投稿や個人情報は含まれません。 |

鍵5件は `12e4452`、空のバックアップは `14ac581` で追跡が始まりました。現行コード・起動設定と管理画面に5件を使用する根拠は見つからず、候補から追跡を解除しました。ローカル実体は保持しています。暗号化された `key.pem` の他サービスでの再利用は未確認です。Renderの標準HTTPS終端はRenderが管理します。独自TLS構成や別環境での鍵の再利用は、担当者の設定台帳と照合してください。 [Renderの管理TLS](https://render.com/docs/tls)

公開済みの鍵は信頼中なら用途を問わず交換・失効を優先し、暗号化された `key.pem` は所有者・用途を確定してください。鍵は開発端末の制限付き保管先または承認済みの秘密管理に置きます。履歴の書き換えと失効は承認後に別作業で行い、必要ならフォーク・クローン・キャッシュの残存も扱います。新しい `.gitignore` は未追跡ファイルの再混入を防ぎます。追跡済みファイルや履歴には別途対応が必要です。

公開候補を作る前に `git diff --cached --name-status` と `git diff --cached --check` を確認し、SQLite、`media/`、テスト認証情報、環境ファイル、鍵を含めないようにします。`create_blog_test_users` は開発worktree専用です。

## Djangoの統一候補

旧依存定義はDjango 5.1.2、開発端末は6.0.4です。5.1系はセキュリティサポート終了済みです。先行公開候補は、2026年11月28日時点で公開済みのDjango 5.2.19を固定しました。公開作業の直前に最新の5.2系修正版を再確認します。 [Djangoのサポート表](https://www.djangoproject.com/download/) · [Django 5.2.19](https://docs.djangoproject.com/en/5.2/releases/5.2.19/)

| 対象 | 検証結果と注意 |
|---|---|
| Python / Render | 旧検証はPython 3.12.4。本番現在値3.11.9と推奨する3.11系パッチの検証結果は公開作業チェックシートを参照してください。 |
| Channels / ASGI | 現行Channels 4.0.0でもSQLiteの39件は通過。公式のDjango 5.2対応を含むChannels 4.3.2を候補とし、asgiref 3.13.0と組み合わせました。4.3.2にはasgiref 3.9以上が必要で、現行の3.8.1とは解決できません。 |
| PostgreSQL / Redis | PostgreSQL 18.7で46件、全マイグレーション、旧依存での切り戻し、合成データの別DBへの復元を確認。Channels Redis 4.0.0、redis-py 5.2.0、django-redis 5.4.0を隔離Redisで確認しました。Django 5.2はPostgreSQL 14以降を必要とします。 |
| WebSocket | Daphne 4.2.1とASGIアプリで、セッション認証、匿名拒否、ランダム通話のマッチング、既存LIVE接続を確認。実際の音声・映像、TURN、ホスト型LiveKitはステージングで検証します。 |
| Cloudinary・その他 | Cloudinary SDK 1.47.0とstorage 0.3.0はアップロードをモックしてURL生成まで確認。Pillow 10.4.0、WhiteNoise 6.5.0、django-csp 4.0、psycopg2 2.9.11を含む隔離環境で `pip check` とテストを通過しました。 |
| 非推奨処理 | Django 6.0でURL入力の既定スキームがHTTPからHTTPSへ変わる警告が出ます。採用時にスキームなし入力、Redis非同期接続の終了処理、WebSocketの再接続を確認します。 |

ライブ配信側の未コミットコードは、鍵・DB・環境ファイルを含めず隔離コピーで検証しました。5.2.19の専用SQLite設定は51件中47件通過・4件スキップ、マイグレーション専用は3件通過、PostgreSQL制御・競合は23件通過、JavaScriptは6件通過しました。一方、プロジェクト全体設定でコピーの全54件を実行すると、5.1.2と5.2.19の両方で28失敗・1エラー・4スキップでした。主な差はDjango標準のユーザーを前提にしたテストと、既定で無効の `CustomUser` を使うプロジェクト設定です。ライブ配信を統合する前に、実際の認証・規約・プロフィール条件でテストデータを揃え、統合設定の全テストを通してください。

先行候補の依存は Django 5.2.19、Channels 4.3.2、asgiref 3.13.0、Cloudinary 1.47.0、django-cloudinary-storage 0.3.0です。配信側の将来の依存統合は別途検証します。 [Django 5.2リリースノート](https://docs.djangoproject.com/en/5.2/releases/5.2/) · [ChannelsのDjango 5.2対応](https://channels.readthedocs.io/en/stable/releases/4.2.1.html) · [RenderのPythonバージョン指定](https://render.com/docs/python-version)

## ブランチの統合

1. 掲示板とライブ配信の担当者がそれぞれの変更範囲を確定し、承認済みの差分だけをレビューに載せます。ライブ配信側の未コミット差分は、その担当者が管理します。
2. `accounts/views.py` の通知・マイページとプロフィール更新、`myproject/settings.py` のセッション・キャッシュとLiveKit・Channelsの設定を照合します。掲示板のDBセッション、信頼プロキシ、Cloudinaryの本番判定と、ライブ配信側のプロフィール更新・LiveKit関連設定の両方を維持します。共通2ファイルは配信側コピー上で差分の適用チェックを通過しました。`myproject/urls.py`、`myproject/middleware.py`、`myproject/asgi.py` に配信側の未コミット差分はありません。`requirements.txt` は配信側の更新候補を含め、サポートされているDjangoで整合を確認します。
3. `blog.0037` は `blog.0036` と `notifications.0006` の両方に依存し、Blog 0038、0039、0040が順に続きます。通知0007は通知0006とBlog 0038に依存します。通知0008は通知0007とBlog 0040の適用後に、PostgreSQLの新しい外部キーへ削除時の動作を設定します。`videochat.0009/0010` と `videos.0015` は先行公開の適用対象に含めません。候補で `showmigrations --plan` と `makemigrations --check --dry-run` を実行します。
4. 公開順は、共通依存を揃えたうえで掲示板を先に検証・公開し、ライブ配信は独立した検証と承認後に公開する流れを推奨します。同時に公開する場合は同一のステージング候補で両機能を検証します。

## Renderの環境変数

| 名前 | 推奨設定と用途 |
|---|---|
| `PYTHON_VERSION` | ステージングで検証したPython 3.11系の完全な版を指定します。 |
| `DJANGO_ENV` | `production`。本番のHTTPS・Cookie設定とCloudinaryを有効にします。 |
| `DJANGO_DEBUG` | `False`。デバッグ画面を無効にします。 |
| `DJANGO_SECRET_KEY` | 承認済みの秘密管理から投入。同じリリースの全インスタンスで共有します。セッションと制限用キーの署名に使用します。 |
| `DATABASE_URL` | 承認済みRender PostgreSQLの接続先。アプリは指定時にSSLを要求します。 |
| `REDIS_URL` | Webプロセス全体で同じRender Key Valueの内部URLを使用。掲示板制限とChannelsで使います。セッション行はDBに保存されます。 |
| `BLOG_TRUSTED_PROXY_NETWORKS` | 実際に確認したプロキシCIDRをコンマ区切りで指定。接続元が範囲外なら転送ヘッダーを無視し、範囲内なら右から最初の信頼範囲外のIPを採用します。全面信頼のCIDRは設定しないでください。 |
| `CLOUDINARY_URL` または `CLOUDINARY_CLOUD_NAME`、`CLOUDINARY_API_KEY`、`CLOUDINARY_API_SECRET` | 承認済みの本番メディア設定。混在時は完全な個別設定が優先されます。 |
| `RENDER_EXTERNAL_HOSTNAME`、`RENDER_INTERNAL_HOSTNAME` | Renderのサービス名から提供されるホストに使用します。カスタムホストはアプリの許可ホストと照合します。 |

制限値を変える場合は Django 設定の `BLOG_RATE_LIMITS` と `BLOG_DUPLICATE_SECONDS` をレビューします。既定はログイン投稿8件／分、コメント20件／分、匿名投稿5件／分、匿名コメント10件／分、通報10件／5分、通報確認30件／分、いいね90件／分、重複90秒です。同一IPの匿名利用者は枠を共有します。ステージングで、アプリの `REMOTE_ADDR` が直前の接続元を表すことと、実際の転送ヘッダーチェーンを確認します。ASGIサーバーや別のプロキシで既に書き換える構成では、その段階を含めて信頼境界を確認してください。外部から送った偽装値で枠が増えないことも検証します。

アプリの制限より前に、CSRF検証でmultipartが処理され得ます。大容量アップロードによる負荷対策が必要な場合は、入口で掲示板パスに絞ってリクエストサイズと接続数を制御し、通常の10枚添付とライブ配信関連の通信をステージングで検証してください。

Redisに接続できない間、掲示板の対象書き込みはHTTP 503と30秒の再試行案内を返します。ローカルのメモリー制限を本番用の代替に切り替えるとプロセス間で制限を共有できなくなるため、障害時はRedisを復旧してください。セッションはRedis障害時もDBから読み書きできます。配信のチャンネル層はRedisの影響を受けるため、別に監視します。 [Render Key Value](https://render.com/docs/key-value)

## 隔離ステージングの構成

1. 本番と別のRender Web Service、PostgreSQL、Redis、Cloudinaryアカウントまたはテスト専用製品環境を用意します。各接続先・認証情報・送信先をステージング専用にし、外部メールはテスト受信先に限定します。DBは空の状態からマイグレーションし、合成データを投入します。
2. `DJANGO_ENV=production`、`DJANGO_DEBUG=False` とステージング用変数を設定します。RenderのTLS終端からのHTTPS情報とホストを確認し、テスト専用ホストでログイン・CSRF・WebSocket認証を検証します。Cloudinaryへはテスト画像だけを送ります。
3. WebサーバーはWebSocketを扱えるASGI構成を使用します。Daphneを選ぶ場合は `daphne -b 0.0.0.0 -p "$PORT" myproject.asgi:application` を起動候補とし、静的ファイル、ヘルスチェック、Originの拒否、匿名アクセス、ライブ配信の制御を確認します。
4. バックアップを別DBへ復元し、件数とマイグレーション履歴を照合します。ステージングを前のビルドへ切り戻し、DBスキーマを保持したまま主要な読み書きができることを確認します。

## バックアップとリリース

1. 現行の成功デプロイ、使用中の環境設定の版、マイグレーション履歴を記録します。DBの論理バックアップまたは利用可能な復旧時点を確保し、隔離PostgreSQLへの復元を試します。Cloudinaryのリソース保持・復元手順も確認し、DBの参照先メディアを保全します。 [RenderのDBバックアップ](https://render.com/docs/postgresql-backups)
2. 本番とは別のPostgreSQL・Redis・メディアで、下記コマンドとスモークテストを実施します。旧データで画像、返信、通知を開き、新規データでも同様に確認します。Redisを一時停止して、一覧、ログイン、503、復旧後の投稿を確認します。
3. 承認済みメンテナンス枠で旧Web・ワーカーによる書き込みを止めます。追加列の既定値は最終マイグレーションでDB側にも設定されますが、適用途中に旧プロセスを動かさないでください。旧版のキャッシュセッションと新しいDBセッションが混在する時間も避けます。
4. 依存インストールと静的ファイル収集をビルドで行います。マイグレーションはPre-deploy Commandまたは承認済みの単一実行ジョブで一度だけ実行します。複数のWebプロセスの起動コマンドから実行しないでください。 [Renderのデプロイ手順](https://render.com/docs/deploys)

```sh
python -m pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py check --deploy --fail-level ERROR
python manage.py makemigrations --check --dry-run
python manage.py showmigrations --plan
python manage.py migrate --plan
python manage.py migrate --noinput
python manage.py migrate --check
```

`check --deploy` は本番モード、秘密設定、PostgreSQL、共有Redis、本番Cloudinaryの設定漏れをエラーにします。実接続・実通信はステージングで確認します。Djangoの既存警告（HSTSのサブドメイン・preload、フレーム許可）については、実際のドメイン構成に照らして判断します。

公開承認後は、Auto-DeployがOffであること、DBとメディアの復元点、旧ビルドの識別子を再確認します。承認した差分だけを `main` に反映し、Renderから検証済みSHAを指定して手動デプロイします。

稼働後はログイン・ログアウト、匿名投稿、Cloudinary画像、複数画像、投稿いいねによるSPIRIT増減、コメント通知の既読・遷移、通報、HTTP 429・503を確認します。開発用の `/media/` が登録されていないことも確認します。

## 切り戻し

アプリ品質の問題では書き込みを一時停止し、直前に成功したデプロイへ戻します。前の版でマイグレーション適用後のDBを扱えることは、復元したステージングDBで事前に確認します。追加したコメントいいねテーブル・通知列・通報列を残します。隔離PostgreSQLで、旧 `main` の合成データを新スキーマで読み、旧コードに戻してコメント・通報・通知を保存し、新しい参照があるコメントと投稿を削除できることを確認しました。PostgreSQL 18.7では旧コードをDjango 5.1.2・Channels 4.0.0で試験しました。Renderの旧デプロイ成果物を使った復元はステージングで確認してください。キャッシュセッションを使用する旧版に戻す場合は、古いセッションキャッシュを再利用しないように対象キーの扱いを確認し、必要なら既存セッションを失効させます。

DB自体に問題がある場合はアプリの切り戻しと分け、バックアップを別DBに復元して整合性と差分を確認します。接続先を切り替える際は、基準時刻以降の書き込みの取り扱いを承認者と決めてください。逆マイグレーションで今回のいいね・通知参照・通報補足を失うため、復旧担当者の判断と検証を経て実行します。 [Renderの切り戻し](https://render.com/docs/rollbacks) · [RenderのDB復旧](https://render.com/docs/postgresql-backups)
