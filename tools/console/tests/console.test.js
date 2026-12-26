// #873 the Hebrew console page (/console): the real page through the worker (fake D1), in a browser.
// Lists open questions (most gates first, then oldest), answers by tap through the #869 API, a lost race says "כבר נענה", the answer shows under "נענו".
// #1379: lives with the console in INFRA (tools/console/tests/). Run: tools/console/tests/run.sh (or `node console.test.js desktop|phone` after it built the worker).
// Screenshots go to $SHOTDIR (default tools/console/tests/.tmp/shots) when SHOTS=1.
const L = require('./lib');
const path = require('path'), http = require('http');
const { chromium } = L.playwright();
const { DatabaseSync } = require('node:sqlite');
// #3403 the tab bar is gone: a screen is opened by the page's own go() (the address keeps it: #/<screen>), exactly what a tap on a tile does
const screen = async (pg, k) => { await pg.evaluate(k => go(k), k); await pg.waitForSelector('#app[data-screen="' + (k || 'home') + '"]'); };
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
function fakeD1() {
  const db = new DatabaseSync(':memory:');
  const st = sql => { let a = []; return { bind(...x) { a = x; return this; },
    async run() { const r = db.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; },
    async all() { return { results: db.prepare(sql).all(...a) }; },
    async first() { return db.prepare(sql).get(...a) || null; } }; };
  return { db, prepare: st, exec: async sql => { db.exec(sql); } };
}
(async () => {
  const m = await L.worker();
  const D1 = fakeD1(); const env = { DB: D1, CONSOLE_PUSH_KEY: 'push-k', CONSOLE_READ_KEY: 'read-k', CONSOLE_ANSWER_KEY: 'ans-k', JOURNAL_ADD_KEY: 'jadd-k', EVENTS_CACHE_S: 0, VAPID_PUBLIC_KEY: Buffer.concat([Buffer.from([4]), Buffer.alloc(64, 7)]).toString('base64url'), VAPID_PRIVATE_KEY: 'x' };
  const srv = http.createServer((q, r) => { const b = []; q.on('data', c => b.push(c)); q.on('end', async () => {
    const x = await m.default.fetch(new Request('http://' + q.headers.host + q.url, { method: q.method, headers: q.headers, body: q.method === 'GET' || q.method === 'HEAD' ? undefined : Buffer.concat(b) }), env);
    const hd = {}; x.headers.forEach((v, k) => { hd[k] = v; }); r.writeHead(x.status, hd); r.end(Buffer.from(await x.arrayBuffer())); }); }).listen(0);
  const BASE = 'http://localhost:' + srv.address().port;
  // #4264 the 48 h events are in the diary table, not in the journal snapshot: the fixtures carry the diary rows in `__diary` (what the PC's events_tick would push); this pushes them (the table is cleared first: the next fixture is a new world) and the state
  const jput = async (o, k = 'push-k') => { const { __diary, ...st } = o;
    if (__diary) { D1.db.exec('DROP TRIGGER IF EXISTS events_keep_14d'); D1.db.exec('DELETE FROM events'); D1.db.exec("CREATE TRIGGER IF NOT EXISTS events_keep_14d BEFORE DELETE ON events WHEN OLD.ts > CAST(strftime('%s','now') AS INTEGER) - 14*86400 BEGIN SELECT RAISE(ABORT,'events: only rows older than 14 days can go'); END;");
      for (let i = 0; i < __diary.length; i += 200) await fetch(BASE + '/api/console/events', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ events: __diary.slice(i, i + 200) }) }); }
    return fetch(BASE + '/api/console/state', { method: 'POST', headers: { 'x-console-key': k }, body: JSON.stringify({ project: 'journal', repo: 'o/r', state: st }) }); };
  // #3732 the owner's Google session: a row in D1 (the hash of the cookie value) + the cookie; sessOff() is a sign-out / expiry
  const SESS = 'a1'.repeat(32), SESSH = require('crypto').createHash('sha256').update(SESS).digest('hex');
  const sessOn = async c => { D1.db.prepare('INSERT OR REPLACE INTO con_sessions(hash,at,exp) VALUES(?,?,?)').run(SESSH, Date.now(), Date.now() + 30 * 864e5); await c.addCookies([{ name: 'con_sess', value: SESS, url: BASE, httpOnly: true, secure: true, sameSite: 'Strict' }]); };
  const sessOff = () => D1.db.prepare('DELETE FROM con_sessions').run();
  const push = (key, o) => fetch(BASE + '/api/console/question', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ repo: 'test-owner/test-repo', project: 'game', key, text_he: 'שאלה ' + key + '\nפרטים ארוכים כאן', options: ['כן', 'לא'], recommended: 'לא', issue: 7, ...o }) });
  const apiAnswer = (key, a, via) => fetch(BASE + '/api/console/answer', { method: 'POST', headers: { 'x-console-key': 'ans-k' }, body: JSON.stringify({ repo: 'test-owner/test-repo', key, answer: a, via }) });
  const set = (key, ms) => D1.db.prepare('UPDATE questions SET asked_at=? WHERE key=?').run(Date.now() - skew - ms, key);
  const H = 36e5;
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT); const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  // #879 stubs: the app badge calls, the notification permission prompt and the push subscription are recorded (no real push service in a test)
  await ctx.addInitScript(() => {
    window.__badge = []; navigator.setAppBadge = n => { window.__badge.push(n); return Promise.resolve(); }; navigator.clearAppBadge = () => { window.__badge.push(0); return Promise.resolve(); };
    window.__perm = 0; window.__reg = null; let perm = 'default', sub = null;
    Object.defineProperty(Notification, 'permission', { get: () => perm });
    Notification.requestPermission = async () => { window.__perm++; perm = 'granted'; return 'granted'; };
    const reg = { pushManager: { getSubscription: async () => sub, subscribe: async o => { window.__appKey = Array.from(o.applicationServerKey); sub = { toJSON: () => ({ endpoint: 'https://push.example.test/e1', keys: { p256dh: 'P1', auth: 'A1' } }) }; return sub; } } };
    Object.defineProperty(navigator, 'serviceWorker', { value: { register: async u => { window.__reg = u; return reg; }, ready: Promise.resolve(reg), getRegistration: async () => reg } });
  });
  const skew = Date.now() - await p.evaluate(() => Date.now());
  await push('old', {}); await push('new', {}); await push('gated', { gates: ['873', 'test-owner/test-repo#5'] }); await push('free', { options: [], recommended: null });
  set('old', 5 * H); set('new', 1 * H); set('gated', 2 * H); set('free', 3 * H);
  await fetch(BASE + '/api/console/notice', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ repo: 'test-owner/test-repo', project: 'game', text_he: 'הודעה שלא שאלה' }) });
  const shotDir = process.env.SHOTDIR || path.join(L.TMP, 'shots');
  const snap = async n => { if (process.env.SHOTS) { require('fs').mkdirSync(shotDir, { recursive: true }); await p.screenshot({ path: path.join(shotDir, 'console-' + n + '-' + L.variant + '.png') }); } };
  await p.goto(BASE + '/console#/open');      // #3403 the console opens on the home; these older suites start on the questions screen (the address keeps the screen)
  await p.waitForSelector('#gin');
  ok('#3732 first visit (no session): ONE button "כניסה עם Google", no key field, no data shown', await p.locator('#gin').isVisible() && (await p.locator('#gin').getAttribute('href')) === '/api/console/auth/start' && (await p.locator('input,textarea').count()) === 0 && (await p.locator('.q').count()) === 0);
  await p.evaluate(() => { localStorage.setItem('conRead', 'old-read'); localStorage.setItem('conAns', 'old-ans'); }); await p.reload(); await p.waitForSelector('#gin');
  ok('#3732 keys an older version kept in the browser are deleted on load; the page keeps no key at all', await p.evaluate(() => !localStorage.getItem('conRead') && !localStorage.getItem('conAns') && Object.keys(localStorage).every(k => !/key|read|ans/i.test(k))));
  await sessOn(ctx); await p.reload(); await p.waitForSelector('.q');
  ok('#3732 with the session the cards load with no key typed anywhere, and the page has no key input', (await p.locator('input[type=password],#rk,#ak,#ck,.keyask').count()) === 0 && (await p.locator('.q').count()) > 0 && await p.locator('#out').isVisible());
  // #879 badge + notifications
  const lastBadge = () => p.evaluate(() => window.__badge[window.__badge.length - 1]);
  ok('app badge: setAppBadge got the open count (4)', await lastBadge() === 4, String(await lastBadge()));
  await p.waitForSelector('#pb');
  ok('notifications: a button, and the permission is NOT asked on load', await p.locator('#pb').isVisible() && await p.evaluate(() => window.__perm === 0 && window.__reg === null));
  await p.click('#pb'); await p.waitForFunction(() => /פועלות/.test(document.querySelector('#pn').innerText));
  ok('notifications: one tap asks the permission once, subscribes with the 65-byte public key and stores the subscription', await p.evaluate(() => window.__perm === 1 && window.__reg === '/sw.js' && window.__appKey.length === 65 && window.__appKey[0] === 4) && D1.db.prepare("SELECT endpoint,p256dh,auth FROM push_subs").all().map(r => r.endpoint + r.p256dh + r.auth).join() === 'https://push.example.test/e1P1A1');
  await snap('push');
  { const VP = env.VAPID_PRIVATE_KEY; env.VAPID_PRIVATE_KEY = undefined;
    await Promise.all([p.waitForResponse(r => /vapid-key/.test(r.url())), p.reload()]); await p.waitForSelector('.q'); await p.waitForTimeout(150);
    ok('notifications: the site has no VAPID secret -> no button at all', (await p.locator('#pb').count()) === 0 && (await p.locator('#pn').innerText()) === '');
    env.VAPID_PRIVATE_KEY = VP; await Promise.all([p.waitForResponse(r => /vapid-key/.test(r.url())), p.reload()]); await p.waitForSelector('.q'); }
  const keys = async () => p.$$eval('.q', e => e.map(x => x.dataset.k).join());
  ok('open questions: most gates first, then oldest', await keys() === 'gated,old,free,new', await keys());
  ok('the page title carries the open count', (await p.title()) === '(4) מחכה לך' && /4/.test(await p.locator('#h').innerText()), await p.title());
  // #3405 the list card is FOLDED: kind + wait, plain title, the recommended button, "עוד"; nothing else
  // #3406 "עוד" on a folded card opens that card in the one-by-one view (the page then shows ONLY that card): expand() goes back to the list first, listMode() goes back to the list after
  const listMode = async () => { if (await p.locator('[data-mode=all][aria-pressed=false]').count()) await p.locator('[data-mode=all]').click(); await p.waitForSelector('.q'); };
  const expand = async k => { await listMode(); await p.locator('.q[data-k=' + k + '] [data-fold]').click(); await p.waitForSelector('.q[data-k=' + k + '] .box'); };
  // #5123 'אחר כך' is folded (the approved mockup): inLater() waits for the item in it and opens the fold
  const inLater = async k => { await p.waitForSelector('#laterlist [data-k=' + k + ']', { state: 'attached' }); if (await p.locator('#laterlist:not([open])').count()) await p.locator('#laterhead').click(); await p.waitForSelector('#laterlist [data-k=' + k + ']'); };
  const g = p.locator('.q[data-k=gated]'), o = p.locator('.q[data-k=old]');
  ok('#3405 a gate card says אישור מיזוג and how long it waits; a plain question says שאלה', /אישור מיזוג/.test(await g.locator('.kd').innerText()) && /מחכה 2 שע/.test(await g.locator('.kd').innerText()) && (await o.locator('.kw').innerText()) === 'שאלה' && (await p.locator('.q[data-k=new] .gate').count()) === 0);
  ok('#3405 a folded card: kind icon, plain title, ONE button (the recommended one, ⭐) and "עוד"; no boxes, no other options', (await o.locator('.kd svg use').count()) === 1 && (await o.locator('.tx').innerText()) === 'שאלה old' && (await o.locator('.bt button.o').allInnerTexts()).join('|') === '⭐ לא' && (await o.locator('[data-fold]').innerText()) === 'עוד' && (await o.locator('.box').count()) === 0 && (await o.locator('[data-a="כן"]').count()) === 0);
  ok('#3405 a folded card with no recommended answer has no answer button, only "עוד"; a free question likewise', (await p.locator('.q[data-k=free] .bt button.o').count()) === 0 && (await p.locator('.q[data-k=free] [data-fold]').count()) === 1);
  // #4081 "שאל את ה-AI" shows only while the watchdog's snapshot says the ask path is on (ask_ai true); switched off (the default) or unknown = no entry, so a question never waits for a reply that cannot come
  const pushAsk = on => fetch(BASE + '/api/console/state', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ project: 'now', repo: 'o/r', state: { lanes: 'x', governor: 'x', mode: 'x', frozen: false, counts: {}, ...(on === undefined ? {} : { ask_ai: on }) } }) });
  await expand('old');
  ok('#4081 no snapshot yet (unknown): an open card has no "שאל את ה-AI" entry', (await p.locator('.q[data-k=old] [data-ask]').count()) === 0);
  await pushAsk(false); await p.evaluate(() => load()); await expand('old');
  ok('#4081 the ask path is switched off (ask_ai false): no entry', (await p.locator('.q[data-k=old] [data-ask]').count()) === 0 && (await p.locator('.q[data-k=old] .links button').allInnerTexts()).join('|') === 'תשובה אחרת…|לא עכשיו');
  await pushAsk(undefined); await p.evaluate(() => load()); await expand('old');
  ok('#4081 an older snapshot with no ask_ai field: no entry (unknown is off)', (await p.locator('.q[data-k=old] [data-ask]').count()) === 0);
  ok('#4081 a snapshot with ask_ai true that is not a boolean is refused', (await (await pushAsk('yes')).status) === 400);
  await pushAsk(true); await p.evaluate(() => load()); await expand('old');
  ok('#4081 ask_ai true: the entry is there', (await p.locator('.q[data-k=old] [data-ask]').count()) === 1);
  ok('#3405 the open card: the recommendation (green), then למה, למה זה אצלך (לא מאושר אוטומטית), מה זה חוסם, in this order', JSON.stringify(await o.locator('.box b').allInnerTexts()) === JSON.stringify(['ההמלצה', 'למה', 'למה זה אצלך (לא מאושר אוטומטית)', 'מה זה חוסם']) && (await o.locator('.box.g').innerText()).includes('לא') && (await o.locator('.box.a').count()) === 1);
  ok('#3405 an old card with no why record says "אין סיבה רשומה" in all three boxes (nothing invented)', (await o.locator('.box:not(.g)').allInnerTexts()).every(t => /אין סיבה רשומה/.test(t)));
  ok('#3405 the open card: the recommended option first and marked ⭐, the others after it, then "תשובה אחרת…", "לא עכשיו" and "שאל את ה-AI" (free answer + not now + ask)', (await o.locator('.bt button.o').allInnerTexts()).join('|') === '⭐ לא|כן' && (await o.locator('.links button').allInnerTexts()).join('|') === 'תשובה אחרת…|לא עכשיו|שאל את ה-AI');
  ok('#3405 "פרטים" is folded: full text + issue link only inside; the head has no bare issue number', (await o.locator('details').getAttribute('open')) === null && /פרטים ארוכים כאן/.test(await o.locator('details').innerHTML()) && (await o.locator('details a').getAttribute('href')) === 'https://github.com/test-owner/test-repo/issues/7' && !/#\d/.test(await o.locator('.kd').innerText() + await o.locator('.tx').innerText()) && !/פרטים ארוכים/.test(await o.locator('.tx').innerText()));
  ok('#3405 a card with no options: only "תשובה אחרת…", "לא עכשיו" and "שאל את ה-AI"', await (async () => { await expand('free'); return (await p.locator('.q[data-k=free] .bt button.o').count()) === 0 && (await p.locator('.q[data-k=free] .links button').allInnerTexts()).join('|') === 'תשובה אחרת…|לא עכשיו|שאל את ה-AI'; })());
  await listMode();
  ok('#3405 all text on the cards is Hebrew (the fixed words; the title, ids in <bdi>, links and the raw detail text are data)', await p.$$eval('.q', cs => cs.every(c => { const x = c.cloneNode(true); x.querySelectorAll('bdi,a,.full,.tx,[data-ask]').forEach(e => e.remove()); return !/[A-Za-z]{2,}/.test(x.innerText || x.textContent); })) && (await p.evaluate(() => document.documentElement.dir)) === 'rtl');
  await snap('open');
  const overflow = await p.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
  ok('no horizontal scroll at ' + L.VIEWPORT.viewport.width + 'px', !overflow);
  ok('touch targets are at least 44px high', (await p.$$eval('.q .bt button.o, .q button.link', e => e.length > 4 && e.every(x => x.getBoundingClientRect().height >= 43))));
  // a lost race: the question is answered elsewhere while the page still shows it
  await apiAnswer('new', 'כן', 'phone');
  // #4470: the message is cleared by the page's own reload 2.5 s later; on a loaded runner a wait and then a read straddled it (even a polling wait can miss it): the page records the text the moment it appears
  await p.evaluate(() => { window.__lost = null; new MutationObserver(() => { const e = document.querySelector('.q[data-k=new] .err'); if (e && e.innerText && !window.__lost) window.__lost = e.innerText; }).observe(document.body, { childList: true, subtree: true, characterData: true }); });
  await p.locator('.q[data-k=new] .bt button.o').first().click();
  const lostRace = await (await p.waitForFunction(() => window.__lost)).jsonValue();
  ok('a lost race shows "כבר נענה (via, time)"', /^כבר נענה \(phone, .+\)$/.test(lostRace), lostRace);
  // #3589 a card that was replaced/removed on the server: the tap never leaves a dead card with 'לא נשמר'; the list reloads and the card is gone
  await push('ghost', {}); await p.reload(); await p.waitForSelector('.q[data-k=ghost]');
  D1.db.prepare("DELETE FROM questions WHERE key='ghost'").run();
  await p.locator('.q[data-k=ghost] .bt button.o').first().click(); await p.waitForFunction(() => !document.querySelector('.q[data-k=ghost]'), null, { timeout: 5000 }).catch(() => {});
  ok('#3589 a tap on a card that no longer exists drops the dead card (no "לא נשמר")', (await p.locator('.q[data-k=ghost]').count()) === 0);
  // a real tap answers through the API
  await p.locator('.q[data-k=old] .bt button.o').first().click();
  await p.waitForFunction(() => !document.querySelector('.q[data-k=old]'));
  const row = D1.db.prepare("SELECT answer,via FROM questions WHERE key='old'").get();
  ok('a tap on the recommended option answers through the #869 API (answer, via console)', row.answer === 'לא' && row.via === 'console', JSON.stringify(row));
  ok('#3737 after the tap the card says "נשלח" with the time, and the answer', /✓ נשלח \d\d:\d\d: לא/.test(await p.locator('.rc[data-k=old]').innerText()) && (await p.locator('.q[data-k=old]').count()) === 0);
  // free text
  await expand('free');
  await p.locator('.q[data-k=free] [data-other]').click(); await p.locator('.q[data-k=free] textarea').fill('תשובה חופשית'); await p.locator('.q[data-k=free] [data-free]').click();
  await p.waitForFunction(() => !document.querySelector('.q[data-k=free]'));
  ok('"תשובה אחרת" sends the typed text', D1.db.prepare("SELECT answer FROM questions WHERE key='free'").get().answer === 'תשובה חופשית');
  ok('#3737 the free answer also gets its "נשלח" line', /✓ נשלח \d\d:\d\d: תשובה חופשית/.test(await p.locator('.rc[data-k=free]').innerText()));
  await listMode();
  ok('the count in the title follows the answers', (await p.title()) === '(1) מחכה לך', await p.title());
  ok('app badge follows the open count (1)', await lastBadge() === 1, String(await lastBadge()));
  // #3405 a card WITH a why record: kind money, the three boxes carry the recorded words; "לא עכשיו" moves a card to the end of this browser's list and sends nothing
  { const WHY = { why: 'כי המפתח עולה כסף', keep: 'money', why_you: 'כסף או מגבלת תשלום', blocks: { n: 2, titles: ['משימה א', 'משימה ב'] } };
    await push('wyc', { why: WHY, recommended: 'כן' }); await push('sz1', {}); await p.evaluate(() => load()); await p.waitForSelector('.q[data-k=sz1]');
    ok('#3405 a money card says כסף', (await p.locator('.q[data-k=wyc] .kw').innerText()) === 'כסף');
    await expand('wyc'); const bx = await p.locator('.q[data-k=wyc] .box').allInnerTexts();
    ok('#3405 the boxes show the recorded why, why it needs you and what it blocks (count + titles), and the recommendation', bx.length === 4 && /ההמלצה\s+כן/.test(bx[0]) && /כי המפתח עולה כסף/.test(bx[1]) && /כסף או מגבלת תשלום/.test(bx[2]) && /2 משימות מחכות לזה: משימה א; משימה ב/.test(bx[3]), bx.join(' | '));
    const before = await p.title(); await p.locator('.q[data-k=wyc] [data-snooze]').click();
    await inLater('wyc'); await listMode();
    // #4443 "לא עכשיו" is kept on the server: the card leaves the waiting list and the count, is in the "אחר כך" list, survives a reload, "החזר" brings it back, nothing is answered
    await p.waitForFunction(b => document.title !== b && /אחר כך\s+1\s/.test((document.querySelector('#laterhead') || {}).innerText || ''), before);   // #4470: wait for the page to finish the move (server-kept) before the several reads below
    ok('#4443 "לא עכשיו": the card leaves the waiting list and the count, shows in the "אחר כך" list, nothing is answered', await keys() === 'gated,sz1' && (await p.title()) !== before && /אחר כך\s+1\s/.test(await p.locator('#laterhead').innerText()) && (await p.locator('#laterlist [data-k=wyc]').count()) === 1 && D1.db.prepare("SELECT COUNT(*) n FROM questions WHERE key IN ('wyc','sz1') AND answered_at IS NOT NULL").get().n === 0, await keys());
    await p.reload(); await inLater('wyc');
    ok('#4443 the later list survives a reload (kept on the server, not in this browser)', await keys() === 'gated,sz1' && D1.db.prepare("SELECT COUNT(*) n FROM con_later WHERE key='wyc'").get().n === 1);
    await p.locator('#laterlist [data-back]').click(); await p.waitForSelector('.q[data-k=wyc]');
    ok('#4443 one tap on "החזר" brings it back and counts again', (await keys()).split(',').includes('wyc') && (await p.title()) === before && (await p.locator('#laterlist').count()) === 0 && D1.db.prepare("SELECT COUNT(*) n FROM con_later").get().n === 0, await keys());
    // #4443 a to-do step moved to later stays out of the list and the count after a reload (todoQ must carry the later flag)
    await fetch(BASE + '/api/console/todo', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ key: 'ltd1', project: 'game', repo: 'test-owner/test-repo', issue: 895, kind: 'step', title_he: 'צעד לאחר כך', steps_he: ['א'], check: '' }) });
    await p.evaluate(() => load()); await p.waitForSelector('.q[data-k=ltd1]'); const tb = await p.title();
    await expand('ltd1'); await p.locator('.q[data-k=ltd1] [data-snooze]').click(); await inLater('ltd1'); await p.reload(); await inLater('ltd1');
    ok('#4443 a to-do step moved to later stays out of the waiting list and count after a reload, is in the later list, and stays open', !(await keys()).split(',').includes('ltd1') && (await p.title()) !== tb && D1.db.prepare("SELECT status s FROM todos WHERE key='ltd1'").get().s === 'open', await keys());
    // #3954 the needs-you split: two groups, both counted ("להחליט": merge approvals, questions; "לעשות עכשיו": the steps only he can do); what waits on other work is folded under "אחר כך" with what it waits for, not counted
    D1.db.exec('DELETE FROM con_later'); await p.reload(); await p.waitForSelector('.q'); await listMode(); await p.waitForSelector('.q[data-k=ltd1]');
    { const seq = await p.$$eval('.q, .grp', e => e.map(x => x.classList.contains('grp') ? 'G' + x.dataset.g + ':' + x.querySelector('h3').innerText + ' ' + x.querySelector('.n').innerText : x.dataset.k)), nq = (await keys()).split(',').length - 1;
      ok('#3954 the open list has two headed groups with their numbers; the step is last, under "לעשות עכשיו" 1', seq[0] === 'G0:להחליט ' + nq && seq[seq.length - 2] === 'G1:לעשות עכשיו 1' && seq[seq.length - 1] === 'ltd1', seq.join()); }
    const wt0 = await p.title();
    await fetch(BASE + '/api/console/waits', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ waits: [{ repo: 'test-owner/test-repo', key: 'ltd1', on: 'המיזוג של משימה אחרת', when: 'עד מחר' }] }) });
    await p.reload(); await inLater('ltd1');
    ok('#3954 a step that waits on other work is folded under "אחר כך", not counted, says what it waits for, and has no "החזר"', !(await keys()).split(',').includes('ltd1') && (await p.title()) !== wt0 && /מחכה ל: המיזוג של משימה אחרת · עד מחר/.test(await p.locator('#laterlist [data-k=ltd1]').innerText()) && (await p.locator('#laterlist [data-k=ltd1] [data-back]').count()) === 0 && (await p.locator('.grp[data-g="1"] .n').innerText()) === '0', await keys());
    await fetch(BASE + '/api/console/waits', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ waits: [] }) });
    D1.db.exec("DELETE FROM todos WHERE key='ltd1'"); D1.db.exec('DELETE FROM con_later'); await listMode();
    D1.db.exec("DELETE FROM questions WHERE key IN ('wyc','sz1')"); D1.db.exec("DELETE FROM question_why WHERE key IN ('wyc','sz1')"); await p.evaluate(() => { localStorage.removeItem('conSnooze'); return load(); }); }
  // #3737 a card with its Hebrew fields: the order, the buttons, one tap answers with 'נשלח' and the time, no key prompt
  { const CARD = { title: 'תשלום על שירות הקול', asked: 'לשלם עשרים דולר על שירות הקול החדש?', reco: 'כן, לשלם', yes: 'השירות נפתח היום', no: 'הקול נשאר כמו היום' };
    await push('hc1', { why: { why: 'בלי זה אין קול למשימות החדשות', keep: 'money', why_you: 'כסף או מגבלת תשלום', card: CARD }, recommended: 'כן', options: ['כן', 'לא'], text_he: 'שאלה ארוכה וטכנית עם פרטים: PR #12 ועוד' });
    await p.evaluate(() => load()); await p.waitForSelector('.q[data-k=hc1]');
    ok('#3737 the card title is the short Hebrew title, not the long text', (await p.locator('.q[data-k=hc1] .tx').innerText()) === CARD.title);
    await expand('hc1');
    const el = p.locator('.q[data-k=hc1]');
    const order = await el.evaluate(n => [...n.children].map(c => c.dataset.b ? 'box:' + c.dataset.b : c.className.split(' ')[0] || c.tagName.toLowerCase()).join(' '));
    ok('#3737 the order: kind line, title, what is asked, recommendation+why, yes, no, why it needs him, blocks, the buttons, the links, the folded details', order === 'kd tx ask box:rec box:yes box:no box:you box:blocks bt links free details', order);
    const bx2 = await el.locator('.box').allInnerTexts();
    ok('#3737 the recommendation box holds the recommendation AND its why; yes and no say what happens', bx2.length === 5 && /כן, לשלם - בלי זה אין קול/.test(bx2[0]) && /אם כן\s+השירות נפתח היום/.test(bx2[1]) && /אם לא\s+הקול נשאר כמו היום/.test(bx2[2]) && /למה זה אצלך\s+כסף/.test(bx2[3]), JSON.stringify(bx2));
    ok('#3737 the asked line is the card text', (await el.locator('.ask').innerText()) === CARD.asked);
    ok('#3737 the recommended button is first and filled; "תשובה אחרת", "לא עכשיו" and "שאל את ה-AI" are below it; the technical details are folded', /⭐ כן/.test(await el.locator('.bt button').first().innerText()) && (await el.locator('.bt button').first().evaluate(b => b.classList.contains('main'))) && (await el.locator('.links button').allInnerTexts()).join('|') === 'תשובה אחרת…|לא עכשיו|שאל את ה-AI' && (await el.locator('details').evaluate(d => !d.open)));
    ok('#3737 there is no key prompt or key field anywhere on the page', (await p.locator('input[type=password], [placeholder*="מפתח"]').count()) === 0 && !/מפתח (גישה|תשובה)|הקלד מפתח/.test(await p.locator('#app').innerText()));
    await el.locator('.bt button').first().click(); await p.waitForFunction(() => !document.querySelector('.q[data-k=hc1]'));
    ok('#3737 one tap answers (via console) and the card says "נשלח" with the time', D1.db.prepare("SELECT answer,via FROM questions WHERE key='hc1'").get().via === 'console' && (/^✓ נשלח \d\d:\d\d$/.test((await p.locator('.rc[data-k=hc1] .ans').innerText()).trim()) || /✓ נשלח \d\d:\d\d/.test(await p.locator('.rc[data-k=hc1]').innerText())), await p.locator('#app').innerText());
    D1.db.exec("DELETE FROM questions WHERE key='hc1'"); D1.db.exec("DELETE FROM question_why WHERE key='hc1'"); D1.db.exec("DELETE FROM question_card WHERE key='hc1'"); await listMode(); await p.evaluate(() => load()); }
  // #3411 "שאל את ה-AI" on a card: a question about the card goes out as a console message; the reply shows on the card and is never an answer
  { await push('aic', { recommended: 'כן' }); await p.evaluate(() => load()); await p.waitForSelector('.q[data-k=aic]');
    await expand('aic'); const c = p.locator('.q[data-k=aic]');
    ok('#3411 an open card has the link "שאל את ה-AI"; the text box appears only when it is tapped', (await c.locator('[data-ask]').innerText()) === 'שאל את ה-AI' && (await c.locator('.askbox').count()) === 0);
    await c.locator('[data-ask]').click(); const ta = c.locator('.askbox textarea');
    ok('#3411 the box asks "מה לא ברור בשאלה הזאת?" (Hebrew, right to left)', await ta.isVisible() && (await ta.getAttribute('placeholder')) === 'מה לא ברור בשאלה הזאת?' && await p.evaluate(() => getComputedStyle(document.querySelector('.q[data-k=aic] .askbox textarea')).direction === 'rtl'));
    const askBox = await p.evaluate(() => { const b = document.querySelector('.q[data-k=aic] .askbox'), t = b && b.querySelector('textarea'), s = b && b.querySelector('[data-asksend]'); return b && { label: t.getAttribute('aria-label'), text: b.innerText, ph: t.getAttribute('placeholder'), send: s.innerText }; });   // #4470: one atomic read: a redraw between separate reads lost the box
    ok('#3411 the opened box is Hebrew only: placeholder, label, send button; right to left', !!askBox && askBox.label === 'מה לא ברור בשאלה הזאת?' && !/[A-Za-z]/.test(askBox.text + askBox.ph) && askBox.send === 'שליחה', JSON.stringify(askBox));
    await ta.fill('למה צריך את זה?'); await Promise.all([p.waitForResponse(r => /api\/console\/ask$/.test(r.url())), c.locator('[data-asksend]').click()]); await p.waitForSelector('.q[data-k=aic] [data-b=ask-st]');
    const m1 = D1.db.prepare("SELECT * FROM console_msgs WHERE kind='inspector' AND text_he LIKE '%|aic]%'").all();
    ok('#3411 the question is queued as ONE inspector console message with the card key; the card shows waiting', m1.length === 1 && m1[0].status === 'queued' && /\|aic\] למה צריך את זה\?$/.test(m1[0].text_he) && /ממתין/.test(await c.locator('[data-b=ask-st]').innerText()));
    ok('#3411 one question at a time: while it waits the link and the box are gone', (await c.locator('[data-ask]').count()) === 0 && (await c.locator('.askbox').count()) === 0);
    D1.db.exec("UPDATE console_msgs SET status='sent',sent_at=" + Date.now() + " WHERE id=" + m1[0].id); await p.evaluate(() => load()); await p.waitForSelector('.q[data-k=aic] [data-b=ask-st]');
    ok('#3411 sent: the card says נשלח, מחכה לתשובה', /נשלח, מחכה לתשובה/.test(await c.locator('[data-b=ask-st]').innerText()));
    D1.db.exec("UPDATE console_msgs SET reply='זה כדי לדעת איזה צבע', replied_at=" + Date.now() + " WHERE id=" + m1[0].id); await p.evaluate(() => load()); await p.waitForSelector('.q[data-k=aic] [data-b=ai-reply]');
    const rp = await c.locator('[data-b=ai-reply]').innerText();
    ok('#3411 the reply shows on that card with its time and says it is not an answer', /זה כדי לדעת איזה צבע/.test(rp) && /\d\d:\d\d/.test(rp) && /זו לא תשובה לשאלה/.test(rp));
    ok('#3411 never an answer: the card is still open and unanswered; the answer buttons are unchanged and a new question is possible', D1.db.prepare("SELECT answered_at FROM questions WHERE key='aic'").get().answered_at == null && (await c.locator('[data-a]').count()) >= 1 && (await c.locator('[data-ask]').count()) === 1);
    ok('#3411 the page code for the ask never calls the answer route (the code is really read: not empty)', await p.evaluate(() => { const t = askWire.toString() + askHtml.toString(); return t.length > 200 && /api\('ask'/.test(t) && !/answer\(|'answer'|\/answer|pending|decide/.test(t); }));
    ok('#3411 the box, the waiting line, the reply box and the error line hold only Hebrew words (no Latin letters, apart from the fixed label of the link)', await p.evaluate(() => { const c = document.querySelector('.q[data-k=aic]'), t = [...c.querySelectorAll('.box.ai')].map(x => x.innerText).join(' ') + ' ' + askHtml({ repo: 'x/y', key: 'k' }) ; return !/[A-Za-z]{2,}/.test(t.replace(/<[^>]*>/g, ' ')) && /זו לא תשובה לשאלה/.test(t) && !/כפתורים/.test(t); }));
    D1.db.exec("DELETE FROM questions WHERE key='aic'; DELETE FROM console_msgs; DELETE FROM console_state WHERE project='now'"); await p.evaluate(() => load()); await listMode(); }
  // answered tab
  // the page's clock is shifted by tests/mute.js (starts at 10:00) but the worker stamps answered_at with the real clock: move answers onto the page clock, as set() does for asked_at
  D1.db.prepare('UPDATE questions SET answered_at=answered_at-? WHERE answered_at IS NOT NULL').run(skew);
  await p.reload(); await p.waitForSelector('#app[data-screen]');
  await screen(p, 'done'); await p.waitForSelector('.row');
  const t = await p.locator('#app').innerText();
  ok('נענו: what was asked, the answer, where it came from, how long it waited', /שאלה old/.test(t) && /תשובה: לא/.test(t) && /דרך הקונסולה/.test(t) && /חיכתה \d+ שע/.test(t) && /נענתה/.test(t) && /דרך phone/.test(t), t.replace(/\n/g, ' | '));
  ok('נענו: the fake question just answered is listed under נענו', (await p.locator('.row').count()) === 3);
  await snap('answered');
  await p.selectOption('select', '7');
  ok('נענו: filter by issue keeps matching ones', (await p.locator('.row').count()) === 3);
  await p.selectOption('select', '');
  await screen(p, 'health');
  ok('#3410 בריאות: the owner-facing update is listed under "עדכונים" and not counted as a question', /עדכונים[\s\S]*הודעה שלא שאלה/.test(await p.locator('#app').innerText()) && (await p.locator('.upd').count()) === 1 && (await p.title()) === '(1) מחכה לך');
  await snap('updates');
  // #1084 the weekly owner page (tab 'שבועי'): four short sections from fake data, read-only, private (read key), RTL, no sideways scroll
  { const WK = { v: 1, week: '2026-W49',
      system: { word: 'יש בעיות', overall: 'r', counts: '8 מתוך 12 תקינים', reds: [{ id: 'Q3', label: 'בדיקות על main', state: 'מתקן' }], more: 0 },
      game: { word: 'הכל תקין', overall: 'g', reds: [], yellow: 2 },
      play: { links: [{ label: 'דוח המשחק השבועי', url: 'https://example.test/api/log/health' }] },
      fixed: { days: 7, count: 3, items: [{ src: 'system', id: 'Q3', label: 'בדיקות על main', n: 3 }] } };
    const put = o => fetch(BASE + '/api/console/state', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ project: 'weekly', repo: 'o/r', state: o }) });
    const wk = async () => { await p.reload(); await p.waitForSelector('#app[data-screen]'); await screen(p, 'health'); const d = p.locator('#wkr'); if (await d.count()) { await d.locator('summary').click(); await p.waitForSelector('.wk'); } };
    await screen(p, 'health'); await p.reload(); await p.waitForSelector('#app[data-screen]'); await screen(p, 'health');
    ok('#1084 weekly report row: no page yet says so, nothing invented', /עוד אין דוח שבועי/.test(await p.locator('#app').innerText()) && (await p.locator('.wk').count()) === 0);
    ok('#1084 weekly tab: the push is accepted', (await put(WK)).status === 200);
    D1.db.prepare("UPDATE console_state SET at=? WHERE project='weekly'").run(Date.now() - skew - 2 * 6e4);   // pushed 2 min ago on the browser's clock
    await wk();
    const wt = await p.locator('#app').innerText(), heads = await p.locator('.wk h2').allInnerTexts();
    ok('#1084 weekly tab: exactly the four sections in order (system health, game health, play report, fixed by itself)', JSON.stringify(heads) === JSON.stringify(['בריאות המערכת', 'בריאות המשחק', 'דוח המשחק', 'מה תוקן לבד']), heads.join('|'));
    ok('#1084 weekly tab: system word + count + red with its state; game word; fixed count', /יש בעיות/.test(wt) && /8 מתוך 12 תקינים/.test(wt) && /Q3.*מתקן/.test(wt) && /הכל תקין/.test(wt) && /2 לתשומת לב/.test(wt) && /3\s+Q3/.test(wt), wt);
    ok('#1084 weekly tab: the play report is a link (https, new tab, noopener), no numbers of play on the page', (await p.locator('.wk a[href="https://example.test/api/log/health"][target=_blank][rel=noopener]').count()) === 1);
    ok('#1084 weekly tab: read-only (no input, textarea, form or button inside the page) and RTL, no sideways scroll', (await p.locator('.wk input, .wk textarea, .wk form, .wk button').count()) === 0 && (await p.evaluate(() => location.hash)) === '#/health' && (await p.evaluate(() => document.documentElement.dir)) === 'rtl' && await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    ok('#3410 the weekly report is a row of the health screen (address #/health), not a screen of its own: the back button is there and there is no tab bar', (await p.locator('#app > button.back').count()) === 1 && (await p.locator('nav').count()) === 0);
    ok('#1084 weekly tab: a page pushed 2 min ago has no stale line', !/ישן/.test(await p.locator('#app').innerText()));
    await snap('weekly');
    // older than 30 min: the stale line; same data
    D1.db.prepare("UPDATE console_state SET at=? WHERE project='weekly'").run(Date.now() - skew - 45 * 6e4);
    await wk();
    ok('#1084 weekly tab: older than 30 min says "ישן: אולי המחשב כבוי"', /ישן: אולי המחשב כבוי/.test(await p.locator('#app').innerText()));
    // green everywhere and nothing fixed: short, calm
    await put({ ...WK, system: { word: 'הכל תקין', overall: 'g', counts: '12 מתוך 12 תקינים', reds: [], more: 0 }, fixed: { days: 7, count: 0, items: [] } });
    await wk();
    ok('#1084 weekly tab: all green and nothing fixed = no red list, "לא היה צורך"', (await p.locator('.wk li').count()) === 0 && /לא היה צורך/.test(await p.locator('#app').innerText()));
    await screen(p, 'open'); await p.reload(); await p.waitForSelector('.q'); }
  // #2760 the Factory journal view (tab 'יומן'): ONE real stall from the real code (journal_fixture.py drives sos.tick), pushed through the real API, filtered on the page
  { const { execFileSync } = require('child_process');
    const nowS = Math.floor((Date.now() - skew) / 1000);
    const FX = JSON.parse(execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(nowS)], { encoding: 'utf8' }));
    const put = (o, k = 'push-k') => jput(o, k);
    const open = async () => { await p.reload(); await p.waitForSelector('#app[data-screen]'); await screen(p, 'journal'); await p.waitForSelector('#jstore, #jnone, #jerr'); await p.waitForTimeout(150); };   // a FINAL state (the read is done), never the 'loading' line: waiting on any '.sm' hung when the read finished first (#2761)
    const evN = async () => (await p.locator('.ev').count());
    // while the read is still running the tab says 'loading', never 'no journal yet' (the read is held back here, so the check is not timing-bound)
    { let go; const held = new Promise(x => { go = x; }); await p.route('**/api/console/journal', async r => { await held; await r.continue(); });
      await p.reload(); await p.waitForSelector('#app[data-screen]'); await screen(p, 'journal');
      ok('#2761 journal tab: while the read runs it says "טוען", not "עוד אין יומן"', await p.locator('#jload').count() === 1 && await p.locator('#jnone').count() === 0);
      go(); await p.waitForSelector('#jnone'); await p.unroute('**/api/console/journal'); }
    await open();
    ok('#2760 journal tab: nothing pushed yet says "לא ידוע", no events invented', /לא ידוע/.test(await p.locator('#app').innerText()) && await evN() === 0);
    ok('#2760 journal tab: the push key writes it (the real payload of the real code)', (await put(FX)).status === 200);
    { const t0 = nowS;      // #3564 a PC-off gap in the last hours: the home strip says 'PC off' and draws it as its own block
      await put({ ...FX, pc_off: [{ from: t0 - 4 * 3600, to: t0 - 3600, label: 'PC off' }] }); await p.reload(); await p.waitForSelector('#app[data-screen]'); await screen(p, '');
      await p.waitForSelector('button.strip .bars'); const offN = await p.locator('.bars b.off').count();
      ok('#3564 the home strip draws a PC-off gap as "PC off" blocks, not as empty hours', offN >= 2 && offN <= 4 && (await p.locator('#pcoff').innerText()) === 'PC off');
      await put(FX); await p.reload(); await p.waitForSelector('#app[data-screen]'); await screen(p, 'journal'); await p.waitForSelector('#jstore, #jnone, #jerr'); await p.waitForTimeout(150); }
    ok('#2760 journal tab: the read key cannot push', (await put(FX, 'read-k')).status === 403);
    D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 2 * 6e4);
    await open();
    const txt = async () => await p.locator('#app').innerText();
    ok('#2760 journal tab: the seven real events show, newest first', await evN() === 7 && /7 מתוך 7 אירועים/.test(await txt()));
    const raws = async () => await p.locator('.ev .more .raw').allTextContents();      // #3408 the raw event name is in the details only
    ok('#2760 journal tab: the stall is visible end to end: open, owner, action, resolved (one id), then the task events', (await raws()).join() === 'work_held,worker_up,work_started,incident_resolved,incident_action,incident_owner,incident_open', (await raws()).join());
    const ids = await p.locator('.ev', { hasText: 'incident_' }).evaluateAll(l => [...new Set(l.map(x => x.querySelector('.more div:nth-child(3) bdi').textContent))]);
    ok('#2760 journal tab: the whole stall carries ONE correlation id', ids.length === 1 && /^inc-sos-/.test(ids[0]), ids.join());
    ok('#2760 journal tab: severity is a word, not only a colour; the error shows "שגיאה"', /שגיאה/.test(await p.locator('.ev.error').innerText()));
    ok('#2760 journal tab: requested / cap / actual of an unknown source say "לא ידוע", never 0', /מבוקש\s+לא ידוע\s+·\s+מומלץ\s+לא ידוע\s+·\s+בפועל\s+לא ידוע/.test(await p.locator('#jlanes').innerText()) && /עובדים: לא ידוע/.test(await p.locator('#jlanes').innerText()));
    // #3408 the filters are chips (all, problems, merges, workers, questions, restarts) plus a search by task number or word; the old dropdowns are gone
    const chip = async c => { await p.click('#jfilters .jchips button[data-c=' + c + ']'); await p.waitForTimeout(80); };
    const search = async v => { await p.fill('#jq', v); await p.waitForTimeout(80); };
    ok('#3408 filters: six chips in Hebrew, "הכול" pressed, plus one search field; no dropdown filter and no old filter bar is left', (await p.locator('#jfilters .jchips button').allInnerTexts()).join('|') === 'הכול|בעיות|מיזוגים|עובדים|שאלות|הפעלות מחדש'
      && await p.locator('#jfilters .jchips button[aria-pressed=true]').innerText() === 'הכול' && await p.locator('#jq').count() === 1 && await p.locator('#app select, .jf').count() === 0 && !/[A-Za-z]/.test(await p.locator('#jfilters').innerText()));
    await chip('prob'); ok('#3408 chip problems: the four events of the stall (open, owner, action, resolved), the count follows', await evN() === 4 && /4 מתוך 7 אירועים/.test(await txt()) && await p.locator('#jfilters .jchips button[aria-pressed=true]').innerText() === 'בעיות');
    await chip('work'); ok('#3408 chip workers: the three task events', await evN() === 3 && /3 מתוך 7/.test(await txt()));
    await chip('merge'); ok('#3408 chip merges: nothing matches in this fixture, and it says so in words, not "all quiet"', await evN() === 0 && (await p.locator('#jempty').innerText()) === 'אין אירועים שמתאימים למסנן');
    await chip('all');
    await search('77'); ok('#3408 search by task number: the three events of task 77', await evN() === 3 && /3 מתוך 7/.test(await txt()));
    await search('#77'); ok('#3408 search "#77" is the same as "77"', await evN() === 3);
    await search('zzzz'); ok('#3408 search with no match: the empty line', await evN() === 0 && (await p.locator('#jempty').innerText()) === 'אין אירועים שמתאימים למסנן');
    await chip('prob'); await search('77'); ok('#3408 chip + search together: both must match (no problem event is of task 77)', await evN() === 0);
    await search(''); await chip('all');
    ok('#3408 filters: the chip and the search survive the redraw of the page', await (async () => { await chip('work'); await search('77'); await p.evaluate(() => load()); await p.waitForFunction(() => !document.querySelector('#jload') && document.querySelector('#jlist .ev')); return (await p.locator('#jfilters .jchips button[aria-pressed=true]').innerText()) === 'עובדים' && (await p.inputValue('#jq')) === '77' && await evN() === 3; })());
    await search(''); await chip('all'); await p.waitForFunction(() => document.querySelectorAll('.ev').length === 7);   // #4470: wait for the state, not a fixed 80 ms: a slow redraw left the list filtered when the next check ran
    ok('#3408 filters: cleared, all seven show again', await evN() === 7);
    // #3408 the row: time, icon, ONE plain Hebrew sentence; the raw event name, source and ids are in the details only
    { const r = p.locator('.ev', { hasText: 'incident_open' }).first();
      const cells = await r.evaluate(x => ({ tm: x.querySelector('.tm').innerText, ic: !!x.querySelector('summary svg.ico use'), sv: x.querySelector('.sv') ? x.querySelector('.sv').innerText : '', tx: x.querySelector('.tx').innerText, sum: x.querySelector('summary').innerText, open: x.open, moreShown: x.querySelector('.more').checkVisibility({ contentVisibilityAuto: true, visibilityProperty: true }), txH: x.querySelector('.tx').getBoundingClientRect().height, txLH: parseFloat(getComputedStyle(x.querySelector('.tx')).lineHeight) || 20 }));
      ok('#3408 row: time (Israel hh:mm), an icon, the severity word for an error and ONE Hebrew sentence; no raw event name, source or id in the row', /^\d\d:\d\d$/.test(cells.tm) && cells.ic && /שגיאה/.test(cells.sv) && cells.tx === 'נפתחה בעיה שדורשת טיפול' && !/incident_|sos|inc-/.test(cells.sum), JSON.stringify(cells));
      ok('#2888 row: task, PR, blockers and full text are hidden until opened', !cells.open && !cells.moreShown && cells.txH < 2.2 * cells.txLH, JSON.stringify(cells));
      await r.locator('summary').click(); await p.waitForTimeout(60);
      ok('#3408 row: opening shows the date, the source, the task, the worker, the id and the raw event name; a missing value says "לא ידוע"', await r.evaluate(x => x.open && /מקור\s+sos/.test(x.querySelector('.more').innerText) && /משימה: לא ידועה/.test(x.querySelector('.more').innerText) && /עובד לא ידוע/.test(x.querySelector('.more').innerText) && x.querySelector('.more .raw').innerText === 'incident_open'));
      await r.locator('summary').click(); }
    // the forecast: its own dashed section, apart from the events
    const fc = p.locator('#jfc');
    ok('#2760 forecast: its own section, labelled a forecast that is not an event and not kept in the journal', await fc.count() === 1 && /תחזית ל-24 השעות הבאות/.test(await fc.innerText()) && /לא אירועים: היא לא נשמרת ביומן/.test(await fc.innerText()) && await p.locator('.ev #jfc, #jfc .ev').count() === 0);
    const ft = await fc.innerText();
    ok('#2760 forecast: priority order, a blocker, the ETA, its source and last-updated time', ft.indexOf('#10') < ft.indexOf('#11') && ft.indexOf('#11') < ft.indexOf('#12') && /חסום על ידי\s+#11/.test(ft) && /מקור:\s+dashboard eta_plan/.test(ft) && /עודכן לפני 2 דק׳/.test(ft) && /צפי:\s+\d\d:\d\d/.test(ft), ft);
    ok('#2760 forecast: an ETA the scheduler does not have is shown as unknown with its reason', /צפי:\s+לא ידוע\s+\(no speed measured yet\)/.test(ft), ft);
    ok('#2760 forecast: the next nightly retro is a scheduled window', /סיכום לילי:\s+\d\d:\d\d/.test(ft));
    ok('#2760 journal tab: read-only (no input, textarea, form or write button in the events and the forecast; the only buttons there are "follow this task"), RTL, no sideways scroll', (await p.locator('.ev input, .ev textarea, .ev button:not([data-follow]), #jfc input, #jfc button, #jfc textarea, #app form').count()) === 0 && await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    ok('#3408 forecast: unchanged, still its own folded section, apart from the event list', await p.locator('#jfc').count() === 1 && await p.locator('#jlist #jfc').count() === 0);
    await p.evaluate(() => document.querySelector('.ev').scrollIntoView()); await snap('journal');
    // #2761 an entry added through the shared API shows in the same list, marked with its source (set by the server) and time; the page itself has no way to add
    { const r = await fetch(BASE + '/api/console/journal', { method: 'POST', headers: { 'x-console-key': 'jadd-k' }, body: JSON.stringify({ text: 'the stall was the cloud queue', kind: 'note', task: 77 }) });
      ok('#2761 journal tab: the add key adds an entry through the API', r.status === 200);
      await open(); await search('cloud queue');
      ok('#2761 journal tab: the added entry shows in the list with its source "dot-api", its text and the task, and the source filter finds it (1 of 8)', await evN() === 1 && /dot-api/.test(await p.locator('#app').textContent()) && /the stall was the cloud queue/.test(await p.locator('#app').textContent()) && /#77/.test(await p.locator('#app').textContent()) && /1 מתוך 8 אירועים/.test(await p.locator('#app').textContent()));
      await search('');
      ok('#2761 journal tab: still read only after an add (no input or button for adding)', (await p.locator('.ev input, .ev textarea, .ev button:not([data-follow]), #jfc input, #jfc button, #jfc textarea, #app form').count()) === 0); }
    // stale and unknown are shown as such
    // #2782 cached item info: the row's task shows title, state and labels from the pushed row; stale says when it was refreshed; missing says unknown (never a GitHub request from the page)
    { const gh = []; p.on('request', r => { if (/github\.com/.test(r.url())) gh.push(r.url()); });
      await put(FX); D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4); await open();
      const it = p.locator('#app [data-item=stale]').first(), t = await p.locator('#app').textContent();
      ok('#2782 journal tab: a row of task 77 shows its cached title, state and label', /Pack task seventy seven/.test(t) && /משימה פתוח/.test(t) && await it.count() === 1 && /pack/.test(await it.textContent()));
      ok('#2782 journal tab: a stale cached item says it is old and when it was refreshed', /ישן: רוענן לפני/.test(await it.textContent()));
      await put({ ...FX, items: { at: null, list: [{ n: 77, f: 'missing' }] } }); D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4); await open();
      ok('#2782 journal tab: a missing cached item says unknown and that no refresh happened yet, never an invented title', await p.locator('#app [data-item=missing]').count() >= 1 && !/Pack task seventy seven/.test(await p.locator('#app').textContent()) && /עוד לא היה/.test(await p.locator('#app [data-item=missing]').first().textContent()));
      ok('#2782 journal tab: no request to GitHub for any item', gh.length === 0, gh.join());
      await put(FX); }
    D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 45 * 6e4); await open();
    ok('#2760 journal tab: a push older than 30 min says "ישן: אולי המחשב כבוי"', /ישן: אולי המחשב כבוי/.test(await txt()));
    // #4264 the diary is read in at most 6 pages of 100 (the newest 600): when it holds more, the page says where the list starts (store.routine_from is the page's own)
    const MANY = Array.from({ length: 650 }, (_, i) => ({ id: 'zz' + String(i).padStart(4, '0'), t: Math.floor(nowS) - 3000 + i, s: 'runner', v: 'info', e: 'work_started', c: 'task-' + (3000 + i), k: 3000 + i }));
    const OLDINC = { id: 'aa-oldinc', t: Math.floor(nowS) - 90000, s: 'runner', v: 'error', e: 'work_failed', c: 'task-4001', k: 4001 };
    const OLDRES = { id: 'aa-oldres', t: Math.floor(nowS) - 89000, s: 'sos', v: 'info', e: 'incident_resolved', c: 'inc-sos-4002' };      // #4264 fix round: an incident's resolved row is INFO level
    await put({ ...FX, __diary: [...FX.__diary, OLDINC, OLDRES, ...MANY] }); D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4); await open();
    ok('#3004 journal tab: when routine_from is set the page says from what time routine events start (incidents: all 48 h)', await p.locator('#jroutine').count() === 1 && (await p.locator('#jroutine').innerText()).includes(await p.evaluate(() => hmS(journal.s.store.routine_from))) && await p.evaluate(() => Number.isInteger(journal.s.store.routine_from) && journal.s.events.filter(e => e.k >= 3000).length > 500) && /תקלות: כל 48 השעות/.test(await p.locator('#jroutine').innerText()));
    ok('#4264 journal tab: an incident older than the 600-row cut is still listed (errors are read for the whole 48 h)', await p.evaluate(() => journal.s.events.some(e => e.k === 4001 && e.v === 'error') && journal.s.events[0].t === journal.s.events.map(x => x.t).sort((a, b) => a - b)[0]));
    ok('#4264 journal tab: an old incident_resolved row (info level) beyond the 600-row cut is still listed (incident_* rows are read for the whole 48 h)', await p.evaluate(() => journal.s.events.some(e => e.e === 'incident_resolved' && e.c === 'inc-sos-4002')));
    await put(FX); D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4); await open();
    ok('#3004 journal tab: no routine_from, no #jroutine line', await p.locator('#jroutine').count() === 0);
    const U = { ...FX, __diary: [], store: { state: 'unknown', newest_age_s: null, n: 0 }, forecast: { ...FX.forecast, state: 'unknown', updated_at: null, items: [], windows: [] } };
    await put(U); D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4); await open();
    ok('#2760 journal tab: an empty store is "לא ידוע", not "all quiet"; the forecast is unknown too', /לא ידוע: עוד לא נרשם אף אירוע/.test(await txt()) && /לא ידוע: אין נתוני תזמון/.test(await p.locator('#jfc').innerText()) && await evN() === 1 && /dot-api/.test(await p.locator('.ev').textContent()));   // only the one entry added through the API (#2761), no event invented
    const S = { ...FX, store: { state: 'stale', newest_age_s: 40 * 3600, n: 0 }, __diary: [], forecast: { ...FX.forecast, state: 'stale' } };
    await put(S); D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4); await open();
    ok('#2760 journal tab: a stale store says how old the newest event is; a stale forecast says "(ישן)"', /ישן: האירוע האחרון לפני/.test(await txt()) && /\(ישן\)/.test(await p.locator('#jfc').innerText()));
    await p.route('**/api/console/journal', r => r.fulfill({ status: 500, body: '{}' })); await open();
    ok('#2760 journal tab: a failed read says so (not "no journal yet"), and keeps the last data', await p.locator('#jerr').count() === 1 && /לא הצלחתי לקרוא את היומן/.test(await txt()) && !/עוד אין יומן/.test(await txt()));
    await p.unroute('**/api/console/journal');
    ok('#2760 journal tab: the other cards never list the journal row (the status card shape is different)', !(await (await fetch(BASE + '/api/console/state', { headers: { 'x-console-key': 'read-k' } })).json()).states.some(x => x.project === 'journal'));
    // ----- #3407 the journal timeline: five bands on one time axis and a card for any moment. The samples are REAL `sample` events written by the real code (journal_fixture.py tl) and pushed through the real API -----
    { const FXT = JSON.parse(execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(nowS), 'tl'], { encoding: 'utf8' }));
      const B0 = Math.floor(nowS / 900) * 900, hm = t => new Date(t * 1000).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Jerusalem' });
      const fresh = () => D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4);
      const reqs = []; const onReq = r => { if (r.url().startsWith(BASE)) reqs.push(new URL(r.url()).pathname); }; p.on('request', onReq);
      await put(FXT); fresh(); reqs.length = 0; await open(); await p.waitForSelector('#tl svg');
      const tl = p.locator('#tl'), card = p.locator('#tlcard'), slot = k => p.locator('#tl rect.hit[data-s="' + (B0 - k * 900) + '"]');
      const nodC = async () => p.$$eval('#tl rect.nod', rs => rs.map(r => r.getAttribute('class').replace('nod ', '')));
      ok('#3407 timeline: right under the day of the mockup (#5125): five bands on one axis, in Hebrew, above the event list and the forecast', await tl.count() === 1 && await p.evaluate(() => { const a = document.querySelector('#tl').getBoundingClientRect(), b = document.querySelector('#jcount').getBoundingClientRect(); return a.bottom <= b.top && [...document.querySelector('#app').children].filter(x => !x.matches('button.back')).slice(0, 2).map(x => x.id).join() === 'day,tl'; })
        && /ציר הזמן/.test(await tl.locator('h2').innerText()));
      const svgText = await tl.locator('svg text.bl').allTextContents();
      ok('#3407 timeline: the five band names are on the axis', svgText.join('|') === 'עובדים|אפשר להתחיל|מחכות למשימה|מוזגו|בעיות', svgText.join('|'));
      ok('#3407 timeline: range chips 6 שעות / 24 שעות / 7 ימים, 24 hours pressed, 96 quarter-hour slots', (await tl.locator('.chips button').allInnerTexts()).join('|') === '6 שעות|24 שעות|7 ימים' && await tl.locator('.chips button[aria-pressed=true]').innerText() === '24 שעות' && await tl.locator('rect.hit').count() === 96);
      const reqN = reqs.length;      // everything the page asked for while it opened; from here on a tap, a hover and a range change must ask for nothing
      ok('#3407 timeline: inline SVG only: no chart library (no external script, no other file), the SVG is in the page', await p.evaluate(() => [...document.scripts].every(x => !x.src) && !document.querySelector('link[rel=stylesheet], img') && document.querySelector('#tl svg') !== null));
      ok('#3407 timeline: drawn from the buckets: 6 slots with data, the rest hatched "אין נתונים" (the PC-off stretch and the time before the first sample), nothing guessed backwards', await tl.locator('g.sl').count() === 6 && await tl.locator('rect.nod').count() >= 2 && (await nodC()).every(c => /^c[012]$/.test(c)) && /אין נתונים/.test(await tl.locator('.lg').innerText()));      // #3738 the words sit on a block only when it is wide enough; the legend always names them
      ok('#3407 timeline: a bucket with no worker has a red mark (3 of them: 2 with nothing ready, 1 with no worker allowed)', await tl.locator('rect.zw').count() === 3);
      ok('#3407 timeline: dashed line for the allowed count, merges as dots (bigger for more), a red span for the open problem', await tl.locator('line.al').count() === 6 && await tl.locator('circle.mg').count() === 1 && await tl.locator('rect.pb').count() === 1);
      // the default card is the newest moment; a tap moves it
      ok('#3407 card: opens on the newest time with the one sentence "כל 3 העובדים המומלצים רצים"', /כל 3 העובדים המומלצים רצים/.test(await card.innerText()));
      await slot(1).hover();
      let c = await card.innerText();
      ok('#3407 card: a tap shows the time, the sentence "2 מתוך 3 עובדים: חסר אחד" and the numbers (workers of allowed, can start, blocked, merged, problems, waits for you)', c.includes(hm(B0 - 900)) && /2 מתוך 3 עובדים: חסר אחד/.test(c)
        && /עובדים מתוך מומלצים\s*2\/3/.test(c) && /אפשר להתחיל\s*4/.test(c) && /מחכות למשימה אחרת\s*3/.test(c) && /מוזגו ברבע שעה\s*2/.test(c) && /בעיות פתוחות\s*אין/.test(c) && /מחכות לך\s*2/.test(c), c);
      ok('#3407 timeline: the tapped time is outlined (the outline sits on that slot)', await p.evaluate(t => { const r = document.querySelector('#tl rect.sel'), h = document.querySelector('#tl rect.hit[data-s="' + t + '"]'); return !!r && r.getAttribute('x') === h.getAttribute('x'); }, B0 - 900));
      await slot(2).hover(); c = await card.innerText();
      ok('#3407 card: a quarter hour with no worker says WHY in words (nothing ready), not a bare 0', /אף עובד לא רץ/.test(c) && /אין משימות מוכנות להתחלה/.test(c), c);
      await slot(13).hover(); c = await card.innerText();
      ok('#3407 card: no worker because none is allowed says so', /לא הומלץ אף עובד/.test(c), c);
      await slot(12).hover(); c = await card.innerText();
      ok('#3407 card: an open problem shows in the card', /בעיות פתוחות\s*יש/.test(c) && /עובד אחד מתוך 3|1 מתוך 3/.test(c), c);
      await slot(6).hover(); c = await card.innerText();
      ok('#3407 card: a no-data stretch says there is no data and from when to when (the whole stretch), and that the PC was off', /אין נתונים/.test(c) && c.includes(hm(B0 - 11 * 900)) && c.includes(hm(B0 - 3 * 900)) && /המחשב כבוי: מ-/.test(c) && !/עובדים מתוך מומלצים/.test(c), c);
      ok('#3407 card: a PC-off gap that covers only PART of a no-data stretch labels only that part (own from-to); the rest stays no data; a gap outside says nothing',
        await p.evaluate(() => { const sl = [0, 1, 2, 3].map(i => ({ t0: 1000 + i * 900, t1: 1900 + i * 900, nd: true, b: [] }));
          const part = tlCard(sl, 0, '24', [[2800, 3000, 1]]), none = tlCard(sl, 0, '24', [[9000, 9500, 1]]), all = tlCard(sl, 0, '24', [[0, 99999, 1]]);
          return /המחשב כבוי: מ-/.test(part) && part.includes(hmS(2800)) && part.includes(hmS(3000)) && part.includes(hmS(1000)) && part.includes(hmS(4600)) && /לא ידוע: מ-/.test(part) && !/המחשב כבוי: מ-/.test(none) && /לא ידוע: מ-/.test(none) && all.includes(hmS(1000)) && all.includes(hmS(4600)) && (all.match(/המחשב כבוי: מ-/g) || []).length === 1 && !/לא ידוע: מ-/.test(all); }));      // #3738 every part of the stretch says why: the recorded PC-off part, the rest 'unknown'
      await slot(40).hover(); c = await card.innerText();
      ok('#3407 card: the time before the first sample is no data too, with a working PC it says the watchdog was silent, and the PC-off note is NOT guessed there', /אין נתונים: אין נתונים מהשומר/.test(c) && !/המחשב כבוי: מ-/.test(c), c);
      ok('#3407 legend: straight under the chart (before the card), with a hatched "אין נתונים" swatch, so the 2 h PC-off stretch (hatched, too narrow for words) is explained on screen', await p.evaluate(() => { const lg = document.querySelector('#tl .lg'), sv = document.querySelector('#tl .tlbox'), cd = document.querySelector('#tlcard'); return !!lg && !!lg.querySelector('i.hx') && /אין נתונים/.test(lg.innerText) && sv.compareDocumentPosition(lg) & 4 && lg.compareDocumentPosition(cd) & 4; })
        && (await tl.locator('text.nt').allTextContents()).join() === 'אין נתונים מהשומר');      // #3738 only the wide block has its reason in words; the 2 h PC-off one (8 slots) has none, the legend explains it
      ok('#3407 card: "governor" is the catch-all of the lane count, so a zero-worker bucket tagged with it never gets an invented reason ("הסיבה לא ידועה"); a real one (nothing ready) keeps its words; no worker allowed stays as is',
        await p.evaluate(() => [tlSentence([0, 3, 2, 4, 0, 0, 0, 1, 'governor']), tlSentence([0, 3, 0, 4, 0, 0, 0, 1, 'none ready']), tlSentence([0, 0, 0, 4, 0, 0, 0, 1, 'governor'])].join('|')) === 'אף עובד לא רץ: הסיבה לא ידועה|אף עובד לא רץ: אין משימות מוכנות להתחלה|לא הומלץ אף עובד');
      ok('#5061 card: every missing-worker bucket says why - a GitHub read gap has its own cause line, and the causes of the runner pass have words (a PC under load, a full disk, a pass that did not run)',
        await p.evaluate(() => [tlSentence([null, null, null, null, null, 0, 1, null, 'poller']), tlSentence([null, null, null, null, null, 0, 1, null, 'unknown']), ...['pc load', 'disk', 'dead sessions', 'pass stale'].map(w => tlSentence([0, 3, 2, 4, 0, 0, 0, 1, w]))].join('|')) === 'קריאת GitHub לא התעדכנה, ולכן לא ידוע כמה עובדים עבדו בזמן הזה|מספר העובדים לא ידוע בזמן הזה|אף עובד לא רץ: המחשב עמוס, אז אין התחלה מקומית|אף עובד לא רץ: נגמר המקום בדיסק|אף עובד לא רץ: יש חלונות עבודה תקועים שחוסמים התחלה|אף עובד לא רץ: סבב ההפעלה לא רץ ב-15 הדקות האחרונות');
      ok('#3373 card: a zero-worker bucket whose reason is "no start" (lanes allowed, work ready, nothing started) says so in a plain sentence, never "the reason is not known"',
        await p.evaluate(() => tlSentence([0, 3, 2, 4, 0, 0, 0, 1, 'no start'])) === 'אף עובד לא רץ: יש מקום לעובד ויש משימה מוכנה, אבל שום עבודה לא התחילה');
      if (L.variant === 'desktop') { await slot(1).hover(); await p.mouse.move(0, 0); await slot(0).hover();
        ok('#3407 card: hovering a time shows its card too (desktop)', /כל 3 העובדים המומלצים רצים/.test(await card.innerText())); }
      await tl.locator('.chips button', { hasText: '6 שעות' }).click();
      ok('#3407 range: 6 hours = the newest 24 quarter hours, the chip is pressed, the card stays on a time that is still in the range', await tl.locator('rect.hit').count() === 24 && await tl.locator('.chips button[aria-pressed=true]').innerText() === '6 שעות' && await tl.locator('g.sl').count() === 6);
      await tl.locator('.chips button', { hasText: '7 ימים' }).click();
      ok('#3407 range: 7 days = 168 hourly slots from the week buckets, and the card says how many merged "בשעה"', await tl.locator('rect.hit').count() === 168 && await tl.locator('g.sl').count() >= 1);
      await tl.locator('rect.hit').last().hover(); ok('#3407 range: in 7 days the card counts merges per hour', /מוזגו בשעה/.test(await card.innerText()), await card.innerText());
      await tl.locator('.chips button', { hasText: '24 שעות' }).click();
      ok('#3407 timeline: no new request: taps, hovers and the three ranges asked for nothing (the same journal row is redrawn)', reqs.length === reqN, reqs.slice(reqN).join());
      ok('#3407 timeline: RTL page, time runs left to right, only Hebrew words (no English label) and no sideways scroll', await p.evaluate(() => getComputedStyle(document.querySelector('#tl .tlbox')).direction === 'ltr' && document.dir !== 'ltr' && document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1)
        && !/[A-Za-z]{2,}/.test(await tl.innerText()) && await p.evaluate(() => { const r = [...document.querySelectorAll('#tl rect.hit')].map(x => x.getBoundingClientRect().x); return r.every((x, i) => i === 0 || x > r[i - 1]); }));
      ok('#3407 timeline: the chips and the plot fit the width and the chips are tap-size (44 px)', await p.evaluate(() => { const w = document.documentElement.clientWidth; return [...document.querySelectorAll('#tl .chips button')].every(b => { const r = b.getBoundingClientRect(); return r.height >= 44 && r.right <= w + 1 && r.left >= -1; }) && document.querySelector('#tl svg').getBoundingClientRect().right <= w + 1; }));
      await p.evaluate(() => document.querySelector('#tl').scrollIntoView()); await snap('timeline');
      ok('#3407 the existing event list and the forecast stay below the timeline', await p.locator('#jcount').count() === 1 && await p.locator('#jfc').count() === 1);
      // an older push (7-value buckets, no waits / why): the card says "לא ידוע" for them, never 0; no buckets at all: one honest line
      await put({ ...FXT, day: FXT.day.map(b => b.slice(0, 7)), week: FXT.week.map(b => b.slice(0, 7)) }); fresh(); await open(); await p.waitForSelector('#tl svg'); await slot(1).hover(); c = await card.innerText();
      ok('#3407 card: a bucket without the waits-for-you value says "לא ידוע", never 0', /מחכות לך\s*לא ידוע/.test(c), c);
      await slot(2).hover(); c = await card.innerText();
      ok('#3407 card: no worker and the reason was not recorded: says so, no invented reason', /אף עובד לא רץ/.test(c) && /הסיבה לא ידועה/.test(c), c);
      { const X = { ...FXT }; delete X.day; delete X.week; await put(X); fresh(); await open();
        ok('#3407 timeline: no buckets in the row: says "לא ידוע", no empty chart that looks like all quiet', await p.locator('#tl svg').count() === 0 && /ציר הזמן/.test(await p.locator('#tl').innerText()) && /לא ידוע/.test(await p.locator('#tl').innerText())); }
      // ----- #3738 the 24 h / 7 days switch, the project switch, a reason for every no-data stretch, a tap opens the diary at that time -----
      await put(FXT); fresh(); await open(); await p.waitForSelector('#tl svg');
      ok('#3738 range switch: 24 hours = 96 slots, 7 days = 168 slots, the chip pressed follows (24 h / 7 days)', await tl.locator('rect.hit').count() === 96 && await (async () => { await tl.locator('.chips button', { hasText: '7 ימים' }).click(); const n = await tl.locator('rect.hit').count(); await tl.locator('.chips button', { hasText: '24 שעות' }).click(); return n === 168 && await tl.locator('rect.hit').count() === 96; })());
      ok('#3738 every no-data stretch is labelled: each hatched block has one of the three reasons as a class (PC off / watchdog silent / unknown), none is plain grey', (await nodC()).length >= 2 && (await nodC()).every(c => /^c[012]$/.test(c)) && (await nodC()).includes('c1'), (await nodC()).join());
      ok('#3738 the legend names the three reasons in words, each with its own hatch', await p.evaluate(() => { const l = document.querySelector('#tl .lg'); return ['המחשב כבוי', 'אין נתונים מהשומר', 'לא ידוע'].every(w => l.innerText.includes(w)) && l.querySelectorAll('i.hx').length === 3; }));
      const ndSlot = async code => p.evaluate(c => { const m = tlCtx.sl.filter(y => y.nd && y.nc === c), x = m[m.length >> 1]; return x ? x.t0 : null; }, code);      // the middle one: a 1.7 px slot at the very edge of the plot cannot be hit reliably on a phone
      await tl.locator('.chips button', { hasText: '7 ימים' }).click(); const unkSlot = await ndSlot(0); await tl.locator('.chips button', { hasText: '24 שעות' }).click(); const pcSlot = await ndSlot(1);
      ok('#3738 the PC-off stretch of the fixture is found as "המחשב כבוי" (the recorded gap), the 7 days before the journal has any event as "לא ידוע"', pcSlot != null && unkSlot != null);
      await p.locator('#tl rect.hit[data-s="' + pcSlot + '"]').hover(); c = await card.innerText();
      ok('#3738 card of a PC-off moment: "אין נתונים: המחשב כבוי" and the stretch with its reason, never a bare "אין נתונים"', /אין נתונים: המחשב כבוי/.test(c) && /המחשב כבוי: מ-/.test(c), c);
      await tl.locator('.chips button', { hasText: '7 ימים' }).click(); await p.evaluate(t => tlPick(t), unkSlot);      // a 1.7 px slot of the 7 days cannot be hit reliably by a phone-sized pointer: the page's own pick is what a hover calls
       c = await card.innerText(); await tl.locator('.chips button', { hasText: '24 שעות' }).click();
      ok('#3738 card of an unexplained moment says "לא ידוע" as the reason', /אין נתונים: לא ידוע/.test(c) && /לא ידוע: מ-/.test(c), c);
      // a quarter with a working PC and no sample: the watchdog's sampler was silent
      { const q = B0 - 20 * 900; await p.locator('#tl rect.hit[data-s="' + q + '"]').hover(); c = await card.innerText();
        ok('#3738 a quarter with no sample but a working PC says "אין נתונים מהשומר"', /אין נתונים: אין נתונים מהשומר/.test(c) && (await nodC()).includes('c2'), c);
        // more than 40 stretches: the whole 7 days are pushed, an old PC-off stretch is still labelled (before: only the newest 40 were pushed and the page said "לא ידוע")
        const t2 = JSON.parse(JSON.stringify(FXT)); const L2 = t2.nd.q.length; t2.nd.q = ('1'.repeat(8) + '2'.repeat(8)).repeat(25) + t2.nd.q.slice(400); await put(t2); fresh(); await open(); await p.waitForSelector('#tl svg');
        await tl.locator('.chips button', { hasText: '7 ימים' }).click();
        const many = await p.evaluate(() => tlND(journal.s).length), old = await p.evaluate(() => { const m = tlCtx.sl.filter(y => y.nd && y.nc === 1 && y.t0 < tlCtx.sl[tlCtx.sl.length - 1].t0 - 5 * 86400), x = m[m.length >> 1]; return x ? x.t0 : null; });
        await p.evaluate(t => tlPick(t), old); c = await card.innerText();
        ok('#3738 7 days with more than 40 stretches: an old PC-off slot still says "המחשב כבוי" (the whole week is pushed, no cap)', L2 === 672 && many > 40 && old != null && /אין נתונים: המחשב כבוי/.test(c), many + ' ' + c);
        await tl.locator('.chips button', { hasText: '24 שעות' }).click(); await put(FXT); fresh(); await open(); await p.waitForSelector('#tl svg');
        const o = JSON.parse(JSON.stringify(FXT)); delete o.nd; await put(o); fresh(); await open(); await p.waitForSelector('#tl svg');
        ok('#3738 an older push without the reasons: the recorded PC-off gap still says "המחשב כבוי", the rest "לא ידוע" (never an unlabelled grey)', (await nodC()).every(c2 => /^c[012]$/.test(c2)) && (await nodC()).includes('c1') && (await nodC()).includes('c0'), (await nodC()).join());
        await put(FXT); fresh(); await open(); await p.waitForSelector('#tl svg'); }
      // the project switch (#3923): the timeline has NO project row of its own; it follows the page-wide switcher (#pj, ?p=<name>)
      const pj = p.locator('#pj button'), pick = async n => { await pj.filter({ hasText: n }).click(); await p.waitForSelector('#tl svg'); };
      ok('#3923 the timeline has no project row of its own: the local #tlpj is gone, the page-wide switcher shows הכול / game / infra, "הכול" pressed, tap size', await tl.locator('#tlpj').count() === 0 && await tl.locator('.pchips').count() === 0 && (await pj.allInnerTexts()).join('|') === 'הכול|game|infra' && await p.locator('#pj button[aria-pressed=true]').innerText() === 'הכול' && await p.evaluate(() => [...document.querySelectorAll('#pj button')].every(b => b.getBoundingClientRect().height >= 44)), (await pj.allInnerTexts()).join('|'));
      const allBands = await tl.locator('svg text.bl').allTextContents();
      await pick('game'); await p.waitForSelector('#tlproj');
      const gBands = await tl.locator('svg text.bl').allTextContents();
      ok('#3923 the timeline follows the page-wide switcher: one project shows its own three bands (workers, merged, problems), not the five of the whole factory', allBands.length === 5 && gBands.join('|') === 'עובדים|מוזגו|בעיות' && /הפרויקט: המשחק/.test(await card.innerText()) && await p.locator('#pj button[aria-pressed=true]').innerText() === 'game' && await p.evaluate(() => location.search) === '?p=game');
      ok('#3738 project mode: the no-data stretches stay hatched with their reasons, the slots are the same', await tl.locator('rect.hit').count() === 96 && (await nodC()).length >= 2);
      await slot(1).hover(); c = await card.innerText();
      ok('#3738 project card: workers, merges and problems of that project only, and a task of no known project is not counted (said on the card)', /עובדים בפרויקט/.test(c) && /מוזגו ברבע שעה/.test(c) && /משימה שהפרויקט שלה לא ידוע לא נספרת/.test(c), c);
      await pick('infra'); await p.waitForSelector('#tlproj');
      ok('#3923 the other project of the page-wide switcher switches the same chart', /הפרויקט: המערכת/.test(await card.innerText()) && await tl.locator('rect.hit').count() === 96);
      await tl.locator('.chips button', { hasText: '7 ימים' }).click(); ok('#3738 the project and the range combine: 7 days of one project = 168 slots', await tl.locator('rect.hit').count() === 168 && /הפרויקט: המערכת/.test(await card.innerText())); await tl.locator('.chips button', { hasText: '24 שעות' }).click();
      { const X = JSON.parse(JSON.stringify(FXT)); delete X.pj; await put(X); fresh(); await open(); await p.waitForSelector('#tl svg');
        ok('#3923 an older push with no project data: no row on the timeline (nothing of its own to switch)', await p.locator('#tlpj').count() === 0 && await tl.locator('.pchips').count() === 0); await put(FXT); fresh(); await open(); await p.waitForSelector('#tl svg'); }
      // a tap opens the diary at that time
      await pick('game'); await p.waitForSelector('#tlproj');
      await slot(2).click(); await p.waitForSelector('#app[data-screen="diary"]'); await p.waitForSelector('#dtime');
      const bar = await p.locator('#dtime').innerText();
      ok('#3738 a tap on a moment opens the diary at that time: the diary screen, a time line with the quarter hour and the one sentence of the moment, "הצג את כל הזמן" button', new RegExp(hm(B0 - 1800) + '.*' + hm(B0 - 900)).test(bar.replace(/‏|‎/g, '')) && /הצג את כל הזמן/.test(bar) && (await p.locator('#dsum').innerText()).length > 3, bar);
      ok('#3738 the diary asks for exactly that time (from / to in epoch seconds) and the project of the timeline', await p.evaluate(([a, b]) => { const q = dQueryString(false); const sp = new URLSearchParams(q); return sp.get('from') === String(a) && sp.get('to') === String(b) && sp.get('project') === 'game'; }, [B0 - 1800, B0 - 900]));
      ok('#3738 the diary shows the chosen project pressed', await p.locator('#dproj button[aria-pressed=true]').innerText() === 'המשחק');
      await p.click('#dtimeoff'); await p.waitForTimeout(150);
      ok('#3738 "הצג את כל הזמן" clears the time (the diary asks with no from / to)', await p.locator('#dtime').count() === 0 && await p.evaluate(() => { const sp = new URLSearchParams(dQueryString(false)); return !sp.has('from') && !sp.has('to'); }));
      await p.evaluate(() => back()); await p.waitForSelector('#app[data-screen="journal"]'); await p.waitForSelector('#tl svg');
      await p.keyboard.press('Tab'); await p.evaluate(() => document.querySelector('#tl svg').focus()); await p.keyboard.press('ArrowLeft'); await p.keyboard.press('Enter');
      await p.waitForSelector('#app[data-screen="diary"]'); ok('#3738 the keyboard does the same: arrows move the outline, Enter opens the diary at that time', await p.locator('#dtime').count() === 1);
      await p.evaluate(() => back()); await p.waitForSelector('#tl svg');
      // the card's own button, on a moment that is not the newest
      await slot(3).hover(); await card.locator('button[data-diary]').click(); await p.waitForSelector('#dtime');
      ok('#3738 the button on the card opens the diary at the same time (a phone has no hover)', new RegExp(hm(B0 - 2700)).test((await p.locator('#dtime').innerText()).replace(/‏|‎/g, '')));
      await p.evaluate(() => back()); await p.waitForSelector('#tl svg');
      await pick('הכול');      // #3923 the project is in the address now (?p=): back to the whole factory for the next block
      ok('#3923 "הכול" takes the project out of the address again', await p.evaluate(() => location.search) === '');
      p.off('request', onReq); await put(FX); fresh(); }
    // ----- #3408 events as plain Hebrew sentences from one template per kind, grouped by hour, filtered by chips, the search and "follow this task" (the time on the timeline opens the diary, #3738). Real events of every chip, written by the real code (journal_fixture.py tl kinds) -----
    { const FXK = JSON.parse(execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(nowS), 'tl', 'kinds'], { encoding: 'utf8' }));
      const B0 = Math.floor(nowS / 900) * 900, fresh = () => D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4);
      const real = FXK.__diary.filter(e => e.e !== 'sample' && e.t >= nowS - 172800), tx = async () => await p.locator('.ev .tx').allInnerTexts();
      await put(FXK); fresh(); await open(); await p.waitForSelector('#tl svg');
      ok('#3408 sample events are the timeline\'s data, not events: the list has the 14 real ones and the one note added through the API (#2761) earlier in this run: 15', await evN() === 15 && real.length === 14 && /15 מתוך 15 אירועים/.test(await txt()));
      const T = await tx(), has = s => T.includes(s);
      ok('#3408 sentences: one plain Hebrew sentence per kind with the cached task title ("עובד סיים", "מוזג וחי באתר: <title>", "הבדיקות של … נכשלו", a question, a restart, a PC that was off)',
        has('מוזג וחי באתר: Pack task seventy seven') && has('התחילה עבודה על Pack task seventy seven') && has('עובד התחיל לעבוד על Pack task seventy seven') && has('העבודה על Pack task seventy seven נעצרה וממתינה')
        && has('הבדיקות של משימה #78 נכשלו') && has('שאלה חדשה מחכה לך') && has('המערכת הופעלה מחדש') && has('ההפעלה מחדש של חלון בקרה chat נכשלה') && has('המחשב היה כבוי 21 דקות וחזר לפעול') && has('נפתחה בעיה שדורשת טיפול') && has('הבעיה נפתרה'), T.join(' | '));
      ok('#3408 sentences: a kind with no template ("brand_new_kind") still shows, as a generic Hebrew sentence; its raw name is only in the details', has('אירוע במערכת (משימה #78)') && !T.join(' ').includes('brand_new_kind') && (await raws()).includes('brand_new_kind'), T.join(' | '));
      ok('#3408 sentences: a restart reads what= and rc= of its detail: control (with its name) and watchdog restarted, a failed one (rc not 0) says it failed, an unknown part stays the generic sentence', await p.evaluate(() => { const tx = d => evInfo({ t: 1, e: 'restarted', s: 'watchdog', v: 'info', c: 'x', d }).tx.replace(/<[^>]+>/g, ''); return tx('what=control name=chat rc=0') === 'חלון בקרה chat הופעל מחדש' && tx('what=control rc=0') === 'חלון בקרה הופעל מחדש' && tx('what=watchdog name=watchdog rc=0') === 'השומר הופעל מחדש' && tx('what=control name=chat rc=1') === 'ההפעלה מחדש של חלון בקרה chat נכשלה' && tx('what=watchdog rc=2') === 'ההפעלה מחדש של השומר נכשלה' && tx('what=poller name=lanes') === 'המערכת הופעלה מחדש'; }));
      ok('#3408 sentences: no raw event name, source or id in any row, and no event name with an underscore anywhere on the visible rows', await p.locator('.ev').evaluateAll(l => l.every(x => !/[a-z]+_[a-z]+|inc-sos|task-\d/.test(x.querySelector('summary').innerText))));
      // grouped by hour: one header per Israel hour, newest hour first, each followed by its events
      const hrs = [...new Set((await p.evaluate(() => journal.s.events.filter(e => e.e !== 'sample').map(e => e.t))).map(t => Math.floor(t / 3600)))].sort((a, b) => b - a), hdr = await p.locator('#jlist .hour').allInnerTexts();
      ok('#3408 grouped by hour: one header per hour with events, newest hour first', hdr.length === hrs.length && hdr.length >= 2 && hdr.every(h => /\d\d:00/.test(h)) && hdr[0].includes(await p.evaluate(t => hmS(t).slice(0, 2), hrs[0] * 3600)), hdr.join() + ' | ' + hrs.join());
      ok('#3408 grouped by hour: every event sits under the header of its own hour', await p.evaluate(() => { const l = [...document.querySelectorAll('#jlist > .hour, #jlist > .ev')]; return l.length > 0 && l[0].classList.contains('hour') && l.filter(x => x.classList.contains('ev')).length === 15; }));
      // the chips (exclusive: every event is under at most one chip)
      const cnt = async c => { await chip(c); return await evN(); };
      const cs = { prob: await cnt('prob'), merge: await cnt('merge'), work: await cnt('work'), q: await cnt('q'), restart: await cnt('restart') }; await chip('all');
      ok('#3408 chips: problems 5 (the stall + the failed test; the failed restart is under restarts), merges 1, workers 3, questions 1, restarts 3 (restarted + failed restart + PC off); the unknown kind is only under "הכול"', JSON.stringify(cs) === JSON.stringify({ prob: 5, merge: 1, work: 3, q: 1, restart: 3 }), JSON.stringify(cs));
      await chip('merge'); ok('#3408 chip merges: the merge sentence', (await tx()).join() === 'מוזג וחי באתר: Pack task seventy seven'); await chip('all');
      // the search: task number or a word of the sentence / the task title
      await search('78'); ok('#3408 search by task number: the 2 events of task 78', await evN() === 2); await search('Pack'); ok('#3408 search by a word of the task title: the 4 events that show it', await evN() === 4); await search('כבוי'); ok('#3408 search by a Hebrew word of the sentence', await evN() === 1); await search('');
      ok('#4086 diary: a run shows its four facts (tool, model, effort, usage) in the row; unknown says unknown, never 0; the followed task shows the sum and how many runs have no usage', await p.evaluate(() => {
        const r = (c, d) => ({ t: 1, e: 'run_usage', s: 'runner', v: 'info', c: 'task-9', k: 9, d });
        const h = e => jRow(e).replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');
        const a = h(r(1, 'harness=claude model=sonnet effort=high in=1200 out=50 cache=2500000')), b = h(r(2, 'harness=claude model=sonnet effort=high in=unknown out=unknown cache=unknown'));
        const u = taskUsage([r(1, 'harness=claude model=sonnet effort=high in=1200 out=50 cache=100'), r(2, 'harness=codex model=gpt-5-codex effort=unknown in=unknown out=unknown cache=unknown'), r(3, 'harness=claude model=opus effort=medium in=300 out=5 cache=0')]);
        return a.includes('כלי: claude') && a.includes('דגם: sonnet') && a.includes('מאמץ: high') && a.includes('1k / 50 / 2.5M') && b.includes('שימוש: לא ידוע') && !b.includes(' 0 ')
          && u.runs === 3 && u.unknown === 1 && u.inp === 1500 && u.out === 55 && u.cache === 100 && taskUsage([r(1, 'harness=claude in=unknown')]).inp === null && runFacts({ d: 'harness=claude' }).model === null;
      }));
      ok('#3408 range: the pure filter keeps what the range chip says (6 hours drops an event 7 hours old)', await p.evaluate(() => { const n = Date.now(); const e = [{ t: n / 1000 - 7 * 3600, e: 'x', s: 's', v: 'info', c: '1' }, { t: n / 1000 - 3600, e: 'y', s: 's', v: 'info', c: '2' }]; return journalRows(e, { span: 6 * 3600 }, n).length === 1 && journalRows(e, { span: 24 * 3600 }, n).length === 2; }));
      // follow this task: the chain of that task's events
      ok('#3408 follow: the details of an event with a task have a "עקוב אחרי המשימה הזו" button; an event with no task has none', await p.locator('.ev .more button[data-follow="77"]').count() === 5 && await p.locator('.ev', { hasText: 'incident_open' }).locator('button[data-follow]').count() === 0);
      // #4395 a redraw (the late answer of the journal read, the 30 s refresh) must not fold a row the owner opened: it used to detach the row and the next click waited 30 s ("element is not visible")
      { const w0 = p.locator('.ev', { hasText: 'worker_up' }); await w0.locator('summary').click();;
        await p.evaluate(() => draw()); await p.evaluate(() => load());;
        ok('#4395 an opened journal row stays open after the page redraws and reloads', await p.locator('.ev', { hasText: 'worker_up' }).evaluate(x => x.open) === true && await p.locator('.ev[open]').count() === 1);
        await p.locator('.ev', { hasText: 'worker_up' }).locator('summary').click(); await p.evaluate(() => draw());
        ok('#4395 a row the owner closed stays closed after a redraw', await p.locator('.ev[open]').count() === 0); }
      const w = p.locator('.ev', { hasText: 'worker_up' }); await w.locator('summary').click(); await w.locator('button[data-follow]').click(); await p.waitForTimeout(80);
      ok('#3408 follow: the list is that task\'s chain only (work started, worker up, held, merged and the note added for it: 5 of 15), in order, and the page says which task', await evN() === 5 && /5 מתוך 15/.test(await txt()) && /עוקב אחרי משימה #77/.test(await p.locator('#jfollow').innerText()) && (await raws()).sort().join() === 'note,work_held,work_merged,work_started,worker_up', (await raws()).join());
      await chip('merge'); ok('#3408 follow + chip together: only the merge of that task', await evN() === 1); await chip('all');
      await p.click('#jfollowoff'); await p.waitForTimeout(80); ok('#3408 follow: "הצג הכול" ends it', await p.locator('#jfollow').count() === 0 && await evN() === 15);
      // text, direction, phone fit
      ok('#3408 the screen: right to left, all the visible chips and headers are Hebrew, no sideways scroll, chips and the search are tap size (44 px)', await p.evaluate(() => { const w = document.documentElement.clientWidth; return document.dir !== 'ltr' && document.documentElement.scrollWidth <= w + 1 && [...document.querySelectorAll('#jfilters .jchips button, #jq')].every(b => { const r = b.getBoundingClientRect(); return r.height >= 44 && r.right <= w + 1 && r.left >= -1; }); }));
      ok('#3408 the old first-view list and the dropdowns are deleted (no select, no "כל הסוגים", no "כל החומרות", no "כל הכותבים")', await p.locator('#app select').count() === 0 && !/כל הסוגים|כל החומרות|כל הכותבים|שעה אחרונה/.test(await txt()));
      await p.evaluate(() => document.querySelector('#jfilters').scrollIntoView()); await snap('journal-events'); await put(FX); fresh(); }
    await screen(p, 'open'); await p.reload(); await p.waitForSelector('.q'); }
  // more than 5 open questions: 5 first, the rest behind "עוד N"
  for (let i = 0; i < 6; i++) await push('x' + i, {});
  await screen(p, 'open'); await p.reload(); await p.waitForSelector('.q');
  ok('at most 5 open questions on the first view, the rest behind "עוד N"', (await p.locator('.q').count()) === 5 && /עוד 2/.test(await p.locator('button.more').innerText()));
  await p.click('button.more'); ok('"עוד N" shows the rest', (await p.locator('.q').count()) === 7);
  ok('data time line "נתונים מ-…" is visible', /^נתונים מ-/.test(await p.locator('#st').innerText()));
  ok('no page errors', errs.length === 0, errs.join(';'));
  // #3732 the error path: a session that ended never wipes the cards' drafts, asks for no key, and shows the one Google button again
  const nAns = () => D1.db.prepare('SELECT COUNT(*) AS n FROM questions WHERE answered_at IS NOT NULL').get().n, nAns0 = nAns();
  sessOff(); await p.locator('.q').first().locator('button[data-a]').first().click(); await p.waitForSelector('#gin');
  ok('#3732 an ended session: the tap shows the Google button again (no key field, no setup form), nothing was answered', (await p.locator('input').count()) === 0 && /הכניסה פגה/.test(await p.locator('#app').innerText()) && nAns() === nAns0);
  await sessOn(ctx); await p.reload(); await p.waitForSelector('.q');
  ok('#1752 answer buttons are shown with no key and the red card-only line is gone', (await p.locator('.q button[data-a]').count()) > 0 && !/בכרטיס של Claude/.test(await p.locator('#app').innerText()));
  // #1752 a merge-OK question (Tier R PR): the two options are buttons on the page; the first tap asks the answer key once, then the answer is stored via 'console'
  { await push('mok', { text_he: 'אישור מיזוג: PR #9 - x. סקירת הקוד: PASS. 1) מאשר מיזוג 2) לא עכשיו\nhttps://github.com/test-owner/test-repo/pull/9\nmerge-ok PR #9 head ' + 'a'.repeat(40), options: ['מאשר מיזוג', 'לא עכשיו'], recommended: null, issue: undefined }); set('mok', 9 * H); }
  await p.reload(); await p.waitForSelector('.q');
  await listMode(); await p.evaluate(() => { showAll = true; draw(); });  // #1793: the open tab cuts at FIRST=5 cards: show all so the merge-OK card is in the DOM
  await p.waitForSelector('.q[data-k="mok"]');
  const mk = p.locator('.q[data-k="mok"]');
  await expand('mok');      // #3405 the card is folded in the list: "עוד" opens its two options
  ok('#1752 merge-OK: both options are working buttons on the page, no card-only line', (await mk.locator('button[data-a]').count()) === 2 && !/בכרטיס של Claude/.test(await mk.innerText()));
  await mk.locator('button[data-a="מאשר מיזוג"]').click(); await p.waitForFunction(() => !document.querySelector('.q[data-k="mok"]'));
  ok('#1752 merge-OK: the page answer is recorded like any answer (answer + via console), one tap with the session, no key, a second answer is refused (first wins)', JSON.stringify(D1.db.prepare("SELECT answer,via FROM questions WHERE key='mok'").get()) === '{"answer":"מאשר מיזוג","via":"console"}' && (await apiAnswer('mok', 'לא עכשיו', 'chat-card')).status === 409);
  await p.reload(); await p.waitForSelector('.q');
  // #3589 / #3732 a real merge-gate card (the console_mirror shape: merge pr + head + link, gate, the two merge options) on a site WITHOUT the answer secret: the owner's session answers anyway (the cause of #3589 is gone: no key is needed in the browser)
  { await push('mcard', { text_he: 'אישור מיזוג: PR #3583 - x. 1) מאשר מיזוג 2) לא עכשיו\nmerge-ok PR #3583 head ' + 'b'.repeat(40), options: ['מאשר מיזוג', 'לא עכשיו'], recommended: 'מאשר מיזוג', gates: ['3520'], issue: 3520, merge: { pr: 3583, head: 'b'.repeat(40), link: 'https://example.test/console#mcard' } });
    const AK = env.CONSOLE_ANSWER_KEY; delete env.CONSOLE_ANSWER_KEY;
    const mc = () => p.locator('.q[data-k="mcard"]');
    await p.reload(); await p.waitForSelector('.q'); await p.evaluate(() => { showAll = true; draw(); }); await expand('mcard');
    ok('#3589 real card: a merge card row exists (pr 3583, this head)', D1.db.prepare("SELECT pr FROM merge_cards WHERE key='mcard'").get().pr === 3583);
    await mc().locator('button[data-a="מאשר מיזוג"]').click(); await p.waitForFunction(() => !document.querySelector('.q[data-k="mcard"]'));
    ok('#3732 answer secret not set on the server: one tap with the session records the answer (via console), no key field; a second answer is refused (final)', JSON.stringify(D1.db.prepare("SELECT answer,via FROM questions WHERE key='mcard'").get()) === '{"answer":"מאשר מיזוג","via":"console"}' && (await p.locator('input').count()) === 0);
    env.CONSOLE_ANSWER_KEY = AK; ok('#3589 ...and a script with no key and no session still gets the plain refusal', (await fetch(BASE + '/api/console/answer', { method: 'POST', body: '{}' })).status === 403); }
  // #3405 a REAL merge-card line (tools/runner/merge_ok.question): the card is plain: no #n, no PASS, no repeated kind word, the review result is shown in the open card
  { const real = JSON.parse(require('child_process').execFileSync('python3', ['-c', "import sys,json;sys.path.insert(0,'tools/runner');import merge_ok;print(json.dumps(merge_ok.question(3405,'abc1234'+'0'*33,'Console: one list for PR #7 with a very long title '+'x'*100,'VERDICT: PASS','test-owner/test-repo'),ensure_ascii=False))"], { cwd: path.resolve(L.CON, '..', '..'), encoding: 'utf8' }));
    await push('real1', { text_he: real, merge: { pr: 3405, head: 'abc1234' + '0'.repeat(33) }, options: ['מאשר מיזוג', 'לא עכשיו'], recommended: null, issue: undefined });
    await p.evaluate(() => { showAll = true; return load(); }); await listMode(); await p.waitForSelector('.q[data-k=real1]'); const rc = p.locator('.q[data-k=real1]');
    const head = await rc.locator('.kd').innerText() + ' ' + await rc.locator('.tx').innerText(), ttl = await rc.locator('.tx').innerText();
    ok('#3405 a real merge card: the title is plain (no #n, no PR, no PASS, no repeated kind word, at most 90)', ttl.length <= 90 && !/#\d|PASS|PR |אישור מיזוג/.test(ttl) && /^Console: one list for/.test(ttl) && (await rc.locator('.kw').innerText()) === 'אישור מיזוג' && !/#\d/.test(head), ttl);
    await expand('real1');
    ok('#3405 a real merge card: the open card shows the review result and tests in Hebrew, no link line or machine marker', /(?:בדיקה עצמאית|סקירת הקוד): עבר/.test(await rc.locator('.ask').innerText()) && /בדיקות אוטומטיות: עברו/.test(await rc.locator('.ask').innerText()) && !/PASS|merge-ok|https:/.test(await rc.locator('.ask').innerText()));
    D1.db.exec("DELETE FROM questions WHERE key='real1'"); D1.db.exec("DELETE FROM merge_cards WHERE key='real1'"); await p.evaluate(() => load()); }
  // #3405 a merge card answered here: "התקבל" at once, then "מוזג" or "נדחה: why" when the receipt arrives; it says "עוד" first (folded) and has no recommendation
  { const HD = c => c.repeat(40), mp = (pr, c) => ({ merge: { pr, head: HD(c) }, options: ['מאשר מיזוג', 'לא עכשיו'], recommended: null, issue: undefined });
    await push('rm1', mp(21, 'a')); await push('rm2', mp(22, 'b')); await p.evaluate(() => { showAll = true; return load(); }); await listMode(); await p.waitForSelector('.q[data-k=rm2]');
    ok('#3405 a merge card is folded to its title; its kind is אישור מיזוג', (await p.locator('.q[data-k=rm1] .kw').innerText()) === 'אישור מיזוג' && (await p.locator('.q[data-k=rm1] .bt').count()) === 0);
    await expand('rm1'); ok('#3405 the merge card has its two options and no "לא עכשיו" link twice', (await p.locator('.q[data-k=rm1] [data-a]').count()) === 2 && (await p.locator('.q[data-k=rm1] [data-snooze]').count()) === 0);
    await p.locator('.q[data-k=rm1] [data-a="מאשר מיזוג"]').click(); await p.waitForSelector('.rc[data-k=rm1]');
    ok('#3405 merge card: "התקבל" at once, waiting for the merge', /✓ התקבל · ממתין למיזוג \(aaaaaaa\)/.test(await p.locator('.rc[data-k=rm1]').innerText()), await p.locator('.rc[data-k=rm1]').innerText());
    const rcpt = (key, state, detail) => fetch(BASE + '/api/console/merge-receipt', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ repo: 'test-owner/test-repo', key, state, detail }) });
    await rcpt('rm1', 'merged', 'aaaaaaa'); await p.evaluate(() => load()); await p.waitForFunction(() => /מוזג/.test(document.querySelector('.rc[data-k=rm1]').innerText));
    ok('#3405 merge card: then "מוזג"', /✓ התקבל · מוזג/.test(await p.locator('.rc[data-k=rm1]').innerText()));
    await expand('rm2'); await p.locator('.q[data-k=rm2] [data-a="מאשר מיזוג"]').click(); await p.waitForSelector('.rc[data-k=rm2]');
    await rcpt('rm2', 'refused', 'הבדיקות אדומות'); await p.evaluate(() => load()); await p.waitForFunction(() => /נדחה/.test(document.querySelector('.rc[data-k=rm2]').innerText));
    ok('#3405 merge card: or "נדחה" with the reason', /✗ התקבל · נדחה: הבדיקות אדומות/.test(await p.locator('.rc[data-k=rm2]').innerText())); }
  // #3035 a link with only the card id in the fragment opens exactly that card; a card no longer open shows its state, never another card's buttons
  { const HD = c => c.repeat(40), mp = (pr, c) => ({ merge: { pr, head: HD(c) }, options: ['מאשר מיזוג', 'לא עכשיו'], recommended: null, issue: undefined });
    await push('lk1', mp(11, 'b')); await push('lk2', mp(12, 'c')); await push('lk3', mp(13, 'd')); await push('lk4', mp(13, 'e'));
    await apiAnswer('lk2', 'מאשר מיזוג', 'console');
    await fetch(BASE + '/api/console/merge-receipt', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ repo: 'test-owner/test-repo', key: 'lk2', state: 'merged', detail: 'ccccccc' }) });
    await fetch(BASE + '/api/console/question-close', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ repo: 'test-owner/test-repo', key: 'lk3' }) });
    const cards = () => p.evaluate(() => [...document.querySelectorAll('.q')].map(e => e.dataset.k));
    const btns = () => p.locator('button[data-a]').count();
    await p.goto(BASE + '/console#lk1'); await p.reload(); await p.waitForSelector('.q[data-k="lk1"]');
    ok('#3035 the link opens exactly that card, with its two buttons, and nothing else', JSON.stringify(await cards()) === '["lk1"]' && await btns() === 2);
    ok('#3035 opening the link answers nothing by itself', D1.db.prepare("SELECT answer FROM questions WHERE key='lk1'").get().answer === null);
    await p.evaluate(() => { location.hash = 'lk2'; }); await p.waitForFunction(() => /מוזג/.test(document.querySelector('#app').innerText));
    ok('#3035 a card already answered shows its state, no buttons', (await cards()).length === 0 && await btns() === 0 && /התקבל/.test(await p.locator('#app').innerText()));
    await p.evaluate(() => { location.hash = 'lk3'; }); await p.waitForFunction(() => /הוחלף/.test(document.querySelector('#app').innerText));
    ok('#3035 a card replaced by a newer head says so and shows no buttons (not the newer card\'s either)', (await cards()).length === 0 && await btns() === 0);
    await p.evaluate(() => { location.hash = 'nope'; }); await p.waitForFunction(() => /לא נמצא/.test(document.querySelector('#app').innerText));
    ok('#3035 an unknown id shows "not found", no buttons', await btns() === 0);
    // the login first, then the card
    const c2 = await b.newContext(L.VIEWPORT); const p2 = await c2.newPage();
    await p2.goto(BASE + '/console#lk1'); await p2.waitForSelector('#gin'); await sessOn(c2); await p2.reload(); await p2.waitForSelector('.q[data-k="lk1"]');
    ok('#3035 login entered first, then the same card opens', JSON.stringify(await p2.evaluate(() => [...document.querySelectorAll('.q')].map(e => e.dataset.k))) === '["lk1"]');
    const html = await (await fetch(BASE + '/console')).text();
    ok('#3035 the link holds no key or token and the page served without login holds no data', !/read-k|ans-k|push-k/.test(html) && !/lk1/.test(html));
    await c2.close(); await p.goto(BASE + '/console#/open'); await p.waitForSelector('.q'); }
  // #1238 a half-typed free answer survives a refresh (text, focus, cursor); a project filter
  await expand('gated');      // #3405 a free answer lives in the open card
  await p.click('.q >> nth=0 >> button[data-other]');
  const ta = p.locator('.q textarea:visible').first(); await ta.fill('חצי תשובה'); await ta.evaluate(e => e.setSelectionRange(2, 4));
  const dk = await p.evaluate(() => document.activeElement.closest('.q').dataset.k);
  await p.evaluate(() => load()); await p.waitForTimeout(300);
  const st = await p.evaluate(k => { const t = document.querySelector('.q[data-k="' + k + '"] textarea'); return { v: t.value, f: document.activeElement === t, s: t.selectionStart, e: t.selectionEnd, vis: !t.closest('.free').hidden }; }, dk);
  ok('#1238 auto-refresh keeps a half-typed free answer: text, open box, focus and cursor', st.v === 'חצי תשובה' && st.f && st.s === 2 && st.e === 4 && st.vis, JSON.stringify(st));
  await p.evaluate(() => document.activeElement.blur()); await screen(p, 'health'); await screen(p, 'open');
  ok('#1238 the draft also survives a tab change', await p.evaluate(k => document.querySelector('.q[data-k="' + k + '"] textarea').value, dk) === 'חצי תשובה');
  await push('other1', { project: 'infra' });
  await p.evaluate(() => load()); await p.waitForSelector('#pj button[data-p=infra]');
  ok('#1238 #3734 open questions can be filtered by project: the one switcher row at the top (הכול + one button per project)', (await p.locator('#pj button').allInnerTexts()).join('|') === 'הכול|game|infra');
  await p.locator('#pj button[data-p=infra]').click();
  ok('#1238 filtering by project shows only that project', (await keys()) === 'other1', await keys());
  await p.locator('#pj button[data-p=""]').click();
  // #1238 the same key in two repos keeps two separate drafts (#3406: tested through the one-by-one view, where a card is opened by its own repo|key)
  await push('samekey', { repo: 'test-owner/repo-a', project: 'a' }); await push('samekey', { repo: 'test-owner/repo-b', project: 'b' });
  await p.evaluate(() => load()); await p.waitForTimeout(300);
  const showSame = r => p.evaluate(r => { openOne(rows.find(q => q.key === 'samekey' && q.repo === r)); }, r);
  const taVal = () => p.locator('.q textarea').inputValue();
  await showSame('test-owner/repo-a'); ok('#1238 same key in two repos: two separate cards (the one-by-one view shows exactly one)', (await p.locator('.q[data-k="samekey"]').count()) === 1 && /מתוך \d+/.test(await p.locator('#pos').innerText()));
  await p.locator('button[data-other]').click(); await p.locator('.q textarea').fill('draft A');
  await showSame('test-owner/repo-b');
  ok('#1238 a draft of one repo does not leak into the same key of another repo', await taVal() === '' && await p.locator('.q .free').isHidden());
  await showSame('test-owner/repo-a'); ok('#1238 and it is still there when its own card is shown again', await taVal() === 'draft A');
  await p.evaluate(() => load()); await p.waitForTimeout(300); ok('#1238 and after an auto-refresh', await taVal() === 'draft A');
  await listMode();
  // #3405 the owner's to-do steps are in the SAME list: kind, steps, "עשיתי, לבדוק", then the result (checked, or what is missing); nothing is cut off without a "עוד N" count
  { const pt = (key, o) => fetch(BASE + '/api/console/todo', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ key, project: 'game', repo: 'test-owner/test-repo', issue: 895, kind: 'step', title_he: 'מפתח חדש לקול ' + key, steps_he: ['פתחו את ההגדרות', 'הדביקו את המפתח'], check: 'secret:X', ...o }) });
    const done = (key, by) => fetch(BASE + '/api/console/todo-done', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ key, status: 'done', done_by: by }) });
    await pt('td1', { why: { why: 'המפתח פג', why_you: 'רק אתה יכול להיכנס לחשבון', keep: 'account-click' } }); await pt('td2', { check: '' }); await pt('td3', {});
    await p.evaluate(() => { showAll = true; return load(); }); await listMode(); await p.waitForSelector('.q[data-kind=step]');
    const total = async () => Number((/^\((\d+)\)/.exec(await p.title()) || [])[1]);
    ok('#3405 the three to-do steps are in the same list as the questions, and the count includes them', (await p.locator('.q[data-kind=step]').count()) === 3 && (await p.locator('.q:not([data-kind=step])').count()) > 0 && (await p.locator('.q').count()) === await total(), await p.title());
    await p.evaluate(() => { showAll = false; draw(); });
    ok('#3405 nothing is cut off without a count: the cards shown + the "עוד N" number = every open item', (await p.locator('.q').count()) + Number((/\d+/.exec(await p.locator('button.more').innerText()) || [0])[0]) === await total() && (await p.locator('.q').count()) === 5);
    await p.evaluate(() => { showAll = true; draw(); });
    const t1 = p.locator('.q[data-k=td1]');
    ok('#3405 a to-do card: kind צעד שלך and ONE button "עשיתי, לבדוק"', (await t1.locator('.kw').innerText()) === 'צעד שלך' && (await t1.locator('.bt button').allInnerTexts()).join('|') === 'עשיתי, לבדוק');
    await expand('td1');
    ok('#3405 a to-do card shows its steps and the recorded why', (await t1.locator('.st2 li').count()) === 2 && /המפתח פג/.test(await t1.locator('.box[data-b=why]').innerText()) && /רק אתה יכול להיכנס לחשבון/.test(await t1.locator('.box[data-b=you]').innerText()));
    await t1.locator('[data-todo]').click(); await p.waitForSelector('.q[data-k=td1] .chk');
    ok('#3405 the tap says "התקבל, בודק…" at once, no button left, the check is asked (tap_at)', /התקבל, בודק/.test(await t1.innerText()) && (await t1.locator('[data-todo]').count()) === 0 && D1.db.prepare("SELECT status,tap_at t FROM todos WHERE key='td1'").get().t > 0);
    await done('td1', 'check'); await p.evaluate(() => load()); await p.waitForSelector('.rc[data-k=td1]');
    ok('#3405 when the check closes it, the result line says so', /✓ התקבל · הצעד נסגר \(נבדק\)/.test(await p.locator('.rc[data-k=td1]').innerText()) && (await t1.count()) === 0);
    await listMode();
    await p.locator('.q[data-k=td3] [data-todo]').click(); await p.waitForSelector('.q[data-k=td3] .chk');
    await pt('td3', { missing: 'חסר: המפתח לא נמצא' }); await p.evaluate(() => load()); await p.waitForSelector('.q[data-k=td3] [data-b=missing]');
    ok('#3405 a failed check says what is missing and offers "עשיתי, לבדוק" again', /המפתח לא נמצא/.test(await p.locator('.q[data-k=td3] [data-b=missing]').innerText()) && (await p.locator('.q[data-k=td3] [data-todo]').count()) === 1);
    await p.locator('.q[data-k=td2] [data-todo]').click(); await p.waitForSelector('.rc[data-k=td2]');
    ok('#3405 a step with no check closes at the tap: "התקבל · הצעד נסגר"', /✓ התקבל · הצעד נסגר/.test(await p.locator('.rc[data-k=td2]').innerText()) && D1.db.prepare("SELECT status,done_by FROM todos WHERE key='td2'").get().done_by === 'owner');
    ok('#3405 "answered lately" is ONE link at the end of the list (no tab): נענו לאחרונה: N', (await p.locator('button.dn[data-go=done]').count()) === 1 && /^נענו לאחרונה: \d+$/.test(await p.locator('button.dn').innerText()) && (await p.locator('nav, [role=tab]').count()) === 0);
    await p.locator('button.dn').click(); await p.waitForSelector('#app[data-screen=done] .row');
    ok('#3405 the link opens the answered list, with the done to-dos in it', /הצעד נסגר/.test(await p.locator('#app').innerText()));
    await screen(p, 'open'); D1.db.exec("DELETE FROM todos"); D1.db.exec("DELETE FROM question_why WHERE key LIKE 'td%'"); await p.evaluate(() => load()); }
  // #3406 "one by one", like a wizard: a switch under the headline, ONE full card, its place, previous / skip, "all done"; the list stays as it was
  { D1.db.exec("UPDATE questions SET answer='x',answered_at=1,via='t' WHERE answered_at IS NULL");
    await p.evaluate(() => { localStorage.removeItem('conMode'); localStorage.removeItem('conDrafts'); localStorage.removeItem('conSnooze'); });
    for (const k of ['w1', 'w2', 'w3', 'w4', 'w5']) await push(k, {}); ['w1', 'w2', 'w3', 'w4', 'w5'].forEach((k, i) => set(k, (5 - i) * H));
    await p.reload(); await p.waitForSelector('.q');
    const mode = () => p.evaluate(() => localStorage.getItem('conMode')), pressed = () => p.locator('.seg button[aria-pressed=true]').innerText();
    const cur = () => p.$$eval('.q', e => e.map(x => x.dataset.k).join()), pos = () => p.locator('#pos').innerText();
    const sw = p.locator('.seg');
    ok('#3406 a two-button switch "הכול יחד" / "אחד אחד" under the headline, the list is the default', (await sw.locator('button').allInnerTexts()).join('|') === 'הכול יחד|אחד אחד' && await pressed() === 'הכול יחד' && (await p.locator('.q').count()) === 5 && await p.evaluate(() => document.querySelector('#h').compareDocumentPosition(document.querySelector('.seg')) & Node.DOCUMENT_POSITION_FOLLOWING) > 0);
    await snap('mode-all');
    await p.locator('[data-mode=one]').click();
    ok('#3406 one by one: ONE full card (all its boxes and options, no fold button), "1 מתוך 5", five dashes with the first on', await cur() === 'w1' && (await p.locator('.q[data-k=w1] .box').count()) === 4 && (await p.locator('.q[data-k=w1] [data-a]').count()) === 2 && (await p.locator('.q [data-fold]').count()) === 0 && await pos() === '1 מתוך 5' && (await p.locator('.dash i').count()) === 5 && (await p.locator('.dash i.on').count()) === 1, await cur() + ' ' + await pos());
    ok('#3406 "הקודם" is off on the first card; "דלג" is there; the switch says אחד אחד and the choice is kept in this browser', await p.locator('[data-prev]').isDisabled() && (await p.locator('[data-skip]').innerText()) === 'דלג' && await pressed() === 'אחד אחד' && await mode() === 'one');
    await snap('mode-one');
    ok('#3406 one by one: all text is Hebrew (ids, links and data apart), RTL, no sideways scroll, switch and buttons at least 44 px high', await p.$$eval('.q', cs => cs.every(c => { const x = c.cloneNode(true); x.querySelectorAll('bdi,a,.full,.tx,[data-ask]').forEach(e => e.remove()); return !/[A-Za-z]{2,}/.test(x.innerText || x.textContent); })) && !(await p.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)) && await p.$$eval('.seg button, .nav button, .q .bt button.o, .q button.link', e => e.length > 6 && e.every(x => x.getBoundingClientRect().height >= 43)));
    await p.locator('[data-skip]').click(); ok('#3406 "דלג" shows the next card: 2 מתוך 5, "הקודם" is on', await cur() === 'w2' && await pos() === '2 מתוך 5' && await p.locator('[data-prev]').isEnabled());
    await p.locator('[data-prev]').click(); ok('#3406 "הקודם" goes back: the first card again', await cur() === 'w1' && await pos() === '1 מתוך 5');
    await p.reload(); await p.waitForSelector('.q');
    ok('#3406 the switch is remembered after a reload (one by one stays)', await pressed() === 'אחד אחד' && await cur() === 'w1' && (await p.locator('#pos').count()) === 1);
    // half-typed text survives a move between cards and a reload
    await p.locator('[data-other]').click(); await p.locator('.q textarea').fill('חצי תשובה אחת'); await p.locator('[data-skip]').click();
    ok('#3406 the next card has its own empty box (no text carried over)', await cur() === 'w2' && await p.locator('.q .free').isHidden() && await p.locator('.q textarea').inputValue() === '');
    await p.locator('[data-prev]').click();
    ok('#3406 half-typed text survives a move between cards: back on the first card the box is open with the text', await cur() === 'w1' && await p.locator('.q .free').isVisible() && await p.locator('.q textarea').inputValue() === 'חצי תשובה אחת');
    await p.reload(); await p.waitForSelector('.q');
    ok('#3406 half-typed text survives a reload (kept in this browser)', await cur() === 'w1' && await p.locator('.q textarea').inputValue() === 'חצי תשובה אחת');
    await p.locator('[data-mode=all]').click();
    ok('#3406 in the list the card with the half-typed text is open, the others are folded', (await p.locator('.q').count()) === 5 && (await p.locator('.q[data-k=w1] .box').count()) === 4 && (await p.locator('.q[data-k=w2] .box').count()) === 0 && await p.locator('.q[data-k=w1] textarea').inputValue() === 'חצי תשובה אחת');
    await p.evaluate(() => { drafts = {}; localStorage.removeItem('conDrafts'); draw(); });
    // "עוד" on a folded card opens THAT card in the one-by-one view
    await p.locator('.q[data-k=w3] [data-fold]').click();
    ok('#3406 "עוד" on a folded card of the list opens that card in the one-by-one view (3 מתוך 5), the switch follows', await cur() === 'w3' && await pos() === '3 מתוך 5' && await pressed() === 'אחד אחד' && (await p.locator('.q[data-k=w3] .box').count()) === 4);
    // the cap: both views draw from the one list of cards the console holds (the weekly cap on judgment items is applied before a card is pushed, so a held item is in neither view)
    await p.locator('[data-mode=all]').click(); const listN = await p.locator('.q').count(); await p.locator('[data-mode=one]').click();
    ok('#3406 the weekly cap (#1079) holds in both views: the same five cards, no more, the number in the title is the same', listN === 5 && (await p.title()) === '(5) מחכה לך' && /מתוך 5$/.test(await pos()) && (await p.locator('.dash i').count()) === 5 && (await p.locator('.q[data-k=held]').count()) === 0);
    // answering moves on to the next open card
    await p.locator('[data-mode=one]').click(); await p.evaluate(() => { oneKey = ''; pos = 0; draw(); });
    await p.locator('.q[data-k=w1] .bt button.o').first().click(); await p.waitForFunction(() => document.querySelector('.q') && document.querySelector('.q').dataset.k === 'w2');
    ok('#3406 an answered card moves on to the next open one (w2, now 1 מתוך 4), the "נשלח" line is shown', await cur() === 'w2' && await pos() === '1 מתוך 4' && /✓ נשלח \d\d:\d\d: לא/.test(await p.locator('.rc[data-k=w1]').innerText()));
    // skipped cards stay open; the end is the "all done" screen
    for (let i = 0; i < 4; i++) await p.locator('[data-skip]').click();
    ok('#3406 skipping a card answers nothing: past the last one comes the "all done" screen with what was skipped', await p.locator('#alldone').count() === 0 && await p.locator('#endlist').count() === 1 && (await p.locator('.q').count()) === 0 && /נשארו 4 שדילגת עליהם/.test(await p.locator('#left').innerText()) && D1.db.prepare("SELECT COUNT(*) n FROM questions WHERE key IN ('w2','w3','w4','w5') AND answered_at IS NOT NULL").get().n === 0);
    await p.locator('#again').click(); ok('#3406 "מההתחלה" starts again at the first open card', await cur() === 'w2' && await pos() === '1 מתוך 4');
    for (const k of ['w2', 'w3', 'w4', 'w5']) { await p.locator('.q[data-k=' + k + '] .bt button.o').first().click(); await p.waitForFunction(k => !document.querySelector('.q[data-k=' + k + ']'), k); }
    ok('#3406 the last card answered: the "all done" screen, nothing left to do', await p.locator('#alldone').count() === 1 && /סיימת/.test(await p.locator('#alldone').innerText()) && (await p.locator('.q').count()) === 0 && (await p.title()) === 'מחכה לך');
    await snap('mode-done');
    // #3406 review: (1) an empty project filter, (2) restart with an empty list does not throw, (3) pending cards are not "all done"
    { await p.evaluate(() => localStorage.removeItem('conSnooze')); D1.db.exec("UPDATE questions SET answer=NULL,answered_at=NULL,via=NULL WHERE key='w2'"); await p.reload(); await p.waitForSelector('.q');
      const errs = []; p.on('pageerror', e => errs.push(String(e)));
      await p.evaluate(() => { setProj('no-such-project'); mode = 'one'; oneKey = ''; pos = 0; draw(); });
      ok('#3406 #3734 a project with nothing open shows "אין כלום פתוח", not "done with 0 left"', await p.locator('#alldone').count() === 0 && await p.locator('#left').count() === 0 && await p.locator('.q').count() === 0 && await p.locator('#pempty').count() === 1);
      await p.evaluate(() => { setProj(''); oneKey = ''; pos = 0; draw(); });
      await p.locator('[data-skip]').click();
      ok('#3406 pending (skipped) cards are not "all done": the end of the list, with restart', await p.locator('#alldone').count() === 0 && await p.locator('#endlist').count() === 1);
      await p.locator('#again').click();
      ok('#3406 restart works with cards pending: the first card again', await p.locator('.q').count() === 1 && await p.locator('#pos').innerText() === '1 מתוך 1');
      await p.evaluate(() => { rows = []; oneKey = ''; pos = 0; draw(); });
      ok('#3406 draw with an empty list throws nothing', errs.length === 0, errs.join(';'));
      D1.db.exec("UPDATE questions SET answer='x',answered_at=1,via='t' WHERE answered_at IS NULL"); }
    await p.evaluate(() => localStorage.removeItem('conMode')); }
  // empty state
  D1.db.exec("UPDATE questions SET answer='x',answered_at=1,via='t' WHERE answered_at IS NULL"); await p.reload(); await p.waitForSelector('.none');
  ok('app badge cleared when nothing is open', await lastBadge() === 0, String(await lastBadge()));
  ok('nothing open: "הכול בסדר", no question, no button', /הכול בסדר/.test(await p.locator('#h').innerText()) && (await p.title()) === 'מחכה לך' && (await p.locator('.q').count()) === 0);
  // #888 the status card 'מה קורה' in a real browser at this suite's viewport (phone 390x844, desktop 1366x768): RTL, no sideways scroll, the project chips switch the list,
  // the stale line shows, nothing on it changes anything. The card html is built from the source (the same pieces the worker serves); a fake host answers its one tool call.
  { const src = require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8');
    const grab = n => new RegExp('const ' + n + '=`[\\s\\S]*?`;').exec(src)[0];
    const view = /function conStatusView[\s\S]*?\/\* end conStatusView \*\//.exec(src)[0];
    const blk = /const CON_STATUS_JS=[\s\S]*?function conStatusHtml\(\)\{[^\n]*\n/.exec(src)[0];
    const html = new Function(view + grab('CON_CARD_CSS') + grab('CON_RPC_JS') + blk + '; return conStatusHtml();')();
    const min = 6e4,   /* ages, not times: the page's own clock (shifted by mute.js) turns them into times, see the init script below */ st = (o, h, extra = {}) => ({ open: { P0: o[0], P1: o[1], P2: o[2], P3: o[3], none: 0 }, blocked: 1, human: h, prs: { green: 2, red: 1, wait: 1 }, deploy: { agoS: 7200, ok: true }, lanes: '3 lanes: week 40%', titles: [{ n: 12, t: 'שאלה ארוכה מאוד שמחכה לבעלים של המערכת ' + 'ארוכה '.repeat(8) }], ...extra });
    const DATA = { rows: [{ project: 'game', repo: 'o/r', ago: min, state: st([1, 2, 5, 1], 1) }, { project: 'infra', repo: 'o/r', ago: min, state: st([0, 3, 9, 4], 0, { titles: [] }) },
      { project: 'app-with-a-long-project-name', repo: 'o/app', ago: 45 * min, state: st([0, 0, 1, 0], 0, { lanes: null, deploy: { agoS: 600, ok: false } }) }], selected: null };
    const p2 = await ctx.newPage(); const errs2 = []; p2.on('pageerror', e => errs2.push(e.message));
    await p2.addInitScript(d => { const n = Date.now(); d.rows.forEach(r => { r.at = n - r.ago; if (r.state.deploy) r.state.deploy.at = Math.floor(n / 1000) - r.state.deploy.agoS; }); window.__DATA = d; const real = window.postMessage.bind(window);
      window.postMessage = (m, o) => { if (m && m.jsonrpc && m.id != null) setTimeout(() => real({ jsonrpc: '2.0', id: m.id, result: m.method === 'tools/call' ? { structuredContent: window.__DATA } : {} }, '*'), 0); }; }, DATA);
    await p2.route('http://card.test/', r => r.fulfill({ contentType: 'text/html', body: html })); await p2.goto('http://card.test/'); await p2.waitForSelector('.pc');
    const fits = () => p2.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
    ok('#888 status card: RTL Hebrew, one section per project, no sideways scroll', (await p2.evaluate(() => document.documentElement.dir)) === 'rtl' && (await p2.locator('.pc').count()) === 3 && await fits());
    ok('#888 status card: the stale project says "ישן: אולי המחשב כבוי" (once), the fresh ones do not, and the top line repeats it', (await p2.locator('.pc.old').count()) === 1 && (await p2.locator('.pc .warn').count()) === 1 && /ישן: אולי המחשב כבוי/.test(await p2.locator('#sub').innerText()) && /עודכן לפני 45 דקות/.test(await p2.locator('.pc').first().innerText()) && /עודכן לפני דקה/.test(await p2.locator('.pc').nth(1).innerText()));
    const t0 = await p2.locator('.pc').nth(1).innerText();   // sorted by name: app (stale), game, infra
    ok('#888 status card: counts by P-level, blocked, waiting for him, PRs green / red, last deploy', /פתוחות\s+9 · P0 1 · P1 2 · P2 5 · P3 1/.test(t0) && /חסומות\s+1/.test(t0) && /מחכות לך\s+1/.test(t0) && /ירוקים 2 · אדומים 1/.test(t0) && /הצליחה · לפני 2 שעות/.test(t0) && /3 lanes: week 40%/.test(t0), t0);
    ok('#888 status card: a failed deploy says so in words', /נכשלה/.test(await p2.locator('.pc').first().innerText()));
    const chips = p2.locator('.chip'); ok('#888 status card: chips = הכול + one per project, "הכול" is on, each tall enough to tap (44 px)', (await chips.count()) === 4 && /הכול/.test(await chips.first().innerText()) && (await chips.first().getAttribute('class')).includes('on') && (await chips.evaluateAll(a => a.every(x => x.getBoundingClientRect().height >= 44))));
    await chips.nth(3).click();
    ok('#888 status card: tapping a project chip shows only that project; no sideways scroll', (await p2.locator('.pc').count()) === 1 && /infra/.test(await p2.locator('.pc h2').innerText()) && (await p2.locator('.chip.on').count()) === 1 && await fits());
    await p2.locator('.chip').first().click();
    ok('#888 status card: "הכול" brings every project back', (await p2.locator('.pc').count()) === 3);
    ok('#888 status card: nothing on it changes anything (chips only; no form, no input, no link)', (await p2.locator('input, textarea, form, a').count()) === 0 && (await p2.locator('button:not(.chip)').count()) === 0);
    await p2.locator('.chip').nth(1).click(); ok('#888 status card: a long project name and a long title wrap inside the screen', await fits());
    await L.shot(p2, { path: path.join(shotDir, 'console-status-' + L.variant + '.png') });
    ok('#888 status card: no page error', errs2.length === 0, errs2.join('|'));
    await p2.close(); }
  // #1726 the system-health card in a real browser (390x844 phone, 1366x768 desktop): RTL, one big word, 'N מתוך M תקינים', the red list with its state, self-fixes in 24 h, the stale line
  { const src = require('fs').readFileSync(path.join(L.CON, 'console_part.js'), 'utf8');
    const grab = n => new RegExp('const ' + n + '=`[\\s\\S]*?`;').exec(src)[0];
    const view = /function conStatusView[\s\S]*?\/\* end conStatusView \*\//.exec(src)[0];
    const blk = /const CON_STATUS_JS=[\s\S]*?function conStatusHtml\(\)\{[^\n]*\n/.exec(src)[0];
    const html = new Function(view + grab('CON_CARD_CSS') + grab('CON_RPC_JS') + blk + '; return conStatusHtml();')();
    const card = { project: 'health', word: 'יש בעיות', overall: 'r', counts: '8 מתוך 12 תקינים', yellow: 1, fixes_24h: 2, reds: [{ id: 'Q3', label: 'בדיקות על main', v: 40, state: 'מתקן' }, { id: 'Q6', label: 'בדיקה לא יציבה שנכשלת שוב ושוב בלי סיבה ברורה ובשם ארוך מאוד', v: 3, state: 'נפתחה משימה' }, { id: 'F9', label: 'משימה תקועה', v: null, state: 'צריך אותך' }] };
    const mk = (ago, extra = {}) => ({ rows: [{ project: 'health', repo: 'o/r', ago, state: { ...card, ...extra } }, { project: 'game', repo: 'o/r', ago: 6e4, state: { open: { P0: 0, P1: 1, P2: 2, P3: 0, none: 0 }, blocked: 0, human: 0, prs: { green: 1, red: 0, wait: 0 }, deploy: null, titles: [] } }], selected: null });
    const open = async data => { const pg = await ctx.newPage(); const errs = []; pg.on('pageerror', e => errs.push(e.message));
      await pg.addInitScript(d => { const n = Date.now(); d.rows.forEach(r => { r.at = n - r.ago; }); window.__DATA = d; const real = window.postMessage.bind(window);
        window.postMessage = (m, o) => { if (m && m.jsonrpc && m.id != null) setTimeout(() => real({ jsonrpc: '2.0', id: m.id, result: m.method === 'tools/call' ? { structuredContent: window.__DATA } : {} }, '*'), 0); }; }, data);
      await pg.route('http://card.test/', r => r.fulfill({ contentType: 'text/html', body: html })); await pg.goto('http://card.test/'); await pg.waitForSelector('.pc'); return { pg, errs }; };
    const { pg: h1, errs: he1 } = await open(mk(2 * 6e4));
    const ht = await h1.locator('.hc').innerText(), fitsH = () => h1.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
    ok('#1726 health card: RTL, one big word, "N מתוך M תקינים", fixes in 24 h, no sideways scroll', (await h1.evaluate(() => document.documentElement.dir)) === 'rtl' && /יש בעיות/.test(await h1.locator('.hc .big').innerText()) && /8 מתוך 12 תקינים/.test(ht) && /תוקנו לבד ב־24 שעות: 2/.test(ht) && await fitsH());
    ok('#1726 health card: the red list shows each red with its state in words (מתקן / נפתחה משימה / צריך אותך)', (await h1.locator('.hc .rd li').count()) === 3 && /Q3.*מתקן/.test(await h1.locator('.hc .rd li').nth(0).innerText()) && /נפתחה משימה/.test(await h1.locator('.hc .rd li').nth(1).innerText()) && /צריך אותך/.test(await h1.locator('.hc .rd li').nth(2).innerText()));
    ok('#1726 health card: fresh = no stale line; nothing on it changes anything (no form, input, link)', (await h1.locator('.hc .warn').count()) === 0 && !/ישן/.test(await h1.locator('#sub').innerText()) && (await h1.locator('input, textarea, form, a').count()) === 0 && (await h1.locator('button:not(.chip)').count()) === 0);
    if (process.env.SHOTS) { const dir = process.env.SHOTDIR || shotDir; require('fs').mkdirSync(dir, { recursive: true }); await L.shot(h1, { path: path.join(dir, 'health-card-' + L.variant + '.png') }); }
    ok('#4022 health card: the big word is really red on the rendered page (--bad is defined here; colour is neither the text colour nor the amber)', await h1.evaluate(() => { const r = document.querySelector('.hc.r .big'); if (!r) return false; const bad = getComputedStyle(document.documentElement).getPropertyValue('--bad').trim(); const x = document.createElement('p'); x.style.color = bad; document.body.appendChild(x); const want = getComputedStyle(x).color; x.remove(); const c = getComputedStyle(r).color; const tx = getComputedStyle(document.body).color; return !!bad && c === want && c !== tx && c !== 'rgb(154, 98, 0)'; }));
    ok('#1726 health card: no page error', he1.length === 0, he1.join('|')); await h1.close();
    const { pg: h2 } = await open(mk(45 * 6e4, { overall: 'g', word: 'הכל תקין', counts: '12 מתוך 12 תקינים', yellow: 0, reds: [], fixes_24h: 0 }));
    ok('#1726 health card: all green = "הכל תקין", no red list; older than 30 min says "ישן: אולי המחשב כבוי" once on the card and in the top line', /הכל תקין/.test(await h2.locator('.hc .big').innerText()) && (await h2.locator('.hc .rd').count()) === 0 && (await h2.locator('.hc .warn').count()) === 1 && /ישן: אולי המחשב כבוי/.test(await h2.locator('#sub').innerText()) && (await h2.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)));
    await h2.close(); }
  // ---- #3403 the console HOME (six icon tiles) and #880 control behind the gear. The pushed json (project now) is the ONE snapshot (#3397): tiles = value + why + source time.
  { const nowS = Math.floor((Date.now() - skew) / 1000);      // skew: this browser's clock is not the server's (the page compares with its own)
    const T = (key, value, why, at = nowS - 10) => ({ key, value, why, unknown: false, at });
    const FULL = [
      T('needs_you', 3, '3 פתוחים: 1 אישורי מיזוג, 2 שאלות; הוותיק מחכה 40 דק׳'),
      T('workers', '2 מתוך 3', '2 עובדים, 3 מותרים (בלם הקצב היומי). אין עוד: כל הנתיבים המותרים תפוסים.'),
      T('can_start', 7, '7 מוכנות עכשיו; 5 חסומות, 3 מחכות לך'),
      T('done_today', 9, 'אתמול 11; מיזוג אחרון 14:02; באוויר מאז הפריסה ב-14:05'),
      T('health', 1, 'ה-CI הראשי אדום: בדיקות הליבה מאז 13:20; אין משימת תיקון פתוחה'),
      T('week', 62, 'בקצב (צפי 80% באיפוס)')];
    const UNK = FULL.map((t, i) => ({ key: t.key, value: null, why: i % 2 ? 'לא ידוע מאז 13:20: אין נתון עדכני מהקובץ' : 'לא ידוע: עוד אין נתון מהקובץ', unknown: true, at: i % 2 ? nowS - 3600 : null }));
    const mkT = (st, from, n, pre, p, w) => Array.from({ length: n }, (_, k) => ({ n: from + k, t: pre + ' ' + (k + 1), s: st, p, w }));
    const PW = { working: [2, 'סוכן עובד עליה'], can_start: [7, 'מוכנה, מחכה לנתיב פנוי'], waits_for_you: [3, 'מחכה להחלטה שלך'], blocked: [5, 'מחכה למשימה אחרת שתסתיים'], parked: [4, 'עוד לא מוכנה (צריכה מיון או מידע)'] };
    const HL = [{ key: 'main_tests', label: 'בדיקות הענף הראשי', state: 'failing', text: 'לא בשבילך: הבדיקה של הליבה נכשלה בענף הראשי; משימת תיקון #3412 (רצה)', since_local: '13:20' }, { key: 'deploy', label: 'הפריסה האחרונה', state: 'ok', text: 'הפריסה האחרונה ב-14:05 הצליחה', since_local: '14:05' },
      { key: 'this_pc', label: 'המחשב הזה', state: 'ok', text: 'המחשב הזה פעיל, השומר דופק', since_local: '09:00' }, { key: 'game_site', label: 'אתר המשחק', state: 'ok', text: 'האתר באוויר תואם לפריסה האחרונה', since_local: '09:00' },
      { key: 'usage', label: 'קריאת השימוש', state: 'unknown', text: 'אין קריאת שימוש עדכנית', since_local: '11:30' }];
    const nowRow = { lanes: 'local 1/3 · cloud 0/2', governor: '3 lanes | rule: ok', mode: 'FAST until 21:00', frozen: false, counts: { running: 2, allowed: 3, needs_you: 3, blocked: 5, waiting: 4, ready: 7 },
      running: [{ n: 7, t: 'משימה שרצה', step: 'בבנייה', min: 12, who: { p: 'codex', m: 'local', d: 'sol', e: 'low' } }, { n: 12, t: 'משימה שנייה', step: 'בבדיקה', min: 4 }],
      providers: [{ name: 'claude', mode: 'online', week: 28, state: 'working' }, { name: 'codex', mode: 'local', week: null, state: 'blocked' }],
      blocked: Array.from({ length: 5 }, (_, k) => ({ n: 50 + k, t: 'משימה תקועה ' + (k + 1), w: 'מחכה ל-#9 משימה אחרת' })),
      tasks: [...mkT('needs_you', 30, 3, 'שאלה שמחכה לך', '-', PW.waits_for_you[1]), ...mkT('ready', 20, 7, 'משימה מוכנה', 'P2', PW.can_start[1]), ...mkT('waiting', 40, 4, 'משימה ממתינה', 'P3', PW.parked[1])],
      work: { total: 21, parts: Object.fromEntries(Object.entries(PW).map(([k, [n, w]]) => [k, { n, reasons: [{ w, n }] }])) }, health: HL, agent_alarms: 4, deploy: { at: nowS - 3 * 60, ok: true } };
    const pushNow = st => fetch(BASE + '/api/console/state', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ project: 'now', repo: 'o/r', state: st }) });
    ok('#880 the watchdog push (with the six tiles) is accepted', (await pushNow({ ...nowRow, tiles: FULL })).status === 200);
    const freshAt = () => D1.db.prepare("UPDATE console_state SET at=? WHERE project='now'").run(Date.now() - skew);
    freshAt();
    const np = await ctx.newPage(); const nerrs = []; np.on('pageerror', e => nerrs.push(e.message));
    const snapN = async n => { if (process.env.SHOTS) { require('fs').mkdirSync(shotDir, { recursive: true }); await np.screenshot({ path: path.join(shotDir, 'console-' + n + '-' + L.variant + '.png') }); } };
    const reopen = async () => { await np.reload(); await np.waitForSelector('#app[data-screen]'); };
    const view = () => np.$$eval('.tile', e => e.map(x => ({ k: x.dataset.k, cls: x.className.replace('tile ', ''), st: x.querySelector('.st').innerText.trim(), num: x.querySelector('.num').innerText.trim(), nm: x.querySelector('.nm').innerText.trim(), sub: x.querySelector('.sub').innerText.trim(), icon: !!x.querySelector('svg use'), q: !!x.querySelector('button.why') })));
    await np.goto(BASE + '/console'); await np.waitForSelector('.tile');
    // 1. the home
    ok('#3403 the console opens on the home: the headline, a gear, six tiles in the panel order, the strip, and no tab bar', (await np.locator('#app').getAttribute('data-screen')) === 'home' && (await np.locator('#h').innerText()) === '3 דברים מחכים לך'
      && await np.locator('#gear').isVisible() && (await np.$$eval('.tile', e => e.map(x => x.dataset.k))).join() === 'needs_you,workers,can_start,done_today,health,week' && (await np.locator('button.strip').count()) === 1 && (await np.locator('nav').count()) === 0 && (await np.locator('[data-t]').count()) === 0);
    const exp = [['needs_you', 'amber', 'מחכה', '3', 'מחכה לך', 'הוותיק: 40 דק׳'], ['workers', 'blue', 'רצים', '2/3', 'עובדים עכשיו', 'אין עוד: כל הנתיבים המותרים תפוסים.'], ['can_start', 'green', 'מוכנות', '7', 'אפשר להתחיל', '5 חסומות, 3 מחכות לך'],
      ['done_today', 'green', 'הסתיימו', '9', 'הסתיימו היום', 'אתמול: 11'], ['health', 'red', 'בעיה', '1', 'בריאות', 'בעיה אחת: בדיקות הליבה'], ['week', 'green', 'בקצב', '62%', 'תקציב שבועי', 'צפי 80% באיפוס']]
      .map(([k, cls, st, num, nm, sub]) => ({ k, cls, st, num, nm, sub, icon: true, q: true }));
    const got = await view();
    ok('#3403 every tile: icon + word + the snapshot number + label + one short second line + a "?" (value, colour and second line as the snapshot says)', JSON.stringify(got) === JSON.stringify(exp), JSON.stringify(got));
    ok('#3403 RTL, all Hebrew: the first tile is at the right, no English word anywhere on the home', await np.evaluate(() => document.documentElement.dir === 'rtl' && getComputedStyle(document.body).direction === 'rtl' && document.querySelector('.tile[data-k=needs_you]').getBoundingClientRect().left > document.querySelector('.tile[data-k=workers]').getBoundingClientRect().left) && !/[A-Za-z]{3,}/.test(await np.locator('body').innerText()), await np.locator('body').innerText());
    ok('#3403 no raw lanes / governor / Dot-sync line and no issue number on the home', !/lanes|governor|Dot sync|local 1|#\d/.test(await np.locator('#app').innerText()));
    ok('#3403 the home fits the width and every touch target is at least 44 px', await np.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1) && await np.$$eval('.tile .go, .tile .why, #gear, button.strip', e => e.every(x => { const r = x.getBoundingClientRect(); return r.height >= 43 && r.width >= 43; })));
    await snapN('home');
    // 2. the "?" of each tile: its why on hover (PC) and on tap (phone), a second tap closes it
    for (const t of FULL) {
      const why = np.locator('.tile[data-k=' + t.key + '] button.why'), bub = np.locator('#bub');
      await why.hover(); const hv = await bub.innerText(), hvis = await bub.isVisible(); await np.mouse.move(0, 0);
      ok('#3403 "?" of ' + t.key + ': hover shows its why with the age', hvis && hv.startsWith(t.why) && / · בן /.test(hv) && (await why.getAttribute('title')).startsWith(t.why), hv);
      await why.click(); const tv = await bub.innerText(), tvis = await bub.isVisible(); await np.mouse.move(0, 0);
      const pinned = await bub.isVisible();
      await why.click(); await np.mouse.move(0, 0);
      ok('#3403 "?" of ' + t.key + ': a tap shows the same why and keeps it, a second tap closes it', tvis && tv.startsWith(t.why) && pinned && await bub.isHidden());
    }
    // 3. an all-unknown snapshot, and an older push with no tiles at all: grey, "?" and "no data since", never a number, never green / red
    const greyAll = async () => { const v = await view(); return v.length === 6 && v.every(x => x.cls === 'grey' && x.num === '?' && x.st === 'לא ידוע' && x.icon && x.q && /^אין נתונים (מאז \d{1,2}:\d\d|עדיין)$/.test(x.sub)); };
    await pushNow({ ...nowRow, tiles: UNK }); freshAt(); await reopen();
    ok('#3403 all-unknown snapshot: every tile is grey with "?" and "אין נתונים מאז" (or "עדיין" when it never had data), no number, no green or red', await greyAll() && (await np.$$eval('.tile .sub', e => e.map(x => x.innerText.trim()))).filter(x => /מאז/.test(x)).length === 3, JSON.stringify(await view()));
    ok('#3403 all-unknown: the headline never says "הכול בסדר" (health is not known to be fine)', (await np.locator('#h').innerText()) !== 'הכול בסדר');
    ok('#3403 all-unknown: the "?" says why it is unknown', (await np.locator('.tile[data-k=health] button.why').getAttribute('data-why')).startsWith('לא ידוע'));
    await snapN('unknown');
    await pushNow(nowRow); freshAt(); await reopen();
    ok('#3403 an older push without tiles: all six tiles grey with "no data since" the push time', await greyAll());
    D1.db.prepare("DELETE FROM console_state WHERE project='now'").run(); await reopen();
    ok('#3403 no push at all: all six tiles grey, "אין נתונים עדיין", no stale line', await greyAll() && !/ישן/.test(await np.locator('#app').innerText()));
    // the "all fine" headline and a healthy tile
    const OK = FULL.map(t => t.key === 'needs_you' ? T('needs_you', 0, 'שום דבר לא מחכה לך') : t.key === 'health' ? T('health', 'תקין', 'ה-CI הראשי עובר, אין התראות') : t);
    await pushNow({ ...nowRow, tiles: OK }); freshAt(); await reopen();
    { const v = await view();
      ok('#3403 nothing waits + all healthy: headline "הכול בסדר", the tiles are green, health says "תקין"', (await np.locator('#h').innerText()) === 'הכול בסדר' && v[0].cls === 'green' && v[0].num === '0' && v[4].cls === 'green' && v[4].num === 'תקין', JSON.stringify(v.slice(0, 1).concat(v.slice(4, 5)))); }
    // 4. old data
    await pushNow({ ...nowRow, tiles: FULL }); freshAt(); await reopen();
    ok('#3403 fresh data has no stale line', !/ישן/.test(await np.locator('#app').innerText()));
    D1.db.prepare("UPDATE console_state SET at=? WHERE project='now'").run(Date.now() - skew - 45 * 60000); await reopen();
    ok('#3403 data older than 30 min says "ישן: אולי המחשב כבוי" on the home', /ישן: אולי המחשב כבוי/.test(await np.locator('#app').innerText()));
    freshAt(); await reopen();
    // 5. the one icon set: inline SVG, at most 16, each with its word; every icon the page uses is in it
    { const html = await (await fetch(BASE + '/console')).text();
      const syms = [...html.matchAll(/<symbol id="(i-[\w-]+)"[^>]*>\s*<title>([^<]+)<\/title>/g)].map(m => m[1]), all = (html.match(/<symbol\b/g) || []).length;
      ok('#3403 one small icon set: inline SVG, at most 16 icons, each with a Hebrew word in its <title>, no external icon file', all >= 6 && all <= 16 && syms.length === all && [...html.matchAll(/<symbol id="i-[\w-]+"[^>]*>\s*<title>([^<]+)</g)].every(m => /[א-ת]/.test(m[1])) && !/<img\b|fonts\.googleapis|\.svg"/.test(html), all + ' symbols');
      const used = await np.$$eval('use', e => e.map(u => u.getAttribute('href'))); const known = new Set(syms.map(x => '#' + x));
      ok('#3403 every icon on the home (and the gear) is in the set', used.length >= 8 && used.every(h => known.has(h)), used.join()); }
    // 6. a tile opens its own screen; back returns; the address keeps the screen
    const dest = { needs_you: 'open', workers: 'work', can_start: 'work', done_today: 'today', health: 'health', week: 'health' };
    for (const [k, d] of Object.entries(dest)) {
      await screen(np, ''); await np.click('.tile[data-k=' + k + '] .go'); await np.waitForSelector('#app[data-screen="' + d + '"]');
      const hash = await np.evaluate(() => location.hash), hd = await np.locator('#h').innerText();
      await np.click('#app > button.back'); await np.waitForSelector('#app[data-screen=home]');
      ok('#3403 tile ' + k + ' opens "' + d + '" (address #/' + d + '), the back button returns to the home (address without the screen)', hash === '#/' + d && (await np.evaluate(() => location.hash)).replace('#', '') === '' && hd.length > 0, hash + ' / ' + hd);
    }
    await np.click('.tile[data-k=workers] .go'); await np.waitForSelector('#app[data-screen=work]'); await reopen();
    ok('#3403 the address keeps the screen: a reload stays on it', (await np.locator('#app').getAttribute('data-screen')) === 'work');
    await np.goBack(); await np.waitForSelector('#app[data-screen=home]');
    ok('#3403 the phone\'s own back button returns to the home too', (await np.locator('.tile').count()) === 6);
    await np.evaluate(() => { location.hash = '/now'; }); await np.waitForSelector('#app[data-screen=home]');
    await np.evaluate(() => { location.hash = '/tasks'; }); await np.waitForSelector('#app[data-screen=home]');
    for (const old of ['notes', 'week', 'workers', 'start']) { await np.evaluate(o => { location.hash = '/' + o; }, old); await np.waitForSelector('#app[data-screen=home]'); }
    ok('#3403 #3410 the old tabs "now", "tasks", "updates" and "weekly" (and the first work lists) are deleted: their addresses fall back to the home, no tab bar, no code for them', (await np.locator('nav, [data-t]').count()) === 0 && !/function drawNow|function drawTasks|function drawNotices|function drawWeek|function drawWorkers|function drawStart|function dotLine|data-t=/.test(await (await fetch(BASE + '/console')).text()));
    // the existing link to one exact card still opens that card (#3035), from any screen, and its back goes to the list
    await push('card3403', {}); await np.evaluate(() => load()); await np.waitForTimeout(400); await np.evaluate(() => { location.hash = 'card3403'; }); await np.waitForSelector('.q[data-k="card3403"]');
    ok('#3403 the link to one exact card still opens exactly that card, from any screen', JSON.stringify(await np.evaluate(() => [...document.querySelectorAll('.q')].map(e => e.dataset.k))) === '["card3403"]' && (await np.locator('button[data-a]').count()) === 2);
    await np.click('button.o:has-text("כל הכרטיסים")'); await np.waitForSelector('#app[data-screen=open]');
    ok('#3403 the card\'s back goes to the questions screen (address #/open, the list, not the one card)', (await np.evaluate(() => location.hash)) === '#/open' && (await np.locator('.q[data-k="card3403"]').count()) === 1 && (await np.locator('#app > button.back').count()) === 1);
    await screen(np, '');
    // 7. #3410 the three screens behind the tiles (screens 4, 5 and 7 of docs/console/mock.html): work, health, done today. All from the ONE snapshot; Hebrew, right to left; issue numbers only in the details.
    const vis = () => np.locator('#app').innerText(), noEn = t => !/[A-Za-z]{3,}/.test(t), fits = () => np.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1);
    await screen(np, 'work'); let wt = await vis();
    ok('#3410 work: the headline "2 עובדים, מתוך 3 מומלצים", one sentence why not more, the worker rows with plain title, minutes and state', (await np.locator('#h').innerText()) === '2 עובדים, מתוך 3 מומלצים' && /למה לא יותר: כל הנתיבים המותרים תפוסים/.test(wt) && (await np.locator('.wrow').count()) === 2
      && /משימה שרצה/.test(wt) && /12 דק׳/.test(wt) && /בבנייה/.test(wt) && /משימה שנייה/.test(wt) && /4 דק׳/.test(wt) && /בבדיקה/.test(wt), wt);
    const names = await np.$$eval('.pv bdi, .pvr b', e => e.map(x => x.innerText).sort((a, b) => b.length - a.length));      // #5061 a provider and its model are proper names: only the text of these elements may be English
    ok('#3410 work: no issue number anywhere on the page (only in the details of a row), no raw English line (lanes, governor, Dot sync), all Hebrew, right to left, fits the width, no tab bar',
      !/#\d/.test(wt) && !/lanes|governor|Dot|sync/.test(wt) && noEn(names.reduce((t, n) => t.split(n).join(''), wt)) && await np.evaluate(() => document.documentElement.dir === 'rtl') && await fits() && (await np.locator('nav').count()) === 0 && (await np.locator('#app > button.back').count()) === 1, wt);
    await np.locator('.wrow summary').first().click();
    ok('#3410 work: the details of a row hold the issue number', /#7\b/.test(await np.locator('.wrow').first().innerText()));
    ok('#3410 work: "כל המשימות הפתוחות (21)" with the five-part bar in order (רצות 2, אפשר להתחיל 7, מחכות לך 3, מחכות למשימה אחרת 5, אחר כך 4), wider for more tasks', /כל המשימות הפתוחות \(21\)/.test(wt) && JSON.stringify(await np.$$eval('.bar5 button', e => e.map(b => b.innerText.trim()))) === '["2","7","3","5","4"]'
      && JSON.stringify(await np.$$eval('.legend span', e => e.map(b => b.innerText.trim()))) === '["רצות","אפשר להתחיל","מחכות לך","מחכות למשימה אחרת","אחר כך"]'
      && await np.evaluate(() => { const w = [...document.querySelectorAll('.bar5 button')].map(b => b.getBoundingClientRect().width); return w[1] > w[0] && w[1] > w[2] && w[3] > w[2]; }));
    ok('#3410 work: every part of the bar is a tap target, at least 44 px wide', await np.$$eval('.bar5 button', e => e.every(b => b.getBoundingClientRect().width >= 43.5)), JSON.stringify(await np.$$eval('.bar5 button', e => e.map(b => Math.round(b.getBoundingClientRect().width)))));
    const part = async k => { await np.click('.bar5 button:nth-child(' + k + ')'); return { why: await np.locator('#wreason').innerText(), rows: await np.locator('#wrows .trow').count(), t: await np.locator('#wrows').innerText(), pr: await np.locator('.bar5 button:nth-child(' + k + ')').getAttribute('aria-pressed') }; };
    let g = await part(2);
    ok('#3410 work: a tap on "אפשר להתחיל" shows its reason, at most 5 rows each with its own reason, then "עוד 2"; no issue number', g.pr === 'true' && /אפשר להתחיל \(7\)/.test(g.why) && /מוכנה, מחכה לנתיב פנוי/.test(g.why) && g.rows === 5 && /משימה מוכנה 1/.test(g.t) && !/משימה מוכנה 6/.test(g.t) && (g.t.match(/מוכנה, מחכה לנתיב פנוי/g) || []).length === 5 && /עוד 2/.test(g.t) && !/#\d/.test(g.t), g.t);
    await np.click('#wmore');
    ok('#3410 work: "עוד 2" shows the other two rows and goes away', (await np.locator('#wrows .trow').count()) === 7 && (await np.locator('#wmore').count()) === 0 && /משימה מוכנה 7/.test(await np.locator('#wrows').innerText()));
    g = await part(4);
    ok('#3410 work: "מחכות למשימה אחרת" shows its reason and each row says what it waits for in words ("מחכה ל…"); a row\'s details hold its number', /מחכות למשימה אחרת \(5\)/.test(g.why) && /מחכה למשימה אחרת שתסתיים/.test(g.why) && g.rows === 5 && (g.t.match(/מחכה ל-/g) || []).length >= 5 && !/#\d/.test(g.t) && !/עוד/.test(g.t) && (await np.locator('#wrows .trow summary').first().click(), /#50\b/.test(await np.locator('#wrows .trow').first().innerText())), g.t);
    g = await part(1); ok('#3410 work: "רצות" lists the running tasks as rows', g.rows === 2 && /משימה שרצה/.test(g.t) && /סוכן עובד עליה/.test(g.why), g.t);
    g = await part(3); ok('#3410 work: "מחכות לך" and "אחר כך" have their reason and rows', g.rows === 3 && /מחכה להחלטה שלך/.test(g.t) && (await part(5)).rows === 4);
    await snapN('work');
    // #5061 the provider rows: one per enabled provider with its mode, week % and a state word; an unknown week says so (never 0); a row says provider + model + effort only when the task has a record
    await np.locator('#provs').waitFor(); const pvT = await np.locator('#provs').innerText();
    ok('#5061 work: one row per enabled provider with mode, week % and the state word; an unknown week says so, never 0', (await np.locator('#provs .pvr').count()) === 2 && /Claude/.test(pvT) && /ענן/.test(pvT) && /28%/.test(pvT) && /עובד/.test(pvT) && /Codex/.test(pvT) && /מקומי/.test(pvT) && /שבוע לא ידוע/.test(pvT) && /חסום/.test(pvT) && !/\b0%/.test(pvT), pvT);
    ok('#5061 work: a running row shows provider, model and effort from its record; a row with no record shows none', /Codex sol low/.test(await np.locator('.wrow').first().innerText()) && !/Codex|Claude/.test(await np.locator('.wrow').nth(1).innerText()), await np.locator('.wrow').first().innerText());
    // #5278 a row that only waits uses no worker: it sits under its own heading, and the working rows are as many as the workers number says
    { const idle = { n: 14, t: 'בקשה שממתינה לבדיקות', step: 'CI רץ', min: null, waits: true };
      await pushNow({ ...nowRow, running: [...nowRow.running, idle], tiles: FULL }); freshAt(); await reopen(); await screen(np, 'work');
      const runNum = t => /^עובד אחד/.test(t) ? 1 : Number((t.match(/^≈?(\d+) עובדים/) || [])[1]);      /* #5124 headline */
      const head = async () => runNum(await np.locator('#h').innerText());
      const n = await head(), rows = await np.locator('.wrow').count();
      ok('#5278 work: the workers number and the working rows agree', n === 2 && rows === n, 'number ' + n + ', working rows ' + rows);
      const w = await np.locator('#widle').count() ? await np.locator('#widle').innerText() : '';
      ok('#5278 work: a waiting row is listed under its own heading, not under the working ones', /ממתינות, בלי עובד \(1\)/.test(w) && /בקשה שממתינה לבדיקות/.test(w) && (await np.locator('#widle .iwrow').count()) === 1 && !(await np.locator('.wrow').allInnerTexts()).join().includes('ממתינה לבדיקות'), w);
      await np.click('.bar5 button:nth-child(1)'); const d = await np.locator('#wrows').innerText();
      ok('#5278 work: "רצות" in the bar keeps the waiting row under the same heading', /ממתינות, בלי עובד/.test(d) && d.indexOf('ממתינות, בלי עובד') > d.indexOf('משימה שנייה') && d.indexOf('בקשה שממתינה') > d.indexOf('ממתינות, בלי עובד'), d);
      await snapN('work-waiting');
      const one = { working: 1, can_start: 0, waits_for_you: 0, blocked: 0, parked: 0, prs: 1, done_today: 0, needs_you: 0 };
      await pushNow({ ...nowRow, running: [{ ...nowRow.running[0], project: 'alpha' }, { ...idle, project: 'alpha' }], projects: ['alpha'], by_project: { alpha: one }, tiles: FULL }); freshAt();
      await np.goto(BASE + '/console?p=alpha#/work'); await np.waitForSelector('#widle');
      const pn = await head();
      ok('#5278 work: one project: its number is its working rows; the bar part counts the waiting one too', pn === 1 && (await np.locator('.wrow').count()) === 1 && (await np.locator('#widle .iwrow').count()) === 1 && (await np.locator('.bar5 button').first().innerText()).trim() === '2', 'number ' + pn);
      await pushNow({ ...nowRow, running: [{ ...nowRow.running[0], project: 'alpha' }, { ...idle, project: 'alpha' }], projects: ['alpha'], by_project: { alpha: { ...one, idle: 3 } }, tiles: FULL }); freshAt();
      await np.reload(); await np.waitForSelector('#widle'); await np.click('.bar5 button:nth-child(1)');
      ok('#5260 work: one project: the waiting rows are counted before the list was cut, and the missing ones are said', (await np.locator('.bar5 button').first().innerText()).trim() === '4' && /כל המשימות הפתוחות \(4\)/.test(await np.locator('#worksec').innerText()) && /ועוד 2 שלא מוצגות/.test(await np.locator('#wrows').innerText()), await np.locator('#worksec').innerText());
      await np.goto(BASE + '/console#/work'); await np.waitForSelector('#app[data-screen=work]');
      await pushNow({ ...nowRow, running: [idle], tiles: FULL }); freshAt(); await reopen(); await screen(np, 'work');
      ok('#5278 work: only waiting rows: "no workers now", and the waiting one still under its heading', /אין עובדים עכשיו/.test(await vis()) && (await np.locator('.wrow').count()) === 0 && (await np.locator('#widle .iwrow').count()) === 1);
      await pushNow({ ...nowRow, tiles: FULL }); freshAt(); await reopen(); await screen(np, 'work'); }
    // the tile "אפשר להתחיל" opens the same screen with that part open
    await screen(np, ''); await np.click('.tile[data-k=can_start] .go'); await np.waitForSelector('#app[data-screen=work]');
    ok('#3410 work: the tile "אפשר להתחיל" opens it on "אפשר להתחיל"', (await np.locator('.bar5 button[aria-pressed=true]').count()) === 1 && /אפשר להתחיל \(7\)/.test(await np.locator('#wreason').innerText()));
    // an old push shows the old-data line; no data says so; no work breakdown still shows the workers
    D1.db.prepare("UPDATE console_state SET at=? WHERE project='now'").run(Date.now() - skew - 45 * 6e4); await reopen(); await screen(np, 'work');
    ok('#3410 work: older than 30 min says "ישן: אולי המחשב כבוי"', /ישן: אולי המחשב כבוי/.test(await vis())); freshAt();
    { const { work, ...noWork } = nowRow; await pushNow({ ...noWork, tiles: FULL }); freshAt(); await reopen(); await screen(np, 'work');
      ok('#3410 work: an older push without the breakdown still shows the workers and says the rest is unknown, never a bar of zeros', (await np.locator('.wrow').count()) === 2 && (await np.locator('.bar5').count()) === 0 && /אין פירוט/.test(await vis()));
      await pushNow({ ...nowRow, tiles: FULL }); freshAt(); await reopen(); }
    // ---- health
    await screen(np, 'health'); let ht = await vis();
    ok('#3410 health: the headline names the problem ("בעיה אחת"), the five fixed checks in order, each with a mark, its sentence, since, and a pill נכשל / תקין / אין נתון', (await np.locator('#h').innerText()) === 'בעיה אחת, לא בשבילך' && JSON.stringify(await np.$$eval('.hr', e => e.map(r => r.dataset.k))) === '["main_tests","deploy","this_pc","game_site","usage"]'
      && JSON.stringify(await np.$$eval('.hr .pill', e => e.map(r => r.innerText.trim()))) === '["נכשל","תקין","תקין","תקין","אין נתון"]' && (await np.locator('.hr svg use').count()) === 5
      && /הבדיקה של הליבה נכשלה בענף הראשי/.test(ht) && /מאז 13:20/.test(ht) && /מאז 11:30/.test(ht) && /אין קריאת שימוש עדכנית/.test(ht), ht);
    ok('#3842 health: a sentence with an issue number prints without it (the number only in details)', (await np.locator('.hr[data-k=main_tests]').innerText()).includes('משימת תיקון (רצה)') && !/#\d/.test(await np.locator('.hr').first().innerText()));
    ok('#3410 health: the week budget row with its bar ("62%", "בקצב")', /תקציב שבועי/.test(ht) && /62%/.test(ht) && /בקצב/.test(ht) && (await np.locator('#wkbar').getAttribute('aria-valuenow')) === '62');
    ok('#5061 health: the budget row opens the same provider rows as the work screen (same words, same numbers); closed until tapped', (await np.locator('#provb').count()) === 1 && (await np.locator('#provb[open]').count()) === 0 && (await np.locator('#provb .pvr').count()) === 2 && /Claude[\s\S]*28%/.test(await np.locator('#provb').textContent()) && /שבוע לא ידוע/.test(await np.locator('#provb').textContent()));
    ok('#3410 health: "לא בשבילך": the folded agent alarms, one row with their number and "הסוכנים מטפלים"', /לא בשבילך[\s\S]*4 התראות של סוכנים/.test(ht) && /הסוכנים מטפלים/.test(ht) && (await np.locator('#agal').count()) === 1);
    ok('#3410 health: the owner-facing updates and the weekly report row are on the same screen; no tab bar; all Hebrew; no raw English; fits the width', /עדכונים[\s\S]*הודעה שלא שאלה/.test(ht) && (await np.locator('#wkr summary').count()) === 1 && /הדוח השבועי/.test(ht)
      && (await np.locator('nav').count()) === 0 && noEn(ht.replace(/API/g, '')) && !/lanes|governor|Dot|sync/.test(ht) && await fits() && (await np.locator('#app > button.back').count()) === 1, ht);
    await snapN('health');
    await pushNow({ ...nowRow, tiles: FULL, health: HL.map(r => ({ ...r, state: 'ok' })), agent_alarms: 0 }); freshAt(); await reopen(); await screen(np, 'health'); ht = await vis();
    ok('#3410 health: all five fine = "הכול תקין", no agent-alarm row (nothing to fold)', (await np.locator('#h').innerText()) === 'הכול תקין' && (await np.locator('#agal').count()) === 0);
    await pushNow({ ...nowRow, tiles: FULL, health: HL.map(r => ({ ...r, state: r.key === 'usage' ? 'unknown' : 'ok' })), agent_alarms: 1 }); freshAt(); await reopen(); await screen(np, 'health');
    ok('#3410 health: no failing check but one with no data is not "all fine"; one agent alarm reads "התראה אחת של סוכנים"', (await np.locator('#h').innerText()) === 'אין בעיות, בדיקה אחת בלי נתון' && /התראה אחת של סוכנים/.test(await vis()));
    { const { health, ...noH } = nowRow; await pushNow({ ...noH, tiles: FULL }); freshAt(); await reopen(); await screen(np, 'health');
      ok('#3410 health: a push without the check rows says "אין נתוני בדיקות", no invented green', /אין נתוני בדיקות/.test(await vis()) && (await np.locator('.hr').count()) === 0 && (await np.locator('#h').innerText()) === 'אין נתונים'); }
    await pushNow({ ...nowRow, tiles: FULL }); freshAt(); await reopen();
    // ---- done today (the journal's merge events of today, plain titles, with the time and live or not)
    { const { execFileSync } = require('child_process');
      const FXM = JSON.parse(execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(nowS), 'kinds', 'merges'], { encoding: 'utf8' }));
      await jput(FXM);
      D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4);
      await pushNow({ ...nowRow, tiles: FULL, deploy: { at: nowS - 3600, ok: true } }); freshAt(); await reopen();      // the last deploy was an hour ago: the newest merge (minutes ago) is not live yet, the ones from 2+ hours ago are
      await screen(np, 'today'); await np.waitForSelector('.mrow');
      const tt = await vis(), mr = await np.$$eval('.mrow', e => e.map(x => x.querySelector('summary').innerText.replace(/\s+/g, ' ').trim()));
      ok('#3410 today: the headline "9 משימות הסתיימו היום" (the tile), yesterday\'s count, the merged tasks as plain titles newest first with the time and "באוויר" or not, 7 rows then "עוד 2"', (await np.locator('#h').innerText()) === '9 משימות הסתיימו היום' && /אתמול: 11/.test(tt) && mr.length === 7 && /Pack task seventy seven/.test(mr[0]) && /Merge task 91/.test(mr[1]) && /Merge task 96/.test(mr[6]) && mr.every(r => /\d\d:\d\d/.test(r) && /באוויר/.test(r)) && /עוד לא באוויר/.test(mr[0]) && !/עוד לא באוויר/.test(mr[1]) && /עוד 2/.test(tt) && !/#\d/.test(tt) && noEn(tt.replace(/Merge task \d+|Pack task seventy seven/g, '')), mr.join(' | ') + ' // ' + tt);
      ok('#5124 today: each row is the title, and under it the time and live or not', await np.$$eval('.mrow summary', e => e.length > 0 && e.every(x => { const a = x.querySelector('.tx').getBoundingClientRect(), b = x.querySelector('.sm').getBoundingClientRect(); return b.top >= a.bottom - 1; })));
      await np.click('#tmore');
      ok('#3410 today: "עוד 2" shows all 9 and goes away; the details of a row hold its number', (await np.locator('.mrow').count()) === 9 && (await np.locator('#tmore').count()) === 0 && (await np.locator('.mrow summary').last().click(), /#98\b/.test(await np.locator('.mrow').last().innerText())));
      await snapN('today');
      // #3842.8 the headline is GitHub's count and the rows are the journal's: when they differ the page says so
      const doneN = async v => { await pushNow({ ...nowRow, tiles: FULL.map(t => t.key === 'done_today' ? { ...t, value: v } : t), deploy: { at: nowS - 3600, ok: true } }); freshAt(); await reopen(); await screen(np, 'today'); await np.waitForSelector('.mrow'); return (await np.locator('#app').innerText()); };
      ok('#3842 today: the count and the rows agree = no note', (await doneN(9), (await np.locator('#tdiff').count()) === 0));
      ok('#3842 today: 12 done, 9 in the journal = the note says 3 are not shown here (a row is one task, the headline counts PRs; long days are cut)', /ועוד 3 שלא מופיעים כאן/.test(await doneN(12)));
      ok('#3842 today: 5 done, 9 in the journal = the note says the journal holds more', /ביומן רשומות 9, יותר מהמספר שלמעלה/.test(await doneN(5)));
      // one task merged once: a second merge event of the same task is not a second row
      { const m1 = FXM.__diary.find(e => e.e === 'work_merged' || e.e === 'pr_merged');
        await jput({ ...FXM, __diary: [...FXM.__diary, { ...m1, id: m1.id + '-twin', c: 'twin', e: m1.e === 'work_merged' ? 'pr_merged' : 'work_merged' }] });
        D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4);
        await doneN(9); await np.click('#tmore');
        ok('#3842 today: two merge events of one task are one row', (await np.locator('.mrow').count()) === 9 && (await np.locator('#tdiff').count()) === 0, String(await np.locator('.mrow').count())); }
      await jput(FXM); D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4);
      await pushNow({ ...nowRow, tiles: FULL, deploy: { at: nowS - 3600, ok: true } }); freshAt(); await reopen(); await screen(np, 'today'); await np.waitForSelector('.mrow');
      D1.db.prepare("DELETE FROM console_state WHERE project='journal'").run(); await reopen(); await screen(np, 'today'); await np.waitForFunction(() => /הסתיימו היום/.test(document.querySelector('#h').innerText) && !document.querySelector('.mrow'));   // #4470: wait for the redrawn state, then read
      ok('#3410 today: without the journal the headline stays (the tile) and the list says "אין נתונים", never an empty "nothing merged"', (await np.locator('#h').innerText()) === '9 משימות הסתיימו היום' && /אין נתונים/.test(await vis()) && (await np.locator('.mrow').count()) === 0); }
    await pushNow({ ...nowRow, tiles: FULL.map(t => t.key === 'done_today' ? { ...t, value: 0, why: 'אתמול 11; מיזוג אחרון לא רשום; לא ידוע אם זה באוויר' } : t) }); freshAt(); await reopen(); await screen(np, 'today');
    ok('#3410 today: nothing merged yet = "עוד לא הסתיימה אף משימה היום", yesterday\'s count still there', (await np.locator('#h').innerText()) === 'עוד לא הסתיימה אף משימה היום' && /אתמול: 11/.test(await vis()));
    await pushNow({ ...nowRow, tiles: FULL }); freshAt(); await reopen();
    ok('#3410 the work screens fit the width', await fits());
    // ---- #3735 the Projects screen: everything the PC panel shows that the other screens do not (per project rows, open PRs, usage, API credit, the owner's topics), from the SAME pushed snapshot; made-up numbers only
    { const BPP = { alpha: { working: 1, can_start: 4, waits_for_you: 2, blocked: 3, parked: 1, prs: 5, done_today: 5, needs_you: 3 }, beta: { working: 1, can_start: 3, waits_for_you: 1, blocked: 0, parked: 1, prs: 4, done_today: 4, needs_you: 2 } };
      const PRS = Array.from({ length: 9 }, (_, k) => ({ n: 300 + k, t: 'בקשה ' + (k + 1), w: ['טיוטה', 'חסום', 'התנגשות', 'CI אדום', 'מחכה לך', 'CI רץ', 'מתמזג', 'בבדיקה', 'בבדיקה'][k], project: k < 5 ? 'alpha' : 'beta' }));
      const USG = { five_h: 41, week: 63, five_h_reset: '14:30', week_reset: 'Mon 09:00', age_min: 3 };
      const CRD = { status: 'behind', left: 123, per_day: 4.5, need_per_day: 6.25, days: 20, ends: '2027-01-04', unused: null, runs_out_days: 12.5 };
      const TPC = [{ title: 'נושא א', status: 'הכול בסדר', tone: 'plain', stale: false, needs_owner: false }, { title: 'נושא ב', status: 'מחכה לך', tone: 'need', stale: false, needs_owner: true }, { title: 'נושא ג', status: 'ישן', tone: 'unknown', stale: true, needs_owner: false }];
      const PJS = { ...nowRow, tiles: FULL, projects: ['alpha', 'beta'], by_project: BPP, prs: PRS, open_prs: 9, usage: USG, credit: CRD, topics: TPC };
      await pushNow(PJS); freshAt(); await reopen(); await screen(np, '');
      ok('#3735 the home has ONE link to the Projects screen (the strip is still alone)', (await np.locator('.golink[data-go=projects]').count()) === 1 && (await np.locator('button.strip').count()) === 1);
      await np.locator('.golink[data-go=projects]').click(); await np.waitForSelector('#app[data-screen="projects"]');
      let pt = await vis();
      const rowsOf = sel => np.$$eval(sel, e => e.map(x => x.innerText.replace(/\s+/g, ' ').trim()));
      ok('#3735 the headline is "פרויקטים", one back button, no tab bar, Hebrew only, right to left, fits the width', (await np.locator('#h').innerText()) === 'פרויקטים' && (await np.locator('#app > button.back').count()) === 1 && (await np.locator('nav').count()) === 0 && noEn(pt.replace(/alpha|beta|API/g, '')) && await np.evaluate(() => document.documentElement.dir === 'rtl') && await fits(), pt);      // the project names are the registry's (Latin, in <bdi>); API is the panel's own word for the credit
      const pr = await rowsOf('.pjrow');
      ok('#3735 one row per project: its open tasks (the five parts added), its open PRs, and "תקוע" when something is blocked, "לא תקוע" when not', pr.length === 2 && /alpha/.test(pr[0]) && /11 משימות/.test(pr[0]) && /5 בקשות/.test(pr[0]) && /תקוע/.test(pr[0]) && !/לא תקוע/.test(pr[0])
        && /beta/.test(pr[1]) && /6 משימות/.test(pr[1]) && /4 בקשות/.test(pr[1]) && /לא תקוע/.test(pr[1]), JSON.stringify(pr));
      const prr = await rowsOf('.prrow');
      ok('#3735 the open PRs: 7 rows then "עוד 2", each with its plain title and its one-word why (the panel\'s words), no number in the sentence', prr.length === 7 && /בקשה 1\b.*טיוטה/.test(prr[0]) && /בקשה 4\b.*CI אדום/.test(prr[3]) && (await np.locator('#prmore').innerText()).trim() === 'עוד 2' && !/#\d/.test(await np.locator('.prrow').first().innerText().then(t => t.split('\n')[0])), JSON.stringify(prr));
      await np.locator('.prrow summary').first().click();
      ok('#3735 the details of a PR row hold its number', /#300\b/.test(await np.locator('.prrow').first().innerText()));
      await np.click('#prmore');
      ok('#3735 "עוד 2" shows all 9 PRs and goes away', (await np.locator('.prrow').count()) === 9 && (await np.locator('#prmore').count()) === 0);
      const ut = await np.locator('#usage').innerText();
      ok('#3735 usage: 5 hours 41% with its reset time, the week 63% with its reset day in Hebrew, and how old the reading is', /41%/.test(ut) && /14:30/.test(ut) && /63%/.test(ut) && /שני 09:00/.test(ut) && !/Mon/.test(ut) && /3 דק׳/.test(ut) && (await np.locator('#usage [role=progressbar]').count()) === 2
        && (await np.locator('#usage [role=progressbar]').first().getAttribute('aria-valuenow')) === '41', ut);
      const ct = await np.locator('#credit').innerText();
      ok('#3735 credit: the pace line with what is left, the spend of the last 24 hours, what is needed per day and the pace word, and the second line (when it runs out)', /123 דולר/.test(ct) && /4\.50 דולר/.test(ct) && /6\.25 דולר/.test(ct) && /בפיגור/.test(ct) && /ייגמר בעוד כ-12\.5 ימים/.test(ct), ct);
      const tp = await rowsOf('.tprow');
      ok('#3735 the owner\'s topics: one row each with its status, "דורש אותך" on the one that needs him, "ישן" on the stale one', tp.length === 3 && /נושא א.*הכול בסדר/.test(tp[0]) && /דורש אותך/.test(tp[1]) && /ישן/.test(tp[2]) && !/דורש אותך/.test(tp[0]), JSON.stringify(tp));
      const ages = await np.$$eval('#app .age', e => e.map(x => x.innerText.trim()));
      ok('#3735 every section says how old its data is ("נתונים מ-HH:MM")', ages.length === 5 && ages.every(a => /נתונים/.test(a)) && ages.some(a => /3 דק׳/.test(a)), JSON.stringify(ages));
      ok('#3735 no money amount outside the credit section and no key anywhere on the page', !/\$\d|דולר/.test(pt.replace(ct, '')) && !/sk-ant|Bearer|api[_-]?key/i.test(await np.content()));
      await snapN('projects');
      // GitHub is amber only past the 20 minutes the board itself accepts (board.py LOOP_STALE_S)
      for (const [min, old] of [[15, false], [25, true]]) { await pushNow({ ...PJS, gh_at: Math.floor((Date.now() - skew) / 1000) - min * 60 }); freshAt(); await reopen(); await screen(np, 'projects');
        ok('#3942 projects: a GitHub read ' + min + ' min old is ' + (old ? '' : 'not ') + 'marked old', /ישן/.test(await np.locator('#pjs .age').innerText()) === old && (await np.locator('#pjs .age.old').count()) === (old ? 1 : 0), await np.locator('#pjs .age').innerText()); }
      // #3942.1 the projects and PR parts say when GitHub was read, not when the page was pushed
      await pushNow({ ...PJS, gh_at: nowS - 7200 }); freshAt(); await reopen(); await screen(np, 'projects');
      for (const id of ['pjs', 'prs']) { const a = await np.locator('#' + id + ' .age').innerText();
        ok('#3942 #' + id + ': the age is the GitHub read (2 hours ago), marked old', a.includes(await np.evaluate(t => hm(t), (nowS - 7200) * 1000)) && /ישן/.test(a) && (await np.locator('#' + id + ' .age.old').count()) === 1, a); }
      await pushNow(PJS); freshAt(); await reopen(); await screen(np, 'projects');
      ok('#3942 no GitHub read time in the push: the two parts say the age is unknown, never the push time', /גיל לא ידוע/.test(await np.locator('#pjs .age').innerText()) && /גיל לא ידוע/.test(await np.locator('#prs .age').innerText()));
      // the usage reading older than 10 minutes is amber and says it is old
      await pushNow({ ...PJS, usage: { ...USG, age_min: 25 } }); freshAt(); await reopen(); await screen(np, 'projects');
      ok('#3735 usage: a reading older than 10 minutes says "ישן" in the amber class', /ישן/.test(await np.locator('#usage').innerText()) && (await np.locator('#usage .old').count()) >= 1);
      // a tap on a project row makes it the chosen project (address ?p=alpha) and the screen shows only it
      await np.locator('.pjrow').first().click(); await np.waitForSelector('#pj button[data-p=alpha][aria-pressed=true]');
      ok('#3735 a tap on a project row chooses it (?p=alpha): one project row, only its PRs, and a note that usage and credit are shared', (await np.evaluate(() => location.search)) === '?p=alpha' && (await np.locator('.pjrow').count()) === 1 && (await np.locator('.prrow').count()) === 5 && (await np.locator('#pshared').count()) === 1 && (await np.locator('#usage').count()) === 1);
      await np.locator('#pj button[data-p=""]').click();
      // no data: every part says "אין נתונים", never a 0 or an empty list that reads as nothing open
      { const { prs, open_prs, usage, credit, topics, projects, by_project, ...bare } = PJS; await pushNow({ ...bare, tiles: FULL }); freshAt(); await reopen(); await screen(np, 'projects'); const nt = await vis();
        ok('#3735 an older push with none of these parts: each part says "אין נתונים" (no rows, no zeros, no invented green)', (await np.locator('.pjrow,.prrow,.tprow').count()) === 0 && (nt.match(/אין נתונים/g) || []).length >= 4 && (await np.locator('#usage [role=progressbar]').count()) === 0, nt); }
      // no open PR is a fact, not unknown
      await pushNow({ ...PJS, prs: [], open_prs: 0 }); freshAt(); await reopen(); await screen(np, 'projects');
      ok('#3735 no open PR says "אין בקשות פתוחות"', /אין בקשות פתוחות/.test(await np.locator('#app').innerText()) && (await np.locator('.prrow').count()) === 0);
      // more PRs than the push carries: the rest is counted, not hidden
      await pushNow({ ...PJS, open_prs: 12 }); freshAt(); await reopen(); await screen(np, 'projects'); await np.click('#prmore');
      ok('#3735 more open PRs than rows: "ועוד 3 שלא מוצגות"', /ועוד 3 שלא מוצגות/.test(await np.locator('#app').innerText()));
      D1.db.prepare("UPDATE console_state SET at=? WHERE project='now'").run(Date.now() - skew - 45 * 6e4); await reopen(); await screen(np, 'projects');
      ok('#3735 data older than 30 min says "ישן: אולי המחשב כבוי"', /ישן: אולי המחשב כבוי/.test(await vis()));
      await pushNow({ ...nowRow, tiles: FULL }); freshAt(); await reopen(); }
    await screen(np, ''); await np.click('button.strip'); await np.waitForSelector('#app[data-screen=journal]');
    ok('#3403 the strip opens the journal', (await np.locator('#h').innerText()) === 'יומן');
    // 8. the strip: the same 24 h samples as the PC panel's strip (#4081: ONE source, the journal's 15-minute buckets); no journal = unknown, never "none"
    { const { execFileSync } = require('child_process');
      const FX = JSON.parse(execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(nowS), 'tl', 'panel'], { encoding: 'utf8' }));
      const hist = FX._panel_history; delete FX._panel_history;
      // #3954: the panel's strip is now 24 hour boxes; the sameness is checked on the shared samples themselves (quarter hours with a worker of 96)
      const m = ['', String(hist.filter(p => p.running > 0).length), String(hist.length)];
      await jput(FX);
      await np.evaluate(() => { location.hash = 'card3403'; }); await reopen(); await np.waitForSelector('.q[data-k="card3403"]');      // the console is loaded on a card link: no journal read yet
      await Promise.all([np.waitForResponse(r => /api\/console\/journal/.test(r.url()), { timeout: 3000 }), screen(np, '')]); await np.waitForSelector('.bars', { timeout: 3000 });      // the route itself reads the journal: not the 30 s refresh
      const head = async () => (await np.locator('.strip .hd b').innerText()).replace(/\s+/g, ' ');
      ok('#4081 #4094 the console strip and the panel strip read the same samples and show the same numbers, and the header names the unit (N מתוך M רבעי שעה, not "of 96" alone)', +m[1] > 0 && +m[2] === 96 && await head() === m[1] + ' מתוך ' + m[2] + ' רבעי שעה', m.join('/') + ' vs ' + await head());
      ok('#3403 the strip has its bars right after a card link and a tap on the home (no wait for the 30 s refresh), in 24 hourly bars', (await np.locator('.bars b').count()) === 24);
      D1.db.prepare("DELETE FROM console_state WHERE project='journal'").run(); await reopen();
      ok('#3403 no journal: the strip says "אין נתונים" (unknown), no bars, no count', /אין נתונים/.test(await np.locator('button.strip').innerText()) && (await np.locator('.bars').count()) === 0); }
    // 9. control (pace, stop, undo) sits behind the gear; its logic is unchanged
    await screen(np, ''); await np.click('#gear'); await np.waitForSelector('#app[data-screen=ctl]');
    const sentN = async n => { for (let i = 0; i < 50 && cq().length < n; i++) await np.waitForTimeout(100); await np.waitForTimeout(400); };
    const cq = () => D1.db.prepare('SELECT cmd,arg,confirm,status FROM console_cmds ORDER BY id').all();
    ok('#3403 the gear opens the control screen (address #/ctl); the home has no pace / stop / undo button of its own', (await np.evaluate(() => location.hash)) === '#/ctl' && (await np.locator('#h').innerText()) === 'בקרה');
    ok('#880 שליטה: the current mode is marked; stop (not continue) is offered while running; the state line is Hebrew', (await np.locator('.mode.on').innerText()) === 'מהיר' && await np.locator('[data-c=freeze]').isVisible() && (await np.locator('[data-c=unfreeze]').count()) === 0 && /▶ רץ · עד 21:00/.test(await np.locator('#app').innerText()) && !/FAST|lanes|Dot sync/.test(await np.locator('#app').innerText()));
    ok('#880 no release button anywhere', !/release|שחרור|פרסום גרסה/i.test(await np.content()));
    await snapN('control');
    await np.click('[data-c=mode][data-a=save]'); await sentN(1);
    ok('#880 a mode tap queues ONE command with the answer key', JSON.stringify(cq()) === JSON.stringify([{ cmd: 'mode', arg: 'save', confirm: 0, status: 'queued' }]), JSON.stringify(cq()));
    await np.click('[data-c=freeze]'); await sentN(2);
    ok('#880 stop queues freeze', cq().map(c => c.cmd).join() === 'mode,freeze');
    ok('#880 the page shows the command as waiting for the PC', /מחכה למחשב/.test(await np.locator('#cm').innerText()));
    await np.click('#undo');
    ok('#880 undo: ONE tap only asks again (nothing is queued)', /בטוח/.test(await np.locator('#undo').innerText()) && cq().length === 2 && await np.locator('#undono').isVisible());
    await snapN('undo-confirm');
    await np.click('#undono');
    ok('#880 undo: "לא" takes it back to the first state, nothing queued', !/בטוח/.test(await np.locator('#undo').innerText()) && cq().length === 2);
    await np.click('#undo'); await np.click('#undo'); await sentN(3);
    ok('#880 undo: the SECOND tap queues undo with confirm', JSON.stringify(cq()[2]) === JSON.stringify({ cmd: 'undo', arg: null, confirm: 1, status: 'queued' }) && cq().length === 3, JSON.stringify(cq()));
    ok('#880 after the second tap the button is back to the first state', !/בטוח/.test(await np.locator('#undo').innerText()));
    // continue shows while frozen
    await pushNow({ ...nowRow, tiles: FULL, frozen: true }); freshAt(); await reopen(); await screen(np, 'ctl');
    ok('#880 frozen: continue is offered, stop is not; the control screen says it is paused', await np.locator('[data-c=unfreeze]').isVisible() && (await np.locator('[data-c=freeze]').count()) === 0 && /מושהה/.test(await np.locator('#app').innerText()));
    await np.click('[data-c=unfreeze]');
    await sentN(4);
    ok('#880 the tap goes out at once with the session: no key field, the command is queued once', (await np.locator('input').count()) === 0 && cq().length === 4 && cq()[3].cmd === 'unfreeze');
    D1.db.prepare("UPDATE console_state SET at=? WHERE project='now'").run(Date.now() - skew - 45 * 60000); await reopen(); await screen(np, 'ctl');
    ok('#880 control: data older than 30 min says "ישן: אולי המחשב כבוי"', /ישן: אולי המחשב כבוי/.test(await np.locator('#app').innerText()));
    D1.db.prepare("UPDATE console_cmds SET status='failed',result='too old, nothing done' WHERE id=(SELECT MAX(id) FROM console_cmds)").run(); await reopen(); await screen(np, 'ctl');
    ok('#880 a command the PC did not carry out says "לא בוצעה" (never בוצעה)', /לא בוצעה/.test(await np.locator('#cm').innerText()), await np.locator('#cm').innerText());
    // ---- #3734 the console split by project: ONE switcher row on every screen, the choice in the address, every tile / list / the diary / the timeline follow it
    { const { walkScreens, walkLine } = require('../../../oren2/tests/walk');      // game-tree-ok: run.sh exits 0 before any suite when the game tree is absent (the #745 walk helper)
      D1.db.exec('DELETE FROM questions; DELETE FROM todos; DELETE FROM notices;');
      for (const [k, pr] of [['pa1', 'alpha'], ['pa2', 'alpha'], ['pb1', 'beta']]) await push(k, { project: pr, issue: null });
      await fetch(BASE + '/api/console/notice', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ repo: 'test-owner/test-repo', project: 'alpha', text_he: 'עדכון של אלפא' }) });
      await fetch(BASE + '/api/console/notice', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ repo: 'test-owner/test-repo', project: 'beta', text_he: 'עדכון של בטא' }) });
      await push('pa0', { project: 'alpha', issue: null }); await apiAnswer('pa0', 'כן', 'console');      // one answered card of alpha
      // #3734 rows with NO registry project (an old answered card and a notice of the console's own name, a journal event added by hand) sit under the default project (alpha, the first), never under none
      await push('pold', { project: 'legacy-console', issue: null }); await apiAnswer('pold', 'כן', 'console');
      await fetch(BASE + '/api/console/notice', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ repo: 'test-owner/test-repo', project: 'legacy-console', text_he: 'עדכון בלי פרויקט' }) });
      const BP = { alpha: { working: 1, can_start: 4, waits_for_you: 2, blocked: 3, parked: 1, prs: 1, done_today: 5, needs_you: 3 }, beta: { working: 1, can_start: 3, waits_for_you: 1, blocked: 2, parked: 1, prs: 0, done_today: 4, needs_you: 2 },
                   gamma: { working: 0, can_start: 0, waits_for_you: 0, blocked: 0, parked: 0, prs: 0, done_today: 0, needs_you: 0 } };      // needs_you = the inspector's open cards per project (5 in all), NOT the 3 cards the console holds
      const PJ = ['alpha', 'beta', 'gamma'], pOf = i => i % 2 ? 'beta' : 'alpha';
      const mkP = (st, from, n, pre, p, w, pr) => Array.from({ length: n }, (_, k) => ({ n: from + k, t: pre + ' ' + (k + 1), s: st, p, w, project: pr }));
      const PNOW = { ...nowRow, tiles: FULL.map(t => t.key === 'needs_you' ? { ...t, value: 5, why: '5 פתוחים' } : t), projects: PJ, by_project: BP,
        running: [{ n: 7, t: 'עובד של אלפא', step: 'בבנייה', min: 3, project: 'alpha', who: { p: 'codex', m: 'local', d: 'sol', e: 'low' } }, { n: 12, t: 'עובד של בטא', step: 'בבדיקה', min: 4, project: 'beta' }],
        providers: [{ name: 'claude', mode: 'online', week: 28, state: 'working' }, { name: 'codex', mode: 'local', week: null, state: 'blocked' }],
        blocked: Array.from({ length: 5 }, (_, k) => ({ n: 50 + k, t: 'תקועה ' + (k + 1), w: 'מחכה ל-#9 משימה אחרת', project: k < 3 ? 'alpha' : 'beta' })),
        tasks: [...mkP('needs_you', 30, 2, 'שלך אלפא', '-', 'מחכה להחלטה שלך', 'alpha'), ...mkP('needs_you', 32, 1, 'שלך בטא', '-', 'מחכה להחלטה שלך', 'beta'), ...mkP('ready', 20, 4, 'מוכנה אלפא', 'P2', 'מוכנה, מחכה לנתיב פנוי', 'alpha'),
          ...mkP('ready', 24, 3, 'מוכנה בטא', 'P2', 'מוכנה, מחכה לנתיב פנוי', 'beta'), ...mkP('waiting', 40, 1, 'ממתינה אלפא', 'P3', 'נדחתה בכוונה (later)', 'alpha'), ...mkP('waiting', 41, 1, 'ממתינה בטא', 'P3', 'נדחתה בכוונה (later)', 'beta')],
        work: { total: 19, parts: { working: { n: 2, reasons: [] }, can_start: { n: 7, reasons: [] }, waits_for_you: { n: 3, reasons: [] }, blocked: { n: 5, reasons: [] }, parked: { n: 2, reasons: [] } } },
        prs: [{ n: 201, t: 'בקשה של אלפא', w: 'CI אדום', project: 'alpha' }], open_prs: 1, usage: { five_h: 41, week: 63, five_h_reset: '14:30', week_reset: 'Mon 09:00', age_min: 2 },      // #3735 the Projects screen: alpha has the one open PR (BP.alpha.prs = 1)
        credit: { status: 'ahead', left: 90, per_day: 2, need_per_day: 3, days: 30, ends: '2027-01-04', unused: 30, runs_out_days: null }, topics: [{ title: 'נושא א', status: 'הכול בסדר', tone: 'plain', stale: false, needs_owner: false }],
        health: [{ key: 'main_tests', label: 'בדיקות הענף הראשי', state: 'ok', text: 'הבדיקות עוברות', since_local: '09:00', project: '' }, { key: 'deploy', label: 'הפריסה האחרונה', state: 'ok', text: 'הפריסה הצליחה', since_local: '09:00', project: '' },
          { key: 'game_site', label: 'אתר המשחק', state: 'failing', text: 'האתר לא תואם', since_local: '10:00', project: 'beta' }] };
      await pushNow(PNOW);
      // the journal: its events carry the project (p); alpha merged twice today, beta once
      const FXP = JSON.parse(require('child_process').execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(nowS), 'kinds'], { encoding: 'utf8' }));
      const evP = (i, dt, e, p, v = 'info', d) => ({ t: nowS - dt, s: 'runner', v, e, c: 'task-' + (100 + i), k: 100 + i, p, ...(d ? { d } : {}) });
      FXP.__diary = [evP(1, 600, 'worker_up', 'alpha'), evP(2, 700, 'worker_up', 'beta'), evP(3, 300, 'work_merged', 'alpha'), evP(4, 1300, 'work_merged', 'alpha'), evP(5, 2500, 'work_merged', 'beta'), evP(6, 900, 'test_result', 'beta', 'warn', 'result=fail'), evP(7, 1500, 'worker_up', undefined)].map((e, i) => ({ ...e, id: 'fxp' + i }));      // the last one has no project
      FXP.store = { ...FXP.store, n: FXP.__diary.length }; FXP.forecast.items.forEach((x, i) => { x.j = pOf(i); });
      await jput(FXP);
      D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - 6e4); freshAt();
      const goP = async (id, pj) => { await np.goto(BASE + '/console' + (pj ? '?p=' + pj : '') + (id === 'home' ? '' : '#/' + id)); await np.waitForSelector('#app[data-screen="' + id + '"]'); await np.waitForSelector('#pj button'); if (['today', 'journal'].includes(id)) await np.waitForFunction(() => !/טוען/.test(document.querySelector('#app').innerText)); await np.waitForTimeout(120); };
      const nums = () => np.$$eval('.tile', e => Object.fromEntries(e.map(x => [x.dataset.k, x.querySelector('.num').innerText.trim()])));
      // the switcher row: the same on every screen, one row, 'הכול' first
      const SC = ['home', 'open', 'done', 'work', 'today', 'health', 'journal', 'ctl', 'projects'], WHO = ['', ...PJ];
      const EXP = {      // what each project must show on each screen (the fixture above)
        open: { '': 'pa1,pa2,pb1', alpha: 'pa1,pa2', beta: 'pb1', gamma: '' }, done: { '': 2, alpha: 2, beta: 0, gamma: 0 }, today: { '': 3, alpha: 2, beta: 1, gamma: 0 }, health: { '': 3, alpha: 2, beta: 3, gamma: 2 },
        journal: { '': 7 + D1.db.prepare('SELECT COUNT(*) AS n FROM journal_adds').get().n, alpha: 4 + D1.db.prepare('SELECT COUNT(*) AS n FROM journal_adds').get().n, beta: 3, gamma: 0 }, projects: { '': '3|1', alpha: '1|1', beta: '1|0', gamma: '1|0' }, work: { '': '2|7|3|5|2', alpha: '1|4|2|3|1', beta: '1|3|1|2|1', gamma: '' } };
      const rule = async (id, pj) => {
        const lab = await np.$$eval('#pj button', e => e.map(x => x.innerText.trim() + ':' + x.getAttribute('aria-pressed')));
        const want = ['הכול', ...PJ].map(x => x + ':' + ((x === 'הכול' ? '' : x) === pj)).join();
        if ((await np.locator('#pj .seg').count()) !== 1 || lab.join() !== want) return 'the switcher row is wrong: ' + lab.join();
        if ((await np.evaluate(() => new URLSearchParams(location.search).get('p') || '')) !== pj) return 'the choice is not in the address';
        const t = await vis(), e = EXP[id] && EXP[id][pj];
        if (id === 'home') { const n = await nums(), b = BP[pj] || null;
          const want = pj ? { needs_you: String(b.needs_you), workers: String(b.working), can_start: String(b.can_start), done_today: String(b.done_today) } : { needs_you: '5', workers: '2/3', can_start: '7', done_today: '9' };
          for (const k in want) if (n[k] !== want[k]) return 'tile ' + k + ' says ' + n[k] + ', must be ' + want[k]; }
        if (id === 'open') { const k = (await np.$$eval('.q', x => x.map(y => y.dataset.k))).sort().join(); if (k !== e) return 'cards ' + k + ', must be ' + e; }
        if (id === 'done') { if ((await np.locator('.row .ans').count()) !== e) return (await np.locator('.row .ans').count()) + ' answered rows, must be ' + e; }
        if (id === 'today') { if ((await np.locator('.mrow').count()) !== e) return (await np.locator('.mrow').count()) + ' merges, must be ' + e + ' [' + t.slice(0, 160).replace(/\n/g, ' ') + ']'; }
        if (id === 'health') { if ((await np.locator('.hr').count()) !== e) return (await np.locator('.hr').count()) + ' check rows, must be ' + e; }
        if (id === 'journal') { const c = await np.locator('#jcount').innerText(); if (!c.startsWith(e + ' מתוך')) return 'the diary says "' + c + '", must start with ' + e; if (!(await np.locator('#tl').count())) return 'no timeline'; }
        if (id === 'work' && e !== '' && (await np.locator('#provs .pvr').count()) !== 2) return 'the work screen must show the two provider rows, it shows ' + (await np.locator('#provs .pvr').count());      // #5061 the providers are shared by every project
        if (id === 'health' && (await np.locator('#provb .pvr').count()) !== 2) return 'the budget row must hold the two provider rows, it holds ' + (await np.locator('#provb .pvr').count());
        if (id === 'work') { if (e === '') { if (!(await np.locator('#pempty').count())) return 'no empty line'; } else { const w = (await np.$$eval('.bar5 button', x => x.map(y => y.innerText.trim()))).join('|'); if (w !== e) return 'the five parts say ' + w + ', must be ' + e; } }
        if (id === 'projects') { const w = (await np.locator('.pjrow').count()) + '|' + (await np.locator('.prrow').count()); if (w !== e) return 'project rows | PR rows say ' + w + ', must be ' + e; if (!!pj !== (await np.locator('#pshared').count() === 1)) return 'the note that usage and credit are shared is missing or shown with no project'; if (!(await np.locator('#usage').count()) || !(await np.locator('#credit').count())) return 'usage or credit missing'; }
        if (id === 'ctl' && (!!pj !== (await np.locator('#pctl').count() === 1))) return 'the control screen must say that the commands are for every project';
        if (/[?&]p=/.test(await np.evaluate(() => location.hash))) return 'the choice is in the fragment';
        return true; };
      const pairs = SC.flatMap(id => WHO.map(pj => id + '@' + (pj || 'הכול')));
      const w = await walkScreens(pairs, async x => { const [id, pj] = x.split('@'); await goP(id, pj === 'הכול' ? '' : pj); }, async x => { const [id, pj] = x.split('@'); return rule(id, pj === 'הכול' ? '' : pj); });
      res.push(walkLine('#3734 the project switcher and the project filter hold on every screen (and for every project)', w));
      // "all" is the sum of the projects (home tiles of the four countable numbers), read from the real home of each choice
      { const all = {}, sum = { needs_you: 0, workers: 0, can_start: 0, done_today: 0 };
        await goP('home', ''); Object.assign(all, await nums());
        for (const pj of PJ) { await goP('home', pj); const n = await nums(); for (const k in sum) sum[k] += Number(n[k]); }
        ok('#3734 the numbers of "הכול" equal the sum of the projects: waiting for you (the inspector\'s 5 cards, while the console holds 3), workers, can start, done today', Number(all.needs_you) === sum.needs_you && sum.needs_you === 5 && parseInt(all.workers) === sum.workers && Number(all.can_start) === sum.can_start && Number(all.done_today) === sum.done_today, JSON.stringify([all, sum]));
        const bpw = PNOW.work.parts; ok('#3734 the work parts of "הכול" are the sum of the per-project parts too (blocked, parked, waits for you)', ['blocked', 'parked', 'waits_for_you'].every(k => bpw[k].n === PJ.reduce((a, pj) => a + BP[pj][k], 0))); }
      { const seen = {}; for (const pj of ['', 'alpha', 'beta']) { await goP('health', pj); seen[pj] = /עדכון בלי פרויקט/.test(await np.locator('#app').innerText()); }
        ok('#3734 a notice with no registry project sits under the default project (and under "הכול"), not under the other', seen[''] && seen.alpha && !seen.beta, JSON.stringify(seen)); }
      // a project with nothing open: the grey line "אין כלום פתוח" on the home, the cards and the work screen, never an empty screen
      for (const id of ['home', 'open', 'work']) { await goP(id, 'gamma');
        const g = await np.evaluate(() => { const e = document.querySelector('#pempty'); return e ? { t: e.innerText.trim(), c: getComputedStyle(e).color, m: getComputedStyle(document.querySelector('.sm:not(#pempty)') || e).color } : null; });
        ok('#3734 ' + id + ': a project with nothing open says "אין כלום פתוח" in grey (not an empty screen)', !!g && g.t === 'אין כלום פתוח' && g.c === (await np.evaluate(() => { const x = document.createElement('p'); x.className = 'sm'; document.body.appendChild(x); const c = getComputedStyle(x).color; x.remove(); return c; })), JSON.stringify(g)); }
      await goP('home', 'alpha'); await snapN('project-home');
ok('#3734 a project that has something open does not show the empty line', (await np.locator('#pempty').count()) === 0);
      // #3857 projEmpty: a project whose only open items are to-do steps (needs_you>0, every other count 0) is NOT empty; needs_you=0 with the rest 0 is
      { const only = { working: 0, can_start: 0, waits_for_you: 0, blocked: 0, parked: 0, prs: 0, done_today: 0 };
        await pushNow({ ...PNOW, by_project: { ...BP, gamma: { ...only, needs_you: 2 } } }); await goP('home', 'gamma');
        ok('#3857 projEmpty: a project with only to-do steps open (needs_you 2, the rest 0) does not show "אין כלום פתוח"', (await np.locator('#pempty').count()) === 0);
        await pushNow({ ...PNOW, by_project: { ...BP, gamma: { ...only, needs_you: 0, idle: 2 } } }); await goP('home', 'gamma');
        ok('#5260 projEmpty: a project whose waiting tasks were cut from the row list is not empty', (await np.locator('#pempty').count()) === 0);
        await pushNow({ ...PNOW, by_project: { ...BP, gamma: { ...only, needs_you: 0 } } }); await goP('home', 'gamma');
        ok('#3857 projEmpty: needs_you 0 and the rest 0 shows "אין כלום פתוח"', (await np.locator('#pempty').count()) === 1);
        await pushNow(PNOW); }
      // #3857 tlProj: buckets before store.routine_from read unknown (null merges), not 0; buckets from it on count (0 here); with no routine_from all count
      { const r = await np.evaluate(() => { const st = TLC['24'][2], built = st * 1000 + 1, first = 1000 - 4 + 1, mk = rf => tlProj({ day: [0, 0, 0, 0], week: [], events: [], pc_off: [], store: rf ? { routine_from: rf } : {} }, built).day.map(x => x[4]);
          return { cut: mk((first + 2) * st), none: mk(0) }; });
        ok('#3857 tlProj: buckets before routine_from are unknown (null), not 0 merges; the ones after it are 0', JSON.stringify(r.cut) === '[null,null,0,0]', JSON.stringify(r.cut));
        ok('#3857 tlProj: with no routine_from every bucket is counted (0)', JSON.stringify(r.none) === '[0,0,0,0]', JSON.stringify(r.none)); }
      // the choice lives in the address: a tap changes it, a reload keeps it, a tile opens its screen with the same choice, "הכול" removes it, and the old dropdown is gone
      await goP('home', ''); await np.locator('#pj button[data-p=beta]').click(); await np.waitForSelector('#pj button[data-p=beta][aria-pressed=true]');
      ok('#3734 a tap on a project puts it in the address (?p=beta) and reloading keeps it', (await np.evaluate(() => location.search)) === '?p=beta' && (await (async () => { await np.reload(); await np.waitForSelector('#pj button[data-p=beta][aria-pressed=true]'); return true; })()));
      await np.locator('.tile[data-k=workers] .go').click(); await np.waitForSelector('#app[data-screen="work"]');
      ok('#3734 a tile opens its screen with the same project (still ?p=beta), the work screen shows only that project', (await np.evaluate(() => location.search)) === '?p=beta' && /עובד של בטא/.test(await vis()) && !/עובד של אלפא/.test(await vis()));
      await np.locator('button.back').click(); await np.waitForSelector('#app[data-screen="home"]');
      ok('#3734 back from a screen keeps the project', (await np.evaluate(() => location.search)) === '?p=beta' && (await np.locator('#pj button[data-p=beta][aria-pressed=true]').count()) === 1);
      await np.locator('#pj button[data-p=""]').click(); await np.waitForSelector('#pj button[data-p=""][aria-pressed=true]');
      ok('#3734 "הכול" takes the project out of the address; there is no project dropdown any more', (await np.evaluate(() => location.search)) === '' && (await np.locator('select#pf').count()) === 0);
      // #3885 an ESTIMATED worker count (the lane line is stale, #3591) stays an estimate under a project: the tile and the work screen keep the mark and say it
      { const NOTE = 'ספירה לפי הנתיבים והמנעולים: שורת הנתיבים לא התעדכנה';
        await pushNow({ ...PNOW, tiles: PNOW.tiles.map(t => t.key === 'workers' ? { ...t, value: '≈2 מתוך 3', why: '2 עובדים (' + NOTE + '), 3 מותרים (בלם הקצב היומי). אין עוד.' } : t) });
        await goP('home', 'beta');
        const tl = await np.locator('.tile[data-k=workers]').innerText(), wy = await np.locator('.tile[data-k=workers] button.why').getAttribute('data-why');
        ok('#3885 a project\'s workers tile of an estimated count keeps the ≈ mark and its note in the "?"', /≈1/.test(tl) && wy.includes(NOTE) && !/≈1/.test(await np.locator('.tile[data-k=can_start]').innerText()), tl + ' | ' + wy);
        await goP('work', 'beta'); await np.waitForSelector('#wreason');
        ok('#3885 a project\'s work screen says the worker count is an estimate', (await np.locator('#west').count()) === 1 && (await np.locator('#west').innerText()).includes('ספירה לפי') && /≈1/.test(await np.locator('#h').innerText()), await np.locator('#h').innerText());
        await goP('work', ''); await np.waitForSelector('#wreason');
        ok('#3885 the estimate note is on the work screen of "all" too', (await np.locator('#west').count()) === 1);
        await pushNow({ ...PNOW });
        await goP('work', 'beta'); await np.waitForSelector('#wreason');
        ok('#3885 an exact count (no ≈) shows no estimate note', (await np.locator('#west').count()) === 0 && !/≈/.test(await vis())); }
      // the diary and the timeline: the merged band follows the project (its own events only); the worker bands are not split by project, so they say unknown, never the other project's numbers
      { const bandMerges = async pj => { await goP('journal', pj); return np.locator('#tl circle.mg').count(); };
        const bk = t => Math.floor((nowS - t) / 900), want = pj => new Set([['alpha', 300], ['alpha', 1300], ['beta', 2500]].filter(([p]) => !pj || p === pj).map(([, d]) => bk(d))).size;
        /* with no project the page draws the journal's own buckets (the fixture has no merge in them), with a project it counts that project's events */
        const a = await bandMerges('alpha'), b2 = await bandMerges('beta'), all2 = await bandMerges('');
        ok('#3734 the timeline follows the project: its merged band shows only that project\'s merges', a === want('alpha') && b2 === want('beta') && all2 === 0, JSON.stringify([a, b2, all2, want('alpha'), want('beta')]));
        await goP('journal', 'alpha'); await np.locator('#tl rect.hit').last().hover();      /* #3738 a tap opens the diary (the card leaves the screen): hover moves the card, as the other timeline checks do */
        ok('#3734 with a project chosen the timeline card says the worker numbers are unknown (they are not split by project)', /לא ידוע/.test(await np.locator('#tlcard').innerText()), await np.locator('#tlcard').innerText()); }
      ok('#3734 the sign-in screen has no switcher row', await (async () => { sessOff(); await np.goto(BASE + '/console'); await np.waitForSelector('#gin'); const n = await np.locator('#pj button').count(); await sessOn(ctx); return n === 0; })());
    }
    ok('#880 no page error', nerrs.length === 0, nerrs.join('|')); await np.close(); }
  // #3726: an open to-do step older than 7 days says "ישן" in the open list; a newer one does not
  { const ins = (key, ageMs) => D1.db.prepare("INSERT INTO todos(key,project,repo,issue,kind,title_he,steps_he,\"check\",status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)").run(key, 'game', 'test-owner/test-repo', null, 'step', 'צעד ' + key, '[]', '', 'open', Date.now() - skew - ageMs);
    ins('t3726old', 9 * 24 * H); ins('t3726new', 2 * 24 * H);
    const op = await ctx.newPage(); await op.goto(BASE + '/console#/open'); await op.waitForSelector('.q'); if (await op.locator('.more').count()) await op.click('.more');   // the list shows the first cards, the rest behind one button
    const card = t => op.locator('.q', { hasText: t });
    ok('#3726 an open step older than 7 days is marked old in the list', /ישן/.test(await card('צעד t3726old').innerText()));
    ok('#3726 a newer step is not marked old', !/ישן/.test(await card('צעד t3726new').innerText()));
    await op.close(); }
  // #4285 overlapping loads: each card once, the newest answer wins, a failed or hung load blocks nothing
  { const pt = key => fetch(BASE + '/api/console/todo', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ key, project: 'game', repo: 'test-owner/test-repo', issue: 895, kind: 'step', title_he: 'צעד חפיפה ' + key, steps_he: ['א'], check: '' }) });
    const fin = key => fetch(BASE + '/api/console/todo-done', { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify({ key, status: 'done', done_by: 'check' }) });
    const lp = await ctx.newPage(); await lp.goto(BASE + '/console#/open'); await lp.waitForSelector('.q');
    const cnt = (sel) => lp.locator(sel).count();
    const show = () => lp.evaluate(() => { showAll = true; recent['test-owner/test-repo|ov1b'] = recent['test-owner/test-repo|ov3'] = 1; draw(); });      // a result row shows what THIS page answered (recent), as after a tap
    // 1) two loads at once, the to-do answer slow: every card and result row once
    await pt('ov1'); await pt('ov1b'); await fin('ov1b');
    await lp.route('**/api/console/todos*', async r => { await new Promise(f => setTimeout(f, 400)); await r.continue(); });
    await lp.evaluate(() => Promise.all([load(), load()])); await show(); await lp.unroute('**/api/console/todos*');
    ok('#4285 two overlapping loads show each to-do card once', (await cnt('.q[data-k=ov1]')) === 1, String(await cnt('.q[data-k=ov1]')));
    ok('#4285 two overlapping loads show each result row once', (await cnt('.rc[data-k=ov1b]')) === 1, String(await cnt('.rc[data-k=ov1b]')));
    // 2) an older, slower load that ends last must not bring back an answered card
    await pt('ov2'); await lp.evaluate(() => load()); await show();
    let held = 0, release; const gate = new Promise(f => { release = f; });
    await lp.route('**/api/console/todos*', async r => { if (held++) return r.continue(); const resp = await r.fetch(); await gate; await r.fulfill({ response: resp }); });
    const old = lp.evaluate(() => load()); await lp.waitForTimeout(200);
    await fin('ov2'); await lp.evaluate(() => load()); await show();
    const goneNow = (await cnt('.q[data-k=ov2]')) === 0;
    release(); await old; await show(); await lp.unroute('**/api/console/todos*');
    ok('#4285 an older load that finishes last does not bring an answered card back', goneNow && (await cnt('.q[data-k=ov2]')) === 0, String(await cnt('.q[data-k=ov2]')));
    // 3) a load that hangs, then one that fails: later loads still update the screen
    await pt('ov3');
    await lp.route('**/api/console/questions*', () => new Promise(() => {}));
    lp.evaluate(() => { load(); }).catch(() => {}); await lp.waitForTimeout(100); await lp.unroute('**/api/console/questions*');
    await lp.evaluate(() => load()); await show();
    ok('#4285 a hung load does not stop a later load from showing new data', (await cnt('.q[data-k=ov3]')) === 1);
    await lp.route('**/api/console/questions*', r => r.abort()); await lp.evaluate(() => load()); await lp.unroute('**/api/console/questions*');
    await fin('ov3'); await lp.evaluate(() => load()); await show();
    ok('#4285 after a failed load the next load updates the screen', (await cnt('.q[data-k=ov3]')) === 0 && (await cnt('.rc[data-k=ov3]')) === 1);
    await lp.close(); }
  // #5123 the approved mockup (13 Dec): the needs-you screen, the home and the shared look
  { D1.db.exec("DELETE FROM questions; DELETE FROM question_why; DELETE FROM todos; DELETE FROM con_later; DELETE FROM con_waits; DELETE FROM console_state WHERE project IN ('now','journal')");
    const say = (path, o) => fetch(BASE + '/api/console/' + path, { method: 'POST', headers: { 'x-console-key': 'push-k' }, body: JSON.stringify(o) });
    const step = (key, o) => say('todo', { key, project: 'game', repo: 'test-owner/test-repo', issue: 895, kind: 'step', title_he: 'צעד ' + key, steps_he: ['א'], check: '', ...o });
    await push('d1', {}); await push('d2', {}); await push('d3', { gates: ['12'] });
    await step('s1', { steps_he: ['לפתוח את https://github.com/settings/emails', 'לסמן את התיבה'], why: { why: 'כי כן', why_you: 'רק החשבון שלך', keep: 'account-click', blocks: { n: 1, titles: ['השמירה הראשונה'] } } });
    await step('s2', { steps_he: ['להריץ: python3 tools/owner_run.py --cmd abc'] });
    for (const k of ['l1', 'l2', 'l3', 'l4']) await step(k);
    await say('waits', { waits: [{ repo: 'test-owner/test-repo', key: 'l1', on: 'המיזוג של משימה אחרת', when: 'עד מחר' }, { repo: 'test-owner/test-repo', key: 'l2', on: 'בניית גרסה', when: 'לא ידוע מתי: אין מי שמטפל' }] });
    D1.db.prepare('INSERT INTO con_later(repo,key,until) VALUES(?,?,?)').run('test-owner/test-repo', 'l3', 8.64e15); D1.db.prepare('INSERT INTO con_later(repo,key,until) VALUES(?,?,?)').run('test-owner/test-repo', 'l4', Math.max(Date.now(), Date.now() - skew) + 5 * H);      // later on both clocks: the server's and the page's (between 00:00 and 05:00 UTC the page is more than 5 h ahead)
    for (const k of ['d1', 'd2', 'd3']) set(k, 6e4); D1.db.prepare('UPDATE todos SET created_at=?').run(Date.now() - skew - 6e4);      // the page's clock
    const nowS = Math.floor((Date.now() - skew) / 1000), tl = (key, value, why) => ({ key, value, why, unknown: false, at: nowS - 10 });
    const NOW = { lanes: 'x', governor: 'x', mode: 'x', frozen: false, counts: {}, tiles: [tl('needs_you', 5, '5 פתוחים; הוותיק מחכה שעה'), tl('workers', '2 מתוך 3', '2 עובדים, 3 מותרים (קצב). יש מקום.'), tl('can_start', 7, '7 מוכנות; 5 חסומות'), tl('done_today', 9, 'אתמול 11; ב-14:02'), tl('health', 'תקין', 'הכול עובר'), tl('week', 62, 'בקצב (צפי 80% באיפוס)')] };
    const age = ms => D1.db.prepare("UPDATE console_state SET at=? WHERE project='now'").run(Date.now() - skew - ms);
    ok('#5123 the fixture is accepted', (await say('state', { project: 'now', repo: 'o/r', state: NOW })).status === 200); age(0);
    const FX5 = JSON.parse(require('child_process').execFileSync('python3', [path.join(__dirname, 'journal_fixture.py'), String(nowS), 'tl'], { encoding: 'utf8' })); await jput(FX5);
    const mp = await ctx.newPage(), me = []; mp.on('pageerror', e => me.push(e.message)); await mp.addInitScript(() => localStorage.removeItem('conMode'));
    await mp.goto(BASE + '/console#/open'); await mp.waitForSelector('.q');
    // the needs-you screen: the number = the rows under "להחליט" + "לעשות עכשיו"
    const grp = await mp.$$eval('.grp[data-g]', e => e.map(x => x.querySelector('h3').innerText + ' ' + x.querySelector('.n').innerText));
    ok('#5123 needs-you: the headline number = the rows of the two groups = their two counts; what waits is not in it', grp.join('|') === 'להחליט 3|לעשות עכשיו 2' && (await mp.locator('.q').count()) === 5 && (await mp.locator('#h').innerText()) === '5 דברים מחכים לך' && (await mp.title()) === '(5) מחכה לך', grp.join('|'));
    ok('#5123 needs-you: the order of the mockup: back, the switch, the groups, "אחר כך", "נענו לאחרונה"', await mp.$$eval('#app > *', e => e.map(x => x.matches('.back') ? 'back' : x.matches('.seg') ? 'seg' : x.matches('.grp') ? 'g' + x.dataset.g : x.matches('.q') ? '' : x.id === 'laterlist' ? 'later' : x.matches('.dn') ? 'done' : x.className).filter(Boolean).join()) === 'back,seg,g0,g1,later,done');
    ok('#5123 needs-you: "אחר כך" is folded, with its count and "לא נספר"', (await mp.locator('#laterlist').getAttribute('open')) === null && /אחר כך\s+4\s+לא נספר/.test(await mp.locator('#laterhead').innerText()));
    ok('#4443 the "אחר כך" header does not promise a return by itself: a card with no date returns only by "החזר"', !/לבד/.test(await mp.locator('#laterhead').innerText()));
    await mp.locator('#laterhead').click(); const lt = k => mp.locator('#laterlist [data-k=' + k + ']').innerText();
    ok('#5123 every item of "אחר כך" says what it waits for and when, or why no date is known', /מחכה ל: המיזוג של משימה אחרת · עד מחר/.test(await lt('l1')) && /מחכה ל: בניית גרסה · לא ידוע מתי: אין מי שמטפל/.test(await lt('l2')) && /דחית אותו · בלי תאריך/.test(await lt('l3')) && /דחית אותו · חוזר \d/.test(await lt('l4')), [await lt('l1'), await lt('l2'), await lt('l3'), await lt('l4')].join(' / '));
    await mp.evaluate(() => load()); await mp.waitForTimeout(300);
    ok('#5123 a refresh does not fold "אחר כך" again', (await mp.locator('#laterlist[open]').count()) === 1);
    ok('#5123 a step: what waits for it, ONE action (its link), then "עשיתי, לבדוק"', /מחכה לזה\s+משימה אחת מחכה לזה: השמירה הראשונה/.test(await mp.locator('.q[data-k=s1] .facts').innerText()) && (await mp.locator('.q[data-k=s1] a.act').getAttribute('href')) === 'https://github.com/settings/emails' && (await mp.locator('.q[data-k=s1] a.act').getAttribute('rel')) === 'noopener' && (await mp.locator('.q[data-k=s1] [data-todo]').innerText()) === 'עשיתי, לבדוק');
    ok('#5123 a step with a ready command shows it with "העתק פקודה"', (await mp.locator('.q[data-k=s2] [data-copy]').innerText()) === 'העתק פקודה' && (await mp.locator('.q[data-k=s2] code').innerText()) === 'python3 tools/owner_run.py --cmd abc');
    await mp.locator('[data-mode=one]').click();
    ok('#5123 one by one: the place says which group the card is in', /^1 מתוך 5 · להחליט$/.test((await mp.locator('#pos').evaluate(e => e.parentElement.innerText)).trim()));
    await mp.locator('[data-mode=all]').click();
    // a linked card has the back button too, like every inner screen
    await mp.evaluate(() => { location.hash = 'd1'; }); await mp.waitForSelector('#app[data-screen=card] .q');
    ok('#5123 the one-card screen: the back button, the card, "כל הכרטיסים"', (await mp.locator('#app > button.back').count()) === 1 && (await mp.locator('.q').count()) === 1 && (await mp.locator('button.o:has-text("כל הכרטיסים")').count()) === 1);
    // the home
    await screen(mp, ''); await mp.waitForSelector('.bars');
    ok('#5123 home: the order of the mockup: tiles, strip, "היום עד עכשיו", then the projects link', await mp.$$eval('#app > *:not([hidden])', e => e.map(x => x.className.split(' ')[0]).join()) === 'tiles,strip,daysum,golink');
    ok('#5123 home: the needs-you tile says how it splits, and the workers tile has its squares', (await mp.locator('.tile[data-k=needs_you] .sub').innerText()) === '3 להחליט · 2 לעשות עכשיו' && (await mp.locator('.tile[data-k=workers] .sq').count()) === 3 && (await mp.locator('.tile[data-k=workers] .sq.run').count()) === 2);
    const ds = (await mp.locator('.daysum').innerText()).replace(/\s+/g, ' ');
    ok('#5123 home: "היום עד עכשיו" says what is known: done today, added today and waiting; no line for a 0', /היום עד עכשיו/.test(ds) && /9 משימות הסתיימו/.test(ds) && /5 נוספו היום ומחכות לך/.test(ds) && !/(^| )0 /.test(ds), ds);
    ok('#5123 home: the strip has its hour marks and a legend', /עכשיו/.test(await mp.locator('button.strip .ticks').innerText()) && /עבדו/.test(await mp.locator('button.strip .legend').innerText()));
    await push('d4', {}); await mp.evaluate(() => load()); await mp.waitForTimeout(300);
    ok('#5123 home: when the snapshot number and the cards here differ, the tile does not claim a split', (await mp.locator('.tile[data-k=needs_you] .num').innerText()).trim() === '5' && !/להחליט/.test(await mp.locator('.tile[data-k=needs_you] .sub').innerText()));
    D1.db.exec("DELETE FROM questions WHERE key='d4'");
    // workers outside the lanes: the tile shows the panel's short number, never the sentence (DESIGN.md rule 1); the value is as console_now.py sends it, cut to 20 characters
    await say('state', { project: 'now', repo: 'o/r', state: { ...NOW, tiles: NOW.tiles.map(x => x.key === 'workers' ? { ...x, value: '2 מתוך 3 ועוד 1 מחוץ' } : x) } }); age(0); await mp.evaluate(() => load()); await mp.waitForTimeout(300);
    ok('#5123 home: workers outside the lanes: the tile says 2/3+1, as the panel', (await mp.locator('.tile[data-k=workers] .num').innerText()).trim() === '2/3+1' && (await mp.locator('.tile[data-k=workers] .sq.run').count()) === 2, await mp.locator('.tile[data-k=workers] .num').innerText());
    // an unknown number is not a real 0 in "היום עד עכשיו" (rule 5)
    await say('state', { project: 'now', repo: 'o/r', state: { ...NOW, tiles: NOW.tiles.map(x => x.key === 'done_today' ? { ...x, value: null, unknown: true } : x) } }); age(0); await mp.evaluate(() => load()); await mp.waitForTimeout(300);
    { const u = (await mp.locator('.daysum').innerText()).replace(/\s+/g, ' ');
      ok('#5123 home: "היום עד עכשיו" marks an unknown number with "?" (a real 0 has no line)', /\? ?משימות הסתיימו/.test(u) && !/(^| )0 /.test(u), u);
      const dots = await mp.$$eval('.daysum .sumc', e => { const s = document.createElement('i'); s.style.color = 'var(--mute)'; e[0].after(s); const grey = getComputedStyle(s).color; s.remove(); return e.map(x => [x.querySelector('b').textContent === '?', getComputedStyle(x.querySelector('.dot')).color === grey]); });
      ok('#5260 home: the dot of an unknown number is grey, of a known one never (rule 5)', dots.some(d => d[0]) && dots.some(d => !d[0]) && dots.every(d => d[0] === d[1]), JSON.stringify(dots)); }
    await say('state', { project: 'now', repo: 'o/r', state: NOW }); age(0);
    // the steps cannot be read: their group says unknown, never 0 / "no open steps"
    await mp.route('**/api/console/todos*', r => r.fulfill({ status: 500, contentType: 'application/json', body: '{}' }));
    await screen(mp, 'open'); await mp.evaluate(() => load()); await mp.waitForSelector('#terr');
    { const g = (await mp.locator('.grp[data-g="1"]').innerText()).replace(/\s+/g, ' ');
      ok('#3405 needs-you: steps unread: "לעשות עכשיו" shows "?" and "לא ידוע", not 0 / "אין צעדים פתוחים"', g === 'לעשות עכשיו ? לא ידוע', g);
      const u = (await (async () => { await screen(mp, ''); return mp.locator('.daysum').innerText(); })()).replace(/\s+/g, ' ');
      ok('#5123 home: unread steps: the answers and the new cards of today are "?", not left out', /\? ?תשובות שלך/.test(u) && /\? ?נוספו היום/.test(u), u);
      D1.db.exec("UPDATE questions SET answered_at=" + Date.now() + ", answer='x' WHERE answered_at IS NULL");
      await screen(mp, 'open'); await mp.evaluate(() => load()); await mp.waitForTimeout(300);
      ok('#3405 needs-you: steps unread and no question open: never "אין מה לעשות" / "הכול בסדר"', (await mp.locator('#terr').count()) === 1 && !/אין מה לעשות/.test(await mp.locator('#app').innerText()) && (await mp.locator('#h').innerText()) === 'מחכה לך', await mp.locator('#app').innerText());
      { const g0 = (await mp.locator('.grp[data-g="0"]').innerText()).replace(/\s+/g, ' '); ok('#5260 needs-you: steps unread (the merge approvals are read with them): an empty "להחליט" is unknown too, never 0', g0 === 'להחליט ? לא ידוע', g0); }
      D1.db.exec("UPDATE questions SET answered_at=NULL, answer=NULL WHERE key IN ('d1','d3')"); }
    await mp.unroute('**/api/console/todos*');
    // #5260 the first read of the questions fails: nothing is known, so nothing says "nothing to do" beside the error
    await mp.route('**/api/console/questions*', r => r.fulfill({ status: 500, contentType: 'application/json', body: '{}' }));
    for (const m of ['one', 'all']) { await screen(mp, 'open'); await mp.evaluate(m => localStorage.setItem('conMode', m), m); await mp.reload(); await mp.waitForSelector('#app[data-screen=open] .err');
      const t = await mp.locator('#app').innerText(), h = await mp.locator('#h').innerText(); ok('#5260 needs-you (' + m + '): the first questions read failed: the error, never "אין מה לעשות" / "הכול בסדר" / "אין החלטות פתוחות"', /שגיאה/.test(t) && !/אין מה לעשות|אין החלטות פתוחות|אין צעדים פתוחים/.test(t) && h === 'מחכה לך', h + ' // ' + t); }
    await mp.goto(BASE + '/console'); await mp.reload(); await mp.waitForSelector('#app[data-screen=home] .err');
    ok('#5260 home: the first questions read failed: the headline does not say that nothing waits', (await mp.locator('#h').innerText()) === 'מחכה לך', await mp.locator('#h').innerText());
    await mp.unroute('**/api/console/questions*'); await screen(mp, ''); await mp.evaluate(() => load()); await mp.waitForSelector('.bars');
    age(45 * 6e4); await mp.reload(); await mp.waitForSelector('.tile');
    ok('#5123 home: old data greys every tile, keeps the last number and says since when', await mp.$$eval('.tile', e => e.every(x => x.className === 'tile grey' && /^אין נתונים מאז \d{1,2}:\d\d\. זה הערך האחרון$/.test(x.querySelector('.sub').innerText.trim()))) && (await mp.locator('.tile[data-k=can_start] .num').innerText()).trim() === '7' && /הנתונים האחרונים הגיעו ב-\d/.test(await mp.locator('p.old').innerText()));
    // #5124 the approved mockup, part 2: work, health, done today and projects (made-up numbers only)
    { const RSN = 'הנתיבים פנויים והריצה לא התחילה עבודה: מאז 14:05', WK = (v, why) => NOW.tiles.map(t => t.key === 'workers' ? tl('workers', v, why) : t);
      const parts = { working: { n: 1, reasons: [{ w: 'סוכן עובד עליה', n: 1 }] }, can_start: { n: 7, reasons: [{ w: 'מוכנה', n: 7 }] }, waits_for_you: { n: 0, reasons: [] }, blocked: { n: 5, reasons: [{ w: 'מחכה למשימה אחרת', n: 5 }] },
        parked: { n: 12, reasons: [{ w: 'עבודה ידנית', n: 5 }, { w: 'עוד לא מוכנה', n: 4 }] } };
      const hr = (key, label, state, text, since_local) => ({ key, label, state, text, since_local });
      const HL = [hr('main_tests', 'בדיקות הענף הראשי', 'failing', 'לא בשבילך: בדיקה נכשלה בענף הראשי; משימת תיקון #3412 (רצה)', '13:20'), hr('deploy', 'הפריסה האחרונה', 'ok', 'הפריסה האחרונה הצליחה', '14:05'), hr('this_pc', 'המחשב הזה', 'unknown', 'בשבילך: אין דופק עדכני', '11:30'),
        hr('game_site', 'אתר המשחק', 'failing', 'לא בשבילך: בדיקת האתר לא רצה מאז 12:00; השומר של המחשב הזה אחראי להריץ אותה והמתאם בודק', '12:00'), hr('usage', 'קריאת השימוש', 'failing', 'לא בשבילך: מספרי השימוש נקראו לאחרונה לפני שעה', '')];
      const CR = { status: 'behind', left: 123, per_day: 4.5, need_per_day: 6.25, days: 20, ends: '2027-01-04', unused: null, runs_out_days: 12.5 };
      const N2 = { ...NOW, tiles: WK('1 מתוך 3', '1 עובדים, 3 מותרים, נקבע ב־13:00 (לפי תקציב השבוע). אין עוד: ' + RSN + '.'), health: HL, credit: CR, agent_alarms: 2, deploy: { at: nowS, ok: true },
        running: [{ n: 7, t: 'משימה שרצה', step: 'בבנייה', min: 12, who: { p: 'codex', m: 'local', d: 'sol', e: 'low' } }], providers: [{ name: 'claude', mode: 'online', week: 28, state: 'working' }],
        blocked: [], tasks: Array.from({ length: 4 }, (_, k) => ({ n: 40 + k, t: 'משימה ממתינה ' + k, s: 'waiting', p: 'P3', w: 'עבודה ידנית', project: 'alpha' })), work: { total: 25, parts },
        projects: ['alpha', 'beta'], by_project: Object.fromEntries(['alpha', 'beta'].map(k => [k, { working: 0, can_start: 1, waits_for_you: 0, blocked: k === 'alpha' ? 2 : 0, parked: 6, prs: 1, done_today: 1, needs_you: 1 }])), prs: [{ n: 300, t: 'בקשה', w: 'בבדיקה', project: 'alpha' }], open_prs: 1,
        topics: [{ title: 'נושא', status: 'מחכה לך', tone: 'need', stale: false, needs_owner: true }],
        areas: { partial: false, rows: [{ name: 'המשחק', open: 9, working: 1, waits: 2, blocked: 3, done_24h: 4, done_7d: 11, items: [{ n: 1 }] }, { name: 'המפעל (הרצה ומיזוג)', open: 16, working: 0, waits: 0, blocked: 2, done_24h: 0, done_7d: 5 }] } };
      const at5 = async (st, id) => { const r = await say('state', { project: 'now', repo: 'o/r', state: st }); if (r.status !== 200) throw Error('push ' + r.status); age(0); await mp.goto(BASE + '/console#/' + id); await mp.reload(); await mp.waitForSelector('#app[data-screen="' + id + '"]'); };
      const T5 = async q => (await mp.locator(q).allInnerTexts()).join(' / ').replace(/\s+/g, ' ');
      const kids = () => mp.$$eval('#app > *', e => e.map(x => x.id || x.className.split(' ')[0]).join());
      await at5(N2, 'work');
      ok('#5124 work: the order of the mockup: squares, why, the workers, the missing one, then the providers and the bar', await kids() === 'back,hero,wwhy,wrow,wmiss,provsec,worksec,areas' && (await mp.locator('#h').innerText()) === 'עובד אחד, מתוך 3 מומלצים', await kids());
      ok('#5124 work: fewer than recommended: one full square, two missing ones, the pill, and why in the same place', (await mp.locator('.hero .sq.run').count()) === 1 && (await mp.locator('.hero .sq.miss').count()) === 2 && /רץ אחד, מתוך 3 מומלצים חסרים 2 עובדים/.test(await T5('.hero')) && (await T5('#wwhy')) === 'למה לא יותר: הנתיבים פנויים והריצה לא התחילה עבודה (נכון ל-14:05). למה 3 מומלצים: לפי תקציב השבוע.', await T5('.hero') + ' // ' + await T5('#wwhy'));
      ok('#5124 work: the missing row has the reason and says the handler is not recorded; #5260 the time of the last runner pass is "as of", never "since"', /חסרים 2 עובדים\. הנתיבים פנויים והריצה לא התחילה עבודה \(נכון ל-14:05\)\. ?מטפל: לא רשום מאז: לא רשום/.test(await T5('#wmiss')), await T5('#wmiss'));
      const cells = () => mp.$$eval('#areas .sp-row, #areas .sp-total', e => e.map(x => [...x.querySelectorAll('.nm, .v')].map(c => c.textContent.trim()).join('|')));
      ok('#5333 work: the table per sub-project under the open-tasks bar: the pushed numbers and their total', (await cells()).join(' / ') === 'המשחק|9|1|2|3|4|11 / המפעל הרצה ומיזוג|16|0|0|2|0|5 / 25|1|2|5|4|16' && /מצב לפי תת-פרויקט/.test(await T5('#areas')) && /פתוחות רצות מחכות ?לך מחכות ?למשימה/.test(await T5('#areas .sp-head')), (await cells()).join(' / ') + ' // ' + await T5('#areas'));
      ok('#5333 the worker keeps only the known fields of a row', await mp.evaluate(async () => { const r = (await (await fetch('/api/console/state?project=now')).json()).states[0].state.areas; return Object.keys(r.rows[0]).join() === 'name,open,working,waits,blocked,done_24h,done_7d' && Object.keys(r).join() === 'rows,partial'; }));
      await at5({ ...N2, areas: { ...N2.areas, partial: true } }, 'work'); ok('#5333 work: a partial 7-day count says so', /ספירת 7 הימים חלקית/.test(await T5('#areas')));
      for (const [why, st] of [['an older push', (({ areas, ...x }) => x)(N2)], ['unknown', { ...N2, areas: null }]]) { await at5(st, 'work'); ok('#5333 work: ' + why + ': no table and no zeros', (await mp.locator('#areas').count()) === 0 && !/תת-פרויקט/.test(await T5('#app'))); }
      await at5(N2, 'work'); await mp.goto(BASE + '/console?p=alpha#/work'); await mp.waitForSelector('#app[data-screen=work]');
      ok('#5333 work: with one project chosen the whole-factory table is not shown', (await mp.locator('#areas').count()) === 0);
      await mp.goto(BASE + '/console?p=alpha#/home'); await mp.waitForSelector('.daysum');
      ok('#5260 home: with one project chosen there is no open-problems line (the number is the whole factory\'s, never "?")', !/בעיות פתוחות/.test(await T5('.daysum')) && /הסתיימ/.test(await T5('.daysum')), await T5('.daysum'));
      await at5(N2, 'work');
      await mp.click('.bar5 [data-k=parked]');
      ok('#5124 work: "parked" is called "אחר כך", with every reason and its count; what the push did not carry is counted too', /אחר כך \(12\)/.test(await T5('#wreason')) && (await mp.locator('#wreason .chip').allInnerTexts()).join('|') === 'עבודה ידנית 5|עוד לא מוכנה 4|לא פורט כאן 3' && /אחר כך/.test(await T5('#worksec .legend')) && !/בצד/.test(await T5('#app')), await T5('#wreason'));
      ok('#5124 work: the rows start at the same edge as the title of the part', await mp.evaluate(() => { const R = e => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect().right; }, t = R(document.querySelector('#wreason b')); return [...document.querySelectorAll('#wrows .trow .tx, #wrows .trow summary .sm')].every(e => Math.abs(R(e) - t) < 3); }));
      await mp.click('.bar5 [data-k=waits_for_you]'); ok('#5124 work: an empty part says so', /אין משימות כאן/.test(await T5('#wreason')));
      for (const [v, why, pill, w, n] of [['3 מתוך 3', '3 עובדים, 3 מותרים, נקבע ב־13:00 (לפי תקציב השבוע). אין עוד: כל הנתיבים המותרים תפוסים.', 'כמו המומלץ', 'למה לא יותר: כל הנתיבים המותרים תפוסים. למה 3 מומלצים: לפי תקציב השבוע.', '3 עובדים, מתוך 3 מומלצים'],
        ['3 מתוך 2', '3 עובדים, 2 מותרים. אין עוד: כל הנתיבים המותרים תפוסים.', 'עובד אחד מעל המומלץ', 'למה יותר: הסיבה לא רשומה. למה 2 מומלצים: הסיבה לא רשומה.', '3 עובדים, מתוך 2 מומלצים'],
        ['0 מתוך 1', '0 עובדים, 1 מותרים (קצב). למה אין עוד: הסיבה עדיין לא ידועה.', 'חסר עובד אחד', 'למה לא יותר: הסיבה עדיין לא ידועה. למה מומלץ אחד: קצב.', 'אף עובד, מתוך מומלץ אחד'],
        ['0 מתוך 0', '0 עובדים, 0 מותרים (המווסת עצר עבודה חדשה). אין עוד: כל הנתיבים המותרים תפוסים.', 'כמו המומלץ', 'למה לא מומלץ אף עובד: המווסת עצר עבודה חדשה.', 'אף עובד, כמו המומלץ']]) {
        await at5({ ...N2, tiles: WK(v, why) }, 'work'); ok('#5124 work: "' + v + '": the headline, the pill and the reason agree', (await mp.locator('#h').innerText()) === n && (await T5('.hero .pill')) === pill && (await T5('#wwhy')) === w && (await mp.locator('#wmiss').count()) === (pill[0] === 'ח' ? 1 : 0), [await mp.locator('#h').innerText(), await T5('.hero .pill'), await T5('#wwhy')].join(' // ')); }
      await at5({ ...N2, tiles: WK('≈2 מתוך 3 ועוד 1 מח…', '2 עובדים (ספירה לפי הנעילות) ועוד 1 מחוץ לנתיבים, 3 מותרים, נקבע ב־13:00 (קצב). אין עוד: אין משימה מוכנה.') }, 'work');
      ok('#5124 work: an estimate keeps its mark and its note, workers outside the lanes are said, and the reason is the rule (not the note)', (await mp.locator('#h').innerText()) === '≈2 עובדים, מתוך 3 מומלצים' && /ועוד 1 מחוץ לנתיבים/.test(await T5('.hero')) && /ספירה לפי/.test(await T5('#west')) && (await T5('#wwhy')) === 'למה לא יותר: אין משימה מוכנה. למה 3 מומלצים: קצב.', await T5('.hero') + ' // ' + await T5('#wwhy'));
      await at5(N2, 'health');
      ok('#5124 health: the order of the mockup: checks, weekly budget, API credit, "לא בשבילך", updates, weekly report', /^back,checks,week,credit,agal,upd,wkr0?$/.test(await kids()), await kids());
      const who = k => T5('.hr[data-k=' + k + '] .chips');
      ok('#5124 health: a failed or missing row says who handles it and since when; what is not recorded says so', (await who('main_tests')) === 'מטפל: משימת תיקון, רצה מאז 13:20' && (await who('this_pc')) === 'מטפל: אתה מאז 11:30' && (await who('game_site')) === 'מטפל: השומר של המחשב מאז 12:00' && (await who('usage')) === 'מטפל: לא רשום מאז: לא רשום' && (await mp.locator('.hr[data-k=deploy] .chip').count()) === 0 && /תקין מאז 14:05/.test(await T5('.hr[data-k=deploy]')), [await who('main_tests'), await who('this_pc'), await who('game_site'), await who('usage')].join(' // '));
      ok('#5124 health: the API credit in the mockup\'s words', /קרדיט API 123 דולר ב-24 השעות האחרונות הוצאו 4\.50 דולר\. הקרדיט מתחדש ב-4\.1\. כדי שיספיק עד החידוש אפשר להוציא עד 6\.25 דולר ליום\. בקצב של היום הוא ייגמר בעוד כ-12\.5 ימים\. זו הערכה\./.test(await T5('#credit')), await T5('#credit'));
      for (const left of [0, 0.3]) { await at5({ ...N2, credit: { ...CR, left, need_per_day: left / 20, runs_out_days: left / 4.5 } }, 'health');
        ok('#5260 health: ' + left + ' credit left: it has run out and when it renews, never "0.00 a day" or "0.0 days"', /הוצאו 4\.50 דולר\. הקרדיט מתחדש ב-4\.1\. הקרדיט נגמר\.$/.test(await T5('#credit')) && !/0\.0|אפשר להוציא|ייגמר/.test(await T5('#credit')), await T5('#credit')); }
      await at5(N2, 'health');
      const creditH = await T5('#credit .cr'); await mp.goto(BASE + '/console#/projects'); await mp.waitForSelector('#app[data-screen=projects]');
      ok('#5124 projects: the same credit words as the health screen', creditH.length > 20 && (await T5('#credit .cr')) === creditH, await T5('#credit'));
      for (const [txt, want] of [['לא בשבילך: בדיקה נכשלה; אין משימת תיקון פתוחה', 'אף אחד לא מטפל: אין משימת תיקון'], ['לא בשבילך: בדיקה נכשלה; משימת תיקון #5 (מחכה למשימה אחרת)', 'אף אחד לא מטפל כרגע: משימת התיקון מחכה למשימה אחרת'], ['לא בשבילך: בדיקה נכשלה; משימת תיקון #5 (אפשר להתחיל)', 'אף אחד לא מטפל כרגע: משימת התיקון מוכנה ועוד לא התחילה'], ['לא בשבילך: בדיקה נכשלה; משימת תיקון #5 (אחר כך)', 'אף אחד לא מטפל כרגע: משימת התיקון נדחתה לאחר כך'], ['לא בשבילך: בדיקה נכשלה; לא ידוע אם יש משימת תיקון פתוחה', 'מטפל: לא רשום'], ['לא בשבילך: בדיקה נכשלה; משימת תיקון #5 (מצב לא ידוע)', 'מטפל: לא רשום']]) {
        await at5({ ...N2, health: [{ ...HL[0], text: txt }] }, 'health'); ok('#5124 health: "' + want + '"', (await who('main_tests')) === want + ' מאז 13:20', await who('main_tests')); }
      await at5(N2, 'work'); }      // the walk below runs with this fuller state: a missing worker, failed checks, credit, a topic
    age(0);
    // #5125 the approved mockup, part 3: the journal, hour by hour. Buckets and events are made here with fixed numbers, so the expected words are literals
    { const H0 = Math.floor(nowS / 3600), il = h => new Date(h * 36e5).toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Jerusalem' });
      const last = Math.floor(nowS / 900), at = (h, q) => (H0 - h) * 4 + q, B = {}, OK = [2, 2, 1, 1, 0, 0, 0, 0, 'governor'];
      B[at(1, 1)] = B[at(1, 2)] = [2, 3, 5, 1, 0, 0, 0, 0, 'ci gate']; B[at(1, 3)] = [1, 3, 5, 1, 0, 0, 0, 0, 'none ready'];      // an hour ago: one, one, two missing
      B[at(2, 0)] = [3, 2, 1, 1, 0, 0, 0, 0, 'governor'];                                                                       // more than recommended, once
      B[at(3, 2)] = null;                                                                                                        // one quarter not measured
      for (let h = 8; h <= 9; h++) for (let q = 0; q < 4; q++) B[at(h, q)] = null;                                                // two hours with the PC off
      B[at(10, 1)] = [1, 2, 1, 1, 0, 0, 0, 0, 'governor'];                                                                       // one missing, no reason recorded
      const day = Array.from({ length: 96 }, (_, i) => { const k = last - 95 + i; return k in B ? (B[k] || [null, null, null, null, null, null, 1]) : OK; });
      const ND = [...Array(672)].map((_, i) => { const k = last - 671 + i; return k in B && !B[k] ? (k >= at(9, 0) && k <= at(8, 3) ? '1' : '2') : '-'; }).join('');
      const T = (h, m) => (H0 - h) * 3600 + m * 60, ev = (t, e, x) => ({ t, s: 'runner', v: 'info', e, c: 'c' + t, ...x });
      const EV = [ev(T(1, 5), 'work_merged', { k: 501, ti: 'תיקון ראשון' }), ev(T(1, 6), 'pr_merged', { k: 501, ti: 'תיקון ראשון' }), ev(T(1, 8), 'work_merged', { k: 502, ti: 'תיקון שני' }), ev(T(1, 9), 'work_merged', { k: 503 }),
        ev(T(2, 10), 'incident_open', { c: 'inc-a', v: 'warn', d: 'reason=usage read failed kind=sos' }), ev(T(2, 11), 'incident_owner', { c: 'inc-a', d: 'kind=sos owner=watchdog' }), ev(T(2, 40), 'incident_resolved', { c: 'inc-a', d: 'kind=sos' }),
        ev(T(3, 5), 'owner_answer'), ev(T(3, 6), 'owner_question'), ev(T(3, 7), 'incident_open', { c: 'inc-b', v: 'warn', d: 'kind=alarm' }), ev(T(4, 5), 'worker_up', { k: 501 })].map((e, i) => ({ ...e, id: 'm5125-' + i }));
      const J5 = { ...FX5, day, nd: { from: (last - 671) * 900, q: ND }, pc_off: [], __diary: EV, store: { ...FX5.store, n: EV.length } };
      const jo = async (o = J5, back = 0) => { const x = await jput(o); D1.db.prepare("UPDATE console_state SET at=? WHERE project='journal'").run(Date.now() - skew - back); await mp.goto(BASE + '/console#/journal'); await mp.reload(); await mp.waitForSelector('#day, #jnone, #jerr'); await mp.waitForFunction(() => !/טוען/.test(document.querySelector('#app').innerText)); await mp.waitForTimeout(80); return x; };
      const D = h => mp.locator('.hrw[data-h="' + (H0 - h) + '"]'), T1 = async l => (await l.innerText()).replace(/[\u200e\u200f]/g, '').replace(/\s+/g, ' ').trim();
      const res5 = await jo(); ok('#5125 the fixture is accepted', res5.status === 200, String(res5.status));
      ok('#5125 journal: the order of the mockup: the day, the timeline, the search button, the two status lines, the filters, the list, the forecast', await mp.$$eval('#app > *', e => e.map(x => x.matches('.back') ? 'back' : x.querySelector('#jstore') ? 'jstore' : x.id || x.dataset.go).join()) === 'back,day,tl,diary,jstore,jlanes,jfilters,jlist,jfc', await mp.$$eval('#app > *', e => e.map(x => x.id || x.className).join()));
      const line = await T1(mp.locator('#dayline'));
      ok('#5125 day: one summary line on top: how many run now against recommended, the reason, how long below', line.startsWith('עכשיו רץ אחד, מתוך 3 מומלצים. חסרים 2 עובדים: הנתיבים פנויים והריצה לא התחילה עבודה (נכון ל-14:05).') && /היום (מתחת למומלץ: כ-|לא נמדד זמן מתחת למומלץ)/.test(line), line);
      const n0 = await mp.locator('.hrw').count(); ok('#5125 day: six rows, then "עוד N שורות"', n0 === 6 && /^עוד \d+ שורות, עד אתמול$/.test(await mp.locator('#dayall').innerText()), String(n0));
      await mp.locator('#dayall').click();
      const hs = await mp.$$eval('.hrw', e => e.map(x => +x.dataset.h.replace('q', ''))); ok('#5125 day: newest on top, every hour of the 24 is in exactly one row (its own or a folded one)', hs[0] === H0 && hs.every((h, i) => !i || h < hs[i - 1]) && hs[hs.length - 1] <= H0 - 23, hs.map(h => H0 - h).join());
      ok('#5125 day: the hour of now is marked and open, the others are closed', /עכשיו/.test(await T1(D(0))) && (await mp.locator('.hrw[open]').count()) === 1 && (await D(0).getAttribute('open')) !== null);
      const h1 = await T1(D(1).locator('summary'));
      ok('#5125 hour below: the worst quarter against recommended, how many are missing and for how long, both recorded reasons, and the finished tasks (one per task)', h1.startsWith(il(H0 - 1)) && /1 מתוך 3 /.test(h1) && h1.includes('חסרים 2 עובדים, כ-45 דקות. הבדיקות הראשיות נכשלו, אז העבודה מוגבלת · אין משימות מוכנות להתחלה.') && h1.includes('3 הסתיימו:') && h1.includes('ועוד אחת') && await D(1).evaluate(e => e.classList.contains('below')) && (await D(1).locator('summary .sq.run').count()) === 1 && (await D(1).locator('summary .sq.miss').count()) === 2, h1);
      ok('#5125 no issue number in an hour row, only in its details', !/#\d/.test(h1) && (await D(1).locator('.det').textContent()).includes('#501'));
      await D(1).locator('summary').click(); const d1 = await T1(D(1).locator('.det'));
      ok('#5125 tap: the details say when, why, who handles (not recorded = said), and the finished tasks with number and time', d1.includes(il(H0 - 1).slice(0, 3) + '15–' + il(H0)) && /מי מטפל לא רשום/.test(d1) && /תיקון שני/.test(d1) && /משימה בלי שם/.test(d1) && !/#501.*#501/.test(d1), d1);
      const h2 = await T1(D(2).locator('summary'));
      ok('#5125 a problem is ONE line whatever number of events it has: who handled it, from when, solved when', (h2.match(/נפתחה בעיה/g) || []).length === 1 && /טיפל: השומר/.test(h2) && /נפתרה ב-\d\d:40/.test(h2) && /2 מתוך 2/.test(h2), h2);
      const h3 = await T1(D(3).locator('summary'));
      ok('#5125 an hour with a hole says how long was not measured and why, and a problem with no recorded handler or end says so', /לא נמדד, 15 דקות\. אין נתונים מהשומר\./.test(h3) && /מטפל: לא רשום/.test(h3) && /לא נרשם שנפתרה/.test(h3) && /ענית על שאלה/.test(h3) && /נשאלה שאלה חדשה/.test(h3) && !(await D(3).evaluate(e => e.classList.contains('below'))), h3);
      const q = mp.locator('.hrw.quiet'), qt = []; for (const x of await q.all()) qt.push(await T1(x.locator('summary')));      // the page's clock starts at 12:00 (mute.js): midnight is never inside these hours
      ok('#5125 quiet hours fold into one row with their range; hours with the PC off fold apart and say why, never "quiet"', qt.some(t => t.includes('4 שעות שקטות, מ-' + il(H0 - 7) + ' עד ' + il(H0 - 3) + '. 2 עובדים רצו, כמו המומלץ.')) && qt.some(t => t.includes('שעתיים לא נמדדו, מ-' + il(H0 - 9) + ' עד ' + il(H0 - 7) + '. המחשב כבוי.') && !/שקטות/.test(t)), qt.join(' // '));
      ok('#5125 below with no recorded reason says so', /חסר עובד אחד, כ-15 דקות\. הסיבה לא רשומה\./.test(await T1(D(10).locator('summary'))), await T1(D(10).locator('summary')));
      await D(0).locator('summary').click(); await mp.evaluate(() => load()); await mp.waitForTimeout(300);
      ok('#5125 a refresh keeps what he opened and what he closed', (await D(1).getAttribute('open')) !== null && (await D(0).getAttribute('open')) === null);
      await mp.locator('#jfilters .jchips button[data-c=merge]').click();
      ok('#5125 the filters change the list only, never the day', (await mp.locator('#jlist .ev').count()) === 4 && (await mp.locator('.hrw').count()) === hs.length);
      if (process.env.SHOTS) { require('fs').mkdirSync(shotDir, { recursive: true }); await mp.locator('#jfilters .jchips button[data-c=all]').click(); await mp.screenshot({ path: path.join(shotDir, 'day-' + L.variant + '.png'), fullPage: true }); }
      // what is missing says why
      await mp.route('**/api/console/events*', x => x.fulfill({ status: 500, body: '{}' })); await jo(); const ne = await T1(mp.locator('#day'));
      ok('#5125 the events could not be read: no hour is called quiet, the rows say the events are not loaded; workers still show', !/שקט/.test(ne) && /האירועים הרגילים לא נטענו לשעה הזאת/.test(ne) && /1 מתוך 3/.test(ne), ne.slice(0, 400)); await mp.unroute('**/api/console/events*');
      { const X = { ...J5 }; delete X.day; delete X.week; await jo(X); const t = await T1(mp.locator('#day')); ok('#5125 no worker data in the push: said, with the reason, no number made up', /אין נתוני עובדים לפי שעה: המחשב לא שלח אותם/.test(t) && /עוד לא הגיעה מדידה מהמחשב/.test(t) && !/\d מתוך \d/.test(t.replace(/^.*?מומלצים\./, '')), t.slice(0, 300)); }
      { const X = JSON.parse(JSON.stringify(J5)); X.day = X.day.map(b => b[0] == null ? b : [b[0], null, ...b.slice(2)]); await jo(X); const t = await T1(D(1).locator('summary')); ok('#5125 the recommended number is unknown: said, and nothing is called missing', /מומלץ לא ידוע/.test(t) && !/חסר/.test(t), t); }
      await jo(J5, 45 * 6e4); ok('#5125 an old push keeps its rows under the words that it is old', /ישן: אולי המחשב כבוי/.test(await T1(mp.locator('#app'))) && (await mp.locator('.hrw').count()) === 6);
      // the PC stopped sending at 23:30 and the page is opened at 09:00: every hour up to now has a row that says why it is empty, and today is not called measured
      { await jo({ ...J5, day: Array.from({ length: 96 }, () => OK), nd: null, __diary: [] });
        const late = async (from, h) => { const t = await mp.evaluate(([h0, from, h]) => {
          let m = h0; while (dayIL((m - 1) * 3600) === dayIL(h0 * 3600)) m--;      // m = the first hour of today in Israel
          const D = Date, now = (m + h) * 3600 + 60, off = now * 1000 - D.now(); window.Date = class extends D { constructor(...a) { a.length ? super(...a) : super(D.now() + off); } static now() { return D.now() + off; } };
          journal.built = m * 3600 + from; journal.at = journal.built * 1000; dayAll = true; hOpen = {}; draw(); return m; }, [H0, from, h]); return t; };
        const m = await late(-1800, 9), rows = await mp.$$eval('.hrw', e => e.map(x => x.dataset.h)), top = await T1(mp.locator('.hrw').nth(0).locator('summary')), nx = await T1(mp.locator('.hrw').nth(1).locator('summary')), ln = await T1(mp.locator('#dayline'));
        ok('#5125 last push 23:30, opened 09:00: a row for every hour up to now, and the hours after the push say "עוד לא הגיעה מדידה מהמחשב"', rows[0] === String(m + 9) && rows[1] === 'q' + m && /עכשיו/.test(top) && /עוד לא הגיעה מדידה מהמחשב/.test(top) && nx.includes('9 שעות לא נמדדו, מ-' + il(m) + ' עד ' + il(m + 9) + '. עוד לא הגיעה מדידה מהמחשב.'), rows.join() + ' // ' + top + ' // ' + nx);
        ok('#5125 last push 23:30, opened 09:00: the summary says today was not measured, never "no time below recommended"', /היום עוד לא נמדד: עוד לא הגיעה מדידה מהמחשב\./.test(ln) && !/לא נמדד זמן מתחת למומלץ/.test(ln), ln);
        await mp.reload(); await mp.waitForSelector('#day'); await late(6 * 3600, 9); const l2 = await T1(mp.locator('#dayline'));
        ok('#5125 last push 06:00, opened 09:00: today was measured in part, and the whole hours after the push are counted as not measured', /היום לא נמדד זמן מתחת למומלץ\. לא נמדד: (שעתיים|3 שעות)/.test(l2), l2); }
      const R = async h => { const l = mp.locator('.hrw[data-h="' + (H0 - h) + '"], .hrw[data-h="q' + (H0 - h) + '"]'); return (await l.count()) ? T1(l.locator('summary')) : 'folded into another row'; };      // an hour's own row, quiet or not
      // #5579 the last push is inside an hour that has passed: the rest of that hour is not measured, the row says how long and the summary counts it
      { const pd = Array.from({ length: 96 }, () => 1);
        for (const [name, url, x] of [['', '', {}], ['one project: ', '?p=game', { pj: { game: { day: pd, week: [] } } }]]) {
          await jo({ ...J5, ...x, day: Array.from({ length: 96 }, () => OK), nd: null, __diary: [] });
          if (url) { await mp.goto(BASE + '/console' + url + '#/journal'); await mp.waitForSelector('#day'); await mp.waitForFunction(() => !/טוען/.test(document.querySelector('#app').innerText)); }
          await mp.evaluate(h => { journal.built = (h - 3) * 3600 + 20 * 60; journal.at = journal.built * 1000; dayAll = true; hOpen = {}; draw(); }, H0);
          const t = await R(3), ln = await T1(mp.locator('#dayline'));
          ok('#5579 ' + name + 'the hour of the last push says the rest of it was not measured, and why', /לא נמדד, 40 דקות\. עוד לא הגיעה מדידה מהמחשב\./.test(t), t);
          if (!url) ok('#5579 the day summary counts the rest of that hour with the hours after it', ln.includes('לא נמדד: שעתיים ו-40 דקות.'), ln); }
        // #5260 a healthy PC pushes every few minutes: just after the hour the last minutes are on their way, not a hole; once the push is old (30 minutes, as everywhere on the page) they are
        await jo({ ...J5, day: Array.from({ length: 96 }, () => OK), nd: null, __diary: [] });
        for (const [m, want] of [[1, false], [35, true]]) { await mp.evaluate(([h, m]) => { const D = window.D0 = window.D0 || Date, off = (h * 3600 + m * 60) * 1000 - D.now(); window.Date = class extends D { constructor(...a) { a.length ? super(...a) : super(D.now() + off); } static now() { return D.now() + off; } };
            journal.built = h * 3600 - 300; journal.at = journal.built * 1000; dayAll = true; hOpen = {}; draw(); }, [H0, m]);
          const t = await T1(mp.locator('#day .hrw').nth(1).locator('summary')), ln = await T1(mp.locator('#dayline'));
          ok('#5260 the last push is 5 minutes before the hour, opened ' + m + ' minutes after it: ' + (want ? 'the 5 minutes are not measured' : 'the hour that passed is not called not measured'), /לא נמדד, 5 דקות/.test(t) === want && (want || !/לא נמדד/.test(t) && !/לא נמדד: /.test(ln)), t + ' // ' + ln); } }
      // #5356 a problem that is still open, or was solved today, is in the day view even when its first event is in another hour or older than 24 hours; a finished deploy is green
      { const X = [...EV, ...[ev(T(26, 5), 'incident_open', { c: 'inc-open', v: 'warn', d: 'kind=sos' }), ev(T(30, 5), 'incident_open', { c: 'inc-old', v: 'warn', d: 'kind=sos' }), ev(T(5, 20), 'incident_resolved', { c: 'inc-old', d: 'kind=sos' }),
          ev(T(1, 20), 'deploy')].map((e, i) => ({ ...e, id: 'm5356-' + i }))];
        await jo({ ...J5, __diary: X, store: { ...J5.store, n: X.length } }); await mp.locator('#dayall').click();
        const now = await T1(D(0).locator('summary')), solved = await R(5);
        ok('#5356 a problem opened 26 hours ago and still open shows in the hour of now, with the day it started', /נפתחה בעיה/.test(now) && /לא נרשם שנפתרה/.test(now) && /מאז \d+\.\d+, \d\d:05/.test(now), now);
        ok('#5356 a problem solved today, opened 30 hours ago, shows in the hour it was solved (never folded as quiet)', /נפתחה בעיה/.test(solved) && /נפתרה ב-\d\d:20/.test(solved), solved);
        const col = await D(1).locator('summary .dot.live').evaluate(e => { const s = document.createElement('i'); s.style.color = 'var(--done)'; e.after(s); const w = getComputedStyle(s).color; s.remove(); return getComputedStyle(e).color === w; });
        ok('#5356 a finished deploy is green', col); }
      // #5356 the list starts in the middle of an hour: the finished count is the higher number of the buckets
      { const X = JSON.parse(JSON.stringify(J5)); X.day[95 - (last - at(1, 1))][4] = 1; X.day[95 - (last - at(1, 2))][4] = 1; await jo(X);
        await mp.evaluate(rf => { journal.s.store.routine_from = rf; journal.s.events = journal.s.events.filter(e => e.t >= rf || e.e.indexOf('incident_') === 0); draw(); }, T(1, 9));
        const t = await T1(D(1).locator('summary')); ok('#5356 the list starts inside the hour: 2 finished (the buckets), not 1 (the loaded events)', t.includes('2 הסתיימו:') && t.includes('ועוד אחת') && !/הסתיימה:/.test(t), t); }
      // #5356 the events could not be read after one good read: the new hours are not called quiet
      { await jo({ ...J5, day: Array.from({ length: 96 }, () => OK), nd: null, __diary: [] });
        await mp.route('**/api/console/events*', x => x.fulfill({ status: 500, body: '{}' }));
        await mp.route('**/api/console/journal', async r => { const x = await r.fetch(), j = await x.json(); j.built_at += 3 * 3600; await r.fulfill({ response: x, json: j }); });
        await mp.evaluate(async () => { const D = Date, off = 3 * 36e5; window.Date = class extends D { constructor(...a) { a.length ? super(...a) : super(D.now() + off); } static now() { return D.now() + off; } }; await loadJournal(); dayAll = true; hOpen = {}; draw(); });
        const fresh = await mp.$$eval('.hrw', (e, h0) => e.filter(x => +x.dataset.h.replace('q', '') > h0).map(x => x.querySelector('summary').innerText.replace(/\s+/g, ' ') + ' | ' + x.textContent), H0);
        ok('#5356 after a failed read of the events the new hours are not called quiet or without problems: they say the events were not loaded', fresh.length > 0 && fresh.every(t => !/שקט|בלי בעיות|לא נרשמה בעיה/.test(t) && /לא נטענו/.test(t)), fresh.join(' // '));
        await mp.unroute('**/api/console/events*'); await mp.unroute('**/api/console/journal'); }
      // #5356 one project chosen: an hour row says how many workers ran for it (the timeline's own numbers)
      { const pd = Array.from({ length: 96 }, () => 1); pd[95 - (last - at(1, 0))] = 2; pd[95 - (last - at(1, 1))] = 2; pd[95 - (last - at(1, 2))] = 1; pd[95 - (last - at(1, 3))] = 0;
        const X = [ev(T(2, 10), 'owner_answer', { p: 'game', id: 'm5356-p' })];
        await jo({ ...J5, pj: { game: { day: pd, week: [] } }, __diary: X, store: { ...J5.store, n: 1 } });
        await mp.goto(BASE + '/console?p=game#/journal'); await mp.waitForSelector('#day'); await mp.waitForFunction(() => !/טוען/.test(document.querySelector('#app').innerText)); await mp.locator('#dayall').count() && await mp.locator('#dayall').click();
        const one = await R(1), two = await T1(D(2).locator('summary'));
        ok('#5356 one project: every hour row says how many workers ran for it (a quiet one and one with events)', /2 עובדים רצו/.test(one) && /עובד אחד/.test(two), one + ' // ' + two); }
      // #5356 just after a quarter starts nothing says "0 minutes"
      for (const [name, b] of [['not measured', [null, null, null, null, null, null, 1]], ['below', [1, 2, 1, 1, 0, 0, 0, 0, 'governor']]]) {
        const d = Array.from({ length: 96 }, () => OK); d[95] = b; await jo({ ...J5, day: d, nd: null, __diary: [] });
        await mp.evaluate(h => { journal.built = h * 3600 + 20; hOpen = {}; draw(); }, H0);
        const t = await T1(mp.locator('#day')); ok('#5356 a quarter 20 seconds old, ' + name + ': no "0 minutes"', !/(^|[^\d])0 דקות/.test(t), t.slice(0, 500)); }
      await jo(); await mp.waitForSelector('.hrw'); }      // the walk below opens the journal on this day
    // the shared look on EVERY screen, dark and light: the frame, no sideways scroll, tap size, readable text (WCAG 4.5:1)
    { const { walkScreens, walkLine } = require('../../../oren2/tests/walk');      // game-tree-ok: run.sh exits 0 before any suite when the game tree is absent (the #745 walk helper)
      const SC = ['home', 'open', 'done', 'card', 'work', 'today', 'health', 'journal', 'diary', 'ctl', 'projects', 'signin'];
      await apiAnswer('d2', 'כן', 'console');
      const look = () => mp.evaluate(() => {
        const cv = document.createElement('canvas').getContext('2d', { willReadFrequently: true }), rgba = c => { cv.clearRect(0, 0, 1, 1); cv.fillStyle = c; cv.fillRect(0, 0, 1, 1); const d = cv.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
        const over = (a, b) => a.slice(0, 3).map((v, i) => v * a[3] + b[i] * (1 - a[3])), lum = c => { const f = c.map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]; };
        const bgOf = e => { const st = []; for (let x = e; x; x = x.parentElement) { const c = rgba(getComputedStyle(x).backgroundColor); st.push(c); if (c[3] === 1) break; } return st.reverse().reduce((b, c) => over(c, b), [255, 255, 255]); };
        const bad = [], con = document.querySelector('main.con'), w = document.documentElement.clientWidth;
        if (!con) return ['no console frame'];
        if (document.documentElement.scrollWidth > w + 1) bad.push('sideways scroll');
        const see = e => e.checkVisibility({ contentVisibilityAuto: true, visibilityProperty: true }) && e.getBoundingClientRect().height > 0;
        for (const e of con.querySelectorAll('button,a.o,a.act,select,input,textarea,summary')) if (see(e) && (e.getBoundingClientRect().height < 43 || (e.closest('.bar5') && e.getBoundingClientRect().width < 43))) bad.push('small ' + (e.id || e.className || e.tagName) + ' ' + Math.round(e.getBoundingClientRect().width) + 'x' + Math.round(e.getBoundingClientRect().height));
        const tw = document.createTreeWalker(con, NodeFilter.SHOW_TEXT); while (tw.nextNode()) { const n = tw.currentNode, e = n.parentElement; if (!n.nodeValue.trim() || e.closest('svg,[disabled],option') || !see(e)) continue;
          const r = e.getBoundingClientRect(); if (!e.closest('.seg') && (r.right > w + 1 || r.left < -1)) bad.push('off screen: ' + n.nodeValue.trim().slice(0, 20));
          const bg = bgOf(e), a = lum(over(rgba(getComputedStyle(e).color), bg)), b = lum(bg), c = (Math.max(a, b) + .05) / (Math.min(a, b) + .05); if (c < 4.5) bad.push('contrast ' + c.toFixed(1) + ': ' + n.nodeValue.trim().slice(0, 20)); }
        return [...new Set(bad)]; });
      const bgs = {};
      const w = await walkScreens(['dark', 'light'].flatMap(m => SC.map(s => s + '@' + m)), async x => { const [id, m] = x.split('@'); await mp.emulateMedia({ colorScheme: m });
        if (id === 'signin') { sessOff(); await mp.goto(BASE + '/console'); await mp.reload(); await mp.waitForSelector('#gin'); return; }
        await sessOn(ctx); await mp.goto(BASE + '/console' + (id === 'home' ? '' : id === 'card' ? '#d1' : '#/' + id)); await mp.reload(); await mp.waitForSelector('#app[data-screen="' + id + '"]'); await mp.waitForFunction(() => !/טוען/.test(document.querySelector('#app').innerText)); await mp.waitForTimeout(100);
        if (id === 'open') await mp.locator('#laterhead').click();
        if (id === 'journal') { await mp.locator('#dayall').click(); await mp.evaluate(() => document.querySelectorAll('#day details').forEach(d => { d.open = true; })); }      // #5125 every hour row, open
        if (process.env.SHOTS) { require('fs').mkdirSync(shotDir, { recursive: true }); await mp.screenshot({ path: path.join(shotDir, 'look-' + id + '-' + m + '-' + L.variant + '.png'), fullPage: true }); } },
      async x => { const m = x.split('@')[1]; bgs[m] = await mp.evaluate(() => getComputedStyle(document.body).backgroundColor); const b = await look(); return b.length ? b.slice(0, 6).join('; ') : true; });
      res.push(walkLine('#5123 the shared look holds on every screen, dark and light', w));
      ok('#5123 dark is the mockup\'s own background; light is a light one', bgs.dark === 'rgb(13, 15, 19)' && bgs.light !== bgs.dark, JSON.stringify(bgs)); await sessOn(ctx); }
    ok('#5123 no page error', me.length === 0, me.join('|')); await mp.close(); }
  await b.close(); srv.close();
  L.finish('console-' + L.variant, res);
})().catch(e => { console.log('FAIL crashed — ' + e.stack); console.log('RESULT console-' + L.variant + ' 0 1'); process.exit(1); });   // exit: an open browser or server never holds a crashed run
