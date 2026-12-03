import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source=fs.readFileSync(process.env.WAKE_LOCK_CANDIDATE,'utf8');
const start=source.indexOf('// BEGIN NATIVE SCREEN WAKE LOCK');
const end=source.indexOf('// END NATIVE SCREEN WAKE LOCK');
assert.ok(start>=0&&end>start);
const old=fs.readFileSync(process.env.RECORDER_CANDIDATE,'utf8');
const captureStart='function attachRecorder(state, onFrame) {';
assert.equal(source.slice(source.indexOf(captureStart),start),old.slice(old.indexOf(captureStart),old.indexOf('async function openVoice() {')));
assert.ok(source.includes('state.ready = true;\n        void requestVoiceWakeLock(state);'));
assert.ok(source.includes('state.cancelled = true;\n  state.ready = false;\n  releaseVoiceWakeLock(state);'));
assert.ok(source.includes('if(document.hidden && current){stopVoice();status("已在切换后台时停止麦克风");}'));

function setup(mode='ok'){
  const state={ready:true,cancelled:false};
  const document={hidden:false};
  let calls=0,releases=0,listener,finish;
  const sentinel={released:false,addEventListener(type,fn){assert.equal(type,'release');listener=fn;},
    async release(){releases++;this.released=true;listener?.();}};
  const navigator=mode==='unsupported'?{}:{wakeLock:{request(type){
    assert.equal(type,'screen');calls++;
    if(mode==='denied')return Promise.reject(new Error('denied'));
    if(mode==='delayed')return new Promise(resolve=>{finish=()=>resolve(sentinel);});
    return Promise.resolve(sentinel);
  }}};
  const box={navigator,document,current:state};
  vm.runInNewContext(source.slice(start,end)+'\n;globalThis.api={requestVoiceWakeLock,releaseVoiceWakeLock};',box);
  return {state,box,document,api:box.api,sentinel,finish:()=>finish?.(),stats:()=>({calls,releases})};
}
test('foreground ready call obtains exactly one screen lock and stops independently',async()=>{
  const f=setup();
  await f.api.requestVoiceWakeLock(f.state);
  await f.api.requestVoiceWakeLock(f.state);
  assert.equal(f.state.wakeLockStatus,'active');
  assert.deepEqual(f.stats(),{calls:1,releases:0});
  f.state.cancelled=true;f.state.ready=false;
  f.api.releaseVoiceWakeLock(f.state);
  assert.equal(f.sentinel.released,true);
  assert.equal(f.state.screenWakeLock,null);
  assert.equal(f.stats().releases,1);
});
test('unsupported or denied does not terminate voice session',async()=>{
  for(const mode of ['unsupported','denied']){
    const f=setup(mode);
    await f.api.requestVoiceWakeLock(f.state);
    assert.equal(f.state.wakeLockStatus,mode==='denied'?'unavailable':'unsupported');
    assert.equal(f.state.ready,true);assert.equal(f.state.cancelled,false);
  }
});
test('hidden/unready/stale call cannot acquire',async()=>{
  for(const flag of ['hidden','unready','stale']){
    const f=setup();
    if(flag==='hidden')f.document.hidden=true;
    if(flag==='unready')f.state.ready=false;
    if(flag==='stale')f.box.current={};
    await f.api.requestVoiceWakeLock(f.state);
    assert.equal(f.stats().calls,0);
  }
});
test('late permission after stop, background or next call releases immediately',async()=>{
  for(const flag of ['stopped','hidden','next']){
    const f=setup('delayed');
    const task=f.api.requestVoiceWakeLock(f.state);
    if(flag==='stopped'){f.state.cancelled=true;f.state.ready=false;f.api.releaseVoiceWakeLock(f.state);}
    if(flag==='hidden')f.document.hidden=true;
    if(flag==='next')f.box.current={};
    f.finish();await task;
    assert.equal(f.sentinel.released,true);
    assert.equal(f.stats().releases,1);
    assert.ok(!f.state.screenWakeLock);
  }
});
test('system release respects power policy; no forced reacquisition',async()=>{
  const f=setup();
  await f.api.requestVoiceWakeLock(f.state);
  await f.sentinel.release();
  assert.equal(f.state.wakeLockStatus,'released');
  assert.equal(f.state.screenWakeLock,null);
  await f.api.requestVoiceWakeLock(f.state);
  assert.equal(f.stats().calls,1);
  assert.equal(f.state.ready,true);
});
