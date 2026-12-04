// #1914 fixture: a suite that hangs (never in the real SUITES list); tests/budget.test.sh kills it with HARD_BUDGET.
setTimeout(() => console.log('RESULT budget-hang 1 0'), 60000);
