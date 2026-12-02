# P1-1: third-party audio modules and licensing

The runtime is **not** vendor-copied here; immutable npm package releases are
installed by the isolated build/test, with their own license notices retained:

- `libopus-wasm@0.4.1`: [openclaw/libopus-wasm](https://github.com/openclaw/libopus-wasm/tree/v0.4.1), MIT; compiled upstream libopus carries BSD terms. Exact historical npm tarball SHA-256: `f645938adcd3381dcae9827ef71248218eaeb8308b6339bd568d1c43a64c5ef8`. The project does not recompile or edit libopus.
- `@audio/resample-polyphase@1.1.1`: [audiojs/resample](https://github.com/audiojs/resample/tree/main/packages/resample-polyphase), MIT. Real-time streaming FIR reused unchanged, not an assistant-coded resampler.
- **Source reference only**: [official XiaoZhi digital-human v0.9.8](https://github.com/xinnan-tech/xiaozhi-esp32-server/tree/v0.9.8/main/digital-human), MIT. The tiny `pcm-capture.worklet.js` interface follows the public AudioWorklet pattern but does not copy the digital-human UI, global `Module`, credential-bearing OTA, WebSocket handler, recorder or proprietary assets. The original MIT attribution remains required for any future direct source reuse.

`voice-client` is isolated from Open WebUI, the existing browser Voice Input
and the working text/image/search path. No production routes or services change.

## Recorder

- Source: https://github.com/xiangyuecn/Recorder
- Pinned revision: `74180842defbcf1cf3c8bccabceb3cc0faed5b6f`
- File: `src/recorder-core.js`, unchanged Git blob `2a5a5bc390e0a30cc08c74a8bf030ecd97f8a865`.
- MIT: `RECORDER-MIT-LICENSE`, included in generated bundle.
- Uses upstream capture, streaming SampleData/frame alignment and pause/resume/close. Configures TrafficImgUrl="" and no-op CLog before constructing a Recorder instance; no external analytics or raw diagnostics. See upstream realtime PCM example assets/runtime-codes/teach.realtime.encode_transfer_frame_pcm.js.
