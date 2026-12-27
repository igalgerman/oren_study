import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { OrenLanesData, Row } from '../types/index'
import {
  finishedRuns, isLive, parseWindows, statusLine, trunc, usageJson, planJson, planReadDue, rereadAskedMs, refreshAction, withTimeout, parseGov, parseConfig, parseEvents, panel, quietArgv, fromCache, modeRecord, checkoutOf, machineOf, watchdogArgv, watchdogMissing, workFolder, awayOf,
} from './lanes'
import type { CloudLane, Gov, Issue, Ladder, Limit, Machine, Pr, Win } from './lanes'

let planTriedAt = 0   // #3256: last plan read attempt (memory only)
const PANE = 'oren-lanes'
// #5315: the settings files of the checkout this panel was loaded from (config.local.toml = the owner's untracked overrides, they win, #1837)
const configs = ($: { plugin: { root: string } }) => ['config.toml', 'config.local.toml'].map(f => `${checkoutOf($.plugin.root)}/tools/runner/${f}`)
const machine = async ($: { plugin: { root: string }; fs: { read: (p: string) => Promise<unknown> } }): Promise<Machine> => {
  const [toml, local] = await Promise.all(configs($).map(async p => { try { return (await $.fs.read(p)) as string } catch { return '' } }))
  return machineOf(toml!, local!, $.plugin.root)
}
// $.process.run has no hide-window option: every call goes through pythonw (no console) -> quiet.py (CREATE_NO_WINDOW child)
const quietRun = ($: { process: { run: (argv: string[], init?: any) => Promise<any> } }, m: Machine, argv: string[], init?: any) =>
  $.process.run(quietArgv(m, argv), init)
const DATA = { plugin: 'oren-lanes', key: 'data' } as const
// an atom, so every refresh REDRAWS the pane (a plain $.state.get in render did not subscribe)
const dataAtom = atom(DATA, null as OrenLanesData | null, { shape: 'data-3' })
const LIVE = { plugin: 'oren-lanes', key: 'live' } as const

export const register: Register = on => {
  let timer: { cancel: () => void } | undefined
  let busy = false
  let busySince = 0       // #3602: when the running refresh started
  let handledAsk = 0      // #3602: the newest usage re-read request (ms) already honoured

  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'lanes', description: 'Open the Oren lanes pane' })
    const m = await machine($), RUNS = m.runs, [CONFIG, CONFIG_LOCAL] = configs($), ROOT = workFolder(m.main)
    if (ROOT.test(e.cwd)) void $.ui.open({ id: PANE, title: 'Oren lanes' })

    const readText = async (p: string) => { try { return (await $.fs.read(p)) as string } catch { return '' } }
    const json = async <T,>(argv: string[], what: string, errors: string[]): Promise<T | null> => {
      try {
        const r = await quietRun($, m, argv, { timeoutMs: 90000 })
        if (r.exitCode !== 0) throw new Error(trunc(r.stderr.trim() || `exit ${r.exitCode}`, 60))
        return JSON.parse(r.stdout) as T
      } catch (err) { errors.push(`${what} unavailable: ${trunc(String(err), 60)}`); return null }
    }

    const refresh = async () => {
      // #3602: the watchdog's usage re-read request (.runs/usage_reread.request): a refresh stuck for over 2 min is replaced by a new one; the request is honoured once
      const asked = rereadAskedMs(await readText(`${RUNS}/usage_reread.request`)), nowMs0 = await $.clock.now()
      const act = refreshAction(busy, busySince, nowMs0, asked, handledAsk)
      if (act === 'skip') return
      if (asked > handledAsk) handledAsk = asked
      busy = true; busySince = nowMs0
      try {
        const errors: string[] = []
        // #5327: while the factory is on another machine every number here is that machine's (away_view.py fetches it); nothing local is current
        const away = awayOf(await readText(`${RUNS}/moved_away.json`), await readText(`${RUNS}/away_view/meta.json`), await $.clock.now())
        if (away?.down) {
          await update($, dataAtom, () => ({ panel: null, errors: [away.down], updatedAt: away.at, away: away.to }))
          $.ui.status(away.down)
          return
        }
        if (away) errors.push(`factory on ${away.to}`)
        const DIR = away ? `${RUNS}/away_view` : RUNS
        let windows: Win[] = []
        try {
          if (away) windows = parseWindows(await readText(`${DIR}/windows.json`))
          else {
            const r = await quietRun($, m, [m.hc, 'ls', '--json'], { timeoutMs: 10000 })
            if (r.exitCode !== 0) throw new Error(`hc exit ${r.exitCode}`)
            windows = parseWindows(r.stdout)
            const heartbeat = await readText(`${RUNS}/pc_heartbeat`)
            if (watchdogMissing(r.stdout, await readText(`${RUNS}/moved_away.json`), heartbeat, await $.clock.now())) {
              const start = await quietRun($, m, watchdogArgv(m), { timeoutMs: 15000 })
              if (start.exitCode === 0) $.ui.toast('watchdog restarted')
            }
          }
        } catch (err) {
          errors.push(`windows unavailable: ${trunc(String(err), 60)}`)
        }
        let open: Issue[] | null = null
        let closed: Issue[] = []
        let prs: Pr[] = []
        try {   // #329: GitHub only from the shared cache (the watchdog reads it once a minute); no gh call here
          const gh = fromCache(await readText(`${DIR}/gh_cache.json`), await $.clock.now())
          open = gh.issues; closed = gh.closed; prs = gh.prs
        } catch (err) { errors.push(`backlog unavailable: ${trunc(String(err), 60)}`) }
        const theirs = async <T,>(file: string, what: string): Promise<T | null> => {   // #5327: what the other machine's command said
          try { return JSON.parse(await readText(`${DIR}/${file}`)) as T } catch { errors.push(`${what} unavailable`); return null }
        }
        const cloud = (away ? await theirs<CloudLane[]>('cloud.json', 'cloud lanes')
          : await json<CloudLane[]>([m.py, `${m.main}/tools/runner/remote.py`, 'cloud'], 'cloud lanes', errors)) ?? []   // #136 (remote.py reads through the same cache)

        let questions = 0
        if (away) questions = (await theirs<number>('questions.json', 'owner questions')) ?? 0
        else try {   // #193: open owner questions (the pinned 'Questions for the owner' issue)
          const r = await quietRun($, m, [m.py, `${m.main}/tools/runner/owner_q.py`, 'open'], { timeoutMs: 60000 })
          if (r.exitCode !== 0) throw new Error(`owner_q exit ${r.exitCode}`)
          questions = r.stdout.split('\n').filter(l => /^[0-9a-f]{12}\s/.test(l)).length
        } catch (err) { errors.push(`owner questions unavailable: ${trunc(String(err), 50)}`) }
        let questionIssue: number | undefined
        try { questionIssue = JSON.parse(await readText(`${DIR}/owner_q.json`)).issue || undefined } catch { /* none yet */ }

        let limits: Limit[] = []
        try {
          limits = ((await withTimeout($.session.usage(), 30000)).rateLimits ?? []) as any   // #3602: a read that never answers gives up after 30 s
          let prevU = null
          try { prevU = JSON.parse(await readText(`${RUNS}/usage.json`)) } catch { /* first write */ }
          const u = usageJson(limits, await $.clock.now(), prevU)
          if (u) await $.fs.write(`${RUNS}/usage.json`, JSON.stringify(u))   // #239/#706: read by the runner's usage governor
        } catch { /* no reading */ }
        try {   // #706: the plan label once a day; only subscriptionType is kept
          let last = 0
          try { last = Date.parse(JSON.parse(await readText(`${RUNS}/plan.json`)).at) || 0 } catch { /* none yet */ }
          const nowMs = await $.clock.now()
          if (planReadDue(last, planTriedAt, nowMs)) {
            planTriedAt = nowMs   // #3256: a failed read waits an hour, not 60 s
            const r = await quietRun($, m, ['claude', 'auth', 'status'], { timeoutMs: 30000 })
            const pj = r.exitCode === 0 ? planJson(r.stdout, await $.clock.now()) : null
            if (pj) await $.fs.write(`${RUNS}/plan.json`, JSON.stringify(pj))
          }
        } catch { /* no plan read */ }

        const where: Record<number, string> = {}
        for (const i of open ?? []) {
          if ((i.labels ?? []).some(l => l.name === 'in-progress')) where[i.number] = (await readText(`${DIR}/${i.number}/where`)).trim()
        }
        let pc: { text: string; alarm?: boolean } | null = null
        try { pc = JSON.parse(await readText(`${DIR}/pc.json`)) } catch { /* #293 not there yet */ }
        let refusedAt: number | undefined
        let refusedUntil: number | undefined
        try { ({ at: refusedAt, until: refusedUntil } = JSON.parse(await readText(`${DIR}/remote_refused.json`))) } catch { /* no refusal */ }

        let ladder: Ladder | null = null
        try { ladder = JSON.parse(await readText(`${DIR}/queue.json`)).ladder ?? null } catch { /* said below */ }
        if (!ladder) errors.push('queue order unavailable')   // #5720: UP NEXT is the runner's order

        const prev = (await $.state.get(LIVE)).value ?? []
        if (!errors.some(x => x.startsWith('windows'))) {
          for (const n of finishedRuns(prev, windows)) $.ui.toast(`${n} finished`)
          await $.state.set(LIVE, windows.filter(isLive).map(w => w.name))
        }
        // GitHub slow or offline: keep showing the last good panel instead of an empty one
        const prevData = await read($, dataAtom)
        const now = await $.clock.now()
        const data: OrenLanesData = !open && prevData?.panel ? {
          ...prevData,
          errors: [`GitHub slow — showing data from ${new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Jerusalem', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(prevData.updatedAt))}`],
        } : {
          panel: panel({
            now, open: open ?? [], closed, prs, wins: windows, cloud, events: parseEvents(await readText(`${DIR}/stats.jsonl`)), where,
            gov: parseGov(await readText(`${DIR}/governor.json`)) as Gov | null, limits, questions, questionIssue, pc, ladder, refusedAt, refusedUntil, desks: parseGov(await readText(`${DIR}/desks.json`))?.text ?? '',   // #306
            canary: [parseGov(await readText(`${DIR}/progress_alarm.json`))?.text, parseGov(await readText(`${DIR}/canary.json`))?.text].filter(Boolean).join(' · '),   // #330 + #891 (no-progress alarm)
            control: parseGov(await readText(`${DIR}/control_health.json`))?.text ?? '',   // #890
            cfg: parseConfig(await readText(away ? `${DIR}/lanes.toml` : CONFIG!), away ? '' : await readText(CONFIG_LOCAL!)),
          }),
          errors, updatedAt: away ? away.at : now, away: away?.to,
        }
        await update($, dataAtom, () => data)
        if (data.panel) $.ui.status(statusLine(data.panel))
      } catch (err) {
        $.ui.log(`oren-lanes: ${String(err)}`, { to: 'debug' })
      } finally {
        busy = false
      }
    }

    timer?.cancel()
    timer = $.clock.every(60000, () => { void refresh() })   // #329: 60 s, from the cache only
    void refresh()
    refreshRef = refresh

    return next(e)
  })

  let refreshRef: () => Promise<void> = async () => {}

  on('command.run', { command: 'lanes' }, async $ => {
    await $.ui.open({ id: PANE, title: 'Oren lanes' })
    void refreshRef()
    return { text: 'Oren lanes pane opened.' }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const d = await read($, dataAtom)
    const width = Math.max(20, (e.props.bodyColumns ?? 40) - 2)
    const color = { red: 'red', amber: 'yellow' } as Record<string, string>
    const row = (r: Row, bold = false) => <Text color={color[r.tone]} dimColor={r.tone === 'dim'} bold={bold}>{trunc(r.text, width)}</Text>
    const head = (s: string) => <Box marginTop={1}><Text bold>{trunc(s, width)}</Text></Box>
    if (!d?.panel) return <Text dimColor>{d?.errors[0] ?? 'Loading…'}</Text>
    const p = d.panel
    return (
      <Box flexDirection="column">
        {p.header.map((r, k) => row(r, k === 0))}
        {p.needsYou ? row(p.needsYou, true) : null}
        {p.pc ? row(p.pc) : null}
        {p.desks ? row(p.desks) : null}
        {p.canary ? row(p.canary) : null}
        {p.control ? row(p.control) : null}
        {d.errors.map(s => row({ text: s, tone: 'dim' }))}
        {head(p.lanesHead)}
        {row(p.starts)}
        {p.lanes.map(r => row(r))}
        <Box marginTop={1}>{row(p.prs)}</Box>
        {p.next.length > 0 && head('UP NEXT')}
        {p.next.map(r => row(r))}
        {p.nextMore > 0 ? row({ text: `… and ${p.nextMore} more`, tone: 'dim' }) : null}
        {head(p.doneHead)}
        {p.done.map(r => row(r))}
        <Box marginTop={1}>{row(p.forecast)}</Box>
        <Box marginTop={1}>{row(p.mode)}</Box>
        {d.away ? null : <Box><Button key="mode" label={`Mode → ${p.modeNext}`} onPress={async () => { await $.fs.write(`${(await machine($)).runs}/override.json`, JSON.stringify(modeRecord(p.modeNext, Date.now() / 1000))); void refreshRef() }} /></Box>}
        <Box marginTop={1}><Button key="refresh" label="Refresh" onPress={() => void refreshRef()} /></Box>
        {row({ text: 'updated ' + new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Jerusalem', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }).format(new Date(d.updatedAt)) + ' · every 30 s', tone: 'dim' })}
      </Box>
    )
  })
}
