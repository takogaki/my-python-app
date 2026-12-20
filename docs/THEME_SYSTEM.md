# 共通テーマの自動追従

SPIRYTUSの共通Header・Footerはページ全体のテーマに自動追従する。新機能のたびに上下バーを個別に配色しない。通常の単色ページに追加のテーマ指定は不要。明示的な共通テーマ指定は特殊な背景だけに使用する。ページ別の例外を追加せず、共通テーマ基盤で対応する。

## 新規画面
base/diary_base.htmlを継承し、通常のCSSで body { background: #237f91; } または main.container { background: #237f91; } と設定する。HTMLの色を使う場合はその上のBody・mainを透明にする。Bodyには既定の白背景がある。ページ識別子やナビ専用CSSは不要。

## 判定
templates/base/theme.html は共通mainの先頭で実行する。特殊な背景では継承した不透明な --app-background が最優先。例 body { --app-background: #513178; }。初期のブラウザUI色はtheme_colorブロックでも指定可能。Feedの初期metaは黒のまま、バーの色は通常のCSSから決定する。

白の上にHTML、Body、main、該当すれば全幅の画面枠を背面から順に合成。背景色にはComputed Styleを使い、透明・半透明は下地を反映する。単一のlinear/radialグラデーションで、すべての停止色が不透明なRGBかつ末端との差が各成分48以内なら末端色を代表色とする。多層画像、強い多色、URL、未対応の表現では背景色と親の色へ戻す。画像・動画の画素を取得しない。

main直下のdiv、section、mainから全幅、画面高相当または上下バー間の固定配置を満たす単一候補だけを採用。カード・投稿・広告・ダイアログ等を除外。候補が複数ならmainまで。独自の重なり順、疑似要素、複雑な入れ子の見た目までは推測しない。一般の新規ページは共通mainを使う。

## 色と更新
- --app-surface はバーとシート、--app-text はロゴと見出し、--app-muted は通常ラベル。
- --app-accent は選択色と＋、--app-contrast はその前景、--app-border は境界線。
- --app-card、--app-diary、--app-neutral は投稿・日記・準備中や閉じるボタンの背景。--app-label と --app-detail は各タイトルと説明。
- --app-notification と --app-overlay はバッジと背景暗転。--nav-brand、--nav-ink、--nav-line は既存CSSへの橋渡し。

相対輝度で主要文字と背景の4.5対1を目標とし、アクセントが読みにくい場合は白黒を選択。選択中の上線・太字、赤バッジと輪郭は維持。色を一括反映するときだけ前景の色補間を抑制する。

HTML・Body・main・採用枠の対象属性、mainの直下変更、head内のスタイル変化、CSS読込、resize、向き、pageshow等で再判定。常時ポーリングなし。同じ入力は再利用し、連続イベントをフレームごとにまとめる。CSSOMの直接書換え等で通知がない場合は window.dispatchEvent(new Event('app:theme')) を使う。JS・Canvas無効時はCSS既定色。OSの起動色や実機表示は別途確認する。
