import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../reuse-route/audio-ui.mjs', import.meta.url), 'utf8');
const pinnedImport = 'import { createXiaozhiCodec } from "./audio-opus.mjs";';
assert.equal(source.split(pinnedImport).length - 1, 1);
assert.ok(!source.includes('if (next-ctx.currentTime > 2)'));
assert.ok(!source.includes('音频队列过长，已停止'));

function fakeAudio() {
  const elements = new Map();
  for (const name of ['voiceButton','voiceStatus','logoutBtn','voiceMetrics','chatView']) {
    elements.set(name, {hidden:false,disabled:false,textContent:'',attributes:{},
      addEventListener(){},setAttribute(k,v){this.attributes[k]=v;},
      querySelector(){return {};},getTracks(){return []}});
  }
  const document = {getElementById:id=>elements.get(id),addEventListener(){}};
  const setup = {
    document, Float32Array, WebSocket:{OPEN:1}, clearTimeout(){},
    clearInterval(){}, setTimeout(){return 1;}, setInterval(){return 1;},
    performance:{now(){return 0}}
  };
  vm.runInNewContext(source.replace(pinnedImport, '') +
    '\n;globalThis.__voiceTest={pumpPlayback,maybeResumeListening,stopVoice,attach(s){current=s}};',setup);
  const created=[];
  const ctx={
    currentTime:0, destination:{},
    createBuffer(channels,len,rate) {
      assert.equal(channels,1); assert.equal(rate,16000);
      return {duration:len/rate,getChannelData(){return new Float32Array(len)}};
    },
    createBufferSource(){
      const node={
        buffer:null,when:null,onended:null,stopped:false,
        connect(){},disconnect(){},
        start(t){this.when=t;},
        stop(){this.stopped=true;},
        finish(){ctx.currentTime=this.when+this.buffer.duration; this.onended?.()}
      };
      created.push(node);return node;
    },
    close(){return Promise.resolve()}
  };
  const micCommands=[];
  const state={
    ctx, audioQueue:[],audioQueuedSamples:0,sources:new Set(),
    playbackAt:0,ready:true,speaking:true,ttsStopped:false,
    cancelled:false,ws:{readyState:1,close(){}},
    processor:{port:{postMessage:msg=>micCommands.push(msg.type)}},
    audioPacketsInTurn:210,firstAudioMs:123,sent:122,received:210,inputPeak:45,
    helloTimer:null,resumeTimer:null,inputTimer:null,thinkingTimer:null,
  };
  setup.__voiceTest.attach(state);
  return {testApi:setup.__voiceTest,state,ctx,created,micCommands,elements};
}

test('210 x 60ms Opus PCM burst (12.6s) drains in native Web Audio order without dropping call',()=>{
  const {testApi,state,ctx,created,micCommands}=fakeAudio();
  for(let n=0;n<210;n++){
    const samples=new Float32Array(960).fill(n/300);
    state.audioQueue.push(samples);
    state.audioQueuedSamples+=samples.length;
  }
  testApi.pumpPlayback(state);
  assert.ok(created.length>=8 && created.length<=25,
    'native scheduling must only submit a bounded near-term horizon');
  assert.ok(state.audioQueue.length>180,'the majority must remain in FIFO');
  assert.ok(state.playbackAt-ctx.currentTime<=1.15);
  state.ttsStopped=true;
  testApi.maybeResumeListening(state);
  assert.equal(micCommands.filter(x=>x==='start').length,0,'must not capture TTS tail');

  for(let n=0;n<210;n++){
    assert.ok(created[n],'a source must exist before previous tail completes');
    const before=created[n].when;
    created[n].finish();
    if(n+1<210) assert.ok(created[n+1].when>=before,
      'source order must not be reversed');
    if(n<209) assert.equal(state.speaking,true,'no premature microphone resume');
    assert.equal(state.cancelled,false,'burst must never close voice session');
  }
  assert.equal(created.length,210);
  assert.equal(state.audioQueuedSamples,0);
  assert.equal(state.sources.size,0);
  assert.equal(state.speaking,false);
  assert.deepEqual(micCommands,['start'],'mic resumes once after final audible buffer');
  assert.match(state.ws.readyState.toString(),/1/);
  // The same authenticated WS call must support a second auto-listen turn.
  state.ttsStopped=false;state.speaking=true;
  for(let n=0;n<18;n++){
    state.audioQueue.push(new Float32Array(960).fill(0.4));
    state.audioQueuedSamples+=960;
  }
  const start=created.length;
  testApi.pumpPlayback(state);
  state.ttsStopped=true;
  for(let n=start;n<start+18;n++)created[n].finish();
  assert.equal(created.length,228);
  assert.equal(state.cancelled,false);
  assert.deepEqual(micCommands,['start','start'],
    'both turns must resume listening only after their own actual tails');
});

test('explicit stop cancels scheduled and unscheduled audio without restoring microphone',()=>{
  const {testApi,state,created,micCommands}=fakeAudio();
  for(let i=0;i<210;i++){
    state.audioQueue.push(new Float32Array(960));
    state.audioQueuedSamples+=960;
  }
  testApi.pumpPlayback(state);
  const alreadyCreated=created.length;
  testApi.stopVoice(state);
  assert.equal(state.cancelled,true);
  assert.equal(state.audioQueue.length,0);
  assert.equal(state.audioQueuedSamples,0);
  assert.equal(state.sources.size,0);
  assert.ok(created.every(x=>x.stopped));
  for(const node of created)node.finish();
  assert.equal(created.length,alreadyCreated);
  assert.equal(micCommands.filter(x=>x==='start').length,0);
});

test('tts.stop with zero audio instantly resumes the existing auto-listen call',()=>{
  const {testApi,state,micCommands}=fakeAudio();
  state.ttsStopped=true;
  testApi.pumpPlayback(state);
  assert.deepEqual(micCommands,['start']);
  assert.equal(state.speaking,false);
});
