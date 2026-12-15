// #4063: the "idle" event fires only after a quiet stretch on the open question; input restarts the wait; leaving cancels it.
// shots.js runs in a vm with a fake clock and a fake page (no browser).
const fs = require('fs'), path = require('path'), vm = require('vm');
const res = []; const ok = (n, c, i = '') => res.push((c ? 'PASS ' : 'FAIL ') + n + (i ? ' — ' + i : ''));
function make() {
  let now = 0, id = 0; const timers = new Map(), tracked = [], H = {}; let snap = { q: 'q1' };
  const win = { __idleMs: 1000, OREN: { track: (k, d) => tracked.push(k), evSnap: () => snap, family: 'f' }, SHOTS: null };
  const doc = { visibilityState: 'visible', addEventListener: (t, f) => { (H[t] = H[t] || []).push(f); }, querySelectorAll: () => [], getElementById: () => null, body: null };
  const ctx = { window: win, document: doc, navigator: {}, performance: { now: () => now }, setTimeout: (f, ms) => { timers.set(++id, [now + ms, f]); return id; },
    clearTimeout: i => timers.delete(i), PerformanceObserver: undefined, getComputedStyle: () => ({}), console };
  win.setTimeout = ctx.setTimeout; vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'shots.js'), 'utf8'), ctx);
  const advance = ms => { const end = now + ms; for (;;) { let n = null; for (const [i, [t]] of timers) if (t <= end && (n == null || t < timers.get(n)[0])) n = i; if (n == null) break; const [t, f] = timers.get(n); timers.delete(n); now = t; f(); } now = end; };
  return { on: e => win.SHOTS.on(e), tap: () => (H.pointerdown || []).forEach(f => f()), advance, tracked, setQ: q => { snap = { q }; } };
}
{ const m = make(); m.on({ k: 'q', q: 'q1' }); for (let i = 0; i < 10; i++) { m.advance(600); m.tap(); } m.advance(900);
  ok('active tapping logs no idle', m.tracked.length === 0, m.tracked.join()); m.advance(200);
  ok('real waiting after the last tap logs one idle', m.tracked.join() === 'idle', m.tracked.join()); m.advance(5000); ok('only one', m.tracked.length === 1); }
{ const m = make(); m.on({ k: 'q', q: 'q1' }); m.advance(500); m.on({ k: 'scr', s: 'sWorld' }); m.advance(5000); ok('leaving the screen logs no idle', m.tracked.length === 0, m.tracked.join()); }
{ const m = make(); m.on({ k: 'q', q: 'q1' }); m.advance(1100); ok('quiet question logs one idle', m.tracked.join() === 'idle'); }
{ const m = make(); m.on({ k: 'q', q: 'q1' }); m.setQ('q2'); m.advance(1100); ok('another question open: no idle for the old one', m.tracked.length === 0); }
console.log(res.join('\n')); process.exit(res.some(r => r.startsWith('FAIL')) ? 1 : 0);
