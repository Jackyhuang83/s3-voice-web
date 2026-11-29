# P3-2 official Open WebUI live acceptance — 2026-11-29

## Scope, roadmap and non-negotiable boundaries

This is the **one planned P3-2 PR (20% project weight, unearned until real acceptance)**. Existing stages remain P0 20% (2 PR, completed), P1 45% (2 PR, completed), P2 15% (5 PR, completed), P3 20% (P3-1 PR #17 at 0% weight completed; P3-2 at 20% weight pending live acceptance). This PR changes only official Open WebUI declarative configuration, operator documentation and CI checks. It does not add a custom crawler, speech engine, image transform, model proxy, front end, or Cloudflare route. Existing 4B/XiaoZhi, ASR/TTS, HomeSphere, MiniProbe, Caddy, Cloudflare Access, tunnel and original WebUI are not modified.

The user already ran an official **isolated** Open WebUI v0.13.5 pilot successfully on localhost 127.0.0.1:18081 with named Docker volume and no production restarts. This PR synchronizes the GitHub default OpenAI-compatible base URL with the **already live-configured** optimized provider, https://opt.vpsnat.com/v1. The original config at https://ai.vpsnat.com/v1 remains in Git history. Existing persistent Open WebUI admin config is not overwritten by changing Compose; the production-local DB and .env.private already have the corrected key and URL.

## User-provided real VPS evidence (not CI simulation)

| Verification | Evidence | Acceptance |
| --- | --- | --- |
| Official image v0.13.5, startup, /health, localhost-only port | Docker pilot log: pull 19/19, Up 3/3, PILOT_OPENWEBUI_HEALTH_PASS, PILOT_LOCAL_PORT_ONLY_127.0.0.1_18081_PASS | PASS isolated instance only |
| Other running containers | PILOT_EXISTING_RUNNING_CONTAINERS_PRESERVED_PASS | PASS at check time; no guarantee against later performance pressure |
| Host resources after startup | MemAvailable 1123 MiB, SwapFree 3182 MiB | Recorded; do not extrapolate sustained capacity |
| Admin and provider config | PILOT_ADMIN_LOGIN_PASS, PILOT_DB_ENV_KEY_MATCH_PASS | PASS |
| Provider model discovery | Four model IDs: gpt-6.1-sol, gpt-6-astra, gpt-6.2-sol, gpt-6.2-astra | PASS discovery only |
| Direct provider /responses, WebUI /openai/responses and /openai/chat/completions | Each HTTP 200 with test credentials | PASS transport/authorization only; **response text not inspected** |
| Real DDGS search | PILOT_DDGS_SEARCH_PASS_ITEMS_3 | PASS search backend; not proof of cited chat answer |
| Official file upload and removal | PILOT_IMAGE_UPLOAD_PASS, PILOT_IMAGE_TEST_CLEANUP_PASS | PASS upload only; vision inference not yet proven |
| Earlier direct chat HTTP 401 | Isolated prior failure; all three routes later HTTP 200 | Recovered but root cause unproven; don't invent a fix |
| Actual Responses text content using `gpt-6.1-sol` | User's VPS result `PILOT_REAL_TEXT_PASS` | **PASS**, expected nonempty target content confirmed |
| Actual Responses image understanding using `gpt-6.1-sol` | User's VPS result `PILOT_REAL_VISION_PASS` | **PASS**, four synthetic color bands recognized in order |
| Production route still unchanged | `PILOT_PRODUCTION_ROUTE_UNCHANGED` | PASS isolated pilot boundary |
| Safari speech, HTTPS staging, Access, production switch | No proof | BLOCKED / NOT PERFORMED |

## Official source choices

- Open WebUI v0.13.5 upstream routers/openai.py exposes both /openai/responses and /openai/chat/completions, with Responses conversion in upstream itself. Use these, never a handwritten adapter.
- Official DDGS uses WEB_SEARCH_ENGINE=duckduckgo, with current low-RAM bypass of web loading/embedding. Search-engine snippets can be returned without any web-cited model answer.
- Follow https://docs.openwebui.com/features/chat-conversations/web-search/providers/ddgs/ and https://docs.openwebui.com/troubleshooting/web-search/: enable web search on model and chat; the selected model must handle the configured tool calling mode. A real UI answer with linked evidence remains the acceptance gate.
- Follow https://docs.openwebui.com/reference/https/ and https://docs.openwebui.com/features/chat-conversations/chat-features/voice-mode/: microphone/voice requires browser secure origin and actual iPhone Safari. The local VPS loopback /health does NOT prove mobile voice. Do not enable costly local transcription models just to manufacture a green check.

## One local, read-only model + vision probe (run once on existing VPS only)

This command calls Open WebUI's **existing authenticated official endpoints**, without restarts, writes, new dependencies or a new web service. It sends exactly two small model calls (potential API billing); it does not disclose credentials or print model output. It checks the actual returned text and a synthetic four-stripe test image; the test image does not touch storage. Failure leaves the stable services unchanged. The exact vision capability depends on provider/model support.

~~~bash
cd /opt/s3-voice-openwebui-pilot && python3 - <<'PY'
import base64
import json
import re
import struct
import zlib
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError, URLError

BASE = "http://127.0.0.1:18081"
MODEL = "gpt-6.1-sol"
client = build_opener(ProxyHandler({}))

def show(name, value):
    print("PILOT_" + name + "_" + value, flush=True)

def post(path, body, token=None, timeout=100):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(BASE + path, json.dumps(body).encode(), headers)
    try:
        with client.open(req, timeout=timeout) as r:
            return r.status, json.loads(r.read(1048576))
    except HTTPError as e:
        return e.code, {}
    except (URLError, ValueError, TimeoutError):
        return 0, {}

def output_text(data):
    if not isinstance(data, dict):
        return ""
    value = data.get("output_text")
    if isinstance(value, str) and value.strip():
        return value.strip()
    parts = []
    for item in data.get("output", []):
        if isinstance(item, dict):
            for part in item.get("content", []):
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    parts.append(part["text"])
    return " ".join(parts).strip()

password = Path("admin-password.txt").read_text().strip()
status, auth = post("/api/v1/auths/signin", {
    "email": "pilot.owner@example.com", "password": password
})
token = auth.get("token") if isinstance(auth, dict) else None
if status != 200 or not token:
    show("LIVE_AUTH", "FAIL")
    raise SystemExit(1)

status, answer = post("/openai/responses", {
    "model": MODEL, "input": "仅输出 S3_OK",
    "stream": False, "max_output_tokens": 384
}, token, timeout=120)
txt = output_text(answer)
if status != 200 or "S3_OK" not in txt:
    show("REAL_TEXT", "FAIL_HTTP_" + str(status) if status != 200
         else "FAIL_EMPTY_OR_UNEXPECTED_CONTENT")
    raise SystemExit(1)
show("REAL_TEXT", "PASS")

def chunk(kind, data):
    return (struct.pack(">I", len(data)) + kind + data +
            struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))

w, h = 256, 128
palette = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 235, 0)]
row = b"\x00" + b"".join(bytes(palette[x // 64]) for x in range(w))
png = (b"\x89PNG\r\n\x1a\n" +
       chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
       chunk(b"IDAT", zlib.compress(row * h)) +
       chunk(b"IEND", b""))
uri = "data:image/png;base64," + base64.b64encode(png).decode()
status, answer = post("/openai/responses", {
    "model": MODEL,
    "input": [{"role": "user", "content": [
        {"type": "input_text", "text": "描述图片中从左到右的四条颜色带，按顺序只写颜色名称。"},
        {"type": "input_image", "image_url": uri, "detail": "low"}
    ]}],
    "stream": False, "max_output_tokens": 384
}, token, timeout=120)
txt = output_text(answer).lower()
passed = bool(re.search(r"红.*绿.*蓝.*黄|red.*green.*blue.*yellow", txt))
if status == 200 and passed:
    show("REAL_VISION", "PASS")
elif status == 200:
    show("REAL_VISION", "FAIL_UNEXPECTED_CONTENT")
else:
    show("REAL_VISION", "FAIL_HTTP_" + str(status))
show("PRODUCTION_ROUTE", "UNCHANGED")
show("SAFARI_VOICE", "PENDING_REAL_HTTPS_BROWSER")
PY
~~~

## Last go/no-go gates for P3-2

1. **Provider actual content and vision — PASSED on VPS**: PILOT_REAL_TEXT_PASS and PILOT_REAL_VISION_PASS from one real run of upstream official Responses API through Open WebUI. Both were confirmed by the user's actual shell output; no more repeated model/vision probes are needed.
2. **End-to-end current-news chat**: Open the official interface through an independently protected HTTPS staging route, choose one of the actual discovered model IDs, enable Web Search in the model and in the chat, ask a dated question and verify that the answer contains real source links. DDGS 3 backend results alone are insufficient. If built-in Native search tool calling fails, evaluate upstream-supported Legacy mode; do not write a custom engine.
3. **iPhone Safari audio**: On protected HTTPS staging, verify mobile microphone permission, transcription, reply audible through browser, no recurring disconnect; browser audio remains independent of the 4B/XiaoZhi WS/Opus path.
4. **Security + cutover**: Preserve Cloudflare Access owner-only auth. Before changing any existing webvoice route, create and test an independent owner-only staging hostname, verify anonymous requests rejected and rollback to old origin, then route only after 1–3 pass and owner authorizes. Check existing Docker container IDs and resource health before and after. Do not publish the new pilot's loopback port or weaken Access.

## Safe HTTPS staging topology — source review, not yet implemented

Existing public `webvoice.cncloudx.com` reaches the stable old UI through the existing **`s3-voice-ai` Cloudflare Tunnel** and `s3-voice-webui-gateway:8080`; XiaoZhi hardware stays on `voice.cncloudx.com`. Those two production hostnames and their Cloudflare Access/Tunnel routes MUST remain unchanged. For testing, propose a new hostname `webvoice-pilot.cncloudx.com` only after confirming it is unassigned.

Cloudflare official published-application documentation permits adding a *separate hostname* to an existing Tunnel. Configure a separate Cloudflare Access **Self-hosted** application for the staging hostname with owner-only allowlist and email One-Time PIN **BEFORE** publishing a hostname route; do not weaken Access or inadvertently publish an unprotected instance.

The new pilot currently binds **host loopback** `127.0.0.1:18081` and its Docker project is isolated (`s3-voice-openwebui-pilot_pilot`). **Crucial Docker boundary**: if `s3-voice-ai-tunnel` is a Docker container (previous logs show that it is), its `localhost` refers to the tunnel container, NOT host `127.0.0.1`; Cloudflare Service URL `http://localhost:18081` is therefore NOT justified. Likewise the pilot's `open-webui` container name is not automatically reachable from the existing Tunnel's Docker network. First confirm the two containers' actual Docker network names and the specific tunnel connectivity **read-only**. Only then define an isolated network-only bridge/sidecar route using supported Docker networks and unmodified official Open WebUI, with no changes to existing gateway/tunnel/4B containers. Never attach an unprotected external host port or replace the old production route.

## Docker network inspection — real VPS user evidence (2026-11-29)

Exact `docker inspect` output:

| Container | NetworkMode | Attached Docker networks |
| --- | --- | --- |
| `s3-voice-ai-tunnel` | `s3-voice-ai-edge_front` | `s3-voice-ai-edge_front` |
| `s3-voice-webui-gateway` | `s3-voice-ai_default` | `s3-voice-ai-edge_front`, `s3-voice-ai_default` |
| `s3-voice-openwebui-pilot-open-webui-1` | `s3-voice-openwebui-pilot_pilot` | `s3-voice-openwebui-pilot_pilot` |

Docker native `network connect --alias` is sufficient to make the pilot reachable through the already existing Tunnel network, with no new proxy process, no public host port, and no modification/restart of tunnel, old WebUI Gateway or 4B container. Give the pilot a distinct alias `s3-voice-openwebui-pilot`. The **origin Service URL** for a new *separate* Cloudflare published application route can then be `http://s3-voice-openwebui-pilot:8080`, NOT `http://localhost:18081`.

### Pilot-only, reversible network preparation

Only after checking the pilot and Tunnel are both running, Docker network `s3-voice-ai-edge_front` exists, and the original pilot network is present (an existing connection without the expected alias will fail safely rather than be modified):

```bash
set -Eeuo pipefail
PILOT=s3-voice-openwebui-pilot-open-webui-1
TUNNEL=s3-voice-ai-tunnel
EDGE=s3-voice-ai-edge_front
ALIAS=s3-voice-openwebui-pilot
[ "$(docker inspect -f '{{.State.Running}}' "$PILOT")" = true ]
[ "$(docker inspect -f '{{.State.Running}}' "$TUNNEL")" = true ]
[ "$(docker inspect -f '{{.State.Running}}' s3-voice-webui-gateway)" = true ]
BEFORE="$(docker inspect -f '{{.Id}}:{{.RestartCount}}' "$TUNNEL" s3-voice-webui-gateway)"
docker network inspect "$EDGE" >/dev/null
docker inspect "$PILOT" --format '{{json .NetworkSettings.Networks}}' | python3 -c 'import json,sys; d=json.load(sys.stdin); assert "s3-voice-openwebui-pilot_pilot" in d'
docker inspect "$TUNNEL" --format '{{json .NetworkSettings.Networks}}' | python3 -c 'import json,sys; d=json.load(sys.stdin); assert "s3-voice-ai-edge_front" in d'
if docker inspect "$PILOT" --format '{{json .NetworkSettings.Networks}}' | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if "s3-voice-ai-edge_front" in d else 1)'; then
  echo PILOT_ALREADY_EDGE_ATTACHED
else
  # Negative gateway priority prevents the added edge network from replacing the pilot's outgoing default route.
  docker network connect --gw-priority=-1 --alias "$ALIAS" "$EDGE" "$PILOT"
fi
docker inspect "$PILOT" --format '{{json .NetworkSettings.Networks}}' | python3 -c 'import json,sys; d=json.load(sys.stdin); assert "s3-voice-openwebui-pilot_pilot" in d; assert "s3-voice-ai-edge_front" in d; assert "s3-voice-openwebui-pilot" in (d["s3-voice-ai-edge_front"].get("Aliases") or [])'
curl -fsS --max-time 15 http://127.0.0.1:18081/health >/dev/null
AFTER="$(docker inspect -f '{{.Id}}:{{.RestartCount}}' "$TUNNEL" s3-voice-webui-gateway)"
[ "$BEFORE" = "$AFTER" ] || { echo PILOT_STABLE_CONTAINER_CHANGED; exit 1; }
echo PILOT_EDGE_NETWORK_ALIAS_READY_PASS
echo PILOT_EXISTING_TUNNEL_GATEWAY_PRESERVED_PASS
echo PILOT_4B_NOT_MODIFIED
```

If the Docker CLI/daemon reports `unknown flag: --gw-priority`, **stop** and inspect the installed Docker version; do not blindly rerun with changed gateway behavior. Do not change tunnel networks. This manual connection to the pilot is ephemeral relative to later `docker compose up --force-recreate`; before any restart/recreation, move network attachment to a declarative external-network Compose override and verify it in CI, preserving the existing pilot network. Until such an override is deployed, do not re-create the pilot container.

To undo **the newly added pilot-only network membership**, if staging is unused or the hostname has already been removed from Tunnel:

```bash
docker network disconnect s3-voice-ai-edge_front s3-voice-openwebui-pilot-open-webui-1
```

Cloudflare safety sequence: (1) confirm `webvoice-pilot.cncloudx.com` is unused; (2) create an **Access Self-hosted application for that exact hostname with Allow Emails = owner email**, session 24h, One-time PIN login, no bypass; (3) on existing remotely managed `s3-voice-ai` tunnel add a **new hostname** published application route `webvoice-pilot.cncloudx.com` → `http://s3-voice-openwebui-pilot:8080`, ensuring **Protect with Access** is enabled if offered; (4) confirm access denied when anonymous and allowed with owner's OTP, then Safari/voice/current-news citations. If the tunnel is locally managed, stop rather than assuming dashboard route edits apply.

Staging gates: Access deny when unauthenticated; valid owner OTP; independent Open WebUI admin login; sourced current-news chat through official DDGS; iPhone Safari mic/speech playback under HTTPS; current old `webvoice.cncloudx.com/webui/` and 4B `voice.cncloudx.com` remain reachable. A staged route creation is a Cloudflare configuration change; it is **NOT** authorized or executed by this GitHub-only PR. Retain one-click reversible route restoration plan before any final production cutover. See [Cloudflare Tunnel routes](https://developers.cloudflare.com/cloudflare-one/networks/routes/add-routes/) and [Access self-hosted apps](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/).

**Acceptance status:** P0 100%, P1 100%, P2 100%, P3 not complete (P3-2 20% remains unearned until real HTTPS+voice+Cloudflare cutover). Overall 80%. Official CI checks passed on the earlier PR #18 head; recheck on this updated commit before any merge. Source/CI success never counts as live Safari/Cloudflare verification.

