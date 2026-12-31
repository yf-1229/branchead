#!/usr/bin/env python3
"""branchead サイトの敵対的テスト（標準ライブラリのみ・ネットワーク不要・決定的）。

リポジトリルートで `python3 tools/adversarial_test.py` を実行する。

構成:
  A. 正の検査 — 実リポジトリに対する追加の敵対的検査（既存 check_site 18項目を
     変更せず、網羅できていない観点を補完する）:
       A1. <base> タグ・meta refresh の不在
       A2. javascript: / vbscript: / data: 等の危険スキーム参照の不在
       A3. CSP の強度（単一行・unsafe-inline/unsafe-eval・ワイルドカード不許可）
       A4. _headers の構文頑健性（ヘッダ名形式・単一の /* ブロック）
       A5. 配信面の厳格スキャン（.assetsignore で除外されない全ファイルが
           公開許可リストにあること＋シンボリックリンク検出。
           check_site 検査12 は一時ディレクトリをスキップするため、
           wrangler の実際の同梱挙動に合わせた別系統の検査）
       A6. _redirects の不在（存在する場合は内容を検査する方針）
       A7. main.js の追加シンク走査（srcdoc / window.open / cookie / Storage /
           location書き換え等。検査18の6種に加えて）
       A8. 公開アセットのサイズ上限（コスト増幅対策）
       A9. auth/ 内に 토큰形状の生値がないこと（合成値のみの方針の担保）
       A10. build_dev_log.py のエスケープ（合成の悪性入力をHTML生成に通しても
            生のタグが出ないこと）
       A11. main.js の mailto 組み立て（合成の種別のみで検証。node がある場合）
       A12. check_site.py 自体が全18項目 OK で終了すること
       A13. auth の node テスト（既存36件）が通ること（node がある場合）
  B. 故障注入の負のテスト — 一時ディレクトリにサイトを複製し、意図的な欠陥を
     注入して、該当する検査が確実に FAIL（終了コード 1 または問題検出）になる
     ことを確認する。注入は一時領域のみで行い、実ファイルは変更しない。
     テストデータはすべて合成のダミー値のみを使う。

問題があればその一覧を出して終了コード 1、全件成功なら終了コード 0。
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["index.html", "dev-log.html", "404.html"]
HEADERS = "_headers"
ASSETSIGNORE = ".assetsignore"
JS = "assets/js/main.js"

# check_site.py の公開許可リストを import して使い回す（二重管理を避ける）
_spec = importlib.util.spec_from_file_location("check_site", ROOT / "tools" / "check_site.py")
check_site = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_site)
PUBLIC_FILES = check_site.PUBLIC_FILES

MAX_ASSET_BYTES = 1024 * 1024  # 公開アセットの単体上限（コスト増幅対策）

SKIP_COPY = {".git", "__pycache__", ".wrangler", "node_modules"}


# ---------------------------------------------------------------- 小物

def read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


def load_assetsignore(root: Path):
    entries = []
    for line in read(root, ASSETSIGNORE).splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            entries.append(s)
    return entries


def is_excluded(rel: str, entries) -> bool:
    return any(rel == e or rel.startswith(e + "/") for e in entries)


# ---------------------------------------------------------------- A. 正の検査

def adv_base_meta(root: Path):
    """A1. <base> タグと meta refresh がないこと。"""
    problems = []
    for page in PAGES:
        text = read(root, page)
        if re.search(r"<base\b", text, re.I):
            problems.append(f"{page}: <base> タグがある（base-uri 方針と矛盾する恐れ）")
        if re.search(r"<meta[^>]+http-equiv\s*=\s*[\"']?refresh", text, re.I):
            problems.append(f"{page}: meta refresh がある")
    return problems


def adv_dangerous_schemes(root: Path):
    """A2. javascript: / vbscript: / data: 等の危険スキーム参照がないこと。"""
    problems = []
    pat = re.compile(
        r"(?:href|src|data|poster|action)\s*=\s*[\"']?\s*(?:javascript|vbscript|data|blob)\s*:",
        re.I,
    )
    for page in PAGES:
        text = read(root, page)
        for m in pat.finditer(text):
            line = text.count("\n", 0, m.start()) + 1
            problems.append(f"{page}:{line}: 危険スキームへの参照 {m.group(0)[:40]!r}")
    return problems


def adv_csp_strength(root: Path):
    """A3. CSP が単一行で、弱体化トークンを含まないこと。"""
    problems = []
    csp_lines = [
        line.strip() for line in read(root, HEADERS).splitlines()
        if line.strip().lower().startswith("content-security-policy:")
    ]
    if len(csp_lines) != 1:
        problems.append(f"Content-Security-Policy のヘッダ行が {len(csp_lines)} 行（単一であるべき）")
    csp = " ".join(csp_lines).lower()
    for token in ("'unsafe-inline'", "'unsafe-eval'", "'allow-duplicates'"):
        if token in csp:
            problems.append(f"CSP に弱体化トークン {token} がある")
    m = re.search(r"default-src\s+([^;]+)", csp)
    if m and (m.group(1).strip() != "'self'"):
        problems.append(f"default-src が 'self' 単独でない: {m.group(1).strip()!r}")
    for directive in ("script-src", "style-src", "img-src", "connect-src", "font-src"):
        m = re.search(rf"{directive}\s+([^;]+)", csp)
        if m:
            sources = m.group(1).split()
            bad = [s for s in sources if s not in ("'self'", "'none'") and not s.startswith("'")]
            if bad or "*" in sources:
                problems.append(f"CSP の {directive} に self/none 以外のソースがある: {sources}")
    return problems


def adv_headers_syntax(root: Path):
    """A4. _headers の構文頑健性: ヘッダ名はトークン形式、値に制御文字なし、/* ブロックは単一。"""
    problems = []
    path_lines = []
    block_count = 0
    for lineno, raw in enumerate(read(root, HEADERS).splitlines(), 1):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if not raw.startswith((" ", "\t")):
            path_lines.append(s)
            if s == "/*":
                block_count += 1
            if not s.startswith("/"):
                problems.append(f"_headers:{lineno}: パス行が / で始まらない: {s!r}")
            continue
        if ":" not in s:
            problems.append(f"_headers:{lineno}: コロンのないヘッダ行（不正形式）: {s!r}")
            continue
        name, _, value = s.partition(":")
        if not re.fullmatch(r"[A-Za-z0-9-]+", name.strip()):
            problems.append(f"_headers:{lineno}: ヘッダ名が不正: {name.strip()!r}")
        if any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
            problems.append(f"_headers:{lineno}: ヘッダ値に制御文字がある")
        if not value.strip():
            problems.append(f"_headers:{lineno}: ヘッダ値が空")
    if block_count != 1:
        problems.append(f"_headers: /* ブロックが {block_count} 個（単一であるべき）")
    return problems


def adv_delivery_strict(root: Path):
    """A5. 配信面の厳格スキャン。

    wrangler の同梱挙動に合わせ、.assetsignore で除外されたものと .git 以外の
    全ファイルが公開許可リストにあること、かつシンボリックリンクが存在しない
    （公開許可名のシンボリックリンクは中身が除外ファイルでも配信されてしまうため）
    を検査する。
    """
    problems = []
    entries = load_assetsignore(root)
    n_public = 0
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if rel.split("/")[0] == ".git":
            continue
        if path.is_symlink():
            problems.append(f"{rel}: シンボリックリンクは配信対象として許可しない")
            continue
        if not path.is_file():
            continue
        if is_excluded(rel, entries):
            continue
        if rel in PUBLIC_FILES:
            n_public += 1
            continue
        problems.append(f"{rel}: .assetsignore で除外されず公開許可リストにもない")
    return problems, n_public


def adv_no_redirects(root: Path):
    """A6. _redirects が存在しないこと（現方針）。存在する場合は全行を検査する。"""
    problems = []
    p = root / "_redirects"
    if not p.exists():
        return problems
    for lineno, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        if len(parts) >= 2 and parts[1].startswith(("http://", "https://", "//")):
            problems.append(f"_redirects:{lineno}: 外部オリジンへのリダイレクトがある")
    return problems


def adv_js_extra_sinks(root: Path):
    """A7. main.js の追加シンク走査（検査18の6種に加えて）。"""
    problems = []
    js = read(root, JS)
    patterns = (
        r"\bsrcdoc\b", r"window\.open\s*\(", r"document\.cookie",
        r"\blocalStorage\b", r"\bsessionStorage\b", r"\bindexedDB\b",
        r"location\.(?:href|assign|replace|pathname|search|hash)\s*=",
        r"document\.location\s*=", r"setTimeout\s*\(\s*['\"`]", r"setInterval\s*\(\s*['\"`]",
        r"\bimport\s*\(", r"\brequire\s*\(",
    )
    for pat in patterns:
        for m in re.finditer(pat, js):
            line = js.count("\n", 0, m.start()) + 1
            problems.append(f"main.js:{line}:パターン {m.group(0)!r}")
    return problems


def adv_asset_size(root: Path):
    """A8. 公開アセットの単体サイズ上限。"""
    problems = []
    for rel in sorted(PUBLIC_FILES):
        p = root / rel
        if not p.is_file():
            problems.append(f"{rel}: 公開許可リストにあるが存在しない")
            continue
        size = p.stat().st_size
        if size > MAX_ASSET_BYTES:
            problems.append(f"{rel}: {size} バイト（上限 {MAX_ASSET_BYTES} 超過）")
    return problems


def adv_jwt_literal_scan(root: Path):
    """A9. auth/ 内に JWT 形状の生値（実トークンの恐れがある文字列リテラル）がないこと。"""
    problems = []
    pat = re.compile(r"[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")
    auth_dir = root / "auth"
    if not auth_dir.is_dir():
        return problems
    for p in sorted(auth_dir.glob("*.js")):
        for lineno, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if pat.search(line):
                problems.append(f"auth/{p.name}:{lineno}: トークン形状のリテラルがある（合成値のみにすべき）")
    return problems


def adv_devlog_escaping(root: Path):
    """A10. build_dev_log.py のエスケープ検査（合成の悪性入力のみ使用）。"""
    problems = []
    spec = importlib.util.spec_from_file_location("build_dev_log", root / "tools" / "build_dev_log.py")
    bdl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bdl)

    evil = '## 2026-12-31 — 合成テスト<script>alert(1)</script>\n- **概要**: <img src=x onerror=alert(1)> & "quoted"\n'
    entries = bdl.parse_entries(evil)
    for e in entries:
        html_out = bdl.ENTRY.format(
            id_=bdl.slugify(e["date"], e["title"]),
            product_key=bdl.esc(e["product_key"] if "product_key" in e else "test"),
            product=bdl.esc(e.get("product", "test")),
            date=bdl.esc(e["date"]),
            issue="",
            site=bdl.esc(e.get("site", "https://example.invalid/")),
            title=bdl.esc(e["title"]),
            name="",
            body=f'<p class="log__sum">{bdl.esc(e["summary"])}</p>',
        )
        for danger in ("<script", "<img", "<iframe", "<svg", "<link"):
            if danger in html_out:
                problems.append(f"build_dev_log の合成悪性入力で生の {danger!r} が出力された")
        slug = bdl.slugify(e["date"], e["title"])
        if re.search(r"[<>\"'&]", slug):
            problems.append(f"slugify の出力にHTMLメタ文字が残る: {slug!r}")
    esc_out = bdl.esc('<b>"x"</b>')
    if "<b>" in esc_out or '"' in esc_out:
        problems.append("esc() が < やダブルクォートをエスケープしていない")
    return problems


def adv_mailto_builder(root: Path):
    """A11. main.js の mailto 組み立て（node がある場合）。合成の種別のみで検証。"""
    node = shutil.which("node")
    if not node:
        return [], "node なしのためスキップ"
    script = (
        "const m = require('./assets/js/main.js');"
        "const types = ['try','fix','together','other','合成ダミー\"<script>','','x'];"
        "const out = types.map(t => m.buildInquiryMailto(t));"
        "console.log(JSON.stringify(out));"
    )
    proc = subprocess.run(
        [node, "-e", script], cwd=root, capture_output=True, text=True, timeout=30
    )
    if proc.returncode != 0:
        return [f"node での mailto 検証が実行できない: {proc.stderr.strip()[:200]}"]
    problems = []
    results = json.loads(proc.stdout.strip().splitlines()[-1])
    for t, r in zip(["try", "fix", "together", "other", "dummy", "empty", "x"], results):
        if not r.startswith("mailto:"):
            problems.append(f"種別 {t!r} の結果が mailto: で始まらない")
            continue
        query = r.split("?", 1)[1] if "?" in r else ""
        # エンコード済みであること（生の制御文字・タグ構築文字を含まない）
        if re.search(r"[\x00-\x1f<>\"' ]", query):
            problems.append(f"種別 {t!r} の mailto に未エンコードの危険文字がある")
        if "subject=" not in query or "body=" not in query:
            problems.append(f"種別 {t!r} の mailto に subject/body がない")
    # 未知の種別はフォールバック（other）と同一であること
    if results[4] != results[3] or results[5] != results[3] or results[6] != results[3]:
        problems.append("未知・空の種別が other のフォールバックになっていない")
    return problems, f"{len(results)} 件の合成種別を検証"


def adv_check_site_passes(root: Path):
    """A12. check_site.py が全18項目 OK で終了すること。"""
    proc = subprocess.run(
        [sys.executable, str(root / "tools" / "check_site.py")],
        capture_output=True, text=True, timeout=120,
    )
    problems = []
    if proc.returncode != 0:
        problems.append(f"check_site.py の終了コードが {proc.returncode}（0 であるべき）")
    return problems, "終了コード 0 / 全18項目 OK"


def adv_auth_tests(root: Path):
    """A13. auth の node テスト（既存36件）が通ること。"""
    node = shutil.which("node")
    if not node:
        return [], "node なしのためスキップ"
    proc = subprocess.run(
        [node, "--test", "auth/access-jwt.test.js"],
        cwd=root, capture_output=True, text=True, timeout=180,
    )
    problems = []
    m = re.search(r"^ℹ tests (\d+)", proc.stdout, re.M)
    n = int(m.group(1)) if m else 0
    if proc.returncode != 0 or n == 0:
        problems.append(f"auth テストが失敗（終了コード {proc.returncode}、tests {n}）")
    return problems, f"node --test で {n} 件すべて pass"


# ---------------------------------------------------------------- B. 故障注入

def make_temp_copy() -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="branchead-adv-"))

    def ignore(dir, names):
        return [n for n in names if n in SKIP_COPY]

    shutil.copytree(ROOT, tmp, ignore=ignore, symlinks=False, dirs_exist_ok=True)
    return tmp


def run_check_site(tmp: Path):
    """一時コピー上で check_site.py をサブプロセス実行する。"""
    return subprocess.run(
        [sys.executable, str(tmp / "tools" / "check_site.py")],
        capture_output=True, text=True, timeout=120,
    )


def expect_check_fail(tmp: Path, needle: str):
    """check_site が終了コード 1 になり、出力に needle（例: '[FAIL] 12'）があること。"""
    proc = run_check_site(tmp)
    if proc.returncode != 1:
        return f"終了コードが {proc.returncode}（1 でない。出力: {proc.stdout[-300:]}）"
    if needle not in proc.stdout:
        return f"出力に {needle!r} がない（検査が欠陥を見逃した）。出力末尾: {proc.stdout[-300:]}"
    return None


def expect_adv_fail(fn, tmp: Path):
    """追加検査 fn(tmp) が問題を検出すること。"""
    result = fn(tmp)
    problems = result[0] if isinstance(result, tuple) else result
    if not problems:
        return "追加検査が注入された欠陥を検出できなかった"
    return None


def expect_fail_closed(tmp: Path):
    """check_site がクラッシュしても終了コード 0 にならない（fail closed）こと。"""
    proc = run_check_site(tmp)
    if proc.returncode == 0:
        return "欠陥があるのに終了コード 0（fail open）になった"
    return None


# --- 注入ヘルパ

def inject_file(tmp: Path, rel: str, content: str):
    p = tmp / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def inject_append_html(tmp: Path, page: str, snippet: str):
    p = tmp / page
    text = p.read_text(encoding="utf-8")
    p.write_text(text.replace("</body>", snippet + "\n</body>", 1), encoding="utf-8")


def inject_head_html(tmp: Path, page: str, snippet: str):
    p = tmp / page
    text = p.read_text(encoding="utf-8")
    p.write_text(text.replace("<head>", "<head>\n" + snippet, 1), encoding="utf-8")


def inject_headers(tmp: Path, fn):
    p = tmp / HEADERS
    p.write_text(fn(p.read_text(encoding="utf-8")), encoding="utf-8")


def inject_remove_assetsignore_line(tmp: Path, line_prefix: str):
    p = tmp / ASSETSIGNORE
    lines = [l for l in p.read_text(encoding="utf-8").splitlines()
             if not l.strip().startswith(line_prefix)]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --- 故障注入ケース定義

def build_fault_cases():
    cases = []  # (観点タグ, テスト名, inject(tmp), expect(tmp) -> error|None)

    def add(tag, name, inject, expect):
        cases.append((tag, name, inject, expect))

    def cs(needle):
        return lambda tmp: expect_check_fail(tmp, needle)

    def adv(fn):
        return lambda tmp: expect_adv_fail(fn, tmp)

    # --- 観点1: 配信面
    add("配信面", "内部ファイル（新規シークレット系ファイル名）を追加",
        lambda t: inject_file(t, "secret.env", "DUMMY=1\n"), cs("[FAIL] 12"))
    add("配信面", "ドットファイル変種（.env）を追加",
        lambda t: inject_file(t, ".env", "DUMMY=1\n"), cs("[FAIL] 12"))
    add("配信面", "大文字小文字変種（除外名の大文字版）を追加",
        lambda t: inject_file(t, "HANDOFF.MD", "# dummy\n"), cs("[FAIL] 12"))
    add("配信面", "二重拡張子・バックアップ変種（.bak / ~）を追加",
        lambda t: (inject_file(t, "index.html.bak", "dummy"), inject_file(t, "dev-log.html~", "dummy")),
        cs("[FAIL] 12"))
    add("配信面", "新種の内部ファイル名（.sqlite / .txt / .JSON）を追加",
        lambda t: (inject_file(t, "db.sqlite", "dummy"), inject_file(t, "notes.txt", "dummy"),
                   inject_file(t, "config.JSON", "{}")), cs("[FAIL] 12"))
    add("配信面", "入れ子の新規内部ディレクトリを追加",
        lambda t: inject_file(t, "internal/keys.py", "DUMMY = 1\n"), cs("[FAIL] 12"))
    add("配信面", "シンボリックリンク（ファイル・除外先を指す）を追加",
        lambda t: os.symlink("HANDOFF.md", t / "leak.html"), cs("[FAIL] 12"))
    add("配信面", "シンボリックリンク（ディレクトリ）を追加",
        lambda t: os.symlink("series", t / "series2"), cs("[FAIL] 12"))
    add("配信面", ".assetsignore の除外エントリ削除（tools）",
        lambda t: inject_remove_assetsignore_line(t, "tools"), cs("[FAIL] 12"))
    add("配信面", ".assetsignore の除外エントリ削除（auth）",
        lambda t: inject_remove_assetsignore_line(t, "auth"), cs("[FAIL] 12"))
    add("配信面", ".assetsignore を空にする",
        lambda t: (t / ASSETSIGNORE).write_text("# empty\n", encoding="utf-8"), cs("[FAIL] 12"))
    add("配信面", "一時ディレクトリ由来ファイル（ルート直下のキャッシュ）を .assetsignore 除外なしで追加",
        lambda t: (inject_remove_assetsignore_line(t, "__pycache__"),
                   inject_file(t, "__pycache__/mod.cpython-312.pyc", "dummy")),
        adv(adv_delivery_strict))
    add("配信面", "公開許可名のシンボリックリンク（中身が除外ファイル）を追加",
        lambda t: (os.remove(t / "robots.txt"), os.symlink("HANDOFF.md", t / "robots.txt")),
        adv(adv_delivery_strict))

    # --- 観点6: ヘッダ/CSP
    add("ヘッダ", "CSP のディレクティブ欠落（object-src 削除）",
        lambda t: inject_headers(t, lambda s: s.replace("object-src 'none'; ", "")), cs("[FAIL] 4"))
    add("ヘッダ", "CSP の default-src 欠落",
        lambda t: inject_headers(t, lambda s: s.replace("default-src 'self'; ", "")), cs("[FAIL] 4"))
    add("ヘッダ", "HSTS ヘッダを追加",
        lambda t: inject_headers(t, lambda s: s.replace(
            "  X-Content-Type-Options: nosniff",
            "  X-Content-Type-Options: nosniff\n  Strict-Transport-Security: max-age=63072000")),
        cs("[FAIL] 4"))
    add("ヘッダ", "CSP 弱体化（第二の CSP 行に unsafe-inline を追加）",
        lambda t: inject_headers(t, lambda s: s + "\n  Content-Security-Policy: script-src 'unsafe-inline'\n"),
        adv(adv_csp_strength))
    add("ヘッダ", "Cache-Control を /* に追加（全パスで重複適用）",
        lambda t: inject_headers(t, lambda s: s.replace(
            "  Cross-Origin-Opener-Policy: same-origin",
            "  Cross-Origin-Opener-Policy: same-origin\n  Cache-Control: no-cache")),
        cs("[FAIL] 15"))
    add("ヘッダ", "/assets/* の Cache-Control ブロックを削除（0件マッチ）",
        lambda t: inject_headers(t, lambda s: re.sub(r"/assets/\*\n  Cache-Control:[^\n]*\n", "", s)),
        cs("[FAIL] 15"))
    add("ヘッダ", "アセットの max-age を長期に改変",
        lambda t: inject_headers(t, lambda s: s.replace("max-age=86400", "max-age=31536000")),
        cs("[FAIL] 15"))
    add("ヘッダ", "アセットに immutable を追加",
        lambda t: inject_headers(t, lambda s: s.replace("max-age=86400", "max-age=86400, immutable")),
        cs("[FAIL] 15"))
    add("ヘッダ", "_headers を空ファイルにする",
        lambda t: (t / HEADERS).write_text("", encoding="utf-8"), cs("[FAIL] 4"))
    add("ヘッダ", "_headers に不正形式行（コロンなし）を追加",
        lambda t: inject_headers(t, lambda s: s + "\n  broken-header-line\n"),
        adv(adv_headers_syntax))
    add("ヘッダ", "/* ブロックを重複させる",
        lambda t: inject_headers(t, lambda s: s + "\n/*\n  X-Content-Type-Options: nosniff\n"),
        adv(adv_headers_syntax))

    # --- 観点2/6: Hygiene・リンク
    add("XSS/衛生", "インラインイベントハンドラ属性を追加",
        lambda t: inject_append_html(t, "index.html", '<p onclick="dummy()">x</p>'), cs("[FAIL] 9"))
    add("XSS/衛生", "外部オリジンの script src を追加",
        lambda t: inject_append_html(t, "index.html",
            '<script src="https://invalid.example/x.js"></script>'), cs("[FAIL] 9"))
    add("XSS/衛生", "<style> タグを追加",
        lambda t: inject_append_html(t, "index.html", "<style>body{}</style>"), cs("[FAIL] 9"))
    add("XSS/衛生", "<base> タグを追加",
        lambda t: inject_head_html(t, "index.html", '<base href="https://invalid.example/">'),
        adv(adv_base_meta))
    add("XSS/衛生", "meta refresh を追加",
        lambda t: inject_head_html(t, "index.html",
            '<meta http-equiv="refresh" content="0;url=https://invalid.example/">'),
        adv(adv_base_meta))
    add("XSS/衛生", "javascript: スキームの href を追加",
        lambda t: inject_append_html(t, "index.html", '<a href="javascript:alert(1)">x</a>'),
        adv(adv_dangerous_schemes))

    # --- 観点7: リンク
    add("リンク", "target=_blank に rel 欠落",
        lambda t: inject_append_html(t, "index.html",
            '<a href="https://invalid.example/" target="_blank">x</a>'), cs("[FAIL] 11"))
    add("リンク", "http:// へのダウングレードリンクを追加",
        lambda t: inject_append_html(t, "index.html", '<a href="http://invalid.example/">x</a>'),
        cs("[FAIL] 11"))
    add("リンク", "プロトコル相対リンクを追加",
        lambda t: inject_append_html(t, "index.html", '<a href="//invalid.example/">x</a>'),
        cs("[FAIL] 11"))
    add("リンク", "壊れた #fragment を追加",
        lambda t: inject_append_html(t, "index.html", '<a href="#no-such-id-zzz">x</a>'),
        cs("[FAIL] 10"))
    add("リンク", "id 重複を追加",
        lambda t: inject_append_html(t, "index.html", '<p id="content">dup</p>'), cs("[FAIL] 10"))
    add("リンク", "配信除外ファイルへの参照を追加",
        lambda t: inject_append_html(t, "index.html", '<a href="docs/feature-log.md">x</a>'),
        cs("[FAIL] 2"))
    add("リンク", "存在しないファイルへの参照を追加",
        lambda t: inject_append_html(t, "index.html", '<a href="no-such-file.html">x</a>'),
        cs("[FAIL] 1"))
    add("リンク", "外部オリジンへのリダイレクトファイルを追加",
        lambda t: inject_file(t, "_redirects", "/old https://invalid.example 302\n"),
        adv(adv_no_redirects))

    # --- 観点2: JS シンク
    add("XSS/JS", "main.js に DOM シンク（innerHTML）を追加",
        lambda t: (t / JS).write_text(read(t, JS) + "\nx.innerHTML = y;\n", encoding="utf-8"),
        cs("[FAIL] 18"))
    add("XSS/JS", "main.js に追加シンク（window.open / document.cookie）を追加",
        lambda t: (t / JS).write_text(
            read(t, JS) + "\nwindow.open(x);\ndocument.cookie;\n", encoding="utf-8"),
        adv(adv_js_extra_sinks))

    # --- 観点6: フォント preload
    add("ヘッダ", "フォント preload の crossorigin を削除",
        lambda t: (t / "index.html").write_text(
            read(t, "index.html").replace(" crossorigin>", ">"), encoding="utf-8"),
        cs("[FAIL] 16"))

    # --- 観点5: 検査自体の頑健性（fail-closed）
    add("検査頑健性", "sitemap.xml を不正XMLにする",
        lambda t: (t / "sitemap.xml").write_text("<urlset><broken", encoding="utf-8"),
        cs("[FAIL] 5"))
    add("検査頑健性", "JSON-LD を不正JSONにする",
        lambda t: (t / "index.html").write_text(
            re.sub(r"(<script type=\"application/ld\+json\">).*?(</script>)",
                   r"\1{broken json\2", read(t, "index.html"), flags=re.S), encoding="utf-8"),
        cs("[FAIL] 5"))
    add("検査頑健性", "index.html を欠落させる（検査は fail closed に非0終了すること）",
        lambda t: os.remove(t / "index.html"), lambda t: expect_fail_closed(t))
    add("検査頑健性", ".assetsignore を欠落させる（検査は fail closed に非0終了すること）",
        lambda t: os.remove(t / ASSETSIGNORE), lambda t: expect_fail_closed(t))

    return cases


# ---------------------------------------------------------------- 実行

def main():
    results = []  # (tag, name, error|None, skipped_note)

    # A. 正の検査（実リポジトリ）
    positive = [
        ("正の検査", "A1 base/meta refresh 不在", lambda: adv_base_meta(ROOT)),
        ("正の検査", "A2 危険スキーム参照不在", lambda: adv_dangerous_schemes(ROOT)),
        ("正の検査", "A3 CSP 強度", lambda: adv_csp_strength(ROOT)),
        ("正の検査", "A4 _headers 構文", lambda: adv_headers_syntax(ROOT)),
        ("正の検査", "A5 配信面厳格スキャン", lambda: adv_delivery_strict(ROOT)),
        ("正の検査", "A6 _redirects 不在/検証", lambda: adv_no_redirects(ROOT)),
        ("正の検査", "A7 main.js 追加シンク走査", lambda: adv_js_extra_sinks(ROOT)),
        ("正の検査", "A8 公開アセットサイズ", lambda: adv_asset_size(ROOT)),
        ("正の検査", "A9 auth 内トークン形状リテラル不在", lambda: adv_jwt_literal_scan(ROOT)),
        ("正の検査", "A10 dev-log 生成エスケープ", lambda: adv_devlog_escaping(ROOT)),
        ("正の検査", "A11 mailto 組み立て", lambda: adv_mailto_builder(ROOT)),
        ("正の検査", "A12 check_site 全18項目 OK", lambda: adv_check_site_passes(ROOT)),
        ("正の検査", "A13 auth node テスト", lambda: adv_auth_tests(ROOT)),
    ]
    for tag, name, fn in positive:
        try:
            result = fn()
            problems = result[0] if isinstance(result, tuple) else result
            note = result[1] if isinstance(result, tuple) and len(result) > 1 else ""
            err = "; ".join(problems) if problems else None
            results.append((tag, name, err, note))
        except Exception as e:
            results.append((tag, name, f"例外: {e}", ""))

    # B. 故障注入の負のテスト
    for tag, name, inject, expect in build_fault_cases():
        tmp = make_temp_copy()
        try:
            inject(tmp)
            err = expect(tmp)
        except Exception as e:
            err = f"注入/検証で例外: {e}"
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        results.append((tag, name, err, "故障注入"))

    failed = 0
    for tag, name, err, note in results:
        if err:
            failed += 1
            print(f"[NG]   ({tag}) {name}")
            print(f"       - {err}")
        else:
            suffix = f" ({note})" if note else ""
            print(f"[OK]   ({tag}) {name}{suffix}")
    print()
    n_fault = sum(1 for r in results if r[3] == "故障注入")
    if failed:
        print(f"結果: {failed} / {len(results)} 件が失敗（うち故障注入 {n_fault} 件）")
        return 1
    print(f"結果: 全 {len(results)} 件 OK（うち故障注入の負のテスト {n_fault} 件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
