# Owner scripts run by themselves (#2025)

`tools/runner/owner_apply.py` runs a script from `tools/owner_scripts/` with no owner action. The owner approves the **kinds** once, not each script.

## Allow-list
`tools/runner/owner_apply_allow.json`: kinds -> script names (game_checkout: 796, slack_channels: 2010, snapshots: 1951). Repo/GitHub settings, `config.local` keys and labels kinds are added there the same way, each by a reviewed PR.
The owner's word covers exactly this list (a digest, stored in the private `~/.oren/owner_apply/approved.json`). `owner_apply.py approve` records it only while `owner_q.py gate #2025` is OPEN. Any change to the list changes the digest, so the applier refuses until he approves again.

## It runs a script only when
on the list + list approved + source has `--check`, a backup and an Undo + no hard stop + its `--check` exits 0. A script is on main only after its PR passed the independent review and the runner merged it; the applier does not check that itself.

## Wiring
The watchdog's `todo_tick` calls `owner_apply.tick()`: every listed script that exists and has not run yet is applied, with no owner action, once the owner approved the list (before that the tick is quiet). A refusal is retried, and its to-do item filed, at most once a day.

## Hard stops (never automated; one owner to-do item with the ONE ready command, #3972)
Settings/permissions files, anything that needs his credentials or logins (Cloudflare dashboard token, `gh secret`, prompts for secrets), spend above caps, force pushes. (`owner_apply.py` also refuses a script that names CLAUDE.md/FLOW.md/HOWTO.md, with the self-managed switch off and on, `owner-asks.md`; by 'Self-managed' their wording needs an Opus review and a backup, not the owner.) A script with such text is refused even when listed; the test `tools/runner/test_owner_apply.py` covers it.

## Refusal, audit
Unknown kind, failed check, missing approval or a hard stop: nothing runs, one owner to-do item is filed. Every run or refusal is one row in `owner_apply/audit.jsonl` (private, never in the repo); `owner_apply.py summary` prints the daily one-liner. A run posts one line: the script's own last output (what changed, backup, undo).

## A changed list needs his word again
His gate on #2025 stays OPEN after his first answer, so an open gate is only the FIRST word (the tick records that digest). If a later PR changes the allow-list, the digest differs: the tick runs nothing and files one owner to-do item a day with the new digest. He confirms with `owner_apply.py approve --digest <the 12 characters>`. Test: `test_owner_apply.py` (gate open, list widened, tick runs nothing).

## Who runs an owner script (#3972, owner 13 Dec 2026)
- Agents run owner scripts themselves wherever the hard stops allow: once the script is on main the orchestrator runs `python tools/runner/script_gate.py run tools/owner_scripts/<name>.py <role>` (Opus approver first, #2422). A run with no flags that succeeds marks the script done. The 2 h `OWNER-RUN-PENDING` alarm is the backstop. A new script is registered `kind: agent` unless a hard stop keeps it his.
- His stays only what a hard stop keeps (a secret, money, privacy, irreversible delete, force push, settings) or what the gate refuses (today also CLAUDE.md, #5487). He gets ONE ready command, never manual steps: `python tools/owner_run.py --cmd <id>` prints it and copies it to his clipboard (it refuses a script the agents run). To-do cards carry the same command (`owner_run.py --only <id>`: check first, one backup folder, undo). The command ends with `--yes` so it works when pasted in the chat, which has no keyboard (#5296); a secret, money, privacy, irreversible-delete, gate-refused or `waits` script (or one that needs such a script) gets no `--yes`, needs a terminal and asks its own question (#5968).
- How the gate judges (#5726, owner 24 Dec '3b'): the Opus approver judges what a script really does, not which words it holds. A word in a comment, message or name refuses nothing; the lines a word search flags go to the approver as a hint, and it reads such a script's source before even its `--check` runs. A script that really does a hard stop (`STOPS` in `script_gate.py`: a real secret, money, privacy, irreversible delete, permissions / Claude settings / the command guard / instruction files, force push, bypassing checks, stable release, live parent or kid action) is denied and stays the owner's card. Unchanged: a registry `owner-only` entry never reaches the approver; `--check`, backup, undo and strict flags are still required; unsure or a failed approver = owner card. Check with the real approver: `python3 tools/runner/test_script_gate.py --live`.
- `--ready` (#4113): his "check all, run the ready ones one by one" command: `python <repo>/tools/owner_run.py --ready`. It checks every pending script (a failed check only skips that script), skips held (registry status `blocked`, the note says what holds it: the script is refused in every mode and when run directly), already-done and failed-check ones with the reason, asks one y/N per ready script that says what it changes, stops at a failed apply, and ends with ONE table (script, result, what he still copies or does, undo) that is also saved outside the repo (path printed). A secret value is shown on screen only: the saved table never holds it. It needs a terminal, so agents cannot run it. A pending script whose own check says "Already done" is marked done by itself. Tests: `tools/test_owner_run_ready.py`.

## A step left after a merge (#1667)
A merged PR whose issue leaves a step only the owner can do needs one line `OWNER-ACTION: <step in plain words>` (optional `OWNER-SCRIPT: <path>`) in the PR body, the issue body or a comment, or the label `owner-action`. The watchdog (`tools/runner/owner_action.py`) turns it into ONE card in the owner to-do list plus one notice (key per issue, so no duplicates). No marker = no card.

## Wording-only instruction edits (#4112)
By CLAUDE.md 'Self-managed' a wording change needs an independent Opus review and a backup, not the owner's yes. The gate below still asks for his yes until the owner switches on his self-managed rules (#5487): report its refusal, never work round it. One narrow class an agent may run: `tools/runner/wording_gate.py run <script> <who> <issue>` (script prints its diff with `--diff`). Needs BOTH: an independent Opus approval of that exact diff, and the owner's chat yes carrying the diff code (first 8 chars of its sha256; the gate answer `yes <code>`). A changed diff needs both again. While the owner's self-managed rules are on (`owner-asks.md`, #5487) the approval alone is enough. The gate then applies that diff itself (`git apply` in the repo's working copy, all or nothing; #4120) and never runs the script without `--diff`, so the script's backup, commit, push or PR steps do not happen: the caller commits. A diff that does not fit the files changes nothing. Refused as owner-only (in doubt = refused): files other than instruction files, over 20 changed lines, any changed line about permissions, settings, keys/secrets, money/limits, the kid's privacy, deletes, force pushes, approvals or who may approve, and any change of meaning words or numbers (never/not/only/all/may/3...). `script_gate.py` still refuses a script that really changes CLAUDE.md (its approver denies it, #5726); only naming the file is no refusal. The rule text is applied by the owner script `4112_wording_gate_rule.py` (owner runs it; until then nothing changes).

Pending instruction-file scripts, classified (none is run by #4112; `script_gate.py` refuses a script that changes CLAUDE.md with the self-managed switch off and on, see `owner-asks.md`):
| script | class | reason |
|---|---|---|
| 2422 script_gate_rule | not wording | changes who may run scripts / who approves (and edits the user file outside the repo) |
| 2425 claude_privacy_wording | not wording | privacy section |
| 3290 claude_privacy_not_merge_reason | not wording | privacy and the owner's merge OK (approvals) |
| 3295 owner_load | not wording | changes the owner merge-OK rule (approvals) |
| 3596 merge_system_keep | not wording | changes which gate loosening is owner-only |
| 3972 owner_scripts_rule | not wording | changes who runs owner scripts; its rule is already in CLAUDE.md on main (stale entry, see #4108) |
| 2885 wake_rule_text | not wording | adds a new rule section (wake policy) to FLOW.md and role files: a new rule is not a rewording |
| talk_rule | not wording | adds a new rule line, also in files outside the repo (JARVES copies) |

## PC-setting class (#4119, owner yes 14 Dec 2026)
A second narrow class an agent may run through `script_gate.py` (same command, Opus approver first): registry `kind: "pc-setting"` with `scope`, a `reason` and the ONE thing it sets. It is an allowlist, not a source check: `tools/runner/pc_setting.py` pins THREE reviewed scripts under `tools/owner_scripts/` (3765, 2596, 1890) by the sha256 of the file content. Any other file, a fourth script or one changed byte is refused (a new pin = an owner-merge PR; `pc_setting.py` is on the approver's owner-only path list). In doubt = refused:
- `scope: runner-config` (+ `config_key`): 3765 and 2596, each sets one whole-number key of the local `tools/runner/config.local.toml`.
- `scope: own-task` (+ `task`): 1890, re-installs our own recover logon task (`OWN_TASKS` in `pc_setting.py`, the name is read from `recover.py`).
- The whole class is refused until the exact new rule sentence (`RULE_MARK`, from the owner script `4119_pc_setting_rule.py`) is in CLAUDE.md on main; a bare word like `pc-setting` is not enough.
- Never in the class, whatever the registry says: any script not pinned, keys and secrets, permissions, Claude settings, instruction text (`CLAUDE.md`), privacy, deletes, money or paid limits, force pushes. Instruction wording stays with `wording_gate.py` (#4112).
- The approver gets a stricter, class-specific prompt. A DENY is one owner card as before; its refusal mark is kept with the file hash and goes away only when the script content changes (an approval or a retry never clears it). This hash binding holds for every gate-refused script, kind `agent` too (#4196): a changed script is a new script and gets a fresh approver review. An old mark with no hash (made before #4119) is dropped only for the three pinned scripts, whose content was re-reviewed under #4119; other old marks stay, and an unreadable hash file keeps every mark. The registry entry is tracked, so adding or changing a `pc-setting` entry is an owner-merge PR (`approver.py` registry rule).
- Re-marked with a reason (#4119): 3765 (weekly usage stop), 2596 (local fast worker), 1890 (our logon recover task). Still owner-only: `reviews_to_plan` (money), 2456 and the rest of the list (Claude settings, instruction text, keys, deletes).
- The CLAUDE.md line used to say scripts that "change settings" are never auto-run. The owner script `4119_pc_setting_rule.py` (his command; it makes a PR he merges) says "Claude settings" and names the class; until it is merged the line still reads the old way.
