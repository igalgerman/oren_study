// node test_board.mjs : synthetic fixtures, no network (#1119)
import { layout, STALE_S, visual } from './board.js'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, writeFileSync, readFileSync, readdirSync, existsSync, mkdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { pathToFileURL } from 'node:url'
import path from 'node:path'
import assert from 'node:assert/strict'

const now = 1_800_000_000
// all names and numbers are made up (#1233: the design source is private)
const hrow = (key, label, state, text) => ({ key, label, state, text, since: now - 300, since_local: '14:00' })   // #3401
const HEALTH_OK = [hrow('main_tests', 'בדיקות הענף הראשי', 'ok', 'הבדיקות עוברות'), hrow('deploy', 'הפריסה האחרונה', 'ok', 'הפריסה הצליחה'), hrow('this_pc', 'המחשב הזה', 'ok', 'המחשב פעיל'),
  hrow('game_site', 'אתר המשחק', 'ok', 'האתר תואם'), hrow('usage', 'קריאת השימוש', 'ok', 'השימוש מתעדכן'), hrow('no_worker', 'עובד כשיש עבודה', 'ok', 'יש עובדים')]
const withRow = (key, state, text) => HEALTH_OK.map(r => r.key === key ? { ...r, state, text } : r)
const full = {
  at: now - 5, at_local: '14:05', repo_url: 'https://github.com/o/r', moving: 'ok', merged: { last_age_s: 120, last24: 12, prev24: 9 }, lanes: { issues: [101, 102] },
  running: [{ n: 101, title: 'Calm the board', url: 'https://github.com/o/r/issues/101', state: 'running', pr: null },
    { n: 102, title: 'A very long title for the second running task that must be cut short', url: 'https://github.com/o/r/issues/102', state: 'ci', pr: { n: 55, url: 'https://github.com/o/r/pull/55' } }],
  prs: [{ url: 'https://github.com/o/r/pull/7', n: 7, why: 'review', title: 'Make the board calm' }, { url: 'https://github.com/o/r/pull/8', n: 8, why: 'review', title: 'Second' }, { url: 'https://github.com/o/r/pull/9', n: 9, why: 'ci', title: 'Third' }, { url: 'https://github.com/o/r/pull/10', n: 10, why: 'merging', title: 'Fourth' }, { url: 'https://github.com/o/r/pull/11', n: 11, why: 'owner', title: 'Fifth' }, { url: 'https://github.com/o/r/pull/12', n: 12, why: 'draft', title: 'Sixth' }, { url: 'https://github.com/o/r/pull/13', n: 13, why: 'blocked', title: 'Seventh' }, { url: 'https://github.com/o/r/pull/14', n: 14, why: 'conflict', title: 'Eighth' }, { url: 'https://github.com/o/r/pull/15', n: 15, why: 'ci-red', title: 'Ninth' }],
  queue: { ready: 40, next: [{ url: 'https://github.com/o/r/issues/21', n: 21, title: 'First ready', p: 'P1' }, { url: 'https://github.com/o/r/issues/22', n: 22, title: 'Second ready', p: 'P2' }, { url: 'https://github.com/o/r/issues/23', n: 23, title: 'Third ready', p: null }, { url: 'https://github.com/o/r/issues/24', n: 24, title: 'Fourth ready', p: 'P3' }], open: 55 },
  owner_q: 1, owner_qs: [{ text: 'Which colour for the toy?', window: '#31', url: 'https://github.com/x/y/issues/1#c1' }],
  agent_alarms: { count: 1, items: [{ name: 'USAGE-UNDERUSE', since: now - 3600, since_local: '09:30', who: 'orchestrator', quiet: false }] }, health: withRow('deploy', 'failing', 'הפריסה נכשלה'), gh_pct: 80, main_ci: 'pass',
  usage: { five_h: 12, week: 34, five_h_reset: '16:05', week_reset: 'Mon 09:30' },
  projects: [{ name: 'proj-a', kind: 'infra', issues: 812, prs: 3 }, { name: 'proj-b', kind: 'game', issues: null, prs: 2 }],
  today: { merged: [9, 7], started: [4, 4], blocked: [0, 2], tests_failed: [1, 3] } }
const topics = [
  { id: 'game', title: 'Game', status: '2 PRs and 4 issues open', tone: 'plain', url: 'https://github.com/o/r', stale: false, age_min: null, needs_owner: false },
  { id: 'console', title: 'Console', status: 'stale: no update for 20 min (last: mirror ok)', tone: 'unknown', url: '', stale: true, age_min: 20, needs_owner: false },
  { id: 'other', title: 'Other', status: 'no status pushed yet', tone: 'unknown', url: 'http://not-https.test', stale: false, age_min: null, needs_owner: false },
  { id: 'factory', title: 'Factory', status: 'stuck: pull requests wait', tone: 'stuck', url: 'https://github.com/o/r', stale: false, age_min: null, needs_owner: true }]
const agentsLive = [{ pane_name: 'desk-1', status: 'idle' }, { tab_name: 'tab-x', status: 'working' }, { title: 'review-9', status: 'blocked' }, { pane_name: 'old', status: 'done' }, { pane_name: 'odd', status: 'weird' }]
const L = (b = full, ag = agentsLive, ui) => layout(b, now, ag, ui)
{ // #2654: owner workers are their own rows next to the lanes, and the usage sums are a line in the Usage fold
  const ob = { ...full, owner_workers: { rows: [{ name: 'owner-task-9001', issue: 9001, state: 'running', pr: null }, { name: 'owner-task-9002', issue: 9002, state: 'merged' }], warn: '', usage_line: 'owner workers: 1 started, 0.5 h, 0.8 % of the week (today)' } }
  const v = L(ob), txt = JSON.stringify(v)
  assert.ok(txt.includes('owner-task-9001 #9001') && !txt.includes('owner-task-9002') && txt.includes('Calm the board'), 'lane rows and the owner worker row are both there')
  assert.ok(txt.includes('0.8 % of the week (today)'), 'usage sums are shown')
}
{ // #3504: an owner worker that finished (PR merged, owner step left) or reported is never drawn as 'running'
  const rowsOf = st => JSON.stringify(L({ ...full, owner_workers: { rows: [{ name: 'owner-task-9003', issue: 9003, state: st, pr: null }], warn: '', usage_line: '' } }))
  const wo = rowsOf('waiting-owner'), rp = rowsOf('reported')
  const pillOf = j => (j.match(/owner-task-9003 #9003","pill":(\{[^}]*\})/) || [])[1]
  assert.ok(pillOf(wo) && pillOf(wo).includes('waiting for you') && !pillOf(wo).includes('"running"'), 'waiting-owner: ' + pillOf(wo))
  assert.ok(pillOf(rp) && pillOf(rp).includes('done') && !pillOf(rp).includes('"running"'), 'reported: ' + pillOf(rp))
  assert.ok(pillOf(rowsOf('running')).includes('"running"'), 'a running owner worker still says running')
}
const fold = (l, id) => l.folds.find(f => f.id === id)
const sum = f => f.summary.map(x => x.text).join('')
const flat = x => JSON.stringify(x)
const runs = l => l.projects.flatMap(p => p.rows)   // #2867: running tasks sit under their project card
const tile = (l, k) => l.tiles.find(x => x.key === k)
const shipped = () => JSON.stringify({ id: 'root', type: 'column', children: [
  { id: 'work-body', type: 'row', children: [{ id: 'sidebar', type: 'block', size: { px: 268 }, content: { mod: 'agents' } }, { id: 'main', type: 'block', content: { mod: 'terminals' } }] }] }, null, 2)
let n = 0; const t = (name, fn) => { fn(); n++; console.log('ok', name) }

// ---- #2645: one lane count, express named, every red line with a reason and an action
const three = { ...full, owner_q: 0, owner_qs: [], agent_alarms: { count: 0, items: [] }, health: HEALTH_OK, lanes: { issues: [2619, 2626, 2642] },
  running: [2619, 2626, 2642].map(n => ({ n, title: 't' + n, url: 'https://github.com/o/r/issues/' + n, state: 'running', pr: null })),
  plan: { allowed: 2, busy: 3, express: 1, warn: false, stop: false, reason: '2 lanes | rule: x', projected: 40 } }
t('2645: 3 working lanes show 3 in the header, in Running now and in Agents; express is named', () => {
  const l = L(three, [])
  assert.equal(tile(l, 'lanes').value, '3/2'); assert.equal(tile(l, 'lanes').sub, '+1 מהירים')
  assert.equal(runs(l).length, 3)
  assert.equal(sum(fold(l, 'agents')), '3 רצים, 3 בסך הכול')
  assert.ok(flat(fold(l, 'usage')).includes('3 working of 2 allowed + 1 express'))
})
t('2645: a lane parked on CI shows as waiting, not running', () => {
  const l = L({ ...three, running: [{ ...three.running[0], state: 'ci', pr: { n: 9, url: 'https://github.com/o/r/pull/9' } }, ...three.running.slice(1)] }, [])
  assert.deepEqual([runs(l)[0].pill.text, runs(l)[0].pill.tone], ['waiting for CI', 'quiet'])
  assert.equal(sum(fold(l, 'agents')), '2 רצים, 3 בסך הכול')
})
t('3401: a red main CI is a failing health row; the headline counts only owner questions; agent alarms are one folded line that counts nowhere', () => {
  const l = L({ ...three, health: withRow('main_tests', 'failing', 'הבדיקה preview נכשלה בענף הראשי'), agent_alarms: { count: 2, items: [{ name: 'A', since: now - 60, since_local: '14:04', who: 'orchestrator', quiet: false }, { name: 'B', since: now - 9000, since_local: '11:35', who: 'inspector', quiet: true }] } }, [])
  assert.deepEqual([tile(l, 'health').value, tile(l, 'health').tone], ['1', 'stuck'])
  assert.equal(tile(l, 'needs').value, '0'); assert.equal(l.headline.text, 'שום דבר לא מחכה לך'); assert.ok(l.headline.note.startsWith('התראות סוכנים: 2 (1 שקטות)'), l.headline.note)
  const h = flat(fold(l, 'health').body); assert.ok(h.includes('בדיקות הענף הראשי: לא תקין') && h.includes('הבדיקה preview נכשלה') && h.includes('מאז 14:00'), h)
})
t('2645: every PC agent row and every waiting project row has a plain meaning', () => {
  const l = L(three, agentsLive)
  for (const r of fold(l, 'agents').body.filter(x => x.kind === 'agent' && x.where === 'this PC')) assert.ok(r.title.length > 10, r.name)
  assert.ok(fold(l, 'agents').body.find(r => r.name === 'desk-1').title.includes('idle'))
  assert.ok(l.projects.every(p => p.pill.text !== 'waiting' || p.tip))
})
t('2645: a waiting project row says what waiting means', () => {
  assert.ok(L({ ...full, owner_q: 0, owner_qs: [], lanes: { issues: [] } }, []).projects[1].tip.includes('no agent'))
})

// ---- #1413 board information
const gameFull = { ...full, running: [{ ...full.running[0], project: 'proj-b' }, { ...full.running[1], project: 'proj-a' }],
  plan: { allowed: 2, busy: 2, stop: false, reason: '2 lanes | rule: behind pace | week 29%', projected: 66 },
  usage: { ...full.usage, read_at_local: '13:51', read_age_min: 74 },
  agent_alarms: { count: 2, items: [{ name: 'USAGE-OVERUSE', since: now - 3000, since_local: '14:41', who: 'orchestrator', quiet: false }, { name: 'USAGE-IDLE', since: now - 9000, since_local: '12:00', who: 'inspector', quiet: true }] },
  history: [{ at: now - 1200, at_local: '13:45', running: 1, allowed: 1, can_start: 2, blocked: 0, merges: 4, problem: 0, unknown: 0 }, { at: now - 600, at_local: '13:55', running: 2, allowed: 2, can_start: 1, blocked: 1, merges: 5, problem: 1, unknown: 0 }, { at: now, at_local: '14:05', running: null, allowed: null, can_start: null, blocked: null, merges: null, problem: null, unknown: 1 }] }
t('1413: game agents are counted under the game project; a second project is its own row; PC agents tied to no issue count on the default row', () => {
  const p = L(gameFull, [{ pane_name: 'desk-1', status: 'idle' }]).projects
  const row = n => p.find(x => x.name === n), meta = r => r.meta.map(m => m.text).join(' | ')
  assert.ok(!meta(row('proj-b')).includes('agent'), '#1782: the card has no agent count, Running now and the Agents fold show it once')
  assert.equal(row('proj-b').pill.text, 'running'); assert.equal(row('proj-a').pill.text, 'needs you')
  const three = L({ ...gameFull, projects: [...full.projects, { name: 'proj-c', kind: 'tool', issues: 0, prs: 0 }] }, []).projects
  assert.equal(three.length, 3)
})
t('1413: stuck pill names the PRs waiting', () => {
  const p = L({ ...gameFull, moving: 'red', owner_q: 0, owner_qs: [] }, []).projects[0]
  assert.equal(p.pill.text, 'stuck'); assert.ok(p.tip.includes('#7') && p.tip.includes('#8') && p.tip.includes('ready to merge'), p.tip)
})
t('3401: agent alarms are ONE folded line in the Agents fold: a count and a list of name, since, who handles it; quiet ones marked; no per-alarm rows', () => {
  const b = fold(L(gameFull), 'agents').body, line = b[0]
  assert.equal(line.kind, 'line'); assert.equal(line.text, 'התראות סוכנים: 2 (1 שקטות): USAGE-OVERUSE מאז 14:41 (orchestrator), USAGE-IDLE מאז 12:00 (inspector) שקטה')
  assert.ok(!b.some(x => x.kind === 'alarm') && !flat(fold(L(gameFull), 'needs') || {}).includes('USAGE-'), 'not in Needs you')
  assert.ok(flat(L(full)).includes('USAGE-UNDERUSE מאז 09:30 (orchestrator)')); assert.equal(fold(L({ ...full, agent_alarms: { count: 0, items: [] } }), 'agents').body[0].text, 'התראות סוכנים: אין')
  assert.ok(!fold(L({ ...full, agent_alarms: null }), 'agents').body.some(x => /התראות סוכנים/.test(x.text || '')), 'unknown: no line, no guess')
})
t('1413/1802: lanes tile is busy/allowed; the governor reason is in the Usage fold; unknown plan says n/a', () => {
  assert.deepEqual([tile(L(gameFull), 'lanes').value, tile(L(gameFull), 'lanes').label], ['2/2', 'מסלולים'])
  assert.ok(flat(fold(L(gameFull), 'usage').body).includes('Lanes: 2 working of 2 allowed. Why: behind pace. Week projected at 66%.'))
  assert.ok(flat(fold(L({ ...gameFull, plan: { allowed: 1, busy: 0, stop: true, reason: '', projected: null } }), 'usage').body).includes('stopped new work'))
  assert.deepEqual([tile(L(full), 'lanes').value, tile(L(full), 'lanes').tone], ['אין', 'unknown'])
})
t('1413: the board says when numbers were read and that they are old', () => {
  assert.ok(L(gameFull).footer.text.includes('לפני 0 דקות'))
  assert.ok(flat(fold(L(gameFull), 'usage').body).includes('not changed since 13:51 (74 min)'))
  assert.ok(flat(fold(L({ ...gameFull, usage: { ...gameFull.usage, read_age_min: 3 } }), 'usage').body).includes('Numbers last changed at 13:51, 3 min ago'))
  assert.ok(flat(fold(L({ ...gameFull, usage: { ...gameFull.usage, read_age_min: null } }), 'usage').body).includes('not known'))
  const old = layout({ ...gameFull, at: now - 1000 }, now, [], null); assert.equal(old.view, 'stale'); assert.ok(old.footer.text.includes('דקות'))
})
t('1413: history is closed by default, shows the newest point, and moves back and forward by index', () => {
  const h = ui => fold(L(gameFull, [], ui), 'history')
  assert.equal(h().open, false); assert.equal(sum(h()), '3 נקודות')
  const nav = x => x.body.find(b => b.kind === 'nav')
  assert.deepEqual([nav(h()).text, nav(h()).back, nav(h()).fwd], ['14:05 (latest)', true, false])
  assert.deepEqual([nav(h({ hist: 1 })).text, nav(h({ hist: 1 })).back, nav(h({ hist: 1 })).fwd], ['13:55 (1 back)', true, true])
  assert.deepEqual([nav(h({ hist: 9 })).text, nav(h({ hist: 9 })).back], ['13:45 (2 back)', false], 'capped at the oldest point')
  assert.ok(flat(h({ hist: 2 }).body).includes('Most workers: 1') && flat(h({ hist: 2 }).body).includes('Merged: 4')); assert.ok(flat(h({ hist: 1 }).body).includes('A problem was open'))
  assert.ok(flat(h().body).includes('Most workers: no data') && flat(h().body).includes('Blocked: no data'), '#3402: a bucket with no sample says no data'); assert.equal(nav(h({ hist: -4 })).text, '14:05 (latest)')
  assert.ok(flat(fold(L({ ...gameFull, history: [] }), 'history').body).includes('No history yet'))
  assert.ok(flat(fold(L({ ...gameFull, history: undefined }), 'history').body).includes('No history data'))
})

t('fresh board: header, headline with Answer, health line, project rows, five folds in design order, footer', () => {
  const l = L()
  assert.equal(l.view, 'fresh'); assert.equal(l.header.title, 'המפעל')
  assert.deepEqual(l.tiles.map(x => x.key), ['needs', 'week', 'lanes', 'prs', 'issues', 'credit', 'health'], 'seven tiles'); assert.equal(tile(l, 'needs').url, 'https://github.com/x/y/issues/1#c1')
  assert.deepEqual(l.folds.map(f => f.title), ['דורש אותך', 'בריאות', 'סוכנים', 'נושאים', 'עבודה', 'שימוש', 'היום', 'קרדיט API', 'היסטוריה'])
  assert.deepEqual(l.folds.map(f => f.open), [false, true, true, true, false, false, false, false, false], 'Health, Agents and Topics open by default; History closed')
  assert.equal(l.projects.length, 2); assert.equal(l.footer.text, 'נתונים מ-14:05, לפני 0 דקות, קבצים מקומיים'); assert.equal(l.footer.tone, 'mute')
  assert.deepEqual(l.sections.map(s => [s.id, s.shown]), [['needs', true], ['health', true], ['agents', true], ['topics', true], ['work', true], ['usage', true], ['today', true], ['credit', true], ['history', true]])
})
t('needs-you question is one short English line: no raw message, link, hash line or reversed Hebrew', () => {
  const raw = 'QUESTION: Which colour for the toy? שאלה בעברית\nhttps://github.com/x/y/issues/1#c1\nMerge OK code: 1a2b3c4d5e6f7a8b9c0d\nsecond paragraph'
  const q = b => fold(L({ ...full, owner_qs: b }), 'needs').body.filter(x => x.kind === 'question')
  const tf = x => ({ text: x.text, from: x.from })
  assert.deepEqual(tf(q([{ text: 'שאלה בעברית?', en: raw, window: '#31', url: 'https://x' }])[0]), { text: 'Which colour for the toy?', from: 'from #31' }, 'the English original wins')
  assert.equal(q([{ text: 'Which colour for the toy?', window: '#31', url: '' }])[0].text, 'Which colour for the toy?', 'an old English text with no en')
  assert.equal(q([{ text: 'שלום עולם\nSecond line in English', window: '', url: '' }])[0].text, 'Second line in English')
  // #1233 review: a Hebrew question with no English original never shows Latin fragments of the Hebrew, but a fixed line from the window
  for (const text of ['האם למזג את PR #1351 עכשיו?', 'לאפשר ל-lane/1233 גישה ל-api.cloudflare.com?', 'שאלה עם `Answer` בתוכה?'])
    assert.deepEqual(tf(q([{ text, en: '', window: '#1351', url: '' }])[0]), { text: 'A question from #1351', from: '' }, text)
  assert.equal(q([{ text: 'שלום עולם', window: '', url: '' }])[0].text, 'A question waits')
  assert.equal(q([{ text: 'x', en: 'Which toy now '.repeat(20), window: '', url: '' }])[0].text.length, 80)
  assert.ok(!q([{ text: 'שאלה', en: raw, window: '#31', url: 'https://x' }]).map(x => x.text + x.from).join().match(/https:|1a2b3c|[֐-׿]/), 'the link is a field of its own, never in the text')
})
t('needs-you questions end to end from owner_q.body: the English original reaches the board (#1233 review)', () => {
  const runs = mkdtempSync(path.join(tmpdir(), 'runs-test-')), here = new URL('.', import.meta.url).pathname
  const py = [
    'import os, sys', 'from pathlib import Path',
    `RUNS = ${JSON.stringify(runs)}; os.environ['RUNNER_RUNS'] = RUNS; os.environ['OREN_TEST'] = '1'; sys.argv.append('--dry-run')`,
    `sys.path.insert(0, ${JSON.stringify(path.join(here, '..', '..', 'runner'))}); sys.path.insert(0, ${JSON.stringify(here)})`,
    'import owner_q as OQ, modcache, board',
    "c = lambda i, b: {'body': b, 'author': {'login': OQ.trust.BOTS[0]}, 'url': f'https://github.com/x/y/issues/205#c{i}'}",
    "cs = [c(1, OQ.body('a' * 12, 'remote-1233', 'QUESTION: Allow lane/1233 to reach api.cloudflare.com?', he='לאפשר ל-lane/1233 גישה ל-api.cloudflare.com?')),",
    "      c(2, OQ.body('b' * 12, 'issue-31', 'QUESTION: Which colour for the toy?', he=OQ.FALLBACK_HE)),",
    "      c(3, OQ.body('c' * 12, '#1351', 'אישור מיזוג: PR #1351 - Calm board. 1) כן 2) אחר כך\\nhttps://github.com/x/y/pull/1351\\nmerge-ok PR #1351 head 0123456789abcdef'))]",
    "for k, w, qu, he in [('a' * 12, 'remote-1233', 'QUESTION: Allow lane/1233 to reach api.cloudflare.com?', 'לאפשר ל-lane/1233 גישה ל-api.cloudflare.com?'), ('b' * 12, 'issue-31', 'QUESTION: Which colour for the toy?', OQ.FALLBACK_HE), ('c' * 12, '#1351', 'אישור מיזוג: PR #1351 - Calm board. 1) כן 2) אחר כך', None)]: OQ._store_text(k, qu, '', he, w)",
    "tx = OQ._state().get('texts', {})   # #877: the text is in the private local store, not in the #205 comment (as open_list merges it)",
    "qs = [{**q, **({'text': tx[q['key']]['text'], 'en': tx[q['key']].get('en', '')} if q['key'] in tx else {})} for q in OQ.open_questions(cs)]; assert len(qs) == 3, qs",
    `modcache.write(Path(RUNS) / 'inspector_mod.json', ${now}, len(qs), [], qs=qs)`,
    `board.write(RUNS, Path(RUNS) / 'board.json', ${now})`].join('\n')
  execFileSync('python3', ['-c', py], { env: { ...process.env, PYTHONHASHSEED: '0' } })
  const b = JSON.parse(readFileSync(path.join(runs, 'board.json'), 'utf8'))
  assert.equal(b.owner_qs[0].en, 'Allow lane/1233 to reach api.cloudflare.com?'); assert.match(b.owner_qs[0].text, /[֐-׿]/, 'text is the Hebrew question')
  const rows = fold(layout(b, now, [], undefined), 'needs').body.filter(x => x.kind === 'question').map(x => ({ text: x.text, from: x.from }))
  assert.deepEqual(rows, [{ text: 'Allow lane/1233 to reach api.cloudflare.com?', from: 'from #1233' }, { text: 'Which colour for the toy?', from: 'from #31' },
    { text: 'Merge OK for name not cached (#1351)', from: '' }])   // #1233 owner round: a merge-OK question says what it is (the title joins it when the cache has the issue)
})
t('agent names: a real name beats the bare tab number; only a number reads "agent N"', () => {
  const names = ag => fold(L(full, ag), 'agents').body.filter(x => x.kind === 'agent' && x.where === 'this PC').map(x => x.name)
  assert.deepEqual(names([{ tab_name: '1', title: 'worker-fix', status: 'idle' }, { pane_name: '2', tab_name: 'review-9', status: 'idle' }, { tab_name: '3', status: 'idle' }, { pane_name: 'desk-1', tab_name: '4', status: 'idle' }]),
    ['worker-fix', 'review-9', 'agent 3', 'desk-1'])
})
t('needs tile: questions only, red only above 0, link only for https; n/a when unknown', () => {
  const h = b => tile(L({ ...full, ...b }), 'needs')
  assert.deepEqual([h({ owner_q: 0, owner_qs: [] }).value, h({ owner_q: 0, owner_qs: [] }).tone, h({ owner_q: 0, owner_qs: [] }).url], ['0', 'plain', null])
  assert.deepEqual([h({ owner_q: 3, owner_qs: null }).value, h({ owner_q: 3, owner_qs: null }).tone], ['3', 'stuck'])
  assert.equal(h({ owner_q: 0, owner_qs: [], agent_alarms: { count: 1, items: [{ name: 'IDLE', since: now, since_local: '14:05', who: 'x', quiet: false }] }, health: HEALTH_OK }).value, '0', '#2645: agent alarms are not owner items')
  assert.deepEqual([h({ owner_q: null }).value, h({ owner_q: null }).tone], ['אין', 'unknown'])
  for (const url of ['http://x/y', 'javascript:alert(1)', '', null, undefined]) assert.equal(h({ owner_qs: [{ text: 'q', window: 'w', url }] }).url, null, String(url))
})
t('1802 tiles: week bar + projection + sparkline, PRs merged/open with trend, credit left + today, health ok plain / failing red / unknown n/a', () => {
  const l = L({ ...gameFull }), c = { lane: 'on', why: '', spent: 1, balance: 28.7, today_usd: 2.25, grants: [] }
  assert.deepEqual([tile(l, 'week').value, tile(l, 'week').pct, tile(l, 'week').sub, tile(l, 'week').spark], ['34%', 34, '→ 66%', null], '#3402: no week trend line: the board keeps no history points of its own')
  assert.deepEqual([tile(l, 'prs').value, tile(l, 'prs').sub, tile(l, 'prs').trend], ['12 / 9', 'מוזגו / פתוחות', '↑3 לעומת אתמול'])
  assert.equal(tile(L({ ...full, merged: { last24: 3, prev24: 5 } }), 'prs').trend, '↓2 לעומת אתמול')
  assert.equal(tile(L({ ...full, merged: { last24: 3, prev24: null } }), 'prs').trend, '', '#2967: missing history shows no trend')
  assert.deepEqual(L({ ...full, credit: null }).lines, [], '#2967: no sentences repeating the tiles')
  assert.deepEqual([tile(L({ ...full, credit: c }), 'credit').value, tile(L({ ...full, credit: c }), 'credit').sub], ['$29', '$2.25 היום'])
  assert.deepEqual([tile(L({ ...full, credit: { ...c, balance: null } }), 'credit').value, tile(L({ ...full, credit: { ...c, balance: null } }), 'credit').tone], ['אין', 'unknown'])
  assert.deepEqual([tile(L({ ...full, health: HEALTH_OK }), 'health').value, tile(L({ ...full, health: HEALTH_OK }), 'health').tone, tile(L(), 'health').tone, tile(L({ ...full, health: null }), 'health').value], ['תקין', 'plain', 'stuck', 'אין'])
  assert.equal(tile(L({ ...gameFull, frozen: true }), 'lanes').sub, 'קפוא')
})
t('2827 / #3402 Week tile: no trend line (its history points were removed; the 24 h strip comes from the journal samples)', () => {
  const wk = h => tile(L({ ...gameFull, plan: { ...gameFull.plan, projected: 100 }, history: h }), 'week')
  assert.equal(wk([{ week: 5 }, { week: 9 }]).spark, null); assert.equal(wk([]).spark, null); assert.equal(wk(null).sub, '→ 100%')
})
t('1802: tiles hold no sentences: label <= 12 chars, value <= 10, sub <= 25 (#2862)', () => {
  for (const b of [full, gameFull, { ...gameFull, frozen: true, credit: { lane: 'on', balance: 12, today_usd: 1, grants: [] } }]) for (const x of L(b).tiles) {
    assert.ok(x.label.length <= 12 && x.value.length <= 10 && x.sub.length <= 25, x.key)   // #2862: a count tile says what it counts, so it grows with its text
    assert.ok(!/[!?]|\.\s|\.$/.test(x.label + x.value + x.sub), x.key)
  }
})
t('usage is never red, however high (#1116)', () => {
  const l = L({ ...full, usage: { five_h: 100, week: 100, five_h_reset: null, week_reset: null } })
  assert.notEqual(tile(l, 'week').tone, 'stuck')
  for (const m of fold(l, 'usage').body.filter(b => b.kind === 'meter')) assert.notEqual(m.tone, 'stuck')
})
t('2416: a project row shows running now and open', () => {
  const r = L().projects[0].meta.map(m => m.text)
  assert.ok(r.includes('2 running') && r.includes('812 open'), r.join('|'))
})
t('project rows: marks, pills, counts line, singular forms, zero is dim, questions amber', () => {
  const p = L().projects
  assert.equal(p[0].name, 'proj-a'); assert.equal(p[0].kind, 'infra'); assert.deepEqual([p[0].pill.text, p[0].pill.tone], ['needs you', 'need'])
  assert.deepEqual(p[0].meta.map(m => m.text), ['2 running', '812 open', '1 question'])
  assert.equal(p[0].meta[2].tone, 'need'); assert.equal(p[0].meta[2].bold, true)
  assert.deepEqual(p[1].meta.map(m => m.text), ['0 running'], 'second row: running now, no PR count (#1782), no questions')
  assert.deepEqual(L({ ...full, projects: [full.projects[0], { name: 'proj-b', kind: 'game', issues: 4, prs: 0 }] }).projects[1].meta.map(m => m.text), ['0 running', '4 open'], 'a project with an issue count shows it (#1233 owner round)')
  assert.deepEqual([p[1].pill.text, p[1].pill.tone], ['waiting', 'quiet'])
  const one = L({ ...full, owner_q: 0, owner_qs: [], projects: [{ name: 'a', kind: 'infra', issues: 1, prs: 0 }] }, [{ pane_name: 'x', status: 'working' }], undefined).projects[0]
  assert.deepEqual(one.meta.map(m => m.text), ['2 running', '1 open'])
})
t('project pill states (row 1): needs you, stuck + tooltip, running, waiting, unknown; mark follows', () => {
  const row = (b, ag = []) => L({ ...full, owner_q: 0, owner_qs: [], lanes: { issues: [] }, ...b }, ag).projects[0]
  assert.equal(row({ owner_q: 2 }).pill.text, 'needs you'); assert.equal(row({ owner_q: 2 }).mark.kind, 'dot')
  const st = row({ moving: 'red' }); assert.deepEqual([st.pill.text, st.pill.tone, st.mark.glyph], ['stuck', 'stuck', '!']); assert.match(st.tip, /^no merge for 2m, 9 PRs waiting \(ready to merge: Make the board calm \(#7\), Second \(#8\), Third \(#9\), Fourth \(#10\)\)$/)
  const ru = row({}, [{ pane_name: 'a', status: 'working' }]); assert.deepEqual([ru.pill.text, ru.pill.tone, ru.mark.kind], ['running', 'run', 'spin'])
  assert.equal(row({ lanes: { issues: [5] } }).pill.text, 'running', 'a cloud lane counts as running')
  const wa = row({}); assert.deepEqual([wa.pill.text, wa.mark.kind], ['waiting', 'dot'])
  assert.deepEqual([row({ owner_q: null, moving: null }).pill.text, row({ owner_q: null, moving: null }).pill.tone], ['unknown', 'unknown'])
  assert.equal(row({ owner_q: null, moving: 'ok' }).pill.text, 'waiting')
  assert.equal(L({ ...full, projects: [{ name: 'g', kind: 'game', issues: null, prs: null }, { name: 'h', kind: 'game', issues: null, prs: null }] }).projects[1].pill.text, 'unknown', 'other rows: unknown when prs unknown')
})
t('Needs you fold: questions with window only; agent alarms never in it; empty texts', () => {
  const f = fold(L(), 'needs')
  assert.equal(sum(f), 'שאלה אחת')
  const s = flat(f.body)
  for (const w of ['Questions for you', 'Which colour for the toy?', 'from #31']) assert.ok(s.includes(w), w)
  assert.ok(!s.includes('USAGE-UNDERUSE') && !/alarm/i.test(s), '#3401: no agent alarm row in Needs you')
  assert.equal(fold(L({ ...full, owner_q: 0, owner_qs: [] }), 'needs'), undefined, '#1782: nothing to show, the fold is hidden')
  const u = fold(L({ ...full, owner_q: null, owner_qs: null }), 'needs')
  assert.equal(sum(u), 'אין נתוני שאלות'); assert.ok(u.summary.every(x => x.text === ', ' || x.tone === 'unknown'))
})
t('3401: the health fold lists the six rows with state, sentence and since; unknown is never red or green; the health tile counts failing rows only', () => {
  const l = L(), f = fold(l, 'health'), s = flat(f.body)
  assert.equal(f.body.length, 6); assert.ok(s.includes('אתר המשחק: תקין') && s.includes('הפריסה האחרונה: לא תקין') && s.includes('(מאז 14:00)'))
  assert.equal(sum(f), '1 לא תקינות'); assert.deepEqual([tile(l, 'health').value, tile(l, 'health').tone], ['1', 'stuck'])
  const ok = L({ ...full, health: HEALTH_OK }); assert.deepEqual([tile(ok, 'health').value, tile(ok, 'health').tone], ['תקין', 'plain'])
  const unk = L({ ...full, health: withRow('usage', 'unknown', 'אין קריאה') }), ut = tile(unk, 'health')
  assert.deepEqual([ut.value, ut.tone], ['אין', 'unknown']); assert.equal(fold(unk, 'health').body.find(x => x.text.startsWith('קריאת השימוש')).tone, 'unknown'); assert.equal(sum(fold(unk, 'health')), '1 לא ידועות')
  const both = tile(L({ ...full, health: withRow('usage', 'unknown', 'x').map(r => r.key === 'deploy' ? { ...r, state: 'failing' } : r) }), 'health'); assert.deepEqual([both.value, both.sub], ['1', '1 לא ידועות'])
  assert.equal(tile(L({ ...full, health: null }), 'health').value, 'אין')
})
t('Agents fold: herdr status mapping, cloud lanes added, R / A counts, sorted running, needs you, waiting, done', () => {
  const f = fold(L(), 'agents')
  assert.equal(sum(f), '2 רצים, 7 בסך הכול')   // 5 herdr + 2 cloud lanes; running = 1 working + 1 cloud lane (#102 waits for CI, #2645)
  const rows = f.body.filter(b => b.kind === 'agent')
  assert.deepEqual(rows.map(r => [r.name, r.pill.text, r.where]), [['tab-x', 'running', 'this PC'], ['worker #101', 'running', 'cloud'], ['review-9', 'needs you', 'this PC'], ['worker #102', 'waiting for CI', 'cloud'], ['desk-1', 'waiting', 'this PC'], ['old', 'done', 'this PC'], ['odd', 'unknown', 'this PC']])
  assert.deepEqual(rows.map(r => r.pill.tone), ['run', 'run', 'need', 'quiet', 'quiet', 'done', 'unknown'])
  const none = fold(L({ ...full, lanes: { issues: [] } }, []), 'agents'); assert.equal(sum(none), '0 רצים, 0 בסך הכול'); assert.ok(flat(none.body).includes('No agents.'))
  assert.equal(sum(fold(L({ ...full, lanes: null }), 'agents')), 'אין נתוני סוכנים', 'lanes unknown: no guess')
  assert.equal(sum(fold(L(full, null), 'agents')), 'אין נתוני סוכנים', 'agents() unavailable: no guess')
})
t('Work fold: PR pills per state, titles, next ready issues, X more ready, Y open in all', () => {
  const f = fold(L(), 'work')
  assert.equal(sum(f), '9 בקשות מיזוג, 40 מוכנות להתחלה')
  const pills = f.body.filter(b => b.kind === 'prstate').map(b => [b.text, b.tone])
  assert.deepEqual(pills, [['2 in review', 'run'], ['1 waiting for CI', 'quiet'], ['1 merging', 'done'], ['1 owner OK', 'need'], ['1 draft', 'quiet'], ['1 blocked', 'stuck'], ['1 conflict', 'stuck'], ['1 CI red', 'stuck']])
  const prs = f.body.filter(b => b.kind === 'pr'); assert.equal(prs[0].text, 'Make the board calm (#7)'); assert.deepEqual([prs[0].pill.text, prs[0].pill.tone], ['in review', 'run'])
  assert.deepEqual(prs.map(p => p.pill.text), ['in review', 'in review', 'waiting for CI', 'merging', 'owner OK', 'draft', 'blocked', 'conflict', 'CI red'])
  const nx = f.body.filter(b => b.kind === 'issue'); assert.deepEqual(nx.map(i => [i.rank, i.text, i.p]), [[1, 'First ready (#21)', 'P1'], [2, 'Second ready (#22)', 'P2'], [3, 'Third ready (#23)', null], [4, 'Fourth ready (#24)', 'P3']])
  assert.ok(flat(f.body).includes('36 more ready to start, 55 open in all'))
  assert.ok(flat(fold(L({ ...full, queue: { ready: 6, next: full.queue.next, open: null } }), 'work').body).includes('2 more ready to start'))
  const e = fold(L({ ...full, prs: [], queue: { ready: 0, next: [], open: 3 } }), 'work'); assert.equal(sum(e), '0 בקשות מיזוג, 0 מוכנות להתחלה'); assert.ok(flat(e.body).includes('No open PRs.'))
  assert.equal(sum(fold(L({ ...full, prs: null, queue: null }), 'work')), 'אין נתוני בקשות מיזוג, אין נתוני תור')
  assert.equal(sum(fold(L({ ...full, prs: [full.prs[0]], queue: { ready: 1, next: [], open: 1 } }), 'work')), 'בקשת מיזוג אחת, 1 מוכנות להתחלה')
})
t('Usage fold: two meters with bar, bold %, reset text; summary; words when unknown', () => {
  const f = fold(L(), 'usage'); assert.equal(sum(f), '5 שעות 12%, שבוע 34%')
  const m = f.body.filter(b => b.kind === 'meter')
  assert.deepEqual(m.map(x => [x.label, x.pct, x.text, x.reset]), [['Claude 5 hours', 12, '12%', 'resets 16:05'], ['Week', 34, '34%', 'resets Mon 09:30']])
  const u = fold(L({ ...full, usage: null }), 'usage'); assert.equal(sum(u), '5 שעות: אין נתונים, שבוע: אין נתונים')
  assert.ok(u.body.filter(b => b.kind === 'meter').every(x => x.tone === 'unknown' && x.pct == null))
  assert.equal(fold(L({ ...full, usage: { five_h: null, week: 5, five_h_reset: null, week_reset: null } }), 'usage').summary.map(x => x.text).join(''), 'שבוע 5%')
  // #3547: a reading without a 5-hour figure: no 5-hour row, no note
  const w = fold(L({ ...full, usage: { five_h: null, week: 5, five_h_reset: null, week_reset: null }, five_h_note: null }), 'usage')
  assert.deepEqual(w.body.filter(b => b.kind === 'meter').map(x => x.label), ['Week']); assert.ok(!flat(w.body).includes('5-hour') && !flat(w.body).includes('5 hours'))
})
t('Today fold: merged up / down / same, four rows with trend words, ? for unknown', () => {
  const f = fold(L(), 'today'); assert.equal(sum(f), '9 מוזגו, עלייה מ-7')
  assert.deepEqual(f.body.filter(b => b.kind === 'stat').map(r => [r.label, r.value, r.trend]), [['Merged PRs', '9', 'עלייה מ-7'], ['Runs started', '4', 'כמו אתמול'], ['Blocked', '0', 'ירידה מ-2'], ['Tests failed', '1', 'ירידה מ-3']])
  assert.equal(sum(fold(L({ ...full, today: { ...full.today, merged: [3, 8] } }), 'today')), '3 מוזגו, ירידה מ-8')
  assert.equal(sum(fold(L({ ...full, today: { ...full.today, merged: [5, 5] } }), 'today')), '5 מוזגו, כמו אתמול')
  const u = fold(L({ ...full, today: null }), 'today'); assert.equal(sum(u), 'אין נתוני מיזוג')
  assert.ok(u.body.filter(b => b.kind === 'stat').every(r => r.value === 'no data' && r.tone === 'unknown'))
  assert.deepEqual(fold(L({ ...full, today: { merged: [1, 1], started: null, blocked: null, tests_failed: [0, 0] } }), 'today').body.filter(b => b.kind === 'stat').map(r => r.value), ['1', 'no data', 'no data', '0'])
})
t('folding: click state opens/closes, hidden sections disappear but stay in the menu, sections menu texts', () => {
  const l = L(full, agentsLive, { open: { agents: false, work: true }, hidden: { usage: true } })
  assert.deepEqual(l.folds.map(f => [f.id, f.open]), [['needs', false], ['health', true], ['agents', false], ['topics', true], ['work', true], ['today', false], ['credit', false], ['history', false]])
  assert.deepEqual(l.sections.map(s => [s.title, s.shown]), [['דורש אותך', true], ['בריאות', true], ['סוכנים', true], ['נושאים', true], ['עבודה', true], ['שימוש', false], ['היום', true], ['קרדיט API', true], ['היסטוריה', true]])
  assert.deepEqual(L(full, [], { open: null, hidden: 'junk' }).folds.map(f => f.id), ['needs', 'health', 'agents', 'topics', 'work', 'usage', 'today', 'credit', 'history'], 'a bad saved state falls back to the defaults')
})
t('stale board: only the stale view, no old numbers, amber footer with the age', () => {
  const l = L({ ...full, at: now - 601 })
  assert.equal(l.view, 'stale'); assert.equal(l.headline.text, 'נתוני הלוח ישנים'); assert.equal(l.headline.tone, 'unknown'); assert.equal(l.headline.answer, null)
  assert.equal(l.footer.text, 'נתונים מ-14:05, בני 10 דקות'); assert.equal(l.footer.tone, 'need')
  assert.deepEqual([l.projects, l.folds, l.tiles], [[], [], []])
  assert.equal(L({ ...full, at: now - STALE_S }).view, 'fresh', 'the limit itself is still fresh')
  assert.equal(L({ ...full, at: now - 601, at_local: undefined }).footer.text, 'זמן הנתונים לא ידוע, בני 10 דקות')
})
t('missing board: header, one line in words, footer', () => {
  for (const b of [null, undefined, {}, [], 'x', { at: 'now' }]) {
    const l = layout(b, now, agentsLive); assert.equal(l.view, 'missing'); assert.equal(l.headline.text, 'עדיין אין נתוני לוח'); assert.equal(l.headline.tone, 'unknown')
    assert.equal(l.footer.text, 'אין קובץ נתונים'); assert.deepEqual([l.projects, l.folds, l.tiles], [[], [], []]); assert.equal(l.header.title, 'המפעל')
  }
})
t('every null field says in words that data is missing, tone unknown, never green or red; no alarms item in the health line', () => {
  const nulls = { at: now, at_local: '14:05', moving: null, merged: null, lanes: null, running: null, prs: null, queue: null, owner_q: null, owner_qs: null, agent_alarms: null, health: null, gh_pct: null, main_ci: null, usage: null, projects: null, today: null }
  const l = L(nulls, null)
  assert.equal(l.view, 'fresh'); assert.equal(l.projects.length, 0)
  assert.equal(l.tiles.length, 7); for (const i of l.tiles) assert.deepEqual([i.value, i.tone], [['prs', 'issues'].includes(i.key) ? 'אין נתונים' : 'אין', 'unknown'], i.key)
  for (const f of l.folds) { assert.ok(f.summary.some(x => /אין נתוני|אין נתונים/.test(x.text)), f.id); for (const x of f.summary) assert.ok(x.text === ', ' || x.tone === 'unknown', f.id + ' ' + x.text) }
  assert.ok(!flat(l).includes('"tone":"done"') && !flat(l).includes('"tone":"stuck"'), 'no green or red anywhere')
})
t('no GitHub budget, no cost, no old moving line, no % left', () => {
  const s = flat(L()).replaceAll('github.com', 'host.example')   // the fixture's link is not visible text
  assert.doesNotMatch(s, /GitHub|% left|\$|cost|moving/i)
})
t('layout never mutates its input and ignores unknown fields', () => {
  const copy = JSON.stringify(full); L({ ...full, extra: 1 }); assert.equal(JSON.stringify(full), copy)
})

// ---- #1233 owner review round
t('running tasks sit under their project card: number, short title, state, link (the PR once there is one) (#1233, #2867)', () => {
  const l = L(), r = l.projects[0]
  assert.ok(!('running' in l), 'no separate Running now list')
  assert.deepEqual(r.rows.map(x => [x.text, x.pill.text, x.pill.tone, x.url]), [
    ['Calm the board (#101)', 'running', 'run', 'https://github.com/o/r/issues/101'],
    ['A very long title for the second running task t… (#102)', 'waiting for CI', 'quiet', 'https://github.com/o/r/pull/55']])
  assert.equal(r.rows[1].text.length <= 58, true, 'a long title is cut')
  assert.equal(l.runNote, null)
  const none = L({ ...full, running: [], lanes: { issues: [] } }); assert.deepEqual([runs(none), none.projects[0].meta[0].text, none.projects[1].meta[0].text], [[], '0 running', '0 running'])
  const unk = L({ ...full, running: null }); assert.deepEqual([unk.runNote.text, unk.runNote.tone, unk.projects.length], ['No data about running tasks.', 'unknown', 2], 'no data: says so, cards still show')
  const many = L({ ...full, running: Array.from({ length: 9 }, (_, i) => ({ n: 200 + i, title: 'T' + i, url: 'https://github.com/o/r/issues/' + (200 + i), state: 'running', pr: null })) }).projects[0]
  assert.equal(many.rows.length, 6); assert.equal(many.more, '3 more running: T6 (#206); T7 (#207); T8 (#208)'); assert.equal(many.meta[0].text, '9 running', 'N counts the hidden ones too')
  assert.equal(runs(L({ ...full, running: [{ n: 5, title: '', url: '', state: 'weird', pr: null }] }))[0].text, 'name not cached (#5)', 'no title: says so'); assert.equal(runs(L({ ...full, running: [{ n: 5, title: '', url: '', state: 'weird', pr: null }] }))[0].url, null)
  for (const view of [L({ ...full, at: now - 601 }), layout(null, now)]) assert.deepEqual(view.projects, [], 'stale / missing board: no cards')
})
t('2867: each task once under its own project; N running = rows listed, review / CI / draft states and owner workers included; unknown project goes to the first card', () => {
  const it = (n, state, project, pr) => ({ n, title: 'T' + n, url: 'https://github.com/o/r/issues/' + n, state, pr: pr ? { n: pr, url: 'https://github.com/o/r/pull/' + pr } : null, project })
  const b = { ...full, owner_q: 0, owner_qs: [], lanes: { issues: [1, 2, 3, 4, 5, 6, 7, 8] },
    running: [it(1, 'running', 'proj-b'), it(2, 'review', 'proj-b', 50), it(3, 'ci', 'proj-b', 51), it(4, 'draft', 'proj-b', 52), it(5, 'running', 'proj-a'), it(6, 'running', 'nowhere'), it(7, 'running', 'proj-b'), it(8, 'running', 'proj-b')],
    owner_workers: { rows: [{ name: 'owner-task-9', issue: 9, state: 'running', project: 'proj-b' }, { name: 'owner-task-10', issue: 10, state: 'running' }], warn: '', usage_line: '' } }
  const l = L(b, []), [a, g] = l.projects
  assert.deepEqual(a.rows.map(x => x.text), ['T5 (#5)', 'T6 (#6)', 'owner-task-10 #10'])
  assert.equal(a.meta[0].text, '3 running'); assert.equal(g.meta[0].text, '7 running', 'lanes + owner worker, all states')
  assert.equal(g.rows.length, 6); assert.ok(g.more.startsWith('1 more running'))
  assert.equal(runs(l).length + (g.more ? 1 : 0), 10); assert.equal(new Set(runs(l).map(x => x.text)).size, runs(l).length, 'once each')
})
t('a PC agent with no issue in its name says why it has no link; every linked row has no such note (#1233 PC check of #1361)', () => {
  const rows = fold(L(full, [{ pane_name: 'issue-12', status: 'idle' }, { pane_name: 'desk-1', status: 'working' }]), 'agents').body.filter(b => b.kind === 'agent' && b.where === 'this PC')
  assert.equal(rows.find(r => r.name === 'issue-12').nolink, ''); assert.equal(rows.find(r => r.name === 'desk-1').nolink, 'not tied to an issue, so no link')
  assert.equal(fold(L({ ...full, repo_url: '' }, [{ pane_name: 'issue-12', status: 'idle' }]), 'agents').body.find(b => b.where === 'this PC').nolink, 'no repository address, so no link')
  for (const r of fold(L(), 'agents').body.filter(b => b.kind === 'agent' && b.where === 'cloud')) assert.ok(r.url && r.nolink === '', 'a cloud agent always links')
})
t('PRs, ready issues, questions and agents are links; a bad or missing url is no link', () => {
  const w = fold(L(), 'work').body
  assert.equal(w.find(b => b.kind === 'pr').url, 'https://github.com/o/r/pull/7'); assert.equal(w.find(b => b.kind === 'issue').url, 'https://github.com/o/r/issues/21')
  assert.equal(fold(L(), 'needs').body.find(b => b.kind === 'question').url, 'https://github.com/x/y/issues/1#c1')
  const ag = fold(L(), 'agents').body.filter(b => b.kind === 'agent')
  assert.equal(ag.find(a => a.name === 'worker #101').url, 'https://github.com/o/r/issues/101'); assert.equal(ag.find(a => a.name === 'worker #102').url, 'https://github.com/o/r/pull/55')
  assert.equal(ag.find(a => a.name === 'worker #101').title, 'Calm the board', 'a cloud agent says what it works on')
  assert.equal(ag.find(a => a.name === 'tab-x').url, null, 'a local terminal title with no issue number is not a link')
  const named = (name) => fold(L(full, [{ pane_name: name, status: 'working' }]), 'agents').body.find(b => b.kind === 'agent' && b.where === 'this PC').url
  for (const [name, n] of [['issue-12', 12], ['remote-31', 31], ['review-9', 9], ['worker #44', 44], ['#7 fix', 7], ['lane/8', 8]]) assert.equal(named(name), `https://github.com/o/r/issues/${n}`, name)
  for (const name of ['plane 7', 'v2issue 3', 'issue-12x']) assert.equal(named(name), null, `${name}: a word that only contains a lane / issue word is not a link (#1233 review)`)
  assert.equal(L({ ...full, repo_url: '' }) && fold(L({ ...full, repo_url: '' }, [{ pane_name: 'issue-12', status: 'idle' }]), 'agents').body.find(b => b.where === 'this PC').url, null, 'no repo url: no link')
  const bad = fold(L({ ...full, prs: [{ n: 1, why: 'review', title: 't', url: 'javascript:alert(1)' }, { n: 2, why: 'review', title: 't' }] }), 'work').body.filter(b => b.kind === 'pr')
  assert.deepEqual(bad.map(b => b.url), [null, null]); assert.equal(fold(L({ ...full, owner_qs: [{ text: 'q', window: '#1', url: 'http://x' }] }), 'needs').body.find(b => b.kind === 'question').url, null)
})
t('a waiting question says in one line what it asks: English original, merge OK with the issue title, the issue title, or its number', () => {
  const q = x => fold(L({ ...full, owner_qs: [{ window: '#31', url: 'https://x', ...x }] }), 'needs').body.find(b => b.kind === 'question')
  assert.equal(q({ text: 'שאלה', en: 'Which colour for the toy?', title: 'Toy colour' }).text, 'Which colour for the toy?')
  assert.equal(q({ text: 'אישור מיזוג: PR #31', en: '', merge: true, title: 'Calm board' }).text, 'Merge OK for Calm board (#31)')
  assert.equal(q({ text: 'אישור מיזוג: PR #31', en: '', merge: true, title: '' }).text, 'Merge OK for name not cached (#31)')
  assert.equal(q({ text: 'שלום עולם', en: '', title: 'Toy colour' }).text, 'Question about Toy colour (#31)')
  assert.equal(q({ text: 'שלום עולם', en: '', title: '' }).text, 'A question from #31')
  assert.equal(q({ text: 'שלום עולם', en: '', title: '', window: '' }).text, 'A question waits')
  assert.equal(q({ text: 'אישור מיזוג', merge: true, title: 'x'.repeat(100) }).text.length <= 60, true, 'a long title is cut')
  assert.equal(q({ text: 'שלום', en: '', title: 'Toy colour' }).url, 'https://x', 'each question opens its comment')
})
t('no bare "?" anywhere: the whole layout, every degraded board, fails with the list of texts that break the rule', () => {
  const texts = (x, out = []) => { if (typeof x === 'string') out.push(x); else if (x && typeof x === 'object') for (const [k, v] of Object.entries(x)) { if (k !== 'url' && k !== 'tip') texts(v, out) } return out }
  const nulls = { at: now, at_local: '14:05', moving: null, merged: null, lanes: null, running: null, prs: null, queue: null, owner_q: null, owner_qs: null, agent_alarms: null, health: null, gh_pct: null, main_ci: null, usage: null, projects: null, today: null }
  const boards = { full, nulls, noUsageNumber: { ...full, usage: { five_h: null, week: null, five_h_reset: null, week_reset: null } }, resetMissing: { ...full, usage: { five_h: 5, week: 6, five_h_reset: null, week_reset: null } },
    noProjectData: { ...full, projects: [{ name: 'a', kind: 'infra', issues: null, prs: null }, { name: 'b', kind: 'game', issues: null, prs: null }] },
    oldFile: { at: now - 601 }, missing: null, noAt: { ...full, at_local: undefined } }
  const bad = []
  for (const [name, b] of Object.entries(boards)) for (const ag of [agentsLive, null, [{ tab_name: '3', status: 'idle' }, {}]]) {
    const l = layout(b, now, ag)
    for (const x of texts(l)) if (/(^|\s)\?(\s|$)/.test(x) || x.startsWith('?') || x === '?') bad.push(`${name}: ${x}`)
    for (const f of l.folds) for (const r of f.body) if (r.mark && r.mark.glyph === '?') bad.push(`${name}: a ? mark in ${f.id}`)
    for (const p of l.projects) if (p.mark.glyph === '?') bad.push(`${name}: a ? project mark`)
  }
  assert.deepEqual([...new Set(bad)], [], 'texts that break the rule')
})


{ // #3398: freshness in the header and an age on every tile (Hebrew); targets at the 90th percentile: local 60 s, GitHub-based 180 s
  const at = (o = {}) => ({ lanes: now - 10, github: now - 100, usage: now - 20, ci: now - 30, ...o })
  const l = layout({ ...full, input_at: at() }, now, agentsLive)
  assert.equal(l.header.fresh, 'טרי')
  assert.deepEqual(l.tiles.map(x => [x.key, x.age]), [['needs', 'גיל: לפני 2 דקות'], ['week', 'גיל: לפני 20 שניות'], ['lanes', 'גיל: לפני 10 שניות'], ['prs', 'גיל: לפני 2 דקות'], ['issues', 'גיל: לפני 2 דקות'], ['credit', 'גיל: לפני 20 שניות'], ['health', 'גיל: לפני 30 שניות']])
  const old = layout({ ...full, input_at: at({ github: now - 540 }) }, now, agentsLive)   // GitHub 9 min old: over the 3 min target
  assert.equal(old.header.fresh, 'הנתון הישן ביותר: לפני 9 דקות'); assert.equal(old.tiles.find(x => x.key === 'prs').age, 'גיל: לפני 9 דקות')
  assert.equal(layout({ ...full, input_at: at({ lanes: now - 61 }) }, now, agentsLive).header.fresh, 'הנתון הישן ביותר: לפני 2 דקות')   // a local input over 60 s
  const unk = layout({ ...full, input_at: at({ ci: null }) }, now, agentsLive)
  assert.equal(unk.tiles.find(x => x.key === 'health').age, 'גיל לא ידוע'); assert.equal(unk.header.fresh, 'טרי')
  assert.equal(layout(full, now, agentsLive).header.fresh, 'גיל הנתונים לא ידוע')
  console.log('ok 3398 layout: freshness and tile ages'); n++
}
{ // #3398: the panel's visible chrome is Hebrew: no Latin letter in the header, headline, tiles, footer, menu and fold titles / summaries (names and numbers from data, links and units excepted)
  const real = { ...full, input_at: { lanes: now - 10, github: now - 100, usage: now - 20, ci: now - 30 }, plan: { allowed: 2, busy: 2, express: 1, warn: false, stop: false, projected: 40 }, frozen: false, issues_closed: { last24: 3, prev24: 2 }, queue: { ready: 3, next: [], open: 9 } }
  const strip = x => String(x).replace(/\$|USD|GitHub|API|PRs?\b/g, '')   // brand / unit words that stay Latin
  const latin = x => /[A-Za-z]/.test(strip(x))
  const bad = []
  const check = (where, x) => { if (x != null && x !== '' && latin(x)) bad.push(`${where}: ${x}`) }
  for (const b of [real, { ...real, owner_q: 0, alarms: [], main_ci: 'fail' }, { ...real, usage: null, queue: null, prs: null, today: null, credit: null, topics: null, history: null, lanes: null, owner_q: null }]) {
    const l = layout(b, now, null)
    check('header', l.header.title); check('header.fresh', l.header.fresh); check('headline', l.headline.text); check('footer', l.footer.text)
    l.tiles.forEach(x => ['label', 'value', 'sub', 'trend', 'age'].forEach(k => check('tile ' + x.key + ' ' + k, k === 'value' && x.key === 'health' && false ? '' : x[k])))
    l.sections.forEach(x => check('menu', x.title)); l.folds.forEach(f => { check('fold ' + f.id, f.title); f.summary.forEach(x => check('summary ' + f.id, x.text)) })
  }
  for (const b of [null, { ...full, at: now - 700 }]) { const l = layout(b, now, null); check('headline', l.headline.text); check('footer', l.footer.text) }
  assert.deepEqual(bad, [], 'Latin letters left in the visible chrome')
  console.log('ok 3398 the panel chrome is Hebrew'); n++
}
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
  globalThis.__agents = agents; globalThis.__boardText = board === undefined ? JSON.stringify(full) : board; globalThis.__shared = null; globalThis.__sharedIn = shared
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
await (async () => {
  const run = async (name, fn) => { await fn(); n++; console.log('ok', name) }
  await run('main.js draws the layout: header, headline, Answer link, health, project rows, folds, footer', async () => {
    const { v, timers } = await mount()
    const s = shown(v)
    for (const w of ['המפעל', '⋯', 'דורש אותך', '2', 'שבוע', '34%', 'מסלולים', 'בקשות מיזוג', 'משימות', 'קרדיט', 'בריאות', 'הפריסה האחרונה: לא תקין', 'proj-a', 'proj-b', 'סוכנים', 'עבודה', 'שימוש', 'היום', 'נתונים מ-14:05, לפני 0 דקות, קבצים מקומיים', 'worker #101', 'Calm the board', 'desk-1']) assert.ok(s.includes(w), w)
    assert.ok(!s.includes('Pull requests'), 'Work is folded by default'); assert.ok(s.includes('tab-x'), 'Agents is open by default')
    assert.equal(anyLink(v.render()).calls.find(c => c[0] === 'href')[1], 'https://github.com/x/y/issues/1#c1'); assert.equal(anyLink(v.render()).linkId, 'factory-answer'); assert.ok(!s.includes('1 question waits'), 'no sentence on top')
    assert.deepEqual(timers.map(x => x[0]), [20000]); assert.equal(calls(v.render(), 'overflow_y_scrollbar').length, 1)
    assert.ok(find(v.render(), 'fold-agents') && find(v.render(), 'fold-work') && find(v.render(), 'factory-menu'))
  })
  await run('3398 main.js: the board file is read when its folder changes (watchFolder on the folder, 20 s timer is the fallback)', async () => {
    globalThis.__watch = null; globalThis.__fire = null
    const { v, cx, timers, dir } = await mount()
    assert.ok(globalThis.__watch, 'watchFolder is called'); assert.equal(globalThis.__watch[0], dir.replaceAll('\\', '/'))   // the folder of the board file
    assert.deepEqual(timers.map(x => x[0]), [20000])
    const tick = () => new Promise(r => setImmediate(r))
    for (let round = 1; round <= 2; round++) {   // a loop: it waits again after every change
      globalThis.__boardText = JSON.stringify({ ...full, owner_q: 6 + round }); const n0 = cx.n, fire = globalThis.__fire
      fire(); await tick(); await tick(); await tick()
      assert.ok(cx.n > n0, 'a change redraws (round ' + round + ')'); assert.ok(shown(v).includes(String(6 + round)))
      assert.notEqual(globalThis.__fire, fire, 'it called watchFolder again')
    }
  })
  await run('3470 main.js: the panel draws Hebrew in display order and lays out right to left', async () => {
    const real = Math.floor(Date.now() / 1000)
    const { v } = await mount({ board: JSON.stringify({ ...full, at: real, input_at: { lanes: real - 10, github: real - 100, usage: real - 20, ci: real - 30 } }) })
    const L = layout(JSON.parse(globalThis.__boardText), Date.now() / 1000, agentsLive), drawn = texts(v.render())
    for (const x of [L.header.title, L.tiles[0].label, L.footer.text]) { assert.ok(drawn.includes(visual(x)), 'drawn in display order: ' + x); assert.notEqual(visual(x), x); assert.ok(!drawn.includes(x), 'not drawn in logical order: ' + x) }
    const hdr = v.render().kids.find(k => k.kids.some(c => c._id === 'factory-menu'))
    assert.equal(hdr.kids[0]._id, 'factory-menu', 'menu button on the left (first)'); assert.deepEqual(texts(hdr.kids[hdr.kids.length - 1]), [visual(L.header.title)], 'title on the right (last)')
    const tilesRow = calls(v.render(), 'flex_wrap').length && (function f(e) { return e && typeof e === 'object' ? ((e.kids || []).length >= 6 && e.calls.some(c => c[0] === 'flex_wrap') ? e : (e.kids || []).map(f).find(Boolean)) : undefined })(v.render())
    assert.deepEqual(tilesRow.kids.map(k => texts(k)[0]), L.tiles.map(x => visual(x.label)), 'tiles in source order')
    assert.ok(tilesRow.calls.some(c => c[0] === 'flex_row_reverse') && !tilesRow.calls.some(c => c[0] === 'justify_end'), '#3474: tiles use flex_row_reverse, so the first two stay on the first row when they wrap')
  })
  await run('3474 main.js: rows are right to left (flex_row_reverse), fold summary reads in source order with the comma space kept', async () => {
    const { v } = await mount({ shared: { open: { work: true, needs: true, agents: true }, hidden: {} } })
    const rev = (e) => !!e && e.calls.some(c => c[0] === 'flex_row_reverse')
    const walk = (e, f) => { if (e && typeof e === 'object') { f(e); (e.kids || []).forEach(k => walk(k, f)) } }
    const fl = find(v.render(), 'fold-agents'); assert.ok(rev(fl), 'fold header row'); assert.deepEqual(texts(fl.kids[0]), [visual('סוכנים')], 'title first = on the right')
    assert.ok(/chevron/.test(String(fl.kids[fl.kids.length - 1].svgPath)) || texts(fl.kids[fl.kids.length - 1]).length, 'chevron last = on the left')
    const sumRow = fl.kids[1]; assert.ok(rev(sumRow), 'summary segments run right to left')
    const L = layout(JSON.parse(globalThis.__boardText), Date.now() / 1000, agentsLive), ag = L.folds.find(f => f.id === 'agents').summary
    const words = ag.filter(s => s.text.trim() !== ',').map(s => visual(s.text)); const drawn = sumRow.kids.map(k => texts(k).join(''))
    assert.deepEqual(drawn.filter(x => x !== ','), words, 'source order: first segment first (rightmost)'); assert.ok(drawn.includes(','), 'the comma is drawn')
    const comma = sumRow.kids.find(k => texts(k).join('') === ','); assert.ok(comma.calls.some(c => c[0] === 'ml' && c[1] > 0), 'a space after the comma')
    let proj = 0, run = 0, q = 0
    walk(v.render(), (e) => { const ts = texts(e).join('|'); if (rev(e) && e.kids.length >= 2) { if (ts.includes('proj-a')) proj++; if (ts.includes('Calm the board')) run++; if (ts.includes('1#c1') || e.kids.some(k => k.tag === 'div' && k.calls.some(c => c[0] === 'w' && c[1] === 7))) q++ } })
    assert.ok(proj >= 1, 'project row'); assert.ok(run >= 1, 'running-task row'); assert.ok(q >= 1, 'dot-first rows')
    const pr = (function f(e) { return e && typeof e === 'object' ? (e.kids || []).length >= 2 && rev(e) && e.kids[0].calls && e.kids[0].calls.some(c => c[0] === 'w' && c[1] === 7) && e.kids.length >= 2 ? e : (e.kids || []).map(f).find(Boolean) : undefined })(v.render())
    assert.ok(pr, 'a dot row: the dot is first = on the right'); 
    const proj1 = (function f(e) { return e && typeof e === 'object' ? (rev(e) && texts(e.kids[1] || '').join('').includes(visual('proj-a')) ? e : (e.kids || []).map(f).find(Boolean)) : undefined })(v.render())
    assert.ok(proj1 && proj1.kids.length === 3, 'project line: mark, name, pill')
    const cnt = (function f(e) { return e && typeof e === 'object' ? (rev(e) && e.calls.some(c => c[0] === 'flex_wrap') && texts(e).join(' ').includes('running') ? e : (e.kids || []).map(f).find(Boolean)) : undefined })(v.render())
    assert.ok(cnt, '#3474: the counts line under a project name is right to left'); assert.ok(cnt.calls.some(c => c[0] === 'pr' && c[1] > 0) && !cnt.calls.some(c => c[0] === 'pl'), 'padding on the right')
  })
  await run('3398 main.js: header says fresh / the age, every tile carries its age as a tooltip, in Hebrew', async () => {
    const real = Math.floor(Date.now() / 1000), at = { lanes: real - 10, github: real - 100, usage: real - 20, ci: real - 30 }   // the view draws with the real clock
    const { v } = await mount({ board: JSON.stringify({ ...full, at: real, input_at: at }) })
    const s = shown(v)
    assert.ok(s.includes('טרי'), s)
    const tips = calls(v.render(), 'tooltip').map(c => visual(c[1]))   // drawn in display order
    assert.ok(tips.includes('גיל: לפני 2 דקות') && tips.some(x => /^גיל: לפני 1[01] שניות$/.test(x)), tips.join(' | '))   // the clock may tick once
    assert.equal(tips.filter(x => x.startsWith('גיל:')).length, 7, 'one age tooltip per tile')
  })
  await run('main.js: running tasks drawn under their project card, no Running now list, and tasks, PRs, issues, questions and agents are links (Link href)', async () => {
    const { v } = await mount({ shared: { open: { work: true, needs: true, agents: true }, hidden: {} } }); const s = shown(v)
    for (const w of ['Calm the board (#101)', 'running', 'A very long title for the second running task t… (#102)', 'waiting for CI']) assert.ok(s.includes(w), w)
    assert.ok(!s.includes('Running now'), 'no separate Running now list'); assert.ok(s.indexOf('proj-a') < s.indexOf('Calm the board (#101)') && s.indexOf('Calm the board (#101)') < s.indexOf('proj-b'), 'the task is under its project card')
    const hrefs = []; const walk = (e) => { if (e && typeof e === 'object') { if (e.tag === 'link') hrefs.push([e.linkId, e.calls.find(c => c[0] === 'href')[1]]); (e.kids || []).forEach(walk) } }; walk(v.render())
    const urls = hrefs.map(h => h[1])
    for (const u of ['https://github.com/o/r/issues/101', 'https://github.com/o/r/pull/55', 'https://github.com/o/r/pull/7', 'https://github.com/o/r/issues/21', 'https://github.com/x/y/issues/1#c1']) assert.ok(urls.includes(u), u)
    assert.ok(urls.filter(u => u === 'https://github.com/o/r/issues/101').length >= 2, 'the running row and the cloud agent row both link')
    assert.equal(new Set(hrefs.map(h => h[0])).size, hrefs.length, 'every link has its own id')
  })
  await run('main.js: a linked row shows a link mark, a plain row does not, a no-link agent says why', async () => {
    const { v } = await mount({ shared: { open: { work: true, needs: true, agents: true }, hidden: {} } })
    const links = []; const walk = (e) => { if (e && typeof e === 'object') { if (e.tag === 'link') links.push(e); (e.kids || []).forEach(walk) } }; walk(v.render())
    const rowLinks = links.filter(l => l.linkId !== 'factory-answer'); assert.ok(rowLinks.length >= 5)
    for (const l of rowLinks) assert.ok(texts(l).includes('↗'), `link ${l.linkId} has the link mark`)
    assert.equal((shown(v).match(/↗/g) || []).length, rowLinks.length, 'the mark appears only on linked rows')
    assert.ok(shown(v).includes('not tied to an issue, so no link'), 'a PC agent without a target says why')
  })
  await run('1362 main.js: Topics fold is drawn with title, status in words and a link only for an https topic', async () => {
    const { v } = await mount({ board: JSON.stringify({ ...full, topics, at: Math.floor(Date.now() / 1000) }), shared: { open: { topics: true }, hidden: {} } }); const s = shown(v)
    for (const w of ['נושאים', 'Game', '2 PRs and 4 issues open', 'Console', 'stale: no update for 20 min (last: mirror ok)', 'no status pushed yet', 'stuck: pull requests wait', '4 נושאים', '1 ישנים', 'אחד דורש אותך']) assert.ok(s.includes(w), w)
    const hrefs = []; const walk = (e) => { if (e && typeof e === 'object') { if (e.tag === 'link') hrefs.push(e.calls.find(c => c[0] === 'href')[1]); (e.kids || []).forEach(walk) } }; walk(v.render())
    assert.equal(hrefs.filter(u => u === 'https://github.com/o/r').length, 2, 'Game and Factory link; the stale, no-link and non-https rows do not')
  })
  await run('main.js: without the Link API the rows are plain text, read-only', async () => {
    const { v } = await mount({ link: false }); assert.ok(shown(v).includes('Calm the board (#101)')); assert.equal(anyLink(v.render()), undefined)
  })
  await run('main.js colours: tones map to ansi tokens, pills use token + "26", usage meters never red', async () => {
    const { v } = await mount(); const colours = (e) => calls(e, 'text_color').map(c => c[1]); const bgs = calls(v.render(), 'bg').map(c => c[1])
    assert.ok(colours(v.render()).includes('#00ff02'), 'main CI pass is ansi2'); assert.ok(colours(v.render()).includes('#ff0001'), 'alarm is ansi1'); assert.ok(colours(v.render()).includes('#ffff03'), 'question is ansi3')
    assert.ok(bgs.includes('#ffff0326') && bgs.includes('#0004ff26'), 'needs-you and running pills'); assert.ok(!colours(v.render()).includes('#bad001') && !colours(v.render()).includes('#bad002'))
  })
  await run('main.js: Answer without the Link API shows a plain pointer, still read-only', async () => {
    const { v } = await mount({ link: false }); const s = shown(v)
    assert.ok(!s.includes('Answer')); assert.ok(s.includes('דורש אותך')); assert.equal(anyLink(v.render()), undefined)
  })
  await run('main.js: no Answer when nothing waits', async () => {
    const { v } = await mount({ board: JSON.stringify({ ...full, owner_q: 0, owner_qs: [], agent_alarms: { count: 0, items: [] } }) }); const s = shown(v)
    assert.ok(s.includes('דורש אותך')); assert.ok(!s.includes('Answer')); assert.equal(find(v.render(), 'factory-answer'), undefined); assert.ok(!anyLink(v.render()) || anyLink(v.render()).linkId !== 'factory-answer')
  })
  await run('main.js: fold click opens and closes, state saved with setShared', async () => {
    const { v, cx } = await mount(); const n0 = cx.n
    find(v.render(), 'fold-work').handlers.click()
    assert.ok(shown(v).includes('Pull requests') && shown(v).includes('Make the board calm (#7)') && shown(v).includes('36 more ready to start, 55 open in all')); assert.ok(cx.n > n0)
    assert.deepEqual(globalThis.__shared, ['factory-board.ui', { open: { work: true }, hidden: {} }])
    find(v.render(), 'fold-agents').handlers.click(); assert.ok(!shown(v).includes('tab-x')); assert.equal(globalThis.__shared[1].open.agents, false)
  })
  await run('main.js: tiles open their fold; menu lists five sections and hides one', async () => {
    const { v } = await mount()
    find(v.render(), 'tile-week').handlers.click(); assert.ok(shown(v).includes('Claude 5 hours') && shown(v).includes('resets 16:05'))
    assert.ok(shown(v).includes('USAGE-UNDERUSE') && shown(v).includes('מאז 09:30') && shown(v).includes('הפריסה האחרונה: לא תקין'), 'the health rows and the folded agent alarm line are open by default')
    assert.ok(!shown(v).includes('Sections')); find(v.render(), 'factory-menu').handlers.click()
    const s = shown(v); assert.ok(s.includes('מדורים')); for (const w of ['✓', 'דורש אותך', 'סוכנים', 'עבודה', 'שימוש', 'היום']) assert.ok(s.includes(w), w)
    find(v.render(), 'section-usage').handlers.click()
    assert.equal(find(v.render(), 'fold-usage'), undefined, 'a hidden section loses its fold'); assert.equal(globalThis.__shared[1].hidden.usage, true)
    find(v.render(), 'section-usage').handlers.click(); assert.ok(find(v.render(), 'fold-usage'))
  })
  await run('main.js: #1413 history opens by click and moves back and forward by clicks; lanes row and the folded agent alarm line are drawn', async () => {
    const { v } = await mount()
    v.board = { ...gameFull, at: Date.now() / 1000 }
    assert.ok(shown(v).includes('מסלולים') && shown(v).includes('2/2') && !shown(v).includes('Why: behind pace'), 'lanes is a tile; the reason is in the Usage fold')
    assert.ok(!shown(v).includes('Board history'), 'closed by default'); find(v.render(), 'fold-history').handlers.click()
    assert.ok(shown(v).includes('14:05 (latest)')); assert.equal(find(v.render(), 'hist-fwd'), undefined, 'no forward from the newest point')
    find(v.render(), 'hist-back').handlers.click(); assert.ok(shown(v).includes('13:55 (1 back)'))
    find(v.render(), 'hist-back').handlers.click(); assert.ok(shown(v).includes('13:45 (2 back)')); assert.equal(find(v.render(), 'hist-back'), undefined)
    find(v.render(), 'hist-fwd').handlers.click(); assert.ok(shown(v).includes('13:55 (1 back)'))
    assert.ok(shown(v).includes('התראות סוכנים: 2 (1 שקטות)'))
  })
  await run('main.js: saved open / hidden sections come back', async () => {
    const { v } = await mount({ shared: { junk: 1 } }); assert.ok(shown(v).includes('היום'), 'an unknown saved shape changes nothing')
    const m = await mount({ shared: { open: { needs: true }, hidden: { today: true } } }); assert.ok(find(m.v.render(), 'fold-needs') && !find(m.v.render(), 'fold-today')); assert.ok(shown(m.v).includes('Questions for you'))
  })
  await run('main.js: icons are svg(path), not svg().path; open sections are read with shared(key)', async () => {
    const { v } = await mount({ shared: { open: { work: true }, hidden: {} }, board: JSON.stringify({ ...full, owner_q: 0, owner_qs: [] }) })
    const sv = (e) => e && typeof e === 'object' ? [...(e.tag === 'svg' ? [e.svgPath] : []), ...(e.kids || []).flatMap(sv)] : []
    const paths = sv(v.render())
    assert.ok(paths.includes('mods/workspace-chrome/chevron-right.svg') && paths.includes('mods/workspace-chrome/chevron-down.svg') && paths.includes('mods/workspace-chrome/clock.svg'), paths.join())
    assert.ok(paths.includes('mods/workspace-chrome/spinner.svg'), 'running mark'); assert.ok(!shown(v).includes('›') && !shown(v).includes('◷'), 'no glyph fallback when svg works')
    assert.equal(globalThis.__sharedKey, 'factory-board.ui'); assert.ok(find(v.render(), 'fold-work') && shown(v).includes('Pull requests'), 'work was saved open')
    assert.ok(!main.includes('getShared') && !/svg\(\)/.test(main) && !main.includes('.path('))
  })
  await run('main.js: missing and stale board show the short views', async () => {
    const miss = await mount({ board: null }); const s = shown(miss.v)
    assert.ok(s.includes('עדיין אין נתוני לוח') && s.includes('אין קובץ נתונים') && s.includes('המפעל')); assert.ok(!s.includes('proj-a'))
    const stale = await mount({ board: JSON.stringify({ ...full, at: Date.now() / 1000 - 3600 }) }); const t2 = shown(stale.v)
    assert.ok(t2.includes('נתוני הלוח ישנים') && t2.includes('דקות')); assert.ok(!t2.includes('proj-a') && !t2.includes('12%'))
    const bad = await mount({ board: '{not json' }); assert.ok(shown(bad.v).includes('עדיין אין נתוני לוח'))
  })
  await run('main.js: agents() unavailable or throwing is unknown, not a crash', async () => {
    const m = await mount({ agents: null }); assert.ok(shown(m.v).includes('אין נתוני סוכנים'))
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
    next_grant: '2027-01-01', next_in_days: 13, warn: 'About 16 USD (estimate) of the grant that ends 2026-12-31 will likely expire unused at the recent pace' }
  const f = fold(L({ ...full, credit }), 'credit'), body = flat(f.body)
  assert.equal(sum(f), 'פועל, ~36 דולר נשארו, עלול לפוג בלי שימוש')
  for (const x of ['Review lane: on', '3 reviews done', '4.50 USD spent (estimate)', 'About 15.50 of 20 USD left (estimate), ends 2026-12-31 23:59 Israel time, 12 days left', 'Next grant: 2027-01-01 (in 13 days)', 'likely expire unused', 'real balance is on the Console billing page']) assert.ok(body.includes(x), x)
  assert.equal(f.open, false)
  for (const lane of ['not built', 'off', 'credit used up', 'key problem']) assert.ok(flat(fold(L({ ...full, credit: { ...credit, lane, why: 'because', warn: null } }), 'credit').body).includes(`Review lane: ${lane} (because)`))
  assert.equal(fold(L({ ...full, credit: { ...credit, lane: 'key problem' } }), 'credit').summary[0].tone, 'stuck')
})
// ---- #1772 x/y glance + credit block
t('1772: credit fold has spend x/y, today, reviews ok/unread, last review, balance', () => {
  const credit = { lane: 'on', why: '', reviews: 3, spent: 11.25, cap: 40, spent_of_cap: 11.25, balance: 28.75, today_usd: 2.25, today_ok: 2, today_unread: 1, last: { status: 'unread', at_local: '13:51', today: true },
    grants: [{ usd: 20, left: 8.75, expires: '2026-12-31 23:59', days_left: 12 }], next_grant: null, next_in_days: null, warn: null }
  const body = flat(fold(L({ ...full, credit }), 'credit').body)
  for (const x of ['Credit spent 11.25 / 40 USD', 'Today 2.25 USD, 3 reviews (2 ok, 1 unread)', 'Last review: unread at 13:51', 'Balance left: about 28.75 USD (estimate)']) assert.ok(body.includes(x), x)
  const none = flat(fold(L({ ...full, credit: { ...credit, cap: null, spent_of_cap: null, balance: null, grants: null, last: null, today_usd: 0, today_ok: 0, today_unread: 0 } }), 'credit').body)
  for (const x of ['Credit spent 11.25 USD (cap unknown)', 'Today 0.00 USD, 0 reviews (0 ok, 0 unread)', 'Last review: none yet', 'Balance left: unknown']) assert.ok(none.includes(x), x)
  // #2226 days left at pace: number, null (zero burn), and a bad value never prints infinity
  assert.ok(flat(fold(L({ ...full, credit: { ...credit, days_left_at_pace: 14 } }), 'credit').body).includes('Runs out in about 14.0 days at the last 24 h pace (estimate)'))
  for (const v of [null, undefined, Infinity]) { const b = flat(fold(L({ ...full, credit: { ...credit, days_left_at_pace: v } }), 'credit').body); assert.ok(b.includes('Runs out in: no estimate') && !b.includes('Infinity')) }
  assert.ok(flat(fold(L({ ...full, credit: { ...credit, last: { status: 'ok', at_local: '09:00', today: false } } }), 'credit').body).includes('Last review: ok at 09:00 (earlier day)'))
  assert.ok(flat(fold(L({ ...full, credit: { ...credit, snapshot_age_h: 30 } }), 'credit').body).includes('Balance snapshot is 30 h old (set by hand): refresh it (owner script 1951_credit_snapshot.py)'))   // #1951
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
  assert.deepEqual(fold(L({ ...full, topics: [] }), 'topics').body.map(b => b.text), ['No topics in the board config.'])
  const f = fold(L({ ...full, topics: undefined }), 'topics')
  assert.equal(f.body[0].text, 'No topic data.'); assert.equal(f.body[0].tone, 'unknown'); assert.equal(sum(f), 'אין נתוני נושאים')
})
t('1362: a stale or empty topic row is never green or red and never a bare question mark', () => {
  const rows = fold(L({ ...full, topics }), 'topics').body.filter(b => b.kind === 'topic')
  for (const r of rows.filter(r => /stale|no status/.test(r.status))) assert.equal(r.tone, 'unknown')
  assert.ok(!rows.some(r => /^\?$/.test(r.status)))
})
t('1464: missing credit data says so in words; no grant file is unknown, not zero', () => {
  assert.ok(flat(fold(L(full), 'credit').body).includes('No API credit data'))
  assert.equal(sum(fold(L(full), 'credit')), 'אין נתוני קרדיט')
  const f = fold(L({ ...full, credit: { lane: 'off', why: '', reviews: 0, spent: 0, grants: null, next_grant: null, next_in_days: null, warn: null } }), 'credit')
  assert.ok(flat(f.body).includes('No grant data')); assert.equal(sum(f), 'כבוי')
  assert.ok(flat(fold(L({ ...full, credit: { lane: 'off', why: '', reviews: 0, spent: 0, grants: [], warn: null } }), 'credit').body).includes('No grant is active'))
})
// ---- #2786: finished work, one state word, counts with their age, the 5h bar
const all = l => [...runs(l).map(r => [r.text, r.pill.text]), ...fold(l, 'agents').body.filter(r => r.kind === 'agent').map(r => [r.name, r.pill.text]), ...fold(l, 'work').body.filter(r => r.kind === 'pr').map(r => [r.text, r.pill.text])]
const words = (l, n) => [...new Set(all(l).filter(([name]) => new RegExp(`(#|-)${n}\\b`).test(name)).map(x => x[1]))]
const item = (n, state, pr) => ({ n, title: 't' + n, url: '', state, pr: pr ? { n: pr, url: '' } : null })
t('2786: merged or closed work is in neither Running now nor Agents (PC window and owner worker too)', () => {
  const b = { ...full, lanes: { issues: [] }, running: [], done: [700, 701], owner_workers: { rows: [{ name: 'owner-task-701', issue: 701, state: 'running' }], warn: '', usage_line: '' } }
  const l = L(b, [{ pane_name: 'issue-700', status: 'idle' }, { pane_name: 'owner-task-701', status: 'working' }, { pane_name: 'desk', status: 'idle' }])
  assert.deepEqual(runs(l), [])
  assert.deepEqual(fold(l, 'agents').body.filter(r => r.kind === 'agent').map(r => r.name), ['desk'])
  assert.ok(flat(fold(L(b, [{ pane_name: 'issue-700', status: 'blocked' }]), 'agents').body).includes('issue-700'), 'a window that waits for an answer stays')
})
t('2786: one item has the same state word in every section, for every state', () => {
  for (const state of ['running', 'review', 'ci', 'merging', 'owner', 'draft', 'blocked', 'conflict', 'ci-red']) {
    const b = { ...full, lanes: { issues: [700] }, running: [item(700, state, 55)], prs: state === 'running' ? [] : [{ n: 55, why: state, title: 'pr-700', url: '' }] }
    for (const status of ['working', 'idle']) {
      const w = words(L(b, [{ pane_name: 'issue-700', status }]), 700)
      assert.equal(w.length, 1, `${state}/${status}: ${w}`)
    }
  }
  const own = { ...full, lanes: { issues: [] }, running: [], owner_workers: { rows: [{ name: 'owner-task-701', issue: 701, state: 'running' }], warn: '', usage_line: '' } }
  assert.deepEqual(words(L(own, [{ pane_name: 'owner-task-701', status: 'working' }]), 701), ['running'])
  assert.deepEqual(words(L({ ...full, lanes: { issues: [700] }, running: [item(700, 'running')] }, [{ pane_name: 'issue-700', status: 'blocked' }]), 700), ['needs you'])
})
t('2786: a task with a window and a cloud worker counts once', () => {
  const l = L({ ...full, lanes: { issues: [700] }, running: [item(700, 'running')] }, [{ pane_name: 'issue-700', status: 'working' }])
  assert.equal(sum(fold(l, 'agents')), 'אחד רץ, 2 בסך הכול')
})
t('2786: PR counts use GitHub total, show the age of the data, and say the refresh time', () => {
  const b = { ...full, open_prs: 12, gh_age_min: 4, gh_at: now - 240, gh_at_local: '14:01', leave_min: 6 }
  const l = L(b)
  assert.equal(tile(l, 'prs').value, '12 / 12'); assert.deepEqual([tile(l, 'prs').label, tile(l, 'prs').sub], ['בקשות מיזוג', 'מוזגו / פתוחות'])
  assert.ok(sum(fold(l, 'work')).startsWith('12 בקשות מיזוג'))
  assert.ok(l.footer.text.includes('קריאת GitHub ב-14:01, לפני 4 דקות') && l.footer.text.includes('יוצאת תוך 6 דקות'), l.footer.text)
  assert.ok(l.footer.text.includes('לפני 4 דקות'), 'the age of the GitHub read stays in the footer')
  const old = tile(L({ ...b, prs: null, gh_age_min: 25 }), 'prs'); assert.deepEqual([old.value, old.sub], ['אין נתונים', 'מוזגו / פתוחות'])
})
t('2786: the 5h bar has a value, or the reason and since when', () => {
  const note = "Claude's usage reading carries no 5-hour figure, since 2027-01-01 09:00 or earlier."
  assert.ok(flat(fold(L({ ...full, usage: null, five_h_note: 'There is no usage file yet.' }), 'usage').body).includes('no usage file'))
  assert.ok(flat(fold(L(full), 'usage').body).includes('12%'))
})
t('2786: walk: no section of a board with no data shows undefined, NaN or null', () => {
  for (const b of [full, { at: now - 5, at_local: '14:05' }]) {
    const l = L(b, null)
    for (const part of [l.headline, l.tiles.map(x => [x.value, x.sub]), l.runNote, l.projects, l.footer, ...l.folds.map(f => [f.summary, f.body])])
      assert.ok(!/undefined|NaN|\bnull\b(?=[^,:\]}]*")/.test(flat(part)), flat(part))
  }
})
t('2786: the project row says how many workers run now', () => {
  const l = L({ ...full, lanes: { issues: [700, 701] }, running: [item(700, 'running'), item(701, 'ci', 55)], plan: { allowed: 10, busy: 2, express: 0, warn: true, stop: false } }, [])
  assert.deepEqual(l.projects[0].meta[0].text, '2 running')
})
t('2786: the credit pace and its estimate are on the first screen and are the only figure', () => {
  const pace = { status: 'behind', left: 66.4, per_day: 2.17, need_per_day: 3.02, days: 22, ends: '2027-01-29', unused: 18.6, runs_out_days: null, console_note: '2027-01-04' }
  const credit = { lane: 'on', why: '', reviews: 5, spent: 10, grants: [{ usd: 129, left: 129, expires: '2027-01-28 11:30', days_left: 21 }], balance: 99, cap: 229, spent_of_cap: 100, pace }
  const l = L({ ...full, credit }), txt = l.lines.map(x => x.text).join(' ')
  assert.equal(txt, 'בקצב הזה יישארו כ-$19 לא מנוצלים בסיום ב-29.1, הערכה'); assert.ok(!/[A-Za-z]/.test(txt.replace(/\$/g, '')), 'the line under the tiles is Hebrew')
  assert.equal(tile(l, 'credit').value, '$66'); assert.equal(tile(l, 'credit').sub, '$2 ליום')
  const f = flat(fold(l, 'credit').body); assert.ok(!f.includes('Balance left') && !f.includes('129'), f)
  assert.ok(L({ ...full, credit: { ...credit, pace: { ...pace, unused: null, runs_out_days: 4.2 } } }).lines.some(x => x.text === 'בקצב הזה הקרדיט נגמר בעוד כ-4.2 ימים, לפני 29.1, הערכה'))
  assert.ok(!/[()]/.test(txt), '#3474: no brackets in the Hebrew pace line (herdr mirrors only some of them)')
  assert.deepEqual(L(full).lines, [])
})
t('2786: ready to start and held are said apart', () => {
  assert.ok(flat(fold(L({ ...full, queue: { ...full.queue, ready: 8, held: 7 } }), 'work').body).includes('7 marked ready but held'))
})
t('2786: owner workers are said apart from the lanes; PRs not listed are named', () => {
  const l = L({ ...full, open_prs: full.prs.length + 1, lanes: { issues: [700] }, running: [item(700, 'running')], plan: { allowed: 8, busy: 1, express: 0 },
    owner_workers: { rows: [{ name: 'owner-task-701', issue: 701, state: 'running' }], warn: '', usage_line: '' } }, [])
  assert.ok(flat(fold(l, 'work').body).includes('1 more open, not listed here'))
})
t('2817: tiles grow with their text instead of spilling out', () => {
  const src = readFileSync(new URL('./main.js', import.meta.url), 'utf8')
  assert.ok(src.includes('["min_h", 76]') && !src.includes('["h", 76]') && src.includes('["min_w", 92]') && !src.includes('["w", 92]'), 'a tile grows with its text (#2862)')
})
t('2862: count tiles say what they count: PRs merged 24h / open now, Issues closed 24h / open now, "vs yesterday", "no data"', () => {
  const b = { ...full, open_prs: 13, merged: { last_age_s: 5, last24: 77, prev24: 70 }, issues_closed: { last24: 20, prev24: 25 }, queue: { ...full.queue, open: 31 } }
  const p = tile(L(b), 'prs'), i = tile(L(b), 'issues')
  assert.deepEqual([p.label, p.value, p.sub, p.trend], ['בקשות מיזוג', '77 / 13', 'מוזגו / פתוחות', '↑7 לעומת אתמול'])
  assert.deepEqual([i.label, i.value, i.sub, i.trend], ['משימות', '20 / 31', 'נסגרו / פתוחות', '↓5 לעומת אתמול'])
  assert.equal(tile(L({ ...b, merged: { last_age_s: 5, last24: 5, prev24: 5 } }), 'prs').trend, '= לעומת אתמול')
  const none = tile(L({ ...b, issues_closed: null }), 'issues'); assert.deepEqual([none.value, none.sub, none.tone], ['אין נתונים', 'נסגרו / פתוחות', 'unknown'])
  assert.equal(tile(L({ ...b, queue: { ...b.queue, open: null } }), 'issues').value, 'אין נתונים', 'a missing open count is no data, never a guess')
  assert.equal(tile(L({ ...b, merged: null }), 'prs').value, 'אין נתונים')
  assert.equal(tile(L(b), 'health').label, 'בריאות'); assert.equal(tile(L(b), 'health').value, '1')
})
t('2849: the owner-workers usage line shows once in the whole panel, with real hours or the words no hours data', () => {
  const line = 'owner workers: 0 started, no hours data, unknown of the week (today); 2 started, 1.5 h, 0.8 % of the week (7 days)'
  const l = L({ ...full, owner_workers: { rows: [], warn: '', usage_line: line } })
  assert.equal(flat(l).split('owner workers:').length - 1, 1, 'once'); assert.ok(!flat(l).includes('0.0 h'))
  assert.ok(flat(fold(l, 'usage').body).includes('1.5 h'))
})
t('2866: Lanes counts only new work against the cap; waiting / testing / other are one tile that says what it counts', () => {
  const plan = { allowed: 2, busy: 5, express: 1, warn: false, stop: false, kinds: { new: 3, waiting: 1, testing: 1, other: 0 } }
  const l = L({ ...full, plan }, []), lt = tile(l, 'lanes')
  assert.deepEqual([lt.value, lt.sub, lt.label], ['2/2', '+1 מהירים', 'מסלולים'], 'new work in the cap; the express lane is apart')
  assert.ok(!l.tiles.some(x => x.key === 'apart'), '#2967: the unclear Not new tile is gone (the Usage fold still says it in words)')
  const old = L({ ...full, plan: { allowed: 2, busy: 3, express: 0, warn: false, stop: false } }, [])
  assert.equal(tile(old, 'lanes').value, '3/2', 'an old board file without kinds keeps the old number')
  assert.ok(flat(fold(l, 'usage').body).includes('Lanes: 2 new of 2 allowed + 1 express; apart: 1 waiting, 1 testing, 0 other'), flat(fold(l, 'usage').body))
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
t('3470 the line under the tiles keeps its numbers readable through the view, and visual() is its own inverse on every layout string', async () => {
  const pace = { status: 'behind', left: 66.4, per_day: 2.17, need_per_day: 3.02, days: 22, ends: '2027-01-29', unused: 18.6, runs_out_days: null, console_note: '2027-01-04' }
  const l = L({ ...full, credit: { lane: 'on', why: '', reviews: 5, spent: 10, grants: [], balance: 99, cap: 229, spent_of_cap: 100, pace } })
  const drawn = visual(l.lines[0].text)
  assert.ok(drawn.includes('29.1') && drawn.includes('$19') && !drawn.includes('1.92') && !drawn.includes('91$'), drawn)
  for (const x of [l.lines[0].text, l.header.title, l.footer.text, ...l.tiles.flatMap(x => [x.label, x.value, x.sub, x.trend, x.age])]) assert.equal(visual(visual(x)), x, x)
})
console.log(`${n} board tests passed`)

// ---- #2413: no row of any issue list is a bare number
t('synthetic snapshot: no running / PR / ready / question row renders as a bare number (title missing says name not cached)', () => {
  const bare = /^#\d+$/
  const snap = { ...full, running: Array.from({ length: 9 }, (_, i) => ({ n: 300 + i, title: i % 2 ? '' : 'Name ' + i, url: '', state: 'running', pr: null })),
    prs: [{ n: 7, why: 'review', title: '', url: '' }, { n: 8, why: 'ci', title: 'Eight', url: '' }],
    queue: { ready: 3, open: 5, next: [{ n: 9, title: '', p: 'P1', url: '' }, { n: 10, title: 'Ten', p: null, url: '' }] } }
  const v = L(snap), texts = [...runs(v).map(x => x.text), v.projects[0].more]
  const work = fold(v, 'work').body.filter(b => b.kind === 'pr' || b.kind === 'issue').map(b => b.text)
  for (const x of [...texts, ...work]) { assert.ok(!bare.test(x) && !/^#\d+ /.test(x), 'name first: ' + x); assert.ok(/\(#\d+\)/.test(x), 'number after: ' + x) }
  assert.ok(texts.includes('name not cached (#301)') && work.includes('name not cached (#7)'))
})
