# orchestrator state (2026-12-05 17:20 Israel)
- Standing: python=C:/Users/97254/miniforge3/python.exe; merge.py only; owner-merge needs his OK on a card gating the ISSUE number; no own watchers; Due: lines in issue bodies. Alarms are Slack + Dot (no Telegram). Reports to inspector: max 3 lines NEEDS OWNER:/NEEDS YOU:/FYI: (2356 step 1). hc send: no backticks.
- Lane crash fixed (PR 2344). Lane cap 8 applied 17:04 (runner.py --lanes-mode 8, until 23:04): lift (--lanes-mode normal, stepwise) after 2328 and 2329 are merged; tell inspector t7rx. Hourly lanes-vs-allowed line by hand until 2358 ships (no timer exists).
- 2328: PR 2343 verdict FIX (alarm + 3-merge sim test missing), cloud fix started 17:15; then re-review, merge.py 2343 (owner card posted on 2328, premature). 2329/2354/2356/2358 ready, order 2328, 2329, 2354, 2356, 2358.
- PR 2302 merge armed; PR 2299 waits tests then re-review; PR 2296 (issue 2239) fix round running, conflict; 2271 queued.
- 1963/2040 Slack acceptance: executor task sent (needs PC bridge); reply by hc. 1614: LIVE line Due 18:00. 1732 I4 PC load 86.1 yellow, re-read Due 21:00. 1962/2000 closed, todo items dropped, 1851 wontfix.
- 2330: Dot write path, NO work before owner scope decision; intake-2330 window is open (owner's).
- Pending: Roy batch issues 2350-2353 ready; inspector 2354 ready.

## 17:50 update (HANDOFF NOW)
- Placeholder card aaedd9e1490c (2329) dropped. Next: when PR 2359 (2329) has VERDICT PASS and needs owner-merge, post a REAL card: owner_q.py ask 2329 "<Hebrew + English: what the merge OK is for, verdict, recommendation, PR link>" --gates 2329; tell inspector the new card id. Make the card writer refuse placeholder text (fits 2281): file or extend 2281.
- OPEN ORDER from inspector (not started): Roy 20 game improvements, packets r-game20-1..5-1707: file/extend issues per item (dedup first, gh issue list --state all), reply to inspector per item: plain name, issue id, priority, status, ETA (eta.py). Items 1-20 listed in the inspector message of 17:4x (resume, 3-min choice, one-tap return, loading feedback, end card, transfer exercise, number line, multi-method puzzle, nikud review, story why-question, mini-lesson+game, compare boards, replay position, checkers tutorial, backgammon tutorial, arcade obstacle practice, predict again, listen-and-repeat music, resume drawing, parent view of repeats). Ask inspector to resend if the list is lost. No publish/approvals.
- 1997 reopened (empty fix points); fix rounds 2239/2329/2354/2350 answered by hand. PR 2343 (2328) cloud fix running, then review + owner card. PR 2364 (2354) cloud review running. Slack bridge old code: kill pid in .runs/slack_bridge.beat only after executor reports on 1963/2040. 2274 raised P0 (head of 2274->2289->2290->2291 chain). Cap 8 still on (until 23:04); lift after 2328+2329 merged.

## 18:30 update (HANDOFF NOW 2)
- Owner cards open: 09249aa4c2c5 (2328 merge OK for PR 2343, PASS-NOTES, valid now) and 32f12ca8b6ab (2330 Dot scope). Everything else closed.
- PR 2367 merge armed; PR 2368 PASS held (merge after 2367 lands); 2374 is T1 (needs TEST: PASS); 2373 (2271) fix round running; 2296 (2239) fix round running, DIRTY; 2364 (2354) and 2274/2376 cloud reviews running; 2365 (2350) fix with CI hint sent.
- New: 2381/2382 chess slices ready; 2372 ready; 1997 P0 (empty fix points, 6 cases today; answer each by hand with the VERDICT text or start --cloud-review when no review exists); 2379 card writer side.
- Roy 20-item intake (see 17:50 update) still NOT started: do it first after restart.
- Slack bridge old code: kill pid in .runs/slack_bridge.beat after executor reports 1963/2040.
- Cap 8 still on until 2328 (needs owner OK on 2343) and 2329 (PR 2359 review) merged.
- gh GraphQL rate limit was hit: use gh api (REST) for label edits.
## 18:50 update (HANDOFF NOW 3)
- Roy 20 items DONE as 5 packets: 2387 (items 1-6 flow: resume, 3-min choice, one-tap return, loading feedback, end card, resume drawing; ETA ~21:44), 2388 (6,7,8,11,17 learning: transfer, number line, multi-method, mini-lesson, predict again; ~21:44), 2389 (9,10 nikud review, story why; ~22:17), 2390 (12-15 compare boards, replay, checkers, backgammon; blocked by 2382; ~21:15), 2391 (16,18,20 arcade practice, music repeat, parent view; ~22:33). Chess resume = 2382. All P2 sonnet. Reply to inspector sent? see below.
- Fix rounds out: PR 2359 (2329) and 2364 (2354) test_head_moved; 2376 merge armed. Card 2328 stale per inspector: re-post only after PR 2343 passes again; card 2330 open.

## 19:01 update (HANDOFF NOW 4)
- Owner cards open: 3651be861b7c (merge OK PR 2343 head f286947, issue 2328; valid; older duplicate 09249aa4c2c5 closed with a not-an-owner-answer marker, may still need the watchdog to post it) and 32f12ca8b6ab (2330 Dot scope). Inspector asks the owner. PR 2343 is Tier R (tests.yml): only his OK; merge.py was denied by auto mode: do not retry.
- Roy items: 5 packets 2387 2388 2389 2391 ready (no blocks), 2390 items 12-13 blocked by chess 2382, 2392 checkers, 2393 backgammon ready. Parent roadmap: new 2397 (catalog), 2398 (device receipts), 2399 (timed pause, topic next, plan preview), all blocked by 2330; Dot access to reminders/plan/next has NO issue (needs owner scope). Reply sent to inspector.
- PR 2359 (2329): FIX round 2 running (idle alarm to Slack+Dot, fake-sender test), then re-review. PR 2364 (2354): fix round for test_head_moved running. PR 2376 (2274) merge armed. PR 2373 (2271) FIX. PR 2296 (2239): review PASS but conflict; blocked labels removed, cloud fix to merge main started 19:00; then re-review + TEST. 
- Cap 8 stays until 2328 and 2329 merged. Slack bridge old code (#2008): do NOT restart until executor posts the 1963/2040 table (live run to 23:11); then kill pid in .runs/slack_bridge.beat.
- gh GraphQL rate limited: use REST.
- 19:10: PR 2296 (2239) cloud fix running (merge main, preview). Background handoff save was started 19:01.
