# auth/ — 系列共通の認証モジュール

[`series/AUTH-HYBRID-PROPOSAL.md`](../series/AUTH-HYBRID-PROPOSAL.md)（以下「提案書」）のうち、現時点で未決定事項の値を捏造せずに実装できる部分を置くディレクトリ。

## ステータスの区別

| 状態 | 内容 |
| --- | --- |
| 提案（設計のみ） | 提案書全体。特に Phase 3 の一般ユーザー OIDC、中央認証 Worker |
| **実装済み（このディレクトリ・ローカルのみ）** | `access-jwt.js`: Cloudflare Access JWT の Worker 側検証モジュール（提案書 Phase 1 手順 2 に相当）＋ `access-jwt.test.js` |
| 未実装（承認ゲート待ち） | Access app / policy の Dashboard 作成、各製品への組み込み、dual-read 移行、旧認証の退役、OIDC 選定、デプロイ・secret 変更 |

**このディレクトリのコードはどの製品にもまだ組み込まれておらず、デプロイもされていない。**

## ファイル

```text
auth/
├── access-jwt.js       # Access JWT 検証モジュール（依存ゼロの ES モジュール）
├── access-jwt.test.js  # node:test によるテスト（成功系・拒否系）
├── package.json        # type: module / test スクリプトのみ。依存なし
└── README.md
```

## `access-jwt.js` が保証すること

提案書 section 5「Cloudflare Access」と section 7「受け入れテスト（管理者）」に対応: 

- `CF-Access-Jwt-Assertion` ヘッダ、なければ `CF_Authorization` Cookie からトークンを取得
- `alg` は allowlist 方式で **RS256 のみ**（`none` / `HS256` などは拒否）
- team domain の JWKS（`https://<team>/cdn-cgi/access/certs`）で署名を検証
- `iss`（完全一致）・`aud`（AUD tag を含む）・`exp`・`nbf`・`kid` を検証
- JWKS は isolate 内にキャッシュし、未知の `kid` ではリフェッチ（**グローバルに throttle** し、随机 `kid` による DoS を防ぐ）
- JWT の `email` を管理者 allowlist と**毎リクエスト照合**（allowlist は配列または関数で渡せ、D1 等から毎回引ける。削除されたアドレスは即時失効）
- 設定不足・JWKS 取得失敗・allowlist 取得失敗・allowlist 空はすべて **fail closed** で拒否
- 拒否理由にトークン本体・署名・secret を含めない

保証**しない**こと（各製品の責務）: IdP の `email` だけで製品内の `owner` / ロール / グループ管理権限を付与しないこと。認可は各製品の D1 と既存の権限関数が毎リクエスト検査する。

## セキュリティ調査と改善（OWASP / RFC 9700 / Cloudflare docs ほか）

Web 上のログイン機能に関する既知のセキュリティホールを調査し、本モジュールへ照合した結果。

### 調査時点で既に対策済みだったもの

| ホール | 出典 | 本モジュールの状態 |
| --- | --- | --- |
| algorithm confusion（`alg=none` / RS256→HS256 乗り換え） | OWASP JWT Cheat Sheet | `alg` allowlist（RS256 のみ）で拒否済み |
| `kid` インジェクション（URL・パス・SQL に `kid` を使う実装の SSRF 等） | OWASP JWT Cheat Sheet | `kid` はキャッシュの Map キーにのみ使用。URL 等に一切使わない |
| `aud` / `iss` 検証欠如（他サービス発行トークンの流用） | OWASP / Cloudflare docs | 完全一致で検証済み |
| 未知 `kid` による JWKS リフェッチ DoS | PyJWKClient の advisory（GHSA-fhv5-28vv-h8m8）等 | リフェッチを isolate 内でグローバルに throttle 済み |
| JWKS 取得失敗時の fail-open | Cloudflare docs / 提案書 section 5 | fail closed 済み |

### 今回の調査で検出して修正したホール

| # | ホール | 修正内容 | 回帰テスト |
| --- | --- | --- | --- |
| 1 | 巨大 JWT の decode / JSON.parse による DoS（サイズ上限なし） | トークン長上限（既定 16KiB）超えは `token_too_large` で拒否 | あり |
| 2 | JWKS 障害中に毎リクエスト IdP へ再取得に行く（ネガティブキャッシュなし） | 取得失敗を 30 秒ネガティブキャッシュ。fail closed は維持 | あり |
| 3 | コールドスタート時の JWKS 取得スタンピード（single-flight なし） | 取得中 Promise を共有し同時リクエストで 1 回だけ取得 | あり |
| 4 | `exp` / `nbf` の有限性未チェック（`1e999` が `Infinity` にパースされ永遠に有効になる） | `Number.isFinite` を必須化 | あり |
| 5 | 不正トークンでも allowlist（D1 等）を解決してしまう DoS 増幅 | allowlist 解決を署名・クレーム検証通過後に移動 | あり |
| 6 | 長すぎる `kid` / `use` が `sig` でない JWK の受け入れ | `kid` 長上限（超えは照合・リフェッチせず拒否）、JWK の `use` / `key_ops` をフィルタ | あり |

### このモジュールの範囲外（各製品リポジトリの責務）

調査で挙がった一般的なログインホールのうち、セッション固定化・OTP 総当たり・レート制限・パスワードリセットトークン・Cookie 属性（`Secure` / `HttpOnly` / `SameSite`）は、本モジュール（管理者 Authn のみでセッション・OTP・パスワードを持たない）には適用されない。一般ユーザーのログインを持つ製品（Oyster のメール OTP 等）では各製品リポジトリで `branchead-auth` スキルのチェックリストに照らして確認すること。Oyster の OTP 周りは提案書 Phase 0 で強化済みとされるが、実装の確認は各製品リポジトリで行う。

## 使い方（製品の Worker に組み込む場合の例）

```js
import { createAccessVerifier } from './auth/access-jwt.js';

// env: ACCESS_TEAM_DOMAIN / ACCESS_AUD_TAG / ACCESS_ADMIN_EMAILS（カンマ区切り）
// ※ これらの値は提案書 section 8 の未決定事項であり、現時点では実在しない。
//   Dashboard で Access app を作成して初めて確定する（人の操作・別途承認）。
const verifier = createAccessVerifier({
  teamDomain: env.ACCESS_TEAM_DOMAIN,
  audTag: env.ACCESS_AUD_TAG,
  adminEmails: () => env.ACCESS_ADMIN_EMAILS.split(',').map((s) => s.trim()),
});

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname.startsWith('/api/admin/')) {
      const result = await verifier.verifyRequest(request);
      if (!result.ok) {
        // 401: 未認証・トークン不正 / 403: allowlist 非該当
        return new Response('Forbidden', { status: result.status });
      }
      // result.email を製品の管理者 allowlist・既存の権限関数と突き合わせる
    }
    // 公開経路は従来どおり
  },
};
```

## テスト

Node.js 18 以上（`node:test` と WebCrypto を使用）。依存のインストールは不要。

```sh
node --test auth/*.test.js   # リポジトリ直下から
# または
cd auth && node --test
```

テストは提案書 section 7 の管理者行に加え、セキュリティ調査で検出したホールの回帰テストを固定する: 正しい JWT は成功、署名不正・改ざん・期限切れ・`nbf` 未到来・`aud`/`iss` 不一致・`alg` 不正・`kid` 欠落/未知/過長・巨大トークン・`exp`/`nbf` の非有限値・JWKS 障害（ネガティブキャッシュ・回復）・同時リクエストの single-flight・設定不足・allowlist 空/取得失敗/削除（即時失効）・不正トークンでの allowlist 非解決・`use` 不正な JWK の拒否、など 36 件。

## 注意

- このリポジトリは `wrangler.jsonc` の `assets.directory: "./"` により**全体が静的サイトとして公開される**。`auth/` も `branchead.com/auth/` 配下に公開されるが、コードに secret は含めないこと（team domain・AUD tag・allowlist の実値もここに書かない）。
- 提案書との関係: このディレクトリは提案書を置き換えるものではなく、その一部を実装したもの。既存の [`series/AUTH.md`](../series/AUTH.md)（系列 SSO を作らない方針）は変更していない。
- push / deploy / Dashboard 変更 / secret 変更 / 各製品への組み込みは、明示的な承認なしに実行しない。
