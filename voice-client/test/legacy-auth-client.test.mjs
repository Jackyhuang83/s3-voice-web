import test from 'node:test';
import assert from 'node:assert/strict';
import { createLegacyAuthClient } from '../src/legacy-auth-client.mjs';

function harness({ active = false, validSecret = 'CI_PUBLIC_TEST_PASSWORD' } = {}) {
  const calls = [];
  const fakeFetch = async (path, opts) => {
    calls.push({ path, opts });
    assert.ok(path.startsWith('/voice/api/'));
    assert.equal(opts.credentials, 'same-origin');
    assert.equal(opts.mode, 'same-origin');
    assert.equal(opts.redirect, 'error');
    assert.equal(opts.cache, 'no-store');
    const response = (status, payload) => ({status, json: async () => payload});
    if (path === '/voice/api/session') {
      assert.equal(opts.method, 'GET');
      assert.equal(opts.body, undefined);
      return response(200, { authenticated: active });
    }
    if (path === '/voice/api/login') {
      assert.equal(opts.method, 'POST');
      assert.equal(opts.headers['Content-Type'], 'application/json');
      const payload=JSON.parse(opts.body);
      if (payload.secret !== validSecret) return response(401, {error:'access denied'});
      active = true;
      return response(200, {authenticated:true});
    }
    if (path === '/voice/api/logout') {
      assert.equal(opts.method, 'POST');
      assert.equal(opts.body, undefined);
      active = false;
      return response(200, {authenticated:false});
    }
    throw new Error('unexpected endpoint');
  };
  return {client: createLegacyAuthClient({fetchImpl:fakeFetch}), calls};
}

test('uses existing owner session, login and logout paths, never credentials in URL', async () => {
  const {client,calls} = harness();
  assert.equal(await client.session(),false);
  assert.equal(await client.login('wrong'),false);
  assert.equal(await client.login('CI_PUBLIC_TEST_PASSWORD'),true);
  assert.equal(await client.session(),true);
  assert.equal(await client.logout(),true);
  assert.equal(await client.session(),false);
  assert.deepEqual(calls.map(x=>x.path), [
    '/voice/api/session', '/voice/api/login', '/voice/api/login',
    '/voice/api/session', '/voice/api/logout', '/voice/api/session'
  ]);
  assert.ok(calls.every(x=>!x.path.includes('CI_PUBLIC_TEST_PASSWORD')&&!x.path.includes('?')));
  assert.ok(calls.every(x=>!('Authorization' in x.opts.headers)));
});

test('rejects absent and oversize credentials before network call', async () => {
  const {client,calls} = harness();
  await assert.rejects(()=>client.login(''), TypeError);
  await assert.rejects(()=>client.login('x'.repeat(513)), TypeError);
  await assert.rejects(()=>client.login(null), TypeError);
  assert.equal(calls.length,0);
});

test('fails closed on HTML Access challenge or unreachable original Auth', async () => {
  const invalid=createLegacyAuthClient({
    fetchImpl: async()=>({status:200,json:async()=>{throw new SyntaxError('HTML challenge')}})
  });
  await assert.rejects(()=>invalid.session(),SyntaxError);
  await assert.rejects(()=>invalid.login('CI_TEST'),SyntaxError);
  await assert.rejects(()=>invalid.logout(),SyntaxError);
  const denied=createLegacyAuthClient({fetchImpl:async()=>({status:503})});
  await assert.rejects(()=>denied.session());
  await assert.rejects(()=>denied.logout());
});

test('only authenticated true grants a voice session', async () => {
  const client=createLegacyAuthClient({fetchImpl:async()=>({status:200,json:async()=>({authenticated:'true'})})});
  assert.equal(await client.session(),false);
  assert.equal(await client.login('CI_TEST'),false);
});
