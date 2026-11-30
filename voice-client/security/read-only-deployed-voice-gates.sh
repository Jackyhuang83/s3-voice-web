#!/usr/bin/env bash
# P2-1 follow-up: one-time, strictly READ-ONLY live deployment inventory.
# No external network requests, OTA, WebSocket, logs, environment dumps, or config printing.
# Optionally issue one loopback-only HTTP GET to the existing Caddy read API if enabled.
# Never issue Caddy POST/PUT/PATCH/DELETE, alter image/container, or call Cloudflare API.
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
    "s3-voice-ai-edge", "s3-voice-ai-gateway", "s3-voice-webui-gateway",
    "s3-voice-a09-lite-gateway")]
openwebui = [n for n in names if (
    ("openwebui" in n.lower() or "open-webui" in n.lower()) and
    not any(x in n.lower() for x in ("gateway", "auth", "adapter", "edge")))]
print("VOICE_DEPLOYED_LEGACY_AUTH_CONTAINER=" + ("PRESENT" if auth else "NOT_FOUND"))
# Only constrained comparisons of Docker metadata; no command lines or mounts printed.
if auth:
    command_json = run(["docker","inspect","--format","{{json .Config.Cmd}}",auth[0]])
    mount_json = run(["docker","inspect","--format","{{json .Mounts}}",auth[0]])
    try:
        declared = json.loads(command_json)
        declared_ok = (
            isinstance(declared,list) and
            any(isinstance(v,str) and v.endswith("tools/ai/webui_auth.py") for v in declared)
        )
        print("VOICE_DEPLOYED_AUTH_DECLARED_ENTRYPOINT=" +
              ("LEGACY_WEBUI_AUTH" if declared_ok else "OTHER_OR_UNKNOWN"))
    except (ValueError, TypeError):
        print("VOICE_DEPLOYED_AUTH_DECLARED_ENTRYPOINT=UNVERIFIED")
    try:
        mounts = json.loads(mount_json)
        project = [m for m in mounts if isinstance(m,dict) and m.get("Destination")=="/project"]
        mount_state = ("READ_ONLY" if project and all(m.get("RW") is False for m in project)
                       else "WRITABLE" if project else "NOT_FOUND")
        print("VOICE_DEPLOYED_AUTH_PROJECT_MOUNT=" + mount_state)
    except (ValueError, TypeError):
        print("VOICE_DEPLOYED_AUTH_PROJECT_MOUNT=UNVERIFIED")
else:
    print("VOICE_DEPLOYED_AUTH_DECLARED_ENTRYPOINT=UNVERIFIED")
    print("VOICE_DEPLOYED_AUTH_PROJECT_MOUNT=UNVERIFIED")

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
# Per-file status prevents an unsafe assumption from DIFFERENT_OR_PARTIAL.
# These are bytes only, not proof of the code imported by the live process.
for fname, key in (
        ("webui_auth.py", "VOICE_DEPLOYED_AUTH_MAIN_FILE"),
        ("webui_text.py", "VOICE_DEPLOYED_AUTH_HELPER_FILE")):
    p = "/project/tools/ai/" + fname
    try:
        if not os.path.isfile(p):
            status = "NOT_FOUND"
        elif os.stat(p).st_size > 120000:
            status = "OVERSIZE"
        else:
            content = open(p, "rb").read()
            digest = hashlib.sha1(
                ("blob %d\0" % len(content)).encode() + content).hexdigest()
            status = "PINNED_MATCH" if digest == expected[fname] else "DIFFERENT"
    except (OSError, ValueError):
        status = "UNREADABLE"
    print(key + "=" + status)

# Only a bounded, syntactic checklist. Presence of these names DOES NOT
# prove runtime security, code identity, or fail-closed HTTP behavior.
try:
    import ast
    p = "/project/tools/ai/webui_auth.py"
    if os.stat(p).st_size > 120000:
        raise ValueError("oversize")
    parsed = ast.parse(open(p, "r", encoding="utf-8").read())
    methods = set()
    for node in ast.walk(parsed):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            methods.add(node.name)
    strings = {node.value for node in ast.walk(parsed)
               if isinstance(node, ast.Constant) and isinstance(node.value,str)}
    required_methods = {"ws_auth", "origin_ok", "cookie", "active"}
    required_literals = {
        "__Host-s3voice", "X-S3-Gateway-Secret",
        "X-Forwarded-Method", "X-Forwarded-Uri",
        "/webui/ws", "/internal/ws-auth", "X-S3-WS-Authorization"
    }
    present = required_methods.issubset(methods) and required_literals.issubset(strings)
    print("VOICE_DEPLOYED_AUTH_STATIC_MARKERS=" +
          ("COMPLETE" if present else "INCOMPLETE"))
except (OSError, ValueError, UnicodeError, SyntaxError):
    print("VOICE_DEPLOYED_AUTH_STATIC_MARKERS=UNVERIFIED")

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
    permitted = {
        "VOICE_DEPLOYED_LEGACY_AUTH_FILE_FINGERPRINT": {"NOT_FOUND", "PINNED_SOURCE_MATCH", "DIFFERENT_OR_PARTIAL"},
        "VOICE_DEPLOYED_LEGACY_AUTH_PROJECT_SOURCE": {"NOT_FOUND", "PINNED_SOURCE_MATCH", "DIFFERENT_OR_PARTIAL"},
        "VOICE_DEPLOYED_AUTH_MAIN_FILE": {"PINNED_MATCH", "DIFFERENT", "NOT_FOUND", "OVERSIZE", "UNREADABLE"},
        "VOICE_DEPLOYED_AUTH_HELPER_FILE": {"PINNED_MATCH", "DIFFERENT", "NOT_FOUND", "OVERSIZE", "UNREADABLE"},
        "VOICE_DEPLOYED_AUTH_STATIC_MARKERS": {"COMPLETE", "INCOMPLETE", "UNVERIFIED"},
    }
    for line in output.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        if value in permitted.get(key, set()):
            valid[key] = line
    for key in permitted:
        print(valid.get(key, key + "=UNVERIFIED"))
else:
    for key in ("VOICE_DEPLOYED_LEGACY_AUTH_PROJECT_SOURCE",
                "VOICE_DEPLOYED_LEGACY_AUTH_FILE_FINGERPRINT",
                "VOICE_DEPLOYED_AUTH_MAIN_FILE",
                "VOICE_DEPLOYED_AUTH_HELPER_FILE",
                "VOICE_DEPLOYED_AUTH_STATIC_MARKERS"):
        print(key + "=UNVERIFIED")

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

# Official Caddy Admin API exposes the in-memory active config as GET /config/.
# Do not enable an unavailable API or print config JSON. Only the exact localhost
# endpoint inside a currently running Caddy container is requested; no external HTTP.
# Clear any inherited proxy environment for this single GET.
active_checks = []
for n in edges:
    raw = run(["docker","exec",
               "-e","http_proxy=","-e","HTTP_PROXY=","-e","https_proxy=",
               "-e","HTTPS_PROXY=","-e","ALL_PROXY=","-e","all_proxy=",
               n,"wget","-q","-T","3","-O","-",
               "http://127.0.0.1:2019/config/"], timeout=7)
    if not raw or len(raw) > 4*1024*1024:
        continue
    try:
        config = json.loads(raw)
        if not isinstance(config, dict):
            continue
        paths = set()
        for d in iter_dicts(config):
            match = d.get("match")
            if isinstance(match,list):
                for condition in match:
                    if isinstance(condition,dict) and isinstance(condition.get("path"),list):
                        paths.update(p for p in condition["path"] if isinstance(p,str))
        active_checks.append("/voice/ws" in paths)
    except (ValueError, TypeError, RecursionError):
        continue
if not active_checks:
    print("VOICE_DEPLOYED_ACTIVE_CADDY_CONFIG=UNVERIFIED")
    print("VOICE_DEPLOYED_ACTIVE_CADDY_VOICE_WS_EXACT=UNVERIFIED")
elif len(active_checks) < len(edges):
    print("VOICE_DEPLOYED_ACTIVE_CADDY_CONFIG=READABLE_PARTIAL")
    print("VOICE_DEPLOYED_ACTIVE_CADDY_VOICE_WS_EXACT=" +
          ("PRESENT_IN_READABLE_CONFIG" if any(active_checks) else "UNVERIFIED"))
else:
    print("VOICE_DEPLOYED_ACTIVE_CADDY_CONFIG=READABLE_ALL")
    print("VOICE_DEPLOYED_ACTIVE_CADDY_VOICE_WS_EXACT=" +
          ("PRESENT_IN_READABLE_CONFIG" if any(active_checks)
           else "NOT_FOUND_IN_READABLE_CONFIG"))
print("VOICE_DEPLOYED_AUTH_AND_OPENWEBUI_SESSION_SHARED=UNVERIFIED")
print("VOICE_DEPLOYED_ACCESS_APP_PATH_AND_TUNNEL_JWT=UNVERIFIED")
print("VOICE_DEPLOYED_REAL_VOICE_WS_101_403=UNVERIFIED")
print("VOICE_DEPLOYED_OPENWEBUI_FUNCTION_REGRESSION=NOT_CHECKED")
print("VOICE_DEPLOYED_PRODUCTION_GATE=BLOCKED")
print("VOICE_DEPLOYED_READ_ONLY_COMPLETE")
PY
