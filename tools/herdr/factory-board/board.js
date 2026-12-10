// factory board (#1119, #1233): read-only 'Calm rows'. layout(board, now, agents, ui) is PURE: it returns the blocks of the panel as data (text + a tone);
// main.js (the herdr-app view) only maps tones to theme tokens and draws them. Reads board.json (local file, written by board.py) and herdr's live agents().
// null / missing / older than STALE_S = unknown: the missing part says so in WORDS ('no PR data', tone 'unknown'), never a bare '?', never green or red;
// a stale board shows no old numbers at all. Links (#1233): a row carries `url` only when it is an https address; main.js draws it as a Link.
// Tones: need (amber) | run (blue) | done (green) | stuck (red) | quiet (waiting / grey pill) | unknown | plain | mute | dim.
export const STALE_S = 600

// #3470: herdr's text drawing does no bidi reordering, so the view orders Hebrew for display itself (right-to-left paragraph).
// Words with Hebrew letters are 'H', words with Latin letters or digits only are 'L' (kept as they are), a neutral word (/ , -> ...) between two L words is L, else H.
// The runs are laid out in reverse order; an H run is mirrored as a whole (word order + letters, brackets swapped, a vowel mark stays with its letter).
const MIRROR = { '(': ')', ')': '(', '[': ']', ']': '[', '{': '}', '}': '{', '<': '>', '>': '<' }
const flipH = (t) => { const cl = []; for (const c of Array.from(t)) { if (/[\u0591-\u05C7]/.test(c) && cl.length) cl[cl.length - 1] += c; else cl.push(c) }
  return cl.reverse().map((c) => MIRROR[c] || c).join('') }
// A word with Hebrew letters is split into Hebrew pieces and number / Latin pieces (כ-$19 -> 'כ-' + '$19'), so the number keeps its reading order (#3470 review).
const LATIN_PIECE = /[$#]?[0-9A-Za-z]+(?:[.,:\/%-][0-9A-Za-z]+)*%?/g
export function visual(text) {
  const items = []   // { t, k: 'H' | 'L' | 'N', glue: no space before it }
  for (const w of String(text == null ? '' : text).split(/\s+/).filter(Boolean)) {
    if (!/[\u0590-\u05FF]/.test(w)) { items.push({ t: w, k: /[A-Za-z0-9]/.test(w) ? 'L' : 'N', glue: false }); continue }
    let at = 0, first = true
    const put = (t, k) => { if (t) { items.push({ t, k, glue: !first }); first = false } }
    for (const m of w.matchAll(LATIN_PIECE)) { put(w.slice(at, m.index), 'H'); put(m[0], 'L'); at = m.index + m[0].length }
    put(w.slice(at), 'H')
  }
  items.forEach((it, i) => { if (it.k === 'N') { const a = items[i - 1] && items[i - 1].k, b = (items.slice(i + 1).find((x) => x.k !== 'N') || {}).k; it.k = a === 'L' && b === 'L' ? 'L' : 'H' } })
  const runs = []
  for (const it of items) { const r = runs[runs.length - 1]; if (r && r.k === it.k) r.t += (it.glue ? '' : ' ') + it.t; else runs.push({ k: it.k, t: it.t, glue: it.glue }) }
  let out = ''
  for (let i = runs.length - 1; i >= 0; i--) { const r = runs[i]; out += (out && !runs[i + 1].glue ? ' ' : '') + (r.k === 'H' ? flipH(r.t) : r.t) }
  return out
}

const pl = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`
const seg = (text, tone = 'plain', extra = {}) => ({ text, tone, ...extra })
const unk = text => seg(text, 'unknown')
const isN = x => typeof x === 'number' && Number.isFinite(x)
// #3398: Hebrew count words (1 = a fixed phrase, else the number and the plural)
const plh = (n, one, many) => n === 1 ? one : `${n} ${many}`
const lowerFirst = s => String(s).toLowerCase()
const FOLDS = [['needs', 'דורש אותך'], ['agents', 'סוכנים'], ['topics', 'נושאים'], ['work', 'עבודה'], ['usage', 'שימוש'], ['today', 'היום'], ['credit', 'קרדיט API'], ['history', 'היסטוריה']]
const DEFAULT_OPEN = { agents: true, topics: true }
// #2786: ONE word per state, for Running now, Agents and Work alike
const PR_PILL = { review: ['in review', 'run'], ci: ['waiting for CI', 'quiet'], merging: ['merging', 'done'], owner: ['owner OK', 'need'], draft: ['draft', 'quiet'],
  blocked: ['blocked', 'stuck'], conflict: ['conflict', 'stuck'], 'ci-red': ['CI red', 'stuck'] }
const RUN_PILL = { running: ['running', 'run'], ...PR_PILL }
const AGENT_PILL = { working: ['running', 'run', 0], blocked: ['needs you', 'need', 1], idle: ['waiting', 'quiet', 2], done: ['done', 'done', 3] }
// #2645: a PC agent row says in plain words what its state means (no row without a plain meaning)
const PC_MEANING = { working: 'working on a task now', idle: 'an open agent window, idle, waiting for its next task', blocked: 'stopped, waiting for an answer', done: 'finished its task' }
const MARK = { run: { kind: 'spin', tone: 'run' }, done: { kind: 'check', tone: 'done' }, need: { kind: 'dot', tone: 'need' },
  stuck: { kind: 'glyph', glyph: '!', tone: 'stuck' }, quiet: { kind: 'dot', tone: 'quiet' }, unknown: { kind: 'dot', tone: 'unknown' } }
const LANE_HE = { on: 'פועל', off: 'כבוי', 'not built': 'לא נבנה', 'credit used up': 'הקרדיט נגמר', 'key problem': 'בעיית מפתח' }, PACE_HE = { behind: 'בפיגור', ahead: 'מקדים', 'on pace': 'בקצב' }
const laneHe = x => LANE_HE[x] || x, paceHe = x => PACE_HE[x] || x
const pill = (text, tone) => ({ text, tone })
const link = u => typeof u === 'string' && u.startsWith('https://') ? u : null
const cut = (s, n) => { s = String(s || '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1) + '…' : s }
// #2413: name first, number after; a missing title says so, never a bare number
const nameOf = (n, title, max = 48) => `${cut(title, max) || 'name not cached'} (#${n})`
const issueUrl = (b, n) => link(b && typeof b.repo_url === 'string' && b.repo_url ? `${b.repo_url}/issues/${n}` : '')
// one short English line out of a raw question message: no link, no hash/code line, no Hebrew (the app draws it reversed); first usable line, cut at 80.
// skipHebrew: a line with any Hebrew letter is skipped whole (the Hebrew question text: its Latin bits are fragments, not a sentence). '' = nothing usable.
const hasWord = l => (l.match(/[A-Za-z]/g) || []).length >= 3
export function shortQuestion(raw, skipHebrew = false) {
  for (const line of String(raw || '').split(/\r?\n/)) {
    if (/[0-9a-f]{12,}/i.test(line) || /^\s*merge.ok\b/i.test(line) || (skipHebrew && /[\u0590-\u05ff]/.test(line))) continue
    const l = line.replace(/https?:\/\/\S+/g, ' ').replace(/[^\x20-\x7e]/g, ' ').replace(/^\s*(QUESTION|Q)\s*:\s*/i, '').replace(/\s+/g, ' ').trim()
    if (hasWord(l)) return l.length > 80 ? l.slice(0, 79) + '…' : l
  }
  return ''
}
// #1233: a Needs-you row = ONE line of what it asks + a link that opens the question. owner_qs text is the Hebrew question, en its English original,
// title the issue the window names, merge a merge-OK question (Hebrew by design). Order: English original, merge OK + title, the Hebrew text's Latin-free
// lines (never fragments), 'Question about #N title', 'A question from #N', 'A question waits'.
function questionRow(x) {
  const w = x && typeof x.window === 'string' ? x.window : ''
  const title = x && typeof x.title === 'string' ? cut(x.title, 40) : ''
  const url = link(x && x.url)
  const nn = (w.match(/#?(\d+)$/) || [])[1]
  const ref = nn ? `#${nn}` : w
  let line = shortQuestion(x && x.en)
  if (!line && x && x.merge) line = `Merge OK for ${nn ? nameOf(nn, title, 40) : [title, ref].filter(Boolean).join(' ')}`.trim()
  if (!line) line = shortQuestion(x && x.text, true)
  if (line) return { kind: 'question', mark: MARK.need, text: line, from: w && !(x && x.merge) ? `from ${w}` : '', url }
  if (title) return { kind: 'question', mark: MARK.need, text: `Question about ${nn ? nameOf(nn, title, 40) : title}`, from: '', url }
  return { kind: 'question', mark: MARK.need, text: w ? `A question from ${w}` : 'A question waits', from: '', url }
}
// an agent's name: the first label that is not a bare tab number (herdr names unnamed tabs 1, 2, 3 ...); only a number reads 'agent N'
function agentName(a) {
  const base = v => String(v || '').split(/[\\/]/).filter(Boolean).pop() || ''
  const c = [a && a.pane_name, a && a.title, a && a.tab_name, a && a.name, a && a.label, a && a.agent, base(a && a.cwd)].map(x => String(x == null ? '' : x).trim()).filter(Boolean)
  return c.find(x => !/^\d+$/.test(x)) || (c[0] ? `agent ${c[0]}` : 'agent')
}
const count = (n, one, many) => n == null ? unk(`no ${one} data`) : seg(pl(n, one, many), n === 0 ? 'dim' : 'plain')

// a local terminal named for an issue (issue-12, remote-31, review-9, worker #44, #7 fix) links to that issue; any other name is not a link.
// Word boundaries (#1233 review): 'plane 7' or 'v2issue 3' is not a lane / issue name, and 'issue-12x' names no number
const NAMED_ISSUE = /\b(?:issue|review|intake|remote|worker|lane|owner-task|run)[-\/ #]*(\d+)\b|#(\d+)\b/i
const issueNamed = name => { const k = NAMED_ISSUE.exec(name); return k ? +(k[1] || k[2]) : null }
// -- the agents: herdr's live list + one row per cloud lane (titles and links from the board's `running`). null = unknown (no guess)
function agentRows(agents, lanes, b, states) {
  if (!Array.isArray(agents) || lanes == null) return null
  const run = new Map((Array.isArray(b.running) ? b.running : []).map(r => [r.n, r]))
  const done = new Set(Array.isArray(b.done) ? b.done : [])
  // #2786: a window named for finished work is not listed (one that waits for an answer stays)
  const rows = agents.filter(a => !(done.has(issueNamed(agentName(a))) && !(a && a.status === 'blocked'))).map(a => {
    const name = agentName(a), n = issueNamed(name), own = AGENT_PILL[a && a.status], s = states.get(n)
    const m = s ? [s[0], s[1], s[1] === 'run' ? 0 : 1] : own
    const url = n ? issueUrl(b, n) : null
    // #1233 PC check of #1361: a row without a link says why (a PC session whose name carries no issue number has nothing to open)
    return { kind: 'agent', n, name, project: n && run.has(n) ? run.get(n).project || null : null, pill: m ? pill(m[0], m[1]) : pill('unknown', 'unknown'), rank: m ? m[2] : 4, where: 'this PC', title: s ? 'the window of this task' : PC_MEANING[a && a.status] || 'status not known', url, nolink: url ? '' : n ? 'no repository address, so no link' : 'not tied to an issue, so no link' }
  })
  for (const n of lanes.issues || []) {
    const r = run.get(n)
    const m = states.get(n) || RUN_PILL.running   // #2645: a lane parked on CI or a review shows that word, not 'running'
    rows.push({ kind: 'agent', n, name: `worker #${n}`, project: (r && r.project) || null, pill: pill(m[0], m[1]), rank: m[1] === 'run' ? 0 : 1, where: 'cloud', title: cut(r && r.title, 48), url: link(r && (r.pr && r.pr.url || r.url)) || issueUrl(b, n), nolink: '' })
  }
  return rows.map((r, i) => [r, i]).sort((a, b) => a[0].rank - b[0].rank || a[1] - b[1]).map(x => x[0])
}

function trend(today, yest) { return today > yest ? `עלייה מ-${yest}` : today < yest ? `ירידה מ-${yest}` : 'כמו אתמול' }

function headlineOf(b) {   // #2645: the headline counts only what the owner must act on (questions); agent alarms are a separate line (`note`)
  const q = b.owner_q, A = Array.isArray(b.alarms) ? b.alarms.length + (b.main_ci === 'fail' ? 1 : 0) : 0
  const note = A ? `${plh(A, 'התראת סוכן אחת', 'התראות סוכנים')}: לא עבורך, הסוכנים מטפלים בהן` : ''
  if (!isN(q)) return { text: 'אין נתוני שאלות', tone: 'unknown', answer: null, note }
  const first = Array.isArray(b.owner_qs) && b.owner_qs[0] && typeof b.owner_qs[0].url === 'string' ? b.owner_qs[0].url : ''
  return { text: q === 0 ? 'שום דבר לא מחכה לך' : q === 1 ? 'שאלה אחת מחכה לך' : `${q} שאלות מחכות לך`, tone: q > 0 ? 'need' : 'plain',
    answer: q > 0 && first.startsWith('https://') ? first : null, note }
}

// #2786: the API credit in two sentences: what is left and the pace, then where that pace ends. All from the runner's own pace calculation.
function paceLines(p) {
  const day = d => `${+d.slice(8, 10)}.${+d.slice(5, 7)}`
  const end = isN(p.runs_out_days) ? `At this pace it runs out in about ${p.runs_out_days.toFixed(1)} days, before ${day(p.ends)} (estimate).`
    : `At this pace about $${Math.round(p.unused)} is unused when it ends on ${day(p.ends)} (estimate).`
  return [{ kind: 'line', text: `API credit: $${Math.round(p.left)} left. Spent $${p.per_day.toFixed(2)} in 24 h, needs $${p.need_per_day.toFixed(2)} a day: ${p.status}.`, tone: p.status === 'behind' ? 'need' : 'plain' },
    { kind: 'line', text: end, tone: 'plain' },
    ...(p.console_note ? [{ kind: 'line', text: `Based on the Console numbers noted on ${day(p.console_note)}, minus our own spend log since.`, tone: 'mute' }] : [])]
}
// #2967: under the tiles only what no tile says: where the credit pace ends. Workers and credit-left sentences repeated the Lanes and Credit tiles and are gone.
function summaryLines(b) {
  const c = b.credit && b.credit.pace   // #3470: in Hebrew
  const day = d => `${+d.slice(8, 10)}.${+d.slice(5, 7)}`
  return c ? [{ text: isN(c.runs_out_days) ? `בקצב הזה הקרדיט נגמר בעוד כ-${c.runs_out_days.toFixed(1)} ימים, לפני ${day(c.ends)} (הערכה)` : `בקצב הזה יישארו כ-$${Math.round(c.unused)} לא מנוצלים בסיום ב-${day(c.ends)} (הערכה)`, tone: 'plain' }] : []
}

// #1802: the top of the board is six tiles (value + short label + small sub / trend), no sentences. Research: docs/agents/dashboard-practices.md.
// Red (tone 'stuck') only for a problem; a missing value is the word 'n/a' in the unknown tone, never green or red.
const openCount = b => isN(b.open_prs) ? b.open_prs : b.prs.length   // GitHub's own total, both repositories
function tilesOf(b) {
  const q = b.owner_q, A = Array.isArray(b.alarms) ? b.alarms.length : null
  const need = isN(q) ? q : null   // #2645: only owner questions; agent alarms are counted in the Needs fold, apart
  const u = b.usage, week = u && isN(u.week) ? u.week : null, p = b.plan, T = b.today, C = b.credit
  const na = { value: 'אין', tone: 'unknown' }
  const tile = (key, label, o) => ({ key, label, sub: '', subTone: 'mute', trend: '', pct: null, spark: null, opens: null, url: null, ...o })
  const needsT = tile('needs', 'דורש אותך', need == null ? na : { value: String(need), tone: need > 0 ? 'stuck' : 'plain', opens: need > 0 ? 'needs' : null, url: need > 0 ? headlineOf(b).answer : null })
  const weekT = tile('week', 'שבוע', week == null ? { ...na, opens: 'usage' } : { value: `${week}%`, tone: 'plain', pct: week, sub: isN(p && p.projected) ? `→ ${p.projected}%` : '', opens: 'usage' })   // usage is never red (#1116)
  const busy = p && isN(p.busy) ? p.busy : null
  const K = p && p.kinds ? p.kinds : null   // #2866: the cap covers new work only; express lanes are inside `new` and said apart
  const ex = p && isN(p.express) ? p.express : 0
  const lanesT = tile('lanes', 'מסלולים', !p || busy == null || !isN(p.allowed) ? na : { value: `${K ? Math.max(0, K.new - ex) : busy}/${p.allowed}`, tone: p.warn ? 'need' : 'plain', sub: b.frozen === true ? 'קפוא' : p.stop ? 'עצור' : ex > 0 ? `+${ex} מהירים` : '', subTone: b.frozen === true || p.stop ? 'need' : 'mute' })
  const m = b.merged && isN(b.merged.last24) ? [b.merged.last24, isN(b.merged.prev24) ? b.merged.prev24 : null] : null   // #2967: no history = no 'vs yesterday'
  const vs = (a, p) => p == null ? '' : `${a > p ? `↑${a - p}` : a < p ? `↓${p - a}` : '='} לעומת אתמול`   // #2862: the arrow compares with the 24 h before, never the open number
  const nodata = { value: 'אין נתונים', tone: 'unknown' }
  const prsT = tile('prs', 'בקשות מיזוג', m && Array.isArray(b.prs) ? { value: `${m[0]} / ${openCount(b)}`, tone: 'plain', sub: 'מוזגו / פתוחות', trend: vs(m[0], m[1]) } : { ...nodata, sub: 'מוזגו / פתוחות' })
  const ic = b.issues_closed, io = b.queue && isN(b.queue.open) ? b.queue.open : null
  const issuesT = tile('issues', 'משימות', ic && isN(ic.last24) && io != null ? { value: `${ic.last24} / ${io}`, tone: 'plain', sub: 'נסגרו / פתוחות', trend: vs(ic.last24, isN(ic.prev24) ? ic.prev24 : null) } : { ...nodata, sub: 'נסגרו / פתוחות' })
  const bal = C && isN(C.balance) ? C.balance : null, bad = C && (C.lane === 'credit used up' || C.lane === 'key problem')
  const P = C && C.pace
  const creditT = tile('credit', 'קרדיט', P ? { value: `$${Math.round(P.left)}`, tone: bad ? 'stuck' : 'plain', sub: `$${Math.round(P.per_day)} ליום`, opens: 'credit' } : bal == null ? na : { value: `$${Math.round(bal)}`, tone: bad ? 'stuck' : 'plain', sub: isN(C.today_usd) ? `$${C.today_usd.toFixed(2)} היום` : '', opens: 'credit' })
  const ciT = tile('ci', 'בדיקות ראשי', b.main_ci === 'pass' ? { value: 'עבר', tone: 'plain' } : b.main_ci === 'fail' ? { value: 'נכשל', tone: 'stuck', sub: b.main_ci_run ? String(b.main_ci_run) : '', opens: 'needs' } : b.main_ci === 'running' ? { value: 'רץ', tone: 'plain' } : na)
  return [needsT, weekT, lanesT, prsT, issuesT, creditT, ciT]
}

// #1413: agents are counted per project: a cloud lane or a PC agent named for an issue counts for the project of that issue (board.py `running[].project`);
// a PC agent tied to no issue (or no known project) counts on the first row, the default project. A second project shows as its own row.
function projectsOf(b, rows, run) {   // #2867: run = runningOf(); each running task sits under the card of its project
  const tasks = run && run.all ? run.all.concat(run.owners) : null
  const names = new Set((Array.isArray(b.projects) ? b.projects : []).map(p => p.name))
  return (Array.isArray(b.projects) ? b.projects : []).map((p, i) => {
    const meta = [], first = i === 0
    const mine = rows ? rows.filter(r => r.project === p.name || (first && !r.project)) : null
    const R = mine ? runCount(mine) : null
    const own = tasks ? tasks.filter(t => t.project === p.name || (first && !names.has(t.project))) : null
    if (own) meta.push(seg(`${own.length} running`, own.length > 0 ? 'plain' : 'mute'))
    if (p.issues != null) meta.push(seg(`${p.issues} open`, p.issues > 0 ? 'plain' : 'mute'))
    else if (first) meta.push(unk('no issue data'))
    // #1782: no PR or agent count here: the glance row, Work fold and Running now show them once
    let pillv, tip = null
    if (first) {
      const q = b.owner_q
      if (isN(q) && q > 0) meta.push(seg(pl(q, 'question'), 'need', { bold: true }))
      if (isN(q) && q > 0) pillv = pill('needs you', 'need')
      else if (b.moving === 'red') {
        pillv = pill('stuck', 'stuck')
        const age = b.merged && isN(b.merged.last_age_s) ? `for ${Math.round(b.merged.last_age_s / 60)}m` : 'seen'
        const wait = (b.prs || []).filter(x => ['review', 'ci', 'merging'].includes(x.why)).map(x => nameOf(x.n, x.title, 30))
        tip = `no merge ${age}, ${pl((b.prs || []).length, 'PR')} waiting${wait.length ? ` (ready to merge: ${wait.slice(0, 5).join(', ')})` : ''}`
      } else if (R > 0) pillv = pill('running', 'run')
      else if (q == null && b.moving == null) pillv = pill('unknown', 'unknown')
      else pillv = pill('waiting', 'quiet')
    } else pillv = p.prs == null ? pill('unknown', 'unknown') : R > 0 ? pill('running', 'run') : pill('waiting', 'quiet')
    if (!tip && pillv.text === 'waiting') tip = 'no agent is working on this project right now'   // #2645: a row says what it means
    return { name: String(p.name), kind: String(p.kind || ''), pill: pillv, mark: MARK[pillv.tone], tip, meta, rows: own ? own.slice(0, 6) : [],
      more: own && own.length > 6 ? `${own.length - 6} more running: ${own.slice(6).map(x => x.text).join('; ')}` : '' }
  })
}

function foldBodies(b, rows, now, hist) {
  const head = text => ({ kind: 'sub', text })
  const none = text => ({ kind: 'none', text })
  // Needs you
  const q = b.owner_q, M = b.alarms
  const nBody = []   // #1782: an empty part is not drawn (no 'None.')
  if (q !== 0) { nBody.push(head('Questions for you'))
    if (q == null || !Array.isArray(b.owner_qs)) nBody.push({ kind: 'line', text: 'No question data.', tone: 'unknown' })
    else for (const x of b.owner_qs) nBody.push(questionRow(x)) }
  const ciRed = b.main_ci === 'fail'   // #2645: a red main CI is one more agent alarm, with its check and its action
  const nA = M == null ? null : M.length + (ciRed ? 1 : 0)
  if (M == null || nA) { nBody.push(head('Agent alarms (the agents handle these; not questions for you)'))
    if (M == null) nBody.push({ kind: 'line', text: 'No alarm data.', tone: 'unknown' })
    else { for (const a of M) nBody.push(alarmRow(a, b)); if (ciRed) nBody.push(ciRow(b)) } }
  const needsSummary = [q == null ? unk('אין נתוני שאלות') : seg(plh(q, 'שאלה אחת', 'שאלות'), q === 0 ? 'dim' : 'need'), seg(', ', 'mute'),
    nA == null ? unk('אין נתוני התראות') : seg(plh(nA, 'התראת סוכן אחת', 'התראות סוכנים'), nA ? 'stuck' : 'dim')]
  // Agents
  const R = rows ? runCount(rows) : null
  const aBody = rows == null ? [{ kind: 'line', text: 'No agent data.', tone: 'unknown' }] : rows.length ? rows : [none('No agents.')]
  const agentsSummary = rows == null ? [unk('אין נתוני סוכנים')] : [seg(R === 1 ? 'אחד רץ' : `${R} רצים`, R === 0 ? 'dim' : 'plain'), seg(', ', 'mute'), seg(`${rows.length} בסך הכול`)]
  // Topics (#1362): the owner-chosen rows: a status in words + a link; a stale or empty topic says so (board_topics.py builds the text and tone)
  const T_ = Array.isArray(b.topics) ? b.topics.filter(x => x && typeof x === 'object' && typeof x.title === 'string') : null
  const tBody_ = T_ == null ? [{ kind: 'line', text: 'No topic data.', tone: 'unknown' }] : T_.length ? T_.map(x => ({ kind: 'topic', title: x.title, status: String(x.status || 'no status'), tone: x.stale || !x.status ? 'unknown' : x.tone || 'plain', url: link(x.url) })) : [none('No topics in the board config.')]
  const stale_ = T_ ? T_.filter(x => x.stale).length : 0, need_ = T_ ? T_.filter(x => x.needs_owner).length : 0
  const topicsSummary = T_ == null ? [unk('אין נתוני נושאים')] : [seg(plh(T_.length, 'נושא אחד', 'נושאים'), T_.length ? 'plain' : 'dim'), ...(stale_ ? [seg(', ', 'mute'), seg(`${stale_} ישנים`, 'unknown')] : []), ...(need_ ? [seg(', ', 'mute'), seg(need_ === 1 ? 'אחד דורש אותך' : `${need_} דורשים אותך`, 'need')] : [])]
  // Work
  const prs = b.prs, Q = b.queue
  const wBody = [head('Pull requests')]
  if (prs == null) wBody.push({ kind: 'line', text: 'No pull request data.', tone: 'unknown' })
  else if (!prs.length) wBody.push(none('No open PRs.'))
  else {
    for (const w of Object.keys(PR_PILL)) { const c = prs.filter(p => p.why === w).length; if (c) wBody.push({ kind: 'prstate', text: `${c} ${PR_PILL[w][0]}`, tone: PR_PILL[w][1] }) }
    if (openCount(b) > prs.length) wBody.push(none(`${openCount(b) - prs.length} more open, not listed here (the game repository).`))
    for (const p of prs) { const m = PR_PILL[p.why] || ['unknown', 'unknown']; wBody.push({ kind: 'pr', text: nameOf(p.n, p.title, 60), pill: pill(m[0], m[1]), url: link(p.url) }) }
  }
  wBody.push(head('Next ready issues'))
  if (Q == null) wBody.push({ kind: 'line', text: 'No queue data.', tone: 'unknown' })
  else {
    if (!Q.ready) wBody.push(none('No issue is ready to start.'))
    ;(Q.next || []).slice(0, 4).forEach((x, i) => wBody.push({ kind: 'issue', rank: i + 1, text: nameOf(x.n, x.title, 60), p: x.p ?? null, url: link(x.url) }))
    wBody.push({ kind: 'more', text: `${Math.max(0, Q.ready - Math.min(4, (Q.next || []).length))} more ready to start${isN(Q.held) && Q.held ? `, ${Q.held} marked ready but held` : ''}${isN(Q.open) ? `, ${Q.open} open in all` : ''}` })
  }
  const workSummary = [prs == null ? unk('אין נתוני בקשות מיזוג') : seg(plh(openCount(b), 'בקשת מיזוג אחת', 'בקשות מיזוג'), openCount(b) ? 'plain' : 'dim'), seg(', ', 'mute'),
    Q == null ? unk('אין נתוני תור') : seg(`${Q.ready} מוכנות להתחלה`, Q.ready ? 'plain' : 'dim')]
  // Usage
  const u = b.usage, five = u && isN(u.five_h) ? u.five_h : null, week = u && isN(u.week) ? u.week : null
  const meter = (label, pct, reset) => ({ kind: 'meter', label, pct, text: pct == null ? 'no data' : `${pct}%`, tone: pct == null ? 'unknown' : 'plain',
    reset: pct == null || !reset ? '' : `resets ${reset}`, resetTone: 'mute' })   // no reset time: no line (never a bare '?')
  const uBody = [meter('Claude 5 hours', five, u && u.five_h_reset), meter('Week', week, u && u.week_reset)]
  if (five == null && typeof b.five_h_note === 'string') uBody.splice(1, 0, { kind: 'line', text: b.five_h_note, tone: 'unknown' })   // #2786
  if (u && isN(u.read_age_min)) uBody.push({ kind: 'line', text: u.read_age_min > 30 ? `These numbers have not changed since ${u.read_at_local} (${u.read_age_min} min): check the usage panel if work is running.` : `Numbers last changed at ${u.read_at_local}, ${u.read_age_min} min ago.`, tone: u.read_age_min > 30 ? 'need' : 'mute' })
  else if (u) uBody.push({ kind: 'line', text: 'The time the numbers were read is not known.', tone: 'unknown' })
  if (b.plan && isN(b.plan.allowed)) {
    const rule = (String(b.plan.reason || '').match(/rule:\s*([^|]+)/) || [])[1]
    const K = b.plan.kinds, ex = isN(b.plan.express) ? b.plan.express : 0
    uBody.push({ kind: 'line', text: `Lanes: ${K ? `${Math.max(0, K.new - ex)} new` : `${isN(b.plan.busy) ? b.plan.busy : 'unknown'} working`} of ${b.plan.allowed} allowed${ex > 0 ? ` + ${ex} express` : ''}${K ? `; apart: ${K.waiting} waiting, ${K.testing} testing, ${K.other} other` : ''}${b.plan.warn ? ' (differs: check why)' : ''}${b.plan.stop ? '. The governor has stopped new work (usage limit).' : rule ? `. Why: ${rule.trim()}.` : ''}${isN(b.plan.projected) ? ` Week projected at ${b.plan.projected}%.` : ''}`, tone: 'plain' })
  }
  if (b.owner_workers && b.owner_workers.usage_line) uBody.push({ kind: 'line', text: b.owner_workers.usage_line, tone: 'plain' })   // #2654 owner workers: daily and weekly sums
  const usageSummary = [five == null ? unk('5 שעות: אין נתונים') : seg(`5 שעות ${five}%`), seg(', ', 'mute'), week == null ? unk('שבוע: אין נתונים') : seg(`שבוע ${week}%`)]
  // Today
  const T = b.today, pair = k => T && Array.isArray(T[k]) && isN(T[k][0]) && isN(T[k][1]) ? T[k] : null
  const stat = (label, k) => { const p = pair(k); return p ? { kind: 'stat', label, value: String(p[0]), trend: trend(p[0], p[1]), tone: 'plain' } : { kind: 'stat', label, value: 'no data', trend: '', tone: 'unknown' } }
  const tBody = [head('Today, against yesterday'), stat('Merged PRs', 'merged'), stat('Runs started', 'started'), stat('Blocked', 'blocked'), stat('Tests failed', 'tests_failed')]
  const m = pair('merged')
  const todaySummary = m ? [seg(`${m[0]} מוזגו`), seg(', ', 'mute'), seg(trend(m[0], m[1]), 'mute')] : [unk('אין נתוני מיזוג')]
  // API credit (#1464): lane state, estimated spend, estimated left per grant (expiry in Israel time, days left), next grant, unused warning. All numbers are local ESTIMATES.
  const C = b.credit, LANE_TONE = { on: 'done', off: 'quiet', 'not built': 'quiet', 'credit used up': 'need', 'key problem': 'stuck' }
  const cBody = []
  let creditSummary
  if (!C || typeof C !== 'object' || typeof C.lane !== 'string') { cBody.push({ kind: 'line', text: 'No API credit data.', tone: 'unknown' }); creditSummary = [unk('אין נתוני קרדיט')] }
  else {
    cBody.push({ kind: 'line', text: `Review lane: ${C.lane}${C.why ? ` (${C.why})` : ''}`, tone: LANE_TONE[C.lane] || 'plain' })
    cBody.push({ kind: 'line', text: `${pl(isN(C.reviews) ? C.reviews : 0, 'review')} done, about ${isN(C.spent) ? C.spent.toFixed(2) : '0.00'} USD spent (estimate) since the log began`, tone: 'plain' })
    if (C.pace) cBody.push(...paceLines(C.pace))
    // #1772: spend as x / y, today, reviews ok / unread, last review, total balance (unknown in words when there is no grant file)
    if (!C.pace) cBody.push({ kind: 'line', text: isN(C.cap) ? `Credit spent ${(isN(C.spent_of_cap) ? C.spent_of_cap : 0).toFixed(2)} / ${C.cap.toFixed(0)} USD` : `Credit spent ${(isN(C.spent) ? C.spent : 0).toFixed(2)} USD (cap unknown)`, tone: isN(C.cap) ? 'plain' : 'unknown' })
    const tok = isN(C.today_ok) ? C.today_ok : 0, tun = isN(C.today_unread) ? C.today_unread : 0
    cBody.push({ kind: 'line', text: `Today ${(isN(C.today_usd) ? C.today_usd : 0).toFixed(2)} USD, ${pl(tok + tun, 'review')} (${tok} ok, ${tun} unread)`, tone: 'plain' })
    cBody.push({ kind: 'line', text: C.last && typeof C.last === 'object' ? `Last review: ${C.last.status} at ${C.last.at_local}${C.last.today === false ? ' (earlier day)' : ''}` : 'Last review: none yet', tone: C.last ? (C.last.status === 'ok' ? 'plain' : 'need') : 'mute' })
    if (!C.pace) cBody.push({ kind: 'line', text: isN(C.balance) ? `Balance left: about ${C.balance.toFixed(2)} USD${isN(C.next_refill_days) ? `, refill in ${pl(C.next_refill_days, 'day')}` : ''} (estimate)` : 'Balance left: unknown (no budget file ~/.oren/credit_budget.json)', tone: isN(C.balance) ? 'plain' : 'unknown' })
    // #2226: time until empty at the last 24 h pace; no balance, zero or missing burn = plain no-estimate text, never infinity
    if (!C.pace && isN(C.balance)) cBody.push({ kind: 'line', text: isN(C.days_left_at_pace) && isFinite(C.days_left_at_pace) ? `Runs out in about ${C.days_left_at_pace.toFixed(1)} days at the last 24 h pace (estimate)` : 'Runs out in: no estimate (no spend in the last 24 h)', tone: 'plain' })
    if (!C.pace && isN(C.balance) && isN(C.snapshot_age_h)) cBody.push({ kind: 'line', text: `Balance snapshot is ${C.snapshot_age_h} h old (set by hand)${C.snapshot_age_h > 24 ? ': refresh it (owner script 1951_credit_snapshot.py)' : ''}`, tone: C.snapshot_age_h > 24 ? 'need' : 'mute' })
    if (C.pace) { /* one figure only: no second set of grant numbers */ }
    else if (!Array.isArray(C.grants)) cBody.push({ kind: 'line', text: 'No grant data (local file ~/.oren/api_credit.json).', tone: 'unknown' })
    else if (!C.grants.length) cBody.push(none('No grant is active.'))
    else for (const g of C.grants) cBody.push({ kind: 'line', text: `About ${g.left.toFixed(2)} of ${g.usd.toFixed(0)} USD left (estimate), ends ${g.expires} Israel time, ${pl(g.days_left, 'day')} left`, tone: g.left > 0 ? 'plain' : 'need' })
    if (!C.pace && Array.isArray(C.grants) && typeof C.next_grant === 'string') cBody.push({ kind: 'line', text: `Next grant: ${C.next_grant}${isN(C.next_in_days) ? ` (in ${pl(C.next_in_days, 'day')})` : ''}`, tone: 'plain' })
    if (!C.pace && typeof C.warn === 'string' && C.warn) cBody.push({ kind: 'line', text: C.warn, tone: 'need' })
    cBody.push({ kind: 'line', text: 'Estimates from local logs. The real balance is on the Console billing page (console.anthropic.com, Settings, Billing).', tone: 'mute' })
    const left = Array.isArray(C.grants) ? C.grants.reduce((a, g) => a + g.left, 0) : null
    creditSummary = C.pace ? [seg(laneHe(C.lane), LANE_TONE[C.lane] === 'stuck' ? 'stuck' : 'plain'), seg(', ', 'mute'), seg(`$${Math.round(C.pace.left)} נשארו`), seg(', ', 'mute'), seg(paceHe(C.pace.status), C.pace.status === 'behind' ? 'need' : 'plain')] : [seg(laneHe(C.lane), LANE_TONE[C.lane] === 'stuck' ? 'stuck' : 'plain'), ...(left == null ? [] : [seg(', ', 'mute'), seg(`~${left.toFixed(0)} דולר נשארו`)]), ...(C.warn ? [seg(', ', 'mute'), seg('עלול לפוג בלי שימוש', 'need')] : [])]
  }
  // History (#1413, #3402: the 24 h strip from the journal samples): closed by default; ‹ › buttons move back and forward by clicks; ui.hist = how many points back from the newest (0 = newest)
  const H = Array.isArray(b.history) ? b.history : null
  const hi = H && H.length ? Math.max(0, Math.min(H.length - 1, isN(hist) ? hist : 0)) : 0
  const hBody = [head('Board history')], pt = H && H.length ? H[H.length - 1 - hi] : null
  if (H == null) hBody.push({ kind: 'line', text: 'No history data.', tone: 'unknown' })
  else if (!pt) hBody.push(none('No history yet.'))
  else {
    hBody.push({ kind: 'nav', text: `${pt.at_local}${hi === 0 ? ' (latest)' : ` (${hi} back)`}`, back: hi < H.length - 1, fwd: hi > 0 })
    const f = (label, v, suffix = '') => hBody.push({ kind: 'line', text: `${label}: ${v == null ? 'no data' : v + suffix}`, tone: v == null ? 'unknown' : 'plain' })
    f('Most workers', pt.running); f('Lanes allowed', pt.allowed); f('Could start', pt.can_start); f('Blocked', pt.blocked); f('Merged', pt.merges)   // #3402: the journal's samples, 15 min per point; null = no data
    if (pt.problem === 1) hBody.push({ kind: 'line', text: 'A problem was open', tone: 'need' })
  }
  const historySummary = H == null ? [unk('אין נתוני היסטוריה')] : [seg(plh(H.length, 'נקודה אחת', 'נקודות'), H.length ? 'plain' : 'dim')]
  return { needs: [needsSummary, nBody], agents: [agentsSummary, aBody], topics: [topicsSummary, tBody_], work: [workSummary, wBody], usage: [usageSummary, uBody], today: [todaySummary, tBody], credit: [creditSummary, cBody], history: [historySummary, hBody] }
}

// #2786: issue number -> [word, tone] of every item on the board; a PC window waiting for an answer makes the item 'needs you' everywhere
function statesOf(b, agents) {
  const m = new Map()
  for (const x of ownerRows(b)) m.set(+x.issue, x.state === 'parked' ? ['parked', 'quiet'] : RUN_PILL.running)
  for (const r of Array.isArray(b.running) ? b.running : []) m.set(r.n, RUN_PILL[r.state] || RUN_PILL.running)
  for (const a of Array.isArray(agents) ? agents : []) {
    const n = issueNamed(agentName(a))
    if (a && a.status === 'blocked' && m.has(n)) m.set(n, ['needs you', 'need'])
  }
  return m
}
const ownerRows = b => b.owner_workers && Array.isArray(b.owner_workers.rows) ? b.owner_workers.rows.filter(x => x.state !== 'merged' && x.state !== 'closed') : []   // #2654: owner workers: own rows, not lanes
const runCount = rows => new Set(rows.filter(r => r.pill.tone === 'run').map(r => r.n || r)).size   // one task with a window and a cloud worker counts once
// #1233 owner round: the running tasks (cloud lanes) on the first screen: '#n title', a state pill, a link (the PR once there is one). Six rows, then 'N more running'.
function runningOf(b, states) {
  const r = b.running
  const done = new Set(Array.isArray(b.done) ? b.done : [])
  const ow = ownerRows(b).filter(x => !done.has(+x.issue))
  const word = (n, fallback) => states.get(n) || fallback
  if (!Array.isArray(r)) return { title: 'Running now', all: null, owners: [], note: 'No data about running tasks.', tone: 'unknown' }
  const owRows = ow.map(x => { const m = word(+x.issue, RUN_PILL.running); return { text: `${x.name} #${x.issue}`, pill: pill(m[0], m[1]), url: link(x.pr && x.pr.url), project: x.project || '' } })   // own rows after the lanes
  if (!r.length && !owRows.length) return { title: 'Running now', all: [], owners: [], note: '', tone: 'mute' }
  const rows = r.map(x => {
    const m = word(x.n, RUN_PILL.running)
    return { text: nameOf(x.n, x.title), pill: pill(m[0], m[1]), url: link(x.pr && x.pr.url) || link(x.url), project: x.project || '' }
  })
  return { title: 'Running now', all: rows, owners: owRows, note: '', tone: 'plain' }
}

// #1413: what each usage alarm means in plain words and what to do; the board never invents numbers, it adds the governor's own when it has them
const ALARMS = {
  OVERUSE: ['the week is on course to run out before it resets', 'lower governor_ceiling or park low-priority issues; nothing is stopped by this alarm itself', true],
  'CREDIT UNUSED': ['API credit will be left unused at this pace', 'the orchestrator raises the credit reviews or adds credit-eligible work (the credit lane); nothing for you', false],
  UNDERUSE: ['the week budget will be left over unused', 'add ready issues so more lanes can run', true],
  BEHIND: ['work is running slower than the week needs', 'add ready issues or more lanes', true],
  IDLE: ['some lanes are free while ready issues wait', 'check that the pass runs; issues parked on purpose or blocked do not count as ready', true],
  STOPPED: ['nothing is running while ready issues wait', 'check the governor line and the pass', true],
  SPLIT: ['the game project shows fewer issues than the open game-labelled ones, or open issues name the game folder without a core / game label', 'put the label core or game on those issues', false],
  'LANES OVER': ['more lanes work than the governor allows', 'the orchestrator checks which lane should not run; nothing for you', false],
  STALE: ['the usage reading is old, so lanes hold or drop to the floor', 'check that the herdr panel is open and writing usage.json', true],
  PACE: ['the week is on course to pass the daily pace limit', 'the governor slows the work by itself; nothing for you', true],
  'IDLE-HELD': ['lanes are free but every ready issue is held by a rule or a blocker', 'the orchestrator clears the holds; nothing for you', true],
  PROJECTION: ['the week is projected to end well under or over its budget', 'the governor re-plans by itself; nothing for you', true],
  'OWNER WORKERS': ['owner workers push the projected week use over the line', 'start fewer owner workers', false],
  'PLAN CHANGED': ['the usage buckets changed', 'nothing is needed, the governor re-plans by itself', true] }
// #2645: ONE week projection (the governor's lane plan, plan.projected) with its basis; the alarm never shows a second number.
function alarmRow(a, b) {
  const key = String(a.name).toUpperCase(), known = ALARMS[key]
  let [what, todo, usage] = known || [`${lowerFirst(a.name)}: no plain text is written for this alarm yet`, 'nothing for you; the orchestrator checks it (see the watchdog log)', false]
  if (key === 'OVERUSE' && b.plan && isN(b.plan.allowed) && b.plan.allowed <= (isN(b.plan.floor) ? b.plan.floor : 2)) todo = `no lane action is possible: lanes are already at the floor (${b.plan.allowed} allowed). The inspector watches the base burn (owner chats, control sessions); the orchestrator parks P2 / P3 issues or lowers effort only if the projection stays over 100%`   // #2866: an alarm says what was done or why nothing can be
  const P = b.plan && isN(b.plan.projected) ? b.plan.projected : null, wk = b.usage && isN(b.usage.week) ? b.usage.week : null
  const proj = key === 'OVERUSE' || key === 'UNDERUSE' || key === 'BEHIND' ? (P != null ? ` The week is at ${wk != null ? wk + '%' : 'an unknown number'} now and projected at ${P}% by its end (the governor's lane plan: the pace so far, the same number it plans lanes with).` : ' No projection is available right now.') : ''
  const cause = (key === 'LANES OVER' || key === 'OWNER WORKERS' || key === 'CREDIT UNUSED') && a.why ? ` (${a.why})` : key === 'SPLIT' && b.split_check && Array.isArray(b.split_check.mismatch) && b.split_check.mismatch.length ? ` (issues ${b.split_check.mismatch.slice(0, 5).map(n => '#' + n).join(', ')})` : ''
  const since = a.since ? `since ${a.since}${isN(a.age_min) ? ` (last sent ${a.age_min} min ago; it repeats every 3 h, so the cause may be older)` : ''}` : ''
  return { kind: 'alarm', mark: MARK.stuck, text: `${usage ? 'Usage alarm' : 'Alarm'} ${lowerFirst(a.name)} is on`, since: a.since ? `since ${a.since}` : '', what: `${what[0].toUpperCase()}${what.slice(1)}${cause}.${proj}`,
    detail: since, todo: `What to do: ${todo}.` }
}
// #2645: main CI red = the check that failed, and what to do
function ciRow(b) {
  const run = b.main_ci_run ? String(b.main_ci_run) : null
  return { kind: 'alarm', mark: MARK.stuck, text: 'Main CI is red', since: '', what: run ? `The check "${run}" failed on main.` : 'A check failed on main (its name is not known).', detail: '',
    todo: `What to do: open the run (${b.repo_url ? b.repo_url + '/actions' : 'the Actions page of the repository'}) and read the failed check's log for the reason. An outside cause (a quota, an outage) clears by itself on the next run; a code failure gets a fix issue from the orchestrator. Nothing for you.` }
}
const ageMin = (now, at) => Math.round((now - at) / 60)
// #3398: how old each input is (board.input_at: epoch s or null). Hebrew; targets at the 90th percentile: local 60 s, GitHub-based 180 s (#3313).
const TARGET_S = { lanes: 60, usage: 60, github: 180, ci: 180 }
const TILE_INPUT = { needs: 'github', week: 'usage', lanes: 'lanes', prs: 'github', issues: 'github', credit: 'usage', ci: 'ci' }
export const ageHe = s => s < 90 ? `לפני ${Math.max(0, Math.round(s))} שניות` : `לפני ${Math.round(s / 60)} דקות`
function freshness(b, now) {   // -> { text: 'טרי' | 'הנתון הישן ביותר: לפני N', age: {input: seconds|null} }
  const at = b && b.input_at && typeof b.input_at === 'object' ? b.input_at : {}
  const age = {}
  for (const k of Object.keys(TARGET_S)) age[k] = isN(at[k]) ? Math.max(0, now - at[k]) : null
  const known = Object.values(age).filter(x => x != null)
  const oldest = known.length ? Math.max(...known) : null
  const over = Object.keys(TARGET_S).some(k => age[k] != null && age[k] > TARGET_S[k])
  return { age, text: oldest == null ? 'גיל הנתונים לא ידוע' : over ? `הנתון הישן ביותר: ${ageHe(oldest)}` : 'טרי' }
}

export function layout(board, now = Date.now() / 1000, agents = null, ui = null) {
  const header = { title: 'המפעל' }
  const sections = (hidden) => FOLDS.map(([id, title]) => ({ id, title, shown: !hidden[id], mark: hidden[id] ? '' : '✓' }))
  const hidden = ui && ui.hidden && typeof ui.hidden === 'object' ? ui.hidden : {}
  const openUi = ui && ui.open && typeof ui.open === 'object' ? ui.open : {}
  const base = { header, tiles: [], lines: [], runNote: null, projects: [], folds: [], sections: sections(hidden) }
  const b = board && typeof board === 'object' && !Array.isArray(board) && isN(board.at) ? board : null
  if (!b) return { ...base, view: 'missing', headline: { text: 'עדיין אין נתוני לוח', tone: 'unknown', answer: null }, footer: { text: 'אין קובץ נתונים', tone: 'mute', icon: 'clock' } }
  if (now - b.at > STALE_S) {
    return { ...base, view: 'stale', headline: { text: 'נתוני הלוח ישנים', tone: 'unknown', answer: null },
      footer: { text: `${typeof b.at_local === 'string' ? `נתונים מ-${b.at_local}` : 'זמן הנתונים לא ידוע'}, בני ${ageMin(now, b.at)} דקות`, tone: 'need', icon: 'clock' } }
  }
  const states = statesOf(b, agents)
  const rows = agentRows(agents, b.lanes, b, states)
  const bodies = foldBodies(b, rows, now, ui && ui.hist)
  const folds = FOLDS.filter(([id]) => !hidden[id] && !(id === 'needs' && !bodies.needs[1].length)).map(([id, title]) => ({ id, title, summary: bodies[id][0], body: bodies[id][1], open: id in openUi ? !!openUi[id] : !!DEFAULT_OPEN[id] }))
  const gh = isN(b.gh_at) ? `. קריאת GitHub ב-${b.gh_at_local}, לפני ${Math.max(0, ageMin(now, b.gh_at))} דקות` : ''
  const leave = isN(b.leave_min) ? `. עבודה שמוזגה יוצאת תוך ${b.leave_min} דקות מקריאת GitHub שמראה זאת` : ''
  const run = runningOf(b, states), all = run.all || [], owners = run.owners || []
  const fr = freshness(b, now)
  const tiles = tilesOf(b).map(x => { const a = fr.age[TILE_INPUT[x.key]]; return { ...x, age: a == null ? 'גיל לא ידוע' : `גיל: ${ageHe(a)}` } })
  return { ...base, header: { ...header, fresh: fr.text }, view: 'fresh', headline: headlineOf(b), tiles, lines: summaryLines(b), runNote: run.note ? { text: run.note, tone: run.tone } : null, projects: projectsOf(b, rows, run), folds,
    footer: { text: `${typeof b.at_local === 'string' ? `נתונים מ-${b.at_local}` : 'זמן הנתונים לא ידוע'}, לפני ${Math.max(0, ageMin(now, b.at))} דקות, קבצים מקומיים${gh}${leave}`, tone: 'mute', icon: 'clock' } }
}
