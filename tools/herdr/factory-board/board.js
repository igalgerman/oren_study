// factory board (#1119, #1233): read-only 'Calm rows'. layout(board, now, agents, ui) is PURE: it returns the blocks of the panel as data (text + a tone);
// main.js (the herdr-app view) only maps tones to theme tokens and draws them. Reads board.json (local file, written by board.py) and herdr's live agents().
// null / missing / older than STALE_S = unknown: '?' in tone 'unknown', never green or red, and a stale board shows no old numbers at all.
// Tones: need (amber) | run (blue) | done (green) | stuck (red) | quiet (waiting / grey pill) | unknown | plain | mute | dim.
export const STALE_S = 600

const pl = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`
const seg = (text, tone = 'plain', extra = {}) => ({ text, tone, ...extra })
const unk = text => seg(text, 'unknown')
const isN = x => typeof x === 'number' && Number.isFinite(x)
const lowerFirst = s => String(s).toLowerCase()
const FOLDS = [['needs', 'Needs you'], ['agents', 'Agents'], ['work', 'Work'], ['usage', 'Usage'], ['today', 'Today']]
const DEFAULT_OPEN = { agents: true }
const PR_PILL = { review: ['in review', 'run'], ci: ['in CI', 'run'], merging: ['merging', 'done'], owner: ['owner OK', 'need'], draft: ['draft', 'quiet'],
  blocked: ['blocked', 'stuck'], conflict: ['conflict', 'stuck'], 'ci-red': ['CI red', 'stuck'] }
const AGENT_PILL = { working: ['running', 'run', 0], blocked: ['needs you', 'need', 1], idle: ['waiting', 'quiet', 2], done: ['done', 'done', 3] }
const MARK = { run: { kind: 'spin', tone: 'run' }, done: { kind: 'check', tone: 'done' }, need: { kind: 'glyph', glyph: '?', tone: 'need' },
  stuck: { kind: 'glyph', glyph: '!', tone: 'stuck' }, quiet: { kind: 'dot', tone: 'quiet' }, unknown: { kind: 'glyph', glyph: '?', tone: 'unknown' } }
const pill = (text, tone) => ({ text, tone })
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
// #1233: a Needs-you row. owner_qs text is the Hebrew question; en is its English original (owner_q.body fold), shown when there is one.
// No English (a merge-OK question is Hebrew by design): a fixed line built from the window, then no separate 'from'.
function questionRow(x) {
  const w = x && typeof x.window === 'string' ? x.window : ''
  const line = shortQuestion(x && x.en) || shortQuestion(x && x.text, true)
  if (line) return { kind: 'question', mark: MARK.need, text: line, from: w ? `from ${w}` : '' }
  return { kind: 'question', mark: MARK.need, text: w ? `A question from ${w}` : 'A question waits', from: '' }
}
// an agent's name: the first label that is not a bare tab number (herdr names unnamed tabs 1, 2, 3 ...); only a number reads 'agent N'
function agentName(a) {
  const base = v => String(v || '').split(/[\\/]/).filter(Boolean).pop() || ''
  const c = [a && a.pane_name, a && a.title, a && a.tab_name, a && a.name, a && a.label, a && a.agent, base(a && a.cwd)].map(x => String(x == null ? '' : x).trim()).filter(Boolean)
  return c.find(x => !/^\d+$/.test(x)) || (c[0] ? `agent ${c[0]}` : '?')
}
const count = (n, one, many) => n == null ? unk(`? ${many ?? one + 's'}`) : seg(pl(n, one, many), n === 0 ? 'dim' : 'plain')

// -- the agents: herdr's live list + one row per cloud lane. null = unknown (no guess)
function agentRows(agents, lanes) {
  if (!Array.isArray(agents) || lanes == null) return null
  const rows = agents.map(a => {
    const m = AGENT_PILL[a && a.status]
    return { kind: 'agent', name: agentName(a), pill: m ? pill(m[0], m[1]) : pill('unknown', 'unknown'), rank: m ? m[2] : 4, where: 'this PC' }
  })
  for (const n of lanes.issues || []) rows.push({ kind: 'agent', name: `worker #${n}`, pill: pill('running', 'run'), rank: 0, where: 'cloud' })
  return rows.map((r, i) => [r, i]).sort((a, b) => a[0].rank - b[0].rank || a[1] - b[1]).map(x => x[0])
}

function trend(today, yest) { return today > yest ? `up from ${yest}` : today < yest ? `down from ${yest}` : 'same as yesterday' }

function headlineOf(b) {
  const q = b.owner_q
  if (!isN(q)) return { text: '? Questions unknown', tone: 'unknown', answer: null }
  const first = Array.isArray(b.owner_qs) && b.owner_qs[0] && typeof b.owner_qs[0].url === 'string' ? b.owner_qs[0].url : ''
  return { text: q === 0 ? 'Nothing needs you' : q === 1 ? '1 question waits for you' : `${q} questions wait for you`, tone: q > 0 ? 'need' : 'plain',
    answer: q > 0 && first.startsWith('https://') ? first : null }
}

function healthOf(b) {
  const u = b.usage, out = []
  const five = u && isN(u.five_h) ? u.five_h : null, week = u && isN(u.week) ? u.week : null
  out.push({ key: 'five_h', label: '5h', pct: five, text: five == null ? '?' : `${five}%`, tone: five == null ? 'unknown' : 'plain', opens: 'usage' })   // usage is never red (#1116)
  out.push({ key: 'week', text: week == null ? 'week ?' : `week ${week}%`, tone: week == null ? 'unknown' : 'plain', opens: 'usage' })
  if (b.alarms == null) out.push({ key: 'alarms', text: '! ? alarms', tone: 'unknown', opens: 'needs' })
  else if (b.alarms.length) out.push({ key: 'alarms', text: `! ${pl(b.alarms.length, 'alarm')}`, tone: 'stuck', opens: 'needs' })
  out.push(b.main_ci === 'pass' ? { key: 'ci', text: 'main CI pass', tone: 'done' } : b.main_ci === 'fail' ? { key: 'ci', text: 'main CI fail', tone: 'stuck' } : { key: 'ci', text: 'main CI ?', tone: 'unknown' })
  return out
}

function projectsOf(b, rows) {
  const R = rows ? rows.filter(r => r.pill.tone === 'run').length : null, A = rows ? rows.length : null
  return (Array.isArray(b.projects) ? b.projects : []).map((p, i) => {
    const meta = [], first = i === 0
    if (p.issues != null) meta.push(count(p.issues, 'issue'))
    else if (first) meta.push(unk('? issues'))
    meta.push(count(p.prs ?? null, 'PR'))
    let pillv, tip = null
    if (first) {
      if (rows == null) meta.push(unk('? agents'))
      else meta.push(seg(`${pl(A, 'agent')}, ${R} running`, A === 0 ? 'dim' : 'plain'))
      const q = b.owner_q
      if (isN(q) && q > 0) meta.push(seg(pl(q, 'question'), 'need', { bold: true }))
      if (isN(q) && q > 0) pillv = pill('needs you', 'need')
      else if (b.moving === 'red') {
        pillv = pill('stuck', 'stuck')
        const age = b.merged && isN(b.merged.last_age_s) ? `for ${Math.round(b.merged.last_age_s / 60)}m` : 'seen'
        tip = `no merge ${age}, ${pl((b.prs || []).length, 'PR')} waiting`
      } else if (R > 0) pillv = pill('running', 'run')
      else if (q == null && b.moving == null) pillv = pill('unknown', 'unknown')
      else pillv = pill('waiting', 'quiet')
    } else pillv = p.prs == null ? pill('unknown', 'unknown') : pill('waiting', 'quiet')
    return { name: String(p.name), kind: String(p.kind || ''), pill: pillv, mark: MARK[pillv.tone], tip, meta }
  })
}

function foldBodies(b, rows, now) {
  const head = text => ({ kind: 'sub', text })
  const none = text => ({ kind: 'none', text })
  // Needs you
  const q = b.owner_q, M = b.alarms
  const nBody = [head('Questions for you')]
  if (q === 0) nBody.push(none('None.'))
  else if (q == null || !Array.isArray(b.owner_qs)) nBody.push({ kind: 'line', text: '? Question list unknown', tone: 'unknown' })
  else for (const x of b.owner_qs) nBody.push(questionRow(x))
  nBody.push(head('Alarms'))
  if (M == null) nBody.push({ kind: 'line', text: '? Alarms unknown', tone: 'unknown' })
  else if (!M.length) nBody.push(none('No alarms.'))
  else for (const a of M) nBody.push({ kind: 'alarm', mark: MARK.stuck, text: `Usage alarm ${lowerFirst(a.name)} is on`, since: a.since ? `since ${a.since}` : '' })
  const needsSummary = [q == null ? unk('? questions') : seg(pl(q, 'question'), q === 0 ? 'dim' : 'need'), seg(', ', 'mute'),
    M == null ? unk('? alarms') : seg(pl(M.length, 'alarm'), M.length ? 'stuck' : 'dim')]
  // Agents
  const R = rows ? rows.filter(r => r.pill.tone === 'run').length : null
  const aBody = rows == null ? [{ kind: 'line', text: '? Agents unknown', tone: 'unknown' }] : rows.length ? rows : [none('No agents.')]
  const agentsSummary = rows == null ? [unk('? running'), seg(', ', 'mute'), unk('? in all')] : [seg(`${R} running`, R === 0 ? 'dim' : 'plain'), seg(', ', 'mute'), seg(`${rows.length} in all`)]
  // Work
  const prs = b.prs, Q = b.queue
  const wBody = [head('Pull requests')]
  if (prs == null) wBody.push({ kind: 'line', text: '? Pull requests unknown', tone: 'unknown' })
  else if (!prs.length) wBody.push(none('No open PRs.'))
  else {
    for (const w of Object.keys(PR_PILL)) { const c = prs.filter(p => p.why === w).length; if (c) wBody.push({ kind: 'prstate', text: `${c} ${PR_PILL[w][0]}`, tone: PR_PILL[w][1] }) }
    for (const p of prs) { const m = PR_PILL[p.why] || ['unknown', 'unknown']; wBody.push({ kind: 'pr', text: `#${p.n} ${p.title || ''}`.trim(), pill: pill(m[0], m[1]) }) }
  }
  wBody.push(head('Next ready issues'))
  if (Q == null) wBody.push({ kind: 'line', text: '? Queue unknown', tone: 'unknown' })
  else {
    if (!Q.ready) wBody.push(none('No ready issues.'))
    ;(Q.next || []).slice(0, 4).forEach((x, i) => wBody.push({ kind: 'issue', rank: i + 1, text: `#${x.n} ${x.title || ''}`.trim(), p: x.p ?? null }))
    wBody.push({ kind: 'more', text: `${Math.max(0, Q.ready - Math.min(4, (Q.next || []).length))} more ready${isN(Q.open) ? `, ${Q.open} open in all` : ''}` })
  }
  const workSummary = [prs == null ? unk('? PRs') : seg(pl(prs.length, 'PR'), prs.length ? 'plain' : 'dim'), seg(', ', 'mute'),
    Q == null ? unk('? ready issues') : seg(pl(Q.ready, 'ready issue'), Q.ready ? 'plain' : 'dim')]
  // Usage
  const u = b.usage, five = u && isN(u.five_h) ? u.five_h : null, week = u && isN(u.week) ? u.week : null
  const meter = (label, pct, reset) => ({ kind: 'meter', label, pct, text: pct == null ? '?' : `${pct}%`, tone: pct == null ? 'unknown' : 'plain',
    reset: pct == null ? '' : reset ? `resets ${reset}` : 'resets ?', resetTone: reset ? 'mute' : 'unknown' })
  const uBody = [meter('Claude 5 hours', five, u && u.five_h_reset), meter('Week', week, u && u.week_reset)]
  const usageSummary = [five == null ? unk('5h ?') : seg(`5h ${five}%`), seg(', ', 'mute'), week == null ? unk('week ?') : seg(`week ${week}%`)]
  // Today
  const T = b.today, pair = k => T && Array.isArray(T[k]) && isN(T[k][0]) && isN(T[k][1]) ? T[k] : null
  const stat = (label, k) => { const p = pair(k); return p ? { kind: 'stat', label, value: String(p[0]), trend: trend(p[0], p[1]), tone: 'plain' } : { kind: 'stat', label, value: '?', trend: '', tone: 'unknown' } }
  const tBody = [head('Today, against yesterday'), stat('Merged PRs', 'merged'), stat('Runs started', 'started'), stat('Blocked', 'blocked'), stat('Tests failed', 'tests_failed')]
  const m = pair('merged')
  const todaySummary = m ? [seg(`${m[0]} merged`), seg(', ', 'mute'), seg(trend(m[0], m[1]), 'mute')] : [unk('? merged')]
  return { needs: [needsSummary, nBody], agents: [agentsSummary, aBody], work: [workSummary, wBody], usage: [usageSummary, uBody], today: [todaySummary, tBody] }
}

const ageMin = (now, at) => Math.round((now - at) / 60)

export function layout(board, now = Date.now() / 1000, agents = null, ui = null) {
  const header = { title: 'Factory' }
  const sections = (hidden) => FOLDS.map(([id, title]) => ({ id, title, shown: !hidden[id], mark: hidden[id] ? '' : '✓' }))
  const hidden = ui && ui.hidden && typeof ui.hidden === 'object' ? ui.hidden : {}
  const openUi = ui && ui.open && typeof ui.open === 'object' ? ui.open : {}
  const base = { header, health: [], projects: [], folds: [], sections: sections(hidden) }
  const b = board && typeof board === 'object' && !Array.isArray(board) && isN(board.at) ? board : null
  if (!b) return { ...base, view: 'missing', headline: { text: '? No board data', tone: 'unknown', answer: null }, footer: { text: 'No data file', tone: 'mute', icon: 'clock' } }
  if (now - b.at > STALE_S) {
    return { ...base, view: 'stale', headline: { text: '? Board data is old', tone: 'unknown', answer: null },
      footer: { text: `Data from ${typeof b.at_local === 'string' ? b.at_local : '?'}, ${ageMin(now, b.at)} min old`, tone: 'need', icon: 'clock' } }
  }
  const rows = agentRows(agents, b.lanes)
  const bodies = foldBodies(b, rows, now)
  const folds = FOLDS.filter(([id]) => !hidden[id]).map(([id, title]) => ({ id, title, summary: bodies[id][0], body: bodies[id][1], open: id in openUi ? !!openUi[id] : !!DEFAULT_OPEN[id] }))
  return { ...base, view: 'fresh', headline: headlineOf(b), health: healthOf(b), projects: projectsOf(b, rows), folds,
    footer: { text: `Data from ${typeof b.at_local === 'string' ? b.at_local : '?'}, local files`, tone: 'mute', icon: 'clock' } }
}
