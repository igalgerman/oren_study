// #1379 the owner console's routes in the worker bundle, moved here from the game's worker test: the console lives in INFRA (tools/console/),
// the game tree has none (its worker answers these routes with 404; the game's worker test checks that).
// /api/console (#869), the /console page (#873), /mcp + OAuth and the card (#885), to-dos (#895), pending answers (#971), messages (#887),
// topics (#949) and the GitHub webhook (#1110); fake D1 = node:sqlite. Run: tools/console/tests/run.sh (or `node api.test.js` after it built the worker).
const L = require('./lib');
const path = require('path');
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const m = await L.worker();
  const kv = new Map(); const env = { SAVES: { get: async k => kv.get(k) || null, put: async (k, v) => { kv.set(k, v); }, delete: async k => { kv.delete(k); }, list: async o => ({ keys: [...kv.keys()].filter(k => k.startsWith(o.prefix)).map(name => ({ name })) }) } };
  // #885 owner console in the Claude chat: /mcp + OAuth (the owner's Google session), one-time card code, sort/collapse (fake D1)
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const cenv = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_SIGN_KEY: 'sign-1', QUESTIONS_CACHE_S: '0' };   // #6393 the card read's cache is off here (these checks change rows behind the worker's back); it has its own checks below
    const outs = [], keepFetch = globalThis.fetch, OWN = L.ownerSession(sq, 'https://oren.test');      // OWN = the owner's session on our own page
    globalThis.fetch = async u => { outs.push(String(u)); return new Response('{}', { status: 200 }); };
    const w = (u, o, e) => m.default.fetch(new Request('https://oren.test' + u, o), e || cenv);
    const form = o => ({ method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams(o).toString() });
    const b64u = b => Buffer.from(b).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    const verifier = 'v'.repeat(50), challenge = b64u(require('crypto').createHash('sha256').update(verifier).digest());
    const RU = 'https://claude.ai/api/mcp/auth_callback';
    const mcp = (tok, method, params, e) => w('/mcp', { method: 'POST', headers: { 'content-type': 'application/json', ...(tok ? { authorization: 'Bearer ' + tok } : {}) }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }) }, e);
    // metadata + 401 with WWW-Authenticate
    const pr = await (await w('/.well-known/oauth-protected-resource')).json(), as = await (await w('/.well-known/oauth-authorization-server')).json();
    ok('console oauth: metadata (protected resource, S256, registration)', pr.resource === 'https://oren.test/mcp' && as.code_challenge_methods_supported[0] === 'S256' && !!as.registration_endpoint && !!as.token_endpoint);
    const r401 = await mcp(null, 'ping'); ok('console /mcp: no token -> 401 with WWW-Authenticate', r401.status === 401 && /resource_metadata=/.test(r401.headers.get('www-authenticate')));
    ok('console /mcp: bad token -> 401', (await mcp('nope', 'ping')).status === 401);
    { const off = { ...cenv, CONSOLE_SIGN_KEY: undefined }, m1 = await mcp('x', 'ping', {}, off), wk = await w('/.well-known/oauth-authorization-server', {}, off), wk2 = await w('/.well-known/oauth-protected-resource/mcp', {}, off);
      ok('console /mcp: no CONSOLE_SIGN_KEY -> readable 503 (not a bare 401), authorize off', m1.status === 503 && (await m1.json()).missing[0] === 'CONSOLE_SIGN_KEY' && (await w('/oauth/register', { method: 'POST', body: '{}' }, off)).status === 503);
      ok('console off (#3586): the well-known documents do not advertise registration', wk.status === 503 && wk2.status === 503 && !/registration_endpoint/.test(await wk.text())); }
    // registration + authorize page: one button, no address field
    ok('console oauth: registration refuses a bad redirect', (await w('/oauth/register', { method: 'POST', body: JSON.stringify({ redirect_uris: ['http://evil.example/cb'] }) })).status === 400);
    const cl = await (await w('/oauth/register', { method: 'POST', body: JSON.stringify({ redirect_uris: [RU] }) })).json();
    const aq = (o = {}) => '/oauth/authorize?' + new URLSearchParams({ response_type: 'code', client_id: cl.client_id, redirect_uri: RU, code_challenge: challenge, code_challenge_method: 'S256', state: 'st1', ...o });
    const authz = async () => /name="txn" value="(\w+)"/.exec(await (await w(aq())).text())[1];
    const step = (txn, st0, h, more) => { const f = form({ txn, step: st0, ...more }); return w('/oauth/authorize', { ...f, headers: { ...f.headers, ...h } }); };
    const appr = (txn, h = OWN) => step(txn, 'approve', h), locOf = r => new URL(r.headers.get('location') || 'https://x.test/');
    const tk = o => w('/oauth/token', form({ client_id: cl.client_id, redirect_uri: RU, ...o })), tokFor = async () => (await tk({ grant_type: 'authorization_code', code: locOf(await appr(await authz())).searchParams.get('code'), code_verifier: verifier })).json();
    { const pgr = await w(aq()), p = await pgr.text(), pol = pgr.headers.get('referrer-policy');
      ok('#5709 authorize page: says Claude asks, names the host that gets the access, warns about a link he did not start; one button, no field', /Claude מבקש/.test(p) && p.includes('<bdi>claude.ai</bdi>') && /לאשר רק אם התחלת/.test(p) && (p.match(/<button/g) || []).length === 1 && !/<input(?![^>]*hidden)/.test(p) && /name="step" value="approve"/.test(p));
      ok('console oauth: unknown redirect_uri refused', (await w(aq({ redirect_uri: 'https://evil.example/' }))).status === 400);
      // #3786 the owner approves with the Google session (a Strict cookie is not sent on the cross-site GET, so the approve button is a same-origin POST)
      const nos = await appr(await authz(), { origin: 'https://oren.test' }), nosB = await nos.text();
      ok('console oauth (#3786): approve without a session -> 403 and a link to the Google sign-in, no code', nos.status === 403 && /\/api\/console\/auth\/start/.test(nosB) && !nos.headers.get('location'));
      const foreign = await appr(await authz(), { ...OWN, origin: 'https://evil.example' });
      ok('console oauth (#3786): approve from another origin is refused', foreign.status === 403 && !foreign.headers.get('location'));
      // #3802 a real browser sends Origin 'null' on a form POST from a page whose referrer-policy is no-referrer; same-origin sends the site origin
      const bOrigin = pol === 'same-origin' || pol === 'same-origin-when-cross-origin' ? 'https://oren.test' : 'null';
      const real = await appr(await authz(), { ...OWN, origin: bOrigin }), rl = locOf(real);
      ok('console oauth (#3786, #3802): approve with the session and the Origin a real browser sends -> back to the registered address with code + state', real.status === 302 && rl.origin + rl.pathname === RU && rl.searchParams.get('state') === 'st1' && !!rl.searchParams.get('code'), 'policy=' + pol + ' origin=' + bOrigin + ' status=' + real.status);
      ok('console oauth (#3802): a null Origin is still refused', (await appr(await authz(), { ...OWN, origin: 'null' })).status === 403);
      const used = await authz(); await appr(used);
      ok('console oauth (#3786): a used request cannot be approved twice', (await appr(used)).status === 400); }
    // #5709 there is no mailed code: the old steps do nothing, also with the old settings still there and with a session
    { const t0 = await authz(), menv = { ...cenv, CONSOLE_OWNER_EMAIL: 'owner@secret.example', CONSOLE_MAIL_KEY: 'mk' }, f = s => { const x = form({ txn: t0, step: s, code: '123456' }); return w('/oauth/authorize', { ...x, headers: { ...x.headers, ...OWN } }, menv); };
      const s = [(await f('send')).status, (await f('check')).status], p = await (await w(aq(), {}, menv)).text();
      ok('#5709 no mailed sign-in code: the send and check steps are refused, nothing is sent out, the page does not offer it', s.join() === '400,400' && outs.length === 0 && !/value="(send|check)"/.test(p), s.join() + ' ' + outs.length); }
    // #5709 only Claude's own callback, at every door
    { const reg = u => w('/oauth/register', { method: 'POST', body: JSON.stringify({ redirect_uris: u }) }), n0 = sq.prepare('SELECT COUNT(*) n FROM con_clients').get().n, st0 = [];
      for (const b of ['https://evil.example/cb', 'https://claude.ai.evil.example/api/mcp/auth_callback', 'https://claude.ai/other', RU + '?x=1', 'http://claude.ai/api/mcp/auth_callback', 'http://localhost:3118/callback', 'http://127.0.0.1/callback', 'javascript:alert(1)', 5]) st0.push((await reg([b])).status, (await reg([RU, b])).status);
      ok('#5709 registration takes only the callback address of Claude: any other host, path, scheme or localhost is refused, also next to a good one', st0.every(x => x === 400) && sq.prepare('SELECT COUNT(*) n FROM con_clients').get().n === n0 && (await reg(['https://claude.com/api/mcp/auth_callback'])).status === 201, st0.join());
      const H = (k, v) => require('crypto').createHash('sha256').update('sign-1|' + k + '|' + v).digest('hex'), EV = 'https://evil.example/cb', far = Date.now() + 864e5;      // a client stored before the rule
      sq.prepare('INSERT INTO con_clients(id,redirects,at) VALUES(?,?,?)').run('oldc', JSON.stringify([EV]), 1);
      sq.prepare('INSERT INTO con_txn(id,client,redirect,challenge,state,at) VALUES(?,?,?,?,?,?)').run('oldt', 'oldc', EV, challenge, '', Date.now());
      for (const [k, v] of [['access', 'olda'], ['refresh', 'oldr'], ['authcode', 'oldk']]) sq.prepare('INSERT INTO con_tokens(hash,kind,client,exp,txn) VALUES(?,?,?,?,?)').run(H(k, v), k, 'oldc', far, 'oldt');
      const a = await appr('oldt'), bad = [(await w(aq({ client_id: 'oldc', redirect_uri: EV }))).status, a.status, (await mcp('olda', 'ping')).status, (await tk({ grant_type: 'refresh_token', refresh_token: 'oldr', client_id: 'oldc' })).status, (await tk({ grant_type: 'authorization_code', code: 'oldk', code_verifier: verifier, client_id: 'oldc', redirect_uri: EV })).status];
      ok('#5709 a client stored before the rule gets nothing: no page, no approval, no call, no new token', bad.join() === '400,400,401,400,400' && !a.headers.get('location'), bad.join());
      sq.exec("DELETE FROM con_clients WHERE id='oldc'; DELETE FROM con_txn WHERE id='oldt'; DELETE FROM con_tokens WHERE client='oldc'"); }
    const lc = async () => locOf(await appr(await authz())).searchParams.get('code'), ac1 = await lc();
    ok('console oauth: token refuses a wrong PKCE verifier', (await tk({ grant_type: 'authorization_code', code: ac1, code_verifier: 'w'.repeat(50) })).status === 400);
    ok('console oauth: ...and the auth code is burnt by that try', (await tk({ grant_type: 'authorization_code', code: ac1, code_verifier: verifier })).status === 400);
    const tok = await tokFor();
    ok('console oauth: token issued (30 days), only hashes in D1', !!tok.access_token && tok.expires_in === 30 * 86400 && !JSON.stringify(sq.prepare('SELECT * FROM con_tokens').all()).includes(tok.access_token));
    ok('console /mcp: valid token -> initialize + ping', (await (await mcp(tok.access_token, 'initialize', {})).json()).result.serverInfo.name === 'oren-console' && (await mcp(tok.access_token, 'ping')).status === 200);
    const rf = await (await tk({ grant_type: 'refresh_token', refresh_token: tok.refresh_token })).json();
    ok('console oauth: refresh gives a new token, the old refresh token is dead', !!rf.access_token && (await tk({ grant_type: 'refresh_token', refresh_token: tok.refresh_token })).status === 400);
    sq.prepare('UPDATE con_tokens SET exp=? WHERE kind=?').run(Date.now() - 1, 'access'); ok('console /mcp: an expired token -> 401', (await mcp(rf.access_token, 'ping')).status === 401);
    sq.exec('DELETE FROM con_tokens'); const T = (await tokFor()).access_token;
    ok('console oauth: a new CONSOLE_SIGN_KEY revokes every token', (await mcp(T, 'ping')).status === 200 && (await mcp(T, 'ping', {}, { ...cenv, CONSOLE_SIGN_KEY: 'sign-2' })).status === 401);
    // #5709 a full client table: the oldest one with no live token makes room; one in use is never dropped
    { const reg = () => w('/oauth/register', { method: 'POST', body: JSON.stringify({ redirect_uris: [RU] }) }), n = () => sq.prepare('SELECT COUNT(*) n FROM con_clients').get().n, has = id => !!sq.prepare('SELECT 1 FROM con_clients WHERE id=?').get(id);
      sq.prepare('DELETE FROM con_clients WHERE id<>?').run(cl.client_id); const tkn = (c, exp) => sq.prepare("INSERT INTO con_tokens(hash,kind,client,exp,txn) VALUES(?,'refresh',?,?,'x')").run('h' + c, c, exp);
      for (let i = 1; i < 50; i++) sq.prepare('INSERT INTO con_clients(id,redirects,at) VALUES(?,?,?)').run('x' + i, JSON.stringify([RU]), i);
      tkn('x1', Date.now() + 864e5); tkn('x2', Date.now() - 1);      // the oldest is in use; the second one's token has run out
      const r = await reg();
      ok('#5709 a full client table: a new registration works, the oldest client with no live token is gone, the ones in use stay', r.status === 201 && n() === 50 && has('x1') && !has('x2') && has('x3') && has(cl.client_id) && (await mcp(T, 'ping')).status === 200);
      for (const c of sq.prepare('SELECT id FROM con_clients').all()) if (c.id !== 'x1' && c.id !== cl.client_id) tkn(c.id, Date.now() + 864e5);
      ok('#5709 ...and only when every client is in use is it 429, none dropped', (await reg()).status === 429 && n() === 50);
      sq.prepare('DELETE FROM con_clients WHERE id<>?').run(cl.client_id); sq.prepare('DELETE FROM con_tokens WHERE client<>?').run(cl.client_id); }
    // ----- the card + tools -----
    const call = async (name, args, tok0) => (await (await mcp(tok0 || T, 'tools/call', { name, arguments: args })).json()).result;
    const now = Date.now(), H = 36e5;
    const push = (repo, key, o) => sq.prepare('INSERT INTO questions(repo,key,project,issue,gates,text_he,options,recommended,asked_at) VALUES(?,?,?,?,?,?,?,?,?)').run(repo, key, o.project, o.issue || null, JSON.stringify(o.gates || []), o.text || 'שאלה ' + key, JSON.stringify(o.options || ['כן', 'לא']), o.rec === undefined ? 'כן' : o.rec, o.at);
    push('igalgerman/a', 'old', { project: 'game', at: now - 5 * H }); push('igalgerman/a', 'new', { project: 'game', at: now - 1 * H });
    push('igalgerman/a', 'gate2', { project: 'game', at: now - 2 * H, gates: [1, 2] }); push('igalgerman/a', 'gate1', { project: 'game', at: now - 9 * H, gates: [1] });
    push('igalgerman/c', 'p3', { project: 'learn', at: now - 3 * H, options: [], rec: null });
    const tl = (await (await mcp(T, 'tools/list')).json()).result.tools, vis = n => tl.find(t => t.name === n)._meta.ui.visibility;
    ok('console tools: answer_question is app-only, never offered to the model; show_questions is for both', vis('answer_question').join() === 'app' && vis('refresh_questions').join() === 'app' && vis('show_questions').includes('model') && tl.filter(t => t._meta.ui.visibility.includes('model')).map(t => t.name).join() === 'show_questions,answer_card,show_topics,show_status,propose_task,message_inspector');
    { const cn = () => sq.prepare("SELECT COUNT(*) n FROM console_cmds WHERE cmd='approve'").get().n, b0 = cn();
      const bad = [await call('answer_card', {}), await call('answer_card', { ref: '101', quote: '  ' }), await call('answer_card', { ref: '101', quote: 'x'.repeat(501) }), await call('answer_card', { ref: 'x'.repeat(81), quote: 'ok' })];
      ok('answer_card: bad input is refused, nothing queued', bad.every(r => r.isError) && cn() === b0);
      { const al = await call('answer_card', { ref: 'ALL', quote: 'approve all' }), q = sq.prepare("SELECT arg FROM console_cmds WHERE cmd='approve'").all();      // #4820 owner 19 Dec: the app has the inspector chat's power; 'all' is queued, qwin decides
        ok('answer_card: "all" is queued (channel app), qwin decides', !al.isError && cn() === b0 + 1 && JSON.parse(q[q.length - 1].arg).ref === 'ALL' && JSON.parse(q[q.length - 1].arg).channel === 'app'); }
      const b1 = cn();                                                                    // fresh baseline after the 'all' row, no deleting
      await call('answer_card', { ref: '101', quote: 'approve 101' }); await call('answer_card', { ref: '101', quote: 'approve 101' });
      const rows = sq.prepare("SELECT arg FROM console_cmds WHERE cmd='approve'").all();
      ok('answer_card: a good call is queued once (duplicate ignored), channel app', cn() === b1 + 1 && JSON.parse(rows[rows.length - 1].arg).channel === 'app');
      sq.exec("DELETE FROM console_cmds WHERE cmd='approve'"); }
    // #4989 the card read (conQuestions) polls too: it keeps the same rows, through indexes only
    { const seen = [], prep = sq.prepare.bind(sq); sq.prepare = q => { if (/^SELECT\b[\s\S]*\b(FROM|JOIN) (questions|todos|merge_cards)\b/.test(q)) seen.push(q); return prep(q); };
      await call('show_questions', {}); sq.prepare = prep;
      const plan = q => prep('EXPLAIN QUERY PLAN ' + q).all().map(r => r.detail).join(' | ');
      const bad = seen.filter(q => / OR /.test(q) || /(^| \| )SCAN (questions|todos|merge_cards|m)( \||$)/.test(plan(q)));
      ok('#4989 card read: ' + seen.length + ' SELECTs, no OR and no whole-table scan', seen.length >= 3 && bad.length === 0, bad.map(q => q.slice(0, 120) + ' => ' + plan(q)).join(' ;; ')); }
    const sh = await call('show_questions', {});
    const order = sh.structuredContent.questions.map(q => q.key);
    ok('console card: count in the title and text fallback "מחכה לך (5)"', sh.content[0].text === 'מחכה לך (5)' && sh.structuredContent.count === 5);
    // #977: the auto-refresh redraws the list; a half-typed free answer survives it (and keeps the cursor), a drawn-away question drops its draft
    {
      const src = require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8');
      const fn = /function saveDrafts[\s\S]*?\nfunction restoreDrafts[^\n]*/.exec(src)[0];
      const { saveDrafts, restoreDrafts } = new Function(fn + '; return { saveDrafts, restoreDrafts };')();
      const mk = (k, value) => { const t = { value, focused: false, focus() { this.focused = true; }, setSelectionRange(a, b) { this.sel = [a, b]; } }; t.closest = () => ({ dataset: { k } }); return t; };
      const list = ts => ({ querySelectorAll: () => ts });
      const d = saveDrafts(list([mk('r|a', 'חצי תשובה'), mk('r|b', '')]));
      ok('console card: a half-typed free answer is saved before the redraw, an empty box is not', JSON.stringify(d) === '{"r|a":"חצי תשובה"}');
      const fresh = [mk('r|a', ''), mk('r|c', '')]; restoreDrafts(list(fresh), d, 'r|a');
      ok('console card: after the redraw the text is back, the box has the focus and the cursor at its end', fresh[0].value === 'חצי תשובה' && fresh[0].focused && fresh[0].sel[0] === 9 && fresh[1].value === '' && !fresh[1].focused);
      ok('console card: draw() saves and restores the drafts around the rebuild', /dr=saveDrafts\(L\);L\.innerHTML=''/.test(src) && /restoreDrafts\(L,dr,fk\);\}/.test(src));
    }
    const srt = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conSortCollapse[\s\S]*?(?=\nfunction conRows)/.exec(require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'))[0]))).default;
    const sv = srt(sh.structuredContent.questions, now); const keys = a => a.map(q => q.key).join();
    ok('console sort: most gated first, then oldest (one pure function)', keys(sv.open) === 'gate2,gate1,old,p3,new', keys(sv.open));
    ok('console sort: grouped by project with a count per group, project list for the filter', sv.groups.length === 2 && sv.groups[0].project === 'game' && sv.groups[0].count === 4 && sv.groups[1].project === 'learn' && sv.projects.join() === 'game,learn');
    push('igalgerman/d', 'z', { project: 'third', at: now }); ok('console projects: a third project appears with no code change', (await call('show_questions', {})).structuredContent.questions.some(q => q.project === 'third'));
    ok('console sort: answered collapses to one line and leaves the count', (() => { const a = sh.structuredContent.questions.map(q => q.key === 'old' ? { ...q, answer: 'כן', answered_at: now, via: 'x' } : q); const x = srt(a, now); return x.count === 4 && x.answered[0].line === '✓ נענה: כן' && !x.open.some(q => q.key === 'old'); })());
    ok('console card: a question closed locally (#1619) is neither open nor in the answered list', (v => v.count === 0 && v.answered.length === 0)(srt([{ repo: 'r', key: 'k', answered_at: now - 1000, via: 'closed-local', answer: '', gates: [] }], now)));
    ok('console card: a long-answered question drops off the card', srt([{ repo: 'r', key: 'k', answered_at: now - 3 * 864e5, answer: 'a', gates: [] }], now).answered.length === 0);
    // #6393 the card read is cached in the worker (300 s); a write through the worker clears it, so a new, answered or replaced question shows at once
    { const qenv = { ...cenv, QUESTIONS_CACHE_S: undefined, CONSOLE_PUSH_KEY: 'qpk' }, R = 'igalgerman/a';
      const post = (u, o, h) => w('/api/console/' + u, { method: 'POST', headers: h || { 'x-console-key': 'qpk' }, body: JSON.stringify(o) }, qenv);
      const tool = async (name, args) => (await (await mcp(T, 'tools/call', { name, arguments: args || {} }, qenv)).json()).result;
      const reads = [], prep = sq.prepare.bind(sq); sq.prepare = q => { if (/^SELECT\b[\s\S]*\bFROM (\(SELECT[\s\S]*FROM )?(questions|todos|merge_cards|question_why|question_card|con_later|con_waits|pending_answers)\b/.test(q)) reads.push(q); return prep(q); };
      const card = async (name) => (await tool(name || 'show_questions')).structuredContent;
      const has = async k => (await card()).questions.find(q => q.key === k);
      await post('question', { repo: R, key: 'qc1', text_he: 'שאלה', options: ['כן', 'לא'], why: { why: 'כי' }, merge: { pr: 5, head: 'a'.repeat(40) } });
      reads.length = 0; const a = await card(), n1 = reads.length, b = await card('refresh_questions');
      ok('#6393 cache: two card calls inside the cache time read the database once (questions, merge card, why)', n1 >= 6 && reads.some(q => /merge_cards/.test(q)) && reads.some(q => /question_why/.test(q)) && reads.length === n1 && JSON.stringify(a) === JSON.stringify(b), n1 + ' ' + reads.length);
      const realNow = Date.now, t0 = realNow();
      Date.now = () => t0 + 290e3; await card(); const at290 = reads.length; Date.now = () => t0 + 301e3; await card(); const at301 = reads.length; Date.now = realNow;
      ok('#6393 cache: it lives 300 s, then the database is read again', at290 === n1 && at301 === 2 * n1, at290 + ' ' + at301);
      await post('question', { repo: R, key: 'qc2', text_he: 'חדשה' });
      ok('#6393 cache: a new question shows at once', !!(await has('qc2')));
      await post('question', { repo: R, key: 'qc2', text_he: 'נוסח אחר' });
      ok('#6393 cache: a replaced text shows at once', (await has('qc2')).text_he === 'נוסח אחר');
      await post('answer', { repo: R, key: 'qc2', answer: 'כן', via: 'console' }, OWN);
      ok('#6393 cache: an answer from the console page shows at once', (await has('qc2')).answer === 'כן');
      await post('question-reopen', { repo: R, key: 'qc2', answered_at: (await has('qc2')).answered_at });
      ok('#6393 cache: a reopened question shows at once', (await has('qc2')).answered_at == null);
      await post('question-close', { repo: R, key: 'qc2' });
      ok('#6393 cache: a closed (replaced) question leaves at once', !(await has('qc2')) || (await has('qc2')).via === 'closed-local');
      await post('merge-receipt', { repo: R, key: 'qc1', state: 'merged' });
      ok('#6393 cache: a merge receipt shows at once', (await has('qc1')).merge.state === 'merged');
      const code = async () => /__CODE__="(\w+)"/.exec((await (await mcp(T, 'resources/read', { uri: 'ui://console/questions.html' }, qenv)).json()).result.contents[0].text)[1];
      await tool('answer_question', { repo: R, key: 'qc1', answer: 'כן', code: await code() });
      ok('#6393 cache: an answer on the chat card shows at once', (await has('qc1')).answer === 'כן');
      await post('todo', { key: 'qct', project: 'infra', repo: R, kind: 'step', title_he: 'צעד' });
      ok('#6393 cache: a new to-do shows at once', !!(await has('qct')));
      await post('later', { repo: R, key: 'qct' }, OWN);
      ok('#6393 cache: "later" shows at once', !!(await has('qct')).later);
      await post('waits', { waits: [{ repo: R, key: 'qct', on: '#1' }] });
      ok('#6393 cache: a step that now waits leaves at once', !(await has('qct')));
      await post('waits', { waits: [] });
      ok('#6393 cache: ...and comes back at once', !!(await has('qct')));
      await tool('tap_todo', { repo: R, key: 'qct', code: await code() });
      ok('#6393 cache: a tapped to-do shows at once', (await has('qct')).answered_at != null);
      await post('pending', { repo: R, key: 'qcp', state: 'pending', answer: 'כן', quote: 'כן', at: Date.now(), until: Date.now() + 6e5 });
      ok('#6393 cache: a pending answer shows at once', (await card()).pending.some(x => x.key === 'qcp'));
      await tool('decide_answer', { repo: R, key: 'qcp', decision: 'undo', code: await code() });
      ok('#6393 cache: the decision on it shows at once', (await card()).pending.find(x => x.key === 'qcp').decision === 'undo');
      reads.length = 0; await post('waits', { waits: [] }); await post('answer', { repo: R, key: 'qc1', answer: 'לא', via: 'console' }, OWN); reads.length = 0; await card();
      ok('#6393 cache: a write that changed nothing keeps the cache', reads.length === 0, reads.join(' ; '));
      // #6401 the answer is shared between server instances (Cache API): two instances = two DB bindings, so two separate memories, over one database
      { const store = new Map(), keepCaches = globalThis.caches, realNow = Date.now;
        globalThis.caches = { default: { match: async r => { const x = store.get(r.url); return x ? x.clone() : undefined; }, put: async (r, x) => { store.set(r.url, x.clone()); } } };
        const inst = () => ({ ...qenv, CONSOLE_READ_KEY: 'qrk', DB: { prepare: cenv.DB.prepare, exec: cenv.DB.exec } }), A = inst(), B = inst();
        const cardOn = async e => (await (await mcp(T, 'tools/call', { name: 'show_questions', arguments: {} }, e)).json()).result.structuredContent;
        const get = async (e, u) => (await w('/api/console/' + u, { headers: { 'x-console-key': 'qrk' } }, e)).json();
        const look = () => reads.filter(q => /merge_cards|question_why|question_card/.test(q)).length;
        try {
          await post('question', { repo: R, key: 'qcs', text_he: 'משותפת', why: { why: 'כי' }, merge: { pr: 6, head: 'b'.repeat(40) } });
          reads.length = 0; const a1 = await cardOn(A), n2 = reads.length, b1 = await cardOn(B);
          ok('#6401 cache: two instances inside the cache time read the database once', n2 >= 6 && reads.length === n2 && JSON.stringify(a1) === JSON.stringify(b1), n2 + ' ' + reads.length);
          await post('question', { repo: R, key: 'qcs', text_he: 'משותפת אחרת' });
          ok('#6401 cache: a write still shows at once on the other instance', (await cardOn(B)).questions.find(q => q.key === 'qcs').text_he === 'משותפת אחרת');
          await post('todo', { key: 'qcs-t', project: 'infra', repo: R, kind: 'step', title_he: 'צעד', why: { why: 'סיבה' } });
          for (const [u, list] of [['questions', 'questions'], ['todos', 'todos']]) {
            reads.length = 0; const p1 = await get(A, u), n3 = look(), p2 = await get(A, u), p3 = await get(B, u);
            ok('#6401 cache: GET ' + u + ' does not repeat the card and reason lookups for unchanged cards (same and other instance)', n3 >= 2 && look() === n3 && JSON.stringify(p1) === JSON.stringify(p2) && JSON.stringify(p1) === JSON.stringify(p3) && p1[list].some(q => q.why), n3 + ' ' + look());
            const t0 = realNow(); Date.now = () => t0 + 301e3; await get(B, u); Date.now = realNow;
            ok('#6401 cache: GET ' + u + ' reads the lookups again after the cache time', look() === 2 * n3, n3 + ' ' + look()); }
          await post('merge-receipt', { repo: R, key: 'qcs', state: 'merged' });
          ok('#6401 cache: GET questions shows a merge receipt at once', (await get(B, 'questions')).questions.find(q => q.key === 'qcs').merge.state === 'merged');
          await post('todo', { key: 'qcs-t', project: 'infra', repo: R, kind: 'step', title_he: 'צעד', why: { why: 'סיבה חדשה' } });
          ok('#6401 cache: GET todos shows a new reason at once', (await get(A, 'todos')).todos.find(t => t.key === 'qcs-t').why.why === 'סיבה חדשה');
          globalThis.caches = { default: { match: async () => { throw new Error('cache down'); }, put: async () => { throw new Error('cache down'); } } };
          ok('#6401 cache: a failing Cache API never breaks the read', (await cardOn(inst())).questions.some(q => q.key === 'qcs'));
        } finally { globalThis.caches = keepCaches; Date.now = realNow; } }
      sq.prepare = prep;
      for (const t of ['questions', 'todos', 'merge_cards', 'merge_card_links', 'question_why', 'pending_answers', 'con_later']) sq.prepare('DELETE FROM ' + t + " WHERE key LIKE 'qc%'").run(); }
    // one-time codes
    const rr = async () => (await (await mcp(T, 'resources/read', { uri: 'ui://console/questions.html' })).json()).result.contents[0];
    const c1 = await rr(), c2 = await rr(); const code1 = /__CODE__="([0-9a-f]{48})"/.exec(c1.text)[1], code2 = /__CODE__="([0-9a-f]{48})"/.exec(c2.text)[1];
    ok('console card: ui:// resource, RTL Hebrew, fresh code on every render', c1.mimeType === 'text/html;profile=mcp-app' && /dir="rtl"/.test(c1.text) && /מחכה לך/.test(c1.text) && code1 !== code2 && /viewport/.test(c1.text) && /overflow-x:hidden/.test(c1.text));
    ok('console card: ⭐ מומלץ, details fold, free-text only without options are in the card script', /⭐ מומלץ/.test(c1.text) && /פרטים נוספים/.test(c1.text) && /textarea/.test(c1.text) && /setInterval\(/.test(c1.text));
    { // #6386 the card script in a small sandbox: it refreshes every 300 s, and at once when the card becomes visible again
      const vm = require('vm'), els = {}, lis = {}, doc = {}, ivs = [], calls = [], el = k => els[k] || (els[k] = { textContent: '', innerHTML: '', className: '', appendChild() {}, querySelectorAll: () => [] });
      const host = m => { if (m.id == null) return; if (m.method === 'tools/call') calls.push(m.params.name); Promise.resolve().then(() => lis.message({ data: { jsonrpc: '2.0', id: m.id, result: {} } })); };
      const document = { hidden: false, activeElement: null, querySelector: el, addEventListener: (k, f) => { doc[k] = f; } }, box = { document, addEventListener: (k, f) => { lis[k] = f; }, setInterval: (f, ms) => { ivs.push({ f, ms }); }, setTimeout() {}, localStorage: { getItem: () => null, setItem() {} }, parent: { postMessage: host } };
      box.window = box; const tick = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };
      vm.runInNewContext(/<script>([\s\S]*)<\/script>/.exec(c1.text)[1], box); await tick();
      const n0 = calls.filter(n => n === 'refresh_questions').length;
      ok('#6386 questions card: one refresh timer of 300 s, loads once at start', ivs.map(x => x.ms).join() === '300000' && n0 === 1, ivs.map(x => x.ms).join() + ' ' + n0);
      document.hidden = true; ivs[0].f(); doc.visibilitychange(); await tick(); const hid = calls.length;
      document.hidden = false; doc.visibilitychange(); await tick();
      ok('#6386 questions card: hidden = no read; visible again = loads at once', hid === n0 && calls.length === hid + 1, hid + ' ' + calls.length); }
    { // #6386 the one-time code purge uses the index on exp, also on a database made by the migrations only
      const seen = [], prep = sq.prepare.bind(sq); sq.prepare = q => { if (/^DELETE FROM con_otc WHERE exp</.test(q)) seen.push(q); return prep(q); };
      await rr(); sq.prepare = prep;
      const plan = (db, q) => db.prepare('EXPLAIN QUERY PLAN ' + q).all(1).map(r => r.detail).join(' | ');
      ok('#6386 con_otc: the purge query plan uses the index on exp (CONA_SQL)', seen.length === 1 && /USING (COVERING )?INDEX idx_con_otc_exp/.test(plan(sq, seen[0])), seen.length ? plan(sq, seen[0]) : 'no DELETE seen');
      const mdir = path.join(L.CON, 'migrations'), m22 = new DatabaseSync(':memory:'), sqlOf = f => require('fs').readFileSync(path.join(mdir, f), 'utf8');
      for (const f of require('fs').readdirSync(mdir).sort().filter(f => /console_auth|con_otc/.test(f))) m22.exec(sqlOf(f));
      m22.exec(sqlOf('0022_con_otc_index.sql'));
      ok('#6386 con_otc: migration 0022 runs twice and the purge uses its index', /idx_con_otc_exp/.test(plan(m22, 'DELETE FROM con_otc WHERE exp<?')), plan(m22, 'DELETE FROM con_otc WHERE exp<?')); }
    const wire = [JSON.stringify(tl), JSON.stringify(sh), JSON.stringify(await call('refresh_questions', {})), JSON.stringify(await (await mcp(T, 'tools/list')).json())];
    ok('console code: the card code is in no tool text, structuredContent or tools/list', wire.every(x => !x.includes(code1) && !x.includes(code2)));
    const ans = (code, o) => call('answer_question', { repo: 'igalgerman/a', key: 'new', answer: 'כן', code, ...o });
    const cnt = () => sq.prepare('SELECT COUNT(*) n FROM questions WHERE answered_at IS NOT NULL').get().n;
    { const r1 = await ans(); ok('console answer: a missing code writes nothing, plain error', r1.isError && cnt() === 0 && !/[0-9a-f]{48}/.test(JSON.stringify({ c: r1.content, s: r1.structuredContent })));
      ok('console answer: a wrong code writes nothing', (await ans('f'.repeat(48))).isError && cnt() === 0);
      sq.prepare('UPDATE con_otc SET exp=? WHERE hash=(SELECT hash FROM con_otc LIMIT 1)').run(Date.now() - 1); const left = sq.prepare('SELECT COUNT(*) n FROM con_otc').get().n;
      ok('console answer: an expired code writes nothing', left >= 1 && (await (async () => { sq.exec('DELETE FROM con_otc'); return ans(code1); })()).isError && cnt() === 0); }
    const c3 = await rr(); const code3 = /__CODE__="(\w+)"/.exec(c3.text)[1];
    const bad = await ans(code3, { answer: 'אולי' }); ok('console answer: an answer outside the options writes nothing (and burns the code)', bad.isError && cnt() === 0);
    const c4 = /__CODE__="(\w+)"/.exec((await rr()).text)[1];
    const g1 = await ans(c4); ok('console answer: a valid call writes via=chat-card, first wins', !g1.isError && JSON.stringify(sq.prepare("SELECT answer,via FROM questions WHERE key='new'").get()) === '{"answer":"כן","via":"chat-card"}');
    ok('console answer: returns a fresh code to the card only (_meta), not in text or structuredContent', /^[0-9a-f]{48}$/.test(g1._meta.code) && !JSON.stringify([g1.content, g1.structuredContent]).includes(g1._meta.code));
    const g2 = await ans(g1._meta.code, { answer: 'לא' }); ok('console answer: a second answer gets "כבר נענה (via, time)" and the first stays', g2.isError && /^כבר נענה \(chat-card, /.test(g2.content[0].text) && sq.prepare("SELECT answer FROM questions WHERE key='new'").get().answer === 'כן' && !!g2._meta.code);
    ok('console answer: a used code cannot be replayed', (await ans(g1._meta.code, { key: 'old' })).isError && cnt() === 1);
    const fr = await ans(g2._meta.code, { repo: 'igalgerman/c', key: 'p3', answer: 'טקסט חופשי' }); ok('console answer: free text works when a question has no options', !fr.isError && sq.prepare("SELECT answer FROM questions WHERE key='p3'").get().answer === 'טקסט חופשי');
    // ----- #895 owner to-do list: endpoints, one card for questions + to-dos, tap, migration -----
    { const tenv = { ...cenv, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk' };
      const td = (u, o, k, m) => w('/api/console/' + u, { method: m || 'POST', headers: { 'x-console-key': k === undefined ? 'pk' : k }, ...(o ? { body: JSON.stringify(o) } : {}) }, tenv);
      const row = (k, o) => ({ key: k, project: 'infra', repo: 'igalgerman/a', issue: 895, kind: 'step', title_he: 'סוד ' + k, steps_he: ['א', 'ב'], check: '', ...o });
      const n0 = (await call('show_questions', {})).structuredContent.count;
      // #3035 the merge card carries its console link as its OWN field; the chat card draws it as a tappable open-link (ui/open-link), plain questions have none
      { const H = 'f'.repeat(40), LK = 'https://c.test/console#lk9', mq = (k, link) => ({ repo: 'igalgerman/a', project: 'infra', key: k, text_he: 'אישור מיזוג: PR #9', options: ['מאשר מיזוג', 'לא עכשיו'], merge: { pr: 9, head: H, ...(link ? { link } : {}) } });
        await td('question', mq('lk9', LK)); await td('question', mq('lkbad1', 'http://c.test/console#x')); await td('question', mq('lkbad2', 'https://c.test/console?key=abc#x')); await td('question', { repo: 'igalgerman/a', project: 'infra', key: 'lkplain', text_he: 'שאלה רגילה', options: ['כן', 'לא'] });
        const qs = (await call('show_questions', {})).structuredContent.questions, by = k => qs.find(q => q.key === k);
        ok('#3035 the merge card has its link in its own field, the text is unchanged', by('lk9').merge.link === LK && !/console#/.test(by('lk9').text_he));
        ok('#3035 a link that is not https, or holds a query (key/token), is dropped; a plain question has none', by('lkbad1').merge.link === null && by('lkbad2').merge.link === null && !by('lkplain').merge);
        sq.prepare("DELETE FROM questions WHERE key LIKE 'lk%'").run(); sq.prepare("DELETE FROM merge_cards WHERE key LIKE 'lk%'").run(); sq.prepare("DELETE FROM merge_card_links WHERE key LIKE 'lk%'").run();
        ok('#3035 the chat card draws the link as "פתח בקונסולה" and opens it through the host (ui/open-link), never a plain navigation', /data-open/.test(c1.text) && /פתח בקונסולה/.test(c1.text) && /ui\/open-link/.test(c1.text) && /preventDefault/.test(c1.text)); }
      // #6386 only the merge cards of the SHOWN keys are read (in chunks), for the card and for the list route: hundreds of other merge cards cost no row
      { const R = 'igalgerman/a', H = 'e'.repeat(40), mine = [...Array(45)].map((_, i) => 'mk' + i), addM = sq.prepare('INSERT INTO merge_cards(repo,key,pr,head,at) VALUES(?,?,?,?,?)');
        for (const k of mine) await td('question', { repo: R, project: 'infra', key: k, text_he: 'אישור מיזוג: PR #9', options: ['מאשר מיזוג', 'לא עכשיו'], merge: { pr: 9, head: H, link: 'https://c.test/console#' + k } });
        for (let i = 0; i < 500; i++) addM.run(R, 'other' + i, 1, H, Date.now() + 1000);   // newer than the shown ones: the old newest-400 read lost the shown cards
        addM.run('igalgerman/zz', 'mk0', 2, H, Date.now());                              // same key, another repo
        const read = [], prep = sq.prepare.bind(sq);
        sq.prepare = q => { const x = prep(q); return /FROM merge_cards\b/.test(q) ? { all: (...a) => { const r = x.all(...a); read.push(...r); return r; }, get: (...a) => x.get(...a), run: (...a) => x.run(...a) } : x; };
        const same = q => q.merge && q.merge.pr === 9 && q.merge.head === H && q.merge.state === 'asked' && q.merge.link === 'https://c.test/console#' + q.key;
        for (const [name, get] of [['card', async () => (await call('show_questions', {})).structuredContent.questions], ['list route', async () => (await (await td('questions', null, 'rk', 'GET')).json()).questions]]) {
          read.length = 0; const got = (await get()).filter(q => /^mk/.test(q.key));
          ok('#6386 ' + name + ': the 45 shown merge cards carry their merge data', got.length === 45 && got.every(same), got.length + ' ' + got.filter(same).length);
          ok('#6386 ' + name + ': rows of keys that are not shown are not read', read.length === 45 && read.every(r => mine.includes(r.key) && r.repo === R), read.length + ' rows read'); }
        sq.prepare = prep;
        sq.prepare("DELETE FROM questions WHERE key LIKE 'mk%'").run(); sq.prepare("DELETE FROM merge_cards WHERE key LIKE 'mk%' OR key LIKE 'other%'").run(); sq.prepare("DELETE FROM merge_card_links WHERE key LIKE 'mk%'").run(); }
      // #3399 why / why-you / keep / what it blocks: a side table (like the merge card link); an old card has none and the page says 'אין סיבה רשומה'
      { const WHY = { why: 'המפתח עולה כסף', keep: 'money', why_you: 'כסף או מגבלת תשלום', blocks: { n: 2, titles: ['#64 א', '#65 ב'] } };
        const wq = (k, why) => ({ repo: 'igalgerman/a', project: 'infra', key: k, text_he: 'שאלה ' + k, options: ['כן', 'לא'], ...(why ? { why } : {}) });
        await td('question', wq('wy1', WHY)); await td('question', wq('wyold')); await td('question', wq('wybad', { why: 'x', keep: 'fun', blocks: { n: -1 } })); await td('question', wq('wyset', { why: 'x', keep: 'settings' }));
        await td('todo', row('wyt', { why: { why: 'כי צריך', why_you: 'סוד' } })); await td('todo', row('wyt0'));
        const lq = (await (await td('questions?state=open', null, 'rk', 'GET')).json()).questions, wb = k => lq.find(q => q.key === k);
        ok('#3399 a question keeps its why, kind, why-you and what it blocks in the side table', JSON.stringify(wb('wy1').why) === JSON.stringify(WHY));
        ok('#5668 the kind settings is kept (the to-do list reads it back)', wb('wyset').why.keep === 'settings');
        ok('#3399 an old question has no why field (nothing invented); a bad kind or count is dropped', wb('wyold').why === undefined && wb('wybad').why.keep === undefined && wb('wybad').why.blocks === undefined && wb('wybad').why.why === 'x');
        const lt = (await (await td('todos', null, 'rk', 'GET')).json()).todos, tb = k => lt.find(t => t.key === k);
        ok('#3399 a to-do takes the same why and why-you; an old one has none', tb('wyt').why.why === 'כי צריך' && tb('wyt').why.why_you === 'סוד' && tb('wyt0').why === undefined);
        const sh2 = (await call('show_questions', {})).structuredContent.questions;
        ok('#3399 the chat card gets the fields too, and says "אין סיבה רשומה" for a card without them', sh2.find(q => q.key === 'wy1').why.why_you === 'כסף או מגבלת תשלום' && sh2.find(q => q.key === 'wyold').why === undefined && /אין סיבה רשומה/.test(c1.text) && /למה זה אצלך \(לא מאושר אוטומטית\)/.test(c1.text) && /מה זה חוסם/.test(c1.text) && /ההמלצה/.test(c1.text));
        ok('#3399 the console page shows the same lines', /facts=\(?function conCardFacts/.test(await (await w('/console')).text()) && !/whyLines/.test(await (await w('/console')).text()));
        // #3737 the Hebrew card fields (title, asked, reco, yes, no) ride in why.card: kept in their own side table, trimmed, unknown keys dropped, an old question has none
        { const CARD = { title: 'תשלום על שירות הקול', asked: 'לשלם עשרים דולר?', reco: 'כן', yes: 'השירות נפתח', no: 'הקול נשאר', junk: 'x' };
          await td('question', wq('wy3', { why: 'כי אין קול', keep: 'money', card: CARD })); await td('question', wq('wy4', { card: { junk: 'x' } }));
          const l3 = (await (await td('questions?state=open', null, 'rk', 'GET')).json()).questions, b3 = k => l3.find(q => q.key === k);
          ok('#3737 a question keeps its card fields (trimmed to the five known ones) next to the why', JSON.stringify(b3('wy3').why.card) === JSON.stringify({ title: CARD.title, asked: CARD.asked, reco: 'כן', yes: 'השירות נפתח', no: 'הקול נשאר' }) && b3('wy3').why.why === 'כי אין קול');
          ok('#3737 a card with no known field has no card; an old question has none', b3('wy4').why === undefined && b3('wy1').why.card === undefined);
          sq.prepare("DELETE FROM question_card WHERE key LIKE 'wy%'").run(); }
        sq.prepare("DELETE FROM questions WHERE key LIKE 'wy%'").run(); sq.prepare("DELETE FROM todos WHERE key LIKE 'wyt%'").run(); sq.prepare("DELETE FROM question_why WHERE key LIKE 'wy%'").run(); }
      ok('todo api: a push without the key / with the read key is forbidden', (await td('todo', row('t1'), '')).status === 403 && (await td('todo', row('t1'), 'rk')).status === 403 && (await td('todos', null, 'pk', 'GET')).status === 403);
      ok('todo api: more than 3 steps, a bad kind or a bad check is refused', (await td('todo', row('t1', { steps_he: ['1', '2', '3', '4'] }))).status === 400 && (await td('todo', row('t1', { kind: 'x' }))).status === 400 && (await td('todo', row('t1', { check: 'a b' }))).status === 400);
      ok('todo api: #4431 a check may carry = # / (main-has:path=text, variable:NAME=VALUE) but stays a strict allow-list (no space, quote, backtick, $ or ;, at most 80 characters)', (await td('todo', row('t4431', { check: 'main-has:CLAUDE.md=#3295' }))).status === 200 && (await td('todo', row('t4431b', { check: 'main-has:tools/owner_scripts/1831_slack_bridge_setup.py=Already' }))).status === 200 && (await td('todo', row('t4431c', { check: 'variable:V=1' }))).status === 200 && (await Promise.all(["x y", "a;b", "`x`", "$(x)", 'a"b', 'x'.repeat(81)].map(c => td('todo', row('t4431d', { check: c }))))).every(r => r.status === 400));
      sq.exec("DELETE FROM todos WHERE key LIKE 't4431%'");      // keep the counts of the checks below
      ok('todo api: push creates, a second push updates the text and does not duplicate', (await (await td('todo', row('t1'))).json()).created === true && (await (await td('todo', row('t1', { title_he: 'חדש' }))).json()).created === false && sq.prepare("SELECT COUNT(*) n FROM todos WHERE key='t1'").get().n === 1 && sq.prepare("SELECT title_he t FROM todos WHERE key='t1'").get().t === 'חדש');
      await td('todo', row('t2', { repo: 'igalgerman/c', project: 'learn', check: 'secret:X' })); await td('todo', row('infra:igalgerman.a:s', { slug: 1 })); await td('todo', row('infra:igalgerman.c:s', { repo: 'igalgerman/c' }));
      ok('todo api: the same slug in two repos is two rows (keys unique across repos)', sq.prepare("SELECT COUNT(*) n FROM todos WHERE key LIKE '%:s'").get().n === 2);
      const lst = await (await td('todos', null, 'rk', 'GET')).json();
      ok('todo api: list with the read key; steps come back as an array; the reserved column "check" works', lst.todos.length === 4 && Array.isArray(lst.todos[0].steps_he) && lst.todos.some(x => x.check === 'secret:X'));
      // #2628: state=all is bounded (open OR done in the last 24 h); state=full (the seed's duplicate check) is everything
      sq.prepare("INSERT INTO todos(key,project,repo,kind,title_he,status,created_at,done_at) VALUES('oldd','infra','igalgerman/a','step','x','done',1,?)").run(Date.now() - 3 * 864e5);
      sq.prepare("INSERT INTO todos(key,project,repo,kind,title_he,status,created_at,done_at) VALUES('newd','infra','igalgerman/a','step','x','done',1,?)").run(Date.now() - 36e5);
      const kAll = (await (await td('todos?state=all', null, 'rk', 'GET')).json()).todos.map(x => x.key), kFull = (await (await td('todos?state=full', null, 'rk', 'GET')).json()).todos.map(x => x.key);
      ok('todo api #2628: state=all drops a todo done > 24 h ago, keeps open and recent done; state=full has all', !kAll.includes('oldd') && kAll.includes('newd') && kAll.includes('t2') && kFull.includes('oldd'));
      sq.prepare("DELETE FROM todos WHERE key IN ('oldd','newd')").run();
      const sh2 = await call('show_questions', {}), v2 = sh2.structuredContent;
      ok('todo card: N counts questions AND to-dos, the title says so', v2.count === n0 + 4 && sh2.content[0].text === 'מחכה לך (' + (n0 + 4) + ')', v2.count);
      const wr = await rr();
      ok('todo card: groups by project incl. to-dos, filter chips, steps list and ONE button "עשיתי" are in the card script', /עשיתי/.test(wr.text) && /class="st"/.test(wr.text) && /tap_todo/.test(wr.text) && /conFilter/.test(wr.text));
      const srt2 = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conSortCollapse[\s\S]*?(?=\nfunction conTodoRows)/.exec(require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'))[0]))).default;
      const gr = srt2(v2.questions, Date.now()); ok('todo card: grouped by project with a count per group, to-dos next to questions', gr.groups.find(g => g.project === 'learn').items.some(q => q.todo) && gr.groups.find(g => g.project === 'infra').items.some(q => q.todo));
      ok('todo card: a done to-do collapses to one "✓ title" line and leaves the count', (() => { const a = v2.questions.map(q => q.key === 't1' ? { ...q, answered_at: Date.now(), answer: q.text_he } : q); const x = srt2(a, Date.now()); return x.count === gr.count - 1 && x.answered.some(l => l.line === '✓ חדש'); })());
      const tl2 = (await (await mcp(T, 'tools/list')).json()).result.tools;
      ok('todo tool: tap_todo is app-only, never offered to the model', tl2.find(t => t.name === 'tap_todo')._meta.ui.visibility.join() === 'app');
      const tap = async (key, repo, code) => call('tap_todo', { repo: repo || 'igalgerman/a', key, code: code || /__CODE__="(\w+)"/.exec((await rr()).text)[1] });
      const bt = await tap('t1', 'igalgerman/a', 'f'.repeat(48)); ok('todo tap: a wrong code writes nothing', bt.isError && sq.prepare("SELECT status s FROM todos WHERE key='t1'").get().s === 'open');
      const t1 = await tap('t1'); ok('todo tap: no check -> the owner confirms with one tap (done_by owner)', !t1.isError && JSON.stringify(sq.prepare("SELECT status,done_by FROM todos WHERE key='t1'").get()) === '{"status":"done","done_by":"owner"}');
      const t2 = await tap('t2', 'igalgerman/c'); ok('todo tap: with a check it stays open and waits for the check (tap_at set)', !t2.isError && t2.structuredContent.checking === true && sq.prepare("SELECT status,tap_at FROM todos WHERE key='t2'").get().status === 'open' && sq.prepare("SELECT tap_at t FROM todos WHERE key='t2'").get().t > 0);
      ok('todo tap: a closed item is a plain error, nothing reopened', (await tap('t1')).isError && sq.prepare("SELECT status s FROM todos WHERE key='t1'").get().s === 'done');
      ok('todo api: a done row is never reopened by a push', (await (await td('todo', row('t1', { title_he: 'שוב' }))).json()).created === false && sq.prepare("SELECT status s,title_he t FROM todos WHERE key='t1'").get().s === 'done' && sq.prepare("SELECT title_he t FROM todos WHERE key='t1'").get().t === 'חדש');
      ok('todo api: the check closes an item (done_by check), once', (await (await td('todo-done', { key: 't2', status: 'done', done_by: 'check' })).json()).changed === true && (await (await td('todo-done', { key: 't2', status: 'done', done_by: 'check' })).json()).changed === false && sq.prepare("SELECT done_by d FROM todos WHERE key='t2'").get().d === 'check');
      // #3538 the automatic closes send retired / credit_review: the server rule accepts both, still refuses other words
      for (const w of ['retired', 'credit_review']) { await td('todo', row('a' + w, {})); ok('todo api: done_by ' + w + ' closes an item', (await td('todo-done', { key: 'a' + w, status: 'done', done_by: w })).status === 200 && sq.prepare("SELECT done_by d FROM todos WHERE key=?").get('a' + w).d === w); }
      await td('todo', row('abad', {})); ok('todo api: an unknown done_by is still refused', (await td('todo-done', { key: 'abad', status: 'done', done_by: 'robot' })).status === 400);
      ok('todo api: a seeded-done row is created as done', (await td('todo', row('t3', { status: 'done', done_by: 'check' }))).status === 200 && sq.prepare("SELECT status s,done_by d FROM todos WHERE key='t3'").get().d === 'check');
      // #3405 the console page taps a to-do through its own route (the twin of the chat card's tap_todo): the owner's session, not an answer, writes no question
      { const T2 = { ...tenv, CONSOLE_ANSWER_KEY: 'ak' }, tp = (o, k) => w('/api/console/todo-tap', { method: 'POST', headers: k === undefined ? OWN : { 'x-console-key': k }, body: JSON.stringify(o) }, T2);
        await td('todo', row('tp1')); await td('todo', row('tp2', { check: 'secret:X' })); const nq0 = sq.prepare('SELECT COUNT(*) n FROM questions WHERE answered_at IS NOT NULL').get().n;
        ok('#3405 todo-tap: no key, the read key or the push key is refused, nothing changes', (await tp({ repo: 'igalgerman/a', key: 'tp1' }, '')).status === 403 && (await tp({ repo: 'igalgerman/a', key: 'tp1' }, 'rk')).status === 403 && (await tp({ repo: 'igalgerman/a', key: 'tp1' }, 'pk')).status === 403 && sq.prepare("SELECT status s FROM todos WHERE key='tp1'").get().s === 'open');
        ok('#5709 todo-tap: no key opens it, not even the old answer key; a session from another site does not either; the to-do stays open', (await tp({ repo: 'igalgerman/a', key: 'tp1' }, 'ak')).status === 403 && (await w('/api/console/todo-tap', { method: 'POST', headers: { ...OWN, 'x-console-key': 'ak' }, body: JSON.stringify({ repo: 'igalgerman/a', key: 'tp1' }) }, T2)).status === 403 && (await w('/api/console/todo-tap', { method: 'POST', headers: { ...OWN, origin: 'https://evil.example' }, body: JSON.stringify({ repo: 'igalgerman/a', key: 'tp1' }) }, T2)).status === 403 && sq.prepare("SELECT status s FROM todos WHERE key='tp1'").get().s === 'open');
        ok('#3405 todo-tap: a GET and a bad body are refused', (await w('/api/console/todo-tap', { headers: { 'x-console-key': 'ak' } }, T2)).status === 405 && (await tp({ repo: 'bad repo', key: 'tp1' })).status === 400);
        ok('#3405 todo-tap: a step with no check closes at once (done_by owner)', (await (await tp({ repo: 'igalgerman/a', key: 'tp1' })).json()).checking === false && JSON.stringify(sq.prepare("SELECT status,done_by FROM todos WHERE key='tp1'").get()) === '{"status":"done","done_by":"owner"}');
        ok('#3405 todo-tap: a step with a check stays open and waits for it (tap_at set, missing cleared)', (await (await tp({ repo: 'igalgerman/a', key: 'tp2' })).json()).checking === true && sq.prepare("SELECT status,tap_at t,missing m FROM todos WHERE key='tp2'").get().status === 'open' && sq.prepare("SELECT tap_at t FROM todos WHERE key='tp2'").get().t > 0);
        ok('#3405 todo-tap: a closed step is a 409, nothing reopened; it never writes an answer', (await tp({ repo: 'igalgerman/a', key: 'tp1' })).status === 409 && (await tp({ repo: 'igalgerman/a', key: 'nope' })).status === 409 && sq.prepare('SELECT COUNT(*) n FROM questions WHERE answered_at IS NOT NULL').get().n === nq0);
        sq.prepare("DELETE FROM todos WHERE key LIKE 'tp%'").run(); }
      // #4443 "later" is kept on the server: a question, a merge card or a to-do step moved to later leaves the waiting count on every device, stays in a visible later list,
      // one tap brings it back, and an item with a due time returns by itself then
      { const T2 = { ...tenv, CONSOLE_ANSWER_KEY: 'ak' }, lt = (o, k) => w('/api/console/later', { method: 'POST', headers: k === undefined ? OWN : { 'x-console-key': k }, body: JSON.stringify(o) }, T2);
        const R = 'igalgerman/a'; await td('todo', row('lt1')); await td('todo', row('lt2'));
        sq.prepare("INSERT INTO questions(repo,key,project,gates,text_he,options,asked_at) VALUES(?,?,?,?,?,?,?)").run(R, 'lq1', 'infra', '[]', 'שאלה', '[]', Date.now());
        const srt4 = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conSortCollapse[\s\S]*?(?=\nfunction conRows)/.exec(require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'))[0]))).default;
        const listed = async () => { const q = await (await w('/api/console/questions?state=open', { headers: { 'x-console-key': 'rk' } }, T2)).json(), t = await (await w('/api/console/todos?state=open', { headers: { 'x-console-key': 'rk' } }, T2)).json(); return [...q.questions, ...t.todos]; };
        const count = async () => { const rows = await listed(); const x = srt4(rows.map(r => ({ ...r, answered_at: null, later: r.later_until })), Date.now()); return x; };
        const c0 = (await count()).count;
        ok('#4443 later: no key, the read key, the push key or (#5709) the old answer key is refused; a GET and a bad body too', (await lt({ repo: R, key: 'lt1' }, 'ak')).status === 403 && (await lt({ repo: R, key: 'lt1' }, '')).status === 403 && (await lt({ repo: R, key: 'lt1' }, 'rk')).status === 403 && (await lt({ repo: R, key: 'lt1' }, 'pk')).status === 403 && (await w('/api/console/later', { headers: { 'x-console-key': 'pk' } }, T2)).status === 403 && (await lt({ repo: 'bad repo', key: 'lt1' })).status === 400 && (await lt({ repo: R, key: 'lt1', until: 'x' })).status === 400);
        ok('#4443 later: a step and a question moved to later leave the count and are in the later list, none is done or answered', (await lt({ repo: R, key: 'lt1' })).status === 200 && (await lt({ repo: R, key: 'lq1' })).status === 200 && (await count()).count === c0 - 2 && (await count()).later.map(q => q.key).sort().join() === 'lq1,lt1' && sq.prepare("SELECT status s FROM todos WHERE key='lt1'").get().s === 'open' && sq.prepare("SELECT answered_at a FROM questions WHERE key='lq1'").get().a === null);
        ok('#4443 later: the console list for the runner names them (later_until), so its count drops too', (await listed()).filter(r => r.later_until).map(r => r.key).sort().join() === 'lq1,lt1' && (await (await w('/api/console/later', { headers: { 'x-console-key': 'rk' } }, T2)).json()).later.map(r => r.key).sort().join() === 'lq1,lt1');
        ok('#4443 later: one tap brings an item back', (await lt({ repo: R, key: 'lt1', back: true })).status === 200 && (await count()).count === c0 - 1 && (await count()).later.map(q => q.key).join() === 'lq1');
        ok('#4443 later: with a due time the item returns by itself then, and not before', (await lt({ repo: R, key: 'lt2', until: Date.now() + 60000 })).status === 200 && (await count()).later.some(q => q.key === 'lt2')
          && (sq.prepare("UPDATE con_later SET until=? WHERE key='lt2'").run(Date.now() - 1), true) && !(await count()).later.some(q => q.key === 'lt2') && (await count()).open.some(q => q.key === 'lt2'));
        ok('#4443 later: a due time in the past is refused (it would be a tap that does nothing)', (await lt({ repo: R, key: 'lt2', until: 5 })).status === 400);
        sq.prepare("DELETE FROM todos WHERE key LIKE 'lt%'").run(); sq.prepare("DELETE FROM questions WHERE key='lq1'").run(); sq.prepare('DELETE FROM con_later').run(); }
      // #4992 (#3954): a step that waits on other work (owner_todo.waits_pass pushes the whole list to /waits) is not counted in the chat card or the console's to-do list;
      // the runner's own read (todos?state=open) still lists it, marked waiting, so the waiting pass keeps seeing it
      { const R = 'igalgerman/a', wt = (o, k) => td('waits', o, k); await td('todo', row('wt1')); await td('todo', row('wt2'));
        const card = async () => (await call('show_questions', {})).structuredContent, k0 = await card();
        ok('#4992 waits: the read key, no key, a GET and a bad body are refused', (await wt({ waits: [] }, 'rk')).status === 403 && (await wt({ waits: [] }, '')).status === 403 && (await td('waits', null, 'pk', 'GET')).status === 405 && (await wt({ waits: [{ repo: 'bad repo', key: 'wt1' }] })).status === 400 && (await wt({ waits: 'x' })).status === 400);
        ok('#4992 waits: the push key saves the list', (await wt({ waits: [{ repo: R, key: 'wt1', on: 'the move (#1)', when: 'unknown' }] })).status === 200);
        const k1 = await card();
        ok('#4992 waits: a waiting step leaves the chat card and its count; the other step stays', k1.count === k0.count - 1 && !k1.questions.some(q => q.key === 'wt1') && k1.questions.some(q => q.key === 'wt2'));
        const all = (await (await td('todos?state=all', null, 'rk', 'GET')).json()).todos, open = (await (await td('todos?state=open', null, 'rk', 'GET')).json()).todos;
        ok('#4992 waits: the to-do list marks it waiting (the console page leaves it out), the runner read still has it', all.find(t => t.key === 'wt1').waiting && !all.find(t => t.key === 'wt2').waiting && open.some(t => t.key === 'wt1' && t.waiting));
        const page = require('fs').readFileSync(path.join(L.CON, 'console_page.html'), 'utf8');
        ok('#4992 #3954 waits: the console page folds the waiting steps under "אחר כך" with what they wait for (not counted, not dropped)', /t\.waiting\?\{later:LATER_OPEN,wait:t\.waiting\}/.test(page) && /מחכה ל: /.test(page));
        ok('#4992 waits: a new list replaces the old one (the step counts again)', (await wt({ waits: [] })).status === 200 && (await card()).count === k0.count);
        // #5017 the list is replaced in ONE D1 batch (a failure partway leaves the old list, never half a list); a waiting question card leaves the chat card too and is marked on the page's read
        { const calls = [], benv = { ...tenv, DB: { ...tenv.DB, batch: async ss => { calls.push(ss.length); sq.exec('BEGIN'); try { const out = []; for (const x of ss) out.push(await x.run()); sq.exec('COMMIT'); return out; } catch (e) { sq.exec('ROLLBACK'); throw e; } } } };
          const wb = o => w('/api/console/waits', { method: 'POST', headers: { 'x-console-key': 'pk' }, body: JSON.stringify(o) }, benv);
          ok('#5017 waits: the delete and the inserts go in one batch', (await wb({ waits: [{ repo: R, key: 'wt0' }] })).status === 200 && (await wb({ waits: [{ repo: R, key: 'wt1' }, { repo: R, key: 'wt2' }] })).status === 200 && calls.join() === '1,3' && sq.prepare('SELECT COUNT(*) n FROM con_waits').get().n === 2, calls.join());
          { const tot = () => Number(sq.prepare('SELECT total_changes() - IFNULL((SELECT n FROM con_gen),0) n').get().n)/* #6393 the card cache's counter row is not a list row */, L = Array.from({ length: 30 }, (_, i) => ({ repo: R, key: 'wn' + i, on: '#1', when: 'היום' })); await wb({ waits: L });
            const t1 = tot(), c1 = calls.length; await wb({ waits: L }); const t2 = tot(); L[3].when = 'מחר'; await wb({ waits: L }); const t3 = tot(); L.pop(); await wb({ waits: L });
            ok('#5818 waits: the same list again writes nothing, one changed row writes one row, one gone row deletes one', t2 === t1 && calls.length === c1 + 2 && t3 === t2 + 1 && tot() === t3 + 1 && sq.prepare("SELECT until_when w FROM con_waits WHERE key='wn3'").get().w === 'מחר' && sq.prepare('SELECT COUNT(*) n FROM con_waits').get().n === 29, [t1, t2, t3, tot(), calls.length - c1].join());
            await wb({ waits: [{ repo: R, key: 'wt1' }, { repo: R, key: 'wt2' }] }); }
          await td('question', { repo: R, project: 'infra', key: 'wq1', text_he: 'שאלה שמחכה', options: ['כן', 'לא'] });
          const q0 = await card(); await wt({ waits: [{ repo: R, key: 'wt1' }, { repo: R, key: 'wt2' }, { repo: R, key: 'wq1', on: '#1', when: 'x' }] }); const q1 = await card();
          ok('#5017 waits: a waiting question card leaves the chat card and its count', q0.questions.some(q => q.key === 'wq1') && !q1.questions.some(q => q.key === 'wq1') && q1.count === q0.count - 1, JSON.stringify([q0.count, q1.count]));
          const ql = async lite => (await (await td('questions?state=open' + (lite ? '&lite=1' : ''), null, 'rk', 'GET')).json()).questions;
          ok('#5017 waits: the page read marks the waiting card, the mirror read (lite) is unchanged', (await ql()).find(q => q.key === 'wq1').waiting && !(await ql(true)).find(q => q.key === 'wq1').waiting);
          ok('#5017 #3954 waits: the console page folds the waiting cards under "אחר כך" with what they wait for (not counted)', /q\.waiting\?\{\.\.\.q,later:LATER_OPEN,wait:q\.waiting\}/.test(page));
          sq.prepare("DELETE FROM questions WHERE key='wq1'").run(); }
        sq.prepare("DELETE FROM todos WHERE key LIKE 'wt%'").run(); sq.prepare('DELETE FROM con_waits').run(); }
      // #3405 conCardFacts: ONE pure function for the page and the chat card (kind, recommendation, why, why you, what it blocks; "no reason recorded" for an old card)
      { const src = require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'), fx = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conCardFacts[\s\S]*?\n(?=\/\* ---- ONE pure)/.exec(src)[0]))).default;
        const W = { why: 'כי כן', why_you: 'כסף', keep: 'money', blocks: { n: 2, titles: ['א', 'ב'] } };
        const a = fx({ text_he: 'כותרת\nמה שואלים\nעוד', recommended: 'כן', why: W }), o = fx({ text_he: 'שאלה ישנה' }), mg = fx({ text_he: 'מיזוג', merge: { pr: 1 }, why: { why: 'x' } }), gt = fx({ text_he: 'שער', gates: ['873'] }), st = fx({ text_he: 'צעד', todo: true, kind: 'step', why: { why: 'x' } });
        ok('#3405 facts: title is the first line, what is asked the rest, the recommendation and the three why boxes', a.title === 'כותרת' && a.asked === 'מה שואלים עוד' && a.rec === 'כן' && a.why === 'כי כן' && a.whyYou === 'כסף' && a.blocks === '2 משימות מחכות לזה: א; ב');
        ok('#3405 facts: an old card with no why record says "אין סיבה רשומה" everywhere, nothing invented (not "לא חוסם כלום")', o.why === 'אין סיבה רשומה' && o.whyYou === 'אין סיבה רשומה' && o.blocks === 'אין סיבה רשומה' && o.rec === '');
        ok('#3405 facts: a record that names no blocked work says "לא חוסם כלום"; one blocked task says "משימה אחת"; gates name what they block', mg.blocks === 'לא חוסם כלום' && fx({ text_he: 'x', why: { blocks: { n: 1, titles: [] } } }).blocks === 'משימה אחת מחכה לזה' && gt.blocks === 'חוסם: #873');
        ok('#3405 facts: the kind word + icon: money, merge approval (merge card or gate), step only you can do, plain question', JSON.stringify([a.kind, mg.kind, gt.kind, st.kind, o.kind].map(k => [k.word, k.ic])) === JSON.stringify([['כסף', 'meter'], ['אישור מיזוג', 'merge'], ['אישור מיזוג', 'merge'], ['צעד שלך', 'work'], ['שאלה', 'bell']]));
        // a REAL merge-card line (tools/runner/merge_ok.question, the text console_mirror sends): the title is plain, the review tail is "what is asked"
        const real = require('child_process').execFileSync('python3', ['-c', "import sys,json;sys.path.insert(0,'tools/runner');import merge_ok;print(json.dumps(merge_ok.question(3405,'abc1234'+'0'*33,'Console: one list for #3405 and PR #7 with a very long title '+'x'*100,'VERDICT: PASS','o/r','זה שינוי במנגנון המיזוג'),ensure_ascii=False))"], { cwd: path.resolve(L.CON, '..', '..'), encoding: 'utf8' }), rt = JSON.parse(real), rm = fx({ text_he: rt, merge: { pr: 3405, head: 'abc1234' } });
        ok('#3405 a real merge-card line: the title has no #n, no PR, no PASS, no kind prefix, and is cut to 90', rm.title.length <= 90 && !/#\d/.test(rm.title) && !/PASS|PR |אישור מיזוג/.test(rm.title) && /^Console: one list for/.test(rm.title), rm.title);
        ok('#3405 a real merge-card line: the review, tests and version are "what is asked" (in Hebrew, no PASS), no link, no machine marker, no options line', /(?:בדיקה עצמאית|סקירת הקוד): עבר/.test(rm.asked) && /בדיקות אוטומטיות: עברו/.test(rm.asked) && /גרסה abc1234/.test(rm.asked) && /אצלך כי: זה שינוי/.test(rm.asked) && !/PASS|https?:|merge-ok|1\)|2\)|#\d/.test(rm.asked), rm.asked);
        { // #4034 a merge card at its longest (verdict and why both over their limits): "what is asked" shows whole sentences and the rest-is-in-the-PR sentence, never a cut word
          const lv = 'VERDICT: PASS-NOTES First note is whole. ' + 'Second note is a long sentence that will not fit in the limit '.repeat(4), ly = 'First reason is whole. ' + 'Second reason is a long sentence that will not fit in the limit '.repeat(8);
          const lt = JSON.parse(require('child_process').execFileSync('python3', ['-c', 'import sys,json;sys.path.insert(0,"tools/runner");import merge_ok;print(json.dumps(merge_ok.question(4034,"abc1234"+"0"*33,"t",sys.argv[1],"o/r",sys.argv[2]),ensure_ascii=False))', lv, ly], { cwd: path.resolve(L.CON, '..', '..'), encoding: 'utf8' })), lm = fx({ text_he: lt, merge: { pr: 4034, head: 'abc1234' } });
          ok('#4034 the longest merge card is shown whole: both first sentences, the rest-is-in-the-PR sentence twice, no cut word', /First note is whole\./.test(lm.asked) && /First reason is whole\./.test(lm.asked) && (lm.asked.match(/המשך ההערות בבקשת המיזוג/g) || []).length === 2 && !/Second/.test(lm.asked) && /בקשת המיזוג\.$/.test(lm.asked), lm.asked);
        }
        ok('#3405 a real merge-card line is a merge approval card; a short title is not cut', rm.kind.word === 'אישור מיזוג' && fx({ text_he: 'כותרת קצרה #12' }).title === 'כותרת קצרה');
        ok('#3405 facts: the boxes are ONE list (recommendation first and green, then why, why you amber, blocks), used by the page and the chat card', JSON.stringify(a.boxes.map(b => [b.k, b.c])) === JSON.stringify([['rec', 'g'], ['why', ''], ['you', 'a'], ['blocks', '']]) && o.boxes.length === 3 && /f\.boxes/.test(c1.text) && /f\.boxes/.test(await (await w('/console')).text()));
        const you = c => c.boxes.find(b => b.k === 'you').l;
        ok('#3405 facts: the "why it is his" label is one wording for the page and the chat card (the old card adds "not approved automatically", a step does not)', you(a) === 'למה זה אצלך (לא מאושר אוטומטית)' && you(st) === 'למה זה אצלך', you(a) + ' | ' + you(st));
        const pageHtml = await (await w('/console')).text(), icons = [...pageHtml.matchAll(/<symbol id="i-(\w+)"/g)].map(x => x[1]);
        ok('#3405 facts: every kind icon is in the page\'s ONE icon set (no new icon)', [a, mg, st, o].every(f => icons.includes(f.kind.ic)), icons.join());
        ok('#3405 the chat card draws the same kind, boxes and a "עשיתי, לבדוק" step button, and no bare issue number in its head', /facts\(q\)/.test(c1.text) && /עשיתי, לבדוק/.test(c1.text) && !/'#'\+q\.issue/.test(c1.text)); }
      const fresh = new DatabaseSync(':memory:'); const mig = require('fs').readFileSync(path.join(L.CON, 'migrations', '0004_todos.sql'), 'utf8'); fresh.exec('CREATE TABLE questions(repo,key,project);CREATE TABLE notices(repo,project);INSERT INTO questions VALUES(\'r\',\'k\',NULL)'); fresh.exec(mig); fresh.exec(mig);
      ok('todo migration 0004: runs twice and creates todos (#3419: it no longer updates old rows)', fresh.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name='todos'").get().n === 1);
      // #2721 the todos polls (ORDER BY created_at DESC LIMIT) must use an index: no full scan, no temp sort (each poll read ~136 rows before)
      { const plan = (q) => sq.prepare('EXPLAIN QUERY PLAN ' + q).all().map(r => r.detail).join(' | ');
        const cols = 'key,project,repo,issue,kind,title_he,steps_he,"check",status,created_at,done_at,done_by,tap_at,missing';
        const p1 = plan('SELECT ' + cols + " FROM todos WHERE status='open' ORDER BY created_at DESC LIMIT 400"), p2 = plan('SELECT ' + cols + " FROM todos WHERE status='open' OR done_at>1 ORDER BY created_at DESC LIMIT 400");
        ok('todos query #2721: open list uses an index, no temp sort (' + p1 + ')', /USING (COVERING )?INDEX/.test(p1) && !/TEMP B-TREE/.test(p1));
        ok('todos query #2721: all list uses an index, no temp sort (' + p2 + ')', /USING (COVERING )?INDEX/.test(p2) && !/TEMP B-TREE/.test(p2));
        const m11 = new DatabaseSync(':memory:'); const sql11 = require('fs').readFileSync(path.join(L.CON, 'migrations', '0012_todos_index.sql'), 'utf8'); m11.exec(require('fs').readFileSync(path.join(L.CON, 'migrations', '0004_todos.sql'), 'utf8').split('\n').filter(l => !/^UPDATE/.test(l)).join('\n')); m11.exec(sql11); m11.exec(sql11);
        ok('todos index migration 0011: runs twice, creates the index', m11.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE type='index' AND tbl_name='todos' AND name LIKE 'idx_todos%'").get().n >= 1); }
      }
    // ----- #971 a chat answer that did not come from his own tap shows on the card with undo + אשר (the safeguard) -----
    { const tenv = { ...cenv, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk' };
      const pd = (o, k, m) => w('/api/console/pending', { method: m || 'POST', headers: { 'x-console-key': k === undefined ? 'pk' : k }, ...(o ? { body: JSON.stringify(o) } : {}) }, tenv);
      const prow = (k, o) => ({ repo: 'igalgerman/a', key: k, answer: 'כן', quote: 'הוא אמר כן', at: Date.now(), until: Date.now() + 6e5, state: 'pending', ...o });
      const nq = () => sq.prepare('SELECT COUNT(*) n FROM questions WHERE answered_at IS NOT NULL').get().n, q0 = nq();
      ok('pending api: no key, the read key or a bad body is refused', (await pd(prow('p1'), '')).status === 403 && (await pd(prow('p1'), 'rk')).status === 403 && (await pd(null, 'pk', 'GET')).status === 403
        && (await pd(prow('p1', { quote: '' }))).status === 400 && (await pd(prow('p1', { state: 'weird' }))).status === 400 && (await pd(prow('p1', { repo: 'bad repo' }))).status === 400);
      ok('pending api: a push creates the row, a second push of the same key is one row', (await pd(prow('p1'))).status === 200 && (await pd(prow('p1', { quote: 'שוב' }))).status === 200 && sq.prepare("SELECT COUNT(*) n FROM pending_answers WHERE key='p1'").get().n === 1);
      const lst = await (await pd(null, 'rk', 'GET')).json();
      ok('pending api: the read key lists the pending rows with their decision (none yet)', lst.pending.length === 1 && lst.pending[0].key === 'p1' && lst.pending[0].decision == null && lst.pending[0].repo === 'igalgerman/a');
      const sp1 = (await call('show_questions', {})).structuredContent; const wr1 = await rr();
      ok('pending card: the pending answer is in the card data (not counted as a question) and the card script shows "נרשמה תשובה", בטל and אשר',
        sp1.pending.length === 1 && sp1.pending[0].quote === 'שוב' && /נרשמה תשובה/.test(wr1.text) && /בטל/.test(wr1.text) && /אשר/.test(wr1.text) && /decide_answer/.test(wr1.text) && /דק/.test(wr1.text));
      const tl2 = (await (await mcp(T, 'tools/list')).json()).result.tools;
      ok('pending tool: decide_answer is app-only, never offered to the model', tl2.find(t => t.name === 'decide_answer')._meta.ui.visibility.join() === 'app' && !tl2.filter(t => t._meta.ui.visibility.includes('model')).some(t => t.name === 'decide_answer'));
      const code0 = async () => /__CODE__="([0-9a-f]{48})"/.exec((await rr()).text)[1];
      const dec = (code, o) => call('decide_answer', { repo: 'igalgerman/a', key: 'p1', decision: 'undo', code, ...o });
      const dcol = () => sq.prepare("SELECT decision d FROM pending_answers WHERE key='p1'").get().d;
      { const r1 = await dec(); ok('pending decide: a missing, wrong or used code writes nothing', r1.isError && dcol() == null && (await dec('f'.repeat(48))).isError && dcol() == null); }
      ok('pending decide: an unknown decision or row writes nothing', (await dec(await code0(), { decision: 'maybe' })).isError && dcol() == null && (await dec(await code0(), { key: 'nope' })).isError && dcol() == null);
      const d1 = await dec(await code0()); ok('pending decide: a valid tap stores the decision, returns a fresh code to the card only, never touches the questions', !d1.isError && dcol() === 'undo' && /^[0-9a-f]{48}$/.test(d1._meta.code) && !JSON.stringify([d1.content, d1.structuredContent]).includes(d1._meta.code) && nq() === q0);
      const d2 = await dec(d1._meta.code, { decision: 'approve' }); ok('pending decide: the first decision wins, a second is a plain error', d2.isError && dcol() === 'undo');
      ok('pending api: the watchdog sees the decision', (await (await pd(null, 'rk', 'GET')).json()).pending[0].decision === 'undo');
      ok('pending api: a state push (undone / final / closed) removes the row from the card and the list', (await pd({ repo: 'igalgerman/a', key: 'p1', state: 'undone' })).status === 200 && (await (await pd(null, 'rk', 'GET')).json()).pending.length === 0 && (await call('show_questions', {})).structuredContent.pending.length === 0);
      ok('pending decide: a row that is no longer pending takes no decision', (await dec(await code0(), { decision: 'approve' })).isError && dcol() === 'undo');
      ok('pending api: a closed row is never re-opened by a push', (await pd(prow('p1', { state: 'pending' }))).status === 200 && (await (await pd(null, 'rk', 'GET')).json()).pending.length === 0);
      await pd(prow('p2', { until: Date.now() - 2 * 36e5 })); ok('pending card: a row long past its 10 minutes (a dead watchdog) drops off the card', (await call('show_questions', {})).structuredContent.pending.length === 0);
      const fresh6 = new DatabaseSync(':memory:'), m6 = require('fs').readFileSync(path.join(L.CON, 'migrations', '0006_pending_answers.sql'), 'utf8'); fresh6.exec(m6); fresh6.exec(m6);
      ok('pending migration 0006: runs twice, creates pending_answers', fresh6.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name='pending_answers'").get().n === 1); }
    ok('console /mcp: unknown tool and method are plain errors', (await (await mcp(T, 'tools/call', { name: 'x' })).json()).error.code === -32602 && (await (await mcp(T, 'nope')).json()).error.code === -32601);
    ok('console worker (#3730): the game /api/mcp route is not here (404), a console token opens nothing of the game', (await w('/api/mcp', { method: 'POST', headers: { authorization: 'Bearer ' + T }, body: '{}' })).status === 404);
    { for (const f of ['0003_console_auth.sql', '0002_console.sql']) await cenv.DB.exec(require('fs').readFileSync(path.join(L.CON, 'migrations', f), 'utf8'));      // #5709 once first: 0003 still makes con_mail, which the worker no longer does
      const sq2 = sq.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name LIKE 'con_%'").get().n; await cenv.DB.exec(require('fs').readFileSync(path.join(L.CON, 'migrations', '0003_console_auth.sql'), 'utf8')); await cenv.DB.exec(require('fs').readFileSync(path.join(L.CON, 'migrations', '0002_console.sql'), 'utf8')); ok('console schema: the migrations are idempotent', sq.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name LIKE 'con_%'").get().n === sq2); }
    // ----- #887 console messages: a draft, the owner's tap queues it, the watchdog delivers; never an answer -----
    { const menv = { ...cenv, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk' };
      const api = (u, o, k) => w('/api/console/' + u, { method: o ? 'POST' : 'GET', headers: { 'x-console-key': k === undefined ? (o ? 'pk' : 'rk') : k }, ...(o ? { body: JSON.stringify(o) } : {}) }, menv);
      const row = id => sq.prepare('SELECT * FROM console_msgs WHERE id=?').get(id);
      const queued = () => sq.prepare("SELECT COUNT(*) n FROM console_msgs WHERE status NOT IN ('draft','dropped')").get().n;
      const mrr = async () => (await (await mcp(T, 'resources/read', { uri: 'ui://console/message.html' })).json()).result.contents[0];
      const mcode = async () => /__CODE__="([0-9a-f]{48})"/.exec((await mrr()).text)[1];
      const sub = async (id, o) => call('submit_message', { id, code: await mcode(), ...o });
      const tl3 = (await (await mcp(T, 'tools/list')).json()).result.tools, vis3 = n => tl3.find(t => t.name === n)._meta.ui.visibility.join();
      ok('msg tools: submit, drop and status are app-only; propose_task and message_inspector are for the model', ['submit_message', 'drop_message', 'message_status'].every(n => vis3(n) === 'app') && ['propose_task', 'message_inspector'].every(n => vis3(n).includes('model')));
      // no projects list yet: a draft cannot be submitted
      const p0 = await call('propose_task', { text_he: 'משימה ראשונה' }); const id0 = p0.structuredContent.id;
      ok('msg: propose writes a DRAFT only and answers "ככה הבנתי: ..."', !p0.isError && /^ככה הבנתי: משימה ראשונה/.test(p0.content[0].text) && row(id0).status === 'draft' && row(id0).kind === 'task' && queued() === 0);
      ok('msg: no projects list -> the draft cannot be submitted', (await sub(id0)).isError && row(id0).status === 'draft');
      const PL = { projects: [{ name: 'infra', repo: 'igalgerman/a' }, { name: 'fake2', repo: 'o/two' }] };
      ok('msg api: the projects list needs the push key, a bad repo is refused', (await api('projects', PL, 'rk')).status === 403 && (await api('projects', PL, '')).status === 403 && (await api('projects', { projects: [{ name: 'x', repo: 'bad' }] })).status === 400);
      ok('msg api: the push key stores the projects list', (await api('projects', PL)).status === 200 && sq.prepare('SELECT COUNT(*) n FROM console_projects').get().n === 2);
      const p1 = await call('propose_task', { text_he: 'לתקן את הכפתור', project: 'infra' }), id1 = p1.structuredContent.id;
      ok('msg: the row carries project and repo, the result lists the projects', row(id1).project === 'infra' && row(id1).repo === 'igalgerman/a' && p1.structuredContent.projects.join() === 'fake2,infra', JSON.stringify(p1.structuredContent));
      ok('msg code: no code in the tool result', !/[0-9a-f]{48}/.test(JSON.stringify(p1)));
      const mc = await mrr();
      ok('msg card: ui:// resource, RTL, [פתח] [תקן], the inspector line, data time, fresh code', mc.mimeType === 'text/html;profile=mcp-app' && /dir="rtl"/.test(mc.text) && /פתח/.test(mc.text) && /תקן/.test(mc.text) && /לא תשובה לשאלה/.test(mc.text) && /נתונים מ-/.test(mc.text) && /__CODE__="[0-9a-f]{48}"/.test(mc.text) && /ui\/notifications\/tool-result/.test(mc.text));
      // a model-only call can never queue or send
      for (const code of [undefined, 'f'.repeat(48), '']) await call('submit_message', { id: id1, ...(code === undefined ? {} : { code }) });
      await call('drop_message', { id: id1 });
      ok('msg: a missing or wrong code writes nothing (model-only calls cannot queue or drop)', row(id1).status === 'draft' && queued() === 0 && (await (await api('msgs')).json()).msgs.length === 0);
      for (const [u, o] of [['msg-sent', { id: id1 }], ['msg-issue', { id: id1, issue: 3, title: 't' }], ['msg-reply', { id: id1, reply: 'x' }]]) await api(u, o);
      ok('msg api: no key can queue, send, number or answer a draft', row(id1).status === 'draft' && row(id1).issue === null && row(id1).reply === null);
      const code1 = await mcode(), s1 = await call('submit_message', { id: id1, code: code1 });
      ok('msg: the card code queues the draft', !s1.isError && row(id1).status === 'queued' && queued() === 1);
      const p2 = await call('propose_task', { text_he: 'עוד משימה' }), id2 = p2.structuredContent.id;
      ok('msg: no project given -> the last used one', row(id2).project === 'infra' && row(id2).repo === 'igalgerman/a');
      ok('msg: a used code cannot be replayed', (await call('submit_message', { id: id2, code: code1 })).isError && row(id2).status === 'draft');
      const st2 = await call('message_status', { id: id2 });
      ok('msg status (app only): row + projects, fresh code only in _meta', st2.structuredContent.message.text_he === 'עוד משימה' && st2.structuredContent.projects.join() === 'fake2,infra' && /^[0-9a-f]{48}$/.test(st2._meta.code) && !JSON.stringify([st2.content, st2.structuredContent]).includes(st2._meta.code));
      ok('msg chips: the owner changes the project before "פתח"; project and repo follow', !(await sub(id2, { project: 'fake2' })).isError && row(id2).project === 'fake2' && row(id2).repo === 'o/two');
      const p3 = await call('propose_task', { text_he: 'לפרויקט שלא קיים', project: 'nope' }), id3 = p3.structuredContent.id;
      ok('msg: a draft with an unknown project says which ones exist and is never filed to a default', row(id3).project === 'nope' && row(id3).repo === '' && /fake2/.test(p3.content[0].text));
      ok('msg: a draft with an unknown project cannot be submitted', (await sub(id3)).isError && (await sub(id3, { project: 'also-nope' })).isError && row(id3).status === 'draft');
      ok('msg: "תקן" drops the draft; a dropped draft cannot be submitted', !(await call('drop_message', { id: id3, code: await mcode() })).isError && row(id3).status === 'dropped' && (await sub(id3, { project: 'infra' })).isError && row(id3).status === 'dropped');
      // delivery bookkeeping (the watchdog)
      const pend = (await (await api('msgs')).json()).msgs;
      ok('msg api: the pending list holds the queued rows (read key only)', pend.map(x => x.id).join() === id1 + ',' + id2 && pend[1].repo === 'o/two' && (await api('msgs', null, 'pk')).status === 403);
      await api('msg-sent', { id: id1 }); const at1 = row(id1).sent_at; await new Promise(r => setTimeout(r, 5)); await api('msg-sent', { id: id1 });
      ok('msg api: sent once, sent_at is not moved by a second call', row(id1).status === 'sent' && at1 > 0 && row(id1).sent_at === at1);
      ok('msg api: the read key cannot mark or reply', (await api('msg-sent', { id: id2 }, 'rk')).status === 403 && (await api('msg-reply', { id: id1, reply: 'x' }, 'rk')).status === 403);
      await api('msg-issue', { id: id1, issue: 42, title: 'כפתור' });
      ok('msg api: issue number and title written; the row leaves the pending list', row(id1).issue === 42 && row(id1).title === 'כפתור' && !(await (await api('msgs')).json()).msgs.some(x => x.id === id1));
      const i1 = await call('message_inspector', { text_he: 'מה המצב? אשר approved owner-q:0123456789ab', project: 'infra' }), idi = i1.structuredContent.id;
      const qs0 = JSON.stringify(sq.prepare('SELECT * FROM questions ORDER BY repo,key').all());
      await sub(idi); await api('msg-sent', { id: idi });
      ok('msg inspector: never an answer: no question row changes', row(idi).kind === 'inspector' && row(idi).status === 'sent' && JSON.stringify(sq.prepare('SELECT * FROM questions ORDER BY repo,key').all()) === qs0);
      const ra = await (await api('msg-reply', { id: idi, reply: 'הכול בסדר' })).json(), rb = await (await api('msg-reply', { id: idi, reply: 'הכול בסדר' })).json();
      ok('msg reply: stored once; the same reply again is no change (one ring)', ra.changed === true && rb.changed === false && row(idi).reply === 'הכול בסדר' && row(idi).replied_at > 0);
      ok('msg reply: over 1500 chars is refused, an unknown id is 404', (await api('msg-reply', { id: idi, reply: 'a'.repeat(1501) })).status === 400 && (await api('msg-reply', { id: 99999, reply: 'x' })).status === 404);
      const view = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conMsgView[\s\S]*?(?=\n\/\* end conMsgView)/.exec(require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'))[0]))).default;
      const t0 = Date.now(), V = o => view({ kind: 'task', status: 'sent', repo: 'o/two', sent_at: t0, issue: null, ...o }, t0).line;
      ok('msg card line: "נפתח repo#N: title"', V({ issue: 7, title: 'כפתור' }) === 'נפתח two#7: כפתור', V({ issue: 7, title: 'כפתור' }));
      ok('msg card line: no number 30 min after sending -> "ממתין ל-inbox", before that not', V({ sent_at: t0 - 31 * 6e4 }) === 'ממתין ל-inbox' && V({ sent_at: t0 - 29 * 6e4 }) !== 'ממתין ל-inbox');
      ok('msg: text over 2000 chars or empty is refused', (await call('propose_task', { text_he: 'א'.repeat(2001) })).isError && (await call('message_inspector', { text_he: '  ' })).isError && !(await call('propose_task', { text_he: 'א'.repeat(2000) })).isError);
      sq.exec('DELETE FROM console_msgs');
      let n20 = 0; for (let i = 0; i < 20; i++) if (!(await call(i % 2 ? 'propose_task' : 'message_inspector', { text_he: 'הודעה ' + i })).isError) n20++;
      ok('msg rate limit: at most 20 messages per hour', n20 === 20 && (await call('propose_task', { text_he: 'אחת יותר מדי' })).isError && sq.prepare('SELECT COUNT(*) n FROM console_msgs').get().n === 20);
      // ----- #3411 ask the AI about a card: a console message to the inspector carrying the card key; never an answer -----
      sq.exec("DELETE FROM console_msgs; INSERT OR REPLACE INTO questions(repo,key,project,issue,gates,text_he,options,recommended,asked_at) VALUES('o/r','ask-1','infra',9,'[]','שאלה?','[\"כן\",\"לא\"]','כן',1000),('o/r','ask-2','infra',9,'[]','עוד שאלה?','[]','',1000)");
      const ASESS = 'cd'.repeat(32); sq.prepare('INSERT OR REPLACE INTO con_sessions(hash,at,exp) VALUES(?,?,?)').run(require('crypto').createHash('sha256').update(ASESS).digest('hex'), Date.now(), Date.now() + 864e5);
      const ask = (o, k) => w('/api/console/ask', { method: 'POST', headers: k === undefined ? { cookie: 'con_sess=' + ASESS, origin: 'https://oren.test' } : k ? { 'x-console-key': k } : {}, body: JSON.stringify(o) }, menv);   // default: the owner's session; k = a key; '' = nothing
      const asks = async () => (await (await api('asks', null, 'rk')).json()).asks;
      const qs1 = JSON.stringify(sq.prepare('SELECT * FROM questions ORDER BY repo,key').all()), pa1 = sq.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name='pending_answers'").get().n && JSON.stringify(sq.prepare('SELECT * FROM pending_answers').all());
      ok('ask: the read key, the push key, a foreign-origin session and nothing at all are all 403 (only the owner\'s own session can ask), and nothing was queued', (await ask({ repo: 'o/r', key: 'ask-1', text: 'הוראה' }, 'rk')).status === 403 && (await ask({ repo: 'o/r', key: 'ask-1', text: 'הוראה' }, 'pk')).status === 403 && (await w('/api/console/ask', { method: 'POST', headers: { cookie: 'con_sess=' + ASESS, origin: 'https://evil.example' }, body: JSON.stringify({ repo: 'o/r', key: 'ask-1', text: 'הוראה' }) }, menv)).status === 403 && sq.prepare('SELECT COUNT(*) n FROM console_msgs').get().n === 0);
      ok('ask: no key and no session is refused, a bad card is refused or unknown', (await ask({ repo: 'o/r', key: 'ask-1', text: 'מה?' }, '')).status === 403 && (await ask({ repo: 'bad', key: 'ask-1', text: 'מה?' })).status === 400 && (await ask({ repo: 'o/r', key: 'nope-1', text: 'מה?' })).status === 404 && (await ask({ repo: 'o/r', key: 'ask-1', text: '  ' })).status === 400 && (await ask({ repo: 'o/r', key: 'ask-1', text: 'א'.repeat(1001) })).status === 400);
      const a1 = await (await ask({ repo: 'o/r', key: 'ask-1', text: 'מה לא ברור?' })).json();
      ok('ask: queues ONE inspector row at once (no draft, no tap), with the card key, project and repo of the card', a1.ok === true && row(a1.id).kind === 'inspector' && row(a1.id).status === 'queued' && row(a1.id).project === 'infra' && row(a1.id).repo === 'o/r' && /^\[כרטיס o\/r\|ask-1\] מה לא ברור\?$/.test(row(a1.id).text_he));
      ok('ask: the watchdog list carries it like any console message', (await (await api('msgs')).json()).msgs.some(x => x.id === a1.id && x.kind === 'inspector'));
      ok('ask: one question at a time per card (a second is 409), another card is free', (await ask({ repo: 'o/r', key: 'ask-1', text: 'עוד' })).status === 409 && (await ask({ repo: 'o/r', key: 'ask-2', text: 'שאלה על השנייה' })).status === 200);
      sq.prepare('UPDATE console_msgs SET created_at=? WHERE id=?').run(Date.now() - 3 * 864e5, a1.id);
      ok('ask: an unanswered question blocks a new one however old it is (the page hides the link by the same rule)', (await ask({ repo: 'o/r', key: 'ask-1', text: 'עוד' })).status === 409);
      let ls = (await asks()).find(x => x.repo === 'o/r' && x.key === 'ask-1');
      ok('ask: the card shows waiting (queued) with the text, no reply yet', ls && ls.status === 'queued' && ls.reply === null && ls.text === 'מה לא ברור?');
      await api('msg-sent', { id: a1.id }); ls = (await asks()).find(x => x.key === 'ask-1');
      ok('ask: after the tick sent it the card shows sent', ls.status === 'sent' && ls.reply === null && (await ask({ repo: 'o/r', key: 'ask-1', text: 'עוד' })).status === 409);
      await api('msg-reply', { id: a1.id, reply: 'זה נוגע ל…' }); ls = (await asks()).find(x => x.key === 'ask-1');
      ok('ask: the reply shows on that card with its time', ls.reply === 'זה נוגע ל…' && ls.replied_at > 0);
      ok('ask: after the reply a new question on the card is allowed; the card shows the newest', (await ask({ repo: 'o/r', key: 'ask-1', text: 'ושאלה נוספת' })).status === 200 && (await asks()).find(x => x.key === 'ask-1').text === 'ושאלה נוספת');
      ok('ask: the asks list needs a key or a session', (await api('asks', null, '')).status === 403);
      ok('ask: never an answer: question rows and pending answers are untouched', JSON.stringify(sq.prepare('SELECT * FROM questions ORDER BY repo,key').all()) === qs1 && (!pa1 || JSON.stringify(sq.prepare('SELECT * FROM pending_answers').all()) === pa1));
      { const src = require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'), blk = /p==='\/api\/console\/ask'[\s\S]*?(?=\n \/\* end ask)/.exec(src);
        ok('ask: the route code never names an answer table or the answer path', !!blk && !/questions SET|pending_answers|answered_at\s*=|\/answer|conRecord/.test(blk[0])); }
      sq.exec('DELETE FROM console_msgs');
      { const qc = (await (await mcp(T, 'resources/read', { uri: 'ui://console/questions.html' })).json()).result.contents[0].text;
        ok('ask (#3411): the panel question card has the same words "שאל את ה-AI" and leads to the console, with no box and no call of its own', /שאל את ה-AI/.test(qc) && /window\.__CONSOLE__="https:\/\/oren\.test\/console"/.test(qc) && !/call\('ask'|api\/console\/ask/.test(qc)); }
      const mf5 = new DatabaseSync(':memory:'), mig5 = require('fs').readFileSync(path.join(L.CON, 'migrations', '0005_console_msgs.sql'), 'utf8'); mf5.exec(mig5); mf5.exec(mig5);
      ok('msg migration 0005: runs twice, creates both tables', mf5.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name IN ('console_msgs','console_projects')").get().n === 2); }
    // ----- #949 topics table + range view: pushed by a plain script (push key), read by the card; no model, no write from the card -----
    { const tenv = { ...cenv, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk' };
      const api = (o, k, m) => w('/api/console/topics', { method: m || (o ? 'POST' : 'GET'), headers: { 'x-console-key': k }, ...(o ? { body: JSON.stringify(o) } : {}) }, tenv);
      const t0 = Math.floor(Date.now() / 1000), day = 86400;
      const view = { projects: ['game', 'infra'], topics: [
        { key: 'p:a', title: 'נושא א', project: 'infra', state: 'need', status: 'מחכה לך', open: 1, done: 0, eta: null, link: 'https://github.com/o/r/pull/5', items: [{ n: 5, t: 'x', s: 'open' }] },
        { key: 'p:b', title: 'B', project: 'game', state: 'run', status: 'בעבודה', open: 2, done: 1, eta: { label: 'היום ~14:30', basis: '1 לפניו, 2.0 מיזוגים בשעה, מחזור 2.0 שעות' }, link: null, items: [] },
        { key: 'p:c', title: 'C', project: 'game', state: 'wait', status: 'ממתין לתור', open: 1, done: 0, eta: null, link: null, items: [] },
        { key: 'p:d', title: 'D done in range', project: 'infra', state: 'done', status: 'הסתיים', open: 0, done: 1, eta: null, link: null, items: [] },
        { key: 'p:e', title: 'E done long ago', project: 'infra', state: 'done', status: 'הסתיים', open: 0, done: 1, eta: null, link: null, items: [] }],
        events: { merged: [[t0 - 100, 'p:d', 'infra'], [t0 - 2 * day, 'p:b', 'game'], [t0 - 5 * day, 'p:e', 'infra'], [t0 - 5 * day, '', 'game']], closed: [[t0 - 100, 'p:d', 'infra'], [t0 - 5 * day, 'p:e', 'infra']], opened: [[t0 - 50, 'p:a', 'infra']] }, since: t0 - 14 * day, days: 14 };
      ok('topics api: no key / the read key / a wrong key cannot push', (await api(view, 'nope')).status === 403 && (await api(view, 'rk')).status === 403 && (await api(view, '')).status === 403);
      ok('topics api: the push key cannot read, the read key can', (await api(null, 'pk')).status === 403 && (await api(null, 'rk')).status === 200);
      ok('topics api: before the first push the card gets an empty view (no error)', (await (await api(null, 'rk')).json()).topics.length === 0);
      ok('topics api: a good view is stored', (await (await api(view, 'pk')).json()).topics === 5);
      const got = await (await api(null, 'rk')).json();
      ok('topics api: read gives back the same view with the push time', got.topics.length === 5 && got.events.merged.length === 4 && got.projects.join() === 'game,infra' && Math.abs(got.at - Date.now()) < 5000 && got.since === view.since && got.days === 14);
      ok('topics api: a second push replaces the one row (not a second row)', (await api({ ...view, topics: view.topics.slice(0, 2) }, 'pk')).status === 200 && sq.prepare('SELECT COUNT(*) n FROM topics_view').get().n === 1 && (await (await api(null, 'rk')).json()).topics.length === 2);
      const bad = async v => (await api(v, 'pk')).status;
      const T0 = view.topics[0];
      ok('topics api: bad shapes are refused', (await bad({})) === 400 && (await bad({ ...view, topics: [{ ...T0, state: 'weird' }] })) === 400 && (await bad({ ...view, topics: [{ ...T0, eta: { label: 'x' } }] })) === 400
        && (await bad({ ...view, events: { merged: [['a', '', 'p']], closed: [], opened: [] } })) === 400 && (await bad({ ...view, topics: new Array(151).fill(T0) })) === 400);
      ok('topics api: a link that is not a github.com address is refused (no javascript: or other scheme in the card)', (await bad({ ...view, topics: [{ ...T0, link: 'javascript:alert(1)' }] })) === 400 && (await bad({ ...view, topics: [{ ...T0, link: 'https://evil.example/x' }] })) === 400 && (await bad({ ...view, topics: [{ ...T0, link: 'https://github.com.evil.example/x' }] })) === 400);
      ok('topics api: a bad window start (since, days) is refused', (await bad({ ...view, since: 'x' })) === 400 && (await bad({ ...view, since: -1 })) === 400 && (await bad({ ...view, days: 0 })) === 400 && (await bad({ ...view, days: 1.5 })) === 400);
      ok('topics api: only POST pushes, only GET reads', (await api(view, 'pk', 'PUT')).status === 405);
      await api(view, 'pk');
      const tv = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conTopicsView[\s\S]*?(?=\n\/\* end conTopicsView)/.exec(require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'))[0]))).default;
      const D = await (await api(null, 'rk')).json(), nowMs = Date.now();
      const v1 = tv(D, nowMs - 3 * 36e5, nowMs, nowMs);
      ok('topics view: counts at the top follow the range (merged, closed, opened)', v1.counts.merged === 1 && v1.counts.closed === 1 && v1.counts.opened === 1, JSON.stringify(v1.counts));
      ok('topics view: a wider range counts more, an empty range counts zero', tv(D, nowMs - 6 * day * 1e3, nowMs, nowMs).counts.merged === 4 && tv(D, nowMs + 1e3, nowMs + 2e3, nowMs).counts.merged === 0);
      ok('topics view: open topics always, a done topic only when it happened in the range', v1.rows.map(r => r.key).join() === 'p:a,p:b,p:c,p:d' && tv(D, nowMs - 6 * day * 1e3, nowMs, nowMs).rows.some(r => r.key === 'p:e'));
      ok('topics view: order = needs you, in work, waiting, done; counts per state', v1.rows.map(r => r.state).join() === 'need,run,wait,done' && v1.need === 1 && v1.run === 1 && v1.wait === 1 && v1.open === 3);
      const vo = tv(D, nowMs - 30 * day * 1e3, nowMs, nowMs);
      ok('topics view: a range that starts before the 14-day window is cut to the window start and says so (review #1173: no silent short count)', vo.cut === true && vo.from === D.since * 1e3 && vo.counts.merged === tv(D, D.since * 1e3, nowMs, nowMs).counts.merged && v1.cut === false && v1.from === nowMs - 3 * 36e5, JSON.stringify({ cut: vo.cut, from: vo.from }));
      ok('topics view: an old view without a window start is not cut', tv({ ...D, since: undefined }, nowMs - 30 * day * 1e3, nowMs, nowMs).cut === false);
      ok('topics view: per-topic merged count in the range', v1.rows.find(r => r.key === 'p:d').merged === 1 && tv(D, nowMs - 3 * day * 1e3, nowMs, nowMs).rows.find(r => r.key === 'p:b').merged === 1);
      const tl2 = (await (await mcp(T, 'tools/list')).json()).result.tools, vis2 = n => tl2.find(t => t.name === n)._meta.ui.visibility;
      ok('topics tools: show_topics for model + app, refresh_topics app-only; neither writes', vis2('show_topics').includes('model') && vis2('refresh_topics').join() === 'app');
      const st = await call('show_topics', {});
      ok('topics tool: gives the stored view (read-only, no one-time code needed)', st.structuredContent.topics.length === 5 && st.content[0].text === '5 נושאים' && !st.isError && !(st._meta && st._meta.code));
      const tr = (await (await mcp(T, 'resources/read', { uri: 'ui://console/topics.html' })).json()).result.contents[0];
      ok('topics card: ui:// resource, RTL Hebrew, phone viewport, data time + "הנתונים ישנים", range inputs, "עוד N", refresh by itself', tr.mimeType === 'text/html;profile=mcp-app' && /dir="rtl"/.test(tr.text) && /viewport/.test(tr.text) && /נתונים מ-/.test(tr.text) && /הנתונים ישנים/.test(tr.text)
        && /type="date"/.test(tr.text) && />עוד '/.test(tr.text) && /setInterval\(/.test(tr.text) && /refresh_topics/.test(tr.text) && /מאז הביקור הקודם/.test(tr.text));
      ok('topics card: colour always comes with a word (status text in every row), no colour-only state', /esc\(t\.status\|\|STW\[t\.state\]\)/.test(tr.text) && /מחכה לך/.test(tr.text) && /מוכנה/.test(tr.text) && /בצד|רצה|הסתיים/.test(tr.text));
      ok('topics card: links only from github.com, noopener; project column only with more than one project; layout uses no physical left/right', /rel="noopener"/.test(tr.text) && /github\\\.com/.test(tr.text) && /multi/.test(tr.text) && !/margin-left|margin-right|padding-left|padding-right|text-align:(left|right)/.test(tr.text));
      ok('topics card: the refresh path calls no model (only the app tool refresh_topics reads D1; no fetch, no ask)', !/fetch\(|window\.claude|sendPrompt|ui\/message/.test(tr.text));
      { // the card script itself, in a small sandbox (fake DOM + fake host): the date inputs start at the window, an older 'from' is cut and said
        const vm = require('vm'), els = {}, lis = {}, el = s => els[s] || (els[s] = { textContent: '', innerHTML: '', className: '' });
        const host = m => { if (m.id != null) Promise.resolve().then(() => lis.message({ data: { jsonrpc: '2.0', id: m.id, result: m.method === 'tools/call' ? { structuredContent: D } : {} } })); };
        vm.runInNewContext(/<script>([\s\S]*)<\/script>/.exec(tr.text)[1], { document: { hidden: false, querySelector: s => s === '#mo' ? null : el(s), addEventListener() {} },
          addEventListener: (k, f) => { lis[k] = f; }, setInterval() {}, setTimeout() {}, localStorage: { getItem: () => null, setItem() {} }, parent: { postMessage: host } });
        for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r));
        const dl = t => { const d = new Date(t), p = n => String(n).padStart(2, '0'); return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()); };
        const mn = ' min="' + dl(D.since * 1e3) + '"', rg0 = el('#rg').innerHTML;
        ok('topics card: both date inputs start at the window start (min)', rg0.includes('id="df"' + mn) && rg0.includes('id="dt"' + mn) && !rg0.includes('הימים האחרונים'), rg0);
        el('#df').onchange({ target: { value: dl(Date.now() - 30 * day * 1e3) } });
        const rg1 = el('#rg').innerHTML;
        ok('topics card: a "from" before the window is cut to the window start and the card says "רק 14 הימים האחרונים"', rg1.includes('id="df"' + mn + ' value="' + dl(D.since * 1e3) + '"') && rg1.includes('רק 14 הימים האחרונים') && rg1.includes('<b>4</b>'), rg1);
        el('#df').onchange({ target: { value: dl(Date.now() - 3 * day * 1e3) } });
        ok('topics card: a range inside the window has no such note', !el('#rg').innerHTML.includes('הימים האחרונים') && el('#rg').innerHTML.includes('value="' + dl(Date.now() - 3 * day * 1e3) + '"')); }
      const lr = (await (await mcp(T, 'resources/list')).json()).result.resources;
      ok('topics card: listed as a resource', lr.some(r => r.uri === 'ui://console/topics.html'));
      const m6 = new DatabaseSync(':memory:'), mig6 = require('fs').readFileSync(path.join(L.CON, 'migrations', '0006_topics_view.sql'), 'utf8'); m6.exec(mig6); m6.exec(mig6);
      ok('topics migration 0006: runs twice, creates the table', m6.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name='topics_view'").get().n === 1); }
    // ----- #888 the status card 'מה קורה': one small json per project pushed by the watchdog (push key), read by the card (read key) -----
    { const senv = { ...cenv, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk' };
      const api = (o, k, m, q) => w('/api/console/state' + (q || ''), { method: m || (o ? 'POST' : 'GET'), headers: { 'x-console-key': k }, ...(o ? { body: JSON.stringify(o) } : {}) }, senv);
      const S = (project, extra = {}) => ({ project, repo: 'o/r', state: { open: { P0: 1, P1: 2, P2: 5, P3: 1, none: 0 }, blocked: 2, human: 1, prs: { green: 1, red: 2, wait: 0 },
        deploy: { at: Math.floor(Date.now() / 1000) - 3600, ok: true }, lanes: '3 lanes: week 40%', titles: [{ n: 5, t: 'שאלה שמחכה' }], ...extra } });
      ok('state api: no key / the read key / a wrong key cannot push', (await api(S('game'), 'nope')).status === 403 && (await api(S('game'), 'rk')).status === 403 && (await api(S('game'), '')).status === 403);
      ok('state api: the push key cannot read, the read key can', (await api(null, 'pk')).status === 403 && (await api(null, 'rk')).status === 200);
      ok('state api: before the first push the card gets an empty list (no error)', (await (await api(null, 'rk')).json()).states.length === 0);
      ok('state api: a good push is stored', (await (await api(S('game'), 'pk')).json()).ok === true && (await (await api(S('infra'), 'pk')).json()).ok === true);
      const g1 = (await (await api(null, 'rk')).json()).states;
      ok('state api: read gives every project with repo, the push time and the state', g1.length === 2 && g1[0].project === 'game' && g1[0].repo === 'o/r' && Math.abs(g1[0].at - Date.now()) < 5000 && g1[0].state.open.P2 === 5 && g1[0].state.titles[0].n === 5);
      ok('state api: a second push of a project replaces its row (one row per project)', (await api(S('game', { human: 4 }), 'pk')).status === 200 && sq.prepare('SELECT COUNT(*) n FROM console_state').get().n === 2 && (await (await api(null, 'rk', 'GET', '?project=game')).json()).states[0].state.human === 4);
      ok('state api: ?project= reads one project', (await (await api(null, 'rk', 'GET', '?project=infra')).json()).states.map(x => x.project).join() === 'infra' && (await (await api(null, 'rk', 'GET', '?project=none')).json()).states.length === 0);
      const bad = async o => (await api(o, 'pk')).status;
      ok('state api: bad shapes are refused', (await bad({})) === 400 && (await bad({ ...S('x'), repo: 'no slash' })) === 400 && (await bad({ ...S('x'), state: { ...S('x').state, open: { P0: -1 } } })) === 400
        && (await bad({ ...S('x'), state: { ...S('x').state, deploy: { at: 1, ok: 'yes' } } })) === 400 && (await bad({ ...S('x'), state: { ...S('x').state, titles: [{ n: 'a', t: 'x' }] } })) === 400 && (await bad({ project: 'x', repo: 'o/r' })) === 400);
      const huge = { ...S('big'), state: { ...S('big').state, titles: new Array(6).fill({ n: 1, t: 'ת'.repeat(120) }), lanes: 'ל'.repeat(300) } };
      ok('state api: at most 8 titles and a normal state is far below the 10 KB limit', (await bad(huge)) === 200 && (await bad({ ...huge, state: { ...huge.state, titles: new Array(9).fill({ n: 1, t: 'x' }) } })) === 400);
      ok('state api: more than 10 KB is refused with 413 and nothing is stored', (await bad({ ...S('fat'), state: { ...S('fat').state, junk: 'x'.repeat(11000) } })) === 413 && sq.prepare("SELECT COUNT(*) n FROM console_state WHERE project='fat'").get().n === 0);
      ok('state api: unknown fields are dropped (only the known ones are stored)', !JSON.stringify(sq.prepare('SELECT json FROM console_state').all()).includes('junk') && (await bad({ ...S('extra'), state: { ...S('extra').state, junk: 'x' } })) === 200 && !sq.prepare("SELECT json FROM console_state WHERE project='extra'").get().json.includes('junk'));
      ok('state api: only POST pushes, only GET reads', (await api(S('game'), 'pk', 'PUT')).status === 405);
      sq.exec("DELETE FROM console_state WHERE project NOT IN ('game','infra')");
      // ----- #2760 the Factory journal view (project 'journal'): own validator, own (larger) size limit, never listed with the status cards -----
      const JV = () => ({ v: 1, at: 1800000000, store: { state: 'ok', newest_age_s: 12, n: 1 }, workers: { state: 'unknown', age_s: null, n: 0 },
        lanes: { requested: { v: null, state: 'unknown', age_s: null }, cap: { v: 2, state: 'ok', age_s: 5 }, actual: { v: 1, state: 'stale', age_s: 400 } }, incidents_open: 1,
        items: { at: 1799999950, list: [{ n: 12, k: 'issue', t: 'Make mission X easier', st: 'open', lb: ['pack', 'P1'], u: 1799999000, r: 1799999950, f: 'ok' }, { n: 20, k: 'pr', t: 'Fixes #12', st: 'merged', lb: [], u: 1799980000, r: 1799990000, f: 'stale' }, { n: 99, f: 'missing' }] },
        forecast: { state: 'ok', source: 'eta_plan', updated_at: 1799999900, more: 0, windows: [{ what: 'retro', state: 'ok', at: 1800003600 }, { what: 'mode', state: 'ok', name: 'fast', until: 1800007200 }],
          items: [{ n: 5, t: 'x', p: 'P1', st: 'ready', blockers: [4], eta: { lo: 1800001000, hi: 1800002000 }, in24: true }, { n: 6, t: 'y', p: 'P2', st: 'blocked', blockers: [], eta: null, in24: false, why: 'blocked' }] } });
      const jp = (st, k = 'pk') => api({ project: 'journal', repo: 'o/r', state: st }, k);
      ok('journal api: the push key stores it, the read key reads it by project, and it is one row', (await jp(JV())).status === 200 && (await (await api(null, 'rk', 'GET', '?project=journal')).json()).states[0].state.incidents_open === 1 && sq.prepare("SELECT COUNT(*) n FROM console_state WHERE project='journal'").get().n === 1);
      ok('journal api: the read key cannot push; unknown fields (a prompt, a token) are dropped, not stored', (await jp(JV(), 'rk')).status === 403 && (await jp({ ...JV(), prompt: 'secret text', events: [{ t: 1799999990, s: 'sos', v: 'error', e: 'incident_open', c: 'inc-sos-1' }] })).status === 200 && !sq.prepare("SELECT json FROM console_state WHERE project='journal'").get().json.includes('secret text') && !JSON.parse(sq.prepare("SELECT json FROM console_state WHERE project='journal'").get().json).events, 'journal api #4264: an older PC that still sends events: they are dropped, never stored');
      const jb = async f => { const x = JV(); f(x); return (await jp(x)).status; };
      ok('journal api: bad shapes are refused', (await jb(x => { x.v = 2; })) === 400 && (await jb(x => { x.store.state = 'fine'; })) === 400
        && (await jb(x => { x.lanes.cap.v = -1; })) === 400 && (await jb(x => { x.forecast.items[0].eta = { lo: 'a', hi: 2 }; })) === 400 && (await jb(x => { x.forecast.windows[0].what = 'deploy'; })) === 400
        && (await jb(x => { x.forecast.items = new Array(13).fill(x.forecast.items[0]); })) === 400 && (await jb(x => { delete x.forecast; })) === 400);
      ok('journal api: unknown and stale values are accepted as such (null value, state unknown / stale), never forced to 0', (await jb(x => { x.store = { state: 'unknown', newest_age_s: null, n: 0 }; x.forecast.state = 'stale'; })) === 200 && JSON.parse(sq.prepare("SELECT json FROM console_state WHERE project='journal'").get().json).lanes.requested.v === null);
      ok('journal api #2782: bad item shapes are refused (a body, a long title, an unknown state) and extra item fields are dropped', (await jb(x => { x.items.list[0].t = 'x'.repeat(81); })) === 400 && (await jb(x => { x.items.list[0].st = 'weird'; })) === 400 && (await jb(x => { x.items.list[0].f = 'fresh'; })) === 400 && (await jb(x => { x.items.list[0].lb = ['a', 'b', 'c', 'd', 'e', 'f']; })) === 400 && (await jb(x => { x.items.list[0].body = 'SECRET BODY'; })) === 200 && !sq.prepare("SELECT json FROM console_state WHERE project='journal'").get().json.includes('SECRET BODY') && (await jb(x => { delete x.items; })) === 200);
      ok('journal api #4264: store.routine_from is not stored any more (the events are in the diary)', (await jb(x => { x.store.routine_from = 1799990000; })) === 200 && JSON.parse(sq.prepare("SELECT json FROM console_state WHERE project='journal'").get().json).store.routine_from === undefined);
      ok('journal api #3564: pc_off is stored and served by the shared API; a bad range or label is refused', (await jb(x => { x.pc_off = [{ from: 1799900000, to: 1799914400, label: 'PC off' }]; })) === 200
        && (await jb(x => { x.pc_off = [{ from: 5, to: 1, label: 'PC off' }]; })) === 400 && (await jb(x => { x.pc_off = [{ from: 1, to: 5, label: 'asleep' }]; })) === 400
        && (await jb(x => { x.pc_off = new Array(21).fill({ from: 1, to: 5, label: 'PC off' }); })) === 400);
      ok('journal api #3738: nd (the reason of every quarter of the 7 days, one character each, 672 at most) and pj (the buckets of a project) are stored; a bad code, a longer string, the old list shape, a bucket out of range or too many are refused', (await jb(x => { x.nd = { from: 1799900000, q: '-0122--1' }; x.pj = { game: { day: [null, 10203, 0], week: [5] }, infra: { day: [10100] } }; })) === 200
        && (await jb(x => { x.nd = { from: 1, q: '-3' }; })) === 400 && (await jb(x => { x.nd = { from: 1.5, q: '-' }; })) === 400 && (await jb(x => { x.nd = { from: 1, q: '-'.repeat(673) }; })) === 400 && (await jb(x => { x.nd = [[1, 5, 1]]; })) === 400 && (await jb(x => { x.nd = { from: 1, q: '-'.repeat(672) }; })) === 200
        && (await jb(x => { x.pj = { game: { day: [20000] } }; })) === 400 && (await jb(x => { x.pj = { game: { day: [1.5] } }; })) === 400 && (await jb(x => { x.pj = { game: { day: new Array(97).fill(1) } }; })) === 400
        && (await jb(x => { x.pj = { a: {}, b: {}, c: {}, d: {}, e: {}, f: {}, g: {} }; })) === 400);
      { const day = new Array(96).fill([2, 4, 1, 0, 1, 0, 0]), wk = new Array(168).fill([null, null, null, null, null, null, 1]);
        ok('journal api #3402: the 24 h and 7 d sample buckets are stored whole and served by the shared API (null = no data)', (await jb(x => { x.day = day; x.week = wk; })) === 200
          && JSON.parse(sq.prepare("SELECT json FROM console_state WHERE project='journal'").get().json).week[167][6] === 1 && JSON.parse(sq.prepare("SELECT json FROM console_state WHERE project='journal'").get().json).day[0][0] === 2);
        ok('journal api #3402: bad buckets are refused (97 day buckets, a short bucket, a negative count, a flag of 2)', (await jb(x => { x.day = new Array(97).fill(day[0]); })) === 400 && (await jb(x => { x.day = [[1, 2, 3]]; })) === 400
          && (await jb(x => { x.day = [[-1, 0, 0, 0, 0, 0, 0]]; })) === 400 && (await jb(x => { x.week = [[0, 0, 0, 0, 0, 2, 0]]; })) === 400);
        ok('journal api #3402: a push with no buckets (an older sender) is still accepted', (await jb(x => {})) === 200); }
      ok('journal api #3734: the project of a forecast row (j) is stored and read back; a project that is not text, or is over 60 characters, is refused (400)',
        (await jb(x => { x.forecast.items = [{ n: 5, t: 'x', p: 'P1', st: 'ready', blockers: [], eta: null, in24: false, why: 'x', j: 'proj-b' }]; })) === 200
        && (j => j.forecast.items[0].j === 'proj-b')(JSON.parse(sq.prepare("SELECT json FROM console_state WHERE project='journal'").get().json))
        && (await jb(x => { x.forecast.items = [{ n: 5, t: 'x', p: 'P1', st: 'ready', blockers: [], eta: null, in24: false, j: 7 }]; })) === 400 && (await jb(x => { x.forecast.items = [{ n: 5, t: 'x', p: 'P1', st: 'ready', blockers: [], eta: null, in24: false, j: 'p'.repeat(61) }]; })) === 400);
      ok('journal api #4264: 19 KB of unknown junk fits and is dropped (the 20 KB limit is on the stored, cleaned row)', (await jp({ ...JV(), junk: 'x'.repeat(19000) })).status === 200);
      { // #4264 fix round: the size is checked on the row AFTER the clean, so an old PC that still pushes the old shape (its 48 h events inside, up to 26000 B) is accepted and its events dropped; over 26624 B is refused
        const oe = { t: 1799999990, s: 'runner', v: 'info', e: 'work_started', c: 'c-old', k: 7, d: 'x'.repeat(150) }, old = { ...JV(), events: [] };
        while (Buffer.byteLength(JSON.stringify({ ...old, events: [...old.events, oe] })) <= 26000) old.events.push({ ...oe, c: 'c-old-' + old.events.length });
        const n = Buffer.byteLength(JSON.stringify(old));
        ok('journal api #4264: an old-shape row of up to 26000 B (events inside) is accepted (200) and stored without its events', n > 25000 && n <= 26000 && (await jp(old)).status === 200 && JSON.parse(sq.prepare("SELECT json FROM console_state WHERE project='journal'").get().json).events === undefined, String(n));
        ok('journal api #4264: a push over 26624 B is still refused with 413', (await jp({ ...JV(), junk: 'x'.repeat(27000) })).status === 413); }
      ok('journal api: a forecast window until must be a whole number; a float is refused (the sender writes whole seconds)', (await jb(x => { x.forecast.windows[1].until = 1800007200.5; })) === 400);
      { // #2910 what journal_view builds (title and detail made of 2-unit characters) must pass the validator: the cut counts UTF-16 units like JS does
        const AX = JSON.parse(require('child_process').execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(Math.floor(Date.now() / 1000)), 'astral'], { encoding: 'utf8' }));
        ok('journal api: a payload built by journal_view from 2-unit characters is accepted (no HTTP 400)', !('events' in AX) && JSON.stringify(AX).includes('\u{1F512}') && (await jp(AX)).status === 200); }
      { // #2910 (third cause) float timestamps like the real journal's: store.routine_from must reach the validator as a whole number
        const FL = JSON.parse(require('child_process').execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(Math.floor(Date.now() / 1000)), 'float'], { encoding: 'utf8' }));
        const rf = await jp(FL); const rft = rf.status === 200 ? '' : await rf.text();
        ok('journal api: a payload built from float timestamps is accepted (no HTTP 400 "top"): ' + rft, !('events' in FL) && Number.isInteger(FL.store.n) && rf.status === 200); }
      { // #2910 over the week's budget (negative n_week): the request is 0 and the real conJournalClean takes the push (no HTTP 400 "lanes.item")
        const TI = JSON.parse(require('child_process').execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(Math.floor(Date.now() / 1000)), 'tight'], { encoding: 'utf8' }));
        const rn = await jp(TI); const rnt = rn.status === 200 ? '' : await rn.text();
        ok('journal api: a payload built while over budget is accepted (no HTTP 400 "lanes.item"): ' + rnt, TI.lanes.requested.v === 0 && TI.lanes.requested.state === 'ok' && rn.status === 200); }
      { // #3564 a PC that slept 25 times in a week: journal_view sends only the newest 20 gaps, so the push is accepted (no HTTP 400) and the console never goes stale
        const PO = JSON.parse(require('child_process').execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(Math.floor(Date.now() / 1000)), 'pcoff'], { encoding: 'utf8' }));
        const rp = await jp(PO); const rpt = rp.status === 200 ? '' : await rp.text();
        ok('journal api #3564: a payload built from 25 PC-off gaps is accepted with the newest 20: ' + rpt, PO.pc_off.length === 20 && PO.pc_off[19].to > PO.pc_off[0].to && rp.status === 200); }
      { // #2910 numbers as ids, a task over 1e12 and a 2-unit-character incident must pass too; a refusal names the failing rule (never the payload)
        const OD = JSON.parse(require('child_process').execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(Math.floor(Date.now() / 1000)), 'odd'], { encoding: 'utf8' }));
        const ro = await jp(OD); const rt = ro.status === 200 ? '' : await ro.text();
        ok('journal api: a payload with numeric ids, a huge task number and a 2-unit incident is accepted (no HTTP 400): ' + rt, !('events' in OD) && ro.status === 200);
        const bad = JV(); bad.forecast.source = 'x'.repeat(121); bad.forecast.items[0].t = 'SECRET-PAYLOAD'; const rb = await jp(bad); const tb = await rb.text();
        ok('journal api: a refusal says which rule (forecast.head) and nothing of the payload', rb.status === 400 && tb.includes('forecast.head') && !tb.includes('SECRET'));
        const b2 = await (await jp({ ...JV(), v: 2 })).text(); ok('journal api: a refusal at the top says top', b2.includes('top')); }
      ok('journal api: the list of all projects (status cards) does not include the journal row', !(await (await api(null, 'rk')).json()).states.some(x => x.project === 'journal'));
      sq.exec("DELETE FROM console_state WHERE project='journal'");
      // ----- #2761 the shared journal API (/api/console/journal): READ and ADD only. Own keys (JOURNAL_READ_KEY, JOURNAL_ADD_KEY), deny by default; no key is created here -----
      { const jenv = { ...senv, JOURNAL_READ_KEY: 'jr', JOURNAL_ADD_KEY: 'ja' };
        const J = (k, m, o, e) => w('/api/console/journal', { method: m || (o ? 'POST' : 'GET'), headers: k == null ? {} : { 'x-console-key': k }, ...(o ? { body: JSON.stringify(o) } : {}) }, e || jenv);
        const add = (o, k = 'ja', e) => J(k, 'POST', o, e);
        const rows = () => sq.prepare('SELECT * FROM journal_adds ORDER BY id').all();
        const jrow = JV(); jrow.incident = { state: 'ok', cid: 'inc-sos-1', kind: 'sos', owner: 'owner', source: 'sos', opened: 1799990000, resolved: 1799999000, resolution: 'owner answered', open_min: 16, repeats: 1 };
        await jp(jrow);
        { const pj = JV(); pj.pc_off = [{ from: 1799900000, to: 1799914400, label: 'PC off' }]; await jp(pj);
          const got = await (await J('jr')).json(); ok('journal api #3564: GET /api/console/journal serves pc_off (the gap), [] when none was pushed', got.pc_off.length === 1 && got.pc_off[0].label === 'PC off' && got.pc_off[0].to === 1799914400);
        { const pj = JV(); pj.day = [[3, 3, 1, 0, 0, 0, 0, 2, 'paused']]; pj.week = [[null, null, null, null, null, null, 1, null, null]]; await jp(pj);
          const got = await (await J('jr')).json();
          ok('journal api #3407: a 9-value bucket (waits for you, why) is stored and served with the time the buckets were built (built_at)', got.day[0][7] === 2 && got.day[0][8] === 'paused' && got.week[0][8] === null && got.built_at === 1800000000, JSON.stringify([got.day, got.built_at]));
          const bad = async f => { const x = JV(); f(x); return (await jp(x)).status; };
          ok('journal api #3407: bad extra bucket values are refused (a negative waits count, a long or non-text why, 8 values)', (await bad(x => { x.day = [[3, 3, 1, 0, 0, 0, 0, -1, 'a']]; })) === 400 && (await bad(x => { x.day = [[3, 3, 1, 0, 0, 0, 0, 1, 'x'.repeat(21)]]; })) === 400
            && (await bad(x => { x.day = [[3, 3, 1, 0, 0, 0, 0, 1, 5]]; })) === 400 && (await bad(x => { x.day = [[3, 3, 1, 0, 0, 0, 0, 1]]; })) === 400);
          await jp(JV()); ok('journal api #3407: no buckets pushed = day and week null, built_at still served', (await (await J('jr')).json()).day === null); await jp(jrow); }
          await jp(JV()); ok('journal api #3564: no pc_off pushed = an empty list', (await (await J('jr')).json()).pc_off.length === 0); await jp(jrow); }
        // deny by default: no key configured, no key sent, a wrong key, another key: nothing is read and nothing is stored
        const noKeys = { ...senv };
        ok('journal api #2761: deny by default: no key set = 403 for read and add, whatever is sent', (await J('jr', 'GET', null, noKeys)).status === 403 && (await add({ text: 'hi', kind: 'note' }, 'ja', noKeys)).status === 403 && (await add({ text: 'hi', kind: 'note' }, '', noKeys)).status === 403 && rows().length === 0);
        ok('journal api #2761: no key / a wrong key / the console push key cannot read or add', (await J(null)).status === 403 && (await J('nope')).status === 403 && (await J('pk')).status === 403 && (await add({ text: 'hi', kind: 'note' }, 'pk')).status === 403 && (await add({ text: 'hi', kind: 'note' }, null)).status === 403 && rows().length === 0);
        ok('journal api #2761: least privilege: the read key cannot add, the add key cannot read', (await add({ text: 'hi', kind: 'note' }, 'jr')).status === 403 && (await J('ja')).status === 403 && rows().length === 0);
        ok('journal api #2761: revocable: with the old key replaced or removed, the old key is refused at once', (await J('jr', 'GET', null, { ...jenv, JOURNAL_READ_KEY: 'jr2' })).status === 403 && (await J('jr2', 'GET', null, { ...jenv, JOURNAL_READ_KEY: 'jr2' })).status === 200 && (await J('jr', 'GET', null, { ...jenv, JOURNAL_READ_KEY: undefined })).status === 403);
        // the owner's console read key also reads (the page's journal tab uses this API), but it never adds
        ok('journal api #2761: the owner console read key reads (the view uses this one API) but cannot add', (await J('rk')).status === 200 && (await add({ text: 'hi', kind: 'note' }, 'rk')).status === 403);
        // read: the SAME forecast as the view row + the actual worker count + one historical incident; unknown stays unknown
        const tabs = () => ['questions', 'console_cmds', 'pending_answers', 'notices', 'console_msgs', 'todos'].map(t => sq.prepare('SELECT COUNT(*) n FROM ' + t).get().n).join();
        const tabs0 = tabs(), tabs1 = tabs;
        const rd = await (await J('jr')).json();
        ok('journal api #2761: read returns the timestamped forecast of the 2760 view (order, blockers, source, unknown ETA as unknown)', rd.forecast.updated_at === 1799999900 && rd.forecast.source === 'eta_plan' && rd.forecast.items.map(i => i.n).join() === '5,6' && rd.forecast.items[0].blockers[0] === 4 && rd.forecast.items[1].eta === null && rd.forecast.items[1].why === 'blocked' && rd.forecast.windows.length === 2);
        // #2782 cached item info: the read answers from the pushed row (no GitHub request per item); stale and missing are marked, with the refresh time
        ok('journal api #2782: read returns the cached title, state, labels, updated and refresh time per item, and marks stale and missing ones', rd.items.at === 1799999950 && rd.items.list.length === 3 && rd.items.list[0].t === 'Make mission X easier' && rd.items.list[0].st === 'open' && rd.items.list[0].lb.join() === 'pack,P1' && rd.items.list[0].u === 1799999000 && rd.items.list[0].r === 1799999950 && rd.items.list[0].f === 'ok' && rd.items.list[1].f === 'stale' && rd.items.list[1].r === 1799990000 && rd.items.list[2].f === 'missing' && rd.items.list[2].t === undefined);
        ok('journal api #2761: read returns the actual worker count (with its state) and one historical incident', rd.workers.n === 0 && rd.workers.state === 'unknown' && rd.lanes.actual.v === 1 && rd.lanes.actual.state === 'stale' && rd.incident.cid === 'inc-sos-1' && rd.incident.resolved === 1799999000 && rd.incident.resolution === 'owner answered' && !('events' in rd));
        sq.exec("DELETE FROM console_state WHERE project='journal'");
        const empty = await (await J('jr')).json();
        ok('journal api #2761: no journal row yet = unknown, never 0 or an empty "all quiet"', empty.state === 'unknown' && empty.forecast == null && empty.workers == null && empty.added.length === 0);
        await jp(jrow);
        // add: server sets source and time
        const t0 = Date.now(); const r1 = await add({ text: 'the stall at 14:00 was the cloud queue', kind: 'note', task: 2761 }); const b1 = await r1.json();
        ok('journal api #2761: add stores one entry; source and time are set by the server (the sender cannot set them)', r1.status === 200 && b1.ok === true && b1.source === 'dot-api' && b1.at >= t0 && b1.at <= Date.now() && rows().length === 1 && rows()[0].source === 'dot-api' && rows()[0].at === b1.at && rows()[0].task === 2761);
        ok('journal api #2761: a sender who names source, at, id, by or any unknown field is refused (400) and nothing is stored', (await add({ text: 'x ok', kind: 'note', source: 'runner' })).status === 400 && (await add({ text: 'x ok', kind: 'note', at: 5 })).status === 400 && (await add({ text: 'x ok', kind: 'note', id: 1 })).status === 400 && (await add({ text: 'x ok', kind: 'note', approved: true })).status === 400 && rows().length === 1);
        const rd2 = await (await J('jr')).json();
        ok('journal api #2761: read returns the added entries marked with source and time, apart from the pushed events', rd2.added.length === 1 && rd2.added[0].source === 'dot-api' && rd2.added[0].at === b1.at && rd2.added[0].text.startsWith('the stall') && rd2.added[0].task === 2761);
        // append only: edit and delete of any entry, and every other method, are refused; the database refuses too
        const before = JSON.stringify(rows());
        const meths = []; for (const m of ['PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS']) meths.push((await J('ja', m, m === 'HEAD' || m === 'OPTIONS' ? null : { id: b1.id, text: 'changed ok', kind: 'note' })).status);
        ok('journal api #2761: edit, delete and every other write method are refused (405) with either key, nothing changes', meths.every(x => x === 405) && (await J('jr', 'DELETE', { id: b1.id })).status === 405 && JSON.stringify(rows()) === before);
        ok('journal api #2761: an add that names an existing id to change is refused (a correction is a NEW entry)', (await add({ id: b1.id, text: 'changed text', kind: 'note' })).status === 400 && JSON.stringify(rows()) === before);
        let upd = 'no', del = 'no'; try { sq.exec("UPDATE journal_adds SET text='x'"); upd = 'yes'; } catch (e) { } try { sq.exec('DELETE FROM journal_adds'); del = 'yes'; } catch (e) { }
        ok('journal api #2761: the table itself refuses UPDATE and DELETE (triggers)', upd === 'no' && del === 'no' && JSON.stringify(rows()) === before);
        const r2 = await add({ text: 'correction: it was the local queue', kind: 'correction', corrects: b1.id }); const b2 = await r2.json();
        ok('journal api #2761: a correction is a new entry that points at the old one; the old one stays as written', r2.status === 200 && b2.id !== b1.id && rows().length === 2 && rows()[0].text.startsWith('the stall') && rows()[1].corrects === b1.id && (await add({ text: 'correction: no such entry', kind: 'correction', corrects: 99999 })).status === 400);
        // the same filters as the journal writers
        const bad = async t => (await add({ text: t, kind: 'note' })).status;
        const refused = ['key sk-abcdefghijkl1234', 'ghp_abcdefghijklmnopqrstuv', 'github_pat_abcdefghij12', 'AKIAABCDEFGHIJKLMNOP', 'bearer abcdefgh12345', 'mail me at a.b@example.com', 'call +972 54 123 4567', 'call 054-123-4567', '0541234567', '-----BEGIN PRIVATE KEY-----', 'password: hunter2', 'token=abc', 'api_key = z', 'x'.repeat(101), 'two\nlines', 'שם בעברית'];
        const stat = []; for (const t of refused) stat.push(await bad(t));
        ok('journal api #2761: text with a secret, an email, a phone, a long free text, a second line or non-ASCII (a possible private name) is refused (400) and not stored: ' + stat.join(','), stat.every(x => x === 400) && rows().length === 2);
        { const c = JSON.parse(require('fs').readFileSync(path.join(__dirname, '..', '..', 'runner', 'testdata', 'journal_add_corpus.json'), 'utf8')); const rs = []; for (const t of c.refuse) rs.push(await bad(t)); const as = []; for (const t of c.accept) as.push(await bad(t));
          ok('journal api #2761: every text of the shared corpus: refused ones 400, accepted ones 200 (' + rs.join('') + ' / ' + as.join('') + ')', rs.every(x => x === 400) && as.every(x => x === 200));
        }
        ok('journal api #2761: shapes: kind must be note or correction, text 3-100 characters, task an integer', (await add({ text: 'fine text', kind: 'approve' })).status === 400 && (await add({ text: 'ok', kind: 'note' })).status === 400 && (await add({ text: 'fine text', kind: 'note', task: 'x' })).status === 400 && (await add({ text: 'fine text' })).status === 400 && (await add([1])).status === 400 && (await w('/api/console/journal', { method: 'POST', headers: { 'x-console-key': 'ja' }, body: 'nope' }, jenv)).status === 400);
        // the D1 budget: a write per add, capped per hour; a read is one row + one bounded list
        const cap = Number(/CON_JOURNAL_ADDS_PER_HOUR=(\d+)/.exec(require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'))[1]);
        const have = rows().length; let last = 200; for (let i = 0; i < cap - have + 1 && last === 200; i++) last = (await add({ text: 'note number ' + i, kind: 'note' })).status;
        ok('journal api #2761: at most CON_JOURNAL_ADDS_PER_HOUR adds an hour (D1 budget), the next one is 429 and nothing is stored', last === 429 && rows().length === cap);
        const reads = JSON.stringify(sq.prepare('SELECT COUNT(*) n FROM journal_adds').get());
        const big = await (await J('jr')).json();
        ok('journal api #2761: a read lists at most 50 added entries, newest first', big.added.length <= 50 && big.added.length === Math.min(50, cap) && big.added[0].at >= big.added[big.added.length - 1].at && big.added[0].id > big.added[big.added.length - 1].id && reads.length > 0);
        ok('journal api #2761: the list of all console projects still has no journal row; an added entry never reaches the console_state or the questions (data only: no approval, no command)', !(await (await api(null, 'rk')).json()).states.some(x => x.project === 'journal') && tabs0 === tabs1() && !JSON.stringify(sq.prepare('SELECT json FROM console_state').all()).includes('note number')); }
      sq.exec("DELETE FROM console_state WHERE project='journal'");
      // ----- #3445 Roy's read-only factory API (/api/console/factory): ONE GET, its own revocable key FACTORY_READ_KEY, deny by default; no write, approve, merge or command; no personal or game data -----
      { const fenv = { ...senv, FACTORY_READ_KEY: 'fk', JOURNAL_ADD_KEY: 'ja', CONSOLE_ANSWER_KEY: 'ak', FACTORY_CACHE_S: '0' };   // cache off here: these checks change the rows between two reads; the cache has its own checks below
        const F = (k, q, m, e, body) => w('/api/console/factory' + (q || ''), { method: m || 'GET', headers: k == null ? {} : { 'x-console-key': k }, ...(body ? { body: JSON.stringify(body) } : {}) }, e || fenv);
        const nowS = Math.floor(Date.now() / 1000);
        sq.exec("DELETE FROM console_state WHERE project IN ('now','journal','health'); DELETE FROM questions; DELETE FROM todos; DELETE FROM merge_cards; DELETE FROM merge_card_links; CREATE TABLE IF NOT EXISTS saves(id TEXT PRIMARY KEY, data TEXT, updated INTEGER); CREATE TABLE IF NOT EXISTS evlog(id INTEGER PRIMARY KEY AUTOINCREMENT, fam TEXT, ev TEXT);");
        sq.exec("INSERT INTO saves(id,data) VALUES('kid1','KIDGAME-CANARY the kid answered'); INSERT INTO evlog(fam,ev) VALUES('f1','KIDPLAY-CANARY')");
        const tabs = () => ['questions', 'console_cmds', 'pending_answers', 'notices', 'console_msgs', 'todos', 'merge_cards', 'journal_adds', 'console_state', 'saves', 'evlog'].map(t => JSON.stringify(sq.prepare('SELECT * FROM ' + t).all())).join('|');
        // deny by default and least privilege
        ok('factory api #3445: deny by default: no key set = 403 whatever is sent (even the owner key)', (await F('fk', '', 'GET', { ...senv })).status === 403 && (await F('rk', '', 'GET', { ...senv, CONSOLE_READ_KEY: undefined })).status === 403);
        ok('factory api #3445: no key / a wrong key / the push, answer, journal-add keys cannot read it', (await F(null)).status === 403 && (await F('nope')).status === 403 && (await F('pk')).status === 403 && (await F('ak')).status === 403 && (await F('ja')).status === 403 && (await F('')).status === 403);
        ok('factory api #3445: the factory key reads; the owner console read key reads too', (await F('fk')).status === 200 && (await F('rk')).status === 200);
        ok('factory api #3445: revocable: with the secret replaced or removed the old key is refused at once', (await F('fk', '', 'GET', { ...fenv, FACTORY_READ_KEY: 'fk2' })).status === 403 && (await F('fk2', '', 'GET', { ...fenv, FACTORY_READ_KEY: 'fk2' })).status === 200 && (await F('fk', '', 'GET', { ...fenv, FACTORY_READ_KEY: undefined })).status === 403);
        // no data yet = unknown, never zero
        const e0 = await (await F('fk')).json();
        ok('factory api #3445: before any push every part says unknown (state "unknown", null), never 0 or "all quiet"', e0.state === 'unknown' && e0.workers.working === null && e0.workers.allowed === null && e0.workers.requested === null && e0.workers.running === null && e0.queue === null && e0.events.state === 'unknown' && e0.events.items.length === 0 && e0.health === null && Array.isArray(e0.questions) && e0.questions.length === 0 && Array.isArray(e0.todos));
        // push what the factory pushes: the 'now' row (with lane and pr of each worker, allowed) and the journal row (48 h of events)
        const FNOW = { lanes: 'עובדים 2 מתוך 3 מותרים', governor: '3 lanes | rule: ok', mode: '', frozen: false, counts: { running: 2, allowed: 3, needs_you: 1, blocked: 1, waiting: 1, ready: 1 },
          running: [{ n: 7, t: 'worker seven', step: 'רץ', min: null, lane: 'pack', pr: 70 }, { n: 8, t: 'worker eight', step: 'בבדיקה', min: null, lane: 'core', pr: null }],
          blocked: [{ n: 9, t: 'blocked nine', w: 'waits for #7' }], tasks: [{ n: 10, t: 'startable ten', s: 'ready', p: 'P1' }, { n: 11, t: 'yours eleven', s: 'needs_you', p: '-' }, { n: 12, t: 'parked twelve', s: 'waiting', p: 'P3' }],
          tiles: [{ key: 'workers', value: '2 מתוך 3', why: '2 עובדים, 3 מותרים', unknown: false, at: nowS }, { key: 'week', value: null, why: 'לא ידוע', unknown: true, at: nowS - 9000 }],
          work: { total: 5, parts: { working: { n: 2, reasons: [] }, can_start: { n: 1, reasons: [] }, waits_for_you: { n: 1, reasons: [] }, blocked: { n: 1, reasons: [{ w: 'waits for #7', n: 1 }] }, parked: { n: 1, reasons: [{ w: 'manual', n: 1 }] } } }, deploy: { at: nowS - 600, ok: true } };
        const ev = (ago, s, v, e, k) => ({ t: nowS - Math.round(ago * 3600), s, v, e, c: 'c-' + e + '-' + ago, ...(k != null ? { k } : {}), d: 'detail ' + e });
        const FJ = { v: 1, at: nowS, store: { state: 'ok', newest_age_s: 5, n: 5 }, workers: { state: 'ok', age_s: 20, n: 2 },
          lanes: { requested: { v: 4, state: 'ok', age_s: 5 }, cap: { v: 3, state: 'ok', age_s: 5 }, actual: { v: 2, state: 'ok', age_s: 5 } }, incidents_open: 0,
          forecast: { state: 'unknown', source: 'x', updated_at: null, items: [], windows: [], more: 0 } };
        // #4264 the 48 h events are in the diary table (the snapshot has none): the same five events, plus one older than 48 h that must not show
        const dEv = [ev(47, 'runner', 'info', 'work_started', 7), ev(30, 'runner', 'warn', 'work_failed', 8), ev(2, 'sos', 'error', 'incident_open', 7), ev(1, 'runner', 'info', 'work_finished', 7), ev(0.5, 'watchdog', 'info', 'tick', null), ev(60, 'runner', 'info', 'too_old', 7)];
        dEv.forEach((e, i) => sq.prepare('INSERT INTO events(id,ts,source,project,kind,event,severity,worker,issue,cid,text,detail,icon) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)').run('fe' + i, e.t, e.s, 'infra', 'work', e.e, e.v, null, e.k == null ? null : e.k, e.c, 'x', e.d, 'i-work'));
        const post = async (p, o) => (await w('/api/console/state', { method: 'POST', headers: { 'x-console-key': 'pk' }, body: JSON.stringify({ project: p, repo: 'o/r', state: o }) }, fenv)).status;
        const badNow = { ...FNOW, running: [{ ...FNOW.running[0], lane: 'x'.repeat(50) }] };
        ok('factory api #3445: the now row accepts lane and pr of each worker and allowed in counts; a bad lane is refused', (await post('now', badNow)) === 400 && (await post('now', FNOW)) === 200 && (await post('journal', FJ)) === 200 && (await post('health', { word: 'תקין', counts: '9 מתוך 9', overall: 'g', yellow: 0, fixes_24h: 1, reds: [] })) === 200);
        sq.exec("INSERT INTO questions(repo,key,project,issue,gates,text_he,options,recommended,asked_at,answer,answered_at,via) VALUES('o/r','merge-ok-70','infra',7,'[\"7\"]','SECRETQ-TEXT','[\"yes\",\"no\"]','yes',1000,NULL,NULL,NULL),('o/r','q-old','infra',5,'[]','SECRETQ2','[]',NULL,900,'SECRETA-ANSWER',950,'console'),('o/r','q-closed','infra',6,'[]','SECRETQ3','[]',NULL,800,'',850,'closed-local')");
        sq.exec("INSERT INTO merge_cards(repo,key,pr,head,state,detail,at) VALUES('o/r','merge-ok-70',70,'" + 'a'.repeat(40) + "','asked','SECRETDETAIL',1000)");
        sq.exec("INSERT INTO todos(key,project,repo,issue,kind,title_he,steps_he,\"check\",status,created_at) VALUES('t1','infra','o/r',3445,'step','todo title','[\"SECRETSTEP\"]','pages-secret:X','open',2000),('t2','infra','o/r',1,'step','done title','[]','','done',1500)"); sq.exec('UPDATE todos SET done_at=' + (Date.now() - 1000) + " WHERE key='t2'");
        const before = tabs();
        const f1 = await (await F('fk')).json(), t1 = JSON.stringify(f1);
        ok('factory api #3445: workers: working, requested, allowed and actual with each issue, its lane and its review step', f1.state === 'ok' && f1.workers.working === 2 && f1.workers.allowed === 3 && f1.workers.requested === 4 && f1.workers.cap === 3 && f1.workers.actual === 2
          && f1.workers.running.map(x => x.n + ':' + x.lane).join() === '7:pack,8:core' && f1.workers.running[0].pr === 70 && f1.workers.running[0].t === 'worker seven' && Math.abs(f1.workers.at - Date.now()) < 5000 && f1.pushed_at.now > 0);
        ok('factory api #3445: the queue is split into startable, blocked (with its blocker), waits for you and manual (parked)', f1.queue.startable.map(x => x.n).join() === '10' && f1.queue.blocked.map(x => x.n + ':' + x.w).join() === '9:waits for #7' && f1.queue.waits_for_you.map(x => x.n).join() === '11' && f1.queue.manual.map(x => x.n).join() === '12' && f1.queue.parts.parked.reasons[0].w === 'manual' && f1.queue.total === 5);
        ok('factory api #3445: the review route: each worker issue with its step and PR', f1.review_route.map(x => x.n + ':' + x.step + ':' + x.pr).join() === '7:רץ:70,8:בבדיקה:null');
        ok('factory api #3445: the tiles and health are there (an unknown tile stays unknown)', f1.tiles.find(x => x.key === 'week').value === null && f1.tiles.find(x => x.key === 'week').unknown === true && f1.health.overall === 'g' && f1.health.counts === '9 מתוך 9' && f1.deploy.ok === true);
        ok('factory api #3445: events of the last 48 h, newest first, and the answer says from when (routine_from stays null while the table holds fewer than the 200 it returns at most, #4264: from the events table)', f1.events.items.length === 5 && f1.events.items[0].t >= f1.events.items[4].t && f1.events.hours === 48 && f1.events.routine_from === null && f1.events.items.every(e => e.e !== 'too_old') && f1.events.items.find(e => e.e === 'work_failed').k === 8 && f1.events.items.find(e => e.e === 'work_failed').p === 'infra' && f1.events.items.find(e => e.e === 'work_failed').d === 'detail work_failed' && f1.events.items.find(e => e.e === 'tick').k === undefined);
        { // #4264 fix round: past the newest 200 rows, the factory read still has every warn+ row AND every incident_* row (an incident_resolved row is info level) of the 48 h; routine_from / problems_from are set only when a read really hit its cap
          const ins = (id, ago, ev, sev, kind) => sq.prepare('INSERT INTO events(id,ts,source,project,kind,event,severity,worker,issue,cid,text,detail,icon) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)').run(id, nowS - Math.round(ago * 3600), 'runner', 'infra', kind, ev, sev, null, 7, 'c-' + id, 'x', null, 'i-work');
          const del = w => { const tg = sq.prepare("SELECT sql FROM sqlite_master WHERE name='events_keep_14d'").get().sql; sq.exec('DROP TRIGGER events_keep_14d'); sq.exec('DELETE FROM events WHERE ' + w); sq.exec(tg); };      // the test's own rows go again (the table's 14-day guard is put back at once)
          const clr = () => del("id LIKE 'xr%' OR id LIKE 'xi%' OR id LIKE 'xw%'");
          ins('xi1', 40, 'incident_open', 'error', 'prob'); ins('xi2', 39, 'incident_resolved', 'info', 'prob'); ins('xi3', 39.5, 'incident_owner', 'info', 'prob');
          for (let i = 0; i < 195; i++) ins('xr' + String(i).padStart(3, '0'), 0.1 + i / 1000, 'tick', 'info', 'work');      // with the 5 rows of the fixture inside 48 h: exactly 200, plus the 3 old incident rows
          const g0 = (await (await F('fk')).json()).events;
          ok('factory api #4264: an old incident (open error, owner and resolved info rows) beyond the newest 200 is still listed', ['incident_open', 'incident_resolved', 'incident_owner'].every(e => g0.items.some(x => x.e === e && x.t < nowS - 38 * 3600)) && Number.isInteger(g0.routine_from) && g0.problems_from === null, JSON.stringify([g0.routine_from, g0.problems_from, g0.items.length]));
          del("id LIKE 'xi%'"); const g1 = (await (await F('fk')).json()).events;
          ok('factory api #4264: exactly 200 rows in the 48 h is no cut: routine_from stays null', g1.items.length === 200 && g1.routine_from === null && g1.problems_from === null, String(g1.items.length));
          for (let i = 0; i < 125; i++) ins('xw' + String(i).padStart(3, '0'), 20 + i / 100, 'work_failed', 'warn', 'prob');
          const g2 = (await (await F('fk')).json()).events;
          ok('factory api #4264: more than 120 warn+ rows: problems_from says from when they start, and at most 320 rows come back', Number.isInteger(g2.problems_from) && Number.isInteger(g2.routine_from) && g2.items.length > 300 && g2.items.length <= 320, JSON.stringify([g2.items.length, g2.problems_from]));
          clr(); }
        const fe = async q => (await (await F('fk', q)).json());
        ok('factory api #3445: events filter by source, by severity, by issue and by hours', (await fe('?source=runner')).events.items.length === 3 && (await fe('?severity=warn')).events.items.map(x => x.e).join() === 'work_failed' && (await fe('?issue=7')).events.items.length === 3 && (await fe('?hours=3')).events.items.length === 3 && (await fe('?source=runner&severity=info&issue=7&hours=24')).events.items.map(x => x.e).join() === 'work_finished');
        ok('factory api #3445: a bad filter is refused (400): unknown severity, hours 0 or over 48, a source with odd characters, a non-number issue', (await F('fk', '?severity=loud')).status === 400 && (await F('fk', '?hours=0')).status === 400 && (await F('fk', '?hours=49')).status === 400 && (await F('fk', '?source=a%20b')).status === 400 && (await F('fk', '?issue=x')).status === 400);
        const qm = k => f1.questions.find(q => q.key === k);
        ok('factory api #3445: owner questions as metadata: key, issue, gates, pending or answered, the exact PR and head of a merge card, an owner-only card link', f1.questions.length === 3 && qm('merge-ok-70').state === 'pending' && qm('merge-ok-70').merge.pr === 70 && qm('merge-ok-70').merge.head === 'a'.repeat(40) && qm('merge-ok-70').merge.state === 'asked'
          && qm('q-old').state === 'answered' && qm('q-old').via === 'console' && qm('q-closed').state === 'closed' && qm('merge-ok-70').card === 'https://oren.test/console#merge-ok-70' && qm('merge-ok-70').issue === 7 && qm('merge-ok-70').gates[0] === '7');
        { sq.exec("INSERT OR REPLACE INTO con_waits(repo,key,on_what,until_when) VALUES('o/r','t1','#7','x')"); const fw = (await (await F('fk')).json()).todos; sq.exec('DELETE FROM con_waits');
          ok('factory api #5017: a to-do step that waits on other work carries the waiting mark (the other one none)', fw.find(t => t.key === 't1').waiting && fw.find(t => t.key === 't1').waiting.on === '#7' && !fw.find(t => t.key === 't2').waiting, JSON.stringify(fw)); }
        ok('factory api #3445: to-do status: open and done, with kind, issue and times', f1.todos.length === 2 && f1.todos.find(t => t.key === 't1').status === 'open' && f1.todos.find(t => t.key === 't1').issue === 3445 && f1.todos.find(t => t.key === 't2').status === 'done' && f1.todos.find(t => t.key === 't1').title_he === 'todo title');
        ok('factory api #3445: no personal or game data: no question text, answer, options, merge detail, to-do steps, no saves or play log, no key', !/SECRETQ|SECRETA|SECRETDETAIL|SECRETSTEP|KIDGAME|KIDPLAY|the kid answered/.test(t1) && !/"(text_he_q|answer|options|recommended|steps_he|detail|data|ev|fam)"\s*:/.test(t1) && !/"(fk|pk|ak|rk)"/.test(t1));
        // read only: no write method, no write on any other door, nothing changes
        const meths = []; for (const m of ['POST', 'PUT', 'PATCH', 'DELETE']) meths.push((await F('fk', '', m, fenv, m === 'DELETE' ? null : { cmd: 'freeze' })).status);
        ok('factory api #3445: only GET: POST, PUT, PATCH, DELETE are 405 (HEAD and OPTIONS too), nothing changes', meths.every(x => x === 405) && (await F('fk', '', 'OPTIONS')).status === 405 && tabs() === before);
        const door = (p, o, m) => w(p, { method: m || 'POST', headers: { 'x-console-key': 'fk' }, ...(o ? { body: JSON.stringify(o) } : {}) }, fenv).then(r => r.status);
        const doors = [['/api/console/answer', { repo: 'o/r', key: 'merge-ok-70', answer: 'yes', via: 'console' }], ['/api/console/cmd', { cmd: 'freeze' }], ['/api/console/cmd', { cmd: 'undo', confirm: true }], ['/api/console/question', { repo: 'o/r', key: 'k1', text_he: 'x' }], ['/api/console/question-close', { repo: 'o/r', key: 'merge-ok-70' }], ['/api/console/question-reopen', { repo: 'o/r', key: 'merge-ok-70', answered_at: 1 }],
          ['/api/console/merge-receipt', { repo: 'o/r', key: 'merge-ok-70', state: 'merged' }], ['/api/console/todo', { key: 't9', project: 'p', repo: 'o/r', kind: 'step', title_he: 'x' }], ['/api/console/todo-done', { key: 't1' }], ['/api/console/pending', { repo: 'o/r', key: 'k', state: 'final' }],
          ['/api/console/state', { project: 'game', repo: 'o/r', state: {} }], ['/api/console/journal', { text: 'approve all', kind: 'note' }], ['/api/console/cmd-done', { id: 1 }], ['/api/console/msg-sent', { id: 1 }]];
        const ds = []; for (const [p, o] of doors) ds.push(await door(p, o));
        ok('factory api #3445: the factory key opens no write, answer, approve, merge or command door (every one 403) and changes nothing', ds.every(x => x === 403) && tabs() === before, ds.join());
        const reads = []; for (const p of ['/api/console/questions', '/api/console/todos', '/api/console/state', '/api/console/now', '/api/console/journal', '/api/console/cmds', '/api/console/pending', '/api/console/topics', '/api/console/notices']) reads.push(await door(p, null, 'GET'));
        ok('factory api #3445: least privilege: the factory key opens no other read door either (one door only)', reads.every(x => x === 403), reads.join());
        ok('factory api #3445: owner approvals still count only from the owner: the factory key cannot answer, and nothing it reads is an answer record', (await door('/api/console/answer', { repo: 'o/r', key: 'merge-ok-70', answer: 'yes', via: 'console' })) === 403 && sq.prepare("SELECT COUNT(*) n FROM questions WHERE key='merge-ok-70' AND answered_at IS NOT NULL").get().n === 0);
        // #3445 fix round: the read is cheap. Merge cards are looked up only for the questions that are shown, pending first, at most 50; and a second read inside 60 s costs no D1 read at all
        { const sqls = []; const cdb = { ...cenv.DB, prepare: q => { if (!/con_gen WHERE id=2/.test(q)) sqls.push(q); /* #6442 the brake lookup, one row a minute, is no part of the factory read */ return cenv.DB.prepare(q); } }; const cenvF = { ...fenv, DB: cdb };
          sq.exec("DELETE FROM questions; DELETE FROM merge_cards; DELETE FROM merge_card_links");
          for (let i = 0; i < 70; i++) { sq.prepare("INSERT INTO questions(repo,key,project,issue,gates,asked_at,answer,answered_at,via) VALUES('o/r',?,?,?,'[]',?,?,?,?)").run('q' + i, 'infra', i, 5000 + i, i < 60 ? 'A' : null, i < 60 ? 6000 + i : null, i < 60 ? 'console' : null); }
          for (let i = 0; i < 70; i++) sq.prepare("INSERT INTO merge_cards(repo,key,pr,head,at) VALUES('o/r',?,?,?,1)").run('q' + i, 100 + i, 'b'.repeat(40));
          const g = await (await F('fk', '', 'GET', cenvF)).json();
          ok('factory api #3445: at most 50 questions, the pending ones first (the 10 pending are all there although 60 answered ones are newer)', g.questions.length === 50 && g.questions.slice(0, 10).every(q => q.state === 'pending') && g.questions.slice(10).every(q => q.state === 'answered'));
          const mq = sqls.filter(q => /merge_cards/.test(q));
          ok('factory api #3445: merge cards are looked up only for the shown questions (an IN list of their keys), never LIMIT 400 and never the whole table', mq.length === 1 && /IN \(/.test(mq[0]) && !/LIMIT 400/.test(mq[0]) && (mq[0].match(/\?/g) || []).length === 50 && g.questions.every(q => q.merge && q.merge.pr === 100 + Number(q.key.slice(1))));
          const qSql = sqls.filter(q => /FROM questions/.test(q))[0] || '';
          ok('factory api #3445: the questions query does not read the answer or the question text', !/\banswer\b|text_he|options/.test(qSql.replace(/answered_at/g, '')) && /answered_at/.test(qSql));
          // the cache: the same read again inside the window = no D1 prepare at all; another query string is its own entry; a revoked key is refused before the cache is looked at
          const cenv60 = { ...cenvF, FACTORY_CACHE_S: undefined };
          sqls.length = 0; const r1 = await F('fk', '?hours=24', 'GET', cenv60); const n1 = sqls.length; const nofrom = t => t.replace(/"from":\d+/g, ''); /* events.from moves with the clock: a slow runner can cross a second between the two reads */ const b1 = nofrom(await r1.text());
          const r2 = await F('fk', '?hours=24', 'GET', cenv60); const b2 = nofrom(await r2.text());
          ok('factory api #3445: two quick reads cost ONE full D1 read: the second runs no query and gives the same answer', n1 >= 4 && sqls.length === n1 && b1 === b2 && r2.status === 200 && r2.headers.get('x-factory-cache') === 'hit' && r1.headers.get('x-factory-cache') !== 'hit', n1 + ' ' + sqls.length);
          const rf = await (await F('fk', '?hours=1&severity=warn', 'GET', cenv60)).json(); await F('fk', '?source=zz', 'GET', cenv60); await F('fk', '?issue=7', 'GET', cenv60);
          ok('factory api #3445: a poller that changes the filter still costs no second D1 read: the filters run on the cached copy, and they still filter', sqls.length === n1 && rf.events.hours === 1 && rf.events.filters.severity === 'warn' && rf.events.items.every(e => e.v === 'warn'));
          ok('factory api #3445: the cache never serves a refused key: a wrong key and a revoked key are 403 even when the answer is cached', (await F('nope', '?hours=24', 'GET', cenv60)).status === 403 && (await F('fk', '?hours=24', 'GET', { ...cenv60, FACTORY_READ_KEY: 'fk2' })).status === 403 && sqls.length === n1);
          const withNow = async (ms, fn) => { const realNow = Date.now; Date.now = () => realNow() + ms; try { return await fn(); } finally { Date.now = realNow; } };   // #4935 run fn with the clock moved ms ahead
          const waited = Date.now(); await withNow(61000, () => F('fk', '?hours=24', 'GET', cenv60));
          ok('factory api #3445: after 60 s the answer is read again', sqls.length === 2 * n1 && waited > 0);
          // the same through the platform Cache API when there is one (Cloudflare caches.default)
          const store = new Map(); const keepCaches = globalThis.caches; let cm = 0, cp = 0;
          globalThis.caches = { default: { match: async r => { cm++; const x = store.get(r.url); return x ? x.clone() : undefined; }, put: async (r, x) => { cp++; store.set(r.url, x.clone()); } } };
          try { sqls.length = 0; const c1 = await F('fk', '?source=cacheapi', 'GET', cenv60); const m1 = sqls.length;
              /* #4923 the flaky cause: the two reads crossed a second on a loaded runner and events.from moved with the clock; the second read is now always 1 s later (inside the 60 s window) */
              const c2 = await withNow(1000, () => F('fk', '?source=cacheapi', 'GET', cenv60));
            ok('factory api #3445: with the platform Cache API the same two reads also cost one D1 read', m1 >= 4 && sqls.length === m1 && cp === 1 && cm === 2 && c2.headers.get('x-factory-cache') === 'hit' && nofrom(await c1.text()) === nofrom(await c2.text())); }
          finally { globalThis.caches = keepCaches; } }
        sq.exec("DELETE FROM console_state WHERE project IN ('now','journal','health'); DELETE FROM questions; DELETE FROM todos; DELETE FROM merge_cards; DELETE FROM merge_card_links; DROP TABLE saves; DROP TABLE evlog;"); }
      // ----- #880 the 'עכשיו' / 'משימות' row (project 'now') and the 'שליטה' command queue -----
      const NOW = { lanes: 'local 1/3 · cloud 0/2', governor: '3 lanes | rule: ok', mode: 'FAST until 21:00', frozen: false, counts: { running: 1, needs_you: 1, blocked: 1, waiting: 0, ready: 2 },
        running: [{ n: 7, t: 'רץ', step: 'building', min: 12 }], blocked: [{ n: 8, t: 'חסום' }], tasks: [{ n: 9, t: 'מוכן', s: 'ready', p: 'P2' }, { n: 10, t: 'שלך', s: 'needs_you', p: '-' }],
        deploy: { at: Math.floor(Date.now() / 1000) - 600, ok: true }, junk: 'x',
        tiles: [{ key: 'needs_you', value: 2, why: '2 open: 1 merge OK, 1 question(s); the oldest waits 2 h', unknown: false, at: 1800000000 }, { key: 'workers', value: '1 of 2', why: '1 working, 2 allowed', unknown: false, at: 1800000000 }, { key: 'week', value: null, why: 'unknown since 08:00: the usage file is too old', unknown: true, at: 1799990000 }],
        work: { total: 4, parts: { working: { n: 1, reasons: [{ w: 'a worker is running it', n: 1 }] }, can_start: { n: 1, reasons: [] }, waits_for_you: { n: 1, reasons: [] }, blocked: { n: 1, reasons: [{ w: 'waits for #7 x', n: 1 }] }, parked: { n: 0, reasons: [] } } } };
      NOW.blocked = [{ n: 8, t: 'חסום', w: 'waits for #7 רץ' }];
      ok('now api: the push key stores the row, junk is dropped', (await api({ project: 'now', repo: 'o/r', state: NOW }, 'pk')).status === 200 && !sq.prepare("SELECT json FROM console_state WHERE project='now'").get().json.includes('junk'));
      ok('now api: the project cards never list the now row, but /now reads it (read key only)', !(await (await api(null, 'rk')).json()).states.some(x => x.project === 'now')
        && (await w('/api/console/now', { headers: { 'x-console-key': 'pk' } }, senv)).status === 403
        && (n => n.governor === '3 lanes | rule: ok' && n.running[0].n === 7 && n.tasks.length === 2 && n.deploy.ok === true && n.frozen === false && Math.abs(n.at - Date.now()) < 5000)(await (await w('/api/console/now', { headers: { 'x-console-key': 'rk' } }, senv)).json()));
      const badNow = async st => (await api({ project: 'now', repo: 'o/r', state: st }, 'pk')).status;
      ok('now api: bad shapes are refused (400), more than 10 KB is refused (413)', (await badNow({ ...NOW, frozen: 'no' })) === 400 && (await badNow({ ...NOW, tasks: [{ n: 1, t: 'x', s: 'running', p: 'P1' }] })) === 400
        && (await badNow({ ...NOW, running: new Array(13).fill({ n: 1, t: 'x', step: 's' }) })) === 400 && (await badNow({ ...NOW, junk: 'x'.repeat(11000) })) === 413);
      { const PV = { ...NOW, running: [{ n: 7, t: 'רץ', step: 'building', min: 12, who: { p: 'codex', m: 'local', d: 'sol', e: 'low' } }, { n: 8, t: 'שני', step: 'x', min: null }], providers: [{ name: 'claude', mode: 'online', week: 28, state: 'working' }, { name: 'codex', mode: 'local', week: null, state: 'blocked' }] };
        ok('now api #5061: a running row keeps who (provider, mode, model, effort) and the provider rows are stored; an unknown week stays null (never 0)', (await api({ project: 'now', repo: 'o/r', state: PV }, 'pk')).status === 200
          && (n => n.running[0].who.d === 'sol' && n.running[1].who === null && n.providers.length === 2 && n.providers[0].week === 28 && n.providers[1].week === null && n.providers[1].state === 'blocked')(await (await w('/api/console/now', { headers: { 'x-console-key': 'rk' } }, senv)).json()));
        ok('now api #5061: a bad who or provider row is refused (400); an older push with neither is still accepted', (await badNow({ ...PV, running: [{ n: 7, t: 'x', step: 's', who: { p: 'a b', m: 'x', d: 'y', e: 'z' } }] })) === 400 && (await badNow({ ...PV, running: [{ n: 7, t: 'x', step: 's', who: { p: 'codex' } }] })) === 400
          && (await badNow({ ...PV, providers: [{ name: 'codex', mode: 'local', week: 'x', state: 'ok' }] })) === 400 && (await badNow({ ...PV, providers: new Array(7).fill({ name: 'codex', mode: 'local', week: 1, state: 'ok' }) })) === 400 && (await badNow(NOW)) === 200); }
      ok('now api #3397: the six tiles and the work breakdown are stored (value + why + time) and read back; an unknown tile carries no number', (t => t.tiles.length === 3 && t.tiles[0].value === 2 && t.tiles[1].value === '1 of 2' && t.tiles[2].value === null && t.tiles[2].unknown === true && t.tiles[0].at === 1800000000
        && t.work.total === 4 && t.work.parts.blocked.reasons[0].w === 'waits for #7 x' && t.blocked[0].w === 'waits for #7 רץ')(await (await w('/api/console/now', { headers: { 'x-console-key': 'rk' } }, senv)).json()));
      ok('now api #3397: a tile that is unknown but shows a number (or the reverse), an unknown key, a 7th tile or a work part that is missing are refused (400)',
        (await badNow({ ...NOW, tiles: [{ key: 'week', value: 5, why: 'x', unknown: true, at: 1 }] })) === 400 && (await badNow({ ...NOW, tiles: [{ key: 'week', value: null, why: 'x', unknown: false, at: 1 }] })) === 400
        && (await badNow({ ...NOW, tiles: [{ key: 'other', value: 1, why: 'x', unknown: false, at: 1 }] })) === 400 && (await badNow({ ...NOW, tiles: new Array(7).fill(NOW.tiles[0]) })) === 400
        && (await badNow({ ...NOW, work: { total: 1, parts: { working: { n: 1, reasons: [] } } } })) === 400 && (await badNow({ ...NOW, tiles: undefined, work: undefined })) === 200);
      ok('now api #3410: a task row keeps its reason (w), the health rows and the agent-alarm number are stored and read back; a bad state, a 21st row or a negative number is refused (400)',
        (await badNow({ ...NOW, tasks: [{ n: 9, t: 'מוכן', s: 'ready', p: 'P2', w: 'מוכנה, מחכה לנתיב פנוי' }], health: [{ key: 'main_tests', label: 'בדיקות', state: 'failing', text: 'נכשלו', since_local: '13:20' }], agent_alarms: 4 })) === 200
        && (n => n.tasks[0].w === 'מוכנה, מחכה לנתיב פנוי' && n.health.length === 1 && n.health[0].state === 'failing' && n.health[0].since_local === '13:20' && n.agent_alarms === 4)(await (await w('/api/console/now', { headers: { 'x-console-key': 'rk' } }, senv)).json())
        && (await badNow({ ...NOW, health: [{ key: 'deploy', label: 'x', state: 'red', text: 'x', since_local: '1' }] })) === 400 && (await badNow({ ...NOW, health: new Array(21).fill({ key: 'deploy', label: 'x', state: 'ok', text: 'x', since_local: '1' }) })) === 400
        && (await badNow({ ...NOW, health: new Array(20).fill({ key: 'red_a', label: 'x', state: 'failing', text: 'x', since_local: '' }) })) === 200      /* #6749 the red factory checks are rows too */
        && (await badNow({ ...NOW, agent_alarms: -1 })) === 400 && (await badNow({ ...NOW, tasks: [{ n: 9, t: 'x', s: 'ready', p: 'P2', w: 'x'.repeat(101) }] })) === 400);
      ok('now api #3735: the open PRs, the usage, the credit pace and the topic rows are stored and read back as sent; a bad shape (11 PRs, a text where a number goes, a missing flag) is refused (400); an older push without them has none of the fields',
        (await badNow({ ...NOW, prs: [{ n: 5, t: 'בקשה', w: 'טיוטה', project: 'proj-a' }], open_prs: 3, usage: { five_h: 41, week: 63, five_h_reset: '14:30', week_reset: 'Mon 09:00', age_min: 2 },
          credit: { status: 'behind', left: 12.5, per_day: 1, need_per_day: 2, days: 9, ends: '2027-01-04', unused: null, runs_out_days: 4.5 }, topics: [{ title: 'נושא', status: 'תקין', tone: 'plain', stale: false, needs_owner: true }] })) === 200
        && (n => n.prs.length === 1 && n.prs[0].w === 'טיוטה' && n.prs[0].project === 'proj-a' && n.open_prs === 3 && n.usage.week === 63 && n.usage.week_reset === 'Mon 09:00' && n.usage.age_min === 2 && n.credit.left === 12.5 && n.credit.unused === null && n.credit.runs_out_days === 4.5 && n.topics[0].needs_owner === true)(await (await w('/api/console/now', { headers: { 'x-console-key': 'rk' } }, senv)).json())
        && (await badNow({ ...NOW, prs: new Array(11).fill({ n: 1, t: 'x', w: 'y', project: '' }) })) === 400 && (await badNow({ ...NOW, prs: [{ n: 1, t: 'x', w: 'y'.repeat(21), project: '' }] })) === 400
        && (await badNow({ ...NOW, usage: { five_h: 'high', week: 1, five_h_reset: null, week_reset: null, age_min: 1 } })) === 400 && (await badNow({ ...NOW, credit: { status: 'behind', left: 'sk-secret', per_day: 1, need_per_day: 2, days: 9 } })) === 400
        && (await badNow({ ...NOW, topics: [{ title: 'x', status: 'y', tone: 'plain', stale: 'no', needs_owner: false }] })) === 400 && (await badNow({ ...NOW, open_prs: -1 })) === 400
        && (await badNow({ ...NOW })) === 200 && (n => !('prs' in n) && !('usage' in n) && !('credit' in n) && !('topics' in n) && !('open_prs' in n))(await (await w('/api/console/now', { headers: { 'x-console-key': 'rk' } }, senv)).json()));
      ok('now api #3734: every row carries its project (running, blocked, tasks); the projects list and the per-project numbers are stored and read back; a project that is not text or is over 60 characters is refused (400)',
        (await badNow({ ...NOW, running: [{ n: 7, t: 'רץ', step: 'building', project: 'proj-a' }], blocked: [{ n: 8, t: 'חסום', w: 'x', project: 'proj-b' }], tasks: [{ n: 9, t: 'מוכן', s: 'ready', p: 'P2', w: 'x', project: 'proj-a' }],
          projects: ['proj-a', 'proj-b'], by_project: { 'proj-a': { working: 1, can_start: 1, waits_for_you: 0, blocked: 0, parked: 0, prs: 0, done_today: 2, needs_you: 4 }, 'proj-b': { working: 0, can_start: null, waits_for_you: 0, blocked: 1, parked: 0, prs: 1, done_today: 0 } } })) === 200
        && (n => n.running[0].project === 'proj-a' && n.blocked[0].project === 'proj-b' && n.tasks[0].project === 'proj-a' && !('prs' in n) && n.projects.join() === 'proj-a,proj-b'
          && n.by_project['proj-a'].done_today === 2 && n.by_project['proj-b'].can_start === null && n.by_project['proj-b'].prs === 1 && n.by_project['proj-a'].needs_you === 4 && n.by_project['proj-b'].needs_you === null)(await (await w('/api/console/now', { headers: { 'x-console-key': 'rk' } }, senv)).json())
        && (await badNow({ ...NOW, running: [{ n: 7, t: 'x', step: 's', project: 5 }] })) === 400 && (await badNow({ ...NOW, tasks: [{ n: 9, t: 'x', s: 'ready', p: 'P2', w: 'x', project: 'p'.repeat(61) }] })) === 400
        && (await badNow({ ...NOW, projects: new Array(9).fill('a') })) === 400 && (await badNow({ ...NOW, by_project: { a: { working: -1 } } })) === 400 && (await badNow({ ...NOW, by_project: { a: { needs_you: 'x' } } })) === 400);
      ok('now api #3397 review: an unknown count (null: a stale lane line) is stored as null, never turned into 0; a negative count is refused',
        (await badNow({ ...NOW, counts: { ...NOW.counts, running: null, ready: null } })) === 200 && (c => c.running === null && c.ready === null && c.blocked === 1)((await (await w('/api/console/now', { headers: { 'x-console-key': 'rk' } }, senv)).json()).counts)
        && (await badNow({ ...NOW, counts: { ...NOW.counts, running: -1 } })) === 400);
      const cmd = (o, k) => w('/api/console/cmd', { method: 'POST', headers: k === undefined ? OWN : { 'x-console-key': k }, body: JSON.stringify(o) }, { ...senv, CONSOLE_ANSWER_KEY: 'ak' });
      const cmds = k => w('/api/console/cmds', { headers: { 'x-console-key': k } }, senv);
      ok('cmd api: only the owner\'s session queues (#5709: no key does, the old answer key neither)', (await cmd({ cmd: 'freeze' }, 'ak')).status === 403 && (await cmd({ cmd: 'freeze' }, 'pk')).status === 403 && (await cmd({ cmd: 'freeze' }, 'rk')).status === 403 && (await cmd({ cmd: 'freeze' }, '')).status === 403 && sq.prepare('SELECT COUNT(*) n FROM console_cmds').get().n === 0);
      ok('cmd api: mode fast|normal|save, freeze, unfreeze are queued', (await (await cmd({ cmd: 'mode', arg: 'fast' })).json()).queued === true && (await cmd({ cmd: 'freeze' })).status === 200 && (await cmd({ cmd: 'unfreeze' })).status === 200 && (await cmd({ cmd: 'mode', arg: 'save' })).status === 200);
      ok('cmd api: the same command queued twice is one row', (await (await cmd({ cmd: 'freeze' })).json()).queued === false && sq.prepare("SELECT COUNT(*) n FROM console_cmds WHERE cmd='freeze'").get().n === 1);
      const bc = async o => (await cmd(o)).status;
      ok('cmd api: no release, no unknown mode, no arg where none belongs, no junk', (await bc({ cmd: 'release' })) === 400 && (await bc({ cmd: 'mode', arg: 'turbo' })) === 400 && (await bc({ cmd: 'mode' })) === 400 && (await bc({ cmd: 'freeze', arg: 'x' })) === 400 && (await bc({})) === 400 && (await w('/api/console/cmd', { headers: { 'x-console-key': 'ak' } }, { ...senv, CONSOLE_ANSWER_KEY: 'ak' })).status === 405);
      ok('#5709 cmd api: an unknown field is refused, and an approval cannot be queued through this route at all (the chat\'s answer_card does that)', (await bc({ cmd: 'freeze', via: 'x' })) === 400 && (await bc({ cmd: 'mode', arg: 'fast', extra: 1 })) === 400
        && (await bc({ cmd: 'approve', arg: JSON.stringify({ ref: '1', quote: 'ok', channel: 'console' }) })) === 400 && sq.prepare("SELECT COUNT(*) n FROM console_cmds WHERE cmd='approve'").get().n === 0);
      ok('cmd api: undo needs the second confirm: without it nothing is queued', (await bc({ cmd: 'undo' })) === 400 && (await bc({ cmd: 'undo', confirm: 'yes' })) === 400 && sq.prepare("SELECT COUNT(*) n FROM console_cmds WHERE cmd='undo'").get().n === 0 && (await bc({ cmd: 'undo', confirm: true })) === 200 && sq.prepare("SELECT confirm FROM console_cmds WHERE cmd='undo'").get().confirm === 1);
      const q1 = (await (await cmds('rk')).json()).cmds;
      ok('cmds api: the read key pulls them in order (the push key and a stranger cannot)', q1.map(c => c.cmd).join() === 'mode,freeze,unfreeze,mode,undo' && q1.every(c => c.status === 'queued') && q1[4].confirm === true && (await cmds('pk')).status === 403 && (await cmds('x')).status === 403);
      const done = (o, k) => w('/api/console/cmd-done', { method: 'POST', headers: { 'x-console-key': k }, body: JSON.stringify(o) }, senv);
      ok('cmd-done api: only the push key acknowledges, once; a done command is not queued again', (await done({ id: q1[1].id, result: 'freeze started' }, 'rk')).status === 403 && (await done({ id: q1[1].id, result: 'freeze started' }, 'pk')).status === 200
        && (await done({ id: q1[1].id, result: 'again' }, 'pk')).status === 200 && sq.prepare('SELECT status,result FROM console_cmds WHERE id=?').get(q1[1].id).result === 'freeze started' && (await done({ id: 'a' }, 'pk')).status === 400
        && (await (await cmd({ cmd: 'freeze' })).json()).queued === true);
      const cq = async () => (await (await w('/api/console/cmds?queued=1', { headers: { 'x-console-key': 'rk' } }, senv)).json()).cmds;
      const q2 = await cq();
      ok('cmds api: ?queued=1 lists only the queued rows, oldest first (the plain list also has done ones)', q2.length === 5 && q2.every(c => c.status === 'queued') && !q2.some(c => c.id === q1[1].id) && q2.every((c, i) => !i || c.id > q2[i - 1].id)
        && (await (await cmds('rk')).json()).cmds.some(c => c.status === 'done'));
      ok('cmd-done api: ok:false marks it failed (the page shows לא בוצעה), a bad ok is refused', (await done({ id: q1[0].id, ok: false, result: 'too old, nothing done' }, 'pk')).status === 200
        && sq.prepare('SELECT status FROM console_cmds WHERE id=?').get(q1[0].id).status === 'failed' && (await done({ id: q1[2].id, ok: 'no' }, 'pk')).status === 400 && !(await cq()).some(c => c.id === q1[0].id));
      sq.exec('DELETE FROM console_cmds'); sq.exec("DELETE FROM console_state WHERE project='now'");
      // the pure view: the project switcher, the stale line, the "ago" text
      const SV = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conStatusView[\s\S]*?(?=\n\/\* end conStatusView)/.exec(require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'))[0]))).default;
      const rows = (await (await api(null, 'rk')).json()).states, nowMs = Date.now(), MIN = 6e4;
      const v0 = SV(rows, null, nowMs);
      ok('status view: default = all projects in one list; the switcher lists every project', v0.cards.map(c => c.project).join() === 'game,infra' && v0.projects.join() === 'game,infra' && v0.selected === null);
      ok('status view: per project open by P-level, blocked, waiting for him, PRs (green / red), last deploy, lanes', (c => c.total === 9 && c.open.P0 === 1 && c.blocked === 2 && c.human === 4 && c.prs.green === 1 && c.prs.red === 2 && c.deploy.ok === true && c.deploy.ago === 'לפני שעה' && c.lanes === '3 lanes: week 40%' && c.titles.length === 1)(v0.cards[0]), JSON.stringify(v0.cards[0]));
      const v1 = SV(rows, 'infra', nowMs);
      ok('status view: choosing a project shows only it; an unknown project = all', v1.cards.length === 1 && v1.selected === 'infra' && SV(rows, 'nope', nowMs).cards.length === 2 && v1.projects.length === 2);
      ok('status view: fresh data says "עודכן עכשיו" and is not stale', v0.cards[0].ago === 'עכשיו' && !v0.cards[0].stale && !v0.stale);
      const v2 = SV(rows, null, nowMs + 31 * MIN), v3 = SV(rows, null, nowMs + 30 * MIN), v4 = SV(rows, null, nowMs + 12 * MIN), v5 = SV(rows, null, nowMs + 3 * 36e5);
      ok('status view: older than 30 min = stale ("ישן: אולי המחשב כבוי"), exactly 30 is still fresh', v2.stale && v2.cards.every(c => c.stale && c.age_min === 31 && c.ago === 'לפני 31 דקות') && !v3.stale && v4.cards[0].ago === 'לפני 12 דקות' && v5.cards[0].ago === 'לפני 3 שעות');
      ok('status view: no rows = empty, no crash; a project without a deploy or lanes line', SV([], null, nowMs).empty === true && SV([{ project: 'p', repo: 'o/r', at: nowMs, state: { open: {}, deploy: null } }], null, nowMs).cards[0].deploy === null && SV([{ project: 'p', repo: 'o/r', at: nowMs, state: {} }], null, nowMs).cards[0].total === 0);
      // ----- #1726 the system-health card: project 'health', pushed by health_act.push_card with the same push key -----
      { const HC = (extra = {}) => ({ project: 'health', repo: 'o/r', state: { project: 'health', word: 'יש בעיות', overall: 'r', counts: '8 מתוך 12 תקינים', yellow: 1, fixes_24h: 2, at: 1800000000, stale_after_s: 1800, stale_text: 'ישן: אולי המחשב כבוי',
          reds: [{ id: 'Q3', label: 'בדיקות על main', v: 40, state: 'מתקן' }, { id: 'Q6', label: 'בדיקה לא יציבה', v: 3, state: 'נפתחה משימה' }, { id: 'F9', label: 'משימה תקועה', v: null, state: 'צריך אותך' }], ...extra } });
        ok('health api: the card is accepted with the push key and stored in the one table (project health)', (await bad(HC())) === 200 && sq.prepare("SELECT COUNT(*) n FROM console_state WHERE project='health'").get().n === 1);
        const hs = (await (await api(null, 'rk', 'GET', '?project=health')).json()).states[0];
        ok('health api: read gives the card fields (word, counts, reds with their state, fixes in 24 h), not the project-state fields', hs.state.word === 'יש בעיות' && hs.state.counts === '8 מתוך 12 תקינים' && hs.state.fixes_24h === 2 && hs.state.yellow === 1 && hs.state.reds.length === 3 && hs.state.reds[2].state === 'צריך אותך' && hs.state.reds[2].v === null && hs.state.open === undefined);
        ok('health api: without the push key it is refused; a second push replaces the row', (await api(HC(), 'rk')).status === 403 && (await bad(HC({ word: 'הכל תקין', overall: 'g', reds: [] }))) === 200 && sq.prepare("SELECT COUNT(*) n FROM console_state WHERE project='health'").get().n === 1);
        ok('health api: bad shapes are refused (word missing, a red without a state, a negative count, too many reds, a non-string label)', (await bad(HC({ word: undefined }))) === 400 && (await bad(HC({ reds: [{ id: 'Q3', label: 'x', v: 1 }] }))) === 400 && (await bad(HC({ yellow: -1 }))) === 400
          && (await bad(HC({ reds: new Array(201).fill({ id: 'Q3', label: 'x', v: 1, state: 'מתקן' }) }))) === 400 && (await bad(HC({ reds: [{ id: 'Q3', label: 5, v: 1, state: 'מתקן' }] }))) === 400);
        ok('health api: more than 10 KB is refused with 413 and the stored card stays as it was', (await bad(HC({ junk: 'x'.repeat(11000) }))) === 413 && JSON.parse(sq.prepare("SELECT json FROM console_state WHERE project='health'").get().json).word === 'הכל תקין');
        ok('health api: a card of exactly the largest size the watchdog sends (cut to <= 10 KB, 60 long reds) is accepted', (await bad(HC({ reds: new Array(60).fill({ id: 'F9', label: 'ת'.repeat(40), v: 1.5, state: 'צריך אותך' }), more_reds: 340 }))) === 200);
        ok('health api: unknown fields are dropped (only the card fields are stored: no play data can ride along, #786)', (await bad(HC({ answers: ['x'], kid: 'y' }))) === 200 && !/answers|kid/.test(sq.prepare("SELECT json FROM console_state WHERE project='health'").get().json));
        // the pure view: the card, and the stale line (30 min)
        sq.exec("DELETE FROM console_state WHERE project='health'"); await bad(HC());
        const hrows = (await (await api(null, 'rk')).json()).states, nw = Date.now(), hv = SV(hrows, 'health', nw), hc = hv.cards[0];
        ok('health view: the card has the one big word, N מתוך M, the red list with its state and the self-fixes', hc.health && hc.health.word === 'יש בעיות' && hc.health.overall === 'r' && hc.health.counts === '8 מתוך 12 תקינים' && hc.health.reds.map(r => r.state).join() === 'מתקן,נפתחה משימה,צריך אותך' && hc.health.fixes_24h === 2 && !hc.stale);
        ok('health view: a normal project has no health part', v0.cards.every(c => !c.health));
        ok('health view: older than 30 min says stale (ישן: אולי המחשב כבוי), exactly 30 does not', SV(hrows, 'health', nw + 31 * MIN).cards[0].stale === true && SV(hrows, 'health', nw + 31 * MIN).stale === true && SV(hrows, 'health', nw + 30 * MIN).cards[0].stale === false);
        sq.exec("DELETE FROM console_state WHERE project='health'"); }
      // ----- #1084 the weekly owner page: project 'weekly' (tools/runner/owner_weekly.py), push key writes, read key reads, fields cut to the known ones -----
      { const WK = (extra = {}) => ({ project: 'weekly', repo: 'o/r', state: { v: 1, week: '2026-W49',
          system: { word: 'יש בעיות', overall: 'r', counts: '8 מתוך 12 תקינים', reds: [{ id: 'Q3', label: 'בדיקות על main', state: 'מתקן' }], more: 0 },
          game: { word: 'הכל תקין', overall: 'g', reds: [], yellow: 1 },
          play: { links: [{ label: 'דוח המשחק השבועי', url: 'https://example.test/api/log/health' }] },
          fixed: { days: 7, count: 2, items: [{ src: 'system', id: 'Q3', label: 'בדיקות על main', n: 2 }] }, ...extra } });
        const rowsBefore = sq.prepare('SELECT COUNT(*) n FROM console_state').get().n;
        ok('weekly api: accepted with the push key and stored in the one table (project weekly)', (await bad(WK())) === 200 && sq.prepare("SELECT COUNT(*) n FROM console_state WHERE project='weekly'").get().n === 1 && sq.prepare('SELECT COUNT(*) n FROM console_state').get().n === rowsBefore + 1);
        const ws = (await (await api(null, 'rk', 'GET', '?project=weekly')).json()).states[0];
        ok('weekly api: private = the read key reads it (four sections), no key / the push key / a wrong key cannot', ws.state.system.word === 'יש בעיות' && ws.state.game.word === 'הכל תקין' && ws.state.play.links[0].url === 'https://example.test/api/log/health' && ws.state.fixed.count === 2
          && (await api(null, '', 'GET', '?project=weekly')).status === 403 && (await api(null, 'pk', 'GET', '?project=weekly')).status === 403 && (await api(null, 'nope', 'GET', '?project=weekly')).status === 403 && (await api(WK(), 'rk')).status === 403);
        ok('weekly api: a second push replaces the row (one row)', (await bad(WK({ week: '2026-W50' }))) === 200 && sq.prepare("SELECT COUNT(*) n FROM console_state WHERE project='weekly'").get().n === 1 && JSON.parse(sq.prepare("SELECT json FROM console_state WHERE project='weekly'").get().json).week === '2026-W50');
        ok('weekly api: a source with no data (system / game null) is accepted and stays null', (await bad(WK({ system: null, game: null }))) === 200 && (c => c.system === null && c.game === null)(JSON.parse(sq.prepare("SELECT json FROM console_state WHERE project='weekly'").get().json)));
        ok('weekly api: bad shapes are refused (no version, a bad week, an unknown overall colour, a link that is not https, a javascript: link, an unknown fixed source, a negative count, too many items)',
          (await bad(WK({ v: 2 }))) === 400 && (await bad(WK({ week: 'now' }))) === 400 && (await bad(WK({ game: { word: 'x', overall: 'q', reds: [], yellow: 0 } }))) === 400
          && (await bad(WK({ play: { links: [{ label: 'x', url: 'http://example.test/' }] } }))) === 400 && (await bad(WK({ play: { links: [{ label: 'x', url: 'javascript:alert(1)' }] } }))) === 400
          && (await bad(WK({ fixed: { days: 7, count: 1, items: [{ src: 'kid', id: 'Q3', label: '', n: 1 }] } }))) === 400 && (await bad(WK({ fixed: { days: 7, count: -1, items: [] } }))) === 400
          && (await bad(WK({ fixed: { days: 7, count: 13, items: new Array(13).fill({ src: 'game', id: 'E1', label: '', n: 1 }) } }))) === 400);
        ok('weekly api: unknown fields are dropped everywhere (only the page fields are stored: no play data can ride along, #786)', (await bad(WK({ answers: ['x'], game: { word: 'הכל תקין', overall: 'g', reds: [{ id: 'K1', label: 'x', area: 'sHome' }], yellow: 0, sessions: 4137 } }))) === 200
          && !/answers|sessions|4137|sHome/.test(sq.prepare("SELECT json FROM console_state WHERE project='weekly'").get().json));
        ok('weekly api: more than 10 KB is refused with 413 and the stored page stays', (await bad(WK({ junk: 'x'.repeat(11000) }))) === 413 && !/junk/.test(sq.prepare("SELECT json FROM console_state WHERE project='weekly'").get().json));
        const wrows = (await (await api(null, 'rk')).json()).states;
        ok('weekly api: the page is not a project card: the "מה קורה" view never lists it', wrows.some(r => r.project === 'weekly') && SV(wrows, null, Date.now()).cards.every(c => c.project !== 'weekly') && !SV(wrows, null, Date.now()).projects.includes('weekly'));
        sq.exec("DELETE FROM console_state WHERE project='weekly'"); }
      // the tools and the card
      const tl3 = (await (await mcp(T, 'tools/list')).json()).result.tools, vis3 = n => tl3.find(t => t.name === n)._meta.ui.visibility;
      ok('status tools: show_status for model + app (optional project), refresh_status app-only; neither writes', vis3('show_status').includes('model') && vis3('refresh_status').join() === 'app' && tl3.find(t => t.name === 'show_status').inputSchema.required === undefined);
      const ss = await call('show_status', {});
      ok('status tool: gives the stored rows (read-only, no one-time code needed)', ss.structuredContent.rows.length === 2 && ss.content[0].text === '2 פרויקטים' && !ss.isError && !(ss._meta && ss._meta.code) && ss.structuredContent.selected === null);
      ok('status tool: show_status(project) preselects it; a wrong project is ignored', (await call('show_status', { project: 'infra' })).structuredContent.selected === 'infra' && (await call('show_status', { project: 'zzz' })).structuredContent.selected === null && (await call('show_status', { project: 5 })).structuredContent.selected === null);
      sq.prepare('UPDATE console_state SET at=?').run(Date.now() - 40 * MIN);
      ok('status tool: the text fallback says stale when the data is older than 30 min', (await call('show_status', {})).content[0].text === '2 פרויקטים · ישן: אולי המחשב כבוי');
      sq.exec('DELETE FROM console_state'); ok('status tool: before the first push "עוד אין נתונים"', (await call('show_status', {})).content[0].text === 'עוד אין נתונים');
      const sr = (await (await mcp(T, 'resources/read', { uri: 'ui://console/status.html' })).json()).result.contents[0];
      ok('status card: ui:// resource, RTL Hebrew, phone viewport, chips, "ישן: אולי המחשב כבוי", "עודכן", refreshes by itself', sr.mimeType === 'text/html;profile=mcp-app' && /dir="rtl"/.test(sr.text) && /viewport/.test(sr.text) && /class="chip/.test(sr.text) && /ישן: אולי המחשב כבוי/.test(sr.text) && /עודכן /.test(sr.text) && /setInterval\(/.test(sr.text) && /refresh_status/.test(sr.text) && /הכול/.test(sr.text));
      ok('status card: one main view, nothing that changes anything (no write tool, no form, no fetch, no model; chips only choose what to show)', !/call\('(answer|tap|submit|drop|decide|propose|message)_/.test(sr.text) && !/<form|<input|<textarea/.test(sr.text) && !/fetch\(|window\.claude|sendPrompt|ui\/message/.test(sr.text) && (sr.text.match(/call\('/g) || []).length === 1);
      ok('status card: colour always comes with a word; layout uses no physical left/right', /ירוקים /.test(sr.text) && /אדומים /.test(sr.text) && !/margin-left|margin-right|padding-left|padding-right|text-align:\s*(left|right)/.test(sr.text.slice(sr.text.indexOf('#sub{'))));
      ok('status card: listed as a resource', (await (await mcp(T, 'resources/list')).json()).result.resources.some(r => r.uri === 'ui://console/status.html'));
      { // the card script itself, in a small sandbox (fake DOM + fake host): chips switch the project, stale text shows, an update redraws
        const vm = require('vm'), els = {}, lis = {}, el = s => els[s] || (els[s] = { textContent: '', innerHTML: '', className: '' });
        const DATA = { rows: [{ project: 'game', repo: 'o/r', at: Date.now() - 40 * MIN, state: S('game').state }, { project: 'infra', repo: 'o/r', at: Date.now(), state: S('infra').state }], selected: null };
        const chips = [];
        const fire = d => (lis.message || []).forEach(f => f({ data: d }));   // the real page has two 'message' listeners (rpc replies + the host's tool-input)
        const host = m => { if (m.id != null) Promise.resolve().then(() => fire({ jsonrpc: '2.0', id: m.id, result: m.method === 'tools/call' ? { structuredContent: DATA } : {} })); };
        vm.runInNewContext(/<script>([\s\S]*)<\/script>/.exec(sr.text)[1], { document: { hidden: false, querySelector: el, querySelectorAll: s => s === '.chip' ? chips : [], addEventListener() {} },
          addEventListener: (k, f) => { (lis[k] = lis[k] || []).push(f); }, setInterval() {}, setTimeout() {}, parent: { postMessage: host } });
        for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r));
        const l0 = el('#l').innerHTML;
        ok('status card script: all projects at first, the stale one says "ישן: אולי המחשב כבוי", the fresh one does not', l0.includes('<bdi>game</bdi>') && l0.includes('<bdi>infra</bdi>') && (l0.match(/ישן: אולי המחשב כבוי/g) || []).length === 1 && el('#sub').textContent === 'ישן: אולי המחשב כבוי' && el('#t').textContent === 'מה קורה');
        ok('status card script: the chips are "הכול" + one per project', /data-p="">הכול</.test(el('#ch').innerHTML) && /data-p="game"/.test(el('#ch').innerHTML) && /data-p="infra"/.test(el('#ch').innerHTML));
        ok('status card script: the lines show the counts in words (open, blocked, waiting, PRs, deploy, lanes)', /פתוחות<\/dt><dd>9/.test(l0) && /ירוקים 1 · אדומים 2/.test(l0) && /פריסה אחרונה/.test(l0) && /הצליחה/.test(l0) && /3 lanes: week 40%/.test(l0) && /לפני 40 דקות/.test(l0));
        fire({ jsonrpc: '2.0', method: 'ui/notifications/tool-input', params: { arguments: { project: 'infra' } } });
        const l1 = el('#l').innerHTML;
        ok('status card script: show_status(project) from the host picks that project', l1.includes('<bdi>infra</bdi>') && !l1.includes('<bdi>game</bdi>') && el('#sub').textContent === '' && /class="chip on" data-p="infra"/.test(el('#ch').innerHTML)); }
      const m8 = new DatabaseSync(':memory:'), mig8 = require('fs').readFileSync(path.join(L.CON, 'migrations', '0008_console_state.sql'), 'utf8'); m8.exec(mig8); m8.exec(mig8);
      ok('status migration 0008: runs twice, creates the table', m8.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE name='console_state'").get().n === 1); }
    globalThis.fetch = keepFetch; }
  // #869 owner console: questions + notices in D1, two separate keys, answers by the owner's session only, the first answer wins (fake D1 = node:sqlite)
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const cenv = { SAVES: env.SAVES, DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_PUSH_KEY: 'push-k', CONSOLE_READ_KEY: 'read-k', CONSOLE_ANSWER_KEY: 'ans-k' };
    const OWN = L.ownerSession(sq, 'https://oren.test');
    const c = (u, key, body, method) => m.default.fetch(new Request('https://oren.test/api/console' + u, { method: method || (body ? 'POST' : 'GET'), headers: key === OWN ? OWN : key ? { 'x-console-key': key } : {}, body: body ? JSON.stringify(body) : undefined }), cenv);
    const Q = { repo: 'igalgerman/a', key: 'q1', project: 'game', issue: 869, gates: [869, 'igalgerman/b#5'], text_he: 'שאלה?', options: ['כן', 'לא'], recommended: 'כן' };
    const r1 = await c('/question', 'push-k', Q); ok('console: create a question', r1.status === 200 && (await r1.json()).created === true);
    ok('console: wrong or missing key -> 403', (await c('/question', 'bad', Q)).status === 403 && (await c('/question', null, Q)).status === 403 && (await c('/questions', 'push-k')).status === 403 && (await c('/answer', 'read-k', { repo: Q.repo, key: 'q1', answer: 'כן', via: 'web' })).status === 403);
    ok('console: the push key can create but never answer', (await c('/answer', 'push-k', { repo: Q.repo, key: 'q1', answer: 'כן', via: 'web' })).status === 403 && (await (await c('/questions?state=answered', 'read-k')).json()).questions.length === 0);
    const r2 = await c('/question', 'push-k', { ...Q, text_he: 'שאלה חדשה?' }); ok('console: duplicate key = one row, updated', (await r2.json()).created === false && sq.prepare('SELECT COUNT(*) n FROM questions').get().n === 1);
    await c('/question', 'push-k', { ...Q, repo: 'igalgerman/b' }); ok('console: the same key in another repo is another question', sq.prepare('SELECT COUNT(*) n FROM questions').get().n === 2);
    const open = (await (await c('/questions', 'read-k')).json()).questions.find(x => x.repo === Q.repo);
    ok('console: list open with gates as repo#n strings', open.text_he === 'שאלה חדשה?' && open.gates.join() === '869,igalgerman/b#5' && open.options.length === 2 && open.answer === null);
    { const A = { repo: Q.repo, key: 'q1', answer: 'כן', via: 'console' }, un = () => sq.prepare("SELECT COUNT(*) n FROM questions WHERE answered_at IS NOT NULL").get().n === 0, raw = h => m.default.fetch(new Request('https://oren.test/api/console/answer', { method: 'POST', headers: h, body: JSON.stringify(A) }), cenv);
      ok('#5709 no key can answer: the old answer key is refused, alone and next to a live session, and so is a session from another site', (await c('/answer', 'ans-k', A)).status === 403 && (await raw({ ...OWN, 'x-console-key': 'ans-k' })).status === 403 && (await raw({ ...OWN, origin: 'https://evil.example' })).status === 403 && un()); }
    const a1 = await c('/answer', OWN, { repo: Q.repo, key: 'q1', answer: 'כן', via: 'web' }); ok('console: first answer wins', a1.status === 200);
    const a2 = await c('/answer', OWN, { repo: Q.repo, key: 'q1', answer: 'לא', via: 'phone' }); const j2 = await a2.json();
    ok('console: second answer gets already answered (via, time)', a2.status === 409 && /^already answered \(console, /.test(j2.error), JSON.stringify(j2));
    await c('/question', 'push-k', { ...Q, text_he: 'שוב' });
    const done = (await (await c('/questions?state=answered', 'read-k')).json()).questions;
    ok('console: an answered question keeps its answer and text; #5709 the server writes how it came, whatever the body says', done.length === 1 && done[0].answer === 'כן' && done[0].text_he === 'שאלה חדשה?' && done[0].via === 'console');
    // #3419 the mirror reads lite (no merge cards, no why texts) and only answers newer than its last good pull; the three lists use indexes
    { const fsx = require('fs'), plan = q => sq.prepare('EXPLAIN QUERY PLAN ' + q).all().map(r => r.detail).join(' | ');
      await c('/question', 'push-k', { ...Q, key: 'lite1', merge: { pr: 7, head: 'a'.repeat(40) }, why: { why: 'סיבה' } });
      const full = (await (await c('/questions?state=open', 'read-k')).json()).questions.find(x => x.key === 'lite1');
      const lite = (await (await c('/questions?state=open&lite=1', 'read-k')).json()).questions.find(x => x.key === 'lite1');
      ok('#3419 lite list: same rows, no merge card and no why text (the mirror does not use them); the full list still has them', full && full.merge && lite && !lite.merge && !lite.why && lite.text_he === full.text_he);
      const reads = []; const prep = sq.prepare.bind(sq); sq.prepare = q => { reads.push(q); return prep(q); };
      await c('/questions?state=answered&lite=1&since=0', 'read-k'); sq.prepare = prep;
      ok('#3419 lite list: the server never reads merge_cards or question_why', reads.length > 0 && !reads.some(q => /merge_card|question_why/.test(q)), reads.join(' ; '));
      // #4671 the why/card side tables are read for the SHOWN cards only (the old read took the newest 800 rows of each table on every poll = ~1600 D1 rows per list)
      { for (let i = 0; i < 300; i++) { sq.prepare("INSERT OR REPLACE INTO question_why(repo,key,why) VALUES(?,?,?)").run('igalgerman/old', 'oldw' + i, 'x'); sq.prepare("INSERT OR REPLACE INTO question_card(repo,key,card) VALUES(?,?,?)").run('igalgerman/old', 'oldw' + i, '{"title":"t"}'); }
        let rr = 0; const prep2 = sq.prepare.bind(sq); sq.prepare = q => { const st2 = prep2(q); if (!/question_why|question_card/.test(q)) return st2; return { all: (...a) => { const r = st2.all(...a); rr += r.length; return r; }, get: (...a) => st2.get(...a), run: (...a) => st2.run(...a) }; };
        const sub = (await (await c('/questions?state=open', 'read-k')).json()).questions; sq.prepare = prep2;
        ok('#4671 questions list: the why read returns only the shown cards\' rows (' + rr + ' rows for ' + sub.length + ' cards)', sub.some(x => x.key === 'lite1' && x.why && x.why.why === 'סיבה') && rr <= sub.length * 2 + 2, String(rr)); }
      const n0 = (await (await c('/questions?state=answered&lite=1&since=0', 'read-k')).json()).questions.length, n1 = (await (await c('/questions?state=answered&lite=1&since=' + (Date.now() + 1e6), 'read-k')).json()).questions.length;
      ok('#3419 since: answers older than the cut are not returned (' + n0 + ' then ' + n1 + ')', n0 >= 1 && n1 === 0);
      { const seen = []; const prep3 = sq.prepare.bind(sq); sq.prepare = q => { if (/FROM questions/.test(q)) seen.push(q); return prep3(q); };
        await c('/questions?state=answered&lite=1&since=' + (Date.now() - 6e4), 'read-k'); sq.prepare = prep3;
        const q = seen.find(x => /answered_at>\?/.test(x)) || '', pl = q ? plan(q.replace('answered_at>?', 'answered_at>1')) : '';
        ok('#4886 the answered poll with since reads only the newer answers (a search on the answered_at index, not a walk of every question: ' + pl + ')', /SEARCH questions USING (COVERING )?INDEX idx_questions_answered/.test(pl), q); }
      ok('#3419 a bad since is refused', (await c('/questions?state=answered&since=abc', 'read-k')).status === 400);
      const pOpen = plan("SELECT repo,key FROM questions WHERE answered_at IS NULL ORDER BY asked_at DESC LIMIT 200"), pAns = plan("SELECT repo,key FROM questions WHERE answered_at IS NOT NULL AND answered_at>1 ORDER BY asked_at DESC LIMIT 200"), pAll = plan("SELECT repo,key FROM questions ORDER BY asked_at DESC LIMIT 200");
      ok('#3854 questions open list uses an index, no temp sort (' + pOpen + ')', /USING (COVERING )?INDEX/.test(pOpen) && !/TEMP B-TREE/.test(pOpen));
      ok('#3419 questions answered list uses an index (' + pAns + ')', /USING (COVERING )?INDEX/.test(pAns));
      ok('#3419 questions asked_at list uses an index, no temp sort (' + pAll + ')', /USING (COVERING )?INDEX/.test(pAll) && !/TEMP B-TREE/.test(pAll));
      const mg = fsx.readFileSync(path.join(L.CON, 'migrations', '0015_questions_index.sql'), 'utf8'), m15 = new DatabaseSync(':memory:');
      m15.exec('CREATE TABLE questions(repo,key,asked_at,answered_at)'); m15.exec(mg); m15.exec(mg);
      ok('#3419 migration 0015: runs twice and creates the questions indexes, the same statements as CON_SQL', m15.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE type='index' AND tbl_name='questions' AND name LIKE 'idx_questions%'").get().n >= 2 && (mg.match(/CREATE INDEX IF NOT EXISTS[^;]*;/g) || []).every(st => fsx.readFileSync(path.join(L.CON, 'console_part.js'), 'utf8').includes(st.replace(/^--.*\n/, ''))));
      const mg19 = fsx.readFileSync(path.join(L.CON, 'migrations', '0019_questions_open_index.sql'), 'utf8'), m19 = new DatabaseSync(':memory:');
      m19.exec('CREATE TABLE questions(repo,key,asked_at,answered_at)'); m19.exec(mg19); m19.exec(mg19);
      ok('#3854 migration 0019: runs twice and creates the composite index, the same statement as CON_SQL', m19.prepare("SELECT COUNT(*) n FROM sqlite_master WHERE type='index' AND name='idx_questions_answered_asked'").get().n === 1 && (mg19.match(/CREATE INDEX IF NOT EXISTS[^;]*;/g) || []).every(st => fsx.readFileSync(path.join(L.CON, 'console_part.js'), 'utf8').includes(st)));
      // #4989 the poll reads: every SELECT the lists and the factory read send to these four tables walks an index (no full scan), no OR or computed ORDER BY that defeats one
      { for (let i = 0; i < 3; i++) await c('/question', 'push-k', { ...Q, key: 'plan' + i, merge: { pr: 8 + i, head: 'c'.repeat(40) } });
        const seen = new Set(), prep4 = sq.prepare.bind(sq); sq.prepare = q => { if (/^SELECT\b[\s\S]*\b(FROM|JOIN) (questions|todos|merge_cards|events)\b/.test(q)) seen.add(q); return prep4(q); };
        const fx = await m.default.fetch(new Request('https://plan.test/api/console/factory', { headers: { 'x-console-key': 'read-k' } }), { ...cenv, FACTORY_CACHE_S: '0' });
        for (const u of ['/questions?state=open', '/questions?state=answered', '/questions?state=all', '/questions?state=answered&since=1', '/todos?state=open', '/todos?state=all', '/todos?state=full']) await c(u, 'read-k');
        sq.prepare = prep4;
        const bad = [...seen].filter(q => / OR |IS NULL\) DESC/.test(q) || /(^| \| )SCAN (questions|todos|merge_cards|events|m)( \||$)/.test(plan(q)));
        ok('#4989 poll queries: ' + seen.size + ' SELECTs, none scans a whole table or orders by what no index gives', fx.status === 200 && seen.size >= 9 && bad.length === 0, bad.map(q => q.slice(0, 160) + ' => ' + plan(q)).join(' ;; '));
        const mcq = [...seen].find(q => /FROM merge_cards m LEFT JOIN/.test(q)) || '', mcp4 = mcq ? plan(mcq) : '';
        ok('#4989 #6386 merge cards are read by key through an index, no temp sort (' + mcp4 + ')', /SEARCH m USING (COVERING )?INDEX/.test(mcp4) && !/TEMP B-TREE/.test(mcp4));
        // the split reads give the same rows in the same order as the old one-piece reads
        sq.prepare("INSERT INTO todos(key,project,repo,kind,title_he,status,created_at,done_at) VALUES('p-done','infra','o/r','step','x','done',?,?)").run(Date.now() + 5, Date.now());
        sq.prepare("INSERT INTO todos(key,project,repo,kind,title_he,status,created_at,done_at) VALUES('p-old','infra','o/r','step','x','done',?,1)").run(Date.now() + 9);
        sq.prepare("INSERT INTO todos(key,project,repo,kind,title_he,status,created_at) VALUES('p-open','infra','o/r','step','x','open',?)").run(Date.now() + 1);
        const got = (await (await c('/todos?state=all', 'read-k')).json()).todos.map(t => t.key).join();
        const want = sq.prepare("SELECT key FROM todos WHERE status='open' OR done_at>? ORDER BY created_at DESC LIMIT 400").all(Date.now() - 864e5).map(r => r.key).join();
        ok('#4989 todos all: open plus done in the last 24 h, newest first, as before', got === want && got === 'p-done,p-open', got + ' / ' + want);
        const mg20 = fsx.readFileSync(path.join(L.CON, 'migrations', '0020_poll_indexes.sql'), 'utf8'), m20 = new DatabaseSync(':memory:'), st20 = mg20.match(/CREATE INDEX IF NOT EXISTS[^;]*;/g) || [];
        m20.exec('CREATE TABLE merge_cards(at,key);CREATE TABLE todos(done_at)'); m20.exec(mg20); m20.exec(mg20);
        ok('#4989 migration 0020: runs twice, the three indexes, the same statements as CON_SQL', st20.length === 3 && st20.every(x => fsx.readFileSync(path.join(L.CON, 'console_part.js'), 'utf8').includes(x))); }
      const m4 = fsx.readFileSync(path.join(L.CON, 'migrations', '0004_todos.sql'), 'utf8');
      ok('#3419 migration 0004 has no UPDATE (it re-ran a full scan on every deploy)', !/^\s*UPDATE/mi.test(m4)); }
    { const pg = require('fs').readFileSync(path.join(L.CON, 'console_page.html'), 'utf8');
      ok('#3419 the page refreshes every 5 minutes (not 30 s), and reloads on focus and after a tap', /\},300000\);/.test(pg) && !/\},30000\);/.test(pg) && /addEventListener\('focus'/.test(pg) && /addEventListener\('click'/.test(pg)); }
    ok('console: unknown question -> 404', (await c('/answer', OWN, { repo: Q.repo, key: 'zz', answer: 'x', via: 'web' })).status === 404);
    ok('console: bad body -> 400', (await c('/question', 'push-k', { ...Q, key: 'a b' })).status === 400 && (await c('/question', 'push-k', { ...Q, gates: ['x'] })).status === 400);
    // #1619 a question closed locally leaves the waiting list; it is not an owner answer and never shows as answered
    await c('/question', 'push-k', { ...Q, key: 'gone1' });
    ok('console close: only the push key may close', (await c('/question-close', 'read-k', { repo: Q.repo, key: 'gone1' })).status === 403 && (await c('/question-close', 'ans-k', { repo: Q.repo, key: 'gone1' })).status === 403);
    const cl = await (await c('/question-close', 'push-k', { repo: Q.repo, key: 'gone1' })).json();
    ok('console close: the row leaves the open list with no answer, via closed-local', cl.changed === true && !(await (await c('/questions', 'read-k')).json()).questions.some(x => x.key === 'gone1') && sq.prepare("SELECT answer,via FROM questions WHERE key='gone1'").get().via === 'closed-local');
    ok('console close: closing twice, an answered row or an unknown row changes nothing; bad body -> 400', (await (await c('/question-close', 'push-k', { repo: Q.repo, key: 'gone1' })).json()).changed === false && (await (await c('/question-close', 'push-k', { repo: Q.repo, key: 'q1' })).json()).changed === false && sq.prepare("SELECT answer FROM questions WHERE key='q1' AND repo=?").get(Q.repo).answer === 'כן' && (await c('/question-close', 'push-k', { repo: 'x' })).status === 400);
    // #5929 the owner typed a question back: the runner opens exactly that row again, never a newer answer or a locally closed row
    { const ro = (k, o) => c('/question-reopen', k, { repo: Q.repo, key: 'ask1', ...o }), rowOf = k => sq.prepare('SELECT answer,answered_at,via FROM questions WHERE repo=? AND key=?').get(Q.repo, k);
      const listed = async () => (await (await c('/questions?state=open', 'read-k')).json()).questions.some(x => x.key === 'ask1');
      await c('/question', 'push-k', { ...Q, key: 'ask1' });
      const at = (await (await c('/answer', OWN, { repo: Q.repo, key: 'ask1', answer: 'למה?', via: 'console' })).json()).answered_at;
      ok('console reopen: only the push key, only POST; a bad body -> 400', (await ro('read-k', { answered_at: at })).status === 403 && (await ro('ans-k', { answered_at: at })).status === 403 && (await c('/question-reopen', 'push-k')).status === 405 && (await ro('push-k', {})).status === 400 && (await ro('push-k', { answered_at: String(at) })).status === 400 && (await ro('push-k', { key: 'a b', answered_at: at })).status === 400 && rowOf('ask1').answered_at === at);
      ok('console reopen: a different answered_at changes nothing', (await (await ro('push-k', { answered_at: at - 1 })).json()).changed === false && rowOf('ask1').answer === 'למה?' && !(await listed()));
      const r1 = await (await ro('push-k', { answered_at: at })).json(), row = rowOf('ask1');
      ok('console reopen: the row is empty and listed as open again', r1.changed === true && row.answer === null && row.answered_at === null && row.via === null && await listed());
      ok('console reopen: a second call changes nothing, and the row takes an answer again', (await (await ro('push-k', { answered_at: at })).json()).changed === false && (await c('/answer', OWN, { repo: Q.repo, key: 'ask1', answer: 'כן', via: 'console' })).status === 200);
      const g = rowOf('gone1');
      ok('console reopen: a row closed locally stays closed', g.via === 'closed-local' && (await (await ro('push-k', { key: 'gone1', answered_at: g.answered_at })).json()).changed === false && rowOf('gone1').answered_at === g.answered_at); }
    // #2869 a merge card tied to the exact head: only the console answers, 'received' at once, then 'merged' / 'refused'
    { const H1 = 'a'.repeat(40), MC = { repo: Q.repo, project: 'game', text_he: 'אישור מיזוג: PR #7', options: ['מאשר מיזוג', 'לא עכשיו'], recommended: null, merge: { pr: 7, head: H1 } };
      await c('/question', 'push-k', { ...MC, key: 'mc1' }); await c('/question', 'push-k', { ...MC, key: 'mc2' }); await c('/question', 'push-k', { ...MC, key: 'mc3' });
      ok('merge card: the question push records the PR and the exact head; a bad head is not recorded', sq.prepare("SELECT pr,head,state FROM merge_cards WHERE key='mc1'").get().head === H1 && sq.prepare("SELECT state FROM merge_cards WHERE key='mc1'").get().state === 'asked' && (await c('/question', 'push-k', { ...MC, key: 'mc9', merge: { pr: 7, head: 'abc' } }), !sq.prepare("SELECT 1 FROM merge_cards WHERE key='mc9'").get()));
      ok('merge card: the push, read and (#5709) old answer keys cannot answer it', (await c('/answer', 'ans-k', { repo: Q.repo, key: 'mc1', answer: 'מאשר מיזוג', via: 'console' })).status === 403 && (await c('/answer', 'push-k', { repo: Q.repo, key: 'mc1', answer: 'מאשר מיזוג', via: 'console' })).status === 403 && (await c('/answer', 'read-k', { repo: Q.repo, key: 'mc1', answer: 'מאשר מיזוג', via: 'console' })).status === 403);
      ok('merge card: the console answer is taken', (await c('/answer', OWN, { repo: Q.repo, key: 'mc1', answer: 'מאשר מיזוג', via: 'console' })).status === 200);
      const lst = async () => (await (await c('/questions?state=answered', 'read-k')).json()).questions.find(x => x.key === 'mc1');
      ok('merge card: the list carries the card (pr, head, state asked) for the pull', (await lst()).merge.head === H1 && (await lst()).merge.state === 'asked');
      const srt = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conSortCollapse[\s\S]*?(?=\nfunction conRows)/.exec(require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'))[0]))).default;
      const line = async () => srt([await lst()], Date.now()).answered[0].line;
      ok("merge card: right after the tap the console says 'התקבל' (received), still waiting", (await line()) === '✓ התקבל · ממתין למיזוג (aaaaaaa)', await line());
      ok('merge card: only the push key writes a receipt', (await c('/merge-receipt', 'ans-k', { repo: Q.repo, key: 'mc1', state: 'merged' })).status === 403 && (await c('/merge-receipt', 'read-k', { repo: Q.repo, key: 'mc1', state: 'merged' })).status === 403 && (await c('/merge-receipt', 'push-k', { repo: Q.repo, key: 'mc1', state: 'done' })).status === 400);
      ok("merge card: receipt 'merged' shows as מוזג", (await (await c('/merge-receipt', 'push-k', { repo: Q.repo, key: 'mc1', state: 'merged', detail: 'aaaaaaa' })).json()).changed === true && (await line()) === '✓ התקבל · מוזג (aaaaaaa)', await line());
      ok('merge card: a receipt is written once (a later refused does not overwrite merged)', (await (await c('/merge-receipt', 'push-k', { repo: Q.repo, key: 'mc1', state: 'refused', detail: 'x' })).json()).changed === false && (await line()) === '✓ התקבל · מוזג (aaaaaaa)');
      await c('/answer', OWN, { repo: Q.repo, key: 'mc2', answer: 'מאשר מיזוג', via: 'console' }); await c('/merge-receipt', 'push-k', { repo: Q.repo, key: 'mc2', state: 'refused', detail: 'הגרסה השתנתה' });
      const l2 = (await (await c('/questions?state=answered', 'read-k')).json()).questions.find(x => x.key === 'mc2');
      ok("merge card: receipt 'refused' shows the reason", srt([l2], Date.now()).answered[0].line === '✗ התקבל · נדחה: הגרסה השתנתה');
      await c('/answer', OWN, { repo: Q.repo, key: 'mc3', answer: 'לא עכשיו', via: 'console' });
      ok("merge card: 'not now' is received with no merge wording", srt([(await (await c('/questions?state=answered', 'read-k')).json()).questions.find(x => x.key === 'mc3')], Date.now()).answered[0].line === '✓ התקבל: לא עכשיו');
      ok('merge card: a plain answered question keeps its old line', srt([done[0]], Date.now(), 1e15).answered[0].line === '✓ נענה: כן'); }
    ok('console: notice create + list', (await c('/notice', 'push-k', { repo: Q.repo, project: 'game', text_he: 'הודעה' })).status === 200 && (await (await c('/notices', 'read-k')).json()).notices[0].text_he === 'הודעה');
    { // #3401 the updates list shows owner-facing kinds only: agent alarms (the alarm push line, ALARM / NEEDS-ATTENTION / WATCHDOG) are not listed
      for (const text_he of ['\u26a0\ufe0f \u05d4\u05ea\u05e8\u05d0\u05d4: USAGE-IDLE', 'ALARM (usage): IDLE 2 of 4 lanes busy', 'NEEDS-ATTENTION: x', 'WATCHDOG: window issue-9 stopped', '\u05d4\u05d0\u05ea\u05e8 \u05e2\u05d5\u05d3\u05db\u05df']) await c('/notice', 'push-k', { repo: Q.repo, project: 'game', text_he });
      const shown = (await (await c('/notices', 'read-k')).json()).notices.map(n => n.text_he);
      ok('console notices: agent alarms are not in the updates list, an owner-facing update is', shown.includes('\u05d4\u05d0\u05ea\u05e8 \u05e2\u05d5\u05d3\u05db\u05df') && shown.includes('\u05d4\u05d5\u05d3\u05e2\u05d4') && !shown.some(x => /ALARM|NEEDS-ATTENTION|WATCHDOG|USAGE-IDLE/.test(x)), shown.join(' | ')); }
    ok('console: no key configured -> 403', (await m.default.fetch(new Request('https://oren.test/api/console/questions', { headers: { 'x-console-key': 'x' } }), { ...cenv, CONSOLE_READ_KEY: undefined })).status === 403);
    // #873 the console page: html + manifest from the worker, no data in the page, the same pure sort function as the card
    { const pg = await m.default.fetch(new Request('https://oren.test/console'), cenv), h = await pg.text();
      ok('console page: /console serves RTL Hebrew html, no-cache, phone viewport, manifest link', pg.status === 200 && /text\/html/.test(pg.headers.get('content-type')) && /dir="rtl"/.test(h) && /viewport/.test(h) && /rel="manifest" href="\/console.webmanifest"/.test(h) && pg.headers.get('cache-control') === 'no-cache');
      ok('console page: holds no key and no data (keys come from the browser), and has no unreplaced marker', !/push-k|read-k|ans-k/.test(h) && !h.includes('/*SORT*/') && /function conSortCollapse/.test(h));
      ok('console page: ⭐ מומלץ, תשובה אחרת, פרטים נוספים, שער מיזוג, חוסם, נענו, עדכונים, כבר נענה', ['⭐', 'תשובה אחרת', 'פרטים', 'אישור מיזוג', 'חוסם:', 'נענו', 'עדכונים', 'כבר נענה', 'ההמלצה', 'למה זה אצלך (לא מאושר אוטומטית)', 'מה זה חוסם', 'לא עכשיו', 'עשיתי, לבדוק', 'צעד שלך', 'אין סיבה רשומה'].every(t => h.includes(t)));
      ok('console page: the answer goes through /api/console/answer and the list through /api/console/questions', h.includes("api('answer'") && h.includes('questions?state=all'));
      ok('console page: /console/ also works, no extra panels (one page, no external scripts)', (await m.default.fetch(new Request('https://oren.test/console/'), cenv)).status === 200 && !/<script[^>]+src=/.test(h));
      const mn = await m.default.fetch(new Request('https://oren.test/console.webmanifest'), cenv), mj = JSON.parse(await mn.text());
      ok('console manifest: installs (name, start_url /console, standalone, icons, RTL)', mn.status === 200 && /manifest\+json/.test(mn.headers.get('content-type')) && mj.start_url === '/console' && mj.display === 'standalone' && mj.dir === 'rtl' && mj.icons.length === 2 && mj.name.length > 0);
      { const sw = await m.default.fetch(new Request('https://oren.test/sw.js'), cenv), t = await sw.text();   // #3965 the page registers /sw.js: this site must serve it (it answered 404, so 'לא הצלחתי להפעיל התראות')
        ok('#3965 /sw.js is served by the console site: javascript, shows one notification on a push, a tap opens /console', sw.status === 200 && /javascript/.test(sw.headers.get('content-type')) && /addEventListener\('push'/.test(t) && /showNotification/.test(t) && /notificationclick/.test(t) && /\/console/.test(t) && sw.headers.get('cache-control') === 'no-cache');
        const pg2 = await (await m.default.fetch(new Request('https://oren.test/console'), cenv)).text();
        ok('#3965 the notifications error says which step failed (permission, service worker, subscribe, send to the site)', ['permission', 'worker', 'subscribe', 'server'].every(s => pg2.includes("step='" + s + "'") && pg2.includes(s + ":'")) && pg2.includes('pushFail(step,e)') && !/>לא הצלחתי להפעיל התראות</.test(pg2)); } } }
  // #879 Web Push for new owner questions: subscription stored, one push per new question (no payload, VAPID), none for notices / updates / answered ones, dead endpoints dropped
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:'); const cr = require('crypto');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const kp = cr.generateKeyPairSync('ec', { namedCurve: 'prime256v1' }), jwk = kp.privateKey.export({ format: 'jwk' });
    const b64u = b => Buffer.from(b).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    const PUB = b64u(Buffer.concat([Buffer.from([4]), Buffer.from(jwk.x, 'base64url'), Buffer.from(jwk.y, 'base64url')]));
    const penv = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_PUSH_KEY: 'push-k', CONSOLE_READ_KEY: 'read-k', CONSOLE_WATCH_KEY: 'watch-k', CONSOLE_ANSWER_KEY: 'ans-k', VAPID_PUBLIC_KEY: PUB, VAPID_PRIVATE_KEY: jwk.d, VAPID_SUBJECT: 'mailto:ops@example.test' };
    const c = (u, key, body, method, e) => m.default.fetch(new Request('https://oren.test/api/console' + u, { method: method || (body ? 'POST' : 'GET'), headers: key ? { 'x-console-key': key } : {}, body: body ? JSON.stringify(body) : undefined }), e || penv);
    const sent = []; let pushStatus = 201; const keepFetch = globalThis.fetch;
    globalThis.fetch = async (u, o) => { sent.push({ u: String(u), o: o || {} }); return new Response('', { status: pushStatus }); };
    const SUB = n => ({ endpoint: 'https://push.example.test/send/' + n, keys: { p256dh: 'BP' + n, auth: 'au' + n } });
    // #3424 the owner's phone subscribes with its login session (cookie + our own Origin); the read key can no longer subscribe
    const SESS = 'a'.repeat(64); await c('/vapid-key', 'read-k'); sq.prepare('INSERT OR REPLACE INTO con_sessions(hash,at,exp) VALUES(?,?,?)').run(require('crypto').createHash('sha256').update(SESS).digest('hex'), Date.now(), Date.now() + 864e5);
    const own = (body, e) => m.default.fetch(new Request('https://oren.test/api/console/push-subscribe', { method: 'POST', headers: { cookie: 'con_sess=' + SESS, origin: 'https://oren.test' }, body: JSON.stringify(body) }), e || penv);
    const Q = { repo: 'igalgerman/a', key: 'p1', project: 'game', issue: 879, text_he: 'שאלה?', options: ['כן', 'לא'] };
    ok('push: the page asks the public VAPID key with the read key; a wrong key is refused', (await (await c('/vapid-key', 'read-k')).json()).key === PUB && (await c('/vapid-key', 'bad')).status === 403 && (await c('/vapid-key', 'push-k')).status === 403);
    ok('push: no VAPID secret configured -> key null (the page shows no button), no subscribe', (await (await c('/vapid-key', 'read-k', null, null, { ...penv, VAPID_PRIVATE_KEY: undefined })).json()).key === null);
    ok('push: subscribe stores the subscription (the owner session); a bad key, the push key and the READ key are refused (#3424)', (await own(SUB(1))).status === 200 && (await c('/push-subscribe', 'bad', SUB(2))).status === 403 && (await c('/push-subscribe', 'push-k', SUB(2))).status === 403 && (await c('/push-subscribe', 'read-k', SUB(2))).status === 403 && sq.prepare('SELECT COUNT(*) n FROM push_subs').get().n === 1);
    ok('push #3424: the dedicated subscribe key subscribes; with no key set on the site nothing does', (await c('/push-subscribe', 'sub-k', SUB(90), null, { ...penv, CONSOLE_SUBSCRIBE_KEY: 'sub-k' })).status === 200 && (await c('/push-subscribe', 'sub-k', SUB(91))).status === 403 && sq.prepare('SELECT COUNT(*) n FROM push_subs_key').get().n === 1 && sq.prepare('SELECT COUNT(*) n FROM push_subs').get().n === 1);
    sq.exec('DELETE FROM push_subs_key');
    await own(SUB(1)); await own(SUB(2));
    ok('push: the same endpoint is one row; a second device is a second row', sq.prepare('SELECT COUNT(*) n FROM push_subs').get().n === 2);
    ok('push: a bad subscription (http endpoint, missing keys) is refused', (await own({ endpoint: 'http://push.example.test/x', keys: { p256dh: 'a', auth: 'b' } })).status === 400 && (await own({ endpoint: 'https://push.example.test/x' })).status === 400 && sq.prepare('SELECT COUNT(*) n FROM push_subs').get().n === 2);
    sent.length = 0;
    ok('push: a new question is created', (await (await c('/question', 'push-k', Q)).json()).created === true);
    ok('push: one push per subscription for the new question, to its endpoint, no body', sent.length === 2 && sent.map(x => x.u).sort().join() === SUB(1).endpoint + ',' + SUB(2).endpoint && sent.every(x => x.o.method === 'POST' && !x.o.body), JSON.stringify(sent.map(x => x.u)));
    { const h = sent[0].o.headers, hv = k => h[k] || h[k.toLowerCase()] || (h.get && h.get(k)), au = hv('authorization') || hv('Authorization');
      const mm = /^vapid t=([\w-]+)\.([\w-]+)\.([\w-]+), k=([\w-]+)$/.exec(au || ''), claims = mm ? JSON.parse(Buffer.from(mm[2], 'base64url')) : {};
      ok('push: VAPID header: k is the public key, the JWT is ES256 signed by the private key, aud = the push service, exp within a day', !!mm && mm[4] === PUB && JSON.parse(Buffer.from(mm[1], 'base64url')).alg === 'ES256' && claims.aud === 'https://push.example.test' && claims.exp > Date.now() / 1000 && claims.exp <= Date.now() / 1000 + 86400 && claims.sub === 'mailto:ops@example.test' && cr.verify('sha256', Buffer.from(mm[1] + '.' + mm[2]), { key: kp.publicKey, dsaEncoding: 'ieee-p1363' }, Buffer.from(mm[3], 'base64url')), au);
      ok('push: asks for a short life (TTL) so an old question is not delivered days later', Number(hv('TTL') || hv('ttl')) > 0 && Number(hv('TTL') || hv('ttl')) <= 86400);
      ok('push: urgency high (a sleeping phone gets it at once) and kept a day for a phone that was off', hv('urgency') === 'high' && Number(hv('ttl')) === 86400); }
    sent.length = 0;
    await c('/question', 'push-k', { ...Q, text_he: 'שאלה מעודכנת?' });
    ok('push: the same question pushed again (an update) sends nothing', sent.length === 0);
    await c('/notice', 'push-k', { repo: Q.repo, project: 'game', text_he: 'עדכון' });
    ok('push: a notice sends nothing', sent.length === 0);
    await c('/notice', 'push-k', { repo: Q.repo, project: 'game', text_he: 'צעד מחכה', ring: true });
    ok('push: a notice with ring (a step that needs him now) rings every phone once', sent.length === 2); sent.length = 0;
    { const r = await m.default.fetch(new Request('https://oren.test/api/console/answer', { method: 'POST', headers: { cookie: 'con_sess=' + SESS, origin: 'https://oren.test' }, body: JSON.stringify({ repo: Q.repo, key: 'p1', answer: 'כן' }) }), penv); if (r.status !== 200) ok('push: the answer is taken', false, String(r.status)); }
    await c('/question', 'push-k', { ...Q, text_he: 'שוב' });
    ok('push: nothing after the question was answered', sent.length === 0);
    sent.length = 0; pushStatus = 410;
    await c('/question', 'push-k', { ...Q, key: 'p2' });
    ok('push: a dead endpoint (410) is dropped from the list', sent.length === 2 && sq.prepare('SELECT COUNT(*) n FROM push_subs').get().n === 0);
    sent.length = 0; pushStatus = 201; await c('/question', 'push-k', { ...Q, key: 'p3' });
    ok('push: no subscription left -> no call, the question is still created', sent.length === 0 && sq.prepare("SELECT COUNT(*) n FROM questions WHERE key='p3'").get().n === 1);
    await own(SUB(3)); sent.length = 0; pushStatus = 500;
    ok('push: a failing push service never fails the question', (await c('/question', 'push-k', { ...Q, key: 'p4' })).status === 200 && sent.length === 1 && sq.prepare('SELECT COUNT(*) n FROM push_subs').get().n === 1);
    { // #3424 junk subscriptions (made with the dedicated key) can never crowd the owner out of the limit of 20
      sq.exec('DELETE FROM push_subs; DELETE FROM push_subs_key'); const kenv = { ...penv, CONSOLE_SUBSCRIBE_KEY: 'sub-k' };
      await own(SUB(500)); for (let i = 0; i < 30; i++) await c('/push-subscribe', 'sub-k', SUB(600 + i), null, kenv);
      sent.length = 0; pushStatus = 201; await c('/question', 'push-k', { ...Q, key: 'p7' });
      // #2293 flaky (Q6): count only the push-service calls and let a late send settle (a stray fetch of another task, or a send still in flight on a loaded runner, made the count differ)
      for (let w = 0; w < 50 && sent.filter(x => x.u.startsWith('https://push.example.test/')).length < 20; w++) await new Promise(r => setTimeout(r, 40));
      const ps = sent.filter(x => x.u.startsWith('https://push.example.test/'));
      ok('push #3424: with 30 junk subscriptions the owner still gets the push, and at most 20 are sent', ps.length === 20 && ps.some(x => x.u.endsWith('/send/500')), 'sent=' + ps.length + ' of ' + sent.length);   // #2160 not sent[0]: the sends run in parallel after an async signature, so their order is not fixed (it made this test flaky)
      sq.exec('DELETE FROM push_subs; DELETE FROM push_subs_key'); }
    sent.length = 0; const noKeys = { ...penv, VAPID_PRIVATE_KEY: undefined }; await c('/question', 'push-k', { ...Q, key: 'p5' }, null, noKeys);
    ok('push: no VAPID secret -> no push, the question is still created', sent.length === 0 && sq.prepare("SELECT COUNT(*) n FROM questions WHERE key='p5'").get().n === 1);
    ok('push: the migration file creates the table and is idempotent', (() => { const f = require('fs').readFileSync(path.join(L.ROOT, 'cf', 'migrations', '0008_push_subs.sql'), 'utf8'); sq.exec(f); sq.exec(f); return /push_subs/.test(f); })());
    // #866 the silent-PC alarm: the console push age is the PC's beat; ONE notice + push when it is 30 min old, ONE 'back' when it pushes again, nothing in between (fake clock)
    { const PW = (await import('data:text/javascript,' + encodeURIComponent('export default ' + /function conPcSilence[\s\S]*?(?=\n\/\* end conPcSilence)/.exec(require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'))[0]))).default;
      const MIN = 6e4, T = 1e12, M30 = 30 * MIN;
      ok('pc-watch pure: no push ever seen -> nothing (unknown is not silent)', PW(T, null, null, M30) === 'no');
      ok('pc-watch pure: a push 10 min ago -> nothing', PW(T, T - 10 * MIN, null, M30) === 'no');
      ok('pc-watch pure: 29 min 59 s -> nothing, 30 min -> send', PW(T, T - M30 + 1000, null, M30) === 'no' && PW(T, T - M30, null, M30) === 'send');
      ok('pc-watch pure: a PC that restarted and pushes nothing for 12 h (nobody signed in) -> send', PW(T, T - 12 * 60 * MIN, null, M30) === 'send');
      const sil = { kind: 'silent', at: T };
      ok('pc-watch pure: inside one episode there is no repeat (5 min, 3 h, 24 h later)', [5 * MIN, 180 * MIN, 1440 * MIN].every(d => PW(T + d, T - 31 * MIN, sil, M30) === 'no'));
      ok('pc-watch pure: the PC pushes again after the notice -> ONE back', PW(T + 50 * MIN, T + 49 * MIN, sil, M30) === 'back');
      ok('pc-watch pure: after back, fresh pushes -> nothing; silent again 30 min later -> a new send', PW(T + 60 * MIN, T + 59 * MIN, { kind: 'back', at: T + 50 * MIN }, M30) === 'no' && PW(T + 120 * MIN, T + 89 * MIN, { kind: 'back', at: T + 50 * MIN }, M30) === 'send'); }
    // #866 the push has no text, so the phone shows the service worker's fallback: for 'PC silent' / 'PC back' it must NOT say a question waits
    { const vm = require('vm'), ev = {}, shown = [];
      const self = { addEventListener: (t, fn) => { ev[t] = fn; }, registration: { showNotification: async (t, o) => { shown.push({ t, o }); } }, clients: { matchAll: async () => [], openWindow: async () => {} }, location: { origin: 'https://oren.test' }, skipWaiting() {}, navigator: {} };
      vm.runInNewContext(require('fs').readFileSync(path.join(L.ROOT, 'cf', 'public', 'sw.js'), 'utf8'), { self, caches: {}, fetch: async () => {}, URL, Response, setTimeout, location: self.location });
      let waited; ev.push({ waitUntil: p => { waited = p; } }); await waited;
      ok('pc-watch push: the line the phone shows for a console push does not say "question" (silent PC / back arrive through it)', shown.length === 1 && !/שאלה/.test(shown[0].t + ' ' + shown[0].o.body) && !/קונסולה/.test(shown[0].t + shown[0].o.body)); }
    { sq.exec('DELETE FROM push_subs; DELETE FROM console_state; DELETE FROM notices'); await own(SUB(1)); await own(SUB(2)); sent.length = 0; pushStatus = 201;
      const wd = (key, e) => c('/pc-watch', key, null, null, e), notes = () => sq.prepare("SELECT project,text_he FROM notices WHERE project LIKE 'pcwatch%' ORDER BY id").all();
      const setAt = ms => sq.prepare('UPDATE console_state SET at=?').run(ms);
      // #5567 flaky (Q6): the episode is decided by 'last push > notice time', so this block owns the clock and never asks the runner's (a stepped or stalled clock failed it)
      const realNow = Date.now; let clock = realNow(); Date.now = () => clock;
      try {
        ok('pc-watch api: only its own watch key opens it (the read key gets 403)', (await wd(null)).status === 403 && (await wd('bad')).status === 403 && (await wd('push-k')).status === 403 && (await wd('ans-k')).status === 403 && (await wd('read-k')).status === 403 && (await wd('watch-k', { ...penv, CONSOLE_WATCH_KEY: undefined })).status === 403);
        ok('pc-watch api #5520: the outside clock has its own key; with none set it opens nothing', (await wd('clock-k', { ...penv, CONSOLE_CLOCK_KEY: 'clock-k' })).status === 200 && (await wd('clock-k')).status === 403);
        { const pw = await m.default.fetch(new Request('https://oren.test/api/console/pc-watch', { method: 'POST', headers: { 'x-console-key': 'watch-k' } }), penv); ok('pc-watch api: a POST with an empty body is not 400', pw.status === 200); }
        ok('pc-watch api: no console push in the table -> no verdict, no push', (await (await wd('watch-k')).json()).action === 'no' && sent.length === 0);
        sq.prepare("INSERT INTO console_state(project,repo,json,at) VALUES('infra','o/r','{}',?)").run(Date.now() - 10 * 6e4);
        ok('pc-watch api: PC pushed 10 min ago -> nothing', (await (await wd('watch-k')).json()).action === 'no' && sent.length === 0 && notes().length === 0);
        setAt(clock - 31 * 6e4);
        const r1 = await (await wd('watch-k')).json();
        ok('pc-watch api: 31 min without a push -> ONE notice and one push per device (no body), from outside the PC', r1.action === 'send' && sent.length === 2 && sent.every(x => !x.o.body) && notes().length === 1 && /המחשב/.test(notes()[0].text_he) && !/\d/.test(notes()[0].text_he.replace(/30/g, '')));
        sent.length = 0; setAt(clock - 5 * 36e5);
        const again = [await (await wd('watch-k')).json(), await (await wd('watch-k')).json()];
        ok('pc-watch api: asked again while still silent (also 5 h on) -> no second notice, no push', again.every(x => x.action === 'no') && sent.length === 0 && notes().length === 1);
        clock += 6e4; setAt(clock); sent.length = 0;   // the PC pushes again, one minute later
        const r2 = await (await wd('watch-k')).json();
        ok('pc-watch api: the PC pushes again -> ONE back line and one push', r2.action === 'back' && sent.length === 2 && notes().length === 2 && notes()[1].project === 'pcwatch-back');
        sent.length = 0; const r3 = await (await wd('watch-k')).json();
        ok('pc-watch api: after back nothing repeats', r3.action === 'no' && sent.length === 0 && notes().length === 2);
        setAt(clock - 40 * 6e4); sent.length = 0;
        ok('pc-watch api: a second silence is a new episode with its own notice', (await (await wd('watch-k')).json()).action === 'send' && notes().length === 3 && sent.length === 2);
        sq.exec('DELETE FROM notices'); setAt(clock - 40 * 6e4); sent.length = 0;
        const race = await Promise.all([wd('watch-k'), wd('watch-k')]);
        const rj = await Promise.all(race.map(x => x.json()));
        ok('pc-watch api: two callers at once still give ONE notice and one send', notes().length === 1 && rj.filter(x => x.action === 'send').length === 1, JSON.stringify(rj));
        // a real race: the second caller read the table BEFORE the first one inserted (stale read) -> the guarded insert refuses, no push, 'raced'
        { sent.length = 0; let stale = true; const sdb = { ...penv.DB, prepare: q => { const s0 = st(q); return /ORDER BY id DESC LIMIT 1/.test(q) && /pcwatch/.test(q) ? { first: async () => { if (stale) { stale = false; return null; } return s0.first(); } } : s0; } };
          const rr = await (await wd('watch-k', { ...penv, DB: sdb })).json();
          ok('pc-watch api: a stale read (another caller wrote first) -> the guarded insert writes nothing, no push, says raced', rr.raced === true && rr.action === 'no' && notes().length === 1 && sent.length === 0, JSON.stringify(rr)); }
        ok('pc-watch api: the pc-watch notices are plain notices (listed for the console page)', (await (await c('/notices', 'read-k')).json()).notices.some(n => n.project === 'pcwatch-silent'));
        sq.exec('DELETE FROM push_subs'); sq.exec('DELETE FROM notices'); setAt(clock - 40 * 6e4); sent.length = 0;
        ok('pc-watch api: no VAPID secret or no device -> the notice is still written, nothing breaks', (await (await wd('watch-k')).json()).action === 'send' && sent.length === 0 && notes().length === 1);
      } finally { Date.now = realNow; } }
    { // #6671 the silent-PC alarm finds its own rows through the index on (project,id), also on a database made by the migrations only
      const seen = [], prep = sq.prepare.bind(sq); sq.prepare = q => { if (/FROM notices WHERE project IN/.test(q)) seen.push(q); return prep(q); };
      sq.exec('DELETE FROM notices'); sq.prepare("UPDATE console_state SET at=?").run(Date.now() - 40 * 6e4);
      await c('/pc-watch', 'watch-k'); sq.prepare = prep;
      const plan = (db, q) => db.prepare('EXPLAIN QUERY PLAN ' + q).all(...Array((q.match(/\?/g) || []).length).fill(1)).map(r => r.detail).join(' | ');
      const uses = db => seen.filter(q => /^SELECT/.test(q)).every(q => /SEARCH notices USING (COVERING )?INDEX idx_notices_project/.test(plan(db, q)));
      ok('#6671 pc-watch: its notices read uses idx_notices_project (CON_SQL)', seen.some(q => /^SELECT/.test(q)) && uses(sq), seen.map(q => plan(sq, q)).join(' ;; '));
      const mdir = path.join(L.CON, 'migrations'), m26 = new DatabaseSync(':memory:'), sqlOf = f => require('fs').readFileSync(path.join(mdir, f), 'utf8');
      m26.exec(sqlOf('0002_console.sql')); m26.exec(sqlOf('0026_notices_project_index.sql')); m26.exec(sqlOf('0026_notices_project_index.sql'));
      ok('#6671 migration 0026: runs twice and the pc-watch read uses its index', uses(m26), seen.map(q => plan(m26, q)).join(' ;; ')); }
    // the service worker: one visible notification per push (browsers require it), tapping it opens the game (#6122)
    { const vm = require('vm'), ev = {}, shown = [], opened = [], focused = [];
      const self = { addEventListener: (t, fn) => { ev[t] = fn; }, registration: { showNotification: async (t, o) => { shown.push({ t, o }); } }, clients: { matchAll: async () => [], openWindow: async u => { opened.push(u); } }, location: { origin: 'https://oren.test' }, skipWaiting() {}, navigator: {} };
      vm.runInNewContext(require('fs').readFileSync(path.join(L.ROOT, 'cf', 'public', 'sw.js'), 'utf8'), { self, caches: {}, fetch: async () => {}, URL, Response, setTimeout, location: self.location });
      let waited; ev.push && ev.push({ waitUntil: p => { waited = p; } }); await waited;
      ok('push: sw.js shows one Hebrew notification for a push (tag, no personal text)', !!ev.push && shown.length === 1 && /[֐-׿]/.test(shown[0].t) && !!shown[0].o.tag);
      let closed = 0, w2; ev.notificationclick && ev.notificationclick({ notification: { close: () => { closed++; }, data: { url: '/console' } }, waitUntil: p => { w2 = p; } }); await w2;
      ok('push: tapping a notification of the game site closes it and opens the game, never the console address (#6122)', closed === 1 && opened[0] === '/'); }
    { const o = require('child_process').execFileSync('node', [path.join(L.ROOT, 'cf', 'tools', 'vapid_keys.js')], { encoding: 'utf8' }), kv2 = Object.fromEntries(o.trim().split('\n').map(l => l.split('=')));
      const e2 = { ...penv, VAPID_PUBLIC_KEY: kv2.VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY: kv2.VAPID_PRIVATE_KEY }; sent.length = 0; pushStatus = 201; await own(SUB(4), e2);
      await c('/question', 'push-k', { ...Q, key: 'p6' }, null, e2);
      ok('push: tools/vapid_keys.js prints a pair the worker signs with (65-byte public, 32-byte private)', Buffer.from(kv2.VAPID_PUBLIC_KEY, 'base64url').length === 65 && Buffer.from(kv2.VAPID_PRIVATE_KEY, 'base64url').length === 32 && sent.some(x => /^vapid t=/.test(String((x.o.headers || {}).authorization))) ); }
    globalThis.fetch = keepFetch; }
  // #1110 GitHub webhook receiver: HMAC checked, one small row per delivery (no payload), the PC reads rows with the read key
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:'); const cr = require('crypto');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const genv = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, GH_WEBHOOK_SECRET: 'whsec', CONSOLE_READ_KEY: 'read-k' };
    const hook = (body, o = {}, e = genv) => { const raw = typeof body === 'string' ? body : JSON.stringify(body);
      const sig = o.sig === undefined ? 'sha256=' + cr.createHmac('sha256', 'whsec').update(raw).digest('hex') : o.sig;
      return m.default.fetch(new Request('https://oren.test/api/gh-webhook', { method: 'POST', headers: { 'x-github-event': o.ev || 'issues', 'x-github-delivery': o.dl || 'd-1', ...(sig ? { 'x-hub-signature-256': sig } : {}) }, body: raw }), e); };
    const evs = (since, k = 'read-k') => m.default.fetch(new Request('https://oren.test/api/gh-events?since=' + since, { headers: { 'x-console-key': k } }), genv);
    const pay = { action: 'opened', issue: { number: 7, title: 'secret title', body: 'private words' }, repository: { full_name: 'o/r' } };
    ok('webhook: no signature -> 401', (await hook(pay, { sig: '' })).status === 401);
    ok('webhook: wrong signature -> 401', (await hook(pay, { sig: 'sha256=' + '0'.repeat(64) })).status === 401);
    ok('webhook: no secret configured -> 503', (await hook(pay, {}, { ...genv, GH_WEBHOOK_SECRET: undefined })).status === 503);
    ok('webhook: nothing stored by a refused call', (await (await evs(0)).json()).events.length === 0);
    ok('webhook: good signature stored', (await hook(pay)).status === 200);
    await hook(pay);   /* same delivery id again (GitHub redelivery) */
    const pr9 = { action: 'closed', pull_request: { number: 9 }, repository: { full_name: 'o/r' } }, tot = () => Number(sq.prepare('SELECT total_changes() n').get().n), t9 = tot();
    ok('#5818 webhook: an event less than a minute after the last stored one is taken (200) and writes no row', (await hook(pr9, { ev: 'pull_request', dl: 'd-2' })).status === 200 && tot() === t9 && sq.prepare('SELECT COUNT(*) n FROM gh_events').get().n === 1);
    sq.exec('UPDATE gh_events SET at=at-61000');
    await hook(pr9, { ev: 'pull_request', dl: 'd-2' });   /* a minute later the next one is stored */
    const got = (await (await evs(0)).json()).events;
    ok('webhook: redelivery stored once; fields event/repo/action/number', got.length === 2 && got[0].event === 'issues' && got[0].repo === 'o/r' && got[0].action === 'opened' && got[0].num === 7 && got[1].num === 9, JSON.stringify(got));
    ok('webhook: the payload text is never stored', !JSON.stringify(sq.prepare('SELECT * FROM gh_events').all()).includes('private words'));
    ok('events: since=<id> returns only newer rows', (await (await evs(got[0].id)).json()).events.length === 1);
    ok('events: wrong read key -> 403', (await evs(0, 'nope')).status === 403);
    ok('webhook: GET on the receiver -> 405', (await m.default.fetch(new Request('https://oren.test/api/gh-webhook'), genv)).status === 405); }
  // ----- #5709 the one-time copy route is gone: the push key cannot write an answered row through any route -----
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const ienv = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk' };
    const go = (p, o) => m.default.fetch(new Request('https://sw.test/api/console/' + p, { method: 'POST', headers: { 'x-console-key': 'pk' }, body: JSON.stringify(o) }), ienv);
    const q = { repo: 'o/r', key: 'q1', text_he: 'שאלה', options: ['כן'], asked_at: 1000, answer: 'כן', answered_at: 2000, via: 'console' };
    const s = [(await go('import', { questions: [q] })).status, (await go('question', q)).status], row = sq.prepare("SELECT answer,answered_at,via FROM questions WHERE key='q1'").get();
    ok('#5709 the copy route is gone (404), and a question pushed with an answer in it is stored open', s.join() === '404,200' && row.answer === null && row.answered_at === null && row.via === null, s.join() + JSON.stringify(row)); }
  // ----- #3730 push-count: how many phones are subscribed on THIS site (the owner to-do closes only when he turned notifications on here) -----
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const penv = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk' };
    const pc = (k, mt) => m.default.fetch(new Request('https://sw.test/api/console/push-count', { method: mt || 'GET', headers: { 'x-console-key': k }, ...(mt ? { body: '{}' } : {}) }), penv);
    ok('push-count: no key / the push key -> 403, POST -> 405', (await pc('')).status === 403 && (await pc('pk')).status === 403 && (await pc('rk', 'POST')).status === 405);
    ok('push-count: 0 on a new site', (await (await pc('rk')).json()).n === 0);
    sq.prepare("INSERT INTO push_subs(endpoint,p256dh,auth,at) VALUES('https://push.example/secret-endpoint','k','a',1)").run();
    const j = await (await pc('rk')).text(); ok('push-count: counts one subscription and shows no endpoint or key', JSON.parse(j).n === 1 && !/secret-endpoint/.test(j)); }
  // ----- #5728 key store: a write-only door with its own token; allow-listed names only, encrypted in the database, no route gives a value back -----
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const TOKEN = 'cst_' + 't'.repeat(40), V1 = 'ck_' + 'a'.repeat(40), V2 = 'ck_' + 'b'.repeat(40), SEAL = 'seal-secret-1';
    const kenv = { DB: { prepare: st, exec: async q => { sq.exec(q); } }, CONSOLE_STORE_TOKEN: TOKEN, CONSOLE_STORE_SEAL: SEAL, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk', CONSOLE_ANSWER_KEY: 'ak', CONSOLE_SIGN_KEY: 'sk', FACTORY_READ_KEY: 'fk', JOURNAL_READ_KEY: 'jr', JOURNAL_ADD_KEY: 'ja' };
    const seen = [];   // the text of every answer in this block: no key value may ever be in one
    const go = async (p, k, o, e, mt) => { const r = await m.default.fetch(new Request('https://sw.test' + p, { method: mt || 'POST', headers: { ...(k ? { 'x-console-key': k } : {}) }, ...(mt === 'GET' ? {} : { body: JSON.stringify(o || {}) }) }), e || kenv); const t = await r.text(); seen.push(t); let j = null; try { j = JSON.parse(t); } catch (x) {} return { status: r.status, j }; };
    const put = (o, k, e) => go('/api/console/key-store', k === undefined ? TOKEN : k, o, e), W = 'CONSOLE_WATCH_KEY', S = 'CONSOLE_SUBSCRIBE_KEY';
    const rows = () => sq.prepare('SELECT * FROM site_keys ORDER BY name').all();
    const watch = async (k, e) => (await go('/api/console/pc-watch', k, null, e)).status;
    ok('key-store: before anything is stored the watch door is shut', (await watch(V1)) === 403);
    { const st1 = []; for (const k of ['', 'wrong', 'pk', 'rk', 'ak', 'sk', 'fk']) st1.push((await put({ name: W, value: V1 }, k)).status);
      ok('key-store: only its own token opens it (no key, a wrong one and every other site key -> 403), nothing written', st1.every(x => x === 403) && rows().length === 0, st1.join()); }
    { const a = await put({ name: W, value: V1 }, TOKEN, { ...kenv, CONSOLE_STORE_TOKEN: undefined }), b = await put({ name: W, value: V1 }, TOKEN, { ...kenv, CONSOLE_STORE_SEAL: undefined });
      ok('key-store: without the token or the sealing secret on the site -> 503 "not set up", nothing written', a.status === 503 && b.status === 503 && /not set up/.test(a.j.error) && rows().length === 0); }
    { const names = ['CONSOLE_ANSWER_KEY', 'CONSOLE_SIGN_KEY', 'CONSOLE_STORE_TOKEN', 'CONSOLE_STORE_SEAL', 'CONSOLE_PUSH_KEY', 'GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET', 'OWNER_EMAIL', 'CONSOLE_OWNER_EMAIL', 'CONSOLE_MAIL_KEY', 'GH_WEBHOOK_SECRET', 'VAPID_PRIVATE_KEY', 'DB', 'ANYTHING_ELSE', 'constructor', '', null, 7, [W]], bad = [];
      for (const e of [kenv, { ...kenv, CONSOLE_ANSWER_KEY: undefined, CONSOLE_SIGN_KEY: undefined }]) for (const n of names) { const r = await put({ name: n, value: V1, replace: true }, TOKEN, e); if (r.status !== 400 || r.j.error !== 'name not allowed') bad.push(n + ':' + r.status); }
      ok('key-store: a name outside the allow list is refused; the answer key, the sign key, the sign-in secrets and the store\'s own two can never be stored or replaced', bad.length === 0 && rows().length === 0, bad.join()); }
    { const bad = []; for (const v of ['short', '', null, 5, 'x'.repeat(201), 'a b'.repeat(20), TOKEN]) { const r = await put({ name: W, value: v }); if (r.status !== 400) bad.push(String(v).slice(0, 5)); }
      ok('key-store: a weak or odd value, or the store token itself as a value (it would open another door), is refused', bad.length === 0 && rows().length === 0, bad.join()); }
    { const r = await put({ name: W, value: V1 }); ok('key-store: an allowed name is stored; the answer holds the name only', r.status === 200 && JSON.stringify(r.j) === JSON.stringify({ ok: true, name: W }), JSON.stringify(r.j)); }
    ok('key-store: the stored key opens its own door, another value does not, and it opens no other door', (await watch(V1)) === 200 && (await watch(V2)) === 403 && (await go('/api/console/questions', V1, null, null, 'GET')).status === 403 && (await go('/api/console/push-subscribe', V1, {})).status === 403);
    { const d = JSON.stringify(rows()), one = rows()[0]; ok('key-store: the database holds no readable value (encrypted with the site secret)', rows().length === 1 && one.name === W && !d.includes(V1) && !d.includes(Buffer.from(V1).toString('base64').slice(0, 30)), d); }
    ok('key-store: with another sealing secret (or none) the stored key opens nothing', (await watch(V1, { ...kenv, CONSOLE_STORE_SEAL: 'other' })) === 403 && (await watch(V1, { ...kenv, CONSOLE_STORE_SEAL: undefined })) === 403);
    { const sealed = rows()[0].sealed; sq.prepare('INSERT INTO site_keys(name,sealed,at) VALUES(?,?,1)').run(S, sealed);
      ok('key-store: a row copied to another name does not decrypt there', (await go('/api/console/push-subscribe', V1, {})).status === 403); sq.prepare('DELETE FROM site_keys WHERE name=?').run(S); }
    { const r = await put({ name: W, value: V2 }); ok('key-store: a stored key is never replaced by accident (409), only with replace:true', r.status === 409 && (await watch(V1)) === 200 && (await put({ name: W, value: V2, replace: true })).status === 200 && (await watch(V2)) === 200 && (await watch(V1)) === 403); }
    { const e = { ...kenv, CONSOLE_WATCH_KEY: 'site-watch' }, r = await put({ name: W, value: V1, replace: true }, TOKEN, e);
      ok('key-store: a site secret wins: the store refuses its name (409) and the door takes the site secret, not the stored key', r.status === 409 && (await watch('site-watch', e)) === 200 && (await watch(V2, e)) === 403); }
    { await put({ name: S, value: V1 }); const sub = { endpoint: 'https://push.example/1', keys: { p256dh: 'p', auth: 'a' } };
      ok('key-store: the subscribe key works from the store too', (await go('/api/console/push-subscribe', V1, sub)).status === 200 && (await go('/api/console/push-subscribe', V2, sub)).status === 403); }
    { const src = require('fs').readFileSync(L.WORKER, 'utf8'), paths = [...new Set(src.match(/\/api\/(?:console|gh)[\w-]*(?:\/[\w-]+)*/g))].filter(p => p !== '/api/console/key-store' && p !== '/api/console'), opened = [];
      for (const p of [...paths, '/mcp', '/oauth/token']) for (const mt of ['GET', 'POST']) { if (/\/auth\//.test(p)) continue; const r = await go(p, TOKEN, {}, null, mt); if (r.status === 200 || r.status === 201) opened.push(mt + ' ' + p); }
      ok('key-store: the token opens no other route of the site (' + paths.length + ' routes tried)', paths.length > 25 && opened.length === 0, opened.join());
      const leaks = []; for (const k of ['pk', 'rk', 'ak', 'fk', 'jr', 'ja']) for (const p of paths) for (const mt of ['GET', 'POST']) await go(p, k, {}, null, mt);
      for (const v of [V1, V2, TOKEN, SEAL, ...rows().map(r => r.sealed)]) if (seen.some(t => t.includes(v))) leaks.push(v.slice(0, 4));
      ok('key-store: no answer of any route, with any key, holds a value (' + seen.length + ' answers read); GET on the store -> 405', leaks.length === 0 && (await go('/api/console/key-store', TOKEN, null, null, 'GET')).status === 405, leaks.join()); }
    { const mg = require('fs').readFileSync(path.join(L.CON, 'migrations', '0021_site_keys.sql'), 'utf8'), d = new DatabaseSync(':memory:'); d.exec(mg); d.exec(mg);
      ok('key-store migration 0021: runs twice, the same columns as the worker makes', JSON.stringify(d.prepare('PRAGMA table_info(site_keys)').all()) === JSON.stringify(sq.prepare('PRAGMA table_info(site_keys)').all())); } }
  // #6442 the database rows brake: POST /api/console/brake (push key) until the 00:00 UTC reset; the card, the console state and the diary then answer from a 15 min cache; the owner's answer is never slowed
  { const { DatabaseSync } = require('node:sqlite'); const sq = new DatabaseSync(':memory:');
    const st = sql => { let a = []; return { bind(...x) { a = x; return this; }, async run() { const r = sq.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; }, async all() { return { results: sq.prepare(sql).all(...a) }; }, async first() { return sq.prepare(sql).get(...a) || null; } }; };
    const reads = [], benv = { DB: { prepare: q => { reads.push(q); return st(q); }, exec: async q => { sq.exec(q); } }, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk', CONSOLE_ANSWER_KEY: 'ak', CONSOLE_SIGN_KEY: 'sk', FACTORY_READ_KEY: 'fk', JOURNAL_READ_KEY: 'jr' };
    for (const f of require('fs').readdirSync(path.join(L.CON, 'migrations')).sort()) sq.exec(require('fs').readFileSync(path.join(L.CON, 'migrations', f), 'utf8'));
    const realNow = Date.now, T0 = Date.UTC(2031, 4, 5, 10, 0, 0), RESET = Date.UTC(2031, 4, 6); let now = T0; Date.now = () => now;
    try {
      const go = async (p, k, o) => { const r = await m.default.fetch(new Request('https://br.test' + p, { method: o ? 'POST' : 'GET', headers: k ? { 'x-console-key': k } : {}, ...(o ? { body: JSON.stringify(o) } : {}) }), benv); let j = null; try { j = await r.json(); } catch (x) {} return { status: r.status, j }; };
      const q = key => ({ repo: 'o/r', key, text_he: 'שאלה ' + key, options: ['כן', 'לא'] });
      await go('/api/console/question', 'pk', q('one'));
      const stateOf = async () => { await go('/api/console/state', 'pk', { project: 'p1', repo: 'o/r', state: { open: { P1: 1 } } }); };
      await stateOf();
      // the reads that the factory makes: how many times each table is read over two polls 2 minutes apart
      const PATHS = [['state', '/api/console/state', 'rk', /FROM console_state/], ['diary', '/api/console/events', 'jr', /FROM events/], ['journal', '/api/console/journal', 'jr', /FROM journal_adds/], ['factory', '/api/console/factory', 'fk', /FROM console_state/]];
      const twice = async (p, k, re, gap) => { reads.length = 0; const a = await go(p, k); now += gap; const b = await go(p, k); return [a.status, b.status, reads.filter(x => re.test(x)).length]; };
      const card = async () => { reads.length = 0; const r = await m.default.fetch(new Request('https://br.test/api/console/questions?state=open', { headers: { 'x-console-key': 'rk' } }), benv); await r.text(); return r.status; };
      const free = {}; for (const [n, p, k, re] of PATHS) { now += 3600e3; free[n] = (await twice(p, k, re, 120e3))[2]; }
      ok('brake off: state, diary, journal and factory reads two minutes apart each read the database again', PATHS.every(([n]) => free[n] >= 2), JSON.stringify(free));
      ok('brake: only the push key switches it (read, answer or no key -> 403), a bad value -> 400', (await go('/api/console/brake', 'rk', { until: RESET })).status === 403 && (await go('/api/console/brake', 'ak', { until: RESET })).status === 403 && (await go('/api/console/brake', null, { until: RESET })).status === 403 && (await go('/api/console/brake', 'pk', { until: 'x' })).status === 400);
      now = T0; const on = await go('/api/console/brake', 'pk', { until: RESET });
      ok('brake: the push key switches it on until the reset', on.status === 200 && on.j.until === RESET, JSON.stringify(on.j));
      const slow = {}; let t = T0 + 8 * 3600e3; for (const [n, p, k, re] of PATHS) { now = t; t += 3600e3; slow[n] = await twice(p, k, re, 600e3); }
      ok('brake on: the console state, the diary, the journal and the factory read answer from the cache for 10 minutes and more (one database read, both answers 200)', PATHS.every(([n]) => slow[n][0] === 200 && slow[n][1] === 200 && slow[n][2] === 1), JSON.stringify(slow));
      // the question card of an old open chat window (the server slows it, the window changes nothing)
      const ccard = async () => (await m.default.fetch(new Request('https://br.test/api/console/notices', { headers: { 'x-console-key': 'rk' } }), benv)).status;
      const mcpEnv = benv; const C = require('crypto'), tok = 'tk-brake'; sq.exec('CREATE TABLE IF NOT EXISTS con_tokens(hash TEXT PRIMARY KEY,kind TEXT,client TEXT,txn TEXT,exp INTEGER)');
      const tool = async name => { const r = await m.default.fetch(new Request('https://br.test/mcp', { method: 'POST', headers: { authorization: 'Bearer ' + tok, 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: {} } }) }), mcpEnv); return (await r.json()).result; };
      await go('/api/console/questions', 'rk');
      const h = C.createHash('sha256').update('sk|access|' + tok).digest('hex');
      sq.prepare('INSERT INTO con_clients(id,redirects,at) VALUES(?,?,?)').run('bc', JSON.stringify(['https://claude.ai/api/mcp/auth_callback']), 1);
      sq.prepare('INSERT OR REPLACE INTO con_tokens(hash,kind,client,exp) VALUES(?,?,?,?)').run(h, 'access', 'bc', RESET + 864e5);
      const cardReads = () => reads.filter(x => /FROM questions/.test(x)).length;
      now = T0 + 12.5 * 3600e3; reads.length = 0; const c1 = await tool('refresh_questions'); now += 600e3; const c2 = await tool('refresh_questions');
      ok('brake on: the question card of an open chat window reads the database once in 10 minutes', !!c1 && !!c2 && c2.structuredContent.questions.length === 1 && cardReads() === 1, cardReads() + ' ' + JSON.stringify(c1).slice(0, 200));
      // the owner's own answer: taken at once, and the card shows it at once
      const ar = await m.default.fetch(new Request('https://br.test/api/console/answer', { method: 'POST', headers: L.ownerSession(sq, 'https://br.test'), body: JSON.stringify({ repo: 'o/r', key: 'one', answer: 'כן' }) }), benv), ans = { status: ar.status, j: await ar.json() };
      const c3 = await tool('refresh_questions'), list = await go('/api/console/questions?state=all', 'rk');
      ok('brake on: the owner\'s answer is taken (200, not refused), the card and the list show it at once', ans.status === 200 && c3.structuredContent.questions.every(x => x.key !== 'one' || x.answer === 'כן') && list.j.questions.find(x => x.key === 'one').answer === 'כן', JSON.stringify(ans.j));
      await go('/api/console/question', 'pk', q('two'));
      ok('brake on: a new question for the owner is on the card at once', (await tool('refresh_questions')).structuredContent.questions.some(x => x.key === 'two'));
      ok('brake: the console has no game save or voice route at all (the game is another worker, never braked)', (await go('/api/save', 'pk', {})).status === 404 && (await go('/api/tts', 'pk', {})).status === 404);
      // the reset ends it by itself
      now = RESET + 1000; const after = {}; let u2 = RESET + 1000; for (const [n, p, k, re] of PATHS) { now = u2; u2 += 3600e3; after[n] = (await twice(p, k, re, 120e3))[2]; }
      ok('brake: it ends by itself at the 00:00 UTC reset, no call needed', PATHS.every(([n]) => after[n] >= 2), JSON.stringify(after));
      now = T0; const far = await go('/api/console/brake', 'pk', { until: RESET + 5 * 864e5 });
      ok('brake: never past the next 00:00 UTC, whatever is pushed', far.j.until === RESET, JSON.stringify(far.j));
      ok('brake: a time that already passed is refused', (await go('/api/console/brake', 'pk', { until: T0 - 1 })).status === 400);
    } finally { Date.now = realNow; } }
  L.finish('api', res);
})().catch(e => { console.log('FAIL crashed — ' + e.stack); console.log('RESULT api 0 1'); process.exit(1); });
