// #1942 polish: the "shown" confirmation matches the button (we, "or"); the HUD aria-labels are plain Hebrew (no nikud); the walk test pins its reference activity.
const fs = require('fs'), path = require('path'), L = require('./lib');
const lines = [], ok = (n, c) => lines.push((c ? 'PASS ' : 'FAIL ') + n);
const rd = f => fs.readFileSync(path.join(L.ROOT, f), 'utf8');
const nik = /[֑-ׇ]/;
const build = rd('build.js');
ok('SHOWSAID says "we sent to Dad or Mom" like the button', build.includes("SHOWSAID='שָׁלַחְנוּ לְאַבָּא אוֹ לְאִמָּא!'"));
const hud = rd('core.html').match(/<div class="hud-side">.*<\/div>/g).join('');
const labels = [...hud.matchAll(/aria-label="([^"]*)"/g)].map(m => m[1]);
ok('HUD has aria-labels', labels.length >= 3);
ok('HUD aria-labels have no nikud: ' + labels.filter(l => nik.test(l)).join(','), labels.every(l => !nik.test(l)));
ok('walk test does not take the first key of ACT as reference', !/Object\.keys\(window\.TAL\.ACT\)\[0\]/.test(fs.readFileSync(path.join(__dirname, 'walk.test.js'), 'utf8')));
console.log(lines.join('\n')); process.exit(lines.some(l => l.startsWith('FAIL')) ? 1 : 0);
