# 系列認証のハイブリッド構成（提案・設計のみ）

## 1. 位置づけ

本文書は、branchead 系列の認証を「管理者向け Cloudflare Access」と「一般ユーザー向け OIDC」に分離する場合の設計案である。既存の [`AUTH.md`](./AUTH.md) を置き換えたものではなく、採用する場合は別途 `AUTH.md` を改訂する。

**この版は設計書だけであり、中央認証 Worker の実装、依存追加、Dashboard 変更、secret 変更、デプロイは含まない。**

審査に使ったリビジョン:

- Oyster / oclabo: `fc9197bf298abb98331936a171c1e2c657bbed07`
- Cycload: `e9610f16c49144ea4a84613196ee93d7ad5f043c`
- mask: `aff64f3983b4ae61b3078f630406085f632b2da4`
- jouhou: `26dcfcb6c9b090d2c9d517da0eb7c7506ffb260a`

## 2. 目的と非目的

### 目的

- 運営者アカウントの認証・停止・監査を一箇所で管理する。
- 一般ユーザーが必要な製品だけ、標準的な OIDC で同じ本人確認を再利用できるようにする。
- OTP、セッション、署名鍵、レート制限を製品ごとへ無計画に複製しない。
- 既存の公開・匿名・ローカル専用という製品特性を壊さない。

### 非目的

- 全サイトへ共通アカウントを強制しない。
- Cycload の匿名投稿や jouhou のローカル学習記録をサーバーアカウント化しない。
- mask の CLI / vault / install サイトへ SSO を導入しない。
- IdP が証明した email だけで、製品内の owner・管理者・グループ管理権限を自動付与しない。
- OIDC Provider のプロトコル実装を自前で一から作らない。

## 3. 基本構成

```text
運営者
  │
  ▼
Cloudflare Access ── IdP（既存 OIDC / Google / One-Time PIN など）
  │  default-deny policy、group / email、session、audit log
  ▼
各製品の /admin または /api/admin/*
  │  Worker でも Access JWT を検証（workers.dev 迂回を塞ぐ）
  │  email を製品の管理者 allowlist と毎リクエスト照合
  ▼
製品内の管理操作

一般ユーザー（必要な製品だけ）
  │
  ▼
OIDC Authorization Code + PKCE（managed CIAM または保守された OP 実装）
  │  state / nonce / exact redirect_uri / short-lived code / JWKS
  ▼
各製品のセッション
  │  製品側で user status と tenant membership を毎回検証
  ▼
製品内のグループ・ロール・データ
```

### 責任分界

| 層 | 担当 | やらないこと |
| --- | --- | --- |
| 本人確認 | Cloudflare Access / OIDC Provider | 製品内のロールを決めない |
| 管理者ポリシー | Cloudflare Access + 製品の allowlist | IdP の email だけで owner にしない |
| 一般ユーザーの本人確認 | OIDC Provider | 製品のテナント所属を代行しない |
| 認可 | 各製品の D1 と既存の権限関数 | 共通 SSO を全データへの鍵にしない |
| 監査 | Access logs + 各製品の audit log | OTP・token・secret をログに残さない |

## 4. 製品ごとの適用範囲

| 製品 | 一般ユーザー | 運営者 | 判断 |
| --- | --- | --- | --- |
| Oyster | 将来 OIDC へ移行可能。移行まで強化済みメール OTP を維持 | `/admin` / `/api/admin/*` を Access 候補。既存 owner ロールは別途必須 | 一般ユーザー基盤が現存する唯一の対象 |
| Cycload | 匿名 + hCaptcha のまま | `/admin` と `/api/admin/*` を Access へ移行 | 公開地図・投稿・route API は変更しない |
| mask | 対象外 | 対象外 | CLI / vault / 静的 install サイトへ SSO を入れない |
| jouhou | 現状は導入しない。localStorage の学習記録を維持 | `/api/admin/*` 新設 + Access JWT を推奨 | 公開問題・匿名 report は変更しない |
| branchead.com | なし | なし | 静的公開サイトのまま |

### Oyster

- 公開登録、メール OTP、グループ招待、グループ段階（`view` / `edit` / `manage`）は製品内に残す。
- OIDC 移行時も、初回は検証済み email と既存ユーザーを照合し、ローカルの user id とグループ所属を引き継ぐ。
- IdP の `email` クレームだけで `owner` に昇格させない。`user.role` と `status` を毎リクエスト確認する。
- v1 は `/login` の OTP sign-in からの新規作成を許容し、招待 cookie だけを `/signup` に限定している。厳密な登録画面分離や OIDC 移行では、メール列挙耐性を含めて別途決める。
- `workers.dev` からの管理 API 迂回を防ぐため、edge の Access だけでなく Worker でも JWT を検証するか、管理経路の workers.dev を明示的に閉じる。

### Cycload

- `workers_dev = true` のため、edge だけの Access では `/api/admin/*` が workers.dev から開く。Worker 側の JWT 検証が必須。
- Access JWT の `email` を既存の `ADMIN_EMAIL` allowlist と毎リクエスト照合し、アドレス削除による即時失効を維持する。
- 移行期は「既存 cookie または Access JWT」の dual-read を許可し、確認後に OTP / cookie を廃止する。
- `/`、`/api/reports`、`/api/route` など公開経路が無変更であることを回帰テストで固定する。
- ログアウトは Access の `/cdn-cgi/access/logout` へ移し、セッション時間は現在の 8 時間と比較して明示的に決める。

### mask

- 2.0 には relay も admin channel もない。SSO の接続点が存在しない。
- vault の合言葉は人間の端末入力だけであり、OIDC / device flow の token をスクリプトから扱える credential にしない。
- 静的 install サイトへ Access を掛けると、文書化された `curl … | sh` 導線を壊すだけで防御対象も増えない。
- 将来 web admin を再提案する場合は、本設計の流用ではなく新しい threat model として審査する。

### jouhou

- 現状、一般ユーザーアカウントはなく、学習状態は localStorage、report は匿名 + hCaptcha。OIDC を追加しない。
- `POST /api/reports` は公開のまま、GET/PATCH だけを管理者にする必要がある。Access policy は path 単位で method を分けられないため、管理 API を `/api/admin/reports*` へ分離する案を推奨する。
- 別案として `/admin` ページだけを Access で守り、既存 `ADMIN_TOKEN` を API の defense-in-depth として残す構成も可能。
- Access JWT 方式へ移行する場合は、`src/pages/AdminPage.tsx` の token 入力と `sessionStorage` の token を廃止する。
- GitHub Pages / Capacitor には `/api` がないため、将来ユーザー同期を追加しても既存の feature flag で graceful degradation する。

## 5. 必須のセキュリティ制御

### Cloudflare Access

- policy は default-deny。対象 path と運営者 group / email を最小化する。
- Worker は `CF-Access-Jwt-Assertion`（または `CF_Authorization` cookie）を検証する。
- RS256 を allowlist し、`iss`、`aud`、`exp`、`nbf`、`kid` を検証する。
- JWKS は isolate 内で cache し、未知の `kid` で再取得する。取得失敗・設定不足は fail closed。
- JWT の `email` を製品の管理者 allowlist と毎リクエスト照合する。
- 公開 API と管理 API の path を分け、method をまたぐ誤った policy を作らない。
- 非ブラウザ管理クライアントがある場合は、Access service token を別途設計する。

### OIDC（一般ユーザー）

- Authorization Code + PKCE S256 のみ。implicit flow は使わない。
- `state`、`nonce`、完全一致の `redirect_uri`、client ごとの scope allowlist を必須にする。
- Authorization code は短命・単回使用とし、client / redirect URI / PKCE challenge に束縛する。
- Refresh token は rotation と再利用検知を実装する。
- ID token の `iss`、`aud`、`sub`、`exp`、`iat`、`nonce` を検証する。
- 署名鍵は rotation 可能にし、公開 JWKS と秘密鍵の保存を分ける。秘密鍵は Workers Secrets または暗号化して保存する。
- token を `localStorage` へ置かず、browser session は `Secure`、`HttpOnly`、適切な `SameSite` の Cookie を使う。
- Provider 実装は、managed CIAM か、保守されている OAuth 2.1 / OIDC Provider ライブラリから選ぶ。プロトコルを自前で実装しない。現行 oclabo の `better-auth@1.7.18` には OIDC Provider plugin がないため、現状の依存のまま OP にはしない。

### 全製品共通

- 状態変更 API は Origin / CSRF 検証を維持する。CORS は認証の代わりにしない。
- auth API は allowlist で公開し、未使用の password reset / 汎用 account API を露出しない。
- レート制限は isolate 内メモリだけにせず、D1 などの共有 storage を使う。IP だけでなく宛先別の制限も持つ。
- OTP を保存する場合は平文・無塩 SHA-256 にせず、secret で暗号化または keyed HMAC にする。
- メールアドレス変更には、現在と新規の両方のアドレス確認、または同等の再認証を必須にする。
- ゲスト用 ID と owner 用 ID の衝突を起動時に拒否する。
- 期限切れの OTP・session・rate-limit 行を定期削除する。
- OTP、session token、API token、secret をログ・URL・analytics event に残さない。

## 6. 移行計画

### Phase 0 — 現状の強化（完了済みの作業を記録）

Oyster では、D1 共有レート制限、宛先別制限、OTP 暗号化、auth API allowlist、guest / owner 衝突と停止 guest の拒否、メール変更の二重 OTP と新規宛先制限、送信失敗の 502、期限行 cleanup、退会時の未使用 OTP 削除、chunked body の上限、クライアント cache / エラー表示を実装し、HTTP 経路の回帰テストを追加した。有効化していない汎用確認メールリンクは廃止し、旧データの未確認アカウントも `email-verification` OTP と `verify-email` に統一した。

### Phase 1 — 管理者 Access の pilot

1. Cycload か jouhou の一方を選び、Access app と reusable policy を Dashboard で作成する（人の操作）。
2. Worker の JWT 検証を追加し、valid / forged / expired / wrong `aud` / wrong `iss` / revoked email をテストする。
3. 既存認証との dual-read で pilot し、公開経路と管理経路を分けて確認する。
4. 問題があれば Access app を無効化し、既存認証へ戻す。

### Phase 2 — 旧管理者認証の退役

1. pilot の運営者が全員 Access で操作できることを確認する。
2. Cycload の OTP / cookie、jouhou の shared token と sessionStorage を段階的に削除する。
3. 不要になった secret と migration / cron を整理する。本番 secret の削除は人の承認を必須とする。

### Phase 3 — 一般ユーザー OIDC の選定と pilot

1. managed CIAM と self-hosted の保守された OP 実装を、費用・データ所在・自助登録・グループ claims・ログ・ロックインで比較する。
2. Oyster を pilot 対象とし、既存 OTP を fallback として残す。
3. 検証済み email とローカル user id の対応、既存セッションの扱い、停止ユーザーの失効を先に決める。
4. owner / グループ管理権限の自動付与がないことをテストする。

### Phase 4 — 展開と継続監査

- 製品ごとに追加するのは IdP client 設定とローカル認可の adapter だけにする。
- Access authentication logs、Worker logs、製品 audit logs を確認する。
- IdP / JWKS / D1 の障害時は fail closed し、公開経路だけを独立して維持する。
- 半年ごと、および IdP・ライブラリの major 更新時にこの設計を見直す。

## 7. 受け入れテスト

- 管理者: 正しい JWT は成功、署名不正・期限切れ・`aud` / `iss` 不一致・allowlist 削除は拒否。
- 公開経路: Access 設定後も匿名の閲覧・投稿・hCaptcha が従来どおり動作。
- workers.dev: custom domain 用の JWT だけで管理 API が開かない。
- OIDC: PKCE なし、`redirect_uri` 不一致、code 再利用、refresh token 再利用を拒否。
- 認可: IdP の email が一致しても、ローカルの停止・未所属・非管理ユーザーは昇格しない。
- OTP: 分散 IP でも同一宛先の上限を超えず、保存域だけから OTP を復元できない。
- メール変更: 現在または新規の OTP が欠けると変更できない。
- 運用: JWKS / IdP / mail / D1 の障害で fail closed し、secret と OTP をログに出さない。

## 8. 未決定事項（実装前の承認ゲート）

- 運営者 IdP、Cloudflare team domain、各 Access app の AUD tag。
- 一般ユーザー向けに managed CIAM を使うか、保守された OP 実装を self-host するか。
- 既存ユーザーの移行対応、セッション時間、break-glass 手順、非ブラウザ client の要否。
- データ所在、ログ保持期間、費用、外部サービスの契約。
- 本番 Dashboard 変更、secret 変更、D1 migration、deploy を誰がいつ実行するか。

## 9. 参考ドキュメント

- Cloudflare Access applications: <https://developers.cloudflare.com/cloudflare-one/applications/configure-apps/>
- Cloudflare Access identity providers: <https://developers.cloudflare.com/cloudflare-one/integrations/identity-providers/>
- Cloudflare One-Time PIN: <https://developers.cloudflare.com/cloudflare-one/integrations/identity-providers/one-time-pin/>
- Cloudflare Generic OIDC: <https://developers.cloudflare.com/cloudflare-one/integrations/identity-providers/generic-oidc/>
- Better Auth OAuth 2.1 Provider（参考。現行 oclabo の 1.7.18 にはなく、採用する場合は版・API・依存追加を別途承認）: <https://better-auth.com/docs/plugins/oauth-provider>
- OAuth 2.0 Security Best Current Practice (RFC 9700): <https://www.rfc-editor.org/rfc/rfc9700>
