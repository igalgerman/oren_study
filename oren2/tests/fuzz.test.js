// #3601: the fuzz runner (tests/fuzz.js) — (1) same seed = same actions, (2) green on a clean build with the fixed CI seed, (3) it FAILS, with the seed printed,
// on a build with an injected error / console error / frozen screen / page crash, (4) its output holds no Hebrew text (no kid name, no play data).
const fs = require('fs'), path = require('path');
const L = require('./lib'), F = require('./fuzz');
const SEED = 5;                                   // the fixed CI seed: green on main today (a manual run with another seed: .github/workflows/fuzz.yml, tests/FUZZ.md)
const bad = (name, js) => { const f = path.join(L.TMP, 'fuzz-' + name + '.html'), h = fs.readFileSync(L.PAGE, 'utf8'), i = h.lastIndexOf('</body>');
  fs.writeFileSync(f, h.slice(0, i) + '<script>' + js + '</script>' + h.slice(i)); return 'file://' + f; };
(async () => {
  const res = []; const ok = (c, m, i) => res.push((c ? 'PASS ' : 'FAIL ') + m + (c || i == null ? '' : ' — ' + i));
  // 1. determinism of the generator and of the whole run
  const a = F.rng(7), b = F.rng(7), c = F.rng(8); const sa = [a(), a(), a()], sb = [b(), b(), b()], sc = [c(), c(), c()];
  ok(sa.join() === sb.join() && sa.join() !== sc.join(), 'same seed gives the same numbers, another seed another numbers');
  const logs = [[], []]; for (const l of logs) await F.run({ seed: 11, steps: 40, log: x => l.push(x) });
  ok(logs[0].length > 20 && logs[0].join('\n') === logs[1].join('\n'), 'same seed = same run (action log identical)', logs[0].length + ' vs ' + logs[1].length);
  // 2. a clean build is green (the CI run), and it really moves through screens
  const lines = []; const clean = await F.run({ seed: SEED, steps: 150, log: x => lines.push(x) });
  ok(clean.ok, 'clean build, seed ' + SEED + ': no error, no stuck screen, no crash', clean.failures.join(' | '));
  ok(clean.screens.length >= 3, 'the run visits several screens', clean.screens.join());
  // 3. injected faults are caught and the seed is printed
  const cases = [
    ['uncaught error', bad('throw', 'setTimeout(function(){throw new Error("injected")},300)'), /uncaught error: injected/, {}],
    ['console error', bad('console', 'setTimeout(function(){console.error("injected console")},300)'), /console error: injected console/, {}],
    ['frozen screen', bad('freeze', 'document.addEventListener("DOMContentLoaded",function(){var d=document.createElement("div");d.style.cssText="position:fixed;inset:0;z-index:2147483647";document.body.appendChild(d);setInterval(function(){document.body.innerText;},50);})'), /did not change/, { stuck: 3, stuckTaps: 8, steps: 400 }],
    ['hebrew console error', bad('heb', 'setTimeout(function(){console.error("\u05e9\u05dc\u05d5\u05dd secret")},300)'), /console error: \?+ secret/, {}],
    ['touch on phone', bad('touch', 'document.addEventListener("touchstart",function(){throw new Error("touched")},true)'), /uncaught error: touched/, { variant: 'phone' }],
    ['page crash', L.URL, /crashed|page is gone/, { each: async (p, s) => { if (s === 5) { const cdp = await p.context().newCDPSession(p); cdp.send('Page.crash').catch(() => {}); } } }],
  ];
  const failOut = [];
  for (const [name, url, re, extra] of cases) {
    const out = []; const r = await F.run({ seed: 5, steps: 120, url, log: x => out.push(x), ...extra }); failOut.push(out.join('\n'), r.failures.join('\n'));
    const last = Math.max(...r.failures.map(f => +/^step (\d+)/.exec(f)[1]));
    ok(r.ok || r.steps === last, 'injected ' + name + ': replay --steps reaches the failing step', 'steps=' + r.steps + ' failing step=' + last);
    ok(!r.ok && r.failures.some(f => re.test(f)), 'injected ' + name + ' fails the run', r.ok ? 'run passed' : r.failures.join(' | '));
    ok(out.some(x => x.includes('seed=5')), 'injected ' + name + ': the failure line prints the seed to replay', out.filter(x => /FAIL/.test(x)).join(' | '));
  }
  // 4. no kid text in the output: the log, failures and screens hold only ascii (seed, step numbers, tags, ids)
  ok(!/[^\x00-\x7f]/.test(lines.join('\n') + clean.failures.join('') + clean.screens.join()), 'runner output has no Hebrew text (no kid name, no answers)');
  ok(!/[^\x00-\x7f]/.test(failOut.join('\n')), 'failure output of the injected faults has no Hebrew text either');
  ok(!/@|http/.test(lines.join('\n')), 'runner output has no address');
  L.finish('fuzz', res);
})().catch(e => { console.error(e); process.exit(1); });
