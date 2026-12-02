#!/usr/bin/env python3
"""Minimal P2-2 publisher. Reuse the accepted P2-1 adapters and publisher.
Private backups never leave the host. No full frontend or image replacement.
"""
import argparse
import contextlib
import fcntl
import hashlib
import hmac
import io
import tarfile
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
SERVER_ROOT = "/opt/xiaozhi-esp32-server"
CONFIG = SERVER_ROOT + "/data/.config.yaml"
POLICY = SERVER_ROOT + "/data/.s3voice-web-reasoning.json"
AUTH_MODULE = "s3voice_reasoning_native_auth.py"
MODES = ("low", "medium", "high", "none")
g = runpy.run_path(str(HERE / "prepare-reasoning-candidate.py"))
m = runpy.run_path(str(HERE / "publish-unified-webui.py"))
prof = runpy.run_path(str(HERE / "measure-official-llm-edge-first-voice.py"))
login = runpy.run_path(str(HERE / "publish-unified-login.py"))
need = m["need"]
say = lambda label: print("MINIMAL_RELEASE_" + label, flush=True)
ex = m["ex"]
dock = m["dock"]
sha = m["sha"]
AI, AUTH, GATE = m["AI"], m["AUTH"], m["GATE"]

# Official SDK probe, executed inside existing server without modifying files.
# Only fixed status, elapsed seconds and the new private YAML bytes return to
# the local parent (captured, never printed). At most four short requests.
PROBE = r'''
import contextlib,io,json,sys,signal,time,logging
from pathlib import Path
import yaml
from loguru import logger
logger.remove()
logging.disable(logging.CRITICAL)
ns={"__name__":"release_probe"}
exec(compile(sys.stdin.read(),"existing-profiler","exec"),ns)
out={}
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    c=ns["config"]()
    assert c is not None
    llm_ok,tts_ok,lcfg,tcfg=ns["audit"](c)
    assert llm_ok and tts_ok
    assert (c.get("selected_module") or {}).get("Intent") in ("nointent",None)
    from core.providers.llm.openai.openai import LLMProvider
    p=LLMProvider(lcfg)
    options={}
    p._apply_thinking_disabled(options)
    assert not options.get("extra_body"), "incompatible existing provider policy"
    supported=[]
    for effort in ("low","medium","high","none"):
        try:
            ns["bounded_alarm"]()
            overrides={"reasoning_effort":effort}
            if effort=="none":
                for k in ("temperature","top_p","frequency_penalty"):
                    v=getattr(p,k,None)
                    if v is not None: overrides[k]=v
            stats,_=ns["trace_official_raw_stream"](lcfg,overrides)
            first=stats.get("first_plain")
            if first is None:
                out[effort]={"accepted":False}
            else:
                supported.append(effort)
                out[effort]={"accepted":True,"first_text_s":round(first,3)}
        except Exception:
            out[effort]={"accepted":False}
        finally:
            signal.alarm(0)
        if effort=="low" and effort not in supported: break
    assert "low" in supported
    path=Path("data/.config.yaml")
    original=path.read_bytes()
    custom=yaml.safe_load(original)
    selected=c["selected_module"]["LLM"]
    assert isinstance(custom,dict)
    d=custom.setdefault("LLM",{}).setdefault(selected,{})
    assert isinstance(d,dict) and "web_reasoning_modes" not in lcfg
    d["web_reasoning_modes"]=supported
    updated=yaml.safe_dump(custom,allow_unicode=True,sort_keys=False)
    base=yaml.safe_load(Path("config.yaml").read_bytes())
    expected=ns["merge"](base,yaml.safe_load(original))
    expected["LLM"][selected]["web_reasoning_modes"]=supported
    assert ns["merge"](base,yaml.safe_load(updated))==expected
print(json.dumps({"results":out,"modes":supported,"yaml":updated,
                  "old_sha":__import__("hashlib").sha256(original).hexdigest()}))
'''

# Docker's existing cp supports running AND stopped containers. Keep rollback
# available even if a server restart fails. Private data uses the host bind mount.
def ai_archive(path):
    raw=dock("cp",AI+":"+path,"-",timeout=15)
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:*") as archive:
        files=archive.getmembers()
        need(len(files)==1 and files[0].isfile() and files[0].name==Path(path).name
             and files[0].size<=200000,"SERVER_ARCHIVE_SCOPE")
        member=files[0]
        return archive.extractfile(member).read(),member

def ai_read(path):
    return ai_archive(path)[0]

def ai_write(path,data):
    need(isinstance(data,bytes) and len(data)<=200000,"SERVER_FILE_SCOPE")
    _,before=ai_archive(path)
    buffer=io.BytesIO()
    with tarfile.open(fileobj=buffer,mode="w") as archive:
        info=tarfile.TarInfo(Path(path).name)
        info.mode,info.uid,info.gid=before.mode,before.uid,before.gid
        info.size=len(data)
        archive.addfile(info,io.BytesIO(data))
    dock("cp","-a","-",AI+":"+str(Path(path).parent),data=buffer.getvalue(),timeout=15)
    need(ai_read(path)==data,"SERVER_FILE_VERIFY")

def host_read(path):
    need(not path.is_symlink(),"HOST_PATH_SYMLINK")
    return m["regular"](path) if path.exists() else None

def host_write(path,data,mode=0o644):
    need(not path.is_symlink(),"HOST_PATH_SYMLINK")
    if data is None:
        if path.exists(): path.unlink()
    elif path.exists():
        m["replace_static"](path,data)
    else:
        with path.open("xb") as f: f.write(data);f.flush();os.fsync(f.fileno())
        os.chmod(path,mode)
    need(host_read(path)==data,"HOST_FILE_VERIFY")

def targets(docs):
    caddy=m["config_path"](docs[GATE])
    auth=login["SOURCE"]
    web=m["WEB"]
    result={}
    for i,p in enumerate(g["OFFICIAL"]):
        if p==g["AUTH_MANAGER"]: continue
        loc=SERVER_ROOT+"/"+p
        result["server-"+str(i)]=(lambda x=loc: ai_read(x),lambda v,x=loc:ai_write(x,v))
    mounts=[x for x in docs[AI]["Mounts"] if x.get("Type")=="bind" and
            x.get("Destination")==SERVER_ROOT+"/data" and x.get("RW")]
    need(len(mounts)==1,"SERVER_DATA_BIND_SCOPE")
    data=Path(mounts[0]["Source"])
    need(data.is_absolute() and data.is_dir() and not data.is_symlink(),"SERVER_DATA_BIND_PATH")
    for name,loc in (("config",CONFIG),("policy",POLICY)):
        p=data/Path(loc).name
        result[name]=(lambda x=p:host_read(x),lambda v,x=p:host_write(x,v,0o600))
    for name,p in [("auth",auth),("helper",auth.parent/AUTH_MODULE)]+[
            ("web-"+n,web/n) for n in ("index.html","app.css","audio-ui.mjs")]:
        result[name]=(lambda x=p:host_read(x),lambda v,x=p:host_write(x,v))
    result["caddy"]=(lambda: m["regular"](caddy),lambda v:m["write_bound_file"](caddy,v))
    return result

def digest(data):
    return None if data is None else sha(data)

def private_backups(folder,old,new,root,ident,baseline,voice):
    for label,values in (("old",old),("new",new)):
        for k,v in values.items():
            if v is not None: m["private_write"](folder/(label+"-"+k),v)
    # Private state contains only hashes and the preexisting route baseline.
    meta={"state":"publishing","root":root,"ident":ident,"baseline":baseline,
          "voice":{k:sha(v) for k,v in voice.items()},
          "old":{k:digest(v) for k,v in old.items()},
          "new":{k:digest(v) for k,v in new.items()}}
    m["save"](folder,meta)
    return meta

def read_backups(folder,meta,label):
    result={}
    for k,v in meta[label].items():
        b=m["regular"](folder/(label+"-"+k)) if v is not None else None
        need(digest(b)==v,"BACKUP_HASH_MISMATCH")
        result[k]=b
    return result

def unchanged(ident):
    now=m["ids"](m["identity"]())
    need(all(now[k][0]==v[0] for k,v in ident.items()),"CONTAINER_REPLACED")
    need(all(now[k]==v for k,v in ident.items() if k not in (AI,AUTH)),"OTHER_CONTAINER_CHANGED")

def restart(name):
    dock("restart","--time","10",name,timeout=60)

def ready():
    code="import socket\nfor port in (8000,8003):\n with socket.create_connection(('127.0.0.1',port),2): pass\n"
    for i in range(35):
        try:
            ex(AI,"python3","-B","-c",code,timeout=8)
            return
        except Exception:
            if i==34: raise
            time.sleep(1)

def route_smoke(root,voice,baseline,ident):
    m["retry_routes"](root,voice,"SAMEORIGIN",baseline)
    unchanged(ident)
    # A missing/forged native session must still fail; no real session tokens
    # or user conversation are required for this server-side smoke test.
    code=r'''import http.client,json
c=http.client.HTTPConnection("s3-voice-webui-gateway",8080,timeout=5)
c.request("GET","/webui/api/session",headers={"Host":"webvoice.cncloudx.com","Cookie":"token=invalid.invalid.invalid"})
r=c.getresponse(); assert r.status==200 and json.loads(r.read())=={"authenticated":False}
'''
    ex(AUTH,"python3","-B","-",data=code.encode())

def apply_group(t,values,names):
    for k in names:
        if t[k][0]()!=values[k]: t[k][1](values[k])

def restore(folder,meta,t,automatic=False):
    old=read_backups(folder,meta,"old")
    new=read_backups(folder,meta,"new")
    need(set(old)==set(new)==set(t),"BACKUP_FILE_SET_MISMATCH")
    if not automatic:
        need(all(t[k][0]() in (old[k],new[k]) for k in t),"ROLLBACK_UNKNOWN_BYTES")
    apply_group(t,old,[k for k in t if k.startswith("web-")])
    apply_group(t,old,["caddy"])
    dock("kill","--signal=USR1",GATE)
    apply_group(t,old,["auth","helper"])
    restart(AUTH)
    apply_group(t,old,[k for k in t if k.startswith("server-")]+["config","policy"])
    restart(AI);ready()
    voice=m["old_voice"]()
    need(all(sha(v)==meta["voice"][k] for k,v in voice.items()),"ROLLBACK_VOICE_HASH")
    route_smoke(meta["root"],voice,meta["baseline"],meta["ident"])
    meta["state"]="rolled_back";m["save"](folder,meta)
    say("ROLLBACK_PASS")

def publish():
    docs=m["identity"]();ident=m["ids"](docs)
    need(not docs[AI]["HostConfig"].get("ReadonlyRootfs"),"SERVER_ROOT_READ_ONLY")
    need(docs[AI]["Config"].get("User","") in ("","root","0","0:0","root:root"),"SERVER_USER_UNSUPPORTED")
    bindings=docs[AI]["HostConfig"].get("PortBindings") or {}
    need(set(bindings)=={"8000/tcp","8003/tcp"} and all(
        b and all(x.get("HostIp")=="127.0.0.1" for x in b) for b in bindings.values()),
        "SERVER_PORT_SCOPE")
    need(any(x.get("Destination")==SERVER_ROOT+"/data" and x.get("RW") for x in docs[AI]["Mounts"]),"SERVER_DATA_MOUNT")
    need(not docs[AUTH]["HostConfig"].get("PortBindings") and not docs[GATE]["HostConfig"].get("PortBindings"),"WEB_INTERNAL_PORTS")
    need(any(x.get("Source")==str(m["ROOT"]/"src") and x.get("Destination")=="/project" and not x.get("RW",True)
             for x in docs[AUTH]["Mounts"]),"AUTH_BIND_SCOPE")
    m["caddy_signal_guard"]()
    t=targets(docs);old={k:v[0]() for k,v in t.items()}
    need(old["policy"] is None and old["helper"] is None,"ALREADY_OR_PARTIALLY_INSTALLED")
    need(old["config"] is not None and old["auth"] is not None,"PRIVATE_CONFIG_MISSING")
    need(old["config"]==m["get_container_file"](AI,CONFIG),"SERVER_CONFIG_MOUNT_BYTES")
    need(old["auth"]==m["get_container_file"](AUTH,"/project/tools/ai/webui_auth.py"),"AUTH_MOUNT_BYTES")
    src={}
    for p,expected in g["OFFICIAL"].items():
        b=ai_read(SERVER_ROOT+"/"+p)
        need(b is not None and g["blob"](b)==expected,"OFFICIAL_SERVER_SOURCE_MISMATCH")
        src[p]=b.decode()
    candidate=g["patch_server"](src)
    original={n:g["checked"]((g["ROOT"]/"reuse-route"/n).read_bytes(),v) for n,v in g["WEB"].items()}
    base,app=g["unified_browser_baseline"](original)
    voice=m["old_voice"]()
    need(all(voice[n]==v.encode() for n,v in base.items()) and g["blob"](voice["app.js"])==app,"BROWSER_BASELINE_MISMATCH")
    browser=g["patch_browser"](base)
    auth=g["patch_web_auth"](old["auth"],g["read_web_auth_reference"]())
    caddy=g["patch_caddy"](old["caddy"].decode()).encode()
    m["caddy_validate"](old["caddy"]);m["caddy_validate"](caddy)
    root=m["get_index"]();baseline=m["probe"]()
    m["require_routes"](baseline,root,voice,"SAMEORIGIN")
    env=dict(x.split("=",1) for x in docs[AUTH]["Config"]["Env"] if "=" in x)
    gate=env.get("S3_WEBUI_GATE_SECRET","")
    device=env.get("S3_WEBUI_DEVICE_ID","")
    client=env.get("S3_WEBUI_CLIENT_ID","")
    need(len(gate)>=32 and re.fullmatch(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}",device)
         and re.fullmatch(r"[0-9a-f-]{36}",client),"DEDICATED_WEB_IDENTITY")
    # Source-only release scan, never copy private YAML, gateway config,
    # identities or runtime signing material into a candidate directory.
    new={}
    for i,p in enumerate(g["OFFICIAL"]):
        if p!=g["AUTH_MANAGER"]: new["server-"+str(i)]=candidate[p].encode()
    new["auth"]=auth.encode();new["helper"]=src[g["AUTH_MANAGER"]].encode()
    for n,v in browser.items(): new["web-"+n]=v.encode()
    with tempfile.TemporaryDirectory(prefix="s3voice-source-",dir=m["PRIVATE"]) as td:
        for k,v in new.items(): (Path(td)/(k+(".mjs" if k.endswith(".mjs") else ".py" if k.startswith("server-") or k in ("auth","helper") else ".txt"))).write_bytes(v)
        p=subprocess.run(["bash",str(HERE/"gdgs-scan.sh"),"--directory",td],
                         stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180)
        need(p.returncode==0 and b"GDGS_GITLEAKS_CANDIDATE_PASS" in p.stdout,"SOURCE_SECRET_GATE")
    say("SOURCE_AND_SECRET_GATE_PASS")
    # The input is existing audited code, not credentials or private config.
    raw=ex(AI,"python3","-B","-c",
           "import os;os.chdir("+repr(SERVER_ROOT)+");"+PROBE,
           data=prof["CONTAINER_PROGRAM"].encode(),timeout=180)
    probe=json.loads(raw)
    modes=probe["modes"]
    need(isinstance(modes,list) and modes==[x for x in MODES if x in modes] and "low" in modes,"LOW_NOT_SUPPORTED")
    need(probe["old_sha"]==sha(old["config"]),"CONFIG_CHANGED_DURING_PROBE")
    for mode in MODES:
        status=probe["results"].get(mode,{})
        print("MINIMAL_MODE_"+mode.upper()+"="+("API_ACCEPTED" if mode in modes else "DISABLED"),flush=True)
        v=status.get("first_text_s")
        if type(v) in (int,float) and 0<=v<=180:
            print("MINIMAL_MODE_"+mode.upper()+"_FIRST_TEXT_S="+str(v),flush=True)
    new["config"]=probe["yaml"].encode()
    # Same purpose-specific derivation used by the accepted auth adapter.
    new["policy"]=json.dumps({"key":hmac.new(gate.encode(),b"s3voice/browser-reasoning/v1",hashlib.sha256).hexdigest(),
                              "device_id":device,"client_id":client,"modes":modes}).encode()
    new["caddy"]=caddy
    need(set(t)==set(new)==set(old),"RELEASE_FILE_SET")
    m["assert_ids"](ident)
    need(all(t[k][0]()==old[k] for k in t) and m["get_index"]()==root and m["old_voice"]()==voice,"BASELINE_CHANGED")
    folder=m["BACKUPS"]/("minimal-reasoning-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    folder.mkdir(mode=0o700)
    meta=private_backups(folder,old,new,root,ident,baseline,voice)
    say("BACKUP_PASS")
    try:
        apply_group(t,new,[k for k in t if k.startswith("server-")]+["config","policy"])
        restart(AI);ready()
        apply_group(t,new,["helper","auth"])
        restart(AUTH)
        apply_group(t,new,["caddy"])
        dock("kill","--signal=USR1",GATE)
        apply_group(t,new,[k for k in t if k.startswith("web-")])
        need(all(t[k][0]()==new[k] for k in t),"LIVE_FILE_VERIFY")
        route_smoke(root,m["old_voice"](),baseline,ident)
        need(m["old_voice"]()["app.js"]==voice["app.js"],"UNIFIED_LOGIN_APP_CHANGED")
        meta["state"]="published";m["save"](folder,meta)
    except BaseException:
        try: restore(folder,meta,t,True)
        except BaseException: say("ROLLBACK_INCOMPLETE_USE_ROLLBACK_COMMAND")
        raise
    say("PRODUCTION_INCREMENT_PASS")
    say("OTHER_SERVICES_UNCHANGED_PASS")
    say("BROWSER_AND_DEVICE_ACCEPTANCE_PENDING")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("publish","rollback","self-test"))
    args=parser.parse_args()
    if args.mode=="self-test":
        compile(PROBE,"private-mode-probe","exec")
            assert MODES==("low","medium","high","none")
        assert digest(None) is None and digest(b"")!=digest(None)
        # Exercise the same private backup and rollback file operations with
        # synthetic local files only. No Docker, network or credentials.
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            old={"web-index.html":b"before","caddy":b"old route",
                 "auth":b"old auth","helper":None,"server-0":b"old server",
                 "config":b"old config","policy":None}
            new={k:b"new" for k in old}
            live=old.copy()
            t={k:(lambda n=k:live[n],lambda v,n=k:live.__setitem__(n,v)) for k in old}
            voice={"index.html":old["web-index.html"]}
            meta=private_backups(folder,old,new,"fixture",{}, {},voice)
            assert read_backups(folder,meta,"old")==old
            assert read_backups(folder,meta,"new")==new
            # Simulate a failure mid-transaction, then restore original bytes.
            apply_group(t,new,["server-0","config","policy"])
            apply_group(t,new,["helper","auth"])
            from unittest.mock import patch
            with patch.dict(globals(),{"dock":lambda *a,**kw:b"",
                                       "restart":lambda *a:None,
                                       "ready":lambda:None,
                                       "route_smoke":lambda *a:None}), \
                 patch.dict(m,{"old_voice":lambda:{"index.html":live["web-index.html"]}}):
                restore(folder,meta,t,True)
            assert live==old and meta["state"]=="rolled_back"
            p=folder/"private-fixture"
            host_write(p,b"dummy",0o600)
            assert p.stat().st_mode&0o777==0o600
            host_write(p,b"next",0o600)
            assert p.stat().st_mode&0o777==0o600
            host_write(p,None)
            assert not p.exists()
        say("SELF_TEST_PASS");return
    os.umask(0o077)
    need(os.geteuid()==0,"ROOT_REQUIRED")
    for p in (m["PRIVATE"],m["BACKUPS"]):
        need(p.is_dir() and not p.is_symlink() and p.stat().st_uid==0 and not p.stat().st_mode&0o077,"PRIVATE_BACKUP_PATH")
    lock=m["PRIVATE"]/"unified-ui-release.lock"
    need(not lock.is_symlink(),"LOCK_SYMLINK")
    with lock.open("a+b") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.mode=="publish": publish()
        else:
            for state in sorted(m["BACKUPS"].glob("minimal-reasoning-*/state.json"),reverse=True):
                meta=json.loads(m["regular"](state))
                if meta.get("state") in ("publishing","published"):
                    docs={d["Name"].lstrip("/"):d for d in json.loads(dock("inspect",*m["NAMES"]))}
                    need(set(docs)==set(m["NAMES"]) and all(docs[k]["Id"]==v[0] for k,v in meta["ident"].items()),"ROLLBACK_CONTAINER_REPLACED")
                    restore(state.parent,meta,targets(docs));return
            need(False,"NO_RELEASE_BACKUP")

if __name__=="__main__":
    try: main()
    except (Exception,KeyboardInterrupt):
        # Never print exceptions, tracebacks, response bodies or config.
        exc=sys.exc_info()[1]
        label=str(exc) if isinstance(exc,m["Blocked"]) and re.fullmatch(r"[A-Z_0-9]{1,80}",str(exc)) else "RUNTIME_OR_GATE_FAILURE"
        say("BLOCKED_"+label)
        sys.exit(2)
