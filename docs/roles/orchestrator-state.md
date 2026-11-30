# orchestrator state (rolling handoff, #923)

## READ FIRST (saved 30 Nov ~05:40)
- Owner (via inspector, 30 Nov): NO 24%/25% safety point. Daily allowance 14 week-points: ceiling 37% until Tue 1 Dec 05:30 Israel, then 51, 65, ... until the week reset. 1 lane until reset (override.json). Week 23% at 05:37.
- `weekwatch` window (tools/runner/.runs/week_watch.py) enforces it: freeze at the ceiling, unfreeze at the next ceiling. `hc ls` must show it; missing = `hc run --bg --name weekwatch --cwd C:\work\Oren_study\a C:/Users/97254/miniforge3/python.exe C:/work/Oren_study/a/tools/runner/.runs/week_watch.py`.
- #1295 (#1219) merged; real-run check open (first PASS after the merge). #1317 merged.
- #1323 (express, console 403, root cause of #1300) running in the cloud. After merge + PC sync: re-run #1300 checks, then check the owner to-do items for #815 and #1300 exist with a done check (observer 05:34; the list reads empty only because of the 403).
- Open for owner: #815 DEPLOY_ENABLED (unset, read by API). `deploy_flip.py --init` was refused by permission before: do NOT run it unless the owner allows it. #1227 merge question is stale (PR #1283 merged, issue closed).
- Inspector: executor TASK 70 = Opus token-waste audit (no action). TASK 69 done (reports/executor-69.md).
- No batching needed now: too few unbatched small ready issues.

## State
- #834 PR #1302 / merge gate #1299, #1301 (P1) queued.
- Pause rules: issue hits start limit twice; main red; real P0; control session >150k for 60 min. Week limit = the daily ceiling above.
- False alarms noted on #1288/#1290 (freeze-time idle/usage, canary overlap #1296, #1035 stuck, AI governor hour gap).
- Talk to inspector/executor with hc send. No PushNotification tool. Usage alarm on orchestrator: very short turns.
- Owner wants the plan table with status in every reply, issue numbers in plain words.

## Decisions (standing)
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS. Merge only with tools/runner/merge.py.
- no-automerge / owner-merge: do not remove labels. Do not edit .runs/owner_q.json or governor state by hand.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- Executor TASK 68: any code change for #1300 comes to the orchestrator as an issue.
