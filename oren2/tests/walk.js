// #745: shared "walk every screen" helper. A rule that must hold on EVERY screen (voice, back/forward, help) is tested by walking all screens,
// not the few the worker looked at. The failure line lists every screen that breaks the rule.
// walkScreens(ids, open, rule): open(id) brings the screen up; rule(id) returns true (ok) or a string/false (broken, the string is the reason).
// Returns { total, broken: ['id' | 'id: reason', ...] }. A throw in open() or rule() counts as broken (never stops the walk).
async function walkScreens(ids, open, rule) {
  const broken = [];
  for (const id of ids) {
    try { await open(id); const r = await rule(id); if (r !== true) broken.push(r ? id + ': ' + r : id); }
    catch (e) { broken.push(id + ': ' + String(e && e.message || e).split('\n')[0]); }
  }
  return { total: ids.length, broken };
}
// one PASS/FAIL line for a suite's result list: 'rule: N of M screens break it: a, b, c'
function walkLine(rule, w) {
  const bad = w.broken.length;
  return (bad === 0 && w.total > 0 ? 'PASS ' : 'FAIL ') + rule + ' (' + w.total + ' screens)' + (bad ? ' — ' + bad + ' break it: ' + w.broken.join(', ') : w.total ? '' : ' — no screens walked');
}
// the ids of every screen of the game (home, city, every activity, world, level, arcade games) and how to open one; `page` is a loaded game page
async function gameScreens(page) {
  const { ids, worlds, levels } = await page.evaluate(() => ({ ids: Object.keys(window.TAL.ACT), worlds: window.OREN.WORLDS.length, levels: window.OREN.ALLLV.length }));
  const range = (n, k) => Array.from({ length: n }, (_, i) => k + i);
  return ['home', 'other-day', 'hub', ...range(4, 'group-'), ...ids.map(i => 'act:' + i), ...range(worlds, 'world-'), ...range(levels, 'level-'),
    'journey', 'kingdom', 'arcade', ...['balloon', 'soccer', 'basket', 'swim', 'mole', 'frog'].map(g => 'arc-' + g)];
}
// the in-page code that opens screen `s`, for a caller that runs it in one step with its own code (bubblewalk.test.js)
function screenCode(s) {
  const i = +s.split('-')[1];
  return { home: 'window.OREN.showMap()', 'other-day': 'window.TAL.otherDay()', hub: 'window.TAL.openHub()', journey: 'window.OREN.showJourney()', kingdom: 'window.OREN.kingdom()', arcade: 'window.TAL_arcade(()=>{})' }[s]
    || (s.startsWith('group-') ? `window.TAL.openGroup(window.TAL.GROUPS[${i}])` : s.startsWith('world-') ? `window.OREN.showWorld(window.OREN.WORLDS[${i}])`
      : s.startsWith('level-') ? `(()=>{const O=window.OREN,l=O.ALLLV[${i}];if(l.type==='learn'){delete O.save.seen[l.u.id];O.startLevel(l);}else window.__oren4.playLevel(l);})()`
        : s.startsWith('arc-') ? `(()=>{window.TAL_arcade(()=>{});window.__arc.start('${s.slice(4)}');})()` : `window.TAL.ACT['${s.slice(4)}'].run(()=>{})`);
}
const openGameScreen = (page, s) => page.evaluate(screenCode(s));
module.exports = { walkScreens, walkLine, gameScreens, screenCode, openGameScreen };
