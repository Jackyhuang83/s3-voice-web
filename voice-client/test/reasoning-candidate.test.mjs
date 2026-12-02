import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import path from 'node:path';

const candidate=process.env.VOICE_REASONING_CANDIDATE;
assert.ok(candidate,'isolated generated candidate path required');
const source=fs.readFileSync(candidate,'utf8');
const original=fs.readFileSync(new URL('../reuse-route/audio-ui.mjs',import.meta.url),'utf8');
const html=fs.readFileSync(path.join(path.dirname(candidate),'index.html'),'utf8');
const importLine='import { createXiaozhiCodec } from "./audio-opus.mjs";';
const queueStart='const MAX_PENDING_PCM_SAMPLES';
const queueEnd='async function openVoice()';
assert.equal(source.slice(source.indexOf(queueStart),source.indexOf(queueEnd)),
             original.slice(original.indexOf(queueStart),original.indexOf(queueEnd)),
             'native PCM FIFO must be byte-identical');

function fixture(){
  const elements=new Map(), storage=new Map(), sends=[];
  for(const id of ['voiceButton','voiceStatus','logoutBtn','voiceMetrics','chatView',
                   'voiceReasoning','voiceReasoningStatus']){
    elements.set(id,{textContent:'',disabled:false,hidden:false,value:'low',handlers:{},
      options:['none','low','medium','high'].map(value=>({value,disabled:true})),
      addEventListener(name,cb){this.handlers[name]=cb;},
      setAttribute(){},querySelector(){return null;}});
  }
  const ws={readyState:1,send(raw){sends.push(JSON.parse(raw));}};
  const sandbox={
    document:{getElementById:id=>elements.get(id),addEventListener(){}},
    setTimeout:()=>1,clearTimeout:()=>{},
    WebSocket:{OPEN:1},localStorage:{
      getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v)
    },
  };
  vm.runInNewContext(source.replace(importLine,'')+
    '\n;globalThis.api={preferredReasoning,applyReasoningCapability,confirmReasoning,attach(s){current=s}};',sandbox);
  const state={ready:true,sessionId:'browser-A',ws};
  sandbox.api.attach(state);
  return {api:sandbox.api,state,select:elements.get('voiceReasoning'),
    status:elements.get('voiceReasoningStatus'),storage,sends};
}
test('native selector has four modes and old public URLs remain unchanged',()=>{
  for(const value of ['none','low','medium','high']) assert.ok(html.includes('value="'+value+'"'));
  assert.ok(html.includes('<select id="voiceReasoning" disabled'));
  assert.ok(source.includes('new WebSocket("wss://" + location.host + "/webui/ws")'));
  assert.ok(source.includes('reasoning_effort:preferredReasoning()'));
});
test('capability handshake gates unknown modes, ack changes next request, persists only enum',()=>{
  const {api,state,select,status,storage,sends}=fixture();
  assert.equal(api.preferredReasoning(),'low');
  api.applyReasoningCapability(state,{modes:['low','medium','high','bad'],effective:'low'});
  assert.equal(select.disabled,false);
  assert.equal(select.value,'low');
  assert.equal(select.options.find(o=>o.value==='none').disabled,true);
  select.value='none';select.handlers.change();
  assert.equal(sends.length,0);assert.equal(select.value,'low');
  select.value='high';select.handlers.change();
  assert.equal(select.disabled,true);
  assert.deepEqual(sends,[{type:'listen',state:'reasoning',session_id:'browser-A',reasoning_effort:'high'}]);
  api.confirmReasoning(state,{session_id:'browser-B',ok:true,effective:'high'});
  assert.equal(state.reasoningEffective,'low');assert.equal(select.disabled,true);
  api.confirmReasoning(state,{session_id:'browser-A',ok:true,effective:'high'});
  assert.equal(select.value,'high');assert.equal(select.disabled,false);
  assert.equal(api.preferredReasoning(),'high');
  assert.equal(storage.size,1);
  assert.match(status.textContent,/下一轮：High/);
  select.value='medium';select.handlers.change();
  api.confirmReasoning(state,{session_id:'browser-A',ok:false,effective:'high'});
  assert.equal(select.value,'high');assert.equal(api.preferredReasoning(),'high');
});
test('old backend or unverified modes do not claim active low; call remains available',()=>{
  const {api,state,select,status,sends}=fixture();
  api.applyReasoningCapability(state,undefined);
  assert.equal(select.disabled,true);assert.equal(state.ready,true);
  assert.match(status.textContent,/尚未启用/);
  select.value='high';select.handlers.change();
  assert.equal(sends.length,0);
  api.applyReasoningCapability(state,{modes:['low'],effective:'low'});
  assert.equal(select.disabled,false);
  assert.equal(select.options.filter(o=>!o.disabled).length,1);
  assert.equal(select.value,'low');
});
