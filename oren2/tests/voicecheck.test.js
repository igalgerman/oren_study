const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
require('./lib');   // every suite loads the shared loader (#791, #284)

const checker = path.join(__dirname, '../cf/tools/voicecheck.js');
const narrator = 'he-IL-Chirp3-HD-Kore';
const friend = 'he-IL-Chirp3-HD-Aoede';
const english = { t: 'a blue cat', v: 'en-US-Chirp3-HD-Despina', r: 0.85 };

function fixture(said, pregenDone = {}, initialState = {}) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'voicecheck-'));
  const pregen = path.join(home, '.cache/oren-pregen');
  const cache = path.join(home, '.cache/oren-voicecheck');
  fs.mkdirSync(pregen, { recursive: true });
  fs.mkdirSync(cache, { recursive: true });
  fs.writeFileSync(path.join(pregen, 'said.json'), JSON.stringify(said));
  fs.writeFileSync(path.join(pregen, 'said.kind'), 'real');
  fs.writeFileSync(path.join(pregen, 'state.json'), JSON.stringify({ done: pregenDone }));
  const state = path.join(cache, 'state.json');
  fs.writeFileSync(state, JSON.stringify(initialState));

  // Run the real CLI with a simulated clock and site. No live clips or keys are used.
  const preload = path.join(home, 'site.cjs');
  fs.writeFileSync(preload, `
const { appendFileSync } = require('node:fs');
let now = Date.parse(process.env.FIXTURE_DAY + 'T20:00:00Z');
const RealDate = Date;
global.Date = class extends RealDate {
  constructor(...args) { super(...(args.length ? args : [now])); }
  static now() { now += 10; return now; }
};
global.setTimeout = (cb, ms) => { now += ms; cb(); };
let staged = false;
global.fetch = async (url, opts) => {
  const route = new URL(url).pathname;
  const body = opts.body && JSON.parse(opts.body);
  appendFileSync(process.env.FIXTURE_REQUESTS, JSON.stringify({ route, body }) + '\\n');
  const json = (obj, status = 200) => Response.json(obj, { status });
  if (route === '/api/tts/fix') return json(body ? { ok: true, changed: Object.keys(body.words).length > 0 } : {});
  if (route === '/api/tts/listen/data') return json(JSON.parse(process.env.FIXTURE_CHOICES));
  if (route === '/api/tts/candidate' && process.env.FIXTURE_WAITING && new URL(url).searchParams.get('t') === 'a blue cat' && !staged) return json({}, 404);
  if (route === '/api/tts/candidate') return new URL(url).searchParams.get('v').startsWith('en-')
    ? new Response(null, { headers: { 'x-voice-candidate': 'english-candidate' } })
    : json({}, 404);
  if (route === '/api/tts/verify' && process.env.FIXTURE_WAITING && body.t === 'a blue cat' && !body.candidate) {
    staged = true; return json({why:'audio 409'}, 409);
  }
  if (route === '/api/tts/verify') return json({ res: { heard: body.t } });
  if (route === '/api/tts/nikud') return process.env.FIXTURE_NIKUD_BUSY
    ? json({ status: 503 }, 503)
    : json({}, 400);
  return json({ ok: true });
};
`);

  return (day, { choices = {}, args = [], env = {} } = {}) => {
    const requests = path.join(home, 'requests-' + day + '.jsonl');
    const summary = path.join(home, 'summary-' + day + '.md');
    const run = spawnSync(process.execPath, ['--require', preload, checker, ...args], {
      encoding: 'utf8', timeout: 5000,
      env: {
        ...process.env, HOME: home, USERPROFILE: home, NODE_OPTIONS: '', HTTPS_PROXY: '',
        GITHUB_STEP_SUMMARY: summary, CLOUDFLARE_API_TOKEN: '', SITE: 'https://voicecheck.test',
        FIXTURE_DAY: day, FIXTURE_REQUESTS: requests, FIXTURE_CHOICES: JSON.stringify(choices),
        PER_MIN: '60000', WRITES: '250', MAX_MIN: '', DAILY: '20', RESERVE: '5', ...env,
      },
    });
    assert.equal(run.status, 0, run.stderr || run.stdout || String(run.error));
    return {
      log: fs.readFileSync(path.join(cache, 'log.txt'), 'utf8'),
      output: fs.existsSync(summary) ? fs.readFileSync(summary, 'utf8') : '', state: JSON.parse(fs.readFileSync(state, 'utf8')),
      calls: fs.readFileSync(requests, 'utf8').trim().split('\n').map(line => JSON.parse(line)),
    };
  };
}

const cases = {
  checkerInputs() {
    const home = fs.mkdtempSync(path.join(os.tmpdir(), 'voicecheck-inputs-'));
    const homedir = os.homedir;
    const read = fs.readFileSync;
    try {
      os.homedir = () => home;
      const signature = require(checker).checker;
      const original = signature();
      for (const input of ['nikud.js', '../../voice-words.json']) {
        const changed = path.resolve(path.dirname(checker), input);
        fs.readFileSync = (file, ...args) => {
          const content = read(file, ...args);
          return file === changed ? content + '\n' : content;
        };
        assert.notEqual(signature(), original, input + ' must invalidate the cached measurement');
      }
    } finally {
      os.homedir = homedir;
      fs.readFileSync = read;
    }
  },

  budget() {
    const said = Array.from({ length: 7 }, (_, i) => 'שלום ' + (i + 1));
    const run = fixture(said);
    const choices = { votes: { שלום: 'שאלום' } };
    const fixes = [];
    for (let day = 1; day <= 4; day++) {
      const result = run('2026-12-0' + day, { choices, args: ['--pages'], env: { WRITES: '3' } });
      const batch = result.calls.filter(x => x.route === '/api/tts/fix' && x.body).map(x => x.body);
      assert.ok(batch.length + batch.filter(x => Object.keys(x.words).length).length <= 3);
      fixes.push(...batch);
    }
    assert.deepEqual(fixes.map(x => x.t).sort(), said);
    assert.equal(fixes.filter(x => Object.keys(x.words).length).length, 1);
  },
  voice() {
    const clips = [{ t: 'שלום חבר', v: friend, r: 1.05 }, { t: 'שלום חבר', v: narrator, r: 0.9 }];
    const run = fixture([...clips, english], { [english.v + '|0.85|' + english.t]: 1 });
    const result = run('2026-12-01', { choices: { votes: { שלום: 'שאלום' } } });
    const fixes = result.calls.filter(x => x.route === '/api/tts/fix' && x.body);
    assert.deepEqual(fixes.map(({ body: { t, v, r } }) => ({ t, v, r })), clips);
    // Compare the write count with the same sweep without the English clip.
    const withoutEnglish = fixture(clips)('2026-12-01', { choices: { votes: { שלום: 'שאלום' } } });
    assert.equal(result.state.writes, withoutEnglish.state.writes);
    assert.ok(result.calls.some(x => x.route === '/api/tts/verify' && x.body.v === english.v && x.body.candidate === 'english-candidate'));
    assert.ok(result.calls.some(x => x.route === '/api/tts/publish' && x.body.candidate === 'english-candidate' && x.body.verdict === 'pass'));
  },
  waiting() {
    const result = fixture([english])('2026-12-01', { env: { FIXTURE_WAITING: '1' } });
    const checked = result.calls.filter(x => x.route === '/api/tts/verify').map(x => [x.body.t, x.body.candidate]);
    assert.deepEqual(checked, [['a blue cat', undefined], ['a blue cat', 'english-candidate']]);
    assert.ok(result.calls.some(x => x.route === '/api/tts/publish' && x.body.t === 'a blue cat'));
  },
  nikud() {
    const run = fixture(['שלום חבר']);
    const first = run('2026-12-01');
    assert.match(first.output, /0 checked · 1 to check/);
    assert.ok(!first.calls.some(x => x.route === '/api/tts/verify'));
    const next = run('2026-12-02');
    assert.match(next.output, /0 checked · 1 to check/);
    assert.ok(next.calls.some(x => x.route === '/api/tts/nikud'));
    const t = 'שלום חבר';
    const old = fixture([t], {}, {
      items: {
        [narrator + '|0.90|' + t]: { t, v: narrator, r: 0.9, st: 'ok', note: 'לא נבדק מול ניקוד' },
      },
    })('2026-12-01');
    assert.match(old.output, /0 checked · 1 to check/);
    assert.ok(old.calls.some(x => x.route === '/api/tts/nikud'));
    assert.deepEqual(old.calls.filter(x => x.route === '/api/tts/review').at(-1).body.filter(row => row.t), []);
  },
  stop() {
    const full = fixture([])('2026-12-01');
    assert.match(full.output, /sweep complete/);
    assert.doesNotMatch(full.output, /reserve kept/);
    const time = fixture([english])('2026-12-01', { env: { MAX_MIN: '0.00001' } });
    assert.match(time.output, /time box of .* min used up/);
    assert.doesNotMatch(time.output, /reserve kept/);
    const reserve = fixture([english])('2026-12-01', { env: { DAILY: '5' } });
    assert.match(reserve.output, /reserve kept: 5 calls per model/);
    assert.doesNotMatch(reserve.output, /sweep complete/);
  },
  retryDeadline() {
    const result = fixture(['שלום חבר'])('2026-12-01', {
      env: { MAX_MIN: '1', FIXTURE_NIKUD_BUSY: '1' },
    });
    assert.match(result.output, /sweep stopped: time box of 1 min used up/);
    assert.match(result.log, /^20:01:00 sweep stopped:/m);
    const attempts = result.calls.filter(x => x.route === '/api/tts/nikud');
    assert.equal(attempts.length, 3);
    assert.match(result.output, /0 checked · 1 to check/);
  },
};

let failed = 0;
const selected = process.argv[2] ? [process.argv[2]] : Object.keys(cases);
for (const name of selected) {
  try {
    cases[name]();
    console.log('PASS ' + name);
  } catch (error) {
    failed++;
    console.error('FAIL ' + name, error);
  }
}
console.log(`RESULT voicecheck ${selected.length - failed} ${failed}`);
process.exitCode = failed ? 1 : 0;
