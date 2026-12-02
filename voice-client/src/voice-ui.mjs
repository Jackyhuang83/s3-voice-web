/** Minimal DOM UI for the isolated XiaoZhi voice client (not Open WebUI). */
import { createXiaozhiVoiceSession } from './voice-session.mjs';
import { createLegacyAuthClient } from './legacy-auth-client.mjs';

export function mountVoiceUI({ microphoneFactory, authClient = createLegacyAuthClient() } = {}) {
const statusEl = document.querySelector('#callStatus');
const button = document.querySelector('#callToggle');
const log = document.querySelector('#conversation');
const phaseEl = document.querySelector('#callPhase');

const ownerPanel = document.querySelector('#ownerAuthPanel');
const ownerForm = document.querySelector('#ownerAuthForm');
const ownerSecret = document.querySelector('#ownerSecret');
const ownerStatus = document.querySelector('#ownerAuthStatus');
const ownerSubmit = document.querySelector('#ownerAuthSubmit');
const ownerSessionBar = document.querySelector('#ownerSessionBar');
const ownerLogout = document.querySelector('#ownerLogout');
let ownerAuthorized = false;
let ownerBusy = true;

// The backend is the ORIGINAL Auth service; this frontend only gates a call.
// Never store a password, token or Cookie in JS, URLs or localStorage.
function showOwnerState(authorized, status = '') {
  ownerAuthorized = authorized === true;
  ownerPanel.hidden = ownerAuthorized;
  ownerSessionBar.hidden = !ownerAuthorized;
  ownerStatus.textContent = status;
  button.disabled = !ownerAuthorized || ownerBusy;
}
async function refreshOwnerSession() {
  ownerBusy = true;
  showOwnerState(false, '正在检查语音会话…');
  try {
    const active = await authClient.session();
    ownerBusy = false;
    showOwnerState(active, active ? '' : '语音服务需要独立验证。');
  } catch {
    ownerBusy = false;
    showOwnerState(false, '语音认证服务暂不可用，未连接麦克风。');
  }
}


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


ownerForm.addEventListener('submit', async event => {
  event.preventDefault();
  if (ownerBusy) return;
  ownerBusy = true;
  ownerSubmit.disabled = true;
  const secret = ownerSecret.value;
  ownerSecret.value = ''; // Do not leave a credential in the DOM after submit.
  showOwnerState(false, '正在验证现有语音会话…');
  try {
    const accepted = await authClient.login(secret);
    // Auth's HTTP response alone is not enough; require the Secure HttpOnly
    // Cookie to be accepted by the browser and confirmed through /session.
    const active = accepted && await authClient.session();
    ownerBusy = false;
    showOwnerState(active === true, active
      ? '' : '验证失败或会话未建立，请核对现有语音服务访问密码。');
  } catch {
    ownerBusy = false;
    showOwnerState(false, '认证暂不可用，未开启语音连接。');
  } finally {
    ownerSubmit.disabled = false;
  }
});
ownerLogout.addEventListener('click', async () => {
  if (ownerBusy) return;
  ownerBusy = true;
  ownerLogout.disabled = true;
  try {
    await session.stop();
    await authClient.logout();
    showOwnerState(false, '已退出语音会话。');
  } catch {
    showOwnerState(false, '退出请求无法确认，语音已停止。');
  } finally {
    ownerBusy = false;
    ownerLogout.disabled = false;
    showOwnerState(false, ownerStatus.textContent);
  }
});
button.addEventListener('click', async () => {
  button.disabled = true;
  try {
    if (session.active) await session.stop();
    else {
      // Expired/revoked owner sessions never get to request a microphone.
      let active = false;
      try { active = await authClient.session(); } catch { /* fail closed */ }
      if (!active) {
        ownerBusy = false;
        showOwnerState(false, '语音会话已过期，请重新验证。');
        return;
      }
      log.replaceChildren();
      await session.start();
    }
  } finally {
    button.textContent = session.active ? '结束通话' : '开始连续语音';
    button.setAttribute('aria-pressed', String(session.active));
    // A pending media-start completion must never re-enable a call after
    // owner logout or session expiry; server-side WSS still checks Cookie.
    button.disabled = !ownerAuthorized || ownerBusy;
  }
});
window.addEventListener('pagehide', () => { void session.stop(); });
// Deliberately no automatic WSS reconnect or browser-stored credentials.
// The only additional P2 calls go through Caddy to existing Auth.
void refreshOwnerSession();

return session;
}
