/**
 * XiaoZhi raw-Opus PCM format adapter ONLY. No homemade ASR/VAD/TTS, codec,
 * interpolation, WebSocket, recording engine, or playback algorithm.
 *
 * @audio/resample-polyphase@1.1.1: streaming polyphase FIR; MIT.
 * libopus-wasm@0.4.1: upstream libopus WASM; MIT/BSD.
 */
import { stream as resampleStream } from '@audio/resample-polyphase';
import { createEncoder, createDecoder, Application } from 'libopus-wasm';

export const XZ_RATE = 16000;
export const XZ_CHANNELS = 1;
export const XZ_FRAME_MS = 60;
export const XZ_SAMPLES = 960;

export async function createXiaozhiAudioPipeline(inputRate) {
  if (!Number.isInteger(inputRate) || inputRate < 8000 || inputRate > 192000) {
    throw new RangeError('inputRate must be an actual AudioContext.sampleRate');
  }
  let resampler = resampleStream({ from: inputRate, to: XZ_RATE });
  const encoder = await createEncoder({
    sampleRate: XZ_RATE, channels: XZ_CHANNELS, frameSize: XZ_SAMPLES,
    application: Application.Voip, bitrate: 16000, complexity: 5
  });
  let decoder;
  try {
    decoder = await createDecoder({
      sampleRate: XZ_RATE, channels: XZ_CHANNELS, maxFrameSize: XZ_SAMPLES * 2
    });
  } catch (error) {
    encoder.free();
    throw error;
  }
  const partial = new Float32Array(XZ_SAMPLES);
  let used = 0;
  let disposed = false;
  let ended = false;
  const assertOpen = () => { if (disposed) throw new Error('audio pipeline released'); };
  const packetsFromPcm = (pcm) => {
    const packets = [];
    let offset = 0;
    while (offset < pcm.length) {
      const take = Math.min(XZ_SAMPLES - used, pcm.length - offset);
      partial.set(pcm.subarray(offset, offset + take), used);
      used += take;
      offset += take;
      if (used === XZ_SAMPLES) {
        packets.push(encoder.encodeFloat(partial));
        used = 0;
      }
    }
    return packets;
  };
  return {
    inputRate,
    pushInput(chunk) {
      assertOpen();
      if (ended) throw new Error('audio pipeline already finished');
      if (!(chunk instanceof Float32Array)) throw new TypeError('mono Float32Array required');
      return packetsFromPcm(resampler.write(chunk));
    },
    // A new ASR turn must not inherit unfinished microphone samples from
    // the AI's previous speech. Only resets mature FIR/PCM framing state.
    resetCapture() {
      assertOpen();
      if (ended) throw new Error('audio pipeline already finished');
      resampler = resampleStream({ from: inputRate, to: XZ_RATE });
      used = 0;
      partial.fill(0);
    },
    finish() {
      assertOpen();
      if (ended) return [];
      ended = true;
      const result = packetsFromPcm(resampler.flush());
      // Only pad the final packet on conversation stop, not during live capture.
      if (used) {
        partial.fill(0, used);
        result.push(encoder.encodeFloat(partial));
        used = 0;
      }
      return result;
    },
    decode(packet) {
      assertOpen();
      if (!(packet instanceof Uint8Array) || packet.length === 0) {
        throw new TypeError('nonempty raw Opus Uint8Array required');
      }
      return decoder.decodeFloat(packet);
    },
    close() {
      if (disposed) return;
      disposed = true;
      partial.fill(0);
      used = 0;
      encoder.free();
      decoder.free();
    }
  };
}
