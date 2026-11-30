import test from 'node:test';
import assert from 'node:assert/strict';
import polyphase, { stream } from '@audio/resample-polyphase';
import { getPacketInfo } from 'libopus-wasm';
import { createXiaozhiAudioPipeline, XZ_RATE, XZ_SAMPLES, XZ_FRAME_MS } from '../src/audio-pipeline.mjs';

const tone = (rate, frequency = 440, amplitude = 0.35) =>
  Float32Array.from({ length: rate }, (_, i) =>
    Math.sin(2 * Math.PI * i * frequency / rate) * amplitude);

const join = (arrays) => {
  const result = new Float32Array(arrays.reduce((n, x) => n + x.length, 0));
  let start = 0;
  for (const a of arrays) { result.set(a, start); start += a.length; }
  return result;
};

for (const rate of [16000, 44100, 48000]) {
  test('upstream polyphase actual streaming resampler: ' + rate + ' to 16k', () => {
    const input = tone(rate);
    const expected = polyphase(input, { from: rate, to: XZ_RATE });
    const streaming = stream({ from: rate, to: XZ_RATE });
    const frames = [];
    for (let i = 0; i < input.length; i += 127) {
      frames.push(streaming.write(input.subarray(i, Math.min(i + 127, input.length))));
    }
    frames.push(streaming.flush());
    const actual = join(frames);
    assert.equal(actual.length, 16000);
    assert.deepEqual(actual, expected, 'mature streaming FIR must be split-independent');
  });
}

test('polyphase FIR attenuates a 12kHz alias before 48k -> 16k downsampling', () => {
  const low = polyphase(tone(48000, 1000), { from: 48000, to: 16000 });
  const high = polyphase(tone(48000, 12000), { from: 48000, to: 16000 });
  const rms = x => Math.sqrt(x.reduce((sum, n) => sum + n * n, 0) / x.length);
  assert.ok(rms(low) > 0.15);
  assert.ok(rms(high) < rms(low) * 0.04, 'stopband alias requires a proven FIR, not linear interpolation');
});

for (const inputRate of [16000, 44100, 48000]) {
  test('real libopus-wasm 0.4.1 raw 60ms Opus 1-second turn at inputRate=' + inputRate, async () => {
    assert.equal(XZ_SAMPLES, 960);
    assert.equal(XZ_FRAME_MS, 60);
    const pipeline = await createXiaozhiAudioPipeline(inputRate);
    const input = tone(inputRate);
    const packets = [];
    try {
      // 128-sample chunks approximate real AudioWorklet callback boundaries.
      for (let i = 0; i < input.length; i += 128) {
        packets.push(...pipeline.pushInput(input.subarray(i, i + 128)));
      }
      assert.equal(packets.length, 16, 'only complete live 960-sample packets');
      packets.push(...pipeline.finish());
      assert.equal(packets.length, 17, 'only terminal packet may be zero-padded');
      assert.deepEqual(pipeline.finish(), [], 'finish cannot double flush');
      let nonzero = 0;
      for (const packet of packets) {
        assert.ok(packet instanceof Uint8Array && packet.byteLength > 0 && packet.byteLength < 4000);
        const info = await getPacketInfo(packet, { sampleRate: XZ_RATE });
        assert.equal(info.durationMs, XZ_FRAME_MS, 'XiaoZhi raw Opus payload');
        assert.equal(info.channels, 1);
        const decoded = pipeline.decode(packet);
        assert.equal(decoded.length, XZ_SAMPLES);
        nonzero += decoded.some(value => Math.abs(value) > 1e-5) ? 1 : 0;
      }
      assert.ok(nonzero >= 15, 'real speech-band audio must not decode to silence');
      assert.throws(() => pipeline.pushInput(new Float32Array(100)), /finished/);
    } finally {
      pipeline.close();
      pipeline.close();
    }
    assert.throws(() => pipeline.decode(new Uint8Array([1])), /released/);
  });
}

test('input-rate, PCM types and lifecycle validation', async () => {
  await assert.rejects(createXiaozhiAudioPipeline(0), RangeError);
  await assert.rejects(createXiaozhiAudioPipeline(48000.5), RangeError);
  const p = await createXiaozhiAudioPipeline(48000);
  try {
    assert.throws(() => p.pushInput(new Int16Array(10)), TypeError);
    assert.throws(() => p.decode(new Uint8Array()), TypeError);
  } finally { p.close(); }
});
