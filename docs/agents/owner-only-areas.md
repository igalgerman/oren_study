# Owner-only areas and the auto-merge rule (#2644, #5299)

## The rule (#5299, owner 24 Dec 2026)
The owner gives no merge OK: the Opus approver decides every merge, the merge and approval machinery included, EXCEPT the fixed list below. Review and CI stay, and nothing merges without them.
His words: "The biggest delay is waiting for your merge OK ... i dont want the oks..".

### What still asks the owner (one merge card)
1. The command guard and hooks (`.claude/hooks/`, and the git pre-push hook in `.githooks/`, #6493).
2. Claude settings and permission files (`merge_rules.RULE_PATHS`).
3. Who counts as the owner: trust.py, ghauth.py (the GitHub sign-in), manager_answer.py (what the manager may approve alone), and the `owner_login` / `bot_logins` / `trust_since` lines of a runner config (also when the patch cannot rule them out).
4. The gates that let agents run scripts: script_gate.py, wording_gate.py, pc_setting.py, owner_run.py, owner_apply.py and owner_apply_allow.json.
5. Secrets or money, judged by what the change does, not by the file name: the approver reads the change and writes the line `OWNER-CARD: secret-or-money` only if it really reads, shows, sends or stores a secret or changes a paid limit.
   The scan for secret-looking text stays: such an added line in a money or secret-named file is his without the approver.
6. A file list GitHub cannot give in full.
7. A head the approver approved after the owner's own 'no' to an older version (#5685): only he can lift his 'no'.
8. A PR whose task text says it `merges only with the owner's own recorded answer` (#6529; also without `own` / `recorded`, or with `yes`), whatever files it changes. Write exactly these words: `merge_ok.TASK_GATE_RE` reads them.
   The merge card is tied to the head and only his yes on it opens the merge: no review question, approver approval or standing chat approval stands in, and no approver is started. A reviewer's PURPLE on such a PR,
   whatever its wording, does not park the run: it goes on to the tester, and once the checks (and `TEST: PASS` for T2+) are green the merge card shows the reviewer's own question. Only a plain 'merge this PR?' is not also asked as a review question. New work = a new head = a new card; a head where only main was merged in keeps his yes (#3596). Test: `test_6529_task_gate_card.py`.

A rename counts by its old and its new path. Code: `approver.needs_owner` (`APPROVAL_PATHS`, `merge_rules.RULE_PATHS`, `trust_config`) and `merge_ok.card_allowed`, the one rule of every merge card.
Actual spending, logins and deletes that cannot be undone are not merges and still ask him.

### No way past his answer (#6493)
- One source: the merge wait, the merge guard and `owner_q.py gate --pr` read `approver.needs_owner` over the full file list (`merge.his_reason`), not only a label. A change of his (points 1-4, a real secret, a cut list) is refused without his recorded answer
  on the card of its head, also with no label and no card; the card is made at the refusal. No review, approver or other rule opens it. A failed read is tried again, never a merge.
- His standing chat approval for named tasks (`qwin.py chat-standing`) never opens such a PR, nor one that changes who approves (a merge-system file, or an approval, trust, merge, cap or money setting: `approver.card_only`).
  For any other change it counts only while no merge card is up for the PR, and only an entry with its question and end date (7 days), whose tasks are all still open (`merge_ok._standing`).
- An answer to an older card counts when only main was merged in since.
- Every merge his answer opened gets one PR line, `OWNER-GATE: ...`: which record and when, none of his words (`merge_ok.record_line`).
- Once a day `owner_merge_audit.py` (watchdog) judges the merged PRs again by the same rule and reads the answer record itself: one of his with no record is an `OWNER-MERGE` alarm to the orchestrator. Test: `test_6493_owner_gate.py`.

### The manager approves alone (owner, 30 Dec 2026; OFF until root writes its switch file)
`manager_answer.py`: the owner's manager, a separate Linux user, may approve a PR on this list that gives agents no more power. The factory reads that from the parsed code before and after: only comments or layout of a python file of `APPROVAL_PATHS`
changed, or only what the reminder functions of `owner_run.py` (`REPORT`) list and say. A separate check of the head must also answer "power: no", with an Opus review PASS and green CI as before.
Anything unclear, over the daily cap, held by a label of the task (`owner-merge`, `keep-owner`, `no-automerge`), with a card already up or with an open question of the task = his card. The card of such a PR waits at most 20 minutes for the manager, for at most three heads.
It is never written as his answer: the PR line is `MANAGER-GATE: ...`. Settings, the merge system, the manager's own rules, secrets, money, privacy and deletes are never the manager's. Off: `"enabled": false` in `/etc/factory-manager/switch.json`. Test: `test_manager_answer.py`.
A file path of the PR's own files in an added line no longer counts as a secret-looking text (`approver._no_paths`): such a PR goes to the approver.

### Everything else
- The approver decides it. This includes CLAUDE.md and FLOW.md, merge_rules.py, tester.py, deletes git can restore, workflows, a money or secret word in a file name, privacy files, stable release, hardware,
  outward sends (Slack, owner push, Dot delivery), the three-repos cutover, owner scripts, a loosened gate, force push or bypassing checks, and the labels `keep-owner` / `owner-merge` / `no-automerge` (they ask for a careful look, not for him).
- An approver REJECT goes back to the worker as a fix (`merge_ok.reject_to_fix`).
- A silent approver is started once more; after a second silence, or a start refused by the run cap, it is asked again 6 h later (`merge.APPROVER_AGAIN_H`). No card.
- Open cards that are no longer his are closed by the retire pass (`merge_ok.not_owners`).

### Why the #4788 order did not cover this
#4788 (19 Dec) moved the merge system to the approver and nothing else. Cards stayed for money and secret words in file names, deletes, settings, CLAUDE.md, workflows, rule files and the `keep-owner` label,
and an approver that rejected or stayed silent also made a card. GitHub asks for no owner approval: branch protection of `main` has one required check, `tests`, and the repository has no rulesets.

## When a PR merges by itself
1. CI is green (and `TEST: PASS` for T2+).
2. An **Opus, effort medium or higher** review gave PASS / PASS-NOTES on the **current head**. Model and effort are read from the review log
   (`tools/runner/review_log.py`, `.runs/review_log.jsonl`: every review and re-review writes model + effort + head), never assumed.
3. It touches nothing on the fixed list and no file of an approver kind.

A review that was not an Opus medium+ run on the head (docs-only Sonnet review, canary, unlogged, an old head) does not count. Then a separate
**Opus approver** (`approver.py`, #1607; it logs model + effort too) does a merge check first: the diff matches the issue, nothing on the fixed list, review
verdict and CI ok. It merges only if the approver approves; otherwise it goes back to the worker.

## The command guard (#5449, owner 24 Dec 2026)
Agents may change `.claude/hooks/guard.py` and its tests by a reviewed change. It is an agent PR of its own task that needs ALL of: `tools/runner/test_guard_dangerous.py` and `tools/runner/test_guard.py` green, the change made on Opus with
effort high, and an independent Opus review with effort high. Edit the file with the edit tool. Dropping or weakening a row of the dangerous-commands test, or a refused row (`BLOCK`, `BYPASS`) of `test_guard.py`, is not covered: that goes to the owner. So do the settings, permissions and the other hooks.
A refusal by the guard stays final: changing the guard is never a way round a block of the task at hand. The merge code still asks the owner for the merge OK of a `.claude/hooks` file (the fixed list above).

## The merge system goes to the Opus approver (#4806, owner 19 Dec 2026)
Owner's words: "i want faster and less approver for me.. the factory should go without me". The separate Opus approver decides the merge system
as the moved kind `merge-system` (`approver.MERGE_SYSTEM`, `approver.moved_kinds`; every other non-test `*_gate.py` in tools/runner too). The approver must APPROVE the exact head: a review alone never merges it. The owner gets the usual notice after the merge
(he can undo it with a new issue). The kind covers merge_rules.py, tester.py, merge.py, merge_ok.py, approver.py, test_approver.py, test_merge_ok.py, owner_q.py, qwin.py, runner_ownerok.py, console_mirror.py, `tools/console/console_part.js`,
game_runner_config.toml, guards.py and test_no_gh_bypass.py. Not on the list (#5713): runner.py and config.toml, see the next section. The approver's rule (`KIND_RULES["merge-system"]`): REJECT with `OWNER-ONLY: yes` if the change adds a way to merge without a review PASS or its APPROVE,
answers for the owner, changes who counts as the owner, narrows the fixed list, or deletes what cannot be brought back.
Approver carry (#4806): if the approver APPROVEs head H and a later head only merged main (`mechsync.only_main_moved`: the PR's own diff is the same), the APPROVE carries to the new head
(`approver.carried_from`, `runner._approver_carried`). No new approver run starts and CI still runs on the new head. Each carry writes one `approver_carry` row in `review_log.jsonl`.
Tests: `test_approver.py`, `test_approver_kinds.py`, `test_owner_four_kinds.py`, `test_comment_only.py`, `test_5299_no_merge_card.py`.

## runner.py and config.toml are off the approver list (#5713, owner 24 Dec 2026)
The merge gate is in `tools/runner/merge.py`, which stays on the list. `test_approver.py` (`gate_in_runner`) fails when a merge or arm call, or a gate name, is back in `runner.py`.
A PR that changes only these two files needs what any PR needs: an Opus review PASS on its head (effort high, `approver.REVIEW_HIGH`) and green CI, no approver run.
One part of `config.toml` stays with the approver, read from the patch (`approver.config_sensitive`): a change of a setting that approves, trusts, merges, caps or pays (`RE_CONFIG_KEEP`: owner_*, bot_logins, merge_*, *_limit,
budget, credit tables, [stuck], [providers] ...). When the patch does not tell, it goes to the approver too: no patch, a delete or rename, a changed table header, a line inside a longer list, a setting whose table the patch does not show.
The `owner_login` / `bot_logins` / `trust_since` lines are the owner's (fixed list, point 3).

## Kinds the approver judges
Each kind has its own rule in the approver's task (`approver.KIND_RULES`, REJECT when unsure; such a REJECT stands even with every CHECKS line ok, #5927) and its own name in the notice (`approver.notice_text`).
Approver-first: for these kinds a review alone (the no-card rule) never merges; only the approver's APPROVE for the exact head does (`approver.approver_first`, `merge_rules.approver_first_refusal`, `runner.tier_r_path` keeps the Tier R label on them).
- By path (`approver.moved_kinds`): `privacy` (playlog, scrub, ...), `working-rules` (FLOW.md, CLAUDE.md), `stable-release`, `hardware`, `outward-sends`, `cutover`, `owner-scripts`, `workflow` (secrets, permissions or merge calls, `workflow_sensitive`), `merge-system`.
- By name or mark: `secrets-or-money` (a money or secret word in a file name), `sensitive-file-name` (#6193: only in a test, scenario or document with no secret-looking added line), `owner-label` (`keep-owner`), `reversible-delete`.
- A narrower floor read from the patch (#3049, #3596; `approver.relaxed_kinds`, test `test_approver_kinds.py`):
  1. **protected-neutral**: the shared console file `tools/console/console_part.js` with no changed line or function context about questions, answers, merge, approval, owner, cards, receipts, sign-in, keys, gates, trust, labels or permissions, and no NEW network call or browser storage.
  2. **slack-notify**: a plain modification of the Slack and notification tools (`owner_areas.SENDS`) with no new kind of outward send and no removed redaction, rate limit or guard.
  3. **owner-scripts**: owner scripts, their registry and runner: no delete, force push, CLAUDE.md or settings edit, secret, money, privacy, merge call or registry `"kind": "agent"`, and no removed `--check`, backup, undo, `exit(2)` or registry reason. Every NEW registry entry needs `"kind": "owner-only"`. Only the owner still runs the scripts.
  4. **approval-tightening**: a merge-system change that only ADDS lines and loosens nothing, or edits its tests without removing an `assert`.
- A comment-only change (`approver.comment_only`) of a code file needs no approver kind for its path. `oren2/tests/budget.*` is the game tests' time budget, not money.

No card while the approver works: `runner._merge_ok_wait` and `merge_ok_sweep` hold such a PR, and the one check `runner.approver_first_stuck` starts the approver for a head with no approver code of this runner.
A `FIX pre-check` that only says `CI check failed` hides no earlier PASS once that head's checks are green.

## His 'no' and his questions
#5685: his 'no' to one option of a design question keeps the merge gate CLOSED. When the PR's own work changed after that 'no' (not only merges of main) and the approver approved the new head, the same check answers "approved after his no":
that head gets one owner card; the gate opens on his yes to it (or, as before, on a later yes or picked option of his (#5701: never other free text) to another question gated on the issue). A failed read decides nothing: no new card, and an open card stays. While another question of the task is open, or he said 'not now' on that head's card, no card is asked (`merge_ok.changed_after_no`). Test: `test_5685_after_no.py`.
A Tier R PR whose issue also has an owner question (any state of its gate) is not merged by the no-card rule: an answer to a different question is never the merge approval.

## What the owner sees
- Every owner merge card says in plain Hebrew why it is his (`אצלך כי: ...`, `merge_ok.card_reason`).
- Every owner script card says why the script gate could not run it (`script_gate.todo_title`).
- The owner's cards as ONE short list, one plain Hebrew sentence each (the owner-round skill calls it): `python3 tools/runner/owner_cards.py list`. A label alone never puts a PR on it. The 7-day audit: `python3 tools/runner/owner_cards.py audit [days]`.
- Daily count in the nightly health report: `AUTO-MERGE: auto-merged N, approver-first N, owner cards N (24 h)`; the health score has the 7-day counts.
- Dry run on any PR: `python3 tools/runner/automerge_dry.py <pr> ...` (changes nothing).

Limit: the review log lives on the runner's machine. The runner merges, so its own gate reads it; the disarm sweep of `merge.yml` runs on GitHub, cannot read it and does not ask which model reviewed (#5694).

## Fewer merge-OK asks (#3596)
- Cards per day by class, and cards asked again because the head moved: `python3 tools/runner/owner_card_stats.py [days]` (numbers only; test `test_owner_card_stats.py`).
- A yes carries to a new head when main was merged in and the PR's OWN diff is the same (`mechsync.pr_diff_unchanged`; main may change other lines, even of the same files), also when a worker or resolver session
  made the merge (`merge_ok.auto_carry`, read at the gate and before a card is posted; one try per head). The way from the asked head must be clean merges of main only (`only_clean_merges`: every first-parent commit is a
  two-parent merge whose tree is git's own merge, second parent already in main, or what `mechsync.sync` adds, #5149: a difference or conflict only in the built files and `budget.txt` (or in a list file of `mechsync.LIST_FILES`, holding exactly what the keep-both script `resolve_list` makes, #5281), or a one-parent rebuild commit of those files only): any other plain commit, a hand-edited or conflict-resolved merge, a merge of another branch, any extra PR line, a new or removed file,
  or unreadable git = a new head = a new card. Test: `test_hold_forward.py`.
- The cards left for the day are ONE table in the owner round (`python3 tools/runner/owner_cards.py table`; a row per PR and a table id, one digit per row: 1 approve, 2 not now; `owner_cards.py answer <table id> "1,2,1" --quote "..."` records each row, only while the list still has the id he saw, through the inspector's chat path). Test: `test_owner_table.py`.

## Tier R exception (#1945)
Tier R exception (#1945): a `.github/workflows/*.yml` diff that changes ONLY `timeout-minutes` values and retry/attempt caps (numbers; no other changed line, new step, secret, trigger or permission, no file outside the workflows; a cap only removed does not count) is not owner-merge; it still needs the review PASS (`runner.caps_only_patch`).
