#!/usr/bin/env python3
"""Guarded P4 search release. Reuse the existing pinned-source publisher.

Only the shared XiaoZhi container is restarted, with explicit operator approval.
No other container, browser file, authentication policy or global intent change.
DDGS is installed in its own venv; the service interpreter is never upgraded.
"""
import argparse
import fcntl
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone

HERE=Path(__file__).resolve().parent
p=runpy.run_path(str(HERE/"publish-minimal-reasoning.py"))
s=runpy.run_path(str(HERE/"prepare-search-candidate.py"))
m,g=p["m"],p["g"]
need=m["need"]
ROOT=p["SERVER_ROOT"]
AI=m["AI"]
dock,ex=m["dock"],m["ex"]
VENV=ROOT+"/data/.s3voice-web-search-venv"
ADAPTER=s["ADAPTER"]
PATHS={"connection":s["CONNECTION"],"hello":s["HELLO"],"adapter":ADAPTER}
say=lambda text: print("P4_SEARCH_"+text,flush=True)

# Captured inside the host only. Never emit container command output, errors,
# private YAML, search responses, model configuration or credentials.
CONFIG_PATCH=r'''
import sys,yaml
from pathlib import Path
raw=sys.stdin.buffer.read()
custom=yaml.safe_load(raw)
base=yaml.safe_load(Path("config.yaml").read_bytes())
from config.config_loader import merge_configs
effective=merge_configs(base,custom)
assert isinstance(custom,dict)
assert effective["selected_module"]["Intent"]=="nointent"
assert effective["Intent"]["nointent"]["type"]=="nointent"
assert not effective.get("read_config_from_api") and not (custom.get("manager-api") or {}).get("url")
assert "s3voice_web_search" not in effective
mode=effective["selected_module"]["LLM"]
assert "low" in effective["LLM"][mode]["web_reasoning_modes"]
updated=dict(custom,s3voice_web_search={"enabled":True})
encoded=yaml.safe_dump(updated,allow_unicode=True,sort_keys=False).encode()
assert merge_configs(base,yaml.safe_load(encoded))==dict(effective,s3voice_web_search={"enabled":True})
sys.stdout.buffer.write(encoded)
'''

def config_path(docs):
    mounts=[x for x in docs[AI]["Mounts"] if x.get("Type")=="bind"
            and x.get("Destination")==ROOT+"/data" and x.get("RW")]
    need(len(mounts)==1,"DATA_BIND_SCOPE")
    parent=Path(mounts[0]["Source"])
    need(parent.is_absolute() and parent.is_dir() and not parent.is_symlink(),"DATA_BIND_PATH")
    path=parent/".config.yaml"
    need(m["regular"](path)==p["ai_read"](ROOT+"/data/.config.yaml"),"CONFIG_BIND_MISMATCH")
    return path

def adapter_exists():
    raw=ex(AI,"python3","-B","-c","from pathlib import Path;print(int(Path("+repr(ROOT+"/"+ADAPTER)+").exists() or Path("+repr(ROOT+"/"+ADAPTER)+").is_symlink()))")
    need(raw.strip() in (b"0",b"1"),"ADAPTER_PATH_PROBE")
    return raw.strip()==b"1"

def put_adapter(data):
    need(not adapter_exists() and len(data)<=200000,"ADAPTER_PATH_EXISTS")
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode="w") as tar:
        info=tarfile.TarInfo(Path(ADAPTER).name)
        info.mode=0o600;info.uid=0;info.gid=0;info.size=len(data)
        tar.addfile(info,io.BytesIO(data))
    dock("cp","-a","-",AI+":"+str(Path(ROOT+"/"+ADAPTER).parent),data=buf.getvalue(),timeout=15)
    need(p["ai_read"](ROOT+"/"+ADAPTER)==data,"ADAPTER_COPY_MISMATCH")

def remove_adapter(expected):
    if adapter_exists():
        need(p["ai_read"](ROOT+"/"+ADAPTER)==expected,"UNKNOWN_ADAPTER_BYTES")
        ex(AI,"rm","--",ROOT+"/"+ADAPTER)
    need(not adapter_exists(),"ADAPTER_REMOVAL_FAILED")

def scan(candidate):
    with tempfile.TemporaryDirectory(prefix="s3voice-search-scan-",dir=m["PRIVATE"]) as td:
        for name,data in candidate.items():
            (Path(td)/(name+".py")).write_bytes(data)
        result=subprocess.run(["bash",str(HERE/"gdgs-scan.sh"),"--directory",td],
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180)
        need(result.returncode==0 and b"GDGS_GITLEAKS_CANDIDATE_PASS" in result.stdout,"CANDIDATE_SECURITY_GATE")

def installed_probe():
    # No user query; the exact same worker used by production. All network
    # output stays inside the private parent process and is discarded.
    import ast
    tree=ast.parse(s["ADAPTER_SOURCE"])
    worker=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
                and any(isinstance(t,ast.Name) and t.id=="WORKER" for t in n.targets))
    code=r'''
import json,os,subprocess,tempfile,sys
from urllib.parse import urlsplit
with tempfile.TemporaryDirectory(prefix="s3voice-ddgs-") as home:
    proc=subprocess.run([sys.argv[1],"-I","-B","-c",sys.stdin.read()],
        input=b"Python 3.13 release notes",stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        env={"PATH":"/usr/bin:/bin","HOME":home,"LANG":"C.UTF-8"},
        cwd=home,timeout=12,check=True)
    assert len(proc.stdout)<=32768
    rows=json.loads(proc.stdout)
    assert any(isinstance(row,dict) and urlsplit(row.get("href","")).scheme in ("https","http")
               and row.get("body") for row in rows)
print("PASS")
'''
    need(ex(AI,"python3","-I","-B","-c",code,VENV+"/bin/python",data=worker.encode(),timeout=25).strip()==b"PASS","ISOLATED_SEARCH_PROBE")

def prepare_venv():
    # No application environment variables inherited by pip or DDGS.
    # Dedicated path: refuse pre-existing files or symlinks.
    code=r'''
import os,sys,subprocess,tempfile
from pathlib import Path
path=Path(sys.argv[1])
assert path.is_absolute() and not path.exists() and not path.is_symlink()
os.umask(0o077)
with tempfile.TemporaryDirectory(prefix="s3voice-pip-") as home:
    env={"PATH":"/usr/bin:/bin","HOME":home,"LANG":"C.UTF-8"}
    def run(args,timeout):
        subprocess.run(args,env=env,cwd=home,stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=timeout,check=True)
    run([sys.executable,"-I","-B","-m","venv",str(path)],60)
    py=str(path/"bin/python")
    run([py,"-I","-B","-m","pip","--isolated","--disable-pip-version-check","install",
         "--no-cache-dir","--only-binary=:all:","--index-url","https://pypi.org/simple","ddgs==9.14.4"],180)
    run([py,"-I","-B","-m","pip","--isolated","check"],30)
    run([py,"-I","-B","-c",'from importlib.metadata import version;from importlib.util import find_spec;assert version("ddgs")=="9.14.4" and find_spec("libp2p") is None;from ddgs import DDGS'],20)
print("PASS")
'''
    need(ex(AI,"python3","-I","-B","-c",code,VENV,timeout=310).strip()==b"PASS","ISOLATED_DEPENDENCY_INSTALL")

def same_others(ids):
    now=m["ids"](m["identity"]())
    need(set(now)==set(ids) and all(now[k][0]==v[0] for k,v in ids.items()),"CONTAINER_REPLACED")
    need(all(now[k]==v for k,v in ids.items() if k!=AI),"OTHER_CONTAINER_CHANGED")

def live_routes(meta,voice):
    m["retry_routes"](meta["root"],voice,"SAMEORIGIN",meta["baseline"])
    same_others(meta["ident"])
    need(m["old_voice"]()==voice,"VOICE_FILES_CHANGED")

def restore(folder,meta,config,voice):
    old=p["read_backups"](folder,meta,"old")
    new=p["read_backups"](folder,meta,"new")
    need(m["regular"](config) in (old["config"],new["config"]),"ROLLBACK_UNKNOWN_CONFIG")
    for name in ("connection","hello"):
        loc=ROOT+"/"+PATHS[name]
        need(p["ai_read"](loc) in (old[name],new[name]),"ROLLBACK_UNKNOWN_SOURCE")
        p["ai_write"](loc,old[name])
    p["host_write"](config,old["config"],0o600)
    # Restored source does not import the adapter. Start/restart only AI,
    # then remove the inert file. This also works when AI failed to start.
    dock("restart","--time","10",AI,timeout=60)
    p["ready"]()
    remove_adapter(new["adapter"])
    live_routes(meta,voice)
    meta["state"]="rolled_back";m["save"](folder,meta)
    say("ROLLBACK_PASS")

def publish():
    docs=m["identity"]();ids=m["ids"](docs)
    need(not docs[AI]["HostConfig"].get("ReadonlyRootfs"),"SERVER_READ_ONLY")
    need(docs[AI]["Config"].get("User","") in ("","root","0","0:0","root:root"),"SERVER_USER_UNSUPPORTED")
    config=config_path(docs)
    oldsource=g["patch_server"](g["read_official"]())
    for path,expected in oldsource.items():
        need(p["ai_read"](ROOT+"/"+path)==expected.encode(),"LIVE_SOURCE_BASELINE")
    need(not adapter_exists(),"ADAPTER_ALREADY_PRESENT")
    voice=m["old_voice"]()
    rec=runpy.run_path(str(HERE/"prepare-recorder-candidate.py"))
    need(voice["audio-ui.mjs"]==rec["wake_lock_candidate"]().encode(),"WAKE_LOCK_BASELINE")
    root=m["get_index"]();baseline=m["probe"]()
    m["require_routes"](baseline,root,voice,"SAMEORIGIN")
    old={name:oldsource[PATHS[name]].encode() for name in ("connection","hello")}
    old["adapter"]=None;old["config"]=m["regular"](config)
    cand=s["patch_search"](oldsource)
    new={name:cand[path].encode() for name,path in PATHS.items()}
    scan(new);say("CANDIDATE_SECURITY_PASS")
    new["config"]=ex(AI,"python3","-B","-c","import os;os.chdir("+repr(ROOT)+");"+CONFIG_PATCH,data=old["config"])
    need(new["config"] and new["config"]!=old["config"],"CONFIG_PATCH_FAILED")
    # Prepare and verify dependency before touching production code or config.
    prepare_venv();say("ISOLATED_DEPENDENCY_PASS")
    installed_probe();say("ISOLATED_REAL_SEARCH_PASS")
    m["assert_ids"](ids)
    need(m["old_voice"]()==voice and m["get_index"]()==root and m["regular"](config)==old["config"],"BASELINE_CHANGED")
    for name in ("connection","hello"):
        need(p["ai_read"](ROOT+"/"+PATHS[name])==old[name],"BASELINE_CHANGED")
    folder=m["BACKUPS"]/("p4-search-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    folder.mkdir(mode=0o700)
    meta=p["private_backups"](folder,old,new,root,ids,baseline,voice)
    say("BACKUP_PASS")
    try:
        put_adapter(new["adapter"])
        for name in ("connection","hello"):
            p["ai_write"](ROOT+"/"+PATHS[name],new[name])
        p["host_write"](config,new["config"],0o600)
        p["restart"](AI);p["ready"]()
        live_routes(meta,voice)
        for name,path in PATHS.items():
            need(p["ai_read"](ROOT+"/"+path)==new[name],"RELEASE_SOURCE_MISMATCH")
        need(m["regular"](config)==new["config"],"RELEASE_CONFIG_MISMATCH")
        meta["state"]="published";m["save"](folder,meta)
    except BaseException:
        try: restore(folder,meta,config,voice)
        except BaseException: say("ROLLBACK_INCOMPLETE")
        raise
    say("PRODUCTION_RELEASE_PASS")
    say("OTHER_CONTAINERS_AND_VOICE_UNCHANGED_PASS")
    say("REAL_BROWSER_SEARCH_ACCEPTANCE_PENDING")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("publish","rollback"))
    parser.add_argument("--allow-shared-restart",action="store_true")
    args=parser.parse_args()
    need(args.allow_shared_restart,"SHARED_RESTART_APPROVAL_REQUIRED")
    os.umask(0o077)
    need(os.geteuid()==0,"ROOT_REQUIRED")
    for path in (m["PRIVATE"],m["BACKUPS"]):
        need(path.is_dir() and not path.is_symlink() and path.stat().st_uid==0 and not path.stat().st_mode&0o077,"PRIVATE_PATH")
    lock=m["PRIVATE"]/"unified-ui-release.lock"
    need(not lock.is_symlink(),"LOCK_SYMLINK")
    with lock.open("a+b") as stream:
        fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.mode=="publish":
            publish()
        else:
            docs=m["identity"]();config=config_path(docs);voice=m["old_voice"]()
            for state in sorted(m["BACKUPS"].glob("p4-search-*/state.json"),reverse=True):
                meta=json.loads(m["regular"](state))
                if meta.get("state") in ("publishing","published"):
                    restore(state.parent,meta,config,voice)
                    return
            need(False,"NO_SEARCH_BACKUP")

if __name__=="__main__":
    try: main()
    except (Exception,KeyboardInterrupt):
        exc=sys.exc_info()[1]
        label=str(exc) if isinstance(exc,m["Blocked"]) and str(exc).replace("_","").isalnum() and str(exc).isupper() and len(str(exc))<=80 else "RUNTIME_OR_GATE_FAILURE"
        say("BLOCKED_"+label)
        sys.exit(2)
