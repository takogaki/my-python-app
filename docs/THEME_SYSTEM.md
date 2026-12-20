# 共通ナビのテーマ設定

新規ページは base/diary_base.html を継承し、extra_css で読み込む既存のページCSSに次のように記載する。新しいURL分岐は不要。

```css
body {
    --app-background: #513178;
    background-color: var(--app-background);
}
```

初期のブラウザ色も指定する場合は {% block theme_color %}#513178{% endblock %} を追加。Feedは黒を明示する。背景は不透明な単色のCSS値（例 #rrggbb）を使う。Bodyに継承された --app-background を優先し、なければ背景画像のないBodyの不透明色、次に白を使う。透明・半透明、画像、グラデーションから色を推測しない。子カードの色は対象外。色はCanvas 1画素でsRGBに正規化するため、currentColorなど文脈に依存する値は避ける。

templates/base/theme.html はbody開始直後、ナビ構築前に同期実行。背景の相対輝度から前景を選び、候補が4.5対1未満なら黒または白に切り替える。CSS継承により上下バー、セーフエリア、作成シートに同じ色を渡す。選択中は上線と太字、通知は赤に白と濃色の輪郭を重ねる。配色以外のサイズや動きは既存のまま。

- --app-surface はバーとシート、--app-text はロゴと見出し、--app-muted は通常ラベル。
- --app-accent は選択色と＋、--app-contrast はその前景、--app-border は境界線。
- --app-card、--app-diary、--app-neutral は投稿・日記・準備中や閉じるボタンの背景。--app-label と --app-detail は各タイトルと説明。
- --app-notification と --app-overlay はバッジと背景暗転。--nav-brand、--nav-ink、--nav-line は既存CSSへの橋渡し。

動的変更は document.body.style.setProperty('--app-background', '#17693c')。html/body の class、style、data-theme だけ監視し、pageshowでも再評価。同色なら書き直さない。外部スタイルシートやメディア条件のみで変わる場合は適用後に window.dispatchEvent(new Event('app:theme')) を呼ぶ。テーマ通信、依存追加、全DOM監視なし。初期同期のスタイル計算とCanvas読取コストがあり、実端末の描画時間は未計測。JSやCanvas無効時はCSS既定値に依存し、動的なコントラスト保証はない。

meta theme-color を同期する。manifestの起動色は黒のまま。OSのバー、起動画面、インストール済みPWAや実キーボードでの反映は実機再確認が必要。
