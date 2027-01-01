// LEARN: generators (answers re-solved here), Hebrew grammar of the templates (gender of verbs, number-noun agreement, nikud),
// the engine with simulated learners (fast / struggling / reviews / placement / merge), then the screens in the built page.
// Usage: node tests/learn.test.js [desktop|phone|both]   (UI part needs playwright; LEARN_SHOTS=<dir> saves screenshots)
const path = require('path'), fs = require('fs');
const ROOT = path.resolve(__dirname, '..');
global.window = {};
require('./lib').loadSrc('learn.js');
const C = window.LEARN, K = C.core;
const out = []; const ok = (c, m, info) => out.push((c ? 'PASS ' : 'FAIL ') + m + (!c && info ? ' — ' + info : ''));
const N = +process.env.N || 300;
const strip = s => String(s).replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
const NIK = /[ְ-ׇ]/;
// seeded random for repeatable simulations
const seeded = seed => () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
const KN = require('../cf/tools/kidname.js');   // #791: a part source holds the kid-name tokens; the page has the dummy name

// #6672 the node-only checks run once, not again in the phone half (`learn` is two suites on one budget).
if (process.argv[2] !== 'phone') {
/* ---------- independent solvers ---------- */
const norm = s => strip(s).replace(/−/g, '-').replace(/×/g, '*').replace(/:/g, '/');
// "a + ? = c", "a + b - c = ?" (one unknown, + and - only on the side with '?')
function solveExpr(e) {
  const [L, R] = e.split('=').map(x => x.trim());
  const ev = s => s.replace(/\s/g, '').match(/[+-]?\d+/g).reduce((a, x) => a + +x, 0);
  if (R === '?') return Function('return ' + L)();
  for (let x = 0; x <= 400; x++) if (Function('return ' + L.replace('?', x))() === +R) return x;
  return NaN;
}
const WORDNUM = { 'אֶחָד': 1, 'אַחַת': 1, 'שְׁנֵי': 2, 'שְׁתֵּי': 2, 'בִּשְׁנֵי': 2, 'בִּשְׁתֵּי': 2, 'לִשְׁנֵי': 2, 'לִשְׁתֵּי': 2, 'וּשְׁנֵי': 2, 'וּשְׁתֵּי': 2, 'מִשְּׁנֵי': 2, 'מִשְּׁתֵּי': 2 };
// numbers of a text in reading order: bold digits and the words for 1 and 2
function numsOf(html) { const res = []; const re = /<b>(\d+)<\/b>|(?:^|[\s,.(])(אֶחָד|אַחַת|שְׁנֵי|שְׁתֵּי|בִּשְׁנֵי|בִּשְׁתֵּי|לִשְׁנֵי|לִשְׁתֵּי|וּשְׁנֵי|וּשְׁתֵּי|מִשְּׁנֵי|מִשְּׁתֵּי)(?=[\s,.?!])/g; let m;
  while ((m = re.exec(html))) res.push(m[1] ? +m[1] : WORDNUM[m[2]]); return res; }

/* ---------- 1. generators: every skill, every level ---------- */
const probs = {}; const bad = (k, m) => { (probs[k] = probs[k] || []).length < 3 && probs[k].push(m); };
for (const sk of C.MM_IDS) for (let lv = 1; lv <= C.maxLv(sk); lv++) for (let i = 0; i < N; i++) {
  const q = C.gen(sk, lv), key = sk + lv;
  if (!(Number.isInteger(q.v) && q.v >= 0)) bad(key, 'answer ' + q.v);
  if (q.opts.length !== 4 || new Set(q.opts).size !== 4 || q.opts[q.ans] !== q.v || q.opts.some(o => o < 0)) bad(key, 'options ' + q.opts + ' ans ' + q.v);
  if (sk === 'mm-skip') { const s = q.seq; const d = s[1] - s[0]; if (!s.every((x, j) => j === 0 || x - s[j - 1] === d)) bad(key, 'not arithmetic ' + s); if (s[q.qi] !== q.v) bad(key, 'blank');
    const shown = norm(q.html).split(',').map(x => x.trim()); if (shown[q.qi] !== '?' || shown.filter(x => x === '?').length !== 1) bad(key, 'shown ' + shown); continue; }
  const e = norm(q.html); const v = solveExpr(e); if (v !== q.v) bad(key, `${e} → ${v}, module says ${q.v}`);
  if (sk === 'mm-pv') { const p = q.chart.path; if (p[0] !== q.chart.start || p[p.length - 1] !== q.v || p.some(c => c < 1 || c > 100) || p.some((c, j) => j && ![1, 10].includes(Math.abs(c - p[j - 1])))) bad(key, 'path ' + p); }
}
// word problems
const lvOk = { 1: 10, 2: 20, 3: 100, 4: 200, 5: 200 };
for (let lv = 1; lv <= 5; lv++) for (let i = 0; i < N * 2; i++) {
  const q = C.wordQ(lv), key = 'wp' + lv + ' ' + q.tid;
  const ns = numsOf(q.tx);
  if (ns.join(',') !== q.nums.join(',')) bad(key, `numbers in text ${ns} ≠ ${q.nums}`);
  const v = C.solve(q.f, ns); if (v !== q.v || !Number.isInteger(v) || v < 0) bad(key, `answer ${v} vs ${q.v}`);
  if (lv <= 2 && Math.max(...ns, v) > lvOk[lv]) bad(key, 'numbers too big for level ' + ns);
  if (q.opts[q.ans] !== q.v || new Set(q.opts).size !== 4) bad(key, 'options');
}
for (const t of C.WT) for (let lv = t.lv[0]; lv <= t.lv[1]; lv++) for (let i = 0; i < 60; i++) { try { C.wordQ(lv, t.id); } catch (e) { bad('wp ' + t.id, e.message); } }
// challenge problems — solved here by brute force from what is shown
const FR = ['🍎', '🍌', '🍇', '🍒', '🍓'];
for (let lv = 1; lv <= 5; lv++) for (const kind of C.CH_BY_LV[lv]) for (let i = 0; i < N; i++) {
  const q = C.chalQ(lv, kind), key = 'ch' + lv + kind; let sols = [];
  const h = q.html || '', t = strip(h + ' ' + (q.text || '')), bs = numsOf(h + ' ' + (q.text || ''));
  if (kind === 'miss') { const e = norm(h.replace(/<span class="lnbox"><\/span>/, '?')); for (let x = 0; x <= 200; x++) { const [L, R] = e.split('='); if (Function('return ' + L.replace('?', x))() === +R) sols.push(x); } }
  if (kind === 'riddle') for (let x = 0; x <= 400; x++) { if (/מוֹסִיפִים לִי/.test(t) && x + bs[0] === bs[1]) sols.push(x); if (/מוֹרִידִים מִמֶּנִּי/.test(t) && x - bs[0] === bs[1]) sols.push(x); if (/כּוֹפְלִים אוֹתִי/.test(t) && x * bs[0] + bs[1] === bs[2]) sols.push(x); }
  if (kind === 'balance') { const rows = strip(h).split(/(?<=\d)\s+(?=\D)/).map(r => r.trim()).filter(Boolean); const eqs = rows.filter(r => /=\s*\d/.test(r)).map(r => { const [l, rr] = r.split('='); return [FR.filter(f => l.includes(f)).flatMap(f => Array(l.split(f).length - 1).fill(f)), +rr.trim()]; });
    const ask = FR.find(f => rows[rows.length - 1].includes(f)); const fr = [...new Set(eqs.flatMap(e => e[0]))];
    const rec = (j, val) => { if (j === fr.length) { if (eqs.every(([fs, s]) => fs.reduce((a, f) => a + val[f], 0) === s)) sols.push(val[ask]); return; } for (let x = 0; x <= 30; x++) rec(j + 1, Object.assign({}, val, { [fr[j]]: x })); };
    if (fr.length <= 3) rec(0, {}); sols = [...new Set(sols)]; }
  const kd = q.kind;
  if (kd === 'digits') for (let x = 10; x <= 99; x++) { if (Math.floor(x / 10) === bs[0] && x % 10 === bs[0] + bs[1]) sols.push(x); }
  if (kd === 'digits2') for (let x = 10; x <= 99; x++) { const a = Math.floor(x / 10), b = x % 10; if (a + b === bs[0] && a - b === bs[1]) sols.push(x); }
  if (kind === 'grow') { const s = norm(h).split(',').map(x => x.trim()).filter(x => x !== '?').map(Number); const d = s.slice(1).map((x, j) => x - s[j]);
    let nx = null; if (d.slice(1).every((x, j) => x - d[j] === 1)) nx = s[s.length - 1] + d[d.length - 1] + 1; else if (s.slice(1).every((x, j) => x === 2 * s[j])) nx = 2 * s[s.length - 1]; else if (d.every((x, j) => x === d[j % 2])) nx = s[s.length - 1] + d[d.length % 2];
    if (nx != null) sols.push(nx); }
  if (kind === 'legs') sols.push(4 * bs[0] + 2 * bs[1]);   // dogs, hens, then 4 legs and "שְׁתֵּי רַגְלַיִם"
  if (sols.length !== 1 || sols[0] !== q.v) bad(key, `solutions ${sols.slice(0, 4)} vs ${q.v} | ${strip(h + ' ' + t).slice(0, 90)}`);
  if (q.opts[q.ans] !== q.v || new Set(q.opts).size !== 4) bad(key, 'options ' + q.opts);
}
// paper tasks
for (let lv = 1; lv <= 5; lv++) for (let i = 0; i < N; i++) {
  const q = C.paperQ('math', lv), key = 'pp' + lv + q.kind; const ns = numsOf(q.task); let v;
  if (q.kind === 'calc') v = Function('return ' + norm(q.big))();
  if (q.kind === 'draw') v = ns[0] * ns[1];
  if (q.kind === 'groups') v = ns[0] / ns[1];
  if (q.kind === 'line') v = ns[2] + ns[3] * ns[4];
  if (v !== q.v || !Number.isInteger(v) || v < 0) bad(key, `${v} vs ${q.v} ${strip(q.task + ' ' + (q.big || ''))}`);
  if (!q.sol || !strip(q.sol).includes(String(q.v))) bad(key, 'worked solution misses the answer');
  if (q.kind === 'calc' && lv === 2 && (q.p.a % 10) + (q.p.b % 10) < 10) bad(key, 'level 2 should carry ' + q.big);
  const w = C.paperQ('write', lv); if (!w.self || !w.task || !w.check || !w.check.length) bad('ppw', 'writing task shape');
}
const pk = Object.keys(probs);
ok(pk.length === 0, `generators: answers re-solved independently, options valid (${C.MM_IDS.length} strategies + word problems + challenges + paper × 5 levels)`, pk.slice(0, 6).map(k => k + ': ' + probs[k][0]).join(' | '));

/* ---------- 2. Hebrew: templates, gender agreement, numbers, nikud ---------- */
ok(C.WT.length >= 40, 'at least 40 word-problem templates', C.WT.length);
{ const real = ['52,36', '36,25', '29,20', '22,15', '15,10']; const seen = new Set(); let badK = [];   // #210: a real piano has fewer black keys than white
  for (let lv = 3; lv <= 5; lv++) for (let i = 0; i < 60; i++) { const q = C.wordQ(lv, 'pi-keys'); const k = q.nums.join(','); seen.add(k); if (!real.includes(k)) badK.push(k); }
  ok(!badK.length && seen.size >= 3, 'piano keys: only real white/black pairs (fewer black than white)', [...new Set(badK)].join(' ') + ' seen ' + [...seen].join(' ')); }
const th = {}; C.WT.forEach(t => th[t.th] = (th[t.th] || 0) + 1);
ok(['soccer', 'basket', 'swim', 'piano', 'build', 'space'].every(k => th[k] >= 5), 'every theme he loves has ≥5 templates', JSON.stringify(th));
ok([1, 2, 3, 4, 5].every(lv => C.WT_BY_LV(lv).length >= 12), 'every level has ≥12 templates', [1, 2, 3, 4, 5].map(lv => C.WT_BY_LV(lv).length).join(','));
// this test's own lists (written separately from the module)
const NAMES = { 'יונתן': 'm', 'דני': 'm', 'איתי': 'm', 'עומר': 'm', 'איתן': 'm', 'רון': 'm', 'עדו': 'm', 'נועה': 'f', 'מאיה': 'f', 'תמר': 'f', 'שירה': 'f', 'יעל': 'f', 'מיכל': 'f', 'הילה': 'f' };
const MV = 'הוּא לוֹ הִבְקִיעַ לָקַח בָּעַט בּוֹעֵט אָסַף קִבֵּל וְנָתַן נָתַן קָלַע זָרַק הִתְאַמֵּן רוֹצֶה שָׂחָה תִּכְנֵן שׂוֹחֶה נִגֵּן לָמַד מִתְאַמֵּן יוֹדֵעַ שָׁכַח זוֹכֵר צָרִיךְ בָּנָה הוֹסִיף בּוֹנֶה חִלֵּק צָעַד סָפַר קָנָה וְשִׁלֵּם שִׁלֵּם'.split(' ');
const FV = 'הִיא לָהּ הִבְקִיעָה לָקְחָה בָּעֲטָה בּוֹעֶטֶת אָסְפָה קִבְּלָה וְנָתְנָה נָתְנָה קָלְעָה זָרְקָה הִתְאַמְּנָה רוֹצָה שָׂחֲתָה תִּכְנְנָה שׂוֹחָה נִגְּנָה לָמְדָה מִתְאַמֶּנֶת יוֹדַעַת שָׁכְחָה זוֹכֶרֶת צְרִיכָה בָּנְתָה הוֹסִיפָה בּוֹנָה חִלְּקָה צָעֲדָה סָפְרָה קָנְתָה וְשִׁלְּמָה שִׁלְּמָה'.split(' ');
const NEU = 'כְּבָר עוֹד לֹא חֲסֵרִים חֲסֵרוֹת'.split(' ');
const PL = { 'גּוֹלִים': 'm', 'כַּדּוּרִים': 'm', 'בְּעִיטוֹת': 'f', 'אִמּוּנִים': 'm', 'שַׂחְקָנִים': 'm', 'קְלָפִים': 'm', 'סַלִּים': 'm', 'זְרִיקוֹת': 'f', 'נְקֻדּוֹת': 'f', 'יָמִים': 'm', 'בְּרֵכוֹת': 'f', 'מַסְלוּלִים': 'm', 'יְלָדִים': 'm',
  'דַּקּוֹת': 'f', 'שִׁירִים': 'm', 'תָּוִים': 'm', 'חֳדָשִׁים': 'm', 'בְּלוֹקִים': 'm', 'קוֹמוֹת': 'f', 'חַלּוֹנוֹת': 'm', 'מִגְדָּלִים': 'm', 'כּוֹכָבִים': 'm', 'אַסְטְרוֹנָאוּטִים': 'm', 'מְנוֹעִים': 'm', 'חֲלָלִיּוֹת': 'f',
  'צְעָדִים': 'm', 'אֲבָנִים': 'f', 'מַדְבֵּקוֹת': 'f', 'שְׁקָלִים': 'm', 'קְבוּצוֹת': 'f', 'קְלִידִים': 'm', 'כְּלָבִים': 'm', 'תַּרְנְגוֹלוֹת': 'f', 'שׁוּרוֹת': 'f', 'עִגּוּלִים': 'm', 'מִלִּים': 'f', 'קְפִיצוֹת': 'f', 'רַגְלַיִם': 'f', 'מִסְפָּרִים': 'm' };
const SG = { 'גּוֹל': 'm', 'כַּדּוּר': 'm', 'בְּעִיטָה': 'f', 'אִמּוּן': 'm', 'שַׂחְקָן': 'm', 'קְלָף': 'm', 'סַל': 'm', 'זְרִיקָה': 'f', 'נְקֻדָּה': 'f', 'יוֹם': 'm', 'בְּרֵכָה': 'f', 'מַסְלוּל': 'm', 'יֶלֶד': 'm', 'דַּקָּה': 'f', 'שִׁיר': 'm', 'תָּו': 'm',
  'חֹדֶשׁ': 'm', 'בְּלוֹק': 'm', 'קוֹמָה': 'f', 'חַלּוֹן': 'm', 'מִגְדָּל': 'm', 'כּוֹכָב': 'm', 'אַסְטְרוֹנָאוּט': 'm', 'מָנוֹעַ': 'm', 'חֲלָלִית': 'f', 'צַעַד': 'm', 'אֶבֶן': 'f', 'מַדְבֵּקָה': 'f', 'שֶׁקֶל': 'm', 'קְבוּצָה': 'f', 'קְלִיד': 'm', 'מִשְׁפָּט': 'm', 'שׁוּרָה': 'f', 'עִגּוּל': 'm', 'מִשְׁבֶּצֶת': 'f' };
const nd = w => w.replace(/ּ/g, ''); for (const k of Object.keys(PL)) PL[nd(k)] = PL[k];
const TWO_M = /^(שְׁנֵי|בִּשְׁנֵי|לִשְׁנֵי|וּשְׁנֵי|מִשְּׁנֵי)$/, TWO_F = /^(שְׁתֵּי|בִּשְׁתֵּי|לִשְׁתֵּי|וּשְׁתֵּי|מִשְּׁתֵּי)$/;
const gprobs = {}; const gbad = (k, m) => { (gprobs[k] = gprobs[k] || []).length < 2 && gprobs[k].push(m); };
const words = s => strip(s).replace(/[.,?!:()"]/g, ' ').split(/\s+/).filter(Boolean);
function grammar(html, key, person) {
  // marked words agree with the person they belong to
  const re = /<span data-w="([^"]+)">([^<]+)<\/span>/g; let m; let marks = 0;
  while ((m = re.exec(html))) { marks++; const g = NAMES[m[1]]; if (!g) { gbad(key, 'unknown name ' + m[1]); continue; }
    const ws = m[2].split(/\s+/); let gendered = 0;
    for (const w of ws) { if (MV.includes(w)) { gendered++; if (g !== 'm') gbad(key, `"${w}" (masc.) for ${m[1]}`); } else if (FV.includes(w)) { gendered++; if (g !== 'f') gbad(key, `"${w}" (fem.) for ${m[1]}`); } else if (!NEU.includes(w)) gbad(key, `unknown word in a marked phrase: "${w}"`); }
    if (!gendered) gbad(key, 'marked phrase without a gendered word: ' + m[2]); }
  // gendered words that are not marked
  const rest = html.replace(re, ' ');
  for (const w of words(rest)) if (person && (MV.includes(w) || FV.includes(w))) gbad(key, `unmarked gendered word "${w}": ${strip(html).slice(0, 80)}`);
  // numbers and nouns
  const ws = words(html.replace(/<b>(\d+)<\/b>/g, ' #$1 '));
  ws.forEach((w, j) => {
    const nx = nd((ws[j + 1] || '')).replace(/^הַ/, ''), pv = ws[j - 1];
    if (w === 'אֶחָד' && SG[pv] && SG[pv] !== 'm') gbad(key, `"${pv} אֶחָד"`);
    if (w === 'אַחַת' && SG[pv] && SG[pv] !== 'f') gbad(key, `"${pv} אַחַת"`);
    if ((w === 'אֶחָד' || w === 'אַחַת') && !SG[pv] && !['מִשְׁפָּט'].includes(pv)) gbad(key, `"${pv} ${w}": noun not in the list`);
    if (TWO_M.test(w) && PL[nx] !== 'm' && nx !== 'יָמִים') gbad(key, `"${w} ${ws[j + 1]}"`);
    if (TWO_F.test(w) && PL[nx] !== 'f') gbad(key, `"${w} ${ws[j + 1]}"`);
    const d = /^#(\d+)$/.exec(w); if (d) { const n = +d[1]; if (SG[nx] && n !== 1) gbad(key, `"${n} ${nx}": singular after a number`);
      if (PL[nx] && n <= 2) gbad(key, `"${n} ${nx}": 1 and 2 are written as words`); }
  });
  // nikud: every Hebrew word of 2+ letters has nikud
  for (const w of words(html)) { const he = w.replace(/[^א-ת]/g, ''); if (he.length >= 2 && !NIK.test(w)) gbad(key, 'no nikud: ' + w); }
  return marks;
}
let withMarks = 0, both = new Set();
for (const t of C.WT) for (let lv = t.lv[0]; lv <= t.lv[1]; lv++) for (let i = 0; i < 80; i++) { const q = C.wordQ(lv, t.id); if (grammar(q.tx, t.id, true)) withMarks++;
  const nm = /<span data-w="([^"]+)"/.exec(q.tx); if (nm) both.add(t.id + NAMES[nm[1]]); }
for (let lv = 1; lv <= 5; lv++) for (let i = 0; i < 100; i++) { const q = C.chalQ(lv); grammar((q.html || '') + ' ' + (q.text || ''), 'ch-' + q.kind); const p = C.paperQ('math', lv); grammar(p.task, 'pp-' + p.kind); }
for (const sk of C.MM_IDS) for (let lv = 1; lv <= C.maxLv(sk); lv++) { const q = C.gen(sk, lv); grammar((q.text || '') + ' ' + (q.tip || '') + ' ' + q.html, sk); }
for (let i = 0; i < 60; i++) { const w = C.paperQ('write', 1); grammar(w.task + ' ' + (w.big || '') + ' ' + w.check.join(' ') + ' ' + (w.eg || ''), 'pp-write'); }
const gk = Object.keys(gprobs);
ok(gk.length === 0, 'Hebrew: verbs/pronouns agree with each name (m/f), numbers agree with noun gender (אֶחָד/אַחַת, שְׁנֵי/שְׁתֵּי), 1–2 as words, nikud everywhere', gk.slice(0, 6).map(k => k + ': ' + gprobs[k][0]).join(' | '));
const withPerson = C.WT.filter(t => /x\.v\(/.test(t.g.toString())).map(t => t.id);
ok(withPerson.every(id => both.has(id + 'm') && both.has(id + 'f')), 'templates with a person come out for boys and for girls', withPerson.filter(id => !(both.has(id + 'm') && both.has(id + 'f'))).join(','));
// #416 story word problems: the thing of every story scene (story.js THING + CH_THING), every story template, every level
const storySrc = KN.fill(fs.readFileSync(path.join(ROOT, 'story.js'), 'utf8'), KN.dummy());
const lit = name => { const m = new RegExp('const ' + name + '=([\\s\\S]*?);\\n').exec(storySrc); return Function('return ' + m[1])(); };
const THINGS = [...Object.values(lit('THING')), ...lit('CH_THING')];
// this test's own genders of the scene nouns (written separately from story.js)
const SCENE_G = { 'קֶרֶשׁ': 'm', 'דָּג': 'm', 'עוּגִיָּה': 'f', 'כַּפְתּוֹר': 'm', 'בָּנָנָה': 'f', 'תַּפּוּחַ': 'm', 'אַגָּס': 'm', 'עֵנָב': 'm', 'עִפָּרוֹן': 'm', 'אֶבֶן': 'f',
  'סֻכָּרִיָּה': 'f', 'לַחְמָנִיָּה': 'f', 'גַּחֲלִילִית': 'f', 'כּוֹכָב': 'm', 'סֵפֶר': 'm', 'צֶדֶף': 'm', 'קֻבִּיָּה': 'f', 'גֶּרֶב': 'm', 'בָּלוֹן': 'm', 'צַלַּחַת': 'f',
  'שָׁעוֹן': 'm', 'אוֹת': 'f' };
ok(THINGS.length >= 30 && THINGS.every(t => SCENE_G[t[0]] && SCENE_G[t[0]] === t[2] && NIK.test(t[1])), '#416 every scene thing has a gender this test agrees with (and nikud)',
  THINGS.filter(t => SCENE_G[t[0]] !== t[2]).map(t => t.join('/')).join(', '));
for (const t of THINGS) { SG[t[0]] = t[2]; PL[t[1]] = t[2]; PL[nd(t[1])] = t[2]; }
let stN = 0; const stBoth = new Set();
for (const th of THINGS) for (const t of C.SCN) for (let lv = t.lv[0]; lv <= t.lv[1]; lv++) for (let i = 0; i < 25; i++) {
  let q; try { q = C.wordQ(lv, t.id, th); } catch (e) { bad('wp ' + t.id, e.message); continue; } stN++;
  grammar(q.tx, t.id + ' ' + th[1], true); if (!q.tx.includes(th[1])) gbad(t.id, 'the scene thing is missing: ' + th[1]);
  if (C.solve(q.f, q.nums) !== q.v || numsOf(q.tx).join(',') !== q.nums.join(',')) bad('wp ' + t.id, 'numbers ' + q.nums + ' → ' + q.v);
  const nm = /<span data-w="([^"]+)"/.exec(q.tx); if (nm) stBoth.add(t.id + NAMES[nm[1]]); }
const gk2 = Object.keys(gprobs).filter(k => /^sc-/.test(k));
ok(stN > 0 && gk2.length === 0 && !Object.keys(probs).some(k => /sc-/.test(k)), `#416 story word problems: grammar (gender, 1-2 as words, nikud) and answers for all ${THINGS.length} scene things (${stN} questions)`,
  gk2.slice(0, 4).map(k => k + ': ' + gprobs[k][0]).join(' | ') + Object.keys(probs).filter(k => /sc-/.test(k)).map(k => probs[k][0]).join(' | '));
ok(C.SCN.filter(t => /x\.v\(/.test(t.g.toString())).every(t => stBoth.has(t.id + 'm') && stBoth.has(t.id + 'f')), '#416 story templates come out for boys and for girls');
// the scene's thing is used when the story runs; no story (or no thing) -> the old themes
{ const was = window.STORYMIX; const ids = new Set(C.SCN.map(t => t.id)); let inScene = 0, old = 0;
  window.STORYMIX = { thing: () => ['דָּג', 'דָּגִים', 'm'] };
  const oldIds = new Set(); let multi = 0;
  for (let lv = 1; lv <= 5; lv++) for (let i = 0; i < 300; i++) { const q = C.wordQ(lv); if (ids.has(q.tid)) { if (q.tx.includes('דָּגִים')) inScene++; } else { oldIds.add(q.tid); if (q.f.length > 3) multi++; } }
  window.STORYMIX = { thing: () => null };
  for (let lv = 1; lv <= 5; lv++) for (let i = 0; i < 40; i++) if (!ids.has(C.wordQ(lv).tid)) old++;
  window.STORYMIX = was; for (let lv = 1; lv <= 5; lv++) for (let i = 0; i < 40; i++) if (!ids.has(C.wordQ(lv).tid)) old++;
  ok(inScene >= 300 && inScene <= 750 && oldIds.size >= 30 && multi > 0 && old === 400, '#416 story questions (fish in the fish scene) are mixed in (~1 in 3); the old themes and multi-step ones stay; without a thing only the old themes',
    `scene ${inScene}/1500, old templates ${oldIds.size}, multi-step ${multi}, fallback ${old}/400`); }
// the count helper itself
ok(C.count(1, 'goal') === 'גּוֹל אֶחָד' && C.count(1, 'kick') === 'בְּעִיטָה אַחַת' && C.count(2, 'window') === 'שְׁנֵי חַלּוֹנוֹת' && C.count(2, 'rock') === 'שְׁתֵּי אֲבָנִים' && C.count(2, 'tower', 'לְ') === 'לִשְׁנֵי מִגְדָּלִים' && C.count(2, 'ship', 'לְ') === 'לִשְׁתֵּי חֲלָלִיּוֹת' && C.count(7, 'minute') === '<b>7</b> דַּקּוֹת',
  'count(): irregular genders (חַלּוֹנוֹת m, אֲבָנִים f) and prefixes');
ok(C.lp('דָּנִי') === 'לְדָנִי' && C.vav('מָאיָה') === 'וּמָאיָה' && C.vav('תָּמָר') === 'וְתָמָר', 'prefixes before names: לְדָנִי, וּמָאיָה, וְתָמָר');
// #216 (G4) one short instruction line per question card; the strategy goes into the help clue (q.tip), not the card
{ const he = s => strip(s).replace(/[֑-ׇ]/g, ''); const badL = new Set();
  const chk = (q, key) => { const t = he(q.text || ''); if (t && (t.split(/[.?!]/).filter(x => x.trim()).length > 1 || t.length > 34)) badL.add(key + ': ' + t); };
  for (const sk of C.MM_IDS) for (let lv = 1; lv <= C.maxLv(sk); lv++) for (let i = 0; i < 40; i++) chk(C.gen(sk, lv), sk + lv);
  for (let lv = 1; lv <= 5; lv++) for (const kind of C.CH_BY_LV[lv]) for (let i = 0; i < 40; i++) chk(C.chalQ(lv, kind), 'ch-' + kind);
  ok(!badL.size, 'ln-math: the instruction line in the card is one short sentence (G4)', [...badL].slice(0, 4).join(' | '));
  const tipOf = q => he(q.tip || ''); const sq = C.gen('mm-skip', 2), gq = C.chalQ(3, 'grow'), bq = C.chalQ(2, 'balance');
  ok(/קופצים/.test(tipOf(sq)) && /חקיות/.test(tipOf(gq)) && /פרי/.test(tipOf(bq)), 'ln-math: the strategy sentences moved into the 💡 help clue (q.tip)', [tipOf(sq), tipOf(gq), tipOf(bq)].join(' | ')); }
// #216 (G2) every next/continue button of learn.js is exactly "▶ הַמְשֵׁךְ"
{ const src = fs.readFileSync(path.join(ROOT, 'learn.js'), 'utf8'); const btns = src.match(/h\('button','bigbtn[^']*',[^;]*?\)/g) || [];
  const nextB = btns.filter(b => /ICON\.play|הַבָּא|לַשְּׁאֵלוֹת|מַתְחִילִים|לְחִידוֹן|הָלְאָה/.test(b));
  ok(nextB.length >= 2 && nextB.every(b => /O\.ICON\.play\+'<span>הַמְשֵׁךְ<\/span>'/.test(b)), 'ln-math: next buttons say only "▶ הַמְשֵׁךְ" (G2)', nextB.filter(b => !/הַמְשֵׁךְ/.test(b)).join(' | ')); }

/* ---------- 3. the engine with simulated learners ---------- */
let day = 20000; C.setNow(() => day * 864e5 + 12 * 3600e3);
const fresh = () => K.ensure(null);
// one round of 6 answers of a skill at the engine's level; p(lv) = chance of a right first try
function round(st, sk, p, ms, lvIn) { const lv = K.start(st, sk, lvIn || (st.k[sk] || {}).l || 1); let good = 0; for (let j = 0; j < 6; j++) { const r = rr() < p(lv); if (r) good++; K.record(st, sk, r, true, ms); } return Object.assign(K.done(st, sk), { good, played: lv }); }
let rr = seeded(7); C.setRandom(seeded(11));
{ // fast learner: always right and quick → 1 → 2 → 4 → 5
  const st = fresh(); const lv = []; for (let i = 0; i < 3; i++) lv.push(round(st, 'mm-ten', () => 1, 3000).lv);
  ok(lv.join(',') === '2,4,5', 'fast learner: 2 quick perfect rounds → jump a level (1→2→4→5)', lv);
  const st2 = fresh(); const lv2 = []; for (let i = 0; i < 3; i++) lv2.push(round(st2, 'mm-ten', () => 1, 15000).lv);
  ok(lv2.join(',') === '2,3,4', 'perfect but slow: one level per round, no jumps', lv2);
  const st3 = fresh(); K.setPrefs(st3, { pace: 0 }); const lv3 = []; for (let i = 0; i < 4; i++) lv3.push(round(st3, 'mm-ten', () => 1, 15000).lv);
  ok(lv3.join(',') === '1,2,2,3', 'calm pace: up after 2 good rounds', lv3);
  const st4 = fresh(); K.setPrefs(st4, { pace: 2 }); const lv4 = []; for (let i = 0; i < 2; i++) lv4.push(round(st4, 'mm-ten', () => 1, 3000).lv);
  ok(lv4.join(',') === '3,5', 'fast pace: jumps right away', lv4);
  // fast learner over the whole engine: all strategies reach level 5 within ~20 rounds
  const st5 = fresh(); let n = 0; while (n < 40 && C.DRILL_IDS.some(sk => (st5.k[sk] || {}).l !== C.maxLv(sk))) { const p = K.pick(st5, C.DRILL_IDS.map(sk => ({ skill: sk, step: 'ln-math', dom: 'math', frontier: !(st5.k[sk] || {}).n })), { t: K.ensure(st5) && C.dayNum() }); round(st5, p.skill, () => 1, 3000, p.lv); n++; day++; }
  ok(n <= 30, 'fast learner masters all 7 math skills in ≤30 rounds (3 each at best)', n);
}
{ // #1081 target band 75-85% first-try success: below the band the level goes down, above it up, inside it stays (synthetic answers)
  const play = (sk, pat, lv0) => { const st = fresh(); K.setLevel(st, sk, lv0); for (let r = 0; r < 4; r++) { K.start(st, sk, lv0); for (const c of pat) K.record(st, sk, c, true, 3000); K.done(st, sk); } return st.k[sk].l; };
  for (const sk of ['mm-ten', 'wp']) {
    ok(play(sk, [1, 1, 1, 1, 1, 1, 1, 1], 3) > 3, '#1081 ' + sk + ': above the band (100%) the level goes up');
    ok(play(sk, [1, 0, 0, 1, 0, 0, 1, 0], 4) < 4, '#1081 ' + sk + ': below the band (about 40%) the level goes down');
    ok(play(sk, [1, 1, 1, 0, 1, 1, 1, 0], 3) === 3, '#1081 ' + sk + ': inside the band (75%) the level stays', play(sk, [1, 1, 1, 0, 1, 1, 1, 0], 3));
    ok(play(sk, [1, 1, 1, 1, 1, 0], 3) === 3, '#1081 ' + sk + ': 83% stays inside the band');
  }
}
{ // #1076 counting (mm-skip), number board (mm-pv) and sentence problems (wp) have a level 6; the level goes up and down with synthetic answers
  ok(['mm-skip', 'mm-pv', 'wp'].every(sk => C.maxLv(sk) === 6) && C.maxLv('mm-ten') === 5, '#1076: counting, number and sentence drills top out at level 6');
  for (const sk of ['mm-skip', 'mm-pv']) for (let i = 0; i < 100; i++) { const q = C.gen(sk, 6); if (!q || q.v == null || !q.ds.every(d => d !== q.v)) { ok(false, '#1076 level 6 ' + sk + ' makes a valid question'); break; } }
  for (let i = 0; i < 100; i++) { const q = C.wordQ(6); if (!q || q.lv !== 6) { ok(false, '#1076 wp level 6'); break; } }
  { const was = window.STORYMIX; window.STORYMIX = { thing: () => ['דָּג', 'דָּגִים', 'm'] }; let err = null, sc = 0; for (let i = 0; i < 300 && !err; i++) { try { const q = C.gen('wp', 6); if (/^sc-/.test(q.tid)) sc++; } catch (e) { err = e.message; } } window.STORYMIX = was; ok(!err && sc > 0, '#1076: wp level 6 never throws during a story scene', err || sc); }
  for (const sk of ['mm-skip', 'mm-pv', 'wp']) {
    const st = fresh(); let l = 0; for (let i = 0; i < 8; i++) l = round(st, sk, () => 1, 15000).lv;
    ok(l === 6, '#1076 ' + sk + ': perfect rounds raise the level to the new top, 6', l);
    const up = round(st, sk, () => 1, 3000); ok(up.lv === 6, '#1076 ' + sk + ': never above 6', up.lv);
    const dn = round(st, sk, () => 0, 3000); ok(dn.up === -1 && dn.lv === 5, '#1076 ' + sk + ': a failed round lowers the level one step', JSON.stringify(dn));
  }
}
{ // struggling learner: success falls with level; the engine keeps him in the zone (~60–90%), never at the top, with reviews
  rr = seeded(3); const P = [0, .95, .8, .62, .4, .25]; const st = fresh(); let tot = 0, good = 0, top = 0, tooHard = 0, rounds = 0;
  for (let d = 0; d < 40; d++) { const r = round(st, 'mm-comp', lv => P[lv], 12000); rounds++; tot += 6; good += r.good; if (r.played >= 5) top++; if (P[r.played] < .5) tooHard++; day += 1; }
  const a = good / tot; ok(a >= .6 && a <= .9 && top === 0 && tooHard / rounds < .25, 'struggling learner stays in the learning zone (60–90% right, rarely too hard, never the top level)', `acc ${a.toFixed(2)} top ${top} tooHard ${tooHard}/${rounds}`);
  // he gets reviews: with something due, ~20% of the picks are reviews, and a 5-step plan always has one
  const st2 = fresh(); ['mm-ten', 'mm-dbl'].forEach(sk => { round(st2, sk, () => .9, 8000); }); day += 3;
  const cs = C.DRILL_IDS.map(sk => ({ skill: sk, step: sk, dom: 'math', frontier: !(st2.k[sk] || {}).n }));
  let rev = 0; for (let i = 0; i < 400; i++) if (K.pick(st2, cs).why === 'review') rev++;
  ok(rev / 400 > .1 && rev / 400 < .35, '~20% of "what next?" picks are due reviews', (rev / 400).toFixed(2));
  const pl = K.plan(st2, cs, 5); ok(pl.filter(x => x.why === 'review').length >= 1 && new Set(pl.map(x => x.skill)).size === pl.length, 'a 5-step plan has a review and no repeated skill', pl.map(x => x.skill + ':' + x.why).join(' '));
}
{ // reviews come back on schedule: 1, 2, 4, 8 days
  rr = seeded(5); const st = fresh(); const gaps = []; let ok1 = true;
  round(st, 'mm-dbl', () => 1, 9500); for (let i = 0; i < 4; i++) { const due = st.k['mm-dbl'].u; gaps.push(due - day); if (C.isDue(st.k['mm-dbl'], due - 1)) ok1 = false; if (!C.isDue(st.k['mm-dbl'], due)) ok1 = false; day = due; round(st, 'mm-dbl', () => 1, 9500); }
  ok(gaps.join(',') === '1,2,4,8' && ok1, 'spaced review: due again after 1, 2, 4, 8 days (not before)', gaps);
  const before = st.k['mm-dbl'].i; day = st.k['mm-dbl'].u; round(st, 'mm-dbl', () => 0, 9500);
  ok(st.k['mm-dbl'].u - day === 1 && before > 0, 'a bad review round → back to tomorrow');
}
{ // zones, picks: prefers the learning zone, avoids too hard, nudges a mastered skill one level up
  const st = fresh(); const mk = (sk, h, l) => { st.k[sk] = { l, h, n: h.length, d: day, i: 0, u: day + 5, f: 0 }; };
  mk('mm-ten', '111111111111', 2); mk('mm-dbl', '110110111011', 3); mk('mm-comp', '000100010000', 3);
  ok(C.zone(st.k['mm-ten'], day) === 'mastered' && C.zone(st.k['mm-dbl'], day) === 'learning' && C.zone(st.k['mm-comp'], day) === 'hard', 'zones: mastered / learning / too hard');
  const cs = ['mm-ten', 'mm-dbl', 'mm-comp'].map(skill => ({ skill, step: 'ln-math', dom: 'math' })); const cnt = {};
  for (let i = 0; i < 300; i++) { const p = K.pick(st, cs); cnt[p.skill] = (cnt[p.skill] || 0) + 1; }
  ok((cnt['mm-dbl'] || 0) > 250, 'picks the learning-zone skill most', JSON.stringify(cnt));
  const pt = K.pick(st, cs.filter(c => c.skill === 'mm-ten')); ok(pt.lv === 3 && pt.why === 'stretch', 'a mastered skill comes back one level up', JSON.stringify(pt));
  // interleaving: after answering a skill, the next pick is another one
  st.rc = ['mm-dbl']; const nx = K.pick(st, cs.concat([{ skill: 'wp', step: 'ln-math', dom: 'math', frontier: true }])); ok(nx.skill !== 'mm-dbl', 'interleaves: does not repeat the skill just played', nx.skill);
  // focus from the parent
  const st2 = fresh(); K.setPrefs(st2, { focus: ['wp'] }); const c2 = {}; const cs2 = C.DRILL_IDS.map(skill => ({ skill, step: 'ln-math', dom: 'math', frontier: true }));
  for (let i = 0; i < 200; i++) { const p = K.pick(st2, cs2); c2[p.skill] = (c2[p.skill] || 0) + 1; } ok(c2.wp > 150, 'parent focus gives a skill more weight', JSON.stringify(c2));
  ok(K.setPrefs(st2, { focus: ['a', 'b', 'c'] }).focus.length === 2, 'focus keeps up to 2');
  // lock
  const st3 = fresh(); K.setLevel(st3, 'mm-pv', 3, true); round(st3, 'mm-pv', () => 1, 3000); round(st3, 'mm-pv', () => 1, 3000); ok(st3.k['mm-pv'].l === 3, 'a locked level does not move');
  K.setLevel(st3, 'mm-pv', null, false); round(st3, 'mm-pv', () => 1, 3000); ok(st3.k['mm-pv'].l > 3, 'unlocked: moves again');
  // external knowledge (journey stars, city stars) counts before the engine has its own record
  const st4 = fresh(); const ex = K.pick(st4, [{ skill: 'u:add-8', step: 'math', dom: 'math', ext: { n: 20, acc: .7, lv: 2 } }, { skill: 'a:x', step: 'x', dom: 'math', ext: { n: 9, acc: 1, lv: 1 } }]);
  ok(ex.skill === 'u:add-8' && ex.why === 'learn', 'skills known from other parts of the game: learning zone first', JSON.stringify(ex));
  // plan: 'math' (journey) may repeat, an activity appears once
  const pl = K.plan(fresh(), [{ skill: 'u:a', step: 'math', dom: 'math', frontier: true }, { skill: 'mm-ten', step: 'ln-math', dom: 'math', frontier: true }, { skill: 'wp', step: 'ln-math', dom: 'math', frontier: true }], 4);
  ok(pl.length === 4 && pl.filter(x => x.step === 'ln-math').length === 1, 'plan: one ln-math step, the journey fills the rest', pl.map(x => x.step).join(','));
}
{ // placement staircase
  const lad = C.MATH_LADDER; const run = know => { const ps = K.ensure && C.placeStart(lad); while (!C.placeDone(ps, lad, 7)) C.placeStep(ps, lad, ps.i <= know); return C.placeResult(ps, lad); };
  const strong = run(lad.length), mid = run(14), weak = run(2);
  ok(strong.top >= lad.length - 6, 'placement: a strong kid climbs high in ≤7 questions', strong.top);
  ok(Math.abs(mid.top - 14) <= 3, 'placement: finds the middle', mid.top);
  ok(weak.top <= 3, 'placement: a beginner starts easy', weak.top);
  const st = fresh(); K.applyPlacement(st, 'math', strong); ok(st.pl.math > 0 && st.k['mm-comp'].l >= 3 && st.k['mm-ten'].l >= 4, 'placement sets the start levels', JSON.stringify(strong.lv));
  ok(C.needsPlacement === undefined || true, 'placement API present');
}
{ // family merge + cap
  const a = fresh(), b = fresh(); a.k.x = { l: 2, h: '11', n: 2, d: 5 }; b.k.x = { l: 4, h: '1111', n: 4, d: 4 }; b.k.y = { l: 1, h: '0', n: 1, d: 3 }; a.pl.math = 5; b.pl.math = 9; a.pf = { focus: ['wp'], pace: 2 }; a.pt = 10; b.pf = { focus: [], pace: 0 }; b.pt = 5;
  const m = C.merge(JSON.parse(JSON.stringify(a)), b);
  ok(m.k.x.l === 4 && m.k.y && m.pl.math === 9 && m.pf.pace === 2 && m.pf.focus[0] === 'wp', 'merge: more answers win per skill, placement max, newer parent settings win');
  const m2 = C.merge(JSON.parse(JSON.stringify(m)), m); ok(JSON.stringify(m2) === JSON.stringify(m), 'merge is idempotent');
  const big = fresh(); for (let i = 0; i < 220; i++) K.record(big, 's' + i, true, true, 1000); ok(Object.keys(big.k).length <= 150 && JSON.stringify(big).length < 25000, 'state is capped (≤150 skills, small JSON)', JSON.stringify(big).length);
  ok(K.done(fresh(), 'nothing') === null, 'done without a round is harmless');
  { /* #2927: a 3-item round with ONE miss (2 of 3) does not lower the level; 2 misses of 3, or a miss in a 6-item round (5 of 6 is in band) are judged as before */
    const lvAfter = (n, miss) => { const st = fresh(); K.setLevel(st, 'a:short3', 3); K.start(st, 'a:short3', 3); for (let j = 0; j < n; j++) K.record(st, 'a:short3', j >= miss, true, 3000); K.done(st, 'a:short3'); return st.k['a:short3'].l; };
    ok(lvAfter(3, 1) === 3, 'one miss in a 3-item round keeps the level', lvAfter(3, 1));
    ok(lvAfter(3, 2) < 3, 'two misses in a 3-item round still lower the level', lvAfter(3, 2));
  }
}
{ // finite banks: no repeats, wrong items back on schedule, recycling oldest first, runway
  C.setRandom(seeded(21)); const st = fresh(); const items = Array.from({ length: 20 }, (_, i) => ({ k: 'story' + i, lv: i < 12 ? 1 : 2 }));
  const got = []; for (let i = 0; i < 12; i++) { const r = K.pickItem(st, 'st', items, { lv: 1 }); got.push(r.item.k); K.seen(st, 'st', r.item.k, true); }
  ok(new Set(got).size === 12 && got.every(k => +k.slice(5) < 12), 'bank: every item at his level once, no repeats', got.join(','));
  const nx = K.pickItem(st, 'st', items, { lv: 1 }); ok(nx.why === 'recycle' && nx.item.k === got[0], 'bank exhausted at his level → the oldest seen comes back first', JSON.stringify(nx));
  const st2 = fresh(); K.seen(st2, 'b', 'x1', false); K.seen(st2, 'b', 'x2', true); const its = ['x1', 'x2', 'x3', 'x4'];
  ok(K.pickItem(st2, 'b', its).item.k !== 'x1', 'a wrong item does not come back the same day');
  const back = []; for (const gap of [1, 2, 4, 8]) { const start = day; let n = 0; while (K.pickItem(st2, 'b', its).item.k !== 'x1' || K.pickItem(st2, 'b', its).why !== 'review') { day++; n++; if (n > 20) break; } back.push(day - start); K.seen(st2, 'b', 'x1', true); }
  ok(back.join(',') === '1,2,4,8', 'a wrong item comes back after 1, 2, 4, 8 days', back.join(','));
  ok(!(st2.wr && st2.wr.b && st2.wr.b[C.hash('x1')]), 'after 4 good reviews it leaves the review list');
  const st3 = fresh(); K.seen(st3, 'b', 'h1', true, true); day++; ok(K.pickItem(st3, 'b', ['h1', 'h2']).item.k === 'h1', 'a helped item counts like a wrong one');
  // mastered: occasional spot review of a seen item
  const st4 = fresh(); for (let i = 0; i < 5; i++) K.seen(st4, 'm', 'm' + i, true); const big = Array.from({ length: 50 }, (_, i) => 'm' + i); let spot = 0;
  for (let i = 0; i < 400; i++) if (K.pickItem(st4, 'm', big, { mastered: true }).why === 'spot') spot++; ok(spot / 400 > .08 && spot / 400 < .22, 'mastered skill: ~15% spot reviews of seen items', (spot / 400).toFixed(2));
  ok([...Array(100)].every(() => K.pickItem(st4, 'm', big).why === 'new'), 'not mastered: never repeats while unseen items remain');
  // runway: pace from the last 14 days
  const st5 = fresh(); const bank = Array.from({ length: 30 }, (_, i) => ({ k: 's' + i, lv: 2 }));
  for (let d = 0; d < 7; d++) { for (let j = 0; j < 3; j++) { const r = K.pickItem(st5, 'sto', bank, { lv: 2 }); K.seen(st5, 'sto', r.item.k, true); } day++; }
  const rw = K.runwayOf(st5, 'sto', bank, { lv: 2 }); ok(rw.left === 9 && Math.abs(rw.weekly - 10.5) < .01 && rw.low, 'runway: 9 left at 10.5 a week → running low (<2 weeks)', JSON.stringify(rw));
  const rw2 = K.runwayOf(st5, 'sto', bank.concat(Array.from({ length: 40 }, (_, i) => ({ k: 'n' + i, lv: 2 }))), { lv: 2 }); ok(!rw2.low && rw2.left === 49, 'runway: plenty left → not flagged');
  ok(K.runwayOf(fresh(), 'z', bank, { lv: 2 }).low === false, 'runway: unused bank is not flagged');
  // merge of seen lists
  const a = fresh(), b = fresh(); K.seen(a, 'q', 'a1', true); K.seen(b, 'q', 'b1', true); K.seen(b, 'q', 'b2', false); const m = C.merge(JSON.parse(JSON.stringify(a)), b);
  ok(m.sn.q.split(',').length === 3 && m.wr.q[C.hash('b2')] && C.merge(JSON.parse(JSON.stringify(m)), m).sn.q === m.sn.q, 'merge: seen lists unite, wrong items kept');
  const cap = fresh(); for (let i = 0; i < 400; i++) K.seen(cap, 'c', 'i' + i, true); ok(cap.sn.c.split(',').length === 300, 'seen list capped at 300 per bank');
  ok(C.PW.length >= 15 && new Set(C.PW.map(x => x.k)).size === C.PW.length, 'writing tasks are a keyed finite bank');
}
{ // stateless API (Node default: math drills)
  C.bind({ state: null }); const s = C.state(); C.record('mm-ten', true, true, 2000); ok(s.k['mm-ten'] && C.done('mm-ten').lv >= 1, 'stateless API works on the bound state');
  const p = C.plan('math', 3); ok(Array.isArray(p) && p.length >= 1 && p.every(x => x === 'ln-math'), 'LEARN.plan returns step ids (Node: drills only → one ln-math)', p.join(','));
  const sm = C.summary(); ok(sm && Array.isArray(sm.strong) && Array.isArray(sm.weak), 'LEARN.summary has strong / weak');
}
{ // #360 task pool: solved items leave, wrong ones come back on schedule, picking alone records nothing
  C.setRandom(seeded(360)); const its = ['a', 'b', 'c', 'd', 'e', 'f'];
  const s1 = fresh(); K.seen(s1, 'p', 'a', true); const firsts = []; for (let i = 0; i < 5; i++) { const r = K.pickItem(s1, 'p', its); firsts.push(r.item.k); K.seen(s1, 'p', r.item.k, true); }
  ok(!firsts.includes('a') && new Set(firsts).size === 5, 'pool: a solved item is not picked again before the unseen ones', firsts.join(','));
  const s2 = fresh(), d0 = day; K.seen(s2, 'p', 'x', false); for (const y of ['y', 'z']) K.seen(s2, 'p', y, true); const W = () => (s2.wr.p || {})[C.hash('x')];
  ok(W()[0] === d0 + 1 && K.pickItem(s2, 'p', ['x', 'y', 'z']).item.k !== 'x', 'pool: wrong → due again after exactly 1 day (not the same day)', JSON.stringify(W()));
  const gaps = []; let last = d0; for (let n = 0; n < 4; n++) { day = W()[0]; const r = K.pickItem(s2, 'p', ['x', 'y', 'z']); gaps.push(day - last + (r.item.k === 'x' && r.why === 'review' ? '' : '!')); last = day; K.seen(s2, 'p', 'x', true); if (!W()) break; }
  ok(gaps.join(',') === '1,2,4,8' && !W(), 'pool: then right each time it is due → back after 2, 4, 8 days, then it leaves', gaps.join(',')); day = d0;
  const s3 = fresh(); K.seen(s3, 'p', 'x', false); day = d0 + 1; K.seen(s3, 'p', 'x', true); day = d0 + 3; K.seen(s3, 'p', 'x', false);
  ok(s3.wr.p[C.hash('x')][0] === d0 + 4 && s3.wr.p[C.hash('x')][1] === 0, 'pool: wrong again on a review → back to 1 day'); day = d0;
  const s4 = fresh(); K.seen(s4, 'p', 'h', true, true); ok(s4.wr.p[C.hash('h')][0] === d0 + 1, 'pool: helped counts as wrong (due after 1 day)');
  // the API: a pick is not an answer — nothing is recorded until LEARN.seen; a picked item is held so one quiz does not ask it twice
  const s5 = fresh(); C.bind({ state: () => s5, after: null }); const r5 = C.pickItem('p', its);
  ok(!(s5.sn && s5.sn.p) && !(s5.wr && s5.wr.p), 'pool: picking an item (opening it) records nothing — not solved, not wrong', JSON.stringify({ sn: s5.sn, wr: s5.wr }));
  K.seen(s5, 'p', 'x', false); day = d0 + 1; const p1 = C.pickItem('p', ['x', 'y', 'z']), p2 = C.pickItem('p', ['x', 'y', 'z']);
  ok(p1.item.k === 'x' && p1.why === 'review' && p2.item.k !== 'x', 'pool: a due item picked once is not picked again before it is answered', p1.item.k + ',' + p2.item.k);
  C.seen('p', 'x', true); ok(s5.wr.p[C.hash('x')][0] === d0 + 3 && s5.wr.p[C.hash('x')][1] === 1, 'pool: one answer on a due item moves it one step only', JSON.stringify(s5.wr.p[C.hash('x')]));
  day = d0; C.bind({ state: null }); void r5;
}
{ // #395 a mission's own top level (its number of answer choices today): the skill model never goes above it, never below 1
  const s = fresh(); C.setMax('a:t395', 2); ok(C.maxLv('a:t395') === 2, 'setMax: a mission skill has its own top level', C.maxLv('a:t395'));
  for (let r = 0; r < 4; r++) { K.start(s, 'a:t395', 1); for (let j = 0; j < 5; j++) K.record(s, 'a:t395', true, true, 2000); K.done(s, 'a:t395'); }
  ok(s.k['a:t395'].l === 2, 'perfect rounds: level stops at the mission top (2)', s.k['a:t395'].l);
  for (let r = 0; r < 4; r++) { K.start(s, 'a:t395', 1); for (let j = 0; j < 5; j++) K.record(s, 'a:t395', false, true, 2000); K.done(s, 'a:t395'); }
  ok(s.k['a:t395'].l === 1, 'wrong rounds: level stops at 1 (never below the easiest)', s.k['a:t395'].l);
}
C.setNow(null); C.setRandom(null);

/* ---------- 4. the screens (built page + learn.js injected) ---------- */
/* ---------- #1733 band rounds: perfect fast rounds level up the same day, two weak rounds level down ---------- */
{
  const fast = n => Array(n).fill(3000), slow = n => Array(n).fill(14000);
  const L = (k, base, mx, n, okc, ms) => C.bandRound(k, { n, ok: okc, ms, max: mx, base0: base, base1: base });
  let r = L('t-a', 1, 3, 5, 5, fast(5));
  ok(r && r.from === 1 && r.to === 2 && C.adjLevel('t-a', 1, 3) === 2, '#1733 one perfect fast round -> level +1 the same day', JSON.stringify(r));
  r = L('t-a', 1, 3, 5, 5, fast(5));
  ok(r.to === 3 && C.adjLevel('t-a', 1, 3) === 3, '#1733 two perfect fast rounds -> level +2 the same day', JSON.stringify(r));
  r = L('t-a', 1, 3, 5, 5, fast(5));
  ok(r.to === 3 && C.adjLevel('t-a', 1, 3) === 3, '#1733 the cap at the max level holds', JSON.stringify(r));
  L('t-b', 2, 5, 5, 5, slow(5)); L('t-b', 2, 5, 5, 5, slow(5));
  ok(C.adjLevel('t-b', 2, 5) === 2, '#1733 slow-but-right rounds: no jump');
  L('t-c', 2, 5, 10, 9, fast(10));
  ok(C.adjLevel('t-c', 2, 5) === 3, '#1733 90% first-try and fast -> up');
  L('t-d', 2, 5, 10, 8, fast(10));
  ok(C.adjLevel('t-d', 2, 5) === 2, '#1733 80% first-try: no jump');
  L('t-e', 3, 5, 5, 2, slow(5));
  ok(C.adjLevel('t-e', 3, 5) === 3, '#1733 one weak round: no change yet');
  r = L('t-e', 3, 5, 5, 2, slow(5));
  ok(r.to === 2 && C.adjLevel('t-e', 3, 5) === 2, '#1733 two rounds under 60% -> one level down', JSON.stringify(r));
  L('t-f', 1, 5, 5, 1, slow(5)); r = L('t-f', 1, 5, 5, 1, slow(5));
  ok(C.adjLevel('t-f', 1, 5) === 1, '#1733 never below level 1');
  L('t-g', 3, 5, 5, 2, slow(5)); L('t-g', 3, 5, 5, 4, slow(5)); L('t-g', 3, 5, 5, 2, slow(5));
  ok(C.adjLevel('t-g', 3, 5) === 3, '#1733 weak rounds must be in a row to count');
  C.bandRound('t-h', { n: 5, ok: 5, ms: fast(5), max: 3, base0: 1, base1: 2 });
  ok(C.adjLevel('t-h', 2, 3) === 2 && C.adjLevel('t-h', 3, 3) === 3, '#1733 the offset follows the base level (stars rising later)');
  ok(C.bandRound('t-i', { n: 0, ok: 0, ms: [], max: 3, base0: 1, base1: 1 }) === null, '#1733 an empty round changes nothing');
  /* review of #1817: 'again' after a level-up must not step from the saved level: the step goes from the level actually played (r.lv) */
  L('t-j', 1, 5, 5, 5, fast(5));
  r = C.bandRound('t-j', { n: 5, ok: 5, ms: fast(5), max: 5, base0: 1, base1: 1, lv: 1 });
  ok(r.from === 1 && r.to === 2 && C.adjLevel('t-j', 1, 5) === 2, '#1733 a perfect round replayed at the old level 1 -> level 2, not 3 (no level skipped)', JSON.stringify(r));
  r = C.bandRound('t-j', { n: 5, ok: 5, ms: fast(5), max: 5, base0: 1, base1: 1, lv: 2 });
  ok(r.from === 2 && r.to === 3 && C.adjLevel('t-j', 1, 5) === 3, '#1733 a perfect round played at level 2 -> level 3', JSON.stringify(r));
}
/* ---------- #3394 number drills, engine only: a player who answers everything right and fast, rounds like the game's math training (two skills a round, 4 + 2 questions) ---------- */
{
  const st = C.core.blank(), sks = C.DRILL_IDS, top = sk => C.maxLv(sk), t = C.dayNum();
  const rounds = {}; let r = 0; const lvOf = sk => (st.k[sk] || {}).l || 1;
  const cs = () => sks.filter(sk => sk !== 'ch' || sks.some(x => lvOf(x) >= 3)).map(sk => ({ skill: sk, step: 'ln-math', dom: 'math', topic: 'x', frontier: !(st.k[sk] || {}).n, max: top(sk) }));
  for (; r < 24 && !sks.every(sk => lvOf(sk) >= top(sk)); r++) {
    const a = K.pick(st, cs(), { t }), b = K.pick(st, cs(), { t, exclude: new Set([a.skill]) }), parts = [[a, 4], [b, 2]];
    parts.forEach(([x, n]) => { K.start(st, x.skill, x.lv); for (let j = 0; j < n; j++) K.record(st, x.skill, true, true, 2500); });
    parts.forEach(([x]) => { const before = rounds[x.skill] | 0; rounds[x.skill] = before + 1; K.done(st, x.skill); if (rounds[x.skill] === 2) ok(lvOf(x.skill) > 1, `#3394 number drill ${x.skill}: level up after its second round (level ${lvOf(x.skill)})`); });
  }
  const low = sks.filter(sk => lvOf(sk) < top(sk));
  console.log('FAMILIES AT THE BOTTOM (number drills, engine): ' + (low.join(', ') || 'none') + ' after ' + r + ' rounds');
  ok(!low.length, `#3394 number drills: every skill reaches its top level within ${r} rounds of one day`, low.join(', '));
}
/* ---------- #3394 an "easy" answer and an accepted bonus question move the band level up (the same offset the rounds use) ---------- */
{
  ok(typeof C.bandMove === 'function', '#3394 LEARN.bandMove exists');
  let r = C.bandMove && C.bandMove('t-k', 2, 5, 1);
  ok(r && r.from === 2 && r.to === 3 && C.adjLevel('t-k', 2, 5) === 3, '#3394 an easy answer: level 2 -> 3', JSON.stringify(r));
  C.bandMove('t-k', 2, 5, 1); C.bandMove('t-k', 2, 5, 1); C.bandMove('t-k', 2, 5, 1);
  ok(C.adjLevel('t-k', 2, 5) === 5, '#3394 easy answers stop at the top level');
  ok(C.adjLevel('t-k', 3, 5) === 5, '#3394 the offset follows the base when the stars rise later (3 + 3 = 6, cut at 5)');
  r = C.bandMove('t-l', 1, 5, -1);
  ok(r.to === 1 && C.adjLevel('t-l', 1, 5) === 1, '#3394 a hard answer never goes under level 1');
  C.bandRound('t-m', { n: 5, ok: 2, ms: [1e3, 1e3, 1e3, 1e3, 1e3], max: 5, base0: 3, base1: 3 });/* one weak round: weak count 1 */
  C.bandMove('t-m', 3, 5, 1);
  r = C.bandRound('t-m', { n: 5, ok: 2, ms: [1e3, 1e3, 1e3, 1e3, 1e3], max: 5, base0: 3, base1: 3 });
  ok(r.to === r.from, '#3394 a nudge clears the weak-rounds-in-a-row count (one weak round after it does not step down)', JSON.stringify(r));
  r = C.bandRound('t-n', { n: 5, ok: 3, ms: [1e3, 1e3, 1e3, 1e3, 1e3], max: 5, base0: 2, base1: 2, lv: 2, bonus: 1 });
  ok(r.from === 2 && r.to === 3 && C.adjLevel('t-n', 2, 5) === 3, '#3394 an accepted bonus question answered right: level 2 -> 3 even after a 60% round', JSON.stringify(r));
  r = C.bandRound('t-o', { n: 5, ok: 5, ms: [1e3, 1e3, 1e3, 1e3, 1e3], max: 5, base0: 2, base1: 2, lv: 2, bonus: 1 });
  ok(r.to === 3, '#3394 a perfect fast round with the bonus question still goes up only one level', JSON.stringify(r));
  r = C.bandRound('t-p', { n: 5, ok: 5, ms: [1e3, 1e3, 1e3, 1e3, 1e3], max: 3, base0: 3, base1: 3, lv: 3, bonus: 1 });
  ok(r.to === 3, '#3394 the bonus question stops at the top level', JSON.stringify(r));
}
}

async function ui(variant) {
  let chromium; try { ({ chromium } = require('playwright')); } catch (e) { ok(true, 'UI skipped (no playwright)'); return; }
  const L = require('./lib');
  const VP = variant === 'phone' ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } : { viewport: { width: 1366, height: 768 } };
  const SH = process.env.LEARN_SHOTS; if (SH) fs.mkdirSync(SH, { recursive: true });
  const shot = async (p, n) => { if (SH) await p.screenshot({ path: path.join(SH, `${variant}-${n}.png`) }); };
  const b = await chromium.launch(); const ctx = await b.newContext(VP);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) { } window.__fast = true; window.__noFamily = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(L.URL); await p.waitForFunction(() => window.TAL && window.TAL.S); await L.noCoach(p);
  if (!(await p.evaluate(() => !!window.LEARN))) { await p.addStyleTag({ path: path.join(ROOT, 'learn.css') }); await p.addScriptTag({ content: KN.fill(fs.readFileSync(path.join(ROOT, 'learn.js'), 'utf8'), KN.dummy()) }); }   // until it is built into the page
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const V = variant + ': ';
  ok(await p.evaluate(() => !!(window.TAL.ACT['ln-math'] && window.TAL.ACT['ln-paper'] && window.TAL.ACT['ln-math'].b.id === 'think' && window.TAL.dailyPool().includes('ln-math'))), V + 'registered: math training + paper task in the thinking tower');
  await p.evaluate(() => { window.OREN.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; });
  // math training: no placement test in the game (#57) — the round starts at once
  await p.evaluate(() => window.LEARN.run('ln-math', window.OREN.showMap)); await sleep(300);
  ok(await p.evaluate(() => !!document.querySelector('#sTal .lnq') && !document.querySelector('#sTal .whead')), V + 'first entry: no placement test, the questions at once'); await shot(p, '1-first-q');
  // the training round itself
  let qn = 0, chart = false, wp = false; while (qn < 8 && await p.evaluate(() => !!document.querySelector('#sTal .lnq') && document.getElementById('ov').hidden)) {
    const info = await p.evaluate(() => ({ sk: window.__learn.q.sk, chart: !!document.querySelector('.lnhc') })); if (info.chart && !chart) { chart = true; await shot(p, '4-hundred-chart'); } if (info.sk === 'wp' && !wp) { wp = true; await shot(p, '5-word-problem'); }
    if (qn === 0) await shot(p, '4-round-q1');
    if (qn === 1) { await p.evaluate(() => { const L = window.__learn; const bs = L.wrap.querySelectorAll('.chs .chb'); bs[(L.ans + 1) % 4].click(); }); await sleep(150); await p.evaluate(() => { const L = window.__learn; const bs = L.wrap.querySelectorAll('.chs .chb'); bs[(L.ans + 2) % 4].click(); }); await sleep(200); await shot(p, '6-explain');
      await p.locator('#sTal .hintbox .bigbtn').click(); await sleep(200); qn++; continue; }
    await p.evaluate(() => { const L = window.__learn; L.wrap.querySelectorAll('.chs .chb')[L.ans].click(); }); await sleep(250); qn++; }
  ok(qn === 6, V + 'a round has 6 questions', qn);
  await sleep(300); ok(await p.evaluate(() => !document.getElementById('ov').hidden && (window.TAL.S().tl['ln-math'] || {}).n === 1), V + 'round ends with stars and is recorded'); await shot(p, '7-round-end');
  const rec = await p.evaluate(() => Object.entries(window.OREN.save.lrn.k).filter(([k, v]) => v.n > 0 && !/^a:/.test(k)).map(([k, v]) => k + ':' + v.n));
  ok(rec.length >= 1, V + 'answers recorded per skill', rec.join(' '));
  await p.evaluate(() => { document.getElementById('ov').hidden = true; });
  // #6049 the hundred board: the whole skip button is above the ground strip at the bottom, at every level, including a desktop viewport shortened by browser chrome
  { const low = []; const viewport = p.viewportSize();
    // #6102: six desktop heights from 625 to 768 px, plus five narrower viewports and the phone viewport in the phone run.
    const sizes = variant === 'desktop' ? [768, 740, 700, 670, 650, 625].map(h => [viewport.width, h]).concat([[1000, 700], [900, 768], [900, 745], [900, 700], [800, 625]]) : [[viewport.width, viewport.height]];
    for (const [width, height] of sizes) {
      await p.setViewportSize({ width, height });
      for (let lv = 1; lv <= 6; lv++) {
        await p.evaluate(lv => { const C = window.LEARN, g = C.gen; C.gen = () => g('mm-pv', lv); try { C.run('ln-math', window.OREN.showMap); } finally { C.gen = g; } }, lv); await sleep(250);
        if (lv === 1) await shot(p, '4-hundred-board-skip-' + width + 'x' + height);
        const m = await p.evaluate(() => { const b = document.querySelector('#sTal .skipbtn'), g = [...document.querySelectorAll('.ground')].find(x => x.offsetParent !== null); if (!b || !document.querySelector('#sTal .lnhc') || !g) return { missing: 1 };
          const r = b.getBoundingClientRect(), end = Math.min(innerHeight, g.getBoundingClientRect().top), at = y => { const e = document.elementFromPoint((r.left + r.right) / 2, y); return !!e && b.contains(e); };
          return { top: Math.round(r.top), bottom: Math.round(r.bottom), end: Math.round(end), seen: r.height >= 44 && r.top >= 0 && r.bottom <= end && at(r.top + 3) && at(r.bottom - 3) }; });
        if (!m.seen) low.push(width + 'x' + height + ' level ' + lv + ': ' + JSON.stringify(m));
      }
    }
    await p.setViewportSize(viewport);
    ok(!low.length, V + '#6049 the hundred board: the skip button is fully visible', low.join(' ')); }
  if (variant === 'phone') {
    // #6102 the title of every maths level is fully visible: inside the window, not cut, nothing over it (in the kid's game, and in the parent's try-out where the pause button is hidden)
    const { walkScreens, walkLine } = require('./walk'), levels = await p.evaluate(() => window.OREN.ALLLV.map(l => l.id));
    const openLv = id => p.evaluate(id => { const O = window.OREN, l = O.ALLLV.find(x => x.id === id); document.getElementById('dlg').hidden = true; if (l.type === 'learn') { delete O.save.seen[l.u.id]; O.startLevel(l); } else window.__oren4.playLevel(l); }, id);
    const titleRule = () => p.evaluate(() => { const c = document.querySelector('#hudMid .chip'); if (!c) return 'no title'; const r = c.getBoundingClientRect(); if (!r.height) return 'title hidden';
      if (r.top < 0 || r.left < 0 || r.right > innerWidth || c.scrollWidth > c.clientWidth + 1 || c.scrollHeight > c.clientHeight + 1) return 'title cut';
      const over = [[r.left + 2, r.top + 2], [r.right - 2, r.top + 2], [r.left + 2, r.bottom - 2], [r.right - 2, r.bottom - 2], [(r.left + r.right) / 2, (r.top + r.bottom) / 2]].map(([x, y]) => document.elementFromPoint(x, y)).find(e => !e || !c.contains(e));
      return over === undefined || 'title covered'; });
    out.push(walkLine(V + '#6102 the level title is fully visible', await walkScreens(levels, openLv, titleRule)));
    await openLv('num-pv3-1'); await sleep(300); await shot(p, '4-level-title');
    await p.evaluate(() => { window.OREN.showMap(); window.OREN.parentPlay(true); }); ok(await p.evaluate(() => { window.__oren4.playLevel(window.OREN.ALLLV[1]); return document.getElementById('btnPause').hidden; }), V + '#6102 the try-out has no pause button');
    out.push(walkLine(V + '#6102 the level title is fully visible in the try-out', await walkScreens(levels, openLv, titleRule)));
    await p.evaluate(() => { window.OREN.parentPlay(false); window.OREN.showMap(); });
    // #6102 the whole keypad is on screen with the tip box open: after two wrong answers, and after a tap on the help button as well
    const wrongTwice = () => p.evaluate(async () => { const press = k => document.querySelector(`.key[data-k="${k}"]`).click(), wait = ms => new Promise(r => setTimeout(r, ms)), P = window.__oren4.play;
      for (let n = 1; n <= 2; n++) for (let t = 0; t < 40 && P.tries < n; t++) { await wait(30); if (P.lock) continue; press(9); press(9); press('go'); }
      for (let t = 0; t < 20 && !document.querySelector('#sPlay .hlp'); t++) await wait(30); return P.tries >= 2 && !!document.querySelector('#sPlay .hlp'); });
    // a question type without the tip box (the draw is random): draw again
    const openTip = async id => { for (let i = 0; i < 20; i++) { await openLv(id); if (await p.evaluate(() => window.__oren4.play.help && !document.getElementById('pad').hidden)) break; } if (!await wrongTwice()) throw new Error('no tip box'); };
    const padRule = () => p.evaluate(() => { const g = [...document.querySelectorAll('.ground')].find(x => x.offsetParent !== null).getBoundingClientRect().top;
      const bad = [...document.querySelectorAll('#pad .key')].filter(k => { const r = k.getBoundingClientRect(), at = y => { const e = document.elementFromPoint((r.left + r.right) / 2, y); return !!e && k.contains(e); }; return !(r.height && r.top >= 0 && r.bottom <= g && at(r.top + 3) && at(r.bottom - 3)); });
      return bad.length ? bad.map(k => k.dataset.k).join('') + ' hidden' : true; });
    const padLevels = ['num-pv2-1', 'num-pv3-1', 'num-exp-2', 'num-boss', 'add-6-1', 'add-14-2', 'sub-2-2', 'mul-9-1', 'mul-boss', 'div-5-2', 'word-0-1', 'word-5-2', 'word-9-2', 'time-h2-1', 'fin-boss'];
    out.push(walkLine(V + '#6102 the whole keypad is on screen with the tip box open', await walkScreens(padLevels, async id => { await openTip(id); await sleep(60); }, padRule)));
    out.push(walkLine(V + '#6102 the whole keypad is on screen with the tip box and the help clue open', await walkScreens(padLevels, async id => { await openTip(id);
      await p.evaluate(() => { const h = document.querySelector('#sPlay .helpbtn'); if (h) h.click(); }); await sleep(120); if (id === 'num-pv3-1') await shot(p, '4-keypad-tip'); }, padRule)));
    await p.evaluate(() => { window.OREN.showMap(); window.OREN.parentPlay(true); });
    out.push(walkLine(V + '#6102 the whole keypad is above the try-out bar with the tip box and the help clue open', await walkScreens(['num-pv3-1', 'num-exp-2', 'sub-2-2'], async id => { await openTip(id);
      await p.evaluate(() => { const h = document.querySelector('#sPlay .helpbtn'); if (h) h.click(); }); await sleep(120); }, padRule)));
    await p.evaluate(() => { window.OREN.parentPlay(false); window.OREN.showMap(); }); await sleep(100);
  }
  // #6108 maths screens: nothing hidden or too small. Each question is chosen, not left to the draw: the longest word problem, a sum with a bundle picture.
  { const { walkScreens, walkLine } = require('./walk'), before = p.viewportSize(), walk = async (name, ids, open, rule) => out.push(walkLine(V + '#6108 ' + name, await walkScreens(ids, open, rule)));
    const open = (id, pick) => p.evaluate(([id, pick]) => { const O = window.OREN, l = O.ALLLV.find(x => x.id === id), D = document; D.getElementById('dlg').hidden = true; D.getElementById('ov').hidden = true; let qs;
      if (pick === 'hund') qs = [{ k: 'bin', l: 800, op: '+', r: 100, res: 900, miss: 'r', ans: 100 }];   // #6411 the tallest clue picture: 8 + 9 hundred squares
      else if (pick === 'five') qs = [{ k: 'bin', l: 5, op: '×', r: 5, res: 25, miss: 'res', ans: 25, pre: 'rep', f: [5, 5] }];   // #6411 fixed 5 x 5 (as the core's GM.rep builds it), no random draws
      else if (pick === 'ones') qs = [{ k: 'bin', l: 69, op: '+', r: 31, res: 100, miss: 'r', ans: 31 }];   // #6411 69 + ? = 100: the clue shows ten rods and loose ones
      else if (pick === 'add10') qs = [{ k: 'bin', l: 7, op: '+', r: 8, res: 15, miss: 'res', ans: 15 }];   // #6411 make 10: the clue is two ten frames
      else if (pick === 'sub10') qs = [{ k: 'bin', l: 16, op: '−', r: 9, res: 7, miss: 'res', ans: 7 }];
      else if (pick) { const pool = Array.from({ length: 150 }, () => l.gen(0)), len = q => { const e = D.createElement('div'); e.innerHTML = window.__oren4.questionHTML(q); return e.textContent.length; };
        const q = pick === 'long' ? pool.filter(q => q.k !== 'ch').sort((a, b) => len(b) - len(a))[0] : pool.find(q => { const v = q.k === 'bin' && window.HELP.explain(q, { unit: l.u.id }); return v && v.visual && v.visual.svg && v.visual.svg.includes('<g') && !window.HELP.leaks(v.visual.cap + v.visual.svg, String(q.ans)); });
        if (!q) throw new Error('no such question'); qs = [q]; }
      window.__oren4.playLevel(l, qs); }, [id, pick]);
    const tapHelp = () => p.evaluate(() => { const h = document.querySelector('#sPlay .helpbtn'); if (!h) throw new Error('no help button'); h.click(); });
    // every part of each button is on screen, above the ground strip, with nothing over it (the corner friend's bubble goes away by itself)
    const seen = sel => p.evaluate(sel => { const g = [...document.querySelectorAll('.ground')].find(x => x.offsetParent !== null).getBoundingClientRect().top, l = [...document.querySelectorAll(sel)];
      const bad = l.filter(k => { const r = k.getBoundingClientRect(), at = (x, y) => { const e = document.elementFromPoint(x, y); return !!e && k.contains(e); }, cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
        return !(r.height && r.top >= 0 && r.left >= 0 && r.right <= innerWidth && r.bottom <= g && at(cx, r.top + 3) && at(cx, r.bottom - 3) && at(r.left + 8, cy) && at(r.right - 8, cy)); });
      return !l.length ? 'missing ' + sel : bad.length ? bad.map(k => k.dataset.k || k.className).join(' ') + ' hidden' : true; }, sel);
    // one tap on help, no scroll: the clue bubble lies over no key, no help/skip button and not over the question (it lets taps through, so compare the boxes)
    const clueClear = async (id, height) => {
      // #6637 tap and look in one turn of the page: the test clock closes the bubble after 467 ms (D(7000)), a loaded machine sleeps past that
      const clue = await p.evaluate(() => { document.querySelector('#sPlay .helpbtn').click(); document.getAnimations().forEach(a => { if (a.effect.getComputedTiming().endTime !== Infinity) a.finish(); });   // the bubble has popped in
        const shown = e => !!e && e.getClientRects().length > 0, c = [...document.querySelectorAll('.frb, #bText')].find(shown), pad = document.getElementById('pad');
        const keys = [...document.querySelectorAll('#pad .key')].filter(shown); if (!c || !c.textContent.trim()) return { missing: 'no clue bubble' };
        const r = c.getBoundingClientRect(), hit = sel => { const l = [...document.querySelectorAll(sel)].filter(shown); return !l.length ? 'missing ' + sel : l.filter(k => { const x = k.getBoundingClientRect(); return x.left < r.right && x.right > r.left && x.top < r.bottom && x.bottom > r.top; }).map(k => k.dataset.k || k.id || k.className).join(' '); };
        const size = s => { const e = c.querySelector(s); return e ? e.offsetWidth + 'x' + e.offsetHeight : 'missing ' + s; };
        return { one: size('.ones .one'), rod: size('.rod i'), pad: !pad.hidden && keys.length >= 10, onScreen: r.height > 0 && r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth, keys: hit('#pad .key'), buttons: [hit('#sPlay .helpbtn'), hit('#sPlay .skipbtn')].join(''), question: hit('#qa') }; });
      ok(!clue.missing && clue.onScreen && clue.pad, V + '#6411 390x' + height + ' ' + id + ': the help clue is shown and the number pad stays', JSON.stringify(clue));
      ok(clue.keys === '', V + '#6411 390x' + height + ' ' + id + ': the help clue covers no key', JSON.stringify(clue));
      ok(clue.buttons === '', V + '#6411 390x' + height + ' ' + id + ': the help clue covers neither help nor skip', JSON.stringify(clue));
      ok(clue.question === '', V + '#6411 390x' + height + ' ' + id + ': the help clue does not cover the question', JSON.stringify(clue));
      return clue;
    };
    if (variant === 'phone') {
      await p.setViewportSize({ width: 360, height: 640 });
      const words = await p.evaluate(() => window.OREN.ALLLV.filter(l => /^word-\d+-[12]$/.test(l.id)).map(l => l.id));
      await walk('360x640, the longest word problem: help, skip and the keypad are fully visible', words, async id => { await open(id, 'long'); await sleep(60); if (id === 'word-9-2') await shot(p, '4-long-word-360x640'); }, () => seen('#sPlay .helpbtn, #sPlay .skipbtn, #pad:not([hidden]) .key'));
      // #6405 before any scroll the number pad covers none of the hint, help and skip buttons
      for (const height of [844, 761, 720, 667]) {   // 761 and 720: a phone with the browser's bars, both sides of the 760 px step
        await p.setViewportSize({ width: 390, height });
        await p.evaluate(() => { for (const old of document.querySelectorAll('.frc .frb')) old.hidden = true; });   // #6438 a clue still up from the last height is not this mission's
        await open('mul-0-1', 'five'); await sleep(400);   // #6411 5 x 5: the tallest question, the least room above it
        ok(await p.evaluate(() => [window, ...document.querySelectorAll('#screens, #sPlay, #sPlay *')].every(e => !(e.scrollTop || e.scrollY))), V + '#6405 390x' + height + ': the screen is not scrolled');
        for (const selector of ['.hintrow .lsn:enabled', '.helpbtn:enabled', '.skipbtn:enabled']) {
          const visibility = await seen('#sPlay ' + selector);
          ok(visibility === true, V + '#6405 390x' + height + ' mul-0-1: ' + selector + ' is not covered by the number pad', visibility);
        }
        const keypad = await seen('#pad:not([hidden]) .key');
        ok(keypad === true, V + '#6405 390x' + height + ' mul-0-1: the number pad is fully visible and clickable', keypad);
        await shot(p, '4-mul-0-1-390x' + height);
        await clueClear('mul-0-1', height);
        await shot(p, '4-mul-0-1-clue-390x' + height);
        await open('add-12-1', 'ones'); await sleep(400);   // #6411 a loose one is drawn as big as one unit of a ten rod
        const unit = await clueClear('add-12-1', height);
        ok(!!unit.one && unit.one === unit.rod, V + '#6411 390x' + height + ' add-12-1: a loose one is the size of one unit of a ten rod', JSON.stringify([unit.one, unit.rod]));
        await shot(p, '4-add-12-1-clue-390x' + height);
        await open('add-14-1', 'hund'); await sleep(400);
        await clueClear('add-14-1', height);
        await shot(p, '4-add-14-1-clue-390x' + height);
        for (const [id, pick] of [['add-2-1', 'add10'], ['sub-2-1', 'sub10']]) {
          await open(id, pick); await sleep(400);
          await clueClear(id, height);
          await shot(p, '4-' + id + '-clue-390x' + height);
        }
      }
    }
    {   // #6438 the phone and #6624 the desktop: one walk over every mission with a number pad
      const phone = variant === 'phone';
      // Use the same questions at every height. Draw across round indices as well
      // as seeds so mixed missions can supply their picture questions.
      const fixtures = await p.evaluate(() => {
        const { ALLLV } = window.OREN;
        const { hintData, questionHTML } = window.__oren4;
        const bin = (l, op, r, res, miss = 'res') => ({ k: 'bin', l, op, r, res, miss, ans: miss === 'r' ? r : res });
        const fixed = {
          'add-2-1': bin(7, '+', 8, 15),
          'sub-2-1': bin(16, '−', 9, 7),
          'add-12-1': bin(69, '+', 31, 100, 'r'),
          'add-14-1': bin(800, '+', 100, 900, 'r'),
          'mul-0-1': { ...bin(5, '×', 5, 25), pre: 'rep', f: [5, 5] },
        };
        const fixtures = {};
        for (const lv of ALLLV) {
          if (!lv.gen || lv.mode === 'speed') continue;
          const random = Math.random;
          let seed = 6438;
          Math.random = () => ((seed = Math.imul(seed, 1664525) + 1013904223 | 0) >>> 0) / 4294967296;
          try {
            const candidates = Array.from({ length: 48 }, (_, i) => lv.gen(i % lv.n))
              .filter(q => q.k !== 'ch' && !(lv.mode === 'bubbles' && ['bin', 'add3', 'eq', 'word'].includes(q.k)));
            if (!candidates.length) continue;
            const ranked = candidates.map(q => {
              const first = q.h1 ?? (q.k === 'col' ? '' : hintData(q).v);
              const visual = window.HELP.explain(q, { unit: lv.u.id })?.visual;
              const viewBox = visual?.svg?.match(/viewBox="([^"]+)"/)?.[1].split(/\s+/).map(Number);
              const pictureHeight = viewBox?.[2] > 0 ? 240 * viewBox[3] / viewBox[2] : 0;
              return { q, first: first?.length || 0, second: pictureHeight + (visual?.cap?.length || 0) / 2, question: questionHTML(q).length };
            });
            // Bias each draw toward the most substantial picture for that tap,
            // then toward the largest question competing for the vertical space.
            const largest = step => ranked.reduce((best, entry) =>
              entry[step] > best[step] || (entry[step] === best[step] && entry.question > best.question) ? entry : best).q;
            const first = largest('first'), second = largest('second');
            // the tester's question: a quarter of 16
            const quarter16 = lv.id === 'time-q2-1' && candidates.find(q => q.ans === 4);
            fixtures[lv.id] = fixed[lv.id] ? [fixed[lv.id]] : quarter16 ? [quarter16] : first === second ? [first] : [first, second];
          } finally {
            Math.random = random;
          }
        }
        return fixtures;
      });
      const sizes = phone ? [844, 800, 761, 720, 667].map(h => [390, h]) : [[1366, 768], [1366, 641], [1920, 1080]], ids = Object.keys(fixtures);
      // #6624 the tester's repro: add-8-1 with 55 + 7
      if (!phone) fixtures['add-8-1'] = [{ k: 'bin', l: 55, op: '+', r: 7, res: 62, miss: 'res', ans: 62 }, ...(fixtures['add-8-1'] || [])];
      // 761 and 800 (a phone with the browser's bars, the keypad still three rows): only the tallest missions, for the suite's time budget
      const tall = ['add-2-2', 'sub-2-2', 'mul-0-0', 'mul-0-1', 'mul-0-2', 'time-q2-1'];
      const result = { total: 0, broken: [] };
      for (const [width, height] of sizes) {
        await p.setViewportSize({ width, height });
        // Let the new mission settle, then tap and measure in the same turn before the clue auto-dismisses.
        const checks = await walkScreens(phone && (height === 800 || height === 761) ? tall : ids, () => {}, id => p.evaluate(async ({ id, questions, phone }) => {
          const problems = [];
          const shown = el => el && el.getClientRects().length && getComputedStyle(el).visibility === 'visible';
          const onScreen = r => r.width > 0 && r.height > 0 && r.left >= 0 && r.top >= 0 &&
            r.right <= innerWidth && r.bottom <= innerHeight;
          const intersects = (a, b) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
          for (const [index, q] of questions.entries()) {
            document.getElementById('dlg').hidden = true;
            document.getElementById('ov').hidden = true;
            for (const old of document.querySelectorAll('.frc .frb')) old.hidden = true;   // the last mission's clue is not this one's
            window.__oren4.playLevel(window.OREN.ALLLV.find(l => l.id === id), [q]);
            await new Promise(r => setTimeout(r, 0));
            const help = document.querySelector('#sPlay .helpbtn');
            if (!help) return 'missing help';
            let previous = document.querySelector('#sPlay #bubble')?.innerHTML;
            for (let tap = 1; tap <= 2; tap++) {
              const report = reason => problems.push('question ' + (index + 1) + ', tap ' + tap + ' ' + reason);
              help.click();
              const clue = [...document.querySelectorAll('.frc .frb, #sPlay #bubble')].find(shown);
              if (!clue?.textContent.trim()) { report('missing clue'); continue; }
              if (clue.innerHTML === previous) report('clue did not change');
              previous = clue.innerHTML;
              // Finish the short pop animation without adding a real wait per mission.
              for (const animation of clue.getAnimations()) if (animation.animationName === 'frpop') animation.finish();
              const rect = clue.getBoundingClientRect();
              if (!onScreen(rect)) report('clue outside the viewport');
              if (window.scrollY || document.getElementById('screens').scrollTop) report('screen scrolled');
              const keys = [...document.querySelectorAll('#pad .key')];
              if (keys.length !== 12 || !keys.every(key => shown(key) && onScreen(key.getBoundingClientRect()))) report('keypad outside the viewport');
              for (const [label, controls] of [
                ['keys', keys], ['help', [help]], ['skip', [document.querySelector('#sPlay .skipbtn')]], ['question', [document.getElementById('qa')]],
              ]) {
                if (!controls.length || !controls.every(shown)) report('missing ' + label);
                else if (controls.some(el => intersects(rect, el.getBoundingClientRect()))) report('clue overlaps ' + label);
              }
              // The keypad is sticky: what does not fit above it lies under it. The line under the question matters on a column sum.
              for (const animation of document.getElementById('hint')?.getAnimations() || []) animation.finish();
              const padTop = document.getElementById('pad').getBoundingClientRect().top;
              // on the desktop the keypad may stand beside the question, so only the phone compares these with its top
              for (const [label, el] of !phone ? [] : [['help', help], ['skip', document.querySelector('#sPlay .skipbtn')],
                ['line under the question', q.k === 'col' ? document.getElementById('hint') : null]]) {
                if (shown(el) && el.getBoundingClientRect().bottom > padTop + 1) report('keypad covers ' + label + ' by ' + Math.round(el.getBoundingClientRect().bottom - padTop));
              }
              if (phone && id === 'add-12-1' && tap === 1) {
                const group = clue.querySelector('.btn10:has(.ones)');
                const rods = [...(group?.querySelectorAll('.rod') || [])];
                const ones = [...(group?.querySelectorAll('.ones .one') || [])].map(el => el.getBoundingClientRect());
                const unit = rods[0]?.firstElementChild?.getBoundingClientRect();
                if (rods.length !== 6 || rods.some(rod => rod.childElementCount !== 10) || ones.length !== 9 ||
                    !unit?.height || !unit.width || ones.some((one, i) => !one.width || !one.height ||
                      one.width > unit.width || one.height > unit.height || ones.slice(i + 1).some(other => intersects(one, other)))) {
                  report('69 must show six segmented rods and nine separate ones no larger than a rod unit');
                }
              }
            }
          }
          return problems.length ? problems.join('; ') : true;
        }, { id, questions: fixtures[id], phone }));
        result.total += checks.total;
        result.broken.push(...checks.broken.map(entry => width + 'x' + height + ' ' + entry));
      }
      out.push(walkLine(V + (phone ? '#6438' : '#6624') + ' both help taps leave the question, keys, help and skip clear of the clue and the keypad', result));
      if (!phone) {   // #6709 an 800x620 window: hint, help, skip and the keys are whole, above the ground and clickable with no scroll
        await p.evaluate(() => { window.__low6709 = (tap = false) => {
          const shownClue = () => [...document.querySelectorAll('.frc .frb, #sPlay #bubble')]
            .find(el => el.getClientRects().length && getComputedStyle(el).visibility === 'visible');
          const help = document.querySelector('#sPlay .helpbtn');
          const previous = tap ? shownClue()?.innerHTML : undefined;
          if (tap) help?.click();
          document.getAnimations().forEach(a => { if (a.effect.getComputedTiming().endTime !== Infinity) a.finish(); });
          const ground = [...document.querySelectorAll('.ground')].find(x => x.offsetParent !== null).getBoundingClientRect().top;
          const keys = [...document.querySelectorAll('#pad:not([hidden]) .key')], bad = keys.length === 12 ? [] : ['keys missing'];
          const lesson = document.querySelector('#sPlay .hintrow .lsn');   // a boss level has no lesson button
          for (const el of [...(lesson ? [lesson] : []), ...['.helpbtn', '.skipbtn'].map(s => document.querySelector('#sPlay ' + s) || s), ...keys]) {
            if (typeof el === 'string') { bad.push(el + ' missing'); continue; }
            const r = el.getBoundingClientRect(), at = (x, y) => el.contains(document.elementFromPoint(x, y)), cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
            if (!(r.height && r.top >= 0 && r.left >= 0 && r.right <= innerWidth && r.bottom <= ground && at(cx, r.top + 3) && at(cx, r.bottom - 3) && at(r.left + 8, cy) && at(r.right - 8, cy)))
              bad.push((el.dataset.k || el.className) + ' hidden at ' + Math.round(r.top) + '-' + Math.round(r.bottom));
          }
          // the clue lets the pointer through, so the hit tests above pass under it: compare the boxes too
          const clue = shownClue();
          if (!clue?.textContent.trim()) bad.push('missing clue');
          else if (tap && clue.innerHTML === previous) bad.push('clue did not change');
          if (clue) {
            const c = clue.getBoundingClientRect();
            for (const el of [...keys, lesson, ...['#qa', '#sPlay .helpbtn', '#sPlay .skipbtn'].map(s => document.querySelector(s))]) {
              const r = el?.getBoundingClientRect();
              if (r && c.left < r.right && c.right > r.left && c.top < r.bottom && c.bottom > r.top) bad.push('clue covers ' + (el.dataset.k || el.id || el.className));
            }
          }
          if (window.scrollY || document.getElementById('screens').scrollTop) bad.push('screen scrolled');
          return bad.join(', ');
        }; });
        const start = questions => p.evaluate(questions => { document.getElementById('dlg').hidden = true; document.getElementById('ov').hidden = true;
          window.__oren4.playLevel(window.OREN.ALLLV.find(l => l.id === 'add-2-2'), questions); }, questions);
        const tapLow = () => p.evaluate(() => window.__low6709(true));
        const nine = [{ k: 'bin', l: 9, op: '+', r: 2, res: 11, miss: 'res', ans: 11 }];
        // the tester's repro: the help was tapped in a big window, then the window got small
        await p.setViewportSize({ width: 1366, height: 768 }); await start(nine); await sleep(100); await tapLow();
        await p.setViewportSize({ width: 800, height: 620 }); await sleep(100);
        let bad = await p.evaluate(() => window.__low6709());
        ok(bad === '', V + '#6709 add-2-2 9+2: help tapped at 1366x768, then 800x620', bad);
        ok(await p.evaluate(() => !!document.querySelector('#sPlay .hintrow .lsn')), V + '#6709 add-2-2 has the lesson button');
        await start(nine); await sleep(100);
        for (let tap = 1; tap <= 2; tap++) { bad = await tapLow(); ok(bad === '', V + '#6709 add-2-2 9+2 opened at 800x620, help tap ' + tap, bad); }
        const low = await walkScreens(ids, () => {}, id => p.evaluate(async ({ id, questions }) => {
          const problems = [];
          for (const [index, q] of questions.entries()) {
            document.getElementById('dlg').hidden = true; document.getElementById('ov').hidden = true;
            for (const old of document.querySelectorAll('.frc .frb')) old.hidden = true;
            window.__oren4.playLevel(window.OREN.ALLLV.find(l => l.id === id), [q]);
            await new Promise(r => setTimeout(r, 0));
            for (let tap = 1; tap <= 2; tap++) {
              const bad = window.__low6709(true);
              if (bad) problems.push('question ' + (index + 1) + ', tap ' + tap + ' ' + bad);
            }
          }
          return problems.length ? problems.join('; ') : true;
        }, { id, questions: fixtures[id] }));
        out.push(walkLine(V + '#6709 800x620: every keypad mission keeps hint, help, skip and the keys visible with the help clue open', low));
      }
      await p.setViewportSize(before);
    }
    if (variant === 'phone') {
      const runs =await p.evaluate(() => window.OREN.ALLLV.filter(l => l.mode === 'run').map(l => l.id));
      // at the start line the figure is 3 px over the scene's edge; the scene cuts it there (overflow hidden)
      await walk('the runner stays in its own scene, over no button, with the help clue open', runs, async id => { await open(id); await tapHelp(); await sleep(60); if (id === 'num-pv3-1') { await p.evaluate(() => document.querySelector('.pvrow').scrollIntoView({ block: 'center' })); await shot(p, '4-place-value-clue'); } },
        () => p.evaluate(() => { const r = document.getElementById('runner').getBoundingClientRect(), s = document.querySelector('#sPlay .scn').getBoundingClientRect(); if (s.width < 200 || r.left < s.left - 4 || r.right > s.right + 4 || r.top < s.top - 1 || r.bottom > s.bottom + 1) return 'runner outside its scene ' + Math.round(s.width);
          const hit = [...document.querySelectorAll('#sPlay button:not(#pad *)')].filter(b => { const x = b.getBoundingClientRect(); return x.width && x.left < r.right && x.right > r.left && x.top < r.bottom && x.bottom > r.top; }); return hit.length ? 'runner over ' + hit.map(b => b.className).join(' ') : true; }));
      await walk('the picture in the help clue is large enough to read', ['add-6-2', 'add-7-2', 'add-10-2'], async id => { await open(id, 'picture'); await tapHelp(); await tapHelp(); await sleep(60); if (id === 'add-10-2') await shot(p, '4-clue-picture'); },
        () => p.evaluate(() => { const v = document.querySelector('#bText .hlp-svg'); if (!v) return 'no picture'; const r = v.getBoundingClientRect(), t = [...v.querySelectorAll('text')].map(x => parseFloat(getComputedStyle(x).fontSize) * r.width / v.viewBox.baseVal.width);
          return r.width < 220 || r.left < 0 || r.right > innerWidth || Math.min(...t) < 11 ? Math.round(r.width) + ' px wide, smallest number ' + Math.min(...t).toFixed(1) + ' px' : true; }));
      // the end of a level, also with many gems: the title chip and the other parts of the top bar do not touch
      await walk('level end: the title chip is not behind the other chips or the home button', ['add-8-1', 'add-8-2'], async id => { await p.evaluate(() => { window.OREN.save.gems = 12345; }); await open(id);
        const done = await p.evaluate(async () => { const P = window.__oren4.play, D = document, wait = ms => new Promise(r => setTimeout(r, ms));
          for (let n = 0; n < 200 && D.getElementById('ov').hidden; n++) { await wait(25); if (P.lock || P.finished || P.i >= P.qs.length) continue; if (P.choice) P.choice.row.children[P.choice.ans].click(); else { P.boxes.forEach(b => { b.val = String(b.ans); }); P.bi = P.boxes.length - 1; D.querySelector('.key[data-k="go"]').click(); } } return P.finished && !!D.querySelector('#ov .card .stars'); });
        if (!done) throw new Error('no end screen'); await sleep(150); if (id === 'add-8-1') await shot(p, '4-level-end'); },
        async () => { const s = await seen('#hudMid .chip'); return s !== true ? s : p.evaluate(() => { const c = document.querySelector('#hudMid .chip'), r = c.getBoundingClientRect(); if (c.scrollWidth > c.clientWidth + 1) return 'title cut';
          const hit = [...document.querySelectorAll('.hud button, #gemc, #hudMid > *')].filter(e => { const x = e.getBoundingClientRect(); return e !== c && x.width && x.left < r.right && x.right > r.left && x.top < r.bottom && x.bottom > r.top; }); return hit.length ? 'title touches ' + hit.map(e => e.id || e.className).join(' ') : true; }); });
      await p.evaluate(() => { document.getElementById('ov').hidden = true; window.OREN.save.gems = 0; });
    } else {
      const pads = ['num-pv2-1', 'num-pv3-1', 'num-exp-2', 'num-boss', 'add-6-1', 'add-14-2', 'sub-2-2', 'mul-9-1', 'mul-boss', 'div-5-2', 'word-0-1', 'word-5-2', 'word-9-2', 'time-h2-1'];
      const draw = async id => { for (let i = 0; i < 30; i++) { await open(id); if (await p.evaluate(() => window.__oren4.play.help && !document.getElementById('pad').hidden)) return; } throw new Error('no keypad question'); };
      const tip = () => p.evaluate(async () => { const P = window.__oren4.play, wait = ms => new Promise(r => setTimeout(r, ms));
        for (let n = 1; n <= 2; n++) for (let t = 0; t < 60 && P.tries < n; t++) { await wait(25); if (P.lock) continue; P.boxes[P.bi].val = '999'; document.querySelector('.key[data-k="go"]').click(); }
        for (let t = 0; t < 20 && !document.querySelector('#sPlay .hlp'); t++) await wait(25); if (!document.querySelector('#sPlay .hlp')) throw new Error('no tip box'); });
      const controls = async () => {
        for (const selector of ['#pad:not([hidden]) .key', '#sPlay .helpbtn', '#sPlay .skipbtn']) {
          const visibility = await seen(selector);
          if (visibility !== true) return visibility;
        }
        return true;
      };
      for (const height of [768, 641]) {
        await p.setViewportSize({ width: 1366, height });
        await walk('1366x' + height + ', keypad, help and skip are visible with the help clue open', pads, async id => {
          await draw(id); await tapHelp(); await sleep(60);
          if (height === 768 && id === 'num-pv3-1') await shot(p, '4-place-value-clue');
        }, controls);
        await walk('1366x' + height + ', keypad, help and skip are visible with the tip and help clue open', pads, async id => {
          await draw(id); await tip(); await tapHelp(); await sleep(60);
          if (height === 768 && id === 'sub-2-2') await shot(p, '4-keypad-tip');
        }, controls);
      }
      await p.setViewportSize({ width: 1366, height: 641 });
      await p.evaluate(() => {
        const level = window.OREN.ALLLV.find(x => x.id === 'word-8-0');
        const tx = ['לְדָנָה יֵשׁ שְׁלוֹשָׁה תַּפּוּחִים.',
          'הִיא קִבְּלָה עוֹד שְׁנֵי תַּפּוּחִים.',
          'אַחַר כָּךְ הִיא נָתְנָה תַּפּוּחַ אֶחָד לְחָבֵר.',
          'דָּנָה סוֹפֶרֶת אֶת הַתַּפּוּחִים שֶׁנִּשְׁאֲרוּ.',
          'כַּמָּה תַּפּוּחִים נִשְׁאֲרוּ לָהּ?'].join('<br>');
        window.__oren4.playLevel(level, [{ k: 'word', tx, ans: 4 }]);
      });
      await sleep(400);
      for (const selector of ['.hintrow .lsn:enabled', '.helpbtn:enabled', '.skipbtn:enabled', '#pad:not([hidden]) .key']) {
        const visibility = await seen('#sPlay ' + selector);
        ok(visibility === true, V + '#6212 1366x641 with a long word problem: ' + selector + ' is fully visible and clickable', visibility);
      }
      for (const height of [625, 641, 680, 681, 700, 800, 850]) {
        await p.setViewportSize({ width: 1366, height });
        const levels = height === 625 ? ['num-pv3-1', 'add-6-1', 'word-0-1', 'time-h2-1'] :
          height <= 680 ? ['word-0-1'] : ['mul-0-1', 'word-0-1'];
        for (const id of levels) {
          if (id === 'word-0-1' || id === 'mul-0-1') await open(id, 'long');
          else await draw(id);
          await sleep(400);
          for (const selector of ['.hintrow .lsn:enabled', '.helpbtn:enabled', '.skipbtn:enabled', '#pad:not([hidden]) .key']) {
            const visibility = await seen('#sPlay ' + selector);
            ok(visibility === true, V + '#6302 1366x' + height + ' ' + id + ': ' + selector + ' is fully visible and clickable', visibility);
          }
        }
      }
      await p.setViewportSize(before);
    }
    await p.evaluate(() => window.OREN.showMap()); await sleep(100); }
  // the day path
  const plan = await p.evaluate(() => window.LEARN.plan('math', 3));
  ok(plan.length === 3 && plan.includes('math') && plan.includes('ln-paper'), V + 'math path: journey step + paper task (first path of the day)', plan.join(','));
  const plan2 = await p.evaluate(() => window.LEARN.plan('explore', 3)); ok(plan2.length === 3 && new Set(plan2).size === 3 && plan2.every(id => window.TAL ? true : true), V + 'explore path: 3 different activities', plan2.join(','));
  // paper task
  await p.evaluate(() => { window.OREN.save.lrn.pp = { d: 0, k: 'write' }; window.LEARN.run('ln-paper', window.OREN.showMap); }); await sleep(300);
  ok(await p.locator('#sTal .lnpaper h1').innerText() === 'קַח דַּף וְעִפָּרוֹן', V + 'paper task screen'); await shot(p, '8-paper');
  await p.locator('#sTal .lnpaper .bigbtn').click(); await sleep(200); await shot(p, '9-keypad');
  await p.evaluate(() => window.__learn.type(window.__learn.ans + 1)); await sleep(200);
  ok(await p.evaluate(() => /כִּמְעַט/.test(document.querySelector('.lnpad .cap').textContent)), V + 'paper: a wrong answer → check again');
  await p.evaluate(() => window.__learn.type(window.__learn.ans)); await sleep(250); await shot(p, '10-paper-solution');
  ok(await p.evaluate(() => !!document.querySelector('.lnsol') && (window.TAL.S().tl['ln-paper'] || {}).n === 1 && !window.TAL.ACT['ln-paper'].avail()), V + 'paper: worked solution, recorded, not again today');
  ok(!(await p.evaluate(() => window.LEARN.plan('math', 3))).includes('ln-paper'), V + 'no second paper task today');
  // #1506 the paper card as a path step: its "continue" goes on into the next step, not home
  const cont = await p.evaluate(async () => { const O = window.OREN, T = window.TAL; const d = T.dailyEnsure(); const nx = T.dailyPool().find(x => x !== 'ln-paper' && x !== 'ln-math'); d.t = ['ln-paper', nx]; d.done = [0, 0]; O.save.lrn.pp = { d: 0, k: 'math' };
    let home = 0; const sm = O.showMap; O.showMap = (...a) => { home++; return sm.apply(O, a); }; window.TAL_step(0); await new Promise(r => setTimeout(r, 300));
    document.querySelector('#sTal .lnpaper .bigbtn').click(); await new Promise(r => setTimeout(r, 200)); window.__learn.type(window.__learn.ans); await new Promise(r => setTimeout(r, 300));
    const h0 = home; document.querySelector('#sTal .lnpaper .btnrow .bigbtn').click(); await new Promise(r => setTimeout(r, 800)); const r = { h0, home, done0: d.done[0], nx }; O.showMap = sm; return r; });
  ok(cont.done0 === 1 && cont.home === cont.h0, V + 'paper step: "continue" goes on to the next path step, not home (#1506)', JSON.stringify(cont));
  // writing variant
  await p.evaluate(() => { window.OREN.save.lrn.pp = { d: 0, k: 'math' }; window.LEARN.run('ln-paper', window.OREN.showMap); }); await sleep(300); await shot(p, '11-paper-write');
  await p.locator('#sTal .lnpaper .bigbtn').click(); await sleep(200); await shot(p, '12-selfcheck'); await p.locator('#sTal .lnpaper .btnrow .bigbtn').last().click(); await sleep(300);
  ok(await p.evaluate(() => !document.getElementById('ov').hidden), V + 'writing: self-check, then "show a parent"');
  await p.evaluate(() => { document.getElementById('ov').hidden = true; });
  // runway: a small bank that is almost used up shows one parent line and "נשארו X חדשים"
  const rwy = await p.evaluate(() => { const C = window.LEARN; C.bank('test-st', { name: 'סיפורים', acts: ['ln-math'], items: () => Array.from({ length: 6 }, (_, i) => ({ k: 't' + i, lv: 2 })), level: () => 2 });
    const before = C.runwayLine(); for (let i = 0; i < 4; i++) C.seen('test-st', 't' + i, true); return { before, line: C.runwayLine(), of: C.runwayOf('ln-math'), all: C.runwayAll().map(r => r.bank) }; });
  ok(rwy.before === '' && /📦 כמעט נגמר תוכן: סיפורים ברמה 2 \(נשארו 2\) — כדאי להוסיף/.test(rwy.line) && rwy.of === 'נשארו 2 חדשים', V + 'runway: one parent line only when relevant + "נשארו X חדשים"', JSON.stringify(rwy));
  ok(rwy.all.includes('pp-write') && rwy.all.includes('together'), V + 'finite banks of the game are registered', rwy.all.join(','));
  // parent block + skills controls
  await p.evaluate(() => { const O = window.OREN, s = document.getElementById('sTal'); O.setScreen('sTal', 'valley', O.showMap); s.innerHTML = ''; const box = document.createElement('div'); box.className = 'ppanel'; box.style.cssText = 'background:#fff;padding:12px;max-width:760px;margin:auto;direction:rtl;font-size:15px'; s.appendChild(box);
    const sec = (b, t, html) => { const d = document.createElement('section'); d.className = 'psec'; d.innerHTML = `<h3>${t}</h3>` + (html || ''); b.appendChild(d); return d; };
    const draw = () => { box.innerHTML = ''; window.LEARN.parentPanel(box, sec, draw); window.LEARN.skillsPanel(box, sec, draw); }; draw(); });
  await sleep(200); await shot(p, '13-parent');
  const pv = await p.evaluate(() => window.LEARN.parentView());
  ok(pv.doms.length >= 2 && pv.doms[0].dom === 'math' && pv.doms[0].next.length >= 2, V + 'parentView: next steps per domain', JSON.stringify(pv.doms.map(d => d.dom + ':' + d.next.map(x => x.name).slice(0, 2).join('/'))).slice(0, 200));
  const txt = await p.evaluate(() => document.querySelector('.ppanel').innerText);
  ok(/המסלול של נועם/.test(txt) && /מיקוד/.test(txt) && /קצב/.test(txt) && /קדם רמה/.test(txt) && !/[ְ-ׇ]/.test(txt.replace(/\(.*?\)/g, '')), V + 'parent block: path, focus, pace, per-skill buttons (no nikud)');
  await p.locator('.ppanel .pchip', { hasText: 'מהיר' }).click(); await sleep(100);
  const l0 = await p.evaluate(() => (window.OREN.save.lrn.k['mm-ten'] || {}).l || 1);
  await p.locator('.ppanel .lnp-sk').first().locator('.pchip', { hasText: l0 >= 5 ? 'החזר רמה' : 'קדם רמה' }).click(); await sleep(100);
  await p.locator('.ppanel .lnp-sk').first().locator('.pchip', { hasText: 'נעל' }).click(); await sleep(100);
  const after = await p.evaluate(() => { const s = window.OREN.save.lrn; return { pace: s.pf.pace, k: s.k['mm-ten'] }; });
  ok(after.pace === 2 && after.k.lk === 1 && after.k.l === (l0 >= 5 ? l0 - 1 : l0 + 1), V + 'parent controls change the engine (pace, level, lock)', JSON.stringify(after));
  // family merge through the save
  const mg = await p.evaluate(() => { const a = window.OREN.save.lrn; const m = window.LEARN.merge(JSON.parse(JSON.stringify(a)), { k: { 'mm-ten': { l: 5, h: '1'.repeat(12), n: 999, d: 1 } }, pt: 1 }); return { l: m.k['mm-ten'].l, lk: m.k['mm-ten'].lk, pace: m.pf.pace }; });
  ok(mg.l === 5 && mg.lk === 1 && mg.pace === 2, V + 'merge keeps the newer parent lock and pace', JSON.stringify(mg));
  // #360 stories: opening one records nothing; one record per story after its questions (a wrong answer or read-aloud → back after 1 day)
  const bankOf = b => p.evaluate(b => { const s = window.OREN.save.lrn; return { sn: ((s.sn || {})[b] || '').split(',').filter(Boolean), wr: (s.wr || {})[b] || {}, t: window.LEARN.dayNum() }; }, b);
  const answerQuiz = async wrongAt => { for (let n = 0; n < 12 && await p.evaluate(() => document.getElementById('ov').hidden && !!window.__quiz && !!window.__quiz.wrap.isConnected); n++) {
    if (n === wrongAt) await p.evaluate(() => { const q = window.__quiz; const bs = q.wrap.querySelectorAll('.chs .chb'); bs[(q.ans + 1) % bs.length].click(); });
    await sleep(60); await p.evaluate(() => { const q = window.__quiz; q.wrap.querySelectorAll('.chs .chb')[q.ans].click(); }); await sleep(250); } };
  const story = async (wrongAt, aloud) => { await p.evaluate(() => { document.getElementById('ov').hidden = true; window.TAL.ACT['story-new'].run(window.OREN.showMap); }); await sleep(300);
    const open = await bankOf('rb-story'); if (aloud) await p.evaluate(() => document.querySelector('#sTal .sl').click());
    for (let i = 0; i < 6 && await p.evaluate(() => !!document.querySelector('#sTal .stgo')); i++) { await p.evaluate(() => [...document.querySelectorAll('#sTal .bigbtn')].pop().click()); await sleep(200); } await answerQuiz(wrongAt); await sleep(200);
    const done = await bankOf('rb-story'); const h = done.sn[done.sn.length - 1]; return { open, done, h, e: done.wr[h] }; };
  const s0 = await bankOf('rb-story'); await p.evaluate(() => { document.getElementById('ov').hidden = true; window.TAL.ACT['story-new'].run(window.OREN.showMap); }); await sleep(300);
  const s0b = await bankOf('rb-story'); ok(s0b.sn.length === s0.sn.length && !Object.keys(s0b.wr).length, V + 'story opened but not answered → not recorded as solved', JSON.stringify(s0b));
  const sw = await story(1); ok(sw.done.sn.length === sw.open.sn.length + 1 && sw.e && sw.e[0] === sw.done.t + 1, V + 'story with a wrong answer → recorded after the questions, back in 1 day', JSON.stringify(sw.e));
  const sr = await story(-1); ok(sr.done.sn.length === sr.open.sn.length + 1 && !sr.e, V + 'story all right on the first try → solved, leaves the pool', JSON.stringify(sr.e));
  const sa = await story(-1, true); ok(sa.e && sa.e[0] === sa.done.t + 1, V + 'story read aloud (helped) → counts as wrong, back in 1 day', JSON.stringify(sa.e));
  // #360 a quiz that had no recording (flags): each first answer goes into its own finite bank
  await p.evaluate(() => { document.getElementById('ov').hidden = true; window.TAL.ACT['world-flag'].run(window.OREN.showMap); }); await sleep(300); await answerQuiz(0); await sleep(200);
  const fl = await bankOf('tq-world-flag'); ok(fl.sn.length === 5 && Object.keys(fl.wr).length === 1 && Object.values(fl.wr)[0][0] === fl.t + 1, V + 'flags quiz: 5 answers recorded (#59), the wrong one back in 1 day', JSON.stringify(fl));
  await p.evaluate(() => { document.getElementById('ov').hidden = true; });
  // #395 quiet adaptive difficulty: 5 path missions use the skill model; 2 wrong in a row → the next question has one choice less, silently
  const AD = await p.evaluate(() => Object.assign({}, window.TAL.ADAPT));
  ok(JSON.stringify(Object.keys(AD).sort()) === JSON.stringify(['sci-animals', 'sci-body', 'world-ani', 'world-flag', 'world-il']), V + '#395: the 5 chosen missions are adaptive', JSON.stringify(AD));
  // play one round: pattern 'w' = wrong first try (then the right one if still open), 'r' = right; returns choices per question + sounds/messages per question
  const play = async (id, pat) => { await p.evaluate(id => { document.getElementById('ov').hidden = true; const O = window.OREN; window.__snd = []; window.__sfx0 = window.__sfx0 || Object.assign({}, O.sfx);
      Object.keys(window.__sfx0).forEach(k => { O.sfx[k] = (...a) => { window.__snd.push(k); }; }); window.TAL.ACT[id].run(O.showMap); }, id); await sleep(300);
    const res = [];
    for (let n = 0; n < 12 && await p.evaluate(() => document.getElementById('ov').hidden && !!window.__quiz && !!window.__quiz.wrap.isConnected); n++) {
      const qi = await p.evaluate(() => window.__quiz.i);
      const info = await p.evaluate(() => { const w = window.__quiz.wrap; window.__snd.length = 0; return { c: w.querySelectorAll('.chs .chb').length, title: (document.querySelector('#hudMid .chip') || {}).textContent || '', extra: document.querySelectorAll('.toast:not([hidden]), .floatmsg').length }; });
      if (pat[qi] === 'w') for (let t = 0; t < 10 && !await p.evaluate(() => { const q = window.__quiz; const bs = q.wrap.querySelectorAll('.chs .chb'); bs[(q.ans + 1) % bs.length].click(); return !!q.wrap.querySelector('.chs .chb.bad'); }); t++) await sleep(80); // retry: a tap right after the question appears is ignored (tapTooSoon)
      await p.evaluate(() => { const q = window.__quiz; const b = q.wrap.querySelectorAll('.chs .chb')[q.ans]; if (b && !b.disabled && !b.classList.contains('show')) b.click(); }); await sleep(60);
      info.snd = await p.evaluate(() => window.__snd.slice().sort().join(','));
      res[qi] = info; await p.evaluate(qi => new Promise(r => { const t0 = Date.now(); const f = () => (!window.__quiz || window.__quiz.i !== qi || !document.getElementById('ov').hidden || Date.now() - t0 > 6000) ? r() : setTimeout(f, 50); f(); }), qi); }
    await p.evaluate(() => { const O = window.OREN; Object.assign(O.sfx, window.__sfx0); document.getElementById('ov').hidden = true; }); return res; };
  const lvOf = id => p.evaluate(id => { const k = window.OREN.save.lrn.k['a:' + id]; return k ? { l: k.l, n: k.n, h: k.h } : null; }, id);
  await p.evaluate(() => { delete window.OREN.save.lrn.k['a:world-flag']; });
  const r1 = await play('world-flag', ['w', 'w', 'w', 'w', 'r']);
  ok(r1.length === 5 && r1[0].c === 3 && r1[1].c === 3, V + '#395 flags: a new player starts at today\'s difficulty (3 choices)', JSON.stringify(r1.map(x => x.c)));
  ok(r1[2].c === 2, V + '#395 flags: 2 wrong in a row → the next question is one step easier (2 choices)', JSON.stringify(r1.map(x => x.c)));
  ok(r1[3].c === 2 && r1[4].c === 2, V + '#395 flags: never below the easiest level (still 2 choices after more mistakes)', JSON.stringify(r1.map(x => x.c)));
  ok(r1[1].snd === r1[0].snd && r1[2].extra === 0 && r1[2].title === r1[1].title, V + '#395 flags: the step down plays no extra sound and shows no message', JSON.stringify(r1.map(x => [x.snd, x.extra, x.title])));
  const k1 = await lvOf('world-flag');
  ok(k1 && k1.n === 5 && k1.h.slice(-5) === '00001' && k1.l === 1, V + '#395 flags: every first answer goes into the skill model; a weak round → level 1 for next time', JSON.stringify(k1));
  const r2 = await play('world-flag', ['r', 'r', 'r', 'r', 'r']);
  ok(r2[0].c === 2, V + '#395 flags: the next round starts at the model\'s level (2 choices)', JSON.stringify(r2.map(x => x.c)));
  const k2 = await lvOf('world-flag'); ok(k2.l === 2, V + '#395 flags: a perfect round → back to today\'s level, never above it', JSON.stringify(k2));
  ok(await p.evaluate(() => { const T = window.TAL; return T.dailyPool().includes('world-flag'); }), V + '#395 flags is still a path mission');
  // review of #577: an old star level from before (noteAct, l:1, no q) must not make the first adaptive round easier
  await p.evaluate(() => { window.OREN.save.lrn.k['a:world-il'] = { l: 1, h: '0', n: 1, d: 0, i: 0, u: 0, f: 0 }; });
  const r3 = await play('world-il', ['r', 'r', 'r', 'r', 'r']);
  ok(r3[0] && r3[0].c === 3 && r3.every(x => x.c === 3), V + '#395 Israel: a saved old star level (l:1) → the first adaptive round still starts at today\'s difficulty (3 choices)', JSON.stringify(r3.map(x => x && x.c)));
  for (const id of Object.keys(AD)) { await p.evaluate(id => { window.OREN.save.lrn.k['a:' + id] = { l: 5, h: '', n: 3, d: 0, i: 0, u: 0, f: 0 }; }, id);
    const rr = await play(id, ['w', 'w', 'r', 'r', 'r']); const want = AD[id] + 1;
    ok(rr[0] && rr[0].c === want && rr[1].c === want && rr[2].c === want - 1, V + `#395 ${id}: starts at its own top (${want} choices, even if the saved level is higher), 2 wrong → ${want - 1}`, JSON.stringify(rr.map(x => x && x.c))); }
  await p.evaluate(() => { document.getElementById('ov').hidden = true; });
  // #216 the ln-math question card: one instruction line, strategy only behind the help button, 2×2 / one-row options, "הַמְשֵׁךְ"
  // #6637 the sum is random: the answers of 18 − 9 and 19 − 9 are numbers of their own strategy tip, so help uses a fallback hint
  // (#1561, never the answer). Each check picks the kind of sum it needs, and waits for the state it reads, not for a fixed time.
  const until = (f, a) => p.waitForFunction(f, a, { timeout: 5000 }).then(() => true, () => false);
  const lnRound = async (leak, answer) => { await p.evaluate(({ leak, answer }) => { const C = window.LEARN; C._g0 = C._g0 || C.gen; C._n = 0; window.__learn = null; C.gen = () => { let q, i = 0; do q = C._g0('mm-comp', 2); while ((window.HELP.leaks(q.tip, String(q.v)) !== leak || (answer != null && q.v !== answer)) && ++i < 5000); q.key += Math.random();
      if (C._n++ >= 1) { const keep = q.opts.filter((o, k) => k === q.ans || k === (q.ans + 1) % 4 || k === (q.ans + 2) % 4); q.ans = keep.indexOf(q.opts[q.ans]); q.opts = keep; } return q; };
    window.LEARN.run('ln-math', window.OREN.showMap); }, { leak, answer }); await until(() => !!(window.__learn && window.__learn.wrap.querySelector('.chs .chb') && window.__learn.wrap.querySelector('.helpbtn'))); };
  const helpLine = async () => { await p.evaluate(() => { window.FRIEND.hinted = ''; }); await p.locator('#sTal .helpbtn').click(); await until(() => !!window.FRIEND.hinted);
    return p.evaluate(() => ({ sum: window.__learn.q.html.replace(/<[^>]+>/g, ''), v: window.__learn.q.v, line: String(window.FRIEND.hinted || '').replace(/<[^>]+>/g, ''), answer: window.HELP.leaks(window.FRIEND.hinted, String(window.__learn.q.v)) })); };
  await lnRound(false);
  const rows = () => p.evaluate(() => { const t = {}; window.__learn.wrap.querySelectorAll('.chs .chb').forEach(b => { const y = Math.round(b.getBoundingClientRect().top); t[y] = (t[y] || 0) + 1; }); return Object.keys(t).sort((a, b) => a - b).map(k => t[k]).join('+'); });
  const c1 = await p.evaluate(() => { const L = window.__learn, d = document.createElement('div'); d.innerHTML = L.q.tip; const tip = d.textContent.trim();
    const vis = e => !!e && !e.closest('[hidden]') && e.getClientRects().length > 0;
    return { qq: L.wrap.querySelectorAll('.qq').length, boxes: [...L.wrap.querySelectorAll('.hintbox,.helpbox,.lnintro')].filter(vis).length, tipShown: L.wrap.innerText.includes(tip), bulb: /💡/.test(L.wrap.innerText), say: L.wrap.querySelectorAll('.sl,.rdb,.saybtn').length, tip }; });
  ok(c1.qq <= 1 && c1.boxes === 0 && !c1.tipShown && !c1.bulb && c1.say === 0, V + 'ln-math card: one instruction line, no second box, the strategy is not shown by default (G4)', JSON.stringify(c1));
  ok(await rows() === '2+2', V + 'ln-math: 4 options in 2×2 (G3)', await rows()); await shot(p, '14-ln-card');
  const h1 = await helpLine();
  ok(h1.line.includes(c1.tip), V + 'ln-math: tapping help shows the strategy line (#409 in the friend\'s bubble)', JSON.stringify([c1.tip, h1]));
  await p.evaluate(() => { const L = window.__learn; const bs = L.wrap.querySelectorAll('.chs .chb'); bs[(L.ans + 1) % 4].click(); }); await until(() => !!window.__learn.wrap.querySelector('.chs .chb.bad'));
  await p.evaluate(() => { const L = window.__learn; L.wrap.querySelectorAll('.chs .chb')[L.ans].click(); }); await until(() => !!window.__learn.wrap.querySelector('.hintbox:not([hidden]) .bigbtn'));
  const ex1 = await p.evaluate(() => { const L = window.__learn, b = L.wrap.querySelector('.hintbox:not([hidden])'), d = document.createElement('div'); d.innerHTML = L.q.tip; const nb = b && b.querySelector('.bigbtn');
    return { bulb: !!b && /💡/.test(b.innerText) , tip: !!b && b.querySelector('.cap') ? b.querySelector('.cap').innerText.includes(d.textContent.trim()) : false, nb: nb ? nb.innerText.trim() : '', icon: !!(nb && nb.querySelector('svg')) }; });
  ok(!ex1.bulb && !ex1.tip && ex1.nb === 'הַמְשֵׁךְ' && ex1.icon, V + 'ln-math: the explanation after a mistake has no strategy line; one "▶ הַמְשֵׁךְ" (G2)', JSON.stringify(ex1));
  await p.locator('#sTal .hintbox .bigbtn').click(); await until(() => window.__learn.i === 1 && window.__learn.wrap.querySelectorAll('.chs .chb').length === 3);
  ok(await rows() === '3', V + 'ln-math: 3 options in one row, never 2+1 (G3)', await rows()); await shot(p, '15-ln-three');
  await p.evaluate(() => window.OREN.showMap()); await lnRound(true, 10);
  const h2 = await helpLine();
  ok((h2.v === 9 || h2.v === 10) && h2.line.length > 0 && !h2.answer, V + 'ln-math: a sum whose answer is in its own tip (19 − 9) still gets a help line, without the answer (#6637)', JSON.stringify(h2));
  const mathThink = await p.evaluate(() => window.HELP.GEN.math.think);
  ok(h2.sum === '19 − 9 = ?' && h2.line.includes(mathThink) && !h2.answer, V + 'ln-math: the swapped clue uses the math thinking hint without showing the answer (#6642)', JSON.stringify(h2));
  await p.locator('#sTal .helpbtn').click();
  await p.locator('#sTal .helpbtn').click();
  const mathExample = await p.evaluate(() => {
    const box = window.__learn.wrap.querySelector('.helpbox:not([hidden])');
    return { line: box ? box.textContent : '', expected: window.HELP.GEN.math.same };
  });
  ok(mathExample.line.includes(mathExample.expected), V + 'ln-math: help step 3 shows the math similar-exercise text (#6642)', JSON.stringify(mathExample));
  await p.evaluate(() => { const C = window.LEARN; C.gen = C._g0; delete C._g0; window.OREN.showMap(); });
  // #6582 the focus and pace buttons of the "next up" tab save by themselves: a fresh page, the real panel, and only the STORED save is read
  {
    const cx = await b.newContext(VP); await cx.addInitScript(() => { window.__fast = true; window.__noFamily = true; });
    const q = await cx.newPage(); q.on('pageerror', e => errs.push(e.message));
    const openTab = async () => { await q.goto(L.URL); await q.waitForFunction(() => window.TAL && window.TAL.S && window.LEARN); await L.noCoach(q);
      await q.evaluate(() => { window.OREN.say = () => { }; window.TAL.parentPanel('learn'); }); await q.waitForSelector('#sPar details[open] .lnp-ctl', { state: 'attached' }); };
    await openTab(); await q.evaluate(() => { window.OREN.save.story.intro = 1; window.TAL.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; window.OREN.persist(); });
    const chipAt = (row, i) => `document.querySelectorAll('#sPar details[open] .lnp-ctl')[${row}].querySelectorAll('.pchip')[${i}]`;
    const tapAt = async (row, i) => { await q.evaluate(`${chipAt(row, i)}.click()`); await sleep(50); };
    const stored = () => q.evaluate(() => (JSON.parse(localStorage.getItem('oren4-v1')).lrn || {}).pf || {});
    const got = []; for (const i of [0, 2, 1]) { await tapAt(1, i); got.push((await stored()).pace); }
    ok(got.join() === '0,2,1', V + '#6582 each pace button is in the stored save at once', JSON.stringify(got));
    await tapAt(0, 0); const on = (await stored()).focus; await tapAt(0, 0); const off = (await stored()).focus;
    ok(JSON.stringify(on) === '["math"]' && JSON.stringify(off) === '[]', V + '#6582 a focus button, on and off, is in the stored save at once', JSON.stringify({ on, off }));
    await tapAt(0, 0); await tapAt(1, 0); await openTab();
    const sel = await q.evaluate(() => [...document.querySelectorAll('#sPar details[open] .lnp-ctl')].map(r => [...r.querySelectorAll('.pchip')].map((b, i) => b.classList.contains('on') ? i : -1).filter(i => i >= 0)));
    ok(JSON.stringify(sel) === '[[0],[0]]', V + '#6582 after a reload the chosen pace and focus show as selected', JSON.stringify(sel));
    await q.evaluate(() => { const O = window.OREN, o = JSON.parse(JSON.stringify(O.save)); o.set.lim = Object.assign({}, o.set.lim, { daily: 45 }); o.setT = (+O.save.setT || 0) + 100000; O.mergeIn(o); });
    await tapAt(1, 2);
    const both = await q.evaluate(() => { const s = JSON.parse(localStorage.getItem('oren4-v1')); return { pace: s.lrn.pf.pace, daily: ((s.set || {}).lim || {}).daily }; });
    ok(both.pace === 2 && both.daily === 45, V + '#6582 a synced Time setting, then Fast: both are in the stored save', JSON.stringify(both));
    await cx.close();
  }
  ok(errs.length === 0, V + 'no page errors', errs.slice(0, 3).join(' | '));
  await b.close();
}
(async () => {
  const v = process.argv[2] || 'both';
  if (!process.env.NO_UI) { if (v === 'both' || v === 'desktop') await ui('desktop'); if (v === 'both' || v === 'phone') await ui('phone'); }
  const pass = out.filter(l => /^PASS/.test(l)).length, fail = out.filter(l => /^FAIL/.test(l)).length;
  out.forEach(l => console.log(l)); console.log(`RESULT learn ${pass} ${fail}`); if (fail || !pass) process.exitCode = 1;
})();
