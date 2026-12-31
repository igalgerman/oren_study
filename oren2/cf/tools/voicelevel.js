#!/usr/bin/env node
/* #5764 The recorded voice clips of the sentence list get one loudness and no silence at the start and end. No Google call: the stored audio is
   downloaded, processed with ffmpeg (in Actions, deploy.yml job voice-level) and sent back as a new release (POST /api/tts/level), only if it passes
   check(). A clip that does not pass, or waits for voice approval, stays as it is. A levelled clip is not touched again, so a later run goes on where
   one stopped (daily limit, full voice store, time). Audio and sentences are never written to a file or a log; the output is counts only.
   Usage: VOICE_KEY=... node oren2/cf/tools/voicelevel.js        (SITE=... for another site; needs ffmpeg) */
const fs = require('fs'), { createHash } = require('crypto'), { spawnSync } = require('child_process');
/* loudness of the speech (RMS in dBFS). Near the median of the recorded clips: a run whose first passing clips are MEDIAN_OFF dB away publishes nothing */
const TARGET = -20;
const TOLERANCE = 1.5, PEAK = -1, EDGE = 0.1, SR = 24000, MEDIAN_OFF = 3, MEDIAN_OF = 40, MEDIAN_MIN = 20, MAX_MIN = 40;
const FRAME = SR / 200; /* 5 ms */
const amp = db => 10 ** (db / 20), dB = a => 20 * Math.log10(a || 1e-9);

function ffmpeg(args, input) {
  const r = spawnSync('ffmpeg', ['-v', 'error', ...args], { input, maxBuffer: 1 << 26, timeout: 60000 });
  if (r.error && r.error.code === 'ENOENT') throw new Error('ffmpeg is not installed');
  return r.status === 0 ? r.stdout : null;
}
const RAW = ['-f', 'f32le', '-ac', '1', '-ar', String(SR)];
function decode(bin) { const b = ffmpeg(['-i', 'pipe:0', ...RAW, 'pipe:1'], bin); return b && new Float32Array(b.buffer.slice(b.byteOffset, b.byteOffset + (b.length & ~3))); }
const encode = x => ffmpeg([...RAW, '-i', 'pipe:0', '-c:a', 'libmp3lame', '-b:a', '64k', '-f', 'mp3', 'pipe:1'], Buffer.from(x.buffer, x.byteOffset, x.byteLength));

const frames = (x, n) => { const F = []; for (let i = 0; i < x.length; i += n) { let s = 0; const e = Math.min(x.length, i + n); for (let k = i; k < e; k++) s += x[k] * x[k]; F.push(Math.sqrt(s / (e - i))); } return F; };
const most = (x, f) => x.reduce((m, v) => Math.max(m, f(v)), 0);
/* where the sound is: 5 ms frames above 45 dB under the loudest one (and above -60 dBFS), so a soft first or last consonant counts */
function sound(x) {
  const F = frames(x, FRAME), floor = Math.max(amp(-60), most(F, v => v) * amp(-45));
  const a = F.findIndex(v => v > floor); if (a < 0) return null;
  let b = F.length - 1; while (F[b] <= floor) b--;
  return { a: a * FRAME, b: Math.min(x.length, (b + 1) * FRAME) };
}
/* loudness of the speech only: 20 ms blocks within 30 dB of the loudest, so pauses and edges do not count and one short word is enough */
function speechDb(x) {
  const F = frames(x, FRAME * 4), floor = most(F, v => v) * amp(-30), on = F.filter(v => v > floor);
  return dB(Math.sqrt(on.reduce((s, v) => s + v * v, 0) / (on.length || 1)));
}
/* gain g, then the peaks are turned down smoothly (5 ms each way) to stay under ceil */
function louder(x, g, ceil) {
  const n = x.length, W = FRAME, need = new Float64Array(n), low = new Float64Array(n), y = new Float32Array(n), q = [];
  for (let i = 0; i < n; i++) need[i] = Math.min(1, ceil / (Math.abs(x[i] * g) || 1e-12));
  for (let i = 0, k = 0, h = 0; i < n; i++) {   // the lowest gain within W samples
    for (; k < Math.min(n, i + W + 1); k++) { while (q.length > h && need[q[q.length - 1]] >= need[k]) q.pop(); q.push(k); }
    while (q[h] < i - W) h++;
    low[i] = need[q[h]];
  }
  for (let i = 0, k = 0, j = 0, s = 0; i < n; i++) {   // and its average: never above what a sample needs
    for (; k < Math.min(n, i + W + 1); k++) s += low[k];
    for (; j < i - W; j++) s -= low[j];
    y[i] = x[i] * g * Math.min(need[i], s / (k - j));
  }
  return y;
}
function measure(bin) {
  const x = decode(bin), s = x && sound(x);
  return s ? { edge: s.a / SR >= EDGE || (x.length - s.b) / SR >= EDGE, outside: Math.abs(speechDb(x) - TARGET) > TOLERANCE,
    peak: dB(most(x, Math.abs)) > PEAK, span: s.b - s.a } : null;
}
/* what a levelled clip must be: '' or why not */
function check(out, span) {
  const m = measure(out);
  if (!m) return 'no sound';
  return m.edge ? 'edges' : m.outside ? 'loudness' : m.peak ? 'peak' : m.span < span - 0.03 * SR ? 'cut off' : '';
}
/* one clip: {out: the levelled MP3} or {out: null, why} */
function processClip(bin) {
  const x = decode(bin), s = x && sound(x);
  if (!s) return { out: null, why: 'no sound' };
  const t = x.slice(Math.max(0, s.a - SR / 100), Math.min(x.length, s.b + SR * 3 / 100));
  const fade = Math.min(SR * 3 / 1000, t.length >> 1);
  for (let i = 0; i < fade; i++) { t[i] *= i / fade; t[t.length - 1 - i] *= i / fade; }
  let why = '';
  for (const ceil of [-2, -3, -4.5]) {   // MP3 coding can raise a peak a little: then a lower ceiling
    let g = amp(TARGET - speechDb(t)), y;
    for (let i = 0; i < 4; i++) { y = louder(t, g, amp(ceil)); g *= amp(TARGET - speechDb(y)); }
    const out = encode(y);
    why = out ? check(out, s.b - s.a) : 'not encoded';
    if (!why) return { out };
    if (why !== 'peak') break;
  }
  return { out: null, why };
}

async function run({ site = process.env.SITE || 'https://oren-game.pages.dev', key = process.env.VOICE_KEY || '', fetch: get = fetch, log = console.log } = {}) {
  site = site.replace(/\/$/, '');
  const n = { processed: 0, done: 0, left: 0, waiting: 0, missing: 0, failed: 0, outside: 0, edges: 0, unread: 0 };
  let fill = null, total = null;
  const end = (code, stopped) => {
    n.left = total === null ? null : total - n.done - n.processed;
    const line = total === null ? `voice level: ${stopped}` : `voice level: processed ${n.processed}, done before ${n.done}, left ${n.left} (awaiting approval ${n.waiting}, no recording ${n.missing}, failed the checks ${n.failed}), ` +
      `outside the loudness band ${n.outside}, edges of 0.1 s or more ${n.edges}, voice store ${fill}%` +
      (n.unread ? `, published but not read back ${n.unread}` : '') + (stopped ? `; stopped: ${stopped}` : '');
    log(line);
    return { ...n, code, line };
  };
  /* a failed call is tried 3 times; its address holds a sentence, so it is never part of an error */
  const call = async (p, init = {}) => {
    for (let i = 0; ; i++) {
      try {
        const r = await get(site + p, { ...init, headers: { 'x-voice-key': key, ...init.headers }, signal: AbortSignal.timeout(30000) });
        if (r.status < 500 || i >= 2) return r;
      } catch (e) { if (i >= 2) return new Response(null, { status: 599 }); }
      await new Promise(f => setTimeout(f, 2000));
    }
  };
  const state = async () => { const r = await call('/api/tts/level'); return r.status === 200 ? r.json() : { status: r.status }; };
  const S = await state();
  if (!S.ok) return end(1, S.status === 401 ? 'the site refused the voice key (VOICE_KEY, made by cf/tools/voicekey.js)' : 'the site did not answer (' + S.status + ')');
  const L = await call('/api/tts/list');
  if (L.status !== 200) return end(1, 'no sentence list (' + L.status + ')');
  const ids = s => new Set(s ? s.split(',') : []), done = ids(S.done), waiting = ids(S.waiting);
  fill = S.fill;
  const todo = [], urls = (await L.json()).urls;
  total = urls.length;
  for (const url of urls) {
    const q = new URL(url, site).searchParams, t = q.get('t'), v = q.get('v'), r = q.get('r');
    const id = createHash('sha256').update(v + '|' + (+r).toFixed(2) + '|' + t).digest('hex').slice(0, 16);
    if (waiting.has(id)) n.waiting++; else if (done.has(id)) n.done++; else todo.push({ url, q: new URLSearchParams({ t, v, r }) });
  }
  const download = async it => { const r = await call(it.url, { headers: { 'x-cache-only': '1' } });
    return { status: r.status, bin: r.status === 200 ? Buffer.from(await r.arrayBuffer()) : null }; };
  // A large sample triggers the guard. Use only passing clips to calculate its median.
  const first = new Map(), levels = [];
  let sampled = 0;
  for (const it of todo) {
    if (levels.length >= MEDIAN_OF) break;
    const d = await download(it); first.set(it, d);
    if (!d.bin) continue;
    sampled++;
    if (!(d.made = processClip(d.bin)).out) continue;
    levels.push(speechDb(decode(d.bin)));
  }
  if (sampled >= MEDIAN_MIN && levels.length) {
    const median = levels.sort((a, b) => a - b)[levels.length >> 1];
    log(`voice level: the median of the first ${levels.length} clips is ${median.toFixed(1)} dB (target ${TARGET})`);
    if (Math.abs(median - TARGET) > MEDIAN_OFF) return end(1, `nothing published, the median of the clips is ${median.toFixed(1)} dB: set TARGET near it`);
  }
  const until = Date.now() + MAX_MIN * 60000;
  let errors = 0, stopped = '', code = 0;
  for (const it of todo) {
    if (Date.now() > until) { stopped = 'time limit, the rest on the next run'; break; }
    if (errors >= 5) { stopped = 'the site failed 5 times'; code = 1; break; }
    const d = first.get(it) || await download(it); first.delete(it);
    if (d.status === 404) { n.missing++; continue; }
    if (!d.bin) { errors++; continue; }
    const r = d.made || processClip(d.bin);
    if (!r.out) { n.failed++; continue; }
    const src = createHash('sha256').update(d.bin).digest('hex');
    const up = await call('/api/tts/level?' + it.q + '&src=' + src, { method: 'POST', headers: { 'content-type': 'audio/mpeg' }, body: r.out });
    if (up.status === 200) {   // the counts of the line are measured on what the site now plays
      n.processed++; errors = 0;
      const back = await download(it), m = back.bin && measure(back.bin);
      if (!m) n.unread++; else { n.outside += m.outside; n.edges += m.edge; }
      continue;
    }
    if (up.status === 429) { const why = (await up.json().catch(() => ({}))).why; stopped = why === 'full' ? 'voice store full' : why === 'daily' ? 'daily limit, the rest on the next run' : 'the site said too many calls'; break; }
    if (up.status !== 409) errors++;   // 409: the clip changed or waits for approval since; a later run takes it
  }
  const after = await state(); if (after.ok) fill = after.fill;
  return end(code, stopped);
}

module.exports = { TARGET, processClip, run };
if (require.main === module) run().then(r => {
  if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, `### Voice levelling\n${r.line}\n`);
  process.exitCode = r.code;
}).catch(e => { console.log('voice level: failed (' + e.message.slice(0, 80) + ')'); process.exitCode = 1; });
