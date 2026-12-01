#!/usr/bin/env python3
"""Minimal existing-route publisher adapted from upstream webui_v3_publish.py.

Replace ONLY /opt/s3-voice-webui/src/webui/{index.html,app.js,app.css}.
The original Auth, /webui/ws, audio-ui.mjs, libopus, Cloudflare Tunnel,
Caddy, official Open WebUI, and 4B are NEVER modified/restarted.

--publish       guarded, reversible atomic replacement of three static assets
--rollback      restore the most recent verified backup if current bytes match
--validate-local  CI-only parser and source blob validation (no Docker or VPS)

The new assets are fetched from an immutable, reviewed GitHub commit, not an
untrusted mutable branch. This tool requires existing owner-Auth containers.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen

REPO = "Jackyhuang83/s3-voice-web"
COMMIT = "a955b2fad4fa4cb1876806331cf59bc1229fa472"
BLOBS = {
    "index.html": "63e66162621bfa51110dc3d3870d8743792b80f6",
    "app.js": "583c41bcada88c61eba233b7816def1d51ef5b8b",
    "app.css": "7adccdb929c74215fb96cf85fda03767beb82312",
}
BASE = Path("/opt/s3-voice-webui")
SOURCE = BASE / "src"
WEBUI = SOURCE / "webui"
PRIVATE = BASE / "private"
BACKUPS = PRIVATE / "backups"
IMMUTABLE = ("s3-voice-webui-auth", "s3-voice-webui-gateway",
             "s3-voice-ai-server", "s3-voice-ai-gateway")
PROTECTED = (
    "tools/ai/webui_auth.py", "tools/ai/webui_text.py",
    "webui/audio-ui.mjs", "webui/audio-opus.mjs",
    "webui/audio-worklet.js",
)
ALLOWED = (
    "/webui/", "/webui/app.js", "/webui/app.css",
    "/webui/api/session", "/webui/audio-ui.mjs", "/webui/ws",
)

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def gitblob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

class IDs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.csp = []
        self.scripts = []
        self.css = []
    def handle_starttag(self, tag, attrs):
        opts = dict(attrs)
        if "id" in opts:
            self.ids.append(opts["id"])
        if tag == "meta" and opts.get("http-equiv") == "Content-Security-Policy":
            self.csp.append(opts.get("content", ""))
        if tag == "script":
            self.scripts.append(opts.get("src", ""))
        if tag == "link" and opts.get("rel") == "stylesheet":
            self.css.append(opts.get("href", ""))

def validate_assets(data):
    if set(data) != set(BLOBS):
        raise RuntimeError("PUBLIC_ASSET_SET_MISMATCH")
    for name, bytes_ in data.items():
        if not bytes_ or len(bytes_) > 120_000 or gitblob(bytes_) != BLOBS[name]:
            raise RuntimeError("UNREVIEWED_PUBLIC_ASSET_" + name)
    html = data["index.html"].decode("utf-8")
    parser = IDs()
    parser.feed(html)
    required = ("loginView", "loginForm", "ownerPassword", "loginBtn",
                "loginError", "chatView", "voiceButton", "voiceStatus",
                "voiceMetrics", "logoutBtn")
    if any(parser.ids.count(id_) != 1 for id_ in required):
        raise RuntimeError("VOICE_OR_LOGIN_DOM_CONTRACT_MISMATCH")
    if parser.scripts != ["/webui/app.js", "/webui/audio-ui.mjs"]:
        raise RuntimeError("EXISTING_GATEWAY_STATIC_JS_ALLOWLIST_MISMATCH")
    if parser.css != ["/webui/app.css"]:
        raise RuntimeError("EXISTING_GATEWAY_STATIC_CSS_ALLOWLIST_MISMATCH")
    if len(parser.csp) != 1 or "default-src 'none'" not in parser.csp[0] or "'unsafe-inline'" in parser.csp[0]:
        raise RuntimeError("INVALID_EXISTING_CSP")
    js = data["app.js"].decode("utf-8")
    for required_js in ('"/webui/api/"', 'request("session")',
                        'request("login"', 'request("logout"',
                        "voiceBtn.disabled", "setLogin("):
        if required_js not in js:
            raise RuntimeError("EXISTING_OWNER_AUTH_API_MISSING")
    for banned in ("localStorage", "sessionStorage", "new WebSocket(",
                   "/voice/", "device_id", "client_id", "api/chat"):
        if banned in js:
            raise RuntimeError("UNAPPROVED_VOICE_OR_SECRET_IMPL")
    if "voiceButton" not in data["app.css"].decode("utf-8"):
        raise RuntimeError("VOICE_UI_CSS_MISSING")

def local_validate():
    here = Path(__file__).resolve().parent.parent / "reuse-route"
    data = {name: (here / name).read_bytes() for name in BLOBS}
    validate_assets(data)
    print("NEW_VOICE_REUSE_EXISTING_WEBUI_ROUTE_LOCAL_SOURCE_PASS")

def remote_assets():
    downloaded = {}
    for name in BLOBS:
        url = f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/voice-client/reuse-route/{name}"
        req = Request(url, headers={"User-Agent": "S3Voice-Existing-Route-GuardedPublisher/1"})
        with urlopen(req, timeout=30) as result:
            if result.status != 200:
                raise RuntimeError("PINNED_ASSET_FETCH_ERROR_" + name)
            downloaded[name] = result.read(120001)
    validate_assets(downloaded)
    print("NEW_VOICE_REVIEWED_IMMUTABLE_SOURCE_VERIFIED_PASS", flush=True)
    return downloaded

def docker(argv, *, input_data=None):
    p = subprocess.run(["docker", *argv], input=input_data, capture_output=True, timeout=35)
    if p.returncode:
        raise RuntimeError("DOCKER_READ_ONLY_PROBE_FAILED_" + argv[0])
    return p.stdout

def container(name):
    doc = json.loads(docker(["inspect", name]))[0]
    if not doc["State"]["Running"]:
        raise RuntimeError("EXISTING_SERVICE_NOT_RUNNING_" + name)
    return doc

def assert_runtime():
    if os.geteuid() != 0:
        raise RuntimeError("ROOT_REQUIRED")
    for path in (BASE, SOURCE, WEBUI, PRIVATE):
        if not path.is_dir() or path.is_symlink():
            raise RuntimeError("UNEXPECTED_EXISTING_DIRECTORY_" + path.name)
    for name in BLOBS:
        file = WEBUI / name
        if not file.is_file() or file.is_symlink():
            raise RuntimeError("UNEXPECTED_EXISTING_FILE_" + name)
    for path in PROTECTED:
        if not (SOURCE / path).is_file() or (SOURCE / path).is_symlink():
            raise RuntimeError("EXISTING_VOICE_OR_AUTH_SOURCE_MISSING")
    info = {name: container(name) for name in IMMUTABLE}
    auth = info["s3-voice-webui-auth"]
    if not any(m.get("Source") == str(SOURCE) and
               m.get("Destination") == "/project" and not m.get("RW", True)
               for m in auth["Mounts"]):
        raise RuntimeError("EXISTING_AUTH_READONLY_MOUNT_MISMATCH")
    for name in ("s3-voice-webui-gateway", "s3-voice-webui-auth"):
        if info[name]["HostConfig"].get("PortBindings"):
            raise RuntimeError("EXISTING_AUTH_GATEWAY_PORT_EXPOSURE")
    return {k: (v["Id"], v["State"]["StartedAt"]) for k, v in info.items()}

def protected_hashes():
    return {path: sha256((SOURCE / path).read_bytes()) for path in PROTECTED}

def existing_files():
    return {name: (WEBUI / name).read_bytes() for name in BLOBS}

def live_probe():
    # Execute an HTTP probe from EXISTING Auth container: no host ports,
    # additional services, credentials, passwords or printed request content.
    code = r'''
import http.client,hashlib,json
paths=("/webui/","/webui/app.js","/webui/app.css",
       "/webui/api/session","/webui/audio-ui.mjs","/webui/ws")
answer={}
for path in paths:
    conn=http.client.HTTPConnection("s3-voice-webui-gateway",8080,timeout=5)
    try:
        conn.request("GET",path)
        r=conn.getresponse()
        data=r.read(140000)
        answer[path]=[r.status,hashlib.sha256(data).hexdigest()]
    finally:
        conn.close()
print(json.dumps(answer,sort_keys=True))
'''
    raw = docker(["exec", "-i", "s3-voice-webui-auth", "python3", "-B", "-"],
                 input_data=code.encode())
    return json.loads(raw)

def verify_routes(expected):
    result = live_probe()
    required = {"/webui/": 200, "/webui/app.js": 200,
                "/webui/app.css": 200, "/webui/api/session": 200,
                "/webui/audio-ui.mjs": 200, "/webui/ws": 403}
    for path, status in required.items():
        if result.get(path, [None])[0] != status:
            raise RuntimeError("EXISTING_LIVE_ROUTE_CHANGED_" + path)
    for name, url in (("index.html", "/webui/"),
                      ("app.js", "/webui/app.js"), ("app.css", "/webui/app.css")):
        if result[url][1] != sha256(expected[name]):
            raise RuntimeError("LIVE_STATIC_CONTENT_MISMATCH_" + name)

def assert_audio_unchanged(before):
    if protected_hashes() != before:
        raise RuntimeError("EXISTING_AUDIO_OR_AUTH_CHANGED")

def assert_ids_unchanged(before):
    after = assert_runtime()
    if after != before:
        raise RuntimeError("EXISTING_CONTAINER_IDENTITY_CHANGED")

def atomic_publish(name, data):
    target = WEBUI / name
    before = target.stat()
    fd, tmp = tempfile.mkstemp(prefix=".new-voice-publish-", dir=str(WEBUI))
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.chown(tmp, before.st_uid, before.st_gid)
        os.chmod(tmp, stat.S_IMODE(before.st_mode))
        os.replace(tmp, target)
        if target.read_bytes() != data:
            raise RuntimeError("ATOMIC_PUBLISH_VERIFICATION_FAILED_" + name)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def backup(before, after):
    if BACKUPS.is_symlink():
        raise RuntimeError("BACKUP_DIRECTORY_SYMLINK")
    BACKUPS.mkdir(mode=0o700, exist_ok=True)
    if not BACKUPS.is_dir():
        raise RuntimeError("BACKUP_DIRECTORY_UNAVAILABLE")
    folder = BACKUPS / ("new-voice-existing-route-" +
             datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    folder.mkdir(mode=0o700)
    for name, data in before.items():
        file = folder / name
        with file.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        file.chmod(0o600)
    manifest = {"source_commit": COMMIT,
                "original": {name: sha256(data) for name, data in before.items()},
                "published": {name: sha256(data) for name, data in after.items()}}
    m = folder / "manifest.json"
    with m.open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    m.chmod(0o600)
    print("NEW_VOICE_EXISTING_ROUTE_BACKUP_CREATED_PASS", flush=True)
    return folder

def restore(before):
    # Restore exact originals on an incomplete publish, preserving all 4B,
    # Open WebUI, Tunnel, Caddy, Auth and audio module files.
    for name in ("app.css", "app.js", "index.html"):
        if (WEBUI / name).read_bytes() != before[name]:
            atomic_publish(name, before[name])
    verify_routes(before)
    print("NEW_VOICE_EXISTING_ROUTE_ROLLBACK_PASS", flush=True)

def publish():
    identities = assert_runtime()
    guarded = protected_hashes()
    before = existing_files()
    verify_routes(before)
    # This URL has already been shown to work for 2 continuous speech rounds;
    # do not silently replace unknown or already partly modified live content.
    old = before["index.html"].decode("utf-8")
    if 'id="voiceButton"' not in old or 'id="chatView"' not in old:
        raise RuntimeError("UNEXPECTED_OLD_VOICE_PAGE_REFUSE_OVERWRITE")
    print("NEW_VOICE_OLD_ROUTE_BASELINE_PASS", flush=True)
    after = remote_assets()
    if before == after:
        print("NEW_VOICE_EXISTING_ROUTE_ALREADY_DEPLOYED_PASS")
        return
    backup(before, after)
    assert_ids_unchanged(identities)
    assert_audio_unchanged(guarded)
    try:
        for name in ("app.css", "app.js", "index.html"):
            atomic_publish(name, after[name])
        # All 3 files served from exact unchanged original path.
        for i in range(8):
            try:
                verify_routes(after)
                break
            except Exception:
                if i == 7:
                    raise
                time.sleep(0.35)
        assert_ids_unchanged(identities)
        assert_audio_unchanged(guarded)
    except Exception:
        restore(before)
        assert_ids_unchanged(identities)
        assert_audio_unchanged(guarded)
        raise
    print("NEW_VOICE_SAME_EXISTING_WEBUI_ROUTE_RELEASE_PASS", flush=True)
    print("NEW_VOICE_CF_CADDY_DOCKER_AUDIO_UNCHANGED_PASS", flush=True)
    print("BROWSER_TEST_URL=https://webvoice.cncloudx.com/webui/", flush=True)

def rollback():
    identities = assert_runtime()
    guarded = protected_hashes()
    options = sorted(BACKUPS.glob("new-voice-existing-route-*")) if BACKUPS.is_dir() else []
    if not options:
        raise RuntimeError("NO_NEW_VOICE_PUBLISH_BACKUP")
    folder = options[-1]
    if not folder.is_dir() or folder.is_symlink():
        raise RuntimeError("UNEXPECTED_BACKUP_DIRECTORY")
    mfile = folder / "manifest.json"
    if mfile.is_symlink() or not mfile.is_file():
        raise RuntimeError("BACKUP_MANIFEST_UNAVAILABLE")
    manifest = json.loads(mfile.read_text())
    if manifest.get("source_commit") != COMMIT:
        raise RuntimeError("BACKUP_SOURCE_VERSION_MISMATCH")
    before = {name: (folder / name).read_bytes() for name in BLOBS}
    if any(sha256(before[name]) != manifest["original"][name] for name in BLOBS):
        raise RuntimeError("BACKUP_ORIGINAL_HASH_MISMATCH")
    now = existing_files()
    if any(sha256(now[name]) != manifest["published"][name] for name in BLOBS):
        raise RuntimeError("UNEXPECTED_CURRENT_UI_REFUSE_ROLLBACK")
    verify_routes(now)
    restore(before)
    assert_ids_unchanged(identities)
    assert_audio_unchanged(guarded)
    print("NEW_VOICE_OLD_PAGE_RESTORED_CF_UNCHANGED_PASS", flush=True)

def main():
    p = argparse.ArgumentParser()
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--validate-local", action="store_true")
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--rollback", action="store_true")
    args = p.parse_args()
    if args.validate_local:
        local_validate()
        return
    if os.geteuid() != 0:
        raise RuntimeError("ROOT_REQUIRED")
    if not PRIVATE.is_dir() or PRIVATE.is_symlink():
        raise RuntimeError("ORIGINAL_PRIVATE_DIRECTORY_UNAVAILABLE")
    lock_file = PRIVATE / "new-voice-existing-route.lock"
    if lock_file.is_symlink():
        raise RuntimeError("LOCK_SYMLINK")
    with lock_file.open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.publish:
            publish()
        else:
            rollback()

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("NEW_VOICE_RELEASE_BLOCKED: " + str(exc), file=sys.stderr)
        raise SystemExit(2)
