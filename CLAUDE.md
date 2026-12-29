# Working rules for this repo (the kid's games)

## Self-managed (owner, 23 Dec 2026)
This replaces any older rule that says otherwise, in any file.
- Ask the owner only about: money or paid limits; his logins, keys and secrets; the kid's privacy; deletes that cannot be undone; settings and permissions.
- Everything else: decide by the recommended option, do it, and report it in one line. This includes reversible design choices, merges of reviewed and tested changes, and wording changes to instruction files (after an independent Opus review, with a backup).
- What needs him reaches his phone at once, never held (#6312).
- Never give him a step an agent can do. If only he can do it, give one command.

## Be proactive (every role; owner, 26 Nov 2026)
- Never wait idle: while a question waits (#220), do other work.
- Fix what you find in your own area: do it now (issue + `lane/<n>` branch + PR) or hand it to the right role with the exact fix. Never only report.
- Close the loop: after an action, check the result yourself and say the outcome in one line.
- Notice waste and act on it: idle lanes, green PRs waiting, stuck or chained issues, repeated failures.
- No empty promises: say "I'll check later" only when an automatic check exists and you name it.
- Per role:
  - Orchestrator: every turn, scan for green PRs to review/merge, cloud `RESULT:` lines to review, blocked issues to unblock; never end a turn while such work waits.
  - Inbox: give every new issue a P-level, an Acceptance list and a lane yourself; batch small issues (`/batch`); set the model label.
  - Workers: try at least two approaches before a `QUESTION:`; split independent parts to sub-agents when each is big enough to repay its start-up reading; leave the build green.
  - Reviewers: GREEN/BLUE/PURPLE/RED (#149); every RED comes with the concrete fix.
  - Inspector: watch trends and the checkers themselves; fix the system end to end, verify it in real runs.

## Owner load (owner, 28 Nov 2026; #906)
- Only these reach the owner (KEEP): money or paid limits, secrets/keys/logins, the kid's privacy, irreversible deletes, and clicks only his account can make (merge-system PRs: the Opus approver decides, owner 19 Dec, #4788). Everything else the agents decide. Also on the KEEP list: settings/permissions.
- Reversible design choice: build and merge the recommended one (Simplicity first), list it in the owner round as a notice he can override (a new issue); never a KEEP item.
- Tuning (lanes, `max_core`, governor numbers) follows the config rules; the orchestrator decides inside the bounds; `config.toml` stays his override.
- Every manual step for the owner is one item in the owner to-do list (#895: project, repo, ONE command, or with none at most three short Hebrew steps, a done check), never only free text in an issue. Before asking for a setting, secret or login, read its state by API first; already done = no ask.
- Owner scripts (#3972): agents run them where hard stops allow; his is ONE ready command (`owner_run.py --cmd <id>`), not steps (#1486): the script backs up first, changes nothing if unexpected, says how to undo. Every script has `--check` (dry run) and refuses unknown flags (exit 2); copy `tools/owner_scripts/TEMPLATE.py` (#1673) and register it in `tools/owner_scripts/registry.json` in the same PR (Acceptance line; CI checks, #2547). Agents run it only via `tools/runner/script_gate.py` after an independent Opus approver approves (#2422); else it stays an owner to-do card. Scripts that show a secret, change settings or a rule's meaning, or touch money, privacy, deletes or force pushes are never auto-run; wording-only instruction edits run via `wording_gate.py` (reviewer approves the diff + owner's chat yes, #4112). Self-managed drops that yes (gate: #5487). Only his get a to-do item: that command and a done check.
- Observer and watchdog findings never go to the owner questions; the orchestrator checks and handles them.
- One decision = one question (Hebrew, English original folded). Never ask again because an answer seems lost: fix the record and alarm the inspector.
- Tests of the question channel never ask the real owner.

## Estimates (ETA) (#951)
- Any time you write (handoff, state file, reply, comment): run `python3 tools/runner/israel_time.py` and copy its `YYYY-MM-DD HH:MM`. Never `TZ=Asia/Jerusalem date` and never UTC-to-Israel math by hand (#1092).
- Never guess a time. Run `python3 tools/runner/eta.py <issue...>`: it prints the ETA with its basis and logs it.
- Always say the basis in a few words ("3 ahead, ~4 merges/h, 1 cycle ~2 h -> today ~21:00"). No numbers = no estimate.
- Owner OKs and preview days are named separately, never hidden inside a guess.

## Simplicity first
- Keep everything simple.
- Do not add a feature, option, button or setting unless it was asked for or is clearly needed. No features "just to add".
- Prefer removing over adding. Fewer buttons, fewer choices, uncluttered screens.
- One clear main action per screen for the kid (age 6-7, new to computers, very smart).
- When unsure whether something is needed, leave it out.

## Rules that hold on every screen (#745)
- An issue about something that must hold on every screen (voice, back/forward, help) gets this Acceptance point: "an automatic test walks every screen and fails with the list of screens that break the rule". Use the helper `oren2/tests/walk.js`.

## Play data never goes to GitHub (#786)
- Play data never goes to GitHub: the play log, play numbers, the kid's answers or words, session recordings and per-day summaries are written ONLY to the private data folder of `tools/playlog.py` (its `HOME`), never to an issue, PR, comment, label, commit or file in this repo. A finding posted to GitHub is a conclusion about the game, as a task or proposal ('make mission X easier'), with no raw numbers, answers, minutes per day or quoted words of the kid. Cloud sessions post only the conclusion line. CI: `tools/test_no_playdata_to_github.py` (#786).

## Language
- Talk to the user in English (question cards are in Hebrew).
- Hebrew text the owner reads uses only the names in `GLOSSARY.md` 'Names the owner sees': one name for one thing.
- Kid-facing text in Hebrew with correct nikud; parent-facing text can be without nikud.

## Content
- Original characters and art only (no copyrighted characters/brands, even if the kid likes them).

## Project layout
- `oren2/` — the main game. Edit `talents.js`, `talents.css`, `arcade.js`, `arcade.css` and the core in `core.html` (#791: `index.html` is a build output now, never edit it), then run `python3 oren2/build_talents.py`.
- The kid's name is never written in the game source (#791): write the token `{{KID_NAME}}` (Hebrew), `{{KID_NAME_NIKUD}}` (with nikud) or `{{KID_NAME_EN}}`, a prefix inside it (`{{KID_NAME|ל}}`, `{{KID_NAME_NIKUD|לְ}}`; the list: `oren2/kidname.json`); tests use the dummy name the build fills in. CI (`kidname` workflow) fails on the real name.
- Tests: `oren2/tests/run.sh` runs in CI (GitHub Actions) and cloud sessions only, never on the owner's PC (#284: it refuses there).
- Publish: the committed built copies (`oren2/index.html`, `oren2/cf/public/`) hold the DUMMY build (#791); the deploy job builds the real one from the `KID_NAME` secret. The Claude artifact from `oren2/index.html` (dummy name); the website via `oren2/cf/tools/deploy.sh` (Cloudflare Pages, project `oren-game`).
- Voice: after pregen, run `node oren2/cf/tools/voicecheck.js` to pronunciation-check new sentences (parent picks spellings at https://oren-game.pages.dev/api/tts/listen; results at /api/tts/review).
- Game voice is fixed: Google he-IL-Chirp3-HD-Kore at 0.9. After adding/changing missions or kid text, run `node oren2/cf/tools/pregen.js` after deploy so all audio exists in advance.

## Parallel work
Several Claude sessions may work at once. Read `FLOW.md` (rules) — the owner's short guide is `HOWTO.md`.

## Agent skills

- Issue tracker: GitHub Issues; the repo comes from `projects.toml` (#956), currently igalgerman/oren_study. `gh` CLI, see `docs/agents/issue-tracker.md`.
- Triage labels: Default five roles (needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix) plus lane labels `core` / `pack` / `review`. See `docs/agents/triage-labels.md`.
- Domain docs: `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## One backlog, no duplicates (every session: orchestrator, intake/grill-me, workers)
- The only source of truth for work is GitHub issues in igalgerman/oren_study (open AND closed). Before creating any issue or starting any work:
  `gh issue list -R igalgerman/oren_study --state all --limit 200 --json number,title,state,labels` and read the related ones. For older ones add `--search "<key word>"`, one word at a time.
- Already exists (open or done)? Don't create it again — add a comment to that issue instead, or reopen it.
- Overlaps an open issue (same screen or same files)? Add `Blocked by: #n` so they run one after the other, never in parallel. `tools/file.py issue` does it automatically when the new issue names a file an open issue names (#2052).
- Everything that touches the core gets the `core` label (core limit: FLOW.md 'Lanes').
- A worker does only its own issue. Something else found? Open a new issue (after the check above), don't fix it on the side.
- Groomer (inbox, #4342; each part only once built and on): closes, merges, edits, re-prioritises tasks when a second Opus check agrees, with undo. Owner and game tasks: a close is reversible, so decide and report it in one line; keep his words. Money, privacy, secrets, kid safety: never auto-closed. Running tasks: untouched. One owner summary a day.

## Where things go (#956)
- `projects.toml` is the registry: per project its repo, kind, paths, test, labels. It is the only place that names a repo; no hard-coded repo names in tools (CI: `tools/test_projects.py`).
- File every issue, PR and owner question through `python3 tools/file.py issue|pr|question --title ... --body ... [--path <file> | --project <name>]`. The registry picks the repo (files under `oren2/` -> game, `tools/` -> infra, unknown -> infra + warning), runs the duplicate check and adds the standard labels. Sessions do not use raw `gh issue create -R ...`.
