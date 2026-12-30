// #3736 the console diary: EVERY journal event the PC pushes (POST /api/console/events, push key) is stored append-only in the console's own D1 table `events` (14 days);
// the read API (GET /api/console/events: session, journal key or console read key) filters, searches and pages; the diary screen (#/diary) uses it. Real worker, fake D1 (node:sqlite), real page in a browser.
// Run: tools/console/tests/run.sh (or `node diary.test.js desktop|phone` after it built the worker).
const L = require('./lib');
const path = require('path'), http = require('http'), fs = require('fs');
const { chromium } = L.playwright();
const { DatabaseSync } = require('node:sqlite');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
function fakeD1() {
  const db = new DatabaseSync(':memory:');
  const st = sql => { let a = []; return { bind(...x) { a = x; return this; },
    async run() { const r = db.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid), changes: r.changes } }; },
    async all() { return { results: db.prepare(sql).all(...a) }; },
    async first() { return db.prepare(sql).get(...a) || null; } }; };
  // #6164 like the real D1: a batch is ONE call and one transaction (a statement that fails rolls all of it back); failAt = the statement that fails (test)
  // #5998 like the real D1, one database: batches run one after another, never inside each other
  let turn = Promise.resolve();
  const tx = async list => { o.batches.push(list.length); db.exec('BEGIN'); try { const out = []; for (let i = 0; i < list.length; i++) { if (i === o.failAt) throw new Error('D1_ERROR'); out.push(await list[i].run()); } db.exec('COMMIT'); return out; } catch (e) { db.exec('ROLLBACK'); throw e; } };
  // #6167 failPack = the write of a push's row fails (test)
  const o = { db, batches: [], failAt: -1, failPack: false, prepare: sql => { const s = st(sql); if (/^INSERT INTO event_packs/.test(sql)) { const run = s.run; s.run = async () => { if (o.failPack) throw new Error('D1_ERROR'); return run(); }; } return s; }, exec: async sql => { db.exec(sql); },
    batch(list) { const r = turn.then(() => tx(list)); turn = r.catch(() => { }); return r; } };
  return o;
}
(async () => {
  const m = await L.worker();
  const D1 = fakeD1();
  const env = { DB: D1, CONSOLE_PUSH_KEY: 'pk', CONSOLE_READ_KEY: 'rk', JOURNAL_READ_KEY: 'jr', JOURNAL_ADD_KEY: 'ja', EVENTS_CACHE_S: 0 };
  const srv = http.createServer((q, r) => { const b = []; q.on('data', c => b.push(c)); q.on('end', async () => {
    const x = await m.default.fetch(new Request('http://' + q.headers.host + q.url, { method: q.method, headers: q.headers, body: q.method === 'GET' || q.method === 'HEAD' ? undefined : Buffer.concat(b) }), env);
    const hd = {}; x.headers.forEach((v, k) => { hd[k] = v; }); r.writeHead(x.status, hd); r.end(Buffer.from(await x.arrayBuffer())); }); }).listen(0);
  const BASE = 'http://localhost:' + srv.address().port;
  const NOW = Math.floor(Date.now() / 1000);
  const post = (body, key = 'pk') => fetch(BASE + '/api/console/events', { method: 'POST', headers: { 'x-console-key': key }, body: JSON.stringify(body) });
  const get = (qs = '', key = 'jr') => fetch(BASE + '/api/console/events' + (qs ? '?' + qs : ''), { headers: key ? { 'x-console-key': key } : {} });
  const rd = async (qs, key) => (await get(qs, key)).json();
  // the server's clock one day on (the worker runs in this process)
  const tomorrow = async f => { const real = Date.now; Date.now = () => real() + 86400e3; try { return await f(); } finally { Date.now = real; } };
  let seq = 0;
  const ev = (o = {}) => ({ id: 'e' + (++seq).toString().padStart(6, '0') + '-aaaa', t: NOW - 100 - seq, s: 'runner', v: 'info', e: 'work_started', c: 'c' + seq, ...o });
  // #6167 stored events = the events inside the pack rows, plus the old one-per-event rows
  const legacy = () => D1.db.prepare('SELECT COUNT(*) n FROM events').get().n;
  const packs = () => D1.db.prepare('SELECT COUNT(*) n FROM event_packs').get().n;
  const count = () => legacy() + D1.db.prepare('SELECT COALESCE(SUM(json_array_length(body)),0) n FROM event_packs').get().n;
  const part0 = fs.readFileSync(path.join(L.CON, 'console_part.js'), 'utf8');
  const dropGuards = () => D1.db.exec('DROP TRIGGER IF EXISTS events_keep_14d; DROP TRIGGER IF EXISTS event_packs_keep_14d');
  const guards = () => D1.db.exec(fs.readdirSync(path.join(L.CON, 'migrations')).filter(f => /0015_events|0024|0025/.test(f)).map(f => fs.readFileSync(path.join(L.CON, 'migrations', f), 'utf8')).join('\n'));
  const clear = () => { guards(); dropGuards(); D1.db.exec('DELETE FROM events; DELETE FROM event_packs; DELETE FROM con_events_day'); guards(); };
  // a row of the old one-per-event shape, as the deployed console stored it
  const oldRow = (o = {}) => { const e = ev(o); D1.db.prepare('INSERT INTO events(id,ts,source,project,kind,event,severity,worker,issue,cid,text,detail,icon) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)').run(e.id, e.t, e.s, e.p || null, o.kind || 'work', e.e, e.v, null, e.k || null, e.c, o.x || 'x', null, 'i-work'); return e; };

  // ---------- the push: append only, deduped by id ----------
  ok('push: no key, the read key, the journal key and a wrong key are refused (403), nothing stored', (await post({ events: [ev()] }, '')).status === 403 && (await post({ events: [ev()] }, 'rk')).status === 403 && (await post({ events: [ev()] }, 'jr')).status === 403 && (await post({ events: [ev()] }, 'ja')).status === 403 && count() === 0);
  ok('push: a PUT is 405 for the push door, a body that is not a batch is 400', (await fetch(BASE + '/api/console/events', { method: 'PUT', headers: { 'x-console-key': 'pk' }, body: '{}' })).status === 405 && (await post({ events: 'x' })).status === 400 && (await post([])).status === 400 && (await post({})).status === 400);
  { const batch = [ev({ e: 'work_started', k: 4242, ti: 'Fix the map', p: 'game' }), ev({ e: 'review_done', k: 4242, p: 'game' }), ev({ e: 'work_merged', k: 4242, ti: 'Fix the map', p: 'game', d: 'pr=4300' }), ev({ e: 'pc_down', s: 'watchdog', d: 'minutes=7', p: 'infra' })];
    const r1 = await (await post({ events: batch })).json();
    ok('push: a batch is stored, the answer counts added / duplicate / skipped', r1.ok === true && r1.added === 4 && r1.dup === 0 && r1.skipped === 0 && count() === 4, JSON.stringify(r1));
    const r2 = await (await post({ events: batch })).json();
    ok('push: the same batch again adds nothing (deduped by event id)', r2.added === 0 && r2.dup === 4 && count() === 4, JSON.stringify(r2));
    const r3 = await (await post({ events: [...batch, ev({ k: 7 })] })).json();
    ok('push: an overlap with new events adds only the new ones', r3.added === 1 && r3.dup === 4 && count() === 5, JSON.stringify(r3));
    ok('push: at most 200 events a batch (D1 write budget): 201 is 400, 200 is fine', (await post({ events: Array.from({ length: 201 }, () => ev()) })).status === 400 && (await post({ events: Array.from({ length: 200 }, () => ev()) })).status === 200 && count() === 205); }
  // #6167 the events of one push are ONE stored row (their list inside); a write that fails stores nothing and says so, the same push again stores all, once
  { const n0 = count(), p0 = packs(), five = Array.from({ length: 5 }, (_, i) => ev({ k: 6164, ti: 'Batch write ' + i, p: 'infra' })); D1.failPack = true;
    const bad = await post({ events: five }), after = [count(), packs()]; D1.failPack = false;
    const r = await (await post({ events: five })).json(), one = [count() - n0, packs() - p0, legacy()];
    const r2 = await (await post({ events: five })).json();
    const found = (await rd('issue=6164')).events, word = (await rd('q=' + encodeURIComponent('Batch write 4'))).events;
    ok('#6167 push: a write that fails is not a 200 and stores nothing', bad.status === 503 && after[0] === n0 && after[1] === p0, bad.status + ' ' + after);
    ok('#6167 push: 5 events are ONE row, none in the one-per-event table', r.added === 5 && one.join() === '5,1,0', JSON.stringify([r, one]));
    ok('#6167 push: the same push again adds nothing, no event and no row', r2.added === 0 && r2.dup === 5 && count() === n0 + 5 && packs() === p0 + 1, JSON.stringify(r2));
    ok('#6167 push: the search finds the events inside the row', found.length === 5 && word.length === 1 && word[0].id === five[4].id, JSON.stringify([found.length, word.length]));
    const twice = ev({}), d = await (await post({ events: [twice, twice] })).json();
    ok('#6167 push: the same event twice in one push is stored once', d.added === 1 && d.dup === 1, JSON.stringify(d));
    const far = await (await post({ events: [ev({ t: NOW + 2 * 86400 })] })).json();
    ok('#6167 push: an event days ahead of the server clock is skipped', far.added === 0 && far.skipped === 1, JSON.stringify(far)); }
  // append only: the table itself refuses an update, and a delete of a row younger than 14 days
  { let upd = 'no', del = 'no'; try { D1.db.exec("UPDATE event_packs SET body='[]'"); upd = 'yes'; } catch (e) { } try { D1.db.exec('DELETE FROM event_packs'); del = 'yes'; } catch (e) { }
    ok('append only: the table refuses UPDATE and a DELETE of a row younger than 14 days (triggers)', upd === 'no' && del === 'no' && count() === 211); }
  clear();
  // ---------- #6167 rows of the old shape stay where they are and read with the new ones ----------
  { const old = [oldRow({ t: NOW - 500, k: 71, x: 'old one', kind: 'merge' }), oldRow({ t: NOW - 300, k: 71, x: 'old two' }), oldRow({ t: NOW - 100, k: 72, x: 'old three' })];
    const fresh = [ev({ t: NOW - 400, k: 71, ti: 'New one' }), ev({ t: NOW - 200, k: 71, ti: 'New two', e: 'work_merged' })];
    const before = JSON.stringify(D1.db.prepare('SELECT rowid,* FROM events').all());
    await post({ events: [fresh[0]] }); await post({ events: [fresh[1]] });
    const all = (await rd('')).events.map(r => r.id);
    ok('#6167 old rows: old and new events read as one list, newest first', all.join() === [old[2], fresh[1], old[1], fresh[0], old[0]].map(e => e.id).join(), all.join());
    const pages = []; let cur = null; do { const j = await rd('limit=2' + (cur ? '&cursor=' + encodeURIComponent(cur) : '')); pages.push(...j.events.map(r => r.id)); cur = j.next; } while (cur && pages.length < 20);
    ok('#6167 old rows: paging walks across both, none twice, none missing', pages.join() === all.join(), pages.join());
    ok('#6167 old rows: a filter and a search find both', (await rd('issue=71')).events.length === 4 && (await rd('kind=merge')).events.length === 2 && (await rd('q=old')).events.length === 3);
    const again = await (await post({ events: [{ ...old[0] }] })).json();
    ok('#6167 old rows: an event stored in the old shape is a duplicate, not stored again', again.added === 0 && again.dup === 1 && count() === 5, JSON.stringify(again));
    ok('#6167 old rows: they are not rewritten', JSON.stringify(D1.db.prepare('SELECT rowid,* FROM events').all()) === before); }
  clear();
  // #6167 events that arrive late (older than rows stored before them) still read in time order, also across pages; search characters that JSON escapes are found
  { const times = [50, 900, 20, 700, 10, 800, 30], list = times.map((s, i) => ev({ t: NOW - s, k: 80, ti: 'Say "hi" \\ ' + i }));
    for (const e of list) await post({ events: [e] });
    const want = [...list].sort((a, b) => b.t - a.t).map(e => e.id), got = []; let cur = null;
    do { const j = await rd('issue=80&limit=2' + (cur ? '&cursor=' + encodeURIComponent(cur) : '')); got.push(...j.events.map(r => r.id)); cur = j.next; } while (cur && got.length < 20);
    ok('#6167 late events: newest first across rows and pages', got.join() === want.join(), got.join());
    ok('#6167 search: quotes and a backslash are found inside a row', (await rd('q=' + encodeURIComponent('"hi" \\ 3'))).events.length === 1); }
  clear();
  // retention: 14 days, dropped by the daily purge (the PC sends purge:true once a day)
  { for (const t of [NOW - 15 * 86400, NOW - 20 * 86400, NOW - 13 * 86400, NOW - 60, NOW - 14 * 86400 - 1800]) oldRow({ t });
    ok('retention: without purge nothing is dropped', count() === 5);
    const pr = await (await post({ events: [], purge: true })).json();
    ok('retention: purge:true drops the rows older than 14 days (+1 h) and keeps the rest', pr.ok === true && pr.purged === 2 && count() === 3 && D1.db.prepare('SELECT MIN(ts) m FROM events').get().m < NOW - 14 * 86400, JSON.stringify(pr));
    ok('retention: the purge keeps a 1 h margin (a row 30 min past 14 days is left for the next purge, the table never meets a clock a little apart)', D1.db.prepare('SELECT COUNT(*) n FROM events WHERE ts<?').get(NOW - 14 * 86400).n === 1);
    // #5818 one purge drops at most CON_EVT_PURGE rows, the oldest first (7 row writes each, of the account's 100,000 a day); the rest go with the next purge
    const cap = 2500, ins = D1.db.prepare("INSERT INTO events(id,ts,source,kind,event,severity,text) VALUES(?,?,'runner','work','x','info','x')"); clear();
    for (let i = 0; i < cap + 3; i++) ins.run('old' + i, NOW - 20 * 86400 + i);
    const p1 = await (await post({ events: [], purge: true })).json(), left = count(), min = D1.db.prepare('SELECT MIN(ts) m FROM events').get().m;
    const p2 = await (await post({ events: [], purge: true })).json();
    ok('retention #5818: a purge drops at most 2500 rows, the oldest first', p1.purged === cap && left === 3 && min === NOW - 20 * 86400 + cap, JSON.stringify([p1, left]));
    ok('#5998 purge: at most 2500 rows a UTC day, however many pushers ask', p2.purged === 0 && count() === 3, JSON.stringify([p2, count()]));
    // the next day the rest goes, also the last old-shape row (#6167: nothing is counted from it any more)
    const p3 = await tomorrow(async () => (await post({ events: [], purge: true })).json());
    ok('#5998 purge: the next UTC day takes the rest', p3.purged === 3 && count() === 0, JSON.stringify([p3, count()]));
    ok('retention: purge needs the push key too', (await post({ events: [], purge: true }, 'jr')).status === 403); }
  clear();
  // #6167 a row of one push goes when it was stored more than 14 days ago (+1 h); a younger one stays
  { const put = D1.db.prepare("INSERT INTO event_packs(id,day,dayn,bad,body) VALUES(?,0,1,0,'[]')");
    put.run((NOW - 15 * 86400) * 1000); put.run((NOW - 14 * 86400 - 1800) * 1000); await post({ events: [ev()] });
    const p = await (await post({ events: [], purge: true })).json();
    ok('#6167 retention: the purge drops the rows stored more than 14 days ago, not the margin or the new one', p.purged === 1 && packs() === 2, JSON.stringify([p, packs()])); }
  clear();
  // ---------- #5998 the daily cap is the server's, for all pushers together: 2000 of any severity, up to 2300 with warn / error / critical ----------
  { const many = (n, o = {}) => Array.from({ length: n }, () => ev(o));
    const send = async list => { const sum = { added: 0, dup: 0, skipped: 0, capped: 0 }; for (let i = 0; i < list.length; i += 200) { const r = await (await post({ events: list.slice(i, i + 200) })).json(); for (const k in sum) sum[k] += r[k]; } return sum; };
    const a = await send(many(1900, { s: 'pusher-a' })), b2 = await send(many(200, { s: 'pusher-b' }));
    ok('#5998 cap: two pushers together cannot store more than 2000 ordinary events in a UTC day', a.added === 1900 && b2.added === 100 && b2.capped === 100 && b2.dup === 0 && count() === 2000, JSON.stringify([a, b2, count()]));
    const w = await send([...many(100, { v: 'warn', s: 'pusher-a' }), ...many(100, { v: 'error', s: 'pusher-b' }), ...many(150, { v: 'critical', s: 'pusher-b' }), ...many(5)]);
    ok('#5998 cap: problem events go on up to 2300, never past; an ordinary one stays refused', w.added === 300 && w.capped === 55 && count() === 2300, JSON.stringify([w, count()]));
    const n = await tomorrow(() => send(many(2100)));
    ok('#5998 cap: the next UTC day starts at 0', n.added === 2000 && n.capped === 100 && count() === 4300, JSON.stringify([n, count()]));
    clear();
    for (const [v, max] of [['info', 2000], ['error', 2300]]) {
      await send(many(max - 1 - count(), { v }));
      const two = await Promise.all([post({ events: [ev({ v })] }), post({ events: [ev({ v })] })]).then(rs => Promise.all(rs.map(r => r.json())));
      ok('#5998 cap: two pushes at the same moment cannot both take the last free place of ' + max, two[0].added + two[1].added === 1 && two[0].capped + two[1].capped === 1 && count() === max, JSON.stringify([two, count()])); }
    clear();
    const first = many(1998); await send(first);
    const same = await send([first[0], first[1], ev({ v: 'loud' }), first[2]]);
    ok('#5998 cap: an id already stored is a duplicate, not a refusal', same.added === 0 && same.dup === 3 && same.skipped === 1 && same.capped === 0, JSON.stringify(same));
    const last = await send(many(3));
    ok('#5998 cap: a duplicate or a skipped row does not use up the day', last.added === 2 && last.capped === 1 && count() === 2000, JSON.stringify([last, count()]));
    const again = await send([first[5]]);
    ok('#5998 cap: a stored id pushed after the day is full is still a duplicate', again.dup === 1 && again.capped === 0, JSON.stringify(again)); }
  clear();
  // ---------- one plain sentence per event (the #3408 sentence builder), the chip kind ----------
  { const T = [
      [{ e: 'work_merged', k: 3736, ti: 'Console diary' }, 'merge', 'מוזג וחי באתר: Console diary'],
      [{ e: 'work_started', k: 3736, ti: 'Console diary' }, 'work', 'התחילה עבודה על Console diary'],
      [{ e: 'work_started', k: 3736 }, 'work', 'התחילה עבודה על משימה #3736'],
      [{ e: 'work_finished', k: 5 }, 'work', 'עובד סיים את משימה #5 והעביר לסקירה'],
      [{ e: 'test_result', k: 5, d: 'result=fail' }, 'work', 'הבדיקות של משימה #5 נכשלו'],
      [{ e: 'owner_question', k: 9 }, 'q', 'שאלה חדשה מחכה לך'],
      [{ e: 'restarted', d: 'what=control name=orch rc=0' }, 'restart', 'חלון בקרה orch הופעל מחדש'],
      [{ e: 'restarted', d: 'what=watchdog rc=3' }, 'restart', 'ההפעלה מחדש של המשגיח נכשלה'],
      [{ e: 'watchdog_outage', s: 'watchdog', d: 'minutes=7' }, 'restart', 'המשגיח לא פעל במשך 7 דקות וחזר לפעול'],
      [{ e: 'watchdog_outage', s: 'watchdog' }, 'restart', 'המשגיח הפסיק לפעול וחזר לפעול'],
      [{ e: 'pc_down', s: 'watchdog', d: 'minutes=7' }, 'restart', 'המחשב היה כבוי 7 דקות וחזר לפעול'],
      [{ e: 'incident_open', s: 'sos' }, 'prob', 'נפתחה בעיה שדורשת טיפול'],
      [{ e: 'something_new', v: 'error' }, 'prob', 'אירוע במערכת'],
      [{ e: 'something_new' }, '', 'אירוע במערכת'],
      [{ e: 'something_new', k: 8, ti: 'Title here' }, '', 'אירוע במערכת (Title here)'],
      [{ e: 'deploy_done' }, 'merge', 'האתר עודכן'] ];
    for (const [o] of T) await post({ events: [ev(o)] });
    const rows = (await rd('limit=100')).events; const by = i => rows.find(r => r.c === 'c' + (seq - T.length + 1 + i));
    const bad = T.map(([o, kind, tx], i) => { const r = by(i); return r && r.k === kind && r.x === tx ? null : (o.e + ' -> ' + JSON.stringify(r && [r.k, r.x])); }).filter(Boolean);
    ok('sentences: each event is ONE plain Hebrew sentence with its chip kind (#3408 wording)' + (bad.length ? ': ' + bad.join(' | ') : ''), bad.length === 0); }
  // drift guard: the chip of every template of the page's table is the chip the server stores
  { const src = fs.readFileSync(path.join(L.CON, 'console_page.html'), 'utf8'); const tbl = src.slice(src.indexOf('const EVT={'), src.indexOf('const EVP='));
    const pairs = [...tbl.matchAll(/^ (\w+):\['(\w+)'/gm)].map(x => [x[1], x[2]]); clear();
    for (const [name] of pairs) await post({ events: [ev({ e: name })] });
    const rows = (await rd('limit=100')).events; const wrong = pairs.filter(([name, chip]) => { const r = rows.find(x => x.e === name); return !r || r.k !== chip; }).map(x => x[0]);
    ok('sentences: the server sorts every event name of the page table into the same chip as the page (' + pairs.length + ' names)' + (wrong.length ? ': ' + wrong.join(',') : ''), pairs.length >= 25 && wrong.length === 0); }
  clear();
  // ---------- no play data, no kid name, no question text ----------
  { const bad = [ev({ d: 'answer=banana' }), ev({ d: 'text=what is 2+2' }), ev({ d: 'question=what is 2+2' }), ev({ d: 'kid_word=cat' }), ev({ d: 'mail=a.b@example.com' }), ev({ d: 'key=sk-abcdefghijkl1234' }), ev({ ti: 'call +972 54 123 4567' }), ev({ d: 'x'.repeat(101) }), ev({ ti: 'y'.repeat(81) }), ev({ d: 'line\nbreak' }), ev({ v: 'loud' }), ev({ id: 'bad id' }), ev({ t: 5 }), ev({ e: '' }), ev({ s: 'a'.repeat(65) })];
    const r = await (await post({ events: bad })).json();
    ok('privacy: events with a secret, an email, a phone, an answer / text / question / kid field, free text, or a bad shape are skipped, not stored', r.ok === true && r.added === 0 && r.skipped === bad.length && count() === 0, JSON.stringify(r));
    await post({ events: [ev({ e: 'owner_question', k: 9, d: 'gate=x' }), ev({ e: 'owner_answer', k: 9, d: 'via=console' })] });
    ok('privacy: a question or answer event keeps no detail at all (only its plain sentence)', D1.db.prepare("SELECT COUNT(*) n FROM event_packs p, json_each(p.body) e WHERE json_extract(e.value,'$[4]')='q' AND json_extract(e.value,'$[11]') IS NOT NULL").get().n === 0 && count() === 2); }
  clear();
  // ---------- the read API ----------
  { const rows = []; // 3 projects, sources, severities, issues; one per minute over the last 3 hours + a few older ones
    for (let i = 0; i < 260; i++) rows.push(ev({ t: NOW - 60 * (i + 1), s: i % 5 === 0 ? 'watchdog' : 'runner', p: i % 3 === 0 ? 'infra' : 'game', v: i % 50 === 7 ? 'warn' : 'info', e: i % 4 === 0 ? 'work_merged' : 'work_started', k: 1000 + (i % 40), ti: 'Task ' + (1000 + (i % 40)), c: 'cid-' + i }));
    for (let i = 0; i < 260; i += 200) await post({ events: rows.slice(i, i + 200) }); }
  ok('read: 260 stored', count() === 260);
  ok('read auth: no key / the push key / a wrong key = 403; the journal read key and the console read key = 200', (await get('', '')).status === 403 && (await get('', 'pk')).status === 403 && (await get('', 'nope')).status === 403 && (await get('', 'ja')).status === 403 && (await get('', 'jr')).status === 200 && (await get('', 'rk')).status === 200);
  ok('read auth: with the secret removed the old key is refused at once; a DELETE is 405', (await m.default.fetch(new Request(BASE + '/api/console/events', { headers: { 'x-console-key': 'jr' } }), { ...env, JOURNAL_READ_KEY: undefined })).status === 403 && (await fetch(BASE + '/api/console/events', { method: 'DELETE', headers: { 'x-console-key': 'jr' } })).status === 405);
  { const all = []; let cur = null, pages = 0, sizes = [];
    do { const j = await rd('limit=100' + (cur ? '&cursor=' + encodeURIComponent(cur) : '')); pages++; sizes.push(j.events.length); all.push(...j.events); cur = j.next; } while (cur && pages < 10);
    ok('paging: 260 rows come in pages of at most 100 (' + sizes + '), newest first, no row twice, none missing', pages === 3 && sizes.join() === '100,100,60' && new Set(all.map(r => r.id)).size === 260 && all.every((r, i) => i === 0 || r.t <= all[i - 1].t) && cur === null); }
  { const d = await rd(''); ok('paging: the default page is at most 100 rows and `next` is set when more exist', d.events.length <= 100 && d.events.length > 0 && typeof d.next === 'string' && d.api === 1); }
  { const e0 = (await rd('limit=1')).events[0];
    ok('read: a row carries id, time, source, project, kind, event, severity, worker, issue, cid, sentence, detail, icon', ['id', 't', 's', 'p', 'k', 'e', 'v', 'w', 'i', 'c', 'x', 'd', 'ic'].every(k => k in e0), JSON.stringify(e0)); }
  { const f = async qs => (await rd(qs + '&limit=100')).events;
    ok('filter project: only that project', (await f('project=infra')).every(r => r.p === 'infra') && (await f('project=infra')).length === 87 && (await f('project=game')).every(r => r.p === 'game'));
    ok('filter source', (await f('source=watchdog')).length === 52 && (await f('source=watchdog')).every(r => r.s === 'watchdog'));
    ok('filter kind (the chips)', (await f('kind=merge')).length === 65 && (await f('kind=merge')).every(r => r.k === 'merge') && (await f('kind=prob')).every(r => r.k === 'prob') && (await f('kind=prob')).length === 6);
    ok('filter severity', (await f('severity=warn')).length === 6 && (await f('severity=warn')).every(r => r.v === 'warn'));
    ok('filter issue', (await f('issue=1005')).length === 7 && (await f('issue=1005')).every(r => r.i === 1005));
    ok('filter from / to (epoch seconds, from included, to excluded)', (await f('from=' + (NOW - 600) + '&to=' + (NOW - 300))).map(r => r.t).sort().join() === [NOW - 600, NOW - 540, NOW - 480, NOW - 420, NOW - 360].join());
    ok('filters combine (AND)', (await f('project=infra&kind=merge&source=watchdog')).every(r => r.p === 'infra' && r.k === 'merge' && r.s === 'watchdog'));
    ok('search q: a task number finds the events of that task (also with a #)', (await f('q=1005')).length === 7 && (await f('q=%231005')).length === 7);
    ok('search q: a word finds the plain sentence (and the title in it)', (await f('q=' + encodeURIComponent('מוזג'))).length === 65 && (await f('q=Task%201007')).every(r => /Task 1007/.test(r.x)) && (await f('q=Task%201007')).length === 7);
    ok('search q: no match = an empty list, not an error; _ and % are plain characters', (await f('q=zzzz')).length === 0 && (await f('q=%25')).length === 0 && (await f('q=_')).length === 0);
    const none = await rd('q=zzzz'); ok('read: nothing found = {events: [], next: null}', Array.isArray(none.events) && none.events.length === 0 && none.next === null); }
  { const badq = ['from=x', 'from=-1', 'to=1.5', 'from=99999999999999', 'project=a%20b', 'project=' + 'p'.repeat(31), 'source=' + 'a'.repeat(65), 'source=a%20b', 'kind=nope', 'severity=loud', 'issue=abc', 'issue=0', 'issue=1234567890', 'q=', 'q=' + 'a'.repeat(61), 'q=%00x', 'cursor=garbage', 'cursor=1:', 'limit=0', 'limit=101', 'limit=abc', 'zz=1', 'from=10&to=5'];
    const st = []; for (const q of badq) st.push((await get(q)).status);
    ok('bad values get 400 (' + badq.length + ' cases): ' + st.join(','), st.every(s => s === 400));
    const j = await (await get('severity=loud')).json(); ok('a 400 says which value was bad and nothing else', j.error && /severity/.test(j.error)); }
  // 60 s cache: after the key check; the same query within 60 s costs no new read; a refused key never reaches the cache
  { const cenv = { ...env, EVENTS_CACHE_S: undefined }; const rq = (qs, key = 'jr') => m.default.fetch(new Request(BASE + '/api/console/events?' + qs, { headers: { 'x-console-key': key } }), cenv);
    clear(); await post({ events: [ev({ k: 61 })] });
    const a = await rq('q=61'), aj = await a.json(); await post({ events: [ev({ k: 61 })] }); const b = await rq('q=61'), bj = await b.json();
    ok('cache: the same query within 60 s answers from the cache (a new row is not there yet), and says so', aj.events.length === 1 && bj.events.length === 1 && b.headers.get('x-events-cache') === 'hit' && a.headers.get('x-events-cache') !== 'hit');
    const c = await (await rq('q=61&limit=50')).json(); ok('cache: another query is its own entry (it sees the new row)', c.events.length === 2);
    ok('cache: a refused key never gets a cached answer', (await rq('q=61', 'nope')).status === 403);
    const off = await m.default.fetch(new Request(BASE + '/api/console/events?q=61', { headers: { 'x-console-key': 'jr' } }), env); ok('cache: EVENTS_CACHE_S=0 turns it off (tests)', (await off.json()).events.length === 2); }
  // the live check in miniature: a search for a merged issue number finds its start, review and merge events
  clear();
  { const n = 4242; await post({ events: [ev({ e: 'work_started', k: n, ti: 'Fix the map' }), ev({ e: 'review_done', k: n }), ev({ e: 'work_merged', k: n, ti: 'Fix the map' }), ev({ e: 'work_started', k: 99 })] });
    const r = (await rd('q=' + n)).events; ok('search: a merged issue number finds its start, review and merge events (and no other issue)', r.length === 3 && ['work_started', 'review_done', 'work_merged'].every(e => r.some(x => x.e === e)) && r.every(x => x.i === n)); }
  // the chip (kind) and project filters read through their own (column, ts) index (the budget counts on it); migration, CON_SQL and the query plan say the same
  { const mig = fs.readFileSync(path.join(L.CON, 'migrations', '0015_events.sql'), 'utf8'), part = fs.readFileSync(path.join(L.CON, 'console_part.js'), 'utf8');
    const has = (t, n, c) => t.includes('CREATE INDEX IF NOT EXISTS ' + n + ' ON events(' + c + ');');
    ok('indexes: events(kind,ts) and events(project,ts) are in the migration and in CON_SQL', has(mig, 'events_kind_ts', 'kind,ts') && has(mig, 'events_project_ts', 'project,ts') && has(part, 'events_kind_ts', 'kind,ts') && has(part, 'events_project_ts', 'project,ts'));
    const plan = q => D1.db.prepare('EXPLAIN QUERY PLAN ' + q).all().map(r => r.detail).join(' | ');
    const pk = plan("SELECT id FROM events WHERE kind='merge' ORDER BY ts DESC,id DESC LIMIT 101"), pp = plan("SELECT id FROM events WHERE project='game' AND ts>=1 ORDER BY ts DESC,id DESC LIMIT 101");
    ok('indexes: events(severity,ts) (the warn+ read of the factory API and the severity pages) is in the migration and in CON_SQL', has(mig, 'events_sev_ts', 'severity,ts') && has(part, 'events_sev_ts', 'severity,ts'));
    const psv = plan("SELECT id FROM events WHERE severity IN ('warn','error') AND ts>=1 ORDER BY ts DESC,id DESC LIMIT 120");
    ok('indexes: a warn+ read uses the severity index, not a walk of all events', /events_sev_ts/.test(psv), psv);
    ok('indexes: a chip filter and a project filter are answered from their index, not a scan of the table', /events_kind_ts/.test(pk) && /events_project_ts/.test(pp), pk + ' / ' + pp); }
  // #6167 the factory read over pushed rows: the same answer (48 h, newest first, filters; old warnings past the newest 200 stay)
  { clear(); const fenv = { ...env, FACTORY_READ_KEY: 'fk', FACTORY_CACHE_S: 0 };
    const F = async q => (await m.default.fetch(new Request(BASE + '/api/console/factory' + q, { headers: { 'x-console-key': 'fk' } }), fenv)).json();
    await post({ events: [ev({ t: NOW - 40 * 3600, e: 'incident_open', v: 'error', k: 7, p: 'infra', d: 'reason=x' }), ev({ t: NOW - 39 * 3600, e: 'incident_resolved', k: 7 }), ev({ t: NOW - 50 * 3600, e: 'too_old', v: 'error' })] });
    oldRow({ t: NOW - 38 * 3600, v: 'warn', kind: 'prob' });
    for (let i = 0; i < 205; i++) await post({ events: [ev({ t: NOW - 60 - i })] });
    const g = (await F('')).events, names = g.items.map(x => x.e);
    ok('#6167 factory: the newest 200 plus every warning and incident row of 48 h, newest first', g.items.length === 203 && names.includes('incident_open') && names.includes('incident_resolved') && !names.includes('too_old') && g.items.every((x, i) => i === 0 || x.t <= g.items[i - 1].t) && Number.isInteger(g.routine_from), JSON.stringify([g.items.length, g.routine_from]));
    const inc = g.items.find(x => x.e === 'incident_open');
    ok('#6167 factory: an item from a row carries the same fields', inc.k === 7 && inc.p === 'infra' && inc.v === 'error' && inc.d === 'reason=x' && !('w' in inc), JSON.stringify(inc));
    ok('#6167 factory: the severity filter', (await F('?severity=warn')).events.items.length === 1); }

  // the D1 budget: constants in the worker are the ones d1_budget.json states
  { const part = fs.readFileSync(path.join(L.CON, 'console_part.js'), 'utf8'), bud = JSON.parse(fs.readFileSync(path.join(L.CON, '..', 'runner', 'd1_budget.json'), 'utf8')).events || {};
    const c = n => Number(new RegExp(n + '=(\\d+)').exec(part)[1]);
    ok('budget: the worker limits (batch, page, days kept, cache) are the ones written in d1_budget.json', bud.batch === c('CON_EVT_BATCH') && bud.page === c('CON_EVT_PAGE') && bud.keep_days === c('CON_EVT_KEEP_DAYS') && bud.cache_s === c('CON_EVT_CACHE_S'), JSON.stringify([bud, c('CON_EVT_BATCH')])); }

  // ---------- the diary screen (#/diary), a real browser ----------
  clear();
  const SESS = 'b2'.repeat(32), SESSH = require('crypto').createHash('sha256').update(SESS).digest('hex');
  const hrS = h => NOW - (NOW % 3600) - h * 3600;      // the start of an hour, h hours ago
  { const rows = [];
    for (let i = 0; i < 70; i++) rows.push(ev({ t: hrS(1) + (i % 50), e: 'work_started', k: 2000 + i, ti: 'Item ' + (2000 + i), p: 'game', c: 'p-' + i }));
    rows.push(ev({ t: hrS(3) + 5, e: 'work_started', k: 4242, ti: 'Fix the map', p: 'game' }), ev({ t: hrS(3) + 9, e: 'review_done', k: 4242, p: 'game' }), ev({ t: hrS(2) + 3, e: 'work_merged', k: 4242, ti: 'Fix the map', p: 'game' }));
    rows.push(ev({ t: hrS(2) + 9, e: 'incident_open', s: 'sos', v: 'error', p: 'infra', d: 'reason=stuck' }), ev({ t: hrS(2) + 20, e: 'pc_down', s: 'watchdog', d: 'minutes=7', p: 'infra' }), ev({ t: hrS(30), e: 'work_merged', k: 3000, ti: 'Old merge', p: 'infra' }));
    for (let i = 0; i < rows.length; i += 200) await post({ events: rows.slice(i, i + 200) }); }
  const b = await chromium.launch();
  {
    const ctx = await b.newContext({ ...L.VIEWPORT, locale: 'he-IL', timezoneId: 'Asia/Jerusalem' }); const pg = await ctx.newPage(); const errs = []; pg.on('pageerror', e => errs.push(e.message));
    D1.db.prepare('INSERT OR REPLACE INTO con_sessions(hash,at,exp) VALUES(?,?,?)').run(SESSH, Date.now(), Date.now() + 30 * 864e5);
    await ctx.addCookies([{ name: 'con_sess', value: SESS, url: BASE, httpOnly: true, secure: false, sameSite: 'Strict' }]);
    const reqs = []; pg.on('request', r => { if (/\/api\/console\/events/.test(r.url())) reqs.push(new URL(r.url()).searchParams); });
    await pg.goto(BASE + '/console'); await pg.waitForSelector('#app[data-screen]');
    await pg.evaluate(() => go('diary')); await pg.waitForSelector('#app[data-screen="diary"]'); await pg.waitForSelector('#drows .row, #dempty, #derr');
    const rowsN = () => pg.locator('#drows details.row').count(), txt = () => pg.locator('#app').innerText();
    ok('diary: the screen has its own title, a search box, the chips of the journal, a project row and a date range', (await pg.locator('#h').innerText()) === 'חיפוש ביומן' && await pg.locator('#dq[type=search]').count() === 1 && (await pg.locator('#dchips button').allInnerTexts()).join() === 'הכול,בעיות,מיזוגים,עובדים,שאלות,הפעלות מחדש' && (await pg.locator('#dproj button').allInnerTexts()).join() === 'כל הפרויקטים,המשחק,המערכת' && await pg.locator('#dfrom[type=date]').count() === 1 && await pg.locator('#dto[type=date]').count() === 1, (await pg.locator('#dchips button').allInnerTexts()).join());
    ok('diary: no sideways scroll at this width, every button and field at least 44 px high', await pg.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1 && [...document.querySelectorAll('#dchips button, #dproj button, #dq, #dfrom, #dto')].every(x => x.getBoundingClientRect().height >= 43.5)));
    if (process.env.SHOTS) { fs.mkdirSync(L.SHOTDIR, { recursive: true }); await pg.screenshot({ path: path.join(L.SHOTDIR, 'diary-' + L.variant + '.png'), fullPage: true }); }
    ok('diary: Hebrew, right to left', await pg.evaluate(() => document.documentElement.dir === 'rtl' || getComputedStyle(document.body).direction === 'rtl'));
    ok('diary: the first page is 50 rows, a "more" button is there', await rowsN() === 50 && await pg.locator('#dmore').count() === 1, String(await rowsN()));
    ok('diary: rows are grouped by hour (a header per hour), each row is time + one plain sentence', await pg.locator('#drows .hour').count() >= 1 && /^\d{1,2}:\d{2}/.test(await pg.locator('#drows details.row .tm').first().innerText()) && /התחילה עבודה על/.test(await pg.locator('#drows details.row .tx').first().innerText()));
    await pg.locator('#dmore').click(); await pg.waitForFunction(() => document.querySelectorAll('#drows details.row').length > 50);
    ok('diary: rows from different hours get their own hour header', await pg.locator('#drows .hour').count() >= 3);
    ok('diary: "more" pages on (the next rows are added, none twice) and the button goes when the end is reached', await rowsN() === 76 && await pg.locator('#dmore').count() === 0, String(await rowsN()));
    // tap = the event's details
    { const first = pg.locator('#drows details.row').first(); await first.locator('summary').click();
      const t = await first.innerText(); ok('diary: a tap on a row opens its details (time, source, task, worker, id, raw event name, severity)', /מקור/.test(t) && /משימה/.test(t) && /מזהה/.test(t) && /work_started/.test(t) && /חומרה/.test(t), t); }
    // search by a merged issue number
    await pg.fill('#dq', '4242'); await pg.waitForFunction(() => document.querySelectorAll('#drows details.row').length === 3);
    ok('diary: a search for a merged issue number finds its start, review and merge events', (await pg.locator('#drows .tx').allInnerTexts()).join('|').includes('מוזג וחי באתר') && (await pg.locator('#drows .tx').allInnerTexts()).join('|').includes('הסקירה של') && (await pg.locator('#drows .tx').allInnerTexts()).join('|').includes('התחילה עבודה'));
    ok('diary: the search sent q and nothing the user did not choose (no from / to / kind)', reqs.some(r => r.get('q') === '4242' && !r.has('kind') && !r.has('from') && !r.has('project')));
    // chips
    await pg.fill('#dq', ''); await pg.waitForFunction(() => document.querySelectorAll('#drows details.row').length > 3);
    await pg.locator('#dchips button[data-c=prob]').click(); await pg.waitForFunction(() => document.querySelectorAll('#drows details.row').length === 1);
    ok('diary: the chip "בעיות" shows only problems and is marked pressed', /נפתחה בעיה/.test(await txt()) && await pg.locator('#dchips button[data-c=prob]').getAttribute('aria-pressed') === 'true' && reqs.some(r => r.get('kind') === 'prob'));
    await pg.locator('#dchips button[data-c=restart]').click(); await pg.waitForFunction(() => document.querySelectorAll('#drows details.row').length === 1 && /כבוי/.test(document.querySelector('#drows').innerText));
    await pg.locator('#dchips button[data-c=all]').click(); await pg.waitForFunction(() => document.querySelectorAll('#drows details.row').length > 5);
    // project row
    await pg.locator('#dproj button[data-p=infra]').click(); await pg.waitForFunction(() => document.querySelectorAll('#drows details.row').length === 3);
    ok('diary: the project row filters (infra: the incident, the PC gap and the old merge)', reqs.some(r => r.get('project') === 'infra') && await pg.locator('#dproj button[data-p=infra]').getAttribute('aria-pressed') === 'true');
    await pg.locator('#dproj button[data-p=""]').click(); await pg.waitForFunction(() => document.querySelectorAll('#drows details.row').length > 5);
    // date range: the day of the old merge (30 h ago) only
    { const ymd = new Date((hrS(30) + 100) * 1000).toLocaleDateString('sv-SE', { timeZone: 'Asia/Jerusalem' });
      await pg.fill('#dfrom', ymd); await pg.fill('#dto', ymd); await pg.waitForFunction(() => document.querySelectorAll('#drows details.row').length >= 1 && /Old merge/.test(document.querySelector('#drows').innerText));
      const rq = reqs.filter(r => r.has('from') && r.has('to')).pop();
      ok('diary: the date range sends from (start of the first day) and to (end of the last day) and shows that day', rq && Number(rq.get('to')) - Number(rq.get('from')) === 86400 && /Old merge/.test(await txt()), rq && rq.toString());
      await pg.fill('#dfrom', ''); await pg.fill('#dto', ''); await pg.waitForFunction(() => document.querySelectorAll('#drows details.row').length > 5); }
    // #3862.9 a title with markup is shown as text, never as an element
    await post({ events: [ev({ e: 'work_started', k: 5151, ti: '<img id="inj" src=x> קוד', p: 'game', c: 'esc-1' })] });
    await pg.fill('#dq', '5151'); await pg.waitForFunction(() => document.querySelectorAll('#drows details.row').length === 1);
    ok('diary: a title with markup is escaped (the text shows, no element is made)', (await pg.locator('#drows .tx').innerText()).includes('<img id="inj"') && (await pg.locator('#drows #inj, #drows img').count()) === 0, await pg.locator('#drows').innerHTML());
    // nothing found
    await pg.fill('#dq', 'zzzz'); await pg.waitForSelector('#dempty');
    ok('diary: nothing found says "אין אירועים שמתאימים למסנן"', /אין אירועים שמתאימים למסנן/.test(await pg.locator('#dempty').innerText()) && await rowsN() === 0);
    await pg.fill('#dq', '');
    ok('diary: no page error', errs.length === 0, errs.join('|'));
    // the journal screen has ONE way in
    await pg.evaluate(() => go('journal')); await pg.waitForSelector('#app[data-screen="journal"]'); await pg.waitForTimeout(300);
    ok('diary: the journal screen has one button to the diary', await pg.locator('#app button[data-go=diary]').count() === 1);
    // a failed read says so
    await pg.route('**/api/console/events*', r => r.fulfill({ status: 500, body: '{}' })); await pg.evaluate(() => go('diary')); await pg.waitForSelector('#derr');
    ok('diary: a failed read says so (not an empty list)', /לא הצלחתי לקרוא את היומן/.test(await pg.locator('#derr').innerText()));
    // the diary search keeps to the server's 60 characters
    ok('diary: the search box stops at 60 characters (the read API refuses a longer search)', await pg.locator('#dq').getAttribute('maxlength') === '60');
    // an event with no task: "משימה: לא ידועה" (feminine, like משימה) in the diary AND in the journal row
    { const page = fs.readFileSync(path.join(L.CON, 'console_page.html'), 'utf8');
      ok('wording: both detail lines (journal row, diary row) say "משימה: לא ידועה", never the masculine form', (page.match(/'משימה: לא ידועה'\)/g) || []).length === 2 && !/משימה: לא ידוע'/.test(page));
      clear(); await post({ events: [ev({ e: 'pc_down', s: 'watchdog', t: NOW - 30, d: 'minutes=3', p: 'infra' })] });
      await pg.route('**/api/console/events*', r => r.continue()); await pg.unroute('**/api/console/events*');
      await pg.evaluate(() => go('journal')); await pg.waitForSelector('#app[data-screen="journal"]'); await pg.evaluate(() => go('diary')); await pg.waitForSelector('#drows details.row');
      await pg.locator('#drows details.row summary').first().click();
      ok('diary: the details of an event with no task say "משימה: לא ידועה"', /משימה: לא ידועה/.test(await pg.locator('#drows details.row .more').first().innerText())); }
    // the sentences: the server's sentence for every template is the sentence the page's own table (evInfo, #3408) writes, not only the same chip
    { const names = ['work_intake', 'work_started', 'worker_up', 'worker_gone', 'worker_queued', 'workers_unknown', 'work_finished', 'work_held', 'work_resumed', 'work_ended', 'test_result', 'ci_result', 'review_done', 'lane_started', 'lane_freed', 'lanes_changed', 'work_merged', 'pr_merged', 'run_usage', 'provider_moved', 'provider_stuck', 'owner_question', 'owner_answer', 'restarted', 'pc_down', 'poller_exit', 'poller_replaced', 'incident_open', 'incident_owner', 'incident_action', 'incident_resolved', 'incident_repeated', 'deploy_done', 'incident_other', 'brand_new_event'];
      const src = fs.readFileSync(path.join(L.CON, 'console_page.html'), 'utf8'), tbl = src.slice(src.indexOf('const EVT={'), src.indexOf('const EVP=')), keys = [...tbl.matchAll(/^ (\w+):\['/gm)].map(x => x[1]);
      ok('sentences: the fixture covers every template of the page table', keys.every(k => names.includes(k)), keys.filter(k => !names.includes(k)).join());
      // #5709 a value in an event's details is text, never page code: every template, every field a template reads, with a tag in it
      const hot = await pg.evaluate(ns => { const X = '<img/src=x>', d = ['from', 'to', 'why', 'name', 'what', 'role', 'result', 'rc', 'minutes'].map(k => k + '=' + X).join(' '), box = document.createElement('div'), out = [];
        for (const e of ns) for (const dd of [d, d.replace('what=' + X, 'what=control')]) { box.innerHTML = evInfo({ e, s: 's', v: 'info', c: 'c', k: 7, d: dd }).tx; if (box.querySelector(':not(bdi)')) out.push(e); } return out; }, names);
      ok('#5709 sentences: no template puts a detail value into the page as code', hot.length === 0, hot.join());
      const variants = []; for (const n of names) for (const k of [null, 7]) variants.push({ e: n, k });
      for (const d of ['result=fail', 'result=pass', 'result=other']) variants.push({ e: 'test_result', k: 7, d });
      for (const d of ['result=green', 'result=red']) variants.push({ e: 'ci_result', k: 7, d });
      for (const d of ['what=control name=orch rc=0', 'what=control rc=2', 'what=watchdog rc=0', 'what=watchdog rc=1', 'what=poller rc=0', 'rc=1', 'what=other']) variants.push({ e: 'restarted', d });
      for (const d of ['minutes=7', 'x=1']) variants.push({ e: 'pc_down', d });
      for (const d of ['from=codex to=claude why=limit', 'from=claude to=codex', 'to=x why=odd']) variants.push({ e: 'provider_moved', k: 7, d });
      for (const d of ['role=reviewer', 'role=fix', 'role=odd']) variants.push({ e: 'run_usage', k: 7, d });
      for (const sv of ['warn', 'error']) variants.push({ e: 'brand_new_event', k: 7, v: sv });
      clear(); const fx = variants.map(o => ev(o)); for (let i = 0; i < fx.length; i += 100) await post({ events: fx.slice(i, i + 100) });
      const got = new Map((await rd('limit=100')).events.concat((await rd('limit=100&cursor=' + encodeURIComponent((await rd('limit=100')).next || 'x:x'))).events || []).map(r => [r.id, r]));
      const mine = await pg.evaluate(fx => fx.map(e => { const I = evInfo({ e: e.e, s: e.s, v: e.v, c: e.c, k: e.k, d: e.d }); return { id: e.id, tx: I.tx.replace(/<[^>]*>/g, ''), cat: I.cat }; }), fx.map(e => ({ id: e.id, e: e.e, s: e.s, v: e.v, c: e.c, k: e.k, d: e.d })));
      const bad = mine.filter(m => !got.has(m.id) || got.get(m.id).x !== m.tx || got.get(m.id).k !== m.cat).map(m => m.id + ': page "' + m.tx + '" / server "' + (got.get(m.id) || {}).x + '"');
      ok('sentences: the server writes the SAME sentence (and chip) as the page table for ' + fx.length + ' events, every template and its variants' + (bad.length ? ': ' + bad.slice(0, 3).join(' | ') : ''), fx.length >= 60 && bad.length === 0); }
    await ctx.close(); }
  await b.close(); srv.close();
  L.finish('diary-' + L.variant, res);
})().catch(e => { console.log('FAIL crashed — ' + e.stack); console.log('RESULT diary-' + L.variant + ' 0 1'); process.exit(1); });
