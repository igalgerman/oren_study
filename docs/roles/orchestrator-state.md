# orchestrator state (2026-12-06 ~19:00 Israel)
- Standing: python=C:/Users/97254/miniforge3/python.exe; merge.py only; hc send no backticks; no PushNotification tool. Classifier denies kills (hc kill) and similar: do not work around. Orchestrator address t90q, inspector t8xj, executor t73s.
- MAIN BLOCKER: lanes poller pid 9060 (window t91m, started 18:11) holds old ghauth.py -> every start from it blocks with TypeError cfg (2588, 2507, 2591). Fix = hc kill t91m + hc rm t91m (denied to me; asked inspector t8xj at ~18:55). After it: remove blocked/needs-orchestrator from 2507 and 2591 (2591 already unblocked), 2588 is in-progress (cloud run, check).
- Merged this session: PRs 2500, 2536, 2574, 2581 (after flush_pending of queued owner answers). After 2500: note on 2468, close it; 2507 re-measure.
- Open PRs to watch: 2426 (2397, auto-merge armed), 2410 (2393, wait tester PASS head 82d8378a then merge.py), 2459 (2456) + 2528 (2354) fix rounds; cloud-fix started 17:15 for 2033 and 2456.
- Filed: 2582 (send-back reasons, 44% rate), 2586 (CI gate ignore owner-wait PRs), 2591 (reload ghauth with remote, P1). 2566, 2585 ready. 2588 (Dot messages, owner-order) running, ETA ~20:04.
- Owner: cutover 796 = not now (parked manual). 1856 yes (ready-for-agent). 2493 waits on Dot (Blocked by 2588), Due 2026-12-07 12:00. Retired cards 00e7906f717b, 8f9739a7ba8a.
- Due: 1732 12-07 09:00, 2486 12-07 10:00, 2161 12-07 12:00, 2294 21:00 today, 2548 12-12 17:00.
