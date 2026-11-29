import { expect, test } from 'claude-code/testing'
import { ctxVsLimit, inspectorParts, accountUsage, ctxPercent, fiveReset, inspectorText, modelName, pct, readCache, roleOf, sessionShare, shareWhy, statusText } from './format'

test('status text', () => {
  expect(statusText({ model: 'claude-opus-5-5', effort: 'high', ctx: 42, mine: 3, five: 41, week: 62 })).toBe('Opus 5.5 high \u00b7 ctx 42% \u00b7 this session 3% of week \u00b7 5h 41% \u00b7 week 62%')
  expect(statusText({ model: 'claude-sonnet-5-5', effort: 'medium', ctx: 1, mine: 3, five: 41, week: 62 })).toMatch('Sonnet 5.5 medium \u00b7 ')
  expect(statusText({ model: 'claude-sonnet-5-5', ctx: 9, mine: 3, five: 1, week: 2 })).toBe('Sonnet 5.5 \u00b7 ctx 9% \u00b7 this session 3% of week \u00b7 5h 1% \u00b7 week 2%')
  expect(statusText({ model: 'weird-model', effort: 'low' })).toMatch('weird-model low \u00b7 ')
  expect(pct(0.74)).toBe('0.7%')
  expect(statusText({ model: 'claude-opus-5-5', mine: 0.7, five: 41, week: 62 })).toMatch('this session 0.7% of week')
})

test('line is all English: no Hebrew letters in any variant', () => {
  const he = /[\u0590-\u05ff]/
  const base = { model: 'claude-opus-5-5', effort: 'high', ctx: 42, mine: 3, five: 41, week: 62 }
  for (const t of [statusText(base), statusText({}), inspectorText({ ...base, ownerQ: 2, prsWaiting: 1, cacheAge: 30 }), inspectorText({ ...base }), inspectorText({})])
    expect(he.test(t)).toBe(false)
})

test('missing inputs degrade: n/a with the reason', () => {
  expect(statusText({})).toBe('ctx n/a \u00b7 this session n/a \u00b7 5h n/a \u00b7 week n/a')
  expect(statusText({ mine: null, mineWhy: 'no usage_by_entity data', five: 5, week: null })).toBe('ctx n/a \u00b7 this session n/a (no usage_by_entity data) \u00b7 5h 5% \u00b7 week n/a')
  expect(statusText({ mine: null, mineWhy: 'stale', ctx: 0 })).toMatch('ctx 0% \u00b7 this session n/a (stale)')
  expect(modelName('claude-fable-5-2')).toBe('Fable 5.2')
})

test('n/a reason: missing, stale, other session', () => {
  const now = 1_800_000_000e3
  const f = (at: number) => JSON.stringify({ at, sessions: { s1: { week_pct: 3 } } })
  expect(shareWhy(f(now / 1000), 's1', now)).toBe('')
  expect(shareWhy(f(now / 1000 - 4 * 3600), 's1', now)).toBe('stale')
  expect(shareWhy(f(now / 1000), 'zzz', now)).toBe('no data for this session')
  expect(shareWhy('', 's1', now)).toBe('no usage_by_entity data')
  expect(shareWhy('junk', 's1', now)).toBe('no usage_by_entity data')
})

test('context-window use: usage shapes, event fallback, unknown -> null', () => {
  expect(ctxPercent({ context: { window: 200_000, percent: 42 } })).toBe(42)
  expect(ctxPercent({ context: { tokens: 1, window: 100, percent: 7 } })).toBe(7)
  expect(ctxPercent({ context: { tokens: 50_000, window: 200_000 } })).toBe(25)
  expect(ctxPercent({}, { context: { tokens: 100, window: 1000 } })).toBe(10)
  expect(ctxPercent({ rateLimits: [] })).toBe(null)
  expect(ctxPercent(undefined, null)).toBe(null)
  expect(ctxPercent({ context: { tokens: 5, window: 0 } })).toBe(null)
})

test('session share: stale, bad, unknown', () => {
  const now = 1_800_000_000e3
  const f = (at: number) => JSON.stringify({ at, sessions: { s1: { week_pct: 3 } } })
  expect(sessionShare(f(now / 1000 - 60), 's1', now)).toBe(3)
  expect(sessionShare(f(now / 1000 - 4 * 3600), 's1', now)).toBe(null)
  expect(sessionShare(f(now / 1000), 'zzz', now)).toBe(null)
  expect(sessionShare('not json', 's1', now)).toBe(null)
  expect(sessionShare('', 's1', now)).toBe(null)
  expect(sessionShare(JSON.stringify({ at: now / 1000, sessions: { s1: { week_pct: null } } }), 's1', now)).toBe(null)
})

test('account usage: rateLimits, fallback to usage.json, n/a', () => {
  const lim = [{ kind: 'five_hour', percentUsed: 41 }, { kind: 'seven_day', percentUsed: 62 }]
  expect(accountUsage(lim, '')).toEqual({ five: 41, week: 62 })
  expect(accountUsage([], '{"five_h_pct": 10, "week_pct": 20}')).toEqual({ five: 10, week: 20 })
  expect(accountUsage([], 'junk')).toEqual({ five: null, week: null })
  expect(accountUsage(undefined, '')).toEqual({ five: null, week: null })
})

test('inspector line: 4 parts, plain questions, stale -> ?, English', () => {
  const base = { model: 'claude-opus-5-5', effort: 'high', ctx: 42, mine: 3, five: 41, week: 62 }
  const t = inspectorText({ ...base, fiveResetAt: '18:30', ownerQ: 2, prsWaiting: 1, cacheAge: 30 })
  expect(inspectorParts({ ...base, ownerQ: 2, prsWaiting: 1, cacheAge: 30 }).length).toBe(4)   // model+ctx+week, 5h, questions, PRs
  expect(inspectorParts({ ...base })[0]).toBe('Opus 5.5 high \u00b7 ctx 42% \u00b7 this session 3% of week \u00b7 week 62%')
  expect(t).toMatch('5h 41% \u21bb18:30')
  expect(t).toMatch('owner Qs 2')
  expect(t).not.toMatch('\x1b')   // #1211: no raw ANSI codes in the status line
  expect(t).toMatch('PRs wait OK 1')
  expect(inspectorText({ ...base, ownerQ: 0, prsWaiting: 0, cacheAge: 5 })).not.toMatch('\x1b[31m')
  expect(inspectorText({ ...base, ownerQ: null, prsWaiting: null, cacheAge: 1200 })).toMatch('owner Qs ? (20m) \u00b7 PRs wait OK ? (20m)')
  expect(inspectorText({ ...base })).toMatch('owner Qs ? \u00b7 PRs wait OK ?')
  expect(inspectorText({ five: 1, mine: null, mineWhy: 'stale' })).toBe('ctx n/a \u00b7 this session n/a (stale) \u00b7 week n/a \u00b7 5h 1% \u00b7 owner Qs ? \u00b7 PRs wait OK ?')
})

test('cache: fresh, stale (> 10 min), bad', () => {
  const now = 1_800_000_000e3
  const f = (at: number) => JSON.stringify({ at, owner_q: 1, prs_waiting: 2 })
  expect(readCache(f(now / 1000 - 60), now).data).toEqual({ at: now / 1000 - 60, owner_q: 1, prs_waiting: 2 })
  expect(readCache(f(now / 1000 - 700), now)).toEqual({ data: null, age: 700 })
  expect(readCache('junk', now)).toEqual({ data: null, age: null })
  expect(roleOf(JSON.stringify({ inspector: { session: 'a' }, inbox: { session: 'b' } }), 'a')).toBe('inspector')
  expect(roleOf('', 'a')).toBe('')
  expect(fiveReset([{ kind: 'five_hour', resetsAt: 1_800_003_600 }], '')).toMatch(/^\d\d:\d\d$/)
  expect(fiveReset([], '{"buckets":[{"kind":"five_hour","reset":1800003600}]}')).toMatch(/^\d\d:\d\d$/)
  expect(fiveReset([], '')).toBe('')
})

test('no gh / GraphQL call in the mod code', async () => {
  const { readFileSync } = await import('node:fs')
  for (const f of ['format.ts', 'register.ts']) {
    const src = readFileSync(new URL(`./${f}`, import.meta.url), 'utf8')
    expect(/\bgh\b|graphql|api\.github|child_process|\bfetch\(/i.test(src)).toBe(false)
  }
})

test('#1213 a control session shows its context against the refresh limit', () => {
  expect(statusText({ ctx: 9, ctxTokens: 120_000, ctxLimit: 150_000 })).toMatch('ctx 120k/150k \u00b7')
  expect(statusText({ ctx: 9 })).toMatch('ctx 9% \u00b7')
  expect(ctxVsLimit(JSON.stringify({ _ctx: { inbox: 90_000 }, _ctx_limit: 150_000 }), 'inbox')).toEqual({ tokens: 90_000, limit: 150_000 })
  expect(ctxVsLimit('', 'inbox')).toEqual({ tokens: null, limit: null })
  expect(ctxVsLimit(JSON.stringify({ _ctx: {} , _ctx_limit: 150_000 }), 'inbox')).toEqual({ tokens: null, limit: 150_000 })
})
