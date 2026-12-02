#!/usr/bin/env bash
# ONE-SHOT READ-ONLY triage. Do not install or restart anything in production.
# Fetch only two PUBLIC Git-blob-pinned historical files into temporary host
# storage. Docker exec only READS current live Python files, never prints them.
set -Eeuo pipefail
umask 077
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
root="https://raw.githubusercontent.com/Jackyhuang83/s3-voice-4b-proxy/fba9f4a77a665842baade41f4c27637223e659ea/tools/ai"
fetch_pinned() {
  local name="$1" blob="$2"
  if ! curl --fail --silent --show-error --location --retry 2 --proto '=https' \
       --max-time 25 "$root/$name" -o "$tmp/$name"; then
    echo "VOICE_AUTH_REFERENCE=UNAVAILABLE"
    return 1
  fi
  if [[ "$(git hash-object "$tmp/$name")" != "$blob" ]]; then
    echo "VOICE_AUTH_REFERENCE=PIN_MISMATCH"
    return 1
  fi
}
fetch_pinned webui_auth.py 6fbe982409e3cf1fefc4221304817d8ae7f7762b
fetch_pinned webui_text.py ab7f73e765a5e1bf667f27c97dbf298d42742ff0

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 -B "$script_dir/compare-live-auth-ast.py" \
  --reference-main "$tmp/webui_auth.py" \
  --reference-helper "$tmp/webui_text.py"
