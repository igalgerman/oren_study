// factory board (#1119, #1233, #3954): read-only. layout(board, now, ui) is PURE: `panel` is the approved mockup, section by section, as data (text + a tone);
// main.js (the herdr-app view) only draws it. Reads board.json (local file, written by board.py).
// Screen (top to bottom): header, six numbers, the server line (a server's board only), the open tasks in three lines, workers now with the 24 h strip, Needs you, the folded health / budget lines, today hour by hour, the sub-project table.
// null / missing / older than STALE_S = unknown: said in WORDS, never green or red; a stale board shows no old numbers.
// Links (#1233): `url` only when it is an https address; main.js draws it as a Link. Nothing here raises a toast, a sound or a window.
// Tones: need (amber) | run (blue) | done (green) | stuck / bad (red) | quiet (grey pill) | unknown | text | mute | dim.
export const STALE_S = 600

// #3470: herdr's text drawing does no bidi reordering, so the view orders Hebrew for display itself (right-to-left paragraph).
// Words with Hebrew letters are 'H', words with Latin letters or digits only are 'L' (kept as they are), a neutral word (/ , -> ...) between two L words is L, else H.
// The runs are laid out in reverse order; an H run is mirrored as a whole (word order + letters, brackets left as they are: herdr mirrors them, #3474; a vowel mark stays with its letter).
const flipH = (t) => { const cl = []; for (const c of t) { const u = c.charCodeAt(0); if (u >= 0x591 && u <= 0x5C7 && cl.length) cl[cl.length - 1] += c; else cl.push(c) }   // #3591: a code compare, not a regex per letter
  return cl.reverse().join('').replace(BRACKET, c => MIRROR[c]) }   // #3954: a reversed run swaps its brackets; visual() then keeps herdr from mirroring them again
const BRACKET = /[()\[\]]/g, MIRROR = { '(': ')', ')': '(', '[': ']', ']': '[' }, LRM = '\u200E'
const more = (t, o, c) => t.split(o).length > t.split(c).length
// A word with Hebrew letters is split into Hebrew pieces and number / Latin pieces (כ-$19 -> 'כ-' + '$19'), so the number keeps its reading order (#3470 review).
const LATIN_PIECE = /[$#]?[0-9A-Za-z]+(?:[.,:\/%-][0-9A-Za-z]+)*%?/g
// #3561: the view draws every text through visual() on each render; a long free text (a writer's why_no_more, a hover) must not use up the render time.
// So visual() cuts its input at MAX_VISUAL characters (an ellipsis marks the cut) and is linear in its length.
// #3591: the host stops a render script that runs too long ('interrupted'); the strip alone draws ~100 hover texts per render, each split into words and tested with several regexes.
// So the work is remembered: the finished display text per text (TEXTS) and the word classification per word (WORDS: a word like 'גיל' is classified once, not on every render).
// Both caches are cleared whole when they reach CACHE_MAX entries (a day's texts are far fewer; #3588 first cached the finished text, #3591 added the word cache and a code compare in flipH).
const MAX_VISUAL = 400, CACHE_MAX = 2000
const TEXTS = new Map(), WORDS = new Map()
const HEB = /[\u0590-\u05FF]/, SPACES = /\s+/, PUNCT_END = /[A-Za-z0-9%)\]][,.:;!?]+$/, LATIN_ANY = /[A-Za-z0-9]/
export const clip = (text) => { const t = String(text == null ? '' : text); return t.length > MAX_VISUAL ? t.slice(0, MAX_VISUAL - 1) + '…' : t }
export const visualStats = { computed: 0, get size() { return TEXTS.size }, clear() { TEXTS.clear(); WORDS.clear(); TIPS.clear() } }   // read by the tests (#3588); clear() = the caches were lost
// #3954: a hover is wrapped to short lines (herdr wraps a long Hebrew line in the wrong order); the finished hover is cached, so a repeat render does no work
const TIPS = new Map()
export const isTipCached = (text) => TIPS.has(text)
export function tipText(text, max = 48) {
  let out = TIPS.get(text)
  if (out === undefined) { if (TIPS.size >= 2000) TIPS.clear(); out = wrapHe(clip(text), max).map(visual).join('\n'); TIPS.set(text, out) }
  return out
}
// the items of one word: { t, k: 'H' | 'L' | 'N', glue: no space before it }; they depend only on the word and on whether the line has Hebrew
function wordItems(w, hebrew) {
  const key = (hebrew ? '1' : '0') + w
  let r = WORDS.get(key)
  if (r) return r
  r = []
  if (!HEB.test(w)) {
    // #3404 / #3954: in a Hebrew line, the punctuation after a number and a bracket whose partner is in another word are their own pieces
    let core = w
    const head = [], tail = []
    while (hebrew && core.length > 1 && (core[0] === '(' && more(core, '(', ')') || core[0] === '[' && more(core, '[', ']'))) { head.push({ t: core[0], k: 'N' }); core = core.slice(1) }
    while (hebrew && core.length > 1) {
      const c = core[core.length - 1]
      if (c === ')' && more(core, ')', '(') || c === ']' && more(core, ']', '[')) tail.unshift({ t: c, k: 'N' }); else if (PUNCT_END.test(core)) tail.unshift({ t: c, k: 'N' }); else break
      core = core.slice(0, -1)
    }
    for (const x of [...head, { t: core, k: LATIN_ANY.test(core) ? 'L' : 'N' }, ...tail]) r.push({ t: x.t, k: x.k, glue: r.length > 0 })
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
  const t = clip(text).replace(/\u200E/g, '')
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
  if (hebrew) out = out.replace(BRACKET, c => LRM + c + LRM)   // #3954: a bracket between two left-to-right marks is drawn as it is
  if (TEXTS.size >= CACHE_MAX) TEXTS.clear()
  TEXTS.set(t, out)
  return out
}

const isN = x => typeof x === 'number' && Number.isFinite(x)
const plh = (n, one, many) => n === 1 ? one : `${n} ${many}`
const link = u => typeof u === 'string' && u.startsWith('https://') ? u : null
const cut = (s, n) => { s = String(s || '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1) + '…' : s }
// #3591: a long title is cut at a word, not in the middle of one ('would pus…')
const cutWord = (s, n) => { s = String(s || '').replace(/\s+/g, ' ').trim(); if (s.length <= n) return s; const h = s.slice(0, n - 1), i = h.lastIndexOf(' '); return (i > n / 2 ? h.slice(0, i) : h) + '…' }
const nameOf = (n, title, max = 40) => `${cutWord(title, max) || 'שם לא שמור'} (#${n})`
const issueUrl = (b, n) => link(b && typeof b.repo_url === 'string' && b.repo_url ? `${b.repo_url}/issues/${n}` : '')
const day = d => `${+d.slice(8, 10)}.${+d.slice(5, 7)}`

// the two hide switches of the menu (their ids are what herdr remembers): the topics' status words in the table, the paid checks in the budget line
const SWITCHES = [['topics', 'המצב במילים של הנושאים'], ['credit', 'הבדיקות בתשלום בתקציב']]
const LANE_HE = { on: 'פועלות', off: 'כבויות', 'not built': 'לא נבנה', 'credit used up': 'הקרדיט נגמר', 'key problem': 'בעיית מפתח' }
const LANE_WHY_HE = { 'not built': 'מסלול הבדיקות (#1460) עוד לא ברץ', off: 'כבוי בהגדרות, או שהטעינה האוטומטית לא אושרה ככבויה', 'key problem': 'קובץ המפתח חסר, פג, בוטל או לא תקין', 'credit used up': 'הבדיקות רצות על התוכנית עד המענק הבא' }
const REVIEW_HE = { ok: 'תקינה', unread: 'לא נקראה' }
const laneHe = x => LANE_HE[x] || x
// #3954: the view reorders each string for right-to-left, so a line herdr wraps itself puts the first words on the SECOND line. Lines are therefore broken here, on the logical text.
export function wrapHe(text, max) {
  const out = []
  for (const w of String(text == null ? '' : text).split(/\s+/).filter(Boolean)) {
    const last = out[out.length - 1]
    if (last !== undefined && last.length + 1 + w.length <= max) out[out.length - 1] = `${last} ${w}`; else out.push(w)
  }
  return out.length ? out : ['']
}
// #3954: the lines of a text in `px` pixels, by the real widths of Segoe UI (per mille of the size: ASCII from the space, then the Hebrew letters)
const widths = s => s.split(' ').map(Number)
const W_REG = widths('274 284 392 591 539 818 800 230 302 302 417 684 217 400 217 390 539 539 539 539 539 539 539 539 539 539 217 217 684 684 684 448 955 645 573 619 701 506 488 686 710 266 357 580 471 898 748 754 560 754 598 531 524 687 621 934 590 553 570 302 379 302 684 415 268 509 588 462 589 523 313 589 566 242 242 497 242 861 566 586 588 589 348 424 339 566 479 723 459 484 452 302 239 302 684 637 570 438 481 678 268 337 674 681 268 559 545 551 694 674 268 399 676 605 611 631 565 585 664 559 785 726')
const W_BOLD = widths('275 304 438 591 555 840 715 258 332 332 434 694 241 402 241 414 555 402 555 555 576 555 558 536 555 558 241 241 694 694 694 444 955 671 604 621 717 518 502 697 735 292 396 611 489 924 767 756 584 756 623 544 552 703 642 966 619 577 587 332 405 332 694 415 289 522 603 470 603 531 345 603 582 261 261 525 261 886 584 597 603 603 370 431 361 584 507 756 501 508 464 332 278 332 694 658 601 463 526 670 275 342 677 701 275 564 581 568 696 686 278 405 706 605 636 655 574 605 661 556 791 732')
export function textPx(text, size, bold) {
  const t = bold ? W_BOLD : W_REG
  let n = 0
  for (const c of String(text)) { const u = c.charCodeAt(0); n += u >= 32 && u < 127 ? t[u - 32] : u >= 0x5D0 && u <= 0x5EA ? t[u - 0x5D0 + 95] : u >= 0x591 && u <= 0x5C7 || u === 0x200E ? 0 : 600 }
  return n * size / 1000
}
export function wrapPx(text, px, size, bold) {
  const out = [], space = textPx(' ', size, bold)
  let used = 0
  for (const w of String(text == null ? '' : text).split(/\s+/).filter(Boolean)) {
    const len = textPx(w, size, bold)
    if (out.length && used + space + len <= px) { out[out.length - 1] += ` ${w}`; used += space + len } else { out.push(w); used = len }
  }
  return out.length ? out : ['']
}
// ---- ages: a number says how old it is (#3398, #3404)
const INPUTS = ['lanes', 'usage', 'github', 'ci']   // the sources whose oldest read the header names
export const ageHe = s => s < 90 ? `לפני ${Math.max(0, Math.round(s))} שניות` : s < 5400 ? `לפני ${Math.round(s / 60)} דקות` : `לפני ${Math.round(s / 3600)} שעות`
const ageOf = (now, at) => isN(at) ? `גיל הנתון: ${ageHe(Math.max(0, now - at))}` : 'גיל הנתון לא ידוע'
const hov = (now, at, ...parts) => [...parts.filter(Boolean).map(s => String(s).replace(/[.\s]+$/, '')), ageOf(now, at)].join('. ') + '.'
// the six numbers, from the ONE snapshot (board.py `tiles`: value + why + source time). Hover = the why + the age of the number. The line under a fresh number is tileRow's.
const TILE_DEF = [['needs_you', 'needs', 'דורש אותך'], ['workers', 'workers', 'עובדים'], ['can_start', 'start', 'אפשר להתחיל'],
  ['done_today', 'done', 'מוזגו היום'], ['health', 'health', 'בריאות'], ['week', 'week', 'שבוע']]
// #3602 (owner 12 Dec): a tile never says 'no data' while it ever had a value. A tile whose source is old shows its LAST value in the grey 'mute' tone with its age
// (`stale`: the value is kept, or `last` on an unknown tile); 'אין נתון' only when there never was a value.
// #5060: GitHub could not be read for a while: the numbers that come from it say "stale since HH:MM" instead of looking live
const gitStale = (b, now) => { const at = b.input_at && b.input_at.github; return isN(at) && now - at > STALE_S ? (typeof b.gh_at_local === 'string' && b.gh_at_local ? b.gh_at_local : new Date(at * 1000).toTimeString().slice(0, 5)) : null }
function tilesOf(b, now) {
  const stale = gitStale(b, now)
  const by = new Map((Array.isArray(b.tiles) ? b.tiles : []).map(x => [x.key, x]))
  const cn = b.counts || {}
  return TILE_DEF.map(([src, key, label]) => {
    const t = by.get(src)
    const last = t && t.unknown && t.last && t.last.value != null && isN(t.last.at) ? t.last : null
    const known = t && !t.unknown && t.value != null
    const old = known ? t.stale === true || (isN(t.at) && now - t.at > 900) : !!last      // a stale value, or the last value of an unknown tile
    const s = known ? t : last ? { ...t, ...last, unknown: false } : null
    const o = { key, label, value: 'אין נתון', tone: 'unknown', sub: '', hover: hov(now, t && t.at, t ? t.why : `${label}: אין נתון בתמונת המצב`) }
    if (!s) return { ...o, sub: t && t.at_local ? `מאז ${t.at_local}` : '' }   // #3591: say since when the number is unknown (the why is in the hover)
    const v = s.value
    let r
    if (key === 'needs') { const nq = known && !old && Array.isArray(b.owner_qs) ? b.owner_qs.length : v; r = { ...o, value: String(nq), tone: nq > 0 ? 'need' : 'plain' } }   // #5060: the number is the rows
    else if (key === 'workers') r = { ...o, value: !old && isN(cn.working) && isN(cn.allowed) ? String(cn.working + extraOf(b)) : String(v).replace(/^(≈?)(\d+) מתוך \d+(?: ועוד (\d+) .*)?$/, (_, e, a, x) => `${e}${Number(a) + Number(x || 0)}`), tone: 'run' }   // #6734: ONE number, every row that uses a worker (#5068: in the lanes and outside them); the recommended number is in the line under it
    else if (key === 'start') r = { ...o, value: String(v), tone: v > 0 ? 'done' : 'plain' }
    else if (key === 'done') r = { ...o, value: String(v), tone: 'done' }
    else if (key === 'health') r = typeof v === 'number' ? { ...o, value: String(v), tone: 'stuck' } : { ...o, value: 'תקין', tone: 'done' }
    else r = { ...o, value: `${v}%`, tone: 'plain' }   // the week is never red (#1116)
    if (stale && ['needs', 'start', 'done'].includes(key) && !old) return { ...r, tone: 'mute', sub: `ישן מאז ${stale}`, hover: hov(now, s.at, s.why, `GitHub לא נקרא מאז ${stale}: המספר אולי לא עדכני`) }
    if (!old) return r
    const age = ageHe(Math.max(0, now - s.at))
    return { ...r, tone: 'mute', sub: age, hover: hov(now, s.at, s.why, `הנתון ישן: זה הערך האחרון שנקרא, ${age}`) }
  })
}

// the question rows and the dialog
const waitText = (now, at) => isN(at) ? `מחכה ${ageHe(Math.max(0, now - at)).replace('לפני ', '')}` : 'לא ידוע כמה זמן מחכה'
const hexy = l => /[0-9a-f]{12,}/i.test(l)   // a line holding a long hash is never shown
const clean = l => String(l).replace(/https?:\/\/\S+/g, '').trim()
function rowTitle(x) {   // the one line of a question (the row and the dialog title)
  const w = String(x.window || ''), nn = (w.match(/#?(\d+)$/) || [])[1]
  const first = String(x.text || '').split(/\n/).find(l => l.trim() && !hexy(l)) || ''
  return x.merge ? `אישור מיזוג ל-${nn ? nameOf(nn, x.title) : cut(x.title, 40) || 'משימה'}` : cut(clean(first), 60) || (nn ? `שאלה על #${nn}` : 'שאלה מחכה')
}
const refOf = (q, i) => typeof q.key === 'string' && q.key ? q.key : i   // the dialog follows the card (its key); a card with no key is followed by its place
// a running task's state in words
const RUN_WORD = { running: ['בונה', 'run'], review: ['בביקורת', 'run'], ci: ['מחכה לבדיקות', 'quiet'], merging: ['ממזג', 'done'], owner: ['מחכה לאישור שלך', 'need'], draft: ['טיוטה', 'quiet'],
  waiting: ['מחכה לך', 'need'], blocked: ['חסומה', 'stuck'], conflict: ['התנגשות', 'stuck'], 'ci-red': ['הבדיקות נכשלו', 'stuck'] }
// the weekly reset day in Hebrew
const DAY_HE = { Sun: 'ראשון', Mon: 'שני', Tue: 'שלישי', Wed: 'רביעי', Thu: 'חמישי', Fri: 'שישי', Sat: 'שבת' }
const resetHe = t => typeof t === 'string' && t ? t.replace(/^[A-Za-z]{3}/, d => DAY_HE[d] || d) : ''
// health: the fixed list of five (the sixth, no worker while work waits, is the red mark of the strip)
const HEALTH_SHOWN = ['main_tests', 'deploy', 'this_pc', 'game_site', 'usage']
// The question dialog (#3409, FALLBACK: the parent-process proof of the issue's step 0 needs the owner's PC, so the panel only SHOWS the card).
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

const dayOfTs = t => { const d = new Date(t * 1000); return `${d.getDate()}.${d.getMonth() + 1}` }
// ---- #3954: the panel as the approved mockup draws it. One object per section; main.js only draws it.
// Nothing is invented: what no file records is said in words ('לא רשום', 'לא ידוע'); a number nobody counted stays unknown.
const minutesHe = m => { const h = Math.floor(m / 60), r = m % 60, hs = h === 1 ? 'שעה' : h === 2 ? 'שעתיים' : h ? `${h} שעות` : ''; return !h ? plh(r, 'דקה', 'דקות') : r ? `${hs} ו-${plh(r, 'דקה', 'דקות')}` : hs }
const two = n => String(n).padStart(2, '0')
const hh = h => `${two(h)}:00`
const ORDINAL = ['ראשון', 'שני', 'שלישי', 'רביעי', 'חמישי', 'שישי', 'שביעי', 'שמיני']
const dolr = x => `${Math.round(x)} דולר`
const cents = x => `${x.toFixed(2).replace(/\.00$/, '')} דולר`
const usdHe = t => String(t).replace(/\$(\d+(?:\.\d+)?)/g, '$1 דולר')
const dot = s => `${String(s).replace(/[.\s]+$/, '')}.`

function headOf(b, now) {
  const s = Math.max(0, now - b.at), at = b.input_at && typeof b.input_at === 'object' ? b.input_at : {}
  const ages = INPUTS.map(k => (isN(at[k]) ? Math.max(0, now - at[k]) : null)).filter(x => x != null)
  const max = ages.length ? Math.max(...ages) : null
  const ago = s < 60 ? 'עכשיו' : s < 120 ? 'לפני דקה' : `לפני ${Math.round(s / 60)} דקות`
  const gs = gitStale(b, now)   // #5060: GitHub could not be read: the header says since when
  const old = `${max == null ? 'גיל הנתונים לא ידוע' : `הנתון הישן ביותר: ${max < 90 ? 'בן דקה' : max < 5400 ? `בן ${Math.round(max / 60)} דקות` : `בן ${Math.round(max / 3600)} שעות`}`}${gs ? ` · GitHub ישן מאז ${gs}` : ''}`
  return { fresh: `${typeof b.at_local === 'string' ? `עודכן ב-${b.at_local}, ${ago}` : 'זמן העדכון לא ידוע'} · ${old}` }
}

// the six numbers as one row; a tap jumps to the section that explains it
const JUMP = { needs: 'needs', workers: 'workers', start: 'tasks', done: 'day', health: 'health', week: 'budget' }
// #4105/#4104: the owner's own workers that are really running (not finished, not parked), counted apart from the lane count
const ownBusy = b => (Array.isArray(b.running) ? b.running : []).filter(r => r && r.own && !r.waits).length   // the owner's own rows that use a worker (counts.extra counts these and held runs)
// #6734: the owner's running workers that are no row of `running` yet; outside the count, like counts.extra
const ownLoose = b => { const seen = new Set((Array.isArray(b.running) ? b.running : []).map(r => r.n)), done = new Set(Array.isArray(b.done) ? b.done : []); return ((b.owner_workers && b.owner_workers.rows) || []).filter(r => r && isN(r.issue) && r.state === 'running' && !seen.has(r.issue) && !done.has(r.issue)).length }
const extraOf = b => ((b.counts || {}).extra || 0) + ownLoose(b)
function tileRow(b, tiles, needs, health) {
  const W = b.redesign && b.redesign.workers, cn = b.counts || {}
  return tiles.map(t => {
    const stale = t.tone === 'mute'
    let sub = t.sub, value = t.value
    if (!stale && t.tone !== 'unknown') {
      if (t.key === 'needs') sub = needs.count ? `${needs.decide.length} להחליט, ${needs.todo.length} לעשות` : 'שום דבר לא מחכה'
      else if (t.key === 'workers') sub = !W ? 'רצים' : W.under ? `${plh(W.under, 'חסר אחד', 'חסרים')}: ${W.short}` : cn.allowed === 0 ? 'מומלץ: אפס' : `מומלץ: ${cn.allowed}`
      else if (t.key === 'start') sub = 'משימות מוכנות'
      else if (t.key === 'done') { const src = (b.tiles || []).find(x => x && x.key === 'done_today'), y = src && String(src.why || '').match(/אתמול (\d+)/); sub = y ? `אתמול ${y[1]}` : 'שינויים שנכנסו' }
      else if (t.key === 'health') { sub = health.bad ? `${plh(health.bad, 'בעיה אחת', 'בעיות')}${health.handled ? ', בטיפול' : ''}` : 'הכול תקין'; if (health.bad) value = String(health.bad); else if (t.tone === 'done') value = '0' }
      else if (t.key === 'week') sub = 'מהמכסה נוצלו'
    }
    // #6734: with an unread check there is no "fine", not even as a grey last value (#3602): the rows say which one was not read
    if (t.key === 'health' && health.unread && t.tone !== 'unknown') return { key: t.key, value: '?', label: t.label, sub: 'חלק מהבדיקות לא נקראו', tone: 'mute', to: JUMP[t.key], hover: `לא נקראו: ${health.unreadNames.join(', ')}.` }
    const extra = t.key === 'workers' && !stale && t.tone !== 'unknown' ? extraOf(b) : 0
    if (extra) { const mine = Math.min(extra, ownBusy(b) + ownLoose(b)); sub = `מומלץ: ${cn.allowed}, ועוד ${mine === extra ? `${mine} שלך` : mine ? `${extra} מחוץ לספירה, ${mine} מהן שלך` : `${extra} מחוץ לספירה`}` }   // owner 21 Dec: "what is the +1?"; review of 3984: 'שלך' only for the owner's own rows
    return { key: t.key, value, label: t.label, sub, tone: t.tone === 'plain' ? 'text' : t.tone, to: JUMP[t.key], hover: t.hover }
  })
}

// the last 24 hours, one column per hour, from the same hours as the day list: missing on top, ran below; an hour not fully measured is hatched
// #4104: what one hour says, by its minutes (never "0 of 1" for an hour that mostly worked); null when the hour has no minute data (older board)
// #4104: more ran than allowed: the peak extra and what it was (express and the owner's own counted apart; an old sample without the counts says nothing about them)
function overWords(x) {
  const n = x.over_n || 1, ex = isN(x.over_express) ? Math.min(x.over_express, n) : 0, ow = isN(x.over_owner) ? x.over_owner : 0   // only express can be the cause (capped at the excess); the owner's tasks run outside the count: in addition
  return `עד ${n} מעל המומלץ${ex ? `: ${plh(ex, 'עבודה דחופה אחת', 'עבודות דחופות')}` : ''}${ow ? `${ex ? '; ' : ': '}בנוסף ${plh(ow, 'עבודה אחת שלך', 'עבודות שלך')}` : ''}`
}
// A: the caption under the squares of a day-list row: short lines (the column is 58 px wide, about 10 characters at 11 px)
function capLines(x) {
  if (x.run == null) return ['לא נמדד']
  if (x.short_min == null && x.gap_min == null) return [x.sug == null ? String(x.run) : `${x.run} מתוך ${x.sug}`]
  const hole = Math.min(60, x.gap_min || 0), miss = Math.min(60 - hole, x.short_min || 0), all = Math.min(60 - hole - miss, x.run_min || 0), over = Math.min(all, x.over_min || 0)
  if (hole === 60) return ['לא נמדד']
  const l = [miss ? `${miss} ד׳ חסר` : '', over ? `${over} ד׳ מעל` : '', all - over ? (all === 60 ? 'רץ כל השעה' : `${all - over} ד׳ רץ`) : '', ...(hole ? ['לא נמדד', `${hole} ד׳`] : [])].filter(Boolean)
  return l.length ? l : ['אין עובדים']
}
function hourParts(x) {
  if (x.run == null) return ['לא נמדד']
  if (x.short_min == null && x.gap_min == null) return null
  const hole = Math.min(60, x.gap_min || 0), miss = Math.min(60 - hole, x.short_min || 0), run = Math.min(60 - hole - miss, x.run_min || 0)
  if (hole === 60) return ['לא נמדד']
  const over = Math.min(60 - hole - miss, x.over_min || 0)
  return [miss ? `${minutesHe(miss)} מתחת למומלץ` : '', run ? (run === 60 ? 'עובד רץ כל השעה' : `עובד רץ ${minutesHe(run)}`) : '', over ? `${minutesHe(over)} מעל המומלץ (${overWords(x)})` : '', !miss && !run ? 'אף עובד לא רץ ולא היה מומלץ' : '', hole ? `${minutesHe(hole)} לא נמדדו` : ''].filter(Boolean)
}
function stripBars(b, now) {
  const D = b.redesign && b.redesign.day, d = new Date(now * 1000); d.setMinutes(0, 0, 0)
  const first = d.getTime() / 1000 - 23 * 3600, midnight = new Date(now * 1000).setHours(0, 0, 0, 0) / 1000
  const hours = D && Array.isArray(D.hours) && D.hours.length ? [...D.hours].reverse()
    : []
  while (hours.length < 24) { const ts = hours.length ? hours[0].ts - 3600 : first + 23 * 3600; hours.unshift({ ts, h: new Date(ts * 1000).getHours(), yday: ts < midnight, now: !hours.length, run: null }) }   // always 24 columns: what is not known is hatched
  const bars = hours.map(x => {
    // #4104: the boxes follow the minutes of the log: red = short minutes, blue = minutes a worker ran, hatched = no reading, empty outline = measured, nothing recommended and nothing ran
    const unknown = x.run == null, hole = unknown ? 60 : Math.min(60, x.gap_min != null ? x.gap_min : x.gap ? 60 : 0)
    const miss = unknown ? 0 : Math.min(60 - hole, x.short_min || 0), ranAll = unknown ? 0 : Math.min(60 - hole - miss, x.run_min || 0), over = Math.min(ranAll, x.over_min || 0), run = ranAll - over, empty = 60 - hole - miss - ranAll
    const why = ((x.events || []).find(e => e.t === 'prob') || {}).why
    const parts = hourParts(x) || (x.run == null ? ['לא נמדד'] : x.sug == null ? [`רצו ${x.run}`] : [x.sug === 1 ? `${x.run} מתוך מומלץ אחד` : `${x.run} מתוך ${x.sug} מומלצים`])
    return { ts: String(x.ts), h: x.h, now: !!x.now, gap: hole === 60, hole, run, over, miss, empty, hover: `${x.yday ? 'אתמול ' : ''}${hh(x.h)}: ${parts.join(', ')}${miss && why ? ` · ${why}` : ''}` }
  })
  const n = bars.length
  const ticks = [{ at: 0, t: hours[0].yday ? 'אתמול' : hh(bars[0].h) }, ...bars.map((c, i) => ({ at: i, t: hh(c.h), h: c.h })).filter(x => x.h % 6 === 0 && x.at >= 3 && x.at <= n - 7).map(({ at, t }) => ({ at, t })), { at: n - 4, t: 'עכשיו', now: true }]
  return { bars, ticks: ticks.map((x, i) => ({ ...x, span: (i + 1 < ticks.length ? ticks[i + 1].at : n) - x.at })) }
}

// #5061 (minimal, no new tile or screen): one row per ENABLED provider in the budget fold (owner 21 Dec: the week % is not a worker; the week tile opens it), the provider + model + effort under a running row, and ONE line only while a provider move / stuck lasts
// the icon = herdr's own program icon (a path in herdr's home folder, drawn with image(); the same files herdr's agents list uses)
const PROV_ICON = { claude: 'icons/claude.svg', codex: 'icons/codex.svg', agy: 'icons/antigravity.svg', opencode: 'icons/opencode.svg' }, PROV_NAME = { claude: 'Claude', codex: 'Codex', agy: 'Agy', opencode: 'OpenCode' }
const MODE_HE = { local: 'מקומי', online: 'ענן' }
// owner 21 Dec: every worker says where it runs (this PC or the cloud), with an icon; a provider can have both
const placeOf = m => m === 'online' || m === 'cloud' ? 'cloud' : m === 'local' ? 'local' : '', PLACE_HE = { cloud: 'בענן', local: 'במחשב' }
const PROV_STATE = { working: ['עובד', 'run'], 'no new tasks': ['בלי משימות חדשות', 'quiet'], blocked: ['חסום', 'bad'], off: ['כבוי', 'quiet'] }
function providersOf(b, now) {
  const P = b.providers && typeof b.providers === 'object' && Array.isArray(b.providers.rows) ? b.providers : null
  if (!P) return { rows: [], alarm: null }
  const at = b.input_at && b.input_at.lanes
  const rows = P.rows.filter(r => r && typeof r === 'object').map(r => {
    const [w, tone] = PROV_STATE[r.state] || PROV_STATE.off
    const places = [...new Set(String(r.mode || '').split('/').map(placeOf).filter(Boolean))]
    const note = typeof r.note === 'string' ? r.note : ''   // #6186: the plan has no five-hour window
    const h = hov(now, at, `${PROV_NAME[r.name] || r.title}: ${w}${places.length ? ` · רץ ${places.map(x => PLACE_HE[x]).join(' וגם ')}` : ''}`, `${isN(r.week) ? `${r.week}% מתקציב השבוע` : 'אין קריאה עדכנית של השבוע'}${isN(r.stop) ? `. מ-${Math.round(r.stop)}% לא מתחילה משימה חדשה` : ''}${isN(r.limit) ? `. ב-${Math.round(r.limit)}% כל ריצה נגמרת` : ''}${note ? `. ${note}` : ''}`)
    const stop = isN(r.stop) ? Math.round(r.stop) : null, limit = isN(r.limit) ? Math.round(r.limit) : null
    const why = typeof r.why === 'string' ? r.why : ''   // #5346: why a refused provider is blocked
    return { icon: PROV_ICON[r.name] || '', name: PROV_NAME[r.name] || String(r.title || r.name || ''), places, stop, limit,   // owner 21 Dec: the stop (no new task) and end (every run ends) lines of the week
      limits: [stop != null ? `עצירה ${stop}%` : '', limit != null ? `סוף ${limit}%` : '', note].filter(Boolean).join(' · ') || 'בלי קו עצירה', week: isN(r.week) ? Math.max(0, Math.min(100, Math.round(r.week))) : null, weekText: isN(r.week) ? `${Math.round(r.week)}%` : 'לא ידוע', title: `${PROV_NAME[r.name] || r.title} · ${String(r.mode || '').split('/').map(m => MODE_HE[m] || m).join('+')} · ${isN(r.week) ? `שבוע ${r.week}%` : 'שבוע לא ידוע'}`, pill: { text: why ? `${w}: ${why}` : w, tone }, hover: h }
  })
  const m = P.move, st = P.stuck
  const text = m && m.text ? `ספק נחסם, המשימה עברה: ${m.text}${isN(m.issue) ? ` (#${m.issue})` : ''}` : st ? `אין ספק פנוי${isN(st.issue) ? ` למשימה #${st.issue}` : ''}: היא מחכה` : ''
  return { rows, alarm: text ? { text, tone: 'need', hover: hov(now, at, text) } : null }
}
// #6177: which tool runs each step (the owner's switch), one line per value in the budget fold, and one line per step where Claude stands in now
const ROLE_HE = { inspector: 'מפקח', orchestrator: 'מתאם', inbox: 'תיבת הכניסה', executor: 'מבצע', worker: 'עובדים', reviewer: 'סקירה', tester: 'בדיקות', approver: 'מאשר', groomer: 'מסדר המשימות', checkers: 'בודקים' }
function roleLines(b) {
  const rows = (b.providers && Array.isArray(b.providers.roles) ? b.providers.roles : []).filter(r => r && typeof r === 'object' && r.role && r.tool), by = new Map()
  const val = r => r.tool === 'router' ? 'לפי הטבלה' : [PROV_NAME[r.tool] || r.tool, r.model, r.effort].filter(Boolean).join(' ')
  for (const r of rows) by.set(val(r), [...(by.get(val(r)) || []), ROLE_HE[r.role] || r.role])
  return [...[...by].map(([v, names]) => ({ t: `${v} מריץ: ${names.join(', ')}.`.replace('לפי הטבלה מריץ', 'לפי טבלת הספקים'), tone: 'text' })),
    ...rows.filter(r => r.why).map(r => ({ t: `${ROLE_HE[r.role] || r.role}: בינתיים Claude מחליף את ${val(r)} (${r.why}).`, tone: 'need' }))]
}
const byOk = x => x && typeof x === 'object' && x.model
const byText = x => byOk(x) ? `${PROV_ICON[x.provider] ? '' : `${x.provider || ''} · `}${x.model}${x.effort ? ` · ${x.effort}` : ''}` : ''   // owner 21 Dec: the icon says the provider, no word next to it
const byIcon = x => byOk(x) ? PROV_ICON[x.provider] || '' : ''
function workersSec(b, now) {
  const W = b.redesign && b.redesign.workers, D = b.redesign && b.redesign.day, cn = b.counts || {}
  const running = W ? W.running : cn.working, allowed = W ? W.allowed : cn.allowed
  const known = isN(running) && isN(allowed)
  const under = W && known ? W.under || 0 : 0, over = W && known ? W.over || 0 : 0
  const extra = known ? extraOf(b) : 0, all = running + extra      // #6734: the number is every row under it; `extra` runs outside the count
  const pillX = !known ? { text: 'לא ידוע', tone: 'quiet' } : under ? { text: plh(under, 'חסר עובד אחד', 'עובדים חסרים'), tone: 'bad' } : over ? { text: plh(over, 'עובד אחד מעל המומלץ', 'עובדים מעל המומלץ'), tone: 'need' } : { text: 'כמו המומלץ', tone: 'run' }
  const done = new Set(Array.isArray(b.done) ? b.done : [])
  const live = (Array.isArray(b.running) ? b.running : []).filter(r => !done.has(r.n))
  const toRow = r => {
    const [w0, tone] = r.state === 'ci-red' && r.waits === false ? ['מתקן בדיקות שנכשלו', 'need'] : RUN_WORD[r.state] || RUN_WORD.running, w = r.own ? `שלך · ${w0}` : w0   // #5068: the owner's own worker is a row of running
    const mins = isN(r.since) ? Math.max(0, Math.round((now - r.since) / 60)) : null
    return { own: !!r.own, title: String(r.title || 'שם לא שמור'), ref: `(#${r.n})`, by: byText(r.by), byIcon: byIcon(r.by), place: placeOf((r.by || {}).mode || r.where || (r.own ? ((((b.owner_workers && b.owner_workers.rows) || []).find(o => o && o.issue === r.n)) || {}).where : '')), pill: { text: `${w}${mins != null ? `, ${plh(mins, 'דקה', 'דקות')}` : ''}`, tone: tone === 'done' ? 'ok' : tone === 'stuck' ? 'bad' : tone }, url: link(r.pr && r.pr.url) || link(r.url) || issueUrl(b, r.n) }
  }
  const rows = live.filter(r => !r.waits).map(toRow), idle = live.filter(r => r.waits).map(toRow)   // #5272: a row that only waits (checks, a merge, the owner) uses no worker: it sits apart
  // #4105: the owner's own workers are outside the lanes and the N-of-M count, but they are working now: a marked row each (closed and merged ones are not rows)
  const OWN = { running: ['רץ', 'run'], waiting: ['מחכה לך', 'need'], 'waiting-owner': ['מחכה לך', 'need'], parked: ['מחכה לך', 'need'] }
  const inRun = new Set((Array.isArray(b.running) ? b.running : []).map(r => r.n))   // #5068: a worker already a row of running is not drawn twice
  const own = ((b.owner_workers && b.owner_workers.rows) || []).filter(r => r && isN(r.issue) && OWN[r.state] && !inRun.has(r.issue) && (r.state === 'waiting-owner' || !done.has(r.issue))).map(r => ({ title: String(r.title || 'שם לא שמור'), ref: `(#${r.issue})`, by: '', place: placeOf(r.where), waits: r.state !== 'running', pill: r.state === 'parked' && r.blocked ? { text: 'תקועה, מחכה למנהל המשמרת', tone: 'quiet' } : { text: `שלך · ${OWN[r.state][0]}`, tone: OWN[r.state][1] }, url: issueUrl(b, r.issue) }))
  for (const { waits, ...r } of own) (waits ? idle : rows).push(r)      // #6734: a stuck or waiting one has no agent on it: not under 'working now'
  const PV = providersOf(b, now)   // #5061: only its move / stuck line is here; the provider rows are in the budget fold
  let missing = null
  if (under) {
    const since = W.missing_since
    const lead = under === 1 ? `עובד ${ORDINAL[running] || 'נוסף'} חסר${since ? ` מ-${since}` : ''}.` : `${under} עובדים חסרים${since ? ` מ-${since}` : ''}.`
    const reason = W.reason || (typeof b.why_no_more === 'string' && b.why_no_more) || 'אין סיבה רשומה'
    missing = { lead, text: dot(reason), chips: [{ t: 'מטפל: לא רשום', tone: 'mute' }, ...(since ? [{ t: `מאז ${since}`, tone: 'mute' }] : []), { t: 'מתי יחזור: לא ידוע', tone: 'bad' }] }
  }
  const why = W && W.why_suggested ? String(W.why_suggested) : ''
  const q = why.indexOf('?')
  const below = D && D.below ? D.below : null
  const s = stripBars(b, now)
  return {
    title: 'עובדים עכשיו', num: known ? String(all) : '?', slots: { run: known ? Math.min(all - over, 8) : 0, over: known ? Math.min(over, Math.max(0, 8 - (all - over))) : 0, miss: known ? Math.min(under, Math.max(0, 8 - all)) : 0 },
    outside: own.length || rows.some(r => r.own) ? 'עבודות שלך לא נספרות במספר המומלץ' : '',
    of: known ? `${all === 1 ? 'רץ' : 'רצים'}. מומלץ: ${allowed}${extra ? `, ועוד ${extra} מחוץ לספירה` : ''}` : 'אין ספירה של העובדים', pill: pillX, rows, waiting: idle.length ? { title: `לא רצות עכשיו (${idle.length})`, rows: idle } : null,
    alarm: PV.alarm, missing, over: W && W.why_over ? W.why_over : '', why: why ? { q: q > 0 ? why.slice(0, q + 1) : '', text: q > 0 ? why.slice(q + 1).trim() : why } : (b.why_no_more ? { q: '', text: String(b.why_no_more) } : null),
    today: !below ? { lead: 'אין נתונים על היום', big: '', tail: '' } : below.minutes ? { lead: 'היום מתחת למומלץ:', big: minutesHe(below.minutes), tail: below.hours === 1 ? 'בשעה אחת' : `ב-${below.hours} שעות שונות` } : { lead: 'היום לא ירדנו מתחת למומלץ', big: '', tail: '' },
    strip: s.bars, ticks: s.ticks,
    legend: [{ sq: 'empty', t: 'שחור: לא רץ ולא חסר' }, { sq: 'run', t: 'רצו' }, { sq: 'need', t: 'מעל המומלץ' }, { sq: 'badfill', t: 'חסרו מהמומלץ' }, { sq: 'gap', t: 'לא נמדד' }],   // #4457: black = the empty part of a box
    note: '24 השעות האחרונות, מימין לשמאל · לחיצה על שעה קופצת אליה בציר למטה. שחור זה בדרך כלל כשאין עבודה מוכנה, לפעמים כשהמומלץ אפס, וגם דקות שעוד לא הגיעו',
  }
}

// one waiting line: the kind of thing it waits for as a chip, then what (its number apart) and when (#3954: never a bare 'waiting')
function laterRow(title, on, when, url, task = false) {
  const m = on.match(/^(.*?)(?:\s*·\s*|\s+)\(?(#\d+)\)?$/), dep = m ? m[1].trim() : on
  const chip = when.startsWith('עד ') ? 'מחכה לתאריך' : on.startsWith('דחית') ? 'מחכה לשינוי' : m || task ? 'מחכה למשימה' : 'מחכה'
  return { title: String(title), chip, dep, ref: m ? `(${m[2]})` : '', when: `· מתי: ${when}`, url }
}

function needsSec(b, now) {
  const qs = Array.isArray(b.owner_qs) ? b.owner_qs : null, S = b.redesign && b.redesign.steps
  const q = qs && isN(b.owner_q) ? qs.length : null   // #5060: the number is the rows (what he can act on now); the ones that wait are `owner_later`, not counted
  if (!qs || !isN(q)) return { title: 'דורש אותך', count: null, sub: '', oneByOne: null, decide: [], todo: [], later: [], more: '', note: { t: 'אין נתוני שאלות', tone: 'mute' } }
  const decide = qs.map((x, i) => [x, i]).filter(([x]) => !x.todo).map(([x, i]) => {
    const merge = !!x.merge, W = x.why && typeof x.why === 'object' ? x.why : {}
    const nn = (String(x.window || '').match(/#?(\d+)$/) || [])[1]
    const [first] = String(x.text || '').split('\n'), [stem, opts] = splitOptions(first), rec = opts.find(o => REC_MARK.test(o))
    const n = W.blocks && isN(W.blocks.n) ? W.blocks.n : 0
    const meta = [waitText(now, x.since), n > 0 ? `${plh(n, 'משימה אחת מחכה', 'משימות מחכות')} ${merge ? 'לאישור הזה' : 'לתשובה הזאת'}` : '', rec ? `ההמלצה: ${cut(rec.replace(REC_MARK, ' ').trim(), 40)}` : ''].filter(Boolean).join(' · ')
    const title = merge ? (x.title ? `${cutWord(x.title, 90)}${nn ? ` (#${nn})` : ''}` : rowTitle(x)) : cut(clean(stem), 160) || rowTitle(x)
    return { kind: merge ? 'אישור מיזוג:' : 'שאלה:', title, meta, action: merge ? 'אשר' : 'ענה', dialog: refOf(x, i) }
  })
  const steps = S ? S.do : qs.filter(x => x.todo).map(x => ({ title: x.text, at: x.since }))
  const todo = steps.map(x => ({ title: String(x.title || 'צעד פתוח'), facts: [['מחכה לזה', x.waits || 'לא רשום מה מחכה לזה'], ...(x.tap ? [['לסגירה', 'אין בדיקה אוטומטית: אחרי הביצוע ללחוץ "עשיתי" בקונסולה']] : [])], url: link(x.url), cmd: x.cmd || '', age: waitText(now, x.at) }))
  // #3954 (owner 13 Dec): a waiting line always says what it waits for and when (a date, an estimate with its basis, or why there is none)
  // the ONE Later list is `owner_later` (owner_todo's last tick, board.py): what each waits for and when, or why no date is known
  const later = (Array.isArray(b.owner_later) ? b.owner_later : []).filter(x => x && typeof x === 'object').map(x => laterRow(cut(x.text, 90) || 'פריט', String(x.on || '').trim() || 'לא ידוע', String(x.when || '').trim() || 'לא ידוע: אין תאריך רשום', link(x.url)))
  const first = qs.map(x => link(x.url)).find(Boolean) || null
  const shown = decide.length + todo.length
  return { title: 'דורש אותך', count: q, sub: `${decide.length} להחליט ועוד ${todo.length} לעשות עכשיו`, oneByOne: q > 0 && first ? { t: 'אחד אחד', url: first } : null, decide, todo, later,
    more: q > shown ? `ועוד ${q - shown} שלא מוצגות כאן` : '', note: q ? null : { t: 'שום דבר לא מחכה לך', tone: 'done' } }
}

// the healthy rows in the mockup's short words; the row's own sentence (shared with the console) stays when it has another shape
const HEALTH_NAME = { deploy: 'ההעלאה האחרונה לאוויר' }
function healthWords(r, b, Hr) {
  const t = String(r.text || '')
  if (r.state !== 'ok') return t
  if (r.key === 'main_tests') return t.replace(/^הבדיקות של הענף הראשי /, '')
  if (r.key === 'deploy') { const m = t.match(/^הפריסה האחרונה ב-(.+?) \([^)]*\) הצליחה$/); return m ? `עלתה ב-${m[1]}${Hr.some(x => x.key === 'game_site' && x.state === 'ok') ? ' ועברה בדיקה' : ''}` : t }
  if (r.key === 'this_pc') return r.since_local ? `פועל ברצף מאז ${r.since_local}` : t
  if (r.key === 'game_site') return r.checked_local ? `נבדק ב-${r.checked_local}` : t
  if (r.key === 'usage') { const at = b.usage && b.usage.read_at_local; return typeof at === 'string' ? `נקראה ב-${at}` : t }
  return t
}

function healthFold(b) {
  const Hr = Array.isArray(b.health) ? b.health : null
  const who = (b.redesign && b.redesign.health_who) || {}
  const A = b.agent_alarms
  const foot = !A || !Array.isArray(A.items) ? 'אין נתוני התראות סוכנים' : A.count ? `${plh(A.count, 'התראה אחת', 'התראות')} של סוכנים, לא בשבילך. הסוכנים מטפלים בהן.` : 'אין התראות של סוכנים'
  const footHover = A && Array.isArray(A.items) ? A.items.slice(0, 5).map(x => `${x.name} מאז ${x.since_local || '?'} (${x.who || 'לא ידוע'})${x.quiet ? ', שקטה' : ''}`).join('; ') : ''
  if (!Hr) return { summary: [{ t: 'אין נתוני בריאות', tone: 'mute' }], rows: [], unreadNames: [], foot, footHover, who: null, bad: 0, unread: true, handled: false }
  const rows = HEALTH_SHOWN.map(k => Hr.find(r => r.key === k)).filter(Boolean).map(r => {
    const failing = r.state === 'failing', w = who[r.key] || null
    const fix = w && String(w.who).match(/#(\d+)/)
    const handler = w && w.who !== 'אין מטפל רשום' ? w.who : ''
    const expected = w && w.expected !== 'לא ידוע' ? w.expected : ''
    return { pill: failing ? { text: 'נכשל', tone: 'bad' } : r.state === 'ok' ? { text: 'תקין', tone: 'ok' } : { text: 'אין נתון', tone: 'quiet' }, name: HEALTH_NAME[r.key] || r.label, detail: failing ? '' : healthWords(r, b, Hr), failing, handler, expected,
      chips: failing ? [{ t: handler ? `מטפל: ${handler}` : 'אין מטפל רשום', tone: 'mute' }, ...(r.since_local ? [{ t: `מאז ${r.since_local}`, tone: 'mute' }] : []), { t: expected ? `צפוי עד ${expected}` : 'צפוי: לא ידוע', tone: 'bad' }, ...(fix ? [{ t: `תקלה #${fix[1]}`, tone: 'mute' }] : [])] : [] }
  })
  // #6734: the red metrics of the factory's own health check; not read = said so, never "all fine"
  const check = b.health_check && Array.isArray(b.health_check.reds) ? b.health_check.reds : null
  // #6750: `task` = the open task of a check that never files its own (null = none): it beats the ladder's state
  for (const x of check || []) rows.push({ pill: { text: 'אדום', tone: 'bad' }, name: x.name, detail: '', failing: true, handler: '', taken: x.task !== undefined ? !!x.task : x.state === 'מתקן' || x.state === 'נפתחה משימה', chips: [{ t: x.task ? `משימה #${x.task}` : x.task === null ? 'אין משימה פתוחה' : x.state === 'מתקן' ? 'הסוכנים מתקנים' : x.state === 'נפתחה משימה' ? 'נפתחה משימה לתיקון' : 'אין מטפל רשום', tone: 'mute' }] })
  if (!check) rows.push({ pill: { text: 'אין נתון', tone: 'quiet' }, name: 'בדיקות המפעל', detail: 'לא נקראו', chips: [] })
  const unread = rows.filter(r => r.pill.text === 'אין נתון').map(r => r.name), unknown = unread.length   // before the voice row: it does not make the tile unread (#6749)
  const voice = b.voice_health
  const pendingVoice = voice && (voice.missing || voice.unchecked || voice.bad || voice.waiting)
  if ('voice_health' in b) rows.push({
    pill: !voice ? { text: 'אין נתון', tone: 'quiet' } : pendingVoice ? { text: 'ממתין לטיפול', tone: 'quiet' } : { text: 'תקין', tone: 'ok' },
    name: 'הקלטות קול',
    detail: voice ? `חסרות ${voice.missing} · טרם נבדקו ${voice.unchecked} · נכשלו בבדיקה ${voice.bad} · ממתינות לאדם ${voice.waiting}` : '',
    chips: [],
  })
  const bad = rows.filter(r => r.failing), first = bad[0]
  // #5061: the block says whom a failing row is for (#5068 prefixes the row's text with 'בשבילך: ' when it is the owner's)
  const failing = Hr.filter(r => r.state === 'failing' && HEALTH_SHOWN.includes(r.key)), mine = failing.filter(r => String(r.text).startsWith('בשבילך: '))
  const whoLine = !failing.length ? null : mine.length ? { t: `בשבילך: ${mine.map(r => r.label).join(', ')}`, tone: 'need' } : { t: 'לא בשבילך: הסוכנים מטפלים בזה', tone: 'mute' }
  const summary = bad.length ? [{ t: `${plh(bad.length, 'בעיה אחת', 'בעיות')}:`, tone: 'bad' }, { t: [first.name, first.handler ? `${first.handler} מטפל` : first.taken ? 'נפתחה משימה לתיקון' : 'אין מטפל רשום', first.expected ? `צפוי עד ${first.expected}` : ''].filter(Boolean).join(' · '), tone: 'mute' }]
    : unknown ? [{ t: plh(unknown, 'בדיקה אחת בלי נתון', 'בדיקות בלי נתון'), tone: 'mute' }] : [{ t: 'הכול תקין', tone: 'mute' }]
  return { summary, rows, unreadNames: unread, foot, footHover, who: whoLine, bad: bad.length, unread: !bad.length && unknown > 0, handled: bad.length > 0 && bad.every(r => r.handler || r.taken) }
}

// #6596: the states of GLOSSARY.md by their names; a new part is drawn only when something is in it
const BAR_TONE = { working: 'run', can_start: 'done', waits_for_you: 'need', stuck: 'bad', verifying: 'done', merging: 'run', blocked: 'bad', unsorted: 'mute', parked: 'dim' }
const BAR_LABEL = { working: 'רצות', waits_for_you: 'מחכות לך', stuck: 'תקועות', verifying: 'באימות', merging: 'במיזוג', blocked: 'חסומות', can_start: 'מוכנות', unsorted: 'לא מוינו', parked: 'בצד' }
// #6728: every open task near the top, in three lines that add up to the total. The owner's rule: a task whose code is written is not work to do,
// whatever its state (board.py `_split`). Opening the first line shows why each has not started
const TODO_STATES = ['can_start', 'stuck', 'blocked', 'waits_for_you', 'unsorted', 'parked']
const BUILT_STATES = ['merging', 'verifying', 'stuck', 'blocked', 'waits_for_you', 'unsorted', 'parked']
const sumOf = o => Object.values(o).reduce((a, x) => a + (isN(x) ? x : x.n), 0)
function tasksSec(b, open) {
  const W = b.work && b.work.split ? b.work : null, title = 'משימות פתוחות'
  if (!W) return { title, n: b.work && isN(b.work.total) ? b.work.total : null, bar: [], lines: [], open: null }   // no data, or a writer older than this view
  const S = W.split, game = S.game || 0, todo = sumOf(S.todo)
  const lines = [{ key: 'todo', tone: 'need', name: 'לביצוע', n: todo, note: todo ? `מפעל ${todo - game}, משחק ${game}` : '' }, { key: 'now', tone: 'run', name: 'רצות עכשיו', n: S.now, note: '' },
    { key: 'built', tone: 'done', name: 'נבנו', n: sumOf(S.built), note: BUILT_STATES.filter(k => S.built[k]).map(k => `${BAR_LABEL[k]} ${S.built[k]}`).join(', ') }]
  if (!todo) open = null      // nothing to open or close
  return { title, n: W.total, bar: lines.filter(x => x.n).map(x => ({ n: x.n, tone: x.tone })), lines, open }
}
function tasksFold(b) {
  const W = b.work && b.work.split ? b.work : null
  if (!W) return { states: [], topics: [], held: [], next: null }
  const T = W.split.todo, ready = T.can_start ? T.can_start.n : 0, A = b.areas && Array.isArray(b.areas.rows) ? b.areas.rows : []
  const next = (W.parts.can_start.items || []).slice(0, 3).map(x => ({ title: cutWord(x.title || 'שם לא שמור', 66), ref: `(#${x.n})`, chip: x.rung || (x.p ? `עדיפות ${String(x.p).replace(/^P/, '')}` : ''), url: issueUrl(b, x.n) }))
  const all = link(b.repo_url ? `${b.repo_url}/issues` : '')
  return { states: TODO_STATES.filter(k => T[k]).map(k => ({ tone: BAR_TONE[k], name: BAR_LABEL[k], n: T[k].n, why: T[k].why.map(r => `${cutWord(r.why, 60)}${T[k].why.length > 1 ? ` ${r.n}` : ''}`).join(' · ') })),
    topics: A.filter(r => r.todo > 0).sort((x, y) => y.todo - x.todo).map(r => ({ t: `${String(AREA_WORDS[r.key] || r.name).replace(/\s*\(.*\)$/, '')} ${r.todo}` })),
    held: Array.isArray(b.held) ? b.held.map(String) : [],   // #5280: one line per task a limit holds
    next: next.length ? { title: `הבאות בתור, מתוך ${ready} המוכנות`, rows: next, more: ready > next.length ? `ועוד ${ready - next.length} מוכנות` : '', link: all ? { t: 'כל המוכנות', url: all } : null } : null }
}

// #6455: both limits (week and 5 hours): percent used, the even pace since the last drop, the reset, which one holds the workers, measured or estimated, the split
function limitLines(L) {
  if (!L || typeof L !== 'object') return []
  const pc = x => isN(x) ? `${Math.round(x)}%` : 'לא ידוע'
  const one = (name, w, pace) => w && isN(w.pct) ? `${name}: נוצלו ${pc(w.pct)}. ${pace}: ${pc(w.even)}${w.reset ? `. מתאפס ${resetHe(w.reset)}` : ''}.` : `${name}: אין קריאה.`
  const S = L.split && typeof L.split === 'object' ? L.split : null
  const pt = x => isN(x) ? x.toFixed(1) : 'לא ידוע'
  const out = [
    { t: one('השבוע', L.week, 'קצב אחיד מאז הירידה האחרונה'), tone: 'text' },
    { t: one('חלון 5 השעות', L.five, 'קצב אחיד'), tone: 'text' },
    { t: `מגביל עכשיו: ${L.binding === '5h' ? 'חלון 5 השעות' : 'השבוע'}. עלות עובד: ${L.estimate ? 'הערכה' : 'נמדדה'}.`, tone: L.binding === '5h' ? 'need' : 'text' },
  ]
  if (S) out.push({ t: `נקודות שבוע ב-24 שעות: עובדים ${pt(S.workers)}, בדיקות ${pt(S.reviews)}, תפקידי ניהול ${pt(S.control)}, כל השאר ${pt(S.else)}${isN(S.else) && S.else_unknown ? ' ועוד חלק לא ידוע' : ''}.`, tone: 'mute' })
  return out
}

function budgetFold(b, showPaid, now) {
  const prov = providersOf(b, now).rows   // #5061 (owner 21 Dec): the per-provider week rows live here, under the one week number
  const wk = (Array.isArray(b.tiles) ? b.tiles : []).find(x => x && x.key === 'week'), u = b.usage && typeof b.usage === 'object' ? b.usage : {}, C = b.credit && typeof b.credit === 'object' ? b.credit : null
  const P = C && C.pace && isN(C.pace.left) && isN(C.pace.per_day) && isN(C.pace.need_per_day) ? C.pace : null
  const summary = [{ t: isN(u.week) ? `נוצלו ${Math.round(u.week)}% מהשבוע` : 'השבוע: אין קריאה', tone: 'mute' }]
  const others = (b.providers && Array.isArray(b.providers.rows) ? b.providers.rows : []).filter(r => r && typeof r === 'object' && r.name !== 'claude' && r.state !== 'off')
  if (others.length) summary.push({ t: `· ${others.map(r => `${PROV_NAME[r.name] || r.title} ${isN(r.week) ? `${r.week}%` : 'לא ידוע'}`).join(', ')}`, tone: 'mute' })   // the closed line names the others' week too
  if (b.limits && b.limits.five && isN(b.limits.five.pct)) summary.push({ t: `· 5 שעות ${Math.round(b.limits.five.pct)}%`, tone: b.limits.binding === '5h' ? 'need' : 'mute' })
  const lines = []
  const reset = resetHe(u.week_reset)
  const ahead = wk && String(wk.why || '').match(/צפי (\d+)%/), resetAt = reset.match(/^(\S+) (\d{1,2}:\d{2})$/)
  if (wk && !wk.unknown && isN(wk.value) && ahead && resetAt) lines.push({ t: `השבוע נוצלו ${wk.value}% מהמכסה. בקצב הזה ינוצלו כ-${ahead[1]}% עד האיפוס ב${resetAt[1]} ב-${resetAt[2]}. זו הערכה.`, tone: 'text' })
  else if (wk && !wk.unknown && isN(wk.value)) lines.push({ t: dot(`השבוע נוצלו ${wk.value}% מהמכסה. ${String(wk.why || '').replace(/[.\s]+$/, '')}${reset ? `. האיפוס ${reset}` : ''}`), tone: 'text' })
  else lines.push({ t: dot(`השבוע: אין קריאה עדכנית${wk && isN(wk.at) ? ` מאז ${wk.at_local}` : ''}${isN(u.week) ? `, הקריאה האחרונה ${u.week}%` : ''}`), tone: 'mute' })
  lines.push(...limitLines(b.limits))
  if (P) {
    const used = Math.round(P.left) <= 0, days = P.runs_out_days
    const soon = used ? '' : isN(days) ? (Math.round(days) <= 1 ? 'ייגמר בתוך יום' : Math.round(days) === 2 ? 'ייגמר בעוד כיומיים' : `ייגמר בעוד כ-${Math.round(days)} ימים`) : ''
    summary.push({ t: used ? '· קרדיט API:' : `· קרדיט API: נשארו ${dolr(P.left)}${P.by_limit ? ' עד התקרה' : ''}${soon ? ',' : ''}`, tone: 'mute' })
    if (used) summary.push({ t: 'נוצל לפי היומן שלנו', tone: 'need' })
    else if (soon) summary.push({ t: soon, tone: 'need' })
    lines.push({ t: used ? `קרדיט API: לפי היומן שלנו הקרדיט נוצל. ב-24 השעות האחרונות הוצאו ${cents(P.per_day)}. הקרדיט מתחדש ב-${day(P.ends)}. היתרה האמיתית בקונסולה.` : `קרדיט API: נשארו ${dolr(P.left)}${P.by_limit ? ` עד תקרת החודש${isN(P.account) ? ` (בחשבון בערך ${dolr(P.account)})` : ''}` : ''}. ב-24 השעות האחרונות הוצאו ${cents(P.per_day)}. הקרדיט מתחדש ב-${day(P.ends)}.`, tone: 'text' })
    if (!used) lines.push({ t: isN(days) ? `כדי שהקרדיט יספיק עד החידוש אפשר להוציא עד ${cents(P.need_per_day)} ליום. בקצב של היום הוא ${soon}, לפני החידוש. זו הערכה.` : `בקצב הזה הקרדיט יספיק עד החידוש${isN(P.unused) ? `, ויישארו כ-${dolr(P.unused)}` : ''}. זו הערכה.`, tone: isN(days) ? 'need' : 'text' })
  } else if (C && isN(C.balance)) {
    summary.push({ t: `· קרדיט API: נשארו ${dolr(C.balance)}`, tone: 'mute' })
    lines.push({ t: `קרדיט API: נשארו בערך ${dolr(C.balance)}${isN(C.next_refill_days) ? `, מילוי בעוד ${plh(C.next_refill_days, 'יום', 'ימים')}` : ''}. זו הערכה.`, tone: 'text' })
  } else lines.push({ t: 'קרדיט API: אין נתון.', tone: 'mute' })
  lines.push(...roleLines(b))
  const paid = []
  if (showPaid && C && typeof C.lane === 'string') {
    const ok = isN(C.today_ok) ? C.today_ok : 0, unread = isN(C.today_unread) ? C.today_unread : 0
    paid.push({ t: `מצב: ${laneHe(C.lane)}${LANE_WHY_HE[C.lane] ? ` (${LANE_WHY_HE[C.lane]})` : ''}. היום: ${plh(ok + unread, 'בדיקה אחת', 'בדיקות')}, ${cents(isN(C.today_usd) ? C.today_usd : 0)}.${ok + unread ? ` ${ok} נקראו ו${unread === 1 ? 'אחת' : `-${unread}`} עוד לא.` : ''}`, tone: C.lane === 'key problem' ? 'bad' : 'text' })
    const last = C.last && typeof C.last === 'object' ? `הבדיקה האחרונה: ${REVIEW_HE[C.last.status] || (C.last.status === 'credit' ? 'לא רצה, הקרדיט נגמר' : C.last.status)}, ב-${C.last.at_local}${C.last.today === false ? ' ביום קודם' : ''}. ` : 'אין עדיין בדיקה אחרונה. '
    paid.push({ t: `${last}מאז תחילת הרישום: ${plh(isN(C.reviews) ? C.reviews : 0, 'בדיקה אחת', 'בדיקות')}, בערך ${dolr(isN(C.spent) ? C.spent : 0)}.`, tone: 'text' })
    if (!P && Array.isArray(C.grants)) for (const g of C.grants) paid.push({ t: `נשארו בערך ${dolr(g.left)} מתוך ${dolr(g.usd)}, מסתיים ב-${g.expires} שעון ישראל, ${plh(g.days_left, 'יום אחד', 'ימים')} נשארו.`, tone: 'text' })
    if (!P && isN(C.cap)) paid.push({ t: `הוצאו ${cents(isN(C.spent_of_cap) ? C.spent_of_cap : 0)} מתוך ${dolr(C.cap)}.`, tone: 'text' })
    if (!P && isN(C.balance) && isN(C.days_left_at_pace)) paid.push({ t: `בקצב של 24 השעות האחרונות היתרה נגמרת בעוד כ-${C.days_left_at_pace.toFixed(1)} ימים. זו הערכה.`, tone: 'text' })
    if (!P && isN(C.balance) && isN(C.snapshot_age_h) && C.snapshot_age_h > 24) paid.push({ t: `היתרה נקבעה ביד לפני ${C.snapshot_age_h} שעות, וצריך לרענן אותה.`, tone: 'need' })
    if (!P && typeof C.next_grant === 'string') paid.push({ t: `המענק הבא: ${C.next_grant}${isN(C.next_in_days) ? ` (בעוד ${plh(C.next_in_days, 'יום', 'ימים')})` : ''}.`, tone: 'text' })
    if (!P && typeof C.warn === 'string' && C.warn) paid.push({ t: usdHe(C.warn), tone: 'need' })
  } else if (showPaid) paid.push({ t: 'אין נתוני קרדיט API.', tone: 'mute' })
  const read = typeof u.read_at_local === 'string' ? `המספרים נקראו ב-${u.read_at_local}. ` : ''
  return { summary, prov, lines, paid, paidTitle: 'הבדיקות בתשלום (מה שמוציא את הקרדיט)', foot: `${read}אלה הערכות מהרישום שלנו. היתרה המדויקת נמצאת בדף החיוב של ספק ה-API.` }
}

const noRef = t => String(t).replace(/\s*\(#\d+\)\s*$/, '')   // the number is shown on its own, never cut in half
const asked = t => String(t).replace(/\.?\s*סקירת הקוד:.*$/, '').replace(/^אישור מיזוג: PR (#\d+) - (.*?)\.?$/, 'לאשר מיזוג: $2 (PR $1)')   // the mockup's words; the reviewer's notes are not the question
function eventLine(e, done) {
  if (e.t === 'done') return { icon: 'done', head: done.length === 1 ? 'מוזגה:' : `${done.length} מוזגו:`, headTone: 'text', text: done.slice(0, 2).map(x => cut(noRef(x.title), 48)).join(' · '), tail: done.length > 2 ? `· ועוד ${done.length - 2 === 1 ? 'אחת' : done.length - 2}` : '', chips: [] }
  if (e.t === 'live') { const n = e.items.length; return { icon: 'live', head: `עלה למשחק ב-${e.at}:`, headTone: 'text', text: e.items.slice(0, 2).map(x => cut(noRef(x.title), 48)).join(' · '), tail: n > 2 ? `· ועוד ${n - 2 === 1 ? 'אחד' : n - 2}` : '', chips: [] } }
  if (e.t === 'ans') return { icon: 'ans', head: 'ענית על:', headTone: 'text', text: asked(e.title), tail: '', chips: [] }   // the answer itself is not recorded: say it is the question
  if (e.t === 'wait') return { icon: 'wait', head: 'מחכה לך:', headTone: 'text', text: asked(e.title), tail: '', chips: [{ t: `מאז ${e.at}`, tone: 'mute' }] }
  const chips = [{ t: e.open ? 'מטפל: לא רשום' : 'טיפל: לא רשום', tone: 'mute' }, ...(e.from ? [{ t: e.open ? `מאז ${e.from}` : `מ-${e.from}`, tone: 'mute' }] : []),
    ...(e.open ? [{ t: 'צפוי: לא ידוע', tone: 'bad' }] : e.to ? [{ t: e.t === 'gap' ? `המדידה חזרה ב-${e.to}` : `נגמר ב-${e.to}`, tone: 'ok' }] : [])]
  return { icon: 'prob', fixed: !e.open, head: dot(e.title), headTone: e.t === 'gap' ? 'mute' : 'bad', text: e.why ? dot(e.why) : '', tail: '', chips }
}
function eventDetail(e, done, site) {
  if (e.t === 'done') return { icon: 'done', title: done.length === 1 ? 'מוזגה' : 'מוזגו', list: done.map(x => ({ name: x.title, ref: x.n ? `#${x.n}` : '', url: link(x.url) })), dl: [], link: null }
  if (e.t === 'live') return { icon: 'live', title: `עדכון משחק עלה לאוויר ב-${e.at}`, list: null, dl: [['מה השתנה', e.items.map(x => dot(noRef(x.title))).join(' ')], ['מה זה אומר', `מי שפותח את המשחק רואה את זה מ-${e.at}.`], ['גרסה', 'לא רשומה']], link: link(site) ? { t: 'פתח את המשחק', url: link(site) } : null }
  if (e.t === 'ans') return { icon: 'ans', title: 'ענית', list: null, dl: [['השאלה', asked(e.title)], ['ענית', `ב-${e.at}. התשובה עצמה לא נשמרת בלוח.`], ['מה זה שחרר', 'לא רשום']], link: null }
  if (e.t === 'wait') return { icon: 'wait', title: 'מחכה לך', list: null, dl: [['מה צריך ממך', asked(e.title)], ['מה מחכה לזה', e.waits || 'לא רשום']], link: link(e.url) ? { t: 'פתח את הצעד', url: link(e.url) } : null }
  const k = e.missing || 1
  const means = e.t === 'gap' ? 'לא ידוע כמה עובדים רצו בזמן הזה.' : `${k === 1 ? 'עובד אחד לא עבד' : `${k} עובדים לא עבדו`} בזמן הזה, אף שהיו משימות מוכנות.`
  return { icon: 'prob', fixed: !e.open, title: e.open ? 'בעיה פתוחה' : 'בעיה שנפתרה', list: null,
    dl: [['מה קרה', `${dot(e.title)}${e.why ? ` ${dot(e.why)}` : ''}`], ['מה זה אומר', means], [e.open ? 'מי מטפל' : 'מי טיפל', 'לא רשום'], ['מתי', !e.from ? 'לא ידוע' : e.open ? `מאז ${e.from}. מתי ייפתר: לא ידוע.` : `מ-${e.from} עד ${e.to || '?'}.`]], link: null }
}
function hourSentence(x) {
  if (x.run == null) return { sq: 'gap', text: 'אין מדידה של העובדים בשעה הזאת.' }
  const gap = x.events.find(e => e.t === 'gap'), prob = x.events.find(e => e.t === 'prob')
  const ran = n => (n === 1 ? 'עובד אחד' : `${n} עובדים`)
  const ov = x.over_min ? ` ${minutesHe(Math.min(60, x.over_min))} מעל המומלץ (${overWords(x)}).` : ''   // over minutes are said in every branch
  if (prob) {
    const sp = prob.spans && prob.spans.length ? prob.spans : prob.from ? [[prob.from, prob.to]] : []
    const when = sp.map(([f, t]) => `מ-${f} עד ${t}`).join(', ')
    return { sq: 'run', text: `${when}${when ? ' ' : ''}${x.run === 1 ? 'רץ עובד אחד בלבד' : x.run === 0 ? 'לא רץ אף עובד' : `רצו ${x.run} עובדים בלבד`}.${x.high > x.run ? ` בשאר השעה רצו עד ${x.high}.` : ''}${ov}` }
  }
  if (gap) return { sq: 'gap', text: `מ-${gap.from} עד ${gap.to} לא ידוע כמה עובדים רצו.${x.run_min != null ? (x.run_min ? ` בשאר השעה עובד רץ ${minutesHe(x.run_min)}.` : ' בשאר השעה אף עובד לא רץ.') : ` בשאר השעה ${x.run === 1 ? 'רץ' : 'רצו'} ${ran(x.run)}.`}${ov}` }
  const pr = hourParts(x)
  if (pr) return { sq: 'run', text: `${pr.join(', ')}.` }
  return { sq: 'run', text: `${x.run === 0 ? 'אף עובד לא רץ' : `${ran(x.run)} ${x.run === 1 ? 'רץ' : 'רצו'}`} ${x.now ? 'עד עכשיו' : 'כל השעה'}${x.sug != null && x.run === x.sug ? ', כמו המומלץ' : x.sug != null && x.run > x.sug ? `, מעל המומלץ (${x.sug})` : ''}.` }
}
function daySec(b, openHours) {
  const D = b.redesign && b.redesign.day, title = 'היום, שעה אחר שעה', hint = 'החדש למעלה · לחיצה על שורה פותחת פרטים'
  const legend = [{ sq: 'run', t: 'עובד רץ' }, { sq: 'need', t: 'מעל המומלץ' }, { sq: 'miss', t: 'עובד חסר מהמומלץ' }, { sq: 'gap', t: 'לא נמדד' }]
  if (!D || !Array.isArray(D.hours)) return { title, hint, legend, chips: [], rows: [], note: 'אין יומן של היום' }
  const S = D.summary || {}, open = S.prob_open || 0
  const chips = [['done', S.done, 'משימות מוזגו'], ['live', S.live, 'עדכוני משחק עלו לאוויר'], ['prob', S.prob, !S.prob ? 'בעיות' : !open ? 'בעיות, אף אחת לא פתוחה' : open === 1 ? 'בעיות, אחת עוד פתוחה' : `בעיות, ${open} עוד פתוחות`], ['ans', S.ans, 'תשובות שלך'], ['wait', S.wait, 'נוספו היום ומחכות לך']]
    .map(([icon, n, label]) => ({ icon, n: String(n || 0), label, fixed: icon === 'prob' && !open }))
  const unmeasured = x => x.run == null   // #4104: only an hour with no reading at all; a partly measured hour shows its red and its hatched minutes both
  const six = n => Math.max(0, Math.min(6, n || 0))
  const sq6 = m => (m > 0 ? Math.max(1, Math.round(m / 10)) : 0)   // six squares = the hour, one per 10 minutes
  const squares = x => {
    if (x.short_min == null && x.gap_min == null) return unmeasured(x) ? { run: 0, miss: 0, gap: Math.max(1, six(Math.max(x.run || 0, x.sug || 0))) } : { run: six(x.run), miss: x.below ? Math.max(0, Math.min(6 - six(x.run), (x.sug || 0) - x.run)) : 0, gap: 0 }
    const gap = Math.min(6, sq6(x.gap_min)), miss = Math.min(6 - gap, sq6(x.short_min)), all = Math.min(6 - gap - miss, sq6(x.run_min)), over = Math.min(all, sq6(x.over_min))
    return { run: all - over, over, miss, gap }
  }
  const rows = []
  const quiet = x => !x.events.length && !x.below && !x.now && !x.over_min
  for (let i = 0; i < D.hours.length; i++) {   // newest first; a run of quiet hours (same count, same day) is one row
    const x = D.hours[i], key = String(x.ts)
    if (quiet(x)) {
      let j = i; while (j + 1 < D.hours.length && quiet(D.hours[j + 1]) && D.hours[j + 1].yday === x.yday && D.hours[j + 1].run === x.run && D.hours[j + 1].run_min === x.run_min) j++
      const n = j - i + 1, from = D.hours[j].h, to = (x.h + 1) % 24 || 24
      const pq = hourParts(x), workers = x.run == null ? 'אין מדידה של העובדים.' : pq ? `${pq.join(', ')}.` : x.run === 0 ? 'אף עובד לא רץ.' : `${x.run === 1 ? 'עובד אחד רץ' : `${x.run} עובדים רצו`}${x.run === x.sug ? ', כמו המומלץ' : ''}.`
      rows.push({ type: 'quiet', key, hours: D.hours.slice(i, j + 1).map(y => String(y.ts)), time: hh(from), yday: !!x.yday, squares: squares(x), lead: `${n === 1 ? 'שעה שקטה אחת' : `${n} שעות שקטות`},`, text: `מ-${hh(from)} עד ${hh(to)}. ${workers} שום דבר לא הסתיים ושום דבר לא נשבר.`,
        open: !!openHours[key], more: `${x.yday ? 'השעות האלה שייכות לאתמול. ' : ''}אין אירוע רשום בשעות האלה.` })
      i = j; continue
    }
    const done = x.events.filter(e => e.t === 'done')
    const rank = { prob: 0, gap: 0, live: 1, ans: 2, wait: 3, done: 4 }
    const live = []   // the changes that went live at one deploy are one line
    for (const e of x.events.filter(y => y.t === 'live')) { const g = live.find(y => y.at === e.at); if (g) g.items.push(e); else live.push({ ...e, items: [e] }) }
    const list = [...x.events.filter(e => e.t !== 'done' && e.t !== 'live'), ...live, ...(done.length ? [done[0]] : [])].sort((a, c) => rank[a.t] - rank[c.t])
    const isOpen = key in openHours ? !!openHours[key] : !!x.now
    rows.push({ type: 'hour', key, hours: [key], time: hh(x.h), yday: !!x.yday, now: !!x.now, below: !!x.below && !unmeasured(x), squares: squares(x), capLines: capLines(x), cap: unmeasured(x) ? 'לא נמדד' : (hourParts(x) || [x.sug == null ? String(x.run) : `${x.run} מתוך ${x.sug}`]).join(', '),
      events: list.map(e => eventLine(e, done)), open: isOpen, sentence: isOpen ? hourSentence(x) : null, blocks: isOpen ? list.map(e => eventDetail(e, done, b.redesign.site)) : [] })
  }
  return { title, hint, legend, chips, rows, note: '' }
}

const AREA_WORDS = { panel: 'הלוח הזה (herdr)', factory: 'המפעל (הרצה ומיזוג)', none: 'בלי תג' }   // the mockup's row names
const AREA_ST = { working: { t: 'רצה', tone: 'run' }, waits_for_you: { t: 'מחכה לך', tone: 'need' }, blocked: { t: 'חסומה', tone: 'bad' } }
function tableSec(b, ui, showTopics) {
  const title = 'מצב לפי תת-פרויקט', hint = 'לחיצה על שורה פותחת את רשימת המשימות'
  const head = [{ t: ['פתוחות'] }, { t: ['רצות'], sq: 'run' }, { t: ['מחכות', 'לך'], sq: 'need' }, { t: ['חסומות'], sq: 'bad' }, { t: ['היום'], mark: '✓' }, { t: ['7 ימים'], mark: '✓' }]
  const legend = [{ sq: 'run', t: 'רצות' }, { sq: 'need', t: 'מחכות לך' }, { sq: 'badfill', t: 'חסומות' }, { sq: 'dim', t: 'שאר הפתוחות' }]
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
    const [, nm, small = ''] = String((!parent && AREA_WORDS[r.key]) || r.name).match(/^(.*?)(?:\s*\((.*)\))?$/) || [null, r.name]
    const o = { key: r.key, id, sub: !!parent, name: nm, small, nums: nums(r), bar: { width: r.open / max, work: r.working, you: r.waits, blocked: r.blocked, rest: Math.max(0, r.open - r.working - r.waits - r.blocked) },
      untagged: r.key === 'none', open, status: topic && open ? topicRow(topic) : null, items: [], subs: [], note: '', more: '', link: null }
    if (!open) return o
    if (o.untagged) o.note = 'משימות שעוד לא קיבלו תג. מטפל: לא רשום. צפוי: לא ידוע. משימות חדשות מקבלות תג כבר כשהן נפתחות.'
    if (Array.isArray(r.subs) && r.subs.length) o.subs = r.subs.map(s => row(s, r.key))
    else {
      o.items = (r.items || []).filter(x => AREA_ST[x.part]).slice(0, 4).map(x => ({ st: AREA_ST[x.part], name: cutWord(x.title || 'שם לא שמור', 68), ref: `(#${x.n})`, note: cutWord(why.get(x.n), 90) || (x.part === 'waits_for_you' ? 'מחכה לך' : x.part === 'blocked' ? 'הסיבה לא רשומה' : 'רצה'), url: issueUrl(b, x.n) }))
      const left = r.open - o.items.length
      o.more = left > 0 ? `ועוד ${left} פתוחות במצבים אחרים` : ''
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

// #5665: the SERVER section (only a server writes b.server): every entry has a heartbeat, "last seen" + how old, computed at draw time,
// so a board that stops arriving turns red by itself. `dead` = the server itself does not answer / stopped writing.
const seenHe = (now, at) => { if (!isN(at)) return 'מעולם לא נראה'
  const s = Math.max(0, now - at); return s < 90 ? 'נראה לפני דקה' : s < 5400 ? `נראה לפני ${Math.round(s / 60)} דקות` : s < 129600 ? `נראה לפני ${Math.round(s / 3600)} שעות` : `נראה לפני ${Math.round(s / 86400)} ימים` }
const WHERE_HE = { local: 'בשרת', cloud: 'בענן' }
// #5849: what is wrong, in words, for the closed line (a row not listed here says its name); `old` = red only because no fresh sign came (#5260)
const FAULT_HE = { load: 'עומס גבוה', mem: 'מעט זיכרון פנוי', disk: 'מעט מקום בדיסק', 'wd-mem': 'כלב השמירה צורך הרבה זיכרון', 'wd-gaveup': 'הרבה צעדים ננטשו',
  watchdog: 'כלב השמירה שקט', lanes: 'מריץ המסלולים שקט', jobq: 'תור הכתיבות שקט', hc: 'מנהל החלונות לא עונה', failed: 'שירותים נכשלו', backup: 'תקלה בגיבוי' }
const faultHe = x => x.key != null && x.old ? `אין אות: ${x.name}` : x.key == null ? `משימה ${x.ref} לא נראית` : x.value === 'לא נקרא' ? `${x.name} לא נקרא` : FAULT_HE[x.key]
  || (x.key.startsWith('svc-') ? `${x.name} לא פועל` : x.key.startsWith('role-') ? `${x.name}: אין חלון` : `תקלה: ${x.name}`)
export function serverSec(b, now, open, dead = false) {
  const S = b && b.server
  if (!S || !Array.isArray(S.rows)) return null
  const beat = x => { const old = !dead && !x.bad, red = !old || !isN(x.at) || now - x.at > x.max_s; return { red, old: red && old, seen: seenHe(now, x.at), pill: red ? { text: 'תקלה', tone: 'bad' } : { text: 'תקין', tone: 'ok' } } }
  const rows = S.rows.filter(r => r && r.key).map(r => ({ key: r.key, name: String(r.name), value: String(r.value), ...beat(r) }))
  const tasks = (Array.isArray(S.tasks) ? S.tasks : []).filter(t => t && isN(t.n)).map(t => ({ title: String(t.title || 'שם לא שמור'), ref: `(#${t.n})`, where: WHERE_HE[t.where] || '', value: String(t.value || ''), url: issueUrl(b, t.n), ...beat(t) }))
  const bad = [...rows, ...tasks].filter(x => x.red), more = bad.length - 2
  const up = S.rows.find(r => r && r.key === 'up')
  const summary = dead ? [{ t: `השרת לא עונה · ${seenHe(now, up && up.at)}`, tone: 'bad' }]
    : bad.length ? [{ t: `${bad.slice(0, 2).map(faultHe).join(', ')}${more > 0 ? ` ועוד ${plh(more, 'תקלה אחת', 'תקלות')}` : ''}`, tone: 'bad' }, { t: ` · ${seenHe(now, up && up.at)}`, tone: 'bad' }]
    : [{ t: 'הכול תקין', tone: 'done' }, { t: ` · ${seenHe(now, up && up.at)}`, tone: 'mute' }]
  return { id: 'server', title: 'שרת', open: !!open.server, summary, rows, tasksTitle: `המשימות שלך שרצות (${tasks.length})`, tasks }
}

function panelOf(b, now, ui) {
  const hidden = (ui && ui.hidden) || {}, open = (ui && ui.open) || {}
  const health = healthFold(b), needs = needsSec(b, now)
  const folds = [{ id: 'health', title: 'בריאות', ...health }, { id: 'tasks', title: 'לביצוע', ...tasksFold(b) }, { id: 'budget', title: 'תקציב', ...budgetFold(b, !hidden.credit, now) }].map(f => ({ ...f, open: !!open[f.id] }))
  return { head: headOf(b, now), tiles: tileRow(b, tilesOf(b, now), needs, health), server: serverSec(b, now, open), tasks: tasksSec(b, !!open.tasks), workers: workersSec(b, now), needs, laterOpen: !!open.later, folds, day: daySec(b, (ui && ui.hours) || {}), table: tableSec(b, ui, !hidden.topics) }
}

const ageMin = (now, at) => Math.round((now - at) / 60)

// #4055: the preview's writer is a plain process that a PC restart ends; then the panel must say so and what to run, not look empty
const previewHint = ui => ui && ui.preview ? ' · התצוגה המקדימה לא מתעדכנת: להפעלה preview.py on, לחזרה לפאנל הרגיל preview.py off' : ''
export function layout(board, now = Date.now() / 1000, ui = null) {
  const hidden = ui && ui.hidden && typeof ui.hidden === 'object' ? ui.hidden : {}
  const sections = SWITCHES.map(([id, title]) => ({ id, title, shown: !hidden[id], mark: hidden[id] ? '' : '✓' }))   // the menu
  const base = { header: { title: 'המפעל' }, sections, headline: null, footer: null, dialog: null, panel: null }
  const b = board && typeof board === 'object' && !Array.isArray(board) && isN(board.at) ? board : null
  const open = (ui && ui.open) || {}
  if (b && b.link_down) {   // #5327: the factory is on another machine that does not answer: its last data is never shown as current
    return { ...base, view: 'stale', server: serverSec(b, now, open, true), headline: { text: 'אין קשר למחשב שאליו עבר המפעל', tone: 'unknown' },
      footer: { text: b.at ? `נתונים אחרונים${typeof b.at_local === 'string' ? ` מ-${b.at_local}` : ''}, בני ${ageMin(now, b.at)} דקות` : 'עדיין לא התקבלו נתונים ממנו', tone: 'need' } }
  }
  if (!b || !b.at) return { ...base, view: 'missing', headline: { text: 'עדיין אין נתוני לוח', tone: 'unknown' }, footer: { text: 'אין קובץ נתונים' + previewHint(ui), tone: 'mute' } }
  if (now - b.at > STALE_S) {
    return { ...base, view: 'stale', server: serverSec(b, now, open, true), headline: { text: 'נתוני הלוח ישנים', tone: 'unknown' },
      footer: { text: `${typeof b.at_local === 'string' ? `נתונים מ-${b.at_local}` : 'זמן הנתונים לא ידוע'}, בני ${ageMin(now, b.at)} דקות${previewHint(ui)}`, tone: 'need' } }
  }
  return { ...base, view: 'fresh', panel: panelOf(b, now, ui), dialog: dialogOf(b, now, ui ? ui.dialog : null) }
}
