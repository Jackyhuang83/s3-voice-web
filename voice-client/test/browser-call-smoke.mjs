/**
 * P1-2 synthetic Chrome scenario: real browser WebAudio and upstream WASM Opus
 * decoder/native WebAudio scheduling; PCM capture, WS peer and speaker-end
 * event callbacks are simulated because CI headless Chrome has no speaker.
 * P1-1 separately verifies Chrome's real getUserMedia + AudioWorklet.
 * No production WS, OTA, access tokens, user recordings or external network.
 */
import { createEncoder, Application } from 'libopus-wasm';

const marker = document.createElement('div');
marker.id = 'voiceTestResult';
marker.textContent = 'VOICE_P1_2_CHROME_SESSION_PENDING';
marker.style.display = 'none';
document.body.append(marker);

const encoder = await createEncoder({
  sampleRate: 16000, channels: 1, frameSize: 960,
  application: Application.Voip, bitrate: 16000, complexity: 5
});
const pcm = Float32Array.from({length:960},(_,i)=>Math.sin(2*Math.PI*330*i/16000)*.2);
const packet = encoder.encodeFloat(pcm).slice();
encoder.free();

let rounds=0, binaryFrames=0, tokenFree = true, privateRoute=true;
const activeSockets=[];
class SimulatedXiaoZhiSocket {
  constructor(url) {
    this.url=url;
    this.readyState=0;
    this.bufferedAmount=0;
    this.closed=false;
    this.inFlight=false;
    activeSockets.push(this);
    privateRoute &&= new URL(url).pathname === '/voice/ws';
    tokenFree &&= new URL(url).search === '' && new URL(url).username === '';
    queueMicrotask(()=>{ if(!this.closed) {this.readyState=1;this.onopen?.({});} });
  }
  send(data) {
    if (typeof data === 'string') {
      const msg=JSON.parse(data);
      if(msg.type==='hello'){
        tokenFree &&= !('token' in msg) && !('device_id' in msg) && !('client_id' in msg);
        queueMicrotask(()=>this.onmessage?.({data:JSON.stringify({type:'hello',session_id:'ci-session'})}));
      }
      if(msg.type==='listen') return;
    } else if (data instanceof Uint8Array) {
      binaryFrames++;
      if(binaryFrames >= rounds*5 + 5 && rounds<2 && !this.inFlight) {
        this.inFlight=true;
        rounds++;
        const number=rounds;
        const message = obj => this.onmessage?.({data:JSON.stringify(obj)});
        message({type:'stt',text:'合成语音测试 '+number,session_id:'ci-session'});
        message({type:'llm',text:'模拟语音回答 '+number,session_id:'ci-session'});
        message({type:'tts',state:'start',session_id:'ci-session'});
        message({type:'tts',state:'sentence_start',text:'模拟语音回答 '+number,session_id:'ci-session'});
        for(let i=0;i<3;i++)this.onmessage?.({data:packet.buffer.slice(packet.byteOffset,packet.byteOffset+packet.byteLength)});
        message({type:'tts',state:'stop',session_id:'ci-session'});
        this.inFlight=false;
      }
    }
  }
  close(){this.closed=true;this.readyState=3;this.onclose?.({});}
}
window.WebSocket=SimulatedXiaoZhiSocket;
let syntheticMicClosed=false, scheduledPlaybackSources=0;
const syntheticMicrophoneFactory=async({onPcm})=>{
  // P1-2 verifies browser-native WebAudio playback deterministically, not OS
  // mic grants. P1-1 already has a separate real getUserMedia/Worklet CI gate.
  const context=new AudioContext({latencyHint:'interactive'});
  if(context.state==='suspended')await context.resume();
  const originalSource=context.createBufferSource.bind(context);
  context.createBufferSource=(...args)=>{
    const source=originalSource(...args);
    scheduledPlaybackSources++;
    const nativeStart=source.start.bind(source);
    source.start=(at)=>{
      nativeStart(at); // The actual browser still schedules the decoded PCM.
      // Headless virtual-time has no real speaker. Complete the source via
      // an event simulation at its scheduled end only in this CI scenario.
      const remaining=Math.max(0,at-context.currentTime)+0.06;
      setTimeout(()=>source.onended?.(),Math.ceil(remaining*1000));
    };
    return source;
  };
  let sample=0;
  const timer=setInterval(()=>{
    const frame=new Float32Array(128);
    for(let i=0;i<frame.length;i++)frame[i]=Math.sin(2*Math.PI*330*(sample++)/context.sampleRate)*.2;
    onPcm(frame);
  },8);
  return {
    sampleRate:context.sampleRate,context,
    async close(){clearInterval(timer);syntheticMicClosed=true;await context.close();}
  };
};
const {mountVoiceUI}=await import('./src/voice-ui.mjs');
mountVoiceUI({
  microphoneFactory: syntheticMicrophoneFactory,
  // CI never reaches real login/Access. It tests synthetic voice session only;
  // separate Caddy tests exercise the REAL pinned AuthHandler.
  authClient: {
    session: async () => true,
    login: async () => true,
    logout: async () => true
  }
});

// Wait for actual native AudioContext + XiaoZhi HELLO before checking voice
// turns. Avoid timing-sensitive OS permission dialogs in this protocol test.
const until = predicate => new Promise(resolve => {
  if (predicate()) return resolve();
  const observer = new MutationObserver(() => {
    if (predicate()) { observer.disconnect(); resolve(); }
  });
  observer.observe(document.body, {subtree:true,attributes:true,childList:true,characterData:true});
});
const btn=document.getElementById('callToggle');
await until(()=>btn.disabled===false && document.getElementById('ownerAuthPanel').hidden);
btn.click();
await until(()=>document.documentElement.dataset.phase==='listening');
await until(()=>rounds===2 &&
  document.querySelectorAll('#conversation .message.assistant').length===2 &&
  document.documentElement.dataset.phase==='listening');
const items=document.querySelectorAll('#conversation .message');
const phase=document.documentElement.dataset.phase;
const validConversation=items.length===4 &&
  [...items].filter(x=>x.classList.contains('user')).length===2 &&
  [...items].filter(x=>x.classList.contains('assistant')).length===2;
const replayOK=rounds===2 && binaryFrames>=10 &&
  scheduledPlaybackSources>=6 &&
  phase==='listening' && tokenFree && privateRoute &&
  [...activeSockets].every(x=>x.url.indexOf('?')<0);
btn.click();
await until(()=>document.documentElement.dataset.phase==='idle');
await Promise.resolve();
const ended=document.documentElement.dataset.phase==='idle' &&
  btn.getAttribute('aria-pressed')==='false' &&
  activeSockets.every(ws=>ws.closed) && syntheticMicClosed;
marker.textContent=validConversation && replayOK && ended
  ? 'VOICE_P1_2_CHROME_TWO_TURNS_REAL_OPUS_AND_UI_PASS'
  : 'VOICE_P1_2_CHROME_SESSION_FAIL rounds='+rounds+
    ' frames='+binaryFrames+' messages='+items.length+
    ' phase='+phase+' ended='+ended+' private='+tokenFree;
