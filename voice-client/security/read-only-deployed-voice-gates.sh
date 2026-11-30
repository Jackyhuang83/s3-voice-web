#!/usr/bin/env bash
# P2-1 follow-up: one-time, strictly READ-ONLY live deployment inventory.
# No network requests, OTA, WebSocket, logs, environment dumps, config printing,
# container/image changes, restarts, admin API mutation or Cloudflare API calls.
set -Eeuo pipefail
export PYTHONDONTWRITEBYTECODE=1
python3 -B - <<'PY'
import hashlib
import json
import re
import subprocess

def run(args, stdin=None, timeout=12):
    try:
        p = subprocess.run(args, input=stdin, text=True, capture_output=True,
                           timeout=timeout, check=False)
        return p.stdout if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""

if not run(["docker", "info", "--format", "{{.ServerVersion}}"]):
    print("VOICE_DEPLOYED_DOCKER=UNAVAILABLE")
    print("VOICE_DEPLOYED_READ_ONLY_COMPLETE")
    raise SystemExit(0)
print("VOICE_DEPLOYED_DOCKER=AVAILABLE")

names = [s.strip() for s in run(["docker","ps","--format","{{.Names}}"]).splitlines() if s.strip()]
auth = [n for n in names if n == "s3-voice-webui-auth"]
edges = [n for n in names if n in (
    "s3-voice-ai-edge", "s3-voice-webui-gateway", "s3-voice-a09-lite-gateway")]
openwebui = [n for n in names if (
    ("openwebui" in n.lower() or "open-webui" in n.lower()) and
    not any(x in n.lower() for x in ("gateway", "auth", "adapter", "edge")))]
print("VOICE_DEPLOYED_LEGACY_AUTH_CONTAINER=" + ("PRESENT" if auth else "NOT_FOUND"))
print("VOICE_DEPLOYED_CADDY_CANDIDATES=" + ("PRESENT" if edges else "NOT_FOUND"))
print("VOICE_DEPLOYED_OPENWEBUI_CONTAINER=" + ("PRESENT" if openwebui else "NOT_FOUND"))
if openwebui:
    # Opaque deployment fingerprint only. It contains no names, routes or image values.
    ids = []
    for n in openwebui:
        s = run(["docker","inspect","--format","{{.Id}}|{{.Image}}|{{.State.Status}}",n])
        if s:
            ids.append(s.strip())
    if ids:
        print("VOICE_DEPLOYED_OPENWEBUI_BASELINE_SHA256_12=" +
              hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()[:12])
    else:
        print("VOICE_DEPLOYED_OPENWEBUI_BASELINE_SHA256_12=UNAVAILABLE")
else:
    print("VOICE_DEPLOYED_OPENWEBUI_BASELINE_SHA256_12=UNAVAILABLE")

# File fingerprint only: checks byte-identity of the historical Auth components.
# This is NOT proof of which code the container process has actually imported.
# Never prints discovered files, directories, source or device secrets.
auth_scan = r'''
import hashlib
import os
expected = {
  "webui_auth.py": "6fbe982409e3cf1fefc4221304817d8ae7f7762b",
  "webui_text.py": "ab7f73e765a5e1bf667f27c97dbf298d42742ff0"
}
found = {}
project_seen = []
project_matches = []
# The original Compose mounts its Python source at /project:ro and executes
# /project/tools/ai/webui_auth.py, omitted by the previous five-root scan.
for fname in expected:
    path = "/project/tools/ai/" + fname
    try:
        if not os.path.isfile(path):
            continue
        project_seen.append(fname)
        if os.stat(path).st_size > 120000:
            found[fname] = False
            continue
        data = open(path, "rb").read()
        blob = hashlib.sha1(
            ("blob %d\0" % len(data)).encode() + data).hexdigest()
        same = blob == expected[fname]
        found[fname] = same
        if same:
            project_matches.append(fname)
    except (OSError, ValueError):
        found[fname] = False
if len(project_matches) == len(expected):
    print("VOICE_DEPLOYED_LEGACY_AUTH_PROJECT_SOURCE=PINNED_SOURCE_MATCH")
elif project_seen:
    print("VOICE_DEPLOYED_LEGACY_AUTH_PROJECT_SOURCE=DIFFERENT_OR_PARTIAL")
else:
    print("VOICE_DEPLOYED_LEGACY_AUTH_PROJECT_SOURCE=NOT_FOUND")
searched = 0
for base in ("/app", "/opt", "/srv", "/usr/src", "/home"):
    if not os.path.isdir(base):
        continue
    for root, dirs, files in os.walk(base, followlinks=False):
        searched += 1
        if searched > 1500:
            break
        rel = os.path.relpath(root, base)
        if rel.count(os.sep) >= 5:
            dirs[:] = []
        else:
            dirs[:] = [x for x in dirs if x not in (
                ".git","node_modules",".venv","venv","__pycache__","site-packages")]
        for fname in expected:
            if fname not in files:
                continue
            try:
                path = os.path.join(root, fname)
                if os.stat(path).st_size > 120000:
                    continue
                data = open(path, "rb").read()
                blob = hashlib.sha1(
                    ("blob %d\0" % len(data)).encode() + data).hexdigest()
                found[fname] = found.get(fname, False) or blob == expected[fname]
            except (OSError, ValueError):
                pass
    if searched > 1500:
        break
if not found:
    result = "NOT_FOUND"
elif len(found) == len(expected) and all(found.values()):
    result = "PINNED_SOURCE_MATCH"
else:
    result = "DIFFERENT_OR_PARTIAL"
print("VOICE_DEPLOYED_LEGACY_AUTH_FILE_FINGERPRINT=" + result)
'''
if auth:
    output = run(["docker","exec","-i",auth[0],"python3","-B","-"],
                 stdin=auth_scan, timeout=15)
    valid = {}
    for line in output.splitlines():
        for key in ("VOICE_DEPLOYED_LEGACY_AUTH_FILE_FINGERPRINT",
                    "VOICE_DEPLOYED_LEGACY_AUTH_PROJECT_SOURCE"):
            if re.fullmatch(key + r"=(?:NOT_FOUND|PINNED_SOURCE_MATCH|DIFFERENT_OR_PARTIAL)", line):
                valid[key] = line
    for key in ("VOICE_DEPLOYED_LEGACY_AUTH_PROJECT_SOURCE",
                "VOICE_DEPLOYED_LEGACY_AUTH_FILE_FINGERPRINT"):
        print(valid.get(key, key + "=UNVERIFIED"))
else:
    print("VOICE_DEPLOYED_LEGACY_AUTH_PROJECT_SOURCE=UNVERIFIED")
    print("VOICE_DEPLOYED_LEGACY_AUTH_FILE_FINGERPRINT=UNVERIFIED")

# Caddyfile candidate adapted to JSON: may differ from active admin configuration.
# All JSON, potentially including secret values, remains PRIVATE in process memory.
# Export only restricted status flags, never full config, URLs, headers or values.
def iter_dicts(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from iter_dicts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_dicts(v)

found = []
for n in edges:
    data = run(["docker","exec",n,"caddy","adapt","--config",
                "/etc/caddy/Caddyfile","--adapter","caddyfile"], timeout=12)
    if not data or len(data) > 4*1024*1024:
        continue
    try:
        cfg = json.loads(data)
    except (ValueError, TypeError):
        continue
    paths = set()
    has_auth_internal = False
    has_identity_copy = False
    for d in iter_dicts(cfg):
        m = d.get("match")
        if isinstance(m, list):
            for v in m:
                if isinstance(v, dict) and isinstance(v.get("path"), list):
                    paths.update(p for p in v["path"] if isinstance(p,str))
        if d.get("uri") == "/internal/ws-auth":
            has_auth_internal = True
        if any(k.lower() == "x-s3-ws-authorization" for k in d.keys()):
            has_identity_copy = True
    found.append(("/voice/ws" in paths, "/webui/ws" in paths, has_auth_internal, has_identity_copy))

if found:
    print("VOICE_DEPLOYED_CADDYFILE_ADAPT=PASS")
    print("VOICE_DEPLOYED_CADDYFILE_VOICE_WS_EXACT=" +
          ("PRESENT" if any(x[0] for x in found) else "NOT_FOUND_IN_FILE"))
    print("VOICE_DEPLOYED_CADDYFILE_LEGACY_WS_EXACT=" +
          ("PRESENT" if any(x[1] for x in found) else "NOT_FOUND_IN_FILE"))
    print("VOICE_DEPLOYED_CADDYFILE_WS_AUTH_MARKER=" +
          ("PRESENT" if any(x[2] or x[3] for x in found) else "NOT_FOUND_IN_FILE"))
else:
    print("VOICE_DEPLOYED_CADDYFILE_ADAPT=UNVERIFIED")
    print("VOICE_DEPLOYED_CADDYFILE_VOICE_WS_EXACT=UNVERIFIED")
    print("VOICE_DEPLOYED_CADDYFILE_LEGACY_WS_EXACT=UNVERIFIED")
    print("VOICE_DEPLOYED_CADDYFILE_WS_AUTH_MARKER=UNVERIFIED")

print("VOICE_DEPLOYED_ACTIVE_CADDY_CONFIG=UNVERIFIED")
print("VOICE_DEPLOYED_AUTH_AND_OPENWEBUI_SESSION_SHARED=UNVERIFIED")
print("VOICE_DEPLOYED_ACCESS_APP_PATH_AND_TUNNEL_JWT=UNVERIFIED")
print("VOICE_DEPLOYED_REAL_VOICE_WS_101_403=UNVERIFIED")
print("VOICE_DEPLOYED_OPENWEBUI_FUNCTION_REGRESSION=NOT_CHECKED")
print("VOICE_DEPLOYED_PRODUCTION_GATE=BLOCKED")
print("VOICE_DEPLOYED_READ_ONLY_COMPLETE")
PY
