#!/usr/bin/env bash
# P2-1: execute immutable *existing* S3 WebUI auth server in isolated CI.
# Synthetic sessions and an in-memory OTA stub only; never contacts production.
set -Eeuo pipefail
umask 077
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
source_root="https://raw.githubusercontent.com/Jackyhuang83/s3-voice-4b-proxy/fba9f4a77a665842baade41f4c27637223e659ea/tools/ai"
fetch_pinned() {
  local file="$1" blob="$2"
  curl --fail --silent --show-error --location --retry 2 --proto '=https' --max-time 25 \
    "$source_root/$file" -o "$tmp/$file"
  if [[ "$(git hash-object "$tmp/$file")" != "$blob" ]]; then
    echo "VOICE_P2_1_EXISTING_AUTH_SOURCE_HASH_MISMATCH"
    exit 1
  fi
}
fetch_pinned webui_auth.py 6fbe982409e3cf1fefc4221304817d8ae7f7762b
fetch_pinned webui_text.py ab7f73e765a5e1bf667f27c97dbf298d42742ff0
echo "VOICE_P2_1_EXISTING_AUTH_SOURCE_PIN_PASS"

python3 - "$tmp" <<'PY'
import http.client
import importlib.util
import io
import json
import pathlib
import sys
import threading
from unittest.mock import patch

root = pathlib.Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("unaltered_s3_webui_auth", root / "webui_auth.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

# Real existing Config/State/AuthHandler, synthetic owner/web identity and
# private loopback-only server; no calls to real devices, model APIs or OTA.
cfg = mod.Config({
    "S3_WEBUI_ORIGIN": "https://voice.example.test",
    "S3_WEBUI_OWNER_SECRET": "P2_CI_ONLY_FAKE_OWNER_SECRET_" + "x" * 32,
    "S3_WEBUI_GATE_SECRET": "P2_CI_ONLY_FAKE_GATE_SECRET_" + "x" * 32,
    "S3_WEBUI_DEVICE_ID": "02:00:00:00:00:01",
    "S3_WEBUI_CLIENT_ID": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
    "S3_WEBUI_UPSTREAM_OTA": "http://127.0.0.1:18003/xiaozhi/ota/",
    "S3_WEBUI_BIND": "127.0.0.1",
    "S3_WEBUI_PORT": "19011",
})
calls = []
class OTAResult:
    status = 200
    def __enter__(self):
        return self
    def __exit__(self, *_):
        return False
    def read(self, n):
        assert n <= 32769
        return json.dumps({"websocket": {"token": "CI_ONLY_FAKE_OTA_TOKEN"}}).encode()
class OTAStub:
    def open(self, request, timeout=0):
        assert request.full_url == cfg.ota
        assert request.get_method() == "POST"
        calls.append(True)
        return OTAResult()

with patch.object(mod.urllib.request, "build_opener", return_value=OTAStub()):
    with mod.AuthServer(("127.0.0.1", 0), cfg) as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        try:
            session_a = server.state.issue()
            assert session_a
            baseline = {
                "Origin": cfg.origin,
                "Cookie": mod.COOKIE_NAME + "=" + session_a,
                "X-S3-Gateway-Secret": cfg.gateway_secret,
                "X-Forwarded-Method": "GET",
                "X-Forwarded-Uri": "/webui/ws",
            }
            def probe(changes=None, omit=()):
                headers = dict(baseline)
                for name in omit:
                    headers.pop(name, None)
                if changes:
                    headers.update(changes)
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                try:
                    conn.request("GET", "/internal/ws-auth", headers=headers)
                    response = conn.getresponse()
                    code = response.status
                    returned_auth_header = response.getheader("X-S3-WS-Authorization")
                    response.read()
                    return code, bool(returned_auth_header)
                finally:
                    conn.close()
            for changes, omit in [
                (None, ("X-S3-Gateway-Secret",)),
                (None, ("Cookie",)),
                ({"Cookie": mod.COOKIE_NAME + "=not-an-issued-session"}, ()),
                ({"Origin": "https://attacker.example.test"}, ()),
                ({"X-Forwarded-Method": "POST"}, ()),
                ({"X-Forwarded-Uri": "/voice/ws"}, ()),
            ]:
                assert probe(changes, omit) == (403, False)
            assert len(calls) == 0, "denied requests must never contact OTA"
            assert probe() == (200, True)
            assert len(calls) == 1
            server.state.revoke(session_a)
            assert probe() == (403, False)
            assert len(calls) == 1
        finally:
            server.shutdown()
            worker.join(timeout=3)
print("VOICE_P2_1_EXISTING_AUTH_GATEWAY_ORIGIN_COOKIE_LOGOUT_DENIED_PASS")
print("VOICE_P2_1_LEGACY_PATH_REJECTS_NEW_VOICE_WS_PROVEN")
print("VOICE_P2_1_AUTH_PASS_CAN_ISSUE_SERVER_SIDE_OTA_SIMULATION_PASS")
print("VOICE_P2_1_REAL_EDGE_HTTP_101_403_STILL_UNVERIFIED")
PY
echo "VOICE_P2_1_EXISTING_AUTH_OFFLINE_TEST_COMPLETE_PASS"
