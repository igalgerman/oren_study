// Pure formatting for the model-usage status line (#850): the "model-usage" mod (folder tools/mods/oren-model) = the model + usage status line
// (model · context window · this session's share of the week · 5h · week), all English (#948).
export type StatusIn = { model?: string; effort?: string; mine?: number | null; mineWhy?: string; ctx?: number | null; ctxTokens?: number | null; ctxLimit?: number | null; five?: number | null; week?: number | null }

/** claude-<family>-<major>-<minor> -> 'Family major.minor'; anything else as is. */
export const modelName = (id: string): string => {
  const m = /^claude-([a-z]+)-(\d+)-(\d+)$/.exec(id)
  return m ? `${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}.${m[3]}` : id
}

const num = (n: unknown): n is number => typeof n === 'number' && Number.isFinite(n)

/** 41 -> '41%', 0.74 -> '0.7%'; a missing value is ''. */
export const pct = (n: number | null | undefined): string =>
  !num(n) ? '' : `${n < 1 ? Math.round(n * 10) / 10 : Math.round(n)}%`

/** 'this session 3% of week', or 'this session n/a (reason)' (the reason says why the share is unknown). */
export const mineText = (mine: number | null | undefined, why?: string): string =>
  pct(mine) ? `this session ${pct(mine)} of week` : `this session n/a${why ? ` (${why})` : ''}`

/** 'ctx 42%', or 'ctx n/a' when the context-window use is unknown. A control session (#1213) shows its tokens against the refresh limit: 'ctx 120k/150k'. */
export const ctxText = (ctx: number | null | undefined, tokens?: number | null, limit?: number | null): string =>
  num(tokens) && num(limit) && limit > 0 ? `ctx ${Math.round(tokens / 1000)}k/${Math.round(limit / 1000)}k` : `ctx ${pct(ctx) || 'n/a'}`

/** From .runs/handoff.json (written by the watchdog, #1213): {role: tokens} and the limit for a role; nulls when missing or unreadable. */
export const ctxVsLimit = (raw: string, role: string): { tokens: number | null; limit: number | null } => {
  try {
    const d = JSON.parse(raw), t = d?._ctx?.[role]
    return { tokens: num(t) ? t : null, limit: num(d?._ctx_limit) ? d._ctx_limit : null }
  } catch { return { tokens: null, limit: null } }
}

export const statusText = ({ model, effort, mine, mineWhy, ctx, ctxTokens, ctxLimit, five, week }: StatusIn): string => {
  const head = model ? [effort ? `${modelName(model)} ${effort}` : modelName(model)] : []
  return [...head, ctxText(ctx, ctxTokens, ctxLimit), mineText(mine, mineWhy), `5h ${pct(five) || 'n/a'}`, `week ${pct(week) || 'n/a'}`].join(' \u00b7 ')
}

/** Why the session share is unknown: 'no usage_by_entity data' | 'stale' | 'no data for this session'; '' when it is known. */
export const shareWhy = (raw: string, id: string, nowMs: number): string => {
  try {
    const d = JSON.parse(raw)
    if (!num(d?.at)) return 'no usage_by_entity data'
    if (nowMs / 1000 - d.at > 3 * 3600) return 'stale'
    return num(d.sessions?.[id]?.week_pct) ? '' : 'no data for this session'
  } catch { return 'no usage_by_entity data' }
}

/** Context-window use in percent from session.usage() `context: { tokens?, window, percent? }` (else from the hook event); null when unknown. */
export const ctxPercent = (usage: unknown, ev?: unknown): number | null => {
  const from = (u: any): number | null => {
    const c = u?.context
    if (!c || typeof c !== 'object') return null
    if (num(c.percent)) return c.percent
    return num(c.tokens) && num(c.window) && c.window > 0 ? (100 * c.tokens) / c.window : null
  }
  return from(usage) ?? from(ev)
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

// ---- inspector line (#948): model+ctx+week · 5h (+reset) · open owner questions · PRs waiting for the owner's OK ----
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

export const inspectorParts = ({ model, effort, mine, mineWhy, ctx, ctxTokens, ctxLimit, five, week, fiveResetAt, ownerQ, prsWaiting, cacheAge }: InspectorIn): string[] => {
  const head = model ? `${effort ? `${modelName(model)} ${effort}` : modelName(model)} \u00b7 ` : ''
  const stale = cacheAge == null ? '?' : `? (${ageText(cacheAge)})`
  const q = num(ownerQ) ? (ownerQ > 0 ? RED(`owner Qs ${ownerQ}`) : `owner Qs ${ownerQ}`) : `owner Qs ${stale}`
  const p = num(prsWaiting) ? `PRs wait OK ${prsWaiting}` : `PRs wait OK ${stale}`
  return [`${head}${ctxText(ctx, ctxTokens, ctxLimit)} \u00b7 ${mineText(mine, mineWhy)} \u00b7 week ${pct(week) || 'n/a'}`,
    `5h ${pct(five) || 'n/a'}${fiveResetAt ? ` \u21bb${fiveResetAt}` : ''}`, q, p]
}
export const inspectorText = (i: InspectorIn): string => inspectorParts(i).join(' · ')

/** The role of a session from control_sessions.json ({role: {session}}); '' when unknown. */
export const roleOf = (raw: string, id: string): string => {
  try { return Object.entries(JSON.parse(raw) ?? {}).find(([, v]: any) => v?.session === id)?.[0] ?? '' } catch { return '' }
}
