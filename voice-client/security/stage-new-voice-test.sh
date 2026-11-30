#!/usr/bin/env bash
# One-shot PRIVATE staging for the NEW /voice/ client. No public host ports,
# no change to Cloudflare, existing Open WebUI, xiaozhi, A03/A04 or 4B.
# --rollback removes ONLY s3-voice-call-caddy-candidate.
set -Eeuo pipefail
umask 077
APP="s3-voice-call-caddy-candidate"
STAGE="/opt/s3-voice-newvoice-test"
SOURCE_SHA="5a8256eb1f1a3ea9ebc5effe80e08b6d161fb871"
SOURCE_URL="https://codeload.github.com/Jackyhuang83/s3-voice-web/tar.gz/$SOURCE_SHA"
FRONT="${VOICE_FRONT_NETWORK:-s3-voice-ai-edge_front}"
A03="${VOICE_A03_NETWORK:-s3-voice-ai_default}"
PRIVATE_ENV="${VOICE_AUTH_ENV_FILE:-/opt/s3-voice-webui/private/gateway.env}"
AUTH="s3-voice-webui-auth"
WS="s3-voice-ai-server"
GATEWAY="s3-voice-webui-gateway"
MODE="${1:---stage}"
say(){ printf 'NEW_VOICE_STAGE: %s\n' "$*"; }
block(){ say "BLOCKED: $*"; exit 2; }
[ "${EUID:-$(id -u)}" -eq 0 ] || block "requires root"
command -v docker >/dev/null || block "Docker missing"
if [ "$MODE" = "--rollback" ]; then
  if docker inspect "$APP" >/dev/null 2>&1; then
    docker rm -f "$APP" >/dev/null
    say "ONLY_NEW_SIDECAR_REMOVED_PASS"
  else
    say "NO_NEW_SIDECAR_TO_REMOVE"
  fi
  say "Remove manually added /voice/* Tunnel route separately if it exists."
  exit 0
fi
[ "$MODE" = "--stage" ] || block "use --stage or --rollback"
for tool in python3 curl tar sha256sum; do
  command -v "$tool" >/dev/null || block "missing $tool"
done
docker compose version >/dev/null 2>&1 || block "Docker Compose v2 missing"
[ ! -e "$STAGE" ] || block "stage already exists; never overwrite it"
! docker inspect "$APP" >/dev/null 2>&1 || block "new sidecar already exists"
for c in "$AUTH" "$WS" "$GATEWAY"; do
  [ "$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" = true ] ||
    block "required existing service not running: $c"
done
docker network inspect "$FRONT" >/dev/null 2>&1 || block "front network not verified"
docker network inspect "$A03" >/dev/null 2>&1 || block "XiaoZhi network not verified"
[ -r "$PRIVATE_ENV" ] || block "original private gateway env unavailable"
[ "$(df -Pm /opt | awk 'END{print $4}')" -ge 600 ] || block "insufficient free disk"
[ "$(awk '/MemAvailable:/{print int($2/1024)}' /proc/meminfo)" -ge 220 ] ||
  block "insufficient available RAM"

# Compare running gateway secret WITHOUT printing it or storing a second key.
python3 - "$AUTH" "$WS" "$GATEWAY" "$FRONT" "$A03" "$PRIVATE_ENV" <<'PY'
import json,pathlib,re,subprocess,sys
auth,ws,gw,front,a03,env=sys.argv[1:]
def inspect(name):
    p=subprocess.run(["docker","inspect",name],capture_output=True,text=True,check=True)
    return json.loads(p.stdout)[0]
a,w,g=inspect(auth),inspect(ws),inspect(gw)
if front not in a["NetworkSettings"]["Networks"] or a03 not in w["NetworkSettings"]["Networks"] or front not in g["NetworkSettings"]["Networks"]:
    raise SystemExit("NEW_VOICE_STAGE: BLOCKED: existing service network membership differs")
# A portless sidecar can be reached by the EXISTING tunnel only when its
# connector is on this front Docker network. Do not guess a service URL.
p=subprocess.run(["docker","ps","--format","{{.Names}}"],capture_output=True,text=True,check=True)
connectors=[name for name in p.stdout.splitlines()
            if ("cloudflared" in name.lower() or "tunnel" in name.lower())
            and front in inspect(name)["NetworkSettings"]["Networks"]]
if len(connectors)!=1:
    raise SystemExit("NEW_VOICE_STAGE: BLOCKED: exactly one existing cloudflared connector on front network required")
data=pathlib.Path(env).read_text()
matches=re.findall(r'(?m)^S3_WEBUI_GATE_SECRET=(.+)
if len(matches)!=1 or len(runtime)!=1 or len(matches[0].strip().strip('"').strip("'"))<32 or matches[0].strip().strip('"').strip("'")!=runtime[0]:
    raise SystemExit("NEW_VOICE_STAGE: BLOCKED: current gateway secret source not verified")
print("NEW_VOICE_STAGE: EXISTING_NETWORK_AND_GATE_SECRET_MATCH_PASS (redacted)")
PY
old_ids="$(docker inspect -f '{{.Id}}' "$AUTH" "$WS" "$GATEWAY" | tr '\n' ' ')"
tmp="$(mktemp -d /tmp/s3-new-voice-XXXXXXXX)"
trap 'rm -rf "$tmp"' EXIT
curl -fsSL --retry 2 --max-time 100 "$SOURCE_URL" -o "$tmp/src.tar.gz" ||
  block "cannot download CI-verified source"
tar -xzf "$tmp/src.tar.gz" -C "$tmp" || block "source archive unpack failed"
src="$tmp/s3-voice-web-$SOURCE_SHA/voice-client"
[ -r "$src/legacy/verify-upstream-copy.py" ] || block "not the reviewed legacy voice source"
# Locked dependencies; no installation scripts, no application service restarts.
if command -v node >/dev/null && command -v npm >/dev/null; then
  (cd "$src"; npm ci --ignore-scripts --no-audit --no-fund --silent) ||
    block "locked Opus dependencies unavailable"
else
  docker run --rm --network bridge --memory 512m --cpus 1 \
    -v "$src:/work" -w /work node:22-alpine sh -ec \
    'npm ci --ignore-scripts --no-audit --no-fund --silent' ||
    block "locked Opus dependencies unavailable"
fi
dist="$tmp/public"
mkdir -p "$dist"/legacy "$dist"/src "$dist"/vendor
cp "$src/legacy/index.html" "$dist/index.html"
cp "$src/style.css" "$dist/"
cp "$src/src/legacy-auth-client.mjs" "$dist/src/"
cp "$src/legacy/audio-ui.mjs" "$src/legacy/audio-opus.mjs" \
  "$src/legacy/audio-worklet.js" "$src/legacy/bootstrap.mjs" "$dist/legacy/"
cp "$src/node_modules/libopus-wasm/dist/index.js" "$dist/vendor/libopus-wasm.js"
cp -R "$src/node_modules/libopus-wasm/dist/generated" "$dist/vendor/"
cp "$src/node_modules/@audio/resample-polyphase/polyphase.js" "$dist/vendor/resample-polyphase.js"
cp "$src/vendor/THIRD_PARTY_NOTICES.md" "$src/vendor/XIAOZHI-MIT-LICENSE" "$dist/"
grep -Fq './legacy/bootstrap.mjs' "$dist/index.html" || block "wrong main page"
[ ! -e "$dist/src/voice-session.mjs" ] || block "new voice rewriting must not be shipped"
if grep -R -E 'CI_SYNTHETIC_ONLY|CI_FAKE_OTA|S3_WEBUI_GATE_SECRET' "$dist" \
  --include='*.html' --include='*.mjs' --include='*.css' >/dev/null; then
  block "private/test marker in public release"
fi
(cd "$dist"; find . -type f ! -name SHA256SUMS -print0 | sort -z |
  xargs -0 sha256sum > SHA256SUMS)
say "OFFICIAL_OPUS_AND_OLD_WORKING_ENGINE_BUNDLE_PASS"

mkdir -p "$STAGE/public"
cp -R "$dist/." "$STAGE/public/"
cp "$src/security/voice-sidecar-candidate.Caddyfile" "$STAGE/voice-sidecar-candidate.Caddyfile"
cp "$src/security/voice-sidecar.compose.candidate.yml" "$STAGE/voice-sidecar.compose.candidate.yml"
printf '%s\n' "$SOURCE_SHA" > "$STAGE/SOURCE_COMMIT"
chmod 755 "$STAGE" "$STAGE/public"
chmod -R a+rX "$STAGE/public"
chmod 644 "$STAGE"/voice-sidecar* 
(cd "$STAGE/public"; sha256sum -c SHA256SUMS >/dev/null) ||
  block "distribution SHA256 verification failed"

docker pull caddy:2.11.7-alpine >/dev/null || block "official Caddy image unavailable"
digest="$(docker image inspect caddy:2.11.7-alpine \
  --format '{{index .RepoDigests 0}}' 2>/dev/null)"
[[ "$digest" == *'@sha256:'* ]] || block "cannot pin Caddy image digest"
export VOICE_CADDY_IMAGE="$digest"
export VOICE_STATIC_DIST="$STAGE/public"
export VOICE_FRONT_NETWORK="$FRONT"
export VOICE_A03_NETWORK="$A03"
export VOICE_AUTH_ENV_FILE="$PRIVATE_ENV"
export VOICE_AUTH_UPSTREAM="$AUTH:19011"
export VOICE_WS_UPSTREAM="$WS:8000"
compose="$STAGE/voice-sidecar.compose.candidate.yml"
docker compose -f "$compose" --profile candidate config --no-env-resolution --quiet ||
  block "Caddy isolated Compose config failed"
docker compose -f "$compose" --profile candidate up -d --no-deps --no-build voice-caddy ||
  block "Caddy sidecar could not start"
[ "$(docker inspect -f '{{.State.Running}}' "$APP" 2>/dev/null)" = true ] ||
  block "isolated Caddy candidate not running"
docker exec "$APP" wget -q -O /dev/null http://127.0.0.1:8080/voice/ ||
  block "private NEW /voice/ HTTP smoke failed"
new_ids="$(docker inspect -f '{{.Id}}' "$AUTH" "$WS" "$GATEWAY" | tr '\n' ' ')"
if [ "$old_ids" != "$new_ids" ]; then
  docker rm -f "$APP" >/dev/null 2>&1 || true
  block "existing service identity changed, candidate rolled back"
fi
say "NEW_PRIVATE_VOICE_STAGE_PASS; NO_EXISTING_CONTAINER_RESTART"
say "SOURCE_SHA=$SOURCE_SHA"
say "NO_PUBLIC_ROUTE_PUBLISHED; ACCESS_AND_TUNNEL_REMAIN_UNCHANGED"
say "Under your existing Tunnel, publish ONLY the protected /voice/* route:"
say "  Hostname: webvoice.cncloudx.com   Path: /voice/*"
say "  Service URL: http://s3-voice-call-caddy-candidate:8080"
say "Only after verifying Access protects /voice/*, test:"
say "  https://webvoice.cncloudx.com/voice/"
say "Rollback candidate: sudo bash stage-new-voice-test.sh --rollback"
,data)
keys=[line.partition("=")[0].strip() for line in data.splitlines()
      if line.strip() and not line.lstrip().startswith("#")]
if keys!=["S3_WEBUI_GATE_SECRET"]:
    raise SystemExit("NEW_VOICE_STAGE: BLOCKED: gateway env must contain ONLY the existing gate secret")
runtime=[e.split("=",1)[1] for e in g["Config"]["Env"] if e.startswith("S3_WEBUI_GATE_SECRET=")]
if len(matches)!=1 or len(runtime)!=1 or len(matches[0].strip().strip('"').strip("'"))<32 or matches[0].strip().strip('"').strip("'")!=runtime[0]:
    raise SystemExit("NEW_VOICE_STAGE: BLOCKED: current gateway secret source not verified")
print("NEW_VOICE_STAGE: EXISTING_NETWORK_AND_GATE_SECRET_MATCH_PASS (redacted)")
PY
old_ids="$(docker inspect -f '{{.Id}}' "$AUTH" "$WS" "$GATEWAY" | tr '\n' ' ')"
tmp="$(mktemp -d /tmp/s3-new-voice-XXXXXXXX)"
trap 'rm -rf "$tmp"' EXIT
curl -fsSL --retry 2 --max-time 100 "$SOURCE_URL" -o "$tmp/src.tar.gz" ||
  block "cannot download CI-verified source"
tar -xzf "$tmp/src.tar.gz" -C "$tmp" || block "source archive unpack failed"
src="$tmp/s3-voice-web-$SOURCE_SHA/voice-client"
[ -r "$src/legacy/verify-upstream-copy.py" ] || block "not the reviewed legacy voice source"
# Locked dependencies; no installation scripts, no application service restarts.
if command -v node >/dev/null && command -v npm >/dev/null; then
  (cd "$src"; npm ci --ignore-scripts --no-audit --no-fund --silent) ||
    block "locked Opus dependencies unavailable"
else
  docker run --rm --network bridge --memory 512m --cpus 1 \
    -v "$src:/work" -w /work node:22-alpine sh -ec \
    'npm ci --ignore-scripts --no-audit --no-fund --silent' ||
    block "locked Opus dependencies unavailable"
fi
dist="$tmp/public"
mkdir -p "$dist"/legacy "$dist"/src "$dist"/vendor
cp "$src/legacy/index.html" "$dist/index.html"
cp "$src/style.css" "$dist/"
cp "$src/src/legacy-auth-client.mjs" "$dist/src/"
cp "$src/legacy/audio-ui.mjs" "$src/legacy/audio-opus.mjs" \
  "$src/legacy/audio-worklet.js" "$src/legacy/bootstrap.mjs" "$dist/legacy/"
cp "$src/node_modules/libopus-wasm/dist/index.js" "$dist/vendor/libopus-wasm.js"
cp -R "$src/node_modules/libopus-wasm/dist/generated" "$dist/vendor/"
cp "$src/node_modules/@audio/resample-polyphase/polyphase.js" "$dist/vendor/resample-polyphase.js"
cp "$src/vendor/THIRD_PARTY_NOTICES.md" "$src/vendor/XIAOZHI-MIT-LICENSE" "$dist/"
grep -Fq './legacy/bootstrap.mjs' "$dist/index.html" || block "wrong main page"
[ ! -e "$dist/src/voice-session.mjs" ] || block "new voice rewriting must not be shipped"
if grep -R -E 'CI_SYNTHETIC_ONLY|CI_FAKE_OTA|S3_WEBUI_GATE_SECRET' "$dist" \
  --include='*.html' --include='*.mjs' --include='*.css' >/dev/null; then
  block "private/test marker in public release"
fi
(cd "$dist"; find . -type f ! -name SHA256SUMS -print0 | sort -z |
  xargs -0 sha256sum > SHA256SUMS)
say "OFFICIAL_OPUS_AND_OLD_WORKING_ENGINE_BUNDLE_PASS"

mkdir -p "$STAGE/public"
cp -R "$dist/." "$STAGE/public/"
cp "$src/security/voice-sidecar-candidate.Caddyfile" "$STAGE/voice-sidecar-candidate.Caddyfile"
cp "$src/security/voice-sidecar.compose.candidate.yml" "$STAGE/voice-sidecar.compose.candidate.yml"
printf '%s\n' "$SOURCE_SHA" > "$STAGE/SOURCE_COMMIT"
chmod 755 "$STAGE" "$STAGE/public"
chmod -R a+rX "$STAGE/public"
chmod 644 "$STAGE"/voice-sidecar* 
(cd "$STAGE/public"; sha256sum -c SHA256SUMS >/dev/null) ||
  block "distribution SHA256 verification failed"

docker pull caddy:2.11.7-alpine >/dev/null || block "official Caddy image unavailable"
digest="$(docker image inspect caddy:2.11.7-alpine \
  --format '{{index .RepoDigests 0}}' 2>/dev/null)"
[[ "$digest" == *'@sha256:'* ]] || block "cannot pin Caddy image digest"
export VOICE_CADDY_IMAGE="$digest"
export VOICE_STATIC_DIST="$STAGE/public"
export VOICE_FRONT_NETWORK="$FRONT"
export VOICE_A03_NETWORK="$A03"
export VOICE_AUTH_ENV_FILE="$PRIVATE_ENV"
export VOICE_AUTH_UPSTREAM="$AUTH:19011"
export VOICE_WS_UPSTREAM="$WS:8000"
compose="$STAGE/voice-sidecar.compose.candidate.yml"
docker compose -f "$compose" --profile candidate config --no-env-resolution --quiet ||
  block "Caddy isolated Compose config failed"
docker compose -f "$compose" --profile candidate up -d --no-deps --no-build voice-caddy ||
  block "Caddy sidecar could not start"
[ "$(docker inspect -f '{{.State.Running}}' "$APP" 2>/dev/null)" = true ] ||
  block "isolated Caddy candidate not running"
docker exec "$APP" wget -q -O /dev/null http://127.0.0.1:8080/voice/ ||
  block "private NEW /voice/ HTTP smoke failed"
new_ids="$(docker inspect -f '{{.Id}}' "$AUTH" "$WS" "$GATEWAY" | tr '\n' ' ')"
if [ "$old_ids" != "$new_ids" ]; then
  docker rm -f "$APP" >/dev/null 2>&1 || true
  block "existing service identity changed, candidate rolled back"
fi
say "NEW_PRIVATE_VOICE_STAGE_PASS; NO_EXISTING_CONTAINER_RESTART"
say "SOURCE_SHA=$SOURCE_SHA"
say "NO_PUBLIC_ROUTE_PUBLISHED; ACCESS_AND_TUNNEL_REMAIN_UNCHANGED"
say "Under your existing Tunnel, publish ONLY the protected /voice/* route:"
say "  Hostname: webvoice.cncloudx.com   Path: /voice/*"
say "  Service URL: http://s3-voice-call-caddy-candidate:8080"
say "Only after verifying Access protects /voice/*, test:"
say "  https://webvoice.cncloudx.com/voice/"
say "Rollback candidate: sudo bash stage-new-voice-test.sh --rollback"
