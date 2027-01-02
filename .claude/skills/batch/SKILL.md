---
name: batch
description: Group small open issues of the game backlog into batch issues (2-5 per area) so one worker closes many in one PR. Use in the inbox when the owner or orchestrator asks to batch, or when many small P2/P3 issues are ready.
---
# Batch small issues (inbox skill)

Goal: fewer runs close more issues. One worker does a whole batch in ONE PR; independent members can go to sub-agents.

## Pick the members
1. `gh issue list -R igalgerman/oren_study --state open --limit 200 --json number,title,labels,body`
2. Candidates: P2 or P3, labelled `ready-for-agent`, NOT `core`, `express`, `cloud`, `in-progress`, `blocked`, `manual`, and with no open PR (`gh pr list -R igalgerman/oren_study --search "#<n>"`).
3. Never batch P0/P1, design/spec issues, a task about the merge system, the guard, backup, keys, money or privacy, an issue another one is `Blocked by`, or one an open `Batch:` issue already lists (title or list line, #5435).
4. Group by AREA (same screen, same files or same kind of change: simplicity items, content fixes, parent panel polish, voice text, tests). 2 to 5 per batch, together at most about 150 changed lines (each task's `Size: ~N lines` line; without one count 50); a bigger task stays alone (#6814). Never hold a ready task to wait for company.

## Make the batch issue
Title: `Batch: <area> (#a, #b, #c, ...)`. Labels: `P2` (or `P3` if all members are P3), `ready-for-agent`, `pack`, `model:sonnet` unless a member needs more, and one `area:` label plus, where that project has sub-projects, one `sub:` label (the members' most common ones). The body gets one line of its own: `שם בעברית: <short Hebrew title in plain words>`.
Body (keep this text, fill the list):
```
Members (each keeps its own acceptance; read every member issue with --comments):
- [ ] #a  <one line>
- [ ] #b  <one line>
...
## Acceptance
Every member's acceptance is met; all suites green; ONE PR whose body has `Fixes #<this batch>` plus one line per member: Fixes #a, Fixes #b, ... Each member is its own commit.
Size: ~<sum of the members> lines
## How to work (worker)
- Members that touch DIFFERENT files are independent: you may hand each to a sub-agent (Agent tool) with the member issue,
  the files it may touch and 'do not commit'. Members on the same files: do them yourself, one after the other.
- You integrate: review every sub-agent diff, run the tests once for all, commit each member on its own (so one can be taken out), push, open the ONE PR.
- A member that turns out bigger than expected: leave it out, comment on it 'taken out of batch #N: <why>', put
  ready-for-agent back on it, and say so in the PR.
```

## Mark the members
On each member: comment `In batch #N`, remove `ready-for-agent` (the runner must not start it alone). Keep its other labels.

## Report
One message to the owner/orchestrator: each batch number, area and member numbers.

## Default (#1757)
Batches are the default for small ready P2/P3 issues: run `python3 tools/runner/batch_plan.py` (prints the proposed batches, changes nothing; bounds 2-5 members, about 150 lines). A batch PR gets the normal review (Opus medium or higher). Cost per merged PR of batch vs single PRs is compared in one comment on #1757 once 3 batch PRs have merged after it.

## Automatic (#4917)
Every 10 minutes the watchdog (`parked.batch_tick` -> `batch_plan.auto`) does this by itself: 2-5 ready small P2/P3 issues with the same `area:` + `sub:` labels (no effort:high/xhigh, no Opus label, not the owner's or a hands-off task, no open blocker) become one batch issue (`creator:groom`), and each member gets `In batch #N` and loses ready-for-agent. Switch: hygiene flag `auto-batch` (on; off = manual only).
