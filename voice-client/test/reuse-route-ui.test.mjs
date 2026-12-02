import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import fs from 'node:fs';
import path from 'node:path';

const js = fs.readFileSync(new URL('../reuse-route/app.js',import.meta.url),'utf8');
const html = fs.readFileSync(new URL('../reuse-route/index.html',import.meta.url),'utf8');

function fakeRuntime({ sessionStatus=200, delayedSession=false, loginStatus=200 } = {}) {
  const ids=['loginView','loginForm','loginBtn','ownerPassword','loginError',
    'chatView','voiceButton','logoutBtn','ownerSessionBar'];
  const elements=Object.fromEntries(ids.map(id=>[id,{
    hidden:false,disabled:false,value:'',textContent:'',attributes:{},handlers:{},
    addEventListener(name,cb){this.handlers[name]=cb;},
    setAttribute(name,value){this.attributes[name]=value;}
  }]));
  let authenticated=false;
  const calls=[];
  let unblockSession;
  const sessionWait = delayedSession ? new Promise(resolve=>{unblockSession=resolve;}) : null;
  const fetch=async(uri,opts)=>{
    calls.push({uri,opts});
    assert.ok(/^\/webui\/api\/(session|login|logout)$/.test(uri));
    assert.equal(opts.credentials,'same-origin');
    assert.equal(opts.cache,'no-store');
    assert.equal('mode' in opts,false);
    assert.equal('redirect' in opts,false);
    assert.equal('Accept' in (opts.headers || {}),false);
    const reply=(status,body)=>({status,ok:status>=200&&status<300,json:async()=>body});
    if(uri==='/webui/api/session') {
      if(sessionWait) await sessionWait;
      return sessionStatus === 200
        ? reply(200,{authenticated}) : reply(sessionStatus,{error:'access denied'});
    }
    if(uri==='/webui/api/login') {
      if(opts.method!=='POST'||JSON.parse(opts.body).secret!=='CI_ONLY_TEST_OWNER')
        return reply(403,{authenticated:false});
      if(loginStatus !== 200) return reply(loginStatus,{error:'access denied'});
      authenticated=true;
      return reply(200,{authenticated:true});
    }
    authenticated=false;
    return reply(200,{authenticated:false});
  };
  vm.runInNewContext(js,{document:{getElementById:id=>elements[id]},fetch});
  return {elements,calls,authenticated:()=>authenticated,
    unblockSession:()=>unblockSession?.()};
}
const flush=()=>new Promise(resolve=>setImmediate(resolve));

test('new UI preserves the exact old static/voice allowed routes and DOM',()=>{
  for(const id of ['voiceButton','voiceStatus','voiceMetrics','chatView',
    'loginView','loginForm','ownerPassword','loginError','logoutBtn']){
    assert.ok(html.includes('id="'+id+'"'),id);
  }
  for(const path of ['/webui/app.js','/webui/app.css','/webui/audio-ui.mjs'])
    assert.ok(html.includes(path),path);
  assert.ok(!html.includes('/voice/'));
  assert.ok(!html.includes('unsafe-inline'));
  assert.ok(!js.includes('new WebSocket('));
  // Browser request shape must stay byte-equivalent to the old UI: no
  // additional request mode, redirect policy or Accept negotiation.
  assert.ok(!js.includes('redirect: "error"'));
  assert.ok(!js.includes('mode: "same-origin"'));
  assert.ok(!js.includes('Accept: "application/json"'));
});

test('original owner cookie session, invalid password, login and logout gate',async()=>{
  const {elements,calls,authenticated}=fakeRuntime();
  await flush();
  assert.equal(elements.chatView.hidden,true);
  assert.equal(elements.voiceButton.disabled,true);
  assert.equal(elements.loginView.hidden,false);
  elements.ownerPassword.value='BAD_CI_TEST';
  await elements.loginForm.handlers.submit({preventDefault(){}});
  assert.equal(elements.chatView.hidden,true);
  assert.equal(elements.ownerPassword.value,'');
  assert.match(elements.loginError.textContent,/HTTP 403/);
  elements.ownerPassword.value='CI_ONLY_TEST_OWNER';
  await elements.loginForm.handlers.submit({preventDefault(){}});
  assert.equal(authenticated(),true);
  assert.equal(elements.chatView.hidden,false);
  assert.equal(elements.voiceButton.disabled,false);
  assert.equal(elements.logoutBtn.hidden,false);
  assert.equal(elements.ownerPassword.value,'');
  await elements.logoutBtn.handlers.click();
  assert.equal(authenticated(),false);
  assert.equal(elements.chatView.hidden,true);
  assert.equal(elements.voiceButton.disabled,true);
  assert.deepEqual(calls.map(x=>x.uri),[
    '/webui/api/session','/webui/api/login','/webui/api/login',
    '/webui/api/logout'
  ]);
  assert.ok(calls.every(x=>!x.uri.includes('?')));
  assert.ok(calls.every(x=>!x.opts.headers?.Authorization));
});

test('regression: public session GET denied does not negate a valid original owner POST',async()=>{
  const {elements,calls}=fakeRuntime({sessionStatus:403});
  await flush();
  assert.equal(elements.loginView.hidden,false);
  elements.ownerPassword.value='CI_ONLY_TEST_OWNER';
  await elements.loginForm.handlers.submit({preventDefault(){}});
  assert.equal(elements.loginError.textContent,'');
  assert.equal(elements.chatView.hidden,false);
  assert.equal(elements.voiceButton.disabled,false);
  assert.deepEqual(calls.map(c=>c.uri),['/webui/api/session','/webui/api/login']);
});

test('regression: late rejected startup session cannot revert successful login',async()=>{
  const {elements,unblockSession}=fakeRuntime({sessionStatus:403,delayedSession:true});
  elements.ownerPassword.value='CI_ONLY_TEST_OWNER';
  await elements.loginForm.handlers.submit({preventDefault(){}});
  assert.equal(elements.chatView.hidden,false);
  unblockSession();
  await flush();
  assert.equal(elements.chatView.hidden,false);
  assert.equal(elements.voiceButton.disabled,false);
});

test('HTTP login rejection remains rejected and reports stage without revealing password',async()=>{
  const {elements}=fakeRuntime({loginStatus:403});
  await flush();
  elements.ownerPassword.value='CI_ONLY_TEST_OWNER';
  await elements.loginForm.handlers.submit({preventDefault(){}});
  assert.equal(elements.chatView.hidden,true);
  assert.equal(elements.voiceButton.disabled,true);
  assert.match(elements.loginError.textContent,/HTTP 403/);
  assert.equal(elements.ownerPassword.value,'');
  assert.ok(!elements.loginError.textContent.includes('CI_ONLY_TEST_OWNER'));
});
