#!/usr/bin/env python3
"""Execute the actual pinned upstream ToolManager and call dispatcher in CI.
No real model API, production data, credentials or private queries.
"""
import asyncio
import logging
import runpy
import sys
import types
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen
from importlib.metadata import version

HERE=Path(__file__).resolve().parent
m=runpy.run_path(str(HERE/"prepare-search-candidate.py"))
g=m["g"]
assert version("ddgs")=="9.14.4"
from ddgs import DDGS
with DDGS(timeout=5) as search_client:
    assert callable(search_client.text)
old=g["patch_server"](g["read_official"]())
new=m["patch_search"](old)
PIN={
 "plugins_func/register.py":"8b3194ed2b0ee594891ee53bf653d302312d0549",
 "core/providers/tools/base/tool_types.py":"91466fad90618b7583701aca66dd653752555b7a",
 "core/providers/tools/base/tool_executor.py":"7685e7c2d12caae42557e37a00fbd9a89ecf2721",
 "core/providers/tools/base/__init__.py":"7476ddd5503b7e06b3667609a06b91e1293393c6",
 "core/providers/tools/unified_tool_manager.py":"f69a6dc398af59cf0e2b7b37c35e8db8dfde28ac",
 "core/providers/tools/unified_tool_handler.py":"a5d4c3d881cc0964b002a1a01447fa161e9a1d58",
}

def module(name,**attrs):
    obj=types.ModuleType(name)
    obj.__dict__.update(attrs)
    obj.__path__=[]
    sys.modules[name]=obj
    return obj

def fail(*a,**kw):
    raise AssertionError("Unexpected component access")

quiet=logging.Logger("ci")
quiet.disabled=True
for name in ("core","core.providers","core.providers.tools","core.providers.llm","core.providers.llm.openai","core.handle","config","plugins_func"):
    module(name)
module("config.logger",setup_logging=lambda:quiet)
module("plugins_func.loadplugins",auto_import_modules=fail)
for name,klass in (("server_plugins","ServerPluginExecutor"),("server_mcp","ServerMCPExecutor"),("device_iot","DeviceIoTExecutor"),("device_mcp","DeviceMCPExecutor"),("mcp_endpoint","MCPEndpointExecutor")):
    module("core.providers.tools."+name,**{klass:fail})
display=[]
async def show(conn,value):
    display.append(value)
module("core.handle.sendAudioHandle",send_display_message=show)
class LLMProvider: pass
module("core.providers.llm.openai.openai",LLMProvider=LLMProvider)
for path,sha in PIN.items():
    url="https://raw.githubusercontent.com/xinnan-tech/xiaozhi-esp32-server/"+g["UPSTREAM"]+"/main/xiaozhi-server/"+path
    with urlopen(url,timeout=30) as response:
        src=g["checked"](response.read(200001),sha)
    name=path[:-3].replace("/__init__","").replace("/",".")
    obj=module(name)
    obj.__package__=name if path.endswith("__init__.py") else name.rsplit(".",1)[0]
    exec(compile(src,path,"exec"),obj.__dict__)
a=module("core.s3voice_web_search")
exec(compile(new[m["ADAPTER"]],m["ADAPTER"],"exec"),a.__dict__)
from plugins_func.register import Action
from types import SimpleNamespace as NS

a.SEARCH_PYTHON=sys.executable
compile(a.WORKER,"isolated-ddgs-worker","exec")
# Exercise the actual process adapter, with a synthetic subprocess response.
# This validates stdin, environment and bounded execution without public egress.
import json,os,subprocess
with patch.object(a.subprocess,"run") as launch:
    launch.return_value=NS(stdout=b'[{"title":"CI","href":"https://example.org","body":"CI"}]')
    assert a._search("public fixture")[0]["title"]=="CI"
    argv=launch.call_args.args[0];kw=launch.call_args.kwargs
    assert argv==[sys.executable,"-I","-B","-c",a.WORKER]
    assert kw["input"]==b"public fixture" and kw["timeout"]==12 and kw["check"] is True
    assert set(kw["env"])=={"PATH","HOME","LANG"} and kw["cwd"]==kw["env"]["HOME"]
    assert kw["stderr"]==subprocess.DEVNULL
    assert not os.path.exists(kw["cwd"])
print("P4_SEARCH_ISOLATED_PROCESS_CONTRACT_PASS")

def conn(auth=True,enable=True,remote=False):
    return NS(web_reasoning_authorized=auth,web_reasoning_runtime_modes=("low",) if auth else (),
        read_config_from_api=remote,config={"selected_module":{"Intent":"nointent"},
        "Intent":{"nointent":{"type":"nointent"}},"s3voice_web_search":{"enabled":enable}},
        intent=None,intent_type="nointent",llm=LLMProvider(),func_handler=None)

init=g["load_method"](new[m["CONNECTION"]],"_initialize_intent",{})
good=conn();other=conn(False);disabled=conn(enable=False);remote=conn(remote=True)
for c in (good,other,disabled,remote): init(c)
assert good.intent_type=="function_call" and good.web_search_active
assert all(c.intent_type=="nointent" and c.func_handler is None and not hasattr(c,"web_search_active") for c in (other,disabled,remote))
assert good.config["selected_module"]["Intent"]=="nointent"
assert [f["function"]["name"] for f in good.func_handler.get_functions()]==["web_search"]
assert not a.authorized(other)
print("P4_SEARCH_BROWSER_ONLY_ACTIVATION_PASS")

calls=[]
def search(query):
    calls.append(query)
    return [{"title":"Synthetic public title","href":"https://example.org/public","body":"Public fixture"},
            {"title":"deny","href":"file:///etc/passwd","body":"invalid"}]

async def tests():
    h=good.func_handler
    async def invoke(name="web_search",args='{"query":"public fixture"}',c=good):
        return await h.handle_llm_function_call(c,{"name":name,"arguments":args})
    with patch.object(a,"_search",search):
        denied=await invoke(c=other)
        assert denied.result==a.FAILURE and calls==[]
        denied=await invoke("extract_content")
        assert denied.result==a.FAILURE and calls==[]
        good.web_reasoning_authorized=False
        denied=await invoke()
        assert denied.result==a.FAILURE and calls==[]
        good.web_reasoning_authorized=True
        result=await invoke()
        assert result.action==Action.REQLLM and "https://example.org/public" in result.result
        assert "file://" not in result.result and len(calls)==1
        assert (await invoke()).result==a.FAILURE and len(calls)==1
        h.new_turn()
        assert (await invoke(args='{"query":"public","url":"https://example.org"}')).result==a.FAILURE and len(calls)==1
        h.new_turn()
        assert (await invoke()).action==Action.REQLLM and len(calls)==2
    h.new_turn()
    def broken(query):
        raise RuntimeError("private synthetic error")
    with patch.object(a,"_search",broken):
        result=await invoke()
        assert result.result==a.FAILURE and "private synthetic" not in result.result
    assert all(x=="% web_search" for x in display)
    await h.cleanup()
asyncio.run(tests())
print("P4_SEARCH_NATIVE_DISPATCH_ALLOWLIST_FAILURE_BUDGET_PASS")

# Existing native reasoning transport test also confirms tool stream kwargs.
g["test_server"](old)
# Verify the exact candidate's SDK request still takes the native path.
sdk_calls=[]
class Stream(list):
    def close(self): pass
def create(**kw):
    sdk_calls.append(kw)
    return Stream([NS(choices=[NS(delta=NS(content=None,tool_calls=[NS(id="ci-tool")]))])])
llm=NS(model_name="CI",max_tokens=256,temperature=None,top_p=None,frequency_penalty=None,
       web_reasoning_modes=("low",),normalize_dialogue=lambda d:d,
       _apply_thinking_disabled=lambda p:None,client=NS(chat=NS(completions=NS(create=create))))
method=g["load_method"](new[g["PROVIDER"]],"response_with_functions",{"CompletionUsage":type("Usage",(),{})})
out=list(method(llm,"CI",[],functions=good.func_handler.get_functions(),reasoning_effort="low"))
assert out[0][1][0].id=="ci-tool" and sdk_calls[0]["reasoning_effort"]=="low"
assert sdk_calls[0]["tools"][0]["function"]["name"]=="web_search"
print("P4_SEARCH_NATIVE_TOOL_STREAM_REASONING_PASS")
print("P4_SEARCH_REAL_PROVIDER_AND_VPS_ACCEPTANCE_PENDING")
