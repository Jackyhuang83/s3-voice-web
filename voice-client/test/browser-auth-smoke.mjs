/** Synthetic Chrome DOM acceptance for original owner Auth login UI only.
 * No external WSS, Cloudflare account, real password, microphone or OTA.
 */
const result = document.createElement('pre');
result.id = 'ownerAuthSmoke';
result.textContent = 'VOICE_P2_1_OWNER_LOGIN_UI_PENDING';
document.body.append(result);
window.addEventListener('error', ev => {
  result.textContent='VOICE_P2_1_OWNER_LOGIN_UI_FAIL error '+String(ev.message).slice(0,120);
});
window.addEventListener('unhandledrejection', ev => {
  result.textContent='VOICE_P2_1_OWNER_LOGIN_UI_FAIL rejected '+String(ev.reason).slice(0,120);
});

let authorized = false, micAttempts = 0, sessions = 0;
const client = {
  async session() { sessions++; return authorized; },
  async login(secret) {
    if (secret !== 'CI_OWNER_ONLY_SYNTHETIC') return false;
    authorized = true;
    return true;
  },
  async logout() {
    authorized = false;
    return true;
  }
};
const {mountVoiceUI} = await import('./src/voice-ui.mjs');
mountVoiceUI({
  authClient: client,
  microphoneFactory: async () => {
    micAttempts++;
    throw new Error('SYNTHETIC_MIC_DISABLED');
  }
});
let currentStage = 'BOOT';
const wait = fn => new Promise((resolve, reject) => {
  if (fn()) return resolve();
  const observer = new MutationObserver(() => {
    if (fn()) { observer.disconnect(); resolve(); }
  });
  observer.observe(document.body, {attributes:true,subtree:true,childList:true,characterData:true});
  setTimeout(()=>{observer.disconnect();reject(new Error('UI waiting state timed out at '+currentStage+
    ' sessionState='+String(document.querySelector('#ownerAuthStatus')?.textContent).slice(0,55)+
    ' sessions='+sessions+
    ' panelHidden='+String(document.querySelector('#ownerAuthPanel')?.hidden)));},5000);
});
const panel=document.querySelector('#ownerAuthPanel');
const password=document.querySelector('#ownerSecret');
const form=document.querySelector('#ownerAuthForm');
const call=document.querySelector('#callToggle');
const logout=document.querySelector('#ownerLogout');

currentStage='INITIAL';
await wait(()=>sessions>0 &&
  document.querySelector('#ownerAuthStatus').textContent.includes('语音服务需要独立验证') &&
  !password.disabled && panel.hidden===false);
result.textContent='VOICE_P2_1_OWNER_LOGIN_UI_STAGE_INITIAL';
const initiallyBlocked = call.disabled && micAttempts === 0;
password.value = 'CI_INCORRECT';
form.requestSubmit();
currentStage='REJECTED';
await wait(()=>document.querySelector('#ownerAuthStatus').textContent.includes('验证失败'));
result.textContent='VOICE_P2_1_OWNER_LOGIN_UI_STAGE_REJECTED';
const invalidBlocked = call.disabled && micAttempts===0 && password.value==='';

password.value='CI_OWNER_ONLY_SYNTHETIC';
form.requestSubmit();
currentStage='AUTHORIZED';
await wait(()=>panel.hidden && call.disabled===false);
result.textContent='VOICE_P2_1_OWNER_LOGIN_UI_STAGE_AUTHORIZED';
const existingLoginGranted = micAttempts===0 && password.value==='';
call.click();
currentStage='MIC';
await wait(()=>micAttempts>0);
result.textContent='VOICE_P2_1_OWNER_LOGIN_UI_STAGE_MIC';
const attemptedOnlyAfterLogin = micAttempts === 1;
logout.click();
currentStage='LOGOUT';
await wait(()=>panel.hidden===false && call.disabled);
result.textContent='VOICE_P2_1_OWNER_LOGIN_UI_STAGE_LOGOUT';
const revoked = authorized===false && call.disabled;
result.textContent = [
  initiallyBlocked,invalidBlocked,existingLoginGranted,attemptedOnlyAfterLogin,revoked
].every(Boolean)
  ? 'VOICE_P2_1_OWNER_LOGIN_UI_FAIL_CLOSED_CHROME_PASS'
  : 'VOICE_P2_1_OWNER_LOGIN_UI_FAIL blocked=' + initiallyBlocked +
    ' invalid=' + invalidBlocked + ' loggedIn=' + existingLoginGranted +
    ' micGated=' + attemptedOnlyAfterLogin + ' revoked=' + revoked;
