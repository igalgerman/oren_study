import { readFileSync } from 'node:fs'
import { expect, test } from 'claude-code/testing'

import {
  finishedRuns, parseBlockers, parseWindows, usageJson, rereadAskedMs, refreshAction, withTimeout, STUCK_REFRESH_MS, planJson, planReadDue, parseGov, parseConfig, parseEvents, panel, statusLine, laneStep, eta, quietArgv,
} from './lanes'
import { awayOf, machineOf, watchdogArgv, watchdogMissing, workFolder } from './lanes'
import type { PanelIn, Pr } from './lanes'

const L = (...n: string[]) => n.map(name => ({ name }))
const NOW = Date.parse('2026-11-26T13:00:00Z')   // 15:00 Israel
const minAgo = (m: number) => new Date(NOW - m * 60e3).toISOString()
const base = (over: Partial<PanelIn> = {}): PanelIn => ({
  now: NOW, open: [], closed: [], prs: [], wins: [], cloud: [], events: [], where: {}, gov: null, limits: [], questions: 0,
  cfg: { local: 0, remote: 6, express: 2, maxCore: 3, goal: 99 },
  ladder: (over.open ?? []).map(i => [i.number, 'high']), ...over,
})
const pr = (number: number, n: number, over: Partial<Pr> = {}): Pr => ({ number, headRefName: `lane/${n}`, createdAt: minAgo(10), mergeable: 'MERGEABLE', ...over })

test('blocked-by parsing', () => {
  expect(parseBlockers('Blocked by: #7, #9\ntext')).toEqual([7, 9])
  expect(parseBlockers('**Blocked by:** #3')).toEqual([3])
  expect(parseBlockers('see #4 only')).toEqual([])
  expect(parseBlockers('> * Blocked by: #5, #6')).toEqual([5, 6])
  expect(parseBlockers('- Blocked by: #23')).toEqual([23])   // #1941: list-bullet form (PR #309)
  expect(parseBlockers(null)).toEqual([])
})

test('windows and finished runs', () => {
  const wins = parseWindows(JSON.stringify({ terminals: [
    { address: 't1', state: 'live', where: 'Oren / issue-12' },
    { address: 't2', name: 'run-5', state: 'finished' },
    { address: 't3', state: 'live', where: 'x / 1' },
  ] }))
  expect(wins.map(w => w.name)).toEqual(['issue-12', 'run-5'])
  expect(finishedRuns(['run-5', 'run-6', 'issue-12'], wins)).toEqual(['run-5', 'run-6'])
})

test('usage.json for the governor (#239), governor and config parsing', () => {
  const u = usageJson([{ kind: 'five_hour', percentUsed: 23.4, resetsAt: '2026-11-25T19:00:00Z' }, { kind: 'seven_day', percentUsed: 41, resetsAt: '2026-11-27T07:00:00Z' }], Date.parse('2026-11-25T15:00:00Z'))
  expect(u).toEqual({ five_h_pct: 23.4, five_h_reset: '2026-11-25T19:00:00Z', week_pct: 41, week_reset: '2026-11-27T07:00:00Z',
    buckets: [{ kind: 'five_hour', pct: 23.4, reset: '2026-11-25T19:00:00Z' }, { kind: 'seven_day', pct: 41, reset: '2026-11-27T07:00:00Z' }],
    read_at: '2026-11-25T15:00:00.000Z', checked_at: '2026-11-25T15:00:00.000Z', at: '2026-11-25T15:00:00.000Z' })
  expect(usageJson([], 0)).toBe(null)
  expect(parseGov('{"lanes": 4, "stop": false, "projected": 90}')!.lanes).toBe(4)
  expect(parseGov('junk')).toBe(null)
  expect(parseConfig('local_lanes = 0\nremote_lanes = 6\nexpress_lanes = 2\nmax_core = 3\ngovernor_target = 99')).toEqual({ local: 0, remote: 6, express: 2, maxCore: 3, goal: 99 })
  expect(parseConfig('')).toEqual({ local: 3, remote: 0, express: 0, maxCore: 1, goal: 99 })
  // #1837: a key in config.local.toml wins; other keys stay from config.toml; an empty/missing local file changes nothing
  expect(parseConfig('local_lanes = 2\nmax_core = 1\ngovernor_target = 90', 'max_core = 3\n')).toEqual({ local: 2, remote: 0, express: 0, maxCore: 3, goal: 90 })
  expect(parseConfig('max_core = 2', '')).toEqual({ local: 3, remote: 0, express: 0, maxCore: 2, goal: 99 })
  expect(parseEvents('{"ts": 2, "issue": 1, "event": "b"}\ngarbage\n{"ts": 1, "issue": 1, "event": "a"}').map(e => e.event)).toEqual(['a', 'b'])
})

test('#706 week-only limits are written; read_at moves only on change; a Fable bucket is kept', () => {
  const wk = [{ kind: 'seven_day', percentUsed: 30, resetsAt: '2026-12-01T00:00:00Z' }, { kind: 'seven_day_fable', percentUsed: 12 }]
  const u1 = usageJson(wk, Date.parse('2026-11-28T10:00:00Z'))!
  expect(u1.five_h_pct).toBe(null)
  expect(u1.week_pct).toBe(30)
  expect(u1.buckets.find(b => b.kind === 'seven_day_fable')).toEqual({ kind: 'seven_day_fable', pct: 12, reset: null })
  const u2 = usageJson(wk, Date.parse('2026-11-28T10:05:00Z'), u1)!
  expect(u2.read_at).toBe(u1.read_at)
  expect(u2.at).toBe('2026-11-28T10:05:00.000Z')
  const u3 = usageJson([{ ...wk[0], percentUsed: 31 }, wk[1]], Date.parse('2026-11-28T10:10:00Z'), u2)!
  expect(u3.read_at).toBe('2026-11-28T10:10:00.000Z')
  // #3602: checked_at moves on EVERY successful read, also when the numbers did not change (a quiet night): the watchdog judges the reader by it
  expect(u2.checked_at).toBe('2026-11-28T10:05:00.000Z')
  expect(usageJson(wk, Date.parse('2026-11-28T14:00:00Z'), u2)!.checked_at).toBe('2026-11-28T14:00:00.000Z')
})

test('#3602 the reader honours the watchdog usage re-read request and cannot hang', async () => {
  expect(rereadAskedMs('{"at": 1700000000, "n": 2}')).toBe(1700000000000)
  expect(rereadAskedMs('')).toBe(0); expect(rereadAskedMs('junk')).toBe(0); expect(rereadAskedMs('{"at": "x"}')).toBe(0)
  const now = 5_000_000
  expect(refreshAction(false, 0, now, 0, 0)).toBe('run')
  expect(refreshAction(true, now - 10_000, now, now - 1, 0)).toBe('skip')                       // a young refresh is left alone, also with a request
  expect(refreshAction(true, now - STUCK_REFRESH_MS - 1, now, 0, 0)).toBe('skip')               // a long refresh with no request: not touched
  expect(refreshAction(true, now - STUCK_REFRESH_MS - 1, now, now - 1, 0)).toBe('force')        // stuck + asked: a new refresh starts
  expect(refreshAction(true, now - STUCK_REFRESH_MS - 1, now, now - 1, now - 1)).toBe('skip')   // the request was already honoured: once
  expect(await withTimeout(Promise.resolve(7), 50)).toBe(7)
  let timedOut = false
  try { await withTimeout(new Promise<number>(() => {}), 20) } catch (e) { timedOut = /timeout/.test(String(e)) }
  expect(timedOut).toBe(true)
})

test('#706 plan read keeps only subscriptionType', () => {
  const out = JSON.stringify({ loggedIn: true, email: 'x@y.z', orgName: 'secret', token: 'sk-abc', subscriptionType: 'ultra' })
  const p = planJson(out, Date.parse('2026-11-28T10:00:00Z'))!
  expect(p).toEqual({ plan: 'ultra', at: '2026-11-28T10:00:00.000Z' })
  expect(JSON.stringify(p)).not.toMatch('secret')
  expect(JSON.stringify(p)).not.toMatch('sk-abc')
  expect(planJson('junk', 0)).toBe(null)
  expect(planJson('{"loggedIn":false}', 0)).toBe(null)
})

test('#1941 issues.done uses the same lane filter as the DONE rows', () => {
  const p = panel(base({
    open: [{ number: 280, title: 'Has a PR', labels: L('ready-for-agent', 'pack', 'P1') }],
    closed: [{ number: 280, title: 'Closed but still a lane', closedAt: minAgo(5) }, { number: 263, title: 'Done thing', closedAt: minAgo(20) }],
    prs: [pr(300, 280)],
  }))
  expect(p.done.length).toBe(p.issues.done.length)
  expect(p.issues.done).toEqual([263])
})

test('#296 one lane list: an issue with a PR is a lane, never in UP NEXT; no issue in two sections', () => {
  const p = panel(base({
    open: [
      { number: 269, title: 'Governor stop', labels: L('ready-for-agent', 'core', 'in-progress', 'P1') },
      { number: 274, title: 'Cloud thing', labels: L('ready-for-agent', 'core', 'in-progress', 'P0', 'express') },
      { number: 280, title: 'Has a PR, label gone', labels: L('ready-for-agent', 'pack', 'P1') },
      { number: 281, title: 'Next one', labels: L('ready-for-agent', 'pack', 'P1') },
      { number: 10, title: 'voice', labels: L('ready-for-human') },
    ],
    closed: [{ number: 263, title: 'Done thing', closedAt: minAgo(20) }],
    prs: [pr(270, 269), pr(300, 280)],
    cloud: [{ n: 274, title: 'Cloud thing', state: 'working', last: minAgo(5), stale: false, pr: '', session: '' },
      { n: 219, title: 'finished', state: 'done', last: minAgo(5), stale: false, pr: '', session: '' }],
    where: { 269: 'remote' },
  }))
  expect(p.issues.lanes).toEqual([269, 274, 280])
  expect(p.issues.next).toEqual([281])
  expect(p.issues.done).toEqual([263])
  expect(p.issues.you).toEqual([10])
  const all = [...p.issues.lanes, ...p.issues.next, ...p.issues.done, ...p.issues.you]
  expect(new Set(all).size).toBe(all.length)
  expect(p.lanes.filter(r => r.text.includes('#269')).length).toBe(1)
  expect(p.lanes.find(r => r.text.includes('#269'))!.text).toMatch(/^☁ #269 Governor stop — waiting review · PR #270 · \d\d:\d\d$/)
  expect(p.lanes.find(r => r.text.includes('#274'))!.text).toMatch(/^⚡ #274 /)
  expect(p.lanes.some(r => r.text.includes('#219'))).toBe(false)   // finished sessions never listed
  expect(p.lanesHead).toBe('LANES 3/8')
})

test('#296 step mapping', () => {
  const i = (n: number, ...l: string[]) => ({ number: n, title: 't', labels: L('in-progress', ...l) })
  const step = (iss: ReturnType<typeof i>, over: Partial<PanelIn>, p?: Pr, coreBusy = false) => laneStep(iss, base(over), p, coreBusy).step
  expect(step(i(1), {})).toBe('building')
  expect(step(i(1), {}, pr(5, 1))).toBe('waiting review')
  expect(step(i(1), { wins: [{ name: 'review-1', state: 'live/working' }] }, pr(5, 1))).toBe('in review')
  expect(step(i(1), { wins: [{ name: 'issue-1-fix', state: 'live/working' }] }, pr(5, 1))).toBe('fixing')
  expect(step(i(1), {}, pr(5, 1, { statusCheckRollup: [{ conclusion: 'FAILURE' }] }))).toBe('fixing')
  expect(step(i(1), {}, pr(5, 1, { mergeable: 'CONFLICTING' }))).toBe('resolving conflict')
  expect(step(i(1), {}, pr(5, 1, { autoMergeRequest: { enabledAt: 'x' } }))).toBe('merging')
  expect(step(i(1), { events: [{ ts: NOW / 1000, issue: 1, event: 'review_pass' }] }, pr(5, 1))).toBe('merging')
  expect(step(i(1, 'core'), {}, undefined, true)).toBe('waiting core slot')
  expect(step(i(1, 'blocked'), {})).toBe('blocked: see issue')
  expect(step(i(1), { cloud: [{ n: 1, title: 't', state: 'stuck', line: 'RESULT: STUCK tests red on main', last: minAgo(1), stale: false, pr: '', session: '' }] })).toBe('blocked: tests red on main')
  expect(step(i(1), { cloud: [{ n: 1, title: 't', state: 'question', last: minAgo(1), stale: false, pr: '', session: '' }] })).toBe('blocked: question for you')
  expect(step(i(1), { wins: [{ name: 'issue-1', state: 'live/blocked' }] })).toBe('blocked: window waits for input')
})

test('#296 amber after 30 min in a step, red when blocked; red sorts first', () => {
  const p = panel(base({
    open: [
      { number: 1, title: 'fresh', labels: L('in-progress') },
      { number: 2, title: 'old', labels: L('in-progress') },
      { number: 3, title: 'stuck', labels: L('in-progress', 'blocked') },
    ],
    events: [{ ts: (NOW - 10 * 60e3) / 1000, issue: 1, event: 'start' }, { ts: (NOW - 31 * 60e3) / 1000, issue: 2, event: 'start' }, { ts: (NOW - 1 * 60e3) / 1000, issue: 3, event: 'blocked' }],
  }))
  expect(p.lanes.map(r => [r.text.split(' ')[1], r.tone])).toEqual([['#3', 'red'], ['#2', 'amber'], ['#1', '']])
  const prs = (m: number) => panel(base({ prs: [pr(9, 99, { createdAt: minAgo(m) })] })).prs
  expect(prs(29).tone).toBe('')
  expect(prs(31).tone).toBe('amber')
  expect(prs(31).text).toBe('PRs 1 open · 1 need review · oldest #9 31m')
})

test('#296 NEEDS YOU hidden when nothing waits on the owner; shown red with questions', () => {
  expect(panel(base()).needsYou).toBe(null)
  const p = panel(base({ questions: 2, questionIssue: 205, open: [{ number: 10, title: 'v', labels: L('ready-for-human') }] }))
  expect(p.needsYou).toEqual({ text: 'NEEDS YOU: 2 questions (#205) · #10', tone: 'red' })
  expect(panel(base({ pc: { text: 'PC: CPU 91% · RAM 12% free', alarm: true } })).pc!.tone).toBe('red')
  expect(panel(base()).pc).toBe(null)
})

test('#296 header: P counts, 5h projected vs goal, week vs even pace; starts line', () => {
  const p = panel(base({
    open: [{ number: 1, title: 'a', labels: L('P0', 'ready-for-agent') }, { number: 2, title: 'b', labels: L('P1') }],
    closed: [{ number: 3, title: 'c', closedAt: minAgo(60 * 5) }, { number: 4, title: 'd', closedAt: minAgo(60 * 30) }],
    gov: { lanes: 4, stop: false, pct: 15, projected: 89.9, reset: (NOW + 4 * 3600e3) / 1000 },
    limits: [{ kind: 'five_hour', percentUsed: 15 }, { kind: 'seven_day', percentUsed: 41, resetsAt: new Date(NOW + 3.5 * 86400e3).toISOString() }],
  }))
  expect(p.header[0]!.text).toBe('P0 1 · P1 1 · done 1/24h')
  expect(p.header[1]!.text).toBe('5h 15% → ~90% at 19:00 (goal 99) · week 41% (even 50%)')
  expect(p.header[1]!.tone).toBe('dim')
  expect(p.lanesHead).toBe('LANES 0/6')
  expect(p.starts.text).toBe('next start: #1')
  expect(p.doneHead).toBe('DONE last hour: 0')
  const stop = panel(base({ gov: { stop: true, pct: 99, reset: (NOW + 3600e3) / 1000 } }))
  expect(stop.starts).toEqual({ text: 'new starts STOPPED: 5h at 99%', tone: 'red' })
  expect(statusLine(p)).toBe('lanes 0/6 · PRs need review 0 · 5h 15% → ~90% · week 41% (even 50%)')
})

test('#5596 the panel shows the cloud pause until the runner\'s own end time, 1 h for an older record', () => {
  const at = NOW / 1000 - 600
  expect(panel(base({ refusedAt: at })).starts.text).toMatch('cloud starts paused')
  expect(panel(base({ refusedAt: at, refusedUntil: at + 180 })).starts.text).not.toMatch('paused')
  expect(panel(base({ refusedAt: at, refusedUntil: at + 1200 })).starts.text).toMatch('cloud starts paused')
})

test('#296 forecast from the net close rate', () => {
  const h = 3600e3
  expect(eta(3, [NOW - h, NOW - 2 * h, NOW - 3 * h], [], NOW)).toBe(NOW + 6 * h)   // 3 closed in 6 h = 0.5/h
  expect(eta(3, [], [NOW - h], NOW)).toBe(null)
  expect(panel(base()).forecast.text).toBe('Forecast: no open P0 · nothing open')
})

test('#296 usage line says (stale) when governor.json is older than 15 min', () => {
  const lim = [{ kind: 'five_hour', percentUsed: 15, resetsAt: new Date(NOW + 3600e3).toISOString() }] as any
  const at = (m: number) => (NOW - m * 60e3) / 1000
  expect(panel(base({ limits: lim, gov: { at: at(5) } })).header[1]!.text).not.toMatch('(stale)')
  expect(panel(base({ limits: lim, gov: { at: at(16) } })).header[1]!.text).toMatch('(stale)')
})

test('#245 usage line shows efficiency (merged PRs per 10% of 5h) and wasted runs from governor.json', () => {
  const lim = [{ kind: 'five_hour', percentUsed: 15, resetsAt: new Date(NOW + 3600e3).toISOString() }] as any
  const at = NOW / 1000
  expect(panel(base({ limits: lim, gov: { at, eff: 0.75, wasted: 2 } })).header[1]!.text).toMatch(/ · eff 0\.75\/10% · wasted 2$/)
  expect(panel(base({ limits: lim, gov: { at, eff: null, wasted: 0 } })).header[1]!.text).toMatch(/ · eff - · wasted 0$/)
  expect(panel(base({ limits: lim, gov: { at } })).header[1]!.text).not.toMatch('eff')
})

// #5315: a PC-style config.toml and a Linux config.local.toml
const PC = 'max_core = 1\nowner_python = "D:/py/python.exe"   # note\nmain_checkout = "D:/w/a"\nhc = "D:/bin/hc.exe"\n[providers.claude]\nhc = "no"\n'
const LINUX = "main_checkout = '/srv/factory/a'\nowner_python = \"/usr/bin/python3\"\nhc = \"/usr/local/bin/hc\"\n"

test('#5315 where things are comes from the settings; config.local.toml wins', () => {
  const root = 'D:\\w\\a\\tools\\mods\\oren-lanes'
  expect(machineOf(PC, '', root)).toEqual({ main: 'D:/w/a', runs: 'D:/w/a/tools/runner/.runs', hc: 'D:/bin/hc.exe', py: 'D:/py/python.exe' })
  expect(machineOf(PC, LINUX, root)).toEqual({ main: '/srv/factory/a', runs: '/srv/factory/a/tools/runner/.runs', hc: '/usr/local/bin/hc', py: '/usr/bin/python3' })
  expect(machineOf(PC, '[t]\nhc = "in a table"', root).hc).toBe('D:/bin/hc.exe')
  expect(machineOf('', '', root)).toEqual({ main: 'D:/w/a', runs: 'D:/w/a/tools/runner/.runs', hc: 'hc', py: 'python3' })   // no settings file: the checkout this panel is in
})

test('#5315 the panel opens in every checkout next to the main one, only there', () => {
  expect(workFolder('D:/w/a').test('d:\\w\\wt-5\\tools')).toBe(true)
  expect(workFolder('D:/w/a').test('D:/w')).toBe(true)
  expect(workFolder('D:/w/a').test('D:/w2/a')).toBe(false)
  expect(workFolder('/srv/factory/a').test('/srv/factory/wt-5')).toBe(true)
})

test('#5315 a missing watchdog is started with the paths of the settings', () => {
  const argv = watchdogArgv(machineOf(PC, LINUX, '/x/a/tools/mods/oren-lanes'))
  expect(argv.slice(0, 2)).toEqual(['/usr/local/bin/hc', 'run'])
  expect(argv.slice(argv.indexOf('--name'))).toEqual(['--name', 'watchdog', '--cwd', '/srv/factory/a', '/usr/bin/python3', 'tools/runner/watchdog.py'])
})

test('#5693 a detached watchdog is healthy while its heartbeat is fresh', () => {
  const none = '{"terminals":[{"name":"inbox"}]}'
  expect(watchdogMissing(none, '', String((NOW - 180_000) / 1000), NOW)).toBe(false)
  expect(watchdogMissing(none, '', String((NOW - 181_000) / 1000), NOW)).toBe(true)
  expect(watchdogMissing(none, '', '', NOW)).toBe(true)
})

test('#5326 the panel starts no watchdog while the factory is on another machine', () => {
  const none = '{"terminals":[{"name":"inbox"}]}', live = '{"terminals":[{"name": "watchdog"}]}'
  expect(watchdogMissing(none, '', '', NOW)).toBe(true)
  expect(watchdogMissing(live, '', '', NOW)).toBe(false)
  expect(watchdogMissing(none, '{"to": "server", "phase": "away"}', '', NOW)).toBe(false)
  expect(watchdogMissing(none, '{torn', '', NOW)).toBe(false)
})

test('#5327 while the factory is away the pane shows the other machine, and with the link down only the time of its last data', () => {
  const mark = '{"to": "server", "phase": "away"}', at = NOW / 1000 - 60
  const meta = (over: object) => JSON.stringify({ to: 'server', ok: true, at, ...over })
  expect(awayOf('', meta({}), NOW)).toBe(null)
  expect(awayOf(mark, meta({}), NOW)).toEqual({ to: 'server', down: '', at: at * 1000 })
  expect(awayOf(mark, meta({ ok: false }), NOW)!.down).toBe('No link to server. Last data: 14:59')
  expect(awayOf(mark, meta({ at: NOW / 1000 - 3600 }), NOW)!.down).toBe('server has no new data. Last data: 14:00')
  for (const none of ['', '{torn', meta({ to: 'laptop' }), meta({ at: 0 })]) expect(awayOf(mark, none, NOW)!.down).toBe('No data from server yet.')
  expect(awayOf('{torn', '', NOW)!.to).toBe('another machine')
  const src = readFileSync(new URL('./register.tsx', import.meta.url), 'utf8')   // and every number of the pane is read from the fetched folder while away
  for (const f of ['gh_cache', 'stats', 'governor', 'owner_q', 'pc', 'desks', 'progress_alarm', 'canary', 'control_health', 'remote_refused', 'queue']) expect(src).not.toMatch('${RUNS}/' + f + '.json')
  expect(src).toMatch('const DIR = away ? `${RUNS}/away_view` : RUNS')
})

test('#305 every process call goes through pythonw + quiet.py', () => {
  expect(quietArgv(machineOf(PC, '', '/x/a/tools/mods/oren-lanes'), ['gh', 'x'])).toEqual(['D:/py/pythonw.exe', 'D:/w/a/tools/runner/quiet.py', 'gh', 'x'])
  expect(quietArgv(machineOf(PC, LINUX, '/x/a/tools/mods/oren-lanes'), ['gh', 'x'])).toEqual(['/usr/bin/python3', '/srv/factory/a/tools/runner/quiet.py', 'gh', 'x'])   // no windowless twin off Windows
  const src = readFileSync(new URL('./register.tsx', import.meta.url), 'utf8')
  const direct = src.split(String.fromCharCode(10)).filter(l => /\$\.process\.(run|spawn|exec)\(/.test(l) && !l.includes('quietArgv('))
  expect(direct).toEqual([])
  expect((src.match(/quietRun\(\$, (?!m, )[^\n]*/g) ?? [])).toEqual([])   // #5315: every call passes the machine's paths
})

test('#297 cloud row waiting review shows the PR number even without a PR in the list; #263 manual', () => {
  const cl = (over: object) => ({ n: 269, title: 'Quiet', state: 'waiting review', last: minAgo(5), stale: false, pr: 'https://github.com/x/y/pull/270', session: '', ...over })
  const open = [{ number: 269, title: 'Quiet', labels: L('in-progress', 'cloud') }]
  const t1 = panel(base({ open, prs: [], cloud: [cl({})] })).lanes[0]!.text
  expect(t1).toMatch(/^.{1,3}#269 Quiet . waiting review . PR #270 . \d\d:\d\d$/)
  expect(panel(base({ open, prs: [], cloud: [cl({ manual: true })] })).lanes[0]!.text).toMatch(/PR #270 . manual . \d\d:\d\d$/)
})

test('#306 the panel shows the cloud desks line (.runs/desks.json text), red when a desk is down', () => {
  expect(panel(base()).desks).toBe(null)
  expect(panel(base({ desks: 'cloud desks: inbox ok · ask ok' })).desks).toEqual({ text: 'cloud desks: inbox ok · ask ok', tone: 'dim' })
  expect(panel(base({ desks: 'cloud desks: inbox ok · ask down' })).desks!.tone).toBe('red')
})

test('#890 the panel lists a stuck control session in red, nothing otherwise', () => {
  expect(panel(base()).control).toBe(null)
  expect(panel(base({ control: 'NEEDS-ATTENTION: control session inbox frozen since 14:05' })).control!.tone).toBe('red')
})

test('#330 the panel shows the canary line (.runs/canary.json text), red on NEEDS-ATTENTION', () => {
  expect(panel(base()).canary).toBe(null)
  expect(panel(base({ canary: 'flow ok 14:45' })).canary).toEqual({ text: 'flow ok 14:45', tone: 'dim' })
  expect(panel(base({ canary: 'NEEDS-ATTENTION: canary #401 step pr late (30 min)' })).canary!.tone).toBe('red')
})

import { fromCache, modeRecord } from './lanes'

test('#329 the panel reads GitHub only from the shared cache (.runs/gh_cache.json), never when stale', () => {
  const L = (...n: string[]) => n.map(name => ({ name }))
  const cache = {
    ts: 1000, closed_total: 250,
    open: [{ number: 9, title: 'nine', body: 'b', labels: L('in-progress'), comments: [] }],
    closed: [{ number: 7, title: 'seven', labels: L('pack'), closedAt: '2026-11-26T08:00:00Z' }],
    prs: [{ number: 20, headRefName: 'lane/9', state: 'OPEN', createdAt: 'x', mergeable: 'CONFLICTING', statusCheckRollup: [{ state: 'FAILURE' }] }, { number: 19, headRefName: 'lane/7', state: 'MERGED' }],
  }
  const g = fromCache(JSON.stringify(cache), 1060 * 1000)
  expect(g.issues).toEqual([{ number: 9, title: 'nine', body: 'b', labels: L('in-progress') }])
  expect(g.closed.map(c => c.number)).toEqual([7])
  expect(g.prs.map(p => p.headRefName)).toEqual(['lane/9'])
  expect(g.prs[0].mergeable).toBe('CONFLICTING')
  expect(g.prs[0].statusCheckRollup).toEqual([{ state: 'FAILURE' }])
  expect(g.closedTotal).toBe(250)
  let err = ''
  try { fromCache(JSON.stringify(cache), 1400 * 1000) } catch (e) { err = String(e) }
  expect(err).toMatch('GitHub cache 400 s old')
})

test('#5720 UP NEXT follows the runner ladder, leaves out rung 5 and shows the rung words', () => {
  const open = [
    { number: 1, title: 'factory P1', labels: L('ready-for-agent', 'P1') },
    { number: 2, title: 'factory P3', labels: L('ready-for-agent', 'P3') },
    { number: 3, title: 'stopper', labels: L('ready-for-agent', 'P0', 'tier-2') },
    { number: 4, title: 'game task', labels: L('ready-for-agent', 'area:game', 'P3') },
    { number: 5, title: 'express', labels: L('ready-for-agent', 'express', 'P3') },
  ]
  const p = panel(base({ open, ladder: [[3, 'show stopper'], [5, 'owner order'], [4, 'project'], [1, 'high']] }))
  expect(p.issues.next).toEqual([3, 5, 4, 1])
  expect(p.next.map(r => r.text)).toEqual(['show stopper · #3 stopper', '⚡ owner order · #5 express', 'project · #4 game task', 'high · #1 factory P1'])
  expect(p.starts.text).toBe('next start: #3')
  const none = panel(base({ open, ladder: null }))
  expect(none.issues.next).toEqual([])
  expect(none.starts.text).toMatch('next start unknown')
})

test('#712 the panel shows the owner mode and the Mode button cycles normal -> fast -> save -> normal', () => {
  expect(panel(base()).mode).toEqual({ text: 'mode: normal', tone: 'dim' })
  expect(panel(base()).modeNext).toBe('fast')
  const g = { override: { mode: 'fast', until_reset: true } }
  expect(panel(base({ gov: g as never })).mode).toEqual({ text: 'mode: FAST until reset', tone: 'amber' })
  expect(panel(base({ gov: g as never })).modeNext).toBe('save')
  expect(panel(base({ gov: { override: { mode: 'save' } } as never })).modeNext).toBe('normal')
  expect(modeRecord('fast', 1000)).toEqual({ mode: 'fast', set: 1000, until: 1000 + 10800, until_reset: false })
})

test('#3256 plan read: once a day, and after a failed read at most once an hour (not every 60 s)', () => {
  const H = 3600e3, now = 100 * 24 * H
  expect(planReadDue(0, 0, now)).toBe(true)                      // never read, never tried
  expect(planReadDue(now - 2 * H, 0, now)).toBe(false)           // read 2 h ago: not due
  expect(planReadDue(now - 25 * H, 0, now)).toBe(true)           // read 25 h ago: due
  expect(planReadDue(now - 25 * H, now - 60e3, now)).toBe(false) // tried and failed 60 s ago: wait
  expect(planReadDue(now - 25 * H, now - 2 * H, now)).toBe(true) // failed 2 h ago: try again
})
