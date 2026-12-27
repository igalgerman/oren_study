# What reaches the owner, and the self-managed switch (#5487)

## What reached him, 16-23 Dec 2026 (counted on GitHub)
318 question cards, about 40 a day. 291 were merge-OK cards, 27 other questions. The rule of a merge card is read from the PR's files **with today's rules** (137 PRs), so it says what would still send it, not what sent it then.

| Kind | Rule that sent it | Decision |
|---|---|---|
| merge card, PR the Opus approver decides today (75 of 137) | the merge-system / owner-area card, before #3295 and #4788 | already automated: the approver decides |
| merge card: a file named for secrets, keys, logins or money (27) | `approver.needs_owner`, `keep_word_path` | his: keys and money |
| merge card: the approval rules change (10) | `approver.needs_owner`, `approval_path`, the explicit agent-power gates | his: permissions |
| merge card: a file is deleted (6) | `approver.needs_owner`, "deletes a file" | **automated by the switch**: git restores it, so the Opus approver decides |
| merge card: labelled owner-merge / no-automerge (7) | the label | his while the label is on; the agents add it only for the kinds in this table that stay his |
| merge card: settings or workflow secrets and permissions (2) | `merge_rules.RULE_PATHS`, `workflow_sensitive` | his: settings and permissions |
| merge card: file list unreadable (2), no reason today (8) | read failure / an older rule | nothing to change: today's rules do not send them |
| question cards (27) | `owner_q.py ask --keep <kind>` | money, secret, privacy, delete, account-click, settings: his. `judgment` and `merge-system`: **automated by the switch** (refused; the agents take the recommended option) |
| owner scripts (registry kind `owner-only`) | hard stops: settings, secret, privacy, delete, gate | his, one command each |
| wording change to an instruction file | `wording_gate.py`: his chat yes (#4112) | **automated by the switch**: the Opus approval is enough |
| merge card: a wording change of CLAUDE.md / FLOW.md, or an owner script that makes one | `approver.needs_owner`, the owner-scripts kind rule | **automated by the switch**: the Opus approver decides (kinds `instruction-wording`, `instruction-script`); a CLAUDE.md / FLOW.md changed line with an owner-only word (`wording_gate.OWNER_ONLY`: permission, spending...) stays the owner's (#5655), except the phrase "no brake bypass" that the old lines have too (#6000); a verdict from before the switch is judged again once and its card retired |
| to-do steps (backup key, Drive setup, server order, scripts, guard command) | `owner_todo` | his only for his login (Drive), a key (backup), money (server order) and settings (guard command, scripts) |
| pushes: new to-do item at once, merge list 4 times a day, daily reminder, Sunday summary | `owner_todo.tick`, `merge_ok_slots` | **automated by the switch**: a new card or step rings his phone once, at once (owner, 27 Dec); one reminder a day at 09:00 Israel lists what is still open |

## The switch: one proposal, one command
`python tools/owner_run.py --only 5487` (script `tools/owner_scripts/5487_self_managed.py`; `--check` dry run, `--undo`). Until he runs it nothing in the table marked "by the switch" changes. No card is held for a round (owner, 27 Dec: `owner-auto.md`).

While the switch is on (#5654): a new step rings once (`owner_todo.tick`); a new card rings when it is made, and gets the 10-minute notice too only when asked with `--urgent`; the 09:00 text counts every open item, the open non-urgent question cards too (on Sunday it also counts those cards and lists the open merge cards).

The plain wording of the rules is #5488.

## Daily count and alarm (#5487, #5723)
`tools/runner/owner_count.py` keeps ONE number per Israel day (on without the switch). Each ask counts once: a question card, a question added to an open card (#5721), a merge card, a to-do step, an owner script (the card or `owner_run.py --cmd`), a login request, and a chat line that needs him (a role's `NEEDS OWNER` / `NEEDS YOU` ask, task or alarm through `msg.py`). A chat line and a card or step about the same issue on the same day are one ask. Words a session types straight into its own chat are not seen by code and are not counted.

Above `owner_asks_day_max` (config, 1) one `OWNER-ASKS-HIGH` alarm a day goes to the agents, never to the owner. It lists each ask outside the owner-only kinds (money, secret or login, privacy, irreversible delete, account click, settings or permissions) as a fault to fix; a fault that comes later the same day repeats that alarm with the longer list. Counting only: no ask is blocked or allowed differently. See the counts: `python3 tools/runner/owner_count.py`.

Target: at most one ask a day. `ask_ledger.py` tracks the opposite direction (his own asks).
