---
name: three-repos
description: The move to three repos (infra, the game, private data): what each repo is, the owner's rules, the ordered steps T1-T5 with their issues, live status by script, what waits for the owner. Read at the start of the orchestrator, inspector and executor roles, by inbox and workers only when an issue touches the move, and by any role before touching anything about repos, the cutover, the fresh sw-factory repo or the old archive.
---

# Three repos: infra, game, data (#2011)

Slack talk with the dot (Roy) during the move follows `docs/agents/dot-protocol.md` (receipt, ETA, nudge, read-back, numbered parts).

Owner, exact words: "infra, the game and private data. this is the repos". The game is meant to LEAVE this repo. The move must be finished, never dropped. It starts only on the GO line plus the owner's one time answer, not on a date.

## Live status (script, never notes)
Run `python3 tools/runner/three_repos.py` (every step, its issue, status; `unknown` where no tool shows it). `python3 tools/runner/startup.py state` prints one `three repos:` line of it. Do not copy a status into notes or a comment: it is old at once. Not an issue state, so read it yourself: proof run and mirror lag `python3 tools/split/mirror.py --status`, the watch day `python3 tools/runner/cutover_watch.py`, access `python3 tools/runner/repo_access.py`, owner gate `python3 tools/runner/owner_q.py gate #n`.
Mirror off or more than 24 h behind while #796 is open (no `game_checkout`, paused): the alarm MIRROR-OFF names the fix; `mirror.py --stop` ends it (#6495). A catch-up mirror PR (changes older than 24 h) opens with auto-merge off: review it (private-content check), then merge by hand.
GO line before the flip (#3364): `python3 tools/split/deploy_flip.py --check` (read-only) prints each precondition and ends `GO` or `NO-GO: <list>`; `three_repos.py line` shows GO/NO-GO since when. After 8 h of GO with 3 mirrored merges the watchdog asks the owner ONE question for the flip time.
The watchdog alarms (`THREE-REPOS-STALLED`) when a ready move issue has had no start for 60 min (`three_repos.py`, `STALL_MIN`).

## The three repos
| | repo | what | visibility |
|---|---|---|---|
| INFRA | `oren_study` today; the fresh `sw-factory` after the move end | runner, watchdog, panel, owner questions, agent rules, the ONE backlog, reports | public |
| GAME | `learn-quest` (config `game_repo`) | the game and its website, placeholder instead of the kid's name, clean history | public |
| DATA | `family-vault` (config `data_repo`) | documents and summaries about the kid's real play; never the raw play log, family codes or keys | private (Actions off) |
Not in any repo: the play log (the PC; on a server its own user, #5516) and everything in Cloudflare (saves, event log, voice, Pages secrets).

## Owner decisions (digest of plan sections 0 and 4b; neutral text)
- The game keeps the kid's real name for the kid; the public source holds the placeholder, the build injects the name from a secret (#791). No rename, no re-voice.
- Privacy step 0 (#783-#787) and the hardening (#800) come before any move.
- The infra (GitHub App, Claude cloud environment, runner) has access to ALL repos; nothing ever asks the owner for access.
- One backlog, in INFRA. Issues are off in GAME and DATA.
- The kid's saves and progress stay in Cloudflare (D1) and must not change.
- NO freeze: INFRA keeps working as today; GAME follows through a mirror, proves itself on a preview site, then ONE deploy switch flips (minutes; only game-tree merges wait, target 5 min, limit 15).
- Stays on the free GitHub plan. INFRA public, DATA private. No rename (#1606): at the end a FRESH public `sw-factory` takes tools and backlog, the old repo becomes a frozen private archive (point of no return = the visibility change, last, one day after everything is green).
- Owner steps come as ready scripts with `--check` and an undo (#1486), never manual lists. The owner's time is about 45 min in four sittings.

## Steps in order (issue of each; status live from the script)
| step | what | issue |
|---|---|---|
| earlier | hardening, privacy, repos created, runner knows 2 repos, cloud sessions, access check, CI to the game tree, placeholder, DATA move, deploy switch, mirror, plan | #687 #789 #790 #791 #792 #793 #794 #795 #814 #815 #854 #1606 |
| cutover | mirror + 24 h preview proof, ONE deploy flip to GAME (owner sitting) | #796 |
| watch | one day watch, then the clean-up PR (game tree leaves INFRA; sets `game_checkout`) | #797 |
| T1 | access + settings check for the fresh repo, archive check | #1633 |
| T2 | `tools/split/refile.py`: re-file open issues (scrub, number map, Blocked-by, labels) | #1634 (after T1) |
| T3 | owner scripts: create repo + settings, remote switch | #1635 (after T1) |
| T4 | the switch: re-file, config, docs, scheduled tasks, pinned issues fresh | #1636 (after T2, T3, watch) |
| T5 | freeze the old repo, then private archive (needs one green day in the new repo) | #1637 (after T4) |
T4 must NOT start during the watch day (`cutover_watch.py` would count it as a failure). Way back: see plan section 4 and 4b.

## Blocked on the owner (only he can; each is ONE item in the owner to-do list with at most 3 Hebrew steps)
- The cutover sitting (#796): new Cloudflare token, the flip commands.
- The merge OK of every `no-automerge` PR: #796, #797 clean-up, #1636, #1637 (`owner_q.py gate #n` must print OPEN).
- The #797 old-token deletion; the cloud-environment re-select for the new repo (#1636); phone bookmarks.
- The privatise click of T5 (old repo to private) is owner-only. The T3 scripts (create repo, remote switch) agents run only via `tools/runner/script_gate.py` after an independent Opus approver approves (#2422, #3644); script_gate's approver denies a script that really does a hard stop (#5726: judged by what it does, not by words), and a script it refuses stays an owner to-do card.
Everything else the roles decide and say what they decided. A role that finds the move idle starts or unblocks it at once (CLAUDE.md "Be proactive").

## Rules for roles
- Orchestrator: every turn, check the three-repos line; a ready move issue waits for no one. Inspector: read the state by script, report neutral conclusions. Executor: owner scripts and non-code move tasks. Inbox: an issue about repos, deploy, mirror or the archive gets `Blocked by` the step it follows. Workers: read this when the issue touches it.
- No kid name and no play data in any text about the move. Full detail: `docs/plan-three-repos.md` (sections 0-4b).
