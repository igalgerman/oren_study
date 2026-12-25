# Plan #4912: split tools/runner/runner.py into modules

Measured 21 Dec 2026: runner.py has 7,792 lines on main (the block map below was cut on a branch with 7,527 lines;
about 260 lines are top-level constants and imports, the rest are functions).
233 of 992 commits on main in the last 14 days touch it (23%).

Goal: runner.py under 2,000 lines, in about 15 small PRs. Each PR moves one block, changes no behaviour, and needs no test edits.

## The two rules every move PR keeps

1. **Re-export, so imports and tests stay the same.** runner.py imports each new module and re-exports its names
   (`from runner_picks import *`, with an `__all__` list in the module). `import runner as R; R.select(...)` keeps working.
   About 280 `.py` files import runner (grep, 21 Dec), so none of them change.

2. **Patch points stay in runner.py and are called through it.** Tests replace runner attributes
   (`R.gh = fake`, `R.RUNS = tmp`, `R._approver_files = ...`): 141 different names today. If moved code called its own copy of `gh`,
   such a fake would stop working and the test would hit the real tool. So:
   - The shared I/O and state stay in runner.py: `gh`, `hc`, `hc_raw`, `hc_json`, `run`, `log_line`, `stat`, `set_labels`,
     `tell_orchestrator`, `FileLock`, and the config constants (`CFG`, `REPO`, `RUNS`, `GATE`, `MERGE_OK`, ...).
   - Moved code reads every name on the patch list through runner at call time: `_R().gh(...)`, `_R().RUNS`,
     where `def _R(): return sys.modules["runner"]`. This also keeps the live-reload (`fresh`, #364/#378) correct: after a reload
     `sys.modules["runner"]` is the new copy, so moved code follows it.
   - runner.py registers itself once at the top: `sys.modules.setdefault("runner", sys.modules[__name__])`, so this also works when
     it runs as `__main__`.
   - Names not on the patch list (pure helpers inside the same module) are called directly.

The first move PR adds one guard test, `tools/runner/test_runner_split.py`, that (a) lists the patch-list names
(every `R.<name> =` / `setattr(R, ...)` in the tests, computed, not typed) and fails when a `runner_*.py` module calls one of them
directly instead of through `_R()`, and (b) checks the size line: runner.py under a ceiling that each move PR lowers to its new size
(last value: 2,000). After the last move the ceiling stays as the guard against growing back.

New modules are named `runner_<part>.py` so they sort together and `_local_imports` reloads them with runner (#2591).
Each is about 500 lines at most (the desks.py size rule).

## Module map (seams)

Line numbers are from the stacked branch; they will drift, so each PR moves by function name.

| # | New module | What moves (first .. last function) | Lines now | Seam |
|---|------------|--------------------------------------|-----------|------|
| 1 | `runner_rungs.py` | `lane_a_cli` .. `docs_only`, `review_plan` (models, effort, fix rungs, red escalation) | ~220 | pure logic |
| 2 | `runner_picks.py` | `blockers` .. `select` (acceptance, gate, stacks, fix due, side counts, queue, select) | ~280 | picks / lanes |
| 3 | `runner_ci.py` | `conflict_files` .. `merge_ok_labels` (integrate with resolve, CI verdict, ci_merge, reruns, head moved, merge refusal) | ~270 | CI resolver |
| 4 | `runner_approver.py` | `tier_r_path` .. `approver_first_stuck` (tier R files, approver files, carried, merge block, merge-ok post/sweep, approver ask/notice/stuck) | ~520 | merge cards (approver) |
| 5 | `runner_merge_ok.py` | `model_gate_wait` .. `merge_ok_wait`, `merge_ok_hold` .. `held_refuse` (merge-ok wait, held merge-ok, main red) | ~250 | merge cards (wait/hold) |
| 6 | `runner_gov.py` | `gov_is_stop` .. `governor_now` (governor rules, burn fit, lane plan, overrides, week gate, core limit pass) | ~550 | events / meter: governor |
| 7 | `runner_gov_pass.py` | `limit_requeue` .. `governor_pass` (pass choice, cap hold, the per-step forecast/cost/credit/CI steps) | ~500 | events / meter: pass |
| 8 | `runner_finish.py` | `assign_where` .. `remote_worker_prompt` (live check, live proof, finish_issue, owner gate, relay report) | ~230 | finish |
| 9 | `runner_remote.py` | `head_oid` .. `local_lane_free` (fresh/reload, wait_remote, remote_worker, silence, dead, refusal, holds) | ~430 | remote lanes |
| 10 | `runner_resume.py` | `find_marker` .. `orphan_resumes`, `pr_waits` .. `dedupe_open_prs` (verdict parsing, resumes, stall refusals, dedupe) | ~460 | resumes / stalls |
| 11 | `runner_gates.py` | `sync_decision` .. `pr_area` minus the patch-list I/O (sync main, worktrees, precheck, tests gate, repro, wait green) | ~250 | test gates |
| 12 | `runner_prompts.py` | `worker_prompt` .. `rereview_prompt`, the other `*_prompt` helpers (worker, review, API review, followups) | ~300 | prompts |
| 13 | `runner_cloud.py` | `remote_task` .. `resume_answered` (cloud job, remote review, tester, fix rounds, park/resume remote) | ~450 | cloud jobs |
| 14 | `runner_review.py` | `post_polish` .. `loop_gate_close`, `block` .. `ci_fix_round` helpers (followups, severity round, loop gate, block/park, PR life, deploy text, pregen, `_ci_integrate`, `deploy_main`) | ~500 | reviews / PR life |
| 15 | `runner_slots.py` | `core_limit_now` .. `start_refused_text` (core slots, pass marks, where, start waits) | ~240 | slots |

Done differently (#5713): the merge gate of rows 3, 4, 5 and 14 went into the existing `merge.py`, not into new `runner_*.py` modules, so the gate has one home.
Still in runner.py: the local fallback for `ci_merge = false` (the `integrate()` closure in `process_locked`). `test_approver.py` fails when other gate code comes back.

What stays in runner.py (~1,700 lines): imports and constants (~260), the patch-list I/O (~300), `process_locked` (534, the
pipeline for one issue), `main`, `run_issue`, `one_pass`, `spawn_lanes`, `start_chosen`, `run_pass` (~420), and the re-export lines.
`process_locked` stays whole: splitting it is a behaviour risk and not needed to reach the target.

## Order of moves

Pure, rarely-patched code first (lowest risk, proves the re-export and guard test), the hot spots next (most conflicts saved),
the pipeline glue last.

1. Move 1 `runner_rungs.py` + the guard test `test_runner_split.py` + the `sys.modules` registration line.
2. Move 2 `runner_picks.py`.
3. Move 6 `runner_gov.py`, then 7 `runner_gov_pass.py` (the governor is the biggest block and changes often).
4. Move 4 `runner_approver.py`, then 5 `runner_merge_ok.py` (merge cards; most patched names, so after the guard has proven itself).
5. Move 3 `runner_ci.py`.
6. Move 8 `runner_finish.py`, 9 `runner_remote.py`, 10 `runner_resume.py`.
7. Move 11 `runner_gates.py`, 12 `runner_prompts.py`, 13 `runner_cloud.py`, 14 `runner_review.py`, 15 `runner_slots.py`.
8. Last PR: the size ceiling set to 2,000 and this note marked done.

## How each move PR is made

- One issue per move (filed with `tools/file.py issue`, `Part of #4912`, `Blocked by` the previous move: they all touch runner.py,
  so they run one after the other, never in parallel).
- Cut the functions by name, paste them unchanged into the new module, prefix patch-list names with `_R().`, add the module's
  `__all__`, add `from runner_<part> import *` in runner.py where the block was.
- No renames, no clean-ups, no logic edits in the same PR (a reviewer can check the move with `git diff --color-moved`).
- Tests: `tools/runner` tests pass unchanged; the guard test's size ceiling is lowered to the new runner.py size.
- Merge main right before push: a move PR is large but mechanical, so it should not sit open long (it collides with any runner fix).

## Risks

- A test that patches a name the guard did not see (built with `getattr`/strings): the guard also scans `setattr(R, "<name>"` and
  `monkeypatch.setattr(R, "<name>"`; a miss shows up as a test that suddenly reaches a real channel, which `testguard` (#2802)
  blocks under `OREN_TEST=1`, so it fails loudly, not silently.
- Module-level state shared between blocks (locks, caches like `_FRESH`): stays in runner.py and is read through `_R()`.
- Code outside tools/runner that reads `runner.<name>` keeps working through the re-export.
