import type { Register } from 'claude-code'
import { accountUsage, ctxPercent, ctxVsLimit, fiveReset, inspectorText, readCache, roleOf, sessionShare, shareWhy, statusText } from './format'

const RUNS = 'C:/work/Oren_study/a/tools/runner/.runs'

export const register: Register = on => {
  let model: string | undefined
  let effort: string | undefined
  let evCtx: unknown
  let refreshFn: (() => Promise<void>) | undefined

  on('turn.step', async function* ($, e: any, next) {
    if (e?.agentId === undefined) {
      if (typeof e?.model === 'string') model = e.model
      effort = typeof e?.effort === 'string' ? e.effort : undefined
      evCtx = e
      if (refreshFn) void refreshFn()
    }
    return yield* next(e)
  })

  on('session.start', async ($, e, next) => {
    const readText = async (p: string) => { try { return (await $.fs.read(p)) as string } catch { return '' } }
    refreshFn = async () => {
      try {
        const now = await $.clock.now()
        const id = String(await $.session.id())
        const usageRaw = await readText(`${RUNS}/usage.json`)
        const shareRaw = await readText(`${RUNS}/usage_by_entity.json`)
        const mine = sessionShare(shareRaw, id, now)
        const mineWhy = shareWhy(shareRaw, id, now)
        let usage: any = {}
        try { usage = await $.session.usage() } catch {}
        const limits = usage?.rateLimits ?? []
        const ctx = ctxPercent(usage, evCtx)
        const { five, week } = accountUsage(limits, usageRaw)
        const role = roleOf(await readText(`${RUNS}/control_sessions.json`), id)
        const { tokens: ctxTokens, limit: ctxLimit } = role ? ctxVsLimit(await readText(`${RUNS}/handoff.json`), role) : { tokens: null, limit: null }   // #1213
        if (role === 'inspector') {
          const c = readCache(await readText(`${RUNS}/inspector_mod.json`), now)
          $.ui.status(inspectorText({ model, effort, mine, mineWhy, ctx, ctxTokens, ctxLimit, five, week, fiveResetAt: fiveReset(limits, usageRaw),
            ownerQ: c.data?.owner_q, prsWaiting: c.data?.prs_waiting, cacheAge: c.age }))
        } else $.ui.status(statusText({ model, effort, mine, mineWhy, ctx, ctxTokens, ctxLimit, five, week }))
      } catch {}
    }
    void refreshFn()
    $.clock.every(60000, () => { void refreshFn?.() })
    return next(e)
  })
}
