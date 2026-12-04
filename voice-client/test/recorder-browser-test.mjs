/**
 * Test the exact generated production candidate with real Chrome native
 * microphone (browser fake device), upstream Recorder, Opus WASM and playback.
 * Only the remote XiaoZhi peer is simulated. No production credentials.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';

const root=process.env.RECORDER_TEST_ROOT;
const chrome=process.env.CHROME_PATH;
const require=createRequire(path.join(process.env.PLAYWRIGHT_ROOT,'package.json'));
const {chromium}=require('playwright-core');
assert.ok(root&&chrome);
fs.writeFileSync(path.join(root,'webui','test.html'), '<!doctype html><meta charset="utf-8"><title>Recorder isolated CI</title><main id="chatView"><button id="voiceButton">开始语音</button><button id="logoutBtn">退出</button><div id="voiceStatus"></div><div id="voiceMetrics"></div><select id="voiceReasoning"><option value="low">Low</option></select><div id="voiceReasoningStatus"></div></main><script type="module" src="./test-peer.mjs"></script>');
fs.writeFileSync(path.join(root,'webui','test-peer.mjs'), String.raw`
import {createXiaozhiCodec} from "./audio-opus.mjs";
const peer=await createXiaozhiCodec();
const tone=Int16Array.from({length:960},(_,i)=>Math.round(4000*Math.sin(i*2*Math.PI*440/16000)));
const packet=peer.encode(tone).slice();
const sessions=[], tracks=[], faults=[];
const nativeGet=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
navigator.mediaDevices.getUserMedia=async c=>{
  if(c.audio.echoCancellation!==true||c.audio.noiseSuppression!==true||c.audio.channelCount!==1)
    faults.push("capture constraints changed");
  const s=await nativeGet(c);tracks.push(...s.getAudioTracks());return s;
};
class FakeXiaoZhi {
  static OPEN=1;
  constructor(url){
    const u=new URL(url);
    if(u.pathname!=="/webui/ws"||u.search||u.username||u.password)faults.push("WS route");
    this.readyState=0;this.bufferedAmount=0;this.rounds=0;this.frames=0;this.peak=0;this.listens=0;
    sessions.push(this);
    queueMicrotask(()=>{if(this.readyState!==3){this.readyState=1;this.onopen?.({});}});
  }
  send(data){
    if(typeof data==="string"){
      const m=JSON.parse(data);
      if(m.type==="hello"){
        if(m.audio_params?.sample_rate!==16000||m.audio_params?.channels!==1||m.audio_params?.frame_duration!==60)faults.push("opus hello");
        queueMicrotask(()=>this.onmessage?.({data:JSON.stringify({type:"hello",session_id:"ci-session",s3voice_reasoning:{modes:["low"],effective:"low"}})}));
      } else if(m.type==="listen"&&m.state==="start") this.listens++;
      return;
    }
    try {
      const pcm=peer.decodeFloat(new Uint8Array(data));
      if(pcm.length!==960)faults.push("opus frame duration");
      for(const sample of pcm)this.peak=Math.max(this.peak,Math.abs(sample));
      this.frames++;
      if(this.rounds<2&&this.frames>=(this.rounds+1)*5){
        this.rounds++;
        queueMicrotask(()=>{
          if(this.readyState!==1)return;
          const msg=m=>this.onmessage?.({data:JSON.stringify(m)});
          msg({type:"stt",text:"CI synthetic",session_id:"ci-session"});
          msg({type:"tts",state:"start",session_id:"ci-session"});
          for(let i=0;i<3;i++)this.onmessage?.({data:packet.buffer.slice(packet.byteOffset,packet.byteOffset+packet.byteLength)});
          msg({type:"tts",state:"stop",session_id:"ci-session"});
        });
      }
    } catch {faults.push("opus decode");}
  }
  close(){this.readyState=3;this.onclose?.({});}
}
window.WebSocket=FakeXiaoZhi;
await import("./audio-ui.mjs");
window.recorderCI={sessions,tracks,faults};
`.replace(/\\n/g,"\n"));
const browser=await chromium.launch({executablePath:chrome,headless:true,args:[
  '--no-sandbox','--disable-dev-shm-usage','--disable-background-networking',
  '--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream'
]});
try{
  const context=await browser.newContext({permissions:['microphone']});
  const external=[];
  const origin='http://127.0.0.1:18764';
  await context.route('**/*',route=>{
    const url=route.request().url();
    if(url.startsWith(origin+'/'))return route.continue();
    external.push(new URL(url).origin);return route.abort();
  });
  const page=await context.newPage(),errors=[];
  page.on('pageerror',()=>errors.push('page error'));
  await page.goto(origin+'/webui/test.html');
  await page.waitForFunction(()=>!!window.recorderCI);
  assert.equal(await page.evaluate(()=>window.Recorder.TrafficImgUrl),'');
  // Exercise the default path and the upstream compatibility path explicitly,
  // then default again to verify repeated release and reopen.
  const lifecycle=process.env.RECORDER_NATIVE_LIFECYCLE==='1';
  const cases=lifecycle ? Array.from({length:10},(_,i)=>i%2===0) : [true,false,true];
  if(lifecycle) await page.evaluate(()=>{
    const nativeHidden=Object.getOwnPropertyDescriptor(Document.prototype,'hidden');
    let hidden=false;
    Object.defineProperty(document,'hidden',{configurable:true,get:()=>hidden||nativeHidden.get.call(document)});
    window.recorderCI.setBackground=value=>{hidden=value;document.dispatchEvent(new Event('visibilitychange'));};
  });
  for(const [i,webm] of cases.entries()){
    await page.evaluate(enable=>{
      window.Recorder.ConnectEnableWebM=enable;
      window.Recorder.ConnectEnableWorklet=false;
    },webm);
    await page.locator('#voiceButton').click();
    await page.waitForFunction(index=>{
      const s=window.recorderCI.sessions[index];
      return s?.rounds===2&&s.frames>=11&&
        document.getElementById('voiceStatus').textContent.includes('可继续说话');
    },i,{timeout:20000});
    const result=await page.evaluate(index=>{
      const s=window.recorderCI.sessions[index];
      return {frames:s.frames,peak:s.peak,listens:s.listens,rounds:s.rounds,faults:window.recorderCI.faults.slice()};
    },i);
    assert.equal(result.rounds,2);
    assert.equal(result.listens,1);
    assert.ok(result.frames>=11&&result.peak>0);
    assert.deepEqual(result.faults,[]);
    if(lifecycle) await page.evaluate(()=>window.recorderCI.setBackground(true));
    else await page.locator('#voiceButton').click();
    await page.waitForFunction(index=>window.recorderCI.sessions[index].readyState===3&&
      window.recorderCI.tracks.every(t=>t.readyState==='ended')&&
      (window.Recorder.NewCtxs||[]).length===0,i,{timeout:6000});
    if(lifecycle) {
      assert.equal(await page.evaluate(()=>!!window.Recorder.Stream),false);
      assert.equal(await page.evaluate(()=>!!window.Recorder.Ctx),false);
      await page.evaluate(()=>window.recorderCI.setBackground(false));
      assert.equal(await page.evaluate(()=>window.recorderCI.sessions.length),i+1);
    }
    console.log('P3_RECORDER_REAL_CHROME_REPEAT_'+(i+1)+'_PASS');
  }
  assert.equal(await page.evaluate(()=>window.recorderCI.sessions.length),cases.length);
  assert.equal(await page.evaluate(()=>window.recorderCI.tracks.length),cases.length);
  if(lifecycle) {
    // Actual native microphone, delayed permission delivery. Cancel the
    // existing open before releasing the promise; no new socket may appear.
    await page.evaluate(()=>{
      const get=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      navigator.mediaDevices.getUserMedia=async constraints=>{
        const stream=await get(constraints);
        await new Promise(resolve=>{window.recorderCI.releasePermission=resolve;});
        return stream;
      };
      window.recorderCI.restorePermission=()=>{navigator.mediaDevices.getUserMedia=get;};
    });
    await page.locator('#voiceButton').click();
    await page.waitForFunction(()=>typeof window.recorderCI.releasePermission==='function');
    await page.evaluate(()=>{
      window.recorderCI.setBackground(true);
      window.recorderCI.restorePermission();
      window.recorderCI.releasePermission();
      window.recorderCI.setBackground(false);
    });
    await page.waitForFunction(()=>!document.getElementById('voiceButton').disabled&&
      window.recorderCI.tracks.every(t=>t.readyState==='ended')&&
      !window.Recorder.Stream&&!(window.Recorder.NewCtxs||[]).length,{},{timeout:8000});
    assert.equal(await page.evaluate(()=>window.recorderCI.sessions.length),cases.length);
    assert.equal(await page.evaluate(()=>window.recorderCI.tracks.length),cases.length+1);
    console.log('P4_NATIVE_LIFECYCLE_LATE_PERMISSION_CANCEL_PASS');
  }
  assert.deepEqual(errors,[]);
  assert.deepEqual(external,[]);
  console.log('P3_RECORDER_REAL_CHROME_PCM_OPUS_TWO_TURNS_AND_RELEASE_PASS');
  console.log('P3_RECORDER_NO_EXTERNAL_HTTP_PASS');
  if(lifecycle) console.log('P4_NATIVE_LIFECYCLE_TEN_SIMULATED_VISIBILITY_CYCLES_PASS');
} finally {await browser.close();}
