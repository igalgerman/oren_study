# Owner-only areas and the auto-merge rule (#2644)

Owner decision, 6 Dec 2026 (confirmed in one question, answer: yes).

## The rule
A PR merges by itself when ALL hold:
1. CI is green (and `TEST: PASS` for T2+).
2. An **Opus, effort medium or higher** review gave PASS / PASS-NOTES on the **current head**. Model and effort are read from the review log
   (`tools/runner/review_log.py`, `.runs/review_log.jsonl`: every review and re-review writes model + effort + head), never assumed.
3. It touches none of the owner-only areas below.

A review that was not an Opus medium+ run on the head (docs-only Sonnet review, canary, unlogged, an old head) does not count. Then a separate
**Opus approver** (`approver.py`, #1607; it logs model + effort too) does a merge check first: the diff matches the issue, no owner-only area, review
verdict and CI ok. It merges only if the approver approves; otherwise it goes back to review, or to the owner as one card.

## The owner-only areas (these stay owner cards)
1. CLAUDE.md, settings, permissions (and the approval rules themselves: merge guard, approver, owner questions)
2. secrets (keys, logins, tokens)
3. money and paid limits
4. the kid's privacy and play data
5. force push or bypassing checks (also irreversible deletes, workflows that touch secrets, permissions or the merge gate)
6. stable release (`owner_areas.RELEASE`)
7. hardware (`owner_areas.HARDWARE`)
8. outward sends: Slack, owner push, Dot delivery (`owner_areas.SENDS`)
9. the three-repos cutover (`owner_areas.CUTOVER`)
10. owner scripts: a script the owner runs himself, its registry and its runner (`owner_areas.OWNER_SCRIPTS`, #2837)

Code: areas 1-5 `approver.needs_owner` + `merge_rules.owner_reason`; 6-10 `tools/runner/owner_areas.py` (path lists, conservative: a false hit means one card).

## What the owner sees
- Every owner merge card says in plain Hebrew why it is his (`אצלך כי: ...`, `merge_ok.card_reason`).
- Every owner script card says why the script gate could not run it (`script_gate.todo_title`).
- Daily count in the nightly health report: `AUTO-MERGE: auto-merged N, approver-first N, owner cards N (24 h)`; the health score has the 7-day counts.
- Dry run on any PR: `python3 tools/runner/automerge_dry.py <pr> ...` (changes nothing).

Limit: the review log lives on the runner's machine; with `merge_where = "actions"` the merge workflow cannot read it, so the runner's own gate applies.

## An issue that needs the owner's merge-OK (#2837)
An issue that requires the owner's merge-OK in its own words carries the label `keep-owner`. The merge guard carries that label from the issue to
its PR (`runner.effective_labels`), so `merge_rules.owner_reason` returns "labelled keep-owner" and the no-card rule (#1910/#2018) does not merge it:
only the merge-OK card of the exact head opens it. A Tier R PR whose issue also has an owner question (any state of its gate) is not merged by the
no-card rule either: an answer to a different question is never the merge approval, only the merge-OK card of this head is.
