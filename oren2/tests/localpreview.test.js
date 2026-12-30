// #6163 the PR preview (oren2/ci/local_preview.js, what the tester plays): the real worker on localhost with a temporary database of its own, never Cloudflare.
// Started through its command line, used only over HTTP. No browser. clock-ok: no calendar day is assumed.
const L = require('./lib');
const { spawn } = require('child_process'), path = require('path');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
const TOOL = path.join(L.ROOT, 'ci', 'local_preview.js');
const start = () => new Promise((yes, no) => { const p = spawn(process.execPath, [TOOL, '--port', '0', '--no-build'], { stdio: ['ignore', 'pipe', 'pipe'] }); let out = '';
  const on = d => { out += d; const m = /PREVIEW READY (http:\/\/localhost:\d+)/.exec(out); if (m) yes({ p, url: m[1], out: () => out }); };
  p.stdout.on('data', on); p.stderr.on('data', on); p.on('exit', c => no(new Error('exit ' + c + ' ' + out.slice(-400)))); setTimeout(() => no(new Error('not ready: ' + out.slice(-400))), 20000).unref(); });
(async () => {
  const a = await start(), b = await start(), f = (s, u, o) => fetch(s.url + u, o), U = '/api/save/' + '6b'.repeat(16);
  ok('the page is the game', (await (await f(a, '/')).text()).includes('window.OREN'));
  const hd = async u => { const r = await f(a, u); return [r.status, r.headers.get('content-type'), r.headers.get('cache-control')].join(' | '); }, want = { '/sw.js': '200 | text/javascript; charset=utf-8 | no-cache', '/sfx/tap.mp3': '200 | audio/mpeg | public, max-age=86400', '/sfx/none.mp3': '404 | text/html; charset=utf-8 | no-store' };
  for (const u in want) ok('#6242 static as on the live site: ' + u, await hd(u) === want[u], await hd(u));
  ok('a missing save is 404', (await f(a, U)).status === 404);
  ok('a test save is stored and read back', (await f(a, U, { method: 'PUT', body: JSON.stringify({ v: 4, smoke: 'x', gems: 7 }) })).status === 200 && (await (await f(a, U)).json()).gems === 7);
  ok('another preview does not see it: each has its own database', (await f(b, U)).status === 404);
  ok('the test save is deleted again', (await f(a, U, { method: 'DELETE' })).status === 200 && (await f(a, U)).status === 404);
  const FU = '/api/save/' + 'a0'.repeat(16), put = o => f(a, FU, { method: 'PUT', headers: { origin: o }, body: JSON.stringify({ v: 4, gems: 3 }) });
  ok('the family save path works from the page itself, not from another address', (await put('https://elsewhere.test')).status === 403 && (await put(a.url)).status === 200);
  const now = Date.now(), log = await f(a, '/api/log', { method: 'POST', body: JSON.stringify({ fam: '6c'.repeat(16), sid: 'localpreview1', tz: 0, ev: [{ i: 1, t: now, k: 'ss', auto: 1 }] }) });
  const raw = s => f(s, '/api/log/raw?sid=localpreview1&day=' + new Date(now).toISOString().slice(0, 10) + '&auto=1', { headers: { 'x-admin-key': 'local' } }).then(r => r.text());
  ok('a log batch lands in this preview only', log.status === 200 && (await raw(a)).includes('localpreview1') && !(await raw(b)).includes('localpreview1'), log.status + ' ' + (await raw(a)).slice(0, 150));
  const v = await f(a, '/api/tts?r=0.9&t=' + encodeURIComponent('שָׁלוֹם')), v2 = await f(a, '/api/tts?r=0.9&t=' + encodeURIComponent('שָׁלוֹם'));
  const b1 = Buffer.from(await v.arrayBuffer()), b2 = Buffer.from(await v2.arrayBuffer());
  ok('a voice clip: the stand-in sound, the same one again from the local store', v.status === 200 && v.headers.get('content-type') === 'audio/mpeg' && b1.length > 500 && b1.equals(b2), v.status + ' ' + b1.length + ' ' + b2.length);
  // the worker in there can reach nothing outside: any other address is refused, so no request can get to Cloudflare or the live site
  const { outside } = require(TOOL);
  for (const u of ['https://api.cloudflare.com/client/v4/accounts/x/d1/database', 'https://oren-game.pages.dev/api/log', 'https://api.resend.com/emails'])
    ok('refused: ' + new URL(u).host, await outside(u).then(() => false, e => /local preview/.test(e.message)));
  a.p.removeAllListeners('exit'); b.p.removeAllListeners('exit'); a.p.kill(); b.p.kill();
  L.finish('localpreview', res);
})().catch(e => { ok('suite ran', false, String(e && e.stack || e)); L.finish('localpreview', res); process.exit(1); });
