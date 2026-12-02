#!/usr/bin/env bash
# CI-only: original legacy Auth + official Caddy + synthetic private WS.
# Do not use on the VPS: it pulls an image and starts ephemeral services.
set -Eeuo pipefail
umask 077
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
source_root="https://raw.githubusercontent.com/Jackyhuang83/s3-voice-4b-proxy/fba9f4a77a665842baade41f4c27637223e659ea/tools/ai"
fetch_pinned() {
    local file="$1" blob="$2"
    curl --fail --silent --show-error --location --retry 2 --proto '=https' \
      --max-time 25 "$source_root/$file" -o "$tmp/$file"
    if [[ "$(git hash-object "$tmp/$file")" != "$blob" ]]; then
        echo "VOICE_P2_1_LEGACY_AUTH_SOURCE_HASH_MISMATCH"
        exit 1
    fi
}
fetch_pinned webui_auth.py 6fbe982409e3cf1fefc4221304817d8ae7f7762b
fetch_pinned webui_text.py ab7f73e765a5e1bf667f27c97dbf298d42742ff0
echo "VOICE_P2_1_LEGACY_AUTH_IMMUTABLE_SOURCE_PASS"
docker version --format '{{.Server.Version}}' >/dev/null
docker image inspect caddy:2.11.7-alpine >/dev/null 2>&1 || docker pull --quiet caddy:2.11.7-alpine >/dev/null
python3 "$(dirname "$0")/test-isolated-voice-ws-gate.py" "$tmp"
