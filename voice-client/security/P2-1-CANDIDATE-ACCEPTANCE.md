# P2-1 — Official Caddy isolated voice candidate: release and rollback gates

Scope: S3-Voice **browser continuous voice** only. Do not edit 4B firmware,
XiaoZhi v0.9.8, the production A03/A04 gateway, Open WebUI v0.13.5,
current Cloudflare Tunnel, current Auth source, the Open WebUI database or model APIs.

## Source of truth

- `voice-sidecar-candidate.Caddyfile` is **the same file** run under official
  Caddy 2.11.7 in CI and referenced unchanged by the opt-in Compose candidate.
  It uses Caddy's native `{$...}` substitutions; no code generator, no
  separate authentication daemon, no custom WS server and no copied keys.
- `voice-sidecar.compose.candidate.yml` requires a pinned Caddy image digest,
  a **reviewed** existing gateway-secret-only environment file, the **verified**\n  current Docker network names/upstream DNS and prebuilt static assets.
  Its service is in the **candidate** profile and has **no host port mapping,
  no new Cloudflare connector, no default startup and restart disabled**.
- `/voice/ws` is matched exactly, strips user-provided identity headers,
  delegates to the existing `/internal/ws-auth` via official `forward_auth`,
  and rewrites to the existing official XiaoZhi `/xiaozhi/v1/` upstream only
  after successful pre-101 authorization.
- `/voice/` serves only the compiled public static voice page. All other
  routes receive an explicit 403 (file_server itself may return 404 for an
  unknown static asset). The candidate cannot replace Open WebUI's `/`.
- Any `/voice/` static page is itself **not authenticated by the Caddy
  sidecar**; it contains no credentials. Cloudflare Access must protect BOTH
  this path and the WS endpoint before enabling any public ingress.

## Exact maturity boundaries

| Component | Mature upstream reused | Original code changed? |
|---|---|---|
| Caddy forward_auth / reverse_proxy / file_server | Official Caddy 2.11.7 | No |
| Browser auth source and cookie issuing | Existing `s3-voice-webui-auth` | No |
| WebSocket token and existing speech service | Existing XiaoZhi/A03 | No |
| Browser PCM / Opus / official queue | P1 pinned dependencies | No |
| Open WebUI text/image/search/STT | Official Open WebUI v0.13.5 | No |
| Cloudflare Tunnel | Existing connector | No |
| Integration glue | Only Caddy declarative path/header/target mapping | Yes: configuration only |

## Non-negotiable release gates (P2-1/P2-2)

1. Confirm the current `webvoice.cncloudx.com` protected Access application
   **actually covers** `/voice/` and `/voice/ws`; a policy restricted to
   `/webui/*` does **not** cover the new sibling. Check any more-specific
   Bypass policy and **do not disable or broaden** existing account policies.
2. Inspect the current **remotely managed** Cloudflare Tunnel published route
   ordering, if this is the actual tunnel type; official Tunnel published
   application routes can dispatch on the same hostname and a restricted path,
   without creating a second Tunnel. Prefix matching must be checked so the
   new `/voice/*` candidate route precedes the existing root forwarding.
   Path is preserved by Tunnel; Caddy serves files and WSS at the original path.\n   Where supported, independently enable official connector-side Access JWT\n   validation for this precise ingress route using the current app AUD,\n   team name and `originRequest.access.required: true`, rather than trusting\n   a public header. Official `cloudflared` releases 2026.10.0+ normalize URLs\n   before protected ingress matching; 2026.11.0+ remove semicolon path\n   parameters. Verify current connector version and its actual Access policy\n   semantics; never infer enforcement from a successful Open WebUI login.
   Do not alter the currently functioning root or 4B routes.
3. Existing Open WebUI authentication **does not imply** the old
   `__Host-s3voice` login cookie. Prove the intended voice client can use
   its **existing legacy Auth login state** before public publication; never
   copy browser Open WebUI tokens, disable Auth, add XiaoZhi device IDs to an
   authorization bypass list, or write a new session service. A separate
   login may be needed; if this is unacceptable, stop and seek an official
   supported SSO solution before deployment.
4. The new sidecar must remain off host ports, attached only to the verified
   external `front` / A03 Docker networks. Confirm `VOICE_CADDY_IMAGE` is
   immutable and at or above the reviewed Caddy security floor, that the
   existing gateway secret is loaded privately, and that private network DNS
   resolves existing Auth and XiaoZhi names. Do not assume old Compose
   network names describe the live deployment without an authorized gate.
5. In one **isolated controlled release acceptance**, assert: unauthenticated,
   invalid/revoked session, wrong Origin, wrong path and spoofed headers never
   upgrade to 101; valid owner session receives HTTP 101 and an actual XiaoZhi
   hello; no OTA bearer is ever sent to JS, no alternate origin ingress exists.
   The current CI only proves this chain with **synthetic** OTA and WS backend.
6. Record Open WebUI identity baseline before/after candidate enabling and
   test original text, image, search and left speech-to-text without changes.
   Human real-microphone / actual audible continuous 10-minute voice acceptance
   is P3-2, not proven by simulated CI.

## Reversibility / stop conditions

- No automatic production start/merge. Do **not** configure a public Tunnel
  path if Access path coverage or valid legacy Auth session is unknown.
- Preserve pre-change Access and published-route configuration for rollback.
- Roll back by removing **only** the newly added `/voice/*` published
  application route and removing the candidate sidecar; the original
  Open WebUI root, its volumes, Auth, XiaoZhi and 4B must remain unchanged.
- If any security or existing-app regression occurs, stop and roll back the
  candidate. Never weaken a gateway or add an OTA bypass to get a green test.

## Evidence boundary

Completed: source inspection on the actual mounted Auth via read-only AST
structural comparison, and official Caddy synthetic upstream CI; the user
confirmed the original exact `/internal/ws-auth` dispatch prefix and WS
authorization methods match pinned historical AST, while legacy text-helper
routes differ and **must be preserved**.

Not completed: a **mature shared-login solution or an explicitly accepted\nseparate legacy-login workflow**, real logged-in Chrome session, production Cloudflare Access
coverage, production candidate WSS 101/403, true XiaoZhi hello/audio,
multisession policy and physical audio acceptance. The P2-1 PR remains Draft
with production gate BLOCKED; P2 and P3 weights stay at zero until their
specified acceptance is evidenced.

Official references:
- https://caddyserver.com/docs/caddyfile/directives/forward_auth
- https://caddyserver.com/docs/caddyfile/directives/reverse_proxy
- https://caddyserver.com/docs/caddyfile/directives/handle_path
- https://developers.cloudflare.com/cloudflare-one/access-controls/policies/app-paths/
- https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/
\n\n## Browser-cookie separation: explicit CI negative evidence\n\nThe CI test is intentionally fail-closed for only a synthetic Open WebUI\n`token` cookie, only a synthetic `owui-session` cookie, only synthetic\n`CF_Authorization`, or only the Access JWT assertion header: none is a\nlegacy owner session and each must receive HTTP 403 **before** a WS 101.\nOnly the actual legacy owner session obtained by the original Auth backend\ncan pass its existing `ws_auth` source contract. This proves incompatibility\nof the separate session mechanisms; it does not prove real Cloudflare Access\ncoverage or the deployment's current username/password login route.\n\nOfficial references on the SSO alternative:\n- https://docs.openwebui.com/features/authentication-access/auth/sso/\n- https://developers.cloudflare.com/tunnel/reference/origin-parameters/\n
## Completed isolated owner-login API candidate

The candidate Caddyfile contains three **exact path aliases**:
`GET /voice/api/session` → original `GET /webui/api/session`,
`POST /voice/api/login` → original `POST /webui/api/login`,
`POST /voice/api/logout` → original `POST /webui/api/logout`.
There is NO new auth server, cookie parser, JWT issuer, credentials store,
token exchange or user database. The original `AuthHandler` continues to
enforce its owner secret, same-Origin requirement for POST, failure rate limit,
30-minute expiring Secure/HttpOnly/SameSite=Strict cookie, revocation and
`/internal/ws-auth` check. Caddy strips browser-provided privileged headers
before proxying any alias.

The standalone Chrome client now checks `/voice/api/session` on load and
immediately before requesting a microphone. If no legacy owner session
exists, it displays a separate password form and does not open a WS.
The password is cleared from the input after submission and is only sent
over a same-origin POST to the existing Auth service. No password, session
cookie, private Device/Client-ID or upstream OTA bearer enters client storage
or URL parameters. Failed or expired sessions leave voice disabled; logout
first stops active playback/microphone then calls the original backend.

**Actual official Caddy CI verifies**: missing Origin → 403; bad password
→ 401; good original owner login → `Set-Cookie: __Host-s3voice` with Secure
and HttpOnly; `/voice/api/session` recognizes that cookie; valid WS upgrade
gets 101 and synthetic XiaoZhi hello; POST logout revokes it and both session
check and WS upgrade are subsequently rejected. Native Open WebUI/Access
cookies alone still receive 403. Node tests prove no credentials in URLs
and fail-closed handling of unexpected Access HTML challenges.

**Critical user-facing limitation:** This avoids self-developed auth and is
functional as an **isolated candidate** with a second *existing* owner-secret
login, but it is NOT a one-login SSO integration. It does not silently change
the user's existing Open WebUI login or Cloudflare email-OTP. A future official
SSO design may unify identity, but changing the old Auth to accept Open WebUI
JWTs requires authorization and a mature reviewed implementation.

**Still BLOCKED for production:** Cloudflare Access application/path coverage,
managed Tunnel ingress, real VPS service and private-env inputs, live owner
password/login UX, real 403/101, and 10-minute physical voice. The CI artifact
is static and inert until an explicitly authorized, reversible deployment.
No merging or percentage increase on synthetic test evidence alone.
