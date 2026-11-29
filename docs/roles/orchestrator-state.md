# orchestrator state (rolling handoff, #923)

## READ FIRST (saved 29 Nov ~16:35 on context-over; RESUMED, system is NOT frozen - older "FROZEN" sections below are history)
1. RECREATE with CronCreate (one-shot, session crons died with the old session), today 29 Nov:
   - 18:11 (DEADLINE 18:23): owner yes (via inspector): if the executor's 18:07 check is CLEAN, keep 1 lane until Mon 30 Nov 08:00 Israel: runner.py --lanes-mode 1 --for <minutes to 08:00>m. No result by 18:11: ask executor first. Not clean: no extension, pause rules. Reply to inspector either way.
   - 18:25: +3h check: lanes mode, merges, week meter (19% at start), alarms, P0. Then, if healthy: release #1219 (remove label blocked from PR #1295 AND issue #1219, also manual/needs-orchestrator; review PASS) or keep held if week is tight; unblock #815 (#791 merged, follow-up worker continues draft PR #1235); #1222/#1225: remove manual, add ready-for-agent (#1223 stays blocked by #1222).
2. Then arm a Monitor on .runs/runner.log + watchdog.log (starts, DONE, stuck, P0), 30 min.
- Pause rules (runner.py --freeze): week >21% or >2 points in 3 h; issue hits start limit twice; main red; real P0; a control session >150k for 60 min.
- 16:25 +1h check passed (week 19%, no P0; #1218/#1220/#1278 live checks OK). #834 running since 16:24.
- #1286: owner answered yes x3, relayed to intake-1286 (writes tickets P1 before #1252 + owner to-do item, closes #1286). Nothing waits on the owner.
- Observer restore done by owner. PushNotification tool is not available. Talk to inspector/executor with hc send (SendMessage cannot reach them).
- Owner wants the plan table with status in every reply, issue numbers in plain words.

---

## Hand plan (owner yes 29 Nov 13:40, via inspector t43v) - stay FROZEN until he says resume
- Cloud builds started 2026-11-29 ~13:45 (label manual, Sonnet, draft PRs): #1279 #1227 #1220 #1263 #1278. Merge SERIAL with a real-run check after each: #1279 first, then #1227 (owner merges the hooks PR), #1220, #1263, #1278.
- Week >= 22%: add no items, tell the inspector. At resume: runner.py --lanes-mode 1 --for 3h; after the 3 h watch #1218 -> #1222 -> #1223.
- #1220: before merge its review must confirm it works WITHOUT #1219; if it needs #1219, park it and tell the inspector.
- #1279 MERGED (6ba68cb) + real-run check passed 13:49, closed. #1227: PR #1283 in Opus review (cloud review-1227); owner-merge = ask the owner after PASS. #1220 PR #1284, #1263 PR #1280, #1278 PR #1282 built, not reviewed.
- 14:00 #1227 PR #1283 head cd08c1d4 PASS-NOTES, merge-OK item posted (#205), WAITING owner; then python tools/runner/merge.py 1283 (gh pr ready first), sync, real-run check (usage_sessions.jsonl gets lines). Then #1220 (PR #1284, PASS, ok without #1219), #1263 (PR #1280, PASS) serial; then #1278 (PR #1282, not reviewed). Polish notes of #1283: tick() alarms while hooks off; follow-up #1285.
- ~14:10 owner approved #1283 in chat but merge guard closed (no console card): PR marked ready, OWNER clicks Squash and merge himself. Then sync checkout, real-run check (.runs/usage_sessions.jsonl grows), then merge 1284, 1280, 1282 serial (gh pr ready; python tools/runner/merge.py n; all PASS). Usage alarm on orchestrator: keep turns very short. Owner wants the plan table with status in every reply. Filed #1287.
- ~14:30 #1283 merged by owner, real-run OK (usage_sessions.jsonl has lines). #1284 (#1220) MERGED; its real-run check next (switch governor_inputs_fix). Then merge 1280 (#1263), 1282 (#1278): gh pr ready + merge.py, sync, check. Tell inspector each merge. Owner: plan table every reply, explain issue numbers in plain words.
- ~14:45 ALL FIVE MERGED (1279 1227 1220 1263 1278), checkout synced, still FROZEN. Left: owner says resume -> unfreeze, runner.py --lanes-mode 1 --for 3h, check ai_ready.json + governor (#1220) and no no-progress alarm right after resume (#1278); then #1218 -> #1222 -> #1223. Follow-ups: #1285, #1287.
- 15:25 executor pre-resume check (reports/executor-60.md): P0 #1275 was a FALSE alarm (frozen), closed; filed #1288. ON RESUME, in this order: runner.py --lanes-mode 1 --for 3h FIRST, then runner.py --unfreeze; expect 2 starts (canary #653 outside the count + #677). Then undo the observer override (see At resume). Orchestrator refreshed by hand by the executor for context size.
- HANDOFF NOW (executor refresh): nothing running of mine; no monitors needed. Waiting only for the owner's 'resume' (all five merged, pre-resume blockers handled).
- Report to inspector: start (done), each merge, any blocker.
- Starter script was in the session scratchpad; a monitor watches RESULT/QUESTION lines (30 min, re-arm).

## Now (2026-11-29 afternoon, saved on context-over alarm; a fresh session takes over from here)
- FROZEN since 08:27 on the owner's order. Stays frozen until the OWNER says "resume". Start nothing by yourself. Keep turns minimal.
- Hand chain done and merged: #1157 (#791), #1265, #1260, #1261, #1262, #1264, #1268, #1269. Checkout synced at 8534cae after the last merge.
- Executor measures frozen usage (TASK 58 restarts the dead TASK 57). No timers or monitors of mine are needed.
- No open owner questions (the two obsolete #791 ones were closed). #1035 parked: later + manual.
- Inspector tab reopened by hand (recover.start_control); never run recover.py --open while frozen (it removes the freeze flag).
- PC memory low (1.7 GB free ~13:00).
- Since then: #1103 (rate-limit epic) blocked label removed, manual. Executor TASK 59 = read-only pre-resume check, incl. why the orchestrator was not refreshed. No monitors or timers running; nothing waits on this session.

## At resume (owner's word only)
- runner.py --unfreeze. Undo observer override: git update-index --no-skip-worktree tools/runner/config.toml; git checkout HEAD -- it (check the period #1265 set); touch tools/runner/runner.py.
- Restart control sessions once.
- After resume: #1263, #1227 (owner-merge), #896 (remove Telegram completely, owner-merge), #815 (still labelled blocked; #791 is merged), #1255.
- Real-run checks open: start limit (.runs/<n>/model_starts.json, #1259), freeze starts nothing (#1268), refresh while frozen (#1262; this session was NOT refreshed for 334 min, check why).

## While frozen, a hand step (only on the owner's word)
- python -c with sys.path tools/runner: remote.start(n, runner.remote_worker_prompt | remote_review_prompt | remote_fix_prompt, repo path, model=..., name='review-n'). PRs stay draft until merge; gh pr ready, merge.py, confirm MERGED.
- Sync after a merge: no-skip-worktree config.toml; git checkout HEAD -- it; git pull --ff-only; sed ai_observer_minutes = 0; skip-worktree; touch runner.py. Never stash pop.

## Decisions
- Never hand-merge a head newer than its review unless later commits only merge main; T1+ needs TEST: PASS.
- no-automerge / owner-merge: merge.py checks the owner merge-OK; do not remove labels.
- Do not edit .runs/owner_q.json or governor state by hand.
- Never write the kid's real name in code or GitHub text.

## 15:25 RESUMED (owner, in the executor chat)
- Executor did --lanes-mode 1 --for 3h + unfreeze. Session crons (die on refresh, recreate then): +1h 29 Nov 16:25 (0d65d534), +3h 18:25 (6db8ba41); tasks: starts, ai_ready.json/governor, no false alarm, week meter (19% at start, >=22% add none, tell inspector), then #1218->#1222->#1223.
- config.toml observer override NOT undone: auto-mode classifier denied it; ask the owner.
- 15:25 first pass started canary #653 (remote-653; the issue shows CLOSED, check it ends cleanly). #677 not started yet. At the 18:25 check-in also: unblock #815 (its blocker #791 is merged; follow-up worker continues draft PR #1235), not before: express+Opus would disturb the 1-lane watch. False freeze-time alarms noted on #1288.
- Owner yes (via inspector): 18:07 safety check clean -> 1 lane until 30 Nov 08:00, apply BEFORE 18:23 (runner.py --lanes-mode 1 --for <min>m); not clean -> no extension, pause rules; reply to inspector either way. Session cron 18:11 (recreate if refreshed).
- 18:07 check = executor timer, sends clean/not clean to me + inspector; none by 18:11 -> ask executor before extending. Pause (runner.py --freeze) if: week >21% (also >2 points in 3 h), issue hits start limit twice, main red, P0, a control session over 150k for 60 min. Rules: reports/executor-56.md sec.5.
- 15:47 runner started #1218 early by itself (let run). After its merge: real-run check before any other usage change. #1222/#1223 not ready-for-agent.
- Observer restore: no PR (HEAD already 60, local skip-worktree 0). Owner runs the ! command himself after a clean 18:07; do not retry (classifier denied). Told inspector.
- 15:51 owner restored the observer setting themself; DONE, do not ask again.
- 16:25 check also: AI observer silent 4.5 h (freeze + setting off until 15:51): did a comment/cloud-observer job appear since? run-pass backoff recovered?
- 15:57 #1218 merged (9fc71e7), checkout synced: canary 360, desk 24, cloud-clock removed. At 16:25 finish its real-run check: no fallback/observer alarm, AI governor at most hourly with own usage record, watchdog healthy. Only then another usage change.
- 15:58 HELD #1219 (blocked+manual): executor-56 says not now (raises spend). At 18:25 decide: release = remove both labels, run.cmd 1219. Keep held if 1 lane is extended and week is tight.
- 16:05 hold on #1219 now also on PR #1295 (label blocked; the guard reads PR labels). Release = remove it from PR and issue. Canary P0 #1296 closed as false (overlap with PR #1291).
- 16:08 #1222/#1225 parked with manual; at 18:25: remove manual + add ready-for-agent if healthy and #1213/#1215/#1216/#1218 closed. PushNotification tool not available in this session (STUCK push not sent).
- 16:25 +1h check OK: week 19%, no P0, #1218/#1220/#1278 real-run checks passed (hourly gap noted on #1290). #834 running. Next: 18:11 cron, 18:25 cron.
- 16:3x #1286: Q1=yes relayed to intake-1286; P1, before #1252. Waiting owner: Q2 fallback (recommend question page, no Telegram), Q3 console reconnect to-do item.
- Q2+Q3 = yes, relayed to intake-1286 (it writes tickets + to-do item, closes #1286).
- #1035 stuck alarm = false (later+manual on purpose); noted on #1290, no owner question, no push.
- 17:02 BEHIND alarm ignored (freeze time + 1-lane override; no added lanes). #834 PR #1302 in fix round 1. Noted on #1290.
