// #2384 return cue of the friend on arcade, story and building-block screens: walks every such screen (tests/walk.js) and lists the ones that break the rule.
// (counts the friend's FRIEND.log: talk() writes it for every line, even when the voice dedupes a repeat inside 2.5 s)
// Rule per screen: after a break the cue is said once, in the friend's voice, with nikud; opening again at once says nothing more; a busy voice (the narrator) gets no cue.
const L = require('./lib'), W = require('./walk');
const { chromium } = require('playwright'); const sleep = L.sleep;
const NIK = /[ְ-ׇּׁׂ]/;
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext(L.VIEWPORT); await L.fixedClock(ctx);
  await ctx.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message)); await p.goto(L.URL); await L.noCoach(p);
  await p.evaluate(() => { const O = window.OREN, T = window.TAL; O.save.story.intro = 1; T.S().prof = { an: 'cat', col: '#3a8fc4', love: 'art' }; O.showMap(); }); await sleep(300);
  const ids = await p.evaluate(() => { const F = window.FRIEND; const arc = window.TAL.arcGames.map(g => 'arc-' + g.id);
    const acts = Object.values(window.TAL.ACT).filter(a => F.CUE.test(a.id)).map(a => a.id); return [...arc, ...acts]; });
  const res = [];
  res.push((ids.some(i => i.startsWith('arc-')) && ids.some(i => i.startsWith('story-')) && ids.some(i => i.startsWith('blk-')) ? 'PASS ' : 'FAIL ') + 'cue screens found: arcade, story, building blocks (' + ids.length + ')');
  const open = async id => { await p.evaluate(id => { const O = window.OREN; O.save.frt = Date.now() - 31 * 60000; window.FRIEND.log.length = 0; window.FRIEND.hush && 0; document.querySelector('#ov').hidden = true;
    if (id.startsWith('arc-')) window.__arc.start(id.slice(4)); else window.TAL.ACT[id].run(() => {}); }, id); await p.waitForFunction(() => window.FRIEND.log.includes(window.FRIEND.react.lines.back), null, { timeout: 5000 }).catch(() => {}); };
  const rule = async id => p.evaluate(id => { const F = window.FRIEND, O = window.OREN, line = F.react.lines.back, n = F.log.filter(x => x === line).length;
    if (n !== 1) return 'cue said ' + n + ' times'; if (!/[\u05b0-\u05c7]/.test(line)) return 'no nikud'; if (!F.speakList().includes(line)) return 'line not in the pregen list';
    O.evMission(id); return new Promise(r => setTimeout(() => r(F.log.filter(x => x === line).length === 1 || 'said again at once'), 900)); }, id);
  const w = await W.walkScreens(ids, open, rule);
  res.push(W.walkLine('#2384 return cue: once per moment, Hebrew with nikud, no repeat', w));
  // never over the narrator: a voice waiting in the speech line -> no cue
  const over = await p.evaluate(async () => { const O = window.OREN, F = window.FRIEND; O.save.frt = Date.now() - 31 * 60000; F.log.length = 0; window.__sq = window.__sq || { cur: null, list: [] }; const q = window.__sq, keep = q.cur; q.cur = { text: 'x' };
    O.evMission('story-0'); await new Promise(r => setTimeout(r, 1000)); q.cur = keep; return F.log.filter(x => x === F.react.lines.back).length; });
  res.push((over === 0 ? 'PASS ' : 'FAIL ') + 'no cue while the narrator speaks (' + over + ')');
  const quizN = await p.evaluate(async () => { const O = window.OREN, F = window.FRIEND; O.save.frt = Date.now() - 31 * 60000; F.log.length = 0; O.evMission('think-maze'); await new Promise(r => setTimeout(r, 1000)); return F.log.filter(x => x === F.react.lines.back).length; });   // only the cue line: a stray line from the walk is not a cue
  res.push((quizN === 0 ? 'PASS ' : 'FAIL ') + 'question activities are not cued here (they have their own, #408)');
  res.push((errs.length ? 'FAIL ' : 'PASS ') + 'no page errors' + (errs.length ? ' — ' + errs[0] : ''));
  await b.close(); L.finish('cue', res);   // run.sh needs the RESULT line (#2384 CI)
})().catch(e => { console.log('FAIL crashed — ' + e.message); console.log('RESULT cue 0 1'); process.exitCode = 1; });
