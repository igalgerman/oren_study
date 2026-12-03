// #1225 G2 (docs/design/1069-game-health.md 5.3.1): the universe of the game = every screen id, world + levels, building / activity (the content map's
// cmItems()) and mission id, each item with its gate ('always' | 'unlock', read from a FRESH save so the file is deterministic). A list of ids, no play data.
// Usage: node ci/universe.js            writes ci/universe.json (commit it)
//        node ci/universe.js --stdout   prints it instead
// tests/universe.test.js fails when the committed file differs from a fresh run. Cloud / CI only (tests/lib.js, #284).
const fs = require('fs'), path = require('path');
const FILE = path.join(__dirname, 'universe.json');
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0), byId = (a, b) => cmp(a.id, b.id);

/* open the built game with a fresh save and read the ids through the page objects (nothing is added to the game source) */
async function generate() {
  const L = require('../tests/lib'), { chromium } = require('playwright'), b = await chromium.launch();
  try {
    const c = await b.newContext({ viewport: { width: 1366, height: 768 } });
    await c.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
    const p = await c.newPage(); await p.goto(L.URL); await L.noCoach(p);
    const raw = await p.evaluate(() => {
      const O = window.OREN, T = window.TAL, gate = locked => (locked ? 'unlock' : 'always');
      /* the content map (cmItems) renders one row per item: data-id, a state class, and the area title row above it */
      const box = document.createElement('div');
      T.contentMap(box, (bx, t, h) => { const d = document.createElement('div'); d.innerHTML = h; bx.appendChild(d); return d; }, () => '');
      let area = ''; const rows = [];
      box.querySelectorAll('.cmarea,.cmrow[data-id]').forEach(e => { if (e.classList.contains('cmarea')) area = e.textContent.trim();
        else rows.push({ id: e.dataset.id, area, st: (e.querySelector('.cmst') || { className: '' }).className.replace('cmst', '').trim() }); });
      /* an area is its building id (T.BUILD) when the name matches, else the title text; the math journey is 'math' */
      const strip = s => String(s).replace(/<[^>]*>/g, '').replace(/[\u0591-\u05C7]/g, '').trim(), ids = {};   // the map's titles have no nikud
      T.BUILD.forEach(bd => { ids[strip(bd.name)] = bd.id; });
      rows.forEach(r => { r.area = /^w:/.test(r.id) ? 'math' : (ids[strip(r.area)] || r.area); });
      return {
        screens: [...document.querySelectorAll('#screens > .screen')].map(e => e.id),
        worlds: O.WORLDS.map(w => ({ id: w.id, levels: w.levels.map(l => l.id) })),
        items: rows,
        acts: Object.keys(T.ACT),
        /* a unit (a world's mission id, mis.m) is gated like its first level */
        units: O.WORLDS.flatMap(w => w.units.map(u => ({ id: u.id, lock: !!(O.unlocked && u.lv && u.lv[0] && !O.unlocked(u.lv[0])) }))),
      };
    });
    const items = raw.items.map(r => ({ id: r.id, area: r.area, gate: r.st === 'lock' ? 'unlock' : 'always' })).sort(byId);   // 'off' = parent switched off, counts as 'always'
    const gateOf = {}; items.forEach(x => { gateOf[x.id] = x.gate; });
    const missions = new Map();
    raw.acts.forEach(id => missions.set(id, { id, gate: gateOf[id] || 'always' }));
    raw.units.forEach(u => { if (!missions.has(u.id)) missions.set(u.id, { id: u.id, gate: u.lock ? 'unlock' : 'always' }); });
    return {
      screens: raw.screens.slice().sort(),
      worlds: raw.worlds.map(w => ({ id: w.id, levels: w.levels.slice().sort() })).sort(byId),
      items,
      missions: [...missions.values()].sort(byId),
    };
  } finally { await b.close(); }
}
/* stable bytes: keys in the fixed order of generate(), one line per id so a diff in git reads well, trailing newline */
const stringify = u => '{\n' + [
  '  "screens": ' + JSON.stringify(u.screens),
  '  "worlds": [\n' + u.worlds.map(w => '    ' + JSON.stringify({ id: w.id, levels: w.levels })).join(',\n') + '\n  ]',
  '  "items": [\n' + u.items.map(x => '    ' + JSON.stringify({ id: x.id, area: x.area, gate: x.gate })).join(',\n') + '\n  ]',
  '  "missions": [\n' + u.missions.map(x => '    ' + JSON.stringify({ id: x.id, gate: x.gate })).join(',\n') + '\n  ]',
].join(',\n') + '\n}\n';
/* the differences between two universes as short lines: "+kind:id" (only in b, the fresh one) / "-kind:id" (only in a, the committed one) */
function diff(a, b) {
  const flat = u => new Set([...u.screens.map(s => 'screen:' + s), ...u.worlds.flatMap(w => ['world:' + w.id, ...w.levels.map(l => 'level:' + w.id + '/' + l)]),
    ...u.items.map(x => 'item:' + x.id + ' [' + x.area + ', ' + x.gate + ']'), ...u.missions.map(x => 'mission:' + x.id + ' [' + x.gate + ']')]);
  const A = flat(a), B = flat(b);
  return [...[...A].filter(x => !B.has(x)).map(x => '-' + x), ...[...B].filter(x => !A.has(x)).map(x => '+' + x)];
}
module.exports = { FILE, generate, stringify, diff };
if (require.main === module) generate().then(u => { const s = stringify(u);
  if (process.argv.includes('--stdout')) process.stdout.write(s); else { fs.writeFileSync(FILE, s); console.log('wrote ' + FILE + ' (' + u.screens.length + ' screens, ' + u.items.length + ' items, ' + u.missions.length + ' missions)'); } })
  .catch(e => { console.error(e); process.exit(1); });
