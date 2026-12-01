// Helpers for the owner console suites (#1379). The console lives in INFRA (tools/console/); the game's worker builder (cf/tools/make_worker.py) builds it into the
// worker bundle. Here it is built WITH this folder into tests/.tmp/_worker.js (WORKER_OUT), never over the game's cf/dist (run.sh builds it first).
const path = require('path'), fs = require('fs'), { execFileSync } = require('child_process');
const G = require('../../../oren2/tests/lib');           // game-tree-ok: run.sh exits 0 before any suite when the game tree is absent. The game's test helpers: #284 guard (CI / cloud only), silent browsers, finish(), viewports
const CON = path.resolve(__dirname, '..');              // tools/console/
const TMP = path.join(__dirname, '.tmp');
const WORKER = path.join(TMP, '_worker.js');
const worker = async () => {
  if (!fs.existsSync(WORKER)) execFileSync('python3', [path.join(G.ROOT, 'cf', 'tools', 'make_worker.py')], { env: { ...process.env, CONSOLE_DIR: CON, WORKER_OUT: WORKER }, stdio: 'ignore' });
  return import(require('url').pathToFileURL(WORKER).href); };
// playwright comes from the game's install (CI: its node_modules), the same copy tests/mute.js silences
const playwright = () => require(require.resolve('playwright', { paths: [G.ROOT, process.cwd(), __dirname] }));
module.exports = { ...G, CON, TMP, WORKER, SHOTDIR: path.join(TMP, 'shots'), worker, playwright };
