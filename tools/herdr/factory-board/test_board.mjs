// node test_board.mjs : synthetic fixtures, no network (#1119)
import { render, text } from './board.js'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, writeFileSync, readFileSync, readdirSync, existsSync, mkdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import assert from 'node:assert/strict'

const now = 1_800_000_000
const full = { at: now - 5, moving: 'ok', merged: { last_age_s: 120, last24: 12, prev24: 9 }, lanes: { issues: [1, 2] },
  prs: [{ n: 7, why: 'review' }, { n: 8, why: 'ci' }], queue: { ready: 3 }, owner_q: 1, gh_pct: 80, main_ci: 'pass', usage: { five_h: 95, week: 99 } }
const tone = (rows, l) => rows.find(r => r.label === l)?.tone
const shipped = () => JSON.stringify({ id: 'root', type: 'column', children: [
  { id: 'work-body', type: 'row', children: [{ id: 'sidebar', type: 'block', size: { px: 268 }, content: { mod: 'agents' } }, { id: 'main', type: 'block', content: { mod: 'terminals' } }] }] }, null, 2)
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
t('install.sh: herdr-app layout (mod.json + main.js + board.js) under herdr-app/mods, C:/ board path, stale copy removed', () => {
  const home = mkdtempSync(path.join(tmpdir(), 'app-')), runs = mkdtempSync(path.join(tmpdir(), 'runs-')), old = mkdtempSync(path.join(tmpdir(), 'old-'))
  mkdirSync(path.join(old, 'factory-board', 'hooks'), { recursive: true }); mkdirSync(path.join(home, 'layouts'))
  writeFileSync(path.join(home, 'layouts', 'main.json'), shipped())
  execFileSync('sh', [new URL('./install.sh', import.meta.url).pathname], { env: { ...process.env, HERDR_APP_HOME: home, HERDR_OLD_MODS: old, RUNNER_RUNS: runs, BOARD_PATH_FORM: 'C:/x/runs', HERDR_APP_BIN: '/nonexistent/herdr-app' } })
  const d = path.join(home, 'mods', 'factory-board')
  assert.deepEqual(readdirSync(d).sort(), ['board.js', 'main.js', 'mod.json'])
  const mod = JSON.parse(readFileSync(path.join(d, 'mod.json'), 'utf8'))
  assert.equal(mod.place, 'none', 'the layout docks it, not place (#1233)'); assert.equal(typeof mod.size, 'number'); assert.ok(!('palette' in mod), 'no palette: mod.open only makes a popup')
  const main = readFileSync(path.join(d, 'main.js'), 'utf8')
  assert.match(main, /export default class \w+ extends View/); assert.match(main, /from "\.\/board\.js"/)
  assert.ok(main.includes('"C:/x/runs/board.json"')); assert.ok(!main.includes('__BOARD_JSON__'))
  for (const bad of ['process.env', 'exec(', 'fetch(', 'writeTextFile', 'setTimeout', 'register(']) assert.ok(!main.includes(bad), bad)
  assert.ok(!existsSync(path.join(old, 'factory-board')), 'stale hooks copy removed')
  execFileSync('sh', [new URL('./install.sh', import.meta.url).pathname, 'remove'], { env: { ...process.env, HERDR_APP_HOME: home, HERDR_OLD_MODS: old } })
  assert.ok(!existsSync(d))
})

// #1233: dock the board in a PERSONAL layout (the shipped main is read-only and replaced whole on every start)
const blocks = (node, out = []) => { if (node.type === 'block') out.push(node); for (const c of node.children || []) blocks(c, out); return out }
const sh = (args, env) => execFileSync('sh', [new URL('./install.sh', import.meta.url).pathname, ...args], { env: { ...process.env, ...env } })
const fixture = () => {
  const home = mkdtempSync(path.join(tmpdir(), 'dock-')); mkdirSync(path.join(home, 'layouts'))
  writeFileSync(path.join(home, 'layouts', 'main.json'), shipped())
  return { home, env: { HERDR_APP_HOME: home, HERDR_OLD_MODS: path.join(home, 'old'), RUNNER_RUNS: home, BOARD_PATH_FORM: 'C:/x/runs', HERDR_APP_BIN: '/nonexistent/herdr-app' } }
}
t('install docks the board once in a personal layout; shipped layout untouched; remove takes it out', () => {
  const { home, env } = fixture()
  sh([], env); sh([], env)   // twice: still exactly one block
  const mine = JSON.parse(readFileSync(path.join(home, 'layouts', 'factory.json'), 'utf8'))
  const b = blocks(mine).filter(x => x.content?.mod === 'factory-board')
  assert.equal(b.length, 1); assert.equal(b[0].id, 'factory-board'); assert.deepEqual(b[0].size, { px: 320 })
  const row = mine.children[0]; assert.equal(row.id, 'work-body'); assert.deepEqual(row.children.map(c => c.id), ['sidebar', 'main', 'factory-board'])
  assert.equal(readFileSync(path.join(home, 'layouts', 'main.json'), 'utf8'), shipped(), 'shipped layout not edited')
  sh(['remove'], env)
  assert.equal(blocks(JSON.parse(readFileSync(path.join(home, 'layouts', 'factory.json'), 'utf8'))).filter(x => x.content?.mod === 'factory-board').length, 0)
  assert.equal(readFileSync(path.join(home, 'layouts', 'main.json'), 'utf8'), shipped())
})
t('install uses herdr-app layout.clone when the command exists, keeps an existing personal layout', () => {
  const { home, env } = fixture()
  const bin = path.join(home, 'fake-herdr-app'), log = path.join(home, 'calls.log')
  writeFileSync(bin, `#!/bin/sh\necho "$@" >> "${log}"\ncp "${home}/layouts/main.json" "${home}/layouts/factory.json"\n`, { mode: 0o755 })
  sh([], { ...env, HERDR_APP_BIN: bin })
  assert.match(readFileSync(log, 'utf8'), /do layout\.clone .*"as":"factory"/)
  assert.equal(blocks(JSON.parse(readFileSync(path.join(home, 'layouts', 'factory.json'), 'utf8'))).filter(x => x.content?.mod === 'factory-board').length, 1)
  sh([], { ...env, HERDR_APP_BIN: bin })   // personal layout exists: no second clone
  assert.equal(readFileSync(log, 'utf8').trim().split('\n').length, 1)
})
t('install without a layout to clone says so and exits non-zero (mod still installed)', () => {
  const home = mkdtempSync(path.join(tmpdir(), 'dock-'))
  let code = 0
  try { sh([], { HERDR_APP_HOME: home, HERDR_OLD_MODS: path.join(home, 'old'), RUNNER_RUNS: home, BOARD_PATH_FORM: 'C:/x/runs', HERDR_APP_BIN: '/nonexistent/herdr-app' }) } catch (e) { code = e.status }
  assert.notEqual(code, 0); assert.ok(existsSync(path.join(home, 'mods', 'factory-board', 'main.js')))
})
console.log(`${n} board tests passed`)
