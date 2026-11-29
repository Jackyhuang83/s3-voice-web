# First-start admin and upstream-only production configuration

The only deployment implementation is official `ghcr.io/open-webui/open-webui:v0.13.4`. No custom voice/search/image functions or bridge are permitted.

## What the official server actually does

- `WEBUI_ADMIN_EMAIL` plus `WEBUI_ADMIN_PASSWORD` in an **empty** Open WebUI database trigger automatic first-admin account creation. On subsequent restarts these values do **not** reset the existing account. Documented at https://docs.openwebui.com/reference/env-configuration/ and https://docs.openwebui.com/features/authentication-access/rbac/roles/.
- `WEBUI_AUTH=True` and `ENABLE_SIGNUP=False` are retained in the existing Compose. After first-admin bootstrap, signup is also turned off by upstream.
- The tracked `.env.example` has intentionally public dummy values. It is **not an acceptable production credential file**. On an authorized production machine, real secrets belong only to `deploy/openwebui/.env.private` (ignored by Git) or a supported secrets store.
- The `WEBUI_SECRET_KEY` must be unpredictable and stable across restarts. A changed key can invalidate sessions. No plaintext value may be placed in GitHub Actions logs.
- The current Connect API `https://ai.vpsnat.com/v1` has not been verified using real private credentials under Open WebUI. A green `/health` cannot be reported as live model support.
- Existing sample `bootstrap.owner@example.com` is a CI placeholder, not the owner's real email. It must not be used unchanged on an Internet-facing system.

## Official search and voice scope

- DDGS `WEB_SEARCH_ENGINE=duckduckgo` is bundled in the standard image; its actual public search responses vary and are **not proved** by import-only CI.
- The selected model may fail to use search or images even with a working UI; provider and model capability require later authentic end-to-end evidence, not invented dummy tool responses.
- Native Open WebUI voice features replace only the **web browser's** prior homemade Opus UI, not the physical XiaoZhi 4B voice firmware or A03/A04 server. No compatibility bridge is developed.

## Acceptance stage

P0-2 is configuration/documentation source acceptance. P1-1 will use official endpoints to check the actual first-run admin login and deny secondary signup in a disposable GitHub Runner container. P1-2 will ensure secrets are not revealed in test output and the runner tears down only its own isolated data. No SSH / VPS operations or user tests.
