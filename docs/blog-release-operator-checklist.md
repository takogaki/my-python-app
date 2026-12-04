# SPIRYTUS 掲示板先行公開チェックシート

対象は `codex/spirytus-blog-release` の `f7067a9050e5bc3343a4512d652085ead8a5ecaf` です。機能・依存・マイグレーションは [本番統合手順書](blog-production-runbook.md) に記載しています。本紙の結果欄には「一致」「利用なし」「交換済み」「未確認」などの状態だけを記録します。秘密値、接続文字列、秘密ファイルの内容、ダッシュボードのスクリーンショットは共有しません。

## 1. 公開済み鍵

- リポジトリの候補と取得済み `origin/main` にある `key.pem` は同一の暗号化PKCS#8形式で、アプリ・起動設定にファイル名の参照はありません。隣接する `cert.pem` は2026年3月に期限切れの自己発行証明書です。パスフレーズがないため対になる鍵かは未確定です。ファイル名だけで用途を判定しません。
- 他の4件は開発用証明書に対応します。`cert.key` と `localhost.key` の対応証明書は期限切れ、mkcertの `localhost+1-key.pem` と `localhost-key.pem` の対応証明書は2027年5月19日までです。これらが今も使われる環境があれば、新規生成した鍵と証明書に切り替えます。
- `blog_post_backup_202512091257.json` は実ファイル・候補・取得済み `origin/main` とも0バイトです。ローカルで参照可能な全Git履歴には同じ空blobの追加1件だけがあります。確認したファイルに個人情報はありません。別名や別保管場所のバックアップはこの結果の対象外です。

| 確認先 | 管理画面で行う照合 |
|---|---|
| Render | 対象Web Serviceと関連Worker → **Environment** → **Secret Files** とリンク済み環境グループを確認。ファイル名に加えて **Settings → Build & Deploy** のコマンド、**Custom Domains**、リバースプロキシや外部オリジンの構成台帳で利用箇所を照合。標準のRender管理TLSと個別の鍵持ち込みを区別。 |
| Cloudflare | 対象ゾーン → **DNS → Records** で本番ホストのオリジンを確認。**SSL/TLS → Origin Server** のOrigin Certificatesと、使用時はAuthenticated Origin Pullsのカスタム証明書を確認。**SSL/TLS → Edge Certificates** でカスタム証明書とCloudflare管理証明書を区別。オリジン上の証明書も照合。 |
| GitHub | リポジトリ → **Settings → Deploy keys**、**Secrets and variables → Actions**、**Environments** を確認。個人・機械ユーザーに鍵を登録した可能性がある場合は、そのアカウントの **Settings → SSH and GPG keys** も確認。GitHubで値を再表示できないシークレットは、登録元の秘密管理・担当者・用途と照合。 |

パスフレーズが手元にある場合は、ローカル端末の対話入力で公開鍵のSHA-256を計算し、比較対象の公開証明書から算出した同じ形式のSHA-256と照合できます。パスフレーズをコマンド引数に入れないでください。

```bash
set -o pipefail
openssl pkey -in key.pem -pubout -outform DER | openssl dgst -sha256
openssl x509 -in candidate-cert.pem -pubkey -noout |
  openssl pkey -pubin -outform DER | openssl dgst -sha256
```

OpenSSLが失敗した場合は結果を使いません。SSH用途の照合には `ssh-keygen -y -f key.pem | ssh-keygen -lf -` を使い、対応形式の場合だけGitHubのSSH指紋と比較します。証明書の指紋と公開鍵の指紋は別です。用途が判明して現役なら新鍵を発行し、全利用先の切替確認後に旧鍵を失効または登録解除します。パスフレーズや旧鍵がない場合は管理台帳と運用担当者で照合し、残る不明点を記録します。

[Renderの管理TLS](https://render.com/docs/tls) · [Cloudflare Origin CA](https://developers.cloudflare.com/ssl/origin-configuration/origin-ca/) · [Cloudflareのカスタムエッジ証明書](https://developers.cloudflare.com/ssl/edge-certificates/custom-certificates/) · [GitHub Deploy keys](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys)

## 2. Renderで現在値を控える

実サービスの現在値は未確認です。ダッシュボードに直接ログインし、次の表を使って確認します。環境変数・設定の保存前にはデプロイの表示を読み、設定確認中は変更しません。

| 画面・項目 | 推奨値・変更理由と影響 |
|---|---|
| **Deploys** → 現在稼働中のデプロイ | SHAと直前の成功デプロイを控える。切り戻し対象を特定。 |
| **Settings → Build & Deploy** → Repository、Branch、Root Directory | 承認済みのリポジトリと本番ブランチを維持。ルートは `manage.py` と `requirements.txt` がある場所。分岐・ルートの変更は配布対象に影響。 |
| 同 → **Auto-Deploy** | 承認された公開操作前に `Off`。push/マージ時の自動起動を避ける。GitHub Actions等の別の起動経路も確認。 |
| 同 → **Build Command** | ネイティブPython構成の候補は `python -m pip install -r requirements.txt && python manage.py collectstatic --noinput`。DockerならDockerfile側で同等処理。 |
| 同 → **Pre-Deploy Command** | 有料Web Serviceでは `python manage.py check --deploy --fail-level ERROR && python manage.py migrate --plan && python manage.py migrate --noinput && python manage.py migrate --check`。承認した公開時に一度だけ適用。別の単一ジョブで適用する場合は重複設定を避ける。失敗すると新ビルドは公開されないが、DBへ既に適用した変更は残り得る。 |
| 同 → **Start Command**・**Health Check Path** | 既存のASGI構成を優先。Daphneの場合は `daphne -b 0.0.0.0 -p "$PORT" myproject.asgi:application`。起動コマンドにマイグレーションは置かない。ヘルスチェックは認証不要で安定して2xxを返す既存パスをステージングで確認。 |
| **Environment** → 変数、Secret Files、Environment Groups | `DJANGO_ENV=production`、`DJANGO_DEBUG=False`、検証済みのPython 3.11完全版を `PYTHON_VERSION` に指定。本番の `DJANGO_SECRET_KEY`、`DATABASE_URL`、共有の `REDIS_URL`、既存の `CLOUDINARY_URL` または完全なCloudinary個別3変数を維持。 `SITE_URL`、メール変数、その他の既存連携も照合。匿名IP制限の `BLOG_TRUSTED_PROXY_NETWORKS` は実経路を確認して必要な場合に設定。保存が承認された段階でも、即時反映を避ける場合は **Save only** を選ぶ。 |
| **Postgres / Key Value** → 設定・接続・復旧 | Webやワーカーが同じ承認済みDBとRedisを使用することを画面内で確認。PostgreSQL 14以降と復元点を確認。Cloudinaryのcloud name・配信環境は既存のものを維持。接続先の入れ替えは既存データ・画像・通知に影響。 |

[Renderのデプロイ](https://render.com/docs/deploys) · [環境変数の保存方法](https://render.com/docs/configure-environment-variables) · [WebSocket](https://render.com/docs/websocket)

## 3. 隔離ステージングの実施と合格基準

1. Renderの **New → Web Service / Postgres / Key Value** で専用サービスを作り、同一リージョンで接続します。Cloudinaryは別の製品環境または別のテスト専用アカウントにします。環境グループは本番と共有せず、テスト用メールと合成データだけを使います。候補をRenderへ渡す方法は、承認済みステージングブランチへの公開か、別の承認済み成果物を使用します。既存の本番Git連携先へ接続しません。
2. 先に **Deploys** で現行本番と同じSHA・依存の旧ビルドをステージングに起動し、合成ユーザー・投稿・DM・コメント・いいね・Cloudinary画像を作ります。旧ビルドのSHAと画像のリソースIDを控え、専用DBのバックアップを取ります。
3. 同じDBとCloudinaryのまま候補の `showmigrations --plan`、`migrate --plan` を確認し、一度だけマイグレーションを実行します。既存の画像とデータを確認後、ブラウザから新規画像と複数画像をアップロードします。CloudinaryのMedia Libraryでテスト資産が増え、Networkで画像HTTP 200、一覧・詳細で実描画、再読み込み後も表示できれば合格です。
4. 別セッションの2ユーザーをPCとスマートフォンなどでログインし、まず同じ回線、次にWi-Fiと携帯回線でランダム通話を成立させます。DevToolsで `wss` のHTTP 101、送受信フレームと切断後の再接続を確認し、双方向の音声・映像、ミュート、カメラ切替を試します。現行コードは公開STUNと任意の `window.RANDOM_CALL_TURN_CONFIG` を使用し、候補内にTURN設定を注入する処理は確認されていません。WebSocketが成功してもメディアが失敗する場合はICE経路を調査し、同条件の旧ビルドでも比較します。
5. ステージングの **Deploys** から旧成功デプロイへRoll backし、適用済みスキーマのまま旧ビルドでログイン、画像、投稿・コメントの読み書き、DM、SPIRITを確認します。候補に戻す手順も確認します。DB復元は別の専用DBで試し、画像参照を照合します。

**無料枠で可能な範囲**は、空き枠のあるRender Free Web・Postgres・Key ValueとCloudinary Freeを用いた短期確認、またはローカルの専用PostgreSQL・RedisとCloudinary Freeでの画像確認です。Render FreeのPostgresは30日で期限切れ、管理バックアップなし、Free Key Valueは再起動時の永続化なし、Free Webはスリープ・Shell・Pre-Deploy等の制約があります。無料ステージングで外部DBを一時許可する場合は端末の固定IPだけを許可し、候補と同じ環境で手動適用後に外部アクセスを閉じます。

**有料が必要になり得る範囲**は、Renderの有料Web ServiceによるPre-Deploy・Maintenance Mode・Shell、常時稼働や管理バックアップ付きDB、永続Key Value、無料枠を超えるCloudinary、必要な場合の管理TURNです。TURNを追加する判断と費用承認は別に行います。同じ環境で旧版と候補を比較し、候補で再現する既存機能の退行があれば公開前に解消します。

[Render無料枠](https://render.com/docs/free) · [Cloudinaryプラン](https://cloudinary.com/pricing) · [Render切り戻し](https://render.com/docs/rollbacks)

## 4. 公開当日

1. 鍵の処理、ステージング結果、実設定と適用対象SHA、公開・復旧担当を照合し、承認を得ます。承認後に最新の `origin/main` を再照合し、差分が動いた場合は適用対象を再検証します。
2. Auto-DeployをOffにし、本番接続先と直前の成功ビルドを記録します。メンテナンス枠で旧Web・ワーカー・外部ジョブの書き込みを止めます。DBの復元点を取得し、Cloudinaryの保持・復旧手段を確保します。本番DB、cloud name、既存画像参照はそのまま使用します。テスト用データは投入しません。
3. 承認済みの掲示板差分を `main` に反映します。Renderの **Manual Deploy → Deploy a specific commit** で承認済みコードに対応するSHAを選びます。候補がfast-forwardで取り込まれない場合は、同一ツリーであることを照合してから公開SHAを確定します。Pre-Deployまたは候補コードの単一実行ジョブでBlog 0036〜0040・通知0006〜0008の依存順を確認し、一度だけ適用します。旧版への切り戻しではこの追加スキーマを維持します。
4. 既存の投稿、画像、コメント、いいね、SPIRIT、DMとログインを確認して公開します。互換性退行時は書き込み停止のまま旧成功デプロイへ戻します。DB復旧が必要な場合は別DBに復元し、復元点以降の書き込みの扱いを決めてから接続先を切り替えます。

[RenderのMaintenance Mode](https://render.com/docs/maintenance-mode) · [Render PostgreSQLのバックアップと復元](https://render.com/docs/postgresql-backups)

## 5. Render本番PostgreSQLの外部アクセス制限

本番DBはOregonのPostgreSQL 18（Basic-256mb）、現在の外部許可は `0.0.0.0/0` です。Web Serviceは `main` の `3ae6c99` が稼働中で、Auto-DeployはOff。以下は確認と将来の変更手順です。

1. Render Dashboardで対象 **PostgreSQL → Connect → Internal** と **External** を開き、それぞれの**ホスト部分だけ**を管理画面内で確認します。URL全体をチャット、チケット、シェル引数、ログへ貼らないでください。
2. **Web Service、Cron Job、Background Worker、単発ジョブの起動元**を棚卸しします。各サービスの **Environment** とリンク済み **Environment Groups**、**Settings** のリージョン・実行コマンドを確認します。本番DBを実際に使う処理について、`DATABASE_URL` のホストが手順1のInternalと一致し、サービスが同じworkspaceとOregonにあり、環境間のprivate-network隔離で遮断されていないことを確認します。コマンドやアプリ独自の変数による上書きも確認します。Djangoの候補は `DATABASE_URL` に `sslmode=require` を使用し、Renderは内部接続でもこのモードをサポートします。
3. GitHub Actions、外部監視・BI、ローカル管理端末、外部バックアップなどの利用も確認します。Render外や別リージョンからは内部URLを使用できません。外部接続が必要な場合のみ、必要な固定送信元のCIDRを残します。WebアクセスやWebSocketの接続元IPをDB allowlistへ登録する必要はありません。
4. 値の切り替えが必要なら、承認された変更枠で該当サービスだけに内部URLを設定します。**Save only** は稼働中Webプロセスには反映されないため、反映時点をサービスごとに確認します。外部開放を取り除く前に、反映済みWebでDB依存ページを確認し、Cron・Workerの通常実行が成功したことを **Runs / Logs** で確認します。実処理を持つCronを検証だけのために手動実行しないでください。設定照合だけの段階では本番DBへ接続しません。
5. すべての利用元を確認した後、承認された変更枠で **PostgreSQL → Info → Networking** を開きます。外部利用が不要なら外部許可を空にし、必要なら限定CIDRに置き換えます。内部通信にこのルールは適用されません。変更後は内部利用の正常性と、許可外の新規接続が拒否されることを確認します。影響があれば必要な送信元に限定して許可を復旧します。

[Render Postgresの接続とNetworking](https://render.com/docs/postgresql-creating-connecting) · [Renderのプライベートネットワーク](https://render.com/docs/private-network) · [受信IPルール](https://render.com/docs/inbound-ip-rules)

### 隔離PostgreSQL 18での結果

2026年11月28日、候補SHAをPostgreSQL 18.7の一時クラスターで検証し、46件すべて成功しました。旧SHA `3ae6c99` と旧版のDjango 5.1.2・Channels 4.0.0から合成データを移行し、Blog 0036〜0040・通知0006〜0008を適用しました。移行後は既存投稿・コメント・いいね・通報・通知を確認し、同じDBのまま旧コード・旧依存に戻して投稿やコメントの保存、新しい関連データがあるコメントと投稿の削除に成功しました。バックアップの別DBへの復元も成功しています。Render上での旧デプロイ復元や、実サービスのDB接続経路は別途確認対象です。

現行Web Serviceは有料のためPre-Deployを利用できます。未設定のままなら承認済み単一ジョブ方式を選択し、方式を併用しません。既存BuildとDaphneのStartは候補で使える構成です。ヘルスチェック未設定はネットワーク切替と分け、必要ならステージングでHTTPS経由の2xxを確かめてから設定します。

## 6. 運用者による本番確認と確定手順

- Render Web Serviceは `takogaki/my-python-app` の `main`、稼働は `3ae6c99`、Auto-DeployはOff。月額7ドル、0.5 CPU、512 MB、1インスタンス。既存のpipとcollectstaticを使うBuild、DaphneのStartを維持します。Pre-DeployとHealth Check Pathは未設定です。
- PostgreSQLはOregon、18、Basic-256mb、1 GBの使用率11.44%、プール無効。PITRは過去3日間、Export保管は7日以上、Macにバックアップ取得済みとの確認です。公開直前に復元時点と取得日時を記録し、最新の復元点を確保します。Mac上の本番バックアップの内容は開かず、隔離した合成データでの復元試験結果を使用します。
- DNSはお名前.com（01〜04.dnsv.jp）。Aレコードは `216.24.57.1`、CNAMEの向き先は `my-python-app-0t2k.onrender.com`、Render SSLはCertificate Issued。対象ドメインのCloudflare照合は完了扱いです。GitHubで報告されたDeploy keys・SSH keys・GPG keys・Environment/Repository secretsは登録なし。
- Renderの標準TLSと対象GitHub設定から `key.pem` を使用する根拠は出ていません。所有者はRenderの **Environment → Secret Files** とリンク済みグループに同名または同じ鍵の保管がないこと、管理外の起動スクリプトや他サービスで再利用していないことを確認します。パスフレーズが見つかれば公開鍵指紋だけを照合します。確認できた5件の公開済み鍵の追跡を解除し、ローカル実体を保持しています。Git履歴には既存の公開版が残ります。

### 本番環境変数の値の照合

登録済みの値はRender上だけで確認します。

| 変数 | 最終照合 |
|---|---|
| `DJANGO_ENV` / `DJANGO_DEBUG` | `production` / `False`。 |
| `PYTHON_VERSION` | 具体的なバージョンを記録し、候補と旧版をステージングで比較。候補の隔離試験は3.12.4。 |
| `DJANGO_SECRET_KEY` | 現行値を維持。交換はセッション等に影響するため、必要な場合は別の変更として扱う。 |
| `DATABASE_URL` / `REDIS_URL` | 本番のDB/Redisを指し、内部接続と利用元は第5節の順序で確認。バックアップ・管理端末等が外部URLを必要とする場合は限定CIDRを決める。 |
| Cloudinary | 稼働中と同じcloud name・配信設定を維持。`CLOUDINARY_URL` または `CLOUDINARY_CLOUD_NAME`、`CLOUDINARY_API_KEY`、`CLOUDINARY_API_SECRET` の完全な一組。個別3変数がそろうとそちらが優先。 |
| `SITE_URL` と既存連携 | 設定済みなら正規のHTTPSドメインを確認。メール・通知等の既存設定を維持。`BLOG_TRUSTED_PROXY_NETWORKS` は実際の信頼経路を確認して必要時のみ指定。 |

### マイグレーションはPre-Deployで一度だけ実行

1. 隔離ステージングで、以下のコマンドと旧ビルド復元を先に通します。稼働中のサービスと同じBuild・Startを使います。
2. 公開承認後、Auto-Deploy Off、DBとメディアの復元点、旧デプロイID、対象SHAを再確認します。Web・Worker・Cronなど旧プロセスの書き込みを止めます。WebのMaintenance ModeだけではWorkerやCronは停止しません。
3. **対象Web Service → Settings → Build & Deploy → Pre-Deploy Command** に次を設定します。保存操作で新しいデプロイを起動する表示が出た場合は、承認された公開枠まで操作を中止します。BuildやStartにmigrateがないことを確認し、手動ジョブと併用しません。

```sh
python manage.py check --deploy --fail-level ERROR && python manage.py migrate --plan && python manage.py migrate --noinput && python manage.py migrate --check
```

4. 承認済みの差分をmainに反映してManual Deployで対象SHAを選びます。Pre-Deployログを確認し、Blog 0036〜0040・通知0006〜0008が想定どおり適用され、未適用がないことを確認します。失敗した場合は書き込みを止めたまま適用済み項目を確認し、DBの状態を前提に復旧判断します。
5. スモーク確認後に公開を再開します。退行時は直前成功デプロイに戻し、追加スキーマを保持します。Health Check Pathを追加する場合は、認証不要で安定して2xxを返すパスを別途ステージングで確かめます。

### Cloudinary実通信の受け入れ

隔離したCloudinaryの製品環境とテスト用キーを用意し、Renderのステージングサービスの **Environment** にだけ設定します。旧版 `3ae6c99` から合成画像を投稿し、同じ隔離DB・cloud nameのまま候補へ更新します。旧画像と候補で新規投稿した画像について一覧・詳細・再読み込みで描画を確認し、NetworkのHTTP 200とテスト用Media Libraryへの保存を照合します。実際の本番画像は移設せず、もし公開済み画像を照合する場合も許可された読み取りに限ります。実通信の結果と残件は第7節を参照してください。

[RenderのPre-Deploy](https://render.com/docs/deploys) · [Renderの管理TLS](https://render.com/docs/tls) · [CloudinaryのDjangoアップロード](https://cloudinary.com/documentation/django_image_and_video_upload)

## 7. インタープリターとCloudinaryの最終確認

Render本番の確認値は `DJANGO_DEBUG=False`、`DJANGO_ENV=production`、`DJANGO_SETTINGS_MODULE=myproject.settings`、`PYTHON_VERSION=3.11.9` です。Python 3.11の最新セキュリティ版は2026年11月28日時点で3.11.18です。Renderでは公開済みの完全なバージョンを `PYTHON_VERSION` に指定できます。ステージングのBuildログで採用版を確認し、公開承認後に本番へ反映します。失敗時は旧成功ビルドへ戻し、旧デプロイと環境変数の組み合わせを確認します。

Cloudinaryの現行Freeアカウントは製品環境1つです。別の製品環境を同アカウントに増設する方法では無料での分離を確保できません。公式のClaimable Cloudは別cloud nameで、契約・支払い情報を登録せず24時間の隔離試験に利用できます。未引き取りの環境は期限で削除されます。配信元IPの制限があるため、ステージングの長期利用・運用者による別回線での確認とは区別します。複数アカウントを利用枠の迂回に使用しないでください。

本番製品環境での例外試験には事前承認を要します。動的フォルダの `asset_folder` は管理上のパスで、公開IDや権限の境界ではありません。実施するなら以下をすべて満たした隔離プローブに限定します。

- 本番DB・Redisを環境に渡さず、合成PNGだけを使用。テストのURL、cloud name、実行先を照合。
- `asset_folder=spirytus-qa/<run-id>`、`public_id=spirytus-qa/<run-id>/<uuid>`、`overwrite=False` をアップロードの境界で明示。候補の通常ストレージは `overwrite=False` を明示しないため、本番設定のままフォームへテスト画像を送信しない。
- 専用IDとの一致と既存アセット扱いでないことを確認。既存画像の変更、移動、削除および一括削除は行わない。後片付けが必要なら作成したasset ID単位で別途承認を取る。
- 認証情報は実行環境だけに渡し、ログ・Git・チャットへの出力を避ける。共有クレジット・API権限・運用ミスのリスクが残るため、使える場合は別cloud nameを優先する。

[Python 3.11.18](https://www.python.org/downloads/release/python-31118/) · [RenderのPython指定](https://render.com/docs/python-version) · [Cloudinaryの環境数](https://cloudinary.com/documentation/solution_overview) · [Claimable Cloud](https://cloudinary.com/documentation/claimable_cloud_provisioning) · [Upload API](https://cloudinary.com/documentation/image_upload_api_reference)

隔離Claimable Cloudで、旧コードによる合成画像1枚と候補フォームからの合成画像1枚を実際に保存しました。一意の公開ID、専用フォルダ、`overwrite=False` を試験プローブで強制し、削除APIを無効化しました。隔離SQLiteとUnixソケット上のRedisを使用し、旧DBを候補へ移行しました。Cloudinary APIのメタデータと候補一覧・詳細の旧／新画像URLを確認しました。CDNは実行元から旧／新ともHTTP 401のため、表示の判定は保留です。ブラウザ側の固定公開IPを払い出し時に指定できる検証環境、または利用目的をCloudinaryに確認した別の無料テストアカウントを用い、同じ旧／新画像のHTTP 200と実描画を確認します。現在の本番Cloudinaryへの書き込みは行いません。

ローカルでは本番と同じPython 3.11.9と推奨する3.11.18の両方で、候補および旧版の依存インストールと `pip check` が成功し、PostgreSQL 18.7で46件ずつ通過しました。推奨は `PYTHON_VERSION=3.11.18` です。Renderの実Buildで当該版を使っていることはステージングで確認します。

既存通話の実機確認では、ステージングにPCとスマートフォンから別の合成ユーザーでログインし、同一回線とWi-Fi・携帯回線の組み合わせで接続します。NetworkでWebSocket 101を確認し、音声・映像の両方向と終了・再接続を確認します。既存設定で片方が失敗した場合は旧ビルドでも同じ手順を再現し、候補による退行かを確認します。WebRTC診断を残す場合、端末IPや認証情報は共有しません。

## プライベートコレクションと通報の初回メール

- `blog.0041_reporting_private_collection` が所有者専用の投稿・画像・動画テーブル、公開投稿の動画ファイル欄、初回通報フラグを追加します。`0042_private_collection_rollback` は PostgreSQL の新規所有者・添付外部キーに削除時カスケードを設定します。既存投稿の公開範囲を一括更新する処理はありません。
- 切り戻しでは旧成功ビルドを使用し、追加スキーマを維持します。旧版からプライベート投稿を利用できなくても、データは保存されます。逆マイグレーションは専用テーブルを削除するため、データを保持する切り戻しには使用しません。
- 非公開画像・MP4はDBのバックアップにも含まれます。バックアップも閲覧権限を制限してください。添付の上限は1ファイル10MB、原本とサムネイルの保存容量はユーザー25 MiB・全体128 MiBです。`BLOG_PRIVATE_MEDIA_QUOTA_BYTES` と `BLOG_PRIVATE_MEDIA_TOTAL_BYTES` はDjango設定で調整できます。DB容量には行・TOASTの管理領域とWALも含まれます。
- 初回通報メールの宛先は既存の `ADMIN_EMAIL`、送信は既存のSMTP接続を使用します。ステージングはコンソールメールで検証します。配送エラー時も通報を保持し、Django管理画面で確認できます。ジョブによる再配送はありません。
