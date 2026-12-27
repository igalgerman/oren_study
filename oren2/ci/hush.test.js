const assert = require('node:assert/strict');
const { hush } = require('./hush');

const dummy = 'Dummy page text שלום';
for (const detail of ['שלום', 'DummyPageText', encodeURIComponent(dummy)]) {
  assert.equal(hush('browser error: ' + detail), '…');
}

const { clipVerdict, runCanary } = require('./canary');
assert.deepEqual(clipVerdict([
  { text: dummy, status: 404 },
  { text: 'Another dummy clip', status: 200, type: encodeURIComponent(dummy) },
], [{ text: dummy, ok: dummy }]), [
  'http 404: clip 1',
  'not audio (…): clip 2',
  'play failed (…): clip 1',
  'no clip played in the whole walk',
]);

async function checkCanary() {
  const noop = async () => {};
  const page = {
    setDefaultTimeout() {},
    on() {},
    goto: noop,
    waitForFunction: noop,
    async evaluate(fn, id) {
      if (id === 'dummy-screen') throw new Error(dummy);
      if (String(fn).includes('__cn.plays.some')) return false;
      if (String(fn).includes('__cn.plays')) return [];
    },
  };
  const ctx = { route: noop, addInitScript: noop, newPage: async () => page, close: noop };
  const chromium = { launch: async () => ({ newContext: async () => ctx, close: noop }) };
  const { lines, fails } = await runCanary(chromium, 'https://example.test', {
    ids: ['dummy-screen'], profiles: ['tablet'],
  });
  assert.match(lines[0], /^FAIL tablet: every screen opens .*dummy-screen: …$/);
  assert.equal(fails[0], 'tablet walk: dummy-screen: …');
}

const { readFileSync } = require('node:fs');
const { createRequire } = require('node:module');
const { runInNewContext } = require('node:vm');

async function checkTour() {
  const lines = [];
  const noop = async () => {};
  let contexts = 0;
  const browser = {
    async newContext() {
      if (++contexts === 3) throw new Error(encodeURIComponent(dummy));
      const ctx = { route: noop, addInitScript: noop, close: noop };
      ctx.newPage = async () => ({
        setDefaultTimeout() {},
        on(event, handler) { if (event === 'pageerror') handler(new Error(dummy)); },
        goto: noop,
        click: async () => { throw new Error(dummy); },
        async waitForFunction(fn) {
          if (!/window\.OREN &&|\.chb|__spk/.test(String(fn))) throw new Error('mock timeout');
        },
        evaluate: noop,
        context: () => ctx,
      });
      return ctx;
    },
    close: noop,
  };
  const filename = require.resolve('./tour');
  const load = createRequire(filename);
  const code = await new Promise(resolve => {
    runInNewContext(readFileSync(filename, 'utf8'), {
      __dirname,
      require: name => name === 'playwright' ? { chromium: { launch: async () => browser } } : load(name),
      console: { log: line => lines.push(line), error: line => lines.push(line) },
      process: { argv: [], env: {}, exit: resolve },
      setTimeout: (fn, ms) => ms >= 90000 ? undefined : setImmediate(fn),
    }, { filename });
  });
  assert.equal(code, 1);
  assert.ok(lines.some(line => /^FAIL daily-path desktop .*\(no level map\)$/.test(line)));
  assert.ok(lines.includes('note desktop: page errors (2): …'));
  assert.ok(lines.some(line => /^FAIL voice-question desktop .*\(no \/api\/tts request for the question\)$/.test(line)));
  assert.ok(lines.some(line => /^FAIL parent-live desktop .*\(…\)$/.test(line)));
  assert.ok(lines.includes('FAIL tour phone: …'));
  assert.ok(lines.every(line => !line.includes(dummy) && !line.includes(encodeURIComponent(dummy))));
}

module.exports = Promise.all([checkCanary(), checkTour()]);
if (require.main === module) {
  process.exitCode = 1;
  module.exports.then(() => {
    process.exitCode = 0;
    console.log('Live-check privacy tests passed');
  }, error => console.error(error));
}
