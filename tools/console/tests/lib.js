// Helpers for the owner console suites (#1379). The console lives in INFRA (tools/console/); #3730: it is its OWN worker (make_console_worker.py), built
// here into tests/.tmp/_worker.js (CONSOLE_WORKER_OUT; run.sh builds it first).
const path = require('path'), fs = require('fs'), { execFileSync } = require('child_process');
const G = require('../../../oren2/tests/lib');           // game-tree-ok: run.sh exits 0 before any suite when the game tree is absent. The game's test helpers: #284 guard (CI / cloud only), silent browsers, finish(), viewports
const CON = path.resolve(__dirname, '..');              // tools/console/
const TMP = path.join(__dirname, '.tmp');
const WORKER = path.join(TMP, '_worker.js');
const worker = async () => {
  if (!fs.existsSync(WORKER)) execFileSync('python3', [path.join(CON, 'make_console_worker.py')], { env: { ...process.env, CONSOLE_WORKER_OUT: WORKER }, stdio: 'ignore' });
  return import(require('url').pathToFileURL(WORKER).href); };
// playwright comes from the game's install (CI: its node_modules), the same copy tests/mute.js silences
const playwright = () => require(require.resolve('playwright', { paths: [G.ROOT, process.cwd(), __dirname] }));
// #5709 the owner's own Google session (#3732): writes its row into the fake database and gives the headers a browser on our own page sends. It never runs out (some tests move the clock).
const ownerSession = (sq, origin) => { const tok = '5e'.repeat(32);
  sq.exec('CREATE TABLE IF NOT EXISTS con_sessions(hash TEXT PRIMARY KEY,at INTEGER NOT NULL,exp INTEGER NOT NULL)');
  sq.prepare('INSERT OR REPLACE INTO con_sessions(hash,at,exp) VALUES(?,?,?)').run(require('crypto').createHash('sha256').update(tok).digest('hex'), Date.now(), 1e14);
  return { cookie: 'con_sess=' + tok, origin }; };
module.exports = { ...G, ownerSession, CON, TMP, WORKER, SHOTDIR: path.join(TMP, 'shots'), worker, playwright };
