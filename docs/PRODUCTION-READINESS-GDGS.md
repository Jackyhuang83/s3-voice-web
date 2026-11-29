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

## P2-2-R2: user-approved one-login isolated VPS pilot (2026-11-29)

Before implementation the owner explicitly chose **not** to switch ChatGPT Work mode: instead, ChatGPT should supply a vetted one-time VPS shell command that the owner runs after logging in. Owner does **not** run iterative manual tests, share credentials or approve any replacement of existing services.

Full roadmap remains P0 source audit 20% (2 PR), P1 official Docker security/feature CI 45% (2 PR), P2 production readiness 35% (P2-1 low-RAM 15%, P2-2 live acceptance 20%). P2-2-R2 is a **single zero-weight PR** adding only an optional declarative loopback-only Compose override plus a guarded operator runbook. Counting P2-1, P2-2 security version, P2-2-R1 native feature tests, and this P2-2-R2 pilot gives four PRs in P2 (<= 5 GDGS cap). No homemade application, auth, search, image, voice or deploy-and-rollback program is permitted.

**Pilot prerequisites and acceptance:**
- Owner logs into the **target** VPS and executes a single reviewed copy/paste block. API key/admin password entered locally with terminal echo disabled and never posted to chat. Stable XiaoZhi Server, Cloudflare Gateway & Device Authentication, LLM Integration, ASR & TTS Services and current webvoice.cncloudx.com stay unchanged.
- Read-only guards **before pull/start** for Docker/Compose, current MemAvailable >= 2.5 GiB, Docker filesystem space >= 10 GiB, pilot name/volume/loopback port unused, existing local web services unchanged. On older ~3.6 GiB system with ~1.5 GiB available this must fail safely; use sufficiently resourced authorized VPS if available.
- Reuse exact v0.13.5 vanilla Compose with only `127.0.0.1:18081:8080` loopback override; no public route, no production Caddy/Tunnel edits. An independent `/opt/s3-voice-openwebui-pilot` private directory with Docker named volume; refuse overwriting prior install.
- Actual local /health after startup. If any gate fails, return a short sanitized STOP/FAILED reason, without printing keys; no user screenshots or multiple tests. Normal startup does not mean full production acceptance. Maintain blocked 20% until authenticated real provider/model/voice and authorized safe route switch have passed.
- Reviewable configuration-only GitHub PR and Compose CI, no custom automation daemon, publish script or existing container restart.

Rollback of the **isolated pilot only** is native Docker Compose `down` on its own project; do not use `down -v` against production or change other Docker projects. The existing stable website remains available regardless of pilot failure.

## P2-2-R3 Swap-aware isolated pilot, 2026-11-29 — plan amendment BEFORE edits

The owner's real Debian VPS returned `PILOT_BLOCKED: NEED_3_GIB_AVAILABLE_RAM` from the first read-only preflight. They expressly allow using existing virtual memory (Linux Swap) instead of treating 3 GiB of instantly available physical RAM as an inflexible prerequisite. The previous 3 GiB gate was a local safety policy, NOT a published Open WebUI minimum. Docker upstream clarifies Swap is slower than RAM and `memswap_limit` is the **total RAM + Swap cap** when `mem_limit` is configured: https://docs.docker.com/reference/compose-file/container-spec/ . Open WebUI's own performance guide documents 1–2 GB container memory profiles: https://docs.openwebui.com/troubleshooting/performance/ . No invented claim that Swap gives the same responsiveness as RAM.

**GDGS P2-2** has 20% reserved for actual VPS production acceptance, still blocked. This is the fifth and final P2 pull request (count P2-1, v0.13.5 security refresh, native search/image acceptance, one-login pilot, and this change), **zero additional completion weight**. Avoid more PR fragmentation. Changes limited to the existing *operator runbook* and the **official Docker Compose pilot override**: no custom search, voice, image, model bridge, service monitor or new runtime packages.

Prerequisite gates:
- Fast path: 3 GiB MemAvailable (existing standard).
- Swap-assisted path: at least 1.25 GiB MemAvailable and 768 MiB SwapFree, with combined amount >=2.25 GiB, supported kernel cgroup v2 swap controller, and 10 GiB Docker filesystem free. This is a conservative *pilot admission* policy, not proof of sustained usability.
- Keep Docker `mem_limit: 2g`, add `memswap_limit: 2500m` (500 MiB maximum container Swap by Docker semantics), and keep `pids_limit: 512`, local-only `127.0.0.1:18081`, no Cloudflare/Caddy/XiaoZhi changes.
- Automatic rollback of **only newly created pilot container** when health, authorized registry pull, post-start MemAvailable (<768 MiB), post-start SwapFree decrease (>256 MiB), or preexisting running-container IDs check fails. Never `down -v`; preserve stable sites and existing named volumes.
- Reuse the existing single-login script: user only enters the model API Key locally, never sends it in chat; fail before image pull when resources/cgroups inadequate; no Swap creation, no sysctl changes, no forced OOM bypass, no bypass of repo SHA verification.
- CI must check the actual Docker Compose merging of resource limits, login script Bash syntax and declarative thresholds. Verify pin SHA and status values. User needs only run **one revised command**; prior attempt STOP was before side effects.

This is still an isolated pilot. Memory/swap guards and a successful `/health` do not prove real LLM replies, current-news citations, vision, browser voice, Cloudflare Access identity or production cutover. Those acceptance conditions remain distinct.

## P3 — Real VPS compatibility and production acceptance (plan revision before code)

2026-11-29, the real VPS run returned `PILOT_BLOCKED: CGROUP_SWAP_CONTROLLER_UNAVAILABLE`. This error is from our own **overly restrictive preflight**, not an actual official Open WebUI startup failure. Docker explicitly allows operation without kernel swap-limit support, though precise swap accounting/limits are unavailable; see https://docs.docker.com/engine/containers/resource_constraints . The user explicitly directs us to stop imposing artificial resource limits and notes that the former WebUI is already operational.

Previously P0 20%, P1 45%, P2 35% (P2-1 source 15%, P2-2 actual production 20%). **Reassign the still-unearned 20% from P2-2 to a separate P3 real-production phase:** P0 = 20%, P1 = 45%, P2 = 15%, P3 = 20%, total = 100%, earned = 80%. Previously merged preprod P2-2 sub-PRs remain zero-weight preparation, NOT production acceptance. This is a major roadmap update prior to implementation.

| Phase | Weight | PR count | Deliverables and dependencies | Acceptance |
|---|---:|---|---|---|
| P0 Official upstream review | 20% | 2 | prior PRs #7/#8 | upstream source and security review PASS |
| P1 Official container CI | 45% | 2 | prior PRs #9/#10 | authenticated upstream Docker /health, signup prohibition, DB persistence PASS |
| P2 Preparation / source maturity | 15% | existing 5 focused PRs #11/#12/#13/#15/#16 | official low-RAM config, security version, native search/image CI, isolated pilot planning, swap diagnostics | source CI PASS; **no production points claimed** |
| P3 Real deployment and cutover | 20% | 2 new PRs, P3-1 0% and P3-2 20% | P3-1 remove arbitrary Linux RAM/Swap/cgroup/disk 10GiB admission limits and unsupported Docker swap/memory flags, retain localhost-only port, name collision, Git SHA and pilot-only rollback; P3-2 authorized production integration, Cloudflare Access/model/chat/voice and safe rollback proof | P3-1 Bash syntax, Compose CI, pinned-image Docker run PASS; P3-2 only actual VPS+provider+browser tests, no manual repeated testing |

Important: with Linux cgroup controller absent, Docker's `mem_limit` or `memswap_limit` can be inapplicable; remove both from the **pilot override**, while preserving all existing services by isolated Compose, localhost-only binding, and rollback if health or pre-existing running containers fail. Report host MemAvailable, SwapFree and Docker disk free as **nonblocking diagnostics**; do not silently enable extra host swap or change kernel settings. If Docker actually fails to start, surface the real Docker runtime error. Docker image size remains relevant but do not impose guessed magic minimums. The old production web site stays running throughout; no cutover of Cloudflare without verified acceptance.

P3-1 is a **single fix PR**; do not keep adding new robustness PRs. The owner only performs one revised command in an existing VPS login shell. Cloudflare/Device Authentication and XiaoZhi/ASR/TTS are explicitly preserved.
