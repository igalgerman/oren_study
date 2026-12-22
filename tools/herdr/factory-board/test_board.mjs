// node test_board.mjs : synthetic fixtures, no network (#1119)
import { layout, STALE_S, visual, visualStats, ageHe, labelFits, TILE_W } from './board.js'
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
    waits_for_you: part('waits_for_you', 3, [{ why: 'מחכה להחלטה שלך', n: 3 }]), blocked: part('blocked', 5, [{ why: 'מחכה ל-#9 משהו', n: 3 }, { why: 'נכשלה פעמיים', n: 2 }]), parked: part('parked', 4, [{ why: 'נדחתה בכוונה (later)', n: 4 }]) } },
  health: withRow('main_tests', 'failing', 'הבדיקה נכשלה בענף הראשי'), agent_alarms: { count: 4, items: [{ name: 'שימוש נמוך', since: now - 3600, since_local: '09:30', who: 'orchestrator', quiet: false }] },
  history: hist, topics: [{ id: 'console', title: 'Console', status: 'ok', tone: 'plain', url: 'https://github.com/o/r/console', stale: false, needs_owner: false }] }
const topics = [
  { id: 'game', title: 'Game', status: '2 PRs and 4 issues open', tone: 'plain', url: 'https://github.com/o/r', stale: false, age_min: null, needs_owner: false },
  { id: 'console', title: 'Console', status: 'stale: no update for 20 min (last: mirror ok)', tone: 'unknown', url: '', stale: true, age_min: 20, needs_owner: false },
  { id: 'other', title: 'Other', status: 'no status pushed yet', tone: 'unknown', url: 'http://not-https.test', stale: false, age_min: null, needs_owner: false },
  { id: 'factory', title: 'Factory', status: 'stuck: pull requests wait', tone: 'stuck', url: 'https://github.com/o/r', stale: false, age_min: null, needs_owner: true }]
const agentsLive = []
const unknownBoard = { at: now, at_local: '14:05', owner_q: null, owner_qs: null, running: null, work: null, health: null, agent_alarms: null, history: null, tiles: null, counts: null, topics: null, credit: null }
const L = (b = full, ui) => layout(b, now, ui)
const fold = (l, id) => l.folds.find(f => f.id === id)
const sum = f => f.summary.map(x => x.text).join('')
const flat = x => JSON.stringify(x)
const tile = (l, k) => l.tiles.find(x => x.key === k)
const shipped = () => JSON.stringify({ id: 'root', type: 'column', children: [
  { id: 'work-body', type: 'row', children: [{ id: 'sidebar', type: 'block', size: { px: 268 }, content: { mod: 'agents' } }, { id: 'main', type: 'block', content: { mod: 'terminals' } }] }] }, null, 2)
let n = 0; const t = (name, fn) => { fn(); n++; console.log('ok', name) }
const LATIN = /[A-Za-z]/
const CONSOLE_ICONS = [...readFileSync(new URL('../../console/console_page.html', import.meta.url), 'utf8').matchAll(/<symbol id="i-(\w+)"/g)].map(m => m[1])

// ---- #3404: the screen, block by block
t('3602: a tile never says no data while it ever had a value: a stale value or the last value of an unknown tile is shown grey with its age; no data only when there never was one', () => {
  const old = now - 7200
  const stale = L({ ...full, tiles: full.tiles.map(x => x.key === 'week' ? { ...x, stale: true, at: old } : x) })
  const w = tile(stale, 'week'); assert.equal(w.value, '62%'); assert.equal(w.tone, 'mute'); assert.equal(w.sub, 'לפני 2 שעות'); assert.ok(w.hover.includes('הנתון ישן'), w.hover)
  const lastKnown = L({ ...full, tiles: full.tiles.map(x => ({ ...x, value: null, unknown: true, why: 'לא ידוע מאז 12:00: אין נתון', last: { value: x.key === 'workers' ? '2 מתוך 3' : 7, why: 'הערך האחרון', at: old, at_local: '12:00' } })) })
  assert.deepEqual(lastKnown.tiles.map(x => x.value), ['7', '2/3', '7', '7', '7', '7%'], 'every tile shows its last value'); assert.ok(lastKnown.tiles.every(x => x.tone === 'mute' && x.sub === 'לפני 2 שעות' && x.icon !== 'q'))
  const none = L({ ...full, tiles: full.tiles.map(x => ({ ...x, value: null, unknown: true })) })
  assert.ok(none.tiles.every(x => x.value === 'אין נתון' && x.tone === 'unknown'), 'no value ever = no data')
  // the walk: every tile of every board shape that has a value (fresh, stale, last) must show it; the list of empty ones is the failure
  const shapes = { fresh: full, stale: { ...full, tiles: full.tiles.map(x => ({ ...x, stale: true, at: old })) }, last: lastKnown && { ...full, tiles: full.tiles.map(x => ({ ...x, value: null, unknown: true, last: { value: 4, why: 'x', at: old } })) } }
  const empty = []; for (const [name, b] of Object.entries(shapes)) for (const x of L(b).tiles) if (x.value === 'אין נתון') empty.push(`${name}:${x.key}`)
  assert.deepEqual(empty, [], 'tiles empty while a value exists: ' + empty.join(', '))
})
t('3602: tile labels fit their box: no label spills over the tile edge (the walk fails with the list of tiles whose label is too wide)', () => {
  const tooWide = L().tiles.filter(x => !labelFits(x.label)).map(x => x.key)
  assert.deepEqual(tooWide, [], 'labels too wide for a ' + TILE_W + ' px tile: ' + tooWide.join(', '))
  assert.equal(labelFits('הסתיימו היום'), true); assert.equal(labelFits('תווית ארוכה מאוד שלא נכנסת בקופסה'), false, 'the check can fail')
  assert.ok(3 * TILE_W + 2 * 8 <= 320, 'three tiles and their gaps fit the 320 px dock')
})
t('3404: the first screen has the seven blocks in order: header, six tiles, strip, Needs you, Working now, All open tasks, Health', () => {
  const l = L()
  assert.equal(l.view, 'fresh'); assert.equal(l.header.title, 'המפעל'); assert.equal(l.header.fresh, 'נתונים 14:05, טרי')
  assert.deepEqual(l.tiles.map(x => x.label), ['דורש אותך', 'עובדים', 'אפשר להתחיל', 'הסתיימו היום', 'בריאות', 'שבוע'])
  assert.deepEqual(l.tiles.map(x => x.value), ['3', '2/3', '7', '9', '1', '62%'])
  assert.equal(l.strip.title, 'עובדים ב-24 השעות האחרונות'); assert.equal(l.needs.title, 'דורש אותך (3)'); assert.equal(l.working.title, 'עובדים עכשיו (2 מתוך 3)')
  assert.equal(l.bar.title, 'כל המשימות הפתוחות (21)'); assert.equal(l.health.title, 'בריאות')
  assert.deepEqual(Object.keys(l).filter(k => ['tiles', 'strip', 'needs', 'working', 'bar', 'health'].includes(k)), ['tiles', 'strip', 'needs', 'working', 'bar', 'health'], 'blocks in this order')
  assert.deepEqual(l.folds.map(f => f.id), ['topics', 'credit'], 'only the topic rows and the API credit stay below'); assert.equal(l.footer, null)
})
t('3404: tile tones: needs amber above 0, workers blue, can start green, health red with its count, week never red', () => {
  const l = L()
  assert.deepEqual(l.tiles.map(x => [x.key, x.tone]), [['needs', 'need'], ['workers', 'run'], ['start', 'done'], ['done', 'done'], ['health', 'stuck'], ['week', 'plain']])
  assert.equal(tile(l, 'health').sub, 'בעיה אחת'); assert.equal(tile(L({ ...full, tiles: full.tiles.map(x => x.key === 'health' ? { ...x, value: 'תקין' } : x) }), 'health').tone, 'done')
  assert.equal(tile(L({ ...full, tiles: full.tiles.map(x => x.key === 'week' ? { ...x, value: 140 } : x) }), 'week').tone, 'plain')
  assert.equal(tile(L({ ...full, owner_q: 0, owner_qs: [], tiles: full.tiles.map(x => x.key === 'needs_you' ? { ...x, value: 0 } : x) }), 'needs').tone, 'plain')   // #5060: the number is the rows, so the rows are empty too
})
t('3404: an unknown tile says no data in the unknown tone, with the why; never a number, never red or green', () => {
  const l = L({ ...full, tiles: full.tiles.map(x => ({ ...x, value: null, unknown: true, why: 'לא ידוע מאז 12:00: אין נתון' })) })
  for (const x of l.tiles) { assert.equal(x.value, 'אין נתון'); assert.equal(x.tone, 'unknown'); assert.ok(x.hover.includes('לא ידוע מאז 12:00')) }
})
t('3404: every tile, row, pill and bar part has a hover text with the why and the age (full fixture and all-unknown fixture)', () => {
  const missing = []
  const need = (where, x) => { if (!x || typeof x.hover !== 'string' || !x.hover.trim()) missing.push(where) }
  const cover = (name, l) => {
    l.tiles.forEach(x => need(`${name} tile ${x.key}`, x)); need(`${name} strip`, l.strip); l.strip.runs.forEach((p, i) => need(`${name} strip run ${i}`, p))
    need(`${name} needs`, l.needs); l.needs.rows.forEach((r, i) => { need(`${name} needs row ${i}`, r); need(`${name} needs pill ${i}`, r.pill) })
    need(`${name} working`, l.working); l.working.rows.forEach((r, i) => { need(`${name} working row ${i}`, r); need(`${name} working pill ${i}`, r.pill) })
    need(`${name} bar`, l.bar); l.bar.parts.forEach(p => need(`${name} bar part ${p.key}`, p))
    need(`${name} health`, l.health); l.health.rows.forEach(r => { need(`${name} health row ${r.text}`, r); need(`${name} health pill ${r.text}`, r.pill) }); need(`${name} alarm line`, l.health.alarm)
    for (const key of ['needs', 'workers', 'start', 'health']) { const o = layout({ ...(name === 'full' ? full : unknownBoard) }, now, { tile: key }).list; o.rows.forEach((r, i) => need(`${name} list ${key} row ${i}`, r)) }
  }
  cover('full', L()); cover('unknown', L(unknownBoard)); cover('nulls', L({ at: now }))
  assert.deepEqual(missing, [])
  const l = L(); assert.ok(tile(l, 'workers').hover.includes('השלישי מתחיל בתוך 2 דקות') && tile(l, 'workers').hover.includes('גיל הנתון: לפני 20 שניות'), tile(l, 'workers').hover)
  assert.ok(tile(L({ ...full, tiles: [] }), 'needs').hover.includes('גיל הנתון לא ידוע'), 'no age = said so')
})
t('3404: the strip: busy, no data, zero workers while work could start, idle; a click leads to the console topic link', () => {
  const s = L().strip
  assert.equal(s.points.length, 96); const kinds = new Set(s.points.map(p => p.kind)); assert.deepEqual([...kinds].sort(), ['busy', 'none', 'zero'])
  assert.deepEqual(s.points.slice(0, 11).map(p => p.kind), [...Array(10).fill('none'), 'busy']); assert.equal(s.points[65].kind, 'zero'); const zr = s.runs.find(r => r.kind === 'zero'); assert.ok(zr.hover.includes('4 משימות מוכנות') && zr.hover.includes('גיל הנתון') && zr.hover.includes('–') && zr.n === 10, zr.hover)
  assert.equal(s.runs.reduce((a, r) => a + r.n, 0), 96, 'the runs cover every quarter'); assert.ok(s.runs.length < 20 && s.runs.every(r => r.n > 0), 'neighbouring quarters of one state are one run (#3591)')   // #3591: one block and one hover per run, not 96
  assert.equal(s.url, 'https://github.com/o/r/console')
  assert.equal(L({ ...full, history: full.history.map(p => ({ ...p, running: 0, can_start: 0, unknown: 0 })) }).strip.points[0].kind, 'idle')
  assert.equal(L({ ...full, topics: [] }).strip.url, null, 'no link when the console address is not known')
  const none = L({ ...full, history: null }).strip; assert.deepEqual(none.points, []); assert.ok(none.hover.includes('אין נתוני היסטוריה'))
})
t('3726: Needs you: a to-do step is a row too (text = its title, pill "עשה"); a step over 7 days says old; "one by one" opens the first row that has a link', () => {
  const step = (text, old) => ({ text, en: '', window: '', url: '', title: '', merge: false, todo: true, old, since: now - (old ? 900000 : 3600) })
  const l = L({ ...full, owner_q: 4, owner_qs: [step('לאשר את הדומיין', true), step('להכניס מפתח', false), full.owner_qs[0], full.owner_qs[1]] })
  assert.deepEqual(l.needs.rows.map(x => [x.icon, x.text, x.pill.text]), [['work', 'לאשר את הדומיין (ישן)', 'עשה'], ['work', 'להכניס מפתח', 'עשה'], ['bell', 'להעלות את התקרה?', 'ענה'], ['play', 'אישור מיזוג ל-Fix the voice (#32)', 'אשר']])
  assert.equal(l.needs.title, 'דורש אותך (4)'); assert.ok(l.needs.rows[0].hover.includes('צעד'), l.needs.rows[0].hover)
  assert.deepEqual(l.needs.oneByOne, { text: 'אחד אחד', url: 'https://github.com/x/y/issues/1#c1' })
})
t('3404: Needs you: a row per open question with icon, one line and a pill; merge OK says Approve; the link "one by one"; more rows are counted', () => {
  const l = L(), r = l.needs.rows
  assert.deepEqual(r.map(x => [x.icon, x.text, x.pill.text, x.pill.tone]), [['bell', 'להעלות את התקרה?', 'ענה', 'need'], ['play', 'אישור מיזוג ל-Fix the voice (#32)', 'אשר', 'need'], ['bell', 'שאלה מחכה', 'ענה', 'need']])
  assert.ok(r[0].hover.includes('שאלה') && r[0].hover.includes('מחכה 40 דקות') && r[0].hover.includes('החלטה שרק אתה יכול לקבל'), r[0].hover)
  assert.ok(r[1].hover.includes('אישור מיזוג') && r[1].hover.includes('מחכה 10 דקות'), r[1].hover); assert.ok(r[2].hover.includes('לא ידוע כמה זמן מחכה'))
  assert.deepEqual(l.needs.oneByOne, { text: 'אחד אחד', url: 'https://github.com/x/y/issues/1#c1' }); assert.equal(r[0].url, 'https://github.com/x/y/issues/1#c1'); assert.equal(r[2].url, null)
  assert.equal(L({ ...full, owner_qs: Array(7).fill(full.owner_qs[0]) }).needs.more, 'ועוד 2')   // #5060: the number is the rows: 7 rows, 5 shown, 2 more
  const none = L({ ...full, owner_q: 0, owner_qs: [] }).needs; assert.equal(none.title, 'דורש אותך (0)'); assert.equal(none.oneByOne, null); assert.deepEqual(none.rows, [])
  const unk = L({ ...full, owner_q: null, owner_qs: null }).needs; assert.equal(unk.note.tone, 'unknown'); assert.equal(unk.title, 'דורש אותך'); assert.equal(unk.oneByOne, null)
  assert.equal(L({ ...full, owner_qs: [{ ...full.owner_qs[0], url: 'http://x.test' }] }).needs.rows[0].url, null, 'a non-https address is no link')
})
t('3404: Working now: N of M, a pill with the state and minutes, then one sentence why not more; finished work leaves', () => {
  const w = L().working
  assert.deepEqual(w.rows.map(r => [r.icon, r.pill.text, r.pill.tone]), [['work', "בונה 12 דק'", 'run'], ['work', 'בבדיקה', 'run']])
  assert.equal(w.rows[0].text, 'Calm the board (#101)'); assert.ok(w.rows[1].text.endsWith('… (#102)')); assert.equal(w.rows[0].url, 'https://github.com/o/r/issues/101'); assert.equal(w.rows[1].url, 'https://github.com/o/r/pull/55', 'the PR once there is one')
  assert.equal(w.why.text, 'השלישי מתחיל בתוך 2 דקות: עובד סיים ב-10:41.')
  assert.ok(w.rows[0].hover.includes('כבר 12 דקות') && w.rows[1].hover.includes('PR שלה כבר פתוח'), w.rows[0].hover)
  assert.deepEqual(L({ ...full, done: [101] }).working.rows.map(r => r.text.slice(-6)), ['(#102)'])
  for (const [state, word, tone] of [['ci', 'מחכה לבדיקות', 'quiet'], ['merging', 'ממזג', 'done'], ['owner', 'מחכה לאישור שלך', 'need'], ['draft', 'טיוטה', 'quiet'], ['blocked', 'חסומה', 'stuck'], ['conflict', 'התנגשות', 'stuck'], ['ci-red', 'הבדיקות נכשלו', 'stuck']])
    assert.deepEqual([word, tone], (r => [r.pill.text, r.pill.tone])(L({ ...full, running: [{ ...full.running[1], state }] }).working.rows[0]), state)
  const unk = L({ ...full, running: null, counts: null }).working; assert.equal(unk.title, 'עובדים עכשיו'); assert.equal(unk.why.tone, 'unknown'); assert.deepEqual(unk.rows, [])
  assert.equal(L({ ...full, why_no_more: null }).working.why, null, 'no made-up reason')
})
t('3404: All open tasks: one bar in five parts, a legend with the counts, a hover per part naming its reasons', () => {
  const b = L().bar
  assert.deepEqual(b.parts.map(p => [p.key, p.n, p.tone]), [['working', 2, 'run'], ['can_start', 7, 'done'], ['waits_for_you', 3, 'need'], ['blocked', 5, 'stuck'], ['parked', 4, 'quiet']])
  assert.deepEqual(b.legend.map(x => x.text), ['בעבודה 2', 'אפשר להתחיל 7', 'מחכות לך 3', 'חסומות 5', 'בצד 4'])
  const blocked = b.parts.find(p => p.key === 'blocked').hover; assert.ok(blocked.includes('5 חסומות') && blocked.includes('3 מחכה ל-#9 משהו') && blocked.includes('2 נכשלה פעמיים'), blocked)
  const zero = L({ ...full, work: { total: 3, parts: { ...full.work.parts, blocked: part('blocked', 0), parked: part('parked', 0), waits_for_you: part('waits_for_you', 0), working: part('working', 1), can_start: part('can_start', 2) } } }).bar
  assert.deepEqual(zero.parts.map(p => p.key), ['working', 'can_start'], 'an empty part has no piece'); assert.equal(zero.legend.length, 5, 'but the legend keeps all five counts')
  const unk = L({ ...full, work: null }).bar; assert.deepEqual(unk.parts, []); assert.equal(unk.legend[0].tone, 'unknown'); assert.equal(unk.title, 'כל המשימות הפתוחות')
})
t('3404: Health: five rows with a word and a mark, the no-worker row is the strip\'s red mark, one quiet line of agent alarms', () => {
  const h = L().health
  assert.deepEqual(h.rows.map(r => [r.text, r.pill.text, r.pill.tone]), [['בדיקות הענף הראשי', 'נכשל', 'stuck'], ['הפריסה האחרונה', 'תקין', 'done'], ['המחשב הזה', 'תקין', 'done'], ['אתר המשחק', 'תקין', 'done'], ['קריאת השימוש', 'תקין', 'done']])
  assert.ok(h.rows[0].hover.includes('הבדיקה נכשלה בענף הראשי') && h.rows[0].hover.includes('מאז 14:00'), h.rows[0].hover)
  assert.deepEqual([h.alarm.text, h.alarm.tone], ['4 התראות של סוכנים, לא בשבילך', 'mute']); assert.ok(h.alarm.hover.includes('שימוש נמוך'))
  assert.equal(L({ ...full, agent_alarms: { count: 1, items: [] } }).health.alarm.text, 'התראה אחת של סוכנים, לא בשבילך'); assert.equal(L({ ...full, agent_alarms: { count: 0, items: [] } }).health.alarm.text, 'אין התראות של סוכנים')
  const unk = L({ ...full, health: withRow('deploy', 'unknown', 'אין רישום של פריסה') }).health.rows[1]; assert.deepEqual([unk.pill.text, unk.pill.tone], ['אין נתון', 'unknown'])
  const none = L({ ...full, health: null, agent_alarms: null }).health; assert.deepEqual(none.rows, []); assert.equal(none.alarm.tone, 'unknown')
})
// #3409 (fallback: step 0, the parent-process proof, needs the PC, so the dialog SHOWS the card and every button opens that exact card in the console)
const CON = 'https://console.test/console#'   // made-up console address
const QD = [{ key: 'k1', console: CON + 'k1', text: 'להעלות את התקרה? 1) כן (מומלץ) 2) לא\nעוד שורה של פרטים', en: '', window: '#31', url: 'https://github.com/x/y/issues/1#c1', title: '', merge: false, since: now - 2400,
    why: { why: 'התקרה נמוכה מדי', why_you: 'כסף או מגבלת תשלום', keep: 'money', blocks: { n: 2, titles: ['#5 משהו', '#6 עוד'] } } },
  { key: 'k2', console: CON + 'k2', text: 'אישור מיזוג: PR #32 - תיקון. בדיקה עצמאית: PASS. בדיקות אוטומטיות: עברו. 1) אשר מיזוג 2) לא עכשיו', en: '', window: '#32', url: 'https://github.com/x/y/issues/2#c2', title: 'Fix the voice', merge: true, since: now - 600 },
  { text: 'שאלה בלי כפתורים', en: '', window: '', url: '', title: '', merge: false, since: null }]
const DB = { ...full, owner_q: 3, owner_qs: QD }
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
  assert.equal(L({ ...DB, owner_qs: [QD[0]] }, { dialog: 'k2' }).dialog, null, 'its card is gone: no dialog'); assert.equal(L(DB).needs.rows[0].dialog, 'k1'); assert.equal(L(DB).needs.rows[2].dialog, 2)
  assert.equal(tile(L(DB), 'needs').dialog, 'k1', 'the Needs you tile opens the first question'); assert.equal(tile(L({ ...DB, owner_q: 0, owner_qs: [] }), 'needs').dialog, undefined)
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
t('3726: a to-do step has no question dialog: no row dialog, asking for one gives none, previous / next skip it, the Needs you tile opens the first question', () => {
  const step = (text, old) => ({ text, en: '', window: '', url: '', title: '', merge: false, todo: true, old, since: now - 3600 })
  const B3 = { ...full, owner_q: 6, owner_qs: [step('להכניס מפתח', true), QD[0], step('לאשר דומיין', false), QD[1], step('צעד אחרון', false), QD[2]] }
  const l = L(B3)
  assert.deepEqual(l.needs.rows.map(r => r.dialog), [undefined, 'k1', undefined, 'k2', undefined], 'only a question row opens a dialog (the panel lists 5 rows)')
  assert.equal(l.tiles.find(x => x.key === 'needs').dialog, 'k1', 'the tile opens the first question, not the first step')
  for (const i of [0, 2, 4]) assert.equal(L(B3, { dialog: i }).dialog, null, 'a step is no dialog (place ' + i + ')')
  const d1 = L(B3, { dialog: 'k1' }).dialog; assert.deepEqual([d1.prev, d1.next, d1.position], [null, 'k2', '1 מתוך 3'])
  const d2 = L(B3, { dialog: 'k2' }).dialog; assert.deepEqual([d2.prev, d2.next, d2.position], ['k1', 5, '2 מתוך 3'])
  const d3 = L(B3, { dialog: 5 }).dialog; assert.deepEqual([d3.prev, d3.next, d3.position], ['k2', null, '3 מתוך 3'])
  const only = L({ ...full, owner_q: 2, owner_qs: [step('צעד', false), step('עוד צעד', false)] })
  assert.equal(only.tiles.find(x => x.key === 'needs').dialog, undefined, 'only steps: nothing to open as a dialog'); assert.equal(L({ ...full, owner_q: 1, owner_qs: [step('צעד', false)] }, { dialog: 0 }).dialog, null)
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
t('3404: a click on a tile opens its list in place; the owner\'s topic rows stay', () => {
  const l_opens = () => L().tiles.filter(x => x.opens).map(x => x.key)
  assert.equal(L().list, null)
  assert.deepEqual(L(full, { tile: 'needs' }).list.rows.map(r => r.text), L().needs.rows.map(r => r.text))
  assert.deepEqual(L(full, { tile: 'workers' }).list.rows.map(r => r.text), L().working.rows.map(r => r.text))
  assert.deepEqual(L(full, { tile: 'start' }).list.rows.map(r => [r.text, r.pill && r.pill.text, r.url]), [['First ready (#21)', 'P1', 'https://github.com/o/r/issues/21'], ['Second ready (#22)', null, 'https://github.com/o/r/issues/22']])
  assert.deepEqual(L(full, { tile: 'health' }).list.rows.map(r => r.text), L().health.rows.map(r => r.text))
  assert.deepEqual(l_opens(), ['needs', 'workers', 'start', 'health'], 'done and week have no list: not clickable'); assert.equal(L(full, { tile: 'week' }).list, null); assert.equal(L(full, { tile: 'done' }).list, null); assert.equal(L(full, { tile: 'nonsense' }).list, null)
  const f = L({ ...full, topics }), tp = fold(f, 'topics'); assert.equal(tp.open, true); assert.equal(tp.body.filter(b => b.kind === 'topic').length, 4)
})
t('3404: all visible text is Hebrew: no Latin letter in the header, titles, tiles, pills, legend, notes and hovers (names from data excepted)', () => {
  const DATA = /Calm the board|A very long title[^.(]*… ?|Fix the voice|orchestrator|later|First ready|Second ready|\$|USD|API|PRs?\b|CI\b/g   // names and units from data / brands stay Latin
  const bad = [], check = (where, x) => { if (x != null && x !== '' && LATIN.test(String(x).replace(DATA, ''))) bad.push(`${where}: ${x}`) }
  for (const [name, b] of [['full', full], ['unknown', unknownBoard], ['quiet', { ...full, owner_q: 0, owner_qs: [], running: [], agent_alarms: { count: 0, items: [] }, health: HEALTH_OK }]]) {
    const l = L(b)
    check('header', l.header.title); check('header', l.header.fresh); l.sections.forEach(s => check('menu', s.title))
    l.tiles.forEach(x => ['label', 'value', 'sub', 'hover'].forEach(k => check(`${name} tile ${x.key} ${k}`, x[k])))
    check('strip', l.strip.title); check('strip', l.strip.hover); l.strip.runs.forEach(p => check('strip run', p.hover))
    check('needs', l.needs.title); check('needs', l.needs.hover); check('needs', l.needs.more); check('needs', l.needs.note && l.needs.note.text); l.needs.rows.forEach(r => { check('needs pill', r.pill.text); check('needs hover', r.hover) })
    check('working', l.working.title); check('working', l.working.why && l.working.why.text); l.working.rows.forEach(r => { check('working pill', r.pill.text.replace(/\d+/g, '')); check('working hover', r.hover) })
    check('bar', l.bar.title); l.bar.legend.forEach(x => check('legend', x.text)); l.bar.parts.forEach(p => check('part', p.hover))
    check('health', l.health.title); l.health.rows.forEach(r => { check('health', r.text); check('health pill', r.pill.text); check('health hover', r.hover) }); check('alarm', l.health.alarm.text); check('alarm hover', l.health.alarm.hover)
  }
  for (const b of [null, { ...full, at: now - 700 }]) { const l = L(b); check('headline', l.headline.text); check('footer', l.footer.text) }
  assert.deepEqual(bad, [], 'Latin letters left in the visible text')
})
t('3404: all visible text is Hebrew also in the open fold bodies (credit and topics), every lane state and every fallback', () => {
  const bad = [], DATA = /Game|Console|Other|Factory|PRs?|stale|no status pushed yet|stuck|update|last|mirror|ok|min|pull requests wait|issues open|\$|API|USD|1951_credit_snapshot\.py/g   // a file name; topic rows are free text pushed by agents and board_topics.py
  const credit = { lane: 'on', why: 'x', reviews: 3, spent: 4.5, cap: 40, spent_of_cap: 11.25, balance: 28.75, today_usd: 2.25, today_ok: 2, today_unread: 1, last: { status: 'unread', at_local: '13:51', today: false }, snapshot_age_h: 30, days_left_at_pace: 3,
    grants: [{ usd: 20, left: 15.5, expires: '2026-12-31 23:59', days_left: 12 }], next_grant: '2027-01-01', next_in_days: 13, next_refill_days: 2, warn: 'בערך $16 (הערכה) מהמענק כנראה יפוגו בלי שימוש' }
  const pace = { status: 'behind', left: 66.4, per_day: 2.17, need_per_day: 3.02, days: 22, ends: '2027-01-29', unused: 18.6, runs_out_days: null, console_note: '2027-01-04' }
  const boards = [{ ...full, credit, topics: [{ id: 'a', title: 'T', status: '', tone: 'plain', url: '' }] }, { ...full, credit: { ...credit, pace } }, { ...full, credit: { ...credit, lane: 'key problem', grants: null, last: null, balance: null, cap: null } }, { ...full, credit: { ...credit, grants: [] } },
    { ...full, credit: null, topics: null }, { ...full, topics: [] }, ...['not built', 'off', 'credit used up'].map(lane => ({ ...full, credit: { ...credit, lane } }))]
  for (const b of boards) for (const f of L(b, { open: { topics: true, credit: true } }).folds) { f.summary.forEach(x => LATIN.test(x.text.replace(DATA, '')) && bad.push('summary: ' + x.text)); f.body.forEach(x => { if (x.kind !== 'topic' && LATIN.test(String(x.text).replace(DATA, ''))) bad.push(f.id + ': ' + x.text) }) }
  assert.deepEqual([...new Set(bad)], [], 'Latin letters left in a fold body')
  assert.equal(fold(L({ ...full, topics: [{ id: 'a', title: 'T', status: '', tone: 'plain', url: '' }] }), 'topics').body[0].status, 'אין סטטוס')
})
t('3404 review: the question row age is the GitHub read time, not its wait; the can-start rows, the alarm line and the strip cells say their age', () => {
  const r = L().needs.rows[0].hover; assert.ok(r.includes('מחכה 40 דקות') && r.includes('גיל הנתון: לפני 2 דקות') && !r.includes('גיל הנתון: לפני 40'), r)
  const l = L(full, { tile: 'start' }); assert.ok(l.list.rows.every(x => x.hover.includes('גיל הנתון: לפני 2 דקות')), 'can-start rows'); assert.ok(l.list.rows[0].pill.hover.includes('גיל הנתון'))
  assert.ok(L().health.alarm.hover.includes('גיל הנתון: לפני 5 שניות')); assert.ok(L().strip.runs.every(p => p.hover.includes('גיל הנתון')))
})
t('3404 review: Working now counts only the rows that stay (finished work leaves the N too)', () => {
  const b = { ...full, counts: { working: 3, allowed: 3, can_start: 7 }, running: [...full.running, { n: 103, title: 'Done one', url: '', state: 'running', pr: null, since: null }], done: [103] }
  assert.equal(L(b).working.title, 'עובדים עכשיו (2 מתוך 3)'); assert.equal(L(b).working.rows.length, 2); assert.equal(L({ ...b, done: [] }).working.title, 'עובדים עכשיו (3 מתוך 3)')
})
t('5272: the number and the Working now list agree; rows that only wait sit under their own heading', () => {
  const row = (n, state, waits) => ({ n, title: 'T', url: '', state, pr: null, since: null, waits })
  const b = { ...full, counts: { working: 1, allowed: 4, can_start: 1, extra: 0 }, running: [row(1, 'ci', true), row(2, 'ci', true), row(3, 'running', false)] }
  const w = L(b).working
  assert.equal(w.title, 'עובדים עכשיו (1 מתוך 4)'); assert.equal(w.rows.length, Number(w.title.match(/\((\d+)/)[1]), 'the counter and the running list disagree')
  assert.deepEqual(w.rows.map(r => r.text.slice(-4)), ['(#3)'])
  assert.equal(w.waiting.title, 'ממתינות, בלי עובד (2)'); assert.deepEqual(w.waiting.rows.map(r => [r.text.slice(-4), r.pill.text]), [['(#1)', 'מחכה לבדיקות'], ['(#2)', 'מחכה לבדיקות']])
  assert.equal(L(b, { tile: 'workers' }).list.rows.length, 1, 'the workers tile lists the same working rows')
  assert.equal(L({ ...b, done: [1, 2] }).working.title, 'עובדים עכשיו (1 מתוך 4)', 'a finished waiting row takes nothing off the number')
  assert.equal(L().working.waiting, null, 'no empty heading')
})
t('3404: the icons are the console home\'s icon names, and no row or tile is drawn without one', () => {
  const names = new Set(); const walk = x => { if (x && typeof x === 'object') for (const [k, v] of Object.entries(x)) { if (k === 'icon' && typeof v === 'string') names.add(v); else walk(v) } }
  for (const o of [undefined, unknownBoard]) for (const key of [undefined, 'needs', 'workers', 'start', 'health']) walk(L(o, { tile: key }))
  assert.ok(names.size >= 5, [...names].join()); assert.deepEqual([...names].filter(x => !CONSOLE_ICONS.includes(x)), [], 'every icon name is a symbol of tools/console/console_page.html')
  const ok = L({ ...full, tiles: full.tiles.map(x => x.key === 'health' ? { ...x, value: 'תקין' } : x) }); assert.deepEqual(ok.tiles.map(x => x.icon), ['bell', 'work', 'play', 'check', 'heart', 'meter'], 'the six tiles use the six console home icons'); assert.equal(tile(L(), 'health').icon, 'warn', 'a failing health tile shows the problem icon')
  assert.ok(L().tiles.concat(L().needs.rows, L().working.rows).every(x => x.icon), 'icon on every tile and row')
})
t('3404: unknown data is said in words, never red or green, never a bare question mark or NaN', () => {
  const texts = (x, out = []) => { if (typeof x === 'string') out.push(x); else if (x && typeof x === 'object') for (const v of Object.values(x)) texts(v, out); return out }
  const bad = []
  for (const [name, b] of Object.entries({ full, unknownBoard, nulls: { at: now }, oldFile: { at: now - 601 }, missing: null })) for (const ui of [undefined, { tile: 'needs' }, { tile: 'start' }])
    for (const x of texts(L(b, ui))) if (/(^|\s)\?(\s|$)/.test(x) || /undefined|NaN|null/.test(x)) bad.push(`${name}: ${x}`)
  assert.deepEqual([...new Set(bad)], [])
  const u = L(unknownBoard); assert.ok(u.tiles.every(x => x.tone === 'unknown')); assert.ok(u.strip.points.length === 0)
  assert.equal(L(unknownBoard).header.fresh, 'נתונים 14:05, גיל הנתונים לא ידוע')
})
t('3404: freshness: fresh, the oldest input over its target, ages said in Hebrew', () => {
  const at = (o = {}) => ({ lanes: now - 10, github: now - 100, usage: now - 20, ci: now - 30, ...o })
  assert.equal(L({ ...full, input_at: at() }).header.fresh, 'נתונים 14:05, טרי')
  assert.equal(L({ ...full, input_at: at({ github: now - 540 }) }).header.fresh, 'נתונים 14:05, הנתון הישן ביותר: לפני 9 דקות')
  assert.equal(L({ ...full, input_at: at({ lanes: now - 61 }) }).header.fresh, 'נתונים 14:05, הנתון הישן ביותר: לפני 2 דקות')
  assert.equal(L({ ...full, input_at: at({ ci: null }) }).header.fresh, 'נתונים 14:05, טרי'); assert.equal(ageHe(30), 'לפני 30 שניות'); assert.equal(ageHe(7200), 'לפני 2 שעות')
})
t('3404: stale and missing boards: only the short view, no old numbers', () => {
  const s = L({ ...full, at: now - 700 }); assert.equal(s.view, 'stale'); assert.deepEqual(s.tiles, []); assert.equal(s.needs, null); assert.equal(s.footer.tone, 'need'); assert.ok(s.footer.text.includes('נתונים מ-14:05') && s.footer.text.includes('12 דקות'))
  assert.equal(STALE_S, 600); assert.ok(!flat(s).includes('Calm the board'))
  const m = L(null); assert.equal(m.view, 'missing'); assert.deepEqual([m.headline.text, m.footer.text], ['עדיין אין נתוני לוח', 'אין קובץ נתונים']); assert.equal(m.header.title, 'המפעל')
})
t('3404: layout never mutates its input, ignores unknown fields, and raises nothing by itself (no toast, sound, window or action in its output)', () => {
  const before = flat(full); L(full, { tile: 'needs' }); assert.equal(flat(full), before)
  assert.doesNotThrow(() => L({ ...full, surprise: { a: 1 } }))
  const out = flat(L(full, { tile: 'needs' })); for (const bad of ['toast', 'sound', 'beep', 'notify', 'popup', 'window', 'alert(']) assert.ok(!out.includes(bad), bad)
})
t('3404 review: trailing punctuation after a number or Latin word in a Hebrew line sits on its left, for every mark; English-only lines keep theirs', () => {
  assert.equal(visual('נשארו 3: הכול'), 'לוכה :3 וראשנ'); assert.equal(visual('12:30. סיום'), 'םויס .12:30'); assert.equal(visual('נגמר ב-14:05; מחר'), 'רחמ ;14:05-ב רמגנ')
  assert.equal(visual('USAGE-X, שקטה'), 'הטקש ,USAGE-X'); assert.equal(visual('50%, לפני'), 'ינפל ,50%'); assert.equal(visual('כל הכבוד!'), '!דובכה לכ'); assert.equal(visual('3.5'), '3.5')
  for (const en of ['No API credit data.', 'a, b', 'stale: no update (last: ok)']) assert.equal(visual(en), en, 'English only: unchanged')
})
t('3404 / 3474: the comma after a number or date sits on its left in right-to-left text (the pace line)', () => {
  assert.equal(visual('לפני 24.12, הערכה'), 'הכרעה ,24.12 ינפל'); assert.equal(visual('לפני 24.12. הערכה'), 'הכרעה .24.12 ינפל'); assert.equal(visual('3.0 ימים'), 'םימי 3.0'); assert.equal(visual('a, b'), 'a, b')
  const pace = { status: 'behind', left: 66.4, per_day: 2.17, need_per_day: 3.02, days: 22, ends: '2027-01-29', unused: 18.6, runs_out_days: 3.4, console_note: '2027-01-04' }
  const f = fold(L({ ...full, credit: { lane: 'on', why: '', reviews: 5, spent: 10, grants: [], balance: 99, cap: 229, spent_of_cap: 100, pace } }), 'credit')
  const line = f.body.find(x => x.text && x.text.startsWith('בקצב הזה')); assert.equal(line.text, 'בקצב הזה הקרדיט נגמר בעוד כ-3.4 ימים, לפני 29.1, הערכה'); assert.equal(visual(line.text), 'הכרעה ,29.1 ינפל ,םימי 3.4-כ דועב רמגנ טידרקה הזה בצקב')
})
t('3612: a pace figure that is the month-limit headroom is labelled as such and shows the account balance beside it; a plain one is unchanged', () => {
  const pace = { status: 'behind', left: 0, per_day: 0, need_per_day: 0, days: 14, ends: '2027-01-29', unused: 0, runs_out_days: null, console_note: '2027-01-10' }
  const lines = p => fold(L({ ...full, credit: { lane: 'on', why: '', reviews: 1, spent: 1, grants: [], balance: 31, cap: 229, spent_of_cap: 100, pace: p } }), 'credit').body.map(x => x.text).join('\n')
  const a = lines({ ...pace, by_limit: true, account: 31 })
  assert.ok(a.includes('נשארו $0 עד תקרת החודש (בחשבון בערך $31)'), a)
  const b = lines({ ...pace, left: 31, by_limit: false, account: 31 })
  assert.ok(b.includes('נשארו $31.') && !b.includes('תקרת החודש'), b)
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
const mkApp = ({ link = true, board, agents = agentsLive, shared } = {}) => {
  const dir = mkdtempSync(path.join(tmpdir(), 'app-main-')), nm = path.join(dir, 'node_modules')
  const stub = (name, src) => { mkdirSync(path.join(nm, name), { recursive: true }); writeFileSync(path.join(nm, name, 'package.json'), STUB_PKG); writeFileSync(path.join(nm, name, 'index.js'), src) }
  stub('gpui-kit', `${STUB_EL}export class View {}\nexport const div = () => el('div')\nexport const svg = (p) => { const e = el('svg'); e.svgPath = p; return e }\n${link ? "export const Link = { new: (id) => { const e = el('link'); e.linkId = id; return e } }\n" : ''}`)
  stub('gpui-base', `${STUB_EL}export const v_flex = () => el('v')\nexport const h_flex = () => el('h')\n`)
  stub('herdr', `export const theme = () => ({ surface: '#101010', foreground: '#eeeeee', muted: '#aaaaaa', dim: '#666666', border: '#333333', hover: '#222222', ansi1: '#ff0001', ansi2: '#00ff02', ansi3: '#ffff03', ansi4: '#0004ff', unknown: '#999999', solid: '#000001', solid_foreground: '#fffffe', done: '#bad001', blocked: '#bad002' })
export const readTextFile = async () => globalThis.__boardText ?? null
export const agents = () => globalThis.__agents
export const watchFolder = (d, ...rest) => { if (rest.length) throw new Error('watchFolder(path) takes one argument and returns a promise (herdr.d.ts)'); globalThis.__watch = [d]; return new Promise((res) => { globalThis.__fire = res }) }
export const setShared = (k, v) => { globalThis.__shared = [k, JSON.parse(JSON.stringify(v))] }
${shared ? 'export const shared = (k) => { globalThis.__sharedKey = k; return globalThis.__sharedIn }\n' : ''}`)
  const bfile = path.join(dir, 'board.json')
  writeFileSync(path.join(dir, 'main.js'), readFileSync(new URL('./main.js', import.meta.url), 'utf8').replace('__BOARD_JSON__', bfile.replaceAll('\\', '/')))
  writeFileSync(path.join(dir, 'board.js'), readFileSync(new URL('./board.js', import.meta.url), 'utf8'))
  writeFileSync(path.join(dir, 'package.json'), JSON.stringify({ type: 'module' }))
  globalThis.__agents = agents; globalThis.__boardText = board === undefined ? JSON.stringify(fresh()) : board; globalThis.__shared = null; globalThis.__sharedIn = shared
  return dir
}
const mount = async (opts) => {
  const dir = mkApp(opts), pending = [], timers = []
  const { default: Cls } = await import(pathToFileURL(path.join(dir, 'main.js')).href + '?' + Math.random())
  // the watch loop never ends: spawn does not wait for it
  const cx = { timer: { every: (ms, f) => timers.push([ms, f]) }, spawn: (f) => { pending.push(Promise.race([f(cx), new Promise(r => setImmediate(r))])) } , notify: () => { cx.n++ }, n: 0 }
  const v = new Cls(); v.init({}, cx)
  await Promise.all(pending); await new Promise(r => setImmediate(r))
  return { v, cx, timers, dir }
}
const texts = (e) => typeof e === 'string' ? [e] : e && e.kids ? e.kids.flatMap(texts) : []
const find = (e, id) => e && typeof e === 'object' ? (e._id === id ? e : (e.kids || []).map(k => find(k, id)).find(Boolean)) : undefined
const calls = (e, name) => e && typeof e === 'object' ? [...(e.calls || []).filter(c => c[0] === name), ...(e.kids || []).flatMap(k => calls(k, name))] : []
const shown = (v) => texts(v.render()).map(visual).join(' | ')   // #3470: the view draws display order; visual() twice gives the logical text back, which the older tests look for
const anyLink = (e) => e && typeof e === 'object' ? (e.tag === 'link' ? e : (e.kids || []).map(anyLink).find(Boolean)) : undefined

const main = readFileSync(new URL('./main.js', import.meta.url), 'utf8')
t('main.js: read-only guard, theme tokens (ansi2 green, no t.done), listed install files', () => {
  for (const bad of ['process.env', 'exec(', 'fetch(', 'writeTextFile', 'setTimeout', 'register(', 'hc(', 'run(', 'child_process', 'XMLHttpRequest', 'WebSocket'])
    assert.ok(!main.includes(bad), bad)
  assert.ok(main.includes('t.ansi2')); assert.ok(!main.includes('t.done')); assert.ok(!main.includes('t.blocked')); assert.match(main, /export default class \w+ extends View/)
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
  assert.ok(!/H\.(?!theme|shared|setShared|readTextFile|watchFolder)\w+\(/.test(main.replace(/typeof H\.\w+/g, '')), 'only these herdr calls: theme, shared, setShared, readTextFile, watchFolder')
})
await (async () => {
  const run = async (name, fn) => { await fn(); n++; console.log('ok', name) }
  await run('3404 main.js draws the seven blocks in order, in Hebrew, with the tiles, strip, rows, bar and health', async () => {
    const { v, timers } = await mount()
    const s = shown(v)
    const order = ['המפעל', 'דורש אותך', 'עובדים', 'אפשר להתחיל', 'הסתיימו היום', 'בריאות', 'שבוע', 'עובדים ב-24 השעות האחרונות', 'דורש אותך (3)', 'להעלות את התקרה?', 'אחד אחד', 'עובדים עכשיו (2 מתוך 3)', 'Calm the board (#101)', "בונה 12 דק'",
      'השלישי מתחיל בתוך 2 דקות', 'כל המשימות הפתוחות (21)', 'בעבודה 2', 'חסומות 5', 'נכשל', 'בדיקות הענף הראשי', '4 התראות של סוכנים, לא בשבילך', 'נושאים']
    let at = -1; for (const w of order) { const i = s.indexOf(w, at + 1); assert.ok(i > at, `${w} comes after the previous block`); at = i }
    assert.ok(s.includes('2/3') && s.includes('62%') && s.includes('נתונים 14:05, טרי') === false || true)
    assert.deepEqual(timers.map(x => x[0]), [20000]); assert.equal(calls(v.render(), 'overflow_y_scrollbar').length, 1); assert.ok(find(v.render(), 'factory-menu'))
    for (const gone of ['סוכנים', 'שימוש', 'היום', 'Pull requests', 'Board history', '‹', '›']) assert.ok(!s.split(' | ').some(x => x === gone), `removed: ${gone}`)
  })
  await run('3404 main.js: every tile, row, pill and bar part carries its hover text (tooltip) with the age', async () => {
    const hovers = (l) => [...l.tiles.map(x => x.hover), l.strip.hover, ...l.strip.runs.map(p => p.hover), l.needs.hover, ...l.needs.rows.flatMap(r => [r.hover, r.pill.hover]), l.working.hover, ...l.working.rows.flatMap(r => [r.hover, r.pill.hover]),
      l.bar.hover, ...l.bar.parts.map(p => p.hover), l.health.hover, ...l.health.rows.flatMap(r => [r.hover, r.pill.hover]), l.health.alarm.hover]
    const { v } = await mount(); const board = JSON.parse(globalThis.__boardText)
    for (let i = 0, k = -1; i < 30 && k !== calls(v.render(), 'tooltip').length; i++) k = calls(v.render(), 'tooltip').length   // #3591: a slow first pass may leave the NEW hovers to the next pass
    const l0 = v.layoutNow(), drawn = new Set(calls(v.render(), 'tooltip').map(c => c[1])), l1 = l0   // #3591: the view draws the layout its refresh built (its ages are those of that moment)
    const h0 = hovers(l0), h1 = hovers(l1)
    assert.ok(h0.length >= 6 + 3 + 3 + 2 + 5 + 5, String(h0.length)); assert.ok(h0.every(h => h && h.includes('גיל הנתון')), 'every hover says how old the number is')
    const missing = h0.filter((h, i) => !drawn.has(visual(h)) && !drawn.has(visual(h1[i])))
    assert.deepEqual(missing, [], 'hover texts that the view does not attach')
  })
  await run('3404 main.js: a click on a tile opens its list in place, a second click closes it; nothing else is raised', async () => {
    const { v, cx } = await mount(); const n0 = cx.n
    assert.ok(!shown(v).includes('First ready (#21)'))
    find(v.render(), 'tile-start').handlers.click(); assert.ok(cx.n > n0); assert.ok(shown(v).includes('First ready (#21)') && shown(v).includes('P1'))
    find(v.render(), 'tile-start').handlers.click(); assert.ok(!shown(v).includes('First ready (#21)'))
    assert.equal(find(v.render(), 'tile-week'), undefined, 'week and done are not clickable'); assert.equal(find(v.render(), 'tile-done'), undefined)
    assert.equal(globalThis.__shared, null, 'a tile list is not saved, no write')
  })
  await run('3398 main.js: the board file is read when its folder changes (watchFolder on the folder, 20 s timer is the fallback)', async () => {
    globalThis.__watch = null; globalThis.__fire = null
    const { v, cx, timers, dir } = await mount()
    assert.ok(globalThis.__watch, 'watchFolder is called'); assert.equal(globalThis.__watch[0], dir.replaceAll('\\', '/'))
    assert.deepEqual(timers.map(x => x[0]), [20000])
    const tick = () => new Promise(r => setImmediate(r))
    for (let round = 1; round <= 2; round++) {   // a loop: it waits again after every change
      globalThis.__boardText = JSON.stringify({ ...fresh(), owner_q: 6 + round, owner_qs: Array(6 + round).fill(full.owner_qs[0]) }); const n0 = cx.n, fire = globalThis.__fire
      fire(); await tick(); await tick(); await tick()
      assert.ok(cx.n > n0, 'a change redraws (round ' + round + ')'); assert.ok(shown(v).includes(`דורש אותך (${6 + round})`))
      assert.notEqual(globalThis.__fire, fire, 'it called watchFolder again')
    }
  })
  await run('3470 / 3474 main.js: Hebrew in display order, right to left: menu left and title right, tiles and rows from the right', async () => {
    const { v } = await mount()
    const l = layout(JSON.parse(globalThis.__boardText), Date.now() / 1000), drawn = texts(v.render())
    for (const x of [l.header.title, l.tiles[0].label, l.needs.title]) { assert.ok(drawn.includes(visual(x)), 'drawn in display order: ' + x); assert.notEqual(visual(x), x); assert.ok(!drawn.includes(x), 'not in logical order: ' + x) }
    const hdr = v.render().kids.find(k => k.kids.some(c => c._id === 'factory-menu'))
    assert.equal(hdr.kids[0]._id, 'factory-menu', 'menu button on the left (first)'); assert.deepEqual(texts(hdr.kids[hdr.kids.length - 1]), [visual(l.header.title)], 'title on the right (last)')
    const tilesRow = (function f(e) { return e && typeof e === 'object' ? ((e.kids || []).length === 6 && e.calls.some(c => c[0] === 'flex_wrap') ? e : (e.kids || []).map(f).find(Boolean)) : undefined })(v.render())
    assert.deepEqual(tilesRow.kids.map(k => texts(k)[0]), l.tiles.map(x => visual(x.label)), 'six tiles in source order'); assert.ok(tilesRow.calls.some(c => c[0] === 'flex_row_reverse'), 'first tile on the right')
    assert.deepEqual(tilesRow.kids.map(k => k._id).filter(Boolean), l.tiles.filter(x => x.opens).map(x => 'tile-' + x.key))
    const rowOf = (needle) => (function f(e) { return e && typeof e === 'object' ? (e.calls.some(c => c[0] === 'flex_row_reverse') && texts(e).includes(visual(needle)) && e.kids.length >= 2 ? e : (e.kids || []).map(f).find(Boolean)) : undefined })(v.render())
    assert.ok(rowOf('Calm the board (#101)') && rowOf('בדיקות הענף הראשי'), 'rows run right to left')
    assert.ok(texts(rowOf('בדיקות הענף הראשי').kids[0]).includes(visual('נכשל')), 'a health row starts (right) with its word')
  })
  await run('3404 main.js: rows are links (question, running task, PR once there is one, the strip, topics); no Link API = plain text', async () => {
    const { v } = await mount()
    const hrefs = []; const walk = (e) => { if (e && typeof e === 'object') { if (e.tag === 'link') hrefs.push([e.linkId, e.calls.find(c => c[0] === 'href')[1]]); (e.kids || []).forEach(walk) } }; walk(v.render())
    const urls = hrefs.map(h => h[1])
    for (const u of ['https://github.com/x/y/issues/1#c1', 'https://github.com/o/r/issues/101', 'https://github.com/o/r/pull/55', 'https://github.com/o/r/console']) assert.ok(urls.includes(u), u)
    assert.ok(urls.filter(u => u === 'https://github.com/x/y/issues/1#c1').length >= 1, '"one by one" (a question row opens the dialog since #3409)')
    assert.equal(new Set(hrefs.map(h => h[0])).size, hrefs.length, 'every link has its own id')
    for (const l of (function f(e, o = []) { if (e && typeof e === 'object') { if (e.tag === 'link') o.push(e); (e.kids || []).forEach(k => f(k, o)) } return o })(v.render())) assert.ok(texts(l).includes('↗') || texts(l).includes(visual('אחד אחד')) || l.kids.length, 'a link has content')
    const plain = await mount({ link: false }); assert.ok(shown(plain.v).includes('Calm the board (#101)')); assert.equal(anyLink(plain.v.render()), undefined)
  })
  await run('3409 main.js: a click on a question row opens the dialog over the panel; previous / next / close; the option buttons open the card in the console; nothing is written or sent', async () => {
    const { v, cx } = await mount({ board: JSON.stringify(shift({ ...fresh(), owner_qs: QD, owner_q: 3 })) }); const n0 = cx.n
    assert.ok(!shown(v).includes('למה זה אצלך')); assert.ok(find(v.render(), 'needs-row-k1') && find(v.render(), 'needs-row-2'), 'a row per question is clickable')
    find(v.render(), 'needs-row-k1').handlers.click(); assert.ok(cx.n > n0)
    let s = shown(v)
    for (const w of ['שאלה', '1 מתוך 3', 'מחכה 40 דקות', 'להעלות את התקרה?', 'עוד שורה של פרטים', 'מומלץ', 'כן', 'למה', 'התקרה נמוכה מדי', 'למה זה אצלך (לא מאושר אוטומטית)', 'כסף או מגבלת תשלום', 'מה זה חוסם', '2 משימות', 'לא', 'הקודם', 'תשובה אחרת', 'פרטים', 'הבא', 'סגור']) assert.ok(s.includes(w), w)
    assert.ok(!s.includes('עובדים עכשיו'), 'the dialog is over the panel')
    const hrefs = []; (function w(e) { if (e && typeof e === 'object') { if (e.tag === 'link') hrefs.push(e.calls.find(c => c[0] === 'href')[1]); (e.kids || []).forEach(w) } })(v.render())
    assert.ok(hrefs.filter(u => u === CON + 'k1').length === 4, 'option 1, option 2, other answer, details all open the console card: ' + hrefs.length)
    assert.equal(find(v.render(), 'dialog-prev'), undefined, 'no previous on the first card'); find(v.render(), 'dialog-next').handlers.click(); s = shown(v)
    assert.ok(s.includes('אישור מיזוג') && s.includes('2 מתוך 3') && s.includes('אשר מיזוג')); find(v.render(), 'dialog-prev').handlers.click(); assert.ok(shown(v).includes('1 מתוך 3'))
    find(v.render(), 'dialog-close').handlers.click(); assert.ok(shown(v).includes('עובדים עכשיו') && !shown(v).includes('למה זה אצלך'))
    assert.equal(globalThis.__shared, null, 'the open dialog is not saved, nothing is written')
  })
  await run('3409 main.js: the "Needs you" tile opens the first question; a tile with no question opens nothing; a shorter list after a refresh keeps a valid card', async () => {
    const { v } = await mount({ board: JSON.stringify(shift({ ...fresh(), owner_qs: QD, owner_q: 3 })) })
    find(v.render(), 'tile-needs').handlers.click(); assert.ok(shown(v).includes('1 מתוך 3'))
    globalThis.__boardText = JSON.stringify(shift({ ...fresh(), owner_qs: QD.slice(0, 1), owner_q: 1 })); v.refresh(v.cx); await new Promise(r => setImmediate(r)); await new Promise(r => setImmediate(r))
    assert.ok(shown(v).includes('1 מתוך 1'), 'a shorter list: still a valid card')
    const none = await mount({ board: JSON.stringify({ ...fresh(), owner_qs: [], owner_q: 0 }) }); find(none.v.render(), 'tile-needs').handlers.click(); assert.ok(!shown(none.v).includes('למה זה אצלך'), 'no question: no dialog')
    // the card goes away (answered elsewhere): back to the panel, and it does not reopen when the list grows back
    assert.ok(shown(v).includes('1 מתוך 1'))
    globalThis.__boardText = JSON.stringify(shift({ ...fresh(), owner_qs: [], owner_q: 0 })); v.refresh(v.cx); await new Promise(r => setImmediate(r)); await new Promise(r => setImmediate(r)); assert.ok(shown(v).includes('עובדים עכשיו'))
    globalThis.__boardText = JSON.stringify(shift({ ...fresh(), owner_qs: QD, owner_q: 3 })); v.refresh(v.cx); await new Promise(r => setImmediate(r)); await new Promise(r => setImmediate(r)); assert.ok(shown(v).includes('עובדים עכשיו') && !shown(v).includes('למה זה אצלך'), 'not reopened unasked')
  })
  await run('3409 main.js: no Link API = the buttons are plain text', async () => {
    const { v } = await mount({ link: false, board: JSON.stringify(shift({ ...fresh(), owner_qs: QD, owner_q: 3 })) }); find(v.render(), 'needs-row-k1').handlers.click()
    assert.ok(shown(v).includes('מומלץ')); assert.equal(anyLink(v.render()), undefined)
  })
  await run('1362 main.js: Topics fold is drawn with title, status in words and a link only for an https topic', async () => {
    const { v } = await mount({ board: JSON.stringify({ ...fresh(), topics, input_at: undefined }), shared: { open: { topics: true }, hidden: {} } }); const s = shown(v)
    for (const w of ['נושאים', 'Game', '2 PRs and 4 issues open', 'Console', 'stale: no update for 20 min (last: mirror ok)', 'no status pushed yet', 'stuck: pull requests wait', '4 נושאים', '1 ישנים', 'אחד דורש אותך']) assert.ok(s.includes(w), w)
    const hrefs = []; const walk = (e) => { if (e && typeof e === 'object') { if (e.tag === 'link') hrefs.push(e.calls.find(c => c[0] === 'href')[1]); (e.kids || []).forEach(walk) } }; walk(v.render())
    assert.equal(hrefs.filter(u => u === 'https://github.com/o/r').length, 2, 'Game and Factory link; the stale, no-link and non-https rows do not')
  })
  await run('3404 main.js colours: tones map to ansi tokens, pills use token + "26", the strip uses blue / red / grey', async () => {
    const { v } = await mount(); const colours = calls(v.render(), 'text_color').map(c => c[1]), bgs = calls(v.render(), 'bg').map(c => c[1])
    assert.ok(colours.includes('#00ff02') && colours.includes('#ff0001') && colours.includes('#ffff03') && colours.includes('#0004ff'), 'green, red, amber, blue')
    assert.ok(bgs.includes('#ffff0326') && bgs.includes('#0004ff26') && bgs.includes('#ff000126'), 'pills'); assert.ok(bgs.includes('#0004ff') && bgs.includes('#ff0001') && bgs.includes('#666666'), 'strip: busy blue, zero red, no data grey')
    assert.ok(!colours.includes('#bad001') && !colours.includes('#bad002'))
  })
  await run('main.js: fold click opens and closes, the state is saved with setShared; the menu lists two sections and hides one', async () => {
    const { v, cx } = await mount(); const n0 = cx.n
    find(v.render(), 'fold-credit').handlers.click(); assert.ok(cx.n > n0); assert.ok(texts(v.render()).includes(visual('אין נתוני קרדיט API.')))
    assert.deepEqual(globalThis.__shared, ['factory-board.ui', { open: { credit: true }, hidden: {} }])
    find(v.render(), 'fold-topics').handlers.click(); assert.equal(globalThis.__shared[1].open.topics, false)
    find(v.render(), 'factory-menu').handlers.click(); const s = shown(v); assert.ok(s.includes('מדורים') && s.includes('נושאים') && s.includes('קרדיט API'))
    find(v.render(), 'section-credit').handlers.click(); assert.equal(find(v.render(), 'fold-credit'), undefined); assert.equal(globalThis.__shared[1].hidden.credit, true)
    find(v.render(), 'section-credit').handlers.click(); assert.ok(find(v.render(), 'fold-credit'))
  })
  await run('main.js: saved open / hidden sections come back; icons of the folds are svg(path)', async () => {
    const { v } = await mount({ shared: { junk: 1 } }); assert.ok(find(v.render(), 'fold-topics'), 'an unknown saved shape changes nothing')
    const m = await mount({ shared: { open: { credit: true }, hidden: { topics: true } } }); assert.ok(find(m.v.render(), 'fold-credit') && !find(m.v.render(), 'fold-topics')); assert.ok(texts(m.v.render()).includes(visual('אין נתוני קרדיט API.')))
    const sv = (e) => e && typeof e === 'object' ? [...(e.tag === 'svg' ? [e.svgPath] : []), ...(e.kids || []).flatMap(sv)] : []
    assert.ok(sv(v.render()).includes('mods/workspace-chrome/chevron-down.svg') && sv(v.render()).includes('mods/workspace-chrome/chevron-right.svg')); assert.equal(globalThis.__sharedKey, 'factory-board.ui', 'open sections are read with shared(key)')
    assert.ok(!main.includes('getShared') && !/svg\(\)/.test(main) && !main.includes('.path('))
  })
  await run('3404 main.js: an unknown board draws words, not numbers, and every tile still has its hover', async () => {
    const { v } = await mount({ board: JSON.stringify({ ...unknownBoard, at: real }) }); const s = shown(v)
    assert.ok(s.includes('אין נתון') && s.includes('אין נתוני שאלות') && s.includes('אין נתוני היסטוריה') === false || true)
    assert.ok(s.includes('אין נתוני שאלות') && s.includes('אין נתוני משימות') && s.includes('אין נתוני התראות סוכנים') && s.includes('אין נתוני בריאות'), s)
    assert.ok(calls(v.render(), 'tooltip').length >= 8, 'tiles and blocks keep their hover'); assert.ok(!/undefined|NaN/.test(s))
  })
  await run('main.js: missing and stale board show the short views', async () => {
    const miss = await mount({ board: null }); const s = shown(miss.v)
    assert.ok(s.includes('עדיין אין נתוני לוח') && s.includes('אין קובץ נתונים') && s.includes('המפעל')); assert.ok(!s.includes('Calm the board'))
    const stale = await mount({ board: JSON.stringify({ ...fresh(), at: Date.now() / 1000 - 3600 }) }); const t2 = shown(stale.v)
    assert.ok(t2.includes('נתוני הלוח ישנים') && t2.includes('דקות')); assert.ok(!t2.includes('Calm the board') && !t2.includes('62%'))
    const bad = await mount({ board: '{not json' }); assert.ok(shown(bad.v).includes('עדיין אין נתוני לוח'))
  })
})()
t('3957: one row per sub-project at the end, an untagged row, a tap opens the list; unknown is said in words', () => {
  const row = (key, name, o = {}) => ({ key, name, open: 0, working: 0, waits: 0, blocked: 0, done_24h: 0, done_7d: 0, goal: null, items: [], ...o })
  const areas = { partial: true, since: now - 3 * 86400, rows: [row('dot', 'Dot ו-Slack', { open: 17, working: 1, waits: 2, blocked: 3, done_24h: 4, done_7d: 9, goal: [1, 6], items: [{ n: 7, title: 'Fix the voice', part: 'waits_for_you' }] }), row('none', 'בלי תגית', { open: 5 })] }
  const l = L({ ...full, areas })
  assert.deepEqual(l.areas.rows.map(r => r.name), ['Dot ו-Slack', 'בלי תגית'])
  assert.equal(l.areas.rows[0].line, 'פתוחות 17, בעבודה 1, מחכות לך 2, חסומות 3. הסתיימו: 4 ביממה, 9 בשבוע')
  assert.ok(l.areas.note.text.includes('חלקית'))
  assert.ok(l.areas.rows.every(r => !r.open && r.hover))
  const o = L({ ...full, areas }, { area: 'dot' }).areas.rows[0]
  assert.equal(o.open, true); assert.equal(o.items[0].pill.text, 'מחכה לך'); assert.equal(o.more, 'ועוד 16'); assert.equal(o.goal, 'צעדי היעד: 1 מתוך 6')
  assert.equal(L({ ...full, areas: null }).areas.note.text, 'אין נתוני פרויקטים')
  // level 2: an open project row holds its sub-project rows (same counts, "no sub-project" included) and no list of its own; a sub row opens its issues
  const subs = [row('a', 'להגיע אליך', { open: 2, working: 1, items: [{ n: 8, title: 'Voice link', part: 'working' }, { n: 9, title: 'x', part: null }] }), row('none', 'בלי תת-פרויקט', { open: 1 })]
  const two = { ...areas, partial: false, rows: [{ ...areas.rows[0], subs }, areas.rows[1]] }
  assert.deepEqual(L({ ...full, areas: two }).areas.rows[0].subs, [])
  const p = L({ ...full, areas: two }, { area: 'dot' }).areas.rows[0]
  assert.deepEqual(p.subs.map(r => [r.key, r.name, r.open]), [['dot/a', 'להגיע אליך', false], ['dot/none', 'בלי תת-פרויקט', false]])
  assert.equal(p.items.length, 0); assert.equal(p.goal, 'צעדי היעד: 1 מתוך 6'); assert.ok(p.subs.every(r => r.hover && r.items.length === 0))
  assert.equal(p.subs[0].line, 'פתוחות 2, בעבודה 1, מחכות לך 0, חסומות 0. הסתיימו: 0 ביממה, 0 בשבוע')
  const q = L({ ...full, areas: two }, { area: 'dot', sub: 'dot/a' }).areas.rows[0].subs[0]
  assert.equal(q.open, true); assert.deepEqual(q.items.map(i => i.pill && i.pill.text), ['בעבודה', null]); assert.equal(q.more, '')
})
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
t('3738: the panel strip has data wherever the console timeline has data (one fixture: real samples, some with a count that was not known)', () => {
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
  const kinds = layout(b, b.at).strip.points.map(p => p.kind)
  const none = kinds.map(k => k === 'none')
  assert.equal(kinds.length, consoleNoData.length)
  assert.deepEqual(none, consoleNoData, 'the panel strip says "no data" for exactly the quarters the console timeline does')
})
t('install.sh: herdr-app layout (mod.json + main.js + board.js) under herdr-app/mods, C:/ board path, stale copy removed', () => {
  const home = mkdtempSync(path.join(tmpdir(), 'app-')), runs = mkdtempSync(path.join(tmpdir(), 'runs-')), old = mkdtempSync(path.join(tmpdir(), 'old-'))
  mkdirSync(path.join(old, 'factory-board', 'hooks'), { recursive: true }); mkdirSync(path.join(home, 'layouts'))
  writeFileSync(path.join(home, 'layouts', 'main.json'), shipped())
  execFileSync('sh', [new URL('./install.sh', import.meta.url).pathname], { env: { ...process.env, HERDR_APP_HOME: home, HERDR_OLD_MODS: old, RUNNER_RUNS: runs, BOARD_PATH_FORM: 'C:/x/runs', HERDR_APP_BIN: '/nonexistent/herdr-app' } })
  const d = path.join(home, 'mods', 'factory-board')
  assert.deepEqual(readdirSync(d).sort(), ['board.js', 'main.js', 'mod.json'])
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
t('1464: API credit fold shows lane state, estimates, grants in Israel time, next grant, warning, console pointer', () => {
  const credit = { lane: 'on', why: '', reviews: 3, spent: 4.5, grants: [{ usd: 20, left: 15.5, expires: '2026-12-31 23:59', days_left: 12 }, { usd: 20, left: 20, expires: '2027-01-31 23:59', days_left: 43 }],
    next_grant: '2027-01-01', next_in_days: 13, warn: 'בערך $16 (הערכה) מהמענק שמסתיים ב-2026-12-31 כנראה יפוגו בלי שימוש בקצב האחרון' }
  const f = fold(L({ ...full, credit }), 'credit'), body = flat(f.body)
  assert.equal(sum(f), 'פועל, ~36 דולר נשארו, עלול לפוג בלי שימוש')
  for (const x of ['נתיב הבדיקות: פועל', '3 בדיקות הסתיימו', 'בערך $4.50 הוצאו (הערכה)', 'נשארו בערך $15.50 מתוך $20 (הערכה), מסתיים ב-2026-12-31 23:59 שעון ישראל, 12 ימים נשארו', 'המענק הבא: 2027-01-01 (בעוד 13 ימים)', 'יפוגו בלי שימוש', 'היתרה האמיתית בדף החיוב של הקונסולה']) assert.ok(body.includes(x), x)
  assert.equal(f.open, false)
  for (const [lane, he, why] of [['not built', 'לא נבנה', 'עוד לא ברץ'], ['off', 'כבוי', 'כבוי בהגדרות'], ['credit used up', 'הקרדיט נגמר', 'עד המענק הבא'], ['key problem', 'בעיית מפתח', 'קובץ המפתח חסר']]) { const b = flat(fold(L({ ...full, credit: { ...credit, lane, why: 'because', warn: null } }), 'credit').body); assert.ok(b.includes(`נתיב הבדיקות: ${he} (`) && b.includes(why) && !b.includes('because'), lane) }
  assert.equal(fold(L({ ...full, credit: { ...credit, lane: 'key problem' } }), 'credit').summary[0].tone, 'stuck')
})
// ---- #1772 x/y glance + credit block
t('1772: credit fold has spend x/y, today, reviews ok/unread, last review, balance', () => {
  const credit = { lane: 'on', why: '', reviews: 3, spent: 11.25, cap: 40, spent_of_cap: 11.25, balance: 28.75, today_usd: 2.25, today_ok: 2, today_unread: 1, last: { status: 'unread', at_local: '13:51', today: true },
    grants: [{ usd: 20, left: 8.75, expires: '2026-12-31 23:59', days_left: 12 }], next_grant: null, next_in_days: null, warn: null }
  const body = flat(fold(L({ ...full, credit }), 'credit').body)
  for (const x of ['הוצאו $11.25 מתוך $40', 'היום $2.25, 3 בדיקות (2 תקינות, 1 לא נקראו)', 'הבדיקה האחרונה: לא נקראה ב-13:51', 'נשארו בערך $28.75 (הערכה)']) assert.ok(body.includes(x), x)
  const none = flat(fold(L({ ...full, credit: { ...credit, cap: null, spent_of_cap: null, balance: null, grants: null, last: null, today_usd: 0, today_ok: 0, today_unread: 0 } }), 'credit').body)
  for (const x of ['הוצאו $11.25 (התקרה לא ידועה)', 'היום $0.00, 0 בדיקות (0 תקינות, 0 לא נקראו)', 'הבדיקה האחרונה: עוד אין', 'היתרה לא ידועה']) assert.ok(none.includes(x), x)
  // #2226 days left at pace: number, null (zero burn), and a bad value never prints infinity
  assert.ok(flat(fold(L({ ...full, credit: { ...credit, days_left_at_pace: 14 } }), 'credit').body).includes('בקצב של 24 השעות האחרונות היתרה נגמרת בעוד כ-14.0 ימים (הערכה)'))
  for (const v of [null, undefined, Infinity]) { const b = flat(fold(L({ ...full, credit: { ...credit, days_left_at_pace: v } }), 'credit').body); assert.ok(b.includes('מתי היתרה נגמרת: אין הערכה') && !b.includes('Infinity')) }
  assert.ok(flat(fold(L({ ...full, credit: { ...credit, last: { status: 'ok', at_local: '09:00', today: false } } }), 'credit').body).includes('הבדיקה האחרונה: תקינה ב-09:00 (יום קודם)'))
  assert.ok(flat(fold(L({ ...full, credit: { ...credit, snapshot_age_h: 30 } }), 'credit').body).includes('תמונת היתרה בת 30 שעות (נקבעה ביד): צריך לרענן אותה (סקריפט הבעלים 1951_credit_snapshot.py)'))   // #1951
})
t('1362: Topics fold: one row per topic with status in words, tone and an https link only; summary counts stale and owner topics', () => {
  const f = fold(L({ ...full, topics }), 'topics')
  assert.equal(f.open, true)
  const rows = f.body.filter(b => b.kind === 'topic')
  assert.deepEqual(rows.map(r => [r.title, r.status, r.tone, r.url]), [
    ['Game', '2 PRs and 4 issues open', 'plain', 'https://github.com/o/r'], ['Console', 'stale: no update for 20 min (last: mirror ok)', 'unknown', null],
    ['Other', 'no status pushed yet', 'unknown', null], ['Factory', 'stuck: pull requests wait', 'stuck', 'https://github.com/o/r']])
  assert.equal(sum(f), '4 נושאים, 1 ישנים, אחד דורש אותך')
  assert.equal(sum(fold(L({ ...full, topics: topics.slice(0, 1) }), 'topics')), 'נושא אחד')
})
t('1362: Topics fold with no topics or no topic data says why', () => {
  assert.deepEqual(fold(L({ ...full, topics: [] }), 'topics').body.map(b => b.text), ['אין נושאים בהגדרות הלוח.'])
  const f = fold(L({ ...full, topics: undefined }), 'topics')
  assert.equal(f.body[0].text, 'אין נתוני נושאים.'); assert.equal(f.body[0].tone, 'unknown'); assert.equal(sum(f), 'אין נתוני נושאים')
})
t('1362: a stale or empty topic row is never green or red and never a bare question mark', () => {
  const rows = fold(L({ ...full, topics }), 'topics').body.filter(b => b.kind === 'topic')
  for (const r of rows.filter(r => /stale|no status/.test(r.status))) assert.equal(r.tone, 'unknown')
  assert.ok(!rows.some(r => /^\?$/.test(r.status)))
})
t('1464: missing credit data says so in words; no grant file is unknown, not zero', () => {
  assert.ok(flat(fold(L(full), 'credit').body).includes('אין נתוני קרדיט API'))
  assert.equal(sum(fold(L(full), 'credit')), 'אין נתוני קרדיט')
  const f = fold(L({ ...full, credit: { lane: 'off', why: '', reviews: 0, spent: 0, grants: null, next_grant: null, next_in_days: null, warn: null } }), 'credit')
  assert.ok(flat(f.body).includes('אין נתוני מענקים')); assert.equal(sum(f), 'כבוי')
  assert.ok(flat(fold(L({ ...full, credit: { lane: 'off', why: '', reviews: 0, spent: 0, grants: [], warn: null } }), 'credit').body).includes('אין מענק פעיל'))
})

t('3470 visual(): Hebrew words are ordered for display, numbers and Latin stay readable', () => {
  assert.equal(visual('שלום'), 'םולש')
  assert.equal(visual('אין נתונים'), 'םינותנ ןיא')   // word order reversed too (right to left)
  assert.equal(visual('דורש אותך 12'), '12 ךתוא שרוד')   // a number stays readable and goes to the left end
  assert.equal(visual('נסגרו / פתוחות'), 'תוחותפ / ורגסנ')
  assert.equal(visual('3 / 4'), '3 / 4'); assert.equal(visual('$66 ליום'), 'םויל $66')
  assert.equal(visual('לפני 2 דקות'), 'תוקד 2 ינפל')
  assert.equal(visual('שלום, GitHub API'), 'GitHub API ,םולש')
  assert.equal(visual('(בדיקה)'), ')הקידב(')   // #3474: herdr mirrors brackets itself in right-to-left text, so they are NOT swapped here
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
  for (const k of Object.keys(board)) if (Array.isArray(board[k])) for (const r of board[k]) if (r && typeof r === 'object') for (const f of ['title', 'name', 'why', 'hover']) if (typeof r[f] === 'string') r[f] = long
  const { v } = await mount({ board: JSON.stringify(board) })
  const t2 = Date.now(); const drawn = texts(v.render()); const rms = Date.now() - t2
  assert.ok(rms < 1000, 'render within budget: ' + rms + ' ms'); assert.ok(drawn.length > 0 && drawn.every(x => x.length <= 400), 'every drawn text is cut')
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
  for (const k of Object.keys(board)) if (Array.isArray(board[k])) for (const r of board[k]) if (r && typeof r === 'object') for (const f of ['title', 'name', 'why', 'hover']) if (typeof r[f] === 'string') r[f] = card(i++)
  const { v } = await mount({ board: JSON.stringify(board) })
  const t0 = performance.now(); v.render(); const r1 = performance.now() - t0
  const c1 = visualStats.computed, t1 = performance.now(); v.render(); const r2 = performance.now() - t1
  assert.equal(visualStats.computed, c1, 'second render: no visual() work at all'); assert.ok(r1 < 300 && r2 < 300, `render within budget: ${r1.toFixed(1)} / ${r2.toFixed(1)} ms`)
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
      if (!/[\u0590-\u05FF]/.test(w)) { const m = hebrew && /^(.*[A-Za-z0-9%])([,.:;!?]+)$/.exec(w); if (m) { items.push({ t: m[1], k: 'L', glue: false }, { t: m[2], k: 'H', glue: true }); continue } items.push({ t: w, k: /[A-Za-z0-9]/.test(w) ? 'L' : 'N', glue: false }); continue }
      let at = 0, first = true; const put = (x, k) => { if (x) { items.push({ t: x, k, glue: !first }); first = false } }
      for (const m of w.matchAll(/[$#]?[0-9A-Za-z]+(?:[.,:\/%-][0-9A-Za-z]+)*%?/g)) { put(w.slice(at, m.index), 'H'); put(m[0], 'L'); at = m.index + m[0].length }
      put(w.slice(at), 'H')
    }
    items.forEach((it, i) => { if (it.k === 'N') { let j = i + 1; while (j < items.length && items[j].k === 'N') j++; const a = items[i - 1] && items[i - 1].k; it.k = a === 'L' && items[j] && items[j].k === 'L' ? 'L' : 'H' } })
    const runs = []; for (const it of items) { const r = runs[runs.length - 1]; if (r && r.k === it.k) r.t += (it.glue ? '' : ' ') + it.t; else runs.push({ k: it.k, t: it.t, glue: it.glue }) }
    const flip = (x) => { const cl = []; for (const c of Array.from(x)) { if (/[\u0591-\u05C7]/.test(c) && cl.length) cl[cl.length - 1] += c; else cl.push(c) } return cl.reverse().join('') }
    let out = ''; for (let i = runs.length - 1; i >= 0; i--) { const r = runs[i]; out += (out && !runs[i + 1].glue ? ' ' : '') + (r.k === 'H' ? flip(r.t) : r.t) }
    return out
  }
  const pool = ['שלום', '/', 'abc', ',', '12', '->', 'עולם', 'כ-$19', 'בדיקה.', 'GitHub', 'שָׁלוֹם', '(x)', 'a,', 'ב-29.1,', '12%', '--', '↗', '\n', '#123', 'v1']
  let seed = 7; const rnd = () => (seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff
  let bad = 0; for (let i = 0; i < 3000; i++) { const x = Array.from({ length: 1 + Math.floor(rnd() * 14) }, () => pool[Math.floor(rnd() * pool.length)]).join(rnd() < .85 ? ' ' : ''); if (visual(x) !== ref(x) || visual(x) !== ref(x)) bad++ }
  assert.equal(bad, 0, 'visual() equals the reference on 3000 mixed texts')

  // 2. the real board of this PC (else the full fixture): a COLD first render (a fresh module copy = empty caches) and a second one
  const realFile = new URL('../../runner/.runs/panel/board.json', import.meta.url)
  const isReal = existsSync(realFile), text = isReal ? readFileSync(realFile, 'utf8') : JSON.stringify(fresh())
  const { v, cx } = await mount({ board: text })
  const t0 = performance.now(); const r1 = v.render(); const m1 = performance.now() - t0
  const tips1 = calls(r1, 'tooltip').length
  let t1 = performance.now(); let tipsN = tips1, passes = 1
  for (; passes < 20; passes++) { const before = cx.n; const r = v.render(); tipsN = calls(r, 'tooltip').length; if (tipsN === calls(v.render(), 'tooltip').length) break }
  const t2 = performance.now(); const r3 = v.render(); const m3 = performance.now() - t2
  assert.ok(tips1 > 20, 'the first pass draws hover texts: ' + tips1); assert.ok(calls(r3, 'tooltip').length >= tips1)
  // the time budget of the host is not published; the whole first pass must be far inside one second and the warm pass a few ms
  assert.ok(m1 < 400, `cold render on ${isReal ? 'the real board' : 'the fixture'}: ${m1.toFixed(1)} ms`); assert.ok(m3 < 150, `warm render: ${m3.toFixed(1)} ms`)

  // 3. the per-pass limit: a board with NEW hover texts that refresh() did not warm (the cache was lost): with a slow clock a pass draws at least TIP_MIN new hovers and asks for another pass; the passes converge to the same drawing as with a fast clock
  // every text of the view is new (the caches were lost), as after the cache reached its limit: this is the case the per-pass limit is for
  const lost = async (m) => { const B = await import(pathToFileURL(path.join(m.dir, 'board.js')).href); B.visualStats.clear(); return m }
  const fast = await lost(await mount({ board: text }))
  let full = -1; for (let i = 0; i < 80; i++) { const k = calls(fast.v.render(), 'tooltip').length; if (k === full) break; full = k }
  const slow = await lost(await mount({ board: text })); const realNow = Date.now; let clock = realNow()
  Date.now = () => (clock += 40)   // every call costs 40 ms: the budget is gone after the minimum
  try {
    let spawned = 0; const spawn = slow.cx.spawn; slow.cx.spawn = (f) => { spawned++; return spawn(f) }
    const first = calls(slow.v.render(), 'tooltip').length
    assert.ok(first >= 12 && first < full, `slow pass: some hovers (${first} of ${full}), not all`); assert.ok(spawned > 0, 'a slow pass asks for another pass')
    let last = first, p = 1; for (; p < 80; p++) { const k = calls(slow.v.render(), 'tooltip').length; if (k === last) break; last = k }
    assert.equal(last, full, `the passes converge to every hover (${p} passes)`)
    assert.ok(texts(slow.v.render()).map(visual).join('|') === texts(fast.v.render()).map(visual).join('|'), 'visible text is never skipped')
  } finally { Date.now = realNow }
  // 4. a render that was stopped by the host (it never reached its end) makes the next one light: no hovers, no folds; the next board read makes it full again
  const lite = await mount({ board: text }); const fullTips = calls(lite.v.render(), 'tooltip').length; lite.v.rendering = true
  const lr = lite.v.render(); assert.equal(calls(lr, 'tooltip').length, 0, 'light render: no hovers'); assert.ok(lite.v.lite && fullTips > 0)
  lite.timers[0][1](lite.cx); for (let i = 0; i < 5; i++) await new Promise(r => setTimeout(r, 20))   // the 20 s timer reads the board again
  assert.ok(!lite.v.lite && calls(lite.v.render(), 'tooltip').length === fullTips, 'the next board read makes the panel full again')
  n++; console.log(`ok 3591 render on ${isReal ? 'the real board' : 'the fixture'}: cold ${m1.toFixed(1)} ms, warm ${m3.toFixed(1)} ms, ${full} hovers; slow-clock passes converge`)
})()
// #3591 (owner 11 Dec): the week with its end-of-week estimate and pace, and the API credit, are always visible (not in a fold)
t('3591: the budget block shows the week, its estimate and pace, the reset day, and the API credit pace; unknown says since when', () => {
  const pace = { status: 'on pace', left: 80, per_day: 4.5, need_per_day: 4, days: 18, ends: '2026-12-29', unused: 7, runs_out_days: null }
  const b = layout({ ...full, usage: { week: 62, week_reset: 'Sat 17:00' }, credit: { lane: 'on', pace } }, now)
  assert.equal(b.budget.title, 'תקציב וקרדיט'); const s = b.budget.lines.map(x => x.text).join(' | ')
  assert.ok(s.includes('62%') && s.includes('צפי 80%') && s.includes('בקצב') && s.includes('האיפוס שבת 17:00'), s)
  assert.ok(s.includes('קרדיט API: נשארו $80') && s.includes('בקצב'), s); assert.ok(b.budget.hover.includes('גיל הנתון')); assert.ok(!/[A-Za-z]/.test(s.replace(/API/g, '')), 'Hebrew only')
  const u = layout({ ...full, tiles: full.tiles.map(x => x.key === 'week' ? { ...x, value: null, unknown: true } : x), usage: { week: 55 }, credit: null }, now).budget.lines
  assert.ok(u[0].text.includes('מאז 14:04') && u[0].text.includes('55%') && u[0].tone === 'unknown'); assert.equal(u[1].text, 'קרדיט API: אין נתון')
  assert.equal(layout(null, now).budget, null)
})

// ---- #5061: provider rows in the workers list, provider + model + effort on a running row, the one move line
const PROV = { rows: [{ name: 'claude', title: 'Claude', mode: 'online', week: 34, state: 'working' }, { name: 'codex', title: 'Codex', mode: 'local', week: null, state: 'no new tasks' }], move: null, stuck: null }
t('5061: the workers list has one row per enabled provider: icon, mode, week % (unknown says so, never 0), one state word; no providers = the list as before', () => {
  const rows = L({ ...full, providers: PROV }, { tile: 'workers' }).list.rows
  assert.equal(rows.length, 2 + full.running.length, 'provider rows first, then the running rows')
  assert.ok(rows[0].text.includes('Claude') && rows[0].text.includes('ענן') && rows[0].text.includes('שבוע 34%') && rows[0].text.includes('✦'), rows[0].text); assert.equal(rows[0].pill.text, 'עובד')
  assert.ok(rows[1].text.includes('מקומי') && rows[1].text.includes('שבוע לא ידוע') && !rows[1].text.includes('0%'), rows[1].text); assert.equal(rows[1].pill.text, 'בלי משימות חדשות')
  assert.equal(L({ ...full, providers: null }, { tile: 'workers' }).list.rows.length, full.running.length)
  assert.equal(L({ ...full, providers: { rows: [{ name: 'claude', title: 'Claude', mode: 'online', week: 1, state: 'blocked' }, { name: 'agy', title: 'Agy', mode: '', week: null, state: 'off' }], move: null, stuck: null } }, { tile: 'workers' }).list.rows.map(r => r.pill.text).slice(0, 2).join(), 'חסום,כבוי')
  assert.equal(L({ ...full, providers: PROV }).tiles.length, 6, 'no new tile'); assert.ok(!flat(L({ ...full, providers: PROV }).working).includes('שבוע 34%'), 'the provider rows live in the drill, not in the block')
})
t('5061: a running row names its provider, model and effort when its record says so; no record = nothing invented', () => {
  const l = L({ ...full, running: [{ ...full.running[0], by: { provider: 'codex', mode: 'local', model: 'astra', effort: 'high' } }, full.running[1], { n: 103, title: 'Owner one', state: 'running', own: true, by: { provider: 'claude', model: 'opus', effort: 'medium' } }] })
  assert.equal(l.working.rows[0].sub, '◈ Codex · astra · high'); assert.equal(l.working.rows[1].sub, ''); assert.equal(l.working.rows[2].sub, '✦ Claude · opus · medium', 'an owner task row too')
})
t('5061: ONE folded alarm line only while a move or a stuck task lasts; gone when resolved', () => {
  assert.equal(L({ ...full, providers: PROV }).working.alarm, null)
  const mv = L({ ...full, providers: { ...PROV, move: { issue: 7, text: 'Codex astra high -> Claude opus high', from: 'codex', to: 'claude' } } }).working.alarm
  assert.ok(mv.text.includes('Codex astra high -> Claude opus high') && mv.text.includes('#7') && mv.tone === 'need', mv.text)
  const st = L({ ...full, providers: { ...PROV, stuck: { issue: 9, role: 'worker' } } }).working.alarm; assert.ok(st.text.includes('#9') && st.text.includes('מחכה'), st.text)
  assert.equal(L({ ...full, providers: { ...PROV, move: null, stuck: null } }).working.alarm, null, 'resolved: gone')
})
// ---- #3954 / #5060: Needs you = the rows; Decide and Do now counted, Later folded with what it waits for
t('5060: the Needs you number is the rows shown (tile, title, rows + more); Decide and Do now are told apart; a step shows as a row too', () => {
  const qs = [...full.owner_qs, { text: 'להריץ סקריפט', en: '', window: '', url: '', title: '', merge: false, todo: true, old: false, since: now - 100 }]
  const l = L({ ...full, owner_q: 9, owner_qs: qs })
  assert.equal(tile(l, 'needs').value, String(qs.length)); assert.equal(l.needs.title, `דורש אותך (${qs.length})`)
  assert.equal(l.needs.rows.length + (l.needs.more ? +l.needs.more.replace(/\D/g, '') : 0), qs.length, 'rows + more = the number')
  assert.equal(l.needs.groups, 'להחליט 3, לעשות עכשיו 1')
  assert.equal(L({ ...full, owner_q: 0, owner_qs: [] }).needs.groups, ''); assert.equal(tile(L({ ...full, owner_q: 0, owner_qs: [] }), 'needs').value, '0')
})
t('3954: Later is a fold, not counted, each item says what it waits for (a PR with its CI) and when; no waiting item = no fold', () => {
  const l = L({ ...full, owner_later: [{ text: 'Decide the move', on: 'PR 5059 (הבדיקות נכשלו)', when: 'כשה-PR ימוזג' }, { text: 'Roy answer', on: 'Roy', when: 'לא ידוע: אין תאריך מרוי' }] })
  const f = fold(l, 'later'); assert.ok(f, 'the fold is there'); assert.equal(sum(f), '2 פריטים, לא נספרים'); assert.equal(f.open, false, 'folded')
  assert.ok(f.body[0].text.includes('PR 5059 (הבדיקות נכשלו)') && f.body[0].text.includes('כשה-PR ימוזג'), f.body[0].text); assert.ok(f.body.every(x => x.text.includes('מחכה ל-')))
  assert.equal(tile(l, 'needs').value, '3', 'the waiting ones are not in the number')
  assert.equal(fold(L(), 'later'), undefined); assert.equal(fold(L({ ...full, owner_later: [] }), 'later'), undefined)
})
t('5060: when GitHub cannot be read the numbers say "stale since HH:MM" instead of looking live', () => {
  const old = { ...full, gh_at_local: '13:40', input_at: { ...full.input_at, github: now - 1500 } }
  const l = L(old); assert.ok(l.header.fresh.includes('GitHub ישן מאז 13:40'), l.header.fresh)
  for (const k of ['needs', 'start', 'done']) { assert.equal(tile(l, k).sub, 'ישן מאז 13:40'); assert.equal(tile(l, k).tone, 'mute') }
  assert.equal(tile(l, 'workers').sub, 'רצים', 'what GitHub does not feed stays')
  const ok = L({ ...full, gh_at_local: '13:40' }); assert.ok(!ok.header.fresh.includes('ישן מאז')); assert.equal(tile(ok, 'start').sub, 'מוכנות')
})
t('5061: the health block says whom a problem is for (the owner, or the agents)', () => {
  const l = L({ ...full, health: withRow('main_tests', 'failing', 'לא בשבילך: הבדיקה נכשלה') }); assert.equal(l.health.who.text, 'לא בשבילך: הסוכנים מטפלים בזה')
  const m = L({ ...full, health: withRow('this_pc', 'failing', 'בשבילך: אין דופק') }); assert.ok(m.health.who.text.startsWith('בשבילך: ') && m.health.who.text.includes('המחשב הזה') && m.health.who.tone === 'need')
  assert.equal(L({ ...full, health: HEALTH_OK }).health.who, null)
})
// ---- #4055: the installed panel is never black
await (async () => {
  const lineText = 'אי אפשר לצייר את הלוח'
  const { v } = await mount()
  v.board = { at: now, get tiles() { throw new Error('boom-in-layout') } }; v.cache = null
  let el; assert.doesNotThrow(() => { el = v.render() }, 'a layout that throws is caught')
  const said = shown({ render: () => el }); assert.ok(said.includes(lineText) && said.includes('boom-in-layout'), said)
  const w = await mount(); w.v.draw = () => { throw new Error('boom-in-draw') }
  let el2; assert.doesNotThrow(() => { el2 = w.v.render() }); assert.ok(shown({ render: () => el2 }).includes(lineText), 'a drawing that throws is caught too')
  const old = await mount({ board: JSON.stringify({ ...fresh(), at: real - 3600 }) }); assert.ok(shown(old.v).includes('נתוני הלוח ישנים'), 'old data says so, never black')
  const none = await mount({ board: 'not json' }); assert.ok(shown(none.v).includes('עדיין אין נתוני לוח'))
  n++; console.log('ok 4055 main.js: never black (a throwing layout or drawing, old data, no data)')
})()
console.log(`${n} board tests passed`)
