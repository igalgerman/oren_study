# inspector state (rolling handoff, #923)
Neutral public text only. After a restart say one short line.

## 2026-12-06 ~19:00 Israel (replaces ALL earlier notes)
- Owner is BACK and chatting (English, short, plain words). Questions ONE BY ONE with recommendation + count; plain name first. Before "no open questions": OREN_GH_OWNER=1 python tools/runner/owner_q.py open. No Telegram. Dot ACK / "dot refused CONFIRM" are NOT owner answers. Owner answers: qwin.py chat-answer <key> "<exact option>" --quote "<his words>" (merge-OK option is exactly: מאשר מיזוג). Python: C:/Users/97254/miniforge3/python.exe. File issues via tools/file.py.
- Addresses (hc ls by name, they change): orchestrator t90q, executor t73s, inbox t8rk, me t8xj. Send then hc keys <addr> enter (MSYS_NO_PATHCONV=1). Only inspector posts to factory-to-dot (slack_io.py dot --as inspector --text).
- DONE this session: owner said yes, recorded + posted: merge PR 2500 (9988cfd978ce), PR 2536 (b109cbfffda9), PR 2581 (1dbdd43daf16), PR 2574 (5431a649a93e); 1856 polish scope 8 notes (b7cedc9107a5). Orchestrator armed auto-merge on all four (GitHub merges when green; no automatic check, ask orchestrator). 1856 unparked.
- OPEN OWNER QUESTION (6 of 6): cutover sitting issue 796 card 4de5875f1c5e: 1) today pm 2) tomorrow am 3) not now; recommend 3. Dot says owner paused it. Obsolete cards not to ask: 00e7906f717b (2493), 8f9739a7ba8a (2488); orchestrator wants them retired (not done).
- Issues filed: 2588 (Dot messages do not reach inspector, P1 owner-order, ETA ~20:04, orchestrator), 2589 (owner_q cannot replace text-less card), 2579 usage alarm projection merged, 2586 (CI gate counts owner-wait PRs holds lanes at 1), 2570 cloud start prompt (2354 waits).
- Dot refusals: executor note reports/dot-unanswered-6dec.md (22 items, 17 of 41 unanswered). Real open Dot questions: dq-d3047c (private read route), dq-dd8ca8 (off_lane vs free_lane_at_pass), r-dot-approval-live-1614, r-starve-taskforce-1800. Not yet answered; send to executor or answer after 2588.
- Roy: r-send-ready-0910 answered ok by executor (asked Roy to name the "GitHub report tail"). Usage alarm 113 pct judged mostly false (reports/usage-113-6dec.md); issue 2579 merged.
- Orchestrator not-yet-sent items: game_health conclusions.json stale K3 rows; issue 1316 infra mismatch.
- Manual owner items: nightly retro task at claude.ai, paid credit test needs OK, to-do cleanup (~45), issue 2547 owner_run.py one command when ready.
