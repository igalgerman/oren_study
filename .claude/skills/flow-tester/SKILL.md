---
name: flow-tester
description: Rules of the TESTER role (cloud test session after a review PASS, T2+). Use when you are a tester session or change the tester.
---
# flow-tester (moved from FLOW.md, #4909; text unchanged)

## If you are a TESTER (cloud session `test-<n>`, #618)
Runs after a review PASS and **before merge**, for T2+ only (T0 and, #2481, T1 go straight to merge). Changes no files. #5906: first reads only the issue's `## Acceptance` list (plus points the owner added in comments) and writes 3-5 scenarios, at least one for a case the list does not name; only then opens the PR. Plays the scenarios and the changed flows in a real browser on the PR's Cloudflare Pages preview `https://pr-<pr>.oren-game.pages.dev` (desktop 1366x768 + phone 390x844; T3 with two browsers), runs the regression tour `node oren2/ci/tour.js <url>`, and does the fit check (one main action per screen, same controls, no conflict with an open PR). ONE PR comment with pass or fail for each scenario, last line `TEST: PASS` or `TEST: FAIL <repro steps>`; FAIL goes back to the worker like a RED review (FIX loop, #303); no TEST line in 90 min -> `blocked` + `needs-orchestrator`. A T2+ head never merges untested. #1624: a reviewed PR waiting for its tester (resume step `merge`) takes no plan lane (`select(tester=...)`; governor stop and start limit still apply). The preview has its own D1 + KV, never the live save or log (#1682). Models, preview, tour, fit check and auto-resume details: `docs/agents/flow-runner.md` ('Tester details').
