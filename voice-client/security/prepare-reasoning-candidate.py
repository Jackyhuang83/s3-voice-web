#!/usr/bin/env python3
"""Build an isolated, byte-pinned XiaoZhi reasoning configuration adapter.

Only build under a new temporary directory; never writes production paths.
Original provider, connection, hello/listen handlers and browser audio pipeline
are retained; the delta is an opt-in session setting and SDK parameter mapping.
"""
import argparse
import os
import runpy
import time
import ast
import asyncio
import hashlib
import json
from pathlib import Path
import tempfile
import tarfile
import subprocess
import sys
from types import SimpleNamespace
from urllib.request import urlopen

UPSTREAM = "8f2dda09cf18f1c1ece0f906eee4cc2fabb7fb58"
OFFICIAL = {
    "core/providers/llm/openai/openai.py": "e67c8333fb4bb89f2941e497e27ebc32a317863e",
    "core/connection.py": "15ac13646374ec6c7028d08bb2143cc71c128988",
    "core/handle/helloHandle.py": "62d4063a8cfd0e3ffb4dcbec37b06187b4a700f3",
    "core/handle/textHandler/listenMessageHandler.py": "545ccec4d772a7e9bb1df1efab02cd0cc1db472a",
    "core/websocket_server.py": "c1cb4a5410d9face55179bd932f676dcf7736eba",
    "core/auth.py": "be95da21e26ea685cf65e05c945abca340ad95d6",
}
WEB = {
    "index.html": "63e66162621bfa51110dc3d3870d8743792b80f6",
    "app.css": "7adccdb929c74215fb96cf85fda03767beb82312",
    "audio-ui.mjs": "aa8611b1617c4090f5f41ba10b82a99b3c4e04fe",
}
ROOT = Path(__file__).resolve().parent.parent
PROVIDER, CONNECTION, HELLO, LISTEN, WS_SERVER, AUTH_MANAGER = OFFICIAL
PROOF_HEADER = "X-S3-Voice-Reasoning-Proof"
PRIVATE_RUNTIME_FILE = "data/.s3voice-web-reasoning.json"
AUTH_REF = "6fbe982409e3cf1fefc4221304817d8ae7f7762b"
AUTH_URL = "https://raw.githubusercontent.com/Jackyhuang83/s3-voice-4b-proxy/fba9f4a77a665842baade41f4c27637223e659ea/tools/ai/webui_auth.py"
LOGIN_REF = "a4f9c0fc9930b891b24116197ac9f85172263994"

def blob(b):
    return hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest()

def checked(data, expected):
    if blob(data) != expected:
        raise ValueError("PINNED_SOURCE_MISMATCH")
    return data.decode("utf-8")

def replace_once(src, old, new):
    if src.count(old) != 1:
        raise ValueError("UPSTREAM_ANCHOR_MISMATCH")
    return src.replace(old, new, 1)

def read_official():
    result = {}
    for path, sha in OFFICIAL.items():
        url = ("https://raw.githubusercontent.com/xinnan-tech/xiaozhi-esp32-server/"
               + UPSTREAM + "/main/xiaozhi-server/" + path)
        with urlopen(url, timeout=30) as r:
            data = r.read(200001)
        if len(data) > 200000:
            raise ValueError("SOURCE_TOO_LARGE")
        result[path] = checked(data, sha)
    return result

def patch_server(src):
    p = dict(src)
    x = p[PROVIDER]
    # Explicit deployment opt-in: only modes verified against the selected
    # model AND actual API relay. No inferred capability from a model alias.
    x = replace_once(x, '        self.model_name = config.get("model_name")\n',
        '        self.model_name = config.get("model_name")\n'
        '        modes = config.get("web_reasoning_modes", [])\n'
        '        self.web_reasoning_modes = tuple(m for m in ("low", "medium", "high", "none")\n'
        '            if isinstance(modes, list) and m in modes) if isinstance(modes, list) and "low" in modes else ()\n')
    anchor = '        self._apply_thinking_disabled(request_params)\n'
    if x.count(anchor) != 2:
        raise ValueError("PROVIDER_STREAM_ANCHORS")
    x = x.replace(anchor, anchor +
        '        effort = kwargs.get("reasoning_effort")\n'
        '        if isinstance(effort, str) and effort in self.web_reasoning_modes:\n'
        '            if not request_params.get("extra_body"):\n'
        '                request_params["reasoning_effort"] = effort\n'
        '                if effort != "none":\n'
        '                    request_params.pop("temperature", None)\n'
        '                    request_params.pop("top_p", None)\n'
        '                    request_params.pop("frequency_penalty", None)\n')
    p[PROVIDER] = x
    x = p[CONNECTION]
    x = replace_once(x, '    def chat(self, query, depth=0):\n',
        '    def chat(self, query, depth=0, web_reasoning_effort=None):\n'
        '        # Freeze selection for this turn; never mutate the shared LLM.\n'
        '        if depth == 0:\n'
        '            web_reasoning_effort = getattr(self, "web_reasoning_effort", None)\n'
        '        web_reasoning_kwargs = ({"reasoning_effort": web_reasoning_effort}\n'
        '                                if web_reasoning_effort is not None else {})\n')
    x = replace_once(x, '                    functions=functions,\n                )',
        '                    functions=functions,\n                    **web_reasoning_kwargs,\n                )')
    x = replace_once(x, '                        memory_str, self.config.get("voiceprint", {}), speaker_for_system\n                    ),\n                )',
        '                        memory_str, self.config.get("voiceprint", {}), speaker_for_system\n                    ),\n                    **web_reasoning_kwargs,\n                )')
    x = replace_once(x, '                    self._handle_function_result(tool_results, depth=depth, streamed_text=streamed_text)\n',
        '                    self._handle_function_result(tool_results, depth=depth, streamed_text=streamed_text, web_reasoning_effort=web_reasoning_effort)\n')
    x = replace_once(x, '    def _handle_function_result(self, tool_results, depth, streamed_text=""):\n',
        '    def _handle_function_result(self, tool_results, depth, streamed_text="", web_reasoning_effort=None):\n')
    x = replace_once(x, '            self.chat(None, depth=depth + 1)\n',
        '            self.chat(None, depth=depth + 1, web_reasoning_effort=web_reasoning_effort)\n')
    # Never print raw headers containing existing bearer credentials or identities.
    x = replace_once(x, 'f"{self.client_ip} conn - Headers: {self.headers}"', 'f"connection established; authenticated_web_reasoning={getattr(self, \'web_reasoning_authorized\', False)}"')
    p[CONNECTION] = x
    x = p[HELLO]
    x = replace_once(x, '    await conn.websocket.send(json.dumps(conn.welcome_msg))\n',
        '''    # Negotiate only for clients explicitly requesting the optional setting.
    if (getattr(conn, "web_reasoning_authorized", False)
            and isinstance(features, dict) and features.get("s3voice_reasoning") is True
            and not hasattr(conn, "web_reasoning_modes")):
        from core.providers.llm.openai.openai import LLMProvider
        modes = ()
        if (not conn.read_config_from_api and isinstance(conn.llm, LLMProvider)
                and getattr(conn, "intent_type", None) == "nointent"
                and conn.config.get("Intent", {}).get(conn.config.get("selected_module", {}).get("Intent"), {}).get("type", "nointent") == "nointent"):
            modes = tuple(m for m in conn.llm.web_reasoning_modes if m in conn.web_reasoning_runtime_modes)
        conn.web_reasoning_modes = modes
        requested = msg_json.get("reasoning_effort")
        conn.web_reasoning_effort = requested if isinstance(requested, str) and requested in modes else ("low" if "low" in modes else None)
        conn.welcome_msg["s3voice_reasoning"] = {
            "modes": list(modes), "effective": conn.web_reasoning_effort,
        }
    await conn.websocket.send(json.dumps(conn.welcome_msg))
''')
    p[HELLO] = x
    x = p[LISTEN]
    x = replace_once(x, 'import time\n', 'import time\nimport json\n')
    x = replace_once(x, '        if "mode" in msg_json:\n',
        '''        # A negotiated configuration update, not an audio start/stop.
        if msg_json.get("state") == "reasoning":
            modes = getattr(conn, "web_reasoning_modes", ())
            if getattr(conn, "web_reasoning_authorized", False) and modes and msg_json.get("session_id") == conn.session_id:
                requested = msg_json.get("reasoning_effort")
                accepted = isinstance(requested, str) and requested in modes
                if accepted:
                    conn.web_reasoning_effort = requested
                await conn.websocket.send(json.dumps({
                    "type": "listen", "state": "reasoning",
                    "session_id": conn.session_id, "ok": accepted,
                    "effective": getattr(conn, "web_reasoning_effort", None),
                }))
            return
        if "mode" in msg_json:
''')
    p[LISTEN] = x
    # Accept only the existing native AuthManager's short-lived proof,
    # generated after the separately verified Open WebUI administrator gate.
    # A device/client header, feature, query parameter or old device bearer
    # alone never authorizes the reasoning extension.
    x = p[WS_SERVER]
    x = replace_once(x, "    async def _handle_connection(self, websocket: websockets.ServerConnection):\n",
        '''    def _browser_reasoning_modes(self, headers, proof):
        import json
        import os
        import stat
        import time
        from pathlib import Path
        try:
            if not isinstance(proof, str) or not 1 <= len(proof) <= 128:
                return ()
            path = Path("data/.s3voice-web-reasoning.json")
            # Runtime-only private file; no keys or device IDs in a Git repo.
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "r", encoding="utf-8") as stream:
                st = os.fstat(stream.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or st.st_size > 4096:
                    return ()
                policy = json.load(stream)
            if not isinstance(policy, dict):
                return ()
            key = policy.get("key", "")
            device = policy.get("device_id", "")
            client = policy.get("client_id", "")
            modes = policy.get("modes", [])
            if not isinstance(key, str) or len(key) != 64:
                return ()
            if not device or not client or headers.get("device-id") != device or headers.get("client-id") != client:
                return ()
            if not isinstance(modes, list) or "low" not in modes:
                return ()
            now = int(time.time())
            ts = int(proof.rsplit(".", 1)[-1])
            if not 0 <= now - ts <= 30:
                return ()
            if not AuthManager(key, expire_seconds=30).verify_token(proof, client_id=client, username=device):
                return ()
            return tuple(m for m in ("low", "medium", "high", "none") if m in modes)
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            return ()

    async def _handle_connection(self, websocket: websockets.ServerConnection):
        # Consume proof before ConnectionHandler captures or logs headers.
        name = "X-S3-Voice-Reasoning-Proof"
        proofs = websocket.request.headers.get_all(name)
        if proofs:
            del websocket.request.headers[name]
        proof = proofs[0] if len(proofs) == 1 else None
''')
    x = replace_once(x, "        try:\n            await handler.handle_connection(websocket)\n",
        "        handler.web_reasoning_runtime_modes = self._browser_reasoning_modes(dict(websocket.request.headers), proof)\n"
        "        handler.web_reasoning_authorized = bool(handler.web_reasoning_runtime_modes)\n"
        "        try:\n            await handler.handle_connection(websocket)\n")
    p[WS_SERVER] = x
    for path, source in p.items():
        compile(source, path, "exec")
    return p

def unified_browser_baseline(src):
    # Reproduce the already-published framing and unified-login transformation.
    helper=ROOT/"security"/"publish-unified-login.py"
    if blob(helper.read_bytes())!=LOGIN_REF:
        raise ValueError("UNIFIED_LOGIN_ADAPTER_PIN_MISMATCH")
    login=runpy.run_path(str(helper))
    p=dict(src)
    landing=replace_once(p["index.html"],"frame-ancestors 'none'","frame-ancestors 'self'")
    p["index.html"]=login["html_overlay"](landing.encode()).decode("utf8")
    assert 'id="loginForm"' not in p["index.html"]
    return p,blob(login["APP"].encode())

def patch_browser(src):
    p = dict(src)
    p["index.html"] = replace_once(p["index.html"],
        '        <div id="voiceStatus" role="status"',
        '''        <div class="reasoning-setting">
          <label for="voiceReasoning">推理强度</label>
          <select id="voiceReasoning" disabled aria-describedby="voiceReasoningStatus">
            <option value="none" disabled>Off</option>
            <option value="low" selected>Low</option>
            <option value="medium" disabled>Medium</option>
            <option value="high" disabled>High</option>
          </select>
          <small id="voiceReasoningStatus" role="status">连接后确认模型支持档位</small>
        </div>
        <div id="voiceStatus" role="status"''')
    p["app.css"] += '''
.reasoning-setting{width:min(100%,370px);display:grid;grid-template-columns:auto 1fr;gap:8px 14px;align-items:center;text-align:left}
.reasoning-setting label{font-size:14px;font-weight:650;color:#446477}
.reasoning-setting select{font:inherit;font-size:16px;border:1px solid #b9cbd5;border-radius:10px;padding:9px 12px;background:#fff;color:#18212e}
.reasoning-setting select:focus-visible{outline:3px solid #4c9ed2;outline-offset:2px}
.reasoning-setting small{grid-column:1/-1;color:#65778a;font-size:12px;line-height:1.5}
'''
    x = p["audio-ui.mjs"]
    x = replace_once(x, 'let current = null;\n',
        '''let current = null;
const reasoningSelect = document.getElementById("voiceReasoning");
const reasoningStatus = document.getElementById("voiceReasoningStatus");
const reasoningValues = ["none","low","medium","high"];
const reasoningLabels = {none:"Off",low:"Low",medium:"Medium",high:"High"};
const reasoningPreferenceKey = "s3voice.voice.reasoning";
function preferredReasoning() {
  try {
    const value = localStorage.getItem(reasoningPreferenceKey);
    if (reasoningValues.includes(value)) return value;
  } catch {}
  return "low";
}
function showReasoning(text) {
  if (reasoningStatus) reasoningStatus.textContent = text;
}
function applyReasoningCapability(state, capability) {
  if (!reasoningSelect) return;
  const modes = Array.isArray(capability?.modes)
    ? reasoningValues.filter(m => capability.modes.includes(m)) : [];
  const effective = capability?.effective;
  state.reasoningModes = modes;
  state.reasoningEffective = modes.includes(effective) ? effective : null;
  state.reasoningPending = false;
  for (const option of reasoningSelect.options) option.disabled = !modes.includes(option.value);
  reasoningSelect.disabled = !state.reasoningEffective;
  if (state.reasoningEffective) {
    reasoningSelect.value = state.reasoningEffective;
    showReasoning("当前会话：" + reasoningLabels[state.reasoningEffective] + "；切换在下一轮请求生效");
  } else {
    showReasoning("服务器尚未启用推理强度设置，沿用原模型默认行为");
  }
}
reasoningSelect?.addEventListener("change", () => {
  const state = current, value = reasoningSelect.value;
  if (!state?.ready || state.reasoningPending || !state.reasoningModes?.includes(value)) {
    if (state?.reasoningEffective) reasoningSelect.value = state.reasoningEffective;
    return;
  }
  if (!send(state.ws,{type:"listen",state:"reasoning",session_id:state.sessionId,reasoning_effort:value})) {
    reasoningSelect.value = state.reasoningEffective;
    return;
  }
  state.reasoningPending = true;
  reasoningSelect.disabled = true;
  showReasoning("等待服务器确认…");
  state.reasoningTimer = setTimeout(() => {
    if (current !== state || !state.reasoningPending) return;
    // Ambiguous acknowledgement: do not pretend either value was applied.
    state.reasoningPending = false;
    reasoningSelect.disabled = true;
    showReasoning("未确认档位，请结束并重新连接");
  }, 5000);
});
function confirmReasoning(state, message) {
  if (!reasoningSelect || !state.reasoningPending || message.session_id !== state.sessionId ||
      !state.reasoningModes?.includes(message.effective)) return;
  clearTimeout(state.reasoningTimer);
  state.reasoningPending = false;
  state.reasoningEffective = message.effective;
  reasoningSelect.disabled = false;
  reasoningSelect.value = message.effective;
  if (message.ok === true) {
    try { localStorage.setItem(reasoningPreferenceKey,message.effective); } catch {}
    showReasoning("下一轮：" + reasoningLabels[message.effective] + "（服务端已确认设置）");
  } else {
    showReasoning("档位不受支持，保留 " + reasoningLabels[message.effective]);
  }
}
''')
    x = replace_once(x, '        features:{mcp:false},\n',
        '        features:{mcp:false,s3voice_reasoning:true},\n'
        '        reasoning_effort:preferredReasoning(),\n')
    x = replace_once(x, '        state.ready = true;\n        send(state.ws,{type:"listen"',
        '        state.ready = true;\n        state.sessionId = message.session_id;\n'
        '        applyReasoningCapability(state,message.s3voice_reasoning);\n'
        '        send(state.ws,{type:"listen"')
    x = replace_once(x, '      } else if (message.type === "stt"',
        '      } else if (message.type === "listen" && message.state === "reasoning") {\n'
        '        confirmReasoning(state,message);\n'
        '      } else if (message.type === "stt"')
    x = replace_once(x, '    current = null;\n    setVoiceButton("开始语音", false);',
        '    current = null;\n'
        '    clearTimeout(state.reasoningTimer);\n'
        '    if (reasoningSelect) reasoningSelect.disabled = true;\n'
        '    showReasoning("连接后确认模型支持档位");\n'
        '    setVoiceButton("开始语音", false);')
    p["audio-ui.mjs"] = x
    return p

def method_ast(source, name):
    return next(n for n in ast.walk(ast.parse(source))
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)

def load_method(source, name, namespace):
    node = method_ast(source, name)
    module = ast.Module(body=[node], type_ignores=[])
    exec(compile(module, "isolated-upstream-method", "exec"), namespace)
    return namespace[name]

def test_server(p):
    # Execute the actual patched upstream response method, not a reimplemented LLM.
    class Stream(list):
        def close(self):
            pass
    calls = []
    def create(**kwargs):
        calls.append(kwargs)
        return Stream([SimpleNamespace(choices=[SimpleNamespace(
            delta=SimpleNamespace(content="CI", tool_calls=None))])])
    def provider():
        return SimpleNamespace(model_name="CI", max_tokens=256, temperature=None,
            top_p=None, frequency_penalty=None, web_reasoning_modes=("low","medium","high"),
            normalize_dialogue=lambda d:d, _apply_thinking_disabled=lambda p:None,
            client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    llm = provider()
    response = load_method(p[PROVIDER], "response", {})
    functions = load_method(p[PROVIDER], "response_with_functions", {"CompletionUsage": type("Usage",(),{})})
    list(response(llm,"A",[],reasoning_effort="low"))
    list(response(llm,"B",[],reasoning_effort="high"))
    list(response(llm,"4B",[]))
    list(response(llm,"A",[],reasoning_effort="none"))
    list(functions(llm,"A",[],functions=[],reasoning_effort="medium"))
    assert [c.get("reasoning_effort") for c in calls] == ["low","high",None,None,"medium"]
    assert all(c["stream"] is True for c in calls)
    assert llm.web_reasoning_modes == ("low","medium","high")
    # Separately exercise all four modes on an explicitly capable provider.
    four=provider()
    four.web_reasoning_modes=("low","medium","high","none")
    start=len(calls)
    for effort in four.web_reasoning_modes:
        list(response(four,"four-mode",[],reasoning_effort=effort))
        list(functions(four,"four-mode",[],functions=[],reasoning_effort=effort))
    assert [c.get("reasoning_effort") for c in calls[start:]] == [
        "low","low","medium","medium","high","high","none","none"]
    assert all(c["stream"] is True for c in calls[start:])
    assert llm.web_reasoning_modes == ("low","medium","high")
    print("VOICE_REASONING_FOUR_MODES_EXPLICIT_CAPABILITY_PASS")
    # Exercise the actual listen handler branch. No ASR/TTS calls on updates.
    update = load_method(p[LISTEN],"handle",{"Dict":dict,"Any":object,"json":json})
    class WS:
        def __init__(self): self.messages=[]
        async def send(self, raw): self.messages.append(json.loads(raw))
    a=SimpleNamespace(session_id="A",websocket=WS(),web_reasoning_authorized=True,web_reasoning_modes=("low","medium","high"),web_reasoning_effort="low")
    b=SimpleNamespace(session_id="B",websocket=WS(),web_reasoning_authorized=True,web_reasoning_modes=("low","medium","high"),web_reasoning_effort="low")
    device=SimpleNamespace(session_id="4B",websocket=WS())
    async def test():
        await update(None,a,{"state":"reasoning","session_id":"A","reasoning_effort":"high"})
        await update(None,a,{"state":"reasoning","session_id":"B","reasoning_effort":"medium"})
        await update(None,a,{"state":"reasoning","session_id":"A","reasoning_effort":"none"})
        await update(None,device,{"state":"reasoning","session_id":"4B","reasoning_effort":"high"})
    asyncio.run(test())
    assert a.web_reasoning_effort=="high" and b.web_reasoning_effort=="low"
    assert not hasattr(device,"web_reasoning_effort")
    assert a.websocket.messages == [
        {"type":"listen","state":"reasoning","session_id":"A","ok":True,"effective":"high"},
        {"type":"listen","state":"reasoning","session_id":"A","ok":False,"effective":"high"}]
    assert not b.websocket.messages and not device.websocket.messages
    # Off is negotiated only on a separately authorized four-mode session.
    c=SimpleNamespace(session_id="C",websocket=WS(),web_reasoning_authorized=True,
        web_reasoning_modes=("low","medium","high","none"),web_reasoning_effort="low")
    async def four_updates():
        for effort in ("none","medium","high","low"):
            await update(None,c,{"state":"reasoning","session_id":"C","reasoning_effort":effort})
    asyncio.run(four_updates())
    assert [(m["ok"],m["effective"]) for m in c.websocket.messages] == [
        (True,"none"),(True,"medium"),(True,"high"),(True,"low")]
    assert a.web_reasoning_effort=="high" and b.web_reasoning_effort=="low"
    assert not hasattr(device,"web_reasoning_effort")
    # Run the real hello handler with a fake official provider class.
    # Physical clients omit the opt-in and must retain the original hello.
    import types
    modname="core.providers.llm.openai.openai"
    prior=sys.modules.get(modname)
    fake=types.ModuleType(modname)
    class FakeOfficialProvider:
        web_reasoning_modes=("low","medium","high")
    fake.LLMProvider=FakeOfficialProvider
    sys.modules[modname]=fake
    try:
        hello=load_method(p[HELLO],"handleHelloMessage",{"json":json,"TAG":"CI_ONLY"})
        shared=FakeOfficialProvider()
        def conn(sid, mode="nointent", remote=False, authorized=True):
            return SimpleNamespace(session_id=sid, websocket=WS(),
                llm=shared, read_config_from_api=remote, intent_type="nointent",
                web_reasoning_authorized=authorized, web_reasoning_runtime_modes=("low","medium","high"),
                config={"selected_module":{"Intent":mode},"Intent":{mode:{"type":"nointent"}}},
                welcome_msg={"type":"hello","session_id":sid},
                logger=SimpleNamespace(bind=lambda **kw:SimpleNamespace(debug=lambda s:None)))
        a0,b0,d0,remote=conn("A"),conn("B"),conn("4B",authorized=False),conn("R",remote=True)
        async def greet():
            await hello(a0,{"features":{"s3voice_reasoning":True},"reasoning_effort":"high"})
            await hello(b0,{"features":{"s3voice_reasoning":True},"reasoning_effort":"none"})
            await hello(d0,{"features":{"s3voice_reasoning":True},"reasoning_effort":"high"})
            await hello(remote,{"features":{"s3voice_reasoning":True},"reasoning_effort":"low"})
        asyncio.run(greet())
        assert a0.web_reasoning_effort=="high" and b0.web_reasoning_effort=="low"
        assert a0.websocket.messages[0]["s3voice_reasoning"]["effective"]=="high"
        assert b0.websocket.messages[0]["s3voice_reasoning"]["effective"]=="low"
        assert d0.websocket.messages == [{"type":"hello","session_id":"4B"}]
        assert not hasattr(d0,"web_reasoning_effort")
        assert remote.websocket.messages[0]["s3voice_reasoning"] == {"modes":[],"effective":None}
        assert shared.web_reasoning_modes==("low","medium","high")
        asyncio.run(hello(a0,{"features":{"s3voice_reasoning":True},"reasoning_effort":"low"}))
        assert a0.web_reasoning_effort=="high"
    finally:
        if prior is None:
            del sys.modules[modname]
        else:
            sys.modules[modname]=prior
    chat=method_ast(p[CONNECTION],"chat")
    assert "web_reasoning_effort" in [n.arg for n in chat.args.args]
    assert p[CONNECTION].count("**web_reasoning_kwargs,")==2
    assert "web_reasoning_effort" in [n.arg for n in method_ast(p[CONNECTION],"_handle_function_result").args.args]
    print("VOICE_REASONING_OFFICIAL_SDK_SESSION_ISOLATION_PASS")


def test_proof(p):
    # Actual upstream AuthManager, not a second hand-written signing engine.
    import hmac
    import os
    from unittest.mock import patch
    signer_namespace={}
    exec(compile(p[AUTH_MANAGER], "official-auth-manager", "exec"), signer_namespace)
    manager=signer_namespace["AuthManager"]
    validator=load_method(p[WS_SERVER], "_browser_reasoning_modes", {"AuthManager":manager})
    key="a"*64  # synthetic test key, not a runtime credential
    headers={"device-id":"CI_WEB_DEVICE","client-id":"CI_WEB_CLIENT"}
    with tempfile.TemporaryDirectory() as directory:
        old=os.getcwd()
        try:
            os.chdir(directory)
            Path("data").mkdir()
            policy=Path(PRIVATE_RUNTIME_FILE)
            policy.write_text(json.dumps({"key":key,"device_id":headers["device-id"],
              "client_id":headers["client-id"],"modes":["low","medium","high"]}))
            policy.chmod(0o600)
            proof=manager(key,expire_seconds=30).generate_token(headers["client-id"],headers["device-id"])
            assert validator(None,headers,proof)==("low","medium","high")
            assert not validator(None,headers,None)
            assert not validator(None,headers,"spoof")
            assert not validator(None,{"device-id":"CI_OTHER","client-id":"CI_WEB_CLIENT"},proof)
            assert not validator(None,headers,manager("b"*64,30).generate_token(headers["client-id"],headers["device-id"]))
            with patch("time.time",return_value=time.time()-60):
                expired=manager(key,30).generate_token(headers["client-id"],headers["device-id"])
            assert not validator(None,headers,expired)
            with patch("time.time",return_value=time.time()+60):
                future=manager(key,30).generate_token(headers["client-id"],headers["device-id"])
            assert not validator(None,headers,future)
            policy.chmod(0o644)
            assert not validator(None,headers,proof)
            policy.unlink()
            assert not validator(None,headers,proof)
        finally:
            os.chdir(old)
    assert 'del websocket.request.headers[name]' in p[WS_SERVER]
    assert 'Headers: {self.headers}' not in p[CONNECTION]
    print("VOICE_REASONING_NATIVE_SIGNED_WEB_BOUNDARY_PASS")

def read_web_auth_reference():
    with urlopen(AUTH_URL,timeout=30) as response:
        raw=response.read(180001)
    if len(raw)>180000 or blob(raw)!=AUTH_REF:
        raise ValueError("WEB_AUTH_REFERENCE_MISMATCH")
    return raw

def patch_web_auth(live, reference):
    # Reuse exact already deployed unified-login gate. Additional text/static
    # routes in actual Auth source remain untouched, as in previous publisher.
    helper=ROOT/"security"/"publish-unified-login.py"
    if blob(helper.read_bytes())!=LOGIN_REF:
        raise ValueError("UNIFIED_LOGIN_ADAPTER_PIN_MISMATCH")
    login=runpy.run_path(str(helper))
    expected=login["auth_overlay"](reference,reference)
    old=login["methods"](expected)
    current=login["methods"](live)
    for key in (("AuthHandler","ws_auth"),("AuthHandler","openwebui_session_active"),
                ("AuthHandler","origin_ok"),("AuthHandler","respond"),
                ("AuthHandler","deny"),("Config","__init__")):
        if key not in current or login["canon"](current[key])!=login["canon"](old[key]):
            raise ValueError("LIVE_UNIFIED_AUTH_GATE_AST_MISMATCH")
    source=live.decode("utf8")
    node=current[("AuthHandler","ws_auth")]
    block="".join(source.splitlines(keepends=True)[node.lineno-1:node.end_lineno])
    block=replace_once(block,'        self.respond(200, {}, [\n',
        '''        # The separate purpose key derives from the existing locally
        # protected gateway credential. No signing key crosses the network.
        from hashlib import sha256
        from s3voice_reasoning_native_auth import AuthManager
        key = hmac.new(cfg.gateway_secret.encode("utf-8"),
                       b"s3voice/browser-reasoning/v1", sha256).hexdigest()
        proof = AuthManager(key, expire_seconds=30).generate_token(
            cfg.client_id, cfg.device_id)
        self.respond(200, {}, [
            ("X-S3-Voice-Reasoning-Proof", proof),
''')
    result=login["line_edit"](source,node,block)
    compile(result,"web-auth-candidate","exec")
    return result

def test_web_auth(source, native_source):
    # Execute real unified login WSS gate with the added native proof header.
    import hmac
    import types
    from unittest.mock import patch
    import urllib.request
    import urllib.error
    mod=types.ModuleType("s3voice_reasoning_native_auth")
    exec(compile(native_source,"official-native-auth","exec"),mod.__dict__)
    key=mod.AuthManager
    prior=sys.modules.get(mod.__name__)
    sys.modules[mod.__name__]=mod
    try:
        ws=load_method(source,"ws_auth",{"hmac":hmac,"urllib":__import__("urllib"),"json":json})
        class Fixture:
            def __init__(self):
                self.server=SimpleNamespace(cfg=SimpleNamespace(
                    gateway_secret="CI_ONLY_GATE",device_id="CI_WEB_DEVICE",
                    client_id="CI_WEB_CLIENT",ota="http://upstream:8003/xiaozhi/ota/"))
                self.headers={"X-S3-Gateway-Secret":"CI_ONLY_GATE","X-Forwarded-Method":"GET","X-Forwarded-Uri":"/webui/ws"}
                self.authorized=False
                self.result=None
            def origin_ok(self): return True
            def openwebui_session_active(self): return self.authorized
            def deny(self,status=403): self.result=(status,{})
            def respond(self,status,body,headers): self.result=(status,dict(headers))
        with patch("urllib.request.build_opener") as ota:
            f=Fixture()
            ws(f)
            assert f.result==(403,{})
            ota.assert_not_called()
            f.authorized=True
            response=ota.return_value.open.return_value.__enter__.return_value
            response.status=200
            response.read.return_value=b'{"websocket":{"token":"CI_UPSTREAM_ONLY"}}'
            ws(f)
            assert f.result[0]==200
            derived=hmac.new(b"CI_ONLY_GATE",b"s3voice/browser-reasoning/v1",hashlib.sha256).hexdigest()
            assert key(derived,30).verify_token(f.result[1][PROOF_HEADER],"CI_WEB_CLIENT","CI_WEB_DEVICE")
            assert f.result[1]["X-S3-WS-Authorization"]=="Bearer CI_UPSTREAM_ONLY"
    finally:
        if prior is None: sys.modules.pop(mod.__name__,None)
        else: sys.modules[mod.__name__]=prior
    print("VOICE_REASONING_UNIFIED_AUTH_NATIVE_PROOF_PASS")


def patch_caddy(source):
    """Only adapt the authenticated browser WS route; never replace live config."""
    copy="copy_headers X-S3-WS-Authorization>Authorization X-S3-WS-Device>Device-Id X-S3-WS-Client>Client-Id"
    if source.count(copy)!=1 or PROOF_HEADER in source:
        raise ValueError("CADDY_PROOF_COPY_ANCHOR_MISMATCH")
    at=source.index(copy)
    gate=source.rfind("forward_auth ",0,at)
    route=source.rfind("route {",0,gate)
    if gate<0 or route<0:
        raise ValueError("CADDY_FORWARD_AUTH_ROUTE_MISSING")
    prefix=source[route:gate]
    for name in ("Authorization","Device-Id","Client-Id","X-S3-WS-Authorization",
                 "X-S3-WS-Device","X-S3-WS-Client","X-S3-Gateway-Secret"):
        if prefix.count("request_header -"+name+"\n")!=1:
            raise ValueError("CADDY_ORIGINAL_HEADER_STRIP_MISMATCH")
    if "uri /internal/ws-auth" not in source[gate:at]:
        raise ValueError("CADDY_ORIGINAL_AUTH_ENDPOINT_MISMATCH")
    source=replace_once(source,"request_header -Authorization\n",
        "request_header -"+PROOF_HEADER+"\n"+
        "            request_header -Authorization\n")
    source=replace_once(source,copy,copy+" "+PROOF_HEADER)
    return source

def test_caddy_adapter():
    source=(ROOT/"security"/"isolated-voice-ws.Caddyfile").read_text()
    candidate=patch_caddy(source)
    assert candidate.count(PROOF_HEADER)==2
    # Match actual Caddy directives, not the explanatory header comment.
    def directive(name):
        matches=[i for i,line in enumerate(candidate.splitlines())
                 if line.strip().startswith(name+" ")]
        assert len(matches)==1, name
        return matches[0]
    strip=[i for i,line in enumerate(candidate.splitlines())
           if line.strip()=="request_header -"+PROOF_HEADER]
    assert len(strip)==1 and strip[0]<directive("forward_auth")
    assert directive("forward_auth")<directive("copy_headers")<directive("reverse_proxy")
    assert candidate.replace("request_header -"+PROOF_HEADER+"\n            ","",1).replace(
        "X-S3-WS-Client>Client-Id "+PROOF_HEADER,"X-S3-WS-Client>Client-Id",1)==source
    try:
        patch_caddy(candidate)
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate overlay not rejected")
    print("VOICE_REASONING_CADDY_EXACT_GATE_ADAPTER_PASS")
    return candidate

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--artifact", type=Path, help="new candidate archive under an existing temporary directory")
    args=parser.parse_args()
    if args.artifact is not None:
        if args.artifact.exists() or not args.artifact.parent.is_dir():
            raise ValueError("CANDIDATE_ARTIFACT_PATH_MUST_BE_NEW")
        if args.artifact.suffixes[-2:] != [".tar", ".gz"]:
            raise ValueError("CANDIDATE_ARCHIVE_SUFFIX")
    src=read_official()
    web={name:checked((ROOT/"reuse-route"/name).read_bytes(),sha) for name,sha in WEB.items()}
    server=patch_server(src)
    baseline,app_blob=unified_browser_baseline(web)
    browser=patch_browser(baseline)
    assert 'id="loginForm"' not in browser["index.html"]
    assert "frame-ancestors 'self'" in browser["index.html"]
    test_caddy_adapter()
    print("VOICE_REASONING_UNIFIED_LOGIN_BASELINE_PRESERVED_PASS")
    test_server(server)
    test_proof(server)
    ref=read_web_auth_reference()
    login=runpy.run_path(str(ROOT/"security"/"publish-unified-login.py"))
    auth=patch_web_auth(login["auth_overlay"](ref,ref),ref)
    test_web_auth(auth,src[AUTH_MANAGER])
    # All writes are below an automatically generated candidate-only directory.
    with tempfile.TemporaryDirectory(prefix="s3voice-reasoning-candidate-") as directory:
        root=Path(directory)
        for path,source in server.items():
            dest=root/"server"/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(source,encoding="utf8")
        for path,source in browser.items():
            dest=root/"web"/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(source,encoding="utf8")
        (root/"auth").mkdir()
        (root/"auth"/"webui_auth.py").write_text(auth,encoding="utf8")
        (root/"auth"/"s3voice_reasoning_native_auth.py").write_text(src[AUTH_MANAGER],encoding="utf8")
        subprocess.run(["node","--check",str(root/"web"/"audio-ui.mjs")],check=True)
        subprocess.run(["node","--test",str(ROOT/"test"/"reasoning-candidate.test.mjs")],check=True, env={**__import__("os").environ,"VOICE_REASONING_CANDIDATE":str(root/"web"/"audio-ui.mjs")})
        manifest = {
            "candidate_only": True,
            "upstream_commit": UPSTREAM,
            "official_original_blobs": OFFICIAL,
            "browser_original_blobs": {name:blob(source.encode()) for name,source in baseline.items()},
            "unchanged_unified_login_app_blob": app_blob,
            "original_legacy_browser_blobs": WEB,
            "candidate_blobs": {
                str(file.relative_to(root)): blob(file.read_bytes())
                for file in sorted(root.rglob("*")) if file.is_file()
            },
            "enable_only_after_verified_api_capabilities": {
                "web_reasoning_modes": ["low"],
                "medium_high_none": "disabled unless independently verified",
            },
            "requires_reviewed_server_release_and_rollback": True,
            "requires_live_unified_auth_ast_and_caddy_proof_header_copy_strip": True,
            "requires_private_runtime_policy_and_per_model_api_capability_verification": True,
            "requires_shared_service_maintenance_authorization": True,
            "proof_header": PROOF_HEADER,
            "native_auth_manager_blob": OFFICIAL[AUTH_MANAGER],
            "never_deploy_reference_auth_over_live_source": True,
        }
        (root/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf8")
        if args.artifact is not None:
            # Candidate package contains source overlays and manifest only.
            # The stable checkout and all production paths remain unchanged.
            with tarfile.open(args.artifact,"x:gz") as archive:
                for item in ("server","web","auth","manifest.json"):
                    archive.add(root/item, arcname=item)
            print("VOICE_REASONING_CANDIDATE_ARCHIVE_PASS")
        # No separate runtime, no Docker operation, no live configuration.
    print("VOICE_REASONING_CANDIDATE_ONLY_PASS")

if __name__=="__main__":
    main()
