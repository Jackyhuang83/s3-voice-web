# Isolated mature-audio integration — P1-1 only

**Not a production voice application; no domain/Cloudflare/Caddy/4B/Open WebUI route is changed.** This directory supplies the browser audio input format boundary only. The P1-2 PR is responsible for minimal UI and xiaozhi hello/listen/stt/tts session messaging, P2 for private WSS auth and isolated route, P3 for actual Chrome acceptance.

## Proven upstream components

- `libopus-wasm@0.4.1` — self-contained MIT/BSD-licensed WASM, raw Opus 16kHz mono/60ms; **not homegrown encoder**.
- `@audio/resample-polyphase@1.1.1` — mature FIR source module with `write()/flush()`; used without algorithm modification, not a hand-written linear resampler.
- Unmodified `vendor/xiaozhi-blocking-queue.js` from upstream v0.9.8 MIT; P1-1 tests FIFO and bounded timeouts. **Caveat:** its `clear()` does not resolve consumers blocked in an unbounded `dequeue()`; P1-2 cannot use it as a cancellable waiting loop without a proven mature lifecycle strategy.
- `src/pcm-capture.worklet.js` and `src/browser-capture.mjs`: the minimal WebAudio **platform** interface to produce raw Float32 blocks with the real `AudioContext.sampleRate`. No DSP in the worklet. The rate is *not* assumed to be 16kHz.
- `src/audio-pipeline.mjs` only concatenates native Float32 PCM into 960-sample frames and invokes the unchanged mature resampler/Opus API. No VAD/ASR/TTS, message protocol, proxy or application frontend is invented.

## Isolated CI acceptance

Under Node 22, install **exact** published upstream versions and execute `npm test` inside `voice-client`. Tests use the **real Opus WASM** and **real polyphase FIR**, not fake stand-ins: 16k/44.1k/48k, 128-sample split invariance, alias rejection, Opus 30+ packets at 16k/60ms, terminal-only pad, encoder/decoder cleanup. Additional test uses the unmodified official FIFO queue.

The real Google Chrome browser smoke starts an isolated 127.0.0.1 static server and calls the browser's actual `getUserMedia`/AudioWorklet APIs with **synthetic Chrome fake-media flags** (no user audio). It verifies callback Float32 frames, actual context rate and stop/close cleanup. Chrome smoke is **NOT** proof of a human iPhone microphone or live XiaoZhi API; those remain separate P2/P3 acceptance gates.

No `npm install`, build, CI, or stage process touches `deploy/openwebui`, Model API, Whisper, production secrets, Cloudflare Access, main domain routes, A03/A04 or any hardware.

License/attribution: see [THIRD_PARTY_NOTICES](vendor/THIRD_PARTY_NOTICES.md) and the upstream XiaoZhi MIT file.
