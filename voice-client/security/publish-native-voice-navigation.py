#!/usr/bin/env python3
"""Publish only the CI-verified native Voice button chunk. Reuse existing
unified publisher's private backup, route smoke and container identity checks.
No frontend rebuild, no backend restart, no credential output.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import runpy
import sys
from datetime import datetime, timezone

m=runpy.run_path(str(Path(__file__).with_name("publish-unified-webui.py")))
need=m["need"]
say=lambda v: print("P3_NATIVE_NAV_"+v,flush=True)
CHUNK="_app/immutable/chunks/BJqvur85.js"
OLD_SHA256="0c9a3ecd7b96dd67f994965eaccd16809f9f350389dd5a302e3d1ab1fb44328c"
NEW_SHA256="3137661e34d24c0bda38d0ab6abd281e1fd2210b928963c91d7814acd25e841e"
EDITS=((366043,366058),(365935,365950))
OLD_CALL='$n.set("voice")'
NEW_CALL='window.location.assign("/webui/")'
TARGET=m["BUILD"]+"/"+CHUNK

def patch(raw):
    # Acorn offsets are UTF-16 code units, not Python Unicode indices.
    need(m["sha"](raw)==OLD_SHA256,"ORIGINAL_CHUNK_HASH_MISMATCH")
    b=raw.decode("utf8").encode("utf-16-le")
    for start,end in EDITS:
        need(b[start*2:end*2]==OLD_CALL.encode("utf-16-le"),"CALL_ANCHOR_MISMATCH")
        b=b[:start*2]+NEW_CALL.encode("utf-16-le")+b[end*2:]
    result=b.decode("utf-16-le").encode("utf8")
    need(m["sha"](result)==NEW_SHA256,"CANDIDATE_HASH_MISMATCH")
    return result

def read():
    return m["get_container_file"](m["OW"],TARGET)

def write(data):
    # Same directory atomic replacement; preserve existing mode/owner.
    code=r'''import os,sys,pathlib,stat,tempfile
p=pathlib.Path(sys.argv[1])
assert p.is_file() and p.resolve()==p
st=p.stat()
assert stat.S_ISREG(st.st_mode)
fd,tmp=tempfile.mkstemp(prefix=".native-voice-",dir=p.parent)
try:
    with os.fdopen(fd,"wb") as f:
        f.write(sys.stdin.buffer.read());f.flush();os.fsync(f.fileno())
    os.chown(tmp,st.st_uid,st.st_gid);os.chmod(tmp,stat.S_IMODE(st.st_mode))
    os.replace(tmp,p)
finally:
    if os.path.exists(tmp): os.unlink(tmp)
'''
    m["ex"](m["OW"],"python3","-B","-c",code,TARGET,data=data)
    need(read()==data,"LIVE_CHUNK_VERIFY")

def http_hash(expected):
    # Probe only the same internal gateway and static file. No session, API,
    # public credentials or response content leave the container.
    code=r'''import hashlib,http.client,sys
c=http.client.HTTPConnection("s3-voice-webui-gateway",8080,timeout=10)
try:
    c.request("GET",sys.argv[1],headers={"Host":"webvoice.cncloudx.com","Accept-Encoding":"identity","Cache-Control":"no-cache"})
    r=c.getresponse()
    assert r.status==200
    data=r.read(4000001)
    assert len(data)<=4000000 and hashlib.sha256(data).hexdigest()==sys.argv[2]
finally:
    c.close()
'''
    m["ex"](m["AUTH"],"python3","-B","-c",code,"/"+CHUNK,expected)

def smoke(root,voice,baseline,ident,expected):
    m["retry_routes"](root,voice,"SAMEORIGIN",baseline)
    http_hash(expected)
    m["assert_ids"](ident)
    need(m["old_voice"]()==voice,"VOICE_FILES_CHANGED")

def restore(folder,meta,ident,voice,baseline,root):
    old=m["regular"](folder/"original.js")
    need(m["sha"](old)==OLD_SHA256 and meta["old"]==OLD_SHA256 and meta["new"]==NEW_SHA256,"BACKUP_MISMATCH")
    need(m["sha"](read()) in (OLD_SHA256,NEW_SHA256),"ROLLBACK_UNKNOWN_CHUNK")
    if read()!=old: write(old)
    smoke(root,voice,baseline,ident,OLD_SHA256)
    meta["state"]="rolled_back";m["save"](folder,meta)
    say("ROLLBACK_PASS")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("publish","rollback","verify-candidate"))
    p.add_argument("--baseline",type=Path)
    p.add_argument("--candidate",type=Path)
    a=p.parse_args()
    if a.mode=="verify-candidate":
        need(a.baseline and a.candidate,"TEST_FILES_REQUIRED")
        need(patch(a.baseline.read_bytes())==a.candidate.read_bytes(),"CI_CANDIDATE_MISMATCH")
        say("PUBLISHER_REPRODUCES_SCANNED_CHUNK_PASS");return
    os.umask(0o077)
    need(os.geteuid()==0,"ROOT_REQUIRED")
    for path in (m["PRIVATE"],m["BACKUPS"]):
        need(path.is_dir() and not path.is_symlink() and path.stat().st_uid==0 and not path.stat().st_mode&0o077,"PRIVATE_PATH")
    lock=m["PRIVATE"]/"unified-ui-release.lock"
    need(not lock.is_symlink(),"LOCK_SYMLINK")
    with lock.open("a+b") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        docs=m["identity"]();ident=m["ids"](docs)
        need(not docs[m["OW"]]["HostConfig"].get("ReadonlyRootfs"),"READ_ONLY_FRONTEND")
        root=m["get_index"]();voice=m["old_voice"]();baseline=m["probe"]()
        m["require_routes"](baseline,root,voice,"SAMEORIGIN")
        if a.mode=="rollback":
            for s in sorted(m["BACKUPS"].glob("native-voice-nav-*/state.json"),reverse=True):
                meta=json.loads(m["regular"](s))
                if meta.get("state") in ("publishing","published"):
                    restore(s.parent,meta,ident,voice,baseline,root);return
            need(False,"NO_NATIVE_NAV_BACKUP")
        old=read();new=patch(old)
        http_hash(OLD_SHA256)
        # Exact bytes already scanned in CI; publisher reproduces its hash.
        m["assert_ids"](ident)
        folder=m["BACKUPS"]/("native-voice-nav-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        folder.mkdir(mode=0o700)
        m["private_write"](folder/"original.js",old)
        meta={"state":"publishing","old":OLD_SHA256,"new":NEW_SHA256}
        m["save"](folder,meta)
        say("BACKUP_PASS")
        try:
            need(read()==old,"BASELINE_CHANGED")
            write(new)
            smoke(root,voice,baseline,ident,NEW_SHA256)
            meta["state"]="published";m["save"](folder,meta)
        except BaseException:
            try: restore(folder,meta,ident,voice,baseline,root)
            except BaseException: say("ROLLBACK_INCOMPLETE")
            raise
        say("PRODUCTION_CHUNK_PASS")
        say("VOICE_LOGIN_BACKEND_AND_CONTAINERS_UNCHANGED_PASS")
        say("BROWSER_FRESH_LOAD_ACCEPTANCE_PENDING")

if __name__=="__main__":
    try: main()
    except (Exception,KeyboardInterrupt):
        exc=sys.exc_info()[1]
        label=str(exc) if isinstance(exc,m["Blocked"]) and str(exc).replace("_","").isalnum() and str(exc).isupper() and len(str(exc))<=80 else "RUNTIME_OR_GATE_FAILURE"
        say("BLOCKED_"+label)
        sys.exit(2)
