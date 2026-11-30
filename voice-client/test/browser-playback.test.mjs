import test from 'node:test';
import assert from 'node:assert/strict';
import { createBrowserPlayback } from '../src/browser-playback.mjs';
const tick=()=>new Promise(r=>setImmediate(r));

function fakeContext(){
  const sources=[];
  const ctx={
    currentTime:1,destination:{},
    createBuffer(_channels,n,rate){
      assert.equal(rate,16000);
      return {duration:n/rate,copyToChannel(data,chan){assert.equal(chan,0);assert.equal(data.length,n)}};
    },
    createBufferSource(){
      const s={
        buffer:null,when:null,onended:null,stopped:false,
        connect(){},disconnect(){},
        start(t){this.when=t;},
        stop(){this.stopped=true;},
        finish(){this.onended?.();}
      };
      sources.push(s);return s;
    }
  };return {ctx,sources};
}

test('official XiaoZhi FIFO + native WebAudio schedule waits for actual tail',async()=>{
  const {ctx,sources}=fakeContext();
  let drained=0,errors=0;
  const p=createBrowserPlayback({context:ctx,onDrain:()=>drained++,onError:()=>errors++});
  p.startTurn();
  p.enqueue(new Float32Array(960).fill(.2));
  p.enqueue(new Float32Array(960).fill(.4));
  await tick();
  assert.equal(sources.length,2);
  assert.ok(sources[1].when>=sources[0].when+0.06-1e-9);
  p.endTurn();
  assert.equal(drained,0,'tts.stop must not erase unplayed audio');
  sources[0].finish();
  assert.equal(drained,0);
  sources[1].finish();
  assert.equal(drained,1);
  assert.equal(errors,0);
  p.startTurn();p.endTurn();
  assert.equal(drained,2,'empty response returns to mic');
  p.close();p.close();
  assert.throws(()=>p.enqueue(new Float32Array(960)),/released/);
});

test('explicit exit stops all WebAudio sources and never returns stale listening',async()=>{
  const {ctx,sources}=fakeContext();let drained=0;
  const p=createBrowserPlayback({context:ctx,onDrain:()=>drained++});
  p.startTurn();p.enqueue(new Float32Array(960));
  await tick();
  p.endTurn();p.close();
  assert.equal(sources[0].stopped,true);
  assert.equal(drained,0);
});

test('invalid decoded PCM rejects while reporting error without replacing the browser engine',async()=>{
  const {ctx}=fakeContext();const errors=[];
  const p=createBrowserPlayback({context:ctx,onError:e=>errors.push(e.name)});
  p.startTurn();p.enqueue(new Int16Array(960));
  await tick();
  assert.deepEqual(errors,['TypeError']);
  p.close();
});
