/**
 * Thin native Web Audio playback adapter. We reuse the unmodified official
 * XiaoZhi BlockingQueue (MIT), the already-audited libopus-wasm decoder in the
 * PCM adapter, and browser-native AudioBufferSourceNode scheduling.
 * No custom codec, jitter DSP, VAD, ASR or TTS engine.
 *
 * Upstream reference: xinnan-tech/xiaozhi-esp32-server v0.9.8
 * main/digital-human/js/core/audio/{player,stream-context}.js
 * We avoid the official test UI's perpetual uncancellable playback loops.
 */
import BlockingQueue from '../vendor/xiaozhi-blocking-queue.js';

export function createBrowserPlayback({ context, onDrain = () => {}, onError = () => {} }) {
  if (!context?.createBuffer || !context?.createBufferSource) {
    throw new TypeError('native Web Audio context required');
  }
  const q = new BlockingQueue();
  const sources = new Set();
  let closed = false;
  let draining = false;
  let ending = false;
  let playbackUntil = context.currentTime;
  const maybeDrain = () => {
    if (ending && !draining && q.length === 0 && sources.size === 0 && !closed) {
      ending = false;
      onDrain();
    }
  };
  const schedule = (samples) => {
    if (!(samples instanceof Float32Array) || samples.length === 0) {
      throw new TypeError('decoded Float32 PCM required');
    }
    const buffer = context.createBuffer(1, samples.length, 16000);
    buffer.copyToChannel(samples, 0);
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(context.destination);
    const at = Math.max(context.currentTime + 0.08, playbackUntil);
    if (at - context.currentTime > 3) {
      source.disconnect();
      throw new Error('playback queue exceeds bounded 3-second horizon');
    }
    sources.add(source);
    source.onended = () => {
      sources.delete(source);
      source.disconnect();
      maybeDrain();
    };
    source.start(at);
    playbackUntil = at + buffer.duration;
  };
  const flush = async () => {
    try {
      // Never await an empty queue. Official dequeue() otherwise blocks even
      // after clear(), so stop/abort must never strand a consumer.
      while (!closed && q.length > 0) {
        const pending = await q.dequeue();
        for (const pcm of pending) {
          if (closed) break;
          schedule(pcm);
        }
      }
    } catch (error) {
      if (!closed) onError(error);
    } finally {
      draining = false;
      maybeDrain();
    }
  };
  return {
    startTurn() {
      if (closed) throw new Error('playback released');
      ending = false;
      playbackUntil = Math.max(context.currentTime, playbackUntil);
    },
    enqueue(samples) {
      if (closed) throw new Error('playback released');
      q.enqueue(samples);
      if (!draining) {
        draining = true;
        void flush();
      }
    },
    endTurn() {
      if (closed) return;
      ending = true;
      maybeDrain();
    },
    close() {
      if (closed) return;
      closed = true;
      ending = false;
      q.clear();
      for (const source of sources) {
        source.onended = null;
        try { source.stop(); } catch { /* source already stopped */ }
        source.disconnect();
      }
      sources.clear();
    },
    get pending() { return q.length + sources.size; }
  };
}
