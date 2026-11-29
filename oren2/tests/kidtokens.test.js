// #791: the shared loader (tests/lib.js) fills the {{KID_NAME*}} tokens with the dummy name in every text read under oren2/; this fails if a suite can load raw tokens.
const fs = require('fs'), path = require('path'), cp = require('child_process'), L = require('./lib');
const lines = [], ok = (n, c) => lines.push((c ? 'PASS ' : 'FAIL ') + n);
(async () => {
  const dummy = Object.values(require('../cf/tools/kidname.js').dummy());
  const files = fs.readdirSync(L.ROOT).filter(f => /\.(js|css|html)$/.test(f));
  const withTokens = files.filter(f => cp.spawnSync('grep', ['-qF', '{{KID_NAME', path.join(L.ROOT, f)]).status === 0);   // raw read, outside the patched fs
  ok('some part sources hold tokens (the test is not vacuous)', withTokens.length > 0);
  const bad = [];
  for (const f of withTokens) {
    const p = path.join(L.ROOT, f);
    const reads = [fs.readFileSync(p, 'utf8'), fs.readFileSync(p).toString('utf8'), await fs.promises.readFile(p, 'utf8'), await new Promise(r => fs.readFile(p, 'utf8', (e, t) => r(t)))];
    if (reads.some(t => t.includes('{{KID_NAME')) || !dummy.some(d => reads[0].includes(d))) bad.push(f);
  }
  ok('every text read of a part source has the dummy name, no raw token: ' + (bad.join(', ') || 'all ' + withTokens.length), !bad.length);
  // every suite goes through the shared loader (directly or via walk.js), so none reads raw files around it
  const nolib = fs.readdirSync(__dirname).filter(f => /\.test\.js$/.test(f) && f !== 'kidtokens.test.js')
    .filter(f => !/require\(['"]\.\/(lib|walk)(\.js)?['"]\)/.test(fs.readFileSync(path.join(__dirname, f), 'utf8')));
  ok('every suite loads tests/lib.js: ' + (nolib.join(', ') || 'all'), !nolib.length);
  L.finish('kidtokens', lines);
})();
