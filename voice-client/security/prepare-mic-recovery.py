#!/usr/bin/env python3
"""One-file candidate: preserve the existing PCM, Opus, WebSocket and TTS.
Gate the connection on real local frames; bounded native audio recovery.
"""
import argparse
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
g=runpy.run_path(str(HERE/"prepare-reasoning-candidate.py"))
replace=g["replace_once"]

def baseline():
    web={n:g["checked"]((g["ROOT"]/"reuse-route"/n).read_bytes(),h) for n,h in g["WEB"].items()}
    src,_=g["unified_browser_baseline"](web)
    return g["patch_browser"](src)["audio-ui.mjs"]

def patch(x):
    x=replace(x,'async function openVoice() {','''// Native AudioContext.resume may wait indefinitely during an interruption.
// Keep the original user gesture and retry only once after mic permission.
async function ensureAudioRunning(state) {
  if (state.cancelled || state.ctx.state === "closed") return false;
  if (state.ctx.state === "running") return true;
  let timer;
  try {
    await Promise.race([
      state.ctx.resume().catch(()=>{}),
      new Promise(resolve=>{timer=setTimeout(resolve,2000);})
    ]);
    return !state.cancelled && state.ctx.state === "running";
  } finally { clearTimeout(timer); }
}
function captureState(state) {
  const track = state.stream?.getAudioTracks()[0];
  const ctx = ["running","suspended","interrupted","closed"].includes(state.ctx?.state)
    ? state.ctx.state : "unknown";
  const input = !track ? "missing" : track.readyState !== "live" ? "ended"
    : !track.enabled ? "disabled" : track.muted ? "muted" : "live";
  return ctx + "/" + input;
}
function waitLocalFrame(state) {
  if (state.cancelled) return Promise.resolve(false);
  return new Promise(resolve=>{
    const done = ok=>{
      clearTimeout(state.captureTimer);
      state.captureTimer = null;
      state.captureDone = null;
      resolve(ok);
    };
    state.captureDone = done;
    state.captureTimer = setTimeout(()=>done(false),1800);
    state.processor.port.postMessage({type:"start"});
  });
}
async function verifyLocalCapture(state) {
  if (await ensureAudioRunning(state) && await waitLocalFrame(state)) return true;
  if (state.cancelled || !await ensureAudioRunning(state)) return false;
  // Reconnect the existing native input once; no new permission request,
  // audio context, codec or background microphone. No audio is retained.
  state.source.disconnect();
  state.source.connect(state.processor);
  return await waitLocalFrame(state);
}
async function openVoice() {''')
    x=replace(x,'    const resumePromise = state.ctx.resume();',
        '    // Start during the original gesture; handle rejection immediately.\\n'.replace("\\n","\n")+
        '    state.ctx.resume().catch(()=>{});')
    x=replace(x,'''    await resumePromise;
    if (state.cancelled) return;
    if (state.ctx.state === "suspended") throw new Error("AUDIO_CONTEXT_SUSPENDED");''',
        '''    const running = await ensureAudioRunning(state);
    if (state.cancelled) return;
    if (!running) throw new Error("AUDIO_CONTEXT_SUSPENDED");''')
    x=replace(x,'''      if (state.cancelled || !state.ready || state.speaking || event.data?.type !== "frame") return;''',
        '''      if (state.cancelled || event.data?.type !== "frame") return;
      const pcm = event.data.data;
      const track = state.stream?.getAudioTracks()[0];
      if (!(pcm instanceof Int16Array) || pcm.length !== 960 ||
          state.ctx.state !== "running" || !track || track.readyState !== "live" ||
          !track.enabled || track.muted) return;
      // Accept silence as a valid capture frame, not as speech. Before
      // authentication this local proof is discarded, never sent or stored.
      state.captureDone?.(true);
      if (!state.ready || state.speaking) return;''')
    x=replace(x,'''    state.stage = "websocket";
    status("麦克风就绪，正在连接语音服务器…");''',
        '''    state.stage = "capture";
    status("正在确认麦克风音频帧…");
    const captured = await verifyLocalCapture(state);
    if (state.cancelled) return;
    if (!captured) {
      const detail = captureState(state);
      stopVoice(state);
      status("麦克风启动失败（" + detail + "），已释放音频资源");
      return;
    }
    state.stage = "websocket";
    status("麦克风就绪，正在连接语音服务器…");''')
    x=replace(x,'''          if (!state.cancelled && state.ready && state.sent === 0)
            status("已建立语音会话，但麦克风没有输出音频帧");''',
        '''          if (!state.cancelled && state.ready && state.sent === 0 && !state.speaking) {
            const detail = captureState(state);
            stopVoice(state);
            status("麦克风音频中断（" + detail + "），已释放音频资源");
          }''')
    x=replace(x,'''  clearTimeout(state.inputTimer);
  state.helloTimer = null;''',
        '''  clearTimeout(state.inputTimer);
  state.captureDone?.(false);
  clearTimeout(state.captureTimer);
  state.helloTimer = null;''')
    # No changes to scheduler, codec, device settings, reasoning, or backend.
    return x

def patch_clock(x):
    """Apply only to the exact first recovery candidate; retain v1 for rollback."""
    x=replace(x,'  return ctx + "/" + input;',
        '  return ctx + "/" + input + "/clock:" + (state.captureClock || "unknown");')
    x=replace(x,'''    const done = ok=>{
      clearTimeout(state.captureTimer);''',
        '''    const before = state.ctx.currentTime;
    const done = ok=>{
      if (!ok && !state.cancelled) {
        const delta = state.ctx.currentTime - before;
        state.captureClock = Number.isFinite(delta) ? (delta > 0 ? "advancing" : "stalled") : "unknown";
      }
      clearTimeout(state.captureTimer);''')
    x=replace(x,'''async function verifyLocalCapture(state) {
  if (await ensureAudioRunning(state) && await waitLocalFrame(state)) return true;
  if (state.cancelled || !await ensureAudioRunning(state)) return false;''',
        '''// WebKit #263627: running can be reported while currentTime is frozen.
async function boundedContextCall(state, method) {
  let timer;
  try {
    return await Promise.race([
      state.ctx[method]().then(()=>!state.cancelled,()=>false),
      new Promise(resolve=>{timer=setTimeout(()=>resolve(false),2000);})
    ]);
  } finally { clearTimeout(timer); }
}
async function verifyLocalCapture(state) {
  if (await ensureAudioRunning(state) && await waitLocalFrame(state)) return true;
  if (state.cancelled || !await ensureAudioRunning(state)) return false;
  if (state.captureClock === "stalled") {
    // No socket exists yet; do not interrupt playback or a live request.
    if (!await boundedContextCall(state,"suspend") || state.cancelled ||
        state.ctx.state !== "suspended") return false;
    if (!await boundedContextCall(state,"resume") || state.cancelled ||
        state.ctx.state !== "running") return false;
  }''')
    return x

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    a.output.write_text(patch_clock(patch(baseline())),encoding="utf8")
    print("P3_MIC_ONE_FILE_CANDIDATE_PASS")

if __name__=="__main__":
    main()
