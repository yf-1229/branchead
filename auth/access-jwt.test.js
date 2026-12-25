import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { createAccessVerifier } from './access-jwt.js';

/**
 * series/AUTH-HYBRID-PROPOSAL.md section 7「受け入れテスト」の管理者行に対応するテスト。
 * 成功系だけでなく、署名不正・期限切れ・aud/iss 不一致・allowlist 削除・
 * JWKS 障害・設定不足をすべて拒否すること（fail closed）を固定する。
 *
 * 実行: リポジトリ直下で `node --test auth/`
 */

const TEAM_DOMAIN = 'test.cloudflareaccess.com';
const ISSUER = `https://${TEAM_DOMAIN}`;
const AUD_TAG = 'aud-test-tag-0000';
const ADMIN_EMAIL = 'admin@example.com';
const NOW_MS = 1_700_000_000_000;
const NOW_S = NOW_MS / 1000;

function base64UrlEncode(bytes) {
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

async function generateSigner(kid) {
  const { publicKey, privateKey } = await crypto.subtle.generateKey(
    {
      name: 'RSASSA-PKCS1-v1_5',
      modulusLength: 2048,
      publicExponent: new Uint8Array([1, 0, 1]),
      hash: 'SHA-256',
    },
    true,
    ['sign', 'verify'],
  );
  const jwk = await crypto.subtle.exportKey('jwk', publicKey);
  jwk.kid = kid;
  jwk.alg = 'RS256';
  jwk.use = 'sig';
  return { privateKey, jwk };
}

async function signJwt(signer, header, payload) {
  return signJwtRaw(signer, header, JSON.stringify(payload));
}

/** payload を JSON 文字列のまま署名する（JSON.stringify では作れない値のテスト用）。 */
async function signJwtRaw(signer, header, payloadJson) {
  const encoder = new TextEncoder();
  const headerSegment = base64UrlEncode(encoder.encode(JSON.stringify(header)));
  const payloadSegment = base64UrlEncode(encoder.encode(payloadJson));
  const data = encoder.encode(`${headerSegment}.${payloadSegment}`);
  const signature = await crypto.subtle.sign(
    { name: 'RSASSA-PKCS1-v1_5' },
    signer.privateKey,
    data,
  );
  return `${headerSegment}.${payloadSegment}.${base64UrlEncode(new Uint8Array(signature))}`;
}

function validPayload(overrides = {}) {
  return {
    iss: ISSUER,
    aud: AUD_TAG,
    email: ADMIN_EMAIL,
    exp: NOW_S + 3600,
    nbf: NOW_S - 60,
    iat: NOW_S - 60,
    sub: 'user-id-1',
    ...overrides,
  };
}

/** JWKS を返す fetch のスタブ。calls にリクエストした URL を記録する。 */
function makeFetchStub(keysByKid, { failFetch = false } = {}) {
  const calls = [];
  const fetchImpl = async (url) => {
    calls.push(url);
    if (failFetch) {
      return { ok: false, status: 500, json: async () => { throw new Error('boom'); } };
    }
    const keys = [...keysByKid.values()];
    return { ok: true, status: 200, json: async () => ({ keys }) };
  };
  return { fetchImpl, calls };
}

function makeVerifier(signer, overrides = {}) {
  const keysByKid = new Map([[signer.jwk.kid, signer.jwk]]);
  const { fetchImpl, calls } = makeFetchStub(keysByKid, overrides);
  const verifier = createAccessVerifier({
    teamDomain: TEAM_DOMAIN,
    audTag: AUD_TAG,
    adminEmails: [ADMIN_EMAIL],
    fetchImpl,
    now: () => NOW_MS,
    ...overrides,
  });
  return { verifier, calls, keysByKid };
}

async function makeSignerAndVerifier(overrides = {}) {
  const signer = await generateSigner('key-1');
  return { signer, ...makeVerifier(signer, overrides) };
}

describe('Access JWT 検証: 成功系', () => {
  it('正しい JWT を受け入れ、email を返す', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(
      signer,
      { alg: 'RS256', kid: 'key-1', typ: 'JWT' },
      validPayload(),
    );
    const result = await verifier.verifyToken(token);
    assert.equal(result.ok, true);
    assert.equal(result.email, ADMIN_EMAIL);
    assert.equal(result.payload.sub, 'user-id-1');
  });

  it('aud が配列で AUD tag を含む場合は受け入れる', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(
      signer,
      { alg: 'RS256', kid: 'key-1' },
      validPayload({ aud: ['other-tag', AUD_TAG] }),
    );
    const result = await verifier.verifyToken(token);
    assert.equal(result.ok, true);
  });

  it('CF_Authorization Cookie からのトークンも検証する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    const request = new Request('https://example.com/api/admin/reports', {
      headers: { cookie: `CF_Authorization=${token}; other=1` },
    });
    const result = await verifier.verifyRequest(request);
    assert.equal(result.ok, true);
  });

  it('CF-Access-Jwt-Assertion ヘッダを Cookie より優先する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const goodToken = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    const request = new Request('https://example.com/api/admin/reports', {
      headers: {
        'cf-access-jwt-assertion': goodToken,
        cookie: 'CF_Authorization=forged.token.value',
      },
    });
    const result = await verifier.verifyRequest(request);
    assert.equal(result.ok, true);
  });

  it('JWKS はキャッシュされ、同じ kid の再検証で再取得しない', async () => {
    const { signer, verifier, calls } = await makeSignerAndVerifier();
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    await verifier.verifyToken(token);
    await verifier.verifyToken(token);
    assert.equal(calls.length, 1);
  });
});

describe('Access JWT 検証: 拒否系（fail closed）', () => {
  it('トークン欠落は 401 で拒否する', async () => {
    const { verifier } = await makeSignerAndVerifier();
    const result = await verifier.verifyRequest(new Request('https://example.com/admin'));
    assert.deepEqual(result, { ok: false, status: 401, reason: 'missing_token' });
  });

  it('形式が壊れたトークンは 401 で拒否する', async () => {
    const { verifier } = await makeSignerAndVerifier();
    for (const token of ['abc', 'a.b', 'a.b.c.d', '!!!.@@@.###', 'a.b.']) {
      const result = await verifier.verifyToken(token);
      assert.equal(result.ok, false, `token: ${token}`);
      assert.equal(result.status, 401);
    }
  });

  it('署名不正（別の鍵で署名）は 401 で拒否する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const attacker = await generateSigner('key-1'); // 同じ kid を名乗る攻撃者鍵
    const forged = await signJwt(attacker, { alg: 'RS256', kid: 'key-1' }, validPayload());
    const result = await verifier.verifyToken(forged);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'bad_signature' });
  });

  it('改ざんされた payload は 401 で拒否する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    const [header, , signature] = token.split('.');
    const encoder = new TextEncoder();
    const tamperedPayload = base64UrlEncode(
      encoder.encode(JSON.stringify(validPayload({ email: 'attacker@example.com' }))),
    );
    const result = await verifier.verifyToken(`${header}.${tamperedPayload}.${signature}`);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'bad_signature' });
  });

  it('期限切れ（exp 過去）は 401 で拒否する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(
      signer,
      { alg: 'RS256', kid: 'key-1' },
      validPayload({ exp: NOW_S - 1 }),
    );
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'expired' });
  });

  it('nbf が未来のトークンは 401 で拒否する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(
      signer,
      { alg: 'RS256', kid: 'key-1' },
      validPayload({ nbf: NOW_S + 3600 }),
    );
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'not_yet_valid' });
  });

  it('wrong aud は 401 で拒否する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(
      signer,
      { alg: 'RS256', kid: 'key-1' },
      validPayload({ aud: 'another-app-tag' }),
    );
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'bad_aud' });
  });

  it('wrong iss は 401 で拒否する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(
      signer,
      { alg: 'RS256', kid: 'key-1' },
      validPayload({ iss: 'https://attacker.cloudflareaccess.com' }),
    );
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'bad_iss' });
  });

  it('alg=none / HS256 は 401 で拒否する（allowlist 方式）', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    for (const alg of ['none', 'HS256', 'RS384', 'ES256']) {
      const token = await signJwt(signer, { alg, kid: 'key-1' }, validPayload());
      const result = await verifier.verifyToken(token);
      assert.equal(result.ok, false, `alg: ${alg}`);
      assert.equal(result.reason, 'bad_alg');
    }
  });

  it('kid 欠落は 401 で拒否する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(signer, { alg: 'RS256' }, validPayload());
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'missing_kid' });
  });

  it('未知の kid は JWKS を取り直し、それでも未知なら 401 で拒否する', async () => {
    const { signer, verifier, calls } = await makeSignerAndVerifier();
    const token = await signJwt(signer, { alg: 'RS256', kid: 'unknown-key' }, validPayload());
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'unknown_kid' });
    // 初回取得 + 未知 kid によるリフェッチの 2 回
    assert.equal(calls.length, 2);
  });

  it('未知 kid のリフェッチは throttle され、随机 kid で DoS にならない', async () => {
    const { signer, verifier, calls } = await makeSignerAndVerifier();
    for (let i = 0; i < 5; i++) {
      const token = await signJwt(
        signer,
        { alg: 'RS256', kid: `random-kid-${i}` },
        validPayload(),
      );
      const result = await verifier.verifyToken(token);
      assert.equal(result.reason, 'unknown_kid');
    }
    // 初回取得 + 最初の未知 kid のリフェッチのみ。以降は throttle で抑制される。
    assert.equal(calls.length, 2);
  });

  it('鍵ローテーション: 未知 kid のリフェッチで新しい鍵を取得して受け入れる', async () => {
    const { signer, verifier, keysByKid } = await makeSignerAndVerifier();
    const newSigner = await generateSigner('key-2');
    keysByKid.set('key-2', newSigner.jwk);
    const token = await signJwt(newSigner, { alg: 'RS256', kid: 'key-2' }, validPayload());
    const result = await verifier.verifyToken(token);
    assert.equal(result.ok, true);
  });

  it('JWKS 取得失敗は fail closed で 401 を返す', async () => {
    const { signer, verifier } = await makeSignerAndVerifier({ failFetch: true });
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    const result = await verifier.verifyToken(token);
    assert.equal(result.ok, false);
    assert.equal(result.status, 401);
    assert.equal(result.reason, 'unknown_kid');
  });

  it('設定不足（teamDomain / audTag なし）は fail closed で拒否する', async () => {
    const signer = await generateSigner('key-1');
    const { fetchImpl } = makeFetchStub(new Map([[signer.jwk.kid, signer.jwk]]));
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    for (const config of [
      { audTag: AUD_TAG, adminEmails: [ADMIN_EMAIL] },
      { teamDomain: TEAM_DOMAIN, adminEmails: [ADMIN_EMAIL] },
      { teamDomain: '', audTag: AUD_TAG, adminEmails: [ADMIN_EMAIL] },
    ]) {
      const verifier = createAccessVerifier({ ...config, fetchImpl, now: () => NOW_MS });
      const result = await verifier.verifyToken(token);
      assert.deepEqual(result, { ok: false, status: 401, reason: 'missing_config' });
    }
  });

  it('allowlist が空の場合は全拒否する（fail closed）', async () => {
    const { signer, verifier } = await makeSignerAndVerifier({ adminEmails: [] });
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 403, reason: 'allowlist_empty' });
  });

  it('allowlist にない email は 403 で拒否する（IdP の email だけで昇格させない）', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(
      signer,
      { alg: 'RS256', kid: 'key-1' },
      validPayload({ email: 'someone@example.com' }),
    );
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 403, reason: 'email_not_allowed' });
  });

  it('allowlist から削除された email は即時失効する（毎リクエスト照合）', async () => {
    const signer = await generateSigner('key-1');
    const keysByKid = new Map([[signer.jwk.kid, signer.jwk]]);
    const { fetchImpl } = makeFetchStub(keysByKid);
    // D1 などから毎回引く状況を模倣し、関数で allowlist を渡す。
    const adminEmails = [ADMIN_EMAIL];
    const verifier = createAccessVerifier({
      teamDomain: TEAM_DOMAIN,
      audTag: AUD_TAG,
      adminEmails: () => adminEmails,
      fetchImpl,
      now: () => NOW_MS,
    });
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());

    const before = await verifier.verifyToken(token);
    assert.equal(before.ok, true);

    // 運営者が allowlist からアドレスを削除する。
    adminEmails.length = 0;
    adminEmails.push('other@example.com');

    const after = await verifier.verifyToken(token);
    assert.deepEqual(after, { ok: false, status: 403, reason: 'email_not_allowed' });
  });

  it('allowlist の取得失敗（関数が例外）は fail closed で拒否する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier({
      adminEmails: () => {
        throw new Error('D1 unavailable');
      },
    });
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 403, reason: 'allowlist_unavailable' });
  });

  it('email クレーム欠落は 401 で拒否する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const payload = validPayload();
    delete payload.email;
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, payload);
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'missing_email' });
  });

  it('email の大文字小文字の違いは正規化して照合する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(
      signer,
      { alg: 'RS256', kid: 'key-1' },
      validPayload({ email: 'Admin@Example.COM' }),
    );
    const result = await verifier.verifyToken(token);
    assert.equal(result.ok, true);
    assert.equal(result.email, ADMIN_EMAIL);
  });

  it('拒否理由にトークン本体・署名・secret を含めない', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    const result = await verifier.verifyToken(`${token}.extra`);
    assert.equal(result.ok, false);
    const serialized = JSON.stringify(result);
    assert.equal(serialized.includes(token.split('.')[2]), false);
    assert.equal(serialized.includes('admin@example.com'), false);
  });
});

describe('セキュリティ調査に基づく硬派生（DoS・境界値）', () => {
  it('上限超えの巨大トークンは token_too_large で拒否する', async () => {
    const { verifier } = await makeSignerAndVerifier();
    const huge = 'A'.repeat(16 * 1024 + 1);
    const result = await verifier.verifyToken(huge);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'token_too_large' });
    // 上限ちょうどはサイズ検査を通過し、通常の形式検査へ進む
    const atLimit = 'A'.repeat(16 * 1024);
    const boundary = await verifier.verifyToken(atLimit);
    assert.equal(boundary.reason, 'malformed_token');
  });

  it('長すぎる kid は JWKS を取得せずに拒否する', async () => {
    const { signer, verifier, calls } = await makeSignerAndVerifier();
    const longKid = 'k'.repeat(2000);
    const token = await signJwt(signer, { alg: 'RS256', kid: longKid }, validPayload());
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'unknown_kid' });
    assert.equal(calls.length, 0);
  });

  it('exp が有限でないトークン（1e999 → Infinity）は拒否する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const payloadJson = JSON.stringify(validPayload()).replace(
      /"exp":[0-9.]+/,
      '"exp":1e999',
    );
    const token = await signJwtRaw(signer, { alg: 'RS256', kid: 'key-1' }, payloadJson);
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'expired' });
  });

  it('nbf が有限でないトークン（1e999 → Infinity）は拒否する', async () => {
    const { signer, verifier } = await makeSignerAndVerifier();
    const payloadJson = JSON.stringify(validPayload()).replace(
      /"nbf":[0-9.]+/,
      '"nbf":1e999',
    );
    const token = await signJwtRaw(signer, { alg: 'RS256', kid: 'key-1' }, payloadJson);
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'not_yet_valid' });
  });

  it('JWKS 障害が続く間はネガティブキャッシュで再取得を抑制する', async () => {
    const { signer, verifier, calls } = await makeSignerAndVerifier({ failFetch: true });
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    for (let i = 0; i < 5; i++) {
      const result = await verifier.verifyToken(token);
      assert.equal(result.ok, false);
      assert.equal(result.status, 401);
    }
    // 5 回の検証で IdP への取得は初回の 1 回だけ（障害中に叩きに行かない）
    assert.equal(calls.length, 1);
  });

  it('JWKS 障害からネガティブキャッシュ TTL 経過後は回復して受け入れる', async () => {
    const signer = await generateSigner('key-1');
    let currentTime = NOW_MS;
    let failing = true;
    const calls = [];
    const fetchImpl = async (url) => {
      calls.push(url);
      if (failing) return { ok: false, status: 500, json: async () => ({}) };
      return { ok: true, status: 200, json: async () => ({ keys: [signer.jwk] }) };
    };
    const verifier = createAccessVerifier({
      teamDomain: TEAM_DOMAIN,
      audTag: AUD_TAG,
      adminEmails: [ADMIN_EMAIL],
      fetchImpl,
      now: () => currentTime,
    });
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());

    const down = await verifier.verifyToken(token);
    assert.equal(down.ok, false);
    assert.equal(calls.length, 1);

    // ネガティブキャッシュ TTL（既定 30 秒）以内では再取得しない
    currentTime += 10_000;
    const stillDown = await verifier.verifyToken(token);
    assert.equal(stillDown.ok, false);
    assert.equal(calls.length, 1);

    // TTL 経過後に回復する
    failing = false;
    currentTime += 31_000;
    const recovered = await verifier.verifyToken(token);
    assert.equal(recovered.ok, true);
    assert.equal(calls.length, 2);
  });

  it('コールドスタートの同時リクエストは single-flight で JWKS 取得が 1 回になる', async () => {
    const signer = await generateSigner('key-1');
    const calls = [];
    const fetchImpl = async (url) => {
      calls.push(url);
      await new Promise((resolve) => setTimeout(resolve, 20));
      return { ok: true, status: 200, json: async () => ({ keys: [signer.jwk] }) };
    };
    const verifier = createAccessVerifier({
      teamDomain: TEAM_DOMAIN,
      audTag: AUD_TAG,
      adminEmails: [ADMIN_EMAIL],
      fetchImpl,
      now: () => NOW_MS,
    });
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    const results = await Promise.all([
      verifier.verifyToken(token),
      verifier.verifyToken(token),
      verifier.verifyToken(token),
    ]);
    assert.equal(calls.length, 1);
    for (const result of results) assert.equal(result.ok, true);
  });

  it('不正なトークンでは allowlist を解決しない（DoS 増幅の防止）', async () => {
    const signer = await generateSigner('key-1');
    const { fetchImpl } = makeFetchStub(new Map([[signer.jwk.kid, signer.jwk]]));
    let allowlistCalls = 0;
    const verifier = createAccessVerifier({
      teamDomain: TEAM_DOMAIN,
      audTag: AUD_TAG,
      adminEmails: () => {
        allowlistCalls += 1;
        return [ADMIN_EMAIL];
      },
      fetchImpl,
      now: () => NOW_MS,
    });

    const bad = await verifier.verifyToken('garbage.token.value');
    assert.equal(bad.ok, false);
    assert.equal(allowlistCalls, 0);

    const good = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    const okResult = await verifier.verifyToken(good);
    assert.equal(okResult.ok, true);
    assert.equal(allowlistCalls, 1);
  });

  it('use が sig でない JWK は検証に使わない', async () => {
    const signer = await generateSigner('key-1');
    const encJwk = { ...signer.jwk, use: 'enc' };
    const { fetchImpl } = makeFetchStub(new Map([[encJwk.kid, encJwk]]));
    const verifier = createAccessVerifier({
      teamDomain: TEAM_DOMAIN,
      audTag: AUD_TAG,
      adminEmails: [ADMIN_EMAIL],
      fetchImpl,
      now: () => NOW_MS,
    });
    const token = await signJwt(signer, { alg: 'RS256', kid: 'key-1' }, validPayload());
    const result = await verifier.verifyToken(token);
    assert.deepEqual(result, { ok: false, status: 401, reason: 'unknown_kid' });
  });
});
