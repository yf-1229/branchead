# branchead

大阪のひとり会社 branchead の公式サイト。
罫線を骨格にしたモノクロのページ群を、ドキュメント風の構成（固定ヘッダー / 本文 / 右の「このページ」）で
`branchead.com` に公開しています。

## 構成

| ファイル | 内容 |
| --- | --- |
| `index.html` | トップページ。概要・数値 / プロダクト4件 / スタジオ / 連絡先（種類選択つきメール・X） |
| `dev-log.html` | 開発ログページ。各プロダクトの `docs/feature-log.md` を日付順に集約した静的ページ（生成物） |
| `tools/build_dev_log.py` | 開発ログページの生成スクリプト（後述） |
| `tools/check_site.py` | サイトの静的検査スクリプト（後述）。全18項目をローカルで検査 |
| `404.html` | 404 ページ |
| `assets/css/simple.css` | モノクロ罫線のスタイル（影・色なし。角丸は面8px / 操作6px / 小4px のスケールを `:root` の `--r-surface` / `--r-control` / `--r-small` で一元管理）。固定ヘッダーと2カラム |
| `assets/js/main.js` | 「このページ」の現在地表示、開発ログのプロダクト別絞り込み、問い合わせ種別に応じた mailto 切替、連絡先・見出しリンクのコピー |
| `series/NAMING.md` | スタジオ名・プロダクト表示名・技術識別子の対応表 |
| `series/AUTH.md` | 系列各サイトの認証方針と、系列 SSO を作らない理由 |
| `series/DESIGN.md` | 系列のデザイントークンの説明（色・書体・角丸・余白・データ色） |
| `series/tokens.css` | 系列のデザイントークンの正本。値はここだけ |

## 系列デザイントークン

色・書体・角丸・余白の値は [`series/tokens.css`](./series/tokens.css) が正本で、
[`series/DESIGN.md`](./series/DESIGN.md) がその説明です。

- 各リポジトリ（Cycload / Oyster / mask / branchead.com）は、必要なトークンを**コピー**して持ちます。
- 実行時に cross-origin で参照しません（他サイトからこの CSS を `<link>` しない）。
- 共有 npm パッケージは作りません。
- コピーしたファイルの冒頭に、参照先 `branchead/series/tokens.css` と「コピーである」ことを書きます。
- 値の変更は branchead の PR → 各リポジトリの PR の順です。

## 内容

- 冒頭: 何をしているスタジオか（大阪・1人・稼働中4件・料金無料）と数値4つ
- プロダクト4件。どれも「一言で何か」「できること3つ」「サイト / GitHub へのリンク」だけ。料金は4件とも無料
  - Oyster — oyster.branchead.com（チーム運営、無料β・自由登録、GitHub: `oyster`）
  - Cycload — cycload.branchead.com（自転車通行困難マップ、Android アプリも準備中、GitHub: `cycload`）
  - mask — mask.branchead.com（LLM に送る前に個人情報を置き換える CLI ツール、MIT、GitHub: `mask`）
  - jouhou — jouhou.branchead.com（情報Ⅰ を図解とデモで学ぶ学習サイト）
- スタジオ: 1人で設計・実装・運用すること、プロダクトを独立させる方針、作り方3項目
- 連絡先は X アカウント `@branc_head` とメール `branchead@zohomail.jp`（どちらもコピー可）。サポートはメールと X の DM（ダイレクトメッセージ）での対応のみ
- 右カラムの「このページ」は現在地を追従（900px 以下では非表示）
- **バージョン番号と技術スタックは書かない。** 更新が速く、すぐ古くなるため
- 文言は事実のみ。装飾・テーマ切替はなし
- 固定ヘッダーは `prefers-reduced-motion` とスクロール位置を尊重し、見出しは `scroll-margin-top` でずらす

## 開発ログページ（dev-log.html）

各プロダクト（Oyster / Cycload / jouhou / branchead）のリポジトリにある
`docs/feature-log.md` を集約し、日付の新しい順に表示する静的ページ。
**生成物をコミットする方式**で、サイトの実行時には外部リポジトリに依存しない。

更新手順:

```sh
# 各プロダクトの main ブランチから GitHub raw で取得して再生成する
python3 tools/build_dev_log.py

# 未マージ PR の内容も含めたいプロダクトがある場合はローカルファイルを指定する
python3 tools/build_dev_log.py \
  --set cycload=/path/to/cycload/docs/feature-log.md \
  --set jouhou=/path/to/jouhou/docs/feature-log.md
```

生成された `dev-log.html` をコミットする。ページ内の「このログについて」に
取得元・取得方法・生成日が記録される。

## ページを更新したとき

- `index.html` / `dev-log.html` / `404.html` を更新したら、`sitemap.xml` の両URLの
  `lastmod` を現在時刻（JST、例: `TZ=Asia/Tokyo date '+%Y-%m-%dT%H:%M:%S%:z'`）に更新する
- `docs/feature-log.md` を更新したら、上の手順で `python3 tools/build_dev_log.py` を再実行して
  `dev-log.html` を再生成し、そのぶんも `sitemap.xml` の `lastmod` を更新する

## ローカルで確認する

```sh
# 静的検査（全18項目。問題があればその一覧を出して終了コード 1）
python3 tools/check_site.py

# 敵対的テスト（正の検査13件＋故障注入の負のテスト45件。一時ディレクトリに
# サイトを複製して欠陥を注入し、各検査が確実に FAIL になることを確認する。
# 標準ライブラリのみ・ネットワーク不要。問題があれば終了コード 1）
python3 tools/adversarial_test.py

# 目視確認
python3 -m http.server 4173
# http://localhost:4173/
```

`tools/check_site.py`（標準ライブラリのみ）はリポジトリルートで実行する静的検査で、
配信ページの参照の実在確認・`.assetsignore` 除外ファイルの非参照・文字色コントラスト・
`_headers` のセキュリティヘッダー・sitemap / JSON-LD / manifest の妥当性・OGP/Twitter メタ・
404 ページの整備・main / aria-live の構造・インライン記述禁止・#アンカーの実在と id 重複・
外部リンクの https / rel 安全・全ファイルの配信面監査（除外か公開許可リストか）・
series/tokens.css と simple.css の角丸・罫線トークン同期・canonical/sitemap・lang/title/description・
h1 と img alt の整合・キャッシュ方針（HTML は no-cache、/assets/* は短期 max-age のみで immutable 禁止）・
フォント preload の実在と @font-face との一致・focus-visible / prefers-reduced-motion / スキップリンクの
a11y 基盤・main.js の DOM シンク非使用を、全18項目で検査します。

## 公開する（Cloudflare Workers 静的アセット）

```sh
wrangler deploy
```

- Worker 名: `branchead-home`、カスタムドメイン `branchead.com`
- `wrangler.jsonc` と `.assetsignore` で設定・内部ドキュメントを同梱対象から除外
