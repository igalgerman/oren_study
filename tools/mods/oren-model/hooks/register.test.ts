import { expect, test } from 'claude-code/testing'
import { readFileSync } from 'node:fs'
import { register } from './register'

const setup = (over: any = {}) => {
  const hooks: Record<string, any> = {}
  register(((name: string, fn: any) => { hooks[name] = fn }) as any)
  const status: string[] = []
  let tick: any
  const files: Record<string, string> = over.files ?? {}
  const $ = {
    plugin: { root: over.root ?? 'D:\\w\\a\\tools\\mods\\oren-model' },
    fs: { read: async (p: string) => { if (!(p in files)) throw new Error('nofile'); return files[p] } },
    clock: { now: async () => 1_800_000_000e3, every: (_: number, f: any) => { tick = f; return { cancel() {} } } },
    session: { id: async () => 's1', usage: async () => { if (over.usageThrows) throw new Error('x'); return { rateLimits: over.limits ?? [], ...(over.usageExtra ?? {}) } } },
    ui: { status: (t: string) => status.push(t) },
  }
  return { hooks, $, status, tick: () => tick }
}
const nextGen = async function* (e: any) { return e }
const drain = async (g: any) => { let r = await g.next(); while (!r.done) r = await g.next(); return r.value }
const wait = () => new Promise(r => setTimeout(r, 20))
const R = 'D:/w/a/tools/runner/.runs'
const CONF = 'D:/w/a/tools/runner/config'

test('turn.step returns next(e) unchanged, also for subagents and odd input', async () => {
  const { hooks, $ } = setup()
  for (const e of [{ model: 'claude-opus-5-5', effort: 'high' }, { agentId: 'x', model: 'claude-haiku-5-5' }, {}, null as any]) {
    const same = { sentinel: 1 }
    const chunks: any[] = []
    const g = hooks['turn.step']($, e, async function* (x: any) { yield 'c'; return x === e ? same : null })
    let r = await g.next()
    while (!r.done) { chunks.push(r.value); r = await g.next() }
    expect(r.value).toBe(same); expect(chunks).toEqual(['c'])
  }
})

test('status shows model + usage, ignores subagent steps, and never throws', async () => {
  const { hooks, $, status } = setup({
    limits: [{ kind: 'five_hour', percentUsed: 41 }, { kind: 'seven_day', percentUsed: 62 }],
    usageExtra: { context: { window: 200_000, percent: 42 } },
    files: { [`${R}/usage_by_entity.json`]: JSON.stringify({ at: 1_800_000_000, sessions: { s1: { week_pct: 3 } } }) },
  })
  await hooks['session.start']($, { cwd: 'x' }, async (e: any) => e)
  await wait()
  expect(status[status.length - 1]).toBe('ctx 42% \u00b7 this session 3% of week \u00b7 5h 41% \u00b7 week 62%')   // no model yet
  await drain(hooks['turn.step']($, { model: 'claude-opus-5-5', effort: 'high' }, nextGen))
  await wait()
  expect(status[status.length - 1]).toBe('Opus 5.5 high \u00b7 ctx 42% \u00b7 this session 3% of week \u00b7 5h 41% \u00b7 week 62%')
  await drain(hooks['turn.step']($, { agentId: 'a', model: 'claude-haiku-5-5', effort: 'low' }, nextGen))
  await wait()
  expect(status[status.length - 1]).toMatch('Opus 5.5 high')
})

test('#5315 the .runs folder is the one of main_checkout in the settings, config.local.toml first', async () => {
  const share = JSON.stringify({ at: 1_800_000_000, sessions: { s1: { week_pct: 3 } } })
  const last = async (files: Record<string, string>) => {
    const s = setup({ files }); await s.hooks['session.start'](s.$, {}, async (e: any) => e); await wait(); return s.status[s.status.length - 1]
  }
  const toml = { [`${CONF}.toml`]: 'main_checkout = "D:/main"   # note\n' }
  expect(await last({ ...toml, 'D:/main/tools/runner/.runs/usage_by_entity.json': share })).toMatch('3% of week')
  expect(await last({ ...toml, [`${CONF}.local.toml`]: 'main_checkout = "/srv/factory/a"', '/srv/factory/a/tools/runner/.runs/usage_by_entity.json': share })).toMatch('3% of week')
  // (#5260) only a top-level key counts: the same name inside a table is another setting
  expect(await last({ ...toml, [`${CONF}.local.toml`]: '[machines.x]\nmain_checkout = "D:/other"\n', 'D:/main/tools/runner/.runs/usage_by_entity.json': share })).toMatch('3% of week')
})

test('nothing readable: n/a everywhere, no throw', async () => {
  const { hooks, $, status } = setup({ usageThrows: true })
  await hooks['session.start']($, {}, async (e: any) => e)
  await wait()
  expect(status[status.length - 1]).toBe('ctx n/a \u00b7 this session n/a (no usage_by_entity data) \u00b7 5h n/a \u00b7 week n/a')
})

test('inspector window: 4 parts from the cache; stale cache -> ?; inbox keeps today\'s line', async () => {
  const mk = (role: string, at: number) => setup({
    limits: [{ kind: 'five_hour', percentUsed: 41 }, { kind: 'seven_day', percentUsed: 62 }],
    files: { [`${R}/control_sessions.json`]: JSON.stringify({ [role]: { session: 's1' } }),
             [`${R}/inspector_mod.json`]: JSON.stringify({ at, owner_q: 2, prs_waiting: 1 }) },
  })
  const last = async (s: any) => { await s.hooks['session.start'](s.$, {}, async (e: any) => e); await wait(); return s.status[s.status.length - 1] }
  const fresh = await last(mk('inspector', 1_800_000_000 - 30))
  expect(fresh).toMatch('owner Qs 2'); expect(fresh).toMatch('PRs wait OK 1'); expect(fresh).toMatch('5h 41%')
  expect(await last(mk('inspector', 1_800_000_000 - 1200))).toMatch('owner Qs ? (20m) \u00b7 PRs wait OK ? (20m)')
  expect(await last(mk('inbox', 1_800_000_000))).toBe('ctx n/a \u00b7 this session n/a (no usage_by_entity data) \u00b7 5h 41% \u00b7 week 62%')
})

test('plugin manifest name explains itself (the engine prints it as the line prefix)', () => {
  const m = JSON.parse(readFileSync(new URL('../.claude-plugin/plugin.json', import.meta.url), 'utf8'))
  expect(m.name).toBe('model-usage')
  expect(m.description).toMatch('context')
  expect(m.description).toMatch('inspector')
  expect(/[\u0590-\u05FF]/.test(JSON.stringify(m))).toBe(false)
})
