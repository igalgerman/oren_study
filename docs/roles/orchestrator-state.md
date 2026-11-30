# orchestrator state (rolling handoff, #923)

## OWNER FREEZE 30 Nov ~06:00 (read before anything) — "wasting money"; owner logs out/in. STAY FROZEN until the owner says. Start no model work, no sub-agents.
- Done: runner --freeze; weekwatch + lanes windows killed; local edit in tools/runner/recover.py (no unfreeze while .runs/owner_hold exists; NOT committed); inbox + executor told to hold.
- To unfreeze (only on the owner's word): delete .runs/owner_hold, `git checkout tools/runner/recover.py`, runner.py --unfreeze, start weekwatch and the lanes window, re-ask the #744 question from .runs/owner_hold_pending.jsonl, resume #669 (run.cmd 669), executor TASK 75 (board reinstall).
- #815 PR #1235: review said PURPLE only because it could not read DEPLOY_ENABLED (it IS 1, read by owner login). Next: re-review/TEST, then merge-OK question. #1300 closed. #1329 start-now question open with the owner.

## READ FIRST (saved 30 Nov ~05:51)
- Owner (via inspector, 30 Nov): NO 24%/25% safety point. Daily allowance 14 week-points: ceiling 37% until Tue 1 Dec 05:30 Israel, then 51, 65, ... 1 lane until reset. `weekwatch` window enforces it (hc ls must show it; missing = hc run --bg --name weekwatch --cwd C:\work\Oren_study C:/Users/97254/miniforge3/python.exe C:/work/Oren_study/a/tools/runner/.runs/week_watch.py).
- #815 / PR #1235: owner approved --init (1A) and favours the merge (4 approve; ask merge-OK on the final head). --init was REFUSED (App 403 on Actions variables): not worked around. To-do item added (owner sets DEPLOY_ENABLED=1). After it is set: re-review, then merge-OK question. PR comment has the code gap (init never reaches the to-do fallback).
- #1328 running (run-1328). AFTER IT MERGES: send executor a task to reinstall the factory board and check on screen that it is docked (owner does not see it). #1233 reopened, blocked by #1328, #1327.
- executor TASK 73: #1300 checks and close. #1329 filed (owner questions stay unposted, re-translated every tick, P1).
- #1295 (#1219) merged; real-run check open. #1317, #1324 merged. #1325, #1326 filed (after #1088 / PR #1321, needs T3 test).
- Not approved: usage savings 1-4 of reports/executor-69.md. #1310 is NOT a duplicate of #1088: keep.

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
- 05:55: owner set DEPLOY_ENABLED=1 (verified), to-do closed, preview rerun, cloud re-review of PR #1235 started (session in window remote-815). On VERDICT PASS + TEST (T3): ask the merge-OK on the final head (owner_q, --gates 815), merge with merge.py.
- OWNER RULE (approved "yes", via inspector 30 Nov): limit only SELF-STARTED work. Executor: no unasked usage reports/investigations beyond one cheap Sonnet usage report a day; inspector: no extra check rounds when nothing happened. Owner requests never limited. No code change; undo on his word. Do not ask the executor for unasked deep dives. Approves nothing else from reports/executor-69/70.
- Owner approved the usage epic (extend the governor, one step at a time); executor files it. START ONLY STEP 1 until its check passes; later steps stay blocked. Board reinstall renamed executor TASK 75 (after #1328).
