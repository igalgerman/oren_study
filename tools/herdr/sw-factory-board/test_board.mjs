// node test_board.mjs : synthetic fixtures, no network (#1119)
import { render, text } from './hooks/board.js'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, writeFileSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import assert from 'node:assert/strict'

const now = 1_800_000_000
const full = { at: now - 5, moving: 'ok', merged: { last_age_s: 120, last24: 12, prev24: 9 }, lanes: { issues: [1, 2] },
  prs: [{ n: 7, why: 'review' }, { n: 8, why: 'ci' }], queue: { ready: 3 }, owner_q: 1, gh_pct: 80, main_ci: 'pass', usage: { five_h: 95, week: 99 } }
const tone = (rows, l) => rows.find(r => r.label === l)?.tone
let n = 0; const t = (name, fn) => { fn(); n++; console.log('ok', name) }

t('full board renders every row', () => {
  const s = text(full, now)
  for (const w of ['moving', '#1 #2', '#7 review', '#8 ci', '3 ready', '1 waiting', '80% left', '12 merges in 24h, 9 the 24h before']) assert.match(s, new RegExp(w))
})
t('stale or missing board is unknown, not red/green', () => {
  for (const b of [null, undefined, {}, { ...full, at: now - 601 }]) { const r = render(b, now); assert.equal(r.length, 1); assert.equal(r[0].tone, 'unknown') }
})
t('missing parts are unknown', () => {
  const r = render({ at: now, moving: null, merged: null, lanes: null, prs: null, queue: null, owner_q: null, gh_pct: null, main_ci: null, usage: null }, now)
  for (const l of ['moving', 'lanes', 'PRs', 'queue', 'owner', 'main CI', 'GitHub', 'usage', 'today']) assert.equal(tone(r, l), 'unknown', l)
})
t('moving is red only when stuck', () => {
  assert.equal(tone(render({ ...full, moving: 'red' }, now), 'moving'), 'red')
  assert.equal(tone(render(full, now), 'moving'), 'green')
})
t('usage is never red (#1116)', () => {
  assert.notEqual(tone(render({ ...full, usage: { five_h: 100, week: 100 } }, now), 'usage'), 'red')
})
t('main CI fail is red, pass green', () => {
  assert.equal(tone(render({ ...full, main_ci: 'fail' }, now), 'main CI'), 'red')
  assert.equal(tone(render(full, now), 'main CI'), 'green')
})
t('no cost-per-project, no buttons', () => { assert.doesNotMatch(text(full, now), /cost|\$/i) })

t('board.py end to end on fixtures (no network)', () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'board-'))
  const iso = s => new Date((now - s) * 1000).toISOString().slice(0, 19) + 'Z'
  writeFileSync(path.join(dir, 'gh_cache.json'), JSON.stringify({ ts: now, rate: { graphql: [4000, 5000] }, prs: [
    { number: 1, state: 'OPEN', isDraft: true, labels: [] }, { number: 2, state: 'OPEN', labels: [{ name: 'owner-merge' }] },
    { number: 3, state: 'MERGED', mergedAt: iso(300), labels: [] }] }))
  writeFileSync(path.join(dir, 'lanes.json'), JSON.stringify({ at: now, issues: [5] }))
  const out = path.join(dir, 'board.json')
  execFileSync('python3', [new URL('./board.py', import.meta.url).pathname, dir, out], { env: { ...process.env, PYTHONHASHSEED: '0' } })
  const b = JSON.parse(readFileSync(out, 'utf8'))
  assert.equal(b.gh_pct, 80); assert.deepEqual(b.prs.map(p => p.why), ['draft', 'owner']); assert.deepEqual(b.lanes.issues, [5])
  assert.equal(b.queue, null); assert.equal(b.main_ci, null)
})
t('install.sh: hooks layout, absolute board path, no process.env', () => {
  const mods = mkdtempSync(path.join(tmpdir(), 'mods-')), runs = mkdtempSync(path.join(tmpdir(), 'runs-'))
  execFileSync('sh', [new URL('./install.sh', import.meta.url).pathname], { env: { ...process.env, HERDR_MODS: mods, RUNNER_RUNS: runs } })
  const d = path.join(mods, 'sw-factory-board', 'hooks')
  assert.deepEqual(JSON.parse(readFileSync(path.join(d, 'hooks.json'), 'utf8')), { modules: ['./register.js'] })
  const reg = readFileSync(path.join(d, 'register.js'), 'utf8')
  assert.ok(reg.includes(`'${runs}/board.json'`)); assert.ok(!reg.includes('__BOARD_JSON__')); assert.ok(!reg.includes('process.env'))
})
console.log(`${n} board tests passed`)
