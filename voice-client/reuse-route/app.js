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
  let loginGeneration = 0; // Prevent a stale startup session probe from undoing a completed login.

  function setLogin(active) {
    loginView.hidden = active;
    chatView.hidden = !active;
    sessionBar.hidden = !active;
    logoutBtn.hidden = !active;
    voiceBtn.disabled = !active;
    if (!active) voiceBtn.setAttribute("aria-pressed", "false");
  }

  async function request(path, options = {}) {
    // The original working /webui/app.js fetch contract: do not append
    // Accept/mode/redirect overrides. Only DOM and status reporting differ.
    const response = await fetch(base + path, {
      credentials: "same-origin",
      cache: "no-store",
      ...options
    });
    let data;
    try { data = await response.json(); } catch { data = {}; }
    if (!response.ok) throw new Error("AUTH_HTTP_" + response.status);
    if (typeof data?.authenticated !== "boolean") throw new Error("认证响应异常");
    return data.authenticated;
  }

  loginForm.addEventListener("submit", async event => {
    event.preventDefault();
    ++loginGeneration;
    const secret = password.value;
    password.value = "";
    loginBtn.disabled = true;
    loginError.textContent = "";
    try {
      if (typeof secret !== "string" || !secret || secret.length > 512) throw new Error("invalid credential");
      const ok = await request("login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ secret })
      });
      // Preserve the proven old UI contract: the original Auth POST/200
      // authenticated:true is the login result. A second GET /session is NOT
      // part of login and may be denied by an independently scoped edge.
      // The original Caddy forward_auth remains authoritative for voice WS.
      if (!ok) throw new Error("AUTH_RESPONSE_FALSE");
      setLogin(true);
    } catch (error) {
      setLogin(false);
      const code = /^AUTH_HTTP_(\d{3})$/.exec(String(error?.message || ""));
      loginError.textContent = code
        ? "登录接口拒绝访问（HTTP " + code[1] + "），不是会话检查失败。"
        : "登录请求失败；未确认密码错误，请检查连接后重试。";
    } finally {
      loginBtn.disabled = false;
    }
  });

  logoutBtn.addEventListener("click", async () => {
    ++loginGeneration;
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
  const startupGeneration = loginGeneration;
  void (async () => {
    try {
      const active = await request("session");
      if (startupGeneration === loginGeneration) setLogin(active);
    } catch {
      if (startupGeneration === loginGeneration) setLogin(false);
    }
  })();
})();
