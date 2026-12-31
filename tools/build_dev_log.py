#!/usr/bin/env python3
"""開発ログページ (dev-log.html) の生成スクリプト。

各プロダクトのリポジトリにある docs/feature-log.md を取得し、
日付の新しい順に並べた静的 HTML ページ dev-log.html を生成する。
生成物をコミットする方式のため、サイトの実行時には外部リポジトリに依存しない。

使い方:
  python3 tools/build_dev_log.py
      各プロダクトの main ブランチから GitHub raw で取得して dev-log.html を生成する。

  python3 tools/build_dev_log.py --set cycload=/path/to/cycload/docs/feature-log.md
      指定プロダクトだけローカルファイルから読む（未マージ PR の内容を含める場合など）。

  python3 tools/build_dev_log.py --date 2026-12-26
      生成日を明示する（省略時は実行日）。

生成結果は作業ツリーに dev-log.html として残す（コミットは別途行う）。
"""

import argparse
import datetime
import html
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "dev-log.html"

# 取得元プロダクト。url は main ブランチの raw URL（記録取得用）、site は各プロダクトのサイト URL。
SOURCES = {
    "branchead": {
        "display": "branchead",
        "repo": "yf-1229/branchead",
        "url": "https://raw.githubusercontent.com/yf-1229/branchead/main/docs/feature-log.md",
        "site": "https://branchead.com/",
        "local": ROOT / "docs" / "feature-log.md",
    },
    "cycload": {
        "display": "Cycload",
        "repo": "yf-1229/cycload",
        "url": "https://raw.githubusercontent.com/yf-1229/cycload/main/docs/feature-log.md",
        "site": "https://cycload.branchead.com",
        "local": None,
    },
    "jouhou": {
        "display": "jouhou",
        "repo": "yf-1229/jouhou",
        "url": "https://raw.githubusercontent.com/yf-1229/jouhou/main/docs/feature-log.md",
        "site": "https://jouhou.branchead.com",
        "local": None,
    },
    "oyster": {
        "display": "Oyster",
        "repo": "yf-1229/oyster",
        "url": "https://raw.githubusercontent.com/yf-1229/oyster/main/docs/feature-log.md",
        "site": "https://oyster.branchead.com",
        "local": None,
    },
}

HEADING_RE = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s+—\s+(.+?)\s*$")
LABEL_RE = re.compile(r"^-\s+\*\*([^*]+)\*\*\s*[:：]\s*(.+)$")
BULLET_RE = re.compile(r"^-\s+(.+)$")
EFFECT_SECTION_RE = re.compile(r"^#{3,}\s*利用理由への効果\s*$")
ANY_HEADING_RE = re.compile(r"^#{1,6}\s")
ISSUE_RE = re.compile(r"#(\d+)")


def fetch_text(source, override, errors):
    """override (ローカルパス) があればそれを、なければ source の local、なければ raw URL から取得する。"""
    if override:
        path = Path(override)
        if not path.is_file():
            errors.append(f"{source}: 指定されたローカルファイルがありません: {path}")
            return None, f"ローカルコピー ({path})"
        return path.read_text(encoding="utf-8"), "ローカルコピー（未マージPRの内容を含む）"
    if source.get("local"):
        path = source["local"]
        if path.is_file():
            return path.read_text(encoding="utf-8"), f"このリポジトリの {path.relative_to(ROOT)}"
    url = source["url"]
    try:
        with urllib.request.urlopen(url, timeout=30) as res:
            return res.read().decode("utf-8"), f"GitHub main ({source['repo']})"
    except Exception as exc:  # 取得失敗は致命的にせず記録する
        errors.append(f"{source}: {url} の取得に失敗しました: {exc}")
        return None, f"GitHub main ({source['repo']}) — 取得失敗"


def parse_entries(text):
    """feature-log.md を (date, title, summary, effect, issue) のリストにパースする。"""
    entries = []
    current = None
    in_effect_section = False
    for line in text.splitlines():
        m = HEADING_RE.match(line)
        if m:
            if current:
                entries.append(current)
            current = {
                "date": m.group(1),
                "title": m.group(2),
                "name": "",
                "summary": "",
                "effect": "",
                "issue": "",
            }
            in_effect_section = False
            continue
        if current is None:
            continue
        if EFFECT_SECTION_RE.match(line):
            # 旧形式（ラベルなし）の「### 利用理由への効果」セクション
            in_effect_section = True
            continue
        if ANY_HEADING_RE.match(line):
            in_effect_section = False
            continue
        m = LABEL_RE.match(line)
        if m:
            label, body = m.group(1).strip(), m.group(2).strip()
            if label == "機能概要" or (label == "概要" and not current["summary"]):
                current["summary"] = body
            elif label == "機能名" and not current["name"]:
                current["name"] = body
            elif label == "利用理由への効果":
                current["effect"] = body
            elif label == "Issue" and not current["issue"]:
                current["issue"] = body
            continue
        m = BULLET_RE.match(line)
        if m:
            if in_effect_section:
                current["effect"] = (current["effect"] + " " + m.group(1).strip()).strip()
            elif not current["summary"] and not current["name"]:
                # ラベルなし形式（branchead 本体の旧エントリなど）の最初の bullet を概要として使う
                current["summary"] = m.group(1).strip()
    if current:
        entries.append(current)
    for e in entries:
        if not e["summary"]:
            e["summary"] = e["name"]
        if not e["issue"]:
            m = ISSUE_RE.search(e["title"])
            if m:
                e["issue"] = "#" + m.group(1)
    return entries


def esc(s):
    """HTML エスケープ + インラインコードの <code> 化。"""
    out = html.escape(s, quote=True)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", out)


def slugify(date, title):
    base = re.sub(r"[^0-9a-zA-Z぀-ヿ一-鿿]+", "-", title).strip("-")
    return f"log-{date.replace('-', '')}-{base[:40]}"


PAGE = """<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>開発ログ — branchead</title>
  <meta name="description" content="branchead と各プロダクト（Oyster / Cycload / jouhou）の開発ログを日付の新しい順にまとめたページ。各プロダクトのリポジトリの docs/feature-log.md から生成しています。">
  <link rel="canonical" href="https://branchead.com/dev-log.html">
  <meta name="theme-color" content="#f5f5f5">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="branchead">
  <meta property="og:title" content="開発ログ — branchead">
  <meta property="og:description" content="各プロダクトの開発ログを日付の新しい順にまとめたページ。">
  <meta property="og:url" content="https://branchead.com/dev-log.html">
  <meta property="og:image" content="https://branchead.com/assets/img/og.png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:image:type" content="image/png">
  <meta property="og:image:alt" content="branchead — Engineering Studio / Osaka">
  <meta property="og:locale" content="ja_JP">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="開発ログ — branchead">
  <meta name="twitter:description" content="各プロダクトの開発ログを日付の新しい順にまとめたページ。">
  <meta name="twitter:image" content="https://branchead.com/assets/img/og.png">
  <meta name="twitter:image:alt" content="branchead — Engineering Studio / Osaka">

  <link rel="icon" href="assets/img/favicon.svg" type="image/svg+xml">
  <link rel="apple-touch-icon" href="assets/img/apple-touch-icon.png">
  <link rel="manifest" href="site.webmanifest">
  <link rel="preload" href="assets/fonts/geist-400.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="preload" href="assets/fonts/geist-500.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="preload" href="assets/fonts/geist-600.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="stylesheet" href="assets/css/simple.css">
</head>
<body>
  <a class="skip" href="#content">本文へ</a>
  <p class="visually-hidden" id="live" aria-live="polite"></p>

  <div class="shell">
    <header class="head">
      <div class="head__inner">
        <a class="head__brand" href="/">branch<span>ead</span></a>
        <nav class="head__nav" aria-label="サイト内">
          <a href="/#products">プロダクト</a>
          <a href="/#studio">スタジオ</a>
          <a href="/#contact">連絡先</a>
          <a href="/dev-log.html">開発ログ</a>
        </nav>
        <i class="rivet" aria-hidden="true"></i>
        <i class="rivet rivet--br" aria-hidden="true"></i>
      </div>
    </header>

    <div class="layout">
      <main id="content" tabindex="-1">
        <h1 class="title">開発ログ</h1>
        <p class="lede">
          各プロダクトの開発記録を、日付の新しい順にまとめています。
          素材は各プロダクトのリポジトリにある <code>docs/feature-log.md</code> です。
        </p>

        <section aria-labelledby="log">
          <h2 id="log">記録<button class="anchor" type="button" data-anchor="log" aria-label="このセクションへのリンクをコピー">#</button></h2>
{filter}
          <ol class="log">
{entries}
          </ol>
        </section>

        <section aria-labelledby="sources">
          <h2 id="sources">このログについて<button class="anchor" type="button" data-anchor="sources" aria-label="このセクションへのリンクをコピー">#</button></h2>
          <p>
            このページは <code>tools/build_dev_log.py</code> で生成した静的ページです
            （生成日: {gen_date}）。実行時に外部リポジトリを参照しません。
            取得元と取得方法は以下のとおりです。
          </p>
          <ul class="points">
{sources}
          </ul>
          <p>
            最新の記録は各リポジトリの <code>docs/feature-log.md</code> が正です。
            更新は <code>python3 tools/build_dev_log.py</code> を実行して
            <code>dev-log.html</code> を再生成してください。
          </p>
        </section>
{cta}
      </main>

      <aside class="toc" aria-labelledby="toc-label">
        <p class="toc__label" id="toc-label">このページ</p>
        <ul>
{toc}
        </ul>
      </aside>
    </div>

    <footer class="foot">
      <p>© <span data-year>2026</span> branchead</p>
      <p>大阪</p>
    </footer>
  </div>

  <script src="assets/js/main.js" defer></script>
</body>
</html>
"""

ENTRY = """            <li class="log__item" id="{id_}" data-product="{product_key}">
              <p class="log__meta">
                <span class="tag">{product}</span>
                <time class="log__date" datetime="{date}">{date}</time>
                {issue}
                <a class="log__site" href="{site}">サイトを見る</a>
              </p>
              <h3 class="log__title">{title}</h3>
              {name}
              {body}
            </li>"""

SOURCE = """            <li>{display} — <a href="https://github.com/{repo}/blob/main/docs/feature-log.md">{repo}/docs/feature-log.md</a>（{how}、取得日 {gen_date}）</li>"""

FILTER = """          <div class="logfilter" role="group" aria-label="プロダクトで絞り込む">
            <button class="logfilter__btn" type="button" data-filter="all" aria-pressed="true">すべて（{total}）</button>
{buttons}
            <p class="logfilter__count" aria-live="polite">全 {total} 件を表示中</p>
          </div>"""

FILTER_BTN = """            <button class="logfilter__btn" type="button" data-filter="{key}" aria-pressed="false">{display}（{count}）</button>"""

CTA = """
        <p class="cta">
          <a class="cta__btn" href="/#products">プロダクトを見る</a>
          <a class="cta__btn cta__btn--ghost" href="/#contact">問い合わせ</a>
        </p>"""


def main():
    ap = argparse.ArgumentParser(description="dev-log.html を生成する")
    ap.add_argument("--set", action="append", default=[],
                    help="プロダクト名=ローカルの feature-log.md パス（未マージPRの内容を含める場合など）")
    ap.add_argument("--date", default=None, help="生成日 (YYYY-MM-DD)。省略時は今日。")
    args = ap.parse_args()

    overrides = {}
    for item in args.set:
        if "=" not in item:
            sys.exit(f"--set は name=path の形式で指定してください: {item}")
        name, path = item.split("=", 1)
        if name not in SOURCES:
            sys.exit(f"不明なプロダクト名です: {name}（候補: {', '.join(SOURCES)}）")
        overrides[name] = path

    gen_date = args.date or datetime.date.today().isoformat()

    errors = []
    all_entries = []
    source_lines = []
    for key, src in SOURCES.items():
        text, how = fetch_text(src, overrides.get(key), errors)
        if text is None:
            continue
        for e in parse_entries(text):
            e["product"] = src["display"]
            e["product_key"] = key
            e["site"] = src["site"]
            e["repo"] = src["repo"]
            all_entries.append(e)
        source_lines.append(SOURCE.format(
            display=src["display"], repo=src["repo"], how=esc(how), gen_date=gen_date))

    # 日付の新しい順、同じ日付ならプロダクト名順
    all_entries.sort(key=lambda e: (e["date"], e["product"]), reverse=True)

    # 絞り込みボタンは記録が存在するプロダクトのみ、SOURCES の順で
    counts = {}
    for e in all_entries:
        counts[e["product_key"]] = counts.get(e["product_key"], 0) + 1
    filter_buttons = [
        FILTER_BTN.format(key=key, display=esc(src["display"]), count=counts[key])
        for key, src in SOURCES.items() if counts.get(key)
    ]
    filter_html = FILTER.format(
        total=len(all_entries),
        buttons="\n".join(filter_buttons),
    )

    items = []
    toc = ['          <li><a href="#log">記録</a></li>']
    for e in all_entries:
        issue = f'<span class="log__issue">Issue {esc(e["issue"])}</span>' if e["issue"] else ""
        name = (f'<p class="log__name">機能名: {esc(e["name"])}</p>'
                if e["name"] and e["name"] not in e["title"] else "")
        summary_html = esc(e["summary"] or "（概要の記載なし）")
        if e["effect"]:
            # 「利用理由への効果」を先頭の目立つ要約にし、技術的な概要は折りたたむ
            body = (
                f'<p class="log__effect">利用理由への効果: {esc(e["effect"])}</p>\n'
                f'              <details class="log__details">\n'
                f'                <summary>技術的な概要</summary>\n'
                f'                <p class="log__sum">{summary_html}</p>\n'
                f'              </details>'
            )
        else:
            # 効果の記載がない旧項目は従来どおり概要を表示する
            body = f'<p class="log__sum">{summary_html}</p>'
        items.append(ENTRY.format(
            id_=slugify(e["date"], e["title"]),
            product_key=esc(e["product_key"]),
            product=esc(e["product"]),
            date=esc(e["date"]),
            issue=issue,
            site=esc(e["site"]),
            title=esc(e["title"]),
            name=name,
            body=body,
        ))
        toc.append(f'          <li class="toc__sub"><a href="#{slugify(e["date"], e["title"])}">'
                   f'{esc(e["date"][5:])} {esc(e["product"])}</a></li>')
    toc.append('          <li><a href="#sources">このログについて</a></li>')

    page = PAGE.format(
        gen_date=gen_date,
        filter=filter_html,
        entries="\n".join(items),
        sources="\n".join(source_lines),
        toc="\n".join(toc),
        cta=CTA,
    )
    OUTPUT.write_text(page, encoding="utf-8")

    print(f"生成しました: {OUTPUT.relative_to(ROOT)}（{len(all_entries)} 件、生成日 {gen_date}）")
    for err in errors:
        print(f"警告: {err}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
