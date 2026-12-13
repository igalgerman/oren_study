// factory board (#1119, #1233, #3404): read-only. layout(board, now, ui) is PURE: it returns the seven blocks of the panel as data (text + a tone + a hover text);
// main.js (the herdr-app view) only maps tones to theme tokens and draws them. Reads board.json (local file, written by board.py): the six tiles and the work parts are its ONE snapshot (#3397).
// Screen (top to bottom): header, six tiles, the 24 h strip, Needs you, Working now, All open tasks (one bar), Health; below them the owner's topic rows and the API credit.
// Every block carries a `hover` (the why and the age of its number). null / missing / older than STALE_S = unknown: said in WORDS, tone 'unknown', never green or red; a stale board shows no old numbers.
// Links (#1233): a row carries `url` only when it is an https address; main.js draws it as a Link. Nothing here raises a toast, a sound or a window.
// Tones: need (amber) | run (blue) | done (green) | stuck (red) | quiet (grey pill) | unknown | plain | mute | dim.
export const STALE_S = 600

// #3470: herdr's text drawing does no bidi reordering, so the view orders Hebrew for display itself (right-to-left paragraph).
// Words with Hebrew letters are 'H', words with Latin letters or digits only are 'L' (kept as they are), a neutral word (/ , -> ...) between two L words is L, else H.
// The runs are laid out in reverse order; an H run is mirrored as a whole (word order + letters, brackets left as they are: herdr mirrors them, #3474; a vowel mark stays with its letter).
const flipH = (t) => { const cl = []; for (const c of t) { const u = c.charCodeAt(0); if (u >= 0x591 && u <= 0x5C7 && cl.length) cl[cl.length - 1] += c; else cl.push(c) }   // #3591: a code compare, not a regex per letter
  return cl.reverse().join('') }   // #3474: brackets are NOT swapped: herdr already mirrors them in right-to-left text
// A word with Hebrew letters is split into Hebrew pieces and number / Latin pieces (כ-$19 -> 'כ-' + '$19'), so the number keeps its reading order (#3470 review).
const LATIN_PIECE = /[$#]?[0-9A-Za-z]+(?:[.,:\/%-][0-9A-Za-z]+)*%?/g
// #3561: the view draws every text through visual() on each render; a long free text (a writer's why_no_more, a hover) must not use up the render time.
// So visual() cuts its input at MAX_VISUAL characters (an ellipsis marks the cut) and is linear in its length.
// #3591: the host stops a render script that runs too long ('interrupted'); the strip alone draws ~100 hover texts per render, each split into words and tested with several regexes.
// So the work is remembered: the finished display text per text (TEXTS) and the word classification per word (WORDS: a word like 'גיל' is classified once, not on every render).
// Both caches are cleared whole when they reach CACHE_MAX entries (a day's texts are far fewer; #3588 first cached the finished text, #3591 added the word cache and a code compare in flipH). isCached() lets the view skip a NEW text once its render budget is spent.
const MAX_VISUAL = 400, CACHE_MAX = 2000
const TEXTS = new Map(), WORDS = new Map()
const HEB = /[\u0590-\u05FF]/, SPACES = /\s+/, NUM_COMMA = /^(.*[A-Za-z0-9%])([,.:;!?]+)$/, LATIN_ANY = /[A-Za-z0-9]/
const clip = (text) => { const t = String(text == null ? '' : text); return t.length > MAX_VISUAL ? t.slice(0, MAX_VISUAL - 1) + '…' : t }
export const visualStats = { computed: 0, get size() { return TEXTS.size }, clear() { TEXTS.clear(); WORDS.clear(); TIPS.clear() } }   // read by the tests (#3588); clear() = the caches were lost
export const isCached = (text) => TEXTS.has(clip(text))
// #3954: a hover is wrapped to short lines (herdr wraps a long Hebrew line in the wrong order); the finished hover is cached, so a repeat render does no work
const TIPS = new Map()
export const isTipCached = (text) => TIPS.has(text)
export function tipText(text, max = 48) {
  let out = TIPS.get(text)
  if (out === undefined) { if (TIPS.size >= 2000) TIPS.clear(); out = wrapHe(nobr(text), max).map(visual).join('\n'); TIPS.set(text, out) }
  return out
}
// the items of one word: { t, k: 'H' | 'L' | 'N', glue: no space before it }; they depend only on the word and on whether the line has Hebrew
function wordItems(w, hebrew) {
  const key = (hebrew ? '1' : '0') + w
  let r = WORDS.get(key)
  if (r) return r
  r = []
  if (!HEB.test(w)) {
    const m = hebrew && NUM_COMMA.exec(w)   // #3404: a comma after a number belongs on its left in right-to-left text
    if (m) r.push({ t: m[1], k: 'L', glue: false }, { t: m[2], k: 'H', glue: true })
    else r.push({ t: w, k: LATIN_ANY.test(w) ? 'L' : 'N', glue: false })
  } else {
    let at = 0, first = true
    const put = (t, k) => { if (t) { r.push({ t, k, glue: !first }); first = false } }
    for (const m of w.matchAll(LATIN_PIECE)) { put(w.slice(at, m.index), 'H'); put(m[0], 'L'); at = m.index + m[0].length }
    put(w.slice(at), 'H')
  }
  if (WORDS.size >= CACHE_MAX) WORDS.clear()
  WORDS.set(key, r)
  return r
}
export function visual(text) {
  const t = clip(text)
  let out = TEXTS.get(t)
  if (out !== undefined) return out
  visualStats.computed++
  const hebrew = HEB.test(t)   // a line with no Hebrew at all (an English fold line) keeps its punctuation where it is
  const items = []
  for (const w of t.split(SPACES)) if (w) for (const x of wordItems(w, hebrew)) items.push({ t: x.t, k: x.k, glue: x.glue })   // copies: the resolve pass below changes k
  // #3561: the kind of the next non-N item, from one pass from the right (was a slice per item: quadratic); the resolve pass stays left to right, so items[i - 1].k is already resolved
  const next = new Array(items.length); let k
  for (let i = items.length - 1; i >= 0; i--) { next[i] = k; if (items[i].k !== 'N') k = items[i].k }
  items.forEach((it, i) => { if (it.k === 'N') { const a = items[i - 1] && items[i - 1].k; it.k = a === 'L' && next[i] === 'L' ? 'L' : 'H' } })
  const runs = []
  for (const it of items) { const r = runs[runs.length - 1]; if (r && r.k === it.k) r.t += (it.glue ? '' : ' ') + it.t; else runs.push({ k: it.k, t: it.t, glue: it.glue }) }
  out = ''
  for (let i = runs.length - 1; i >= 0; i--) { const r = runs[i]; out += (out && !runs[i + 1].glue ? ' ' : '') + (r.k === 'H' ? flipH(r.t) : r.t) }
  if (TEXTS.size >= CACHE_MAX) TEXTS.clear()
  TEXTS.set(t, out)
  return out
}


const seg = (text, tone = 'plain') => ({ text, tone })
const unk = text => seg(text, 'unknown')
const isN = x => typeof x === 'number' && Number.isFinite(x)
const plh = (n, one, many) => n === 1 ? one : `${n} ${many}`
const link = u => typeof u === 'string' && u.startsWith('https://') ? u : null
const cut = (s, n) => { s = String(s || '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1) + '…' : s }
const pill = (text, tone, hover = '') => ({ text, tone, hover })
// #3591: a long title is cut at a word, not in the middle of one ('would pus…')
const cutWord = (s, n) => { s = String(s || '').replace(/\s+/g, ' ').trim(); if (s.length <= n) return s; const h = s.slice(0, n - 1), i = h.lastIndexOf(' '); return (i > n / 2 ? h.slice(0, i) : h) + '…' }
const nameOf = (n, title, max = 40) => `${cutWord(title, max) || 'שם לא שמור'} (#${n})`
const issueUrl = (b, n) => link(b && typeof b.repo_url === 'string' && b.repo_url ? `${b.repo_url}/issues/${n}` : '')
const day = d => `${+d.slice(8, 10)}.${+d.slice(5, 7)}`

// the two folds that stay below the seven blocks: the owner's topic rows (#1362) and the API credit (#1464)
const FOLDS = [['topics', 'נושאים'], ['credit', 'קרדיט API']]
const DEFAULT_OPEN = { topics: true }
const LANE_HE = { on: 'פועל', off: 'כבוי', 'not built': 'לא נבנה', 'credit used up': 'הקרדיט נגמר', 'key problem': 'בעיית מפתח' }, PACE_HE = { behind: 'בפיגור', ahead: 'מקדים', 'on pace': 'בקצב' }
const LANE_WHY_HE = { 'not built': 'נתיב הבדיקות (#1460) עוד לא ברץ', off: 'כבוי בהגדרות, או שהטעינה האוטומטית לא אושרה ככבויה', 'key problem': 'קובץ המפתח חסר, פג, בוטל או לא תקין', 'credit used up': 'הבדיקות רצות על התוכנית עד המענק הבא' }
const REVIEW_HE = { ok: 'תקינה', unread: 'לא נקראה' }
const laneHe = x => LANE_HE[x] || x, paceHe = x => PACE_HE[x] || x
// herdr-app draws a bracket on the wrong side in right-to-left text (#3954): a Hebrew line is drawn without brackets, a middle dot in their place
export const nobr = s => { const t = String(s == null ? '' : s); return /[\u0590-\u05FF]/.test(t) && /[()]/.test(t) ? t.replace(/\s*\(\s*/g, ' · ').replace(/\)/g, '').replace(/^ · /, '') : t }
// #3954: the view reorders each string for right-to-left, so a line herdr wraps itself puts the first words on the SECOND line. Lines are therefore broken here, on the logical text.
export function wrapHe(text, max) {
  const out = []
  for (const w of String(text == null ? '' : text).split(/\s+/).filter(Boolean)) {
    const last = out[out.length - 1]
    if (last !== undefined && last.length + 1 + w.length <= max) out[out.length - 1] = `${last} ${w}`; else out.push(w)
  }
  return out.length ? out : ['']
}
const paceLines = p => Math.round(p.left) <= 0
  ? [{ kind: 'line', text: `קרדיט API: לפי היומן שלנו הקרדיט נוצל, מתחדש ב-${day(p.ends)}. היתרה האמיתית בקונסולה.`, tone: 'need' }]   // #3954: no "0.0 days left", no "need $0 a day"
  : [{ kind: 'line', text: `קרדיט API: נשארו $${Math.round(p.left)}. הוצאו $${p.per_day.toFixed(2)} ב-24 שעות, צריך $${p.need_per_day.toFixed(2)} ליום: ${paceHe(p.status)}`, tone: p.status === 'behind' ? 'need' : 'plain' },
  { kind: 'line', text: isN(p.runs_out_days) ? `בקצב הזה הקרדיט נגמר בעוד כ-${p.runs_out_days.toFixed(1)} ימים, לפני ${day(p.ends)}, הערכה` : `בקצב הזה יישארו כ-$${Math.round(p.unused)} לא מנוצלים בסיום ב-${day(p.ends)}, הערכה`, tone: 'plain' },
  ...(p.console_note ? [{ kind: 'line', text: `לפי המספרים מהקונסולה מ-${day(p.console_note)}, פחות יומן ההוצאות שלנו מאז`, tone: 'mute' }] : [])]

// ---- ages: every block says how old its number is (#3398, #3404)
const TARGET_S = { lanes: 60, usage: 60, github: 180, ci: 180 }
export const ageHe = s => s < 90 ? `לפני ${Math.max(0, Math.round(s))} שניות` : s < 5400 ? `לפני ${Math.round(s / 60)} דקות` : `לפני ${Math.round(s / 3600)} שעות`
const ageOf = (now, at) => isN(at) ? `גיל הנתון: ${ageHe(Math.max(0, now - at))}` : 'גיל הנתון לא ידוע'
const hov = (now, at, ...parts) => [...parts.filter(Boolean).map(s => String(s).replace(/[.\s]+$/, '')), ageOf(now, at)].join('. ') + '.'
function freshness(b, now) {   // -> 'טרי' | 'הנתון הישן ביותר: לפני N'
  const at = b.input_at && typeof b.input_at === 'object' ? b.input_at : {}
  const age = Object.keys(TARGET_S).map(k => [k, isN(at[k]) ? Math.max(0, now - at[k]) : null]).filter(x => x[1] != null)
  if (!age.length) return 'גיל הנתונים לא ידוע'
  return age.some(([k, a]) => a > TARGET_S[k]) ? `הנתון הישן ביותר: ${ageHe(Math.max(...age.map(x => x[1])))}` : 'טרי'
}

// ---- icons: the NAMES of the console home (tools/console/console_page.html symbols) are used below; main.js draws each name

// 1. the six tiles, from the ONE snapshot (board.py `tiles`: value + why + source time). Hover = the why + the age of the number.
const TILE_DEF = [['needs_you', 'needs', 'דורש אותך', 'bell'], ['workers', 'workers', 'עובדים', 'work'], ['can_start', 'start', 'אפשר להתחיל', 'play'],
  ['done_today', 'done', 'הסתיימו היום', 'check'], ['health', 'health', 'בריאות', 'heart'], ['week', 'week', 'שבוע', 'meter']]
// #3602 (owner 12 Dec): a tile never says 'no data' while it ever had a value. A tile whose source is old shows its LAST value in the grey 'mute' tone with its age
// (`stale`: the value is kept, or `last` on an unknown tile); 'אין נתון' only when there never was a value. The label sits on its own row and must fit the tile (labelFits).
export const TILE_W = 96, TILE_PAD = 8, LABEL_SIZE = 11.5
export const labelFits = (label, size = LABEL_SIZE, width = TILE_W - 2 * TILE_PAD) => [...String(label)].length * size * 0.55 <= width   // 0.55 em per Hebrew letter (sans fonts average 0.5): a cautious estimate; three tiles + gaps = 304 px in the 320 px dock
function tilesOf(b, now) {
  const by = new Map((Array.isArray(b.tiles) ? b.tiles : []).map(x => [x.key, x]))
  const cn = b.counts || {}
  return TILE_DEF.map(([src, key, label, icon]) => {
    const t = by.get(src)
    const last = t && t.unknown && t.last && t.last.value != null && isN(t.last.at) ? t.last : null
    const known = t && !t.unknown && t.value != null
    const old = known ? t.stale === true || (isN(t.at) && now - t.at > 900) : !!last      // a stale value, or the last value of an unknown tile
    const s = known ? t : last ? { ...t, ...last, unknown: false } : null
    const o = { key, label, icon, value: 'אין נתון', tone: 'unknown', sub: '', hover: hov(now, t && t.at, t ? t.why : `${label}: אין נתון בתמונת המצב`), opens: ['needs', 'workers', 'start', 'health'].includes(key) ? key : null }   // a click opens a list only where there is a list; done and week have just their hover
    if (!s) return { ...o, icon: 'q', sub: t && t.at_local ? `מאז ${t.at_local}` : '' }   // #3591: say since when the number is unknown (the why is in the hover)
    const v = s.value
    let r
    if (key === 'needs') r = { ...o, value: String(v), tone: v > 0 ? 'need' : 'plain', sub: v > 0 ? 'ממתינות' : 'שום דבר' }
    else if (key === 'workers') r = { ...o, value: !old && isN(cn.working) && isN(cn.allowed) ? `${cn.working}/${cn.allowed}` : String(v).replace(/^(\d+) מתוך (\d+)$/, '$1/$2'), tone: 'run', sub: (!old && b.redesign && b.redesign.workers && b.redesign.workers.short) || 'רצים' }
    else if (key === 'start') r = { ...o, value: String(v), tone: v > 0 ? 'done' : 'plain', sub: 'מוכנות' }
    else if (key === 'done') r = { ...o, value: String(v), tone: 'done', sub: 'מוזגו' }
    else if (key === 'health') r = typeof v === 'number' ? { ...o, icon: 'warn', value: String(v), tone: 'stuck', sub: v === 1 ? 'בעיה אחת' : `${v} בעיות` } : { ...o, value: 'תקין', tone: 'done', sub: 'הכול עובד' }
    else r = { ...o, value: `${v}%`, tone: 'plain', sub: 'מהתקציב' }   // the week is never red (#1116)
    if (!old) return r
    const age = ageHe(Math.max(0, now - s.at))
    return { ...r, tone: 'mute', sub: age, hover: hov(now, s.at, s.why, `הנתון ישן: זה הערך האחרון שנקרא, ${age}`) }
  })
}

// 2. the strip "workers, last 24 h": one cell per 15 min (journal samples). busy = workers ran; zero = no worker while work could start; none = no data; idle = nothing to do
const NO_DATA_HE = { poller: 'אין נתונים: קריאת GitHub לא התעדכנה' }
function stripOf(b, now) {
  const H = Array.isArray(b.history) ? b.history : null
  const title = 'עובדים ב-24 השעות האחרונות'
  const con = (Array.isArray(b.topics) ? b.topics : []).find(x => x && x.id === 'console')
  const url = con ? link(con.url) : null
  if (!H || !H.length) return { title, points: [], runs: [], url, note: unk('אין נתוני היסטוריה'), hover: hov(now, null, 'אין נתוני היסטוריה, הציר מתמלא מדגימות היומן') }
  // #3591: the host stops a render after ~100 ms and the strip was a third of all the drawing (96 cells, each with a hover): neighbouring quarters of the same state are ONE run (one block, one hover: 'from–to: what')
  const points = [], runs = []
  for (const p of H) {
    const none = !isN(p.running)   // #3954: one unknown count in one 5-minute sample no longer greys the whole quarter
    const kind = none ? 'none' : p.running > 0 ? 'busy' : isN(p.can_start) && p.can_start > 0 && isN(p.allowed) && p.allowed > 0 ? 'zero' : 'idle'
    const what = { none: NO_DATA_HE[p.why] || 'אין נתונים: המחשב ישן או כבוי, או שהדוגם לא רץ', busy: plh(p.running, 'עובד אחד', 'עובדים'), zero: `אף עובד, ו-${p.can_start} משימות מוכנות`, idle: 'אין עובדים ואין מה להתחיל' }[kind]
    points.push({ kind })
    const r = runs[runs.length - 1]
    if (r && r.what === what) { r.n++; r.to = p.at_local; r.at = p.at } else runs.push({ kind, what, n: 1, from: p.at_local, to: p.at_local, at: p.at })
  }
  for (const r of runs) { r.hover = hov(now, r.at, `${r.from === r.to ? r.from : `${r.from}–${r.to}`}: ${r.what}`); delete r.what; delete r.from; delete r.to; delete r.at }
  const n = k => points.filter(p => p.kind === k).length
  // #3591: the owner could not read the strip: a legend says what each colour is and which way time runs (right to left, like the text)
  const legend = [{ text: 'עבדו', tone: 'run' }, { text: 'אין נתונים', tone: 'mute' }, { text: 'לא עבדו, אף שהיו משימות מוכנות', tone: 'stuck' }, { text: 'מימין לשמאל: מלפני 24 שעות עד עכשיו', tone: 'mute' }]
  return { title, points, runs, url, legend, hover: hov(now, H[H.length - 1].at, `עובדים ב-${n('busy')} מתוך ${points.length} קטעים של רבע שעה, ${n('none')} בלי נתונים, ${n('zero')} בלי עובדים כשיש עבודה מוכנה`, url ? 'לחיצה פותחת את ציר הזמן' : '') }
}

// 3. Needs you: one row per open question: icon, one-line title, a pill with the action; "one by one" opens the first
const waitText = (now, at) => isN(at) ? `מחכה ${ageHe(Math.max(0, now - at)).replace('לפני ', '')}` : 'לא ידוע כמה זמן מחכה'
const hexy = l => /[0-9a-f]{12,}/i.test(l)   // a line holding a long hash is never shown
const clean = l => String(l).replace(/https?:\/\/\S+/g, '').trim()
function rowTitle(x) {   // the one line of a question (the row and the dialog title)
  const w = String(x.window || ''), nn = (w.match(/#?(\d+)$/) || [])[1]
  const first = String(x.text || '').split(/\n/).find(l => l.trim() && !hexy(l)) || ''
  return x.merge ? `אישור מיזוג ל-${nn ? nameOf(nn, x.title) : cut(x.title, 40) || 'משימה'}` : cut(clean(first), 60) || (nn ? `שאלה על #${nn}` : 'שאלה מחכה')
}
const refOf = (q, i) => typeof q.key === 'string' && q.key ? q.key : i   // the dialog follows the card (its key); a card with no key is followed by its place
function needsOf(b, now) {
  const q = b.owner_q, qs = Array.isArray(b.owner_qs) ? b.owner_qs : null
  const at = b.input_at && b.input_at.github
  if (!isN(q)) return { title: 'דורש אותך', rows: [], oneByOne: null, note: seg('אין נתוני שאלות', 'unknown'), hover: hov(now, null, 'אין נתון על שאלות פתוחות') }
  const rows = (qs || []).slice(0, 5).map((x, i) => {
    if (x.todo) {   // #3726: an open to-do step: its title, "old" when it waits over 7 days
      const h = hov(now, at, 'צעד שרק אתה יכול לעשות', waitText(now, x.since), x.old ? 'ממתין יותר משבוע' : '')
      return { icon: 'work', text: cut(String(x.text || ''), 60) + (x.old ? ' (ישן)' : ''), pill: pill('עשה', 'need', h), url: null, hover: h }   // #3726: a step opens no question dialog
    }
    const merge = !!x.merge
    const text = rowTitle(x)
    const why = merge ? 'ה-PR מוכן וממתין לאישור המיזוג שלך' : 'החלטה שרק אתה יכול לקבל'
    const h = hov(now, at, merge ? 'אישור מיזוג' : 'שאלה', waitText(now, x.since), why)
    return { icon: merge ? 'play' : 'bell', text, pill: pill(merge ? 'אשר' : 'ענה', 'need', h), url: link(x.url), hover: h, dialog: refOf(x, i) }   // #3409: a click opens the card dialog at this question
  })
  const first = qs ? (qs.map(x => link(x.url)).find(Boolean) || null) : null   // the first row that has a link (a step has none)
  return { title: `דורש אותך (${q})`, rows, more: qs && q > rows.length ? `ועוד ${q - rows.length}` : '', oneByOne: q > 0 && first ? { text: 'אחד אחד', url: first } : null, note: null,
    hover: hov(now, at, q === 0 ? 'שום דבר לא מחכה לך' : `${plh(q, 'שאלה אחת', 'שאלות')} מחכות להחלטה שלך`) }
}

// 4. Working now (N of M): rows with a state pill, then one sentence why not more
const RUN_WORD = { running: ['בונה', 'run'], review: ['בבדיקה', 'run'], ci: ['מחכה לבדיקות', 'quiet'], merging: ['ממזג', 'done'], owner: ['מחכה לאישור שלך', 'need'], draft: ['טיוטה', 'quiet'],
  blocked: ['חסומה', 'stuck'], conflict: ['התנגשות', 'stuck'], 'ci-red': ['הבדיקות נכשלו', 'stuck'] }
function workingOf(b, now) {
  const cn = b.counts || {}, done = new Set(Array.isArray(b.done) ? b.done : [])
  const at = b.input_at && b.input_at.lanes
  const known = isN(cn.working) && isN(cn.allowed)
  const gone = Array.isArray(b.running) ? b.running.filter(r => done.has(r.n)).length : 0   // finished work leaves the rows, so it leaves the count too
  const title = known ? `עובדים עכשיו (${Math.max(0, cn.working - gone)} מתוך ${cn.allowed})` : 'עובדים עכשיו'
  if (!Array.isArray(b.running)) return { title, rows: [], why: seg('אין נתוני עבודה רצה', 'unknown'), hover: hov(now, at, 'אין נתון על המשימות שרצות') }
  const rows = b.running.filter(r => !done.has(r.n)).map(r => {
    const [w, tone] = RUN_WORD[r.state] || RUN_WORD.running
    const mins = isN(r.since) ? Math.max(0, Math.round((now - r.since) / 60)) : null
    const h = hov(now, at, nameOf(r.n, r.title, 60), `${w}${mins != null ? ` כבר ${plh(mins, 'דקה', 'דקות')}` : ''}`, r.pr ? 'ה-PR שלה כבר פתוח' : 'עוד אין לה PR')
    return { icon: tone === 'run' ? 'work' : 'play', text: nameOf(r.n, r.title), pill: pill(`${w}${mins != null && r.state === 'running' ? ` ${mins} דק'` : ''}`, tone, h), url: link(r.pr && r.pr.url) || link(r.url) || issueUrl(b, r.n), hover: h }
  })
  const why = typeof b.why_no_more === 'string' && b.why_no_more ? seg(b.why_no_more, 'mute') : null
  return { title, rows, why, hover: hov(now, at, title, b.why_no_more) }
}

// 5. All open tasks: ONE bar in five parts (the one work breakdown of the snapshot) and a legend of the counts
const PART_DEF = [['working', 'בעבודה', 'run'], ['can_start', 'אפשר להתחיל', 'done'], ['waits_for_you', 'משימות שמחכות לך', 'need'], ['blocked', 'חסומות', 'stuck'], ['parked', 'לא בתור כרגע', 'quiet']]
function barOf(b, now) {
  const at = b.input_at && b.input_at.github, W = b.work && b.work.parts ? b.work : null
  if (!W) return { title: 'כל המשימות הפתוחות', parts: [], legend: [unk('אין נתוני משימות')], hover: hov(now, at, 'אין ספירה שלמה של המשימות הפתוחות') }
  const parts = PART_DEF.map(([k, label, tone]) => {
    const p = W.parts[k], rs = (p.reasons || []).map(r => `${r.n} ${r.why}`).join('; ')
    return { key: k, label, n: p.n, tone, hover: hov(now, at, `${p.n} ${label}`, rs) }
  })
  // #3954: what the open line unfolds: the next ready tasks, why the blocked ones are blocked, why the others are not in the queue
  const ready = W.parts.can_start, next = (ready.items || []).slice(0, 3).map(x => ({ text: `${nameOf(x.n, x.title)}${x.p ? ` · עדיפות ${String(x.p).replace(/^P/, '')}` : ''}`, url: issueUrl(b, x.n) }))
  const reasons = k => (W.parts[k].reasons || []).map(r => `${r.why}: ${r.n}`)
  const detail = [next.length ? { title: `הבאות בתור, מתוך ${ready.n} המוכנות`, rows: next, more: ready.n > next.length ? `ועוד ${ready.n - next.length} מוכנות` : '' } : null,
    W.parts.blocked.n ? { title: `למה ${W.parts.blocked.n} חסומות`, rows: reasons('blocked').map(text => ({ text, url: null })), more: '' } : null,
    W.parts.parked.n ? { title: `למה ${W.parts.parked.n} לא בתור כרגע`, rows: reasons('parked').map(text => ({ text, url: null })), more: '' } : null].filter(Boolean)
  return { detail, title: `כל המשימות הפתוחות (${W.total})`, parts: parts.filter(p => p.n > 0), legend: parts.map(p => ({ text: `${p.label} ${p.n}`, tone: p.tone })), hover: hov(now, at, `${W.total} משימות פתוחות בחמישה חלקים`) }
}

// 5b. Budget (#3591, owner 11 Dec: "missing credits and the estimate of the end of the week, the pace"): always visible, not in a fold: the week used so far, the estimate for its end and the pace (the week tile's
// own why, one source), the reset day, then the API credit (the runner's figure: left, spent in 24 h, needed per day, the pace word, when it runs out or how much stays unused). Estimates are said as estimates.
const DAY_HE = { Sun: 'ראשון', Mon: 'שני', Tue: 'שלישי', Wed: 'רביעי', Thu: 'חמישי', Fri: 'שישי', Sat: 'שבת' }
const resetHe = t => typeof t === 'string' && t ? t.replace(/^[A-Za-z]{3}/, d => DAY_HE[d] || d) : ''
function budgetOf(b, now) {
  const wk = (Array.isArray(b.tiles) ? b.tiles : []).find(x => x && x.key === 'week'), u = b.usage && typeof b.usage === 'object' ? b.usage : {}, C = b.credit && typeof b.credit === 'object' ? b.credit : null
  const lines = []
  const reset = resetHe(u.week_reset)
  if (wk && !wk.unknown && isN(wk.value)) lines.push({ text: `השבוע נוצלו ${wk.value}% מהתקציב. ${String(wk.why || '').replace(/[.\s]+$/, '')}${reset ? `. האיפוס ${reset}` : ''}`, tone: 'plain' })
  else lines.push({ text: `השבוע: אין קריאה עדכנית${wk && isN(wk.at) ? ` מאז ${wk.at_local}` : ''}${isN(u.week) ? `, הקריאה האחרונה ${u.week}%` : ''}`, tone: 'unknown' })
  if (C && C.pace && isN(C.pace.left) && isN(C.pace.per_day) && isN(C.pace.need_per_day)) for (const l of paceLines(C.pace)) lines.push({ text: l.text, tone: l.tone })
  else if (C && isN(C.balance)) lines.push({ text: `קרדיט API: נשארו בערך $${Math.round(C.balance)}${isN(C.next_refill_days) ? `, מילוי בעוד ${plh(C.next_refill_days, 'יום', 'ימים')}` : ''}, הערכה`, tone: 'plain' })
  else lines.push({ text: 'קרדיט API: אין נתון', tone: 'unknown' })
  return { title: 'תקציב וקרדיט', lines, hover: hov(now, b.input_at && b.input_at.usage, 'השבוע והקרדיט הם אומדנים: קריאת השימוש והיומן של הקרדיט, לא יתרה מהספק') }
}

// 6. Health: the fixed list of five (the sixth, no worker while work waits, is the red mark of the strip) and one quiet line of agent alarms
const HEALTH_SHOWN = ['main_tests', 'deploy', 'this_pc', 'game_site', 'usage']
const H_WORD = { ok: ['תקין', 'done'], failing: ['נכשל', 'stuck'], unknown: ['אין נתון', 'unknown'] }
function healthOf(b, now) {
  const Hr = Array.isArray(b.health) ? b.health : null
  const at = b.input_at && b.input_at.ci
  const A = b.agent_alarms
  const alarm = !A || !Array.isArray(A.items) ? { text: 'אין נתוני התראות סוכנים', tone: 'unknown', hover: hov(now, b.at, 'אין נתון על התראות של סוכנים') }
    : { text: A.count ? `${plh(A.count, 'התראה אחת', 'התראות')} של סוכנים, לא בשבילך` : 'אין התראות של סוכנים', tone: 'mute',
      hover: hov(now, b.at, A.items.slice(0, 5).map(x => `${x.name} מאז ${x.since_local || '?'} (${x.who || 'לא ידוע'})${x.quiet ? ', שקטה' : ''}`).join('; ') || 'התראות הסוכנים הן עניין של הסוכנים') }
  if (!Hr) return { title: 'בריאות', rows: [], alarm, note: unk('אין נתוני בריאות'), hover: hov(now, at, 'אין נתוני בריאות') }
  const rows = HEALTH_SHOWN.map(k => Hr.find(r => r.key === k)).filter(Boolean).map(r => {
    const [w, tone] = H_WORD[r.state] || H_WORD.unknown
    const h = hov(now, at, r.text, r.state === 'unknown' ? '' : `מאז ${r.since_local}`)
    return { text: r.label, pill: pill(w, tone, h), tone, hover: h }
  })
  const bad = Hr.filter(r => r.state === 'failing').length
  return { title: 'בריאות', rows, alarm, hover: hov(now, at, bad ? `${plh(bad, 'בדיקה אחת נכשלת', 'בדיקות נכשלות')}` : 'אף בדיקה לא נכשלת') }
}

// 3b. The question dialog (#3409, FALLBACK: the parent-process proof of the issue's step 0 needs the owner's PC, so the panel only SHOWS the card).
// The card fields are the console's; every button opens that exact card in the console (an https `url`); nothing here answers, runs or stores anything.
const OPT_SPLIT = /\s*(?<!\d)\b(\d)[.)]\s+/   // 'ask? 1) a 2) b': the options of the card line
function splitOptions(text) {
  const parts = String(text || '').trim().split(OPT_SPLIT), nums = parts.filter((_, i) => i % 2 === 1)
  if (nums.length >= 2 && nums.every((n, i) => n === String(i + 1))) return [parts[0].trim(), parts.filter((_, i) => i >= 2 && i % 2 === 0).map(o => o.trim())]
  return [String(text || '').trim(), []]
}
const REC_MARK = /\s*[(\[]?(מומלץ|recommended)[)\]]?\s*/i   // the console's own pattern (console_mirror.question_payload)
const NO_REASON = 'אין סיבה רשומה'
function dialogOf(b, now, ref) {   // ref = a card key (follows the card over refreshes) or a place in the list (a card with no key)
  const qs = Array.isArray(b.owner_qs) ? b.owner_qs : null
  const idx = !qs ? -1 : typeof ref === 'string' ? qs.findIndex(q => q && q.key === ref && ref) : ref
  if (!qs || !Number.isInteger(idx) || idx < 0 || idx >= qs.length || qs[idx].todo) return null   // #3726: a to-do step is no question: no dialog
  const places = qs.map((q, i) => i).filter(i => !qs[i].todo), at0 = places.indexOf(idx)   // previous / next and the position count the questions only
  const x = qs[idx], at = b.input_at && b.input_at.github, merge = !!x.merge, url = link(x.console), W = x.why && typeof x.why === 'object' ? x.why : {}   // url = the console card (#3409): `<console>#<key>`, never the GitHub comment
  const [first, ...rest] = String(x.text || '').trim().split(/\n/)
  const [stem, opts] = splitOptions(first)
  const options = opts.map((o, i) => ({ n: i + 1, text: o.replace(REC_MARK, ' ').trim(), recommended: REC_MARK.test(o), url }))
  options.sort((a, c) => (c.recommended ? 1 : 0) - (a.recommended ? 1 : 0) || a.n - c.n)   // the recommended one first, the others in their own order
  const rec = options.find(o => o.recommended)
  const bl = W.blocks && isN(W.blocks.n) && W.blocks.n > 0 ? `${plh(W.blocks.n, 'משימה אחת', 'משימות')}${Array.isArray(W.blocks.titles) && W.blocks.titles.length ? ': ' + W.blocks.titles.join('; ') : ''}` : 'לא רשום מה זה חוסם'
  const kind = merge ? 'אישור מיזוג' : 'שאלה', waits = waitText(now, x.since)
  const details = [...(merge && stem ? [cut(stem, 300)] : []), ...rest.filter(l => !hexy(l)).map(clean).filter(Boolean)]
  return { index: idx, kind, position: `${at0 + 1} מתוך ${places.length}`, waits, title: merge ? rowTitle(x) : cut(clean(stem), 200) || rowTitle(x), details,
    recommended: { label: 'מומלץ', text: rec ? rec.text : 'אין המלצה רשומה' }, why: { label: 'למה', text: typeof W.why === 'string' && W.why ? W.why : NO_REASON },
    whyYou: { label: 'למה זה אצלך (לא מאושר אוטומטית)', text: typeof W.why_you === 'string' && W.why_you ? W.why_you : NO_REASON }, blocks: { label: 'מה זה חוסם', text: bl },
    options, url, other: { text: 'תשובה אחרת', url }, detailsLink: { text: 'פרטים', url },
    prev: at0 > 0 ? refOf(qs[places[at0 - 1]], places[at0 - 1]) : null, next: at0 < places.length - 1 ? refOf(qs[places[at0 + 1]], places[at0 + 1]) : null, prevText: 'הקודם', nextText: 'הבא', closeText: 'סגור',
    notice: url ? 'התשובה ניתנת רק בכרטיס של הקונסולה: כל כפתור כאן פותח אותו' : 'התשובה ניתנת רק בכרטיס של הקונסולה: אין כרגע קישור לכרטיס הזה',
    hover: hov(now, at, kind, waits) }
}

// in place: the list a tile opens (no new screen): its own rows, or its why
function listOf(key, V, b, now) {
  if (key === 'needs') return V.needs.rows
  if (key === 'workers') return V.working.rows
  if (key === 'start') { const p = b.work && b.work.parts && b.work.parts.can_start
    return p ? p.items.map(x => ({ icon: 'play', text: nameOf(x.n, x.title), pill: x.p ? pill(x.p, 'quiet', hov(now, b.input_at && b.input_at.github, `עדיפות ${x.p}`)) : null, url: issueUrl(b, x.n), hover: hov(now, b.input_at && b.input_at.github, `${nameOf(x.n, x.title, 60)}. ${x.why}`) })) : [] }
  if (key === 'health') return V.health.rows
  return []
}

// folds below: the owner's topic rows (as before, #1362) and the API credit (#1464)
function foldBodies(b) {
  const none = text => ({ kind: 'none', text })
  const T_ = Array.isArray(b.topics) ? b.topics.filter(x => x && typeof x === 'object' && typeof x.title === 'string') : null
  const tBody_ = T_ == null ? [{ kind: 'line', text: 'אין נתוני נושאים.', tone: 'unknown' }] : T_.length ? T_.map(x => ({ kind: 'topic', title: x.title, status: String(x.status || 'אין סטטוס'), tone: x.stale || !x.status ? 'unknown' : x.tone || 'plain', url: link(x.url) })) : [none('אין נושאים בהגדרות הלוח.')]
  const stale_ = T_ ? T_.filter(x => x.stale).length : 0, need_ = T_ ? T_.filter(x => x.needs_owner).length : 0
  const topicsSummary = T_ == null ? [unk('אין נתוני נושאים')] : [seg(plh(T_.length, 'נושא אחד', 'נושאים'), T_.length ? 'plain' : 'dim'), ...(stale_ ? [seg(', ', 'mute'), seg(`${stale_} ישנים`, 'unknown')] : []), ...(need_ ? [seg(', ', 'mute'), seg(need_ === 1 ? 'אחד דורש אותך' : `${need_} דורשים אותך`, 'need')] : [])]
  // API credit (#1464): lane state, estimated spend, estimated left per grant (expiry in Israel time, days left), next grant, unused warning. All numbers are local ESTIMATES.
  const C = b.credit, LANE_TONE = { on: 'done', off: 'quiet', 'not built': 'quiet', 'credit used up': 'need', 'key problem': 'stuck' }
  const cBody = []
  let creditSummary
  if (!C || typeof C !== 'object' || typeof C.lane !== 'string') { cBody.push({ kind: 'line', text: 'אין נתוני קרדיט API.', tone: 'unknown' }); creditSummary = [unk('אין נתוני קרדיט')] }
  else {
    const usd = x => `$${x.toFixed(2)}`
    cBody.push({ kind: 'line', text: `נתיב הבדיקות: ${laneHe(C.lane)}${LANE_WHY_HE[C.lane] ? ` (${LANE_WHY_HE[C.lane]})` : ''}`, tone: LANE_TONE[C.lane] || 'plain' })
    cBody.push({ kind: 'line', text: `${plh(isN(C.reviews) ? C.reviews : 0, 'בדיקה אחת', 'בדיקות')} הסתיימו, בערך ${usd(isN(C.spent) ? C.spent : 0)} הוצאו (הערכה) מאז תחילת הרישום`, tone: 'plain' })
    if (C.pace) cBody.push(...paceLines(C.pace))
    // #1772: spend as x / y, today, reviews ok / unread, last review, total balance (unknown in words when there is no grant file)
    if (!C.pace) cBody.push({ kind: 'line', text: isN(C.cap) ? `הוצאו ${usd(isN(C.spent_of_cap) ? C.spent_of_cap : 0)} מתוך $${C.cap.toFixed(0)}` : `הוצאו ${usd(isN(C.spent) ? C.spent : 0)} (התקרה לא ידועה)`, tone: isN(C.cap) ? 'plain' : 'unknown' })
    const tok = isN(C.today_ok) ? C.today_ok : 0, tun = isN(C.today_unread) ? C.today_unread : 0
    cBody.push({ kind: 'line', text: `היום ${usd(isN(C.today_usd) ? C.today_usd : 0)}, ${plh(tok + tun, 'בדיקה אחת', 'בדיקות')} (${tok} תקינות, ${tun} לא נקראו)`, tone: 'plain' })
    cBody.push({ kind: 'line', text: C.last && typeof C.last === 'object' ? `הבדיקה האחרונה: ${REVIEW_HE[C.last.status] || C.last.status} ב-${C.last.at_local}${C.last.today === false ? ' (יום קודם)' : ''}` : 'הבדיקה האחרונה: עוד אין', tone: C.last ? (C.last.status === 'ok' ? 'plain' : 'need') : 'mute' })
    if (!C.pace) cBody.push({ kind: 'line', text: isN(C.balance) ? `נשארו בערך ${usd(C.balance)}${isN(C.next_refill_days) ? `, מילוי בעוד ${plh(C.next_refill_days, 'יום', 'ימים')}` : ''} (הערכה)` : 'היתרה לא ידועה (אין קובץ תקציב)', tone: isN(C.balance) ? 'plain' : 'unknown' })
    // #2226: time until empty at the last 24 h pace; no balance, zero or missing burn = plain no-estimate text, never infinity
    if (!C.pace && isN(C.balance)) cBody.push({ kind: 'line', text: isN(C.days_left_at_pace) && isFinite(C.days_left_at_pace) ? `בקצב של 24 השעות האחרונות היתרה נגמרת בעוד כ-${C.days_left_at_pace.toFixed(1)} ימים (הערכה)` : 'מתי היתרה נגמרת: אין הערכה (לא הייתה הוצאה ב-24 השעות האחרונות)', tone: 'plain' })
    if (!C.pace && isN(C.balance) && isN(C.snapshot_age_h)) cBody.push({ kind: 'line', text: `תמונת היתרה בת ${C.snapshot_age_h} שעות (נקבעה ביד)${C.snapshot_age_h > 24 ? ': צריך לרענן אותה (סקריפט הבעלים 1951_credit_snapshot.py)' : ''}`, tone: C.snapshot_age_h > 24 ? 'need' : 'mute' })
    if (C.pace) { /* one figure only: no second set of grant numbers */ }
    else if (!Array.isArray(C.grants)) cBody.push({ kind: 'line', text: 'אין נתוני מענקים (קובץ מקומי).', tone: 'unknown' })
    else if (!C.grants.length) cBody.push(none('אין מענק פעיל.'))
    else for (const g of C.grants) cBody.push({ kind: 'line', text: `נשארו בערך ${usd(g.left)} מתוך $${g.usd.toFixed(0)} (הערכה), מסתיים ב-${g.expires} שעון ישראל, ${plh(g.days_left, 'יום אחד', 'ימים')} נשארו`, tone: g.left > 0 ? 'plain' : 'need' })
    if (!C.pace && Array.isArray(C.grants) && typeof C.next_grant === 'string') cBody.push({ kind: 'line', text: `המענק הבא: ${C.next_grant}${isN(C.next_in_days) ? ` (בעוד ${plh(C.next_in_days, 'יום', 'ימים')})` : ''}`, tone: 'plain' })
    if (!C.pace && typeof C.warn === 'string' && C.warn) cBody.push({ kind: 'line', text: C.warn, tone: 'need' })
    cBody.push({ kind: 'line', text: 'אלה הערכות מרישומים מקומיים. היתרה האמיתית בדף החיוב של הקונסולה.', tone: 'mute' })
    const left = Array.isArray(C.grants) ? C.grants.reduce((a, g) => a + g.left, 0) : null
    creditSummary = C.pace ? [seg(laneHe(C.lane), LANE_TONE[C.lane] === 'stuck' ? 'stuck' : 'plain'), seg(', ', 'mute'), seg(`$${Math.round(C.pace.left)} נשארו`), seg(', ', 'mute'), seg(paceHe(C.pace.status), C.pace.status === 'behind' ? 'need' : 'plain')] : [seg(laneHe(C.lane), LANE_TONE[C.lane] === 'stuck' ? 'stuck' : 'plain'), ...(left == null ? [] : [seg(', ', 'mute'), seg(`~${left.toFixed(0)} דולר נשארו`)]), ...(C.warn ? [seg(', ', 'mute'), seg('עלול לפוג בלי שימוש', 'need')] : [])]
  }
  return { topics: [topicsSummary, tBody_], credit: [creditSummary, cBody] }
}

// 7. #3957: one row per sub-project tag (board.py `areas`, the tag list is config), at the end of the panel; a tap on a row opens its open issues in place
const PART_PILL = { working: ['בעבודה', 'run'], waits_for_you: ['מחכה לך', 'need'], blocked: ['חסומה', 'stuck'] }
const dayOfTs = t => { const d = new Date(t * 1000); return `${d.getDate()}.${d.getMonth() + 1}` }
function areasOf(b, now, openKey) {
  const A = b.areas, at = b.input_at && b.input_at.github, title = 'מצב לפי תת-פרויקט'
  if (!A || !Array.isArray(A.rows)) return { title, rows: [], note: unk('אין נתוני תת-פרויקטים'), hover: hov(now, at, 'אין ספירה שלמה של המשימות הפתוחות') }
  const rows = A.rows.map(r => {
    const line = `פתוחות ${r.open}, בעבודה ${r.working}, מחכות לך ${r.waits}, חסומות ${r.blocked}. הסתיימו: ${r.done_24h} ביממה, ${r.done_7d} בשבוע`
    const h = hov(now, at, `${r.name}: ${line}`, 'לחיצה פותחת את רשימת המשימות')
    const o = { key: r.key, name: r.name, line, tone: r.waits > 0 ? 'need' : 'mute', open: r.key === openKey, hover: h, items: [], more: '', goal: '' }
    if (!o.open) return o
    o.items = (r.items || []).map(x => { const p = PART_PILL[x.part]
      return { icon: x.part === 'working' ? 'work' : 'play', text: nameOf(x.n, x.title), pill: p ? pill(p[0], p[1], h) : null, url: issueUrl(b, x.n), hover: hov(now, at, nameOf(x.n, x.title, 60), p ? p[0] : 'פתוחה') } })
    o.more = r.open > o.items.length ? `ועוד ${r.open - o.items.length}` : ''
    o.goal = Array.isArray(r.goal) ? `צעדי היעד: ${r.goal[0]} מתוך ${r.goal[1]}` : ''
    return o
  })
  const note = A.partial ? seg(`ספירת השבוע חלקית: יש נתונים רק מ-${dayOfTs(A.since)}`, 'mute') : null
  return { title, rows, note, hover: hov(now, at, 'כל משימה פתוחה נספרת בתת-פרויקט אחד, לפי התגית שלה') }
}

// ---- #3954: the panel as the approved mockup draws it. One object per section; main.js only draws it.
// Nothing is invented: what no file records is said in words ('לא רשום', 'לא ידוע'); a number nobody counted stays unknown.
const minutesHe = m => { const h = Math.floor(m / 60), r = m % 60, hs = h === 1 ? 'שעה' : h === 2 ? 'שעתיים' : h ? `${h} שעות` : ''; return !h ? plh(r, 'דקה', 'דקות') : r ? `${hs} ו-${plh(r, 'דקה', 'דקות')}` : hs }
const two = n => String(n).padStart(2, '0')
const hh = h => `${two(h)}:00`
const ORDINAL = ['ראשון', 'שני', 'שלישי', 'רביעי', 'חמישי', 'שישי', 'שביעי', 'שמיני']
const dolr = x => `${Math.round(x)} דולר`
const cents = x => `${x.toFixed(2)} דולר`
const usdHe = t => String(t).replace(/\$(\d+(?:\.\d+)?)/g, '$1 דולר')
const dot = s => `${String(s).replace(/[.\s]+$/, '')}.`

function headOf(b, now) {
  const s = Math.max(0, now - b.at), at = b.input_at && typeof b.input_at === 'object' ? b.input_at : {}
  const ages = Object.keys(TARGET_S).map(k => (isN(at[k]) ? Math.max(0, now - at[k]) : null)).filter(x => x != null)
  const max = ages.length ? Math.max(...ages) : null
  const ago = s < 60 ? 'עכשיו' : s < 120 ? 'לפני דקה' : `לפני ${Math.round(s / 60)} דקות`
  const old = max == null ? 'גיל הנתונים לא ידוע' : `הנתון הישן ביותר: ${max < 90 ? 'בן דקה' : max < 5400 ? `בן ${Math.round(max / 60)} דקות` : `בן ${Math.round(max / 3600)} שעות`}`
  return { name: 'המפעל', fresh: `${typeof b.at_local === 'string' ? `עודכן ב-${b.at_local}, ${ago}` : 'זמן העדכון לא ידוע'} · ${old}` }
}

// the six numbers as one row; a tap jumps to the section that explains it
const JUMP = { needs: 'needs', workers: 'workers', start: 'tasks', done: 'day', health: 'health', week: 'budget' }
function tileRow(b, tiles, needs, health) {
  const W = b.redesign && b.redesign.workers, cn = b.counts || {}
  return tiles.map(t => {
    const stale = t.tone === 'mute'
    let sub = t.sub, value = t.value
    if (!stale && t.tone !== 'unknown') {
      if (t.key === 'needs') sub = needs.count ? `${needs.decide.length} להחליט, ${needs.todo.length} לעשות` : 'שום דבר לא מחכה'
      else if (t.key === 'workers') sub = !W ? 'רצים' : W.under ? `${plh(W.under, 'חסר אחד', 'חסרים')}: ${W.short}` : W.over ? `${W.over} מעל המומלץ` : cn.allowed === 0 ? 'מומלץ: אפס' : 'כמו המומלץ'
      else if (t.key === 'start') sub = 'משימות מוכנות'
      else if (t.key === 'done') { const src = (b.tiles || []).find(x => x && x.key === 'done_today'), y = src && String(src.why || '').match(/אתמול (\d+)/); sub = y ? `אתמול ${y[1]}` : 'אתמול: לא ידוע' }
      else if (t.key === 'health') { sub = health.bad ? `${plh(health.bad, 'בעיה אחת', 'בעיות')}${health.handled ? ', בטיפול' : ''}` : 'הכול תקין'; if (t.tone === 'done') value = '0' }
      else if (t.key === 'week') sub = 'מהתקציב נוצלו'
    }
    return { key: t.key, value, label: t.label, sub, tone: t.tone === 'plain' ? 'text' : t.tone, to: JUMP[t.key], hover: t.hover }
  })
}

// the last 24 hours, one column per hour; inside a column the four quarter hours stand side by side (the quarter-hour detail stays)
function stripBars(b, now) {
  const H = Array.isArray(b.history) ? b.history : []
  const d = new Date(now * 1000); d.setMinutes(0, 0, 0)
  const first = d.getTime() / 1000 - 23 * 3600
  const bars = Array.from({ length: 24 }, (_, i) => ({ ts: String(first + i * 3600), h: new Date((first + i * 3600) * 1000).getHours(), now: i === 23, q: [null, null, null, null] }))
  for (const p of H) {
    if (!p || !isN(p.at)) continue
    const i = Math.floor((p.at - first) / 3600), k = Math.floor(((p.at - first) % 3600) / 900)
    if (i < 0 || i > 23) continue
    const none = !isN(p.running), miss = !none && isN(p.allowed) && p.running < p.allowed && isN(p.can_start) && p.can_start > 0 ? p.allowed - p.running : 0
    bars[i].q[k] = { run: none ? 0 : p.running, miss, none }
  }
  for (const c of bars) {
    const parts = []   // neighbouring quarters of the same state are one block
    for (const q of c.q) {
      const x = q || { run: 0, miss: 0, none: true }, last = parts[parts.length - 1]
      if (last && last.run === x.run && last.miss === x.miss && last.none === x.none) last.n++; else parts.push({ n: 1, run: x.run, miss: x.miss, none: x.none })
    }
    const known = c.q.filter(q => q && !q.none), run = known.reduce((m, q) => Math.max(m, q.run), 0), miss = known.reduce((m, q) => Math.max(m, q.miss), 0)
    c.hover = `${hh(c.h)}: ${!known.length ? 'לא נמדד' : miss ? `חסרו עד ${miss} מהמומלץ, רצו עד ${run}` : `רצו עד ${run}`}`
    c.parts = parts
    delete c.q
  }
  const ticks = [{ at: 0, t: 'אתמול' }, ...bars.map((c, i) => ({ at: i, t: hh(c.h), h: c.h })).filter(x => x.h % 6 === 0 && x.at >= 3 && x.at <= 17).map(({ at, t }) => ({ at, t })), { at: 20, t: 'עכשיו', now: true }]
  return { bars, ticks: ticks.map((x, i) => ({ ...x, span: (i + 1 < ticks.length ? ticks[i + 1].at : 24) - x.at })) }
}

function workersSec(b, now) {
  const W = b.redesign && b.redesign.workers, D = b.redesign && b.redesign.day, cn = b.counts || {}
  const running = W ? W.running : cn.working, allowed = W ? W.allowed : cn.allowed
  const known = isN(running) && isN(allowed)
  const under = W && known ? W.under || 0 : 0, over = W && known ? W.over || 0 : 0
  const pillX = !known ? { text: 'לא ידוע', tone: 'quiet' } : under ? { text: plh(under, 'חסר עובד אחד', 'עובדים חסרים'), tone: 'bad' } : over ? { text: plh(over, 'עובד אחד מעל המומלץ', 'עובדים מעל המומלץ'), tone: 'quiet' } : { text: 'כמו המומלץ', tone: 'run' }
  const done = new Set(Array.isArray(b.done) ? b.done : [])
  const rows = (Array.isArray(b.running) ? b.running : []).filter(r => !done.has(r.n)).map(r => {
    const [w, tone] = RUN_WORD[r.state] || RUN_WORD.running
    const mins = isN(r.since) ? Math.max(0, Math.round((now - r.since) / 60)) : null
    return { title: String(r.title || 'שם לא שמור'), ref: `#${r.n}`, pill: { text: `${w}${mins != null ? `, ${plh(mins, 'דקה', 'דקות')}` : ''}`, tone: tone === 'done' ? 'ok' : tone === 'stuck' ? 'bad' : tone }, url: link(r.pr && r.pr.url) || link(r.url) || issueUrl(b, r.n) }
  })
  let missing = null
  if (under) {
    const since = W.missing_since
    const lead = under === 1 ? `עובד ${ORDINAL[running] || 'נוסף'} חסר${since ? ` מ-${since}` : ''}.` : `${under} עובדים חסרים${since ? ` מ-${since}` : ''}.`
    const reason = W.reason || (typeof b.why_no_more === 'string' && b.why_no_more) || 'הסיבה לא נרשמה'
    missing = { lead, text: dot(reason), chips: [{ t: 'מטפל: לא רשום', tone: 'mute' }, ...(since ? [{ t: `מאז ${since}`, tone: 'mute' }] : []), { t: 'מתי יחזור: לא ידוע', tone: 'bad' }] }
  }
  const why = W && W.why_suggested ? String(W.why_suggested) : ''
  const q = why.indexOf('?')
  const below = D && D.below ? D.below : null
  const s = stripBars(b, now)
  return {
    title: 'עובדים עכשיו', num: known ? String(running) : '?', slots: { run: known ? Math.min(running, 8) : 0, miss: known ? Math.min(under, Math.max(0, 8 - running)) : 0 },
    of: known ? `${running === 1 ? 'רץ' : 'רצים'}, מתוך ${allowed} מומלצים` : 'אין ספירה של העובדים', pill: pillX, rows,
    missing, over: W && W.why_over ? W.why_over : '', why: why ? { q: q > 0 ? why.slice(0, q + 1) : '', text: q > 0 ? why.slice(q + 1).trim() : why } : (b.why_no_more ? { q: '', text: String(b.why_no_more) } : null),
    today: !below ? { lead: 'אין נתונים על היום', big: '', tail: '' } : below.minutes ? { lead: 'היום מתחת למומלץ:', big: minutesHe(below.minutes), tail: below.hours === 1 ? 'בשעה אחת' : `ב-${below.hours} שעות שונות` } : { lead: 'היום לא ירדנו מתחת למומלץ', big: '', tail: '' },
    strip: s.bars, ticks: s.ticks,
    legend: [{ sq: 'run', t: 'רצו' }, { sq: 'badfill', t: 'חסרו מהמומלץ' }, { sq: 'gap', t: 'לא נמדד' }], note: '24 השעות האחרונות, מימין לשמאל · לחיצה על שעה קופצת אליה בציר למטה',
  }
}

function needsSec(b, now) {
  const q = b.owner_q, qs = Array.isArray(b.owner_qs) ? b.owner_qs : null, S = b.redesign && b.redesign.steps
  if (!qs || !isN(q)) return { title: 'דורש אותך', count: null, sub: '', oneByOne: null, decide: [], todo: [], later: [], more: '', note: { t: 'אין נתוני שאלות', tone: 'mute' } }
  const decide = qs.map((x, i) => [x, i]).filter(([x]) => !x.todo).map(([x, i]) => {
    const merge = !!x.merge, W = x.why && typeof x.why === 'object' ? x.why : {}
    const nn = (String(x.window || '').match(/#?(\d+)$/) || [])[1]
    const [first] = String(x.text || '').split('\n'), [stem, opts] = splitOptions(first), rec = opts.find(o => REC_MARK.test(o))
    const n = W.blocks && isN(W.blocks.n) ? W.blocks.n : 0
    const meta = [waitText(now, x.since), n > 0 ? `${plh(n, 'משימה אחת מחכה', 'משימות מחכות')} ${merge ? 'לאישור הזה' : 'לתשובה הזאת'}` : '', rec ? `ההמלצה: ${cut(rec.replace(REC_MARK, ' ').trim(), 40)}` : ''].filter(Boolean).join(' · ')
    const title = merge ? (x.title ? `${cutWord(x.title, 90)}${nn ? ` (#${nn})` : ''}` : rowTitle(x)) : cut(clean(stem), 160) || rowTitle(x)
    return { kind: merge ? 'אישור מיזוג:' : 'שאלה:', title, meta, action: merge ? 'אשר' : 'ענה', url: link(x.console) || link(x.url), dialog: refOf(x, i) }
  })
  const steps = S ? S.do : qs.filter(x => x.todo).map(x => ({ title: x.text, at: x.since }))
  const todo = steps.map(x => ({ title: String(x.title || 'צעד פתוח'), facts: [['מחכה לזה', x.waits || 'לא רשום מה מחכה לזה'], ['כמה זמן', 'לא רשום']], url: link(x.url), cmd: x.cmd || '', age: waitText(now, x.at) }))
  const later = (S ? S.later : []).map(x => ({ title: String(x.title), chip: 'מחכה למשימה', dep: String(x.dep), url: link(x.url) }))
  const first = qs.map(x => link(x.url)).find(Boolean) || null
  const shown = decide.length + todo.length
  return { title: 'דורש אותך', count: q, sub: `${decide.length} להחליט ועוד ${todo.length} לעשות עכשיו`, oneByOne: q > 0 && first ? { t: 'אחד אחד', url: first } : null, decide, todo, later,
    more: q > shown ? `ועוד ${q - shown} שלא מוצגות כאן` : '', note: q ? null : { t: 'שום דבר לא מחכה לך', tone: 'done' } }
}

function healthFold(b) {
  const Hr = Array.isArray(b.health) ? b.health : null
  const who = (b.redesign && b.redesign.health_who) || {}
  const A = b.agent_alarms
  const foot = !A || !Array.isArray(A.items) ? 'אין נתוני התראות סוכנים' : A.count ? `${plh(A.count, 'התראה אחת', 'התראות')} של סוכנים, לא בשבילך. הסוכנים מטפלים בהן.` : 'אין התראות של סוכנים'
  const footHover = A && Array.isArray(A.items) ? A.items.slice(0, 5).map(x => `${x.name} מאז ${x.since_local || '?'} (${x.who || 'לא ידוע'})${x.quiet ? ', שקטה' : ''}`).join('; ') : ''
  if (!Hr) return { summary: [{ t: 'אין נתוני בריאות', tone: 'mute' }], rows: [], foot, footHover, bad: 0, handled: false }
  const rows = HEALTH_SHOWN.map(k => Hr.find(r => r.key === k)).filter(Boolean).map(r => {
    const failing = r.state === 'failing', w = who[r.key] || null
    const fix = w && String(w.who).match(/#(\d+)/)
    const handler = w && w.who !== 'אין מטפל רשום' ? w.who : ''
    const expected = w && w.expected !== 'לא ידוע' ? w.expected : ''
    return { pill: failing ? { text: 'נכשל', tone: 'bad' } : r.state === 'ok' ? { text: 'תקין', tone: 'ok' } : { text: 'אין נתון', tone: 'quiet' }, name: r.label, detail: String(r.text || ''), failing, handler, expected,
      chips: failing ? [{ t: handler ? `מטפל: ${handler}` : 'אין מטפל רשום', tone: 'mute' }, ...(r.since_local ? [{ t: `מאז ${r.since_local}`, tone: 'mute' }] : []), { t: expected ? `צפוי עד ${expected}` : 'צפוי: לא ידוע', tone: 'bad' }, ...(fix ? [{ t: `תקלה #${fix[1]}`, tone: 'mute' }] : [])] : [] }
  })
  const bad = rows.filter(r => r.failing), unknown = rows.filter(r => r.pill.text === 'אין נתון').length, first = bad[0]
  const summary = bad.length ? [{ t: `${plh(bad.length, 'בעיה אחת', 'בעיות')}:`, tone: 'bad' }, { t: [first.name, first.handler ? `${first.handler} מטפל` : 'אין מטפל רשום', first.expected ? `צפוי עד ${first.expected}` : ''].filter(Boolean).join(' · '), tone: 'mute' }]
    : unknown ? [{ t: plh(unknown, 'בדיקה אחת בלי נתון', 'בדיקות בלי נתון'), tone: 'mute' }] : [{ t: 'הכול תקין', tone: 'mute' }]
  return { summary, rows, foot, footHover, bad: bad.length, handled: bad.length > 0 && bad.every(r => r.handler) }
}

const BAR_TONE = { working: 'run', can_start: 'done', waits_for_you: 'need', blocked: 'bad', parked: 'dim' }
const BAR_LABEL = { working: 'בעבודה', can_start: 'מוכנות להתחיל', waits_for_you: 'מחכות לך', blocked: 'חסומות', parked: 'לא בתור כרגע' }
function tasksFold(b) {
  const W = b.work && b.work.parts ? b.work : null, cn = b.counts || {}
  if (!W) return { summary: [{ t: 'אין נתוני משימות', tone: 'mute' }], bar: [], legend: [], next: null, reasons: [] }
  const P = W.parts, ready = isN(cn.can_start) ? cn.can_start : P.can_start.n
  const next = (P.can_start.items || []).slice(0, 3).map(x => ({ title: cutWord(x.title || 'שם לא שמור', 66), ref: `#${x.n}`, chip: x.p ? `עדיפות ${String(x.p).replace(/^P/, '')}` : '', url: issueUrl(b, x.n) }))
  const all = link(b.repo_url ? `${b.repo_url}/issues` : '')
  return { summary: [{ t: `${W.total} פתוחות · ${ready} מוכנות להתחיל`, tone: 'mute' }],
    bar: PART_DEF.map(([k]) => ({ n: P[k].n, tone: BAR_TONE[k] })).filter(x => x.n > 0), legend: PART_DEF.map(([k]) => ({ sq: BAR_TONE[k], t: `${BAR_LABEL[k]} ${P[k].n}` })),
    next: next.length ? { title: `הבאות בתור, מתוך ${P.can_start.n} המוכנות`, rows: next, more: P.can_start.n > next.length ? `ועוד ${P.can_start.n - next.length} מוכנות` : '', link: all ? { t: 'כל המוכנות', url: all } : null } : null,
    reasons: ['blocked', 'parked'].filter(k => P[k].n).map(k => ({ title: k === 'blocked' ? `למה ${P[k].n} חסומות` : `למה ${P[k].n} לא בתור כרגע`, chips: (P[k].reasons || []).map(r => `${cutWord(r.why, 60)}: ${r.n}`) })) }
}

function budgetFold(b, showPaid) {
  const wk = (Array.isArray(b.tiles) ? b.tiles : []).find(x => x && x.key === 'week'), u = b.usage && typeof b.usage === 'object' ? b.usage : {}, C = b.credit && typeof b.credit === 'object' ? b.credit : null
  const P = C && C.pace && isN(C.pace.left) && isN(C.pace.per_day) && isN(C.pace.need_per_day) ? C.pace : null
  const summary = [{ t: isN(u.week) ? `נוצלו ${Math.round(u.week)}% מהשבוע` : 'השבוע: אין קריאה', tone: 'mute' }]
  const lines = []
  const reset = resetHe(u.week_reset)
  if (wk && !wk.unknown && isN(wk.value)) lines.push({ t: dot(`השבוע נוצלו ${wk.value}% מהתקציב. ${String(wk.why || '').replace(/[.\s]+$/, '')}${reset ? `. האיפוס ${reset}` : ''}`), tone: 'text' })
  else lines.push({ t: dot(`השבוע: אין קריאה עדכנית${wk && isN(wk.at) ? ` מאז ${wk.at_local}` : ''}${isN(u.week) ? `, הקריאה האחרונה ${u.week}%` : ''}`), tone: 'mute' })
  if (P) {
    const used = Math.round(P.left) <= 0, days = P.runs_out_days
    const soon = used ? '' : isN(days) ? (Math.round(days) <= 1 ? 'ייגמר בתוך יום' : Math.round(days) === 2 ? 'ייגמר בעוד כיומיים' : `ייגמר בעוד כ-${Math.round(days)} ימים`) : ''
    summary.push({ t: used ? '· קרדיט API:' : `· קרדיט API: נשארו ${dolr(P.left)}${soon ? ',' : ''}`, tone: 'mute' })
    if (used) summary.push({ t: 'נוצל לפי היומן שלנו', tone: 'need' })
    else if (soon) summary.push({ t: soon, tone: 'need' })
    lines.push({ t: used ? `קרדיט API: לפי היומן שלנו הקרדיט נוצל. ב-24 השעות האחרונות הוצאו ${cents(P.per_day)}. הקרדיט מתחדש ב-${day(P.ends)}. היתרה האמיתית בקונסולה.` : `קרדיט API: נשארו ${dolr(P.left)}. ב-24 השעות האחרונות הוצאו ${cents(P.per_day)}. הקרדיט מתחדש ב-${day(P.ends)}.`, tone: 'text' })
    if (!used) lines.push({ t: isN(days) ? `כדי שהקרדיט יספיק עד החידוש אפשר להוציא עד ${cents(P.need_per_day)} ליום. בקצב של היום הוא ${soon}, לפני החידוש. זו הערכה.` : `בקצב הזה הקרדיט יספיק עד החידוש${isN(P.unused) ? `, ויישארו כ-${dolr(P.unused)}` : ''}. זו הערכה.`, tone: isN(days) ? 'need' : 'text' })
    if (P.console_note) lines.push({ t: `לפי המספרים מהקונסולה מ-${day(P.console_note)}, פחות יומן ההוצאות שלנו מאז.`, tone: 'mute' })
  } else if (C && isN(C.balance)) {
    summary.push({ t: `· קרדיט API: נשארו ${dolr(C.balance)}`, tone: 'mute' })
    lines.push({ t: `קרדיט API: נשארו בערך ${dolr(C.balance)}${isN(C.next_refill_days) ? `, מילוי בעוד ${plh(C.next_refill_days, 'יום', 'ימים')}` : ''}. זו הערכה.`, tone: 'text' })
  } else lines.push({ t: 'קרדיט API: אין נתון.', tone: 'mute' })
  const paid = []
  if (showPaid && C && typeof C.lane === 'string') {
    paid.push({ t: `מצב: ${laneHe(C.lane)}${LANE_WHY_HE[C.lane] ? ` (${LANE_WHY_HE[C.lane]})` : ''}.`, tone: C.lane === 'key problem' ? 'bad' : 'text' })
    const ok = isN(C.today_ok) ? C.today_ok : 0, unread = isN(C.today_unread) ? C.today_unread : 0
    paid.push({ t: `היום: ${plh(ok + unread, 'בדיקה אחת', 'בדיקות')}, ${cents(isN(C.today_usd) ? C.today_usd : 0)}. ${ok} נקראו ו-${unread} עוד לא.`, tone: 'text' })
    const last = C.last && typeof C.last === 'object' ? `הבדיקה האחרונה: ${REVIEW_HE[C.last.status] || (C.last.status === 'credit' ? 'לא רצה, הקרדיט נגמר' : C.last.status)}, ב-${C.last.at_local}${C.last.today === false ? ' ביום קודם' : ''}. ` : 'אין עדיין בדיקה אחרונה. '
    paid.push({ t: `${last}מאז תחילת הרישום: ${plh(isN(C.reviews) ? C.reviews : 0, 'בדיקה אחת', 'בדיקות')}, בערך ${dolr(isN(C.spent) ? C.spent : 0)}.`, tone: 'text' })
    if (!P && Array.isArray(C.grants)) for (const g of C.grants) paid.push({ t: `נשארו בערך ${dolr(g.left)} מתוך ${dolr(g.usd)}, מסתיים ב-${g.expires} שעון ישראל, ${plh(g.days_left, 'יום אחד', 'ימים')} נשארו.`, tone: 'text' })
    if (!P && typeof C.next_grant === 'string') paid.push({ t: `המענק הבא: ${C.next_grant}${isN(C.next_in_days) ? ` (בעוד ${plh(C.next_in_days, 'יום', 'ימים')})` : ''}.`, tone: 'text' })
    if (!P && typeof C.warn === 'string' && C.warn) paid.push({ t: usdHe(C.warn), tone: 'need' })
  } else if (showPaid) paid.push({ t: 'אין נתוני קרדיט API.', tone: 'mute' })
  const read = typeof u.read_at_local === 'string' ? `המספרים נקראו ב-${u.read_at_local}. ` : ''
  return { summary, lines, paid, paidTitle: 'הבדיקות בתשלום (מה שמוציא את הקרדיט)', foot: `${read}אלה הערכות מהרישום שלנו. היתרה המדויקת נמצאת בדף החיוב של ספק ה-API.` }
}

const noRef = t => String(t).replace(/\s*\(#\d+\)\s*$/, '')   // the number is shown on its own, never cut in half
function eventLine(e, done) {
  if (e.t === 'done') return { icon: 'done', head: done.length === 1 ? 'הסתיימה:' : `${done.length} הסתיימו:`, headTone: 'text', text: done.slice(0, 2).map(x => cut(noRef(x.title), 48)).join(' · '), tail: done.length > 2 ? `· ועוד ${done.length - 2 === 1 ? 'אחת' : done.length - 2}` : '', chips: [] }
  if (e.t === 'live') { const n = e.items.length; return { icon: 'live', head: `עלה למשחק ב-${e.at}:`, headTone: 'text', text: e.items.slice(0, 2).map(x => cut(noRef(x.title), 48)).join(' · '), tail: n > 2 ? `· ועוד ${n - 2 === 1 ? 'אחד' : n - 2}` : '', chips: [] } }
  if (e.t === 'ans') return { icon: 'ans', head: 'ענית:', headTone: 'text', text: e.title, tail: '', chips: [] }
  if (e.t === 'wait') return { icon: 'wait', head: 'מחכה לך:', headTone: 'text', text: e.title, tail: '', chips: [{ t: `מאז ${e.at}`, tone: 'mute' }] }
  const chips = [...(e.from ? [{ t: e.open ? `מאז ${e.from}` : `מ-${e.from}`, tone: 'mute' }] : []), ...(e.open ? [{ t: 'עוד לא נפתר', tone: 'bad' }] : e.to ? [{ t: `נגמר ב-${e.to}`, tone: 'ok' }] : [])]
  return { icon: 'prob', fixed: !e.open, head: dot(e.title), headTone: e.t === 'gap' ? 'mute' : 'bad', text: e.why ? dot(e.why) : '', tail: '', chips }
}
function eventDetail(e, done) {
  if (e.t === 'done') return { icon: 'done', title: done.length === 1 ? 'הסתיימה' : 'הסתיימו', list: done.map(x => ({ name: x.title, ref: x.n ? `#${x.n}` : '', url: link(x.url) })), dl: [], link: null }
  if (e.t === 'live') return { icon: 'live', title: `עדכון משחק עלה לאוויר ב-${e.at}`, list: e.items.map(x => ({ name: noRef(x.title), ref: (String(x.url || '').match(/\/pull\/(\d+)/) || [])[1] ? `#${String(x.url).match(/\/pull\/(\d+)/)[1]}` : '', url: link(x.url) })), dl: [['מה זה אומר', `מי שפותח את המשחק רואה את זה מ-${e.at}.`]], link: null }
  if (e.t === 'ans') return { icon: 'ans', title: 'ענית', list: null, dl: [['השאלה', e.title], ['ענית', `ב-${e.at}. התשובה עצמה לא נשמרת בלוח.`]], link: null }
  if (e.t === 'wait') return { icon: 'wait', title: 'מחכה לך', list: null, dl: [['מה צריך ממך', e.title], ['מאז', e.at]], link: link(e.url) ? { t: 'פתח', url: link(e.url) } : null }
  return { icon: 'prob', fixed: !e.open, title: e.open ? 'בעיה פתוחה' : 'בעיה שנגמרה', list: null, dl: [['מה קרה', `${dot(e.title)}${e.why ? ` ${dot(e.why)}` : ''}`], ['מי מטפל', 'לא רשום'], ['מתי', e.from ? (e.open ? `מאז ${e.from}` : `מ-${e.from} עד ${e.to || '?'}`) : 'לא ידוע']], link: null }
}
function hourSentence(x) {
  if (x.run == null) return { sq: 'gap', text: 'אין מדידה של העובדים בשעה הזאת.' }
  const gap = x.events.find(e => e.t === 'gap'), prob = x.events.find(e => e.t === 'prob')
  const ran = n => (n === 1 ? 'עובד אחד' : `${n} עובדים`)
  if (prob) return { sq: 'run', text: `מ-${prob.from} עד ${prob.to} ${x.run === 1 ? 'רץ עובד אחד בלבד' : x.run === 0 ? 'לא רץ אף עובד' : `רצו ${x.run} עובדים בלבד`}.${x.high > x.run ? ` בשאר הזמן רצו עד ${x.high}.` : ''}` }
  if (gap) return { sq: 'gap', text: `מ-${gap.from} עד ${gap.to} לא ידוע כמה עובדים רצו. בשאר הזמן ${x.run === 1 ? 'רץ' : 'רצו'} ${ran(x.run)}.` }
  return { sq: 'run', text: `${x.run === 0 ? 'אף עובד לא רץ' : `${ran(x.run)} ${x.run === 1 ? 'רץ' : 'רצו'}`} ${x.now ? 'עד עכשיו' : 'כל השעה'}${x.sug != null && x.run === x.sug ? ', כמו המומלץ' : x.sug != null && x.run > x.sug ? `, מעל המומלץ (${x.sug})` : ''}.` }
}
function daySec(b, openHours) {
  const D = b.redesign && b.redesign.day, title = 'היום, שעה אחר שעה', hint = 'החדש למעלה · לחיצה על שורה פותחת פרטים'
  const legend = [{ sq: 'run', t: 'עובד רץ' }, { sq: 'miss', t: 'עובד חסר מהמומלץ' }, { sq: 'gap', t: 'לא נמדד' }]
  if (!D || !Array.isArray(D.hours)) return { title, hint, legend, chips: [], rows: [], note: 'אין יומן של היום' }
  const S = D.summary || {}, open = S.prob_open || 0
  const chips = [['done', S.done, 'משימות הסתיימו'], ['live', S.live, 'עדכוני משחק עלו לאוויר'], ['prob', S.prob, !S.prob ? 'בעיות' : !open ? 'בעיות, אף אחת לא פתוחה' : open === 1 ? 'בעיות, אחת עוד פתוחה' : `בעיות, ${open} עוד פתוחות`], ['ans', S.ans, 'תשובות שלך'], ['wait', S.wait, 'נוספו היום ומחכות לך']]
    .map(([icon, n, label]) => ({ icon, n: String(n || 0), label, fixed: icon === 'prob' && !open }))
  const squares = x => (x.run == null ? { run: 0, miss: 0, gap: Math.max(1, Math.min(6, x.sug || 1)) } : { run: Math.min(6, x.run), miss: x.below ? Math.max(0, Math.min(6 - Math.min(6, x.run), (x.sug || 0) - x.run)) : 0, gap: 0 })
  const rows = []
  const quiet = x => !x.events.length && !x.below && !x.now
  for (let i = 0; i < D.hours.length; i++) {   // newest first; a run of quiet hours (same count, same day) is one row
    const x = D.hours[i], key = String(x.ts)
    if (quiet(x)) {
      let j = i; while (j + 1 < D.hours.length && quiet(D.hours[j + 1]) && D.hours[j + 1].yday === x.yday && D.hours[j + 1].run === x.run) j++
      const n = j - i + 1, from = D.hours[j].h, to = (x.h + 1) % 24 || 24
      const workers = x.run == null ? 'אין מדידה של העובדים.' : x.run === 0 ? 'אף עובד לא רץ.' : `${x.run === 1 ? 'עובד אחד רץ' : `${x.run} עובדים רצו`}${x.run === x.sug ? ', כמו המומלץ' : ''}.`
      rows.push({ type: 'quiet', key, hours: D.hours.slice(i, j + 1).map(y => String(y.ts)), time: hh(from), yday: !!x.yday, squares: squares(x), lead: n === 1 ? 'שעה שקטה אחת' : `${n} שעות שקטות`, text: `, מ-${hh(from)} עד ${hh(to)}. ${workers} שום דבר לא הסתיים ושום דבר לא נשבר.`,
        open: !!openHours[key], more: `${x.yday ? 'השעות האלה שייכות לאתמול. ' : ''}אין אירוע רשום בשעות האלה.` })
      i = j; continue
    }
    const done = x.events.filter(e => e.t === 'done')
    const rank = { prob: 0, gap: 0, live: 1, ans: 2, wait: 3, done: 4 }
    const live = []   // the changes that went live at one deploy are one line
    for (const e of x.events.filter(y => y.t === 'live')) { const g = live.find(y => y.at === e.at); if (g) g.items.push(e); else live.push({ ...e, items: [e] }) }
    const list = [...x.events.filter(e => e.t !== 'done' && e.t !== 'live'), ...live, ...(done.length ? [done[0]] : [])].sort((a, c) => rank[a.t] - rank[c.t])
    const isOpen = key in openHours ? !!openHours[key] : !!x.now
    rows.push({ type: 'hour', key, hours: [key], time: hh(x.h), yday: !!x.yday, now: !!x.now, below: !!x.below, squares: squares(x), cap: x.run == null ? 'לא נמדד' : x.sug == null ? String(x.run) : `${x.run} מתוך ${x.sug}`,
      events: list.map(e => eventLine(e, done)), open: isOpen, sentence: isOpen ? hourSentence(x) : null, blocks: isOpen ? list.map(e => eventDetail(e, done)) : [] })
  }
  return { title, hint, legend, chips, rows, note: '' }
}

const AREA_ST = { working: { t: 'בעבודה', tone: 'run' }, waits_for_you: { t: 'מחכה לך', tone: 'need' }, blocked: { t: 'חסומה', tone: 'bad' } }
function tableSec(b, ui, showTopics) {
  const title = 'מצב לפי תת-פרויקט', hint = 'לחיצה על שורה פותחת את רשימת המשימות'
  const head = [{ t: ['פתוחות'] }, { t: ['בעבודה'], sq: 'run' }, { t: ['מחכות', 'לך'], sq: 'need' }, { t: ['חסומות'], sq: 'bad' }, { t: ['היום'], mark: '✓' }, { t: ['7 ימים'], mark: '✓' }]
  const legend = [{ sq: 'run', t: 'בעבודה' }, { sq: 'need', t: 'מחכות לך' }, { sq: 'badfill', t: 'חסומות' }, { sq: 'dim', t: 'שאר הפתוחות' }]
  const topics = showTopics && Array.isArray(b.topics) ? b.topics.filter(x => x && typeof x.title === 'string') : []
  const A = b.areas && Array.isArray(b.areas.rows) ? b.areas : null
  const topicRow = x => ({ name: x.title, status: String(x.status || 'אין סטטוס'), tone: x.stale || !x.status ? 'mute' : x.tone === 'need' ? 'need' : x.tone === 'stuck' ? 'bad' : 'text', url: link(x.url) })
  if (!A) return { title, hint, head, legend, rows: [], total: null, note: 'אין נתוני תת-פרויקטים', extra: topics.map(topicRow) }
  const why = new Map()
  const P = (b.work && b.work.parts) || {}
  for (const k of Object.keys(P)) for (const it of P[k].items || []) why.set(it.n, it.why)
  for (const r of Array.isArray(b.running) ? b.running : []) why.set(r.n, (RUN_WORD[r.state] || RUN_WORD.running)[0])
  const max = Math.max(1, ...A.rows.map(r => r.open))
  const nums = r => [r.open, r.working, r.waits, r.blocked, r.done_24h, r.done_7d]
  const used = new Set()
  const row = (r, parent) => {
    const id = parent ? `${parent}/${r.key}` : r.key
    const open = parent ? !!(ui && ui.sub === id) : !!(ui && ui.area === r.key)
    const topic = parent ? null : topics.find(t => t.id === r.key || t.title === r.name)
    if (topic) used.add(topic)
    const [, nm, small = ''] = String(r.name).match(/^(.*?)(?:\s*\((.*)\))?$/) || [null, r.name]
    const o = { key: r.key, id, sub: !!parent, name: nm, small, nums: nums(r), bar: { width: r.open / max, work: r.working, you: r.waits, blocked: r.blocked, rest: Math.max(0, r.open - r.working - r.waits - r.blocked) },
      untagged: r.key === 'none', open, status: topic && open ? topicRow(topic) : null, items: [], subs: [], note: '', goal: '', more: '', link: null }
    if (!open) return o
    if (o.untagged) o.note = 'משימות שעוד לא קיבלו תגית.'
    if (Array.isArray(r.goal)) o.goal = `צעדי היעד: ${r.goal[0]} מתוך ${r.goal[1]}`
    if (Array.isArray(r.subs) && r.subs.length) o.subs = r.subs.map(s => row(s, r.key))
    else {
      o.items = (r.items || []).filter(x => AREA_ST[x.part]).slice(0, 4).map(x => ({ st: AREA_ST[x.part], name: cutWord(x.title || 'שם לא שמור', 68), ref: `#${x.n}`, note: cutWord(why.get(x.n), 90) || (x.part === 'waits_for_you' ? 'מחכה לך' : x.part === 'blocked' ? 'הסיבה לא רשומה' : 'בעבודה'), url: issueUrl(b, x.n) }))
      const left = r.open - o.items.length
      o.more = left > 0 ? `ועוד ${left} פתוחות, מוכנות או לא בתור כרגע` : ''
    }
    const q = o.untagged ? '' : `?q=${encodeURIComponent(`is:issue is:open label:${parent ? `sub:${r.key}` : `area:${r.key}`}`)}`
    const all = link(b.repo_url ? `${b.repo_url}/issues${q}` : '')
    o.link = all ? { t: `כל ${r.open} המשימות`, url: all } : null
    return o
  }
  const rows = A.rows.map(r => row(r, ''))
  const total = { name: 'סך הכול', nums: A.rows.reduce((t, r) => nums(r).map((n, i) => t[i] + n), [0, 0, 0, 0, 0, 0]) }
  return { title, hint, head, legend, rows, total, note: A.partial ? `ספירת 7 הימים חלקית: יש נתונים רק מ-${dayOfTs(A.since)}` : '', extra: topics.filter(t => !used.has(t)).map(topicRow) }
}

function panelOf(b, now, ui, tiles) {
  const hidden = (ui && ui.hidden) || {}, open = (ui && ui.open) || {}
  const health = healthFold(b), needs = needsSec(b, now)
  const folds = [{ id: 'health', title: 'בריאות', ...health }, { id: 'tasks', title: 'כל המשימות', ...tasksFold(b) }, { id: 'budget', title: 'תקציב', ...budgetFold(b, !hidden.credit) }].map(f => ({ ...f, open: !!open[f.id] }))
  return { head: headOf(b, now), tiles: tileRow(b, tiles, needs, health), workers: workersSec(b, now), needs, laterOpen: !!open.later, folds, day: daySec(b, (ui && ui.hours) || {}), table: tableSec(b, ui, !hidden.topics) }
}

const ageMin = (now, at) => Math.round((now - at) / 60)

export function layout(board, now = Date.now() / 1000, ui = null) {
  const hidden = ui && ui.hidden && typeof ui.hidden === 'object' ? ui.hidden : {}
  const openUi = ui && ui.open && typeof ui.open === 'object' ? ui.open : {}
  const sections = FOLDS.map(([id, title]) => ({ id, title, shown: !hidden[id], mark: hidden[id] ? '' : '✓' }))
  const base = { header: { title: 'המפעל' }, tiles: [], strip: null, needs: null, working: null, bar: null, budget: null, health: null, areas: null, list: null, dialog: null, folds: [], sections, panel: null }
  const b = board && typeof board === 'object' && !Array.isArray(board) && isN(board.at) ? board : null
  if (!b) return { ...base, view: 'missing', headline: { text: 'עדיין אין נתוני לוח', tone: 'unknown' }, footer: { text: 'אין קובץ נתונים', tone: 'mute', icon: 'clock' } }
  if (now - b.at > STALE_S) {
    return { ...base, view: 'stale', headline: { text: 'נתוני הלוח ישנים', tone: 'unknown' },
      footer: { text: `${typeof b.at_local === 'string' ? `נתונים מ-${b.at_local}` : 'זמן הנתונים לא ידוע'}, בני ${ageMin(now, b.at)} דקות`, tone: 'need', icon: 'clock' } }
  }
  const V = { tiles: tilesOf(b, now), strip: stripOf(b, now), needs: needsOf(b, now), working: workingOf(b, now), bar: barOf(b, now), budget: budgetOf(b, now), health: healthOf(b, now), areas: areasOf(b, now, ui ? ui.area : null) }
  const bodies = foldBodies(b)
  const first = (Array.isArray(b.owner_qs) ? b.owner_qs : []).map((q, i) => (q.todo ? null : refOf(q, i))).filter(r => r != null).slice(0, 1)   // #3726: the first QUESTION (a step has no dialog)
  V.tiles = V.tiles.map(x => x.key === 'needs' && first.length ? { ...x, dialog: first[0] } : x)   // #3409: the Needs you tile opens the first question
  const folds = FOLDS.filter(([id]) => !hidden[id]).map(([id, title]) => ({ id, title, summary: bodies[id][0], body: bodies[id][1], open: id in openUi ? !!openUi[id] : !!DEFAULT_OPEN[id] }))
  const openTile = ui && typeof ui.tile === 'string' ? V.tiles.find(x => x.key === ui.tile && x.opens) : null
  const dataAt = typeof b.at_local === 'string' ? `נתונים ${b.at_local}` : 'זמן הנתונים לא ידוע'
  return { ...base, ...V, panel: panelOf(b, now, ui, V.tiles), view: 'fresh', header: { title: 'המפעל', fresh: `${dataAt}, ${freshness(b, now)}` }, headline: null, folds,
    list: openTile ? { key: openTile.key, title: openTile.label, rows: listOf(openTile.key, V, b, now) } : null, dialog: dialogOf(b, now, ui ? ui.dialog : null), footer: null }
}
