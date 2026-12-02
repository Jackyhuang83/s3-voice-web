import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source=fs.readFileSync(process.env.VOICE_MIC_CANDIDATE,'utf8');
const line='import { createXiaozhiCodec } from "./audio-opus.mjs";';
assert.equal(source.split(line).length,2);

function setup(mode){
  const elements=new Map();
  for(const id of ['voiceButton','voiceStatus','logoutBtn','voiceMetrics','chatView','voiceReasoning','voiceReasoningStatus']){
    elements.set(id,{textContent:'',hidden:false,disabled:false,value:'low',
      options:['none','low','medium','high'].map(value=>({value})),
      addEventListener(){},setAttribute(){},querySelector(){return null;}});
  }
  let sockets=0,starts=0,stops=0,connections=0,resumes=0,closed=0,encodes=0,suspends=0,clock=0;
  const track={readyState:'live',enabled:true,muted:false,addEventListener(){},stop(){stops++;}};
  const stream={getTracks:()=>[track],getAudioTracks:()=>[track]};
  let processor,ws;
  class Context{
    constructor(){this.state=mode==='interrupted'?'interrupted':'running';this.destination={};this.audioWorklet={addModule:async()=>{}};}
    get currentTime(){if(mode==='clock-stalled'||mode==='clock-hung'||mode==='clock-recover'&&!suspends)return 0;return clock+=0.1;}
    suspend(){suspends++;if(mode==='clock-hung')return new Promise(()=>{});this.state='suspended';return Promise.resolve();}
    resume(){resumes++;if(this.state==='interrupted')return new Promise(()=>{});this.state='running';return Promise.resolve();}
    close(){closed++;this.state='closed';return Promise.resolve();}
    createMediaStreamSource(){return {connect(){connections++;},disconnect(){}};}
    createGain(){return {gain:{value:1},connect(){},disconnect(){}};}
  }
  class Worklet{
    constructor(){processor=this;this.port={postMessage(msg){
      if(msg.type==='start'){
        starts++;
        if(mode==='good'||(mode==='retry'||mode==='clock-recover'&&suspends===1)&&starts>=2) queueMicrotask(()=>processor.port.onmessage({data:{type:'frame',data:new Int16Array(960)}}));
      }
    }};}
    connect(){} disconnect(){}
  }
  class Socket{
    static OPEN=1;
    constructor(){sockets++;ws=this;this.readyState=1;this.bufferedAmount=0;}
    send(){} close(){}
  }
  const sandbox={document:{getElementById:id=>elements.get(id),addEventListener(){}},
    window:{isSecureContext:true,AudioWorkletNode:Worklet},
    navigator:{mediaDevices:{getUserMedia:async()=>stream}},
    AudioContext:Context,AudioWorkletNode:Worklet,Int16Array,WebSocket:Socket,
    location:{host:'example.invalid'},performance:{now:()=>0},Date,
    setTimeout:(f,ms)=>setTimeout(f,Math.min(ms,12)),clearTimeout,
    createXiaozhiCodec:async()=>({encode(){encodes++;return new Uint8Array(1);},free(){}}),
  };
  vm.runInNewContext(source.replace(line,'')+'\n;globalThis.api={openVoice,stopVoice,get:()=>current};',sandbox);
  return {api:sandbox.api,stats:()=>({sockets,starts,stops,connections,resumes,closed,encodes,suspends}),
    status:()=>elements.get('voiceStatus').textContent,hello:()=>ws.onmessage({data:JSON.stringify({type:'hello',session_id:'test'})})};
}
test('capture is proven locally before any socket or encoding',async()=>{
  const f=setup('good');await f.api.openVoice();
  assert.equal(f.stats().sockets,1);assert.equal(f.stats().encodes,0);
  assert.equal(f.api.get().ready,false);f.hello();
  await new Promise(resolve=>queueMicrotask(resolve));
  assert.equal(f.stats().encodes,1);f.api.stopVoice();
});
test('native reconnect once recovers initial no-frame failure',async()=>{
  const f=setup('retry');await f.api.openVoice();
  assert.equal(f.stats().connections,2);assert.equal(f.stats().starts,2);assert.equal(f.stats().suspends,0);
  assert.equal(f.stats().sockets,1);assert.equal(f.stats().encodes,0);f.api.stopVoice();
});
test('persistent zero frames cannot create a misleading connected session',async()=>{
  const f=setup('zero');await f.api.openVoice();
  assert.equal(f.stats().sockets,0);assert.equal(f.stats().starts,2);
  assert.equal(f.stats().stops,1);assert.equal(f.stats().closed,1);
  assert.equal(f.api.get(),null);assert.match(f.status(),/running\/live/);
});
test('interrupted resume cannot hang or open socket',async()=>{
  const f=setup('interrupted');
  await assert.rejects(f.api.openVoice());
  assert.equal(f.stats().sockets,0);assert.equal(f.stats().stops,1);
  assert.equal(f.stats().closed,1);
});

test('stalled clock is reset once before any WS; recovery still requires real PCM',async()=>{
  const f=setup('clock-recover');await f.api.openVoice();
  assert.equal(f.stats().suspends,1);assert.equal(f.stats().starts,2);
  assert.equal(f.stats().sockets,1);assert.equal(f.stats().encodes,0);f.api.stopVoice();
});
test('persistent stalled clock releases all resources without WS',async()=>{
  const f=setup('clock-stalled');await f.api.openVoice();
  assert.equal(f.stats().suspends,1);assert.equal(f.stats().starts,2);
  assert.equal(f.stats().sockets,0);assert.equal(f.stats().closed,1);assert.equal(f.stats().stops,1);
  assert.match(f.status(),/clock:stalled/);
});
test('hung native suspend is bounded and cannot open WS',async()=>{
  const f=setup('clock-hung');await f.api.openVoice();
  assert.equal(f.stats().suspends,1);assert.equal(f.stats().starts,1);
  assert.equal(f.stats().sockets,0);assert.equal(f.stats().closed,1);assert.equal(f.stats().stops,1);
});
