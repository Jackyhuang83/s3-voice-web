#!/usr/bin/env python3
"""Isolated, source-pinned UI integration using Open WebUI's native Voice tab.

No production writes, no backend or audio implementation, no new service.
The only iframe destination is the existing same-origin authenticated /webui/.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
from urllib.request import urlopen

UPSTREAM = "926f826eaef6179c092a936eede6c7363e425975"
CHAT = "src/lib/components/chat/"
OFFICIAL = {
    CHAT+"MessageInput.svelte": "d0ca554e366fdecdc3f7a16b8906ffb264ffd25c",
    CHAT+"MessageInput/CallPanel.svelte": "d9a02246d74a926f9f831ea22803635101e1d913",
    CHAT+"Tabs.svelte": "e15ae3cb4f61c386079c0813f39e0d044e289b0b",
}
VOICE = {
    "index.html": "63e66162621bfa51110dc3d3870d8743792b80f6",
    "app.js": "583c41bcada88c61eba233b7816def1d51ef5b8b",
    "app.css": "7adccdb929c74215fb96cf85fda03767beb82312",
    "audio-ui.mjs": "aa8611b1617c4090f5f41ba10b82a99b3c4e04fe",
}
ROOT = Path(__file__).resolve().parent.parent

def blob(data):
    return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()

def checked(data, sha):
    if blob(data) != sha:
        raise ValueError("SOURCE_BLOB_MISMATCH")
    return data.decode("utf-8")

def replace_once(s, old, new):
    if s.count(old) != 1:
        raise ValueError("SOURCE_ANCHOR_MISMATCH")
    return s.replace(old, new, 1)

def official_sources():
    out = {}
    for path, sha in OFFICIAL.items():
        url = "https://raw.githubusercontent.com/open-webui/open-webui/"+UPSTREAM+"/"+path
        with urlopen(url, timeout=30) as response:
            data = response.read(500001)
        if len(data) > 500000:
            raise ValueError("UPSTREAM_FILE_TOO_LARGE")
        out[path] = checked(data, sha)
    return out

def patch(sources, voice):
    out = dict(sources)
    # Preserve the native input controls, RBAC, and model selection guard.
    key=CHAT+"MessageInput.svelte"
    s=out[key]
    old="""($_user?.role === 'admin' || ($_user?.permissions?.chat?.call ?? true)) &&
		(callActive ||
			$config?.audio?.realtime?.enabled ||
			($config?.audio?.stt?.engine !== 'web' &&
				($_user?.role === 'admin' || ($_user?.permissions?.chat?.stt ?? true))));"""
    new="""($_user?.role === 'admin' || ($_user?.permissions?.chat?.call ?? true));"""
    s=replace_once(s,old,new)
    # Use the native Voice store/tab; the embedded XiaoZhi client will
    # request microphone permission on its own explicit Start click.
    start=s.index("if ($config?.audio?.realtime?.enabled) {",s.index("<!-- {$i18n.t('Call')} -->"))
    end=s.index("aria-label={callActive",start)
    old=s[start:end]
    if "navigator.mediaDevices.getUserMedia" not in old or not old.rstrip().endswith("}}"):
        raise ValueError("VOICE_BUTTON_ANCHOR_MISMATCH")
    indent=s[s.rfind("\n",0,start)+1:start]
    close_indent=indent[:-1]
    s=s[:start]+"voiceCall.set(true);\n"+indent+"showTabs.set('voice');\n"+close_indent+"}}\n"+close_indent+s[end:]
    out[key]=s

    key=CHAT+"MessageInput/CallPanel.svelte"
    s=out[key]
    # Retain existing component props/dispatcher contract with Tabs; use
    # the already-working voice page instead of a second audio engine.
    s=replace_once(s,"export let eventTarget: EventTarget;", "export let eventTarget: EventTarget;\n\texport let active = false;")
    a=s.index("\tonMount(() => {")
    b=s.index("</script>",a)
    s=s[:a]+"""\tonMount(() => {
		callMode = 'xiaozhi';
		started = true;
	});
"""+s[b:]
    a=s.index("{#if started}")
    s=s[:a]+'''{#if started && active}
	<section class="flex h-full min-h-0 w-full flex-col" aria-label="连续语音">
		<div class="flex shrink-0 items-center justify-between px-3 py-2">
			<span class="text-sm font-medium">连续语音</span>
			<button type="button" class="rounded-lg px-3 py-1 text-sm" on:click={close} aria-label="关闭连续语音">关闭</button>
		</div>
		<iframe
			src="/webui/"
			title="S3-Voice 连续语音"
			class="min-h-0 w-full flex-1 border-0"
			allow="microphone 'self'"
			sandbox="allow-scripts allow-same-origin allow-forms"
			referrerpolicy="no-referrer"
		></iframe>
	</section>
{/if}
'''
    # No native TTS/Realtime connection should start for this panel.
    for line in [
        "\timport { config, voiceCall } from '$lib/stores';",
        "\timport CallOverlay from './CallOverlay.svelte';",
        "\timport BridgeCallOverlay from './CallOverlay/BridgeCallOverlay.svelte';",
        "\timport { toast } from 'svelte-sonner';",
        "\tconst i18n = getContext<any>('i18n');",
    ]:
        s=replace_once(s,line,"\timport { voiceCall } from '$lib/stores';" if "config, voiceCall" in line else "")
    s=replace_once(s,"createEventDispatcher, getContext, onMount","createEventDispatcher, onMount")
    out[key]=s

    key=CHAT+"Tabs.svelte"
    out[key]=replace_once(out[key],"<CallPanel\n\t\t\t\t\t\t{bridge}",
        "<CallPanel\n\t\t\t\t\t\tactive={panelVisible && visibleTabIds.has(tab.id)}\n\t\t\t\t\t\t{bridge}")

    # Existing voice page: only same-origin framing and hide the redundant
    # back link when embedded. Retain standalone fallback and all auth/audio.
    child=dict(voice)
    child["index.html"]=replace_once(child["index.html"],"frame-ancestors 'none'","frame-ancestors 'self'")
    child["app.js"]=replace_once(child["app.js"],"  const el = id => document.getElementById(id);",
        """  if (window.self !== window.top) {
    document.querySelector(".back")?.setAttribute("hidden", "");
  }
  const el = id => document.getElementById(id);""")
    return out,child

def test(sources,voice,out,child):
    assert set(out)==set(sources) and set(child)==set(voice)
    assert child["audio-ui.mjs"]==voice["audio-ui.mjs"]
    assert child["app.css"]==voice["app.css"]
    assert child["index.html"].replace("frame-ancestors 'self'","frame-ancestors 'none'")==voice["index.html"]
    assert child["app.js"].replace('  if (window.self !== window.top) {\n    document.querySelector(".back")?.setAttribute("hidden", "");\n  }\n',"",1)==voice["app.js"]
    panel=out[CHAT+"MessageInput/CallPanel.svelte"]
    assert panel.count('src="/webui/"')==1
    assert '{#if started && active}' in panel
    assert 'allow="microphone \'self\'"' in panel
    assert 'allow-top-navigation' not in panel and 'allow-popups' not in panel
    assert 'bridge.connect(' not in panel and 'getUserMedia' not in panel
    assert "voiceCall.set(false)" in panel
    tabs=out[CHAT+"Tabs.svelte"]
    assert "active={panelVisible && visibleTabIds.has(tab.id)}" in tabs
    assert tabs.replace("<CallPanel\n\t\t\t\t\t\tactive={panelVisible && visibleTabIds.has(tab.id)}","<CallPanel",1)==sources[CHAT+"Tabs.svelte"]
    ui=out[CHAT+"MessageInput.svelte"]
    assert "($_user?.role === 'admin' || ($_user?.permissions?.chat?.call ?? true));" in ui
    assert "voiceCall.set(true);\n" in ui and "showTabs.set('voice');" in ui
    assert ui.count("Voice Input")==sources[CHAT+"MessageInput.svelte"].count("Voice Input")
    assert ui.count("getUserMedia") < sources[CHAT+"MessageInput.svelte"].count("getUserMedia")
    print("UNIFIED_WEBUI_NATIVE_TAB_AND_VOICE_BASELINE_PASS")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--artifact",type=Path,required=True)
    p.add_argument("--compiler",type=Path,required=True,help="path to installed pinned Svelte compiler package directory")
    args=p.parse_args()
    if args.artifact.exists() or not args.artifact.parent.is_dir():
        raise ValueError("NEW_CANDIDATE_ARCHIVE_REQUIRED")
    if args.artifact.suffixes[-2:] != [".tar",".gz"]:
        raise ValueError("ARCHIVE_SUFFIX")
    sources=official_sources()
    voice={name:checked((ROOT/"reuse-route"/name).read_bytes(),sha) for name,sha in VOICE.items()}
    out,child=patch(sources,voice)
    test(sources,voice,out,child)
    with tempfile.TemporaryDirectory(prefix="s3voice-native-panel-") as directory:
        root=Path(directory)
        for base,files in (("openwebui",out),("voice",child)):
            for name,source in files.items():
                dest=root/base/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_text(source,encoding="utf-8")
        # Parse large upstream Svelte components and compile the actual native
        # CallPanel adapter using the exact Svelte version in upstream lockfile.
        checker=root/"compile.mjs"
        checker.write_text("""import fs from 'node:fs';
import { createRequire } from 'node:module';
const require=createRequire(process.argv[2]+'/package.json');
const {parse,compile}=require('svelte/compiler');
for(const path of process.argv.slice(3)){
  const source=fs.readFileSync(path,'utf8');
  parse(source,{filename:path});
  if(path.endsWith('/CallPanel.svelte')) compile(source,{filename:path,generate:'client'});
}
console.log('UNIFIED_WEBUI_SVELTE_PARSE_AND_PANEL_COMPILE_PASS');
""",encoding="utf-8")
        subprocess.run(["node",str(checker),str(args.compiler.resolve()),*[str(root/"openwebui"/n) for n in out]],check=True)
        subprocess.run(["node","--check",str(root/"voice"/"app.js")],check=True)
        manifest={
            "candidate_only":True,"openwebui_commit":UPSTREAM,
            "original_openwebui_blobs":OFFICIAL,"original_voice_blobs":VOICE,
            "candidate_blobs":{str(f.relative_to(root)):blob(f.read_bytes()) for f in root.rglob("*") if f.is_file() and f!=checker},
            "frame_policy_gate":{
                "path":"/webui/","allow_origin":"same-origin",
                "x_frame_options":"SAMEORIGIN","frame_ancestors":"'self'",
                "actual_header_change_requires_review":True,
                "preserve_other_csp_directives":True,
                "parent_microphone_and_frame_policy_requires_verification":True,
            },
            "existing_voice_auth_required":True,
            "reasoning_candidate_not_included":True,
            "requires_full_openwebui_build_and_browser_acceptance":True,
        }
        (root/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf8")
        with tarfile.open(args.artifact,"x:gz") as archive:
            for item in ("openwebui","voice","manifest.json"):
                archive.add(root/item,arcname=item)
    print("UNIFIED_WEBUI_CANDIDATE_ARCHIVE_PASS")

if __name__=="__main__":
    main()
