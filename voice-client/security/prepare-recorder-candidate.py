#!/usr/bin/env python3
"""Pin and bundle upstream Recorder, adapt only its PCM callback to XiaoZhi.
No independent capture graph, PCM conversion or audio packet scheduler.
"""
import argparse
import runpy
from pathlib import Path

HERE=Path(__file__).resolve().parent
g=runpy.run_path(str(HERE/"prepare-mic-recovery.py"))
r=g["replace"]
VENDOR=HERE.parent/"vendor"
PIN="74180842defbcf1cf3c8bccabceb3cc0faed5b6f"

def previous():
    return g["patch_clock"](g["patch"](g["baseline"]()))

def candidate():
    # Preserve the exact upstream bytes and MIT notice, configure privacy
    # using the upstream public API before creating a Recorder instance.
    core=g["g"]["checked"]((VENDOR/"recorder-core.js").read_bytes(),"2a5a5bc390e0a30cc08c74a8bf030ecd97f8a865")
    license=g["g"]["checked"]((VENDOR/"RECORDER-MIT-LICENSE").read_bytes(),"17a8439c3cb179b548486491c246d58ba8e8e40e")
    assert "*/" not in license
    x=g["baseline"]()
    x=r(x,'async function openVoice() {','''// Upstream Recorder handles capture and resampling. Use its public
// sourceStream/runningContext API; preserve the original AEC constraints.
const RecorderCore = window.Recorder;
RecorderCore.TrafficImgUrl = "";
RecorderCore.CLog = ()=>{};
let audioClosing = null;
function closeRecorderContext(ctx) {
  const pending = (async()=>{
    try {
      if (ctx.state !== "closed") await ctx.close();
      RecorderCore.CloseNewCtx(ctx);
      return ctx.state === "closed";
    } catch { return false; }
  })();
  audioClosing = pending;
  pending.then(ok=>{ if (ok && audioClosing === pending) audioClosing = null; });
}
function attachRecorder(state, onFrame) {
  let chunk = null, clearIndex = 0, paused = false, closed = false;
  const rec = RecorderCore({
    type:"unknown", sourceStream:state.stream, runningContext:state.ctx,
    disableEnvInFix:true,
    onProcess(buffers, level, duration, rate, newBufferIdx) {
      if (state.cancelled || closed || paused) return;
      try {
        // Follow upstream realtime PCM example: release preceding buffers.
        for (let i=clearIndex; i<newBufferIdx; i++) buffers[i]=null;
        clearIndex=newBufferIdx;
        // SampleData also provides frame alignment; only slice its output
        // into the already-required 960 samples / 60ms Opus input format.
        if (chunk) chunk.index=0;
        chunk=RecorderCore.SampleData(buffers.slice(newBufferIdx),rate,16000,chunk,{frameSize:960});
        const pcm=chunk.data;
        chunk.data=null;
        if (chunk.sampleRate!==16000 || !(pcm instanceof Int16Array) || pcm.length%960) {
          status("Recorder 音频格式不匹配"); stopVoice(state); return;
        }
        for (let i=0; i<pcm.length && !state.cancelled && !paused; i+=960)
          onFrame({data:{type:"frame",data:pcm.subarray(i,i+960)}});
      } catch { status("Recorder 音频采集异常"); stopVoice(state); }
    }
  });
  // Map the existing half-duplex session control to Recorder's documented
  // pause/resume/close methods; no worklet or custom microphone graph.
  state.processor={
    port:{postMessage(message) {
      if (closed || state.cancelled) return;
      if (message.type==="stop" && !paused) { paused=true;chunk=null;rec.pause(); }
      else if (message.type==="start" && paused) { chunk=null;paused=false;rec.resume(); }
    }},
    disconnect() {
      if (closed) return;
      closed=true;chunk=null;rec.close();
    }
  };
  return rec;
}
async function openVoice() {''')
    x=r(x,'''  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia ||
      !window.AudioWorkletNode) throw new Error("需要 Safari 的 HTTPS 麦克风权限");''',
        '''  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia)
    throw new Error("需要 HTTPS 麦克风权限");
  if (audioClosing) { status("上次音频资源尚未释放，请稍后开始"); return; }''')
    x=r(x,'''    // Worklet already converts the native browser rate to 16k.
    // Resume inside the user's original tap, before async WASM loading.
    state.ctx = new AudioContext({latencyHint:"interactive"});
    const resumePromise = state.ctx.resume();''',
        '''    // Public Recorder lifecycle API creates the one context for both
    // capture and playback inside the original user gesture.
    state.ctx = RecorderCore.GetContext(true);
    if (!state.ctx) throw new Error("AUDIO_CONTEXT_SUSPENDED");
    const resumePromise = state.ctx.resume().catch(()=>{});''')
    x=r(x,'''    await resumePromise;
    if (state.cancelled) return;
    if (state.ctx.state === "suspended") throw new Error("AUDIO_CONTEXT_SUSPENDED");
    status("正在启动录音处理器…");
    await state.ctx.audioWorklet.addModule("/webui/audio-worklet.js");
    // Safari tab backgrounding or logout during Worklet loading must not
    // create an orphan microphone processor or a new WebSocket afterwards.
    if (state.cancelled) return;
    state.processor = new AudioWorkletNode(state.ctx,"s3-voice-mic");
    state.processor.port.onmessage = (event) => {
      if (state.cancelled || !state.ready || state.speaking || event.data?.type !== "frame") return;''',
        '''    let resumeTimer;
    try {
      await Promise.race([resumePromise,new Promise(resolve=>{resumeTimer=setTimeout(resolve,2000);})]);
    } finally { clearTimeout(resumeTimer); }
    if (state.cancelled) return;
    if (state.ctx.state !== "running") throw new Error("AUDIO_CONTEXT_SUSPENDED");
    status("正在启动 Recorder 采集…");
    const onFrame = (event) => {
      if (state.cancelled || event.data?.type !== "frame") return;
      const track=state.stream?.getAudioTracks()[0];
      if (!track || track.readyState!=="live" || !track.enabled || track.muted ||
          state.ctx.state!=="running") return;
      if (state.captureDone && state.ctx.currentTime>state.captureClockStart)
        state.captureDone(true);
      if (!state.ready || state.speaking) return;''')
    x=r(x,'''    state.source = state.ctx.createMediaStreamSource(state.stream);
    state.quiet = state.ctx.createGain();
    state.quiet.gain.value = 0;
    state.source.connect(state.processor);
    state.processor.connect(state.quiet);
    state.quiet.connect(state.ctx.destination);''',
        '''    state.stage = "capture";
    const rec=attachRecorder(state,onFrame);
    // sourceStream is supplied; open is the documented local connection API.
    await new Promise((resolve,reject)=>{
      rec.open(resolve,()=>reject(new Error("RECORDER_OPEN_FAILED")));
    });
    if (state.cancelled) return;
    const captured=await new Promise(resolve=>{
      state.captureClockStart=state.ctx.currentTime;
      const done=ok=>{
        clearTimeout(state.captureTimer);
        state.captureDone=null;
        resolve(ok);
      };
      state.captureDone=done;
      state.captureTimer=setTimeout(()=>done(false),3500);
      rec.start();
    });
    if (state.cancelled) return;
    if (!captured) {
      const clock=state.ctx.currentTime>state.captureClockStart?"advancing":"stalled";
      stopVoice(state);
      status("Recorder 麦克风启动失败（clock:"+clock+"），已释放音频资源");
      return;
    }''')
    x=r(x,'''          if (!state.cancelled && state.ready && state.sent === 0)
            status("已建立语音会话，但麦克风没有输出音频帧");''',
        '''          if (!state.cancelled && state.ready && state.sent === 0 && !state.speaking) {
            stopVoice(state);
            status("Recorder 音频中断，已释放音频资源");
          }''')
    x=r(x,'''  clearTimeout(state.inputTimer);
  state.helloTimer = null;''','''  clearTimeout(state.inputTimer);
  state.captureDone?.(false);
  clearTimeout(state.captureTimer);
  state.helloTimer = null;''')
    x=r(x,'''  if (state.ctx) state.ctx.close().catch(()=>{});''',
        '''  if (state.ctx) closeRecorderContext(state.ctx);''')
    return "/* Pinned upstream Recorder MIT notice\n"+license+"\n*/\n"+core+"\n;\n"+x

def wake_lock_candidate():
    """Only connect the official screen lock API to the existing call lifecycle."""
    x=candidate()
    x=r(x,'async function openVoice() {','''// BEGIN NATIVE SCREEN WAKE LOCK (foreground voice session only)
async function requestVoiceWakeLock(state) {
  if (current !== state || state.cancelled || !state.ready || document.hidden ||
      state.wakeLockStatus) return;
  if (typeof navigator.wakeLock?.request !== "function") {
    state.wakeLockStatus = "unsupported";
    return;
  }
  state.wakeLockStatus = "pending";
  try {
    const sentinel = await navigator.wakeLock.request("screen");
    // A permission response may arrive after stop/logout/background/new call.
    if (current !== state || state.cancelled || !state.ready || document.hidden) {
      await sentinel.release();
      return;
    }
    state.screenWakeLock = sentinel;
    state.wakeLockStatus = sentinel.released ? "released" : "active";
    sentinel.addEventListener("release", () => {
      if (state.screenWakeLock === sentinel) {
        state.screenWakeLock = null;
        state.wakeLockStatus = "released";
      }
      // Respect OS power-saving decisions; do not keep forcing a new lock.
    }, {once:true});
  } catch {
    if (current === state && !state.cancelled) state.wakeLockStatus = "unavailable";
  }
}
function releaseVoiceWakeLock(state) {
  const sentinel = state.screenWakeLock;
  state.screenWakeLock = null;
  state.wakeLockStatus = "released";
  if (sentinel && !sentinel.released) {
    // Native release is independent of the microphone and must not block stop.
    try { void sentinel.release().catch(()=>{}); } catch {}
  }
}
// END NATIVE SCREEN WAKE LOCK
async function openVoice() {''')
    x=r(x,'''    (state.received ? " · 收到音频 " + state.received + " 帧" : "");''',
        '''    (state.received ? " · 收到音频 " + state.received + " 帧" : "") +
    (state.ready ? ({
      pending:" · 屏幕常亮申请中", active:" · 屏幕常亮",
      released:" · 屏幕常亮已释放", unavailable:" · 屏幕常亮不可用",
      unsupported:" · 浏览器不支持常亮"
    }[state.wakeLockStatus] || "") : "");''')
    x=r(x,'''        state.ready = true;
        state.sessionId = message.session_id;''',
        '''        state.ready = true;
        void requestVoiceWakeLock(state);
        state.sessionId = message.session_id;''')
    x=r(x,'''  state.cancelled = true;
  state.ready = false;''',
        '''  state.cancelled = true;
  state.ready = false;
  releaseVoiceWakeLock(state);''')
    # Keep the existing visibilitychange stop policy. The browser can also
    # navigate away via pagehide; do not retain a lock on a cached page.
    x=r(x,'''document.addEventListener("visibilitychange",()=>{''',
        '''window.addEventListener("pagehide",()=>{ if(current) stopVoice(current); });
document.addEventListener("visibilitychange",()=>{''')
    return x

def lifecycle_candidate():
    """Use Recorder's native microphone lifecycle; keep the public shared context."""
    x=wake_lock_candidate()
    x=r(x,'// Upstream Recorder handles capture and resampling. Use its public\n// sourceStream/runningContext API; preserve the original AEC constraints.',
        '// Recorder owns microphone open/start/close; shared playback context uses\n// its documented runningContext API. Preserve the existing AEC constraints.')
    x=r(x,'    type:"unknown", sourceStream:state.stream, runningContext:state.ctx,\n',
        '    type:"unknown", runningContext:state.ctx,\n'
        '    audioTrackSet:{echoCancellation:true,noiseSuppression:true,channelCount:1},\n')
    x=r(x,'''      RecorderCore.CloseNewCtx(ctx);
      return ctx.state === "closed";''',
        '''      RecorderCore.CloseNewCtx(ctx);
      // Release remaining global resources only after the sole context closes.
      // The existing audioClosing gate prevents a new open during this step.
      RecorderCore.Destroy();
      return ctx.state === "closed";''')
    x=r(x,'''    const stream = navigator.mediaDevices.getUserMedia({
      audio: {echoCancellation:true,noiseSuppression:true,channelCount:1}
    });
    // Public Recorder lifecycle API creates the one context for both
    // capture and playback inside the original user gesture.
    state.ctx = RecorderCore.GetContext(true);
    if (!state.ctx) throw new Error("AUDIO_CONTEXT_SUSPENDED");
    const resumePromise = state.ctx.resume().catch(()=>{});
    state.stream = await stream;
    if (state.cancelled) {
      state.stream.getTracks().forEach(track=>track.stop());
      return;
    }''',
        '''    // Recorder.open owns getUserMedia and its native cancellation lock.
    // Invoke it synchronously in the click handler, before any await.
    state.ctx = RecorderCore.GetContext(true);
    if (!state.ctx) throw new Error("AUDIO_CONTEXT_SUSPENDED");
    state.ctx.resume().catch(()=>{});
    let onFrame = ()=>{};
    const rec=attachRecorder(state,event=>onFrame(event));
    await new Promise((resolve,reject)=>{
      rec.open(resolve,()=>reject(new Error("RECORDER_OPEN_FAILED")));
    });
    // Upstream close cancels pending open and disposes late permission streams.
    if (state.cancelled) return;
    if (!RecorderCore.IsOpen()) throw new Error("RECORDER_OPEN_FAILED");
    // Read-only reference to the pinned upstream global stream for the
    // existing live-track gate and ended listener. Never stop it ourselves.
    state.stream=RecorderCore.Stream;
    if (!state.stream?.getAudioTracks().length) throw new Error("RECORDER_OPEN_FAILED");''')
    x=r(x,'''      state.codec.free();
      state.stream.getTracks().forEach(track=>track.stop());
      return;''',
        '''      state.codec.free();
      return;''')
    x=r(x,'''      track.addEventListener("ended",()=>{status("麦克风已关闭");stopVoice(state);},{once:true});''',
        '''      track.addEventListener("ended",()=>{
        if (current===state && !state.cancelled) {status("麦克风已关闭");stopVoice(state);}
      },{once:true});''')
    x=r(x,'''    let resumeTimer;
    try {
      await Promise.race([resumePromise,new Promise(resolve=>{resumeTimer=setTimeout(resolve,2000);})]);
    } finally { clearTimeout(resumeTimer); }
    if (state.cancelled) return;
    if (state.ctx.state !== "running") throw new Error("AUDIO_CONTEXT_SUSPENDED");
    status("正在启动 Recorder 采集…");
    const onFrame = (event) => {''',
        '''    if (state.cancelled) return;
    // Recorder.start uses its own ResumeCtx and compatibility path.
    status("正在启动 Recorder 采集…");
    onFrame = (event) => {''')
    x=r(x,'''    const rec=attachRecorder(state,onFrame);
    // sourceStream is supplied; open is the documented local connection API.
    await new Promise((resolve,reject)=>{
      rec.open(resolve,()=>reject(new Error("RECORDER_OPEN_FAILED")));
    });
    if (state.cancelled) return;''',
        '''    if (state.cancelled) return;''')
    x=r(x,'  try { state.stream?.getTracks().forEach(t=>t.stop()); } catch {}\n',
        '  // Recorder.close owns native microphone track release.\n')
    x=r(x,'''      status("Recorder 麦克风启动失败（clock:"+clock+"），已释放音频资源");''',
        '''      status("Recorder 麦克风启动失败（clock:"+clock+"），已释放音频资源"+
        (clock==="stalled" ? "；如再次失败，请关闭此标签页并重新打开语音页面" : ""));''')
    return x


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    group=p.add_mutually_exclusive_group()
    group.add_argument("--wake-lock",action="store_true")
    group.add_argument("--native-lifecycle",action="store_true")
    a=p.parse_args()
    a.output.write_text(lifecycle_candidate() if a.native_lifecycle else wake_lock_candidate() if a.wake_lock else candidate(),encoding="utf8")
    print("P3_RECORDER_PINNED_ONE_FILE_CANDIDATE_PASS")

if __name__=="__main__":
    main()
