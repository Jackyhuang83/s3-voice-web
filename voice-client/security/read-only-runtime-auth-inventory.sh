#!/usr/bin/env bash
# Optional ONE-TIME VPS read-only inventory after user chooses to authorize it.
# Does not dump environment, Caddyfile, xiaozhi config, cookies, device IDs,
# URLs, credentials, audio, or text; does not request OTA/WS or restart Docker.
set -Eeuo pipefail
export PYTHONDONTWRITEBYTECODE=1
python3 - <<'PY'
import json
import re
import subprocess
from pathlib import Path

def cmd(argv, *, stdin=None, timeout=9):
    try:
        p = subprocess.run(argv, input=stdin, text=True, capture_output=True,
                           timeout=timeout, check=False)
        return p.stdout if p.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        return ''

if not cmd(['docker', 'info', '--format', '{{.ServerVersion}}']):
    print('VOICE_RUNTIME_DOCKER=UNAVAILABLE')
    print('VOICE_RUNTIME_READ_ONLY_COMPLETE')
    raise SystemExit(0)
print('VOICE_RUNTIME_DOCKER=AVAILABLE')
names = cmd(['docker', 'ps', '--format', '{{.Names}}']).splitlines()
names = [n.strip() for n in names if n.strip()]
ai_candidates = [n for n in names if n in ('s3-voice-ai-server', 's3-voice-a03-server')]
if not ai_candidates:
    ai_candidates = [n for n in names if re.fullmatch(r's3-voice-(?:ai|a03)[-_].*server', n)]
auth_candidates = [n for n in names if n in ('s3-voice-webui-auth', 's3-voice-a09-lite-adapter')]
edge_candidates = [n for n in names if n in (
    's3-voice-ai-edge', 's3-voice-webui-gateway', 's3-voice-a09-lite-gateway'
)]
print('VOICE_RUNTIME_XIAOZHI_SERVER=' + ('PRESENT' if ai_candidates else 'UNKNOWN'))
print('VOICE_RUNTIME_WEB_AUTH_COMPONENT=' + ('PRESENT' if auth_candidates else 'UNKNOWN'))
print('VOICE_RUNTIME_VOICE_EDGE_COMPONENT=' + ('PRESENT' if edge_candidates else 'UNKNOWN'))

# Only a short allowlisted semantic version is shown, never the docker image,
# flags, process environment or complete config.
versions = []
for n in edge_candidates:
    output = cmd(['docker', 'exec', n, 'caddy', 'version'])
    m = re.search(r'\bv?(\d+)\.(\d+)\.(\d+)\b', output)
    if m:
        versions.append(tuple(int(i) for i in m.groups()))
if not versions:
    output = cmd(['caddy','version'])
    m = re.search(r'\bv?(\d+)\.(\d+)\.(\d+)\b', output)
    if m:
        versions.append(tuple(int(i) for i in m.groups()))
if versions:
    v = min(versions)
    print('VOICE_RUNTIME_CADDY_MIN_VERSION=%d.%d.%d' % v)
    print('VOICE_RUNTIME_CADDY_2_11_5_SECURITY_FLOOR=' +
          ('MET' if v >= (2,11,5) else 'BLOCKED'))
else:
    print('VOICE_RUNTIME_CADDY_MIN_VERSION=UNKNOWN')
    print('VOICE_RUNTIME_CADDY_2_11_5_SECURITY_FLOOR=UNVERIFIED')

# Execute no shell commands and print no private config values. Official
# PyYAML is already used by XiaoZhi when available; -B prevents pyc writes.
scanner = r'''
import json
from pathlib import Path
try:
    import yaml
except ImportError:
    print("VOICE_RUNTIME_SERVER_CONFIG=UNREADABLE")
    raise SystemExit(0)
paths = [
    Path.cwd() / 'config.yaml',
    Path.cwd() / 'config' / 'config.yaml',
    Path('/app/config.yaml'),
    Path('/app/xiaozhi-server/config.yaml'),
    Path('/app/main/xiaozhi-server/config.yaml'),
    Path('/app/config/config.yaml')
]
seen = set()
for p in paths:
    if str(p) in seen:
        continue
    seen.add(str(p))
    try:
        if not p.is_file():
            continue
        doc = yaml.safe_load(p.read_text(encoding='utf-8'))
        if not isinstance(doc, dict) or not isinstance(doc.get('server'), dict):
            continue
        auth = doc['server'].get('auth')
        if not isinstance(auth, dict):
            continue
        enabled = auth.get('enabled')
        print('VOICE_RUNTIME_XIAOZHI_AUTH_ENABLED=' +
              ('TRUE' if enabled is True else 'FALSE' if enabled is False else 'UNKNOWN'))
        allowed = auth.get('allowed_devices')
        print('VOICE_RUNTIME_XIAOZHI_ALLOWLIST_NONEMPTY=' +
              ('TRUE' if isinstance(allowed,list) and len(allowed)>0 else
               'FALSE' if allowed == [] else 'UNKNOWN'))
        print('VOICE_RUNTIME_SERVER_CONFIG=VISIBLE')
        break
    except (OSError, UnicodeError, ValueError, TypeError, yaml.YAMLError):
        continue
else:
    print('VOICE_RUNTIME_SERVER_CONFIG=UNKNOWN')
'''
if ai_candidates:
    output = cmd(['docker','exec','-i',ai_candidates[0],'python3','-B','-'],
                 stdin=scanner, timeout=10)
    expected = ('VOICE_RUNTIME_XIAOZHI_AUTH_ENABLED=',
                'VOICE_RUNTIME_XIAOZHI_ALLOWLIST_NONEMPTY=',
                'VOICE_RUNTIME_SERVER_CONFIG=')
    for line in output.splitlines():
        if line.startswith(expected) and len(line) < 100 and re.fullmatch(
                r'VOICE_RUNTIME_[A-Z_]+=(?:TRUE|FALSE|UNKNOWN|VISIBLE|UNREADABLE)', line):
            print(line)
else:
    print('VOICE_RUNTIME_SERVER_CONFIG=UNKNOWN')

print('VOICE_RUNTIME_NEW_VOICE_WS_AUTH_PATH=UNVERIFIED')
print('VOICE_RUNTIME_CROSS_SESSION_403=UNVERIFIED')
print('VOICE_RUNTIME_EXISTING_OPENWEBUI_UNCHANGED=NOT_CHECKED')
print('VOICE_RUNTIME_READ_ONLY_COMPLETE')
PY
