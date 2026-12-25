/**
 * Cloudflare Access JWT 検証モジュール（branchead 系列共通）
 *
 * series/AUTH-HYBRID-PROPOSAL.md の Phase 1「管理者 Access の pilot」のうち,
 * Worker 側の JWT 検証（手順 2）に相当する実装。依存ゼロの ES モジュールで,
 * Cloudflare Workers と Node.js（テスト）の両方で動作する（WebCrypto + fetch のみ使用）。
 *
 * 設計原則:
 * - fail closed: 設定不足・JWKS 取得失敗・署名不正・クレーム不正はすべて拒否する。
 * - RS256 のみ許可。alg=none / HS256 などは拒否する（algorithm confusion 対策）。
 * - iss / aud / exp / nbf / kid を検証する。exp / nbf は有限数であることも確認する。
 * - kid は URL・パス・クエリに一切使わず、キャッシュの Map キーとしてだけ扱う
 *   （kid injection / SSRF 対策）。長すぎる kid は照合もリフェッチもしない。
 * - JWKS は isolate 内にキャッシュし、未知の kid では取得し直す
 *   （リフェッチは isolate 内でグローバルに throttle）。
 * - JWKS 取得失敗はネガティブキャッシュし、障害中に毎リクエスト IdP を叩かない。
 *   取得は single-flight で共有し、コールドスタートのスタンピードを防ぐ。
 * - トークンサイズに上限を設け、巨大 JWT の decode / JSON.parse による DoS を防ぐ。
 * - JWT の email を製品の管理者 allowlist と毎リクエスト照合する。
 *   allowlist は署名・クレーム検証を通ったトークンに対してだけ解決する
 *   （不正トークンで D1 等の参照を消費させない）。空・取得失敗は全拒否（fail closed）。
 * - トークン本体・署名・secret を理由文字列やログに含めない。
 *
 * このモジュールは「本人確認（Authn）」だけを担当する。製品内の owner / ロール /
 * グループ管理権限（Authz）は各製品の D1 と既存の権限関数が毎リクエスト検査する
 * （IdP の email だけで昇格させない）。
 */

const ALG_ALLOWLIST = new Set(['RS256']);

/** JWKS キャッシュの既定 TTL（ミリ秒）。鍵ローテーションに追従するため短めに保つ。 */
const DEFAULT_JWKS_TTL_MS = 60 * 60 * 1000;

/** 未知 kid による JWKS リフェッチの最小間隔（ミリ秒）。随机 kid による DoS を防ぐ。 */
const DEFAULT_UNKNOWN_KID_REFETCH_INTERVAL_MS = 60 * 1000;

/** JWKS 取得失敗のネガティブキャッシュ TTL（ミリ秒）。障害中の再試行を抑制する。 */
const DEFAULT_JWKS_FAILURE_TTL_MS = 30 * 1000;

/** トークン文字列の最大長。Access JWT は通常 1〜2KB なので 16KiB で十分。 */
const DEFAULT_MAX_TOKEN_LENGTH = 16 * 1024;

/** kid の最大長。これ超えは照合・リフェッチの対象外とする。 */
const MAX_KID_LENGTH = 1024;

/** exp / nbf 検証の時計ずれ許容（秒）。既定 0（厳密）。 */
const DEFAULT_CLOCK_SKEW_SECONDS = 0;

function base64UrlToBytes(value) {
  if (typeof value !== 'string' || value.length === 0) return null;
  const base64 = value.replace(/-/g, '+').replace(/_/g, '/');
  const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4);
  let binary;
  try {
    binary = atob(padded);
  } catch {
    return null;
  }
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

function decodeJsonSegment(segment) {
  const bytes = base64UrlToBytes(segment);
  if (!bytes) return null;
  try {
    return JSON.parse(new TextDecoder().decode(bytes));
  } catch {
    return null;
  }
}

function normalizeTeamDomain(teamDomain) {
  if (typeof teamDomain !== 'string') return null;
  const trimmed = teamDomain.trim().replace(/^https?:\/\//, '').replace(/\/+$/, '');
  return trimmed.length > 0 ? trimmed : null;
}

function normalizeEmail(email) {
  if (typeof email !== 'string') return null;
  const trimmed = email.trim().toLowerCase();
  return trimmed.length > 0 ? trimmed : null;
}

function fail(status, reason) {
  return { ok: false, status, reason };
}

/**
 * Access JWT 検証器を作成する。
 *
 * @param {object} config
 * @param {string} config.teamDomain - Cloudflare team domain（例: "example.cloudflareaccess.com"）。
 *   プロトコル付きで渡しても正規化する。必須。
 * @param {string} config.audTag - 対象 Access app の AUD tag。必須。
 * @param {string[]|Function} config.adminEmails - 管理者 email allowlist。
 *   配列、または配列を返す関数（非同期可。D1 などから毎回引く場合に使用）。
 *   空配列・未設定・取得失敗は全拒否（fail closed）。
 * @param {Function} [config.fetchImpl] - fetch 互換関数（テスト用。既定は globalThis.fetch）。
 * @param {Function} [config.now] - 現在時刻（ミリ秒）を返す関数（テスト用。既定は Date.now）。
 * @param {number} [config.jwksTtlMs] - JWKS キャッシュ TTL。既定 1 時間。
 * @param {number} [config.jwksFailureTtlMs] - JWKS 取得失敗のネガティブキャッシュ TTL。既定 30 秒。
 * @param {number} [config.unknownKidRefetchIntervalMs] - 未知 kid リフェッチの最小間隔。既定 60 秒。
 * @param {number} [config.maxTokenLength] - トークン文字列の最大長。既定 16384。
 * @param {number} [config.clockSkewSeconds] - exp / nbf の許容ずれ（秒）。既定 0。
 */
export function createAccessVerifier(config = {}) {
  const teamDomain = normalizeTeamDomain(config.teamDomain);
  const audTag = typeof config.audTag === 'string' && config.audTag.trim().length > 0
    ? config.audTag.trim()
    : null;
  const adminEmailsSource = config.adminEmails;
  const fetchImpl = config.fetchImpl ?? globalThis.fetch?.bind(globalThis);
  const now = config.now ?? (() => Date.now());
  const jwksTtlMs = config.jwksTtlMs ?? DEFAULT_JWKS_TTL_MS;
  const jwksFailureTtlMs = config.jwksFailureTtlMs ?? DEFAULT_JWKS_FAILURE_TTL_MS;
  const unknownKidRefetchIntervalMs =
    config.unknownKidRefetchIntervalMs ?? DEFAULT_UNKNOWN_KID_REFETCH_INTERVAL_MS;
  const maxTokenLength = config.maxTokenLength ?? DEFAULT_MAX_TOKEN_LENGTH;
  const clockSkewSeconds = config.clockSkewSeconds ?? DEFAULT_CLOCK_SKEW_SECONDS;

  const expectedIssuer = teamDomain ? `https://${teamDomain}` : null;
  const jwksUrl = teamDomain ? `https://${teamDomain}/cdn-cgi/access/certs` : null;

  // allowlist は毎リクエスト解決する。配列ならそのまま、関数なら都度呼び出す。
  // これにより、D1 等から引く場合もアドレス削除が即時失効に反映される。
  async function resolveAllowlist() {
    let list;
    try {
      list =
        typeof adminEmailsSource === 'function'
          ? await adminEmailsSource()
          : adminEmailsSource;
    } catch {
      return null; // fail closed
    }
    if (!Array.isArray(list)) return new Set();
    return new Set(list.map(normalizeEmail).filter((e) => e !== null));
  }

  // isolate 内キャッシュ。key: kid -> JWK、および取得時刻。
  let jwksCache = null; // { keys: Map<kid, jwk>, fetchedAt: number }
  // 直近の JWKS 取得失敗時刻。ネガティブキャッシュとして再試行を抑制する。
  let jwksFailedAt = -Infinity;
  // 取得中の Promise。同時リクエストで共有し、IdP へのスタンピードを防ぐ（single-flight）。
  let jwksInFlight = null;
  // 未知 kid による強制リフェッチの最終時刻（isolate 内でグローバルに throttle）。
  // kid ごとの throttle では随机 kid を変える DoS を防げないため、全体で間隔を制限する。
  let lastForcedRefetchAt = 0;

  async function fetchJwks() {
    if (typeof fetchImpl !== 'function' || jwksUrl === null) {
      jwksFailedAt = now();
      return null; // fail closed
    }
    let response;
    try {
      response = await fetchImpl(jwksUrl);
    } catch {
      jwksFailedAt = now();
      return null; // fail closed
    }
    if (!response || response.ok !== true) {
      jwksFailedAt = now();
      return null; // fail closed
    }
    let body;
    try {
      body = await response.json();
    } catch {
      jwksFailedAt = now();
      return null; // fail closed
    }
    if (!body || !Array.isArray(body.keys)) {
      jwksFailedAt = now();
      return null; // fail closed
    }
    const keys = new Map();
    for (const jwk of body.keys) {
      if (
        jwk &&
        typeof jwk === 'object' &&
        typeof jwk.kid === 'string' &&
        jwk.kid.length > 0 &&
        jwk.kid.length <= MAX_KID_LENGTH &&
        jwk.kty === 'RSA' &&
        (jwk.alg === undefined || jwk.alg === 'RS256') &&
        (jwk.use === undefined || jwk.use === 'sig') &&
        (!Array.isArray(jwk.key_ops) || jwk.key_ops.includes('verify'))
      ) {
        keys.set(jwk.kid, jwk);
      }
    }
    jwksCache = { keys, fetchedAt: now() };
    jwksFailedAt = -Infinity;
    return jwksCache;
  }

  async function loadJwks(forceRefetch) {
    const nowMs = now();
    if (
      !forceRefetch &&
      jwksCache !== null &&
      nowMs - jwksCache.fetchedAt < jwksTtlMs
    ) {
      return jwksCache;
    }
    // ネガティブキャッシュ: 直近で取得が失敗している間は再取得せず fail closed。
    // 障害中に毎リクエスト IdP へ叩きに行くのを防ぐ。
    if (nowMs - jwksFailedAt < jwksFailureTtlMs) return null;
    if (jwksInFlight === null) {
      jwksInFlight = fetchJwks().finally(() => {
        jwksInFlight = null;
      });
    }
    return jwksInFlight;
  }

  async function findKey(kid) {
    let cache = await loadJwks(false);
    if (cache !== null && cache.keys.has(kid)) return cache.keys.get(kid);

    // 未知の kid: グローバルに throttle しつつ一度だけ取り直す。
    // 鍵ローテーション直後は最大 unknownKidRefetchIntervalMs だけ反映が遅れる。
    const nowMs = now();
    if (nowMs - lastForcedRefetchAt >= unknownKidRefetchIntervalMs) {
      lastForcedRefetchAt = nowMs;
      cache = await loadJwks(true);
      if (cache !== null && cache.keys.has(kid)) return cache.keys.get(kid);
    }
    return null;
  }

  /**
   * JWT 文字列を検証する。
   * @returns {Promise<{ok: true, email: string, payload: object}
   *   | {ok: false, status: 401|403, reason: string}>}
   */
  async function verifyToken(token) {
    if (teamDomain === null || audTag === null || expectedIssuer === null) {
      return fail(401, 'missing_config');
    }
    if (typeof token !== 'string' || token.length === 0) {
      return fail(401, 'missing_token');
    }
    // サイズ上限: 巨大なトークンの base64 decode / JSON.parse による DoS を防ぐ。
    if (token.length > maxTokenLength) {
      return fail(401, 'token_too_large');
    }

    const parts = token.split('.');
    if (parts.length !== 3) return fail(401, 'malformed_token');
    const [headerSegment, payloadSegment, signatureSegment] = parts;

    const header = decodeJsonSegment(headerSegment);
    const payload = decodeJsonSegment(payloadSegment);
    const signature = base64UrlToBytes(signatureSegment);
    if (header === null || payload === null || signature === null) {
      return fail(401, 'malformed_token');
    }
    if (typeof header !== 'object' || typeof payload !== 'object') {
      return fail(401, 'malformed_token');
    }

    // alg は allowlist 方式（RS256 のみ）。none / HS256 などはここで拒否される。
    if (typeof header.alg !== 'string' || !ALG_ALLOWLIST.has(header.alg)) {
      return fail(401, 'bad_alg');
    }
    if (typeof header.kid !== 'string' || header.kid.length === 0) {
      return fail(401, 'missing_kid');
    }
    // 長すぎる kid はキャッシュ照合もリフェッチも行わない（リソース消費の抑制）。
    if (header.kid.length > MAX_KID_LENGTH) {
      return fail(401, 'unknown_kid');
    }

    const jwk = await findKey(header.kid);
    if (jwk === null) return fail(401, 'unknown_kid');

    let cryptoKey;
    try {
      cryptoKey = await crypto.subtle.importKey(
        'jwk',
        jwk,
        { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' },
        false,
        ['verify'],
      );
    } catch {
      return fail(401, 'unknown_kid');
    }

    const data = new TextEncoder().encode(`${headerSegment}.${payloadSegment}`);
    let signatureOk = false;
    try {
      signatureOk = await crypto.subtle.verify(
        { name: 'RSASSA-PKCS1-v1_5' },
        cryptoKey,
        signature,
        data,
      );
    } catch {
      signatureOk = false;
    }
    if (!signatureOk) return fail(401, 'bad_signature');

    // クレーム検証。iss / aud は完全一致、exp / nbf は現在時刻と比較する。
    if (payload.iss !== expectedIssuer) return fail(401, 'bad_iss');

    const aud = payload.aud;
    const audMatches =
      aud === audTag || (Array.isArray(aud) && aud.includes(audTag));
    if (!audMatches) return fail(401, 'bad_aud');

    const nowSeconds = now() / 1000;
    // exp / nbf は有限数であることを要求する。JSON の 1e999 は Infinity に
    // パースされるため、有限性を確認しないと「永遠に有効な」トークンになる。
    if (
      typeof payload.exp !== 'number' ||
      !Number.isFinite(payload.exp) ||
      nowSeconds - clockSkewSeconds >= payload.exp
    ) {
      return fail(401, 'expired');
    }
    if (
      payload.nbf !== undefined &&
      (typeof payload.nbf !== 'number' ||
        !Number.isFinite(payload.nbf) ||
        nowSeconds + clockSkewSeconds < payload.nbf)
    ) {
      return fail(401, 'not_yet_valid');
    }

    const email = normalizeEmail(payload.email);
    if (email === null) return fail(401, 'missing_email');

    // allowlist は署名・クレーム検証を通ったトークンに対してだけ解決する。
    // 不正なトークンで D1 等の allowlist 参照を消費させない（DoS 増幅の防止）。
    // 照合は毎リクエスト行うため、削除されたアドレスは即時失効する。
    const allowlist = await resolveAllowlist();
    if (allowlist === null) {
      return fail(403, 'allowlist_unavailable');
    }
    if (allowlist.size === 0) {
      return fail(403, 'allowlist_empty');
    }
    if (!allowlist.has(email)) return fail(403, 'email_not_allowed');

    return { ok: true, email, payload };
  }

  /**
   * Request からトークンを取り出して検証する。
   * 優先順位: CF-Access-Jwt-Assertion ヘッダ → CF_Authorization Cookie。
   */
  async function verifyRequest(request) {
    let token = null;
    try {
      token = request.headers.get('cf-access-jwt-assertion');
    } catch {
      token = null;
    }
    if (!token) {
      const cookieHeader = request.headers.get('cookie') ?? '';
      for (const part of cookieHeader.split(';')) {
        const index = part.indexOf('=');
        if (index === -1) continue;
        const name = part.slice(0, index).trim();
        if (name === 'CF_Authorization') {
          token = part.slice(index + 1).trim();
          break;
        }
      }
    }
    return verifyToken(token);
  }

  return { verifyToken, verifyRequest };
}
