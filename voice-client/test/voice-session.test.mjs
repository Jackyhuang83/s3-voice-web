import test from 'node:test';
import assert from 'node:assert/strict';
import { createXiaozhiVoiceSession } from '../src/voice-session.mjs';

const delay = ms => new Promise(r => setTimeout(r, ms));

function harness({ helloTimeoutMs = 250, lateMic = false } = {}) {
  const phases = [], chats = [], sockets = [], microphones = [], pipelines = [], playbacks = [];
  let captureHandler, releaseMic;
  const microphoneFactory = ({onPcm}) => {
    captureHandler = onPcm;
    const mic = { sampleRate: 48000, context: {},
      closeCalls: 0, async close() { this.closeCalls++; } };
    microphones.push(mic);
    if (lateMic) return new Promise(resolve => { releaseMic = () => resolve(mic); });
    return Promise.resolve(mic);
  };
  const pipelineFactory = async inputRate => {
    assert.equal(inputRate, 48000);
    const p = {
      resetCount: 0, closed: false, pushes: 0,
      pushInput(x) { assert.ok(x instanceof Float32Array); this.pushes++; return [new Uint8Array([1,2,3])]; },
      decode(packet) { assert.equal(packet.length, 3); return new Float32Array(960).fill(.1); },
      resetCapture() { this.resetCount++; },
      close() { this.closed = true; }
    };
    pipelines.push(p); return p;
  };
  const playbackFactory = ({onDrain}) => {
    const p = {
      started: 0, drained: 0, closed: false, frames: [],
      startTurn() { this.started++; }, enqueue(frame) { this.frames.push(frame); },
      endTurn() { this.drained++; }, close() { this.closed = true; },
      finishTail() { onDrain(); }
    };
    playbacks.push(p); return p;
  };
  class FakeWs {
    constructor(url) {
      this.url = url;
      this.readyState = 0;
      this.bufferedAmount = 0;
      this.sent = [];
      this.closed = 0;
      sockets.push(this);
    }
    open() { this.readyState = 1; this.onopen?.(); }
    send(payload) { this.sent.push(payload); }
    message(msg) { this.onmessage?.({data: JSON.stringify(msg)}); }
    audio() { this.onmessage?.({data: new Uint8Array([1,2,3]).buffer}); }
    disconnect() { this.readyState = 3; this.onclose?.(); }
    close() { this.readyState = 3; this.closed++; }
  }
  const session = createXiaozhiVoiceSession({
    wsUrl: 'wss://example.invalid/voice/ws',
    workletUrl: '/voice/src/pcm-capture.worklet.js',
    onState: ({phase}) => phases.push(phase),
    onChat: item => chats.push(item),
    helloTimeoutMs, socketFactory: url => new FakeWs(url),
    microphoneFactory, pipelineFactory, playbackFactory
  });
  return {
    session, phases, chats, sockets, microphones, pipelines, playbacks,
    feed: x => captureHandler(x),
    releaseMic: () => releaseMic()
  };
}

test('official hello/listen, STT thinking, LLM/TTS, half-duplex two turns and tail drain', async () => {
  const h = harness(); const s = h.session;
  assert.equal(await s.start(), true);
  const ws = h.sockets[0];
  assert.equal(ws.url, 'wss://example.invalid/voice/ws');
  ws.open();
  assert.equal(JSON.parse(ws.sent[0]).type,'hello');
  assert.equal(JSON.parse(ws.sent[0]).audio_params.frame_duration,60);
  assert.equal(JSON.parse(ws.sent[0]).features.mcp,false);
  assert.ok(!('token' in JSON.parse(ws.sent[0])));
  assert.ok(!('device_id' in JSON.parse(ws.sent[0])));
  ws.message({type:'hello',session_id:'sess-1'});
  assert.deepEqual(JSON.parse(ws.sent[1]),{type:'listen',state:'start',mode:'auto',session_id:'sess-1'});
  assert.equal(h.phases.at(-1),'listening');
  assert.equal(s.connected,true);
  for (let round=1; round<=2;round++) {
    const before = ws.sent.length;
    h.feed(new Float32Array(128));
    assert.equal(ws.sent.length,before+1);
    assert.ok(ws.sent.at(-1) instanceof Uint8Array);
    ws.message({type:'stt',text:'query'+round});
    assert.equal(h.phases.at(-1),'thinking');
    ws.message({type:'llm',text:'reply'+round});
    ws.message({type:'tts',state:'start'});
    assert.equal(h.phases.at(-1),'preparing');
    const inside=ws.sent.length;
    h.feed(new Float32Array(128));
    assert.equal(ws.sent.length,inside,'mic suppressed while AI speaks');
    ws.audio();
    assert.equal(h.phases.at(-1),'playing');
    ws.message({type:'tts',state:'sentence_start',text:'reply'+round});
    ws.message({type:'tts',state:'stop'});
    assert.equal(h.phases.at(-1),'tail','server stop is NOT completion of playback');
    assert.equal(h.playbacks[0].drained,round);
    h.playbacks[0].finishTail();
    assert.equal(h.phases.at(-1),'listening');
  }
  assert.deepEqual(h.chats.map(x=>x.role),['user','assistant','user','assistant']);
  assert.equal(h.pipelines[0].resetCount,4);
  await s.stop();
  assert.equal(s.active,false);
  assert.equal(h.microphones[0].closeCalls,1);
  assert.equal(h.playbacks[0].closed,true);
  assert.equal(h.pipelines[0].closed,true);
  assert.equal(ws.closed,1);
  assert.equal(h.phases.at(-1),'idle');
});

test('no false thinking on empty STT, wrong session ignored; malformed TTS cannot reactivate', async()=>{
  const h=harness();await h.session.start();const ws=h.sockets[0];ws.open();
  ws.message({type:'hello',session_id:'valid'});
  ws.message({type:'stt',text:'  '});
  assert.equal(h.phases.at(-1),'listening');
  ws.message({type:'stt',text:'secret',session_id:'wrong'});
  assert.equal(h.chats.length,0);
  ws.message({type:'tts',state:'start',session_id:'wrong'});
  assert.equal(h.phases.at(-1),'listening');
  await h.session.stop();
  ws.message({type:'stt',text:'late'});
  assert.equal(h.chats.length,0);
});

test('bounded outgoing WS backpressure safely releases mic and codec',async()=>{
  const h=harness();await h.session.start();const ws=h.sockets[0];ws.open();
  ws.message({type:'hello',session_id:'ready'});
  ws.bufferedAmount=65537;
  h.feed(new Float32Array(128));
  await delay(0);
  assert.equal(h.phases.at(-1),'error');
  assert.equal(h.pipelines[0].closed,true);
  assert.equal(h.microphones[0].closeCalls,1);
});

test('native WS disconnection allows explicit, nonautomatic safe retry',async()=>{
  const h=harness();await h.session.start();const first=h.sockets[0];first.open();
  first.message({type:'hello',session_id:'id-1'});
  first.disconnect();await delay(0);
  assert.equal(h.phases.at(-1),'disconnected');
  assert.equal(h.session.active,false);
  assert.equal(h.sockets.length,1,'no background reconnect/credentials');
  assert.equal(await h.session.start(),true);
  assert.equal(h.sockets.length,2);
  await h.session.stop();
  assert.equal(h.microphones[1].closeCalls,1);
});

test('hello timeout tears down unresponsive socket without calling STT',async()=>{
  const h=harness({helloTimeoutMs:12}); await h.session.start(); h.sockets[0].open();
  await delay(35);
  assert.equal(h.phases.at(-1),'error');
  assert.equal(h.session.active,false);
  assert.equal(h.microphones[0].closeCalls,1);
});

test('user exits during async getUserMedia; no stale WebSocket is ever opened',async()=>{
  const h=harness({lateMic:true});
  const inFlight=h.session.start();
  assert.equal(h.session.active,true);
  await h.session.stop();
  h.releaseMic();
  assert.equal(await inFlight,false);
  assert.equal(h.microphones[0].closeCalls,1);
  assert.equal(h.sockets.length,0);
});

test('reject secret-bearing or external-looking WS URLs in P1 placeholder',()=>{
  for(const url of ['wss://a.invalid/voice/ws?token=abc','wss://user:password@a.invalid/voice/ws','https://a.invalid/voice/ws','wss://a.invalid/voice/ws#token','wss://a.invalid/devices/ws']){
    assert.throws(()=>createXiaozhiVoiceSession({wsUrl:url}),TypeError);
  }
});
