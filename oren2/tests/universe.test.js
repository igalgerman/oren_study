// #1225 G2 (docs/design/1069-game-health.md 5.3.1): the universe = a committed list of every screen id, world + levels, building / activity (cmItems) and
// mission id with its gate (ci/universe.json). A fresh run of ci/universe.js must equal the committed file, so the map can never go stale.
// Regenerate with: node ci/universe.js   (writes ci/universe.json)
// Usage: node tests/universe.test.js
const fs = require('fs'), path = require('path');
const L = require('./lib');
const U = require('../ci/universe');
(async () => {
  const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
  const file = U.FILE;
  const committed = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : null;
  const fresh = await U.generate();
  // (a) the committed file is the fresh one
  if (!committed) ok('ci/universe.json exists', false, 'run: node ci/universe.js');
  else {
    const d = U.diff(committed, fresh);
    ok('committed universe.json is not stale', d.length === 0, d.slice(0, 12).join(', ') + (d.length > 12 ? ' … (' + d.length + ' differences; run: node ci/universe.js)' : d.length ? ' (run: node ci/universe.js)' : ''));
    ok('committed file is byte-identical to a fresh run (sorted, trailing newline)', fs.readFileSync(file, 'utf8') === U.stringify(fresh));
  }
  // determinism: a second run gives the same bytes
  ok('two runs give the same bytes', U.stringify(await U.generate()) === U.stringify(fresh));
  // (b) coverage and sanity
  const u = committed || fresh;
  const uniq = (n, a) => ok(n + ' unique and not empty', a.length > 0 && new Set(a).size === a.length, a.length + ' ids');
  uniq('screens', u.screens); uniq('worlds', u.worlds.map(w => w.id)); uniq('items', u.items.map(x => x.id)); uniq('missions', u.missions.map(x => x.id));
  const live = await (async () => { const { chromium } = require('playwright'); const b = await chromium.launch();
    try { const c = await b.newContext({ viewport: { width: 1366, height: 768 } }); await c.addInitScript(() => { try { localStorage.clear(); } catch (e) {} window.__fast = true; window.__noFamily = true; });
      const p = await c.newPage(); await p.goto(L.URL); await L.noCoach(p);
      return await p.evaluate(() => { const q = [...document.querySelectorAll('#screens > .screen')].map(e => e.id), T = window.TAL, box = document.createElement('div');
        T.contentMap(box, (b, t, h) => { const d = document.createElement('div'); d.innerHTML = h; b.appendChild(d); return d; }, () => '');
        return { screens: q, items: [...box.querySelectorAll('.cmrow[data-id]')].map(e => e.dataset.id), acts: Object.keys(T.ACT), worlds: window.OREN.WORLDS.map(w => w.id) }; });
    } finally { await b.close(); } })();
  const miss = (a, b) => a.filter(x => !b.includes(x));
  ok('lists every screen id in the page', live.screens.length > 0 && !miss(live.screens, u.screens).length, miss(live.screens, u.screens).join(', '));
  ok('lists every cmItems() id', live.items.length > 0 && !miss(live.items, u.items.map(x => x.id)).length, miss(live.items, u.items.map(x => x.id)).join(', '));
  ok('lists every world with levels', !miss(live.worlds, u.worlds.map(w => w.id)).length && u.worlds.every(w => w.levels.length > 0 && new Set(w.levels).size === w.levels.length));
  ok('every activity is a mission id', !miss(live.acts, u.missions.map(x => x.id)).length, miss(live.acts, u.missions.map(x => x.id)).join(', '));
  ok('every gate is always or unlock', [...u.items, ...u.missions].every(x => x.gate === 'always' || x.gate === 'unlock') && u.items.every(x => x.area));
  ok('some items are gated (the gradual unlock is read)', u.items.some(x => x.gate === 'unlock') && u.items.some(x => x.gate === 'always'));
  // (c) a seeded stale copy is reported
  const bad = JSON.parse(JSON.stringify(u)); bad.items.push({ id: 'zz-made-up', area: 'x', gate: 'always' }); bad.screens.push('sMadeUp');
  const d2 = U.diff(bad, fresh);
  ok('a made-up id in a copy is reported as stale', d2.length === 2 && d2.some(x => /zz-made-up/.test(x)) && d2.some(x => /sMadeUp/.test(x)), d2.join(', '));
  const bad2 = JSON.parse(JSON.stringify(u)); bad2.screens.pop();
  ok('a missing id is reported as stale too', U.diff(bad2, fresh).length === 1);
  L.finish('universe', res);
})().catch(e => { console.log('FAIL crash — ' + e.message); console.log('RESULT universe 0 1'); process.exitCode = 1; });
