# Owner-only areas and the auto-merge rule (#2644)

Owner decision, 6 Dec 2026 (confirmed in one question, answer: yes).

## No merge OK from the owner (#5299, owner 22 Dec 2026) - this section wins over everything below
Owner's words: "i dont want the oks" and, on scope: "kid's privacy is ok.. agents is ok lmit moeny and keys that it".
A merge card is made ONLY when the change touches a money limit or a key / secret / login: a money / key word in the path (`approver.KEEP_WORDS`; test files and LLM "tokens" do not count), trust.py or ghauth.py,
a workflow that adds a new secret or uses its token, a file list nobody can read, or the approver's REJECT with the line `OWNER-CARD: money-or-keys` (a limit or key inside an ordinary file, e.g. config.toml).
The one rule every card passes: `merge_ok.card_allowed` (inside `post_refusal`). Test: `tools/runner/test_5299_no_merge_card.py` (fails when any other merge card is created).
Everything else is the Opus approver's, on the exact head, never a review alone: CLAUDE.md, hooks, settings, permissions, gate files, merge_rules.py, tester.py (kind `agent-rules`), deleted files (`deletes`),
`keep-owner` (`held`), workflow permissions / merge steps (`workflow`), and the older kinds. Any other REJECT goes back to the worker as a fix round. Open cards of these are retired by the watchdog (`merge_ok.not_owners`).
The standing approval (#2018) no longer expires. CI and review are unchanged. Actual spending, logins and irreversible deletes are not merges and still ask him.

### What still asked him before this, and why the #4788 order did not cover it
| Gate | Why #4788 left it | Now |
|---|---|---|
| Path rules: CLAUDE.md, hooks, settings, permissions, merge_rules.py, tester.py, gate files, pc_setting.py, owner_run.py | #4788 answer 3 moved only the merge system; it named these as his | approver |
| Deleted files, `keep-owner`, workflow permissions / merge steps | same answer 3 (irreversible deletes), `keep-owner` was never discussed | approver |
| Money / key words matched by name alone, e.g. a test file named `..._tokens` (PR 5226) | #4788 did not look at false hits | narrowed |
| Cards after an approver REJECT, silence, or a run-cap refusal (any PR) | #4788 changed who decides, not what happens when the approver says no or does not answer | fix round, or an alarm to the orchestrator |
| Standing approval expiry (4 Mar 2027) | a record from #2018 | none |
| Branch protection on main | requires only the `tests` check, no review, no ruleset: it asks nobody | unchanged |
| Owner questions that gate an issue (`owner_q.py gate`), e.g. design approval or an orchestrator's hold (PR 5142) | not a merge card: a question an agent filed | unchanged in code; an agent never files "may I merge?" as a question |
| CLAUDE.md 'Owner load' wording (still lists privacy and irreversible deletes) | his file, changed only by his own yes | unchanged; it describes what reaches him, the code no longer asks for a merge OK there |

## The rule
A PR merges by itself when ALL hold:
1. CI is green (and `TEST: PASS` for T2+).
2. An **Opus, effort medium or higher** review gave PASS / PASS-NOTES on the **current head**. Model and effort are read from the review log
   (`tools/runner/review_log.py`, `.runs/review_log.jsonl`: every review and re-review writes model + effort + head), never assumed.
3. It touches none of the owner-only areas below.

A review that was not an Opus medium+ run on the head (docs-only Sonnet review, canary, unlogged, an old head) does not count. Then a separate
**Opus approver** (`approver.py`, #1607; it logs model + effort too) does a merge check first: the diff matches the issue, no owner-only area, review
verdict and CI ok. It merges only if the approver approves; otherwise it goes back to review, or to the owner as one card.

## The merge system goes to the Opus approver (#4806, owner 19 Dec 2026)
Owner's words: "i want faster and less approver for me.. the factory should go without me". The merge system is no longer an owner card. The separate Opus approver decides it
as the moved kind `merge-system` (`approver.MERGE_SYSTEM`, `approver.moved_kinds`). The approver must APPROVE the exact head: a review alone never merges it. The owner gets the usual notice after the merge
(he can undo it with a new issue). The kind covers runner.py, merge.py, merge_ok.py, approver.py and its tests, owner_q.py, qwin.py, console_mirror.py, `tools/console/console_part.js`, config.toml,
game_runner_config.toml, guards.py and test_no_gh_bypass.py. The approver's rule (`KIND_RULES["merge-system"]`): REJECT with `OWNER-ONLY: yes` if the change adds a way to merge without a review PASS or its APPROVE,
answers for the owner, changes who counts as the owner, or touches secrets, keys, logins, money or deletes.
Still the owner's card (`approver.APPROVAL_PATHS`, `merge_rules.RULE_PATHS`, `KEEP_WORDS`): CLAUDE.md, `.claude/hooks`, `.claude/settings` and permissions, merge_rules.py, tester.py, trust.py (who counts as the owner),
ghauth.py (the GitHub sign-in), the agent-power gates (every `*_gate.py`, pc_setting.py, owner_run.py), money / paid limits, secrets / keys / logins, irreversible deletes, workflows that touch secrets,
permissions or the merge gate, `keep-owner`, and an unreadable file list.
Approver carry (#4806): if the approver APPROVEs head H and a later head only merged main (`mechsync.only_main_moved`: the PR's own diff is the same), the APPROVE carries to the new head
(`approver.carried_from`, `runner._approver_carried`). No new approver run starts and CI still runs on the new head. Each carry writes one `approver_carry` row in `review_log.jsonl`.
Tests: `test_approver.py`, `test_approver_kinds.py`, `test_owner_four_kinds.py`, `test_comment_only.py`.
The sections below are older. Where they call a merge-system file "the owner's", this section wins.

## The owner-only areas (before #5299 these were owner cards; now money and keys only, see the top)
1. CLAUDE.md, settings, permissions, hooks, who counts as the owner (trust.py, ghauth.py) and the agent-power gates (the rest of the merge system goes to the approver since #4806, see above)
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
Never narrowed here: the approval-rule files (merge.py, merge_ok.py, approver.py, owner_q.py, qwin.py, trust.py, ghauth.py, guards.py, console_mirror.py, runner.py, config.toml,
CLAUDE.md, `.claude/hooks/`); since #3596 a purely ADDED, non-loosening change of merge.py, merge_ok.py, approver.py, owner_q.py, qwin.py and console_mirror.py goes to the approver (section below), the rule and settings files (FLOW.md, `.claude/settings`, merge_rules.py, tester.py), workflows (`workflow_sensitive` decides), deletes, renames,
`keep-owner`, an unreadable file list or patch. Any doubt keeps the old answer: the owner.
The owner's cards as ONE short list, one plain Hebrew sentence each (the owner-round skill calls it): `python3 tools/runner/owner_cards.py list`. The 7-day audit (old trigger rule vs. now):
`python3 tools/runner/owner_cards.py audit [days]`. Tests: `tools/runner/test_comment_only.py`.

## Merge system: only a change that LOOSENS a gate is an owner card (#3596, owner 11 Dec 2026)
The owner was asked 7 times in one night for merge-system PRs (runner, approval rules). Of the merge system only a change that LOOSENS a gate (fewer checks, a weaker refusal, a wider
auto-run, a new way to merge or to answer for him) stays his card. Tightening, tests, alarms and docs go to the Opus approver first (kind 4 `approval-tightening`), with the same notice he can
override and a line in the weekly round. Code: `approver.TIGHT_CODE` / `TIGHT_TESTS`, `_kind_of`; test: `tools/runner/test_approver_kinds.py` (a case per rule, including loosening = card).
- Floor, read from the patch of a plain modification (`merge.py`, `merge_ok.py`, `approver.py`, `owner_q.py`, `qwin.py`, `console_mirror.py`): ONLY purely added lines. Any removed or modified line of code
  (a threshold, a return value, a condition, a moved line, even only its trailing comment) = the owner, whatever words it holds; a full-line comment may go. An added line may carry no bypass (merge call,
  `--admin`, `--no-verify`, auto-merge, skip-ci, an `approved` / `OPEN` literal, an answer-forging call, force, a delete), no early-out (`return`, `return ''`, `return True/False/None`, `or`, `True`, `continue`,
  `pass`, `break`, `except`, `else`) outside string literals, and no secret-looking string. The two test files (`test_approver.py`, `test_merge_ok.py`): edits pass unless an `assert` is removed.
  A delete, rename, new file, no patch = the owner.
- Never narrowed (still the owner): `trust.py`, `ghauth.py`, `runner.py` (the gate itself), `config.toml`, `guards.py`, `CLAUDE.md`, hooks, settings, `merge_rules.py`, `tester.py`, workflows (`workflow_sensitive`), and a PR that also touches one of them.
- The approver's rule (`KIND_RULES["approval-tightening"]`): approve ONLY if every gate still holds in every case; unsure = REJECT = the owner's card as before.
- The KEEP text of CLAUDE.md ('Owner load') says it in words; that edit is the owner script `tools/owner_scripts/3596_merge_system_keep.py` (an agent never edits CLAUDE.md). The code rule applies when this PR merges; the wording follows when the owner runs the script (to-do card: `python3 tools/owner_run.py`, done check: `grep -c '#3596' CLAUDE.md` is 1).

## Fewer merge-OK asks (#3596)
- Cards per day by class, and cards asked again because the head moved: `python3 tools/runner/owner_card_stats.py [days]` (numbers only; test `test_owner_card_stats.py`).
- A yes carries to a new head when main was merged in and the PR's OWN diff is the same (`mechsync.pr_diff_unchanged`; main may change other lines, even of the same files), also when a worker or resolver session
  made the merge (`merge_ok.auto_carry`, read at the gate and before a card is posted; one try per head). The way from the asked head must be clean merges of main only (`only_clean_merges`: every first-parent commit is a
  two-parent merge whose tree is exactly git's own merge, second parent already in main): a plain commit, a hand-edited or conflict-resolved merge, a merge of another branch, any extra PR line, a new or removed file,
  or unreadable git = a new head = a new card. Test: `test_hold_forward.py`.
- The cards left for the day are ONE table in the owner round (`python3 tools/runner/owner_cards.py table`; a row per PR and a table id, one digit per row: 1 approve, 2 not now; `owner_cards.py answer <table id> "1,2,1" --quote "..."` records each row, only while the list still has the id he saw, through the inspector's chat path). Test: `test_owner_table.py`.

## Three kinds go to the Opus approver first (#3049)
Owner decision, 8 Dec 2026: three kinds of PR are no longer owner cards. The separate Opus approver (#1607, effort medium or higher, on the exact head) decides, and the owner gets ONE plain notice
after the merge that he can override (an override is a new issue; the Sunday round lists it). Code: `approver.relaxed_kinds` / `approver.approver_first`, `merge_rules.approver_first_refusal`. Test: `tools/runner/test_approver_kinds.py`.
1. **protected-neutral**: a PR that touches the shared console file `tools/console/console_part.js` (the whole file is protected, #3046) but whose patch touches no approval behaviour: no changed line or
   function context mentions questions, answers, merge, approval, owner, cards, receipts, sign-in, keys, gates, trust, labels, permissions; and no NEW network call or browser storage (also no new
   `.src =`, `.href =`, `window.open`, `location` change, or a loading tag such as `<img>` / `<script>`). Only this file:
   every other approval-rule file (merge.py, owner_q.py, qwin.py, console_mirror.py, approver.py, runner.py, config.toml, hooks, CLAUDE.md, ...) is still an owner card, whatever the patch.
2. **slack-notify**: a code change (plain modification) of the Slack and notification tools (`owner_areas.SENDS`) that adds no new kind of outward send: no new URL, network or process call, import, send-like function,
   channel or recipient, secret-looking text, and no removed redaction, rate limit or guard. A new send file, a rename or a delete is still a card.
3. **owner-scripts**: a code change of the owner scripts, their registry and their runner (`owner_areas.OWNER_SCRIPTS`; a new script file is allowed): no delete (also `-X DELETE`, `branch -D`, `--delete`, `rmdir`), force push (also a `+branch` refspec), CLAUDE.md or settings edit, secret, money, privacy,
   merge call, no registry `"kind": "agent"`, and no removed `--check`, backup, undo, `exit(2)` or registry reason. Only the owner still runs the scripts.
Kind 1 is deliberately ONE file. #3046 also judged `config.toml` (PR 2992) as no change to approvals, but it holds the approval settings (owner login, trust, merge place), so a patch-text check cannot tell safely;
a second file is added only by a new issue with its own test. A PR that ALSO touches a rule or settings file (`merge_rules.RULE_PATHS`: FLOW.md, `.claude/settings`, permissions, hooks, merge_rules.py, tester.py) is never moved: it keeps its old answer.
Kind 3 needs `"kind": "owner-only"` on every NEW registry entry (`owner_run.py` reads an entry with no kind as agent-run). No card while the approver works: `runner._merge_ok_wait` and `merge_ok_sweep` hold such a PR
(`APPROVER_FIRST`) and post the owner card only when `APPROVER_STUCK` says the approver rejected, never started or never answered. All four skips (also `mergegap.tier_r_step` and `held_merge_ok`) use the
one check `runner.approver_first_stuck`: a head with no approver code of this runner (moved after the lane, a cloud or manual PR, a failed file read) gets the approver started there, and if there is still no code
it counts as "never started" (the card and the 2 h alarm), never a silent wait. Tests: `test_approver_first_wait.py`, `test_mergegap.py`.
These stayed owner cards in #3049 (the list is narrower since #3295, see the last section): money, secrets, the kid's privacy, irreversible deletes, settings and permissions, instruction files, real changes to the approval rules, hardware, stable release, force push
or bypassing checks, workflow permissions, the repo cutover, `keep-owner`, anything unreadable. A keyword-named file (a script called `..._secret...`) is still a card.
Approver-first: for these kinds a review alone (the no-card rule) never merges; only the approver's APPROVE for the exact head does. Its task carries the kind's own rule (`approver.KIND_RULES`) and says REJECT when unsure;
REJECT, no start or no answer = the usual one owner card. The notice names the kind (`approver.notice_text`). The floor is a patch-text check, so a doubtful change falls back to the owner, never the other way.

## What the owner sees
- Every owner merge card says in plain Hebrew why it is his (`אצלך כי: ...`, `merge_ok.card_reason`).
- Every owner script card says why the script gate could not run it (`script_gate.todo_title`).
- Daily count in the nightly health report: `AUTO-MERGE: auto-merged N, approver-first N, owner cards N (24 h)`; the health score has the 7-day counts.
- Dry run on any PR: `python3 tools/runner/automerge_dry.py <pr> ...` (changes nothing).

Limit: the review log lives on the runner's machine; with `merge_where = "actions"` the merge workflow cannot read it, so the runner's own gate applies.

## An issue that needs the owner's merge-OK (#2837; since #5299 `keep-owner` goes to the approver, kind `held`)
An issue that requires the owner's merge-OK in its own words carries the label `keep-owner`. The merge guard carries that label from the issue to
its PR (`runner.effective_labels`), so `merge_rules.owner_reason` returns "labelled keep-owner" and the no-card rule (#1910/#2018) does not merge it:
only the merge-OK card of the exact head opens it. A Tier R PR whose issue also has an owner question (any state of its gate) is not merged by the
no-card rule either: an answer to a different question is never the merge approval, only the merge-OK card of this head is.

## The owner's merge OK: four kinds only (#3295)
Owner decision, 10 Dec 2026 ("yes, reduce the approval"). The owner's merge OK (the card) stays ONLY for: money or paid limits, secrets / keys / logins, irreversible deletes, and the merge system itself
(the approval rules, the merge gate, the approver, `.claude/hooks`, `.claude/settings` / permissions, `merge_rules.py` / `tester.py`, CLAUDE.md and the workflows that touch secrets, permissions or the merge gate), so agents cannot loosen their own checks.
Also still his: the label `keep-owner` (his own mark) and a file list nobody can read (nothing can be judged).
Everything else goes to the separate Opus approver (#1607) on the exact head, with ONE notice after the merge that he can override (an override is a new issue; the weekly round lists it):
`privacy` (kid-privacy-named files: playlog, scrub, ...), `working-rules` (FLOW.md), `stable-release`, `hardware`, `outward-sends`, `cutover` (the three-repos tools), and every owner-script change the plain kind 3 floor does not clear.
Code: `approver.moved_kinds` (by path), `approver.approver_kinds` / `approver_first`, `approver.KIND_RULES` (the approver's rule per kind, REJECT when unsure), `runner.tier_r_path` (these paths still carry the Tier R label so the approver machinery handles them).
Open merge cards of these kinds are retired by `merge_ok.retire_stale(rerouted=merge_ok.approver_working)` (the watchdog's `owner_q.retire_merge_ok`) once the approver works on the head; a REJECT or an approver that never started
keeps / posts the one owner card as before. Unchanged: the rules about what agents may do themselves (external posts, owner-run scripts: `script_gate.py`, CLAUDE.md owner-load). Any CLAUDE.md line goes to the owner as a ready script.
Test: `tools/runner/test_owner_four_kinds.py` (a test per kept kind and per removed kind, the notice, the re-route).

## Tier R exception (#1945)
Tier R exception (#1945): a `.github/workflows/*.yml` diff that changes ONLY `timeout-minutes` values and retry/attempt caps (numbers; no other changed line, new step, secret, trigger or permission, no file outside the workflows; a cap only removed does not count) is not owner-merge; it still needs the review PASS (`runner.caps_only_patch`).
