// #2293 fixture for tests/budget.test.sh: fails at once on its first run, passes after 12 s on the second (never in the real SUITES list).
const fs = require('fs'), mark = __dirname + '/.flaky-once';
if (!fs.existsSync(mark)) { fs.writeFileSync(mark, ''); console.log('FAIL first run\nRESULT budget-flaky 0 1'); process.exitCode = 1; }
else setTimeout(() => console.log('PASS second run\nRESULT budget-flaky 1 0'), 12000);
