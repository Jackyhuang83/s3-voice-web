#!/usr/bin/env python3
"""Only a guarded session check adapter for the existing browser Auth.
Reuse Open WebUI's native human session endpoint; no new auth engine/token.
Production rollout changes two static files and one existing Auth source.
"""
import argparse
import ast
import hashlib
import http.client
import http.cookies
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time
from datetime import datetime, timezone
from unittest.mock import patch

REFERENCE_BLOB = "6fbe982409e3cf1fefc4221304817d8ae7f7762b"
PUBLISHER_BLOB = "1137cccf600517bc3f7fff15542e1f5f684ab71e"
SOURCE = Path("/opt/s3-voice-webui/src/tools/ai/webui_auth.py")
FILES = ("auth.py", "index.html", "app.js")

# Insert this method into existing AuthHandler, retaining original OTA/WSS
# gate, including gateway secret, Origin, method and path validation.
METHOD = '''    def openwebui_session_active(self):
        """Ask official Open WebUI to verify the existing human session."""
        import http.client
        import re
        try:
            jar = http.cookies.SimpleCookie()
            jar.load(self.headers.get("Cookie", ""))
            token = jar.get("token")
            if token is None or not re.fullmatch(r"[A-Za-z0-9_.-]{1,8192}", token.value):
                return False
            # Private existing gateway, fixed URL, never follow redirects.
            conn = http.client.HTTPConnection("s3-voice-webui-gateway", 8080, timeout=4)
            try:
                conn.request("GET", "/api/v1/auths/", headers={
                    "Host": urlsplit(self.server.cfg.origin).netloc,
                    "Cookie": "token=" + token.value,
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                })
                response = conn.getresponse()
                if response.status != 200:
                    return False
                if response.getheader("Content-Type", "").split(";")[0].strip() != "application/json":
                    return False
                data = response.read(65537)
                if len(data) > 65536:
                    return False
                info = json.loads(data)
                # Preserve owner-only access. Do not share the dedicated
                # device identity with ordinary accounts without review.
                return isinstance(info, dict) and info.get("role") == "admin"
            finally:
                conn.close()
        except (OSError, ValueError, TypeError, AttributeError, http.client.HTTPException):
            return False

'''
APP = '''"use strict";
(() => {
  if (window.self !== window.top) document.querySelector(".back")?.setAttribute("hidden","");
  const el = id => document.getElementById(id);
  const loginView = el("loginView"), chatView = el("chatView"), voice = el("voiceButton"),
    sessionBar = el("ownerSessionBar"), logout = el("logoutBtn"), info = el("loginError");
  let active = false, busy = false;
  logout.hidden = true;
  function render(ok) {
    if (!ok && active) {
      // Reuse original audio-ui.mjs logout event to stop microphone and WS.
      logout.dispatchEvent(new Event("click"));
    }
    active = ok;
    loginView.hidden = ok;
    chatView.hidden = !ok;
    sessionBar.hidden = !ok;
    voice.disabled = !ok;
    if (!ok) voice.setAttribute("aria-pressed","false");
    info.textContent = ok ? "" : "请返回文字聊天，登录具有语音权限的 Open WebUI 管理员账户。";
  }
  async function check() {
    if (busy) return;
    busy = true;
    try {
      const r = await fetch("/webui/api/session", {
        credentials:"same-origin",cache:"no-store",redirect:"error",
        signal:AbortSignal.timeout(8000)
      });
      const data = r.ok ? await r.json() : null;
      render(data?.authenticated === true);
    } catch { render(false); }
    finally { busy = false; }
  }
  render(false);
  void check();
  // No token in localStorage, no copied password, no additional session.
  setInterval(check, 20000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) void check(); });
  window.addEventListener("pageshow", check);
})();
'''

def blob(b):
    return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()

def need(ok, label):
    if not ok:
        raise ValueError(label)

def methods(src):
    tree=ast.parse(src)
    return {(c.name,m.name):m for c in tree.body if isinstance(c,ast.ClassDef)
            for m in c.body if isinstance(m,ast.FunctionDef)}

def canon(node):
    return ast.dump(node,include_attributes=False)

def line_edit(source, node, replacement):
    lines=source.splitlines(keepends=True)
    return "".join(lines[:node.lineno-1])+replacement+"".join(lines[node.end_lineno:])

def replace_once(s, old, new):
    need(s.count(old)==1,"SOURCE_ANCHOR_NOT_UNIQUE")
    return s.replace(old,new,1)

def auth_overlay(live, ref):
    need(blob(ref)==REFERENCE_BLOB,"REFERENCE_PIN_MISMATCH")
    s=live.decode(); original=methods(ref); current=methods(live)
    names=[("AuthHandler",n) for n in ("ws_auth","origin_ok","cookie","respond","deny","do_POST")]
    names += [("Config","__init__"),("AuthServer","__init__"),("State","active")]
    for k in names:
        need(k in current and canon(current[k])==canon(original[k]),"LIVE_SECURITY_AST_MISMATCH_"+k[1])
    k=("AuthHandler","do_GET")
    a,b=original[k],current[k]
    # Existing production adds unrelated static/text routes. Only first two
    # branches are relevant and must be exact; preserve all remaining code.
    for x,y in ((a.body[0],b.body[0]),(a.body[0].orelse[0],b.body[0].orelse[0])):
        need(isinstance(x,ast.If) and isinstance(y,ast.If) and canon(x.test)==canon(y.test)
             and [canon(n) for n in x.body]==[canon(n) for n in y.body],"LIVE_SESSION_DISPATCH_MISMATCH")
    need(("AuthHandler","openwebui_session_active") not in current,"ALREADY_PATCHED")
    ws=current[("AuthHandler","ws_auth")]
    old='not self.origin_ok() or not self.server.state.active(self.cookie())'
    new='not self.origin_ok() or not self.openwebui_session_active()'
    lines=s.splitlines(keepends=True)
    block="".join(lines[ws.lineno-1:ws.end_lineno])
    s=line_edit(s,ws,replace_once(block,old,new))
    # Recalculate AST positions after each source insertion.
    get=methods(s)[k]
    block="".join(s.splitlines(keepends=True)[get.lineno-1:get.end_lineno])
    s=line_edit(s,get,METHOD+replace_once(block,'self.server.state.active(self.cookie())','self.openwebui_session_active()'))
    post=methods(s)[("AuthHandler","do_POST")]
    block="".join(s.splitlines(keepends=True)[post.lineno-1:post.end_lineno])
    block=replace_once(block,'        if not self.origin_ok():',
        '        if self.path in ("/webui/api/login", "/webui/api/logout"):\n            return self.deny()\n        if not self.origin_ok():')
    s=line_edit(s,post,block)
    compile(s,"auth-overlay","exec")
    # Verify untouched complete methods; only the three targeted methods differ.
    actual=methods(s)
    for key,value in current.items():
        if key not in [k,("AuthHandler","do_POST"),("AuthHandler","ws_auth")]:
            need(canon(actual[key])==canon(value),"UNRELATED_AUTH_METHOD_CHANGED")
    return s.encode()

def html_overlay(raw):
    s=raw.decode()
    s=replace_once(s,'<h2>连接语音服务</h2>','<h2>正在验证统一登录</h2>')
    s=replace_once(s,'<p>使用原来的语音服务访问密码，不需要新建账户。</p>','<p>使用已登录的 Open WebUI 账户。</p>')
    form=re.findall(r'<form id="loginForm" autocomplete="off">[\s\S]*?</form>',s)
    need(len(form)==1,"LEGACY_FORM_ANCHOR_MISMATCH")
    s=s.replace(form[0],"",1)
    s=replace_once(s,'<span>已连接语音服务</span>','<span>Open WebUI 已认证</span>')
    return s.encode()

def test(reference):
    candidate=auth_overlay(reference,reference)
    node=methods(candidate)[("AuthHandler","openwebui_session_active")]
    from urllib.parse import urlsplit
    from types import SimpleNamespace as NS
    namespace={"http":__import__("http"),"json":json,"urlsplit":urlsplit}
    exec(compile(ast.Module(body=[node],type_ignores=[]),"candidate-check","exec"),namespace)
    validate=namespace["openwebui_session_active"]
    requests=[]
    class Fake:
        status=200
        role="admin"
        def __init__(self,host,port,timeout):
            assert (host,port,timeout)==("s3-voice-webui-gateway",8080,4)
        def request(self,method,path,headers):
            requests.append((method,path,headers))
        def getresponse(self): return self
        def getheader(self,*a): return "application/json"
        def read(self,n): return json.dumps({"role":self.role,"token":"MUST_NOT_PROPAGATE"}).encode()
        def close(self): pass
    def handler(cookie):
        return NS(headers={"Cookie":cookie},server=NS(cfg=NS(origin="https://webvoice.cncloudx.com")))
    with patch("http.client.HTTPConnection",Fake):
        assert not validate(handler(""))
        assert not validate(handler("__Host-s3voice=legacy"))
        assert not validate(handler("token=bad%0A"))
        assert not requests
        assert validate(handler("token=aaa.bbb.ccc; __Host-s3voice=legacy"))
        assert requests[-1]==("GET","/api/v1/auths/",{"Host":"webvoice.cncloudx.com","Cookie":"token=aaa.bbb.ccc","Accept":"application/json","Accept-Encoding":"identity"})
        Fake.role="user";assert not validate(handler("token=aaa.bbb.ccc"))
        Fake.role="pending";assert not validate(handler("token=aaa.bbb.ccc"))
        Fake.role="admin"
        for status in (302,401,403,500):
            Fake.status=status;assert not validate(handler("token=aaa.bbb.ccc"))
        Fake.status=200
    with patch("http.client.HTTPConnection",side_effect=TimeoutError):
        assert not validate(handler("token=aaa.bbb.ccc"))
    # Exercise the original WSS gate method; the only authorization delta is
    # the native session decision. No invalid request can reach the OTA call.
    import hmac
    import urllib.request
    import urllib.error
    wsnode=methods(candidate)[("AuthHandler","ws_auth")]
    wsn={"hmac":hmac,"json":json,"urllib":__import__("urllib")}
    exec(compile(ast.Module(body=[wsnode],type_ignores=[]),"ws-gate-test","exec"),wsn)
    class Gate:
        def __init__(self):
            self.server=NS(cfg=NS(gateway_secret="CI_GATE_ONLY",device_id="02:00:00:00:00:01",
                client_id="CI_BROWSER",ota="http://upstream:8003/xiaozhi/ota/"))
            self.headers={"X-S3-Gateway-Secret":"CI_GATE_ONLY","X-Forwarded-Method":"GET","X-Forwarded-Uri":"/webui/ws"}
            self.origin=True
            self.session=True
            self.result=None
        def origin_ok(self):return self.origin
        def openwebui_session_active(self):return self.session
        def deny(self,status=403):self.result=(status,[])
        def respond(self,status,body,headers):self.result=(status,headers)
    with patch("urllib.request.build_opener") as ota:
        for invalid in ("secret","origin","session","method","uri"):
            g=Gate()
            if invalid=="secret":g.headers["X-S3-Gateway-Secret"]="bad"
            elif invalid=="origin":g.origin=False
            elif invalid=="session":g.session=False
            elif invalid=="method":g.headers["X-Forwarded-Method"]="POST"
            else:g.headers["X-Forwarded-Uri"]="/xiaozhi/v1/"
            wsn["ws_auth"](g)
            assert g.result==(403,[])
        ota.assert_not_called()
        response=ota.return_value.open.return_value.__enter__.return_value
        response.status=200
        response.read.return_value=b'{"websocket":{"token":"CI_TOKEN_ONLY"}}'
        g=Gate()
        wsn["ws_auth"](g)
        assert g.result[0]==200 and dict(g.result[1])=={
            "X-S3-WS-Authorization":"Bearer CI_TOKEN_ONLY",
            "X-S3-WS-Device":"02:00:00:00:00:01","X-S3-WS-Client":"CI_BROWSER"}
    print("UNIFIED_LOGIN_ORIGINAL_WSS_GATE_TEST_PASS",flush=True)
    assert 'self.openwebui_session_active()' in candidate.decode()
    assert 'if self.path in ("/webui/api/login", "/webui/api/logout"):' in candidate.decode()
    print("UNIFIED_LOGIN_OFFICIAL_SESSION_ADAPTER_SELFTEST_PASS",flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["self-test","publish","rollback"])
    p.add_argument("--reference",required=True,type=Path)
    p.add_argument("--publisher",type=Path)
    args=p.parse_args()
    reference=args.reference.read_bytes()
    test(reference)
    if args.mode=="self-test":return
    need(os.geteuid()==0,"ROOT_REQUIRED")
    need(args.publisher and blob(args.publisher.read_bytes())==PUBLISHER_BLOB,"PUBLISHER_PIN_MISMATCH")
    m=runpy.run_path(str(args.publisher))
    import fcntl
    private=m["PRIVATE"]; backups=m["BACKUPS"]; web=m["WEB"]
    need(private.is_dir() and backups.is_dir() and not private.is_symlink() and not backups.is_symlink(),"BACKUP_PATH_MISMATCH")
    lock=private/"unified-ui-release.lock"
    need(not lock.is_symlink(),"LOCK_SYMLINK")
    def output(s):print("UNIFIED_LOGIN_"+s,flush=True)
    with lock.open("a+b") as lf:
        fcntl.flock(lf,fcntl.LOCK_EX|fcntl.LOCK_NB)
        paths={"auth.py":SOURCE,"index.html":web/"index.html","app.js":web/"app.js"}
        for path in paths.values():need(path.is_file() and not path.is_symlink(),"LIVE_SOURCE_MISSING")
        docs=m["identity"](); ident=m["ids"](docs)
        auth=m["AUTH"]; gate=m["GATE"]; ow=m["OW"]
        need(any(x.get("Source")==str(m["ROOT"]/"src") and x.get("Destination")=="/project" and not x.get("RW",True) for x in docs[auth]["Mounts"]),"AUTH_BIND_MISMATCH")
        need(not docs[auth]["HostConfig"].get("PortBindings"),"AUTH_PUBLIC_PORT")
        need(m["get_container_file"](auth,"/project/tools/ai/webui_auth.py")==SOURCE.read_bytes(),"AUTH_LIVE_SOURCE_MISMATCH")
        def unchanged():
            now=m["ids"](m["identity"]())
            need(all(now[k]==v for k,v in ident.items() if k!=auth),"OTHER_CONTAINER_CHANGED")
            need(now[auth][0]==ident[auth][0],"AUTH_CONTAINER_REPLACED")
        def restart_auth():
            m["dock"]("restart","--time","10",auth,timeout=60)
            unchanged()
        def smoke(expect, unified):
            # No credentials or tokens printed. Check fixed private endpoints
            # and explicit denial of an unauthenticated WS upgrade.
            for i in range(20):
                try:
                    q=m["probe"]()
                    m["require_routes"](q,root,expect,"SAMEORIGIN",baseline)
                    code=r'''import http.client,json
c=http.client.HTTPConnection("s3-voice-webui-gateway",8080,timeout=5)
c.request("GET","/webui/api/session",headers={"Host":"webvoice.cncloudx.com","Cookie":"__Host-s3voice=invalid; token=invalid.invalid.invalid"})
r=c.getresponse(); assert r.status==200 and json.loads(r.read())=={"authenticated":False}
'''
                    m["ex"](auth,"python3","-B","-",data=code.encode())
                    if unified:
                        code=r'''import http.client,json
c=http.client.HTTPConnection("s3-voice-webui-gateway",8080,timeout=5)
c.request("POST","/webui/api/login",body=b'{}',headers={"Host":"webvoice.cncloudx.com","Origin":"https://webvoice.cncloudx.com","Content-Type":"application/json"})
r=c.getresponse(); assert r.status==403
'''
                        m["ex"](auth,"python3","-B","-",data=code.encode())
                    unchanged()
                    return
                except Exception:
                    if i==19:raise
                    time.sleep(.5)
        root=m["get_index"](); baseline=m["probe"]()
        current=m["old_voice"]()
        m["require_routes"](baseline,root,current,"SAMEORIGIN")
        protected={n:current[n] for n in ("app.css","audio-ui.mjs")}
        def voice_with(files): return {**protected,**{n:files[n] for n in ("index.html","app.js")}}
        def restore(folder):
            saved={n:m["regular"](folder/("old-"+n)) for n in FILES}
            next_={n:m["regular"](folder/("new-"+n)) for n in FILES}
            manifest=json.loads(m["regular"](folder/"state.json"))
            need(all(m["sha"](saved[n])==manifest["old"][n] and m["sha"](next_[n])==manifest["new"][n] for n in FILES),"BACKUP_HASH_MISMATCH")
            for n in FILES:
                need(paths[n].read_bytes() in (saved[n],next_[n]),"ROLLBACK_UNKNOWN_SOURCE")
            for n in FILES:
                m["replace_static"](paths[n],saved[n])
            restart_auth();smoke(voice_with(saved),False)
            manifest["state"]="rolled_back";m["save"](folder,manifest)
            output("ROLLBACK_PASS")
        if args.mode=="rollback":
            for f in sorted(backups.glob("unified-login-*/state.json"),reverse=True):
                if json.loads(f.read_text()).get("state") in ("publishing","published"):
                    restore(f.parent);return
            raise ValueError("NO_UNIFIED_LOGIN_BACKUP")
        # Verify the exact currently published unified UI, not a stale old page.
        known=None
        for f in sorted(backups.glob("unified-ui-*/state.json"),reverse=True):
            st=json.loads(f.read_text())
            if st.get("state")=="published":
                known=st;break
        need(known and known["new_root"]==root and all(m["sha"](current[n])==known["new_voice"][n] for n in ("index.html","app.js")),"UNIFIED_UI_BASELINE_MISMATCH")
        need(all(m["blob"](protected[n])==m["VOICE_BLOBS"][n] for n in protected),"AUDIO_CSS_BASELINE_MISMATCH")
        # Native endpoint must reject unauthenticated calls through same gateway.
        code=r'''import http.client
c=http.client.HTTPConnection("s3-voice-webui-gateway",8080,timeout=5)
c.request("GET","/api/v1/auths/",headers={"Host":"webvoice.cncloudx.com","Cookie":"token=invalid.invalid.invalid"})
r=c.getresponse(); assert r.status in (401,403)
'''
        m["ex"](auth,"python3","-B","-",data=code.encode())
        old={n:paths[n].read_bytes() for n in FILES}
        new={"auth.py":auth_overlay(old["auth.py"],reference),"index.html":html_overlay(old["index.html"]),"app.js":APP.encode()}
        folder=backups/("unified-login-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"));folder.mkdir(mode=0o700)
        for n in FILES:
            m["private_write"](folder/("old-"+n),old[n]);m["private_write"](folder/("new-"+n),new[n])
        state={"state":"publishing","old":{n:m["sha"](old[n]) for n in FILES},"new":{n:m["sha"](new[n]) for n in FILES}}
        m["save"](folder,state)
        output("BACKUP_AND_LIVE_AST_PASS")
        try:
            # Start Auth first so the new frontend cannot accidentally accept
            # a legacy owner session. Other services remain untouched.
            m["replace_static"](paths["auth.py"],new["auth.py"])
            restart_auth()
            for n in ("index.html","app.js"):m["replace_static"](paths[n],new[n])
            smoke(voice_with(new),True)
            need(all(m["regular"](web/n)==v for n,v in protected.items()),"PROTECTED_AUDIO_CHANGED")
            state["state"]="published";m["save"](folder,state)
        except BaseException:
            restore(folder);raise
        output("PRODUCTION_NATIVE_SESSION_GATE_PASS")
        output("LEGACY_LOGIN_DISABLED_UNAUTHENTICATED_WS_DENIED_PASS")
        output("OTHER_CONTAINERS_AND_AUDIO_UNCHANGED_PASS")
        print("BROWSER_TEST_URL=https://webvoice.cncloudx.com/",flush=True)

if __name__=="__main__":
    try:main()
    except (Exception,KeyboardInterrupt) as exc:
        # Fixed vocabulary only; no HTTP body, cookie, paths or credentials.
        label=str(exc) if type(exc) is ValueError and re.fullmatch(r"[A-Z_]+[A-Za-z_]*",str(exc)) else "RUNTIME_OR_GATE_FAILURE"
        print("UNIFIED_LOGIN_BLOCKED_"+label,flush=True)
        sys.exit(2)
