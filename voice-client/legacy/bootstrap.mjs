/**
 * Only the DOM/auth bridge for the ORIGINAL 2026-11-28 XiaoZhi audio-ui.mjs.
 * Browser audio, Opus, WS protocol, packet queue, TTS tail remain in
 * separately SHA-pinned old-source modules. No password/Token persistence.
 */
import { createLegacyAuthClient } from '../src/legacy-auth-client.mjs';

export function mountLegacyOwnerGate({ auth = createLegacyAuthClient(), loadVoice = () => import('./audio-ui.mjs') } = {}) {
  const panel = document.getElementById('ownerAuthPanel');
  const form = document.getElementById('ownerAuthForm');
  const password = document.getElementById('ownerSecret');
  const status = document.getElementById('ownerAuthStatus');
  const submit = document.getElementById('ownerAuthSubmit');
  const bar = document.getElementById('ownerSessionBar');
  const call = document.getElementById('chatView');
  const mic = document.getElementById('voiceButton');
  const logout = document.getElementById('logoutBtn');
  let busy = true;
  let loaded = false;

  const state = (authenticated, message) => {
    panel.hidden = authenticated;
    bar.hidden = !authenticated;
    call.hidden = !authenticated;
    mic.disabled = !authenticated || busy;
    status.textContent = message || '';
  };
  async function enable() {
    if (!loaded) {
      // The old JS finds the legacy button/status DOM nodes by their IDs.
      await loadVoice();
      loaded = true;
    }
    busy = false;
    state(true, '');
  }
  async function refresh() {
    busy = true;
    state(false, '正在检查已有语音会话…');
    try {
      if (await auth.session()) await enable();
      else {
        busy = false;
        state(false, '使用原有语音服务访问密码验证。');
      }
    } catch {
      busy = false;
      state(false, '当前无法验证语音会话，麦克风保持关闭。');
    }
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy) return;
    const secret = password.value;
    password.value = '';
    busy = true;
    submit.disabled = true;
    state(false, '正在验证原有语音服务…');
    try {
      if (await auth.login(secret) && await auth.session()) await enable();
      else {
        busy = false;
        state(false, '密码不正确或会话未建立。');
      }
    } catch {
      busy = false;
      state(false, '语音认证暂不可用，未连接麦克风。');
    } finally {
      submit.disabled = false;
    }
  });
  logout.addEventListener('click', async () => {
    if (busy) return;
    busy = true;
    logout.disabled = true;
    state(false, '正在退出…');
    // Original audio-ui.mjs listens on the SAME logout button to stop
    // all running microphone, WS and native AudioContext resources.
    try {
      await auth.logout();
      state(false, '已退出语音会话。');
    } catch {
      state(false, '退出请求未确认；语音入口已停止。');
    } finally {
      busy = false;
      logout.disabled = false;
    }
  });
  window.addEventListener('s3voice-owner-session-expired', () => {
    busy = false;
    state(false, '语音会话已到期，请重新验证。');
  });
  void refresh();
  return { refresh };
}

if (typeof document !== 'undefined' && document.getElementById('ownerAuthForm')) {
  mountLegacyOwnerGate();
}
