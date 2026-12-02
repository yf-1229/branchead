# branchead

大阪のひとり会社 branchead の公式サイト。
罫線のみのモノクロ1ページ構成で、`branchead.com` で公開しています。

## 構成

| ファイル | 内容 |
| --- | --- |
| `index.html` | 唯一のページ。スタジオ概要 / プロジェクト5件 / 連絡先（X） |
| `404.html` | 404 ページ |
| `assets/css/simple.css` | モノクロ罫線のスタイル（角丸・影・色なし） |
| `assets/js/main.js` | スクロールで罫線が開くアニメーションと、連絡先のコピー |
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

- スタジオ概要: Engineering Studio / Osaka / Est. 2026 / Engineer 1
- 稼働中のプロジェクト5件のみ掲載
  - Oyster — oclabo.branchead.com（チーム運営）
  - Cycload — cycload.branchead.com（自転車通行困難マップ）
  - mask — mask.branchead.com（LLM 向け PII 匿名化ゲートウェイ）
  - jouhou — jouhou.branchead.com（情報Ⅰ インタラクティブ学習サイト）
  - branchead — branchead.com（このサイト）
- 連絡先は X アカウント `@branc_head`（メールアドレスは非公開）
- 文言は事実のみ。装飾・メニュー・テーマ切替はなし
- アニメーションは `prefers-reduced-motion` を尊重

## ローカルで確認する

```sh
python3 -m http.server 4173
# http://localhost:4173/
```

## 公開する（Cloudflare Workers 静的アセット）

```sh
wrangler deploy
```

- Worker 名: `branchead-home`、カスタムドメイン `branchead.com`
- `wrangler.jsonc` と `.assetsignore` で設定・内部ドキュメントを同梱対象から除外
