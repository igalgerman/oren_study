import { expect, test } from 'claude-code/testing'
import { inspectorParts, accountUsage, fiveReset, inspectorText, modelName, pct, readCache, roleOf, sessionShare, statusText } from './format'

test('status text', () => {
  expect(statusText({ model: 'claude-opus-5-5', effort: 'high', mine: 3, five: 41, week: 62 })).toBe('Opus 5.5 high · אני 3% מהשבוע · 5h 41% · שבוע 62%')
  expect(statusText({ model: 'claude-sonnet-5-5', effort: 'medium', mine: 3, five: 41, week: 62 })).toMatch('Sonnet 5.5 medium · ')
  expect(statusText({ model: 'claude-sonnet-5-5', mine: 3, five: 1, week: 2 })).toBe('Sonnet 5.5 · אני 3% מהשבוע · 5h 1% · שבוע 2%')
  expect(statusText({ model: 'weird-model', effort: 'low' })).toMatch('weird-model low · ')
  expect(pct(0.74)).toBe('0.7%')
  expect(statusText({ model: 'claude-opus-5-5', mine: 0.7, five: 41, week: 62 })).toMatch('אני 0.7% מהשבוע')
})

test('missing inputs degrade', () => {
  expect(statusText({})).toBe('אני n/a · 5h n/a · שבוע n/a')
  expect(statusText({ mine: null, five: 5, week: null })).toBe('אני n/a · 5h 5% · שבוע n/a')
  expect(modelName('claude-fable-5-2')).toBe('Fable 5.2')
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

test('inspector line: 4 parts, red questions, stale -> ?', () => {
  const base = { model: 'claude-opus-5-5', effort: 'high', mine: 3, five: 41, week: 62 }
  const t = inspectorText({ ...base, fiveResetAt: '18:30', ownerQ: 2, prsWaiting: 1, cacheAge: 30 })
  expect(inspectorParts({ ...base, ownerQ: 2, prsWaiting: 1, cacheAge: 30 }).length).toBe(4)   // model+week, 5h, questions, PRs
  expect(t).toMatch('5h 41% ↻18:30')
  expect(t).toMatch('\x1b[31mשאלות 2\x1b[0m')
  expect(t).toMatch('ממתינים ל-OK 1')
  expect(inspectorText({ ...base, ownerQ: 0, prsWaiting: 0, cacheAge: 5 })).not.toMatch('\x1b[31m')
  expect(inspectorText({ ...base, ownerQ: null, prsWaiting: null, cacheAge: 1200 })).toMatch('שאלות ? (20m) · ממתינים ל-OK ? (20m)')
  expect(inspectorText({ ...base })).toMatch('שאלות ? · ממתינים ל-OK ?')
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
