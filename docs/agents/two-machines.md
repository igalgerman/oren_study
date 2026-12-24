# After the move: the PC window, what stays, what does not work yet (#5327, part of #5303)

The move is `python3 tools/move/switch.py to NAME`, the way back is `switch.py back` (#5326; settings: the top of `tools/move/switch.py`).
Nothing here was tried on a real second machine: there is none yet. All tests use fakes.

## What the PC window shows
`tools/herdr/factory-board/away_view.py` runs on the PC while the factory is away. Every minute it asks the other machine over the `switch` link (read only) and writes:
- `.runs/board.json` and `.runs/panel/board.json`: the board view shows that machine's board.
- `.runs/away_view/`: the oren-lanes pane shows that machine's lanes, queue, PRs and questions. Its Mode button is hidden (it would change nothing there).

With the link down both show one line with the time of the last data and no numbers. They do the same when the link is up but that machine stopped writing for 10 min.
`switch.py to` starts it; after a restart of the PC the heartbeat check starts it (every 5 min); it ends by itself after `back`. By hand: `python3 tools/herdr/factory-board/away_view.py --loop`. Log: `.runs/away_view.log`.

## What stays on the PC
| What | Why |
|---|---|
| Playing the game | the kid plays in the PC's browser |
| Device and browser tools (checks on a real phone or tablet, the owner's own browser, herdr-app and its board) | they drive things plugged into or open on the PC |
| Owner scripts that change the PC (kind `pc-setting` and any that edits a PC setting, task or herdr) | the setting is on the PC |
| The private play log (`~/.oren/playlog`) and its read key | the kid's privacy (#786, #5303): never copied, never set up on the other machine |
| Every job that reads the play log: the daily archive (`nightly.playlog_if_due`), the play review (`play-review` skill, `game_retro.py`), the game health checks and their weekly run (`game_health*.py`), the parent digest (`tools/parent_digest.py`) | they need the log. The watchdog that starts them is off on the PC, so **they do not run by themselves after the move**; on the other machine they have no key and may log a failure. By hand on the PC: `python3 tools/playlog.py day <date>` |
| Desktop popups and sounds (herdr's blocked and done sounds) | they are the PC's desktop. `recover.py` sets them up and starts nothing on the PC while away; whether herdr plays them for sessions on the other machine is untested |

## What does not work after the first move
- **Codex** (#5324): the code runs on Linux, but it was never tried on a real machine, and it stays off there (`providers.for_machine`) until the owner's setup made the Codex user and its settings file (`codex.md`, "On Linux"). Until then: no Codex worker, reviewer, tester, automatic Codex pass or Codex owner task.
- **Messages between the two machines** (#5322): the code is merged, but it needs `open` and `sessions` settings and was never tried on a real link. Count on none: a Claude session on the PC cannot reach a role on the other machine, and the other way round.
- **Jobs that need one of these:** every job above marked Codex; any hand-off from a session on the PC (an owner task started there, a result sent back by `msg.py`).
- **Running two machines side by side** (#5323, #5325): not built.
- **The PC's checkout and installed board view are not updated** while away (the watchdog did that). After a change to the board: `git pull`, then `sh tools/herdr/factory-board/install.sh`.

## Owner questions and one-command owner actions after the move
- **Questions** are asked by the factory on the other machine: the pinned GitHub issue as today, and the console card **only if `~/.oren/console.json` is set up there** (the move copies no key). The board's question rows and dialog open the console from the PC's browser as today.
- **Answering:** on the console card (the watchdog there pulls the answer), or in the chat with the inspector, which now runs on the other machine: open its terminal there. The inspector-chat answer check on Linux is untested.
- **One-command owner actions** (`python3 tools/owner_run.py --cmd <id>`): run it in a terminal on the machine where the factory is, not on the PC. A command copied from the board is for that machine. Exception: scripts that change the PC run on the PC.
- **Not yet:** there is no way to run a command on the other machine from the board or the console with one tap. Owner to-do "done" checks that look for a file in the PC's private folder do not see it from there.

## First day: everything still untested
Before the switch:
- [ ] `bash tools/setup/setup.sh --check` on the other machine shows nothing MISSING.
- [ ] Claude there has the permission mode and rules, the phone push and the user instructions: on the PC run `python3 tools/owner_scripts/5514_claude_user.py --check`, then without `--check` (backup there; `--undo` puts it back). Agents do not write these settings.
- [ ] The first-start dialogs are answered there (`setup.sh --check` names each one that is open, with its one step): login and theme, folder trust for `~/factory`, remote control, the warning of the permission mode.
- [ ] Logins and keys put there by hand (the move copies none; `setup.sh --check` names what is missing): `gh`, Claude, the App key, `~/.oren/console.json`, the private names list, the Slack tokens, the backup settings.
- [ ] Both clocks are right (a wrong clock makes the board look old or current when it is not).
- [ ] `[machines.<name>] switch = [...]` works from the PC without a password prompt: `switch.py to <name> --check` says `ready`.
- [ ] **Try one owner task by hand on the other machine** and see it report back.
- [ ] The daily backup runs on the other machine before it becomes the only home.
- [ ] Codex, if wanted there: the setup of `codex.md` "On Linux", then `codex_launch.py check` says PASS and `codex_task.py dry` passes.

Right after the switch:
- [ ] Each role (orchestrator, inbox, inspector, executor) runs a command with no prompt: ask it for `git status` and see it answer by itself.
- [ ] One phone push arrives: ask the orchestrator to send one test push, and see it on the phone.
- [ ] The board and the oren-lanes pane on the PC show the other machine; the header age moves.
- [ ] Cut the link (turn the network off for a minute): both show the time of the last data. Turn it on: they recover.
- [ ] Restart the PC: nothing starts there, and within 5 min the board shows the other machine again.
- [ ] Restart the other machine: the factory starts by itself.
- [ ] One issue goes start to merge there (worker, review, merge).
- [ ] One owner question is asked and answered; one `owner_run.py --cmd` action is run there.
- [ ] Phone push and Slack messages arrive; the alarm for a down server or an expired login.
- [ ] Idle worker windows may stay open on the PC after the move: close them. A freeze the owner set himself is lifted by the move.
- [ ] **Try the way back:** `switch.py back`, then check the factory runs on the PC and not there. With the other machine unreachable, read what `back` asks before using `--target-is-off`.
