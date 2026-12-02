#!/usr/bin/env python3
"""Build an isolated, byte-pinned XiaoZhi reasoning configuration adapter.

Only build under a new temporary directory; never writes production paths.
Original provider, connection, hello/listen handlers and browser audio pipeline
are retained; the delta is an opt-in session setting and SDK parameter mapping.
"""
import argparse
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
}
WEB = {
    "index.html": "63e66162621bfa51110dc3d3870d8743792b80f6",
    "app.css": "7adccdb929c74215fb96cf85fda03767beb82312",
    "audio-ui.mjs": "aa8611b1617c4090f5f41ba10b82a99b3c4e04fe",
}
ROOT = Path(__file__).resolve().parent.parent
PROVIDER, CONNECTION, HELLO, LISTEN = OFFICIAL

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
        '            request_params["reasoning_effort"] = effort\n')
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
    p[CONNECTION] = x
    x = p[HELLO]
    x = replace_once(x, '    await conn.websocket.send(json.dumps(conn.welcome_msg))\n',
        '''    # Negotiate only for clients explicitly requesting the optional setting.
    if isinstance(features, dict) and features.get("s3voice_reasoning") is True:
        from core.providers.llm.openai.openai import LLMProvider
        modes = ()
        if (not conn.read_config_from_api and isinstance(conn.llm, LLMProvider)
                and conn.config.get("selected_module", {}).get("Intent") == "nointent"):
            modes = conn.llm.web_reasoning_modes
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
            if modes and msg_json.get("session_id") == conn.session_id:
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
    for path, source in p.items():
        compile(source, path, "exec")
    return p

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
});
function confirmReasoning(state, message) {
  if (!reasoningSelect || !state.reasoningPending || message.session_id !== state.sessionId ||
      !state.reasoningModes?.includes(message.effective)) return;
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
    # Exercise the actual listen handler branch. No ASR/TTS calls on updates.
    update = load_method(p[LISTEN],"handle",{"Dict":dict,"Any":object,"json":json})
    class WS:
        def __init__(self): self.messages=[]
        async def send(self, raw): self.messages.append(json.loads(raw))
    a=SimpleNamespace(session_id="A",websocket=WS(),web_reasoning_modes=("low","medium","high"),web_reasoning_effort="low")
    b=SimpleNamespace(session_id="B",websocket=WS(),web_reasoning_modes=("low","medium","high"),web_reasoning_effort="low")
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
        def conn(sid, mode="nointent", remote=False):
            return SimpleNamespace(session_id=sid, websocket=WS(),
                llm=shared, read_config_from_api=remote,
                config={"selected_module":{"Intent":mode}},
                welcome_msg={"type":"hello","session_id":sid},
                logger=SimpleNamespace(bind=lambda **kw:SimpleNamespace(debug=lambda s:None)))
        a0,b0,d0,remote=conn("A"),conn("B"),conn("4B"),conn("R",remote=True)
        async def greet():
            await hello(a0,{"features":{"s3voice_reasoning":True},"reasoning_effort":"high"})
            await hello(b0,{"features":{"s3voice_reasoning":True},"reasoning_effort":"none"})
            await hello(d0,{"features":{"mcp":False}})
            await hello(remote,{"features":{"s3voice_reasoning":True},"reasoning_effort":"low"})
        asyncio.run(greet())
        assert a0.web_reasoning_effort=="high" and b0.web_reasoning_effort=="low"
        assert a0.websocket.messages[0]["s3voice_reasoning"]["effective"]=="high"
        assert b0.websocket.messages[0]["s3voice_reasoning"]["effective"]=="low"
        assert d0.websocket.messages == [{"type":"hello","session_id":"4B"}]
        assert not hasattr(d0,"web_reasoning_effort")
        assert remote.websocket.messages[0]["s3voice_reasoning"] == {"modes":[],"effective":None}
        assert shared.web_reasoning_modes==("low","medium","high")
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
    browser=patch_browser(web)
    test_server(server)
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
        subprocess.run(["node","--check",str(root/"web"/"audio-ui.mjs")],check=True)
        subprocess.run(["node","--test",str(ROOT/"test"/"reasoning-candidate.test.mjs")],check=True, env={**__import__("os").environ,"VOICE_REASONING_CANDIDATE":str(root/"web"/"audio-ui.mjs")})
        manifest = {
            "candidate_only": True,
            "upstream_commit": UPSTREAM,
            "official_original_blobs": OFFICIAL,
            "browser_original_blobs": WEB,
            "candidate_blobs": {
                str(file.relative_to(root)): blob(file.read_bytes())
                for file in sorted(root.rglob("*")) if file.is_file()
            },
            "enable_only_after_verified_api_capabilities": {
                "web_reasoning_modes": ["low"],
                "medium_high_none": "disabled unless independently verified",
            },
            "requires_reviewed_server_release_and_rollback": True,
        }
        (root/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf8")
        if args.artifact is not None:
            # Candidate package contains source overlays and manifest only.
            # The stable checkout and all production paths remain unchanged.
            with tarfile.open(args.artifact,"x:gz") as archive:
                for item in ("server","web","manifest.json"):
                    archive.add(root/item, arcname=item)
            print("VOICE_REASONING_CANDIDATE_ARCHIVE_PASS")
        # No separate runtime, no Docker operation, no live configuration.
    print("VOICE_REASONING_CANDIDATE_ONLY_PASS")

if __name__=="__main__":
    main()
