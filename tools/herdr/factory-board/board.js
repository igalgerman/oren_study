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

// ---- #3954: the redesigned blocks (board.py `redesign`, from board_day.py). Each says in words what it does not know.
const minutesHe = m => { const h = Math.floor(m / 60), r = m % 60, hs = h === 1 ? 'שעה' : h === 2 ? 'שעתיים' : h ? `${h} שעות` : ''; return !h ? plh(r, 'דקה', 'דקות') : r ? `${hs} ו-${plh(r, 'דקה', 'דקות')}` : hs }
function nowOf(b, now, working) {
  const W = b.redesign && b.redesign.workers, at = b.input_at && b.input_at.lanes, D = b.redesign && b.redesign.day
  if (!W) return null
  const known = isN(W.running) && isN(W.allowed)
  const pillText = !known ? 'לא ידוע' : W.under ? plh(W.under, 'חסר עובד אחד', 'עובדים חסרים') : W.over ? plh(W.over, 'אחד יותר מהמומלץ', 'יותר מהמומלץ') : 'כמו המומלץ'
  const below = D && D.below ? D.below : null
  return {
    title: 'עובדים עכשיו', num: known ? String(W.running) : 'אין נתון', sub: known ? `רצים, מתוך ${W.allowed} מומלצים` : 'אין ספירה של העובדים',
    run: known ? Math.min(W.running, 8) : 0, miss: known ? Math.min(W.under, 8 - Math.min(W.running, 8)) : 0,
    pill: pill(pillText, !known ? 'unknown' : W.under ? 'stuck' : W.over ? 'need' : 'run', hov(now, at, pillText)),
    rows: working.rows,
    missing: W.under ? { text: working.why ? working.why.text : 'למה אין עוד: הסיבה לא ידועה.', meta: W.missing_since ? `מאז ${W.missing_since}` : '' } : null,
    over: W.why_over || '', why: W.why_suggested || (working.why ? working.why.text : ''),
    below: below ? (below.minutes ? `היום מתחת למומלץ: ${minutesHe(below.minutes)}, ב-${plh(below.hours, 'שעה אחת', 'שעות שונות')}` : 'היום לא ירדנו מתחת למומלץ') : 'אין נתונים על היום',
    hover: hov(now, at, 'העובדים שרצים מול המספר המומלץ') }
}

function groupsOf(b, now, needs) {
  const at = b.input_at && b.input_at.github, qs = Array.isArray(b.owner_qs) ? b.owner_qs : null, S = b.redesign && b.redesign.steps
  if (!qs || !isN(b.owner_q)) return { title: 'דורש אותך', count: null, sub: '', decide: [], todo: [], later: [], note: seg('אין נתוני שאלות', 'unknown'), hover: hov(now, null, 'אין נתון על שאלות פתוחות') }
  const decide = qs.map((x, i) => [x, i]).filter(([x]) => !x.todo).map(([x, i]) => {
    const merge = !!x.merge, W = x.why && typeof x.why === 'object' ? x.why : {}
    const [first] = String(x.text || '').split('\n'), [, opts] = splitOptions(first), rec = opts.find(o => REC_MARK.test(o))
    const meta = [waitText(now, x.since), W.blocks && W.blocks.n > 0 ? `${plh(W.blocks.n, 'משימה אחת מחכה', 'משימות מחכות')} לזה` : '', rec ? `ההמלצה: ${cut(rec.replace(REC_MARK, ' ').trim(), 40)}` : ''].filter(Boolean).join(' · ')
    return { kind: merge ? 'אישור מיזוג' : 'שאלה', text: rowTitle(x), meta, action: merge ? 'אשר' : 'ענה', url: link(x.console) || link(x.url), dialog: refOf(x, i), hover: hov(now, at, merge ? 'אישור מיזוג' : 'שאלה', meta) }
  })
  const steps = S ? S.do : qs.filter(x => x.todo).map(x => ({ title: x.text, at: x.since }))
  const todo = steps.map(x => ({ text: x.title, waits: x.waits || 'לא רשום מה מחכה לזה', minutes: 'לא רשום', age: waitText(now, x.at), cmd: x.cmd || '', url: link(x.url), hover: hov(now, at, 'צעד שרק אתה יכול לעשות', waitText(now, x.at)) }))
  const later = S ? S.later.map(x => ({ text: x.title, dep: `מחכה ל: ${x.dep}`, url: link(x.url) })) : []
  // the count is the one of the tile (#3726); the two group sizes are said only when they add up to it
  const count = b.owner_q, shown = decide.length + todo.length
  return { title: 'דורש אותך', count, sub: shown === count ? `${decide.length} להחליט ועוד ${todo.length} לעשות עכשיו` : '', decide, todo, later, note: count ? null : seg('שום דבר לא מחכה לך', 'done'),
    more: count > shown ? `ועוד ${count - shown}` : '', oneByOne: needs.oneByOne,
    hover: hov(now, at, 'להחליט ולעשות עכשיו נספרים, אחר כך לא') }
}

function summariesOf(b, V) {
  const bad = V.health.rows.filter(r => r.tone === 'stuck').length, unknown = V.health.rows.filter(r => r.tone === 'unknown').length
  const first = V.health.rows.find(r => r.tone === 'stuck')
  const healthS = !V.health.rows.length ? seg('אין נתוני בריאות', 'unknown') : bad ? seg(`${plh(bad, 'בעיה אחת', 'בעיות')}: ${first.text}${first.who ? ` · מטפל: ${first.who}` : ''}`, 'stuck') : unknown ? seg(plh(unknown, 'בדיקה אחת בלי נתון', 'בדיקות בלי נתון'), 'unknown') : seg('הכול תקין', 'done')
  const W = b.work && b.work.parts, cn = b.counts || {}
  const tasksS = seg(W ? `${b.work.total} פתוחות · ${isN(cn.can_start) ? cn.can_start : W.can_start.n} מוכנות להתחיל` : 'אין נתוני משימות', W ? 'mute' : 'unknown')
  const u = b.usage || {}, C = b.credit && b.credit.pace
  const budgetS = seg([isN(u.week) ? `נוצלו ${Math.round(u.week)}% מהשבוע` : 'השבוע: אין קריאה', C && isN(C.left) ? `קרדיט API: נשארו $${Math.round(C.left)}` : ''].filter(Boolean).join(' · '), isN(u.week) ? 'mute' : 'unknown')
  return { health: healthS, tasks: tasksS, budget: budgetS, healthBad: bad + unknown }
}

function healthWho(b, health) {
  const who = (b.redesign && b.redesign.health_who) || {}, Hr = Array.isArray(b.health) ? b.health : []
  const rows = health.rows.map(r => { const src = Hr.find(x => x.label === r.text), w = src && who[src.key]
    return w ? { ...r, who: w.who, reason: src.text, meta: [`מטפל: ${w.who}`, src.state === 'unknown' || !src.since_local ? '' : `מאז ${src.since_local}`, `צפוי: ${w.expected}`].filter(Boolean).join(' · ') } : r })
  return { ...health, rows }
}

const EV_HEAD = { done: 'הסתיימה', live: 'עלה למשחק', prob: '', gap: '', ans: 'ענית', wait: 'מחכה לך' }
function timelineOf(b, now, openHour) {
  const D = b.redesign && b.redesign.day, title = 'היום, שעה אחר שעה'
  if (!D || !Array.isArray(D.hours)) return { title, chips: [], rows: [], note: unk('אין יומן של היום'), hover: hov(now, null, 'אין יומן של היום') }
  const S = D.summary
  const chips = [['done', S.done, 'הסתיימו', 'done'], ['live', S.live, 'עדכוני משחק', 'run'], ['prob', S.prob, 'בעיות', 'stuck'], ['ans', S.ans, 'תשובות שלך', 'need'], ['wait', S.wait, 'מחכות לך מהיום', 'need']].map(([t, n, label, tone]) => ({ t, text: `${n} ${label}`, tone: n ? tone : 'mute' }))
  const hhmm = h => `${String(h).padStart(2, '0')}:00`
  const quiet = x => !x.events.length && !x.below
  const rows = []
  for (const x of D.hours) {   // newest first; a run of quiet hours is one row
    const last = rows[rows.length - 1]
    if (quiet(x) && !x.now) { if (last && last.quiet) { last.from = x.h; last.n++; last.text = `${last.n} שעות שקטות, מ-${hhmm(last.from)} עד ${hhmm(last.to)}` } else rows.push({ quiet: true, h: x.h, from: x.h, to: x.h + 1, n: 1, text: `${hhmm(x.h)}: שעה שקטה` }); continue }
    const done = x.events.filter(e => e.t === 'done'), rest = x.events.filter(e => e.t !== 'done')
    const open = openHour === x.h
    const lines = [...rest.map(e => ({ t: e.t, tone: e.t === 'prob' ? 'stuck' : e.t === 'gap' ? 'mute' : e.t === 'live' ? 'run' : e.t === 'done' ? 'done' : 'need', text: EV_HEAD[e.t] ? `${EV_HEAD[e.t]}: ${e.title}` : e.title })),
      ...(done.length ? [{ t: 'done', tone: 'done', text: `${plh(done.length, 'משימה אחת הסתיימה', 'הסתיימו')}: ${done.slice(0, 2).map(e => cut(e.title, 34)).join(' · ')}${done.length > 2 ? ` · ועוד ${done.length - 2}` : ''}` }] : [])]
    const detail = !open ? [] : x.events.map(e => ({ text: `${e.t === 'prob' || e.t === 'gap' ? '' : `${e.at} `}${EV_HEAD[e.t] ? `${EV_HEAD[e.t]}: ` : ''}${e.title}${e.why ? `. הסיבה: ${e.why}` : ''}${e.n ? ` · #${e.n}` : ''}`, url: link(e.url), tone: e.t === 'prob' ? 'stuck' : 'plain' }))
    rows.push({ quiet: false, h: x.h, time: hhmm(x.h), now: !!x.now, below: !!x.below, run: Math.min(x.run || 0, 6), miss: x.below ? Math.min(Math.max(0, (x.sug || 0) - (x.run || 0)), 6) : 0, unknown: x.run == null, cap: x.cap,
      lines: lines.slice(0, 4), more: lines.length > 4 ? `ועוד ${lines.length - 4}` : '', open, detail })
  }
  return { title, chips, rows, note: null, hover: hov(now, b.at, 'החדש למעלה, לחיצה על שורה פותחת פרטים') }
}

function tableOf(b, areas) {
  const A = b.areas && Array.isArray(b.areas.rows) ? b.areas.rows : null
  if (!A) return { ...areas, head: [], rows: [], total: null }
  const max = Math.max(1, ...A.map(r => r.open))
  const cells = r => [{ text: String(r.open), tone: 'plain' }, { text: String(r.working), tone: r.working ? 'run' : 'dim' }, { text: String(r.waits), tone: r.waits ? 'need' : 'dim' }, { text: String(r.blocked), tone: r.blocked ? 'stuck' : 'dim' },
    { text: String(r.done_24h), tone: r.done_24h ? 'done' : 'dim' }, { text: String(r.done_7d), tone: r.done_7d ? 'done' : 'dim' }]
  const sum = k => A.reduce((n, r) => n + r[k], 0)
  return { ...areas, head: ['פתוח', 'רץ', 'לך', 'חסום', 'יום', 'שבוע'],   // short: a column is about five letters wide
    rows: areas.rows.map((o, i) => ({ ...o, cells: cells(A[i]), bar: { total: A[i].open / max, work: A[i].working, you: A[i].waits, blocked: A[i].blocked, rest: Math.max(0, A[i].open - A[i].working - A[i].waits - A[i].blocked) } })),
    total: { name: 'סך הכול', cells: cells(Object.fromEntries(['open', 'working', 'waits', 'blocked', 'done_24h', 'done_7d'].map(k => [k, sum(k)]))) } }
}

const ageMin = (now, at) => Math.round((now - at) / 60)

export function layout(board, now = Date.now() / 1000, ui = null) {
  const hidden = ui && ui.hidden && typeof ui.hidden === 'object' ? ui.hidden : {}
  const openUi = ui && ui.open && typeof ui.open === 'object' ? ui.open : {}
  const sections = FOLDS.map(([id, title]) => ({ id, title, shown: !hidden[id], mark: hidden[id] ? '' : '✓' }))
  const base = { header: { title: 'המפעל' }, tiles: [], strip: null, needs: null, working: null, bar: null, budget: null, health: null, areas: null, list: null, dialog: null, folds: [], sections }
  const b = board && typeof board === 'object' && !Array.isArray(board) && isN(board.at) ? board : null
  if (!b) return { ...base, view: 'missing', headline: { text: 'עדיין אין נתוני לוח', tone: 'unknown' }, footer: { text: 'אין קובץ נתונים', tone: 'mute', icon: 'clock' } }
  if (now - b.at > STALE_S) {
    return { ...base, view: 'stale', headline: { text: 'נתוני הלוח ישנים', tone: 'unknown' },
      footer: { text: `${typeof b.at_local === 'string' ? `נתונים מ-${b.at_local}` : 'זמן הנתונים לא ידוע'}, בני ${ageMin(now, b.at)} דקות`, tone: 'need', icon: 'clock' } }
  }
  const V = { tiles: tilesOf(b, now), strip: stripOf(b, now), needs: needsOf(b, now), working: workingOf(b, now), bar: barOf(b, now), budget: budgetOf(b, now), health: healthOf(b, now), areas: areasOf(b, now, ui ? ui.area : null) }
  V.health = healthWho(b, V.health)
  V.table = tableOf(b, V.areas)
  V.now = nowOf(b, now, V.working)
  V.groups = groupsOf(b, now, V.needs)
  V.timeline = timelineOf(b, now, ui && isN(ui.hour) ? ui.hour : null)
  V.summaries = summariesOf(b, V)
  const bodies = foldBodies(b)
  const first = (Array.isArray(b.owner_qs) ? b.owner_qs : []).map((q, i) => (q.todo ? null : refOf(q, i))).filter(r => r != null).slice(0, 1)   // #3726: the first QUESTION (a step has no dialog)
  V.tiles = V.tiles.map(x => x.key === 'needs' && first.length ? { ...x, dialog: first[0] } : x)   // #3409: the Needs you tile opens the first question
  const folds = FOLDS.filter(([id]) => !hidden[id]).map(([id, title]) => ({ id, title, summary: bodies[id][0], body: bodies[id][1], open: id in openUi ? !!openUi[id] : !!DEFAULT_OPEN[id] }))
  const openTile = ui && typeof ui.tile === 'string' ? V.tiles.find(x => x.key === ui.tile && x.opens) : null
  const dataAt = typeof b.at_local === 'string' ? `נתונים ${b.at_local}` : 'זמן הנתונים לא ידוע'
  return { ...base, ...V, view: 'fresh', header: { title: 'המפעל', fresh: `${dataAt}, ${freshness(b, now)}` }, headline: null, folds,
    list: openTile ? { key: openTile.key, title: openTile.label, rows: listOf(openTile.key, V, b, now) } : null, dialog: dialogOf(b, now, ui ? ui.dialog : null), footer: null }
}
