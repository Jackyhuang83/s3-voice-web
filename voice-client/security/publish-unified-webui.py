#!/usr/bin/env python3
"""Guarded unified UI-only publication; retain official runtime and rollback.
No container restart, new service, API call, secret disclosure or model changes.
"""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone

ROOT = Path("/opt/s3-voice-webui")
WEB = ROOT / "src/webui"
PRIVATE = ROOT / "private"
BACKUPS = PRIVATE / "backups"
OW = "s3-voice-openwebui-pilot-open-webui-1"
AUTH = "s3-voice-webui-auth"
GATE = "s3-voice-webui-gateway"
AI = "s3-voice-ai-server"
AI_GATE = "s3-voice-ai-gateway"
NAMES = (OW, AUTH, GATE, AI, AI_GATE)
TAG = "unified-ui-v0.13.5-20261202-rc1"
URL = "https://github.com/Jackyhuang83/s3-voice-web/releases/download/"+TAG+"/unified-frontend.tar.gz"
ARCHIVE_SHA = "a3d125c31000cb975cd53ff8698548f2c5288177af01eb58913aef82822ceae9"
VOICE_BLOBS = {
    "index.html":"63e66162621bfa51110dc3d3870d8743792b80f6",
    "app.js":"583c41bcada88c61eba233b7816def1d51ef5b8b",
    "app.css":"7adccdb929c74215fb96cf85fda03767beb82312",
    "audio-ui.mjs":"aa8611b1617c4090f5f41ba10b82a99b3c4e04fe",
}
CHANGED = ("app.js","index.html")
CF_HOST = "webvoice.cncloudx.com"
BUILD = "/app/build"
CADDY_CONFIG = "/etc/caddy/Caddyfile"

class Blocked(Exception):
    pass

def need(condition, label):
    if not condition:
        raise Blocked(label)

def emit(s):
    print("UNIFIED_"+s,flush=True)

def cmd(args, data=None, timeout=90):
    try:
        p=subprocess.run(args,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        raise Blocked("COMMAND_UNAVAILABLE_OR_TIMEOUT")
    need(p.returncode==0,"COMMAND_FAILED_"+args[0]+"_"+(args[1] if len(args)>1 else ""))
    return p.stdout

def dock(*args, data=None, timeout=90):
    return cmd(["docker",*args],data,timeout)

def ex(name,*args,data=None,timeout=90):
    return dock("exec","-i","-u","0",name,*args,data=data,timeout=timeout)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def file_sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):
            h.update(b)
    return h.hexdigest()

def blob(data):
    return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()

def regular(path):
    need(path.is_file() and not path.is_symlink(),"EXPECTED_REGULAR_FILE")
    return path.read_bytes()

def identity():
    docs=json.loads(dock("inspect",*NAMES))
    by={d["Name"].lstrip("/"):d for d in docs}
    need(set(by)==set(NAMES),"EXISTING_CONTAINER_SET_MISMATCH")
    for d in by.values():
        need(d["State"]["Running"],"EXISTING_CONTAINER_NOT_RUNNING")
    return by

def ids(docs):
    return {name:[d["Id"],d["State"]["StartedAt"]] for name,d in docs.items()}

def assert_ids(expected):
    need(ids(identity())==expected,"CONTAINER_ID_OR_START_TIME_CHANGED")

def get_container_file(name,path):
    return ex(name,"cat",path)

def get_index(path=BUILD):
    return sha(get_container_file(OW,path+"/index.html"))

def config_path(doc):
    matches=[]
    for m in doc["Mounts"]:
        if m.get("Type")!="bind":
            continue
        dest=m["Destination"].rstrip("/")
        if CADDY_CONFIG==dest or CADDY_CONFIG.startswith(dest+"/"):
            matches.append(Path(m["Source"]+CADDY_CONFIG[len(dest):]))
    need(len(matches)==1,"CADDY_BIND_MOUNT_NOT_UNIQUE")
    path=matches[0]
    need(path.is_absolute() and path.is_file() and not path.is_symlink(),"CADDY_CONFIG_NOT_REGULAR")
    need(regular(path)==get_container_file(GATE,CADDY_CONFIG),"CADDY_MOUNT_CONTENT_MISMATCH")
    return path

def patch_caddy(original):
    s=original.decode("utf-8")
    need("s3-voice-webui-auth:19011" in s and "/webui/ws" in s,"EXISTING_GATEWAY_ANCHORS_MISSING")
    need("S3VOICE_UNIFIED_FRAME_ONLY" not in s,"FRAME_PATCH_ALREADY_PRESENT")
    m=list(re.finditer(r"(?m)^:8080[ \t]*\{[ \t]*$",s))
    need(len(m)==1,"CADDY_SITE_ANCHOR_NOT_UNIQUE")
    addition="""
    # S3VOICE_UNIFIED_FRAME_ONLY: existing public landing HTML, same origin.
    header /webui/ {
        X-Frame-Options SAMEORIGIN
        Content-Security-Policy "frame-ancestors 'none'" "frame-ancestors 'self'"
        defer
    }
"""
    return (s[:m[0].end()]+addition+s[m[0].end():]).encode()

def caddy_validate(data):
    # Stage candidate within the same running Caddy process environment;
    # do not print config or adapted JSON, which can contain private values.
    script='set -eu; p=$(mktemp /tmp/s3voice-caddy.XXXXXX); trap \'rm -f "$p"\' EXIT; cat > "$p"; caddy validate --config "$p" --adapter caddyfile >/dev/null 2>&1'
    ex(GATE,"sh","-c",script,data=data)

def caddy_signal_guard():
    version=ex(GATE,"caddy","version").decode(errors="replace")
    v=re.search(r"v(\d+)\.(\d+)\.(\d+)",version)
    need(v and tuple(map(int,v.groups()))>=(2,11,7),"CADDY_SIGNAL_VERSION_UNSUPPORTED")
    argv=ex(GATE,"cat","/proc/1/cmdline").decode(errors="replace").split("\0")
    need(Path(argv[0]).name=="caddy" and "run" in argv and "--resume" not in argv,"CADDY_PID1_NOT_FILE_RUN")
    need(CADDY_CONFIG in argv or "--config="+CADDY_CONFIG in argv,"CADDY_START_CONFIG_PATH_UNPROVEN")

def write_bound_file(path,data):
    # In-place update is necessary for Docker single-file bind mounts;
    # preserve inode and permission, retain exact backup on host.
    need(path.is_file() and not path.is_symlink(),"CADDY_BIND_FILE_CHANGED")
    with path.open("r+b") as f:
        f.seek(0);f.write(data);f.truncate();f.flush();os.fsync(f.fileno())
    need(regular(path)==data and get_container_file(GATE,CADDY_CONFIG)==data,"CADDY_BIND_WRITE_MISMATCH")

def replace_static(path,data):
    before=path.stat()
    need(stat.S_ISREG(before.st_mode) and not path.is_symlink(),"VOICE_STATIC_PATH_CHANGED")
    fd,temp=tempfile.mkstemp(prefix=".unified-voice-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.chown(temp,before.st_uid,before.st_gid)
        os.chmod(temp,stat.S_IMODE(before.st_mode))
        os.replace(temp,path)
    finally:
        if os.path.exists(temp): os.unlink(temp)

PROBE=r'''
import hashlib,http.client,json
host="s3-voice-webui-gateway"
paths=("/","/api/config","/webui/","/webui/app.js","/webui/app.css","/webui/audio-ui.mjs","/webui/api/session","/webui/ws")
out={}
for path in paths:
    conn=http.client.HTTPConnection(host,8080,timeout=8)
    headers={"Host":"webvoice.cncloudx.com","Accept-Encoding":"identity"}
    if path=="/webui/ws":
        headers.update({"Origin":"https://webvoice.cncloudx.com","Connection":"Upgrade","Upgrade":"websocket","Sec-WebSocket-Version":"13","Sec-WebSocket-Key":"MDEyMzQ1Njc4OWFiY2RlZg=="})
    try:
        conn.request("GET",path,headers=headers)
        r=conn.getresponse()
        data=r.read(2000000) if r.status!=101 else b""
        item={"status":r.status,"sha":hashlib.sha256(data).hexdigest()}
        for key in ("Content-Security-Policy","X-Frame-Options","Permissions-Policy"):
            item[key.lower()]=[v for k,v in r.getheaders() if k.lower()==key.lower()]
        out[path]=item
    finally:
        conn.close()
print(json.dumps(out))
'''
def probe():
    return json.loads(ex(AUTH,"python3","-B","-",data=PROBE.encode(),timeout=85))

def csp_directives(value):
    out={}
    for d in value.split(";"):
        p=d.strip().split()
        if p:
            need(p[0].lower() not in out,"DUPLICATE_CSP_DIRECTIVE")
            out[p[0].lower()]=p[1:]
    return out

def frame_and_mic_check(p):
    # Respect every parent policy, not just the first one.
    for raw in p["/"]["content-security-policy"]:
        d=csp_directives(raw)
        allowed=d.get("frame-src",d.get("child-src",d.get("default-src")))
        need(allowed is None or "'self'" in allowed or "https://"+CF_HOST in allowed,
             "PARENT_CSP_FORBIDS_SAME_ORIGIN_FRAME")
    for path in ("/","/webui/"):
        for raw in p[path]["permissions-policy"]:
            for value in raw.split(","):
                if re.match(r"^\s*microphone\s*=",value):
                    need(re.fullmatch(r'\s*microphone\s*=\s*\(\s*self\s*\)\s*',value) is not None,
                         "MICROPHONE_POLICY_NOT_PROVEN")

def get_frame_policy(p):
    child=p["/webui/"]
    need(len(child["content-security-policy"])==1 and len(child["x-frame-options"])==1,
         "VOICE_FRAME_HEADERS_NOT_UNIQUE")
    csp=child["content-security-policy"][0]
    d=csp_directives(csp)
    xfo=child["x-frame-options"][0].upper()
    if d.get("frame-ancestors")==["'none'"] and xfo=="DENY":
        return "DENY"
    if d.get("frame-ancestors")==["'self'"] and xfo=="SAMEORIGIN":
        return "SAMEORIGIN"
    raise Blocked("VOICE_FRAME_POLICY_UNRECOGNIZED")

def require_routes(p,root,voice,frame=None,baseline=None):
    need(p["/"]["status"]==200 and p["/"]["sha"]==root,"ROOT_FRONTEND_NOT_EXPECTED")
    need(p["/api/config"]["status"]==200,"OPENWEBUI_CONFIG_ROUTE_FAILED")
    for name,url in (("index.html","/webui/"),("app.js","/webui/app.js"),("app.css","/webui/app.css"),("audio-ui.mjs","/webui/audio-ui.mjs")):
        need(p[url]["status"]==200 and p[url]["sha"]==sha(voice[name]),"VOICE_ASSET_ROUTE_MISMATCH")
    need(p["/webui/api/session"]["status"]==200,"EXISTING_SESSION_ROUTE_FAILED")
    need(p["/webui/ws"]["status"]==403,"UNAUTHENTICATED_WS_NOT_DENIED_403")
    frame_and_mic_check(p)
    if frame:
        need(get_frame_policy(p)==frame,"VOICE_FRAME_POLICY_MISMATCH")
    if baseline:
        old=baseline["/webui/"]["content-security-policy"][0]
        expected=old.replace("frame-ancestors 'none'","frame-ancestors 'self'") if frame=="SAMEORIGIN" else old
        need(p["/webui/"]["content-security-policy"]==[expected],"VOICE_OTHER_CSP_CHANGED")
        for path in ("/","/webui/app.js","/webui/app.css","/webui/audio-ui.mjs","/webui/api/session","/webui/ws"):
            for h in ("content-security-policy","x-frame-options","permissions-policy"):
                need(p[path][h]==baseline[path][h],"NON_LANDING_SECURITY_HEADERS_CHANGED")

def retry_routes(root,voice,frame,baseline=None):
    for i in range(10):
        try:
            p=probe();require_routes(p,root,voice,frame,baseline)
            return
        except Blocked:
            if i==9: raise
            time.sleep(.6)

def old_voice():
    return {n:regular(WEB/n) for n in VOICE_BLOBS}

def assert_old_voice(voice):
    need(all(blob(voice[n])==v for n,v in VOICE_BLOBS.items()),"LIVE_STABLE_VOICE_FINGERPRINT_MISMATCH")

def validate_bundle(folder):
    m=json.loads(regular(folder/"source-manifest.json"))
    need(m.get("openwebui_commit")=="926f826eaef6179c092a936eede6c7363e425975","BUNDLE_UPSTREAM_MISMATCH")
    need(m.get("reasoning_candidate_not_included") is True,"BUNDLE_REASONING_SCOPE_MISMATCH")
    need(m.get("original_voice_blobs")==VOICE_BLOBS,"BUNDLE_STABLE_VOICE_MISMATCH")
    expected={}
    for line in regular(folder/"SHA256SUMS").decode().splitlines():
        pair=line.split("  ",1)
        need(len(pair)==2 and re.fullmatch("[a-f0-9]{64}",pair[0]) is not None,"BUNDLE_CHECKSUM_FORMAT")
        path=Path(pair[1])
        need(not path.is_absolute() and ".." not in path.parts and path.parts[0] in ("build","voice"),"BUNDLE_CHECKSUM_PATH")
        need(pair[1] not in expected,"BUNDLE_DUPLICATE_CHECKSUM")
        expected[pair[1]]=pair[0]
    found={str(f.relative_to(folder)) for base in ("build","voice") for f in (folder/base).rglob("*") if f.is_file()}
    need(found==set(expected),"BUNDLE_FILE_SET_MISMATCH")
    need(all(file_sha(folder/k)==v for k,v in expected.items()),"BUNDLE_CHECKSUM_MISMATCH")
    need((folder/"build/_app/immutable").is_dir() and "build/index.html" in expected,"BUNDLE_FRONTEND_MISSING")
    voice={n:regular(folder/"voice"/n) for n in VOICE_BLOBS}
    need(all(blob(voice[n])==m["candidate_blobs"]["voice/"+n] for n in VOICE_BLOBS),"BUNDLE_VOICE_BLOB_MISMATCH")
    need(all(blob(voice[n])==VOICE_BLOBS[n] for n in ("app.css","audio-ui.mjs")),"BUNDLE_AUDIO_OR_CSS_CHANGED")
    return voice,expected

def obtain(folder):
    archive=folder/"unified-frontend.tar.gz"
    cmd(["curl","-fsSL","--retry","3","--connect-timeout","15","--max-time","600",URL,"-o",str(archive)],timeout=650)
    need(file_sha(archive)==ARCHIVE_SHA,"RELEASE_ARCHIVE_SHA256_MISMATCH")
    payload=folder/"payload";payload.mkdir()
    with tarfile.open(archive,"r:gz") as tar:
        members=tar.getmembers()
        need(len(members)<40000 and sum(m.size for m in members)<4*1024**3,"ARCHIVE_SIZE_LIMIT")
        for m in members:
            p=Path(m.name)
            need(not p.is_absolute() and ".." not in p.parts and not (m.issym() or m.islnk()) and (m.isdir() or m.isfile()),"UNSAFE_ARCHIVE_MEMBER")
            need(p.parts and p.parts[0] in ("build","voice","source-manifest.json","SHA256SUMS"),"ARCHIVE_PATH_SCOPE")
        tar.extractall(payload,filter="data")
    voice,checks=validate_bundle(payload)
    emit("PINNED_RELEASE_AND_FILES_PASS")
    return payload,voice,checks

def save(folder,meta):
    data=json.dumps(meta,sort_keys=True).encode()
    tmp=folder/".state.tmp"
    with tmp.open("wb") as f:
        f.write(data);f.flush();os.fsync(f.fileno())
    os.chmod(tmp,0o600);os.replace(tmp,folder/"state.json")

def private_write(path,data):
    with path.open("xb") as f:
        f.write(data);f.flush();os.fsync(f.fileno())
    os.chmod(path,0o600)

def stage_build(payload,new_path,checks):
    dock("cp",str(payload/"build"),OW+":"+new_path,timeout=600)
    verify=r'''
import sys,json,hashlib,pathlib
root=pathlib.Path(sys.argv[1]); expected=json.load(sys.stdin)
found={str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}
assert found==set(expected)
for k,v in expected.items():
    h=hashlib.sha256()
    with (root/k).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    assert h.hexdigest()==v
'''
    ex(OW,"python3","-B","-c",verify,new_path,data=json.dumps({k[6:]:v for k,v in checks.items() if k.startswith("build/")}).encode(),timeout=300)
    emit("STAGED_FRONTEND_CONTENT_PASS")

def switch_build(meta):
    ex(OW,"sh","-eu","-c",'test -d "$1"; test -d "$2"; test ! -e "$3"; mv "$1" "$3"; if ! mv "$2" "$1"; then mv "$3" "$1"; exit 1; fi',"sh",BUILD,meta["staged"],meta["old_build"])
    need(get_index()==meta["new_root"],"FRONTEND_SWITCH_HASH_MISMATCH")

def read_backups(folder,meta):
    old={n:regular(folder/("old-"+n)) for n in CHANGED}
    new={n:regular(folder/("new-"+n)) for n in CHANGED}
    for n in CHANGED:
        need(sha(old[n])==meta["old_voice"][n] and sha(new[n])==meta["new_voice"][n],"BACKUP_VOICE_HASH_MISMATCH")
    return old,new

def rollback(folder,meta):
    assert_ids(meta["identities"])
    old,new=read_backups(folder,meta)
    current=old_voice()
    need(all(current[n] in (old[n],new[n]) for n in CHANGED),"ROLLBACK_REFUSES_UNKNOWN_VOICE_BYTES")
    need(all(blob(current[n])==VOICE_BLOBS[n] for n in ("app.css","audio-ui.mjs")),"ROLLBACK_PROTECTED_AUDIO_CHANGED")
    current_root=get_index()
    need(current_root in (meta["old_root"],meta["new_root"]),"ROLLBACK_REFUSES_UNKNOWN_FRONTEND")
    if current_root==meta["new_root"]:
        need(get_index(meta["old_build"])==meta["old_root"],"ROLLBACK_ORIGINAL_BUILD_MISSING")
        failed=meta["staged"]+"-removed"
        ex(OW,"sh","-eu","-c",'test ! -e "$3"; mv "$1" "$3"; if ! mv "$2" "$1"; then mv "$3" "$1"; exit 1; fi',"sh",BUILD,meta["old_build"],failed)
    for n in CHANGED:
        if current[n]!=old[n]: replace_static(WEB/n,old[n])
    if meta["caddy_changed"]:
        path=Path(meta["caddy_path"])
        before=regular(folder/"old-Caddyfile");after=regular(folder/"new-Caddyfile")
        need(sha(before)==meta["old_caddy"] and sha(after)==meta["new_caddy"],"ROLLBACK_CADDY_BACKUP_HASH_MISMATCH")
        need(regular(path) in (before,after),"ROLLBACK_REFUSES_UNKNOWN_CADDY_BYTES")
        if regular(path)!=before:
            write_bound_file(path,before)
            dock("kill","--signal=USR1",GATE)
    restored=old_voice()
    assert_old_voice(restored)
    retry_routes(meta["old_root"],restored,meta["old_frame"])
    assert_ids(meta["identities"])
    meta["state"]="rolled_back";save(folder,meta)
    emit("ROLLBACK_ORIGINAL_FRONTEND_AND_HEADERS_PASS")

def publish():
    docs=identity()
    ident=ids(docs)
    need(docs[OW]["Config"]["Image"]=="ghcr.io/open-webui/open-webui:v0.13.5","OPENWEBUI_IMAGE_NOT_PINNED_V0135")
    need(not docs[OW]["HostConfig"].get("ReadonlyRootfs"),"OPENWEBUI_ROOT_READONLY")
    need(not any(BUILD==m["Destination"].rstrip("/") or BUILD.startswith(m["Destination"].rstrip("/")+"/") for m in docs[OW]["Mounts"]),"OPENWEBUI_BUILD_MOUNT_UNSUPPORTED")
    check=r'''import os,json,pathlib
p=pathlib.Path("/app/build")
assert p.is_dir() and not p.is_symlink()
assert os.environ.get("FRONTEND_BUILD_DIR","/app/build")=="/app/build"
assert json.load(open("/app/package.json"))["version"]=="0.13.5"'''
    ex(OW,"python3","-B","-c",check)
    need(any(m.get("Source")==str(ROOT/"src") and m.get("Destination")=="/project" and not m.get("RW",True) for m in docs[AUTH]["Mounts"]),"AUTH_SOURCE_READONLY_MOUNT_MISMATCH")
    need(not docs[GATE]["HostConfig"].get("PortBindings"),"UNEXPECTED_GATEWAY_HOST_EXPOSURE")
    voice=old_voice();assert_old_voice(voice)
    baseline=probe();root=get_index()
    frame=get_frame_policy(baseline);require_routes(baseline,root,voice,frame)
    # No broad Caddyfile rewrite. Only the exact landing response header
    # directive; actual Caddy source and response must match live probes.
    cpath=None;before=after=None
    if frame=="DENY":
        caddy_signal_guard();cpath=config_path(docs[GATE])
        before=regular(cpath);after=patch_caddy(before)
        caddy_validate(before);caddy_validate(after)
    emit("LIVE_PINNED_BASELINE_AND_CADDY_CANDIDATE_PASS")
    need(shutil.disk_usage(PRIVATE).free>=3*1024**3,"INSUFFICIENT_DISK_3GIB")
    name=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder=BACKUPS/("unified-ui-"+name);folder.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="s3voice-unified-",dir=PRIVATE) as td:
        payload,newvoice,checks=obtain(Path(td))
        meta={"state":"prepared","identities":ident,"old_root":root,"new_root":checks["build/index.html"],
              "old_voice":{n:sha(voice[n]) for n in CHANGED},
              "new_voice":{n:sha(newvoice[n]) for n in CHANGED},
              "old_frame":frame,"caddy_changed":cpath is not None,
              "staged":"/app/.s3voice-new-"+name,"old_build":"/app/.s3voice-old-"+name}
        for n in CHANGED:
            private_write(folder/("old-"+n),voice[n]);private_write(folder/("new-"+n),newvoice[n])
        if cpath:
            meta.update({"caddy_path":str(cpath),"old_caddy":sha(before),"new_caddy":sha(after)})
            private_write(folder/"old-Caddyfile",before);private_write(folder/"new-Caddyfile",after)
        # Keep an independent copy of the complete former frontend on host,
        # plus the original directory in the current container during swap.
        dock("cp",OW+":"+BUILD,str(folder/"original-build"),timeout=600)
        need(file_sha(folder/"original-build/index.html")==root,"HOST_BACKUP_FRONTEND_HASH_MISMATCH")
        save(folder,meta)
        emit("ORIGINAL_FRONTEND_AND_VOICE_BACKUP_PASS")
        stage_build(payload,meta["staged"],checks)
        assert_ids(ident)
        need(old_voice()==voice and get_index()==root,"BASELINE_CHANGED_DURING_STAGING")
        if cpath: need(regular(cpath)==before,"GATEWAY_CHANGED_DURING_STAGING")
        meta["state"]="publishing";save(folder,meta)
        try:
            for n in CHANGED: replace_static(WEB/n,newvoice[n])
            if cpath:
                write_bound_file(cpath,after)
                dock("kill","--signal=USR1",GATE)
            retry_routes(root,newvoice,"SAMEORIGIN",baseline)
            switch_build(meta)
            retry_routes(meta["new_root"],newvoice,"SAMEORIGIN",baseline)
            assert_ids(ident)
            meta["state"]="published";save(folder,meta)
        except BaseException:
            rollback(folder,meta)
            raise
        emit("PRODUCTION_UI_AND_LOCAL_GATEWAY_RELEASE_PASS")
        emit("EXISTING_CONTAINERS_NO_RESTART_PASS")
        emit("MODEL_DATABASE_AUDIO_AUTH_UNCHANGED")
        print("BROWSER_TEST_URL=https://"+CF_HOST+"/",flush=True)

def self_test():
    base=b'{\n    admin off\n}\n:8080 {\n    # s3-voice-webui-auth:19011\n    # /webui/ws\n    respond "test"\n}\n'
    changed=patch_caddy(base)
    assert b'header /webui/ {' in changed and b'frame-ancestors \'self\'' in changed
    assert changed.count(b'S3VOICE_UNIFIED_FRAME_ONLY')==1
    try: patch_caddy(changed)
    except Blocked: pass
    else: raise AssertionError("duplicate patch not rejected")
    assert csp_directives("default-src 'none'; frame-ancestors 'self'")["frame-ancestors"]==["'self'"]
    p={"/":{"content-security-policy":["default-src 'none'; frame-src 'self'"],"permissions-policy":[]},"/webui/":{"content-security-policy":["default-src 'none'; frame-ancestors 'none'"],"x-frame-options":["DENY"],"permissions-policy":[]}}
    frame_and_mic_check(p);assert get_frame_policy(p)=="DENY"
    p["/"]["content-security-policy"]=["default-src 'none'"]
    try: frame_and_mic_check(p)
    except Blocked: pass
    else: raise AssertionError("parent refusal")
    emit("PUBLISH_GUARDS_SELF_TEST_PASS")

def main():
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--publish",action="store_true")
    modes.add_argument("--rollback",action="store_true")
    modes.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    if args.self_test: self_test();return
    need(os.geteuid()==0,"ROOT_REQUIRED")
    for p in (ROOT,WEB,PRIVATE):
        need(p.is_dir() and not p.is_symlink(),"EXPECTED_EXISTING_PRIVATE_PATH")
    BACKUPS.mkdir(mode=0o700,exist_ok=True)
    need(BACKUPS.is_dir() and not BACKUPS.is_symlink(),"BACKUP_PATH_INVALID")
    lock=PRIVATE/"unified-ui-release.lock"
    need(not lock.is_symlink(),"LOCK_SYMLINK")
    with lock.open("a+b") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.publish:
            publish()
        else:
            candidates=sorted(BACKUPS.glob("unified-ui-*/state.json"),reverse=True)
            for state in candidates:
                meta=json.loads(regular(state))
                if meta.get("state") in ("published","publishing"):
                    rollback(state.parent,meta);break
            else: raise Blocked("NO_ACTIVE_UNIFIED_RELEASE")

if __name__=="__main__":
    try:
        main()
    except Blocked as exc:
        emit("BLOCKED_"+str(exc));sys.exit(2)
    except (Exception,KeyboardInterrupt):
        # Avoid printing private paths, response bodies or environment values.
        emit("BLOCKED_RUNTIME_OR_INTERRUPTED");sys.exit(2)
