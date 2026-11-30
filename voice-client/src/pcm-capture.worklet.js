/**
 * Minimal AudioWorklet → Float32Array *interface*, not an ASR, VAD, resampler
 * or recorder implementation. Original AudioWorklet capture approach:
 * xinnan-tech/xiaozhi-esp32-server v0.9.8 main/digital-human/js/core/audio/recorder.js
 * Critical change: do NOT assume AudioContext has 16kHz; send actual-rate
 * Float32 blocks into the mature polyphase resampler outside this processor.
 */
class S3VoiceCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.running = false;
    this.port.onmessage = ({data}) => {
      if (data === 'start') this.running = true;
      if (data === 'stop') this.running = false;
    };
  }
  process(inputs) {
    if (!this.running) return true;
    const samples = inputs[0]?.[0];
    if (samples?.length) this.port.postMessage(new Float32Array(samples));
    return true;
  }
}
registerProcessor('s3-voice-capture', S3VoiceCaptureProcessor);
