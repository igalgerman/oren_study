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
4. ~~the kid's privacy and play data~~ — no longer an owner reason (owner order, 10 Dec 2026, #3290): a PR touching only play-log events, the play-data guard or the privacy scrub goes to the Opus approver like other Tier R PRs. The rule that play data and the kid's name never go to GitHub, and its CI checks (`tools/test_no_playdata_to_github.py`, `kidname`), are unchanged.
5. force push or bypassing checks (also irreversible deletes, workflows that touch secrets, permissions or the merge gate)
6. stable release (`owner_areas.RELEASE`)
7. hardware (`owner_areas.HARDWARE`)
8. outward sends: Slack, owner push, Dot delivery (`owner_areas.SENDS`)
9. the three-repos cutover (`owner_areas.CUTOVER`)
10. owner scripts: a script the owner runs himself, its registry and its runner (`owner_areas.OWNER_SCRIPTS`, #2837)

Code: areas 1-3 and 5 `approver.needs_owner` + `merge_rules.owner_reason`; 6-10 `tools/runner/owner_areas.py` (path lists, conservative: a false hit means one card).

## The narrower rule (#2781)
Areas 1-5 and 6-9 are decided by file path, which sent harmless edits to the owner (PR 2716: one character in a comment of a file named `budget.txt`).
Two cases no longer reach the owner (`approver.comment_only`, `approver.KEEP_WORD_SAFE`; a PR that is not the owner's still gets the Opus approver, #1607):
- A plain modification (no rename, delete or new file) of a keyword-named file (secrets, money) or an area 6-9 file whose patch changes ONLY comments or
  blank lines: full-line comments (`#` in `.py .sh .toml .yml .yaml .txt .cfg .ini`, `//` or one single `/* */` in `.js .mjs .cjs .ts`), and a trailing comment
  (only `.py .sh .toml .yml .yaml`, `//` in JS) whose code part stays the same. Code lines are compared block by block, in order: a moved or reordered line never
  passes. Text that looks like a secret in the new comment (keys, tokens, `password: ...`, 32+ character strings) keeps it with the owner.
- `oren2/tests/budget.*` is the game tests' time budget, not money.
`tools/runner/runner.py` is NOT narrowed: it holds the merge gate, so every change to it stays an approval-rule change (the review showed gate logic in neutral-named functions).
Never narrowed: the approval-rule files (merge.py, merge_ok.py, approver.py, owner_q.py, qwin.py, trust.py, ghauth.py, guards.py, console_mirror.py, runner.py, config.toml,
CLAUDE.md, `.claude/hooks/`), the rule and settings files (FLOW.md, `.claude/settings`, merge_rules.py, tester.py), workflows (`workflow_sensitive` decides), deletes, renames,
`keep-owner`, an unreadable file list or patch. Any doubt keeps the old answer: the owner.
The owner's cards as ONE short list, one plain Hebrew sentence each (the owner-round skill calls it): `python3 tools/runner/owner_cards.py list`. The 7-day audit (old trigger rule vs. now):
`python3 tools/runner/owner_cards.py audit [days]`. Tests: `tools/runner/test_comment_only.py`.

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
