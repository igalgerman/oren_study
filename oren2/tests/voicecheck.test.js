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
  if (initialState !== null) fs.writeFileSync(state, JSON.stringify(initialState));

  // Run the real CLI with a simulated clock and site. No live clips or keys are used.
  const preload = path.join(home, 'site.cjs');
  fs.writeFileSync(preload, `
const { appendFileSync, readFileSync, writeFileSync } = require('node:fs');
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
  appendFileSync(process.env.FIXTURE_REQUESTS, JSON.stringify({ route, method: opts.method, body }) + '\\n');
  const json = (obj, status = 200) => Response.json(obj, { status });
  if (route === '/api/tts/fix') {
    if (body && body.t === process.env.FIXTURE_STOP_TEXT) return json({ why: process.env.FIXTURE_LIMIT }, 429);
    if (body && body.t === process.env.FIXTURE_BROKEN_TEXT) return json({ ok: false, why: 'google 400' }, 502);
    const file = process.env.HOME + '/dictionary.json';
    let dict = JSON.parse(process.env.FIXTURE_DICT || '{}');
    try { dict = JSON.parse(readFileSync(file, 'utf8')); } catch {}
    if (!body) return json(dict);
    const changed = Object.keys(body.words).length > 0;
    writeFileSync(file, JSON.stringify({ ...dict, ...body.words }));
    writeFileSync(process.env.HOME + '/clip-' + encodeURIComponent(body.t), 'fixture-candidate');
    return json({ ok: true, candidate: 'fixture-candidate', changed });
  }
  if (route === '/api/tts/listen/data') return json(JSON.parse(process.env.FIXTURE_CHOICES));
  if (route === '/api/tts/respell') return json({ ok: true, res: JSON.parse(process.env.FIXTURE_RESPELL || 'null') });
  if (route === '/api/tts/candidate' && process.env.FIXTURE_LIVE) return new Response(null, { status: 404, headers: { 'x-voice-live': process.env.FIXTURE_LIVE } });
  if (route === '/api/tts/candidate') {
    const text = new URL(url).searchParams.get('t');
    let candidate;
    try { candidate = readFileSync(process.env.HOME + '/clip-' + encodeURIComponent(text), 'utf8'); } catch {}
    if (candidate) return new Response(null, process.env.FIXTURE_APPROVED
      ? { status: 404, headers: { 'x-voice-live': candidate } }
      : { headers: { 'x-voice-candidate': candidate } });
  }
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

const fixes = result => result.calls.filter(x => x.route === '/api/tts/fix' && x.body).map(x => x.body);

const cases = {
  choices() {
    const first = 'ספר על שלום', second = 'שָׁלוֹם בסוף', other = 'ספר על חתול', unrelated = 'יש 3 כלבים';
    const run = fixture([first, second, other, unrelated], { [unrelated]: 1 }, null);
    const choices = {
      choose: [{ id: 'ספר#1', w: 'ספר', s: first, global: false }],
      votes: { שלום: 'שאלום', 'ספר#1': { v: 'סאפר', at: 1 } },
      marks: [{ t: other, ok: false, w: ['חתול'], note: 'fixture-private-note' }],
    };
    const result = run('2026-12-01', { choices });
    const batch = fixes(result);
    assert.deepEqual(batch.map(x => x.t), [first, second]);
    assert.deepEqual(batch[0].words, { שלום: 'שאלום' });
    assert.deepEqual(batch[0].only, { ספר: 'סאפר' });
    assert.deepEqual(batch[1].only, {});
    assert.match(result.output, /0 words applied.*2 clips made again.*2 clips still waiting for approval.*1 marked word/);
    const page = result.calls.find(x => x.route === '/api/tts/listen/q').body;
    assert.ok(page.choose.some(x => x.w === 'חתול' && x.vars.length > 1));
    assert.ok(!JSON.stringify(result.state).includes('fixture-private-note'));
    assert.ok(!result.log.includes('fixture-private-note'));
    const next = run('2026-12-02', { choices, env: { FIXTURE_APPROVED: '1' } });
    assert.deepEqual(fixes(next), []);
    assert.match(next.output, /2 words applied.*0 clips made again.*0 clips still waiting for approval/);
    const changed = { ...choices, votes: { ...choices.votes, 'ספר#1': { v: 'סעפר', at: 2 } } };
    const scoped = run('2026-12-03', { choices: changed, args: ['--pages'] });
    assert.deepEqual(fixes(scoped).map(x => [x.t, x.words, x.only]), [[first, {}, { ספר: 'סעפר' }]]);
  },

  quotaResume() {
    const said = ['שלום חתול', 'שלום כלב', 'שלום ציפור'];
    const choices = { votes: { שלום: 'שאלום' } };
    for (const limit of ['monthly cap', 'daily budget']) {
      const run = fixture(said);
      const first = run('2026-12-01', { choices, args: ['--pages'], env: { FIXTURE_STOP_TEXT: said[1], FIXTURE_LIMIT: limit } });
      assert.deepEqual(fixes(first).map(x => x.t), said.slice(0, 2));
      assert.match(first.output, /0 words applied.*1 clips made again/);
      const next = run('2026-12-02', { choices, args: ['--pages'] });
      assert.deepEqual(fixes(next).map(x => x.t), said.slice(1));
      assert.deepEqual(fixes(run('2026-12-03', { choices, args: ['--pages'] })), []);
    }
  },

  brokenClip() {
    const said = ['שלום אחד', 'שלום שתיים'];
    const choices = { votes: { שלום: 'שאלום' } };
    const run = fixture(said);
    const env = { FIXTURE_BROKEN_TEXT: said[0] };
    const first = run('2026-12-01', { choices, args: ['--pages'], env });
    assert.ok(fixes(first).some(x => x.t === said[1]), 'the clip after the broken one is made');
    assert.match(first.output, /0 words applied.*1 clips made again.*1 choices still to record/);
    const next = run('2026-12-02', { choices, args: ['--pages'], env });
    assert.ok(fixes(next).some(x => x.t === said[0]), 'the broken clip is tried again');
    // The storage limit still stops the run.
    const full = fixture(said)('2026-12-01', { choices, args: ['--pages'],
      env: { FIXTURE_STOP_TEXT: said[0], FIXTURE_LIMIT: 'voice store full' } });
    assert.deepEqual(fixes(full).map(x => x.t), [said[0]]);
  },

  noneRight() {
    const t = 'ספר על שלום';
    const tried = ['שלום', 'שאלום', 'שָׁלוֹם'];
    const choices = {
      choose: [{ id: 'שלום', w: 'שלום', s: t, want: 'שָׁלוֹם', vars: tried, global: true }],
      votes: { שלום: { v: '', half: ['שאלום'], note: 'שלב ראשון נשמע טוב, צריך שלוום', at: 1 } },
    };
    const result = fixture([t])('2026-12-01', { choices, args: ['--pages'],
      env: { FIXTURE_RESPELL: JSON.stringify(['שָׁלוֹם', 'שלום', 'שא-לום']) } });
    const asked = result.calls.find(x => x.route === '/api/tts/respell').body;
    assert.deepEqual([asked.w, asked.tried, asked.note], ['שלום', tried, choices.votes.שלום.note]);
    const followUp = result.calls.find(x => x.route === '/api/tts/listen/q').body.choose.find(c => c.id === 'שלום#100');
    // His own spelling first, then the half-right one, then new ones; never a rejected one.
    assert.deepEqual(followUp.vars.slice(0, 3), ['שלוום', 'שאלום', 'שא-לום']);
    assert.ok(!followUp.vars.includes('שלום') && !followUp.vars.includes('שָׁלוֹם'));
    assert.ok(!followUp.vars.includes('שלב'), 'an ordinary word of the note is not a spelling');
  },

  // #6715 a word of the parent's note is a spelling only when it is offered as one
  noteSpelling() {
    const t = 'ספר על שלום';
    const followUp = note => {
      const choices = {
        choose: [{ id: 'שלום', w: 'שלום', s: t, want: 'שָׁלוֹם', vars: ['שלום'], global: true }],
        votes: { שלום: { v: '', note, at: 1 } },
      };
      const result = fixture([t])('2026-12-01', { choices, args: ['--pages'] });
      assert.equal(result.calls.find(x => x.route === '/api/tts/respell').body.note, note);
      const next = result.calls.find(x => x.route === '/api/tts/listen/q').body.choose.find(c => c.id === 'שלום#100');
      return next ? next.vars : [];
    };
    // 'שלם' differs from 'שלום' only in a vowel letter, but here it is just a word of the explanation.
    for (const note of ['זה לא נשמע שלם, צריך לבדוק', 'לא צריך, שלם']) assert.ok(!followUp(note).includes('שלם'), note);
    for (const note of ['צריך שלוום', 'צריך להיות שלוום', 'לכתוב שלוום', 'תכתוב: שלוום', 'צריך לכתוב שלוום',
      'שלוום', ' שלוום. ', 'שלוום,', '(שלוום)', '[שלוום]', 'אולי "שלוום" יותר טוב', 'כמו ״שלוום״', "כמו 'שלוום'"]) assert.equal(followUp(note)[0], 'שלוום', note);
  },

  // #6715 a clip that fails for its own reason is tried once a run, also when the sweep applies the choices again
  brokenOncePerRun() {
    const said = Array.from({ length: 21 }, (_, i) => 'שלום ' + (i + 1));
    const choices = { votes: { שלום: 'שאלום' } };
    const run = fixture(said);
    const env = { FIXTURE_BROKEN_TEXT: said[0] };
    const first = run('2026-12-01', { choices, env });
    assert.ok(first.calls.filter(x => x.route === '/api/tts/listen/data').length >= 2, 'the sweep applied the choices again');
    const tries = result => fixes(result).filter(x => x.t === said[0]).length;
    assert.equal(tries(first), 4, 'one recording call with its retries');
    assert.equal(new Set(fixes(first).map(x => x.t)).size, said.length);
    assert.equal(tries(run('2026-12-02', { choices, env })), 4, 'the next run tries it again');
  },

  // #6715 the plain spelling of a clip that never had another one needs no new recording
  plainChoice() {
    const said = ['שלום אחד', 'ספר על חתול'];
    const choices = { choose: [{ id: 'ספר#1', w: 'ספר', s: said[1], global: false }],
      votes: { שלום: 'שלום', 'ספר#1': { v: 'ספר', at: 1 } } };
    const run = fixture(said);
    for (const day of ['2026-12-01', '2026-12-02']) {
      const result = run(day, { choices, args: ['--pages'] });
      assert.deepEqual(fixes(result), []);
      assert.match(result.output, /2 words applied.*0 clips made again.*0 choices still to record.*0 clips without/);
    }
  },

  plainWithIdentityDictionary() {
    const run = fixture(['שלום אחד', 'שלום שני']);
    const first = { votes: { שלום: 'שלום' } };
    // Seed an existing dictionary entry without staging a clip.
    const result = run('2026-12-01', {
      choices: first, args: ['--pages'], env: { FIXTURE_DICT: JSON.stringify(first.votes) },
    });
    assert.deepEqual(fixes(result), []);
    assert.match(result.output, /1 words applied/);
  },

  plainAfterDifferentWordChanged() {
    const run = fixture(['שלום על חתול']);
    run('2026-12-01', { choices: { votes: { חתול: 'חאתול' } }, args: ['--pages'] });
    const result = run('2026-12-02', {
      choices: { votes: { חתול: 'חאתול', שלום: 'שלום' } },
      args: ['--pages'], env: { FIXTURE_APPROVED: '1' },
    });
    assert.deepEqual(fixes(result), []);
    assert.match(result.output, /2 words applied/);
  },

  cachedPlainChanged() {
    const run = fixture(['שלום אחד']);
    const choices = { votes: { שלום: 'שלום' } };
    const initial = run('2026-12-01', { choices, args: ['--pages'] });
    assert.match(initial.output, /1 words applied/);
    const changed = run('2026-12-02', {
      choices, args: ['--pages'], env: { FIXTURE_LIVE: '11111111-2222-4333-8444-555555555555' },
    });
    assert.ok(changed.calls.some(x => x.route === '/api/tts/candidate' && x.method === 'HEAD'));
    assert.match(changed.output, /0 words applied/);
  },

  cachedPlainReplacedThenLevelled() {
    const run = fixture(['שלום אחד']);
    const choices = { votes: { שלום: 'שלום' } };
    const initial = run('2026-12-01', { choices, args: ['--pages'] });
    assert.match(initial.output, /1 words applied/);
    const levelled = 'lv-22222222-3333-4444-8555-666666666666';
    const replacement = '11111111-2222-4333-8444-555555555555';
    for (const [day, clip] of [['2026-12-02', levelled + '~' + replacement], ['2026-12-03', levelled]]) {
      const changed = run(day, { choices, args: ['--pages'], env: { FIXTURE_LIVE: clip } });
      assert.match(changed.output, /0 words applied/);
    }
  },

  plainAfterLevelling() {
    const run = fixture(['שלום על חתול']);
    run('2026-12-01', { choices: { votes: { שלום: 'שלום' } }, args: ['--pages'] });
    const choices = { votes: { שלום: 'שלום', חתול: 'חתול' } };
    // Levelling renames the live clip, and may do so again after the choice is cached.
    for (const [day, clip] of [['2026-12-02', 'lv-1~'], ['2026-12-03', 'lv-2~']]) {
      const result = run(day, { choices, args: ['--pages'], env: { FIXTURE_LIVE: clip } });
      assert.deepEqual(fixes(result), []);
      assert.match(result.output, /2 words applied/);
    }
  },

  // #6715 the plain spelling after another one (a guard: passes without the fix too)
  plainAfterOther() {
    const said = ['שלום אחד', 'ספר על חתול'];
    const choose = [{ id: 'ספר#1', w: 'ספר', s: said[1], global: false }];
    const pick = (word, one) => ({ choose, votes: { שלום: word, 'ספר#1': { v: one, at: 1 } } });
    const run = fixture(said);
    run('2026-12-01', { choices: pick('שאלום', 'סאפר'), args: ['--pages'] });
    const back = run('2026-12-02', { choices: pick('שלום', 'ספר'), args: ['--pages'] });
    assert.deepEqual(fixes(back).map(x => x.t).sort(), [...said].sort());
    // The cache was lost: the site's clip still carries the id of an earlier choice.
    const lost = fixture(said)('2026-12-01', { choices: pick('שלום', 'ספר'), args: ['--pages'],
      env: { FIXTURE_LIVE: 'a'.repeat(64) + '.lv-1' } });
    assert.deepEqual(fixes(lost).map(x => x.t).sort(), [...said].sort());

    // A parent flag changes the review status, but the live clip is still the local repair.
    const t = said[0], key = narrator + '|0.90|' + t;
    const localChoice = [{ id: 'שלום', w: 'שלום', s: t, global: true }];
    const env = { FIXTURE_LIVE: '11111111-2222-4333-8444-555555555555' };
    const routes = {
      'none is right': { choose: localChoice, votes: { שלום: { v: '' } } },
      'note-only mark': { marks: [{ t, ok: false, note: 'fixture note' }] },
    };
    for (const [route, choices] of Object.entries(routes)) {
      const repaired = fixture([t], {}, {
        items: { [key]: { t, v: narrator, r: 0.9, st: 'fix' } },
        local: { [key]: { t, st: 'fix' } },
      });
      const flagged = repaired('2026-12-01', { choices, env, args: ['--pages'] });
      assert.equal(flagged.state.items[key].st, 'bad', route);
      assert.equal(flagged.state.local[key].st, 'fix', route);
      const restored = repaired('2026-12-02', {
        choices: { choose: localChoice, votes: { שלום: 'שלום' } }, env, args: ['--pages'],
      });
      assert.deepEqual(fixes(restored).map(x => [x.t, x.words]), [[t, { שלום: 'שלום' }]], route);
    }
  },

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
