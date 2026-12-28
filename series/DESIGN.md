# シリーズのデザイントークン

> clinical blueprint on frosted paper

branchead シリーズ（branchead.com / Cycload / Oyster / mask）のデザイン値の正本。
**値の正本は [`tokens.css`](./tokens.css)。この文書はその説明。**
値と説明が食い違ったら `tokens.css` が勝つ。色・角丸・フォント・ヘアライン・余白を
変えるときは、このリポジトリの `tokens.css` を先に直す。

## 配布方法

- 共有 npm パッケージは作らない（4 リポジトリに配布基盤を増やさない）。
- 実行時に cross-origin で参照しない。各サイトがこのファイルを `<link>` することはない。
- 各リポジトリは必要なトークンをコピーして持つ。コピーしたファイルの冒頭に、参照先を明記する:

  ```css
  /* 系列トークン: branchead リポジトリ series/tokens.css（コピー）
     値の変更は正本 → 各リポジトリの順。ここで先に変えない。 */
  ```

- 変更の順序は **branchead の PR → Cycload / Oyster / mask の PR**。1 リポジトリだけ先に
  変えると、今回のティール・青の逸脱と同じ事故になる。
- 逸脱検出を各リポジトリに 1 つ置く。「系列で許可した色の一覧」をテストで固定し、
  一覧外の hex が出たら失敗させる（Cycload の `src/styles/designTokens.test.js` と同じ方式）。
  許可するデータ色は「[データ色](#データ色情報を運ぶ色)」に列挙する。

適用範囲: 現在トークンを使っているのは branchead.com / Cycload / Oyster / mask。
`jouhou` は独自の iOS 系パレットを持っており、この系列にはまだ参加していない。

移行元: `/home/yuta/Documents/branchead_base_DESIGN.md`（git 管理外、2026-11-15）。
内容をこのファイルに移し、値は系列で実際に使われている `--bh-*` に揃えた。移行元は削除済み。

## Tokens — Colors

The interface is almost entirely achromatic — black text, white surfaces, gray secondary
tones — with a single decorative ember reserved for the logo mark. Color is absence, not
expression.

| Token | 値 | 役割 |
| --- | --- | --- |
| `--bh-canvas` | `#f5f5f5` | Page background, muted surface fills, secondary buttons |
| `--bh-paper` | `#ffffff` | Card surfaces, popover backgrounds, primary button fills |
| `--bh-surface-alt` | `#fafafa` | Sidebar background, subtle card variant, input resting state |
| `--bh-ink` | `#0a0a0a` | Primary text, headings, button labels, icon strokes |
| `--bh-ink-soft` | `#171717` | Filled button backgrounds, secondary text on light surfaces |
| `--bh-mid` | `#666666` | Muted body text, placeholder text, helper labels, icon fills at rest |
| `--bh-hairline` | `#e5e5e5` | Legacy alias of `--bh-border-line` (kept for copied files). Borders, input outlines, card edges, badge outlines |
| `--bh-ember` | `#e7000b` | Decorative mark only (logo). Not a status color |

### Borders — strong / line / faint

罫線は「強さの3段階」で役割を分ける: **strong**（構造の骨格） / **line**（内部の区切り） / **faint**（気配だけ）。
フラット面（branchead / cycload）向けの値。oyster はガラス面向けに半透明の strong を使うが、
それは面の性質による値の違いで、段階の考え方は共通。新しい色相は追加しない（faint は既存 ink のアルファ）。

| Token | 値 (light) | 値 (dark) | 役割 |
| --- | --- | --- | --- |
| `--bh-border-strong` | `#171717` (= `--bh-ink-soft`) | `rgba(255, 255, 255, 0.42)` | 構造の骨格（カード・表ヘッダ・シェルの枠など） |
| `--bh-border-line` | `#e5e5e5` (= `--bh-hairline`) | `rgba(255, 255, 255, 0.2)` (= `--bh-hairline`) | 内部の区切り（リスト行・見出し下・囲みの枠など） |
| `--bh-border-faint` | `rgba(23, 23, 23, 0.06)` | `rgba(255, 255, 255, 0.1)` | 気配だけ（シェルの縦罫線・ヘッダー下線など） |

### Dark

The same system inverted, not a second palette: achromatic surfaces, hairline borders, ink
that becomes paper. Sites without dark mode do not copy this block. The selector may follow
each repository (`:root[data-theme="dark"]` here, `.dark` in Cycload).

| Token | 値 | 役割 |
| --- | --- | --- |
| `--bh-canvas` | `#0a0a0a` | Page background |
| `--bh-paper` | `#171717` | Card surfaces |
| `--bh-surface-alt` | `#1f1f1f` | Raised surface, one step above paper |
| `--bh-ink` | `#fafafa` | Primary text |
| `--bh-ink-soft` | `#ededed` | Filled labels on dark surfaces |
| `--bh-mid` | `#a3a3a3` | Muted body text |
| `--bh-hairline` | `rgba(255, 255, 255, 0.2)` | Legacy alias of `--bh-border-line`. Borders, dividers |

## Tokens — Typography

### Geist — all interface text

Body at 14px/400, headings 24–48px/600, buttons 13–14px/500. Geist's geometric letterforms
and uniform stroke width create a developer-tool neutrality; weight 600 at 48px with -0.05em
tracking produces tight, confident display headlines that feel engineered rather than
editorial. Geist is self-hosted (400/500/600; Geist Mono 400 for captions and numerals).
Inter is the substitute where Geist is not bundled.

| Token | 値 | 役割 |
| --- | --- | --- |
| `--bh-font-sans` | `"Geist", "Zen Kaku Gothic New", "Hiragino Sans", "Hiragino Kaku Gothic ProN", "Noto Sans JP", "Noto Sans CJK JP", "Yu Gothic", "Yu Gothic UI", Meiryo, system-ui, -apple-system, "Segoe UI", sans-serif` | All interface text |
| `--bh-font-mono` | `"Geist Mono", ui-monospace, "SFMono-Regular", "JetBrains Mono", "Cascadia Mono", Menlo, Consolas, monospace` | Captions, numerals, code |
| `--bh-weight-regular` | `400` | Body, captions |
| `--bh-weight-medium` | `500` | Buttons, badges |
| `--bh-weight-semibold` | `600` | Headings, display |

### Type Scale

Tracking tightens aggressively at large sizes and loosens slightly at small uppercase
labels. Captions are uppercase mono at 0.06em.

| Token | Size | Line height | Tracking | 役割 |
| --- | --- | --- | --- | --- |
| `--bh-text-caption` | `12px` | `--bh-leading-caption` | `--bh-tracking-caption` | Uppercase mono caption, badge |
| `--bh-text-body` | `14px` | `--bh-leading-body` | — | Body, buttons |
| `--bh-text-body-lg` | `16px` | `--bh-leading-body-lg` | — | Lead paragraph |
| `--bh-text-subheading` | `18px` | `--bh-leading-subheading` | — | Subheading |
| `--bh-text-heading-sm` | `24px` | `--bh-leading-heading-sm` | `--bh-tracking-heading-sm` | Section heading (small) |
| `--bh-text-heading` | `30px` | `--bh-leading-heading` | `--bh-tracking-heading` | Section heading |
| `--bh-text-heading-lg` | `36px` | `--bh-leading-heading-lg` | `--bh-tracking-heading-lg` | Page heading |
| `--bh-text-display` | `48px` | `--bh-leading-display` | `--bh-tracking-display` | Display |

Line-height and tracking tokens:

| Token | 値 | 役割 |
| --- | --- | --- |
| `--bh-leading-caption` | `1.33` | 12px line height |
| `--bh-tracking-caption` | `0.06em` | Uppercase caption tracking |
| `--bh-leading-body` | `1.43` | 14px line height |
| `--bh-leading-body-lg` | `1.5` | 16px line height |
| `--bh-leading-subheading` | `1.56` | 18px line height |
| `--bh-leading-heading-sm` | `1.33` | 24px line height |
| `--bh-tracking-heading-sm` | `-0.025em` | 24px tracking |
| `--bh-leading-heading` | `1.2` | 30px line height |
| `--bh-tracking-heading` | `-0.025em` | 30px tracking |
| `--bh-leading-heading-lg` | `1.11` | 36px line height |
| `--bh-tracking-heading-lg` | `-0.025em` | 36px tracking |
| `--bh-leading-display` | `1.1` | 48px line height |
| `--bh-tracking-display` | `-0.05em` | Display tracking |

## Tokens — Spacing & Shapes

**Base unit:** 4px / **Density:** compact

| Token | 値 | 役割 |
| --- | --- | --- |
| `--bh-spacing` | `4px` | Base unit |
| `--bh-spacing-4` | `4px` | 1 step |
| `--bh-spacing-8` | `8px` | 2 steps |
| `--bh-spacing-12` | `12px` | 3 steps |
| `--bh-spacing-16` | `16px` | 4 steps |
| `--bh-spacing-20` | `20px` | 5 steps |
| `--bh-spacing-24` | `24px` | 6 steps |
| `--bh-spacing-48` | `48px` | 12 steps |
| `--bh-card-padding` | `20px` | Card padding |
| `--bh-element-gap` | `8px` | Gap between inline elements |

### Border Radius

Radius encodes role in a 3-step scale (oyster 新デザイン言語と共通): **8px for surfaces** (cards,
dialogs, menus), **6px for controls** (buttons, inputs, tabs), **4px for small elements** (chips,
badges, menu items, nested surfaces inside a card). Nothing else. Items where a circle carries
meaning (avatars, status dots, slider thumbs) stay round and are outside this scale.

意味名（surface / control / small）が正規の参照名。旧名（card / pill / nested / sm）はコピー先互換のため
tokens.css に残すが、値は新スケールへ更新済みで、新規参照は意味名を使う。

| Element | 値 | Token |
| --- | --- | --- |
| cards / surfaces | `8px` | `--bh-r-surface`（旧 `--bh-r-card` と同値） |
| buttons | `6px` | `--bh-r-control`（旧 `--bh-r-pill` と同値。もうピル形状ではない） |
| inputs | `6px` | `--bh-r-control`（旧 `--bh-r-pill` と同値） |
| badges | `4px` | `--bh-r-small`（旧名では `--bh-r-pill` が使われていたが、新スケールでは小要素として small に移る） |
| nested | `4px` | `--bh-r-small`（旧 `--bh-r-nested` と同値） |
| small | `4px` | `--bh-r-small`（旧 `--bh-r-sm` と同値） |

| Token | 値 | 役割 |
| --- | --- | --- |
| `--bh-r-surface` | `8px` | Surfaces: cards, dialogs, menus |
| `--bh-r-control` | `6px` | Controls: buttons, inputs, tabs |
| `--bh-r-small` | `4px` | Small elements: chips, badges, menu items, nested surfaces |
| `--bh-r-card` | `8px` | Legacy name for `--bh-r-surface` (kept for copied files) |
| `--bh-r-pill` | `6px` | Legacy name for `--bh-r-control`; no longer a pill shape |
| `--bh-r-nested` | `4px` | Legacy name for `--bh-r-small` |
| `--bh-r-sm` | `4px` | Legacy name for `--bh-r-small` |

### Shadows

A 1px hairline plus a barely-perceptible offset, never a coloured or oversized shadow.

| Token | 値 | 役割 |
| --- | --- | --- |
| `--bh-shadow-card` | `0 0 0 1px rgba(23, 23, 23, 0.05), 0 1px 3px rgba(0, 0, 0, 0.1), 0 1px 2px -1px rgba(0, 0, 0, 0.1)` | Card elevation |
| `--bh-shadow-pop` | `0 0 0 1px rgba(23, 23, 23, 0.05), 0 16px 40px -12px rgba(0, 0, 0, 0.18), 0 2px 8px rgba(0, 0, 0, 0.06)` | Popover, sheet |

### Layout

Section gaps run 48–80px; the exact clamp is per site. App content columns use
`--bh-page-max`; marketing pages use their own gutter.

| Token | 値 | 役割 |
| --- | --- | --- |
| `--bh-page-max` | `1016px` | App content column max width |

## Components

### Primary Filled Button

Background `#0a0a0a`, text `#fafafa`, border none, radius 6px (`--bh-r-control`), padding 0 12px
(compact) or 8px 16px (comfortable), font 14px Geist weight 500. Height ≈ 36–40px. The
dark-on-light inversion is the only chromatic interaction in the system.

### Secondary Ghost Button

Background `#f5f5f5`, text `#0a0a0a`, no border, radius 6px, padding 0 12px or 8px 16px,
font 14px weight 500. A tonal sibling to the primary, not a muted alternative.

### Outline Button

Background transparent, text `#0a0a0a`, border 1px solid `#e5e5e5`, radius 6px, padding
0 12px or 8px 10px. The hairline defines the shape without weight.

### Card

Background `#ffffff`, radius 8px (`--bh-r-surface`), border 1px solid `#e5e5e5`, shadow
`--bh-shadow-card`, padding 20px. The hairline stacks with a faint elevation layer: raised but flat.

### Nested Card Header/Footer

Asymmetric radius — top corners 8px on header, bottom corners 8px on footer (`--bh-r-surface`;
matched to the card's outer corners). The nested surface inside the card itself stays 4px
(`--bh-r-small`). Padding 20px
horizontal, transparent fill. A subtle tonal band inside card boundaries.

### Input Field

Background `#f5f5f5` (resting) or transparent (inline), text `#0a0a0a`, no border at rest,
1px `#e5e5e5` on focus, radius 6px, padding 8px 10px, font 14px weight 400. Focus replaces
the fill with a 1px ring.

### Badge — Solid

Background `#171717`, text `#fafafa`, radius 4px (`--bh-r-small`), padding 2px 8px, font 12px weight 500.

### Badge — Soft

Background `#f5f5f5`, text `#171717`, radius 4px, padding 2px 8px, font 12px weight 500.

### Badge — Outline

Transparent background, text `#0a0a0a`, radius 4px, padding 2px 8px. For informational
labels rather than categorical ones.

### Sidebar Surface

Background `#fafafa`, full height, contained width. One tonal step off the canvas so the
navigation reads as a distinct layer without a divider.

### Stat Block

Label in 12–14px uppercase `#666666`, value in 30–48px weight 600 `#0a0a0a` with tight
tracking. Comparison text in 14px `#666666`. Typographic scale alone establishes the metric.

### Destructive Action

Text or icon in `#e7000b`. UI error states may use an accessibility-tuned red instead
(Cycload's `--error`); that red is not a brand color and stays out of the shared palette.

## Do's and Don'ts

### Do

- Use `#0a0a0a` on `#ffffff` for filled buttons — the dark inversion is the only primary action treatment.
- Keep 6px radius on buttons and inputs (control); use 8px only on cards and surfaces, 4px on badges and nested elements.
- Set display headlines at 48px/600 with -0.05em tracking.
- Reserve `#e7000b` for the logo mark and destructive states; never for decoration.
- Stack card shadows as 1px hairline + 1px + 2px offset.
- Use `#f5f5f5` for secondary surfaces and inputs; `#fafafa` for sidebar and subtle variants.

### Don't

- Do not introduce chromatic brand colors beyond `#e7000b`.
- Do not use radius values other than 4 / 6 / 8px (円形が意味を持つものを除く).
- Do not skip the 1px hairline border on cards.
- Do not set body text below 14px or above `#666666` lightness.
- Do not apply gradients, coloured shadows, or accent fills.
- Do not use letter-spacing wider than 0.06em or tighter than -0.05em.

## Surfaces

| Level | Name | Value | Purpose |
| --- | --- | --- | --- |
| 0 | Canvas | `#f5f5f5` | Page background, broadest layer |
| 1 | Sidebar | `#fafafa` | Navigation surface, one step lighter than canvas |
| 2 | Card | `#ffffff` | Primary content container, brightest surface |
| 3 | Input Fill | `#f5f5f5` | Resting input field, matches canvas tone |

## Elevation

- **Card:** `--bh-shadow-card` — hairline + faint offset; flat but raised.
- **Button (filled):** none — relies on tonal contrast, not shadow.
- **Input (focus):** 1px solid `#e5e5e5` ring, no offset.

## データ色（情報を運ぶ色）

These colors carry information, not brand. They are allowed, and every repository's
deviation test must list them explicitly instead of flagging them.

| 用途 | 色 | 出典 |
| --- | --- | --- |
| Cycload 難易度 5 段階（快適 / 注意 / 避けたい / 押し歩き / 通れない） | `#16803c` `#eab308` `#ea6a0a` `#dc2626` `#111111` | `cycload/src/lib/difficulty.js` |
| Cycload 参照レイヤー（公認ルート / 専用道 / 車道レーン / 共用） | `#6a1b9a` `#1565c0` `#0e8a9e` `#607d8b` | `cycload/src/lib/cycleReference.js` |
| Cycload 通報カバレッジ | `#334155` | `cycload/src/components/MapView.jsx` |
| Oyster 優先度（高 / 中 / 低） | `#B3453A` `#B4771E` `#8E8B7E` | `oyster/src/client/Board.tsx` |
| Oyster Google ログインマーク（第三者ブランド） | `#EA4335` `#4285F4` `#FBBC05` `#34A853` | `oyster/src/client/AuthPage.tsx` |

- これらをブランド色・装飾色として使わない。地図・優先度・第三者ブランドの文脈に限る。
- 新しいデータ色を足すときは、先にこの表へ追加してから各リポジトリの許可リストを更新する。
- mask の `#e3e3e3`（現在の `--line`）のように、正本にない hex は逸脱として扱う。
  正本は `--bh-hairline: #e5e5e5`。

## Imagery

Minimal imagery — the system is almost entirely UI. No hero photography, no illustrations,
no decorative graphics. Icons are thin-stroke geometric marks at 1.5–2px stroke weight in
`#0a0a0a` or `#666666`, used sparingly as functional cues.

## Agent Prompt Guide

**Quick Color Reference**

- Canvas/background: `#f5f5f5`
- Card/surface: `#ffffff`
- Primary text: `#0a0a0a`
- Muted text: `#666666`
- Border: `#e5e5e5`
- Primary action: `#171717`
- Destructive / mark: `#e7000b`

**Example Component Prompts**

1. Dashboard stat card: white (`#ffffff`), 8px radius, 1px solid `#e5e5e5`, `--bh-shadow-card`, 20px padding. Label 12px uppercase `#666666`, value 36px Geist weight 600 `#0a0a0a` with -0.025em tracking.
2. Filled dark button: `#0a0a0a` background, `#fafafa` text, no border, 6px radius, padding 0 12px, 14px Geist weight 500, height 36px. No shadow.
3. Ghost secondary button: `#f5f5f5` background, `#0a0a0a` text, no border, 6px radius, same dimensions as the filled button.
4. Input field: `#f5f5f5` background, `#0a0a0a` text, placeholder `#666666`, no border at rest, 6px radius, padding 8px 10px, 14px weight 400. Focus: 1px solid `#e5e5e5`.
5. Badge: `#171717` background, `#fafafa` text, 4px radius, padding 2px 8px, 12px Geist weight 500.

## Design Philosophy

Three principles are visible in every token: (1) achromatic by default — color is absence,
not expression; (2) radius defines role — 8px surfaces, 6px controls, 4px small elements,
with circles reserved for elements where roundness carries meaning; (3) elevation is
whisper-quiet — hairlines in three strengths (strong / line / faint) and tonal contrast,
not dramatic shadows. The system is explicit and copyable; nothing is locked behind
abstraction.

## Similar Brands

- **Vercel** — monochromatic palette, geometric sans, pill buttons, tight display tracking.
- **Linear** — monochrome UI, a single accent for destructive states, hairline cards.
- **Radix UI** — developer-tool visual language, neutral surfaces, component-first docs.
- **Tailwind UI** — restrained palette, large radii on containers, minimal chrome.
- **Cal.com** — compact density, pill badges, achromatic-first with red reserved for errors.

## 使い方

- 値を読む: [`tokens.css`](./tokens.css)。
- コピーする: 使うトークンだけを各リポジトリの既存ファイルへ移す。`:root` を丸ごと
  読み込むための `<link>` は置かない。
- Tailwind v4 を使うサイトは、コピーした宣言を `@theme` の中へ入れる。値は変えない。
- 変更する: `tokens.css` とこの文書を同じ PR で直し、`rg` で一致を確認してから
  Cycload / Oyster / mask へ展開する。
