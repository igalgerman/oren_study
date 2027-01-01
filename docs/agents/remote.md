# Remote (cloud) Claude sessions — spike results (#131, 26 Nov 2026)

Tested from the owner PC (Claude Code 2.1.332, claude.ai Max login) with throwaway issue #143.
Script: `tools/runner/remote.py start|status|send` (test: `python tools/runner/test_remote.py`, fake CLI).

## What works (proven)
| step | result |
|---|---|
| clone igalgerman/oren_study | yes (GitHub access is already set up for the account) |
| push `lane/<n>` | yes (`lane/143`) |
| open a PR | yes (draft PR #145) |
| comment on the issue | yes (`RESULT: DONE <PR url>` on #143) |
| follow-up message to a session | yes, also after it finished (comments `FOLLOWUP: ok`, `SCRIPT SEND: ok`) |

## How to start
- `claude --cloud "<task>"` creates the session, prints the id and URL, and **exits** (the session keeps running in the cloud):
  ```
  Created cloud session: <title>
  View: https://claude.ai/code/session_01...?from=cli&m=0
  Resume with: claude --teleport session_01...
  ```
- Permission mode (#778): `remote.start_command()` always passes `--permission-mode bypassPermissions`. Without it the CLI forwards the owner's settings default (`auto`) to the cloud session and the auto classifier's approval asks go to the owner's phone (16 lanes = many asks). The hook `.claude/hooks/guard.py` and the prompt rules still apply.
- Permission cards in spite of that mode (#6034, read in the session records of 25 Dec 2026). The session waits until the owner taps; nothing times out. Three kinds were seen:
  1. a delete the CLI cannot place: `rm -f shots/*` or `rm ../../../x.py` after a `cd` in the same command ("Dangerous rm operation");
  2. `sed` on a saved tool output (`~/.claude/projects/.../tool-results/*.txt`), also a plain read with `sed -n`: the CLI takes it for an edit of a sensitive file. The Read tool opens no card;
  3. the environment tools of the cloud session (`get_environment`, `update_environment`): they ask by design.
  `remote.launch` ends every cloud prompt with `NO_CARDS`, which forbids all three. No permission setting or guard was changed.
- Editing files (#6467): guard #800 judges a script that is written and run in one shell command as a whole, so an edit script that only names a merge step is refused. Every cloud prompt whose run changes files carries `remote.EDIT_TOOLS` (use the Edit and Write tools; a refusal is final). The guard was not changed.
- It needs a real terminal: piped output gives `--cloud requires an interactive terminal`; `--bg --cloud` and
  `-p --cloud "<new task>"` are refused. `remote.py start` therefore runs it in a herdr terminal (`remote-<n>`) and reads the screen.
- The session starts from the **current commit of the cwd checkout** (it must be on GitHub). Start from the main checkout,
  not from a local-only lane branch (the CLI then falls back to that branch's base commit and says so).
- Token trap: the herdr server's environment has `CLAUDE_CODE_OAUTH_TOKEN` (a setup-token, `user:inference` only).
  With it, every start fails `Cloud session create failed: Request failed with status code 403`.
  `remote.py` unsets it, so claude uses the stored claude.ai login (has `user:sessions:claude_code`).

## Session id and state
- The id (`session_...`) and URL come only from the start output. `claude agents --json [--all]` and `claude logs <id>`
  do **not** know cloud sessions (`No session matching ...`).
- A session that waits on a permission card (#6034) looks the same to the runner as a silent one. The service has the state (`SESSION_STATUS_REQUIRES_ACTION`), but only the session tools inside a cloud session show it;
  the CLI the runner uses does not (checked again with 2.1.358). So there is no card alarm: the silence rules replace the run (a worker after `nudge_minutes` + `nudge_grace_minutes`, a review after 25 min plus one retry, #6536, a tester after 90 min at most), and the old session keeps its card.
- So the state comes from GitHub: `remote.py status <n>` reads the issue's comments (last `RESULT: DONE|STUCK` or
  `QUESTION:` line wins; none = `working`) and the PR on `lane/<n>`.
  Only comments from the latest `Runner: started` comment on count (the runner also passes its start time), so a reopened
  issue never finishes on an earlier run's RESULT (#236). `remote.py cloud` lists label `cloud` issues plus in-progress
  issues whose `.runs/<n>/where` is `remote`; the dashboard and panel count cloud lanes from it.
  It makes 3 list reads, then per lane at most two (the comments; its PR's commits or the `lane/<n>` date), 4 lanes at a time (#5785).
  #297: no RESULT line but this run's PR is open and its head has had no commit for 10 min -> `done` (goes to review;
  `runner.log` says `done by PR (no RESULT line)`); the panel row shows `waiting review PR #n`.
- Owner/manual view: the URL, or `claude --teleport <session>` (interactive).

## Follow-up messages
`claude -p --cloud <session> --output-format json "<text>"` — no terminal needed, returns at once with
`{"ok":true,"session_id":...,"url":...}` and the session acts on it (works on a finished session too). `remote.py send` wraps this.

## When a cloud start fails
`remote.py start` reports a failed start as `{"ok": false, "error": "<cause>"}` with exit 1.
- A refusal pauses cloud starts for 1 h (`record_refusal`). Local terminal errors and the issue's own start limit do not trigger this pause (#293/#1425).
- A network error gives the start back to the issue's run cap and daily count (#6058). The note reports a network error and includes its cause. Cloud starts pause for 3 min, doubling on repeated errors up to 1 h. A successful worker start resets the failure streak. Pause updates and login recovery use the same lock for `.runs/remote_refused.json`.
- If the request went out and its answer was lost, the cloud may have created the session. The runner holds that issue for 1 h and skips fallback to both local lanes and other providers. Other issues can start after the cloud pause.
- If the start never connected, the runner can use another provider or a free local lane. When fallback is unavailable, the runner reports the cause and returns `WAITING` so the issue can go back into the queue.
- Retry once: a start refused only because of the `--effort` flag is tried once more without it (logged, #1453). Any other error is not retried. A cloud worker silent too long gets one auto-resume (#841).

## Reviewer and fix rounds for cloud issues (#134)
An issue whose worker ran in the cloud is also reviewed in the cloud: the runner starts a fresh cloud session with
`remote_review_prompt` (read-only, same four colours as FLOW.md). It posts ONE PR comment; the runner polls
`remote.review_status(pr, since=<round start>)` and takes the last `VERDICT:` line (on its own line) of a comment from this round (a bold or indented line counts too).
After 25 minutes without a verdict, report or STUCK line (`REVIEW_SILENT_S`), the runner starts one retry and continues
reading from the original start for up to another 65 minutes. Silence across both attempts uses the 90-minute budget
(`REVIEW_WAIT_S`). A refused start or an exhausted wait blocks the issue for the orchestrator with the reason.
A review's `RESULT: STUCK` on the issue or the PR ends that attempt immediately. After 10 minutes of a persistent usage-limit
signal, the runner retries once and still reads from the original start. A persistent failure to read PR comments is reported
after 10 minutes. A trusted verdict in a submitted PR review counts. A verdict on the issue triggers a re-ask, and an
untrusted author's verdict is ignored.
A review report (`FINDING:` / `TEST: T<n>` / `SKILLS-USED:` / `TOKENS:` lines, `## Standards` / `## Spec`, the Claude Code footer) still with no `VERDICT:` line after 10 min is asked again once, in a new session (#6256).
RED (`VERDICT: FIX`) goes back to the worker's session (`remote.py send`, id kept in `.runs/<n>/remote.json`); if there is no
session or the send fails, a new cloud fix session checks out `lane/<n>`. The fix reports `RESULT: DONE` on the issue as before.
Narrow fix rounds (#4338, config `fix_narrow`, default on): the fix run is a NEW session whose prompt holds only the review points and the PR diff (`narrow_fix.prompt`; no issue body, no Acceptance, no history), on the same model and effort as before (`fix_rung` unchanged). Points a script can fix (`WORDING <path>: "old" -> "new"`, the two built copies, the missing `Fixes #n` line) are fixed first in a temp worktree with no model (`fix_session = script`). Measure: `python3 tools/runner/narrow_fix.py measure --days 3` (before and after the switch); the guard (`narrow_fix.py guard`, also after every fix round) switches it off when the second-FIX share rises more than 5 points over 30 rounds (`.runs/fix_narrow_guard.json`). A FIX whose only point is a conflict with main that is already merged runs no fix model: the next review starts (#5829, `runner.merge_only_done`). A head-branch read refused for now (budget guard, rate limit) ends the run as a retry, never as blocked (#5829).
Same limits as local: 2 fix rounds, then blocked. The local worktree is made only after the last round (for merge/resolve).

## Questions from a cloud session (#135)
1. The session posts `QUESTION: <question, options>` on the issue and stops. The runner sees it within one poll (60 s).
2. `park_remote`: labels `blocked` + `ready-for-human` (lane freed, `in-progress` dropped), a `Parked (cloud)` comment, the question in the
   pinned 'Questions for the owner' issue (window `remote-<n>`: console card, panel, dashboard 'needs you'; #875: no page, no phone push), and the orchestrator is told.
3. The owner answers: on the console card (qwin posts `OWNER ANSWER ...` on the issue), through the orchestrator, or in the questions issue (the watchdog records it; the inspector chat uses `qwin.py chat-answer`, #803). #608: a plain comment on the issue is never an answer (every session posts as the owner's account).
4. Every watchdog tick `resume_answered()` finds parked cloud issues (`.runs/<n>/where` = remote) whose last QUESTION has an answer
   (`remote.answer_after_question`: a later owner_q answer record `<!-- owner-answer:KEY -->`, written only by the watchdog; #608), stores it in
   `.runs/<n>/answer.json`, removes `blocked` + `ready-for-human` and comments `Runner: ...`.
5. The next runner pass starts the issue again (always remote): `remote_resume` sends the answer to the saved session
   (`remote.json`); no session or the send fails -> a new cloud session that reads the thread and continues `lane/<n>`. Then review/merge as usual.
qwin does not send the answer itself for these issues (no double send); a cloud issue the runner does not manage still gets it from qwin directly.

## Cloud desks: inbox + ask from the phone (#306)
`tools/runner/desks.py` (called by the watchdog every minute, in a thread; test `test_desks.py`). Two long-lived cloud sessions:
`Game inbox (cloud)` (creates issues from the owner's Hebrew/English messages, one backlog, no duplicates) and
`Game ask (cloud)` (read-only status answers in Hebrew). Their prompts are `desks.prompt()`.
- ONE pinned issue `Cloud desks: phone links` (label `standing`, found by its marker `<!-- desks #306 -->`, not by title): ONLY the two session links + an 'updated' line (#785: no status text, no titles),
  body edited in place every `status_minutes` (10; 0 = off). Nothing is committed. The ask session answers from the issue/PR lists; the live panel is on the PC.
- Keep-alive: a desk without a session is started (`remote.start(..., name="desk-<role>")`, window `desk-<role>`, label `role=desk`);
  every `desk_probe_hours` (12) a short `PING` goes to it (`remote.send`); no `ok` from the send = ended -> a new session, links updated.
  A refused start is retried after 30 min. State: `.runs/desks_state.json`; panel/dashboard line: `.runs/desks.json` (`cloud desks: inbox ok · ask down`).
- Subscription only (`claude --cloud`, `claude -p --cloud`): no paid API.

## One poller for all cloud lanes, cloud resolve (#289)
- Cloud picks are not started as one `run-<n>` process each. The pass queues them (`.runs/lanes/<n>.json`) and keeps ONE herdr
  window `lanes` (`runner.py --lanes`, `tools/runner/lanes.py`) live: it runs each cloud lane's flow in a thread, all of them poll
  GitHub on the same minute (one ghcache read answers all), and it exits after 5 idle minutes (the next pass starts it again).
  `.runs/lanes.json` lists its lanes; the watchdog, observer and recover see them as virtual `run-<n>` rows. The #364 safety net
  stops such a lane with `.runs/<n>/lanes_stop` instead of killing a window.
- Resolve runs are cloud sessions on the PR's branch: the watchdog's #262 backstop (`watchdog.resolve_start`, no wait; a round
  counts as running for `conflicts.RESOLVE_WAIT_MIN` = 40 min while the head does not move) and the resolve / red-CI fix inside a
  cloud lane's flow (`runner.remote_task`). Local `run-<n>` lanes (`local_lanes`) keep their local worker.
- The orchestrator's reviews and fixes: `runner.py <n> --cloud-review` / `runner.py <n> --cloud-fix="<points>"` (ORCHESTRATOR.md). A hand fix of a blocked task starts on its saved rung, else on the issue's labels (#5130). `--cloud-review` answers `refused:` while a review of the same PR diff runs, or once that diff has a PASS (#5578).

Poller limits (#5847): a poller older than the code is not asked to restart while 2 or more retired pollers live, nor within an hour of the last request (it keeps taking picks; asked later). It loads all its code at the start (`code_load.py`, #6209), so a module first used after a pull is not the new file under its old `runner.py`. A retired poller loops every 30 s. A poller over `poller_max_rss_mb` (600) takes no new pick and ends once its lanes finish.

## Play log key for cloud sessions (#715, #1567)
- Cloud sessions read logs with `curl https://oren-game.pages.dev/api/log/summary?days=N` (the proxy adds the key); also `/api/log/raw`, `/api/log/review?day=`, `/api/log/digest?days=`, or `python3 tools/playlog.py day YYYY-MM-DD --by <worker|review|tester|retro|other>`. `summary` and `digest` answers are kept 5 minutes per query string (#5379), so they may be that old; `/api/log/raw` is always current. Send no key header yourself, never ask for the key.
- The key is the **read-only** `LOG_READ_KEY` saved by the owner as a **network secret** of the cloud environment (host `oren-game.pages.dev`, header `x-admin-key`). Keep it out of the repo, cloud session environment and setup scripts. If `LOG_READ_KEY` is set in the session environment, `playlog.py` uses that value and the site counts the request as a PC read, outside the cloud limit. Use the read-only proxy key for cloud reads. Never use the parent `DIAG_KEY`. Same value as the Cloudflare Pages secret `LOG_READ_KEY` (project oren-game). No session ever sees or writes the value.
- It is **read-only**: `oren2/cf/tools/make_worker.py` accepts it for GET under `/api/log` only; every write and every admin endpoint refuses it (`oren2/tests/eventlog.test.js`).
- Read limit (#5974): the raw log costs the site's daily database read limit (used up = the game cannot save). Read a day once and work from the saved file `<HOME>/playlog/<date>.json`. `/api/log/raw` answers 429 to a cloud `playlog.py` after 100 pages a UTC day per starter (`--by`) of ranges that ended over 3 days ago; reads with a local key and newer days have no limit. A test never reads it and never starts the retro's headless claude (`tools/runner/testguard.py`: `play_read`, `real_claude`).
- Start check: `python3 tools/runner/logkey_check.py` (inbox, ask and workers run it first) requests `/api/log/summary?days=1`; 200 = ok, 401 = prints `cloud log key missing` and asks the owner once a day (Hebrew, with the steps) through the owner channel. Test: `tools/runner/test_logkey_check.py`.
- Comments and issues get aggregates only (counts, ids, times), never raw events or kid answers.

## Renew the repo interaction limit (#829, owner steps)
The public repos (INFRA, and GAME once it exists) use the interaction limit "collaborators only"; GitHub ends it after at most 6 months (set 2026-11-28, so it ends by 2027-05-28).
The watchdog (`tools/runner/interaction_limit.py`) reads `expires_at` hourly and alarms the owner (orchestrator + owner push) 14 days before, daily until renewed, at once if the limit is gone. Add the GAME repo to `interaction_limit_repos` in `tools/runner/config.toml` when it exists.
1. When the alarm arrives, run in a terminal, once per public repo (renews for 6 months):
   `gh api -X PUT repos/<owner>/<repo>/interaction-limits -f limit=collaborators_only -f expiry=six_months`
2. Write in the chat "חודש".

## Three repos (#792)
Repo names live ONLY in `tools/runner/config.toml` (`repo` = INFRA/backlog, `game_repo`, `data_repo`; read through `tools/runner/repos.py`). Unset `game_repo` = one-repo mode, as before.
`remote.pr_where(n)` looks for `lane/<n>` in INFRA and GAME (both with a PR = error, nothing guessed); a PR in GAME merges there on its `tests` check, and the runner closes the INFRA issue itself with the GAME PR's full URL as proof (a bare `#5` on an INFRA issue is INFRA #5). Workers write `Fixes <infra>#n` (full ref). `ghcache` reads GAME's PRs in the same GraphQL call (no extra call a minute); dirty keys are per repo. Tests: `tools/runner/test_repos.py`.
A cloud session of a game task holds only the game repo and never adds one (#6890: `add_repo` raises a permission card nobody answers). The runner puts the task (trusted authors) into its prompt; the session reports with a comment on its game PR, or on a game issue `factory report #<n>` when it has no PR; `remote.status` copies the `RESULT:`/`QUESTION:`/`STATUS:`/`CAUSES:` comment to the factory issue once (`tools/runner/game_task.py`). Reviewers post their verdict on the PR, as before. Tests: `tools/runner/test_796_game_worker.py`.

## Repo access check and cloud environment checklist (#795)
`tools/runner/repo_access.py` (deterministic, read-only; `python3 tools/runner/repo_access.py` prints OK/MISSING per repo, exit 1 on a miss) runs in the watchdog tick about hourly and **before every cutover step** (#796/#797). It uses only the names in `config.toml` (`repo`, `game_repo`, `data_repo`), so after the rename to `sw-factory` it just runs again; GitHub redirects do not count as access.
Owner decision 28 Nov: the GitHub App installation and the Claude app have **All repositories** (the agents manage all his projects); the check reports the mode (`all` / `selected`) and needs at least the 3 plan repos.
Three paths, each checked alone: (1) the bots' App token (read + push; an answer without `permissions` = `app-write: unverified`, never a block), (2) the Claude GitHub app (installation mode or repo list, read as the owner because `user/installations` needs a user token; if GitHub refuses it the line says `claude-app: unverified`, mode `unknown`, no alarm, and path (2) rests on (3)), (3) the GitHub token inside the cloud environment: a cloud session runs `python3 tools/runner/repo_access.py probe` (a WRITE check per repo, `git push --dry-run` of a throwaway ref, because public repos pass a read check with no token; prints `CLOUD_PROBE {...}` with the writable repos, names only) and the orchestrator stores that line with `python3 tools/runner/repo_access.py record "<line>"`; no probe younger than 48 h = "unverified" (reported, no alarm), a probe without the repo = MISSING.
Per repo it also reports (never a secret value): visibility, branch rule (required check `tests`, admins included; HTTP 404 = rule removed = MISSING, the proof #797 needs; other errors = unverified), auto-merge, interaction-limit days left (alarm under 14), `DEPLOY_ENABLED` on in exactly one repo, and secret NAMES in GAME (`CLOUDFLARE_API_TOKEN`, `KID_NAME`). `LOG_READ_KEY` is a Pages secret and a network secret of the cloud environment, not a GitHub secret: it is covered by the existing "missing in the cloud environment" path above.
A miss = one Hebrew line (orchestrator + owner push) naming the repo and the exact item, once per change (not per tick; recovery clears it). A missing ACCESS item stops cloud starts for that repo only (state `.runs/repo_access.json`, `repo_access.blocked`). No popup, no approval ask.
Cloud environment checklist (owner part, one to-do item in #895): claude.ai/code > Settings > Environments > the runner's environment: (a) its GitHub token / repository access covers All repositories (or at least INFRA, GAME, DATA by name); (b) Network secrets: the read-only key for host `oren-game.pages.dev` and header `x-admin-key`; (c) Network access unchanged; Save. Then the next check turns green by itself.
Tests: `tools/runner/test_repo_access.py`.
