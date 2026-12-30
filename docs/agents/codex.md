# Codex tasks (#4087)

By hand: the owner's words ("run #n with Codex") start one task; before it, tell them the plan percent and after it the percent again. Automatic starts come only from the provider router, once the owner puts the worker step on `router` or `codex` (#5061, #6177, `providers.md`; `codex_task.py run --standing`, refused while the switch is off), and from a row of the owner's for the steps that ask a model once (#6180, "One model call" below).

This is the one exception to "code changes run online" (`FLOW.md`, `docs/roles/EXECUTOR.md`): only on the owner's word, one Codex task at a time runs on the factory's machine as its own separate user, and its PR gets the same review and merge.

On a Linux machine Codex is off (no pick, no usage reading) until its settings file is there: see "On Linux" below (#5324).

## Commands (on the PC, from the main checkout, with the python of `owner_python`)
| what | command |
|---|---|
| plan percent used now (no run) | `python tools/runner/codex_task.py usage` |
| run a task | `python tools/runner/codex_task.py run <issue> --model <m> --effort <e> --quote "<owner words>"` |
| fix the review's points (no new words once the task was approved) | `python tools/runner/codex_task.py fix <issue> --model <m> --effort <e>` |
| is the Codex user still set up | `python tools/runner/codex_launch.py check` (PASS or FAIL; no model call) |
| has it what a tester run needs (Linux, #6174) | `python tools/runner/codex_launch.py tools` (one PASS or FAIL line per piece; no model call) |
| a review or a tester run of a PR | the runner starts it (`codex_judge.py`), see "Reviews and tester runs" |

Model and effort are chosen for every run; there is no default. Models: what the owner's Codex offers (`codex` model picker). Efforts: low, medium, high, xhigh, max. One run at a time. A busy PC, a missing setup or a failed check = refused, nothing started. A run uses the owner's Codex plan: never start one without their words.

## Plan limits (#4152; the numbers: owner, 21 Dec 2026, #5061, `config.toml` `[providers.codex]`; readings: `[codex_limits]`)
1. **Approved once, fixes need no new OK.** The owner's words on `run` are recorded for the issue (a hash, in `.runs/codex/`); `fix` of that task needs no `--quote`. A new task still needs the owner's words.
2. **Hard stop for new tasks.** `run` is refused when the plan week is at `stop_pct` (75) or more, and says why.
3. **A task in the middle goes on to `limit_pct` (80), never above.** A run (fix runs too) is checked every `poll_s`; at 80% every process of the Codex user is ended, its unfinished work goes through the same checks to a draft PR (a fix run: to the branch `lane/<n>-saved`), and `RESULT: LIMIT` is reported. A `fix` is refused at 80% or more.
4. **A reading that stops updating stops the run (#4160).** During a run the poll also needs a fresh reading: a missing one, or one older than `max_age_min`, on two polls in a row ends every process of the Codex user as the 80% stop does, nothing is pushed, and `RESULT: FAILED stopped: ...` names the reason. One bad poll is no stop (a single failed read, or the run's first model call not written yet); Codex writes a new reading after every model call, so a working run keeps it fresh.

5. **The hour in a limit message holds (#6755).** When the message names one (`try again at 8:49 PM`, `try again in 2 hours`; read in the machine's own zone), no Codex run starts before it, by hand too; no later, shorter block replaces it. With no hour, the block time of a limit (`BLOCK_MIN`, 60 min) holds. A review, a test and a single call keep the named hour the same way. A fix run and a sampled start do not wait for it: Claude takes them at once.

A missing usage reading, or one older than `max_age_min` (180), is first refreshed by one tiny Codex ping (low effort, an empty folder, no repo; logged with the plan percent before and after, stat `ping`, #4613); if the ping fails or the reading stays old or unknown, the run is refused and says why.

**How to get a fresh reading (#4160).** The reading is the plan percent Codex itself writes into its session files after each model call (`token_count` lines): the owner's `~/.codex/sessions` (last 8 days) and the Codex user's own sessions; the newest one counts. `usage` only reads these files and never makes a reading. So after 3 h with no Codex use, and the ping failed: use Codex once (any small prompt, in the owner's Codex or `codex exec "say ok"`), then `python tools/runner/codex_task.py usage` shows the new percent and its time; then start the run again.

## Same rules as Claude
| Claude | Codex |
|---|---|
| `CLAUDE.md` | `AGENTS.md`, written from it into the run's folder; never committed |
| `.claude/skills` | copied to `.agents/skills` of the run's folder |
| `guard.py` and hooks (no merge, no push to main, no force) | Codex has no git, no key and no network to GitHub; every git and gh command the factory runs for it passes `guard.check`; git hooks are off in that worktree; `.github/`, `.githooks/`, `.claude/`, `CLAUDE.md` are refused |
| account connectors and plugins | off (`codex_launch.OFF`), web search off, user config ignored |
| worker prompt | `codex_task.prompt`: branch, tests, PR by the factory, `RESULT:` / `QUESTION:` line |
| review and merge | the same cloud review (never by Codex on its own PR), CI, tester gate and the runner's merge |
| usage in the run log | harness, model, effort, tokens, plan percent before / after (#4086) |

## How one run goes
The user, the copy in and back and the push checks are the shared safety box (`safety_box.py`; providers.md, "The safety box", #6182). A start by the router, an automatic fix round or a one-shot call first asks `codex_launch.hard_stops`; one that does not hold = no start and one alarm.

The factory makes its own worktree for `lane/<n>`, copies the tracked files (no `.git`) into a new folder that only the Codex user works in, and starts `codex exec` there as that Windows user (#3742, `codex_launch.py`). Success needs a completed turn, `RESULT: DONE` and a real change (a zero exit code is not enough). A plan limit is read from Codex's error events only (`RESULT: LIMIT`). Then: end every process of the Codex user, copy back, refuse protected files, links and `.git`, the name guard, known secrets, commit, push (never forced), PR, review. A worker's own words (summary, question, reason) never go to GitHub: they are shown on the PC (a review or TEST comment does go there, after its checks: "Reviews and tester runs"). On any refusal nothing is pushed and Codex's files stay in the run's folder. Run records (prompt, events, result) are private: `tools/runner/.runs/codex/`.

For fresh and fix runs, Codex keeps all temporary files and backups in the top-level `.codex-tmp/` and sets `TMP`, `TEMP` and `TMPDIR` to that folder for tests. The factory handles cleanup. Leftover temp files or a refused cleanup alone never warrant `RESULT: FAILED`. Copy-back skips that folder's contents, including during hand-back and plan-limit saves. A link at `.codex-tmp` still refuses the copy. The factory also skips and reports folders with no tracked files whose names start with `.backup` or `.tmp`, or match Python's temporary directory pattern (`tmp` plus eight characters).

A review `FIX` does not start Codex by itself: the orchestrator says so to the owner, or runs `fix` on their word. A `fix` resumes the Codex session of the issue's last run (#4151, like a Claude FIX goes back to the worker session): `run` stores the thread id and folder path in `tools/runner/.runs/codex/sessions/<n>.json` (private), `fix` hands the updated branch files into the same folder path and starts `codex exec resume <thread>` with the same switches, model and effort. If there is no record, or the resume ends with a non-zero exit and no completed turn **and never emitted `thread.started`** (the session is gone), it says so and starts a new session with the current prompt; the stat and `result.json` say `resumed session`, `new session` or `new session (resume failed)`. A resume that emitted `thread.started` and then crashed is a failed run (`RESULT: FAILED`), never started a second time (#4158).

Before each hand-in, including a retry with a new session, the factory removes the old run folder. If only skipped temp directories remain, the factory moves the old folder aside and tries cleanup again. It reports the location of any remaining files and hands in the updated branch at the original session path. Other leftovers that prevent cleanup refuse the hand-in; in a fix run that is a run that pushed nothing ("Automatic fixes" below). Session files stay in the Codex user's profile. The factory reads only the thread ID.

A review `FIX`, a failed check, a failed tester run or a conflict on a Codex PR starts `fix` by itself (#4156, `codex_auto.py`, a watchdog step), as for Claude: same model and effort as the approved run, within the plan limits (refused at 80%), at most `FIX_ROUNDS` (2) rounds, then one fixed comment and the issue gets `blocked` + `needs-orchestrator` so the orchestrator takes it (#4183). A round counts only when the run pushed a new head to the PR branch (#6272). A fix refused before it starts (plan at 80%, failed user check, PC busy, another run going, no points) counts no round and waits 5 min (`REFUSE_WAIT_S`) or a new PR head before the next try (#4183). Still refused after 30 min of the PR being red (`HAND_AFTER_S`, #6372), whatever the reason: the PR goes to a Claude lane, as after a run that pushed nothing; while another Codex run holds the one-run lock this handoff is done for a task that no live run claims. No fix starts from a failed check while that CI run is still going (its log cannot be read): no round, it starts once the log is readable; a review FIX, a tester FAIL or a conflict does not wait. A run that started and pushed nothing (failed, timed out, question, refused by a push check, a folder that stays, stopped at the plan limit, or its process died) is not repeated by Codex: the issue loses `hand`, gets `ready-for-agent`, one fixed comment says Claude takes over, and a Claude lane goes on with the same PR and Claude's own fix rounds (`provider_run.to_claude`). Only a task the owner approved is ever touched.

**Every run without a result says why (#6755).** Also a fresh run: one comment line on the task, `RESULT: ... . Next: <who, when>.`, through the scrub. The reason is chosen from a fixed list, never Codex's words: `timed out`, `tool host missing`, `Codex ended early`, `no RESULT line`, `question`, `push check`, `plan limit`, `stopped by a factory check`, `nothing left to change`, `a tool program is missing`, `needs live data, GitHub, server logs or a browser`, `a test or a build failed`, else `Codex reported FAILED`. A run the factory had to end says `Codex run did not end`. A text that also names a failure or a missing tool is never 'nothing left to change'. A run with **nothing left to change** goes to a decision (`blocked` + `needs-orchestrator`: close with proof, or what is missing), not to another run by Codex or Claude.

## One model call (#6180)
`tools/runner/codex_call.py`, reached only through `model_call.ask` (`providers.md`, "One model call"), and only while a row (`approver`, `groomer`, `checkers`) names Codex.
- Same checks, plan lines, sandbox and hard stops as a task, and it is the one Codex run at a time: while a task runs on Codex, the call goes to Claude.
- Codex gets the text on stdin, in an empty folder; the groomer's steps also get a plain copy of the tracked files. Nothing comes back but its last message, and the folder is removed.
- The answer counts only from a completed turn, with exit code 0, and when its last line is `RESULT: DONE` (Codex is told to write it; the factory takes it off). An answer with a known secret in it is not used.
- Never on Codex, always Claude: a step with private data, a step that runs the factory's commands, and a call with a time limit under 2 minutes (the skeptic: 60 s; Codex's checks alone take many seconds).
- So today: both gates, both groomer steps and the governor agent can move. Usage is in the run log as `codex_call`.

## One model call (#6180)
`tools/runner/codex_call.py`, reached only through `model_call.ask` (`providers.md`, "One model call"), and only while a row (`approver`, `groomer`, `checkers`) names Codex.
- Same checks, plan lines, sandbox and hard stops as a task, and it is the one Codex run at a time: while a task runs on Codex, the call goes to Claude.
- Codex gets the text on stdin, in an empty folder; the groomer's steps also get a plain copy of the tracked files. Nothing comes back but its last message, and the folder is removed.
- The answer counts only from a completed turn, with exit code 0, and when its last line is `RESULT: DONE` (Codex is told to write it; the factory takes it off). An answer with a known secret in it is not used.
- Never on Codex, always Claude: a step with private data, a step that runs the factory's commands, and a call with a time limit under 2 minutes (the skeptic: 60 s; Codex's checks alone take many seconds).
- So today: both gates, both groomer steps and the governor agent can move. Usage is in the run log as `codex_call`.

## Claude task vs Codex task, step by step (#4156)
Only the start rules (the owner's word per task, for now) and the plan limits (#4152) may differ; both will change later.

| step | Claude worker | Codex task | same? |
|---|---|---|---|
| claim | runner picks a ready issue, label `in-progress` | the owner's word starts it; label `manual` so no lane takes it too | start rule (allowed) |
| tests | worker runs the touched tests, CI runs all | worker runs them when a runtime is there, CI runs all | same (CI is the proof) |
| PR | worker opens a draft PR, `Fixes #n` | the factory commits, pushes and opens the PR (`Fixes`/`Refs #n`) | same result |
| review | cloud review, GREEN/BLUE/PURPLE/RED | same cloud review (`--cloud-review`) | same |
| fix rounds | review FIX, failed check, tester FAIL start a fix by themselves, `FIX_ROUNDS` rounds | the same, by `codex_auto.py` (#4156); same round limit, and a run that pushed nothing (#6272) or a fix refused for 30 min (#6372) hands the PR to Claude | same; a fix round reuses the approved model and effort |
| tester | runner starts it for T2+ | same gate on the PR; started by the Codex pass (`codex_auto.py`, once per head) for T2+ (#4181) | same |
| conflict resolve | resolve run | a fix round: main is merged into the worktree, Codex resolves the markers; leftover markers refuse the push | same |
| auto-resume after a block | `auto_resume`, creator session | resume the creator session (`fix` resumes the Codex thread, #4151) | same |
| merge | the runner after the checks | same | same |
| deploy | deploy job after merge | same | same |
| close | `Fixes #n` closes it; game change closes after live proof (#1343) | same (`closing`) | same |
| usage and stats | `TOKENS:` line, `stat` worker_done / fix_done | `stat` worker_done / fix_done with harness codex, model, effort, plan percent before / after (#4086) | same |
| Python for the worker | the cloud image | the Codex user's runtime: #4149 | #4149 |
| start rule | the runner's queue | the owner's word per task | allowed |
| usage limits | the Claude plan governor | 75% no new task, 80% stop (#5061) | allowed |

## Reviews and tester runs (#6174)
Off as shipped: `[role_routing]` `reviewer` / `tester` = `"router"` or `"codex"` turns them on (owner script 5755 does it on the server; once the owner's file of #6177 is there, only `6177_role_switch.py reviewer=router tester=router` does). `codex_judge.py` runs one, `provider_run.review` / `provider_run.test` decide and start it from the runner's own review and test steps.

**What Codex takes.** A review or test goes to Codex when it can start now and one of its models has at least the grade of the Claude model it replaces (reviews: `review_models` only). Claude keeps: high-effort reviews (core, money, security, a second try), re-reviews of a moved head, second security runs, hand-started reviews, the Opus approver, every PR Codex itself wrote, and a PR in another repo than the checkout. Whatever Codex does not finish, Claude does at once, in the same step.

**How it runs.** The files of the PR head in a plain folder of the Codex user, no `.git`, no token. The rules and skills in it are those of the main checkout, so a PR cannot change its reviewer's rules. What Claude reads through `gh` and git is handed in as files in `_factory/` (issue, PR, diff, commits; review: the owner gate; test: the open PRs and open issues, and a second plain copy of current main in `_factory/main` with its commit, for the fault-also-on-main check, #6464); one that cannot be read refuses the run. Same checks before the start, same plan limits (75% / 80%), sandbox, hard stops and lock as a worker. Nothing it writes comes back; the tester's screenshots stay in the private run record.

**What is posted.** Its last message, by the factory, as the one PR comment, naming the head: the same `VERDICT:` line, or `SCENARIO n:` lines and `TEST: PASS|FAIL`, as from Claude. Before that: a verdict that can be read, the `READ: diff=ok issue=ok gate=ok` line (review), at least 3 scenarios with results that agree with the TEST line (test), no known secret value, the head has not moved; the kid's name is taken out as in every write. Else nothing is posted.

**Strength.** The review log holds Codex's real model, so its PASS is never the Opus PASS the merge gate asks for: the Opus approver looks at that head before it merges. So Claude saves the FIX rounds and the tester runs in full, and on a PASS one review minus one approver run.

The pieces the Codex user needs on Linux, each checked by `codex_launch.py tools`, as that user:

| piece | for | where it comes from | the check |
|---|---|---|---|
| git | the program only, for tests that make their own repos; no repo and no login of the factory's | `tools/setup/server_users.py`, for all users | `git --version` |
| Node 22 or newer | the tour, Playwright | the same | `node --version` |
| browser | playing the game | Playwright and its Chromium in `/opt/codex-browser` (root's, readable by all), owner script 5755 | Chromium starts and shows a page inside Codex's sandbox |
| the preview site | the PR's build, served on `localhost` by the run itself (`node oren2/ci/local_preview.js`, main's copy, #6163) | the folder of the run and Node's `node:sqlite`; the network is open in a tester run's sandbox only | Chromium opens a page of a local server inside Codex's sandbox |

A tester run is refused while a piece fails (Claude tests); workers and reviews go on. **Not run on the real server yet**: built and tested with fakes.

## Success and limit detection (#3709)
Read only from Codex's `--json` events and stderr, never from the agent's text.

| what | read as | source |
|---|---|---|
| `turn.completed`, exit 0, `RESULT: DONE`, a changed file | done | seen on the PC (#3709) |
| `turn.failed` or `error` event, or a non-zero exit, or no completed turn | failed | Codex docs |
| in those: `usage limit`, `rate limit` (also `usage_limit_exceeded`, `rate_limit_exceeded`), `out of credits`, `credits_depleted`, `429`, `try again at/later` | plan limit | strings in codex-cli 0.163.0; **not yet seen in a real limit** |
| `failed to spawn code-mode host` in an error event or error item (exit 0 too) | failed with one fixed reason, whatever Codex wrote; the provider is blocked (`error`), not the task (#5997) | codex-cli 0.180.0 run without its host |

## Runs without questions (#5061)
`approval_policy=never` with the sandbox `workspace-write`: a refused command goes back to the model, nobody is asked. `windows.sandbox` stands before `exec` on the command line: codex 0.177 ignores it after it, and the whole run is then read-only. The check before every run starts Codex once without a login (no model call) and reads in its log that the sandbox is on; it also writes the hard-stop rules again. Proof with one tiny real call: `codex_task.py dry`.

What the hard-stop rules (`HARD_STOPS` in `codex_task.py`) deny (#5087): the delete commands whole (a patch deletes a file), the web commands, the secret tools, a `git` push, in their POSIX, Windows and PowerShell names, short names and `.exe` names. A rule compares only the first words of a command, letter for letter, so it cannot see:
- a command inside another shell's quotes (`cmd /c "..."`, `powershell -Command "..."`, `bash -c "..."`) when Codex does not take the quotes apart itself, or one started by a script or by Python;
- a name with a full path before it, or in odd letter case (the usual, small and capital spellings are listed);
- a git option with its value glued on (`--git-dir=x`) or more than two options before the push word. The options that take a value are denied before any git subcommand, because the value cannot be listed.

There the sandbox holds: a run writes only in its own folder, and it has no GitHub login and no `.git`. Its limits, the network too, are under "Limits to know". Test: `test_codex_rules.py`; with `--codex <path>` it runs the same cases through the real `codex execpolicy check` (offline, free).

## On Linux (#5324)
Same commands, same hand-off, same refusals. Built and tested with fakes only: **no Codex run on a real Linux machine yet**.

| | Windows | Linux |
|---|---|---|
| start as the Codex user | stored password, `CreateProcessWithLogonW` | `sudo -n -u <user>`: no password is stored, so no credential |
| environment | none is passed on | `env -i` plus HOME, USER, LOGNAME, PATH, LANG; sudo itself gets a clean one too |
| end of a start or a timeout | the job ends | the session is ended; after a run every process of that user |
| files both ways | folder rights of the setup | a group both users share; the run's files are opened to it before the copy back |
| Python | its own, named in the settings | the system `python3`; `python` in the settings is optional |
| hard stops | `HARD_STOPS` | those, plus `LINUX_STOPS`: full paths (`/usr/bin/rm`), `unlink`, `rsync`, `sudo`, `crontab` and the like |
| sandbox proof in `check` | Codex's own log line | Codex's sandbox command writes in the folder and cannot write outside it |

A link in the repo is not handed to Codex, and a result that would be written over one is refused.

What the setup must provide (`tools/owner_scripts/5755_codex_server.py` builds it, see "Setup"; `codex_launch.py check` proves it):
- A separate user with its own home, in no admin group (`sudo`, `docker`, `adm` ...), and a group it shares with the factory's user.
- A work folder outside the factory's home, with `ws` in it, both `2770` and of the shared group. The factory's home and private folders closed to others.
- A sudo rule that lets the factory's user start programs as that user only, with no password.
- `bubblewrap` installed (Codex's Linux sandbox; Ubuntu 24.04 may also need an AppArmor rule for it), and the Codex program with its host `codex-code-mode-host` (a second file of the same release, #5997) in one folder, `/opt/codex/<version>/`, that user can read and run. Codex starts the host from its own folder; without it no tool of a run works. `check` fails on a missing host (`code mode host`), and every run, fix and dry run is refused before any model call.
- For the daily update (#5525): the Codex program's folder writable by the factory's user only (not the work folder, not by the Codex user).
- `codex.json` in the private home folder: `user`, `codex`, `work`, `deny` (and `python`, `disable` if wanted). This file also turns Codex on for the machine. Then `codex_launch.py login`.

Once `codex.json` is there, `tool_update.py` keeps the Codex user's program up to date (see "Keeping Claude Code and Codex updated").

## A role that stays, on Codex (#6177)
**Refused today for all four roles that stay (`role_switch.held`).** The merge gate believes local records of the owner's approvals (`.runs/qwin_standing.json`, `qwin_chat.json`, `qwin.json`), and a role on Codex could write them: the hook refuses a command or patch that names them, but a wildcard or a script gets past the text of a command. So the switch, every start and the watchdog keep the orchestrator, inbox and executor on Claude until those records are kept where the role cannot write; the inspector also needs what is said below. The rest of this part is how it runs once that is there, on the Linux server, when the owner says so (`providers.md`, 'The owner's switch'). Code: `tools/runner/codex_role.py` (start, proof, session file), `tools/runner/codex_guard.py` (the hook), `recover.start_control` (the caller).
- It is the normal interactive Codex in the role's own tab, run by the **factory's own user** (it needs the factory's tools, as the Claude session does), with no sandbox and no questions. It is not the separate Codex user of a task.
- **Its hard stops are one layer: the hook.** Before every command and every file change `codex_guard.py` asks the same `guard.check` as a Claude session. It also refuses what it cannot read: an unknown tool, a bare shell or interpreter (no hook sees text typed into it later), a late or broken check. Claude's own auto-mode classifier has no match here. **No owner answer is recorded by a role on Codex** (`owner_q.py answered`, `qwin.py chat-answer`, `chat-standing`, `approve`): the guard, `qwin.py` and `owner_q.py answered` refuse it in every turn. Nothing the role cannot write tells that the owner started a turn, so the switch also refuses `inspector=codex`, and the inspector stays on Claude until there is such a proof. Sub-agents, apps, plugins and browsers are off.
- **Proof before every start.** The real Codex program runs against a small model server of our own on this machine (no login, no plan use). It asks for one example of each hard stop and one harmless command. Every example must be refused and the harmless command must run; else Claude does the role and the board says why. By hand: `python3 tools/runner/codex_role.py check` (PASS or FAIL; today FAIL with the reason above).
- It needs the factory user's own Codex login, apart from the Codex user's; only the owner makes it. Without it the switch refuses and prints the command.
- Messages, the hand-off, the restart and the context size work from Codex's own session file (`~/.codex/sessions`).
- Plan: a start needs a known week under `stop_pct`; a running role goes back to Claude at `limit_pct`.
- Tested with Codex 0.180.0 and a stand-in model: **no resident role with a real login and model has run yet**.

## Limits to know
- A tester run has the network, and its sandbox does not close the Codex user's own login file to it. That login is the only secret there; no factory key is on that side. Reviews and workers run with the network off.
- The secret check finds known values as written. It cannot see an encoded one: the review of the diff is the guard there.
- A folder made at the top of `C:\` after the setup is open to the Codex user until the owner command runs again; until then the check refuses every run. Files lying directly in `C:\` are readable by it.
- The Codex program shares the owner's Windows session. Its job blocks the clipboard and other windows' handles, and its sandbox runs commands on a private desktop (from the program's own text, not tested); simulated typing into the focused window is not proven impossible.
- The Codex user has no Python or Node of the owner's (#4149): it uses its own Python inside its work folder (`python` in codex.json, put first on PATH by the launcher; installed by owner script 4149: every .exe/.dll/.pyd signature-checked, the isolating `python*._pth` removed so the repo's tests can import, `python3.exe` added, nothing of it run as the owner; `codex_launch.py check` fails when it is missing or cannot run a tiny test that also fails in isolated mode). No Node on Windows (on Linux: git, Node and a browser, "Reviews and tester runs"). CI runs the tests on the PR either way.
- Its sandbox is `unelevated` (the elevated one runs as machine-wide accounts that reach the owner's folders); network for its commands is not proven blocked. It holds no key but its own Codex login.
- A game change still needs the tester (T2+): the Codex pass starts it once per reviewed head (#4181).

## Setup
Windows, once, by the owner: a private script (never in this repo) makes the separate Windows user and the settings file in the private home folder, then the Codex login. It has `--check` and `--undo`.

Linux server, once, by the owner, as root (#5755): `python3 -B <checkout>/tools/owner_scripts/5755_codex_server.py`. It makes everything in the list under "On Linux", shows the login address and code, writes `codex.json` only after `check` says PASS, installs the browser (#6174), turns the provider router on for workers, reviewers and, when the `tools` check passes, testers (owner script 5061) and restarts the factory once if it lacks the new group. `--check` changes nothing, `--undo` takes it back. Root runs it from the checkout the factory user can write: it is reviewed code, like every owner script.

While `[providers.codex]` is enabled and this is not done, the watchdog says so once ("Codex is enabled but not set up on this machine"); the to-do card `codex-server-5755` holds the command and closes itself when the script has finished every step. A server set up before #6174 runs the same command once more (card `codex-review-test-6174`): it adds only the browser and the two roles.

A move between machines (`tools/move/switch.py`) takes the Codex task records (`.runs/codex`: approvals, fix rounds, sessions) along. `[role_routing]` in a machine's own `config.local.toml` does not move; the move and its `--check` say so. The owner's `/etc/factory-routing.toml` (#6177) does not move either. A session resumes only on the machine that has it: elsewhere the fix starts a new session.

## Keeping Claude Code and Codex updated (#4144)
`tools/runner/tool_update.py` runs daily from the watchdog (no model; on a machine the factory moved away from, from `away_care.py`, #5715). Per install (owner Claude, owner Codex, the Codex user; the list can be set in `tool_update_installs.json` in the private home) it compares the installed and latest npm version; a newer one is installed (on Linux into the factory user's own `~/.local`, #5515) only when that tool is not running (a running session is never touched). Claude Code on Linux is the exception (#5715): it is installed beside the running version (`~/.local/share/factory-claude/<version>`) and only then `~/.local/bin/claude` is pointed at it (health check fails = pointed back). The Antigravity CLI is updated by the same job once it is set up (`antigravity.md`, #6183). herdr-core is checked too: `hc update` runs only when no local terminal runs (or `herdr_update_live = true`), else one `HERDR-NOT-UPDATED` alarm per release (`two-machines.md`, "Who updates what"). Running means the tool's own program, or node running its package (#5235): the Codex sandbox service and a mere mention in arguments do not count. The health check runs before and after the install (#4454): already failing = nothing installed, the row names that check; a failed npm install (e.g. a service holds files) = the old version is health-checked and reinstalled only if broken, `TOOL-UPDATE-FAILED` with the npm error code; the new version fails = the previous one is reinstalled and `TOOL-UPDATE-FAILED` names the failing check (no owner command). The Codex user runs the standalone program named in codex.json and has no npm install of Codex, so npm never updates it: the public release program is downloaded next to the old one (`codex-<version>`, `.exe` on Windows), asked for its version as the Codex user, and only then codex.json points at it (backup `codex.json.bak`, the old program stays, older downloads are removed). A failed download, unpacking, saving or version check keeps the old program and the row names that step. On Linux (#5525) this is the only Codex the job updates (the Linux release for x86_64 or arm64), and only once codex.json exists; without it nothing is checked and nothing alarms. There (#5997) the program and its host are installed together into `/opt/codex/<version>/` and codex.json switches only when both are there; the current and the previous version stay, older ones are removed. A set program whose host is missing gets the pair on the next run, also when its version is the latest. `TOOL-BEHIND` when a tool stays behind > 3 days, `TOOL-UPDATE-IDLE` when the check has not run for 2 days. Owner view: `python3 tools/runner/tool_update.py status` (versions, last result, new models when an install sets `models_cmd`). `check` looks only. Cloud sessions use the environment's own image, not this job. Test: `tools/runner/test_tool_update.py`.
