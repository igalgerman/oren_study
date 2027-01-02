// #6780 fixture for tests/budget.test.sh: fails on its first run, hangs on the rerun alone (never in the real SUITES list).
const fs = require('fs'), mark = __dirname + '/.rehang-once';
if (!fs.existsSync(mark)) { fs.writeFileSync(mark, ''); console.log('FAIL first run\nRESULT budget-rehang 0 1'); process.exitCode = 1; }
else setTimeout(() => console.log('RESULT budget-rehang 1 0'), 60000);
