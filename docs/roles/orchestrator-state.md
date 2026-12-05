# orchestrator state (2026-12-05 20:55 Israel)
- Standing: python=C:/Users/97254/miniforge3/python.exe; merge.py only; REST not GraphQL; hc send: no backticks; inspector is now t80p (restarted by hand 20:3x after refresh failed, bug 2429). Owner wants: ask nothing twice, lanes fully automatic, no empty promises.
- Merged: 2343 (2328), 2359 (2329), 2373, 2296. Cap 8 override stays (owner said keep) until 2412 v1 replaces it.
- FIRST: 2412 v1 auto lanes (P0 express owner-order, week-only pacing, floor 1, fixed ceiling; owner merge OK given after CI + Opus review). ETA ~22:01. Tell inspector the PR number when opened. Then 2422 script gate (P0 express opus, show stopper), 2414 governor log (P0), 2425 Slack private data (blocked by 2422), 2411 (blocked by 2414), 2413 Dot names, 2430 pregen group, 2431 python path, 2432 gitignore tsconfig, 2429 refresh bug, 2395 re-scoped (no 5h on his plan), 2416 status split (labels game added to 13 issues; durable rule still open).
- PR 2427 (owner scripts 2240/2415/2091 + tests, issue 2420): cloud review says RED (owner_todo.py named check drop-key-stored missing): send cloud fix, then merge. Owner already ran key script + 1881 at 20:44.
- Inspector asked for "dummy drop test 2305": 2305 is the Dot read proof (closed), not a drop test; asked him which; answer pending.
- Fix rounds out: 2393 (run.sh FULL=1 line), 2397 (both points), 2350 and 2354 (CI), 2243/PR 2370 (3 green runs). Armed merges: 2419 2417 2409 2406 2403.
- 2294: no PR needed, Due 2026-12-06 21:00 re-read C2. Pregen must be re-run after key deploy is green (run 47545402496 was cancelled).
- Checkout clean on main; quarantine folder C:/Users/97254/AppData/Local/Temp/quarantine-5dec.

## 21:10 update (HANDOFF NOW)
- 2412 v1 = PR 2436, Opus cloud review running (session started ~21:00); on PASS: merge.py 2436 (owner merge OK given). Follow-up 2437 (Blocked by 2412). Then remove cap-8 override (config/override file) only when the PR's auto lanes are live; tell inspector t80p.
- NEW P0 express 2438: runner cannot read issues (GraphQL node limit on 2397 + rate limit): only 3 lanes run vs cap 8, ~10 ready issues wait. Told inspector. Hand-start nothing; the fix is the issue.
- PR 2427 (2420 owner scripts): cloud fix started 21:08 for the named check drop-key-stored; then re-review, merge.py.
- Queue order: 2412, 2422 (gate), 2414, 2434/2435/1851 (PC-side retro, owner chose A), 2425, 2411, 2413, 2430, 2431, 2432, 2429, 2395, 2416.
- Card cf72e037bf09 closed as obsolete (answered). Inspector is t80p. No gh GraphQL: use REST.
- 2294 Due 2026-12-06 21:00. Pregen re-run after key deploy green.

## 21:50 update (HANDOFF NOW 2) - supersedes older queue lines
- Queue order (owner): 2438 (PR 2442, cloud review running; REST reads, starvation alarm) -> 2445 (P0 Slack private channel list + one-time owner post, ETA ~23:03) -> 2412 (PR 2436, Opus review running; auto lanes; then remove cap-8 override) -> 2425 (P0 express, allow-list factory-to-dot, is_private check) -> 2441, 2440, 2434 (PR 2443), 2444 (PR for 2435), 1851 (Blocked by 2434, rewritten), 2437.
- Review/merge waiting: 2428 (2422 gate, fix round 3 running, owner merge OK given), 2427 (2420, fix round running), 2433 merge armed, 2243 fix round (build.js line) running, 2393 fix round running, 2397 fix round running.
- GraphQL budget low (app 8% at 21:10): top callers lanes.py lane, runner.py main, tester.py gate; fix = 2438. Use REST only.
- Owner to-do added: make factory-to-dot private (check by hand). Script 1900 rename is his.
- 2294 Due 2026-12-06 21:00; 1851 Due 2026-12-06 12:00. Pregen re-run pending after key deploy green. Dot has NO plain GET: reports go via private Slack (2440 after 2425).
- Inspector t80p, executor t73s. RemoteTrigger 401: no claude.ai tasks.
