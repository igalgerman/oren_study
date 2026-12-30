// node test_board.mjs : synthetic fixtures, no network (#1119)
import { layout, STALE_S, visual, visualStats, ageHe, tipText, wrapHe, wrapPx, textPx } from './board.js'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, writeFileSync, readFileSync, readdirSync, existsSync, mkdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { pathToFileURL } from 'node:url'
import path from 'node:path'
import assert from 'node:assert/strict'

const now = 1_800_000_000
const real = Math.floor(Date.now() / 1000)
// all names and numbers are made up (#1233: the design source is private)
const hrow = (key, label, state, text) => ({ key, label, state, text, since: now - 300, since_local: '14:00' })   // #3401
const HEALTH_OK = [hrow('main_tests', 'בדיקות הענף הראשי', 'ok', 'הבדיקות עוברות'), hrow('deploy', 'הפריסה האחרונה', 'ok', 'הפריסה הצליחה'), hrow('this_pc', 'המחשב הזה', 'ok', 'המחשב פעיל'),
  hrow('game_site', 'אתר המשחק', 'ok', 'האתר תואם'), hrow('usage', 'קריאת השימוש', 'ok', 'השימוש מתעדכן'), hrow('no_worker', 'עובד כשיש עבודה', 'ok', 'יש עובדים')]
const withRow = (key, state, text) => HEALTH_OK.map(r => r.key === key ? { ...r, state, text } : r)
const tl = (key, value, why, unknown = false) => ({ key, value, why, at: now - 20, at_local: '14:04', unknown })
const part = (k, n, reasons = [], items = []) => ({ n, reasons, items })
const hist = Array.from({ length: 96 }, (_, i) => ({ at: now - (95 - i) * 900, at_local: `${String(i % 24).padStart(2, '0')}:00`, running: i < 10 ? null : i < 60 ? 2 : i < 70 ? 0 : 1, allowed: 3, can_start: i < 70 && i >= 60 ? 4 : 0, blocked: 1, merges: 0, problem: 0, unknown: i < 10 ? 1 : 0 }))
const full = {
  at: now - 5, at_local: '14:05', repo_url: 'https://github.com/o/r', input_at: { lanes: now - 10, github: now - 100, usage: now - 20, ci: now - 30 },
  counts: { working: 2, allowed: 3, can_start: 7 }, why_no_more: 'השלישי מתחיל בתוך 2 דקות: עובד סיים ב-10:41.',
  tiles: [tl('needs_you', 3, '3 פתוחים: 1 אישורי מיזוג, 2 שאלות; הוותיק מחכה 40 דקות'), tl('workers', '2 מתוך 3', '2 עובדים, 3 מותרים (לפי תקציב השבוע). השלישי מתחיל בתוך 2 דקות.'), tl('can_start', 7, '7 מוכנות עכשיו; 5 חסומות, 3 מחכות לך'),
    tl('done_today', 9, 'אתמול 7; מיזוג אחרון 13:50'), tl('health', 1, 'בדיקות הענף הראשי: הבדיקה נכשלה'), tl('week', 62, 'בקצב (צפי 80% באיפוס)')],
  owner_q: 3, owner_qs: [{ text: 'להעלות את התקרה?\nעוד שורה', en: '', window: '#31', url: 'https://github.com/x/y/issues/1#c1', title: '', merge: false, since: now - 2400 },
    { text: 'אישור מיזוג #32', en: '', window: '#32', url: 'https://github.com/x/y/issues/2#c2', title: 'Fix the voice', merge: true, since: now - 600 }, { text: '', en: '', window: '', url: '', title: '', merge: false, since: null }],
  running: [{ n: 101, title: 'Calm the board', url: 'https://github.com/o/r/issues/101', state: 'running', pr: null, since: now - 720 },
    { n: 102, title: 'A very long title for the second running task that must be cut short', url: 'https://github.com/o/r/issues/102', state: 'review', pr: { n: 55, url: 'https://github.com/o/r/pull/55' }, since: null }], done: [],
  work: { total: 21, parts: { working: part('working', 2, [{ why: 'סוכן עובד עליה', n: 2 }]), can_start: part('can_start', 7, [{ why: 'מוכנה, מחכה לנתיב פנוי', n: 7 }], [{ n: 21, title: 'First ready', why: 'מוכנה, מחכה לנתיב פנוי', p: 'P1' }, { n: 22, title: 'Second ready', why: 'מוכנה', p: null }]),
    waits_for_you: part('waits_for_you', 3, [{ why: 'מחכה להחלטה שלך', n: 3 }]), blocked: part('blocked', 5, [{ why: 'מחכה ל-#9 משהו', n: 3 }, { why: 'נכשלה פעמיים', n: 2 }]), parked: part('parked', 4, [{ why: 'נדחתה בכוונה (later)', n: 4 }]) },
    split: { todo: { can_start: { n: 7, why: [{ why: 'מוכנה, מחכה לעובד פנוי', n: 7 }] }, waits_for_you: { n: 2, why: [{ why: 'מחכה להחלטה שלך', n: 2 }] }, blocked: { n: 3, why: [{ why: 'מחכות למשימה אחרת', n: 2 }, { why: 'נכשלה פעמיים', n: 1 }] }, parked: { n: 4, why: [{ why: 'סומנו לאחר כך', n: 4 }] } }, game: 5, now: 2, built: { verifying: 1, blocked: 2 } } },
  health: withRow('main_tests', 'failing', 'הבדיקה נכשלה בענף הראשי'), health_check: { reds: [] }, agent_alarms: { count: 4, items: [{ name: 'שימוש נמוך', since: now - 3600, since_local: '09:30', who: 'orchestrator', quiet: false }] },
  history: hist, topics: [{ id: 'console', title: 'Console', status: 'ok', tone: 'plain', url: 'https://github.com/o/r/console', stale: false, needs_owner: false }] }
const topics = [
  { id: 'game', title: 'Game', status: '2 PRs and 4 issues open', tone: 'plain', url: 'https://github.com/o/r', stale: false, age_min: null, needs_owner: false },
  { id: 'console', title: 'Console', status: 'stale: no update for 20 min (last: mirror ok)', tone: 'unknown', url: '', stale: true, age_min: 20, needs_owner: false },
  { id: 'other', title: 'Other', status: 'no status pushed yet', tone: 'unknown', url: 'http://not-https.test', stale: false, age_min: null, needs_owner: false },
  { id: 'factory', title: 'Factory', status: 'stuck: pull requests wait', tone: 'stuck', url: 'https://github.com/o/r', stale: false, age_min: null, needs_owner: true }]
const agentsLive = []
const unknownBoard = { at: now, at_local: '14:05', owner_q: null, owner_qs: null, running: null, work: null, health: null, agent_alarms: null, history: null, tiles: null, counts: null, topics: null, credit: null }
const L = (b = full, ui) => layout(b, now, ui)
const fold = (l, id) => l.panel.folds.find(f => f.id === id)
const sum = f => f.summary.map(x => x.t).join(' ')
const flat = x => JSON.stringify(x)
const tile = (l, k) => l.panel.tiles.find(x => x.key === k)
const shipped = () => JSON.stringify({ id: 'root', type: 'column', children: [
  { id: 'work-body', type: 'row', children: [{ id: 'sidebar', type: 'block', size: { px: 268 }, content: { mod: 'agents' } }, { id: 'main', type: 'block', content: { mod: 'terminals' } }] }] }, null, 2)
let n = 0; const t = (name, fn) => { fn(); n++; console.log('ok', name) }
const LATIN = /[A-Za-z]/
const OPEN_UI = { open: { health: true, tasks: true, budget: true, later: true }, area: 'dot', hidden: {} }

// #3409 (fallback: step 0, the parent-process proof, needs the PC, so the dialog SHOWS the card and every button opens that exact card in the console)
const CON = 'https://console.test/console#'   // made-up console address
const QD = [{ key: 'k1', console: CON + 'k1', text: 'להעלות את התקרה? 1) כן (מומלץ) 2) לא\nעוד שורה של פרטים', en: '', window: '#31', url: 'https://github.com/x/y/issues/1#c1', title: '', merge: false, since: now - 2400,
    why: { why: 'התקרה נמוכה מדי', why_you: 'כסף או מגבלת תשלום', keep: 'money', blocks: { n: 2, titles: ['#5 משהו', '#6 עוד'] } } },
  { key: 'k2', console: CON + 'k2', text: 'אישור מיזוג: PR #32 - תיקון. בדיקה עצמאית: PASS. בדיקות אוטומטיות: עברו. 1) אשר מיזוג 2) לא עכשיו', en: '', window: '#32', url: 'https://github.com/x/y/issues/2#c2', title: 'Fix the voice', merge: true, since: now - 600 },
  { text: 'שאלה בלי כפתורים', en: '', window: '', url: '', title: '', merge: false, since: null }]
const DB = { ...full, owner_q: 3, owner_qs: QD }

// ---- the panel model (#3954): one object per section, in the order of the approved mockup
t('3602: a tile never says no data while it ever had a value: a stale value or the last value of an unknown tile is shown grey with its age; no data only when there never was one', () => {
  const old = now - 7200, tiles = b => L(b).panel.tiles
  const w = tile(L({ ...full, tiles: full.tiles.map(x => x.key === 'week' ? { ...x, stale: true, at: old } : x) }), 'week'); assert.equal(w.value, '62%'); assert.equal(w.tone, 'mute'); assert.equal(w.sub, 'לפני 2 שעות'); assert.ok(w.hover.includes('הנתון ישן'), w.hover)
  const last = { ...full, tiles: full.tiles.map(x => ({ ...x, value: null, unknown: true, why: 'לא ידוע מאז 12:00: אין נתון', last: { value: x.key === 'workers' ? '2 מתוך 3' : 7, why: 'הערך האחרון', at: old, at_local: '12:00' } })) }
  assert.deepEqual(tiles(last).map(x => x.value), ['7', '2', '7', '7', '7', '7%'], 'every tile shows its last value'); assert.ok(tiles(last).every(x => x.tone === 'mute' && x.sub === 'לפני 2 שעות'))
  assert.ok(tiles({ ...full, tiles: full.tiles.map(x => ({ ...x, value: null, unknown: true })) }).every(x => x.value === 'אין נתון' && x.tone === 'unknown'), 'no value ever = no data')
  const shapes = { fresh: full, stale: { ...full, tiles: full.tiles.map(x => ({ ...x, stale: true, at: old })) }, last }
  const empty = []; for (const [name, b] of Object.entries(shapes)) for (const x of tiles(b)) if (x.value === 'אין נתון') empty.push(`${name}:${x.key}`)
  assert.deepEqual(empty, [], 'tiles empty while a value exists: ' + empty.join(', '))
})
t('3954: the header, then the six numbers in order, each with its line, tone and the section it jumps to', () => {
  const l = L()
  assert.equal(l.view, 'fresh'); assert.equal(l.header.title, 'המפעל'); assert.equal(l.footer, null); assert.equal(l.headline, null)
  assert.deepEqual(Object.keys(l.panel), ['head', 'tiles', 'server', 'tasks', 'workers', 'needs', 'laterOpen', 'folds', 'day', 'table'])
  assert.deepEqual(l.panel.tiles.map(x => [x.label, x.value, x.sub, x.tone, x.to]), [['דורש אותך', '3', '3 להחליט, 0 לעשות', 'need', 'needs'], ['עובדים', '2', 'רצים', 'run', 'workers'], ['אפשר להתחיל', '7', 'משימות מוכנות', 'done', 'tasks'],
    ['מוזגו היום', '9', 'אתמול 7', 'done', 'day'], ['בריאות', '1', 'בעיה אחת', 'stuck', 'health'], ['שבוע', '62%', 'מהמכסה נוצלו', 'text', 'budget']])
  assert.deepEqual(l.panel.folds.map(f => [f.id, f.title, f.open]), [['health', 'בריאות', false], ['tasks', 'לביצוע', false], ['budget', 'תקציב', false]])
  assert.equal(tile(L({ ...full, tiles: full.tiles.map(x => x.key === 'needs_you' ? { ...x, value: 0 } : x), owner_q: 0, owner_qs: [] }), 'needs').sub, 'שום דבר לא מחכה')
  assert.equal(tile(L({ ...full, tiles: full.tiles.map(x => x.key === 'week' ? { ...x, value: 140 } : x) }), 'week').tone, 'text', 'the week is never red')
})
t('3404: an unknown tile says no data in the unknown tone, with the why; every tile hover says the why and the age', () => {
  const l = L({ ...full, tiles: full.tiles.map(x => ({ ...x, value: null, unknown: true, why: 'לא ידוע מאז 12:00: אין נתון' })) })
  for (const x of l.panel.tiles) { assert.equal(x.value, 'אין נתון'); assert.equal(x.tone, 'unknown'); assert.ok(x.hover.includes('לא ידוע מאז 12:00')); assert.equal(x.sub, 'מאז 14:04') }
  for (const b of [full, unknownBoard, { at: now }]) assert.ok(L(b).panel.tiles.every(x => x.hover && x.hover.includes('גיל הנתון')))
  const h = tile(L(), 'workers').hover; assert.ok(h.includes('השלישי מתחיל בתוך 2 דקות') && h.includes('גיל הנתון: לפני 20 שניות'), h)
  assert.ok(tile(L({ ...full, tiles: [] }), 'needs').hover.includes('גיל הנתון לא ידוע'), 'no age = said so')
})
t('3954/4104: the strip is the last 24 hours, one box per hour drawn by the minutes of the log: red = short, blue = a worker ran, hatched = no reading, an empty outline = measured and nothing', () => {
  const s0 = L().panel.workers.strip
  assert.ok(s0.length === 24 && s0.every(c => c.gap && c.hole === 60 && c.hover.includes('לא נמדד')), 'no journal: every hour is hatched')
  const top = new Date(now * 1000); top.setMinutes(0, 0, 0)
  const H = (i, o) => ({ h: new Date((top.getTime() / 1000 - i * 3600) * 1000).getHours(), ts: top.getTime() / 1000 - i * 3600, yday: i > 20, now: i === 0, run: 0, sug: 0, below: false, gap: false, short_min: 0, run_min: 0, gap_min: 0, events: [], ...o })
  const day = Array.from({ length: 24 }, (_, i) => H(i, i === 1 ? { run: 1, sug: 1, run_min: 5 } : i === 2 ? { run: 1, sug: 3, below: true, short_min: 15, run_min: 40, events: [{ t: 'prob', why: 'מגבלת היום נוצלה' }] }
    : i === 4 ? { gap: true, gap_min: 40, run_min: 10, events: [{ t: 'gap', why: 'קריאת GitHub לא התעדכנה' }] } : i === 5 ? { run: null, sug: null, gap: true, gap_min: 60 } : {}))
  const w = L({ ...full, redesign: { day: { hours: day, summary: {} } } }).panel.workers, s = w.strip
  assert.equal(s.length, 24); assert.deepEqual(s.map(c => c.now), [...Array(23).fill(false), true], 'oldest first, the running hour last')
  assert.deepEqual([s[23].miss, s[23].run, s[23].hole, s[23].empty], [0, 0, 0, 60], 'a measured hour with nothing is a visible empty box')
  assert.ok(s[23].hover.endsWith('אף עובד לא רץ ולא היה מומלץ'))
  assert.deepEqual([s[22].miss, s[22].run, s[22].empty], [0, 5, 55], '5 minutes of work is not a full blue box'); assert.ok(s[22].hover.endsWith('עובד רץ 5 דקות'))
  assert.deepEqual([s[21].miss, s[21].run, s[21].empty], [15, 40, 5], '15 short minutes is not a full red hour'); assert.ok(s[21].hover.includes('15 דקות מתחת למומלץ') && s[21].hover.includes('מגבלת היום נוצלה'))
  assert.deepEqual([s[19].miss, s[19].run, s[19].hole, s[19].empty, s[19].gap], [0, 10, 40, 10, false], 'a partly measured hour shows both'); assert.ok(s[19].hover.includes('40 דקות לא נמדדו') && s[19].hover.includes('עובד רץ 10 דקות'))
  assert.ok(s[18].gap && s[18].hole === 60 && s[18].hover.endsWith('לא נמדד') && s[0].hover.startsWith('אתמול '))
  assert.equal(w.ticks[0].t, 'אתמול'); assert.equal(w.ticks.at(-1).t, 'עכשיו'); assert.equal(w.ticks.reduce((a, x) => a + x.span, 0), 24)
  assert.equal(s.reduce((a, c) => a + c.miss, 0), 15, 'the red minutes of the boxes are the short minutes of the log')
  const today = L({ ...full, redesign: { day: { hours: day.map(x => ({ ...x, yday: false })), summary: {} } } }).panel.workers.ticks
  assert.notEqual(today[0].t, 'אתמול', 'no yesterday label when the first hour is today')
})
t('3954: workers now: the count, a row per running task with its state and link, why this many, and finished work leaves', () => {
  const w = L().panel.workers
  assert.deepEqual([w.num, w.of, w.pill.text], ['2', 'רצים. מומלץ: 3', 'כמו המומלץ'])
  assert.deepEqual(w.rows.map(r => [r.ref, r.pill.text, r.pill.tone, r.url]), [['(#101)', 'בונה, 12 דקות', 'run', 'https://github.com/o/r/issues/101'], ['(#102)', 'בביקורת', 'run', 'https://github.com/o/r/pull/55']])
  assert.equal(w.rows[0].title, 'Calm the board'); assert.equal(w.why.text, 'השלישי מתחיל בתוך 2 דקות: עובד סיים ב-10:41.')
  assert.equal(L({ ...full, done: [101] }).panel.workers.rows.length, 1)
  for (const [state, word, tone] of [['ci', 'מחכה לבדיקות', 'quiet'], ['merging', 'ממזג', 'ok'], ['owner', 'מחכה לאישור שלך', 'need'], ['draft', 'טיוטה', 'quiet'], ['blocked', 'חסומה', 'bad'], ['conflict', 'התנגשות', 'bad'], ['ci-red', 'הבדיקות נכשלו', 'bad']])
    assert.deepEqual((r => [r.pill.text, r.pill.tone])(L({ ...full, running: [{ ...full.running[1], state }] }).panel.workers.rows[0]), [word, tone], state)
  const unk = L({ ...full, running: null, counts: null, why_no_more: null }).panel.workers; assert.deepEqual([unk.num, unk.of, unk.pill.text, unk.rows.length, unk.why], ['?', 'אין ספירה של העובדים', 'לא ידוע', 0, null])
})
const RD = (at, hours = []) => ({ workers: { running: 2, allowed: 3, under: 1, over: 0, why_over: '', why_suggested: 'למה 3 מומלצים? כלל.', reason: 'אין תקציב', missing_since: '20:05', short: 'סיבה למטה' },
  steps: { do: Array.from({ length: 5 }, (_, i) => ({ title: `צעד מספר ${i + 1}`, waits: i ? '' : 'משימה #4', url: 'https://github.com/o/r/issues/9', cmd: i ? '' : 'python x.py', at: at - 3600 })) },   // #5060: a step that waits is not here at all: it is `owner_later` (owner_todo's list), the one Later
  day: { hours, below: { minutes: 70, hours: 2 }, summary: { done: 3, live: 2, prob: 2, prob_open: 1, ans: 1, wait: 1 } }, health_who: { main_tests: { who: 'תקלה #12', expected: '21:00' } } })
// eight hours, newest first: a busy one, work done and live, two quiet, one not measured, one with a gap, one quiet from yesterday
const HOURS = (at) => {
  const top = new Date(at * 1000); top.setMinutes(0, 0, 0)
  const hour = (i, run, events = [], o = {}) => ({ h: (20 - i + 24) % 24, ts: top.getTime() / 1000 - i * 3600, yday: false, now: i === 0, run, high: run, sug: 3, below: false, gap: false, events, ...o })
  return [hour(0, 1, [{ t: 'prob', title: 'חסרו עובדים, 40 דקות', why: 'אין תקציב', from: '20:10', to: '20:50', open: true }, { t: 'wait', at: '20:01', title: 'להעלות תקרה', url: 'https://github.com/o/r/issues/5' }, { t: 'ans', at: '20:30', title: 'שאלה על הקול' }], { below: true }),
    hour(1, 3, [{ t: 'done', title: 'משימה ראשונה', n: 31, url: 'https://github.com/o/r/issues/31' }, { t: 'done', title: 'משימה שניה', n: 32, url: '' }, { t: 'done', title: 'משימה שלישית', n: 33, url: '' },
      { t: 'live', at: '19:20', title: 'עדכון ראשון (#41)', url: 'https://github.com/o/r/pull/41' }, { t: 'live', at: '19:20', title: 'עדכון שני', url: 'https://github.com/o/r/pull/42' }]),
    hour(2, 3), hour(3, 3), hour(4, null), hour(5, 2, [{ t: 'gap', title: 'לא נמדד, 30 דקות', why: 'המחשב ישן', from: '15:00', to: '15:30', open: false }], { gap: true, short_min: 0, run_min: 30, gap_min: 30 }), hour(6, 3, [], { yday: true })]
}
const STEPQ = Array.from({ length: 5 }, (_, i) => ({ text: `צעד מספר ${i + 1}`, en: '', window: '', url: '', title: '', merge: false, todo: true, old: false, since: now - 3600 }))   // the to-do rows of the one list (#5060: the number is the rows)
const PROV = { rows: [{ name: 'claude', title: 'Claude', mode: 'online', week: 34, state: 'working', stop: 97, limit: null }, { name: 'codex', title: 'Codex', mode: 'local', week: null, state: 'no new tasks', stop: 50, limit: 60 }], move: null, stuck: null }
const rdBoard = () => ({ ...full, redesign: RD(now, HOURS(now)), owner_q: 7, owner_qs: [QD[0], QD[1], ...STEPQ] })
t('5177: a to-do step has no "how long" line (nothing records it, so no line that always says not recorded)', () => {
  assert.doesNotMatch(flat(L(rdBoard()).panel), /כמה זמן (זה )?(לוקח|ייקח)/)
})
t('4104: the hour sentence names only the short stretches, not first-to-last; a partly measured hour keeps its red and its hatched minutes', () => {
  const hrs = HOURS(now)
  hrs[0] = { ...hrs[0], run: 0, high: 2, sug: 1, short_min: 15, run_min: 30, gap_min: 0, events: [{ ...hrs[0].events[0], from: '20:00', to: '20:10', spans: [['20:00', '20:10'], ['20:30', '20:35']] }, ...hrs[0].events.slice(1)] }
  const rows = L({ ...full, redesign: RD(now, hrs), owner_q: 7, owner_qs: [QD[0], QD[1], ...STEPQ] }).panel.day.rows
  assert.equal(rows[0].sentence.text, 'מ-20:00 עד 20:10, מ-20:30 עד 20:35 לא רץ אף עובד. בשאר השעה רצו עד 2.')
  assert.deepEqual(rows[0].squares, { run: 3, over: 0, miss: 2, gap: 0 }, 'squares follow the minutes: 30 ran, 15 short')
})
t('4105: a running owner worker is a marked row in "working now"; the lane count does not change; closed, merged and finished ones are not rows', () => {
  const ow = (issue, state, title = `משימה ${issue}`) => ({ kind: 'owner-worker', name: `owner-task-${issue}`, issue, where: 'local', pr: null, state, title })
  const b0 = L(full).panel.workers
  const w = L({ ...full, owner_workers: { rows: [ow(4087, 'running', 'Owner task'), ow(4088, 'waiting'), ow(4089, 'merged'), ow(4090, 'closed'), ow(4091, 'reported')], warn: '' } }).panel.workers
  const mine = [...w.rows, ...w.waiting.rows].filter(r => r.pill.text.startsWith('שלך'))
  assert.deepEqual(mine.map(r => [r.ref, r.title, r.pill.text]), [['(#4087)', 'Owner task', 'שלך · רץ'], ['(#4088)', 'משימה 4088', 'שלך · מחכה לך']])
  assert.deepEqual([w.num, w.of, w.pill.text], ['3', 'רצים. מומלץ: 3, ועוד 1 מחוץ לספירה', b0.pill.text], '#6734: the number is the rows under it')
  assert.equal(Number(w.num), w.rows.length)
  assert.equal(w.outside, 'עבודות שלך לא נספרות במספר המומלץ'); assert.equal(b0.outside, ''); assert.equal(b0.rows.length + 2, w.rows.length + (w.waiting ? w.waiting.rows.length : 0))
  assert.equal(L({ ...full, owner_workers: { rows: [ow(4087, 'running')] }, done: [4087] }).panel.workers.rows.length, b0.rows.length, 'a finished one leaves')
})
t('4104 review: the running hour with no reading is hatched; 5 minutes reads as minutes; the cap of a mostly-working hour is in minutes', () => {
  const top = new Date(now * 1000); top.setMinutes(0, 0, 0)
  const H = (i, o) => ({ h: new Date((top.getTime() / 1000 - i * 3600) * 1000).getHours(), ts: top.getTime() / 1000 - i * 3600, yday: false, now: i === 0, run: 0, high: 0, sug: 1, below: false, gap: false, short_min: 0, run_min: 0, gap_min: 0, events: [], ...o })
  const hrs = [H(0, { run: null, sug: null, gap_min: 3 }), H(1, { run: 1, high: 1, run_min: 5 }), H(2, { run: 0, high: 1, below: true, short_min: 15, run_min: 40, events: [{ t: 'prob', title: 'חסר עובד', why: 'x', from: '10:00', to: '10:15', spans: [['10:00', '10:15']] }] })]
  const b = { ...full, redesign: RD(now, hrs) }
  const w = L(b).panel.workers, s = w.strip, last = s[23]
  assert.deepEqual([last.gap, last.hole, last.empty], [true, 60, 0], 'the running hour with no reading is hatched, not an empty measured box')
  const rows = L(b).panel.day.rows
  assert.equal(rows[0].cap, 'לא נמדד')
  assert.equal(rows[1].type, 'quiet'); assert.ok(rows[1].text.includes('עובד רץ 5 דקות') && !rows[1].text.includes('כל השעה'), '5 minutes is not a whole hour')
  assert.ok(rows[2].cap.includes('15 דקות מתחת למומלץ') && rows[2].cap.includes('40 דקות') && !/מתוך/.test(rows[2].cap))
  const open = L(b, { hours: { [rows[2].key]: true } }).panel.day.rows[2].sentence.text
  assert.ok(open.startsWith('מ-10:00 עד 10:15 לא רץ אף עובד.'))
})
t('4105 review: a blocked owner task says blocked, not waiting for the owner; a waiting-for-owner worker whose PR merged stays when its issue is in done', () => {
  const ow = (issue, state, o = {}) => ({ kind: 'owner-worker', issue, state, title: `t${issue}`, where: 'local', pr: null, ...o })
  const w = L({ ...full, done: [4091, 4092], owner_workers: { rows: [ow(4090, 'parked', { blocked: true }), ow(4093, 'parked'), ow(4091, 'waiting-owner', { pr: '#7' }), ow(4092, 'running')] } }).panel.workers
  const m = Object.fromEntries(w.waiting.rows.map(r => [r.ref, r.pill.text]))
  assert.deepEqual(m, { '(#4090)': 'תקועה, מחכה למנהל המשמרת','(#4093)': 'שלך · מחכה לך', '(#4091)': 'שלך · מחכה לך' }, 'done hides a running owner row, never a waiting-owner one')
})
t('4104 over: more workers than allowed is a third colour (not red, not normal) in the strip, the day list and the now line, with the count; express and owner counted apart', () => {
  const top = new Date(now * 1000); top.setMinutes(0, 0, 0)
  const H = (i, o) => ({ h: new Date((top.getTime() / 1000 - i * 3600) * 1000).getHours(), ts: top.getTime() / 1000 - i * 3600, yday: false, now: i === 0, run: 1, high: 1, sug: 1, below: false, gap: false, short_min: 0, run_min: 60, gap_min: 0, over_min: 0, over_n: 0, over_express: null, over_owner: null, events: [], ...o })
  const hrs = [H(0), H(1, { high: 3, over_min: 15, over_n: 2, over_express: 1, over_owner: 1 }), H(2, { high: 2, over_min: 10, over_n: 1, over_express: 2, over_owner: 0, below: true, short_min: 5, run: 0, events: [{ t: 'prob', why: 'x', from: '08:00', to: '08:05', spans: [['08:00', '08:05']] }] }), H(3, { over_min: 5, over_n: 1 })]
  const b = { ...full, redesign: RD(now, hrs), running: [{ ...full.running[0], labels: ['express'] }, full.running[1], { ...full.running[0], n: 9, labels: ['manual'] }] }
  const w = L(b).panel.workers, s = w.strip
  assert.deepEqual([s[23].over, s[23].run, s[23].miss], [0, 60, 0], 'a normal hour has no over')
  assert.deepEqual([s[22].over, s[22].run, s[22].miss], [15, 45, 0], '15 over minutes, not red, not normal')
  assert.deepEqual([s[21].over, s[21].miss, s[21].run], [10, 5, 45], 'over and short in one hour, each by its minutes')
  assert.ok(s[22].hover.includes('15 דקות מעל המומלץ (עד 2 מעל המומלץ: עבודה דחופה אחת; בנוסף עבודה אחת שלך)'), s[22].hover)
  assert.ok(s[21].hover.includes('עד 1 מעל המומלץ: עבודה דחופה אחת') && !s[21].hover.includes('שלך'), 'express is capped at the excess; zero owner is not said')
  assert.ok(s[20].hover.includes('עד 1 מעל המומלץ') && !s[20].hover.includes('דחופה'), 'an old sample without the counts says only the count')
  assert.ok(w.legend.some(x => x.sq === 'need' && x.t === 'מעל המומלץ'))
  assert.equal(s.reduce((a, c) => a + c.over, 0), 30, 'the amber minutes of the boxes are the over minutes of the log')
  const rows = L(b).panel.day.rows
  assert.deepEqual(rows.find(r => r.type === 'hour' && r.cap.includes('15 דקות מעל המומלץ')).squares, { run: 4, over: 2, miss: 0, gap: 0 })
  const now1 = L({ ...full, counts: { ...full.counts, working: 5, allowed: 2 }, redesign: { ...RD(now, hrs), workers: { ...RD(now, hrs).workers, running: 5, allowed: 2, under: 0, over: 3, why_over: '3 עובדים מעל המומלץ: 2 עבודות דחופות ועבודה אחת שלך. הן לא נספרות בתקרה.' } } }).panel.workers
  assert.deepEqual([now1.slots, now1.pill.text, now1.pill.tone], [{ run: 2, over: 3, miss: 0 }, '3 עובדים מעל המומלץ', 'need'])
  assert.ok(now1.over.includes('2 עבודות דחופות') && now1.over.includes('עבודה אחת שלך'))
})
t('4104 review 3: the caption under the squares is short lines that fit the 58 px column; the over minutes are in every hour sentence; the workers tile shows the owner count next to the lane count', () => {
  const top = new Date(now * 1000); top.setMinutes(0, 0, 0)
  const H = (i, o) => ({ h: new Date((top.getTime() / 1000 - i * 3600) * 1000).getHours(), ts: top.getTime() / 1000 - i * 3600, yday: false, now: i === 0, run: 1, high: 1, sug: 1, below: false, gap: false, short_min: 0, run_min: 60, gap_min: 0, over_min: 0, over_n: 0, over_express: null, over_owner: null, events: [], ...o })
  const hrs = [H(0, { over_min: 15, over_n: 2, over_express: 1, over_owner: 1 }), H(1, { short_min: 15, over_min: 10, over_n: 1, run_min: 40, below: true, run: 0, high: 2, events: [{ t: 'prob', why: 'x', from: '08:00', to: '08:15', spans: [['08:00', '08:15']] }] }),
    H(2, { gap_min: 30, run_min: 20, over_min: 5, over_n: 1, gap: true, events: [{ t: 'gap', why: 'x', from: '07:00', to: '07:30' }] }), H(3, { run: null, sug: null, gap_min: 60 }), H(4, { short_min: 15, over_min: 10, run_min: 45, gap_min: 20, below: true }), H(5, { run_min: 5 })]
  const b = { ...full, redesign: RD(now, hrs), owner_workers: { rows: [{ issue: 4087, state: 'running', title: 't', kind: 'owner-worker' }, { issue: 4088, state: 'merged', title: 'm' }] } }
  const rows = L(b, { hours: Object.fromEntries(hrs.map(h => [String(h.ts), true])) }).panel.day.rows
  for (const r of rows) for (const line of r.capLines || []) assert.ok(line.length * 11 * 0.52 <= 58, `caption "${line}" is wider than the 58 px column`)
  assert.ok(rows.some(r => r.capLines && r.capLines.length >= 3), 'a busy hour has several short lines')
  const gapLines = rows.flatMap(r => r.capLines || []), at = gapLines.indexOf('30 ד׳')      // #4136: the not-measured minutes carry the panel's minute unit
  assert.ok(at > 0 && gapLines[at - 1] === 'לא נמדד', `no unit on the not-measured minutes: ${gapLines}`)
  const sent = Object.fromEntries(rows.filter(r => r.sentence).map(r => [r.time, r.sentence.text]))
  assert.ok(Object.values(sent).every(t => !t.includes('  ')), 'no double space')
  const withProb = rows.find(r => r.sentence && r.sentence.text.includes('08:00')).sentence.text, withGap = rows.find(r => r.sentence && r.sentence.text.includes('07:00')).sentence.text
  assert.ok(withProb.includes('10 דקות מעל המומלץ') && withGap.includes('5 דקות מעל המומלץ'), 'over minutes are said next to a short stretch and a gap')
  const tile = L(b).panel.tiles.find(t => t.key === 'workers')
  assert.ok(tile.sub.endsWith('ועוד 1 שלך'), tile.sub)
  assert.ok(!L({ ...full }).panel.tiles.find(t => t.key === 'workers').sub.includes('שלך'), 'no owner task, nothing added')
})
t('3954: workers with a missing one: the slot, the reason, who handles it, today below, the why-over line', () => {
  const w = L(rdBoard()).panel.workers
  assert.deepEqual([w.slots, w.pill.text, w.pill.tone], [{ run: 2, over: 0, miss: 1 }, 'חסר עובד אחד', 'bad'])
  assert.equal(w.missing.lead, 'עובד שלישי חסר מ-20:05.'); assert.equal(w.missing.text, 'אין תקציב.'); assert.deepEqual(w.missing.chips.map(c => c.t), ['מטפל: לא רשום', 'מאז 20:05', 'מתי יחזור: לא ידוע'])
  assert.deepEqual(w.why, { q: 'למה 3 מומלצים?', text: 'כלל.' }); assert.deepEqual([w.today.lead, w.today.big, w.today.tail], ['היום מתחת למומלץ:', 'שעה ו-10 דקות', 'ב-2 שעות שונות'])
  assert.equal(tile(L(rdBoard()), 'workers').sub, 'חסר אחד: סיבה למטה')
  const over = L({ ...full, redesign: { workers: { running: 4, allowed: 1, under: 0, over: 3, why_over: 'עבודה דחופה לא נספרת.' } } }).panel.workers; assert.deepEqual([over.pill.text, over.over], ['3 עובדים מעל המומלץ', 'עבודה דחופה לא נספרת.'])
})
t('3954 / 3726: needs you: the questions to decide, the steps to do now with their command, the ones for later, one by one, the rest counted', () => {
  const n = L().panel.needs
  assert.deepEqual([n.title, n.count, n.sub], ['דורש אותך', 3, '3 להחליט ועוד 0 לעשות עכשיו'])   // #5060: count = the rows
  assert.deepEqual(n.decide.map(x => [x.kind, x.title, x.action]), [['שאלה:', 'להעלות את התקרה?', 'ענה'], ['אישור מיזוג:', 'Fix the voice (#32)', 'אשר'], ['שאלה:', 'שאלה מחכה', 'ענה']])
  assert.equal(n.decide[0].meta, 'מחכה 40 דקות'); assert.equal(n.decide[2].meta, 'לא ידוע כמה זמן מחכה')
  assert.equal(L({ ...full, owner_qs: QD }).panel.needs.decide[0].meta, 'מחכה 40 דקות · 2 משימות מחכות לתשובה הזאת · ההמלצה: כן')
  assert.deepEqual(n.oneByOne, { t: 'אחד אחד', url: 'https://github.com/x/y/issues/1#c1' }); assert.equal(L({ ...full, owner_q: 9 }).panel.needs.more, '', '#5060: the number is the rows, so nothing is missing from the list'); assert.equal(L({ ...full, owner_q: 9 }).panel.needs.count, 3)
  assert.equal(L({ ...full, owner_qs: [{ ...full.owner_qs[0], url: 'http://x.test' }] }).panel.needs.oneByOne, null, 'a non-https address is no link')
  const r = L(rdBoard()).panel.needs
  assert.equal(r.todo.length, 5); assert.deepEqual([r.todo[0].title, r.todo[0].cmd, r.todo[0].url, r.todo[0].age], ['צעד מספר 1', 'python x.py', 'https://github.com/o/r/issues/9', 'מחכה 60 דקות'])
  assert.deepEqual(r.todo[0].facts, [['מחכה לזה', 'משימה #4']], 'no field that is always unknown (review note)'); assert.equal(r.todo[1].facts[0][1], 'לא רשום מה מחכה לזה')
  assert.deepEqual(r.later, [], 'a board with no waiting item has no Later line')
  const w = L({ ...full, owner_later: [{ text: 'כרטיס', on: 'תיקון (#5)', when: 'בערך מחר 10:00 (2 לפניה)', url: 'https://github.com/o/r/pull/1' }] }).panel.needs.later
  assert.deepEqual(w[0], { title: 'כרטיס', chip: 'מחכה למשימה', dep: 'תיקון', ref: '(#5)', when: '· מתי: בערך מחר 10:00 (2 לפניה)', url: 'https://github.com/o/r/pull/1' })
  const kinds = L({ ...full, owner_later: [{ text: 'א', on: 'אישור קבלה', when: 'עד 29.12' }, { text: 'ב', on: 'דחית: לא עכשיו (12.12)', when: 'לא ידוע: x' }, { text: 'ג', on: 'אדם', when: 'לא ידוע: y' }] }).panel.needs.later
  assert.deepEqual(kinds.map(x => [x.chip, x.ref]), [['מחכה לתאריך', ''], ['מחכה לשינוי', ''], ['מחכה', '']])
  const none = L({ ...full, owner_q: 0, owner_qs: [] }).panel.needs; assert.deepEqual([none.count, none.oneByOne, none.decide.length, none.note.t], [0, null, 0, 'שום דבר לא מחכה לך'])
  const unk = L({ ...full, owner_q: null, owner_qs: null }).panel.needs; assert.deepEqual([unk.count, unk.note.t, unk.oneByOne], [null, 'אין נתוני שאלות', null])
})
t('3954 / 3401: health: five rows with their words; a failing one says who, since when and until when; the agent alarms in one line', () => {
  const h = fold(L(), 'health')
  assert.deepEqual(h.rows.map(r => [r.name, r.pill.text, r.pill.tone]), [['בדיקות הענף הראשי', 'נכשל', 'bad'], ['ההעלאה האחרונה לאוויר', 'תקין', 'ok'], ['המחשב הזה', 'תקין', 'ok'], ['אתר המשחק', 'תקין', 'ok'], ['קריאת השימוש', 'תקין', 'ok']])
  assert.equal(h.rows[0].detail, '', 'a failing row is its name and its chips'); assert.equal(h.rows[1].detail, 'הפריסה הצליחה'); assert.deepEqual(h.rows[0].chips.map(c => c.t), ['אין מטפל רשום', 'מאז 14:00', 'צפוי: לא ידוע']); assert.deepEqual(h.rows[1].chips, [])
  assert.equal(sum(h), 'בעיה אחת: בדיקות הענף הראשי · אין מטפל רשום')
  assert.equal(h.foot, '4 התראות של סוכנים, לא בשבילך. הסוכנים מטפלים בהן.'); assert.equal(h.footHover, 'שימוש נמוך מאז 09:30 (orchestrator)')
  const w = fold(L(rdBoard()), 'health'); assert.deepEqual(w.rows[0].chips.map(c => c.t), ['מטפל: תקלה #12', 'מאז 14:00', 'צפוי עד 21:00', 'תקלה #12']); assert.equal(sum(w), 'בעיה אחת: בדיקות הענף הראשי · תקלה #12 מטפל · צפוי עד 21:00')
  assert.equal(sum(fold(L({ ...full, health: withRow('deploy', 'unknown', 'אין רישום') }), 'health')), 'בדיקה אחת בלי נתון'); assert.equal(sum(fold(L({ ...full, health: HEALTH_OK }), 'health')), 'הכול תקין')
  const none = fold(L({ ...full, health: null, agent_alarms: null }), 'health'); assert.deepEqual([sum(none), none.rows.length, none.foot], ['אין נתוני בריאות', 0, 'אין נתוני התראות סוכנים'])
})
t('5768: the voice health line shows all four counts, including zero', () => {
  const voice_health = { missing: 0, unchecked: 2, bad: 3, waiting: 4 }
  const rows = fold(L({ ...full, voice_health }), 'health').rows
  const voice = rows.filter(r => r.name === 'הקלטות קול')
  assert.equal(voice.length, 1)
  assert.equal(voice[0].detail, 'חסרות 0 · טרם נבדקו 2 · נכשלו בבדיקה 3 · ממתינות לאדם 4')
})
t('#6734: health: a red metric of the factory\'s own check is a row and is in the number; never "all fine" with a red or an unread check', () => {
  const tileOf = (b, v) => { const x = L({ ...b, tiles: full.tiles.map(t => t.key === 'health' ? { ...t, value: v } : t) }).panel; return [x.tiles[4].value, x.tiles[4].sub, sum(x.folds[0])] }
  const reds = [{ id: 'S2', name: 'בקשת מיזוג פתוחה הרבה זמן', state: 'נפתחה משימה' }, { id: 'F3', name: 'הרבה זמן מסיום הקוד עד המיזוג', state: 'צריך אותך' }]
  assert.deepEqual(tileOf({ ...full, health: HEALTH_OK, health_check: { reds } }, 2), ['2', '2 בעיות', '2 בעיות: בקשת מיזוג פתוחה הרבה זמן · נפתחה משימה לתיקון'])
  assert.deepEqual(fold(L({ ...full, health: HEALTH_OK, health_check: { reds } }), 'health').rows.slice(5).map(r => [r.pill.text, r.name, r.chips[0].t]), [['אדום', reds[0].name, 'נפתחה משימה לתיקון'], ['אדום', reds[1].name, 'אין מטפל רשום']])
  assert.deepEqual(tileOf({ ...full, health: HEALTH_OK }, 'תקין'), ['0', 'הכול תקין', 'הכול תקין'])
  // #6750: a red check that never files its own issue names the open task that handles it, or says there is none
  const named = [{ id: 'S2', name: 'א', state: 'מתקן', task: 800 }, { id: 'C5', name: 'ב', state: 'צריך אותך', task: null }]
  assert.deepEqual(fold(L({ ...full, health: HEALTH_OK, health_check: { reds: named } }), 'health').rows.slice(5).map(r => r.chips[0].t), ['משימה #800', 'אין משימה פתוחה'])
  assert.equal(L({ ...full, health: HEALTH_OK, health_check: { reds: named.slice(0, 1) } }).panel.tiles[4].sub.endsWith(', בטיפול'), true)
  assert.equal(L({ ...full, health: HEALTH_OK, health_check: { reds: named } }).panel.tiles[4].sub.endsWith(', בטיפול'), false)
  for (const health_check of [null, undefined]) assert.deepEqual(tileOf({ ...full, health: HEALTH_OK, health_check }, 'תקין'), ['?', 'חלק מהבדיקות לא נקראו', 'בדיקה אחת בלי נתון'])
  // what board.py writes after a good reading got too old: an unknown tile that carries its last value
  const grey = L({ ...full, health: HEALTH_OK, health_check: null, tiles: full.tiles.map(t => t.key === 'health' ? { ...t, value: null, unknown: true, why: 'בדיקות המפעל', last: { value: 'תקין', why: 'כל הבדיקות תקינות', at: now - 60, at_local: '14:04' } } : t) }).panel.tiles[4]
  assert.deepEqual([grey.value, grey.sub, grey.tone, grey.hover], ['?', 'חלק מהבדיקות לא נקראו', 'mute', 'לא נקראו: בדיקות המפעל.'])
  // #6749: an unread voice row is not what makes the tile unread
  assert.equal(L({ ...full, health: HEALTH_OK, health_check: null, voice_health: null }).panel.tiles[4].hover, 'לא נקראו: בדיקות המפעל.')
})
t('#6728: open tasks: the total, then three lines that add up to it; what is built is not in the to-do number', () => {
  const k = L().panel.tasks
  assert.deepEqual([k.title, k.n, k.open], ['משימות פתוחות', 21, false])
  assert.deepEqual(k.lines.map(x => [x.name, x.n, x.note]), [['לביצוע', 16, 'מפעל 11, משחק 5'], ['רצות עכשיו', 2, ''], ['נבנו', 3, 'באימות 1, חסומות 2']])
  assert.equal(k.lines.reduce((a, x) => a + x.n, 0), k.n); assert.deepEqual(k.bar, [{ n: 16, tone: 'need' }, { n: 2, tone: 'run' }, { n: 3, tone: 'done' }])
  assert.deepEqual([L({ ...full, work: null }).panel.tasks.n, L({ ...full, work: { ...full.work, split: undefined } }).panel.tasks], [null, { title: 'משימות פתוחות', n: 21, bar: [], lines: [], open: null }], 'an older writer: the total only, never a guess')
})
t('#6728 / 3954: inside "to do": every state with its reasons, adding up to the line; the topics add up to it too; the next ready ones', () => {
  const areas = { rows: [{ key: 'game', name: 'המשחק', open: 9, todo: 5 }, { key: 'factory', name: 'המפעל', open: 12, todo: 11 }, { key: 'dot', name: 'Dot', open: 1, todo: 0 }] }
  const f = fold(L({ ...full, areas }, { open: { tasks: true } }), 'tasks')
  assert.deepEqual(f.states.map(x => [x.name, x.n, x.why]), [['מוכנות', 7, 'מוכנה, מחכה לעובד פנוי'], ['חסומות', 3, 'מחכות למשימה אחרת 2 · נכשלה פעמיים 1'], ['מחכות לך', 2, 'מחכה להחלטה שלך'], ['בצד', 4, 'סומנו לאחר כך']])
  assert.equal(f.states.reduce((a, x) => a + x.n, 0), 16)
  assert.deepEqual(f.topics, [{ t: 'המפעל 11' }, { t: 'המשחק 5' }])
  assert.deepEqual(f.next.rows.map(r => [r.title, r.ref, r.chip, r.url]), [['First ready', '(#21)', 'עדיפות 1', 'https://github.com/o/r/issues/21'], ['Second ready', '(#22)', '', 'https://github.com/o/r/issues/22']])
  assert.equal(f.next.more, 'ועוד 5 מוכנות'); assert.equal(f.next.link.url, 'https://github.com/o/r/issues')
  const none = fold(L({ ...full, work: null }), 'tasks'); assert.deepEqual([none.states, none.topics, none.next], [[], [], null])
})
const PACE = { status: 'behind', left: 66.4, per_day: 2.17, need_per_day: 3.02, days: 22, ends: '2027-01-29', unused: 18.6, runs_out_days: null, console_note: '2027-01-04' }
const CREDIT = { lane: 'on', why: '', reviews: 3, spent: 11.25, cap: 40, spent_of_cap: 11.25, balance: 28.75, today_usd: 2.25, today_ok: 2, today_unread: 1, last: { status: 'unread', at_local: '13:51', today: false }, snapshot_age_h: 30, days_left_at_pace: 14,
  grants: [{ usd: 20, left: 8.75, expires: '2026-12-31 23:59', days_left: 12 }], next_grant: '2027-01-01', next_in_days: 13, next_refill_days: 2, warn: 'בערך $16 (הערכה) מהמענק כנראה יפוגו בלי שימוש' }
const budget = (b, ui) => fold(L(b, ui), 'budget')
const lines = f => f.lines.map(x => x.t).join(' | '), paid = f => f.paid.map(x => x.t).join(' | ')
t('3591 / 3954: budget: the week with its estimate and reset day, the API credit pace; unknown says since when', () => {
  const f = budget({ ...full, usage: { week: 62, week_reset: 'Sat 17:00', read_at_local: '14:00' }, credit: { ...CREDIT, pace: PACE } })
  assert.equal(sum(f), 'נוצלו 62% מהשבוע · קרדיט API: נשארו 66 דולר')
  for (const x of ['השבוע נוצלו 62% מהמכסה. בקצב הזה ינוצלו כ-80% עד האיפוס בשבת ב-17:00. זו הערכה.', 'נשארו 66 דולר', '2.17 דולר', 'מתחדש ב-29.1', 'יספיק עד החידוש', 'כ-19 דולר']) assert.ok(lines(f).includes(x), x + ' :: ' + lines(f))
  assert.ok(f.foot.startsWith('המספרים נקראו ב-14:00.'))
  const soon = budget({ ...full, credit: { ...CREDIT, pace: { ...PACE, runs_out_days: 3.4 } } }); assert.ok(sum(soon).endsWith('ייגמר בעוד כ-3 ימים') && lines(soon).includes('3.02 דולר ליום'), sum(soon))
  const used = budget({ ...full, credit: { ...CREDIT, pace: { ...PACE, left: 0 } } }); assert.ok(sum(used).includes('נוצל לפי היומן שלנו') && lines(used).includes('הקרדיט נוצל'))
  const u = budget({ ...full, tiles: full.tiles.map(x => x.key === 'week' ? { ...x, value: null, unknown: true } : x), usage: { week: 55 }, credit: null })
  assert.ok(u.lines[0].t.includes('מאז 14:04') && u.lines[0].t.includes('55%') && u.lines[0].tone === 'mute'); assert.equal(u.lines[1].t, 'קרדיט API: אין נתון.'); assert.equal(paid(u), 'אין נתוני קרדיט API.')
})
t('3954: the healthy rows use the mockup words: when it went up (checked), running since, when the site and the usage were read', () => {
  const texts = { main_tests: 'הבדיקות של הענף הראשי עוברות', deploy: 'הפריסה האחרונה ב-19:20 (0e7a454) הצליחה' }
  const health = HEALTH_OK.map(r => ({ ...r, text: texts[r.key] || r.text, ...(r.key === 'this_pc' ? { since_local: '13:35' } : {}), ...(r.key === 'game_site' ? { checked_local: '20:21' } : {}) }))
  const rows = b => fold(L(b), 'health').rows.map(r => r.detail)
  assert.deepEqual(rows({ ...full, health, usage: { week: 16, read_at_local: '20:24' } }), ['עוברות', 'עלתה ב-19:20 ועברה בדיקה', 'פועל ברצף מאז 13:35', 'נבדק ב-20:21', 'נקראה ב-20:24'])
  const unchecked = health.map(r => (r.key === 'game_site' ? { ...r, state: 'unknown', text: 'אין בדיקת אתר עדכנית' } : r))
  assert.deepEqual(rows({ ...full, health: unchecked }).slice(1, 4), ['עלתה ב-19:20', 'פועל ברצף מאז 13:35', 'אין בדיקת אתר עדכנית'], 'no "checked" without the check')
  const quiet = budget({ ...full, credit: { ...CREDIT, today_ok: 0, today_unread: 0, today_usd: 0 } }).paid[0].t
  assert.ok(quiet.endsWith('היום: 0 בדיקות, 0 דולר.'), quiet)
})
t('6455: budget shows both limits: used, even pace, reset, the binding one, estimate, the split with unknown said', () => {
  const limits = { week: { pct: 8, even: 5.2, reset: 'Sat 17:00' }, five: { pct: 14, even: 19, reset: '02:30' }, binding: '5h', estimate: true, split: { workers: 2.4, reviews: 1.35, control: 1.29, else: null, else_unknown: true } }
  const f = budget({ ...full, usage: { week: 8 }, limits })
  const text = f.lines.map(x => x.t).join('\n')
  for (const w of ['8%', '5%', '14%', '19%', '02:30', '17:00', 'מגביל עכשיו: חלון 5 השעות', 'הערכה', 'כל השאר לא ידוע', 'עובדים 2.4']) assert.ok(text.includes(w), `${w} in ${text}`)
  assert.ok(f.summary.some(x => x.t === '· 5 שעות 14%' && x.tone === 'need'))
  assert.ok(budget({ ...full, limits: { ...limits, binding: 'week', estimate: false, five: null } }).lines.some(x => x.t === 'חלון 5 השעות: אין קריאה.'))
})
t('3612: a pace figure that is the month-limit headroom is labelled as such and shows the account balance beside it; a plain one is unchanged', () => {
  const lines = p => budget({ ...full, credit: { ...CREDIT, pace: p } }).lines.map(x => x.t).join('\n')
  const a = lines({ ...PACE, left: 5, by_limit: true, account: 31 })
  assert.ok(a.includes('נשארו 5 דולר עד תקרת החודש (בחשבון בערך 31 דולר)'), a)
  const b = lines({ ...PACE, left: 31, by_limit: false, account: 31 })
  assert.ok(b.includes('נשארו 31 דולר.') && !b.includes('תקרת החודש'), b)
})
t('1464 / 1772 / 2226 / 1951: the paid checks: lane state, today, last review, total, grants, next grant, warning, and without a monthly pace also spent of cap, days left and an old balance', () => {
  const p = paid(budget({ ...full, credit: CREDIT }))
  for (const x of ['מצב: פועלות. היום: 3 בדיקות, 2.25 דולר. 2 נקראו ואחת עוד לא.', 'הבדיקה האחרונה: לא נקראה, ב-13:51 ביום קודם', 'מאז תחילת הרישום: 3 בדיקות, בערך 11 דולר', 'נשארו בערך 9 דולר מתוך 20 דולר, מסתיים ב-2026-12-31 23:59 שעון ישראל, 12 ימים נשארו', 'המענק הבא: 2027-01-01 (בעוד 13 ימים)', 'בערך 16 דולר (הערכה)',
    'הוצאו 11.25 דולר מתוך 40 דולר.', 'בעוד כ-14.0 ימים', 'לפני 30 שעות, וצריך לרענן']) assert.ok(p.includes(x), x + ' :: ' + p)
  assert.ok(lines(budget({ ...full, credit: CREDIT })).includes('נשארו בערך 29 דולר, מילוי בעוד 2 ימים'))
  for (const v of [null, undefined, Infinity]) assert.ok(!paid(budget({ ...full, credit: { ...CREDIT, days_left_at_pace: v } })).includes('Infinity'))
  const monthly = paid(budget({ ...full, credit: { ...CREDIT, pace: PACE } })); assert.ok(monthly.includes('היום: 3 בדיקות') && !monthly.includes('מתוך 40') && !monthly.includes('המענק הבא'), 'one figure only with a monthly pace')
  for (const [lane, he, why] of [['not built', 'לא נבנה', 'עוד לא ברץ'], ['off', 'כבויות', 'כבוי בהגדרות'], ['credit used up', 'הקרדיט נגמר', 'עד המענק הבא'], ['key problem', 'בעיית מפתח', 'קובץ המפתח חסר']]) {
    const x = budget({ ...full, credit: { ...CREDIT, lane, why: 'because' } }).paid[0]; assert.ok(x.t.startsWith(`מצב: ${he} (`) && x.t.includes(why) && !x.t.includes('because'), lane); assert.equal(x.tone, lane === 'key problem' ? 'bad' : 'text') }
  const off = budget({ ...full, credit: CREDIT }, { hidden: { credit: true } }); assert.deepEqual(off.paid, [], 'the menu switch hides the paid checks'); assert.ok(lines(off).includes('קרדיט API'), 'and only them')
})
t('3954: the day, hour by hour: the sums, a row per busy hour with what happened, quiet hours joined, a detail that opens', () => {
  const d = L(rdBoard()).panel.day
  assert.deepEqual(d.chips.map(c => [c.icon, c.n]), [['done', '3'], ['live', '2'], ['prob', '2'], ['ans', '1'], ['wait', '1']]); assert.equal(d.chips[2].label, 'בעיות, אחת עוד פתוחה')
  assert.deepEqual(d.rows.map(r => [r.type, r.time]), [['hour', '20:00'], ['hour', '19:00'], ['quiet', '17:00'], ['quiet', '16:00'], ['hour', '15:00'], ['quiet', '14:00']])
  const [a, b, quiet, unmeasured, gap, yday] = d.rows
  assert.deepEqual([a.now, a.below, a.open, a.cap, a.squares], [true, true, true, '1 מתוך 3', { run: 1, miss: 2, gap: 0 }], 'the running hour is open')
  assert.deepEqual(a.events.map(e => [e.icon, e.head]), [['prob', 'חסרו עובדים, 40 דקות.'], ['ans', 'ענית על:'], ['wait', 'מחכה לך:']]); assert.deepEqual(a.events[0].chips.map(c => c.t), ['מטפל: לא רשום', 'מאז 20:10', 'צפוי: לא ידוע'])
  assert.equal(a.sentence.text, 'מ-20:10 עד 20:50 רץ עובד אחד בלבד.')
  assert.deepEqual(b.events.map(e => [e.icon, e.head, e.tail]), [['live', 'עלה למשחק ב-19:20:', ''], ['done', '3 מוזגו:', '· ועוד אחת']]); assert.equal(b.open, false); assert.deepEqual(b.blocks, [])
  assert.deepEqual([quiet.lead, quiet.hours.length, quiet.text], ['2 שעות שקטות,', 2, 'מ-17:00 עד 19:00. 3 עובדים רצו, כמו המומלץ. שום דבר לא הסתיים ושום דבר לא נשבר.'])
  assert.ok(unmeasured.text.includes('אין מדידה של העובדים') && unmeasured.squares.gap === 3); assert.ok(gap.events[0].head.startsWith('לא נמדד') && gap.events[0].fixed); assert.deepEqual(gap.events[0].chips.map(c => c.t), ['טיפל: לא רשום', 'מ-15:00', 'המדידה חזרה ב-15:30']); assert.deepEqual([gap.cap, gap.squares.run, gap.squares.miss, gap.squares.gap > 0, gap.below], ['עובד רץ 30 דקות, 30 דקות לא נמדדו', 3, 0, true, false], 'a partly measured hour shows what ran and the hatched part'); assert.equal(yday.yday, true)
  const o = L(rdBoard(), { hours: { [b.key]: true, [quiet.key]: true, [a.key]: false } }).panel.day.rows
  assert.equal(o[0].open, false); assert.equal(o[2].more, 'אין אירוע רשום בשעות האלה.')
  const [live, done] = o[1].blocks
  assert.deepEqual([live.list, live.dl.map(x => x[0]), live.dl[0][1], live.link], [null, ['מה השתנה', 'מה זה אומר', 'גרסה'], 'עדכון ראשון. עדכון שני.', null])
  assert.deepEqual(done.list.map(x => [x.name, x.ref]), [['משימה ראשונה', '#31'], ['משימה שניה', '#32'], ['משימה שלישית', '#33']])
  const [prob, ans, wait] = a.blocks; assert.deepEqual(prob.dl.map(x => x[0]), ['מה קרה', 'מה זה אומר', 'מי מטפל', 'מתי']); assert.deepEqual(wait.dl.map(x => x[0]), ['מה צריך ממך', 'מה מחכה לזה']); assert.deepEqual(ans.dl[0], ['השאלה', 'שאלה על הקול']); assert.equal(wait.link.url, 'https://github.com/o/r/issues/5')
  const none = L(full).panel.day; assert.deepEqual([none.rows, none.chips, none.note], [[], [], 'אין יומן של היום'])
})
const row = (key, name, o = {}) => ({ key, name, open: 0, working: 0, waits: 0, blocked: 0, done_24h: 0, done_7d: 0, goal: null, items: [], ...o })
const AREAS = { partial: true, since: now - 3 * 86400, rows: [row('dot', 'Dot ו-Slack (הודעות)', { open: 17, working: 1, waits: 2, blocked: 3, done_24h: 4, done_7d: 9, goal: [1, 6], items: [{ n: 101, title: 'Calm the board', part: 'working' }, { n: 32, title: 'Fix the voice', part: 'waits_for_you' }, { n: 9, title: 'Parked one', part: 'parked' }] }),
  row('factory', 'Factory', { open: 4, subs: [row('tests', 'בדיקות', { open: 4, blocked: 1, items: [{ n: 55, title: 'Sub item', part: 'blocked' }] })] }), row('none', 'בלי תגית', { open: 5 })] }
const table = (ui, o = {}) => L({ ...full, areas: AREAS, topics: [{ id: 'dot', title: 'Dot', status: 'ok now', tone: 'plain', url: 'https://github.com/o/r/dot' }, ...topics], ...o }, ui).panel.table
t('3957: one row per sub-project at the end, the sums, an untagged row, a tap opens the list and the sub-projects; unknown is said in words', () => {
  const tb = table()
  assert.deepEqual(tb.rows.map(r => [r.name, r.small, r.nums]), [['Dot ו-Slack', 'הודעות', [17, 1, 2, 3, 4, 9]], ['המפעל', 'הרצה ומיזוג', [4, 0, 0, 0, 0, 0]], ['בלי תג', '', [5, 0, 0, 0, 0, 0]]])
  assert.deepEqual(tb.total.nums, [26, 1, 2, 3, 4, 9]); assert.ok(tb.note.includes('חלקית')); assert.ok(tb.rows.every(r => !r.open && !r.items.length && r.status === null)); assert.equal(tb.rows[2].untagged, true)
  assert.deepEqual(tb.rows[0].bar, { width: 1, work: 1, you: 2, blocked: 3, rest: 11 })
  const o = table({ area: 'dot' }).rows[0]
  assert.deepEqual(o.items.map(x => [x.ref, x.st.t, x.url]), [['(#101)', 'רצה', 'https://github.com/o/r/issues/101'], ['(#32)', 'מחכה לך', 'https://github.com/o/r/issues/32']]); assert.equal(o.items[0].note, 'בונה')
  assert.equal(o.more, 'ועוד 15 פתוחות במצבים אחרים'); assert.ok(o.link.url.endsWith('label%3Aarea%3Adot'), o.link.url); assert.deepEqual([o.status.status, o.status.url], ['ok now', 'https://github.com/o/r/dot'])
  const f = table({ area: 'factory', sub: 'factory/tests' }).rows[1]; assert.equal(f.subs[0].open, true); assert.deepEqual(f.subs[0].items.map(x => x.ref), ['(#55)']); assert.ok(f.subs[0].link.url.endsWith('label%3Asub%3Atests'))
  assert.ok(table({ area: 'none' }).rows[2].note.startsWith('משימות שעוד לא קיבלו תג. מטפל: לא רשום.')); assert.equal(L({ ...full, areas: null }).panel.table.note, 'אין נתוני תת-פרויקטים')
})
t('1362: topic status words: a topic with no row of its own is listed under the table, stale or empty is never green or red, a link only for https; the menu switch hides them', () => {
  const tb = table()
  assert.deepEqual(tb.extra.map(x => [x.name, x.status, x.tone, x.url]), [['Game', '2 PRs and 4 issues open', 'text', 'https://github.com/o/r'], ['Console', 'stale: no update for 20 min (last: mirror ok)', 'mute', null],
    ['Other', 'no status pushed yet', 'text', null]], 'Dot and Factory have rows of their own; a plain-http link is no link')
  assert.deepEqual(L({ ...full, areas: null, topics }).panel.table.extra.map(x => [x.name, x.tone]), [['Game', 'text'], ['Console', 'mute'], ['Other', 'text'], ['Factory', 'bad']], 'no sub-project data: every topic is listed')
  assert.equal(table({ area: 'factory' }).rows[1].status.tone, 'bad', 'a matched topic shows its words in its open row')
  assert.equal(L({ ...full, topics: [{ id: 'a', title: 'T', status: '', tone: 'plain', url: '' }] }).panel.table.extra[0].status, 'אין סטטוס')
  const off = table({ area: 'dot', hidden: { topics: true } }); assert.deepEqual([off.extra, off.rows[0].status], [[], null]); assert.equal(off.rows[0].items.length, 2)
  for (const x of [[], undefined]) assert.deepEqual(L({ ...full, topics: x }).panel.table.extra, [])
})
t('3404: all visible text of the short views and the menu is Hebrew', () => {
  const bad = []
  for (const b of [null, { ...full, at: now - 700 }]) { const l = L(b); for (const x of [l.header.title, l.headline.text, l.footer.text, ...l.sections.map(s => s.title)]) if (LATIN.test(x)) bad.push(x) }
  assert.deepEqual(bad, []); assert.deepEqual(L().sections.map(s => [s.id, s.title, s.mark]), [['topics', 'המצב במילים של הנושאים', '✓'], ['credit', 'הבדיקות בתשלום בתקציב', '✓']])
  assert.deepEqual(L(full, { hidden: { topics: true } }).sections.map(s => [s.shown, s.mark]), [[false, ''], [true, '✓']])
})
t('3404: unknown data is said in words, never a bare question mark, undefined or NaN', () => {
  const strs = (x, out = []) => { if (typeof x === 'string') out.push(x); else if (x && typeof x === 'object') for (const [k, v] of Object.entries(x)) if (k !== 'num') strs(v, out); return out }
  const bad = []
  for (const [name, b] of Object.entries({ full, unknownBoard, nulls: { at: now }, oldFile: { at: now - 601 }, missing: null })) for (const ui of [undefined, OPEN_UI])
    for (const x of strs(L(b, ui))) if (/(^|\s)\?(\s|$)/.test(x) || /undefined|NaN|null/.test(x)) bad.push(`${name}: ${x}`)
  assert.deepEqual([...new Set(bad)], [])
  assert.ok(L(unknownBoard).panel.tiles.every(x => x.tone === 'unknown'))
})
t('3954: the header says when it was updated and how old the oldest source is', () => {
  const at = (o = {}) => ({ lanes: now - 10, github: now - 100, usage: now - 20, ci: now - 30, ...o })
  assert.equal(L({ ...full, input_at: at() }).panel.head.fresh, 'עודכן ב-14:05, עכשיו · הנתון הישן ביותר: בן 2 דקות')
  assert.equal(L({ ...full, at: now - 180, input_at: at({ github: now - 7200 }) }).panel.head.fresh, `עודכן ב-14:05, לפני 3 דקות · הנתון הישן ביותר: בן 2 שעות · GitHub ישן מאז ${new Date((now - 7200) * 1000).toTimeString().slice(0, 5)}`)   // #5060: and since when GitHub was not read
  assert.equal(L(unknownBoard).panel.head.fresh, 'עודכן ב-14:05, עכשיו · גיל הנתונים לא ידוע'); assert.equal(ageHe(30), 'לפני 30 שניות'); assert.equal(ageHe(7200), 'לפני 2 שעות')
})
t('3404: stale and missing boards: only the short view, no old numbers', () => {
  const s = L({ ...full, at: now - 700 }); assert.equal(s.view, 'stale'); assert.equal(s.panel, null); assert.equal(s.footer.tone, 'need'); assert.ok(s.footer.text.includes('נתונים מ-14:05') && s.footer.text.includes('12 דקות'))
  assert.equal(STALE_S, 600); assert.ok(!flat(s).includes('Calm the board'))
  const m = L(null); assert.equal(m.view, 'missing'); assert.deepEqual([m.headline.text, m.footer.text, m.panel], ['עדיין אין נתוני לוח', 'אין קובץ נתונים', null]); assert.equal(m.header.title, 'המפעל')
})
t('3404: layout never mutates its input, ignores unknown fields, and raises nothing by itself (no toast, sound, window or action in its output)', () => {
  const b = rdBoard(), before = flat(b); L(b, OPEN_UI); assert.equal(flat(b), before)
  assert.doesNotThrow(() => L({ ...full, surprise: { a: 1 } }))
  const out = flat(L(b, OPEN_UI)); for (const bad of ['toast', 'sound', 'beep', 'notify', 'popup', 'window', 'alert(']) assert.ok(!out.includes(bad), bad)
})
t('3404 / 3474: trailing punctuation after a number or Latin word in a Hebrew line sits on its left, for every mark; English-only lines keep theirs', () => {
  assert.equal(visual('נשארו 3: הכול'), 'לוכה :3 וראשנ'); assert.equal(visual('12:30. סיום'), 'םויס .12:30'); assert.equal(visual('נגמר ב-14:05; מחר'), 'רחמ ;14:05-ב רמגנ')
  assert.equal(visual('USAGE-X, שקטה'), 'הטקש ,USAGE-X'); assert.equal(visual('50%, לפני'), 'ינפל ,50%'); assert.equal(visual('כל הכבוד!'), '!דובכה לכ'); assert.equal(visual('3.5'), '3.5')
  for (const en of ['No API credit data.', 'a, b', 'stale: no update (last: ok)']) assert.equal(visual(en), en, 'English only: unchanged')
  assert.equal(visual('לפני 24.12, הערכה'), 'הכרעה ,24.12 ינפל'); assert.equal(visual('לפני 24.12. הערכה'), 'הכרעה .24.12 ינפל'); assert.equal(visual('3.0 ימים'), 'םימי 3.0')
})

// ---- the question card (#3409)
t('5327: with the link to the other machine marked down (away_view.py marks it only when the data is old, #5749), the board shows the time of the last data and no numbers', () => {
  const s = L({ ...full, at: now - 90, at_local: '14:03', from_machine: 'server', link_down: 'server' })
  assert.equal(s.view, 'stale'); assert.equal(s.panel, null); assert.equal(s.dialog, null)
  assert.equal(s.headline.text, 'אין קשר למחשב שאליו עבר המפעל')
  assert.ok(s.footer.text.includes('נתונים אחרונים מ-14:03') && s.footer.text.includes('2 דקות'), s.footer.text)
  assert.equal(L({ at: 0, from_machine: 'server', link_down: 'server' }).footer.text, 'עדיין לא התקבלו נתונים ממנו')
  assert.equal(L({ at: 0, from_machine: 'server' }).view, 'missing', 'the link is up, the other machine has no board yet')
  assert.equal(L({ ...full, from_machine: 'server' }).view, 'fresh', 'its data shows as any board does')
})
t('3409: no dialog unless one is asked for; a bad index, a stale board or no question gives none', () => {
  assert.equal(L(DB).dialog, null); assert.equal(L(DB, {}).dialog, null)
  for (const d of [-1, 3, 1.5, '0', 'gone', null, NaN]) assert.equal(L(DB, { dialog: d }).dialog, null, String(d))
  assert.equal(L({ ...DB, owner_q: 0, owner_qs: [] }, { dialog: 0 }).dialog, null); assert.equal(L({ ...DB, owner_q: null, owner_qs: null }, { dialog: 0 }).dialog, null)
  assert.equal(layout({ ...DB, at: now - 700 }, now, { dialog: 0 }).dialog, null, 'a stale board shows no old question')
})
t('3409: the dialog has the card fields of the console: kind, wait, position, title, ask, recommended, why, why-you, blocks, options with the recommended first', () => {
  const d = L(DB, { dialog: 0 }).dialog
  assert.deepEqual([d.kind, d.position, d.waits], ['שאלה', '1 מתוך 3', 'מחכה 40 דקות'])
  assert.equal(d.title, 'להעלות את התקרה?'); assert.deepEqual(d.details, ['עוד שורה של פרטים'])
  assert.deepEqual(d.options.map(o => [o.n, o.text, o.recommended]), [[1, 'כן', true], [2, 'לא', false]])
  assert.equal(d.recommended.text, 'כן'); assert.equal(d.why.text, 'התקרה נמוכה מדי'); assert.equal(d.whyYou.text, 'כסף או מגבלת תשלום')
  assert.ok(d.blocks.text.includes('2 משימות') && d.blocks.text.includes('#5 משהו'), d.blocks.text)
  assert.deepEqual([d.recommended.label, d.why.label, d.whyYou.label, d.blocks.label], ['מומלץ', 'למה', 'למה זה אצלך (לא מאושר אוטומטית)', 'מה זה חוסם'])
  const m = L(DB, { dialog: 1 }).dialog
  assert.equal(m.kind, 'אישור מיזוג'); assert.deepEqual(m.options.map(o => o.text), ['אשר מיזוג', 'לא עכשיו']); assert.equal(m.position, '2 מתוך 3')
  assert.ok(m.hover.includes('גיל הנתון'), m.hover)
})
t('3409: a recommended option is listed first; nothing is invented for a card with no why, no options or no address', () => {
  const rec2 = L({ ...DB, owner_qs: [{ ...QD[0], text: 'מה לעשות? 1) לא 2) כן (מומלץ)' }, QD[1], QD[2]] }, { dialog: 0 }).dialog
  assert.deepEqual(rec2.options.map(o => [o.n, o.text, o.recommended]), [[2, 'כן', true], [1, 'לא', false]], 'recommended first, own number kept')
  const bare = L(DB, { dialog: 2 }).dialog
  assert.deepEqual(bare.options, []); assert.equal(bare.recommended.text, 'אין המלצה רשומה'); assert.equal(bare.why.text, 'אין סיבה רשומה'); assert.equal(bare.whyYou.text, 'אין סיבה רשומה'); assert.equal(bare.blocks.text, 'לא רשום מה זה חוסם')
  assert.equal(bare.url, null); assert.equal(bare.waits, 'לא ידוע כמה זמן מחכה')
  assert.equal(L({ ...DB, owner_qs: [{ ...QD[0], console: 'http://x.test' }, QD[1], QD[2]] }, { dialog: 0 }).dialog.url, null, 'a non-https address is no link'); assert.equal(L({ ...DB, owner_qs: [{ ...QD[0], console: null }, QD[1], QD[2]] }, { dialog: 0 }).dialog.url, null, 'no console address: plain text and a notice')
  assert.ok(bare.notice.includes('אין כרגע קישור'), bare.notice)
})
t('3409: the dialog follows the card by its key: a refresh that moves or removes the list never shows another card', () => {
  assert.equal(L(DB, { dialog: 'k2' }).dialog.title, 'אישור מיזוג ל-Fix the voice (#32)')
  const moved = { ...DB, owner_qs: [QD[2], QD[0], QD[1]] }; assert.equal(L(moved, { dialog: 'k2' }).dialog.kind, 'אישור מיזוג'); assert.equal(L(moved, { dialog: 'k2' }).dialog.position, '3 מתוך 3')
  assert.equal(L({ ...DB, owner_qs: [QD[0]] }, { dialog: 'k2' }).dialog, null, 'its card is gone: no dialog'); assert.deepEqual(L(DB).panel.needs.decide.map(x => x.dialog), ['k1', 'k2', 2])
})
t('3409: the recommended mark is the console one: (מומלץ), [מומלץ], מומלץ and recommended, any case', () => {
  for (const mark of ['(מומלץ)', '[מומלץ]', 'מומלץ', '(Recommended)', '[recommended]']) {
    const d = L({ ...DB, owner_qs: [{ ...QD[0], text: `מה? 1) לא 2) כן ${mark}` }, QD[1], QD[2]] }, { dialog: 0 }).dialog
    assert.deepEqual(d.options.map(o => [o.text, o.recommended]), [['כן', true], ['לא', false]], mark) }
})
t('3409: previous / next stay inside the list; every button opens the exact card in the console (no answer is recorded from the panel)', () => {
  assert.deepEqual([L(DB, { dialog: 'k1' }).dialog.prev, L(DB, { dialog: 'k1' }).dialog.next], [null, 'k2']); assert.deepEqual([L(DB, { dialog: 'k2' }).dialog.prev, L(DB, { dialog: 'k2' }).dialog.next], ['k1', 2]); assert.deepEqual([L(DB, { dialog: 2 }).dialog.prev, L(DB, { dialog: 2 }).dialog.next], ['k2', null], 'a card with no key is followed by its place')
  const d = L(DB, { dialog: 'k1' }).dialog
  assert.equal(d.url, CON + 'k1', 'the console card, not the GitHub comment'); assert.ok(!JSON.stringify(d).includes('issues/1#c1')); assert.ok(d.options.every(o => o.url === d.url), 'an option opens the card'); assert.equal(d.other.url, d.url); assert.equal(d.detailsLink.url, d.url)
  assert.ok(d.notice.includes('הקונסולה') && d.notice.includes('התשובה'), d.notice)
  const keys = JSON.stringify(Object.keys(d)); for (const bad of ['answer', 'command', 'token', 'key', 'run', 'received']) assert.ok(!keys.includes(bad), 'no ' + bad)
})
t('3726: a to-do step has no question dialog: it is a step card, asking for its dialog gives none, previous / next skip it', () => {
  const step = text => ({ text, en: '', window: '', url: '', title: '', merge: false, todo: true, old: false, since: now - 3600 })
  const B3 = { ...full, owner_q: 6, owner_qs: [step('להכניס מפתח'), QD[0], step('לאשר דומיין'), QD[1], step('צעד אחרון'), QD[2]] }
  const nd = L(B3).panel.needs
  assert.deepEqual(nd.decide.map(r => r.dialog), ['k1', 'k2', 5], 'only a question opens a dialog'); assert.deepEqual(nd.todo.map(x => x.title), ['להכניס מפתח', 'לאשר דומיין', 'צעד אחרון'])
  for (const i of [0, 2, 4]) assert.equal(L(B3, { dialog: i }).dialog, null, 'a step is no dialog (place ' + i + ')')
  const d1 = L(B3, { dialog: 'k1' }).dialog; assert.deepEqual([d1.prev, d1.next, d1.position], [null, 'k2', '1 מתוך 3'])
  const d2 = L(B3, { dialog: 'k2' }).dialog; assert.deepEqual([d2.prev, d2.next, d2.position], ['k1', 5, '2 מתוך 3'])
  const d3 = L(B3, { dialog: 5 }).dialog; assert.deepEqual([d3.prev, d3.next, d3.position], ['k2', null, '3 מתוך 3'])
})
t('3409: the dialog text is all Hebrew (no Latin letter except names from data)', () => {
  const bad = []
  for (const i of [0, 1, 2]) { const d = L(DB, { dialog: i }).dialog; const strs = [d.kind, d.position, d.waits, d.title, ...d.details, d.recommended.label, d.recommended.text, d.why.label, d.why.text, d.whyYou.label, d.whyYou.text, d.blocks.label, d.blocks.text, d.notice, d.other.text, d.detailsLink.text, d.prevText, d.nextText, d.closeText, d.hover, ...d.options.map(o => o.text)]
    for (const s of strs) if (typeof s !== 'string' || !s.trim()) bad.push(`${i}: empty ${s}`); else if (LATIN.test(s.replace(/PR|PASS|#\d+|Fix the voice/g, ''))) bad.push(`${i}: ${s}`) }
  assert.deepEqual(bad, [])
})
t('3409: asking for a dialog changes nothing else and the board is not touched', () => {
  const before = flat(DB); const a = L(DB), b2 = L(DB, { dialog: 1 }); assert.equal(flat(DB), before); assert.deepEqual({ ...b2, dialog: null }, a)
})
const shift = o => JSON.parse(JSON.stringify(o), (k, v) => typeof v === 'number' && v > now - 200000 && v <= now + 100 ? v - now + real : v)   // the view draws with the real clock: every time of the fixture moves with it
const fresh = () => shift({ ...full, at: now - 5 })
// ---- main.js against a recording stub of the herdr-app modules (#1233). The stub cannot know the real API (that is checked on the PC with herdr-app check + shot);
// it proves main.js loads, draws the layout's texts, wires the clicks, and only calls what a read-only board may call.
const STUB_PKG = JSON.stringify({ type: 'module', main: 'index.js' })
const STUB_EL = `const el = (tag) => { const o = { tag, kids: [], calls: [], _id: null, handlers: {} }
  const p = new Proxy(o, { get(t, k) {
    if (k in t || typeof k === 'symbol') return t[k]
    if (k === 'child') return (c) => { t.kids.push(c); return p }
    if (k === 'children') return (cs) => { t.kids.push(...cs); return p }
    if (k === 'id') return (v) => { t._id = v; return p }
    if (k === 'on_click') return (f) => { t.handlers.click = f; return p }
    return (...a) => { t.calls.push([k, ...a]); return p } } })
  return p }
`
const mkApp = ({ link = true, board, agents = agentsLive, shared, preview = false } = {}) => {
  const dir = mkdtempSync(path.join(tmpdir(), 'app-main-')), nm = path.join(dir, 'node_modules')
  const stub = (name, src) => { mkdirSync(path.join(nm, name), { recursive: true }); writeFileSync(path.join(nm, name, 'package.json'), STUB_PKG); writeFileSync(path.join(nm, name, 'index.js'), src) }
  stub('gpui-kit', `${STUB_EL}export class View {}\nexport const div = () => el('div')\n${link ? "export const Link = { new: (id) => { const e = el('link'); e.linkId = id; return e } }\n" : ''}`)
  stub('gpui-base', `${STUB_EL}export const v_flex = () => el('v')\nexport const h_flex = () => el('h')\nexport const ScrollHandle = { new: () => ({ scroll_to_item: (i) => globalThis.__scrolls.push(i) }) }\n`)
  stub('herdr', `export const settings = () => ({ zoom: 1.3 })
export const readTextFile = async () => globalThis.__boardText ?? null
export const agents = () => globalThis.__agents
export const watchFolder = (d, ...rest) => { if (rest.length) throw new Error('watchFolder(path) takes one argument and returns a promise (herdr.d.ts)'); globalThis.__watch = [d]; return new Promise((res) => { globalThis.__fire = res }) }
export const setShared = (k, v) => { globalThis.__shared = [k, JSON.parse(JSON.stringify(v))] }
${shared ? 'export const shared = (k) => { globalThis.__sharedKey = k; return globalThis.__sharedIn }\n' : ''}`)
  const bfile = preview ? path.join(dir, 'panel-preview', 'panel', 'board.json') : path.join(dir, 'board.json')
  if (preview) mkdirSync(path.dirname(bfile), { recursive: true })
  writeFileSync(path.join(dir, 'main.js'), readFileSync(new URL('./main.js', import.meta.url), 'utf8').replace('__BOARD_JSON__', bfile.replaceAll('\\', '/')))
  writeFileSync(path.join(dir, 'board.js'), readFileSync(new URL('./board.js', import.meta.url), 'utf8'))
  writeFileSync(path.join(dir, 'package.json'), JSON.stringify({ type: 'module' }))
  globalThis.__agents = agents; globalThis.__boardText = board === undefined ? JSON.stringify(fresh()) : board; globalThis.__shared = null; globalThis.__sharedIn = shared; globalThis.__scrolls = []
  return dir
}
const mount = async (opts = {}) => {
  const dir = mkApp(opts), pending = [], timers = []
  const { default: Cls } = await import(pathToFileURL(path.join(dir, 'main.js')).href + '?' + Math.random())
  // the watch loop never ends: spawn does not wait for it
  const cx = { timer: { every: (ms, f) => timers.push([ms, f]), after: (ms, f) => f() }, spawn: (f) => { pending.push(Promise.race([f(cx), new Promise(r => setImmediate(r))])) } , notify: () => { cx.n++ }, n: 0 }
  if (opts.parts) cx.new = (C, props) => { const view = new C(); view.init(props, cx); return { view, set_props: () => { cx.propsSet = (cx.propsSet || 0) + 1 }, tag: 'entity', kids: [], calls: [] } }   // #3954: nested views
  const v = new Cls(); v.init({}, cx)
  await Promise.all(pending); await new Promise(r => setImmediate(r))
  return { v, cx, timers, dir }
}
// #3954: a text the view broke into lines (marked 'wrapped') reads as one text again
const texts = (e) => typeof e === 'string' ? [e] : e && e.kids ? (e.calls.some(c => c[0] === 'wrapped') ? [visual(e.kids.flatMap(texts).map(visual).join(' '))] : e.kids.flatMap(texts)) : []
const OPEN = { open: { health: true, tasks: true, budget: true, later: true }, hidden: {} }   // #3954: the folded lines opened
const find = (e, id) => e && typeof e === 'object' ? (e._id === id ? e : (e.kids || []).map(k => find(k, id)).find(Boolean)) : undefined
const calls = (e, name) => e && typeof e === 'object' ? [...(e.calls || []).filter(c => c[0] === name), ...(e.kids || []).flatMap(k => calls(k, name))] : []
const shown = (v) => texts(v.render()).map(visual).join(' | ').replace(/\u200E/g, '')   // #3470: the view draws display order; visual() twice gives the logical text back, which the older tests look for
const anyLink = (e) => e && typeof e === 'object' ? (e.tag === 'link' ? e : (e.kids || []).map(anyLink).find(Boolean)) : undefined

const main = readFileSync(new URL('./main.js', import.meta.url), 'utf8')
t('main.js: read-only guard, the mockup colours, listed install files', () => {
  for (const bad of ['process.env', 'exec(', 'fetch(', 'writeTextFile', 'setTimeout', 'register(', 'hc(', 'run(', 'child_process', 'XMLHttpRequest', 'WebSocket'])
    assert.ok(!main.includes(bad), bad)
  assert.match(main, /export default class \w+ extends View/)
  assert.deepEqual(readdirSync(new URL('.', import.meta.url)).filter(f => ['board.js', 'main.js', 'mod.json'].includes(f)).sort(), ['board.js', 'main.js', 'mod.json'])
})
t('3409: the mod holds no key, token or answer command (the fallback dialog only shows the card and opens it in the console)', () => {
  const all = (main + readFileSync(new URL('./board.js', import.meta.url), 'utf8') + readFileSync(new URL('./mod.json', import.meta.url), 'utf8'))
  for (const bad of ['panel-answer', 'qwin', 'owner_q.py', 'push_key', 'read_key']) assert.ok(!all.includes(bad), bad)
  assert.ok(!/authorization|bearer|api[_-]?key|secret|password|(?<!theme )tokens?\b/i.test(all), 'no key, token or secret (theme tokens are colours)')
})
t('3404: main.js raises nothing by itself: no toast, sound, window, notification or run call', () => {
  for (const bad of ['toast', 'beep', 'sound', 'popup', 'openWindow', 'open_window', 'showMessage', 'Notification', 'notify_user', 'spawnTerminal', 'terminal.open', 'openUrl', 'H.open', 'shell('])
    assert.ok(!main.includes(bad), bad)
  assert.ok(!/\bH\.(?!theme|shared|setShared|readTextFile|watchFolder|settings)\w+\(/.test(main.replace(/typeof H\.\w+/g, '')), 'only these herdr calls: theme, shared, setShared, readTextFile, watchFolder, settings')
})
const tick = () => new Promise(r => setImmediate(r))
const reload = async (v, board) => { globalThis.__boardText = JSON.stringify(board); v.refresh(v.cx); for (let i = 0; i < 3; i++) await tick() }
const tap = (v, id, ...args) => { const e = find(v.render(), id); assert.ok(e && e.handlers.click, 'clickable: ' + id); e.handlers.click(...args) }
const links = (e, out = []) => { if (e && typeof e === 'object') { if (e.tag === 'link') out.push([e.linkId, e.calls.find(c => c[0] === 'href')[1], e]); (e.kids || []).forEach(k => links(k, out)) } return out }
const questions = () => shift({ ...fresh(), owner_qs: QD, owner_q: 3 })
// the redesign's own data uses the real clock already, so its hours line up with the strip's
const viewBoard = () => ({ ...fresh(), areas: AREAS, redesign: RD(real, HOURS(real)), owner_later: [{ text: 'צעד לאחר כך', on: 'משימה (#3)', when: 'לא ידוע: אין תאריך', url: 'https://github.com/o/r/issues/8' }] })   // #5060: the one Later list
await (async () => {
  const run = async (name, fn) => { await fn(); n++; console.log('ok', name) }
  await run('3954 main.js draws the sections in the mockup order, in Hebrew', async () => {
    const { v, timers } = await mount({ board: JSON.stringify(viewBoard()), shared: OPEN })
    const s = shown(v)
    const order = ['המפעל', 'דורש אותך', 'אפשר להתחיל', 'מוזגו היום', 'משימות פתוחות', 'לביצוע: 16', 'רצות עכשיו: 2', 'נבנו: 3', 'למה הן עוד לא התחילו', 'First ready', 'עובדים עכשיו', 'Calm the board', 'מימין לשמאל', 'להחליט', 'לעשות עכשיו', 'אחר כך', 'בריאות', 'בדיקות הענף הראשי', 'תקציב', 'היום, שעה אחר שעה', 'מצב לפי תת-פרויקט', 'סך הכול']
    let at = -1; for (const w of order) { const i = s.indexOf(w, at + 1); assert.ok(i > at, `${w} comes after the previous one`); at = i }
    assert.deepEqual(timers.map(x => x[0]), [20000]); assert.equal(calls(v.render(), 'overflow_y_scrollbar').length, 1); assert.ok(find(v.render(), 'factory-menu'))
    for (let i = 1; i <= 5; i++) assert.ok(s.includes(`צעד מספר ${i}`), 'every step is drawn ' + i)
    assert.ok(s.includes('python x.py') && !/undefined|NaN/.test(s))
  })
  await run('3404 main.js: every hover of the panel is attached (tiles, strip hours, step ages, the alarms line)', async () => {
    const { v } = await mount({ board: JSON.stringify(viewBoard()), shared: OPEN })
    for (let i = 0, k = -1; i < 30 && k !== calls(v.render(), 'tooltip').length; i++) k = calls(v.render(), 'tooltip').length   // #3591: a slow first pass may leave the NEW hovers to the next pass
    const p = v.layoutNow().panel, drawn = new Set(calls(v.render(), 'tooltip').map(c => c[1]))
    const hovers = [...p.tiles.map(x => x.hover), ...p.workers.strip.map(x => x.hover), ...p.needs.todo.map(x => x.age), p.folds[0].footHover]
    assert.equal(hovers.length, 6 + 24 + 5 + 1); assert.deepEqual(hovers.filter(h => !h || !drawn.has(tipText(h))), [], 'hover texts that the view does not attach')
  })
  await run('3954 main.js: a tap on a number goes to the section that explains it (and opens its line)', async () => {
    const want = { needs: 'needs', workers: 'workers', start: 'tasks', done: 'dayhead', health: 'fold-health', week: 'fold-budget' }
    for (const [key, section] of Object.entries(want)) {
      const { v } = await mount({ board: JSON.stringify(viewBoard()) }); v.render(); tap(v, 'tile-' + key); v.render()
      assert.deepEqual(globalThis.__scrolls, [v.order.length - 1, v.order.indexOf(section)], `${key}: to the end, then back up to ${section}`)
      if (section === 'tasks' || section.startsWith('fold-')) assert.equal(globalThis.__shared[1].open[section.replace('fold-', '')], true, key + ' opens its line'); else assert.equal(globalThis.__shared, null, key + ': nothing is saved')
    }
  })
  await run('#6734 main.js: a tap on the "to do" line opens it and a second tap closes it; with nothing to do there is no open section', async () => {
    const { v } = await mount({ board: JSON.stringify(viewBoard()) }), open = () => shown(v).includes('למה הן עוד לא התחילו')
    assert.ok(!open()); tap(v, 'tasks-todo'); assert.ok(open()); tap(v, 'tasks-todo'); assert.ok(!open())
    const b = viewBoard(), none = await mount({ board: JSON.stringify({ ...b, work: { ...b.work, split: { ...b.work.split, todo: {} } } }), shared: OPEN })
    assert.ok(!shown(none.v).includes('למה הן עוד לא התחילו'))
  })
  await run('3954 main.js: a tap on an hour of the strip opens that hour in the day list; a row opens and closes', async () => {
    const { v } = await mount({ board: JSON.stringify(viewBoard()) }); v.render()
    const hours = viewBoard().redesign.day.hours, ts = String(hours[1].ts)
    assert.ok(!shown(v).includes('משימה שלישית'))
    tap(v, 'dc-' + ts); assert.ok(shown(v).includes('משימה שלישית'), 'the hour is open'); assert.equal(v.hours[ts], true); assert.equal(globalThis.__scrolls.at(-1), v.order.indexOf('row0'))
    tap(v, 'hour-' + ts); assert.ok(!shown(v).includes('משימה שלישית'))
    tap(v, 'hour-' + ts); assert.ok(shown(v).includes('משימה שלישית')); assert.equal(globalThis.__shared, null, 'open hours are not saved')
  })
  await run('3954 main.js: the copy button writes the step command to the clipboard and says so', async () => {
    const { v } = await mount({ board: JSON.stringify(viewBoard()) }); let clip = null
    assert.ok(shown(v).includes('העתק פקודה')); assert.equal(find(v.render(), 'copy-todo0-1'), undefined, 'no command: no button')
    tap(v, 'copy-todo0-0', {}, { write_to_clipboard: c => { clip = c } }); assert.equal(clip, 'python x.py'); assert.ok(shown(v).includes('הועתק'))
  })
  await run('3954 / 3957 main.js: the "later" box opens; a table row opens its tasks and its sub-project, and closes', async () => {
    const { v } = await mount({ board: JSON.stringify(viewBoard()) })
    assert.ok(!shown(v).includes('צעד לאחר כך')); tap(v, 'fold-later'); assert.ok(shown(v).includes('צעד לאחר כך') && shown(v).includes('מחכה למשימה') && shown(v).includes('לא ידוע: אין תאריך'))
    assert.ok(!shown(v).includes('Parked one') && !shown(v).includes('Sub item'))
    tap(v, 'area-dot'); assert.ok(shown(v).includes('כל 17 המשימות') && !shown(v).includes('צעדי היעד'), 'the row lists its tasks; no line the mockup does not have')
    tap(v, 'area-factory'); assert.ok(!shown(v).includes('כל 17 המשימות'), 'one row open at a time')
    tap(v, 'area-factory/tests'); assert.ok(shown(v).includes('Sub item')); tap(v, 'area-factory'); assert.ok(!shown(v).includes('Sub item'))
  })
  await run('4055 main.js: a layout that throws never leaves the panel black: it says why', async () => {
    const { v } = await mount()
    v.board = { at: now, get tiles() { throw new Error('boom-in-layout') } }; v.cache = null
    let el; assert.doesNotThrow(() => { el = v.render() })
    const said = shown({ render: () => el })
    assert.ok(said.includes('boom-in-layout'), said)
    assert.ok(said.includes('אי אפשר לצייר את הלוח'), said)   // the Hebrew headline (a wrong form such as 'להיצייר' fails here)
    const w = await mount(); w.v.draw = () => { throw new Error('boom-in-draw') }
    let el2; assert.doesNotThrow(() => { el2 = w.v.render() }); assert.ok(shown({ render: () => el2 }).includes('אי אפשר לצייר את הלוח'), 'a drawing that throws is caught too (#5060 / main)')
    const x = await mount(); x.v.build = () => { throw new Error('boom-in-part') }
    let el3; assert.doesNotThrow(() => { el3 = x.v.part('tiles', x.v.layoutNow()) }); assert.ok(shown({ render: () => el3 }).includes('boom-in-part'), 'one section that throws says so')
  })
  await run('5061 main.js draws the provider rows, the provider under a running row, the one move line and the health line that says whom it is for', async () => {
    const b = { ...viewBoard(), providers: { ...PROV, move: { issue: 7, text: 'Codex astra high -> Claude opus high' } }, running: [{ ...fresh().running[0], by: { provider: 'codex', mode: 'local', model: 'astra', effort: 'high' } }, fresh().running[1]] }
    const { v } = await mount({ board: JSON.stringify(b), shared: OPEN })
    const s = shown(v)
    for (const w of ['Claude', '34%', 'לא ידוע', 'בלי משימות חדשות', 'astra · high', 'במחשב', 'עצירה 50% · סוף 60%', 'ספק נחסם, המשימה עברה', 'לא בשבילך: הסוכנים מטפלים בזה']) assert.ok(s.includes(w), w)
    assert.ok(s.indexOf('34%') > s.indexOf('תקציב'), 'the provider week rows are in the budget fold, not in the workers list (owner 21 Dec)')
    assert.ok(!shown((await mount({ board: JSON.stringify({ ...viewBoard(), providers: PROV }), shared: OPEN })).v).includes('ספק נחסם'), 'no move line when nothing moved')
  })
  await run('4055 main.js: a stale PREVIEW board says the writer stopped and how to start it again or go back', async () => {
    globalThis.__boardText = null
    const { v } = await mount({ preview: true, board: JSON.stringify({ ...fresh(), at: real - 3600 }) })
    const said = shown(v)
    assert.ok(said.includes('preview.py on') && said.includes('preview.py off'), said)
    const plain = await mount({ board: JSON.stringify({ ...fresh(), at: real - 3600 }) })
    assert.ok(!shown(plain.v).includes('preview.py'), 'the normal panel does not talk about the preview')
  })
  await run('3398 main.js: the board file is read when its folder changes (watchFolder on the folder, 20 s timer is the fallback)', async () => {
    globalThis.__watch = null; globalThis.__fire = null
    const { v, cx, timers, dir } = await mount()
    assert.ok(globalThis.__watch, 'watchFolder is called'); assert.equal(globalThis.__watch[0], dir.replaceAll('\\', '/'))
    assert.deepEqual(timers.map(x => x[0]), [20000])
    for (let round = 1; round <= 2; round++) {   // a loop: it waits again after every change
      globalThis.__boardText = JSON.stringify({ ...fresh(), owner_q: 6 + round, owner_qs: Array(6 + round).fill(full.owner_qs[0]) }); const n0 = cx.n, fire = globalThis.__fire
      fire(); await tick(); await tick(); await tick()
      assert.ok(cx.n > n0, 'a change redraws (round ' + round + ')'); assert.equal(v.layoutNow().panel.needs.count, 6 + round)
      assert.notEqual(globalThis.__fire, fire, 'it called watchFolder again')
    }
  })
  await run('3470 / 3474 main.js: Hebrew in display order, right to left: title right and menu left, the numbers from the right', async () => {
    const { v } = await mount()
    const l = layout(JSON.parse(globalThis.__boardText), Date.now() / 1000), drawn = texts(v.render())
    for (const x of [l.header.title, l.panel.tiles[0].label, l.panel.workers.title]) { assert.ok(drawn.includes(visual(x)), 'drawn in display order: ' + x); assert.notEqual(visual(x), x); assert.ok(!drawn.includes(x), 'not in logical order: ' + x) }
    const has = (e, f) => e && typeof e === 'object' ? (f(e) ? e : (e.kids || []).map(k => has(k, f)).find(Boolean)) : undefined
    const hdr = has(v.render(), e => (e.kids || []).some(c => c._id === 'factory-menu'))
    assert.equal(hdr.kids.at(-1)._id, 'factory-menu', 'menu button on the left (last)'); assert.deepEqual(texts(hdr.kids[0]), [visual(l.header.title)], 'title on the right (first)'); assert.ok(hdr.calls.some(c => c[0] === 'flex_row_reverse'))
    const tilesRow = has(v.render(), e => (e.kids || []).length === 6 && e.kids.every(k => String(k._id).startsWith('tile-')))
    assert.deepEqual(tilesRow.kids.map(k => k._id), l.panel.tiles.map(x => 'tile-' + x.key), 'six numbers in source order'); assert.ok(tilesRow.calls.some(c => c[0] === 'flex_row_reverse'), 'the first on the right')
  })
  await run('3602 main.js: the six numbers fit their boxes at every width: no line of a tile is wider than the tile', async () => {
    const wide = []
    for (const width of [320, 400, 590, 900]) {
      const { v } = await mount(); v.width = width
      const inner = Math.max(240, width - 28), cols = width >= 528 ? 6 : 3, tw = Math.floor((inner - 6 * (cols - 1)) / cols)
      for (const x of v.layoutNow().panel.tiles) (function walk(e) {
        if (!e || typeof e !== 'object') return
        const size = e.calls.find(c => c[0] === 'text_size')
        if (size) for (const s of e.kids.filter(k => typeof k === 'string')) if (s.length * size[1] * 0.52 > tw - 10) wide.push(`${width}px ${x.key}: ${visual(s)}`)
        e.kids.forEach(walk)
      })(find(v.render(), 'tile-' + x.key))
    }
    assert.deepEqual(wide, [], 'tile lines too wide: ' + wide.join(', '))
  })
  await run('3954 main.js: the panel follows the width herdr gives it', async () => {
    const { v, cx } = await mount(); const size = calls(v.render(), 'on_size_change')[0][1], n0 = cx.n
    size({ width: 400 * 1.3 }); assert.equal(Math.round(v.width), 400); assert.ok(cx.n > n0)
    size({ width: 402 * 1.3 }); assert.equal(Math.round(v.width), 400, 'a small change is ignored')
  })
  await run('3404 main.js: links open https addresses (one by one, running task, its PR, the next ready, a step); no Link API = plain text', async () => {
    const { v } = await mount({ board: JSON.stringify(viewBoard()), shared: OPEN })
    const all = links(v.render()), urls = all.map(h => h[1])
    for (const u of ['https://github.com/x/y/issues/1#c1', 'https://github.com/o/r/issues/101', 'https://github.com/o/r/pull/55', 'https://github.com/o/r/issues/21', 'https://github.com/o/r/issues/9', 'https://github.com/o/r/issues']) assert.ok(urls.includes(u), u)
    assert.ok(urls.every(u => u.startsWith('https://'))); assert.equal(new Set(all.map(h => h[0])).size, all.length, 'every link has its own id')
    assert.ok(all.every(h => texts(h[2]).length || h[2].kids.length), 'a link has content')
    const plain = await mount({ link: false }); assert.ok(shown(plain.v).includes('Calm the board')); assert.equal(anyLink(plain.v.render()), undefined)
  })
  await run('3404: all the visible text of the open panel is Hebrew (names and units from data excepted)', async () => {
    const DATA = /Calm the board|A very long title[^|]*|Fix the voice|orchestrator|later|First ready|Second ready|Parked one|Sub item|Factory|Dot|Slack|Console|ok|x\.py|python|API|PRs?\b|CI\b/g
    const { v } = await mount({ board: JSON.stringify(viewBoard()), shared: OPEN })
    const bad = []
    for (const s of [...texts(v.render()).map(visual), ...calls(v.render(), 'tooltip').map(c => c[1].split('\n').map(visual).join(' '))]) if (LATIN.test(s.replace(DATA, ''))) bad.push(s)
    assert.deepEqual(bad, [], 'Latin letters left in the visible text')
  })
  await run('3409 main.js: a question opens its card over the panel (row or button); previous / next / close; the option buttons open the card in the console; nothing is written or sent', async () => {
    const { v, cx } = await mount({ board: JSON.stringify(questions()) }); const n0 = cx.n
    assert.ok(!shown(v).includes('למה זה אצלך')); assert.ok(find(v.render(), 'needs-row-k1') && find(v.render(), 'needs-row-2') && find(v.render(), 'needs-act-k2'), 'a row and a button per question')
    tap(v, 'needs-row-k1'); assert.ok(cx.n > n0)
    let s = shown(v)
    for (const w of ['שאלה', '1 מתוך 3', 'מחכה 40 דקות', 'להעלות את התקרה?', 'עוד שורה של פרטים', 'מומלץ', 'כן', 'למה', 'התקרה נמוכה מדי', 'למה זה אצלך (לא מאושר אוטומטית)', 'כסף או מגבלת תשלום', 'מה זה חוסם', '2 משימות', 'לא', 'הקודם', 'תשובה אחרת', 'פרטים', 'הבא', 'סגור']) assert.ok(s.includes(w), w)
    assert.ok(!s.includes('עובדים עכשיו'), 'the dialog is over the panel')
    const hrefs = links(v.render()).map(h => h[1])
    assert.equal(hrefs.filter(u => u === CON + 'k1').length, 4, 'option 1, option 2, other answer, details all open the console card: ' + hrefs.length)
    assert.equal(find(v.render(), 'dialog-prev'), undefined, 'no previous on the first card'); tap(v, 'dialog-next'); s = shown(v)
    assert.ok(s.includes('אישור מיזוג') && s.includes('2 מתוך 3') && s.includes('אשר מיזוג')); tap(v, 'dialog-prev'); assert.ok(shown(v).includes('1 מתוך 3'))
    tap(v, 'dialog-close'); assert.ok(shown(v).includes('עובדים עכשיו') && !shown(v).includes('למה זה אצלך'))
    tap(v, 'needs-act-k2'); assert.ok(shown(v).includes('2 מתוך 3'))
    assert.equal(globalThis.__shared, null, 'the open dialog is not saved, nothing is written')
  })
  await run('3409 main.js: a shorter list after a refresh keeps a valid card; a card that is gone closes and does not come back', async () => {
    const { v } = await mount({ board: JSON.stringify(questions()) }); v.render(); tap(v, 'needs-row-k1')
    await reload(v, shift({ ...fresh(), owner_qs: QD.slice(0, 1), owner_q: 1 })); assert.ok(shown(v).includes('1 מתוך 1'), 'a shorter list: still a valid card')
    await reload(v, shift({ ...fresh(), owner_qs: [], owner_q: 0 })); assert.ok(shown(v).includes('עובדים עכשיו'))
    await reload(v, questions()); assert.ok(shown(v).includes('עובדים עכשיו') && !shown(v).includes('למה זה אצלך'), 'not reopened unasked')
  })
  await run('3409 main.js: no Link API = the buttons of the card are plain text', async () => {
    const { v } = await mount({ link: false, board: JSON.stringify(questions()) }); v.render(); tap(v, 'needs-row-k1')
    assert.ok(shown(v).includes('מומלץ')); assert.equal(anyLink(v.render()), undefined)
  })
  await run('3954 main.js colours are the mockup ones: the tones of the numbers, the strip blue / red, hatched or grey when not measured', async () => {
    const { v } = await mount(); const colours = calls(v.render(), 'text_color').map(c => c[1]), bgs = calls(v.render(), 'bg').map(c => c[1])
    for (const c of ['#ecc36b', '#86b3ee', '#93cf8a', '#f28b8f']) assert.ok(colours.includes(c), c)
    assert.ok(bgs.includes('#86b3ee') && bgs.includes('#f28b8f') && bgs.includes('#6f7684'), 'strip: ran blue, missing red, not measured grey')
  })
  await run('4457 main.js: the legend under the strip says in plain words what black means, next to a black box, and names the other colours of the drawing', async () => {
    const { v } = await mount(); const s = shown(v)
    for (const w of ['שחור: לא רץ ולא חסר', 'רצו', 'מעל המומלץ', 'חסרו מהמומלץ', 'לא נמדד', 'אין עבודה מוכנה', 'המומלץ אפס', 'עוד לא הגיעו']) assert.ok(s.includes(w), w)
    assert.deepEqual(L().panel.workers.legend.map(x => x.sq), ['empty', 'run', 'need', 'badfill', 'gap'])
    const line = (function walk(e) { return e && typeof e === 'object' ? (e.kids || []).map(walk).find(Boolean) || (texts(e).map(visual).join('').includes('שחור: לא רץ') ? e : undefined) : undefined })   // the smallest element with a kid beside the words
    const item = (function up(e) { if (!e || typeof e !== 'object') return undefined; for (const k of e.kids || []) { const f = up(k); if (f) return f } return e.kids && e.kids.length === 2 && line(e) ? e : undefined })(v.render())
    const box = item.kids.find(k => !texts(k).length), at = name => (box.calls.find(c => c[0] === name) || [])[1]
    assert.equal(at('bg'), '#1c2028', 'the box beside the words is black (#5260)'); assert.ok(box.calls.some(c => c[0] === 'border_1') && at('border_color'), 'and has a border')
  })
  await run('5272 main.js: rows that only wait are drawn under their own heading, after the workers (#5260)', async () => {
    const { v } = await mount({ board: JSON.stringify({ ...viewBoard(), running: [{ ...fresh().running[1], title: 'only waits', state: 'ci', waits: true }, { ...fresh().running[0], title: 'really works' }] }) })
    const s = shown(v), [work, head, wait] = ['really works', 'לא רצות עכשיו (1)', 'only waits'].map(w => s.indexOf(w))
    assert.ok(work >= 0 && head > work && wait > head, `${[work, head, wait]}`)
    assert.ok(!shown((await mount()).v).includes('לא רצות עכשיו'), 'no heading without such a row')
  })
  await run('main.js: a fold opens and closes, the state is saved with setShared; the menu lists the two hide switches and they work', async () => {
    const { v, cx } = await mount({ board: JSON.stringify({ ...viewBoard(), credit: CREDIT, topics }) }); const n0 = cx.n
    tap(v, 'fold-budget'); assert.ok(cx.n > n0); assert.ok(shown(v).includes('הבדיקות בתשלום'))
    assert.deepEqual(globalThis.__shared, ['factory-board.ui', { open: { budget: true }, hidden: {} }])
    tap(v, 'fold-budget'); assert.equal(globalThis.__shared[1].open.budget, false); assert.ok(!shown(v).includes('הבדיקות בתשלום')); tap(v, 'fold-budget')
    assert.ok(shown(v).includes('stale: no update for 20 min'), 'topic words under the table')
    tap(v, 'factory-menu'); const s = shown(v); assert.ok(s.includes('להציג') && s.includes('המצב במילים של הנושאים') && s.includes('הבדיקות בתשלום בתקציב'))
    tap(v, 'section-credit'); assert.ok(!shown(v).includes('מצב: פועל') && shown(v).includes('נשארו בערך 29 דולר')); assert.equal(globalThis.__shared[1].hidden.credit, true)
    tap(v, 'section-topics'); assert.ok(!shown(v).includes('stale: no update'))
    tap(v, 'section-credit'); tap(v, 'section-topics'); assert.ok(shown(v).includes('מצב: פועל') && shown(v).includes('stale: no update'))
  })
  await run('main.js: saved open / hidden state comes back through shared(key); an unknown shape changes nothing', async () => {
    const { v } = await mount({ shared: { junk: 1 } }); assert.ok(find(v.render(), 'fold-budget') && !shown(v).includes('הבדיקות בתשלום'))
    const m = await mount({ shared: { open: { budget: true }, hidden: {} } }); assert.ok(shown(m.v).includes('אין נתוני קרדיט')); assert.equal(globalThis.__sharedKey, 'factory-board.ui')
    assert.ok(!main.includes('getShared') && !main.includes('.path('))
  })
  await run('3404 main.js: an unknown board draws words, not numbers', async () => {
    const { v } = await mount({ board: JSON.stringify({ ...unknownBoard, at: real }), shared: OPEN }); const s = shown(v)
    for (const w of ['אין נתון', 'אין ספירה של העובדים', 'אין נתוני שאלות', 'אין נתוני בריאות', 'אין נתוני התראות סוכנים', 'אין נתוני משימות', 'אין יומן של היום', 'אין נתוני תת-פרויקטים', 'אין נתוני קרדיט']) assert.ok(s.includes(w), w)
    assert.ok(calls(v.render(), 'tooltip').length >= 6, 'the numbers keep their hover'); assert.ok(!/undefined|NaN/.test(s))
  })
  await run('main.js: missing and stale board show the short views', async () => {
    const miss = await mount({ board: null }); const s = shown(miss.v)
    assert.ok(s.includes('עדיין אין נתוני לוח') && s.includes('אין קובץ נתונים') && s.includes('המפעל')); assert.ok(!s.includes('Calm the board'))
    const stale = await mount({ board: JSON.stringify({ ...fresh(), at: Date.now() / 1000 - 3600 }) }); const t2 = shown(stale.v)
    assert.ok(t2.includes('נתוני הלוח ישנים') && t2.includes('דקות')); assert.ok(!t2.includes('Calm the board') && !t2.includes('62%'))
    const bad = await mount({ board: '{not json' }); assert.ok(shown(bad.v).includes('עדיין אין נתוני לוח'))
  })
  await run('3954 main.js: every section is its own view: the top view builds none of them, each draws its own, a new board asks all to draw', async () => {
    const p = await mount({ board: JSON.stringify(viewBoard()), parts: true }); const top = shown(p.v)
    assert.equal(top, '', 'the top view does not build the sections')
    const part = (name) => texts(p.v.parts[name].view.render()).map(visual).join(' | ')
    assert.ok(part('workers').includes('עובדים עכשיו') && !part('workers').includes('היום, שעה אחר שעה') && part('dayhead').includes('היום, שעה אחר שעה') && part('thead').includes('מצב לפי תת-פרויקט'))
    assert.ok(p.cx.propsSet >= p.v.order.length, 'a new board asks every part to draw')
  })
})()
t('board.py end to end on fixtures (no network)', () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'board-'))
  const iso = s => new Date((now - s) * 1000).toISOString().slice(0, 19) + 'Z'
  writeFileSync(path.join(dir, 'gh_cache.json'), JSON.stringify({ ts: now, rate: { graphql: [4000, 5000] }, prs: [
    { number: 1, state: 'OPEN', isDraft: true, labels: [] }, { number: 2, state: 'OPEN', labels: [{ name: 'owner-merge' }] },
    { number: 3, state: 'MERGED', mergedAt: iso(300), labels: [] }] }))
  writeFileSync(path.join(dir, 'lanes.json'), JSON.stringify({ at: now, issues: [5] }))
  const out = path.join(dir, 'board.json')
  execFileSync('python3', [new URL('./board.py', import.meta.url).pathname, dir, out], { env: { ...process.env, PYTHONHASHSEED: '0' } })
  const b = JSON.parse(readFileSync(out, 'utf8'))
  assert.equal(b.gh_pct, 80); assert.deepEqual(b.prs.map(p => p.why), ['draft', 'owner']); assert.deepEqual(b.lanes.issues, [5])
  assert.equal(b.queue, null); assert.equal(b.main_ci, null)
  assert.equal(b.today.merged[0] + b.today.merged[1] >= 0, true); assert.match(b.at_local, /^\d\d:\d\d$/); assert.equal(b.projects[0].issues, null, 'cache has no open list: unknown')
})
t('3738: the board history has data wherever the console timeline has data (one fixture: real samples, some with a count that was not known)', () => {
  // the cause of the all-empty strip: a quarter whose sample had ONE unknown count (the merges since the last sample) has unknown = 1; the console draws it as data (workers known), the panel drew it as 'no data'
  const dir = mkdtempSync(path.join(tmpdir(), 'strip-')), runner = path.join(path.dirname(new URL(import.meta.url).pathname), '..', '..', 'runner')
  const py = `
import json, os, sys
os.environ["RUNNER_RUNS"] = ${JSON.stringify(dir)}; os.environ["OREN_TEST"] = "1"
sys.path.insert(0, ${JSON.stringify(runner)})
import journal_events as JE
from pathlib import Path
import time; NOW = int(time.time())
for k in range(0, 40, 2):       # a sample every second quarter; every one of them has merged = unknown (the count since the last sample could not be read)
    JE.record_sample(Path(${JSON.stringify(dir)}), NOW // 900 * 900 - k * 900 + 60, why="governor", workers=2, allowed=3, can_start=1, waits_you=0, blocked=1, prs=1, merged=None, problems=0)
bk = JE.buckets(${JSON.stringify(dir)}, NOW, 86400, 900)
print(json.dumps([all(x is None for x in b[:6]) and (len(b) < 8 or (b[7] is None and b[8] is None)) for b in bk]))`
  const consoleNoData = JSON.parse(execFileSync('python3', ['-c', py], { encoding: 'utf8' }))
  const out = path.join(dir, 'board.json')
  execFileSync('python3', [new URL('./board.py', import.meta.url).pathname, dir, out], { env: { ...process.env, PYTHONHASHSEED: '0' } })
  const b = JSON.parse(readFileSync(out, 'utf8'))
  assert.equal(consoleNoData.filter(x => !x).length, 20, 'the fixture has 20 quarters with data in the console')
  assert.equal(b.history.filter(p => p.unknown === 1 && isFinite(p.running) && p.running !== null).length, 20, 'those quarters carry the unknown flag AND a worker count')
  // 3954: the panel's strip is now the hourly boxes drawn from the log minutes (see the #4104 tests above); the quarter strip this checked is gone, the data check above stays
  assert.equal(b.history.length, consoleNoData.length)
})
t('install.sh: herdr-app layout (mod.json + main.js + board.js) under herdr-app/mods, C:/ board path, stale copy removed', () => {
  const home = mkdtempSync(path.join(tmpdir(), 'app-')), runs = mkdtempSync(path.join(tmpdir(), 'runs-')), old = mkdtempSync(path.join(tmpdir(), 'old-'))
  mkdirSync(path.join(old, 'factory-board', 'hooks'), { recursive: true }); mkdirSync(path.join(home, 'layouts'))
  writeFileSync(path.join(home, 'layouts', 'main.json'), shipped())
  execFileSync('sh', [new URL('./install.sh', import.meta.url).pathname], { env: { ...process.env, HERDR_APP_HOME: home, HERDR_OLD_MODS: old, RUNNER_RUNS: runs, BOARD_PATH_FORM: 'C:/x/runs', HERDR_APP_BIN: '/nonexistent/herdr-app' } })
  const d = path.join(home, 'mods', 'factory-board')
  assert.deepEqual(readdirSync(d).sort(), ['board.js', 'icon-cloud.svg', 'icon-local.svg', 'main.js', 'mod.json'], 'the view + its two place icons (owner 21 Dec)')
  const mod = JSON.parse(readFileSync(path.join(d, 'mod.json'), 'utf8'))
  assert.equal(mod.place, 'none', 'the layout docks it, not place (#1233)'); assert.equal(typeof mod.size, 'number'); assert.ok(!('palette' in mod), 'no palette: mod.open only makes a popup')
  const main = readFileSync(path.join(d, 'main.js'), 'utf8')
  assert.match(main, /export default class \w+ extends View/); assert.match(main, /from "\.\/board\.js"/)
  assert.ok(main.includes('"C:/x/runs/panel/board.json"')); assert.ok(!main.includes('__BOARD_JSON__'))
  for (const bad of ['process.env', 'exec(', 'fetch(', 'writeTextFile', 'setTimeout', 'register(']) assert.ok(!main.includes(bad), bad)
  assert.ok(!existsSync(path.join(old, 'factory-board')), 'stale hooks copy removed')
  execFileSync('sh', [new URL('./install.sh', import.meta.url).pathname, 'remove'], { env: { ...process.env, HERDR_APP_HOME: home, HERDR_OLD_MODS: old } })
  assert.ok(!existsSync(d))
})

// #1233: dock the board in a PERSONAL layout (the shipped main is read-only and replaced whole on every start)
const blocks = (node, out = []) => { if (node.type === 'block') out.push(node); for (const c of node.children || []) blocks(c, out); return out }
const sh = (args, env) => execFileSync('sh', [new URL('./install.sh', import.meta.url).pathname, ...args], { env: { ...process.env, ...env } })
const fixture = () => {
  const home = mkdtempSync(path.join(tmpdir(), 'dock-')); mkdirSync(path.join(home, 'layouts'))
  writeFileSync(path.join(home, 'layouts', 'main.json'), shipped())
  return { home, env: { HERDR_APP_HOME: home, HERDR_OLD_MODS: path.join(home, 'old'), RUNNER_RUNS: home, BOARD_PATH_FORM: 'C:/x/runs', HERDR_APP_BIN: '/nonexistent/herdr-app' } }
}
t('install docks the board once in a personal layout; shipped layout untouched; remove takes it out', () => {
  const { home, env } = fixture()
  sh([], env); sh([], env)   // twice: still exactly one block
  const mine = JSON.parse(readFileSync(path.join(home, 'layouts', 'factory.json'), 'utf8'))
  const b = blocks(mine).filter(x => x.content?.mod === 'factory-board')
  assert.equal(b.length, 1); assert.equal(b[0].id, 'factory-board'); assert.deepEqual(b[0].size, { px: 320 })
  const row = mine.children[0]; assert.equal(row.id, 'work-body'); assert.deepEqual(row.children.map(c => c.id), ['sidebar', 'main', 'factory-board'])
  assert.equal(readFileSync(path.join(home, 'layouts', 'main.json'), 'utf8'), shipped(), 'shipped layout not edited')
  sh(['remove'], env)
  assert.equal(blocks(JSON.parse(readFileSync(path.join(home, 'layouts', 'factory.json'), 'utf8'))).filter(x => x.content?.mod === 'factory-board').length, 0)
  assert.equal(readFileSync(path.join(home, 'layouts', 'main.json'), 'utf8'), shipped())
})
t('install uses herdr-app layout.clone when the command exists, keeps an existing personal layout', () => {
  const { home, env } = fixture()
  const bin = path.join(home, 'fake-herdr-app'), log = path.join(home, 'calls.log')
  writeFileSync(bin, `#!/bin/sh\necho "$@" >> "${log}"\ncp "${home}/layouts/main.json" "${home}/layouts/factory.json"\n`, { mode: 0o755 })
  sh([], { ...env, HERDR_APP_BIN: bin })
  assert.match(readFileSync(log, 'utf8'), /do layout\.clone .*"as":"factory"/)
  assert.equal(blocks(JSON.parse(readFileSync(path.join(home, 'layouts', 'factory.json'), 'utf8'))).filter(x => x.content?.mod === 'factory-board').length, 1)
  sh([], { ...env, HERDR_APP_BIN: bin })   // personal layout exists: no second clone
  assert.equal(readFileSync(log, 'utf8').trim().split('\n').length, 1)
})
t('install without a layout to clone says so and exits non-zero (mod still installed)', () => {
  const home = mkdtempSync(path.join(tmpdir(), 'dock-'))
  let code = 0
  try { sh([], { HERDR_APP_HOME: home, HERDR_OLD_MODS: path.join(home, 'old'), RUNNER_RUNS: home, BOARD_PATH_FORM: 'C:/x/runs', HERDR_APP_BIN: '/nonexistent/herdr-app' }) } catch (e) { code = e.status }
  assert.notEqual(code, 0); assert.ok(existsSync(path.join(home, 'mods', 'factory-board', 'main.js')))
})
t('3470 visual(): Hebrew words are ordered for display, numbers and Latin stay readable', () => {
  assert.equal(visual('שלום'), 'םולש')
  assert.equal(visual('אין נתונים'), 'םינותנ ןיא')   // word order reversed too (right to left)
  assert.equal(visual('דורש אותך 12'), '12 ךתוא שרוד')   // a number stays readable and goes to the left end
  assert.equal(visual('נסגרו / פתוחות'), 'תוחותפ / ורגסנ')
  assert.equal(visual('3 / 4'), '3 / 4'); assert.equal(visual('$66 ליום'), 'םויל $66')
  assert.equal(visual('לפני 2 דקות'), 'תוקד 2 ינפל')
  assert.equal(visual('שלום, GitHub API'), 'GitHub API ,םולש')
  assert.equal(visual('(בדיקה)'), '\u200E(\u200Eהקידב\u200E)\u200E')   // #3954: the brackets are swapped with the reversed text and kept from being mirrored
  // #3470 review: a number joined to a Hebrew prefix keeps its digits in reading order
  assert.equal(visual('כ-$19'), '$19-כ'); assert.equal(visual('ב-29.1'), '29.1-ב'); assert.equal(visual('כ-4.2'), '4.2-כ'); assert.equal(visual('מ-14:05, לפני'), 'ינפל ,14:05-מ')
  assert.equal(visual('בקצב הזה יישארו כ-$19 לא מנוצלים בסיום ב-29.1, הערכה'), 'הכרעה ,29.1-ב םויסב םילצונמ אל $19-כ וראשיי הזה בצקב')
  assert.equal(visual('$66 ו-12%'), '12%-ו $66')
  assert.equal(visual('hello world'), 'hello world'); assert.equal(visual(''), ''); assert.equal(visual(null), '')
  assert.equal(visual('שָׁלוֹם'), 'םוֹלשָׁ')   // a vowel mark stays with its letter
})
// #3561: very long writer text (why_no_more, titles) went through visual() on every render, quadratic in its length, and ran the panel out of render time ('interrupted')
await (async () => {
  const long = Array.from({ length: 20000 }, (_, i) => ['שלום', '/', 'abc', ',', '12', '->', 'עולם'][i % 7]).join(' ')
  const t0 = Date.now(); const out = visual(long); const ms = Date.now() - t0
  assert.ok(out.length <= 400 && ms < 200, 'long text is cut and fast: ' + ms + ' ms')
  const t1 = Date.now(); visual(long.slice(0, 2000)); visual(long.slice(0, 200000)); assert.ok(Date.now() - t1 < 200, 'time does not grow with the input length')
  const board = fresh(); board.why_no_more = long
  board.running = board.running.map(r => ({ ...r, title: long })); board.health = board.health.map(r => ({ ...r, text: long }))
  const { v } = await mount({ board: JSON.stringify(board), shared: OPEN })
  const t2 = Date.now(); const drawn = texts(v.render()); const rms = Date.now() - t2
  assert.ok(rms < 1000, 'render within budget: ' + rms + ' ms'); assert.ok(drawn.length > 0 && drawn.every(x => x.length <= 400), 'every drawn text is cut')
  assert.ok(drawn.length < 600, 'a long text is cut before it is broken into lines: ' + drawn.length + ' pieces')
  const s = drawn.map(visual).join(' | '); for (const w of ['בריאות', 'דורש אותך', 'עובדים']) assert.ok(s.includes(w), 'other blocks still drawn: ' + w)
  // #3561 review: the resolve pass reads the already resolved kind on the left, so neutral words between Latin words keep their order
  assert.equal(visual('a / - b'), 'a / - b')
  assert.equal(visual('נתיב v1 - - v2 פועל'), 'לעופ v1 - - v2 ביתנ')
  n++; console.log('ok 3561 very long text: visual() is cut and linear; render still draws every block')
})()
// #3588: the panel still ended 'interrupted' (host time budget) after #3561: render draws every text through visual() again on every pass. Fix: visual() is cached per text, so a repeat render does no word work.
await (async () => {
  const words = ['שלום', '/', 'abc', ',', '12', '->', 'עולם', 'כ-$19', 'בדיקה.', 'GitHub']
  const card = (i) => Array.from({ length: 60 }, (_, j) => words[(i + j) % words.length]).join(' ')
  const a = card(1), c0 = visualStats.computed
  const first = visual(a); assert.equal(visualStats.computed, c0 + 1, 'first call computes'); assert.equal(visual(a), first); assert.equal(visualStats.computed, c0 + 1, 'same text again: from the cache, no word work')
  assert.equal(visual('a / - b'), 'a / - b'); assert.equal(visual(null), ''); assert.equal(visual(undefined), '')
  for (let i = 0; i < 5000; i++) visual(card(i))   // the cache is bounded: it never grows without limit and stays correct after a reset
  assert.ok(visualStats.size <= 2000, 'cache is bounded: ' + visualStats.size); assert.equal(visual(a), first, 'same answer after the cache was reset')
  // the real long cards: the mounted panel renders twice; the second render computes nothing new and both fit well inside the budget
  const board = fresh(); let i = 0
  for (const k of Object.keys(board)) if (Array.isArray(board[k])) for (const r of board[k]) if (r && typeof r === 'object') for (const f of ['title', 'name', 'why', 'text']) if (typeof r[f] === 'string') r[f] = card(i++)
  const { v } = await mount({ board: JSON.stringify(board), shared: OPEN })
  const t0 = performance.now(); v.render(); const r1 = performance.now() - t0
  v.render()
  const c1 = visualStats.computed, t1 = performance.now(); v.render(); const r2 = performance.now() - t1
  assert.equal(visualStats.computed, c1, 'a repeat render: no visual() work at all'); assert.ok(r1 < 400 && r2 < 300, `render within budget: ${r1.toFixed(1)} / ${r2.toFixed(1)} ms`)
  n++; console.log(`ok 3588 visual() cached per text: repeat render does no word work (${r1.toFixed(1)} ms first, ${r2.toFixed(1)} ms second)`)
})()
// #3591: the host still stopped the render ('interrupted') after the whole-text cache of #3588: the FIRST pass after a start or a data change computes ~100 hover texts (the strip), each word with several regexes.
// Fix: a word cache (a word is classified once), no regex per letter in flipH, and a per-pass limit on NEW hover texts (the rest is drawn by the next pass from the cache). Proved on the real board.json of this PC when it exists.
await (async () => {
  // 1. the faster visual() gives the very same text as the plain reference (the #3561 algorithm, kept here word by word)
  const ref = (text) => {
    let t = String(text == null ? '' : text); if (t.length > 400) t = t.slice(0, 399) + '…'
    const items = [], hebrew = /[\u0590-\u05FF]/.test(t)
    for (const w of t.split(/\s+/).filter(Boolean)) {
      if (!/[\u0590-\u05FF]/.test(w)) {
        let core = w; const head = [], tail = [], lone = (o, c) => core.split(o).length > core.split(c).length
        while (hebrew && core.length > 1 && (core[0] === '(' && lone('(', ')') || core[0] === '[' && lone('[', ']'))) { head.push([core[0], 'N']); core = core.slice(1) }
        while (hebrew && core.length > 1) {
          const c = core.at(-1)
          if (c === ')' && lone(')', '(') || c === ']' && lone(']', '[')) tail.unshift([c, 'N']); else if (/[A-Za-z0-9%)\]][,.:;!?]+$/.test(core)) tail.unshift([c, 'N']); else break
          core = core.slice(0, -1)
        }
        for (const [j, [x, k]] of [...head, [core, /[A-Za-z0-9]/.test(core) ? 'L' : 'N'], ...tail].entries()) items.push({ t: x, k, glue: j > 0 })
        continue
      }
      let at = 0, first = true; const put = (x, k) => { if (x) { items.push({ t: x, k, glue: !first }); first = false } }
      for (const m of w.matchAll(/[$#]?[0-9A-Za-z]+(?:[.,:\/%-][0-9A-Za-z]+)*%?/g)) { put(w.slice(at, m.index), 'H'); put(m[0], 'L'); at = m.index + m[0].length }
      put(w.slice(at), 'H')
    }
    items.forEach((it, i) => { if (it.k === 'N') { let j = i + 1; while (j < items.length && items[j].k === 'N') j++; const a = items[i - 1] && items[i - 1].k; it.k = a === 'L' && items[j] && items[j].k === 'L' ? 'L' : 'H' } })
    const runs = []; for (const it of items) { const r = runs[runs.length - 1]; if (r && r.k === it.k) r.t += (it.glue ? '' : ' ') + it.t; else runs.push({ k: it.k, t: it.t, glue: it.glue }) }
    const flip = (x) => { const cl = []; for (const c of Array.from(x)) { if (/[\u0591-\u05C7]/.test(c) && cl.length) cl[cl.length - 1] += c; else cl.push(c) } return cl.reverse().join('').replace(/[()\[\]]/g, c => ({ '(': ')', ')': '(', '[': ']', ']': '[' })[c]) }
    let out = ''; for (let i = runs.length - 1; i >= 0; i--) { const r = runs[i]; out += (out && !runs[i + 1].glue ? ' ' : '') + (r.k === 'H' ? flip(r.t) : r.t) }
    return hebrew ? out.replace(/[()\[\]]/g, '\u200E$&\u200E') : out
  }
  const pool = ['שלום', '/', 'abc', ',', '12', '->', 'עולם', 'כ-$19', 'בדיקה.', 'GitHub', 'שָׁלוֹם', '(x)', 'a,', 'ב-29.1,', '12%', '--', '↗', '\n', '#123', 'v1', '(שלום', 'עולם)', '(2', '3)', '(#796)', '5).']
  let seed = 7; const rnd = () => (seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff
  let bad = 0; for (let i = 0; i < 3000; i++) { const x = Array.from({ length: 1 + Math.floor(rnd() * 14) }, () => pool[Math.floor(rnd() * pool.length)]).join(rnd() < .85 ? ' ' : ''); if (visual(x) !== ref(x) || visual(x) !== ref(x)) bad++ }
  assert.equal(bad, 0, 'visual() equals the reference on 3000 mixed texts')

  // 2. the real board of this PC (else a full fixture): a first render and a warm one
  const realFile = new URL('../../runner/.runs/panel/board.json', import.meta.url)
  const isReal = existsSync(realFile), text = isReal ? readFileSync(realFile, 'utf8') : JSON.stringify(viewBoard())
  const { v } = await mount({ board: text, shared: OPEN })
  const t0 = performance.now(); v.render(); const m1 = performance.now() - t0
  v.render(); const t2 = performance.now(); v.render(); const m3 = performance.now() - t2
  // the time budget of the host is not published; the whole first pass must be far inside one second and the warm pass a few ms
  assert.ok(m1 < 400, `cold render on ${isReal ? 'the real board' : 'the fixture'}: ${m1.toFixed(1)} ms`); assert.ok(m3 < 150, `warm render: ${m3.toFixed(1)} ms`)

  // 3. the per-pass limit: NEW hover texts that refresh() did not warm (the cache was lost): with a slow clock a pass draws at least TIP_MIN new hovers per section and asks for another pass; the passes converge
  const lost = async (m) => { const B = await import(pathToFileURL(path.join(m.dir, 'board.js')).href); B.visualStats.clear(); return m }
  const count = (m) => calls(m.v.render(), 'tooltip').length
  const fast = await lost(await mount({ board: JSON.stringify(viewBoard()) }))
  let full = -1; for (let i = 0; i < 80; i++) { const k = count(fast); if (k === full) break; full = k }
  const slow = await lost(await mount({ board: JSON.stringify(viewBoard()) })); const realNow = Date.now; let clock = realNow()
  Date.now = () => (clock += 40)   // every call costs 40 ms: the budget is gone after the minimum
  try {
    let spawned = 0; const spawn = slow.cx.spawn; slow.cx.spawn = (f) => { spawned++; return spawn(f) }
    const first = count(slow)
    assert.ok(first >= 12 && first < full, `slow pass: some hovers (${first} of ${full}), not all`); assert.ok(spawned > 0, 'a slow pass asks for another pass')
    let last = first, p = 1; for (; p < 80; p++) { const k = count(slow); if (k === last) break; last = k }
    assert.equal(last, full, `the passes converge to every hover (${p} passes)`)
    Date.now = () => clock   // #5260: both renders read ONE time: the moving clock crossed a minute between them and 'N minutes ago' differed (a red run now and then)
    assert.ok(texts(slow.v.render()).map(visual).join('|') === texts(fast.v.render()).map(visual).join('|'), 'visible text is never skipped')
  } finally { Date.now = realNow }
  // 4. a section whose render was stopped by the host (it never reached its end) is drawn without hovers until the next board read
  const lite = await mount({ board: JSON.stringify(viewBoard()) }); const fullTips = count(lite); const before = shown(lite.v)
  lite.v.stuck.tiles = true
  assert.equal(count(lite), fullTips - 6, 'light section: no hovers'); assert.equal(shown(lite.v), before, 'the same text')
  lite.timers[0][1](lite.cx); for (let i = 0; i < 5; i++) await new Promise(r => setTimeout(r, 20))   // the 20 s timer reads the board again
  assert.equal(count(lite), fullTips, 'the next board read makes the panel full again')
  n++; console.log(`ok 3591 render on ${isReal ? 'the real board' : 'the fixture'}: first ${m1.toFixed(1)} ms, warm ${m3.toFixed(1)} ms, ${full} hovers; slow-clock passes converge`)
})()
t('3954: a long Hebrew line is broken on the logical text by its real width, and brackets are kept and drawn the right way round', () => {
  const lines = wrapHe('אחת שתיים שלוש ארבע חמש שש שבע', 10)
  assert.ok(lines.length > 1 && lines.every(x => x.length <= 10)); assert.equal(lines.join(' '), 'אחת שתיים שלוש ארבע חמש שש שבע')
  assert.ok(textPx('מוזגו היום', 12, true) <= 71, 'the mockup keeps this tile label on one line'); assert.deepEqual(wrapPx('מוזגו היום', 71, 12, true), ['מוזגו היום'])
  assert.ok(wrapPx('אחת שתיים שלוש ארבע חמש', 60, 12).every(x => textPx(x, 12) <= 60))
  const M = '\u200E'
  assert.equal(visual('בעיה (אחת)'), `${M}(${M}תחא${M})${M} היעב`); assert.equal(visual('(#653) מה'), `המ ${M}(${M}#653${M})${M}`); assert.equal(visual('one (two)'), 'one (two)')
  assert.equal(visual('ראו New site: notifications fail'), 'New site: notifications fail ואר', 'a colon between two Latin words stays with them')
  assert.equal(visual(visual('מתי (2 לפניה, 3.0 בשעה)')), 'מתי ' + M + '(' + M + '2 לפניה, 3.0 בשעה' + M + ')' + M, 'twice gives the logical text back')
})

// ---- ported from main (PR 5084, #5061 / #5060 / #3954 / #4055), drawn in this design's own style: no new tile or screen
t('5061 (owner 21 Dec): one row per enabled provider in the BUDGET fold (icon, name, where it runs, week bar + %, one state word), never in the workers list; no new tile', () => {
  const l = L({ ...full, providers: PROV }).panel, rows = l.folds.find(f => f.id === 'budget').prov
  assert.equal(l.workers.rows.length, full.running.length, 'the workers list holds only the work that runs')
  assert.deepEqual(rows.map(r => [r.name, r.icon, r.places, r.week, r.weekText, r.pill.text]), [['Claude', 'icons/claude.svg', ['cloud'], 34, '34%', 'עובד'], ['Codex', 'icons/codex.svg', ['local'], null, 'לא ידוע', 'בלי משימות חדשות']])
  assert.ok(rows[0].hover.includes('34% מתקציב השבוע') && rows[0].hover.includes('בענן') && rows[1].hover.includes('אין קריאה עדכנית של השבוע'))
  assert.deepEqual(L({ ...full, providers: { rows: [{ name: 'codex', title: 'Codex', mode: 'local/online', week: 140, state: 'blocked' }], move: null, stuck: null } }).panel.folds.find(f => f.id === 'budget').prov.map(r => [r.places, r.week, r.pill.text]), [[['local', 'cloud'], 100, 'חסום']], 'both places; the bar never passes 100')
  assert.deepEqual(L({ ...full, providers: null }).panel.folds.find(f => f.id === 'budget').prov, []); assert.deepEqual(L({ ...full, providers: { rows: 'x' } }).panel.folds.find(f => f.id === 'budget').prov, [])
  const sum = L({ ...full, providers: { ...PROV, rows: [PROV.rows[0], { ...PROV.rows[1], week: 4 }] } }).panel.folds.find(f => f.id === 'budget').summary.map(x => x.t).join(' ')
  const lim = L({ ...full, providers: { ...PROV, rows: [{ ...PROV.rows[0], stop: 97, limit: null }, { ...PROV.rows[1], stop: 50, limit: 60 }, { name: 'agy', title: 'Agy', mode: 'local', week: 1, state: 'off' }] } }).panel.folds.find(f => f.id === 'budget').prov
  assert.deepEqual(lim.map(r => [r.stop, r.limit, r.limits]), [[97, null, 'עצירה 97%'], [50, 60, 'עצירה 50% · סוף 60%'], [null, null, 'בלי קו עצירה']], 'the stop and end lines of the week (owner 21 Dec)')
  assert.ok(lim[1].hover.includes('מ-50% לא מתחילה משימה חדשה') && lim[1].hover.includes('ב-60% כל ריצה נגמרת'), lim[1].hover)
  assert.ok(sum.includes('Codex 4%'), 'the closed budget line names the other provider\'s week: ' + sum)
  assert.equal(l.tiles.length, 6, 'no new tile'); assert.equal(l.workers.num, '2', 'the count is the running rows')
  const [noFive] = L({ ...full, providers: { ...PROV, rows: [{ name: 'agy', title: 'Agy', mode: 'local', week: 5, state: 'working', stop: 50, limit: 60, note: 'אין מגבלת 5 שעות' }] } }).panel.folds.find(f => f.id === 'budget').prov
  assert.equal(noFive.limits, 'עצירה 50% · סוף 60% · אין מגבלת 5 שעות', 'a plan with no five-hour window says so on its row (#6186)')
  assert.ok(noFive.hover.includes('אין מגבלת 5 שעות'), noFive.hover)
})
t('6177: the budget fold says which tool runs every step, and where Claude stands in; no rows = nothing invented', () => {
  const row = (role, tool = 'claude', model = '', effort = '', why = '') => ({ role, tool, model, effort, why })
  const roles = [row('inspector', 'codex', 'sol', 'high', 'no login'), row('orchestrator'), row('inbox'), row('executor'), row('worker', 'router'), row('reviewer', 'codex', 'sol', 'high'), row('tester'), row('approver'), row('groomer'), row('checkers')]
  const l = L({ ...full, providers: { ...PROV, roles } }).panel, f = l.folds.find(x => x.id === 'budget'), base = L({ ...full, providers: PROV }).panel.folds.find(x => x.id === 'budget')
  assert.deepEqual(f.lines.slice(base.lines.length).map(x => [x.t, x.tone]), [['Codex sol high מריץ: מפקח, סקירה.', 'text'], ['Claude מריץ: מתאם, תיבת הכניסה, מבצע, בדיקות, מאשר, מסדר המשימות, בודקים.', 'text'], ['לפי טבלת הספקים: עובדים.', 'text'], ['מפקח: בינתיים Claude מחליף את Codex sol high (no login).', 'need']])
  assert.equal(l.tiles.length, 6, 'no new tile'); assert.ok(L({ ...full, providers: { ...PROV, roles: 'x' } }))
})
t('5346: a refused provider says why on its row', () => {
  const rows = L({ ...full, providers: { rows: [{ name: 'codex', title: 'Codex', mode: 'local', week: 4, state: 'blocked', why: 'זיכרון פנוי 8% בלבד' }], move: null, stuck: null } }).panel.folds.find(f => f.id === 'budget').prov
  assert.equal(rows[0].pill.text, 'חסום: זיכרון פנוי 8% בלבד')
})
t('5061: a running row names its provider, model and effort when its record says so; no record = nothing invented; an owner row too', () => {
  const l = L({ ...full, running: [{ ...full.running[0], by: { provider: 'codex', mode: 'local', model: 'astra', effort: 'high' } }, full.running[1], { n: 103, title: 'Owner one', state: 'running', own: true, by: { provider: 'claude', model: 'opus', effort: 'medium' } }] }).panel.workers.rows
  assert.deepEqual(l.map(r => [r.by, r.byIcon]), [['astra · high', 'icons/codex.svg'], ['', ''], ['opus · medium', 'icons/claude.svg']], 'the icon says the provider: no word next to it (owner 21 Dec)')
  assert.deepEqual(l.map(r => r.place), ['local', '', ''], 'where it runs comes from its record (or the owner row\'s where); none = no icon')
  assert.deepEqual(L({ ...full, running: [], owner_workers: { rows: [{ issue: 7, state: 'running', where: 'cloud', title: 'Mine' }] } }).panel.workers.rows.map(r => r.place), ['cloud'])
})
t('5061: ONE folded line only while a provider move or a stuck task lasts; gone when resolved', () => {
  assert.equal(L({ ...full, providers: PROV }).panel.workers.alarm, null)
  const mv = L({ ...full, providers: { ...PROV, move: { issue: 7, text: 'Codex astra high -> Claude opus high', from: 'codex', to: 'claude' } } }).panel.workers.alarm
  assert.ok(mv.text.includes('Codex astra high -> Claude opus high') && mv.text.includes('#7') && mv.tone === 'need', mv.text)
  const st = L({ ...full, providers: { ...PROV, stuck: { issue: 9, role: 'worker' } } }).panel.workers.alarm; assert.ok(st.text.includes('#9') && st.text.includes('מחכה'), st.text)
  assert.equal(L({ ...full, providers: { ...PROV, move: null, stuck: null } }).panel.workers.alarm, null, 'resolved: gone')
})
t('5060: the Needs you number is the rows (tile, title count, groups); the ones that wait are Later and never counted', () => {
  const qs = [...full.owner_qs, { text: 'להריץ סקריפט', en: '', window: '', url: '', title: '', merge: false, todo: true, old: false, since: now - 100 }]
  const l = L({ ...full, owner_q: 9, owner_qs: qs }).panel
  assert.equal(tile(L({ ...full, owner_q: 9, owner_qs: qs }), 'needs').value, String(qs.length)); assert.equal(l.needs.count, qs.length)
  assert.equal(l.needs.decide.length + l.needs.todo.length + (l.needs.more ? +l.needs.more.replace(/\D/g, '') : 0), qs.length, 'decide + do now + more = the number')
  assert.equal(l.needs.sub, `${qs.length - 1} להחליט ועוד 1 לעשות עכשיו`)
  const z = L({ ...full, owner_q: 0, owner_qs: [] }); assert.equal(tile(z, 'needs').value, '0'); assert.equal(z.panel.needs.count, 0)
  const lt = L({ ...full, owner_later: [{ text: 'a', on: 'b', when: 'c' }, { text: 'd', on: 'e', when: 'f' }] }); assert.equal(tile(lt, 'needs').value, '3', 'two waiting items: not in the number'); assert.equal(lt.panel.needs.count, 3)
})
t('3954: Later = ONE list (owner_later): each line says what it waits for and a when, or why no date is known; none = no Later', () => {
  const l = L({ ...full, owner_later: [{ text: 'Decide the move', on: 'PR 5059 (הבדיקות נכשלו)', when: 'כשה-PR ימוזג' }, { text: 'Roy answer', on: 'Roy', when: '' }, { text: '', on: '', when: '' }, 5, null] }).panel.needs.later
  assert.equal(l.length, 3, 'a row that is not an object is dropped, never a crash')
  assert.deepEqual([l[0].title, l[0].dep, l[0].when], ['Decide the move', 'PR 5059 (הבדיקות נכשלו)', '· מתי: כשה-PR ימוזג'])
  assert.ok(l[1].when.includes('לא ידוע') && l[2].dep === 'לא ידוע' && l[2].when.includes('לא ידוע'), 'no date = it says why (unknown), never blank')
  assert.deepEqual(L().panel.needs.later, []); assert.deepEqual(L({ ...full, owner_later: null }).panel.needs.later, [])
  assert.ok(!L({ ...full, owner_waiting: [{ title: 'x', on: 'y', when: 'z' }] }).panel.needs.later.length, 'the old second list is gone: one source')
})
t('5060: when GitHub cannot be read the numbers say "stale since HH:MM" instead of looking live', () => {
  const old = { ...full, gh_at_local: '13:40', input_at: { ...full.input_at, github: now - 1500 } }
  const l = L(old); assert.ok(l.panel.head.fresh.includes('GitHub ישן מאז 13:40'), l.panel.head.fresh)
  for (const k of ['needs', 'start', 'done']) { assert.equal(tile(l, k).sub, 'ישן מאז 13:40'); assert.equal(tile(l, k).tone, 'mute') }
  assert.equal(tile(l, 'workers').sub, 'רצים', 'what GitHub does not feed stays')
  const ok = L({ ...full, gh_at_local: '13:40' }); assert.ok(!ok.panel.head.fresh.includes('GitHub ישן')); assert.equal(tile(ok, 'start').sub, 'משימות מוכנות')
})
t('5061: the health block says whom a problem is for (the owner, or the agents)', () => {
  const l = fold(L({ ...full, health: withRow('main_tests', 'failing', 'לא בשבילך: הבדיקה נכשלה') }), 'health'); assert.deepEqual(l.who, { t: 'לא בשבילך: הסוכנים מטפלים בזה', tone: 'mute' })
  const m = fold(L({ ...full, health: withRow('this_pc', 'failing', 'בשבילך: אין דופק') }), 'health'); assert.ok(m.who.t.startsWith('בשבילך: ') && m.who.t.includes('המחשב הזה') && m.who.tone === 'need', m.who.t)
  assert.equal(fold(L({ ...full, health: HEALTH_OK }), 'health').who, null); assert.equal(fold(L({ ...full, health: null }), 'health').who, null)
})
t('5272 + review of 3984: rows that only wait sit apart from the workers; the tile says "yours" only for the owner\'s own rows', () => {
  const row = (n, state, waits, own) => ({ n, title: 'T' + n, url: '', state, pr: null, since: null, waits, own })
  const b = { ...full, counts: { working: 1, allowed: 4, can_start: 1, extra: 1 }, running: [row(1, 'ci', true), row(2, 'ci', true), row(3, 'running', false), row(4, 'running', false)] }
  const w = L(b).panel.workers
  assert.deepEqual(w.rows.map(r => r.ref), ['(#3)', '(#4)']); assert.equal(w.waiting.title, 'לא רצות עכשיו (2)'); assert.deepEqual(w.waiting.rows.map(r => r.ref), ['(#1)', '(#2)'])
  assert.deepEqual([tile(L(b), 'workers').value, w.num, w.of], ['2', '2', 'רצים. מומלץ: 4, ועוד 1 מחוץ לספירה'], '#6734: one number: the rows with an agent on them')
  assert.equal(L({ ...b, running: [row(3, 'ci-red', false)] }).panel.workers.rows[0].pill.text, 'מתקן בדיקות שנכשלו')
  assert.equal(tile(L(b), 'workers').sub, 'מומלץ: 4, ועוד 1 מחוץ לספירה', 'a held run outside the lanes is not the owner\'s')
  assert.equal(tile(L({ ...b, running: [...b.running.slice(0, 3), row(4, 'running', false, true)] }), 'workers').sub, 'מומלץ: 4, ועוד 1 שלך')
  assert.equal(tile(L({ ...b, counts: { ...b.counts, extra: 2 }, running: [...b.running, row(5, 'running', false, true)] }), 'workers').sub, 'מומלץ: 4, ועוד 2 מחוץ לספירה, 1 מהן שלך')
  assert.equal(tile(L({ ...b, running: [...b.running, row(6, 'ci', true, true)] }), 'workers').sub, 'מומלץ: 4, ועוד 1 מחוץ לספירה', 'an own row that only waits is not counted')
  assert.equal(L().panel.workers.waiting, null, 'no empty heading')
})
// #5665: the SERVER section
const SRV = { rows: [{ key: 'up', name: 'השרת', value: 'פועל 3 ימים 4 שעות', at: now - 30, max_s: 300, bad: false }, { key: 'svc-cron', name: 'cron', value: 'לא פועל', at: now - 7200, max_s: 300, bad: true },
  { key: 'watchdog', name: 'כלב השמירה', value: 'פועם', at: now - 900, max_s: 300, bad: false }, { key: 'jobq', name: 'תור הכתיבות', value: 'אין אות', at: null, max_s: 300, bad: true }],
  tasks: [{ n: 5665, title: 'Server section', where: 'local', value: 'רץ', at: now - 20, max_s: 300, bad: false }] }
t('5849: the server line is closed by default; an open or closed choice of the owner is kept', () => {
  const b = { ...full, server: SRV }
  assert.equal(L(b).panel.server.open, false)
  assert.equal(L(b, { open: { server: true } }).panel.server.open, true)
  assert.equal(L(b, { open: { server: false } }).panel.server.open, false)
  assert.ok(!L(b).panel.folds.some(f => f.id === 'server'), 'not among the folds under the lists')
})
const srow = (key, name, bad, value = 'x') => ({ key, name, value, at: now - 30, max_s: 300, bad })
t('5849: the closed line: 0, 1 and 3 faults', () => {
  const line = rows => L({ ...full, server: { rows: [srow('up', 'השרת', false), ...rows], tasks: [] } }).panel.server.summary
  const txt = s => s.map(x => x.t).join('')
  const none = line([srow('load', 'עומס', false)])
  assert.equal(txt(none), 'הכול תקין · נראה לפני דקה'); assert.equal(none[0].tone, 'done')
  const one = line([srow('load', 'עומס', true)])
  assert.equal(txt(one), 'עומס גבוה · נראה לפני דקה'); assert.ok(one.every(x => x.tone === 'bad'), 'red')
  const three = line([srow('load', 'עומס', true), srow('svc-cron', 'cron', true), srow('mem', 'זיכרון', true)])
  assert.equal(txt(three), 'עומס גבוה, cron לא פועל ועוד תקלה אחת · נראה לפני דקה'); assert.ok(three.every(x => x.tone === 'bad'))
  assert.equal(txt(line([srow('mem', 'זיכרון', true, 'לא נקרא')])), 'זיכרון לא נקרא · נראה לפני דקה')
  const old = (...a) => ({ ...srow(...a), at: now - 420 })   // #5260: red only because it is old: no signal, never the fault it did not have
  assert.equal(txt(line([old('load', 'עומס', false)])), 'אין אות: עומס · נראה לפני דקה'); assert.equal(txt(line([old('load', 'עומס', true)])), 'עומס גבוה · נראה לפני דקה')
})
t('5665: every server entry and owner task has a heartbeat; stale, down or never seen = red; no server = no section', () => {
  assert.equal(L().panel.server, null)
  const f = L({ ...full, server: SRV }).panel.server
  assert.deepEqual(f.rows.map(r => r.red), [false, true, true, true], 'ok, down, too old, never seen')
  assert.deepEqual(f.rows.map(r => r.seen), ['נראה לפני דקה', 'נראה לפני 2 שעות', 'נראה לפני 15 דקות', 'מעולם לא נראה'])
  assert.deepEqual([f.tasks[0].ref, f.tasks[0].where, f.tasks[0].red], ['(#5665)', 'בשרת', false])
})
t('5665: a server that does not answer or stopped writing turns the whole section red and says so', () => {
  for (const b of [{ ...full, server: SRV, link_down: 'server' }, { ...full, server: SRV, at: now - 3600 }]) {
    const l = L(b); assert.equal(l.view, 'stale'); assert.ok(l.server.rows.every(r => r.red) && l.server.tasks.every(r => r.red))
    assert.ok(l.server.summary[0].t.startsWith('השרת לא עונה'))
  }
  assert.equal(L({ ...full, at: now - 3600 }).server, null)
})
{
  const b = shift({ ...full, at: now - 5, server: SRV }), one = await mount({ board: JSON.stringify(b) })
  one.v.render(); const order = one.v.order
  assert.deepEqual(order.slice(order.indexOf('tiles'), order.indexOf('tiles') + 3), ['tiles', 'fold-server', 'tasks'], 'directly under the tiles: ' + order.slice(0, 8))
  const many = await mount({ board: JSON.stringify({ ...b, running: Array.from({ length: 31 }, (_, i) => ({ n: 200 + i, title: 'w' + i, url: '', state: 'running', pr: null, since: b.at - 60 })) }) })
  many.v.render(); assert.deepEqual(many.v.order.slice(1, 4), ['tiles', 'fold-server', 'tasks'], 'also with 31 workers')
  assert.ok(!shown(one.v).includes('מעולם לא נראה'), 'closed by default')
  tap(one.v, 'fold-server')
  const txt = shown(one.v)
  for (const w of ['שרת', 'כלב השמירה', 'תור הכתיבות', 'המשימות שלך שרצות (1)', 'Server section', 'מעולם לא נראה']) assert.ok(txt.includes(w), w + ' is drawn: ' + txt.slice(0, 400))
  tap(one.v, 'fold-server'); assert.ok(!shown(one.v).includes('מעולם לא נראה'), 'folds')
  const down = await mount({ board: JSON.stringify({ ...b, link_down: 'server' }) })
  assert.ok(shown(down.v).includes('השרת לא עונה'), 'the section stays when the server does not answer')
  down.v.render(); assert.ok(down.v.order.includes('fold-server'))
  assert.match(down.v.layoutNow().server.summary[0].t, /^השרת לא עונה · נראה /)
  assert.equal(down.v.layoutNow().server.summary[0].tone, 'bad')
}
console.log(`${n} board tests passed`)
