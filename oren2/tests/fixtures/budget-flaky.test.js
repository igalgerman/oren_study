// #2293 fixture for tests/budget.test.sh: fails on its first run, passes on the second (never in the real SUITES list).
// #2160: no real waiting: BUDGET_CLOCK is the test's virtual clock (seconds added to `date`): the first run takes 100 s of it, the rerun alone 1000 s.
const fs = require('fs'), mark = __dirname + '/.flaky-once';
const pass = s => { const f = process.env.BUDGET_CLOCK; if (f) fs.writeFileSync(f, String(Number(fs.readFileSync(f, 'utf8')) + s)); };
if (!fs.existsSync(mark)) { fs.writeFileSync(mark, ''); pass(100); console.log('FAIL first run\nRESULT budget-flaky 0 1'); process.exitCode = 1; }
else { pass(1000); console.log('PASS second run\nRESULT budget-flaky 1 0'); }
