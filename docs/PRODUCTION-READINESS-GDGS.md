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
