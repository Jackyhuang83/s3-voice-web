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

## P1-2 — isolated XiaoZhi continuous voice page (NOT deployed)

- `index.html`, `style.css` and `src/voice-ui.mjs` are an isolated, mobile-first Chrome UI. The original Open WebUI **left Voice Input** and text/image/web-search remain unchanged.
- `src/voice-session.mjs` is a **protocol-to-interface mapping only**: documented XiaoZhi v0.9.8 `hello`, `listen(start,auto)`, `stt`, `llm` and `tts(start,sentence_start,stop)`. It does not provide ASR, VAD, models or TTS. The tiny native WebSocket wrapper has explicit shutdown, half-duplex microphone sending and a fail-closed bounded 64 KiB outbound backlog.
- `src/browser-playback.mjs` consumes the **unaltered upstream XiaoZhi `blocking-queue.js`** and schedules audio through the browser **native Web Audio AudioBufferSourceNode**. Codec output comes exclusively from `libopus-wasm`. Playback advances microphone state only after the last `onended`, not prematurely on `tts.stop`; this avoids the old code's audible cut-off.
- The only new signal-processing glue is the existing P1-1 `audio-pipeline.mjs` 960-sample frame adapter. A `resetCapture()` method drops incomplete native-mic frames between half-duplex turns by reinitializing the **upstream** polyphase FIR module, not reinventing the filter.
- **No frontend secrets:** a token-free, same-origin `/voice/ws` path is reserved for P2. No keys, device IDs, OTA tokens, URL-query credentials or session history are persisted to JavaScript/localStorage. The standalone page will **not connect to production** until P2 provisions an authenticated WS route separately.
- The browser Import Map references **verbatim pinned upstream ESM assets**. CI packages public distribution using filesystem copies; **no bundler, new framework, independent server or locally reimplemented codec**.
- **Voice history is ephemeral** and separate from Open WebUI chat history. Chrome is primary, Safari remains backup; no iPhone human acceptance claimed.

### P1-2 evidence gates

CI uses the actual locked `libopus-wasm@0.4.1` + `@audio/resample-polyphase@1.1.1` and unmodified upstream FIFO queue, validates real PCM/Opus regression, and runs multiple protocol-only simulated turns with native session-disconnect/timeout/abort/backpressure checks. P1-1 continues to exercise **real Chrome getUserMedia + AudioWorklet** with a synthetic OS microphone. Separately, P1-2 headless Chrome injects deterministic synthetic PCM **only into the UI protocol test**, with a mock XiaoZhi WS peer; it exercises real browser AudioContext/AudioBufferSourceNode scheduling and real libopus-wasm packets and PCM decoding. Because GitHub headless Chrome has no actual speaker, its **speaker-onended callback is test-simulated** after scheduling; the independent Node unit tests verify it never resumes listening until all onended callbacks complete. **This is not proof of physically audible speaker playback**; P3 remains blocked until real Chrome audio acceptance. Combining these into one browser test was affected by asynchronous virtual-time permissions and gave nondeterministic false negatives. It does not authenticate against XiaoZhi or touch VPS.

**P2 blocker:** the historical OTA wrong-device-ID HTTP 200 security issue must not be bypassed; the /voice/ws route must reject unauthenticated, wrong device or cross-session traffic before a single live audio packet is exposed. **P3 blocker:** final Chrome iPhone continuous voice ≥10 minutes plus original left STT/normal chat regression, Safari optional fallback.


## P2-1 — Reuse existing owner login (isolated CI, NOT deployed)

The P2-1 candidate now uses **only** the original `s3-voice-webui-auth` owner
session, not any new authentication backend:

- Caddy aliases `/voice/api/session`, `/voice/api/login`, `/voice/api/logout`
  to the existing `/webui/api/*` endpoints. Original Auth performs the
  password check, same-Origin enforcement, Secure HttpOnly cookie issue and
  revocation; the browser never reads or stores the Cookie.
- `src/legacy-auth-client.mjs` only makes same-origin fetch calls with
  credentials, redirects forbidden, no URL keys and no localStorage.
  The password field is cleared after submit; no voice capture starts unless
  the session endpoint confirms an active **legacy** cookie. Logout stops the
  microphone before revoking the old session.
- This is a **separate existing owner login**, not automatic SSO with the
  Open WebUI `token`/`owui-session` cookies. If accepting a second login is
  unacceptable, a *mature approved identity solution* is needed; do not
  implement one from scratch or weaken the existing authorization.
- The real-Caddy synthetic CI verifies bad Origin, bad password, successful
  login + Cookie, /session, WS 101 with fake XiaoZhi hello, logout and 403.
  Headless Chrome separately tests the login form and microphone gating
  with a synthetic owner session; it does not prove live Cloudflare policies,
  actual playback, family identities or physically audible sound.
- Exact same `security/voice-sidecar-candidate.Caddyfile` runs in CI and
  is referenced by the optional, host-portless Compose sidecar. All actual
  networks, secret sources and upstream DNS require **explicit operator-
  verified** variables to make a candidate start; no guessed production
  topology, automatic Tunnel change or open new public port.
- CI emits a checksum-manifested public static bundle only; CI smoke pages,
  test credentials and all server-side keys are omitted. See
  `security/P2-1-CANDIDATE-ACCEPTANCE.md` for the one-time release and
  complete rollback gate.

**P2 production remains BLOCKED** pending actual Cloudflare Access
`/voice/*` coverage and ingress verification, authenticated browser WSS,
real XiaoZhi audio and acceptance of the separate legacy owner login. Keep
Open WebUI text/image/search/left STT, A03/A04 and physical ESP32-4B intact.
