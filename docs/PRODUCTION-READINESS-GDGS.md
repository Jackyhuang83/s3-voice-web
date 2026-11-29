# Open WebUI production-readiness audit (2026-11-29)

Applies ONLY to `Jackyhuang83/s3-voice-web`. Source commit before this review: `22f2591366cab4bb2705fd736a66ef2a7ca09b9a`. All 4B firmware, A03/A04, Cloudflare Tunnel and the old VPS website remain untouched.

## GDGS full-phase plan before implementation

| Stage | Weight | PRs (each weight) | Dependencies | Exit gates |
|---|---:|---|---|---|
| P0 official configuration audit | 20% | P0-1 10%, P0-2 10% | Merged repository split | Document official headless admin, DDGS, voice/multimodal assumptions; remove configuration risks with upstream-only declarative changes |
| P1 automated security acceptance | 45% | P1-1 25%, P1-2 20% | P0 | GitHub Runner starts original pinned Docker image; real local admin login succeeds, second signup fails, no secrets/4B cross-contamination; existing Docker health/DDGS CI remains green |
| P2 resource and production readiness | 35% | P2-1 15%, P2-2 20% | P1 | Official resource and data persistence/backups/rollback criteria; production access gate and independent acceptance evidence; **do not accept real production 20% without authorized remote access** |

Total 6 focused PRs. Fix CI failures within each original PR; do not create per-failure PRs. No new client source, proxy, search crawler, SSE broker, voice codec, Opus, provider adapter, Caddy layer or bespoke deployment program is authorized.

## Official upstream reference findings

1. [Open WebUI environment variables](https://docs.openwebui.com/reference/env-configuration/): `WEBUI_ADMIN_EMAIL` and `WEBUI_ADMIN_PASSWORD` initialize an administrator on an EMPTY database and automatically disable new signups. `ENABLE_SIGNUP=False` is a supported initial hardening setting, and any persisted Admin Panel settings can later override certain variables. Do not conflate the initial CI template with production credentials.
2. [Official roles/access documentation](https://docs.openwebui.com/features/authentication-access/rbac/roles/): headless first-admin provisioning prevents first-signup race. Test actual official API `POST /api/v1/auths/signin` and refusal of subsequent `POST /api/v1/auths/signup` inside isolated CI, not just /health.
3. [DDGS built into upstream](https://docs.openwebui.com/features/chat-conversations/web-search/providers/ddgs/): `ENABLE_WEB_SEARCH=True`, `WEB_SEARCH_ENGINE=duckduckgo` are supported; no custom network search.
4. [Web search troubleshooting](https://docs.openwebui.com/troubleshooting/web-search/): having an engine does NOT guarantee a model actually searches. Query-generator settings and real selected model capabilities can prevent retrieval; hosted provider requires a valid private model key. CI with placeholder keys CANNOT assert factual news search success.
5. [Official quickstart](https://docs.openwebui.com/getting-started/quick-start/): standard `ghcr.io/open-webui/open-webui:v0.13.4`, not slim, is used to keep built-in DDGS and local audio dependencies. Voice mode in Open WebUI is **not** the old XiaoZhi WS/Opus protocol.
6. [Official performance/RAM guide](https://docs.openwebui.com/troubleshooting/performance/): standard image can load resource-consuming RAG and local speech components. Existing VPS historical RAM headroom (~1.5 GiB) is NOT a valid current capacity reading. No image pull or container start on VPS without current automated resource gate and explicit access.

## Safety and acceptance distinctions

- Source confirmed: official upstream feature configuration and image pinned.
- CI confirmed from prior split: Docker Compose syntax, official /health startup, DDGS import, no custom source in repo.
- Missing: official headless-admin login and post-bootstrap signup rejection tests, real provider search/image, local microphone and voice output, production Cloudflare Access compatibility, disk/memory reserve.
- No VPS shell available through current GitHub connector. Do not ask owner to run manual tests, share keys or repeatedly execute commands. Stop at the actual tested boundary.

## Hard bans

- No env files with live API keys or passwords in Git; only `.env.example` placeholders and ignored `.env.private`.
- No Cloudflare/A03/A04/4B changes, no changes to existing live domain/routing.
- No custom Python or JS application modules, no "compatibility proxy" or "publish script" recreated.

## Mandatory upstream security re-baseline (2026-11-29, before P2-2 work)

GitHub's official latest stable [Open WebUI v0.13.5](https://github.com/open-webui/open-webui/releases/tag/v0.13.5) was published 2026-11-25 and explicitly says to update promptly for security fixes. This supersedes the previously source-verified v0.13.4 pilot pin. The accepted version for any *future* production deployment must therefore become **v0.13.5**. This is **not self-development**: only the official image tag plus matching CI pin and documentation change.

Current P2-2 (20% weight) scope amended **before implementing**: re-pin vendor official image, re-run actual Compose/first-admin/login/deny-signup/restart/health/DDGS CI, ensure no homemade code, and produce transparent real VPS go/no-go record. It remains 0% production acceptance until direct authorized VPS access and real model integration testing are available. No new PR count; still the second PR of P2. If latest version fails CI, STOP; do not downgrade silently to a vendor version with an explicit security-update advisory. Preserve old v0.13.4 Git merge commit solely as a reversible *Git history* anchor, not as a recommended production fallback.

Official v0.13.5 `backend/open_webui/env.py` Git blob `aa4575468e83c3675feee71577e71f34992f7695` contains all three upstream SQLite tuning variables, confirming the P2-1 declarative low-RAM settings remain supported.

## P2-2-R1 zero-weight safety extension (2026-11-29) — before changes

Reason: existing **v0.13.5** GitHub CI proves DDGS package import, but not actual Web Search network results; its image feature is also not covered by a real file upload. The owner demanded only mature upstream features with no manual testing. Official pinned source proves two direct authenticated routes: `POST /api/v1/retrieval/process/web/search` in `backend/open_webui/routers/retrieval.py` (Git blob `b6430fb4eace790ef606c62c5e76422cfcc1223b`) and `POST /api/v1/files/?process=false` in `backend/open_webui/routers/files.py` (Git blob `2a50c19dad05bc5c3e56dc519cfbb967f5f93a76`). External 2026-11 issue #33773 described a working backend search without chat-toggle grounding; therefore **real backend search != end-to-end cited chat answer**, and CI must never conflate them.

This is **one extra consolidated PR in P2** (third P2 PR, GDGS limit <=5) with **0 additional weight**. The existing P2-2 20% production gate remains BLOCKED until authorized VPS/provider access. All changes are declarative config or disposable GitHub Action API probes; never create a runtime crawler, image converter, API bridge, server or proprietary codec.

Delivery/acceptance: (1) confirm source route security and scopes; (2) use upstream official bypass-web-loader and bypass-embedding options in small-memory deployment so live DDGS search returns source snippets without pulling web pages or local embedding models; source `backend/open_webui/config.py` v0.13.5 Git blob `8374386c4d30cd1fc8950c91939df794a44db34d` proves both flags; (3) in the same disposable authenticated GitHub Runner, check actual JSON search response contains HTTPS links and official file upload returns a stored file ID for a synthetic PNG; (4) keep existing login/403 signup/restart/secret boundary CI. No provider keys in repo, no prod VPS, no user tests.

Tradeoff: bypassing web loader means only search-engine snippets are available, not complete article HTML; this deliberately reduces low-RAM footprint and exposure to untrusted site fetching. Search engine rate limits / CI egress can block integration tests: do not claim green in that case and do not silently replace with mock. v0.13.5 is retained until valid upstream evidence justifies a new release upgrade.
