/**
 * Minimal browser lifecycle adapter around native Web Audio and the official
 * xiaozhi AudioWorklet capture pattern. No custom audio DSP or credentials.
 * Call from a genuine user action on Chrome; provide a same-origin Worklet URL.
 */
export async function openMicrophone({ onPcm, workletUrl } = {}) {
  if (typeof onPcm !== 'function') throw new TypeError('onPcm callback required');
  if (typeof workletUrl !== 'string' || !workletUrl.startsWith('/') || workletUrl.startsWith('//')) {
    throw new TypeError('same-origin absolute workletUrl required');
  }
  let media;
  let context;
  let source;
  let node;
  let silent;
  try {
    media = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true }
    });
    context = new AudioContext({ latencyHint: 'interactive' });
    if (context.state === 'suspended') await context.resume();
    await context.audioWorklet.addModule(workletUrl);
    source = context.createMediaStreamSource(media);
    node = new AudioWorkletNode(context, 's3-voice-capture');
    silent = context.createGain();
    silent.gain.value = 0;
    source.connect(node);
    node.connect(silent);
    silent.connect(context.destination);
    let active = true;
    node.port.onmessage = ({data}) => {
      if (active && data instanceof Float32Array) onPcm(data);
    };
    node.port.postMessage('start');
    return {
      sampleRate: context.sampleRate,
      context,
      async close() {
        if (!active) return;
        active = false;
        node.port.postMessage('stop');
        node.port.onmessage = null;
        source.disconnect();
        node.disconnect();
        silent.disconnect();
        media.getTracks().forEach(track => track.stop());
        await context.close();
      }
    };
  } catch (error) {
    try { source?.disconnect(); } catch { /* setup not complete */ }
    try { node?.disconnect(); } catch { /* setup not complete */ }
    try { silent?.disconnect(); } catch { /* setup not complete */ }
    media?.getTracks().forEach(track => track.stop());
    if (context && context.state !== 'closed') await context.close();
    throw error;
  }
}
