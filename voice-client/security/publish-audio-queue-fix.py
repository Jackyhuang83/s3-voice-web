#!/usr/bin/env python3
"""One-file, rollback-guarded fix for the ORIGINAL /webui/audio-ui.mjs playback.
No Cloudflare/Caddy/Auth/Opus/Worklet/new UI writes, no service restart.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from urllib.request import Request, urlopen

REPO = "Jackyhuang83/s3-voice-web"
COMMIT = "2e6c5ce579c19e89c5b115ef928a74e71ac259dc"
OLD_BLOB = "65d2dfc95000f84c67d6b121955cf9801dc1400a"
NEW_BLOB = "fd59fa9770451a6e0cf5658ead6fd67513978954"
BASE = Path("/opt/s3-voice-webui")
SOURCE = BASE / "src"
WEBUI = SOURCE / "webui"
TARGET = WEBUI / "audio-ui.mjs"
PRIVATE = BASE / "private"
BACKUPS = PRIVATE / "backups"
CONTAINERS = ("s3-voice-webui-auth", "s3-voice-webui-gateway",
              "s3-voice-ai-server", "s3-voice-ai-gateway")
UNTOUCHED = ("webui/index.html", "webui/app.js", "webui/app.css",
             "webui/audio-opus.mjs", "webui/audio-worklet.js",
             "tools/ai/webui_auth.py", "tools/ai/webui_text.py")


def blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\\0" + data).hexdigest()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def docker(args, payload=None):
    result = subprocess.run(["docker", *args], input=payload, capture_output=True,
                            timeout=45)
    if result.returncode:
        raise RuntimeError("DOCKER_PROBE_FAILED_" + args[0])
    return result.stdout


def runtime():
    if os.geteuid() != 0:
        raise RuntimeError("ROOT_REQUIRED")
    for directory in (BASE, SOURCE, WEBUI, PRIVATE):
        if not directory.is_dir() or directory.is_symlink():
            raise RuntimeError("UNEXPECTED_DIRECTORY_" + directory.name)
    for path in (TARGET, *(SOURCE / part for part in UNTOUCHED)):
        if not path.is_file() or path.is_symlink():
            raise RuntimeError("UNEXPECTED_STATIC_OR_AUTH_FILE_" + path.name)
    containers = {}
    for name in CONTAINERS:
        info = json.loads(docker(["inspect", name]))[0]
        if not info["State"]["Running"]:
            raise RuntimeError("EXISTING_CONTAINER_NOT_RUNNING_" + name)
        containers[name] = (info["Id"], info["State"]["StartedAt"])
    auth = json.loads(docker(["inspect", "s3-voice-webui-auth"]))[0]
    if not any(m.get("Source") == str(SOURCE) and
               m.get("Destination") == "/project" and not m.get("RW", True)
               for m in auth["Mounts"]):
        raise RuntimeError("ORIGINAL_AUTH_READONLY_MOUNT_MISMATCH")
    return containers


def untouched():
    return {name:sha256((SOURCE / name).read_bytes()) for name in UNTOUCHED}


def verify_live(expected_bytes):
    code = r'''
import hashlib,http.client,json
paths=("/webui/","/webui/api/session","/webui/ws","/webui/audio-ui.mjs")
result={}
for path in paths:
    conn=http.client.HTTPConnection("s3-voice-webui-gateway",8080,timeout=6)
    try:
        conn.request("GET",path)
        resp=conn.getresponse()
        data=resp.read(150000)
        result[path]=[resp.status,hashlib.sha256(data).hexdigest()]
    finally:
        conn.close()
print(json.dumps(result,sort_keys=True))
'''
    result = json.loads(docker(["exec", "-i", "s3-voice-webui-auth",
                                "python3", "-B", "-"],code.encode()))
    for name, expected in (("/webui/", 200),("/webui/api/session",200),
                           ("/webui/ws",403),("/webui/audio-ui.mjs",200)):
        if result.get(name,[None])[0] != expected:
            raise RuntimeError("ORIGINAL_ROUTE_STATUS_CHANGED_" + name)
    if result["/webui/audio-ui.mjs"][1] != sha256(expected_bytes):
        raise RuntimeError("LIVE_AUDIO_CONTENT_HASH_MISMATCH")


def validated_candidate():
    url = (f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/"
           "voice-client/reuse-route/audio-ui.mjs")
    with urlopen(Request(url,headers={"User-Agent":"S3Voice-Audio-FIFO-Guard/1"}),
                 timeout=30) as response:
        if response.status != 200:
            raise RuntimeError("PINNED_AUDIO_FETCH_NON_200")
        data = response.read(120001)
    if not data or len(data)>120000 or blob(data) != NEW_BLOB:
        raise RuntimeError("UNREVIEWED_AUDIO_SOURCE")
    text = data.decode("utf-8")
    for required in ('SCHEDULE_AHEAD_SECONDS = 0.9',
                     'MAX_PENDING_PCM_SAMPLES = 16000 * 180',
                     'function pumpPlayback(state)',
                     'function maybeResumeListening(state)',
                     '"/webui/audio-worklet.js"',
                     '"/webui/ws"'):
        if required not in text:
            raise RuntimeError("AUDIO_ENGINE_CONTRACT_MISMATCH")
    for forbidden in ("localStorage", "sessionStorage", "/voice/ws",
                      "eval(", "new Function("):
        if forbidden in text:
            raise RuntimeError("UNSAFE_AUDIO_SOURCE")
    return data


def atomic_swap(data):
    previous = TARGET.stat()
    fd, temp = tempfile.mkstemp(prefix=".original-audio-fifo-",dir=WEBUI)
    try:
        with os.fdopen(fd,"wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.chown(temp,previous.st_uid,previous.st_gid)
        os.chmod(temp,stat.S_IMODE(previous.st_mode))
        os.replace(temp,TARGET)
        if TARGET.read_bytes() != data:
            raise RuntimeError("AUDIO_ATOMIC_WRITE_MISMATCH")
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def save_backup(old):
    BACKUPS.mkdir(mode=0o700,parents=True,exist_ok=True)
    if BACKUPS.is_symlink() or not BACKUPS.is_dir():
        raise RuntimeError("BACKUP_PATH_UNSAFE")
    folder=BACKUPS / ("audio-fifo-"+
                      datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    folder.mkdir(mode=0o700)
    origin=folder/"audio-ui.mjs"
    with origin.open("xb") as f:
        f.write(old)
        f.flush()
        os.fsync(f.fileno())
    origin.chmod(0o600)
    manifest={"commit":COMMIT,"old_blob":blob(old),"new_blob":NEW_BLOB,
              "old_sha256":sha256(old)}
    with (folder/"manifest.json").open("x") as f:
        json.dump(manifest,f,sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    (folder/"manifest.json").chmod(0o600)
    print("AUDIO_FIFO_ORIGINAL_BACKUP_PASS",flush=True)
    return folder


def publish():
    before_ids=runtime()
    before_untouched=untouched()
    old=TARGET.read_bytes()
    if blob(old) == NEW_BLOB:
        verify_live(old)
        print("AUDIO_FIFO_ALREADY_DEPLOYED_PASS")
        return
    if blob(old) != OLD_BLOB:
        raise RuntimeError("ORIGINAL_AUDIO_CHANGED_ABORT_WITHOUT_WRITE")
    verify_live(old)
    print("AUDIO_FIFO_PINNED_ORIGINAL_ACTIVE_PASS",flush=True)
    candidate=validated_candidate()
    print("AUDIO_FIFO_IMMUTABLE_PATCH_VERIFIED_PASS",flush=True)
    save_backup(old)
    if before_ids != runtime() or before_untouched != untouched():
        raise RuntimeError("PROTECTED_SERVICE_CHANGED_BEFORE_PUBLISH")
    try:
        atomic_swap(candidate)
        verify_live(candidate)
        if before_ids != runtime() or before_untouched != untouched():
            raise RuntimeError("PROTECTED_SERVICE_CHANGED_AFTER_PUBLISH")
    except Exception:
        atomic_swap(old)
        verify_live(old)
        print("AUDIO_FIFO_AUTOMATIC_RESTORE_PASS",flush=True)
        raise
    print("AUDIO_FIFO_EXISTING_WEBUI_AUDIO_ONLY_RELEASE_PASS",flush=True)
    print("AUDIO_FIFO_CF_CADDY_AUTH_OPUS_UI_DOCKER_UNCHANGED_PASS",flush=True)
    print("BROWSER_TEST_URL=https://webvoice.cncloudx.com/webui/",flush=True)


def rollback():
    before_ids=runtime()
    before_untouched=untouched()
    candidates=sorted(BACKUPS.glob("audio-fifo-*")) if BACKUPS.is_dir() else []
    if not candidates:
        raise RuntimeError("AUDIO_FIFO_BACKUP_NOT_FOUND")
    folder=candidates[-1]
    if folder.is_symlink() or not folder.is_dir():
        raise RuntimeError("INVALID_BACKUP_DIRECTORY")
    manifest=json.loads((folder/"manifest.json").read_text())
    old=(folder/"audio-ui.mjs").read_bytes()
    if (manifest.get("commit") != COMMIT or
        manifest.get("old_blob") != OLD_BLOB or
        manifest.get("new_blob") != NEW_BLOB or
        blob(old) != OLD_BLOB or
        sha256(old) != manifest.get("old_sha256")):
        raise RuntimeError("AUDIO_FIFO_BACKUP_MISMATCH")
    if blob(TARGET.read_bytes()) != NEW_BLOB:
        raise RuntimeError("AUDIO_FIFO_CURRENT_SOURCE_CHANGED_REFUSE_ROLLBACK")
    verify_live(TARGET.read_bytes())
    atomic_swap(old)
    verify_live(old)
    if before_ids != runtime() or before_untouched != untouched():
        raise RuntimeError("PROTECTED_SERVICE_CHANGED_DURING_RESTORE")
    print("AUDIO_FIFO_ORIGINAL_AUDIO_RESTORED_PASS")


def main():
    p=argparse.ArgumentParser()
    choice=p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--validate-local",action="store_true")
    choice.add_argument("--publish",action="store_true")
    choice.add_argument("--rollback",action="store_true")
    mode=p.parse_args()
    if mode.validate_local:
        # Candidate source and blob must be from the same reviewed commit.
        here=Path(__file__).resolve().parent.parent/"reuse-route"/"audio-ui.mjs"
        if blob(here.read_bytes()) != NEW_BLOB:
            raise RuntimeError("LOCAL_AUDIO_BLOB_MISMATCH")
        print("AUDIO_FIFO_LOCAL_PATCH_HASH_PASS")
        return
    lock=PRIVATE/"audio-fifo.lock"
    if lock.is_symlink():
        raise RuntimeError("AUDIO_FIFO_LOCK_SYMLINK")
    with lock.open("a+b") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if mode.publish:
            publish()
        else:
            rollback()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("AUDIO_FIFO_RELEASE_BLOCKED: "+str(exc),file=sys.stderr)
        raise SystemExit(2)
