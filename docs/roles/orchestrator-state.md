# orchestrator state (rolling handoff, #923)

## Lane limit (updated 18:12, 29 Nov)
- Owner said yes (via inspector): 1 lane until Mon 30 Nov 08:00 Israel; set 18:12 (override.json). Freeze step cancelled. Re-freeze rules unchanged.
- 18:25 check is set with CronCreate (this session only).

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
