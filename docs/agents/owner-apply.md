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
Settings/permissions files, edits to CLAUDE.md/FLOW.md/HOWTO.md, anything that needs his credentials or logins (Cloudflare dashboard token, `gh secret`, prompts for secrets), spend above caps, force pushes. A script with such text is refused even when listed; the test `tools/runner/test_owner_apply.py` covers it.

## Refusal, audit
Unknown kind, failed check, missing approval or a hard stop: nothing runs, one owner to-do item is filed. Every run or refusal is one row in `owner_apply/audit.jsonl` (private, never in the repo); `owner_apply.py summary` prints the daily one-liner. A run posts one line: the script's own last output (what changed, backup, undo).

## A changed list needs his word again
His gate on #2025 stays OPEN after his first answer, so an open gate is only the FIRST word (the tick records that digest). If a later PR changes the allow-list, the digest differs: the tick runs nothing and files one owner to-do item a day with the new digest. He confirms with `owner_apply.py approve --digest <the 12 characters>`. Test: `test_owner_apply.py` (gate open, list widened, tick runs nothing).
