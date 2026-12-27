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
"""

from __future__ import annotations

import json
import posixpath
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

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
        self.style_tag_count = 0
        self.inline_styles = []  # (行, tag)
        self.event_handlers = []  # (行, tag, 属性名)
        self.ldjson = []         # (行, テキスト)
        self._ldjson_buf = None
        self._ldjson_line = 0

    def handle_starttag(self, tag, attrs):
        self._common(tag, attrs)
        if tag == "style":
            self.style_tag_count += 1
        if tag == "script" and dict(attrs).get("type", "").lower() == "application/ld+json":
            self._ldjson_buf = []
            self._ldjson_line = self.getpos()[0]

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
        if tag == "meta":
            self.metas.append((line, d))
        elif tag == "link":
            self.links.append((line, d))
        elif tag == "main":
            self.mains.append((line, d))

    def handle_data(self, data):
        if self._ldjson_buf is not None:
            self._ldjson_buf.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._ldjson_buf is not None:
            self.ldjson.append((self._ldjson_line, "".join(self._ldjson_buf)))
            self._ldjson_buf = None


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
