/**
 * Thin fetch adapter for the EXISTING legacy owner's official HTTP contract.
 * No new auth scheme, token exchange, password storage, or browser crypto.
 * Caddy aliases /voice/api/{session,login,logout} to original AuthHandler.
 * Access still MUST protect all /voice/* before any public publication.
 */
const api = Object.freeze({
  session: '/voice/api/session',
  login: '/voice/api/login',
  logout: '/voice/api/logout'
});

export function createLegacyAuthClient({ fetchImpl = (...args) => fetch(...args) } = {}) {
  async function request(kind, { secret } = {}) {
    const path = api[kind];
    if (!path) throw new TypeError('unsupported original owner operation');
    const options = {
      method: kind === 'session' ? 'GET' : 'POST',
      credentials: 'same-origin',
      mode: 'same-origin',
      redirect: 'error',
      cache: 'no-store',
      headers: { Accept: 'application/json' }
    };
    if (kind === 'login') {
      if (typeof secret !== 'string' || !secret || secret.length > 512) {
        throw new TypeError('invalid owner credential');
      }
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify({ secret });
    }
    const response = await fetchImpl(path, options);
    if (!response || typeof response.status !== 'number') {
      throw new Error('owner session unavailable');
    }
    if (response.status !== 200) {
      if (kind === 'login' && (response.status === 401 || response.status === 403)) return false;
      throw new Error('owner session denied');
    }
    // Fail closed if an Access challenge HTML or unrelated upstream answered.
    const json = await response.json();
    return json?.authenticated === true;
  }

  return Object.freeze({
    session: () => request('session'),
    login: secret => request('login', { secret }),
    logout: async () => {
      // Logout has authenticated:false on success. Do not report logged out
      // merely because network request failed.
      const path = api.logout;
      const response = await fetchImpl(path, {
        method: 'POST', credentials: 'same-origin', mode: 'same-origin',
        redirect: 'error', cache: 'no-store',
        headers: { Accept: 'application/json' }
      });
      if (response.status !== 200) throw new Error('owner logout unavailable');
      const json = await response.json();
      if (json?.authenticated !== false) throw new Error('invalid owner logout response');
      return true;
    }
  });
}
