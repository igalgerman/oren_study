# orchestrator state (rolling handoff, #923)

## URGENT, READ FIRST (saved 18:09, 29 Nov; the 1-lane limit ends 18:23)
- 18:07 check NOT CLEAN only on orchestrator context >150k >60 min (week 19%, no P0, no start-limit, tests green). Limit NOT extended.
- The inspector is asking the owner. Extend ONLY with the owner's yes: runner.py --lanes-mode 1 --for <minutes to Mon 30 Nov 08:00 Israel>m.
- No yes by 18:20: runner.py --freeze (after 18:23 it would go to normal lanes, which is not allowed). Tell inspector the result either way.
- Refresh asked from executor (TASK 61).

## 18:25 check (recreate with CronCreate)
- Lanes mode/freeze, merges, week meter (19% at start), alarms, P0.
- If running and healthy: decide #1219 (release = remove label blocked from PR #1295 and issue #1219, also manual; add ready-for-agent; review passed; keep held if week tight); unblock #815 (#791 merged; follow-up worker continues draft PR #1235); #1222/#1225: remove manual, add ready-for-agent (#1223 waits for #1222). If frozen: change none of these.

## State
- Resumed 15:23 by the owner. #834 PR #1302 in review fix round at 17:02. #1299/#1301 (merge gate, P1) queued. #1300 = owner reconnects console (no deadline).
- Pause rules: week >21% or >2 points in 3 h; issue hits start limit twice; main red; real P0; control session >150k for 60 min.
- False alarms noted on #1288/#1290 (freeze-time idle/usage, canary overlap #1296, #1035 stuck, AI governor hour gap).
- Talk to inspector/executor with hc send. No PushNotification tool. Usage alarm on orchestrator: very short turns.
- Owner wants the plan table with status in every reply, issue numbers in plain words.

## Decisions (standing)
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS. Merge only with tools/runner/merge.py.
- no-automerge / owner-merge: do not remove labels. Do not edit .runs/owner_q.json or governor state by hand.
- Never write the kid's real name in code or GitHub text. A permission denial is never worked around.
- 18:10 asked the owner in chat too (yes = extend; no/none = freeze ~18:19). No answer yet at this save. HANDOFF NOW done; fresh session: act on the URGENT block first.
