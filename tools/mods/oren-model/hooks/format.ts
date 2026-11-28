// Pure formatting for the oren-model status line (#850).
export type StatusIn = { model?: string; effort?: string; mine?: number | null; five?: number | null; week?: number | null }

/** claude-<family>-<major>-<minor> -> 'Family major.minor'; anything else as is. */
export const modelName = (id: string): string => {
  const m = /^claude-([a-z]+)-(\d+)-(\d+)$/.exec(id)
  return m ? `${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}.${m[3]}` : id
}

const num = (n: unknown): n is number => typeof n === 'number' && Number.isFinite(n)

/** 41 -> '41%', 0.74 -> '0.7%'; a missing value is ''. */
export const pct = (n: number | null | undefined): string =>
  !num(n) ? '' : `${n < 1 ? Math.round(n * 10) / 10 : Math.round(n)}%`

export const statusText = ({ model, effort, mine, five, week }: StatusIn): string => {
  const head = model ? [effort ? `${modelName(model)} ${effort}` : modelName(model)] : []
  return [...head, `אני ${pct(mine) || 'n/a'}${pct(mine) ? ' מהשבוע' : ''}`, `5h ${pct(five) || 'n/a'}`, `שבוע ${pct(week) || 'n/a'}`].join(' · ')
}

/** The session's week share from usage_by_entity.json text; null when missing, bad, stale (> 3 h) or unknown id. */
export const sessionShare = (raw: string, id: string, nowMs: number): number | null => {
  try {
    const d = JSON.parse(raw)
    if (!num(d?.at) || nowMs / 1000 - d.at > 3 * 3600) return null
    const w = d.sessions?.[id]?.week_pct
    return num(w) ? w : null
  } catch { return null }
}

/** five_hour / seven_day percent from rateLimits, else from usage.json text ({five_h_pct, week_pct}). */
export const accountUsage = (limits: unknown, usageRaw: string): { five: number | null; week: number | null } => {
  const L = Array.isArray(limits) ? limits : []
  const get = (kind: string) => { const p = L.find((x: any) => x?.kind === kind)?.percentUsed; return num(p) ? p : null }
  let u: any = {}
  try { u = JSON.parse(usageRaw) ?? {} } catch {}
  const f = (v: unknown) => (num(v) ? v : null)
  return { five: get('five_hour') ?? f(u.five_h_pct), week: get('seven_day') ?? f(u.week_pct) }
}

// ---- inspector line (#948): model+week · 5h (+reset) · open owner questions · PRs waiting for the owner's OK ----
const RED = (s: string) => `\x1b[31m${s}\x1b[0m`
export const STALE_S = 600

/** 90 -> '1m', 600 -> '10m', 7200 -> '2h'. */
export const ageText = (s: number): string => (s < 3600 ? `${Math.max(1, Math.round(s / 60))}m` : `${Math.round(s / 3600)}h`)

/** reset as epoch seconds / ms / ISO text -> local 'HH:MM', else ''. */
export const resetText = (r: unknown): string => {
  const ms = typeof r === 'number' ? (r > 1e11 ? r : r * 1000) : typeof r === 'string' ? Date.parse(r) : NaN
  if (!Number.isFinite(ms)) return ''
  const d = new Date(ms)
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

/** The five-hour reset from rateLimits ({kind, resetsAt}) else usage.json buckets ({kind, reset}); '' when unknown. */
export const fiveReset = (limits: unknown, usageRaw: string): string => {
  const L = Array.isArray(limits) ? limits : []
  const a = resetText(L.find((x: any) => x?.kind === 'five_hour')?.resetsAt)
  if (a) return a
  try { return resetText(JSON.parse(usageRaw)?.buckets?.find((b: any) => b?.kind === 'five_hour')?.reset) } catch { return '' }
}

/** A cache file {at, ...}: the object when fresh (<= 10 min), else null; age in seconds (null when unreadable). */
export const readCache = (raw: string, nowMs: number): { data: any | null; age: number | null } => {
  try {
    const d = JSON.parse(raw)
    if (!num(d?.at)) return { data: null, age: null }
    const age = Math.max(0, Math.round(nowMs / 1000 - d.at))
    return { data: age > STALE_S ? null : d, age }
  } catch { return { data: null, age: null } }
}

export type InspectorIn = StatusIn & { fiveResetAt?: string; ownerQ?: number | null; prsWaiting?: number | null; cacheAge?: number | null }

export const inspectorParts = ({ model, effort, mine, five, week, fiveResetAt, ownerQ, prsWaiting, cacheAge }: InspectorIn): string[] => {
  const head = model ? `${effort ? `${modelName(model)} ${effort}` : modelName(model)} · ` : ''
  const stale = cacheAge == null ? '?' : `? (${ageText(cacheAge)})`
  const q = num(ownerQ) ? (ownerQ > 0 ? RED(`שאלות ${ownerQ}`) : `שאלות ${ownerQ}`) : `שאלות ${stale}`
  const p = num(prsWaiting) ? `ממתינים ל-OK ${prsWaiting}` : `ממתינים ל-OK ${stale}`
  return [`${head}אני ${pct(mine) || 'n/a'}${pct(mine) ? ' מהשבוע' : ''} · שבוע ${pct(week) || 'n/a'}`,
    `5h ${pct(five) || 'n/a'}${fiveResetAt ? ` ↻${fiveResetAt}` : ''}`, q, p]
}
export const inspectorText = (i: InspectorIn): string => inspectorParts(i).join(' · ')

/** The role of a session from control_sessions.json ({role: {session}}); '' when unknown. */
export const roleOf = (raw: string, id: string): string => {
  try { return Object.entries(JSON.parse(raw) ?? {}).find(([, v]: any) => v?.session === id)?.[0] ?? '' } catch { return '' }
}
