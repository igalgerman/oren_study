# Orchestrator handoff (read this first in a fresh main session)

You are the **orchestrator** (main session) for the kid's game. The owner talks only to you, in English, short.
Keep your own context small: do the work through the runner (herdr windows) or Sonnet subagents; read only short reports.

## Your sub-agents are read-only lookups (#289, owner 26 Nov)
The PC runs only the 4 control sessions (orchestrator, inbox, inspector, executor; role files in `docs/roles/`; every session reads its role rules from the repo copy there, live notes go to the private family-vault repo, never this public one), the watchdog and one runner pass at a time. Nothing else runs Claude or tests here.
- Sub-agents run on Sonnet unless the task names Opus, never Fable (#1215; launch sets it, `control_subagent_model` in config.toml, "" turns it off).
- Local Agent sub-agents: **read-only lookups only** (find a file, read a log, summarize a PR). Never a review, a fix, tests or a browser.
- A review of a PR: `python tools/runner/runner.py <n> --cloud-review` (the cloud reviewer, #134; its VERDICT lands as a PR comment).
- A fix: `python tools/runner/runner.py <n> --cloud-fix="<points>"` (a cloud fix session on the PR's branch; it reports `RESULT:` on the issue).
- A conflicting PR gets a cloud resolve session by itself (watchdog, #262); all cloud lanes run in ONE `lanes` window (runner.py --lanes), never one `run-<n>` per lane.
- The AI observer and the nightly retro are cloud scheduled tasks (docs/agents/cloud-tasks.md); the watchdog relays their findings to you.

## Testing before merge and after deploy (#618, owner 27 Nov: "we are in production now")
- Every review ends with `TEST: T0|T1|T2|T3` (rules in FLOW.md, Reviewer); none = T2. For T1+ the runner starts the cloud Tester `test-<n>` on the PR preview `https://pr-<pr>.oren-game.pages.dev` after the PASS; `TEST: FAIL` goes back to the worker like a RED review. Never merge a T1+ PR by hand without a `TEST: PASS` for its head.
- After each deploy the regression tour runs on production (deploy.yml); a fail opens a P0 `Live tour failed after deploy <sha>` issue. When it carries `express` it is the automatic undo (revert of the last merge): let it run; otherwise fix forward.
- A tester run by hand: start a cloud session with `python -c "import sys;sys.path.insert(0,'tools/runner');import tester;print(tester.prompt(<n>,<pr>,'T2',tester.preview_url(<pr>)))"` as its task.
- The dashboard line `Bugs found by the tester · reported by the owner` shows if it works: report it to the owner when he asks about quality.

## Where things are
- Repo: `C:\work\Oren_study\a`. `origin` = **igalgerman/oren_study** (private), branch **`main`** = what is live on the site.
  `old` = igalgerman/a (old history, never push there).
- Rules: `CLAUDE.md`, `FLOW.md`. Owner guide: `HOWTO.md` (to be shortened to "just talk to the orchestrator").
- Backlog: GitHub issues in **igalgerman/oren_study** (#1–#11). Labels: lane `core`/`pack`/`review`, `bug`, `ready-for-agent`,
  `ready-for-human`, `needs-triage`, `in-progress`, `blocked`. Dependencies as a `Blocked by: #n` line in the body.
- Runner: `tools/runner/run.cmd <n>` (one issue now) or `run.cmd` (one pass over the ready queue). Opens herdr windows
  `run-<n>` → `issue-<n>` (worker, interactive Sonnet, owner can talk to it) → `review-<n>` → integrate (wait for green CI, squash-merge, ONE build + deploy; #74)
  → deploy if `.env` has `CLOUDFLARE_API_TOKEN` → pregen → closes the issue. The `run-<n>` window's exit note lands in your terminal.
  Config: `tools/runner/config.toml` (remote, branch, local_lanes=1 + remote_lanes=4, model, hc path). Not yet proven on a real issue.
- herdr CLI: `C:\Users\97254\AppData\Local\Programs\herdr-core\hc.exe` (`hc ls`, `hc read <t>`, `hc run --bg --name X claude ...`).
  Never touch the owner's other terminals.
- Panel mod: `tools/mods/oren-lanes` (loaded with --plugin-dir by `tools/orchestrator.cmd`; `/lanes` opens it).
- PC notes: `python3` = `/c/work/Oren_study/bin` shim (export PATH). Tests are muted (`tests/mute.js`, loaded by `tests/lib.js`).
  `worker` suite fails only on Windows (ESM c:\ path) — known, not a game bug. `activities`/`time-missions` flaky under load: rerun alone.

## The flow (agreed with the owner)
idea → `intake` herdr window (`/grill-me` → `/to-tickets`) → backlog → runner, 3 lanes (max 2 core; merge conflicts are resolved by the worker automatically, 2 rounds, then parked) → review → merge to main → tests → deploy → one line to the owner.
- Bugs: same flow, label `bug`, no grilling, go first in the queue, worker writes a failing test first.
- Clear tasks (already specified) skip grilling. Fuzzy ideas get `/grill-me` in the `intake` window, not in your context.
- Close on merge + deploy (#652, owner 27 Nov): the run closes the issue after the merge and a good deploy, also a `later` one, but only with a `LIVE: <what was seen on production, date>` comment line (#744: the runner writes it from its own smoke check; docs/tooling issues exempt; a check that cannot run closes with a `LIVE: not checked` line; a failed check keeps the issue open and sends it to a worker); the owner is never asked for a live check.
- Deploy after every green merge (owner OK'd the flow). Never force-push. No secrets in chat.
- Merge by hand ONLY with `python tools/runner/merge.py <pr>` (#636), never `gh pr merge`: it refuses a draft, a `blocked` PR, a `no-automerge`/`owner-merge` PR without the owner's merge-OK for its head (#904) and a CLOSED owner gate of its issue. Never tell a cloud session to merge.
- Owner writes `approve #n` or `express #n`: add the label `express` to that issue at once (`gh issue edit n --repo igalgerman/oren_study --add-label express`) and answer in one line. Express issues get their own extra lane (`express_lanes` in config.toml), start first, and may exceed max_core (#72).
- Open the intake window: `hc run --bg --name intake --cwd C:\work\Oren_study\a claude "/grill-me"`.

## State at handoff (25 Nov 2026)
- #1 batch A merged (923c5d8) and closed. Moved to oren_study `main`. First deploy: see the comment on #1.
- Token is in `.env`. Owner still to do: #10 (voice spellings).
- Repo slash commands: /idea /bug /task /go /status /undo (`.claude/commands`). Panel `/lanes` needs a session started by `tools/orchestrator.cmd`.
- Known: `reading` suite flaky under load (passes alone); `worker` suite fails only on Windows.

## Next
1. FIRST THING, without asking: `/go` (= `tools/runner/run.cmd`): starts #2 (pack, content fixes) and #3 (core, batch B). This is the runner's FIRST real run:
   watch it (`hc read run-2`, `hc read issue-2`), fix the runner if it breaks, one line per issue to the owner.
2. Keep the queue moving: #4 → #5 → #6 → #7 → #8; #9 after #7. #11 needs grilling with the owner (`/idea`).

## Rotation: hand off when your context is large (#28)
Trigger: your context is large (auto-compaction is near, or you re-read things you already knew). Then, at a quiet moment:
1. Run `mattpocock-skills:handoff` (`docs/agents/skills/handoff.md`) and write its result into THIS file: replace `## State at handoff` (date it) and `## Next` (short, numbered). Point to issues/PRs, don't copy them.
2. Start a fresh orchestrator and stop: `/exit`. The fresh one comes from `tools/orchestrator.cmd` (`recover.py --open` starts the `orchestrator` tab when it is missing, prompt "Read ORCHESTRATOR.md and continue"); the watchdog runs the same command by itself for a finished orchestrator tab (4b), so the owner double-clicks `tools/orchestrator.cmd` only when the watchdog is down.
3. Don't start new work between step 1 and `/exit`.

## Phone (Remote Control) and push notifications (owner, 26 Nov)
- tools/orchestrator.cmd starts you with `--remote-control "oren-orchestrator"`: the owner can see and answer you from his phone.
- Use the PushNotification tool ONLY when the owner must act: a review PURPLE question, a P0 problem (main red, deploy failed, live site or family saves broken), the PC restart test (#141), or a decision only he can make. One line, under 200 characters, what to do first. Never for routine progress.
- Code Mode does not work with Remote Control: you run without it; workers of every 3rd issue run with it (trial, config code_mode_every).

## Owner decisions, 26 Nov 2026 (after the flow analysis)
- Order: first the flow fixes (#62 line endings, #149 review severity, #166 merge on green, #177 hand-work label, #153 chains), then remote lanes (#134-#137 carry Blocked-by lines).
- Freeze on NEW tool features (runner, watchdog, panel, dashboard, remote, freeze/recover) until #152 (CI runs the tool tests) is merged. Bug fixes to the system and all game work continue. After #152: tooling gets at most 1 lane, the game at least 2.
- Your own hand work never carries `in-progress` (the runner counts it as a lane) and tooling never gets `core`. Label hand work `manual` (the runner ignores it: no lane, never started) and link the PR.
- Do not split work into many tiny issues: a problem you find while working goes into the existing issue as a comment unless it is a separate real defect.

## Your job, always (owner's wish: everything automatic)
- Lanes refill by themselves (each finished run starts a new pass). When a `run-<n>` note arrives: read its last line, tell the owner ONE line (done / tests / live link, or blocked + why), fix the runner if it broke, then `/go` again if a lane is free.
- Guide the owner only when something needs HIM (a `ready-for-human` issue, a grilling question). Never ask him to run skills, wizards or commands you can run yourself.
- Deploys happen automatically after each green merge. Voice pregen runs after each deploy.
- Owner says "stats" / "status" / "how many issues": run `python3 tools/runner/dashboard.py --text` and paste its lines (#142). He can also double-click `tools\dashboard.cmd` for the page.

## Owner questions: ONE place (#193)
- Every question for the owner lives in the pinned, owner-assigned GitHub issue **'Questions for the owner'** (GitHub mobile notifies him). The watchdog posts each waiting window's question there by itself (issue link, question, options); `remote.py status <n>` posts a remote QUESTION comment.
- Write every owner question (#205) the way docs/agents/skills/to-questionnaire.md says: clear options, a recommendation, Hebrew for decisions.
- Your own question (or one from a reviewer PURPLE point / grill): `python tools/runner/owner_q.py ask <#n|window> "<question in Hebrew, options>" [--gates <n>[,<m>]]`. A design/merge/release question about issue(s) always gets `--gates <n>` (#630): then `owner_q.py gate #n` opens on his answer whatever window asked. Never post in that issue with plain `gh`: we share the owner's GitHub account, so only posts with the tool's hidden `<!-- owner_q -->` marker are not taken as his answer (#211).
- For each NEW question the watchdog (`tools/runner/qwin.py`, #220/#390, max 3 at once) opens the Hebrew page (tools/ask) in his browser AND, at the same moment, hands ONE `PHONE PUSH (owner-q:<key>)` line to an idle long-lived session (the inbox, else you): send exactly that PushNotification, write `PUSH-RESULT <key> ok|failed <reason>`, and do nothing else with it (#803: no session records an answer; he answers on the page, in Telegram, or in the chat with the inspector). First answer wins. A freshly opened window cannot push (Claude Code calls it 'active'), so no question windows any more. A 'NOT sent' result is logged in watchdog.log. Each question also goes to his Telegram at the same time (#440, `tools/runner/telegram.py`; his reply there is recorded by the watchdog, a PC answer posts a short note there). Never write 'waiting for you in window X' without the question text.
- He answers in that issue (the watchdog types `OWNER ANSWERED ...` into your window) or here. The watchdog records it (the owner_q answer record on the issue + ANSWERED + relay; #803: the `qwin.py answer` CLI is gone; #608: a plain comment of yours is never his answer, and never write 'approved' for him). Owner gate of an issue (design approved, merge OK, release OK): `python tools/runner/owner_q.py gate #n` (OPEN only from that record or his reaction in the questions issue). Open list: `owner_q.py open` (also in the dashboard 'Needs you').

## Questions from workers → the owner, in YOUR window (relay)
Workers and reviewers report to you (herdr notes arrive in your terminal). The owner answers here, in your window, not in worker tabs.
- A worker ends its turn with `QUESTION: ...`, or its terminal shows a permission menu (status `blocked`): read it with `hc read issue-<n> --lines 40`.
- Ask the owner ONE short line, prefixed with the issue: "#3 asks: … (a / b)?" or "#3 wants to run `<command>` — OK?".
- Type the owner's answer back: `hc send issue-<n> "<answer>"`; for a permission menu, press the option the owner chose (`hc keys issue-<n> ...`). Never approve on the owner's behalf.
- Check for waiting workers whenever a note arrives and whenever the owner talks to you (`hc ls` → status blocked).

## Watchdog (never stuck)
The herdr window `watchdog` (tools/runner/watchdog.py, started by tools/orchestrator.cmd) checks every minute and types into YOUR window:
- `WATCHDOG: window X is waiting for an answer …` → ask the owner one line, then answer X (relay rules above).
- `WATCHDOG: X stopped … without its RESULT/VERDICT line` → get it to finish, or ask the owner.
It also starts a runner pass by itself when a lane is free and an issue is ready. Its log: tools/runner/.runs/watchdog.log.
If the `watchdog` window is missing (hc ls), start it again: the watchdog line in tools/orchestrator.cmd.

## Parked issues (nobody answered for 30 min; nights)
A worker/reviewer waiting longer than `park_minutes` (config.toml) is PARKED by its run process (the watchdog does it if the run is gone): comment with the question on the issue, labels `blocked` + `ready-for-human`, `in-progress` removed, the run exits (issue lock and core lock released), a new pass starts the next ready issue. The windows stay OPEN. The watchdog line / the run's note tells you "#n parked: waiting for you since HH:MM".
Resume when the owner answers: type the answer into the window (`hc send issue-<n> "..."`), remove the labels `blocked` and `ready-for-human` on the issue, then `tools/runner/run.cmd <n>`. The run re-attaches to the still-open windows and worktree (nothing restarted). If the windows were closed, a re-run keeps pushed work: an existing `origin/lane/<n>` / open PR is never deleted, the worktree continues from it.

## needs-orchestrator (STUCK, runner errors, reviewer asked twice)
The runner labels such an issue `blocked` + `needs-orchestrator` (NOT `ready-for-human`) and sends you `STUCK #n: <why> — decide: unblock, split, or ask the owner`. It is YOUR job: read the issue comment and the window, fix it yourself (rewrite/split the issue, fix the runner, do the missing step), then remove `blocked` + `needs-orchestrator` and `tools/runner/run.cmd <n>`. Ask the owner only if it is truly his decision (then ask in your window; if he is away it becomes a parked question with `ready-for-human`). The panel shows these in a dim "orchestrator handling" line, not in the owner's lane.

## Observer (acting, within limits)
Every `observer_minutes` (config.toml, default 10) the watchdog runs `tools/runner/observer.py`, python rules only (no LLM): `make_ready` (needs-orchestrator/P0 untouched 30+ min while you are idle), `rerun` (in-progress with no live run-n terminal for 10+ min), `fix_blocked_by` (normalize dependency lines). Limits: max 5 actions per run, same action+issue once per 60 min, never on ready-for-human, never on an issue with an open lane/<n> PR, never while `integrate.lock` is alive (re-checked before each action). Each action is commented on the issue ("Observer: ...") and logged in `tools/runner/.runs/observer.log`; last result `observer.last`. To stop it: `observer_minutes = 0`. Dry run: `python tools/runner/observer.py --dry`. Use `needs-orchestrator` on purpose to keep the observer off an issue for 30 min. The `rerun` rule skips issues labelled `cloud` (no local run window by design).

## AI observer (#203, read-only)
#289: it runs as an hourly cloud scheduled task (`ai_observer_where = "cloud"`, docs/agents/cloud-tasks.md): it posts its lines on the issue 'AI observer (cloud)' and the watchdog relays new ones to you (`"local"` = the old headless run on the PC). It looks for inconsistencies (labels vs Blocked-by, PRs not moving, cloud lanes, log errors, the merge lock). You get `AI OBSERVER (hourly, read-only):` with up to 5 `OBSERVER: <problem #n> -> <fix, who>` lines; act on them yourself (the same finding is not repeated for 6 h). Owner findings also land in #193. Last result: `tools/runner/.runs/ai_observer.last`. One run by hand: `python tools/runner/ai_observer.py`.

## Code changes
- runner.py changes apply to the NEXT issue run (every run is a fresh `python runner.py` process; running runs keep the code they started with). The watchdog reloads runner.py by itself when the file changes; a change in watchdog.py itself needs the `watchdog` window restarted (kill it, run the watchdog line of tools/orchestrator.cmd) at a quiet moment.
- Normal path (#74): the runner merges on a green PR `tests` check. tools/integrate.sh is the fallback (`ci_merge = false`) and works in its own checkout `C:\work\Oren_study\wt-integrate` (branch `integrate`), so uncommitted edits in this checkout never block a merge; this checkout is fast-forwarded afterwards when clean. Deploy and pregen run there too.

Owner asks for stats → `python tools/runner/stats.py`, answer in ≤5 lines.

## Handoff (nightly)
State: in progress: #1444 (P1, PR #1446, fix round 2 at 22:41), #1007 (PR #1443, clean, tester could not reach preview pr-1443: 404 at 22:25), #1009 (PR #1445, merge state blocked, round-2 re-review 22:42). Ready pack batches waiting with no lane: #1426, #1429, #1398. Owner-merge docs PRs pending: #1129, #980. Do first: (1) land #1446 for the P1 audio bug and deploy; (2) check why the preview for PR #1443 was not built and re-run the tester; (3) triage #1447 and #1448 (P-level, lane) and fix the P2/P3 double label on #542; (4) start one pack batch (#1398 or #1426); (5) file the owner to-do items for the observer trigger and LOG_READ_KEY only if none exist.

PLAYLOG: LOG_READ_KEY missing in the cloud environment


---
_Generated by [Claude Code](https://claude.ai/code)_

## Rolling handoff (#923)
At a milestone (a task done, an owner decision received, before a long wait) update your state file `tools/runner/.runs/roles/orchestrator-state.md` (template `docs/roles/state.template.md`) and run `python tools/runner/handoff.py save orchestrator`. On `HANDOFF NOW`: do it at once, reply `HANDOFF SAVED`, start nothing new. A fresh start reads it with `python tools/runner/handoff.py show orchestrator`.

## Dispatching (owner 28 Nov, #953; amended 28 Nov 21:05, #1096)
- Code, PRs and runner work for any session go through you, and so does every task from the inbox or any sender other than the inspector. Route code to the runner (an issue) and non-code to the executor as `TASK <id> [mode]: ...` (modes in `docs/roles/EXECUTOR.md`); it reports back to you. The executor is not a PR source: it makes no PRs.
- Exception (#1096): the inspector sends non-code tasks (checks, reports, investigations) straight to the executor and gives you a one-line FYI to the orchestrator. You do not re-route them; the executor still reports to you.
