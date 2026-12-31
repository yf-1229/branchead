#!/usr/bin/env python3
"""branchead サイトの静的検査スクリプト（標準ライブラリのみ）。

リポジトリルートで `python3 tools/check_site.py` を実行する。
問題があればその一覧を出して終了コード 1、問題なければ検査項目ごとに
OK を出して終了コード 0 を返す。

検査項目:
  1. index.html / dev-log.html / 404.html の参照（href / src / srcset、<picture><source> 含む）が
     実在ファイルを指す。外部URL・mailto:・#アンカーは除外。絶対パスはルート基準、
     相対パスは各HTML基準。https://branchead.com/... はローカルパスに変換して実在確認。
  2. .assetsignore で除外したファイルが配信ページ（index / dev-log / 404 / CSS / JS / manifest）
     から参照されていない。
  3. assets/css/simple.css の --ink / --ink-mid が --paper に対してコントラスト比 4.5:1 以上。
     --ink-faint が color: に使われていないこと。
  4. _headers が存在し、CSP に所定のディレクティブと nosniff があり、HSTS がないこと。
  5. sitemap.xml が妥当な XML で lastmod があること、index.html の JSON-LD が妥当で
     sameAs に jouhou リポジトリを含むこと、site.webmanifest が妥当な JSON であること。
  6. index.html / dev-log.html に og:image:width / height / type / alt と
     twitter:card / title / description / image があること。
  7. 404.html に canonical がなく noindex があり、アセット参照が絶対パスであること。
  8. 3ページの main#content に tabindex="-1" があり、index / dev-log に aria-live があること。
  9. インライン style= ・<style>・イベントハンドラ属性・外部オリジン読み込み
     （script / link / img / source の src / href / srcset）がないこと。
  10. アンカー整合: 3ページの <a href> の #fragment（同一ページ・相対ページ#fragment・
      https://branchead.com/...#fragment・/#fragment）が対象ページに実在する id を指すこと。
      fragment はパーセントエンコード済み（日本語 id 等）でもデコードしてから比較する。
      対象ページは PAGES 外の実在 HTML でも parse して id を取得する。
      各ページ内の id 重複がないこと。mailto:/tel:/外部URLの fragment は対象外。
      プロトコル相対（//host/...#fragment）は検査11で FAIL とするためここでは対象外。
      空 fragment（# のみ）は壊れたアンカーとして問題とする（現状には存在しない）。
  11. 外部リンク安全: <a href> が http:// で始まるもの・プロトコル相対（// で始まるもの）が
      ないこと（https 明示のみ許可）。target="_blank" のリンクに rel に noopener か
      noreferrer が含まれること。
  12. 配信面監査: リポジトリ内の全ファイル（.git・__pycache__・node_modules・.wrangler 等の
      一時ファイルを除く）が .assetsignore で除外されているか、公開許可リスト
      （PUBLIC_FILES に明示した公開ファイルのみ）のどちらかであること。
      どちらでもない内部ファイル（新規 .md/.py/.jsonc/.env 等）は FAIL。
      シンボリックリンクはリンク自体を FAIL とする（配信時にリンク先の内容が
      公開される恐れがあるため。rglob はリンク先ディレクトリに潜らないことに注意）。
      _headers は Cloudflare が消費する設定として明示的に許可する。
  13. トークン同期: series/tokens.css（正本）の角丸スケール --bh-r-surface / --bh-r-control /
      --bh-r-small と assets/css/simple.css の --r-surface / --r-control / --r-small が一致すること。
      罫線3段階（--bh-border-* と --border-*）も空白除去と小文字化をして比較できるため
      同期を確認する（16進カラーの大文字小文字の差は吸収）。
      色・影・タイポグラフィ・スペーシング等、形式が直接比較できないトークンは対象外。
  14. メタ・基本構造整合: index / dev-log の canonical が sitemap.xml の loc に対応すること
      （対応表 CANONICAL_SITEMAP で明示、双方向に一致）。3ページ全てに lang・title があり、
      index / dev-log に meta description があること（404 は noindex のため description
      要求から除外）。各ページの h1 がちょうど1つであること。全 <img> に alt 属性があること
      （空 alt は装飾画像として許容。現状のアイコン画像は空 alt で装飾扱い）。
  15. キャッシュ方針: Workers 静的アセットの _headers はマッチした複数ルールのヘッダーを
      結合する（同名ヘッダーはカンマ連結）ため、公開パスごとにシミュレートして
      「適用される Cache-Control がちょうど1つ」であることを検査する。
      HTML（/・/*.html）とルート直下メタ（robots.txt 等）は no-cache、
      /assets/* は public かつ上限つきの max-age（604800 秒以下）で immutable・no-cache 禁止
      （アセットのファイル名にハッシュを含まないため長期キャッシュは禁止）。
  16. フォント preload の妥当性: index / dev-log の <link rel="preload" as="font"> が実在する
      ファイルを指し crossorigin を持ち、simple.css の @font-face で宣言された全フォントと
      一致すること（逆に preload されていても @font-face にないものも不可）。
  17. a11y 基盤: simple.css に :focus-visible・prefers-reduced-motion・.skip:focus のルールが
      あり、各ページのスキップリンクがちょうど1つで飛び先 id が実在すること。
  18. JS の DOM シンク非使用: assets/js/main.js に innerHTML / outerHTML /
      insertAdjacentHTML / document.write / eval( / new Function( がないこと。
"""

from __future__ import annotations

import json
import posixpath
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["index.html", "dev-log.html", "404.html"]
CSS = "assets/css/simple.css"
JS = "assets/js/main.js"
MANIFEST = "site.webmanifest"
HEADERS = "_headers"
ASSETSIGNORE = ".assetsignore"
SITEMAP = "sitemap.xml"

BRANCHEAD_HOSTS = {"branchead.com", "www.branchead.com"}
SKIP_SCHEMES = ("mailto:", "tel:", "data:", "javascript:", "blob:")

# 検査12 で明示的に公開を許可するファイル（これ以外の非除外ファイルは配信事故とみなす。
# ディレクトリのワイルドカードは使わず、公開ファイルを1件ずつ列挙する。
# _headers は Cloudflare Pages/Workers が消費するセキュリティヘッダー設定であり、
# ブラウザには本文としては返らず配信して安全な設定ファイルのため許可する）
PUBLIC_FILES = {
    "index.html", "dev-log.html", "404.html",
    "robots.txt", "sitemap.xml", "site.webmanifest", "_headers",
    "assets/css/simple.css", "assets/js/main.js",
    "assets/fonts/geist-400.woff2", "assets/fonts/geist-500.woff2",
    "assets/fonts/geist-600.woff2",
    "assets/img/favicon.svg", "assets/img/apple-touch-icon.png",
    "assets/img/icon-192.png", "assets/img/icon-512.png",
    "assets/img/icon-maskable-512.png", "assets/img/og.png",
    "screenshots/cycload-home.png", "screenshots/cycload-home.webp",
    "screenshots/oclabo-icon.png", "screenshots/mask-icon.svg",
    "screenshots/jouhou-icon.svg",
}

# 検査12 でファイル探索から除く一時ディレクトリ（.git と検査実行時に生じるキャッシュ等）
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".wrangler"}

# 検査14 の canonical と sitemap.xml の loc の対応表（双方向に一致すること）
CANONICAL_SITEMAP = {
    "index.html": "https://branchead.com/",
    "dev-log.html": "https://branchead.com/dev-log.html",
}


# ---------------------------------------------------------------- HTML 解析

class PageParser(HTMLParser):
    """1枚の HTML から参照・メタ・構造を集める。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.refs = []           # (行, tag, attr, 生の参照値) srcset は候補ごとに分解
        self.metas = []          # (行, attrs)
        self.links = []          # (行, attrs)
        self.mains = []          # (行, attrs)
        self.aria_live = []      # (行, attrs)
        self.a_tags = []         # (行, attrs) <a> の全属性（アンカー・外部リンク検査用）
        self.ids = []            # (行, id値)
        self.imgs = []           # (行, attrs)
        self.html_attrs = {}     # <html> の属性（lang 検査用）
        self.titles = []         # (行, テキスト)
        self.h1_count = 0
        self.style_tag_count = 0
        self.inline_styles = []  # (行, tag)
        self.event_handlers = []  # (行, tag, 属性名)
        self.ldjson = []         # (行, テキスト)
        self._ldjson_buf = None
        self._ldjson_line = 0
        self._title_buf = None
        self._title_line = 0

    def handle_starttag(self, tag, attrs):
        self._common(tag, attrs)
        if tag == "style":
            self.style_tag_count += 1
        if tag == "script" and dict(attrs).get("type", "").lower() == "application/ld+json":
            self._ldjson_buf = []
            self._ldjson_line = self.getpos()[0]
        if tag == "html" and not self.html_attrs:
            self.html_attrs = dict(attrs)
        if tag == "title":
            self._title_buf = []
            self._title_line = self.getpos()[0]
        if tag == "h1":
            self.h1_count += 1

    def _common(self, tag, attrs):
        line = self.getpos()[0]
        d = dict(attrs)
        for attr in ("href", "src", "data", "poster"):
            if attr in d and d[attr]:
                self.refs.append((line, tag, attr, d[attr]))
        if "srcset" in d and d["srcset"]:
            for cand in d["srcset"].split(","):
                cand = cand.strip()
                if cand:
                    self.refs.append((line, tag, "srcset", cand.split()[0]))
        if "style" in d:
            self.inline_styles.append((line, tag))
        for name, _ in attrs:
            if name.lower().startswith("on") and len(name) > 2:
                self.event_handlers.append((line, tag, name))
        if "aria-live" in d:
            self.aria_live.append((line, d))
        if "id" in d and d["id"]:
            self.ids.append((line, d["id"]))
        if tag == "a":
            self.a_tags.append((line, d))
        elif tag == "img":
            self.imgs.append((line, d))
        elif tag == "meta":
            self.metas.append((line, d))
        elif tag == "link":
            self.links.append((line, d))
        elif tag == "main":
            self.mains.append((line, d))

    def handle_data(self, data):
        if self._ldjson_buf is not None:
            self._ldjson_buf.append(data)
        if self._title_buf is not None:
            self._title_buf.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._ldjson_buf is not None:
            self.ldjson.append((self._ldjson_line, "".join(self._ldjson_buf)))
            self._ldjson_buf = None
        if tag == "title" and self._title_buf is not None:
            self.titles.append((self._title_line, "".join(self._title_buf).strip()))
            self._title_buf = None


def parse_page(rel):
    text = (ROOT / rel).read_text(encoding="utf-8")
    parser = PageParser()
    parser.feed(text)
    parser.close()
    return text, parser


def local_ref(raw, base_dir):
    """参照値をリポジトリ相対パスに変換する。ローカル参照でなければ None。

    外部URL・mailto: 等・#アンカーは None。https://branchead.com/... はローカルパスに変換。
    """
    v = raw.strip()
    if not v or v.startswith("#"):
        return None
    low = v.lower()
    if "://" in v:
        p = urlsplit(v)
        if p.scheme not in ("http", "https"):
            return None
        if p.netloc.lower() not in BRANCHEAD_HOSTS:
            return None
        path = p.path
    elif low.startswith(SKIP_SCHEMES):
        return None
    else:
        path = v
    path = path.split("#", 1)[0].split("?", 1)[0]
    if not path:
        path = "/"
    if path.startswith("/"):
        rel = path.lstrip("/")
    else:
        rel = posixpath.normpath(posixpath.join(base_dir, path))
    if rel in ("", "."):
        rel = "index.html"
    if rel.endswith("/"):
        rel += "index.html"
    return rel


# ---------------------------------------------------------------- コントラスト

def _lin(c8):
    c = c8 / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast_ratio(fg, bg):
    """WCAG 2.x のコントラスト比。"""
    l1, l2 = luminance(fg), luminance(bg)
    if l1 < l2:
        l1, l2 = l2, l1
    return (l1 + 0.05) / (l2 + 0.05)


def _hex_of(token_value):
    m = re.search(r"#([0-9a-fA-F]{6})\b", token_value or "")
    return "#" + m.group(1) if m else None


# ---------------------------------------------------------------- 各検査

def check_refs_exist():
    """1. 配信ページの参照が実在ファイルを指すか。"""
    problems = []
    detail = []
    for page in PAGES:
        _, p = parse_page(page)
        base = posixpath.dirname(page)
        n = 0
        for line, tag, attr, raw in p.refs:
            rel = local_ref(raw, base)
            if rel is None:
                continue
            n += 1
            if not (ROOT / rel).is_file():
                problems.append(f'{page}:{line} <{tag} {attr}="{raw}"> -> {rel} が存在しない')
        detail.append(f"{page} {n}件")
    return problems, ", ".join(detail)


def _load_assetsignore():
    entries = []
    for line in (ROOT / ASSETSIGNORE).read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            entries.append(s)
    return entries


def check_assetsignore(excluded):
    """2. .assetsignore 除外ファイルが配信ページから参照されていないか。"""
    problems = []
    refs_by_file = {}

    for page in PAGES:
        _, p = parse_page(page)
        base = posixpath.dirname(page)
        refs_by_file[page] = [
            (line, rel, raw)
            for line, tag, attr, raw in p.refs
            if (rel := local_ref(raw, base)) is not None
        ]

    css_text = (ROOT / CSS).read_text(encoding="utf-8")
    refs_by_file[CSS] = []
    for m in re.finditer(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", css_text):
        rel = local_ref(m.group(1), posixpath.dirname(CSS))
        if rel is not None:
            refs_by_file[CSS].append((css_text.count("\n", 0, m.start()) + 1, rel, m.group(1)))

    js_text = (ROOT / JS).read_text(encoding="utf-8")
    refs_by_file[JS] = []
    for m in re.finditer(r"""["']([/A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)+)["']""", js_text):
        rel = local_ref(m.group(1), posixpath.dirname(JS))
        if rel is not None:
            refs_by_file[JS].append((js_text.count("\n", 0, m.start()) + 1, rel, m.group(1)))

    manifest = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))
    refs_by_file[MANIFEST] = [
        (0, rel, icon.get("src", ""))
        for icon in manifest.get("icons", [])
        if (rel := local_ref(icon.get("src", ""), "")) is not None
    ]

    total = 0
    for fname, refs in refs_by_file.items():
        for line, rel, raw in refs:
            total += 1
            for entry in excluded:
                if rel == entry or rel.startswith(entry + "/"):
                    problems.append(f"{fname}:{line} の参照 {raw} -> {rel} は .assetsignore の '{entry}' で除外済み")
    return problems, f"{len(refs_by_file)} ファイル / {total} 参照を検査"


def check_contrast():
    """3. 文字色トークンのコントラスト比と --ink-faint の color 使用。"""
    css = (ROOT / CSS).read_text(encoding="utf-8")
    nocom = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    root_block = re.search(r":root\s*\{(.*?)\}", nocom, re.S)
    tokens = {}
    if root_block:
        for m in re.finditer(r"--([\w-]+)\s*:\s*([^;]+);", root_block.group(1)):
            tokens[m.group(1)] = m.group(2).strip()
    problems = []
    paper = _hex_of(tokens.get("paper", ""))
    ink = _hex_of(tokens.get("ink", ""))
    ink_mid = _hex_of(tokens.get("ink-mid", ""))
    faint = _hex_of(tokens.get("ink-faint", ""))
    if not (paper and ink and ink_mid):
        problems.append(f":root の --paper / --ink / --ink-mid が読めない: {tokens}")
        return problems, ""
    ratios = []
    for name, hexv in (("--ink", ink), ("--ink-mid", ink_mid)):
        r = contrast_ratio(hexv, paper)
        ratios.append(f"{name} {hexv} on {paper} = {r:.2f}:1")
        if r < 4.5:
            problems.append(f"{name} {hexv} の {paper} に対するコントラスト比 {r:.2f}:1 が 4.5:1 未満")
    if faint:
        for m in re.finditer(r"(?<![\w-])color\s*:\s*([^;}]+)", nocom):
            val = m.group(1).strip()
            resolved = val
            vm = re.fullmatch(r"var\(--([\w-]+)\)", val)
            if vm and vm.group(1) in tokens:
                resolved = tokens[vm.group(1)]
            hv = _hex_of(resolved)
            if val == "var(--ink-faint)" or (hv and hv.lower() == faint.lower()):
                line = nocom.count("\n", 0, m.start()) + 1
                problems.append(f"simple.css:{line} で color: に --ink-faint ({faint}) が使われている: color: {val}")
    return problems, "; ".join(ratios) + (f"; --ink-faint {faint}" if faint else "")


def check_headers():
    """4. _headers のセキュリティヘッダー。"""
    path = ROOT / HEADERS
    if not path.is_file():
        return ["_headers が存在しない"], ""
    text = path.read_text(encoding="utf-8")
    problems = []
    csp = " ".join(
        line.strip() for line in text.splitlines()
        if line.strip().lower().startswith("content-security-policy:")
    )
    for directive in (
        "default-src 'self'", "script-src 'self'", "style-src 'self'",
        "object-src 'none'", "base-uri 'self'", "form-action 'none'",
        "frame-ancestors 'none'",
    ):
        if directive not in csp:
            problems.append(f"Content-Security-Policy に '{directive}' がない")
    if not re.search(r"x-content-type-options\s*:\s*nosniff", text, re.I):
        problems.append("X-Content-Type-Options: nosniff がない")
    if re.search(r"strict-transport-security", text, re.I):
        problems.append("HSTS (Strict-Transport-Security) が含まれている（現方針では含めない）")
    return problems, "CSP 7ディレクティブ + nosniff、HSTS 非含有を確認"


def check_metadata():
    """5. sitemap.xml / JSON-LD / site.webmanifest の妥当性。"""
    problems = []
    detail = []
    try:
        tree = ET.parse(ROOT / SITEMAP)
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        root = tree.getroot()
        locs = root.findall(f".//{ns}loc")
        lastmods = root.findall(f".//{ns}lastmod")
        if not lastmods:
            problems.append("sitemap.xml に lastmod がない")
        detail.append(f"sitemap.xml: url {len(locs)}件 / lastmod {len(lastmods)}件")
    except ET.ParseError as e:
        problems.append(f"sitemap.xml の XML パース失敗: {e}")

    _, p = parse_page("index.html")
    if not p.ldjson:
        problems.append("index.html に JSON-LD (script type=application/ld+json) がない")
    for line, text in p.ldjson:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            problems.append(f"index.html:{line} JSON-LD の JSON パース失敗: {e}")
            continue
        same_as = data.get("sameAs") or []
        if not any("github.com/yf-1229/jouhou" in str(s) for s in same_as):
            problems.append(f"index.html:{line} JSON-LD の sameAs に jouhou リポジトリが含まれていない")
    if p.ldjson:
        detail.append(f"JSON-LD: {len(p.ldjson)}ブロック妥当")

    try:
        json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))
        detail.append("site.webmanifest: 妥当な JSON")
    except json.JSONDecodeError as e:
        problems.append(f"site.webmanifest の JSON パース失敗: {e}")
    return problems, ", ".join(detail)


def check_og_twitter():
    """6. index / dev-log の OGP・Twitter メタ完備。"""
    problems = []
    required = (
        "og:image:width", "og:image:height", "og:image:type", "og:image:alt",
        "twitter:card", "twitter:title", "twitter:description", "twitter:image",
    )
    for page in ("index.html", "dev-log.html"):
        _, p = parse_page(page)
        props = {}
        for _, d in p.metas:
            key = d.get("property") or d.get("name")
            if key:
                props[key] = d.get("content", "")
        missing = [k for k in required if not props.get(k)]
        if missing:
            problems.append(f"{page}: 欠落 {', '.join(missing)}")
    return problems, "index.html / dev-log.html 各8項目を確認"


def check_404():
    """7. 404.html: canonical なし・noindex あり・アセット参照が絶対パス。"""
    problems = []
    _, p = parse_page("404.html")
    if any(d.get("rel") == "canonical" for _, d in p.links):
        problems.append("404.html に canonical がある（方針上つけない）")
    robots = [d.get("content", "") for _, d in p.metas if d.get("name") == "robots"]
    if not any("noindex" in r for r in robots):
        problems.append("404.html に noindex がない")
    base = posixpath.dirname("404.html")
    for line, tag, attr, raw in p.refs:
        if local_ref(raw, base) is None:
            continue
        if not raw.strip().startswith("/"):
            problems.append(f'404.html:{line} <{tag} {attr}="{raw}"> が相対パス（絶対パスにすべき）')
    return problems, "canonical なし / noindex あり / 参照は絶対パスのみ"


def check_structure():
    """8. main#content の tabindex と aria-live ライブリージョン。"""
    problems = []
    for page in PAGES:
        _, p = parse_page(page)
        mains = [d for _, d in p.mains if d.get("id") == "content"]
        if not mains:
            problems.append(f"{page}: main#content がない")
        elif mains[0].get("tabindex") != "-1":
            problems.append(f'{page}: main#content に tabindex="-1" がない')
    for page in ("index.html", "dev-log.html"):
        _, p = parse_page(page)
        if not p.aria_live:
            problems.append(f"{page}: aria-live ライブリージョンがない")
    return problems, "3ページの main#content tabindex + index/dev-log の aria-live を確認"


def check_hygiene():
    """9. インライン style / <style> / イベントハンドラ / 外部オリジン読み込みがないか。"""
    problems = []
    for page in PAGES:
        _, p = parse_page(page)
        for line, tag in p.inline_styles:
            problems.append(f"{page}:{line} <{tag}> にインライン style 属性がある")
        if p.style_tag_count:
            problems.append(f"{page}: <style> タグが {p.style_tag_count} 件ある")
        for line, tag, name in p.event_handlers:
            problems.append(f"{page}:{line} <{tag}> にイベントハンドラ属性 {name} がある")
        for line, tag, attr, raw in p.refs:
            if tag not in ("script", "link", "img", "source"):
                continue
            v = raw.strip()
            if v.lower().startswith(("http://", "https://")):
                host = urlsplit(v).netloc.lower()
                if host not in BRANCHEAD_HOSTS:
                    problems.append(f'{page}:{line} <{tag} {attr}> が外部オリジンを読み込む: {v}')
    return problems, "3ページで style= / <style> / on* / 外部オリジン src・href を検査"


# ---------------------------------------------------------------- 追加検査 10-14

def _id_set_loader():
    """対象ページの id 集合を遅延取得する関数を返す（PAGES 外の実在 HTML も parse する）。"""
    cache = {}

    def ids_of(rel):
        if rel not in cache:
            _, p = parse_page(rel)
            cache[rel] = {i for _, i in p.ids}
        return cache[rel]

    return ids_of


def _anchor_target(raw, page):
    """href のうちアンカー検査の対象となるものについて (対象ページ, fragment, 生のhref) を返す。

    対象外（外部URL・mailto: 等・fragment なし）は None。
    同一ページの fragment（#foo）は対象ページを現在の page とする。
    プロトコル相対（//host/...#fragment）は検査11で FAIL にするためここでは対象外とする。
    """
    v = raw.strip()
    if "#" not in v:
        return None
    if v.startswith("//"):
        # プロトコル相対URL（//host/...#frag）は検査11で FAIL とするためアンカー検査対象外
        return None
    low = v.lower()
    if low.startswith(SKIP_SCHEMES):
        return None
    if "://" in v:
        p = urlsplit(v)
        if p.scheme not in ("http", "https"):
            return None
        if p.netloc.lower() not in BRANCHEAD_HOSTS:
            return None
        path, frag = p.path, p.fragment
    else:
        path, frag = v.split("#", 1)
    if not frag:
        # 空 fragment（# のみ）は壊れたアンカーとして問題にする
        return (None, "", raw)
    base_dir = posixpath.dirname(page)
    path = path.split("?", 1)[0]
    if not path:
        rel = page
    elif path.startswith("/"):
        rel = path.lstrip("/")
    else:
        rel = posixpath.normpath(posixpath.join(base_dir, path))
    if rel in ("", "."):
        rel = "index.html"
    if rel.endswith("/"):
        rel += "index.html"
    return (rel, frag, raw)


def check_anchors():
    """10. #fragment の実在と id 重複。"""
    problems = []
    ids_of = _id_set_loader()
    n_checked = 0
    for page in PAGES:
        _, p = parse_page(page)
        seen = {}
        for line, i in p.ids:
            seen.setdefault(i, []).append(line)
        for i, lines in seen.items():
            if len(lines) > 1:
                problems.append(f"{page}: id '{i}' が重複（行 {', '.join(map(str, lines))}）")
        for line, d in p.a_tags:
            href = d.get("href", "")
            tgt = _anchor_target(href, page)
            if tgt is None:
                continue
            rel, frag, raw = tgt
            n_checked += 1
            if rel is None:
                problems.append(f'{page}:{line} <a href="{raw}"> は空 fragment（# のみ）でアンカー先がない')
                continue
            if not rel.endswith(".html"):
                continue
            if not (ROOT / rel).is_file():
                continue  # ページ自体の不存在は検査1の担当
            ids = ids_of(rel)
            # パーセントエンコード済み fragment（日本語 id 等）はデコードしてから比較
            if frag not in ids and unquote(frag) not in ids:
                problems.append(f'{page}:{line} <a href="{raw}"> の fragment #{frag} が {rel} に存在しない')
    return problems, f"{n_checked} 件の fragment を検査、id 重複なし"


def check_external_links():
    """11. http:// ・プロトコル相対リンク禁止と target=_blank の rel。"""
    problems = []
    n_ext = 0
    n_blank = 0
    for page in PAGES:
        _, p = parse_page(page)
        for line, d in p.a_tags:
            href = d.get("href", "")
            if href.lower().startswith("http://"):
                problems.append(f'{page}:{line} <a href="{href}"> が http:// で始まる（https のみ許可）')
            if href.startswith("//"):
                problems.append(f'{page}:{line} <a href="{href}"> がプロトコル相対（// で始まる）ため https 明示が必要')
            if href.startswith("https://") or href.startswith("http://"):
                host = urlsplit(href).netloc.lower()
                if host not in BRANCHEAD_HOSTS:
                    n_ext += 1
            if (d.get("target") or "").lower() == "_blank":
                n_blank += 1
                rel = (d.get("rel") or "").lower().split()
                if not any(r in ("noopener", "noreferrer") for r in rel):
                    problems.append(f'{page}:{line} <a href="{href}" target="_blank"> に rel="noopener"（または noreferrer）がない')
    return problems, f"外部リンク {n_ext} 件、target=_blank {n_blank} 件を検査"


def check_delivery_surface():
    """12. 全ファイルが .assetsignore 除外か公開許可リストのどちらかであること。"""
    excluded = _load_assetsignore()

    def is_excluded(rel):
        for entry in excluded:
            if rel == entry or rel.startswith(entry + "/"):
                return True
        return False

    problems = []
    n_public = 0
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT).as_posix()
        if any(part in SKIP_DIRS for part in rel.split("/")):
            continue
        # シンボリックリンクは配信時に中身が展開されるため、リンク自体を検出する
        # （rglob はリンク先ディレクトリに潜らないため、ここで止める）
        if path.is_symlink():
            problems.append(f"{rel} はシンボリックリンク（配信時にリンク先の内容が公開される恐れ）")
            continue
        if not path.is_file():
            continue
        if is_excluded(rel):
            continue
        if rel in PUBLIC_FILES:
            n_public += 1
            continue
        problems.append(f"{rel} は .assetsignore で除外されておらず公開許可リストにもない（内部ファイルの配信事故の恐れ）")
    return problems, f"公開許可 {n_public} ファイル + .assetsignore 除外で全ファイルをカバー"


def _root_tokens(css_text):
    """:root ブロック（先頭のもの）のカスタムプロパティを返す。"""
    nocom = re.sub(r"/\*.*?\*/", "", css_text, flags=re.S)
    m = re.search(r":root\s*\{(.*?)\}", nocom, re.S)
    tokens = {}
    if m:
        for t in re.finditer(r"--([\w-]+)\s*:\s*([^;]+);", m.group(1)):
            tokens[t.group(1)] = t.group(2).strip()
    return tokens


def check_token_sync():
    """13. series/tokens.css と assets/css/simple.css の角丸（と罫線）トークン同期。"""
    tokens = _root_tokens((ROOT / "series/tokens.css").read_text(encoding="utf-8"))
    local = _root_tokens((ROOT / CSS).read_text(encoding="utf-8"))
    # (正本のトークン名, simple.css のローカル変数名) の対応
    pairs = [
        ("bh-r-surface", "r-surface"),
        ("bh-r-control", "r-control"),
        ("bh-r-small", "r-small"),
        # 罫線3段階も値の形式が同じ（rgba は空白差のみ）なので空白除去で比較できる
        ("bh-border-strong", "border-strong"),
        ("bh-border-line", "border-line"),
        ("bh-border-faint", "border-faint"),
    ]
    problems = []
    detail = []
    for canon, loc in pairs:
        cv = tokens.get(canon)
        lv = local.get(loc)
        if cv is None or lv is None:
            problems.append(f"トークン同期: --{canon} または --{loc} が読めない（正本: {cv}, local: {lv}）")
            continue
        # 空白を除去し小文字化して比較（rgba(23, 23, 23, 0.06) 等の表記ゆれと
        # 16進カラーの大文字小文字の差（#E5E5E5 / #e5e5e5）を吸収）
        if re.sub(r"\s+", "", cv).lower() != re.sub(r"\s+", "", lv).lower():
            problems.append(f"トークン不一致: series/tokens.css --{canon}: {cv} と simple.css --{loc}: {lv}")
        else:
            detail.append(f"--{canon}=--{loc}={cv}")
    return problems, "; ".join(detail)


def check_meta_structure():
    """14. canonical/sitemap 対応・lang/title/description・h1・img alt。"""
    problems = []
    detail = []
    # canonical と sitemap の対応（双方向）
    try:
        tree = ET.parse(ROOT / SITEMAP)
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        locs = {loc.text.strip() for loc in tree.getroot().findall(f".//{ns}loc") if loc.text}
    except ET.ParseError as e:
        locs = set()
        problems.append(f"sitemap.xml の XML パース失敗: {e}")
    for page, canon_url in CANONICAL_SITEMAP.items():
        _, p = parse_page(page)
        canonicals = [d.get("href", "") for _, d in p.links if d.get("rel") == "canonical"]
        if not canonicals:
            problems.append(f"{page}: canonical がない（対応表では {canon_url}）")
        elif canonicals[0] != canon_url:
            problems.append(f"{page}: canonical {canonicals[0]} が対応表の {canon_url} と違う")
        elif canon_url not in locs:
            problems.append(f"{page}: canonical {canon_url} が sitemap.xml の loc にない")
    extra = locs - set(CANONICAL_SITEMAP.values())
    if extra:
        problems.append(f"sitemap.xml に canonical 対応表にない loc がある: {sorted(extra)}")
    detail.append(f"canonical/sitemap 対応 {len(CANONICAL_SITEMAP)} 件")

    for page in PAGES:
        text, p = parse_page(page)
        if not (p.html_attrs.get("lang") or "").strip():
            problems.append(f"{page}: <html> に lang 属性がない")
        titles = [t for _, t in p.titles if t]
        if len(titles) != 1:
            problems.append(f"{page}: <title> がちょうど1つでない（{len(titles)} 件）")
        if page != "404.html":
            # 404 は noindex のため検索結果に description が出ない。現状のままとし
            # description 要求からは除外する（追加しても効果がなく最小変更を優先）
            descs = [d.get("content", "") for _, d in p.metas
                     if d.get("name") == "description" and d.get("content", "").strip()]
            if not descs:
                problems.append(f"{page}: meta description がない")
        if p.h1_count != 1:
            problems.append(f"{page}: h1 が {p.h1_count} 個（ちょうど1つにすべき）")
        for line, d in p.imgs:
            if "alt" not in d:
                problems.append(f'{page}:{line} <img src="{d.get("src", "")}"> に alt 属性がない（空 alt は装飾として許容）')
        detail.append(f"{page}: lang/title/h1/img alt OK")
    return problems, "; ".join(detail)


# ---------------------------------------------------------------- 追加検査 15-18

def _parse_headers_blocks():
    """_headers を (パス, {ヘッダー名lower: 値}) のブロック列に分解する。コメント行は無視。"""
    blocks = []
    path = None
    headers = {}
    for line in (ROOT / HEADERS).read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if not line.startswith((" ", "\t")):
            if path is not None:
                blocks.append((path, headers))
            path = s
            headers = {}
        elif ":" in s:
            name, _, value = s.partition(":")
            headers[name.strip().lower()] = value.strip()
    if path is not None:
        blocks.append((path, headers))
    return blocks


def _headers_pattern_match(pattern, path):
    """Cloudflare _headers のパスパターンマッチを模倣する（splat * は任意文字列にマッチ）。"""
    regex = "^" + ".*".join(re.escape(part) for part in pattern.split("*")) + "$"
    return re.match(regex, path) is not None


def _cache_controls_for(path, blocks):
    """要求パスにマッチする全ブロックが適用する Cache-Control 値のリスト（結合動作の模倣）。"""
    return [
        headers["cache-control"]
        for pattern, headers in blocks
        if _headers_pattern_match(pattern, path) and "cache-control" in headers
    ]


def check_cache_headers():
    """15. キャッシュ方針: 公開パスごとに適用される Cache-Control がちょうど1つであること。

    Workers 静的アセットの _headers はマッチした複数ルールのヘッダーを結合する
    （同名ヘッダーはカンマ連結される）ため、/* と /assets/* の両方に Cache-Control が
    あるとアセット応答に no-cache と max-age が重複適用される。パス別ルール分割で
    応答クラスごとに1つだけマッチする構造を強制する。
    """
    blocks = _parse_headers_blocks()
    problems = []
    detail = []
    if not any(pattern == "/*" for pattern, _ in blocks):
        problems.append("_headers に /* ブロックがない（セキュリティヘッダーの全パス適用のため必須）")

    # 検査対象の要求パス: 公開許可リストの全ファイル + ルート "/"
    test_paths = ["/"] + ["/" + f for f in sorted(PUBLIC_FILES) if f != HEADERS]
    n_asset = 0
    for path in test_paths:
        ccs = _cache_controls_for(path, blocks)
        if len(ccs) == 0:
            problems.append(f"{path}: マッチする Cache-Control ルールが0件（キャッシュ方針が不定）")
            continue
        if len(ccs) > 1:
            problems.append(f"{path}: Cache-Control が {len(ccs)} 件マッチして重複適用される（値: {ccs}）。結合で no-cache 等が混入する恐れがある")
            continue
        cc = ccs[0]
        low = cc.lower()
        if path == "/" or path.endswith(".html"):
            if "no-cache" not in low:
                problems.append(f"{path} (HTML) の Cache-Control に no-cache がない: {cc}")
        elif path.startswith("/assets/"):
            n_asset += 1
            if "no-cache" in low:
                problems.append(f"{path} (アセット) の Cache-Control に no-cache が含まれる: {cc}")
            if "public" not in low:
                problems.append(f"{path} (アセット) の Cache-Control に public がない: {cc}")
            m = re.search(r"max-age=(\d+)", cc, re.I)
            if not m:
                problems.append(f"{path} (アセット) の Cache-Control に max-age がない: {cc}")
            elif int(m.group(1)) > 604800:
                problems.append(f"{path} (アセット) の max-age={m.group(1)} が長すぎる（上限 604800 秒。ファイル名にハッシュがないため長期キャッシュは不可）")
            if "immutable" in low:
                problems.append(f"{path} (アセット) の Cache-Control に immutable がある（ファイル名にハッシュがないため禁止）: {cc}")
        else:
            # ルート直下のメタファイル（robots.txt / sitemap.xml / site.webmanifest）と
            # /screenshots/* は更新を即座に反映させるため no-cache を意図する
            if "no-cache" not in low:
                problems.append(f"{path} (メタ/スクリーンショット) の Cache-Control に no-cache がない: {cc}")
    detail.append(f"{len(test_paths)} 公開パスをシミュレートし各1件のみマッチ（アセット {n_asset} 件は public max-age・no-cache/immutable なし）")
    return problems, "; ".join(detail)


def check_font_preload():
    """16. フォント preload の実在・crossorigin・@font-face 宣言との一致。"""
    css = (ROOT / CSS).read_text(encoding="utf-8")
    fontface_files = set()
    for m in re.finditer(r"@font-face\s*\{[^}]*?url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", css, re.S):
        rel = local_ref(m.group(1), posixpath.dirname(CSS))
        if rel:
            fontface_files.add(rel)
    problems = []
    detail = []
    for page in ("index.html", "dev-log.html"):
        _, p = parse_page(page)
        preloaded = []
        for line, d in p.links:
            rel_attr = (d.get("rel") or "").lower().split()
            if "preload" in rel_attr and (d.get("as") or "").lower() == "font":
                href = d.get("href", "")
                rel = local_ref(href, posixpath.dirname(page))
                preloaded.append((line, href, rel, d))
                if rel is None or not (ROOT / rel).is_file():
                    problems.append(f"{page}:{line} preload のフォント {href} が実在しない")
                    continue
                if "crossorigin" not in d:
                    problems.append(f"{page}:{line} preload のフォント {href} に crossorigin がない（フォントは CORS モードが必須）")
                if rel not in fontface_files:
                    problems.append(f"{page}:{line} preload の {rel} が simple.css の @font-face で宣言されていない")
        pre_set = {rel for _, _, rel, _ in preloaded if rel}
        missing = fontface_files - pre_set
        if missing:
            problems.append(f"{page}: @font-face 宣言フォントで preload されていないものがある: {sorted(missing)}")
        detail.append(f"{page}: preload {len(preloaded)} 件 / @font-face {len(fontface_files)} 件")
    return problems, "; ".join(detail)


def check_a11y_basics():
    """17. a11y 基盤: focus-visible / reduced-motion / スキップリンクの実在。"""
    css = (ROOT / CSS).read_text(encoding="utf-8")
    problems = []
    detail = []
    if not re.search(r":focus-visible\s*\{", css):
        problems.append("simple.css に :focus-visible のルールがない（フォーカス可視性）")
    if not re.search(r"@media\s*\(\s*prefers-reduced-motion\s*:\s*reduce\s*\)", css):
        problems.append("simple.css に prefers-reduced-motion の media ブロックがない")
    if not re.search(r"\.skip\s*\{", css) or not re.search(r"\.skip:focus", css):
        problems.append("simple.css に .skip と .skip:focus のルールがない（スキップリンクをフォーカスで出現させるため）")
    detail.append("focus-visible / reduced-motion / .skip:focus を確認")
    for page in PAGES:
        _, p = parse_page(page)
        skips = [(line, d) for line, d in p.a_tags if "skip" in (d.get("class") or "").split()]
        if len(skips) != 1:
            problems.append(f"{page}: スキップリンクがちょうど1つでない（{len(skips)} 件）")
            continue
        line, d = skips[0]
        href = d.get("href", "")
        if not href.startswith("#") or len(href) < 2:
            problems.append(f"{page}:{line} スキップリンクの href が #id でない: {href}")
            continue
        ids = {i for _, i in p.ids}
        if href[1:] not in ids:
            problems.append(f"{page}:{line} スキップリンクの飛び先 {href} がページ内に存在しない")
        else:
            detail.append(f"{page}: skip -> {href} OK")
    return problems, "; ".join(detail)


def check_js_sinks():
    """18. main.js に DOM XSS シンクがないこと。"""
    js = (ROOT / JS).read_text(encoding="utf-8")
    sinks = (
        r"\binnerHTML\b", r"\bouterHTML\b", r"\binsertAdjacentHTML\b",
        r"\bdocument\.write(?:ln)?\b", r"\beval\s*\(", r"\bnew\s+Function\s*\(",
    )
    problems = []
    for pat in sinks:
        for m in re.finditer(pat, js):
            line = js.count("\n", 0, m.start()) + 1
            problems.append(f"main.js:{line} にシンク {m.group(0)!r} がある")
    return problems, f"{len(sinks)} 種のシンクパターンを走査し検出なし"


# ---------------------------------------------------------------- 実行

def main():
    checks = [
        ("1. 配信ページの参照の実在確認 (href/src/srcset)", lambda: check_refs_exist()),
        ("2. .assetsignore 除外ファイルの非参照", lambda: check_assetsignore(_load_assetsignore())),
        ("3. 文字色コントラスト 4.5:1 と --ink-faint の color 禁止", check_contrast),
        ("4. _headers の CSP / nosniff / HSTS 非含有", check_headers),
        ("5. sitemap.xml / JSON-LD / site.webmanifest の妥当性", check_metadata),
        ("6. og:image詳細 + twitter:* メタ (index / dev-log)", check_og_twitter),
        ("7. 404.html の canonical なし / noindex / 絶対パス参照", check_404),
        ("8. main#content tabindex=-1 と aria-live", check_structure),
        ("9. インラインstyle・<style>・on*・外部オリジン読み込みなし", check_hygiene),
        ("10. #fragment の実在と id 重複なし", check_anchors),
        ("11. 外部リンクは https 明示のみ（http://・プロトコル相対禁止）・target=_blank に rel=noopener/noreferrer", check_external_links),
        ("12. 配信面監査: 全ファイルが除外か公開許可リスト", check_delivery_surface),
        ("13. series/tokens.css と simple.css の角丸・罫線トークン同期", check_token_sync),
        ("14. canonical/sitemap・lang/title/description・h1・img alt", check_meta_structure),
        ("15. キャッシュ方針: 公開パスごとに Cache-Control がちょうど1つ（HTML/メタは no-cache、/assets/* は短期 max-age のみで immutable・no-cache 禁止）", check_cache_headers),
        ("16. フォント preload の実在・crossorigin・@font-face との一致", check_font_preload),
        ("17. a11y 基盤: focus-visible / reduced-motion / スキップリンク", check_a11y_basics),
        ("18. main.js の DOM シンク非使用", check_js_sinks),
    ]
    failed = 0
    for name, fn in checks:
        problems, detail = fn()
        if problems:
            failed += 1
            print(f"[FAIL] {name}")
            for pr in problems:
                print(f"       - {pr}")
        else:
            suffix = f" ({detail})" if detail else ""
            print(f"[OK]   {name}{suffix}")
    print()
    if failed:
        print(f"結果: {failed} / {len(checks)} 項目で問題あり")
        return 1
    print(f"結果: 全 {len(checks)} 項目 OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
