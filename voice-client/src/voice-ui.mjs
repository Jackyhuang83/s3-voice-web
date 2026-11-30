/** Minimal DOM UI for the isolated XiaoZhi voice client (not Open WebUI). */
import { createXiaozhiVoiceSession } from './voice-session.mjs';

export function mountVoiceUI({ microphoneFactory } = {}) {
const statusEl = document.querySelector('#callStatus');
const button = document.querySelector('#callToggle');
const log = document.querySelector('#conversation');
const phaseEl = document.querySelector('#callPhase');

const wsUrl = new URL('/voice/ws', window.location.href);
wsUrl.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
const workletUrl = new URL('./pcm-capture.worklet.js', import.meta.url).pathname;

const session = createXiaozhiVoiceSession({
  wsUrl: wsUrl.toString(),
  workletUrl,
  microphoneFactory,
  onState({phase, label}) {
    statusEl.textContent = label;
    phaseEl.textContent = phase === 'listening' ? '正在听' :
      phase === 'thinking' ? 'AI 思考中' :
      phase === 'playing' ? '语音播放中' :
      phase === 'tail' ? '正在播放尾音' :
      phase === 'preparing' ? '准备语音' :
      phase === 'connecting' || phase === 'handshake' ? '连接中' :
      phase === 'error' ? '连接异常' : phase === 'disconnected' ? '已断开' : '待机';
    button.textContent = session.active ? '结束通话' : '开始连续语音';
    button.setAttribute('aria-pressed', String(session.active));
    document.documentElement.dataset.phase = phase;
  },
  onChat({role, text}) {
    const item = document.createElement('article');
    item.className = role === 'user' ? 'message user' : 'message assistant';
    const name = document.createElement('span');
    name.className = 'speaker';
    name.textContent = role === 'user' ? '我' : 'AI 助手';
    const content = document.createElement('p');
    content.textContent = text; // never innerHTML / never echo secrets in logs
    item.append(name, content);
    log.append(item);
    while (log.children.length > 80) log.firstElementChild.remove();
    log.scrollTop = log.scrollHeight;
  }
});

button.addEventListener('click', async () => {
  button.disabled = true;
  try {
    if (session.active) await session.stop();
    else {
      log.replaceChildren();
      await session.start();
    }
  } finally {
    button.textContent = session.active ? '结束通话' : '开始连续语音';
    button.setAttribute('aria-pressed', String(session.active));
    button.disabled = false;
  }
});
window.addEventListener('pagehide', () => { void session.stop(); });
// Deliberately no automatic WSS reconnect or browser-stored credentials.
// P2 must provide private same-origin auth before the /voice/ws route exists.

return session;
}
