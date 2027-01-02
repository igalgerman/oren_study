# Plan: three repos (infra, game, data), reviewed 28 Nov 2026 (#687, #788, #813)

Status: **APPROVED by the owner** (`python3 tools/runner/owner_q.py gate #687` prints OPEN). Reviewed on 28 Nov (#813).
This document is the map. The issues are the source of truth for each step's Acceptance: #789-#797, #814, #815, #854.
Nothing is moved, deleted or made private by this document.

Names used here (chosen by the owner 28 Nov; GAME and DATA already exist, both empty, created in #789):
**INFRA** = today's repo `igalgerman/oren_study` until the end of the move; then a FRESH public repo `igalgerman/sw-factory`
takes the tools and the backlog and today's repo becomes a private frozen archive (NO rename, section 4b, #1606), **GAME** = `igalgerman/learn-quest` (PUBLIC, clean history),
**DATA** = `igalgerman/family-vault` (PRIVATE, Actions off). Config values (#792): `repo = oren_study` (set to `sw-factory` at the switch, section 4b),
`game_repo = learn-quest`, `data_repo = family-vault`.

## 0. Owner decisions (28 Nov, binding)

| | Decision | Where it lands |
|---|---|---|
| a | The game KEEPS the kid's real name for the kid. The public source holds `{{KID_NAME}}`; the build injects the name from a private secret; a CI check keeps the name out of the source. No rename, no re-voice. | #791 |
| b | Privacy step 0 = #783-#787 (scrub of GitHub writes, phone-links issue, play data never on GitHub, one-time clean-up). | #783-#787 |
| c | The hardening #800 goes FIRST, before any repo move. | every step below is blocked by #800 |
| d | ONE day of watching (it was a week), then the clean-up. ~~INFRA stays public~~ replaced by decision j (1 Dec): no GitHub Pro stays. | #797 |
| e | The infra (GitHub App, Claude cloud environment, runner) has access to all 3 repos, so nothing ever asks the owner. | #789, #795 |
| f | One backlog, in INFRA. Issues are OFF in GAME and DATA. | #792, #796 |
| g | The kid's saves and progress stay in Cloudflare (D1) and must not change. | #815, #796 |
| h | NO quiet-hour freeze. INFRA keeps working as today; GAME follows through a mirror, proves itself on a preview site, then ONE deploy switch flips (minutes). | #854, #815, #796 |
| i | ~~The infra repo is renamed `sw-factory`~~ replaced by decision j (1 Dec). | #792, #795, #796 |
| j | **1 Dec (owner, recorded on #787; plan #1606):** NO rename. At the END of the move (5-6 Dec) a FRESH public repo `sw-factory` is started for tools and backlog; today's INFRA repo becomes a private, frozen archive. This also removes the kid's name from the live repo name. Replaces the 28 Nov points d (stays public) and i (rename). | #1606, #796, #797 |

## 1. What goes where

| repo | content | today's paths |
|---|---|---|
| INFRA (public; from the switch of section 4b the fresh `sw-factory`) | runner, watchdog, panel, canary, owner questions, agent rules, the backlog, owner reports | `tools/`, `.claude/`, `docs/`, `FLOW.md`, `ORCHESTRATOR.md`, `HOWTO.md` |
| GAME (public, clean history) | the game and its website, with the placeholder instead of the name | `oren2/` without its `docs/`, `oren2/ci` (#794), the 3 game workflows, `GLOSSARY.md`, a game `CLAUDE.md` with the worker rules, the session guard of #800 |
| DATA (private) | documents and summaries about the kid's real play | personal docs and real-play screenshots (#790), retro and play summaries. Never the raw play log, family codes or keys |

Not in any repo, unchanged: the play log on the PC (`~/.oren/`), the keys on the PC, and everything in Cloudflare
(saves, event log, voice recordings, the Pages secrets).

## 2. Order of steps

Every step is blocked by #800 (decision c). Tracks A, B and C run side by side; the rest is one line.

| # | Step | Issue | Who | Waits for | Way back |
|---|---|---|---|---|---|
| S | Hardening: trusted authors, session guard; then the cloud permission mode | #800, then #778 (PR #780) | lanes | none | revert the PR |
| 0 | Privacy step 0 | #783 (done), #785, #786, #787 | lanes; owner says yes to the clean-up list | #783 | edits cannot be undone: that is why #787 lists first |
| 1 | Sitting A: create GAME and DATA, app access to the 3 repos, e-mail privacy | #789 | **owner, 15 min** | #800, #785, #786 | delete the empty repos |
| A1 | Runner knows two repos: route, lookups, keys by repo + number | #792 | lane | #800, #778 | `game_repo` unset = today's behaviour |
| A2 | Cloud sessions start in the right repo; local GAME checkout | #793 | lane | #792 | config line |
| A3 | Access check and alarm for all 3 repos | #795 | lane + owner (cloud environment, 5 min) | #789, #792, #793 | check only, changes nothing |
| B1 | CI helpers move into the game tree | #794 (PR #802) | lane | #800 | revert the PR |
| B2 | Placeholder in the source, name injected at build | #791 | lane + **owner, 2 min** (one command sets the secret) | #794 | revert the PR; the secret stays unused |
| B3 | Deploy switch, failures to the one backlog, database guard | #815 | lane | #794, #791 | revert the PR |
| C1 | Personal docs and real-play screenshots to DATA | #790 | lane; owner says yes to the list | #789, #786, #787 | files stay in INFRA history |
| T | Split tools: clean export, port open PRs, settings check, way back | #814 | lane | #794 | tools only |
| M | Mirror job: GAME follows INFRA main after every merge | #854 | lane | #800, #814, #789 | `mirror.py --stop` |
| 2 | Gradual cutover: preview proof, one flip, routing, stop mirror (parts A-E; part F is cancelled) | #796 | executor + **owner, 10 min once** | all above | flip back (section 4) |
| 3 | ONE day watch, then the clean-up PR (game tree leaves INFRA) | #797 | **owner, 2 min** | #796 flip | the one deploy switch, before the clean-up PR |
| 4 | Repo move end: fresh public `sw-factory`, re-file the open issues, set everything up again, then freeze and privatise the old repo (section 4b) | #1606 (plan), tasks filed in the comment there | executor + **owner, one script + a few clicks** | #797 clean-up PR green | before the old repo is made private: the old repo is still whole (section 4b) |

Changes made by the review, with the reason:
- #800 was not in the chain at all; now it is first (decision c). PR #802 had no `no-automerge` label, so the runner could have merged a workflow change by itself; the label is on now.
- #788 is done, so it is no longer a blocker. #787 no longer blocks #789 and #791: neither depends on the clean-up, and #787 waits for an owner answer, so it would have stalled the two longest steps.
- #791 now waits for #794: both change `deploy.yml` and the build.
- The end-to-end canary of #793 needed content in GAME, which only #796 creates (a loop). It moved to part A of #796.
- Two gaps got their own issues: #814 (nobody built the export, the PR porting or the way back) and #815 (the deploy path).

## 3. How it works across the repos

- **Backlog and numbers**: issues live only in INFRA, which is today's repo, so every existing issue and PR number keeps working.
  GAME is new: its PR numbers start at 1 and will collide with small INFRA issue numbers. So the runner keys its state by
  repo + number, writes PR references on INFRA issues as full URLs, and closes the INFRA issue itself after merge + deploy;
  the `Closes` keyword is a bonus (#792). Old `#n` notes inside game code keep pointing at the INFRA backlog.
- **Route**: one rule decides the repo of an issue (`core` is always GAME; one label for the rest), set by triage, with a
  one-time backfill of the open issues and self-recovery from a wrong route (#793).
- **Cloud sessions**: a session starts in the repo of the checkout it is launched from, so the PC keeps a second checkout
  (GAME) kept current by the main sync. A game session reads its rules from GAME's own `CLAUDE.md` and its issue from INFRA.
  Three access paths must cover ALL repositories of the account (owner decision 28 Nov: the agents manage all his projects); the check verifies at least the 3 plan repos: the bots' App, the Claude GitHub app, the token in the cloud environment (#795).
- **CI**: the game suites, deploy and preview run in GAME (public, free). INFRA keeps ONE job named `tests` (the tools tests).
- **Deploy**: same Cloudflare Pages project, same database, same site address. One Actions variable `DEPLOY_ENABLED` per repo;
  exactly one repo has it on. Deploy and tour failures are opened as issues in INFRA by the watchdog, because GAME has no
  issues and its workflow token cannot write to INFRA (#815).
- **Secrets**: GitHub secrets cannot be copied, they are set again. GAME gets a NEW `CLOUDFLARE_API_TOKEN` (four permissions,
  listed in #796) and `KID_NAME`. The old token stays in INFRA as the way back and is revoked in #797. `LOG_READ_KEY`, the
  voice keys and the diag key are Cloudflare Pages secrets: they stay with the Pages project and do not move.
- **The name** (#791): one secret holds every written form (Hebrew, Hebrew with nikud, Latin), set by a script from the private
  file on the PC, never typed. It is set in INFRA first, because #791 merges and deploys there before the cutover. Production
  stops when the secret is missing; tests, previews and local builds use one fixed dummy name (tester screenshots land in
  public PR comments). What this protects: the source, the history and code search. What it does not: the live site shows the
  name to every visitor, as today, and technical identifiers (folder, site address, repo name) keep their names.
- **Voice**: recordings are stored in the same database as the saves, keyed by the sentence text. The voice tools must read
  the BUILT text: today `pregen.js` reads source parts and has sentences with the name inside the tool. A hash gate in the
  deploy job proves the sentence list is the same before anything goes live (#791).

## 4. The cutover and the way back (#796)

No freeze (decision h). INFRA keeps merging and deploying exactly as today during the whole migration.

1. **Build**: GAME (`learn-quest`) gets the exported tree with the verify step (no name, no personal e-mail, no personal docs,
   neutral author). The mirror job (#854, runs in the PC watchdog) applies the delta of every INFRA merge to GAME as a PR with
   the normal `tests` gate; `mirror.py --status` shows the lag. GAME settings equal INFRA's. The owner does ONE sitting (10 min):
   the new Cloudflare token and two commands. `DEPLOY_ENABLED` is off in GAME.
2. **Preview proof, one day**: GAME deploys every main to a separate PREVIEW Pages project (no production database, no saves
   binding) and each preview is compared with the live site (same sentence list, voice-missing not higher, smoke check). One
   canary issue goes through GAME. Green for 24 hours with at least 3 mirrored merges.
3. **The flip (#815, #796 part C)**: saves export and row counts to the private folder; preconditions (mirror lag 0, both `tests` green,
   last comparison green, GAME main passes the production deploy path (status `deploy-path`, #6803), no deploy running); hold game-tree merges in INFRA -> INFRA `DEPLOY_ENABLED` off -> lag 0 again -> GAME
   `DEPLOY_ENABLED` on -> one deploy from GAME -> release the hold. **How long it freezes merges: only game-tree merges wait; target
   under 5 minutes, hard limit 15 (the hold expires by itself). Everything else keeps running.** Then the checks: same database
   bound, counts not lower, a test family code still loads, same sentence list, smoke check and regression tour green.
4. **Routing**: `game_repo` in the runner config, open issues get their route, new game issues go to GAME. In-flight game PRs
   finish in INFRA and are mirrored (delta apply keeps GAME-only commits); conflicts are ported (`port_pr.py`) or go back to ready.
5. **Stop the mirror** when no game PR is open in INFRA and the one-day watch (#797) is green; the game tree leaves INFRA in the
   #797 clean-up PR.
6. **Fresh repository** `sw-factory` for tools and backlog, last (section 4b). No rename.

Way back until #797 removes the game tree from INFRA:
- Site wrong: Cloudflare Pages rollback to the previous deployment (one click, no GitHub).
- Flow wrong, the flip back: GAME switch off, INFRA switch on, one INFRA deploy (minutes). INFRA stayed a full copy; if PRs were
  already merged in GAME, first `export.py --back`.
- The database is never touched by any of this: same project, same binding, and `deploy.sh` may no longer create or rebind one (#815).

## 4b. Fresh repository for tools and backlog, old repo becomes a private archive (decision j, #1606; replaces the rename of #796 part F)

This section is the plan only. It changes no setting and creates no repository; the tasks below are filed as issues.

**Why**: the old repo's history and issue text stay public while it is public (scrubbed, but never perfectly). A rename keeps all of that. A fresh repo starts clean, and the old one is closed to the public. There is no rename, so the old name is never freed or redirected: the old URL simply turns private.

**1. Name**: `igalgerman/sw-factory` (recommended; hyphen, no kid name). It is set through the existing `repo` value of `tools/runner/config.toml` (and `projects.toml` `[project.infra]`, `repo` of #792/#956): one line each, no repo name is hard-coded in tools (`tools/test_projects.py` keeps it so). The new repo starts PUBLIC, empty, with ONE squashed first commit of the current INFRA tree (no history; neutral author like GAME, #789 e-mail privacy), made by the executor with `tools/split/export.py` (#814) in an INFRA mode.

**2. How open work reaches it** (issues cannot be transferred from a private to a public repo, and the old history must not follow). One script, `tools/split/refile.py` (task T2), run by the executor in two steps like #787: a dry run first, then apply.
- Scope: OPEN issues and open PRs' issues only. Closed issues and merged PRs stay in the archive (their numbers are never reused for work). Open PRs are not carried: the lane branch is re-pushed to the new repo and its issue is re-queued (`ready-for-agent`), the runner opens a new PR.
- Need check (#5022, owner rule 29 of #4342): an open issue with the cleaner's shelf label (`someday`) is not copied (`skip-need`, it stays readable in the archive); an owner or game task with an open cleaner question moves (no answer = keep). `--apply` refuses unless a weekly full cleaner pass really ran in the last 7 days (not skipped, failed, cut or a `--check` dry run, #5024) (the dry run warns; `--reverse` needs none). The list file (outside the repo) is what the owner reads before the move: "moves" and "stays, with the reason", with Hebrew titles, and "blocker stays behind" on a mover that waits on an issue that stays.
- Privacy scrub: every title, body and comment goes through the central scrub (`tools/runner/scrub.py`, #783) and the play-data rule (#786) BEFORE it is written; a text that still matches the name list or looks like play data is skipped and listed (never copied). Bodies get ONE short line `Re-filed from <old repo>#<old n>`; the old link is a plain number, not a link, so it does not expose the archive.
- Numbers: the new repo numbers restart at 1. The script writes a map file `old -> new` OUTSIDE the repo (private data folder), and rewrites in the new bodies every `#n`, `Blocked by: #n`, `Fixes #n` and full issue URL through that map (a number not in the map, for example a closed issue, becomes `(done, old #n)`, never a live link). Order of creation: smallest old number first, `Blocked by` lines are fixed in a second pass once all new numbers exist.
- Labels: the full label set (lanes, P-levels, tiers, `model:*`, `core`, `pack`, `spec`, `manual`, `needs-*`, `ready-*`, `blocked`) is created first with the same names and colours (`gh api repos/.../labels`), then copied per issue; `in-progress` is dropped (the runner re-sets it). Run state under `.runs/` is keyed by repo + number (#792): runs of old numbers are closed by the runner before the switch, none is carried.
- Pinned and special issues are created FRESH, not copied: the owner questions issue (pinned; `owner_q.py` finds it by title/label, so its number changes in config: `console_project`, `tools/runner/config.toml` gate keys), the owner to-do issue (#895), the canary issue (#330), the 'Polish backlog' issues, the recover issue (`recover_issue`), the phone-links issue, the renewal reminder of the interaction limit (#829). Open questions are re-asked as new questions (one question per decision, in Hebrew); an answered gate in the archive does NOT carry over (a gate is open only by a new owner answer record), so the executor re-asks only the ones still needed and lists them in the hand-over comment.
- Reports: the owner reports page and the console read the issue numbers from config; one run of the console mirror after the switch.
- Check after apply: counts (old open = new created + skipped), zero scrub hits on a fresh scan of the new repo, every `Blocked by` resolves, labels equal; the result line (counts only) is posted on #1606.

**3. What must be set up again in the new repo** (GitHub secrets, variables and apps do not move). `O` = owner click, `S` = ready script for the owner (#1486: backs up first, changes nothing if unexpected, says how to undo; agents never run it), `E` = executor does it with the App token / own login.

| What | Detail | Who |
|---|---|---|
| Create the repo | public, empty, Issues ON, no Pages, no wiki; created by the owner login or script | `S` (one command: `gh repo create`, settings below) |
| Branch rule | required check `tests`, no force push, no deletion, applies to admins; compare with `tools/split/game_settings.py --check` (INFRA mode) | `S` |
| Auto-merge + squash | allowed; auto-delete head branches; merge commit e-mail privacy on | `S` |
| Interaction limit | collaborators-only, renew before expiry (new reminder issue replaces #829); fork PR workflows need approval | `S` |
| Actions secrets | `CLOUDFLARE_API_TOKEN` only if an INFRA workflow still deploys (none expected after #797); other INFRA workflow secrets listed by `grep secrets\.` in `.github/workflows` | `O` for values (typed in GitHub, never in chat), the list is made by `E` |
| Actions variables | `DEPLOY_ENABLED` stays OFF in INFRA (the game deploys from GAME), others from the workflow grep | `E` |
| GitHub App (bots) | install on the new repo ('All repositories' already covers it: the #795 check says so; if the App is on selected repos, one click in the App settings) | `O` only if the check fails |
| Claude GitHub app | same: 'All repositories' covers the new repo; check by #795 | `O` only if the check fails |
| Cloud environment | the Claude cloud environment that runs the runner sessions: select the new repo, one dry session reads an issue and pushes a branch (#795 cloud path) | `O` (3 Hebrew steps in a to-do item) + `E` check |
| Scheduled cloud tasks | AI observer, retro, any `create_trigger` task that names the old repo or its issue numbers: list them, update prompts and repo | `E` (via update_trigger) |
| Webhooks | `gh api repos/<old>/hooks`; recreate any in the new repo; none expected | `E` |
| Pages / deploy | none: Pages belongs to GAME's Cloudflare project; INFRA has none | none |
| Links in the console and scripts | `config.toml` (`repo`, `console_project`, owner-q issue number, `recover_issue`), `projects.toml`, `docs/agents/*`, `HOWTO.md`, `FLOW.md`, `CLAUDE.md`, `setup` scripts, console mirror, phone links, Claude artifact, Telegram or bookmarks: list what does NOT redirect (everything: there is no redirect, because there is no rename) | `E` fixes in one PR; `O` only for phone bookmarks (one to-do item) |
| Git remotes | PC main checkout, worktrees, the GAME checkout's INFRA reference: `git remote set-url origin` to the new URL; the old repo stays as remote `old` read-only | `S` (one script, backs up `.git/config` first) |
| Local state | `tools/runner/.runs` is keyed by repo + number: archive it, start clean; ghcache/GraphQL read the repo from config | `E` |

**4. Order, against the one-day watch (#797), and the way back**
1. Preconditions: the #797 watch day is green and its clean-up PR is merged (the game tree is out of INFRA; INFRA CI is the one `tests` job). The move-end must NOT start during the watch day (`cutover_watch.py` would count it as a failure).
2. Prepare (no switch yet, no freeze): create the empty repo, labels, settings, `refile.py --dry-run`, the setup list above checked by a new `repo_access.py` mode.
3. Freeze point (short, announced in the owner to-do list): the runner stops starting new runs (`merge_block` hold, as in #815), in-flight runs finish or are parked; `refile.py --apply`; fresh pinned issues; config + remote switch PR in the new repo; one infra canary green in the new repo. Target 1 hour, hard limit 3 hours; the game is not affected (GAME and the live site never stop).
4. Switch: `repo = "igalgerman/sw-factory"`, runner restarts, all scheduled cloud tasks updated, `repo_access.py` green for the 3 repos plus the archive check.
5. Archive: only after one full green day in the new repo (a second watch, `cutover_watch.py` style, same nine items for the new repo) the old repo is FROZEN first, then made private. Frozen means: workflows disabled (`actions/permissions` off), branch rule left as is, no new issues or PRs (archived = read-only), the interaction limit stays. The private Free plan has no branch rule and metered CI, so the repo must be frozen before the visibility change, never after. Then the owner changes it to private (`O`, one click or script, 3 Hebrew steps); a check proves `private = true` and that no workflow can run.

**Way back**: before step 5 the old repo is untouched and still the full copy: set `repo` back to the old name and re-point the remotes (the new repo's issues are then re-filed back or ignored). After step 5 (private + archived) the way back is: un-archive and make public again (one owner click, `O`), still whole, but work done in the new repo meanwhile has to be re-filed back with the same script in reverse mode. So the point of no return is the visibility change, and it comes last, one day after everything else is green.

**What the old repo keeps**: all history, closed issues and PRs, as a private frozen archive (read by the owner only). Deleting it, or asking GitHub Support to purge caches, stays out of scope (owner decision, later).

**Tasks (filed with `tools/file.py`, order and P-level in the comment on #1606)**: T1 `repo_access.py` and `game_settings.py` get an INFRA mode for the fresh repo (settings and apps check, P1); T2 `tools/split/refile.py` with tests (dry run, scrub, number map, Blocked-by rewrite, labels, idempotent; P1, blocked by T1); T3 owner scripts: create repo + settings and the remote switch (`#1486` shape, P1, blocked by T1); T4 the switch PR: config, `projects.toml`, docs, scheduled cloud tasks, pinned issues fresh (P1, blocked by T2, T3); T5 freeze + privatise script for the old repo, with the 'new repo green for a day' check (P2, blocked by T4). #796 (part F) and #797 point here.

## 5. Review findings

| Area | Risk found | Fix | Issue |
|---|---|---|---|
| Deploy during cutover | Two repos with the deploy workflow and a 15-minute cron on one Pages project: an old tree can go live over a new one | One switch per repo, exactly one on, alarm otherwise | #815, #795 |
| Deploy during cutover | Failed deploys and tours open issues in their own repo; GAME has none, so they would be silent | The watchdog opens them in INFRA | #815 |
| Deploy during cutover | 9 open PRs touched the game tree when measured; a clean history cannot take their branches | No freeze: they finish in INFRA and the mirror carries them; conflicts are ported as diffs | #854, #814, #796 |
| Saves (decision g) | `deploy.sh` creates and binds a new database when it finds none; a new token makes that possible | Never create or rebind without an explicit flag; export + counts before, compare after; never recreate the Pages project | #815, #796 |
| Rate limits | Limits are per identity, not per repo: the split adds no budget. Searching both repos for every PR would double the calls | Look in ONE repo by route; one batched read covers both repos; calls per repo on the dashboard | #792 |
| Secrets | #791 merges in INFRA, but its owner step put the secret in GAME, and a missing secret meant 'use the dummy': production would have shown and voiced the dummy name | Secret in INFRA before the merge; production stops without it | #791 |
| Secrets | Typing a name with nikud by hand cannot be byte-exact, so recordings would be missed | One script sets it from the private file | #791 |
| Secrets | The cutover asked to revoke the old Cloudflare token, which kills the way back; the Hebrew step listed one permission of four; `LOG_READ_KEY` was listed as a GitHub secret | Keep the old token until #797; list the four; it is a Pages secret | #796, #797 |
| Cloud environment | Access is three separate things (bots' App, Claude app, environment token), each can fail alone | 'All repositories' on each path (owner decision 28 Nov); the check verifies at least the 3 plan repos | #789, #795 |
| Cloud environment | Sessions start from a local checkout; there is none for GAME. The canary needed a GAME that did not exist yet | Second checkout + sync; canary in the rehearsal | #793, #796 |
| Numbers | GAME PR numbers restart at 1; bare `#n` and `Closes #n` point at the wrong thing | Keys by repo + number, full URLs, the runner closes the issue | #792 |
| Branch protection | Today: required check `tests`, admins included (checked 28 Nov). A new repo has none of it, and no interaction limit, auto-merge setting or session guard | A settings check that compares GAME with INFRA; the owner applies it with one command | #814, #796 |
| Branch protection | A private repo on the Free plan would have no branch protection and no auto-merge | The old repo is frozen first and nothing runs in it after it is private; the new public repo gets the rule and the check before the switch (section 4b) | #1606, #797 |
| Clean history | A neutral first commit is lost at the first squash merge: the merge commit carries the PR author's e-mail | E-mail privacy on before the first commit; neutral git identity in the GAME checkout; the merge guard refuses other e-mails | #789, #814 |
| Voice cache | The Actions caches (pregen state, voice-check marks) do not move to a new repo: a restart from zero would re-ask for every sentence and spend the daily limits | The first run must make 0 new recordings and no check burst | #815 |
| Voice cache | Preview builds with the dummy name add recordings to the production store | One fixed dummy name: at most one extra set | #791 |
| Rollback | After the switch INFRA still holds a second copy of the game | The merge guard refuses NEW game PRs there; the mirror covers in-flight ones; it leaves INFRA after the watch day | #814, #854, #797 |

## 6. Cost

- **CI minutes** (public repos are free; private ones are metered). The fresh `sw-factory` is public, so it has no quota to watch; the private archive runs no workflows (frozen first, section 4b).
  Measured 28 Nov: 202 `tests` runs and 74 deploy runs in the last 24 hours; a shard takes 3-5 minutes, the tools job 25 seconds.
  All of the heavy part stays in public GAME: free. The fresh INFRA is public and free too. The old estimate for a private INFRA (about 1 billed minute per run, if half of
  today's runs are tooling PRs, that is about 3,000 minutes a month (estimate; the share was not measured) against 2,000 free on
  Free and 3,000 on Pro) is dropped. Making everything private at today's pace would
  cost hundreds of dollars a month, so the game stays public.
- **GitHub plan**: stays Free. No Pro (owner decision 28 Nov).
- **Tokens and lanes** (estimate, not measured): 8 lane issues are left (#790-#795, #814, #815) besides #800 and #778, four of
  them Opus, most with an Opus review, three with a tester. About 25-35 lane-hours, roughly 5-10% of one week's budget at the
  governor's prior of 0.20 week-% per lane-hour. At most 3 of them run at once, because tracks A and B are each a serial line
  through the same files; the other lanes keep doing game work.
- **Side cost**: #791 rewrites every sentence with the name in the core text files, so open core PRs will conflict with it
  once. There is no freeze hour any more (decision h): only game-tree merges wait during the flip, target under 5 minutes.
- **Elapsed time** (estimate): about two days of lane work, one day of preview proof, a flip of minutes, one day of watching.
- **Owner time**: about 45 minutes in four sittings, no quiet hour needed. A (after #800): the #791 command, about 10 minutes, plus
  two yes answers (#787 list, #790 list); the repos already exist (#789). B: the #796 sitting, 10 minutes (token and two commands),
  plus the #795 cloud-environment check, 5 minutes. C: the day after, 2 minutes (#797). D: the move end (section 4b): the ready scripts, the cloud-environment steps and the privatise click, about 15 minutes in total (replaces the rename click).

## 7. Owner-only steps and what is still open

Only the owner can: answer gates and questions; create repos; change visibility; change app access and the cloud environment;
create tokens and secrets; apply repo settings; decide on the GitHub plan. Each such step has 3 Hebrew steps inside its issue
(#790, #791, #795, #796, #797; #789 is done) and the move end (#1606 tasks, ready scripts).

Open for the owner:
Decided by the owner on 28 Nov (no open question left here):
1. (Changed 1 Dec by decision j: the old repo becomes a private archive and a fresh public repo takes over, no GitHub Pro, section 4b.) The public repo's privacy rests on four things: the step 0 scrub (#783-#787), the private DATA repo, the collaborators-only interaction limit (renew before 2027-05-28, #829) and the #800 author filter.
2. The GitHub App and the Claude cloud environment get 'All repositories' (#789, #795); the access check verifies at least the 3 plan repos.

## 8. What is public today and what cannot be removed

- In the tree: the name inside kid sentences and their built copies, personal docs and screenshots, the age and traits line in
  `CLAUDE.md`. Fixed by #791 (placeholder), #790 (DATA) and the clean GAME history.
- On GitHub: issue and PR titles, bodies and comments with the name or play data. Fixed by #783-#787.
- In the git history of INFRA (606 commits from 3 authors, one with a personal e-mail; 526 files; measured 28 Nov): stays public
  until the old repo is made private at the move end (section 4b, decision j); the step 0 scrub is the protection until then. GAME and the fresh `sw-factory` start clean and never get that history.
- Cannot be removed: anything already cloned, cached or archived; the name inside the site address and the repo name; the name
  on the live site itself. Nothing here is a guarantee; that is why the scrub and the private DATA repo matter.

## Out of scope
Renaming the site, the Pages project or the folders, and renaming the old INFRA repo (decision j: no rename; the fresh repo is IN scope, section 4b). Deleting old history or asking GitHub Support to purge caches (owner decision, later).
