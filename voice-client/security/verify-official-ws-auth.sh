#!/usr/bin/env bash
# P2-1 isolated OFFICIAL SOURCE verification, no production access/credentials.
# Fetch pinned xinnan-tech/xiaozhi-esp32-server v0.9.8 source into mktemp,
# verify Git blob hashes, execute untouched upstream AuthManager and upstream
# WebSocketServer._handle_auth method against artificial in-memory handshakes.
set -Eeuo pipefail
umask 077
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
root="https://raw.githubusercontent.com/xinnan-tech/xiaozhi-esp32-server/v0.9.8/main/xiaozhi-server"
fetch_pinned() {
  local name="$1" rel="$2" blob="$3"
  curl --fail --silent --show-error --location --retry 2 --proto '=https' \
    --max-time 25 "$root/$rel" -o "$tmp/$name"
  if [[ "$(git hash-object "$tmp/$name")" != "$blob" ]]; then
    printf '%s\n' "VOICE_P2_1_UPSTREAM_SOURCE_HASH_MISMATCH"
    exit 1
  fi
}
fetch_pinned auth.py core/auth.py be95da21e26ea685cf65e05c945abca340ad95d6
fetch_pinned websocket_server.py core/websocket_server.py c1cb4a5410d9face55179bd932f676dcf7736eba
fetch_pinned ota_handler.py core/api/ota_handler.py 1e3b3bd0dc1f3346165a91468045fcd6a84fc792
fetch_pinned config.yaml config.yaml 17329459a7ba45c86974936e501b1a1dc6ea28a3
printf '%s\n' "VOICE_P2_1_OFFICIAL_V098_SOURCE_PIN_PASS"

python3 - "$tmp" <<'PY'
import ast
import asyncio
import importlib.util
import pathlib
import sys
from unittest.mock import patch

root = pathlib.Path(sys.argv[1])
src = (root / 'auth.py').read_text(encoding='utf-8')
spec = importlib.util.spec_from_file_location('upstream_xiaozhi_auth', root / 'auth.py')
auth_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(auth_mod)
AuthManager = auth_mod.AuthManager
auth = AuthManager('CI_ONLY_OFFICIAL_AUTH_TEST_KEY_NOT_PRODUCTION', expire_seconds=90)
device = 'a1:b2:c3:d4:e5:f6'
client = '11111111-2222-3333-4444-555555555555'
token = auth.generate_token(client, device)
assert auth.verify_token(token, client, device)
assert not auth.verify_token(token, client, 'aa:bb:cc:dd:ee:ff')
assert not auth.verify_token(token, 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee', device)
assert not auth.verify_token(token + 'x', client, device)
assert not auth.verify_token('', client, device)
with patch.object(auth_mod.time, 'time', return_value=auth_mod.time.time() + 95):
    assert not auth.verify_token(token, client, device)
print('VOICE_P2_1_OFFICIAL_HMAC_INVALID_DEVICE_CLIENT_TAMPER_EXPIRED_DENIED_PASS')

ws_source = (root / 'websocket_server.py').read_text(encoding='utf-8')
tree = ast.parse(ws_source)
ws_class = next(x for x in tree.body if isinstance(x, ast.ClassDef) and x.name == 'WebSocketServer')
fn = next(x for x in ws_class.body if isinstance(x, ast.AsyncFunctionDef) and x.name == '_handle_auth')
# Compile precisely the official unmodified method. No alternative auth implementation.
ns = {'AuthenticationError': type('AuthenticationError', (Exception,), {})}
exec(compile(ast.Module(body=[fn], type_ignores=[]), str(root / 'websocket_server.py'), 'exec'), ns)
official_ws_check = ns['_handle_auth']
Denied = ns['AuthenticationError']

class FakeConnection:
    def __init__(self, headers):
        self.request = type('Request', (), {'headers': headers})()

class FakeServer:
    def __init__(self, enabled=True, allowed=()):
        self.auth_enable = enabled
        self.allowed_devices = set(allowed)
        self.auth = auth

async def denied(server, headers):
    try:
        await official_ws_check(server, FakeConnection(headers))
    except Denied:
        return
    raise AssertionError('untrusted WebSocket identity should be denied')

async def accepted(server, headers):
    await official_ws_check(server, FakeConnection(headers))

async def main():
    required = FakeServer()
    good = {'device-id': device, 'client-id': client, 'authorization': 'Bearer '+token}
    await accepted(required, good)
    await denied(required, {})
    await denied(required, {'device-id':device,'client-id':client})
    await denied(required, dict(good, **{'device-id':'bb:bb:bb:bb:bb:bb'}))
    await denied(required, dict(good, **{'client-id':'cccccccc-dddd-eeee-ffff-000000000000'}))
    await denied(required, dict(good, **{'authorization':'Bearer corrupted'}))
    with patch.object(auth_mod.time, 'time', return_value=auth_mod.time.time() + 95):
        await denied(required, good)
    # These are DOCUMENTED UNSAFE bypasses, never accepted as admission gates:
    await accepted(FakeServer(enabled=False), {})
    await accepted(FakeServer(enabled=True, allowed=(device,)), {'device-id':device})
asyncio.run(main())
print('VOICE_P2_1_OFFICIAL_WS_MISSING_WRONG_EXPIRED_TOKEN_DENIED_PASS')
print('VOICE_P2_1_AUTH_DISABLED_OR_DEVICE_ALLOWLIST_BYPASS_PROVEN')

ota = (root / 'ota_handler.py').read_text(encoding='utf-8')
assert 'self.auth_enable = auth_config.get("enabled", False)' in ota
assert 'self.auth.generate_token(client_id, device_id)' in ota
assert 'self.auth.verify_token(' not in ota
assert 'web.Response(' in ota
print('VOICE_P2_1_OTA_RESPONSE_NOT_DEVICE_AUTH_PROOF')
print('VOICE_P2_1_CROSS_BROWSER_SESSION_AUTH_NOT_PROVEN')
print('VOICE_P2_1_PRODUCTION_RUNTIME_GATE_NOT_TESTED')
PY
printf '%s\n' "VOICE_P2_1_OFFLINE_SOURCE_TEST_COMPLETE_PASS"
