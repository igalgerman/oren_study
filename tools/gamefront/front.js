// The game on the owner's own server: a small front that keeps working when Cloudflare does not answer (its free daily limit ran out on 26 Dec 2026).
// It serves the page, the sounds and the voice from its own disk, passes the saves and the play log on to Cloudflare, and keeps them itself while Cloudflare is out;
// they go up when it is back. Cloudflare's database stays the one source of truth, so the old address keeps working with the same saves: that is the way back.
// No npm package, no secret, no key. It listens on 127.0.0.1 only; setup.py puts it in a sandbox and behind a public https address.
// Env: DATA (folder), PORT, PUBLIC_HOST (the public name, empty = only this machine), UPSTREAM.
'use strict';
const http = require('node:http'), fs = require('node:fs'), path = require('node:path'), zlib = require('node:zlib'), crypto = require('node:crypto');
const E = process.env, DATA = path.resolve(E.DATA || 'data'), UP = (E.UPSTREAM || 'https://oren-game.pages.dev').replace(/\/$/, ''), HOST = (E.PUBLIC_HOST || '').toLowerCase();
const MS = { fresh: +E.T_FRESH || 300e3, wait: +E.T_WAIT || 2500, call: +E.T_CALL || 9000, rest: +E.T_REST || 60e3, tick: +E.T_TICK || 60e3, copy: +E.T_COPY || 6 * 3600e3 };
const FAM = 'a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0', DAY_MAX = +E.DAY_MAX || 15000, VOICE_MAX = +E.VOICE_MAX || 800e6, QUEUE_MAX = +E.QUEUE_MAX || 60e6;
const JH = { 'content-type': 'application/json', 'cache-control': 'no-store' };
for (const d of ['', 'site', 'voice', 'save', 'save/hist', 'log']) fs.mkdirSync(path.join(DATA, d), { recursive: true, mode: 0o700 });
const at = (...p) => path.join(DATA, ...p), sha = s => crypto.createHash('sha256').update(s).digest('hex');
const say = (...a) => console.log(new Date().toISOString(), ...a);
const read = (f, enc) => { try { return fs.readFileSync(f, enc); } catch (e) { return null; } };
function write(f, b) { const t = f + '.' + process.pid + '.tmp', h = fs.openSync(t, 'w', 0o600); try { fs.writeFileSync(h, b); fs.fsyncSync(h); } finally { fs.closeSync(h); } fs.renameSync(t, f); }
const parse = t => { try { return JSON.parse(t); } catch (e) { return null; } };
const isSave = o => !!o && typeof o === 'object' && o.v === 4;

// ---------------------------------------------------------------- Cloudflare
// A call that Cloudflare did not really answer (no answer, slow, 429, 5xx, or the bare 404 page of a used-up limit) throws Down; then nobody asks again for a minute.
class Down extends Error {}
let downUntil = 0, day = { d: '', n: 0 }, lastDown = '';
// The family devices switch (#6257): this server is a device of its own. It names itself in its own calls, and keeps the family connection (the cookie) it saw
// Cloudflare give: to `setup.py pair`, or to a connected device that passed through. It goes only on the server's own calls, never on a device's request.
const KEY_FILE = path.join(DATA, 'save', 'fam.key');
let famKey = null, mineDue = false;
const key = () => famKey === null ? (famKey = (() => { try { return fs.readFileSync(KEY_FILE, 'utf8'); } catch (e) { return ''; } })()) : famKey;
const mine = () => ({ 'x-game-dev': 'server', ...(key() ? { cookie: key() } : {}) });
function learn(sent, r) {
  if (key() && sent === key() && (r.status === 401 || r.headers.get('x-fam-dev') === '0')) { famKey = ''; fs.rmSync(KEY_FILE, { force: true }); }      // no longer a connection
  const got = !key() && r.headers.getSetCookie().map(c => /^__Host-fam=[^;]+/.exec(c)).find(Boolean); if (got) { write(KEY_FILE, famKey = got[0]); mineDue = true; }
}
const down = why => { if (Date.now() >= downUntil) say('Cloudflare is out:', why); lastDown = why; downUntil = Date.now() + MS.rest; return new Down(why); };
async function up(method, url, o = {}) {
  if (Date.now() < downUntil) throw new Down(lastDown);
  const d = new Date().toISOString().slice(0, 10); if (day.d !== d) day = { d, n: 0 };
  if (++day.n > DAY_MAX) throw new Down('own daily limit');      // a loop or a stranger never burns the whole free limit through here
  let r, b;
  try { r = await fetch(UP + url, { method, headers: o.headers, body: o.body, redirect: 'manual', signal: AbortSignal.timeout(o.ms || MS.call) }); b = Buffer.from(await r.arrayBuffer()); }
  catch (e) { throw down(e.name === 'TimeoutError' ? 'slow' : 'no answer'); }
  learn(o.headers && o.headers.cookie, r);
  const json = /json/.test(r.headers.get('content-type') || '');
  if (r.status === 429 && !json) throw down('429');
  if (r.status >= 500) { if (json && !o.save) return { s: r.status, h: r.headers, b }; throw down(String(r.status)); }      // one failing route with its own answer is not an outage
  if (r.status === 404 && !json && !o.may404) throw down('404 page');
  return { s: r.status, h: r.headers, b };
}
function headers(q, own) {      // what goes on to Cloudflare; its same-origin check gets its own address, only for a request that came from our page
  const h = {}; for (const k of ['content-type', 'cookie', 'accept', 'accept-language', 'x-game-dev']) if (q.headers[k]) h[k] = q.headers[k];
  h['user-agent'] = String(q.headers['user-agent'] || 'game-front').slice(0, 300); if (own) h.origin = UP; return h;
}

// ---------------------------------------------------------------- the page, icons and sounds
const TYPES = { '/': 'text/html; charset=utf-8', '/sw.js': 'text/javascript; charset=utf-8', '/manifest.webmanifest': 'application/manifest+json', '/icon-192.png': 'image/png', '/icon-512.png': 'image/png' };
const SOUND = /^\/sfx\/[a-z0-9-]{1,40}\.mp3$/, site = new Map();      // path -> { b, gz, tag, t (last looked at) }
const siteFile = p => at('site', p === '/' ? 'index.html' : p.slice(1).replace(/\//g, '_'));
const good = (p, r) => r.s === 200 && r.b.length > 0 && (p === '/' ? /text\/html/.test(r.h.get('content-type')) && r.b.length > 200000 && r.b.includes('/api/save') && /<\/html>\s*$/.test(r.b.subarray(-200).toString()) : !/text\/html/.test(r.h.get('content-type') || ''));
const pack = (p, b, t) => { const x = { b, gz: /html|script|json/.test(TYPES[p] || '') ? zlib.gzipSync(b) : null, tag: '"' + sha(b).slice(0, 24) + '"', t }; site.set(p, x); return x; };
const looking = new Map();
function look(p) {
  if (!looking.has(p)) looking.set(p, (async () => {
    const r = await up('GET', p, { may404: p !== '/' }); if (!good(p, r)) { if (p === '/') say('the new page looks wrong, the last good one stays'); throw new Down('bad ' + p); }
    const old = site.get(p); if (old && old.b.equals(r.b)) { old.t = Date.now(); return old; }
    write(siteFile(p), r.b); say('new copy of', p, r.b.length); return pack(p, r.b, Date.now()); })().finally(() => looking.delete(p)));
  return looking.get(p);
}
async function file(p) {
  let x = site.get(p); if (!x) { const b = read(siteFile(p)); if (b) x = pack(p, b, 0); }
  const every = TYPES[p] && p !== '/manifest.webmanifest' && !p.endsWith('.png') ? MS.fresh : 24 * 3600e3;
  if (x && Date.now() - x.t < every) return x;
  const n = look(p); if (!x) return n;
  n.catch(() => {}); return Promise.race([n, new Promise(ok => setTimeout(ok, MS.wait, x))]).catch(() => x);
}
function sendFile(q, r, p, x) {
  const h = { 'content-type': TYPES[p] || 'audio/mpeg', etag: x.tag, 'cache-control': TYPES[p] && !p.endsWith('.png') ? 'no-cache' : 'public, max-age=86400', 'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer' };
  if (q.headers['if-none-match'] === x.tag) { r.writeHead(304, h); return r.end(); }
  if (x.gz) { h.vary = 'accept-encoding'; if (/\bgzip\b/.test(q.headers['accept-encoding'] || '')) { h['content-encoding'] = 'gzip'; return bytes(q, r, h, x.gz); } }
  bytes(q, r, h, x.b, true);
}
function bytes(q, r, h, b, ranges) {
  const m = ranges && /^bytes=(\d*)-(\d*)$/.exec(q.headers.range || ''), n = b.length;
  if (m && (m[1] || m[2])) { const a = m[1] === '' ? Math.max(0, n - +m[2]) : +m[1], z = m[1] !== '' && m[2] !== '' ? Math.min(+m[2], n - 1) : n - 1;
    if (a >= n || a > z) { r.writeHead(416, { 'content-range': 'bytes */' + n }); return r.end(); }
    r.writeHead(206, { ...h, 'content-range': `bytes ${a}-${z}/${n}`, 'content-length': z - a + 1, 'accept-ranges': 'bytes' }); return r.end(q.method === 'HEAD' ? undefined : b.subarray(a, z + 1)); }
  r.writeHead(200, { ...h, 'content-length': n }); r.end(q.method === 'HEAD' ? undefined : b);
}

// ---------------------------------------------------------------- the voice: one file per address (an address never changes its sound), oldest used dropped first
let voiceSize = null, voiceAdded = 0;
const audio = b => b.length > 200 && ((b[0] === 0xff && (b[1] & 0xe0) === 0xe0) || b.subarray(0, 3).toString() === 'ID3' || ['RIFF', 'OggS'].includes(b.subarray(0, 4).toString()));
function voiceTrim() {
  const l = fs.readdirSync(at('voice')).map(f => { const s = fs.statSync(at('voice', f)); return { f, n: s.size, t: s.mtimeMs }; }).sort((a, b) => a.t - b.t);
  voiceSize = l.reduce((a, x) => a + x.n, 0); voiceAdded = 0; while (voiceSize > VOICE_MAX && l.length) { const x = l.shift(); fs.unlinkSync(at('voice', x.f)); voiceSize -= x.n; }
}
async function voice(q, r, u) {
  const f = at('voice', sha(u.search)), h = { 'cache-control': 'public, max-age=31536000' }, fresh = u.searchParams.has('fresh');
  let b = fresh ? null : read(f); if (b) { const now = new Date(); fs.utimes(f, now, now, () => {}); }
  else { const x = await up('GET', '/api/tts' + u.search, { headers: headers(q), ms: 20e3 });
    if (x.s !== 200 || !audio(x.b)) return pass(r, x);
    b = x.b; if (!fresh) { write(f, b); voiceAdded += b.length; if (voiceSize === null || voiceSize + voiceAdded > VOICE_MAX) voiceTrim(); } }
  h['content-type'] = b.subarray(0, 4).toString() === 'RIFF' ? 'audio/wav' : b.subarray(0, 4).toString() === 'OggS' ? 'audio/ogg' : 'audio/mpeg'; bytes(q, r, h, b, true);
}

// ---------------------------------------------------------------- answers
function pass(r, x) { const h = {}; for (const k of ['content-type', 'cache-control', 'x-fam-dev', 'x-sync-fail', 'content-range', 'accept-ranges', 'x-frame-options', 'referrer-policy']) if (x.h.get(k)) h[k] = x.h.get(k);
  const ck = x.h.getSetCookie(); if (ck.length) h['set-cookie'] = ck; h['content-length'] = x.b.length; r.writeHead(x.s, h); r.end(x.b); }
const json = (r, s, o) => { r.writeHead(s, JH); r.end(typeof o === 'string' ? o : JSON.stringify(o)); };
async function body(q, max) { const l = []; let n = 0; for await (const c of q) { n += c.length; if (n > max) throw Object.assign(new Error('too big'), { code: 413 }); l.push(c); } return Buffer.concat(l); }

// ---------------------------------------------------------------- the family save
// now.json = the save as devices see it here; base = the fingerprint of the copy Cloudflare had when we last saw it; wait = ours has something Cloudflare does not have;
// sent = fingerprints of our own versions since then (one may have reached Cloudflare although its answer was lost).
const S = Object.assign({ base: '', wait: 0, enf: 0, ok: {}, sent: [] }, parse(read(at('save/state.json'), 'utf8')));
let now = read(at('save/now.json'), 'utf8'), lastCopy = 0;
const print = t => { const o = parse(t); if (!isSave(o)) return ''; delete o.upT; return sha(JSON.stringify(o)); };      // the worker may correct the upload time, nothing else
const state = () => write(at('save/state.json'), JSON.stringify(S));
function hist(t, why) {      // earlier versions: at most one per ten minutes (the last 300), one per day for good, and every one that had to give way
  const d = new Date().toISOString(), f = why ? `${why}-${d.replace(/[:.]/g, '')}.json` : `10m-${d.slice(0, 15).replace(':', '')}0.json`;
  write(at('save/hist', f), t); if (why) return;
  write(at('save/hist', `day-${d.slice(0, 10)}.json`), t);
  const l = fs.readdirSync(at('save/hist')).filter(x => x.startsWith('10m-')).sort(); for (const x of l.slice(0, -300)) fs.unlinkSync(at('save/hist', x));
}
function keep(t) { if (t === now) return; write(at('save/now.json'), t); now = t; hist(t); }
function theirs(t) { keep(t); S.base = print(t); S.wait = 0; S.sent = []; state(); lastCopy = Date.now(); }
let chain = Promise.resolve(); const alone = f => { const p = chain.then(f); chain = p.catch(() => {}); return p; };      // one save step at a time
const cookieOf = q => { const m = /__Host-fam=([^;]+)/.exec(q.headers.cookie || ''); return m ? sha(m[1]) : ''; };
function seen(q, x) {      // is the family lock (connected devices only) on, and which devices passed it
  const c = cookieOf(q), e = x.s === 401 ? 1 : x.s === 200 && x.h.get('x-fam-dev') !== '1' ? 0 : S.enf; if (c && x.s === 200 && x.h.get('x-fam-dev') === '1' && !S.ok[c]) { S.ok[c] = 1; state(); } if (e !== S.enf) { S.enf = e; state(); }
}
const mayUse = q => !S.enf || !!S.ok[cookieOf(q)];
/* what was stored here while Cloudflare was out goes up, unless its copy changed meanwhile: then that copy wins here, ours stays in the history, and the device
   that made it still holds it and merges it at its next sync (the game's own rule for two devices). cookie = of the device that asks, when the family lock is on */
async function settle(h) {
  if (!S.wait) return;
  const g = await up('GET', '/api/save/' + FAM, { headers: h, save: 1 }); if (g.s === 401) return;
  const t = g.s === 200 ? g.b.toString() : '';
  const { 'x-game-dev': who, ...asker } = h, put = who === 'server' ? h : asker;      // #6257 the kept save is not the asking device's upload: it is never marked ready by it
  if (isSave(parse(t)) && print(t) === print(now)) return theirs(t);
  if (g.s === 200 && (print(t) === S.base || S.sent.includes(print(t)))) {
    const p = await up('PUT', '/api/save/' + FAM, { headers: { 'content-type': 'application/json', ...put, origin: UP }, body: now, save: 1 });
    if (p.s === 200) { S.base = print(now); S.wait = 0; S.sent = []; state(); say('the save kept here is up'); return; }
    if (p.s !== 409) return say('Cloudflare did not take the save:', p.s);
  }
  if (!isSave(parse(t))) return say('Cloudflare has no save, ours stays:', g.s);
  hist(now, 'gave-way'); say('Cloudflare had a newer save; ours is in the history'); theirs(t);
}
async function save(q, r, id) {
  if (q.method === 'GET' && id !== FAM) return pass(r, await up('GET', '/api/save/' + id, { headers: headers(q) }));      // an old per-device save, read once
  if (id !== FAM) return json(r, 403, { error: 'only the family save' });
  if (q.method === 'GET') return alone(async () => {
    try { if (S.wait) await settle(headers(q));
      if (!S.wait) { const x = await up('GET', '/api/save/' + FAM, { headers: headers(q), save: 1 }); seen(q, x); const t = x.b.toString();
        if (x.s === 200 && isSave(parse(t))) { theirs(t); return pass(r, x); }
        if (x.s !== 404 && x.s !== 200) return pass(r, x); }
    } catch (e) { if (!(e instanceof Down)) throw e; }
    if (!now) return json(r, 503, { error: 'no copy yet' });      // never 404: the game would take it as an empty family save
    if (!mayUse(q)) return json(r, 503, { error: 'device not known here' });
    json(r, 200, now); });
  if (q.method !== 'PUT') return json(r, 405, { error: 'method' });
  const t = (await body(q, 1200e3)).toString(), o = parse(t); if (t.length > 300000) return json(r, 413, { error: 'too big' }); if (!isSave(o)) return json(r, 400, { error: 'bad json' });
  return alone(async () => {
    try { if (S.wait) await settle(headers(q));
      if (!S.wait) { const x = await up('PUT', '/api/save/' + FAM, { headers: headers(q, true), body: t, save: 1 }); if (x.s === 401) seen(q, x); if (x.s === 200) { seen(q, x); theirs(t); } return pass(r, x); }
    } catch (e) { if (!(e instanceof Down)) throw e; }
    if (!now) return json(r, 503, { error: 'no copy yet' });      // without the last copy we cannot tell what this upload replaces: the device keeps it and tries again
    if (!mayUse(q)) return json(r, 503, { error: 'device not known here' });
    const c = parse(now);      // the worker's own rules (cf/tools/fam_part.js: famRestored, famStale, famRaise, famOldSet)
    if ((+c.rst || 0) > (+o.rst || 0)) return json(r, 409, { error: 'restored' });
    if ((+o.rst || 0) > (+c.rst || 0)) return json(r, 409, { error: 'stamp' });      // #5772 only a restore raises the stamp
    if (c.ft && typeof c.ft === 'object' && !(o.ft && typeof o.ft === 'object')) return json(r, 409, { error: 'old build' });
    if (c.set && (+c.setT || 0) > (+o.setT || 0) && (+c.rst || 0) >= (+o.rst || 0)) return json(r, 409, { error: 'changed' });
    S.wait = S.wait || Date.now(); S.sent = [...S.sent.slice(-200), print(t)]; state(); keep(t); json(r, 200, { ok: true }); });      // the mark first: a stop in between never hides that ours is ahead
}

// ---------------------------------------------------------------- the play log: kept in a file per batch while Cloudflare is out, sent in order when it is back
let qn = 0; const queued = () => fs.readdirSync(at('log')).filter(f => f.endsWith('.json')).sort();
let qBytes = queued().reduce((a, f) => a + fs.statSync(at('log', f)).size, 0);
async function log(q, r) {
  const b = await body(q, 600e3); if (!parse(b.toString())) return json(r, 400, { error: 'bad json' });
  try { if (!qBytes) return pass(r, await up('POST', '/api/log', { headers: headers(q, true), body: b })); } catch (e) { if (!(e instanceof Down)) throw e; }
  if (S.enf || qBytes + b.length > QUEUE_MAX) return json(r, 503, { error: 'later' });      // the game keeps the batch and tries again
  write(at('log', `${Date.now()}-${String(++qn % 1e6).padStart(6, '0')}.json`), b); qBytes += b.length; json(r, 200, { ok: true, kept: 1 });
}
let draining = false;
async function drain() {
  if (draining) return; draining = true;
  try { for (const f of queued()) { const o = parse(read(at('log', f), 'utf8')), n = fs.statSync(at('log', f)).size;
    if (o) { o.dup = 1;      // events that did arrive before the cut are skipped by the worker
      const x = await up('POST', '/api/log', { headers: { 'content-type': 'application/json', origin: UP, ...mine() }, body: JSON.stringify(o) });
      if (x.s >= 400 && x.s !== 400 && x.s !== 413) return; if (x.s >= 400) say('a log batch was refused:', x.s); }
    fs.unlinkSync(at('log', f)); qBytes -= n; } qBytes = queued().length ? qBytes : 0; }
  catch (e) { if (!(e instanceof Down)) say('log queue:', e.message); } finally { draining = false; }
}

// ---------------------------------------------------------------- the routes: only what the game itself uses; the console, the drop box and the admin doors stay on Cloudflare
const LAST = new Set(['/api/tts/status', '/api/tts/list']);      // the last good answer when Cloudflare is out
const THROUGH = { '/pair': 'GET', '/api/pair': 'POST', '/api/savehist': 'GET', '/api/savehist/restore': 'POST', '/api/diag': 'GET POST', '/api/tts/stats': 'GET POST', '/api/tts/listen/marks': 'GET POST' };
async function route(q, r) {
  const u = new URL(q.url, 'http://x'), p = u.pathname === '/index.html' ? '/' : u.pathname, m = q.method, get = m === 'GET' || m === 'HEAD';
  const host = String(q.headers.host || '').toLowerCase(), local = /^(localhost|127\.0\.0\.1)(:\d+)?$/.test(host), outside = q.headers['x-forwarded-for'] || q.headers['tailscale-funnel-request'];
  if (!(HOST && host === HOST) && (!local || outside)) return json(r, 421, { error: 'host' });
  if (p === '/healthz') return outside ? json(r, 404, { error: 'not found' }) : json(r, 200, { ok: !!(site.get('/') || read(siteFile('/'))) && !!now, page: fs.existsSync(siteFile('/')), save: !!now, up: Date.now() >= downUntil, why: lastDown, wait: S.wait, log: queued().length, calls: day.n, print: now ? print(now) : '' });
  const og = q.headers.origin, own = og === 'https://' + HOST || (local && og === 'http://' + host);
  if (!get && !own) return json(r, 403, { error: 'origin' });      // another site never writes here
  if (get && (TYPES[p] || SOUND.test(p))) return sendFile(q, r, p, await file(p));
  if (p === '/api/tts' && get && u.searchParams.get('t')) return voice(q, r, u);
  const sv = /^\/api\/save\/([a-f0-9]{32})$/.exec(p); if (sv) return save(q, r, sv[1]);
  if (p === '/api/log' && m === 'POST') return log(q, r);
  if (LAST.has(p) && get) { const f = at('site', sha(p).slice(0, 16) + '.json');
    try { const x = await up('GET', p + u.search, { headers: headers(q) }); if (x.s === 200) { if (!u.search) write(f, x.b); return pass(r, x); } throw new Down(String(x.s)); }
    catch (e) { const b = read(f); if (!(e instanceof Down) || !b) throw e; return json(r, 200, b.toString()); } }
  const ok = (THROUGH[p] || (/^\/api\/pp\/[a-z0-9/_-]{1,80}$/i.test(p) ? 'GET POST PUT DELETE' : '')).split(' ').includes(m === 'HEAD' ? 'GET' : m);
  if (!ok) return json(r, 404, { error: 'not found' });
  const b = get ? undefined : await body(q, 600e3), go = async () => pass(r, await up(m, p + u.search, { headers: headers(q, own), body: b }));
  return p === '/api/savehist/restore' ? alone(async () => { if (S.wait) await settle(headers(q)); if (S.wait) throw new Down('save not up yet'); await go(); }) : go();      // a restore after the save kept here went up, never before
}
const srv = http.createServer((q, r) => route(q, r).catch(e => { if (!(e instanceof Down) && !e.code) say(q.method, q.url.split('?')[0], e.message);
  if (r.headersSent) return r.destroy(); json(r, e.code === 413 ? 413 : 503, { error: e.code === 413 ? 'too big' : 'later' }); }));
srv.headersTimeout = 15e3; srv.requestTimeout = 60e3; srv.maxConnections = 200;

// ---------------------------------------------------------------- once a minute: fill what is missing, send up what waits, and a full copy of the save every six hours
async function tick() {
  if (Date.now() < downUntil) return;
  try {
    const fill = async l => { for (const p of l) if (!fs.existsSync(siteFile(p))) await look(p).catch(e => { if (Date.now() < downUntil) throw e; }); };
    await fill(Object.keys(TYPES)); await fill([...(read(siteFile('/sw.js'), 'utf8') || '').matchAll(/'((?:music|back)-[a-z]+|right|wrong|tap|confirm|star|win)'/g)].map(x => `/sfx/${x[1]}.mp3`));
    await alone(async () => { if (S.wait) await settle(mine()); else if (mineDue || !now || Date.now() - lastCopy > MS.copy) { const h = mine(), x = await up('GET', '/api/save/' + FAM, { headers: h, save: 1 }); const t = x.b.toString(); mineDue = false;
      if (x.s === 401 && !S.enf) { S.enf = 1; state(); } else if (x.s === 200 && !h.cookie && S.enf) { S.enf = 0; state(); }
      if (x.s === 200 && isSave(parse(t))) theirs(t); else lastCopy = Date.now(); } });
    if (qBytes) await drain();
  } catch (e) { if (!(e instanceof Down)) say('tick:', e.message); }
}
srv.listen(E.PORT ? +E.PORT : 8790, '127.0.0.1', () => { say('FRONT READY', srv.address().port, HOST || '(this machine only)'); tick(); setInterval(tick, MS.tick); });
for (const s of ['SIGTERM', 'SIGINT']) process.on(s, () => { srv.close(); chain.finally(() => process.exit(0)); setTimeout(() => process.exit(0), 5000).unref(); });
