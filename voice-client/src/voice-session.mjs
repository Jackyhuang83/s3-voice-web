/**
 * XiaoZhi v0.9.8 HELLO/LISTEN/STT/LLM/TTS event-to-UI adapter.
 * Official protocol source: xinnan-tech/xiaozhi-esp32-server tag v0.9.8
 * main/digital-human/js/core/network/websocket.js.
 *
 * No homemade WebSocket server, ASR, VAD, LLM, TTS, codec, token, user store,
 * reconnect loop or alternative voice protocol. P2 supplies a PRIVATE,
 * same-origin, authenticated /voice/ws route; it is NOT served in P1.
 */
import { createXiaozhiAudioPipeline } from './audio-pipeline.mjs';
import { openMicrophone } from './browser-capture.mjs';
import { createBrowserPlayback } from './browser-playback.mjs';

const labels = Object.freeze({
  authorizing: '正在取得麦克风权限…',
  connecting: '正在连接语音服务…',
  handshake: '等待小智服务响应…',
  listening: '正在听，请说话',
  thinking: '已识别，AI 正在思考或准备回复…',
  preparing: 'AI 正在准备语音，麦克风暂停',
  playing: 'AI 正在语音回答，麦克风暂停',
  tail: '正在播放最后一段语音…',
  idle: '通话已结束',
  disconnected: '连接已断开，可重新开始',
  error: '语音不可用，请检查登录或连接'
});

const HELLO = Object.freeze({
  type: 'hello',
  version: 1,
  transport: 'websocket',
  features: { mcp: false },
  audio_params: { format: 'opus', sample_rate: 16000, channels: 1, frame_duration: 60 }
});

function validateVoiceUrl(value) {
  const url = new URL(value);
  if (!['ws:', 'wss:'].includes(url.protocol) || url.username || url.password ||
      url.search || url.hash || !url.pathname.endsWith('/voice/ws')) {
    throw new TypeError('private, token-free /voice/ws URL required');
  }
  if (typeof window !== 'undefined' &&
      (url.host !== window.location.host ||
       (window.location.protocol === 'https:' && url.protocol !== 'wss:'))) {
    throw new TypeError('voice socket must use the current protected origin');
  }
  return url.toString();
}

export function createXiaozhiVoiceSession({
  wsUrl,
  workletUrl,
  onState = () => {},
  onChat = () => {},
  socketFactory = url => new WebSocket(url),
  microphoneFactory = openMicrophone,
  pipelineFactory = createXiaozhiAudioPipeline,
  playbackFactory = createBrowserPlayback,
  helloTimeoutMs = 12000
} = {}) {
  const privateWsUrl = validateVoiceUrl(wsUrl);
  if (!Number.isFinite(helloTimeoutMs) || helloTimeoutMs <= 0) {
    throw new TypeError('positive handshake timeout required');
  }
  let active = null;
  const emit = phase => onState({ phase, label: labels[phase] });
  const current = s => s && active === s && !s.cancelled;
  const json = (s, message) => {
    if (!current(s) || s.ws?.readyState !== 1) return false;
    s.ws.send(JSON.stringify(message));
    return true;
  };
  const safeChat = (role, text) => {
    if (typeof text === 'string' && text.trim()) {
      onChat({ role, text: text.trim().slice(0, 4000) });
    }
  };

  async function stop(phase = 'idle') {
    const s = active;
    if (!s) return;
    active = null;
    s.cancelled = true;
    s.ready = false;
    clearTimeout(s.helloTimer);
    if (s.ws) {
      s.ws.onopen = s.ws.onmessage = s.ws.onclose = s.ws.onerror = null;
      try { if (s.ws.readyState <= 1) s.ws.close(1000, 'voice-exit'); }
      catch { /* socket already closed */ }
    }
    s.playback?.close();
    s.pipeline?.close();
    try { await s.mic?.close(); } catch { /* media already released */ }
    emit(phase);
  }

  function handlePcm(s, chunk) {
    if (!current(s) || !s.ready || s.speaking || s.ws?.readyState !== 1) return;
    if (s.ws.bufferedAmount > 65536) {
      void stop('error'); // Never pile up unbounded audio after network stalls.
      return;
    }
    try {
      for (const packet of s.pipeline.pushInput(chunk)) s.ws.send(packet);
    } catch {
      void stop('error');
    }
  }

  function onAudio(s, data) {
    if (!current(s) || !s.ready || !s.speaking || !s.pipeline || !s.playback) return;
    try {
      const packet = data instanceof ArrayBuffer ? new Uint8Array(data) :
        data instanceof Uint8Array ? data : null;
      if (!packet?.length) return;
      s.playback.enqueue(s.pipeline.decode(packet));
      if (!s.ttsStopping) emit('playing');
    } catch {
      void stop('error');
    }
  }

  function onControl(s, data) {
    if (!current(s)) return;
    let msg;
    try { msg = JSON.parse(data); } catch { return; }
    if (!msg || typeof msg !== 'object' || typeof msg.type !== 'string') return;
    if (msg.type === 'hello') {
      if (s.ready || typeof msg.session_id !== 'string' ||
          !msg.session_id || msg.session_id.length > 256) return;
      s.sessionId = msg.session_id;
      s.ready = true;
      clearTimeout(s.helloTimer);
      s.helloTimer = null;
      json(s, { type: 'listen', state: 'start', mode: 'auto', session_id: s.sessionId });
      emit('listening');
      return;
    }
    if (!s.ready || (msg.session_id && msg.session_id !== s.sessionId)) return;
    if (msg.type === 'stt' && !s.speaking) {
      if (typeof msg.text === 'string' && msg.text.trim()) {
        if (s.lastStt !== msg.text.trim()) safeChat('user', msg.text);
        s.lastStt = msg.text.trim();
        emit('thinking'); // Never claim "AI thinking" merely for a mic start.
      }
    } else if (msg.type === 'llm') {
      if (typeof msg.text === 'string' && msg.text.trim() &&
          !s.assistantFragments.has(msg.text.trim())) {
        s.assistantFragments.add(msg.text.trim());
        safeChat('assistant', msg.text);
      }
    } else if (msg.type === 'tts') {
      if (msg.state === 'start') {
        s.speaking = true;
        s.ttsStopping = false;
        s.pipeline.resetCapture();
        s.playback.startTurn();
        emit('preparing');
      } else if (msg.state === 'sentence_start') {
        if (typeof msg.text === 'string' && msg.text.trim() &&
            !s.assistantFragments.has(msg.text.trim())) {
          s.assistantFragments.add(msg.text.trim());
          safeChat('assistant', msg.text);
        }
      } else if (msg.state === 'stop' && s.speaking && !s.ttsStopping) {
        s.ttsStopping = true;
        emit('tail');
        s.playback.endTurn(); // Stop is a packet boundary, not proof audio ended.
      }
    }
  }

  function onTailDrain(s) {
    if (!current(s) || !s.speaking || !s.ttsStopping) return;
    s.speaking = false;
    s.ttsStopping = false;
    s.lastStt = '';
    s.assistantFragments.clear();
    s.pipeline.resetCapture();
    emit('listening'); // Resume only when browser audio sources actually end.
  }

  async function start() {
    if (active) return false;
    const s = {
      cancelled: false, ready: false, speaking: false, ttsStopping: false,
      mic: null, pipeline: null, playback: null, ws: null, helloTimer: null,
      sessionId: null, lastStt: '', assistantFragments: new Set()
    };
    active = s;
    emit('authorizing');
    try {
      const mic = await microphoneFactory({ workletUrl, onPcm: frame => handlePcm(s, frame) });
      if (!current(s)) { await mic.close(); return false; }
      s.mic = mic;
      const pipeline = await pipelineFactory(mic.sampleRate);
      if (!current(s)) { pipeline.close(); return false; }
      s.pipeline = pipeline;
      s.playback = playbackFactory({
        context: mic.context,
        onDrain: () => onTailDrain(s),
        onError: () => { void stop('error'); }
      });
      emit('connecting');
      const ws = socketFactory(privateWsUrl);
      if (!current(s)) { ws.close(); return false; }
      s.ws = ws;
      ws.binaryType = 'arraybuffer';
      ws.onopen = () => {
        if (!current(s)) return;
        emit('handshake');
        json(s, HELLO);
        s.helloTimer = setTimeout(() => {
          if (current(s) && !s.ready) void stop('error');
        }, helloTimeoutMs);
      };
      ws.onmessage = event => {
        if (!current(s)) return;
        if (typeof event.data === 'string') onControl(s, event.data);
        else if (event.data instanceof Blob) {
          // WebSocket binaryType=arraybuffer; Blob is a guarded fallback only.
          void event.data.arrayBuffer().then(bytes => onAudio(s, bytes)).catch(() => {
            if (current(s)) void stop('error');
          });
        } else onAudio(s, event.data);
      };
      ws.onerror = () => { if (current(s)) void stop('error'); };
      ws.onclose = () => { if (current(s)) void stop('disconnected'); };
      return true;
    } catch {
      if (current(s)) await stop('error');
      return false;
    }
  }

  return {
    start, stop,
    get active() { return !!active; },
    get connected() { return !!active?.ready; }
  };
}
