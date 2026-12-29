// #3732 "Sign in with Google" on the console (owner only), no keys in the browser. Worker-level suite: fake D1 (node:sqlite), a fake Google
// (key set + token endpoint, tokens signed here with a local RSA key). No browser, no network. Run: tools/console/tests/run.sh (or `node login.test.js` after it built the worker).
const L = require('./lib');
const crypto = require('crypto');
const { DatabaseSync } = require('node:sqlite');
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const m = await L.worker();
  const sq = new DatabaseSync(':memory:');
  const st = sql => { let a = []; return { bind(...x) { a = x; return this; },
    async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; },
    async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
  const OWNER = 'owner@gmail.example', CID = 'client-123.apps.example', CSEC = 'GOCSPX-very-secret-value';
  const env = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_PUSH_KEY: 'push-k', CONSOLE_READ_KEY: 'read-k', CONSOLE_ANSWER_KEY: 'ans-k', GOOGLE_CLIENT_ID: CID, GOOGLE_CLIENT_SECRET: CSEC, OWNER_EMAIL: OWNER };
  const w = (u, o, e) => m.default.fetch(new Request('https://oren.test' + u, o), e || env);
  const b64u = b => Buffer.from(b).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const jsonB = o => b64u(JSON.stringify(o));
  // ---- a fake Google: its published key set, and a token endpoint that checks the code, PKCE, client id/secret and redirect uri like the real one
  const kp = crypto.generateKeyPairSync('rsa', { modulusLength: 2048 }), other = crypto.generateKeyPairSync('rsa', { modulusLength: 2048 });
  const pub = (k, kid) => ({ ...k.publicKey.export({ format: 'jwk' }), kid, alg: 'RS256', use: 'sig' });
  let keyset = { keys: [pub(kp, 'k1')] }, certFetches = 0, tokenCalls = [];
  const codes = new Map();                       // code -> { challenge, claims, head, key, sign }
  const sign = (claims, o = {}) => { const head = { alg: 'RS256', typ: 'JWT', kid: 'k1', ...(o.head || {}) }, si = jsonB(head) + '.' + jsonB(claims);
    if (o.alg === 'none') return si + '.';
    return si + '.' + b64u(crypto.sign('RSA-SHA256', Buffer.from(si), o.key || kp.privateKey)); };
  const realFetch = globalThis.fetch; let googleDown = false;
  globalThis.fetch = async (u, o) => { u = String(u);
    if (u === 'https://www.googleapis.com/oauth2/v3/certs') { certFetches++; return new Response(JSON.stringify(keyset), { status: 200, headers: { 'cache-control': 'public, max-age=21000' } }); }
    if (u === 'https://oauth2.googleapis.com/token') { if (googleDown) return new Response('x', { status: 500 });
      const f = new URLSearchParams(String(o.body)); tokenCalls.push(Object.fromEntries(f)); const c = codes.get(f.get('code'));
      const good = c && f.get('grant_type') === 'authorization_code' && f.get('client_id') === CID && f.get('client_secret') === CSEC && f.get('redirect_uri') === 'https://oren.test/api/console/auth/callback'
        && b64u(crypto.createHash('sha256').update(f.get('code_verifier') || '').digest()) === c.challenge;
      if (!good) return new Response(JSON.stringify({ error: 'invalid_grant' }), { status: 400 });
      return new Response(JSON.stringify({ id_token: c.token(), access_token: 'x', token_type: 'Bearer' }), { status: 200 }); }
    throw new Error('unexpected fetch ' + u); };
  const cookiesOf = r => (r.headers.getSetCookie ? r.headers.getSetCookie() : [r.headers.get('set-cookie')].filter(Boolean));
  const cookie = (r, n) => cookiesOf(r).find(c => c.startsWith(n + '=')) || '';
  const cval = c => c.split(';')[0].split('=').slice(1).join('=');
  const sessions = () => sq.prepare('SELECT * FROM con_sessions').all();
  const reset = () => { sq.exec('DELETE FROM con_sessions; DELETE FROM con_login'); tokenCalls = []; };
  // a whole login: start -> (Google answers with `claims`) -> callback. o: { claims, token (overrides), state, dropCookie, query }
  const now = () => Math.floor(Date.now() / 1000);
  const login = async (o = {}) => {
    sq.exec('DELETE FROM con_login');       // (the rate limit has its own test at the end)
    const s = await w('/api/console/auth/start'); const loc = new URL(s.headers.get('location') || 'https://none.test/');
    const oa = cookie(s, 'con_oa'), p = loc.searchParams, code = 'code-' + crypto.randomBytes(6).toString('hex');
    const claims = { iss: 'https://accounts.google.com', aud: CID, sub: '1', email: OWNER, email_verified: true, iat: now(), exp: now() + 3600, nonce: p.get('nonce'), ...(o.claims || {}) };
    for (const k of Object.keys(claims)) if (claims[k] === undefined) delete claims[k];
    codes.set(code, { challenge: p.get('code_challenge'), token: () => o.token || sign(claims, o.sign) });
    const q = new URLSearchParams(o.query || { code, state: o.state || p.get('state') });
    const cb = await w('/api/console/auth/callback?' + q, { headers: o.dropCookie ? {} : { cookie: 'con_oa=' + cval(oa) } });
    return { s, loc, oa, cb, sess: cookie(cb, 'con_sess') };
  };
  const meOk = async (sess, path = '/api/console/questions') => (await w(path, { headers: { cookie: 'con_sess=' + cval(sess) } })).status;

  // ---- 1. the start of the flow
  { const off = { ...env, GOOGLE_CLIENT_ID: undefined }, r = await w('/api/console/auth/start', {}, off), t = await r.text();
    ok('start with no Google client set: a readable Hebrew 503, no redirect, nothing stored', r.status === 503 && /הכניסה עדיין לא הוגדרה/.test(t) && !r.headers.get('location') && sessions().length === 0);
    const off2 = { ...env, OWNER_EMAIL: undefined }; ok('start with no OWNER_EMAIL: also off (503), never open to any account', (await w('/api/console/auth/start', {}, off2)).status === 503); }
  const f1 = await login();
  ok('start: 302 to Google with client id, our callback uri, openid email, S256, state and nonce',
    f1.s.status === 302 && f1.loc.origin + f1.loc.pathname === 'https://accounts.google.com/o/oauth2/v2/auth' && f1.loc.searchParams.get('client_id') === CID
    && f1.loc.searchParams.get('redirect_uri') === 'https://oren.test/api/console/auth/callback' && f1.loc.searchParams.get('response_type') === 'code' && /openid/.test(f1.loc.searchParams.get('scope')) && /email/.test(f1.loc.searchParams.get('scope'))
    && f1.loc.searchParams.get('code_challenge_method') === 'S256' && f1.loc.searchParams.get('code_challenge').length >= 43 && f1.loc.searchParams.get('state').length >= 16 && f1.loc.searchParams.get('nonce').length >= 16);
  ok('start: neither the client secret nor the owner address is in the redirect, and the response says no-store', !f1.loc.href.includes(CSEC) && !f1.loc.href.includes('owner@') && !f1.loc.href.includes(encodeURIComponent(OWNER)) && /no-store/.test(f1.s.headers.get('cache-control')));
  ok('start: the state + PKCE cookie is HttpOnly, Secure, SameSite=Lax, short-lived (10 min at most) and limited to the login path',
    /HttpOnly/i.test(f1.oa) && /Secure/i.test(f1.oa) && /SameSite=Lax/i.test(f1.oa) && +(/Max-Age=(\d+)/i.exec(f1.oa) || [])[1] > 0 && +(/Max-Age=(\d+)/i.exec(f1.oa) || [])[1] <= 600 && /Path=\/api\/console\/auth/i.test(f1.oa));

  // ---- 2. state and PKCE (a wrong or missing state is refused)
  reset();
  { const a = await login({ state: 'not-the-state' }), b = await login({ dropCookie: true }), c = await login({ query: { code: 'x' } }), d = await login({ query: { state: 'x' } });
    ok('callback: a wrong state is refused (400) and no token is asked of Google', a.cb.status === 400 && tokenCalls.length === 0);
    ok('callback: no state cookie (another browser, or expired) is refused', b.cb.status === 400 && tokenCalls.length === 0);
    ok('callback: no state in the address, or no code, is refused', c.cb.status === 400 && d.cb.status === 400 && tokenCalls.length === 0);
    ok('callback: a refused try makes no session and sets none; the login cookie is cleared', sessions().length === 0 && !a.sess && /Max-Age=0/i.test(cookie(a.cb, 'con_oa')));
    const e = await login({ query: { error: 'access_denied', state: 'x' } }); ok('callback: Google "no" (error=access_denied) says so in Hebrew, no session', e.cb.status === 400 && /בוטלה/.test(await e.cb.text()) && sessions().length === 0); }

  // ---- 3. the good login: the owner's own account
  reset();
  const g = await login();
  ok('callback: the owner\'s account signs in: 302 to /console', g.cb.status === 302 && new URL(g.cb.headers.get('location'), 'https://oren.test').pathname === '/console');
  ok('callback: the token request carries the code, the PKCE verifier, the client id + secret and the same redirect uri (Google accepted it)', tokenCalls.length === 1 && tokenCalls[0].code_verifier.length >= 43);
  ok('session cookie: HttpOnly, Secure, SameSite=Strict, 30 days', /HttpOnly/i.test(g.sess) && /Secure/i.test(g.sess) && /SameSite=Strict/i.test(g.sess) && /Max-Age=2592000/i.test(g.sess) && /Path=\/(;|$)/i.test(g.sess));
  { const tok = cval(g.sess), dump = JSON.stringify(sessions()); ok('session: stored only as a hash in D1 (the cookie value is nowhere in the database)', sessions().length === 1 && !dump.includes(tok) && tok.length >= 32 && sessions()[0].exp - sessions()[0].at === 30 * 864e5); }
  ok('with the session cookie the page API answers with no key at all (questions, todos, now, cmds, journal)',
    (await Promise.all(['questions?state=all', 'todos?state=all', 'now', 'cmds', 'notices', 'journal', 'state?project=weekly'].map(p => meOk(g.sess, '/api/console/' + p)))).every(s => s === 200));
  ok('no cookie, a made-up cookie or a wrong key: still refused (403)', (await w('/api/console/questions')).status === 403 && (await meOk('con_sess=' + 'a'.repeat(64))) === 403 && (await w('/api/console/questions', { headers: { 'x-console-key': 'nope', cookie: 'con_sess=' + cval(g.sess) } })).status === 403);
  { sq.prepare('UPDATE con_sessions SET exp=?').run(Date.now() - 1); ok('an expired session is refused', (await meOk(g.sess)) === 403); sq.prepare('UPDATE con_sessions SET exp=?').run(Date.now() + 864e5); }

  // ---- 4. the token check (signature, aud, issuer, expiry, email_verified, owner email)
  reset();
  const bad = async (name, o) => { const r = await login(o); ok('token check: ' + name + ' -> 403, no session', r.cb.status === 403 && !r.sess && sessions().length === 0, 'status ' + r.cb.status); return r; };
  { const r = await bad('another Google account', { claims: { email: 'someone@else.example' } }); const t = await r.cb.text();
    ok('...and the page says in Hebrew that this account is not allowed (no address of the owner in it)', /החשבון הזה לא מורשה/.test(t) && !t.includes(OWNER) && !t.includes(CSEC)); }
  await bad('an address that only ends like the owner\'s', { claims: { email: 'x' + OWNER } });
  await bad('email_verified false', { claims: { email_verified: false } });
  await bad('email_verified missing', { claims: { email_verified: undefined } });
  await bad('a wrong audience (another client)', { claims: { aud: 'other-client' } });
  await bad('a wrong issuer', { claims: { iss: 'https://evil.example' } });
  await bad('an expired token', { claims: { exp: now() - 10 } });
  await bad('a wrong nonce', { claims: { nonce: 'not-ours' } });
  await bad('signed with another key (same kid)', { sign: { key: other.privateKey } });
  await bad('alg none', { sign: { alg: 'none' } });
  await bad('alg HS256 (the public key as the secret)', { sign: { head: { alg: 'HS256' } } });
  await bad('an unknown key id', { sign: { head: { kid: 'zzz' } } });
  await bad('not a token at all', { token: 'abc' });
  { const r = await login({ claims: { email: OWNER.toUpperCase() } }); ok('token check: the owner\'s address in other letter case still signs in (addresses are case-insensitive)', r.cb.status === 302 && !!r.sess); reset(); }
  { googleDown = true; const r = await login(); googleDown = false; const t = await r.cb.text(); ok('Google token endpoint failing: a Hebrew error page (502), no session, no secret in it', r.cb.status === 502 && sessions().length === 0 && !t.includes(CSEC)); }

  // ---- 5. Google's keys: cached, refetched once for a new key id
  reset();
  { keyset = { keys: [pub(kp, 'k1')] }; const before = certFetches; await login({ sign: {} }); await login({ sign: {} }); await login({ sign: {} });
    ok('Google keys are cached (not fetched again for the next logins)', certFetches - before <= 1, 'fetches ' + (certFetches - before)); reset();
    const realNow = Date.now; Date.now = () => realNow() + 3 * 36e5;       // a day later, Google has rotated: a new key id signs
    keyset = { keys: [pub(other, 'k2')] }; const f0 = certFetches;
    const r = await login({ sign: { key: other.privateKey, head: { kid: 'k2' } } }); ok('a rotated Google key: refetched, the new key id verifies', r.cb.status === 302 && !!r.sess && certFetches - f0 === 1, String(r.cb.status)); reset();
    const f2 = certFetches; for (let i = 0; i < 3; i++) await login({ sign: { head: { kid: 'bogus' + i } } });
    ok('...but unknown key ids cannot make the worker refetch on every try (at most one refetch a minute)', certFetches - f2 <= 1, 'fetches ' + (certFetches - f2));
    Date.now = realNow; keyset = { keys: [pub(kp, 'k1')] }; }

  // ---- 6. sign out and the Origin check on every POST
  reset(); sq.exec('DELETE FROM con_login');
  const s1 = await login(), S = 'con_sess=' + cval(s1.sess), O = { origin: 'https://oren.test' };
  const post = (path, body, h) => w(path, { method: 'POST', headers: { 'content-type': 'application/json', ...h }, body: JSON.stringify(body) });
  await post('/api/console/question', { repo: 'a/b', key: 'q1', text_he: 'שאלה', options: ['כן'] }, { 'x-console-key': 'push-k' });
  const ans = h => post('/api/console/answer', { repo: 'a/b', key: 'q1', answer: 'כן', via: 'console' }, h);
  ok('POST with the session cookie but NO Origin is refused', (await ans({ cookie: S })).status === 403 && sq.prepare('SELECT answered_at FROM questions').get().answered_at === null);
  ok('POST with the session cookie and another Origin is refused', (await ans({ cookie: S, origin: 'https://evil.example' })).status === 403 && sq.prepare('SELECT answered_at FROM questions').get().answered_at === null);
  ok('POST with the session cookie and our own Origin answers (no key at all)', (await ans({ cookie: S, ...O })).status === 200 && sq.prepare('SELECT answer,via FROM questions').get().answer === 'כן');
  ok('commands (cmd) and to-do taps take the session too, with the Origin', (await post('/api/console/cmd', { cmd: 'freeze' }, { cookie: S, ...O })).status === 200 && (await post('/api/console/cmd', { cmd: 'unfreeze' }, { cookie: S })).status === 403);
  ok('push-subscribe takes the session (the page turns notifications on without a key)', (await post('/api/console/push-subscribe', { endpoint: 'https://push.example/e1', keys: { p256dh: 'P', auth: 'A' } }, { cookie: S, ...O })).status === 200);
  ok('the machine keys still read for scripts (header, no cookie, no Origin); #5709 no key answers, also not next to the session', (await w('/api/console/questions', { headers: { 'x-console-key': 'read-k' } })).status === 200 && (await ans({ 'x-console-key': 'ans-k' })).status === 403 && (await ans({ cookie: S, ...O, 'x-console-key': 'ans-k' })).status === 403);
  { const doors = [['/api/console/question', { repo: 'a/b', key: 'q2', text_he: 'x' }], ['/api/console/notice', { repo: 'a/b', text_he: 'x' }], ['/api/console/todo', { key: 't1', project: 'g', repo: 'a/b', kind: 'step', title_he: 'x' }],
      ['/api/console/todo-done', { key: 't1' }], ['/api/console/question-close', { repo: 'a/b', key: 'q1' }], ['/api/console/question-reopen', { repo: 'a/b', key: 'q1', answered_at: 1 }], ['/api/console/state', { project: 'weekly', repo: 'a/b', state: {} }], ['/api/console/projects', { projects: [] }],
      ['/api/console/merge-receipt', { repo: 'a/b', key: 'q1', state: 'merged' }], ['/api/console/cmd-done', { id: 1 }], ['/api/console/pending', { repo: 'a/b', key: 'q1', state: 'final' }], ['/api/console/msg-sent', { id: 1 }], ['/api/console/topics', {}]];
    const out = []; for (const [p, b] of doors) { const r = await post(p, b, { cookie: S, ...O }); if (r.status !== 403) out.push(p + ' ' + r.status); }
    ok('a browser session cannot use the push door (every push-key route stays 403 with a valid session + Origin)', out.length === 0, out.join(', '));
    ok('...and the journal ADD door (own key) stays closed to a session too', (await post('/api/console/journal', { kind: 'note', text: 'hello' }, { cookie: S, ...O })).status === 403); }
  ok('sign out: a POST without our Origin does not sign out', (await post('/api/console/auth/logout', {}, { cookie: S })).status === 403 && (await meOk(s1.sess)) === 200);
  { const r = await post('/api/console/auth/logout', {}, { cookie: S, ...O });
    ok('sign out: with the Origin it revokes the session at once (row gone, cookie cleared, the old cookie is refused)', r.status === 200 && sessions().length === 0 && /Max-Age=0/i.test(cookie(r, 'con_sess')) && (await meOk(s1.sess)) === 403); }
  ok('sign out of nothing is harmless', (await post('/api/console/auth/logout', {}, { ...O })).status === 200);

  // ---- the page itself holds no key at all (its source)
  { const html = await (await w('/console')).text();
    ok('the page source: no key input, no key header, no key kept in the browser, one sign-in link (test: the page has no key input)', !/type="password"/.test(html) && !/x-console-key/i.test(html) && !/LS\.(get|set)\('con(Read|Ans)'/.test(html) && !/id="(rk|ak|ck)"/.test(html) && /\/api\/console\/auth\/start/.test(html) && !/accounts\.google\.com|gsi\/client/.test(html));
    ok('the page source: no Google script or secret (the whole flow is server-side)', !/<script[^>]+src=/i.test(html.replace(/<script>/g, '')) && !html.includes(CSEC) && !html.includes(CID)); }

  // ---- 7. rate limit
  reset();
  { const codes2 = []; for (let i = 0; i < 25; i++) codes2.push((await w('/api/console/auth/start')).status);
    ok('login is rate-limited: after 20 tries in the window the start answers 429 (and does not redirect)', codes2.slice(0, 20).every(c => c === 302) && codes2.slice(20).every(c => c === 429), codes2.join(','));
    const r = await w('/api/console/auth/callback?code=x&state=y'); ok('...the callback shares the same limit', r.status === 429);
    ok('...and it is per caller: a stranger who spams the start does not lock another caller out', (await w('/api/console/auth/start', { headers: { 'cf-connecting-ip': '203.0.113.9' } })).status === 302 && !JSON.stringify(sq.prepare('SELECT * FROM con_login').all()).includes('203.0.113.9'));
    sq.prepare('UPDATE con_login SET at=at-?').run(11 * 6e4); ok('...and it opens again when the window has passed', (await w('/api/console/auth/start')).status === 302); }
  globalThis.fetch = realFetch;
  L.finish('login', res);
})().catch(e => { console.log('FAIL crashed — ' + e.stack); console.log('RESULT login 0 1'); process.exit(1); });
