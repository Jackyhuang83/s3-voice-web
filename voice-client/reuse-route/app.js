"use strict";
/* Only the original Auth login/session UI for the EXISTING /webui/ route.
 * This script does not own recording, ASR, TTS, WebSocket or credentials.
 * All sound and protocol logic remains in original webui/audio-ui.mjs.
 */
(() => {
  const el = id => document.getElementById(id);
  const loginView = el("loginView");
  const loginForm = el("loginForm");
  const loginBtn = el("loginBtn");
  const password = el("ownerPassword");
  const loginError = el("loginError");
  const chatView = el("chatView");
  const voiceBtn = el("voiceButton");
  const logoutBtn = el("logoutBtn");
  const sessionBar = el("ownerSessionBar");
  const base = "/webui/api/";

  function setLogin(active) {
    loginView.hidden = active;
    chatView.hidden = !active;
    sessionBar.hidden = !active;
    logoutBtn.hidden = !active;
    voiceBtn.disabled = !active;
    if (!active) voiceBtn.setAttribute("aria-pressed", "false");
  }

  async function request(path, options = {}) {
    const response = await fetch(base + path, {
      credentials: "same-origin",
      mode: "same-origin",
      cache: "no-store",
      redirect: "error",
      headers: { Accept: "application/json" },
      ...options
    });
    if (response.status !== 200) throw new Error("原有语音服务拒绝访问");
    const data = await response.json();
    if (typeof data?.authenticated !== "boolean") throw new Error("认证响应异常");
    return data.authenticated;
  }

  loginForm.addEventListener("submit", async event => {
    event.preventDefault();
    const secret = password.value;
    password.value = "";
    loginBtn.disabled = true;
    loginError.textContent = "";
    try {
      if (typeof secret !== "string" || !secret || secret.length > 512) throw new Error("invalid credential");
      const ok = await request("login", {
        method: "POST",
        headers: { Accept: "application/json", "Content-Type": "application/json" },
        body: JSON.stringify({ secret })
      });
      // Secure HttpOnly __Host-s3voice Cookie must have actually been stored.
      if (!ok || !(await request("session"))) throw new Error("session not established");
      setLogin(true);
    } catch {
      setLogin(false);
      loginError.textContent = "登录失败，请核对访问密码或稍后重试。";
    } finally {
      loginBtn.disabled = false;
    }
  });

  logoutBtn.addEventListener("click", async () => {
    // Trigger the original audio-ui.mjs listener on this SAME logout button:
    // stop microphone, all Opus sources and WS before ending the session.
    logoutBtn.disabled = true;
    setLogin(false);
    try { await request("logout", { method: "POST" }); } catch {
      loginError.textContent = "退出状态未确认，请刷新页面重新验证。";
    } finally {
      logoutBtn.disabled = false;
    }
  });

  setLogin(false);
  void (async () => {
    try { setLogin(await request("session")); }
    catch { setLogin(false); }
  })();
})();
