#!/usr/bin/env python3
"""Private backup and atomic one-file publication using the existing publisher.
Never change microphone permission, backend configuration or container state.
"""
import argparse
from datetime import datetime,timezone
import fcntl
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import sys

HERE=Path(__file__).resolve().parent
m=runpy.run_path(str(HERE/"publish-unified-webui.py"))
g=runpy.run_path(str(HERE/"prepare-mic-recovery.py"))
need=m["need"]
NAME="audio-ui.mjs"
TARGET=m["WEB"]/NAME
say=lambda s: print("P3_MIC_"+s,flush=True)

def check_routes(root,voice,baseline,ids):
    m["retry_routes"](root,voice,"SAMEORIGIN",baseline)
    m["assert_ids"](ids)
    need(m["old_voice"]()==voice,"LIVE_VOICE_FILES_MISMATCH")

def restore(folder,meta,root,voice,baseline,ids,old,new):
    saved=m["regular"](folder/"original.mjs")
    need(saved==old and meta["old"]==m["sha"](old) and meta["new"]==m["sha"](new),"BACKUP_MISMATCH")
    need(m["regular"](TARGET) in (old,new),"ROLLBACK_UNKNOWN_FILE")
    if m["regular"](TARGET)!=old: m["replace_static"](TARGET,old)
    check_routes(root,{**voice,NAME:old},baseline,ids)
    meta["state"]="rolled_back";m["save"](folder,meta)
    say("ROLLBACK_PASS")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("publish","rollback"))
    group=p.add_mutually_exclusive_group()
    group.add_argument("--recorder",action="store_true",help="publish or roll back pinned Recorder candidate")
    group.add_argument("--wake-lock",action="store_true",help="publish or roll back native foreground screen wake lock")
    group.add_argument("--native-lifecycle",action="store_true",help="publish or roll back native Recorder microphone lifecycle")
    group.add_argument("--reply-guard",action="store_true",help="publish or roll back reply deadline on confirmed wake-lock baseline")
    a=p.parse_args()
    os.umask(0o077)
    need(os.geteuid()==0,"ROOT_REQUIRED")
    for path in (m["PRIVATE"],m["BACKUPS"]):
        need(path.is_dir() and not path.is_symlink() and path.stat().st_uid==0 and not path.stat().st_mode&0o077,"PRIVATE_PATH")
    global say
    if a.reply_guard:
        guard=runpy.run_path(str(HERE/"prepare-reply-guard.py"))
        before,after=guard["candidates"](HERE.parent.parent)["wake-lock"]
        old,new=before.encode(),after.encode()
        prefix="voice-reply-guard-"
        say=lambda s: print("P34_REPLY_GUARD_"+s,flush=True)
    elif a.native_lifecycle:
        recorder=runpy.run_path(str(HERE/"prepare-recorder-candidate.py"))
        old=recorder["wake_lock_candidate"]().encode()
        new=recorder["lifecycle_candidate"]().encode()
        prefix="voice-native-lifecycle-"
        say=lambda s: print("P4_NATIVE_LIFECYCLE_"+s,flush=True)
    elif a.wake_lock:
        recorder=runpy.run_path(str(HERE/"prepare-recorder-candidate.py"))
        old=recorder["candidate"]().encode()
        new=recorder["wake_lock_candidate"]().encode()
        prefix="voice-wake-lock-"
        say=lambda s: print("P4_WAKE_LOCK_"+s,flush=True)
    elif a.recorder:
        recorder=runpy.run_path(str(HERE/"prepare-recorder-candidate.py"))
        old=recorder["previous"]().encode()
        new=recorder["candidate"]().encode()
        prefix="mic-recorder-"
    else:
        old=g["patch"](g["baseline"]()).encode()
        new=g["patch_clock"](old.decode()).encode()
        prefix="mic-clock-recovery-"
    need(old!=new,"EMPTY_PATCH")
    lock=m["PRIVATE"]/"unified-ui-release.lock"
    need(not lock.is_symlink(),"LOCK_SYMLINK")
    with lock.open("a+b") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ids=m["ids"](m["identity"]())
        root=m["get_index"]();voice=m["old_voice"]();baseline=m["probe"]()
        m["require_routes"](baseline,root,voice,"SAMEORIGIN")
        if a.mode=="rollback":
            for state in sorted(m["BACKUPS"].glob(prefix+"*/state.json"),reverse=True):
                meta=json.loads(m["regular"](state))
                if meta.get("state") in ("publishing","published"):
                    restore(state.parent,meta,root,voice,baseline,ids,old,new)
                    return
            need(False,"NO_MIC_BACKUP")
        need(voice[NAME]==old,"ORIGINAL_MIC_BASELINE_MISMATCH")
        with tempfile.TemporaryDirectory(prefix="s3voice-mic-") as td:
            (Path(td)/NAME).write_bytes(new)
            r=subprocess.run(["bash",str(HERE/"gdgs-scan.sh"),"--directory",td],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=120)
            need(r.returncode==0 and b"GDGS_GITLEAKS_CANDIDATE_PASS" in r.stdout,"CANDIDATE_SECURITY_GATE")
        say("CANDIDATE_SECURITY_PASS")
        m["assert_ids"](ids)
        folder=m["BACKUPS"]/(prefix+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        folder.mkdir(mode=0o700)
        m["private_write"](folder/"original.mjs",old)
        meta={"state":"publishing","old":m["sha"](old),"new":m["sha"](new)}
        m["save"](folder,meta)
        say("BACKUP_PASS")
        try:
            need(m["old_voice"]()==voice,"BASELINE_CHANGED")
            m["replace_static"](TARGET,new)
            check_routes(root,{**voice,NAME:new},baseline,ids)
            meta["state"]="published";m["save"](folder,meta)
        except BaseException:
            try: restore(folder,meta,root,voice,baseline,ids,old,new)
            except BaseException: say("ROLLBACK_INCOMPLETE")
            raise
        say("ONE_FILE_PRODUCTION_PASS")
        say("CONTAINERS_AND_OTHER_VOICE_FILES_UNCHANGED_PASS")
        say("REAL_REPLY_TIMEOUT_ACCEPTANCE_PENDING" if a.reply_guard else "REAL_IOS_FOREGROUND_ACCEPTANCE_PENDING" if a.native_lifecycle else "REAL_SCREEN_ACCEPTANCE_PENDING" if a.wake_lock else "REAL_MIC_ACCEPTANCE_PENDING")

if __name__=="__main__":
    try: main()
    except (Exception,KeyboardInterrupt):
        exc=sys.exc_info()[1]
        label=str(exc) if isinstance(exc,m["Blocked"]) and str(exc).replace("_","").isalnum() and str(exc).isupper() and len(str(exc))<=80 else "RUNTIME_OR_GATE_FAILURE"
        say("BLOCKED_"+label)
        sys.exit(2)
