// sw-factory board (#1119): read-only 'Calm rows'. render(board, now) is pure; the herdr hook below only reads board.json (local file) every 60 s.
// null / missing / older than STALE_S = 'unknown' (never red or green). No network, no buttons, nothing writes or answers.
export const STALE_S = 600
const unk = '? unknown'
const ago = s => s < 90 ? `${s}s` : s < 5400 ? `${Math.round(s / 60)}m` : `${Math.round(s / 3600)}h`

export function render(board, now = Date.now() / 1000) {
  const rows = []
  const b = board && typeof board === 'object' && typeof board.at === 'number' && now - board.at <= STALE_S ? board : null
  const row = (label, text, tone = 'plain') => rows.push({ label, text, tone })
  if (!b) { row('board', unk, 'unknown'); return rows }
  const m = b.merged
  row('moving', b.moving == null ? unk : b.moving === 'red'
    ? `STUCK: last merge ${m && m.last_age_s != null ? ago(m.last_age_s) + ' ago' : 'none seen'}, ${(b.prs || []).length} PR waiting` : `ok, last merge ${m && m.last_age_s != null ? ago(m.last_age_s) + ' ago' : 'none seen'}`,
    b.moving == null ? 'unknown' : b.moving === 'red' ? 'red' : 'green')
  row('lanes', b.lanes == null ? unk : b.lanes.issues.length ? b.lanes.issues.map(n => '#' + n).join(' ') : 'idle', b.lanes == null ? 'unknown' : 'plain')
  if (b.prs == null) row('PRs', unk, 'unknown')
  else if (!b.prs.length) row('PRs', 'none open')
  else for (const p of b.prs) row('PR', `#${p.n} ${p.why}`)
  row('queue', b.queue == null ? unk : `${b.queue.ready} ready`, b.queue == null ? 'unknown' : 'plain')
  row('owner', b.owner_q == null ? unk : b.owner_q ? `${b.owner_q} waiting` : 'nothing waiting', b.owner_q == null ? 'unknown' : 'plain')
  row('main CI', b.main_ci == null ? unk : b.main_ci, b.main_ci === 'pass' ? 'green' : b.main_ci === 'fail' ? 'red' : 'unknown')
  row('GitHub', b.gh_pct == null ? unk : `${b.gh_pct}% left`, b.gh_pct == null ? 'unknown' : 'plain')
  const u = b.usage   // never red: no projection (#1116), only the two measured numbers
  row('usage', u == null ? unk : `5h ${u.five_h ?? '?'}% · week ${u.week ?? '?'}%`, u == null ? 'unknown' : 'plain')
  row('today', m == null ? unk : `${m.last24} merges in 24h, ${m.prev24} the 24h before`, m == null ? 'unknown' : 'plain')
  return rows
}

export const text = (board, now) => render(board, now).map(r => `${r.label.padEnd(8)} ${r.text}`).join('\n')

// herdr hook (same register shape as the other repo mods). BOARD is the file board.py writes; edit it only here.
const BOARD = process.env.SW_FACTORY_BOARD || 'board.json'
export const register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'board', description: 'Open the sw-factory board (read-only)' })
    const refresh = async () => {
      let d = null
      try { d = JSON.parse(await $.fs.read(BOARD)) } catch {}
      $.ui.status(text(d, await $.clock.now() / 1000))
    }
    void refresh()
    $.clock.every(60000, () => { void refresh() })
    return next(e)
  })
}
