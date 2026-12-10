# Working rules for this repo (the kid's games)

## Be proactive (every role; owner, 26 Nov 2026)
- Never wait idle. Blocked on a question? Send it to the owner channel (question popup, #220/#224) and keep doing the other work you can do.
- Fix what you find in your own area: do it now (issue + `lane/<n>` branch + PR) or hand it to the right role with the exact fix. Never only report.
- Close the loop: after an action, check the result yourself (merged? deployed? live? the window gone?) and say the outcome in one line.
- Notice waste and act on it: idle lanes, green PRs waiting, stuck or chained issues, repeated failures.
- Ask the owner only what only he can decide; give one recommended option. Decide everything else yourself (CLAUDE.md, FLOW.md) and say what you decided.
- No empty promises: say "I'll check later" only when an automatic check exists and you name it.
- Per role:
  - Orchestrator: every turn, scan for green PRs to review/merge, cloud `RESULT:` lines to review, blocked issues to unblock; never end a turn while such work waits.
  - Inbox: give every new issue a P-level, an Acceptance list and a lane yourself; batch small issues (`/batch`); propose the model label and proceed with it unless the owner objects.
  - Workers: try at least two approaches before a `QUESTION:`; split independent parts to sub-agents; leave the build green.
  - Reviewers: GREEN/BLUE/PURPLE/RED (#149); every RED comes with the concrete fix.
  - Inspector: watch trends and the checkers themselves; fix the system end to end, verify it in real runs.

## Owner load (owner, 28 Nov 2026; audit `reports/10-owner-load.md`, #906)
- Only these reach the owner (KEEP): money or paid limits, secrets/keys/logins, the kid's privacy, irreversible deletes, clicks only his account can make, and the merge OK of a PR that changes the merge system itself (the gate, the approver, the approval rules and their workflows) or touches money, keys/logins or irreversible deletes, after its Opus review. Every other owner merge reason (the kid's privacy files, FLOW.md, stable release, hardware, outward sends, the three-repos cutover, owner scripts) goes to the Opus approver, with a notice the owner can override (#3295). Everything else the agents decide by a written rule and say what they decided.
- A reversible kid-facing design choice with a recommended option: take the recommended one (Simplicity first), build and merge it, and list it in the weekly owner round as a notice he can override (an override is a new issue). This is the agents' decision, not his approval; it never covers a KEEP item.
- Tuning (lanes, `max_core`, governor numbers) follows the config rules; the orchestrator decides inside the bounds; `config.toml` stays his override.
- Every manual step for the owner is one item in the owner to-do list (#895: project, repo, at most three short Hebrew steps, a done check), never only free text in an issue. Before asking for a setting, secret or login, read its state by API first; already done = no ask.
- A change the owner applies himself is delivered as a ready script he runs (#1486, owner 30 Nov 2026), not as manual steps: the script backs up first, changes nothing if something is unexpected, and says how to undo. Every script has `--check` (dry run, changes nothing) and refuses any unknown flag with exit 2; copy `tools/owner_scripts/TEMPLATE.py` (#1673) and register it in `tools/owner_scripts/registry.json` in the same PR (an Acceptance line; `tools/owner_run.py` runs them; CI checks, #2547). Agents run it only through `tools/runner/script_gate.py` after an independent Opus approver approves it (#2422); no approval = it stays an owner to-do card. Scripts that edit CLAUDE.md or settings, show a secret, or touch money, privacy, irreversible deletes or force pushes are never auto-run. The owner to-do item for it has the script as its step and a done check.
- Observer and watchdog findings never go to the owner questions; the orchestrator checks and handles them.
- One decision = one question (Hebrew, English original folded). Never ask again because an answer seems lost: fix the record and alarm the inspector.
- Tests of the question channel never ask the real owner (test chat, test key).

## Estimates (ETA) (#951)
- Any time you write (handoff, state file, reply, comment): run `python3 tools/runner/israel_time.py` and copy its `YYYY-MM-DD HH:MM`. Never `TZ=Asia/Jerusalem date` (Git Bash has no tz database and prints UTC) and never UTC-to-Israel math by hand (#1092).
- Never guess a time. Run `python3 tools/runner/eta.py <issue...>`: it prints the ETA with its basis and logs it (the nightly retro reports hit/miss).
- ETA = now + (ready issues ahead / merges per hour, last 6 h) + (open "Blocked by" chain + itself) x median cycle of the last 20 merged issues of its kind.
- Always say the basis in a few words ("3 ahead, ~4 merges/h, 1 cycle ~2 h -> today ~21:00"). No numbers = no estimate.
- Owner OKs and preview days are named separately, never hidden inside a guess.

## Simplicity first
- Keep everything simple. Do not complicate things that don't need it.
- Do not add a feature, option, button or setting unless it was asked for or is clearly needed. No features "just to add".
- Prefer removing over adding. Fewer buttons, fewer choices, uncluttered screens.
- One clear main action per screen for the kid (age 6-7, new to computers, very smart).
- When unsure whether something is needed — ask, or leave it out.

## Rules that hold on every screen (#745)
- An issue about something that must hold on every screen (voice, back/forward, help) gets this Acceptance point: "an automatic test walks every screen and fails with the list of screens that break the rule". Use the helper `oren2/tests/walk.js` (example: `tests/walk.test.js`). Not just the screens you looked at.

## Play data never goes to GitHub (#786)
- Play data never goes to GitHub: the play log, play numbers, the kid's answers or words, session recordings and per-day summaries are written ONLY to the private data folder of `tools/playlog.py` (its `HOME`), never to an issue, PR, comment, label, commit or file in this repo. A finding posted to GitHub is a conclusion about the game, as a task or proposal ('make mission X easier'), with no raw numbers, answers, minutes per day or quoted words of the kid. Cloud sessions post only the conclusion line (the detail can be recomputed with the read key). CI: `tools/test_no_playdata_to_github.py` (#786).

## Language
- Talk to the user in English.
- Kid-facing text in Hebrew with correct nikud; parent-facing text can be without nikud.

## Content
- Original characters and art only (no copyrighted characters/brands, even if the kid likes them).

## Project layout
- `oren2/` — the main game. Edit `talents.js`, `talents.css`, `arcade.js`, `arcade.css` and the core in `core.html` (#791: `index.html` is a build output now, never edit it), then run `python3 build_talents.py` (injects the parts into the core and writes `index.html` and `cf/public/index.html`).
- The kid's name is never written in the game source (#791): write the token `{{KID_NAME}}` (Hebrew), `{{KID_NAME_NIKUD}}` (with nikud) or `{{KID_NAME_EN}}`, a prefix inside it (`{{KID_NAME|ל}}`, `{{KID_NAME_NIKUD|לְ}}`; the list: `oren2/kidname.json`); tests use the dummy name the build fills in. CI (`kidname` workflow) fails on the real name.
- Tests: `oren2/tests/run.sh` (all suites, in parallel) runs in CI (GitHub Actions) and cloud sessions only, never on the owner's PC (#284: it refuses there).
- Publish: the committed built copies (`oren2/index.html`, `oren2/cf/public/`) hold the DUMMY build (a neutral placeholder name, #791); the deploy job builds the real one from the `KID_NAME` secret. The Claude artifact from `oren2/index.html` (dummy name); the website via `oren2/cf/tools/deploy.sh` (Cloudflare Pages, project `oren-game`).
- Voice: after pregen, run `node oren2/cf/tools/voicecheck.js` so new sentences are pronunciation-checked (parent picks spellings at https://oren-game.pages.dev/api/tts/listen; results at /api/tts/review).
- Game voice is fixed: Google he-IL-Chirp3-HD-Kore at 0.9. After adding/changing missions or kid text, run `node oren2/cf/tools/pregen.js` after deploy so all audio exists in advance (resumable, ~700 new sentences/day).

## Parallel work
Several Claude sessions may work at once. Read `FLOW.md` (rules) — the owner's short guide is `HOWTO.md`.

## Agent skills

### Issue tracker

Issues live in GitHub Issues; the repo comes from `projects.toml` (#956), currently igalgerman/oren_study (the old repo igalgerman/a is history only). `gh` CLI, see `docs/agents/issue-tracker.md`.

### Triage labels

Default five roles (needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix) plus lane labels `core` / `pack` / `review`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` + `docs/adr/` at the repo root (created lazily). See `docs/agents/domain.md`.

## One backlog, no duplicates (every session: orchestrator, intake/grill-me, workers)
- The only source of truth for work is GitHub issues in igalgerman/oren_study (open AND closed). Before creating any issue or starting any work:
  `gh issue list -R igalgerman/oren_study --state all --limit 200 --json number,title,state,labels` and read the related ones.
- Already exists (open or done)? Don't create it again — add a comment to that issue instead, or reopen it.
- Overlaps an open issue (same screen or same files)? Add `Blocked by: #n` so they run one after the other, never in parallel. `tools/file.py issue` does it automatically when the new issue names a file an open issue names (#2052); the nightly report has a `CONFLICTS:` line with the top causes of conflict-resolve runs.
- Everything that touches the core gets the `core` label (at most the core limit run at once: a rule moves it between `max_core_min` and `max_core_max` (#903), `max_core` in tools/runner/config.toml is the owner override).
- A worker does only its own issue. Something else found? Open a new issue (after the check above), don't fix it on the side.

## Where things go (#956)
- `projects.toml` is the registry: per project its repo, kind, paths, test, labels. It is the only place that names a repo; no hard-coded repo names in tools (CI: `tools/test_projects.py`).
- File every issue, PR and owner question through `python3 tools/file.py issue|pr|question --title ... --body ... [--path <file> | --project <name>]`. The registry picks the repo (files under `oren2/` -> game, `tools/` -> infra, unknown -> infra + warning), runs the duplicate check and adds the standard labels. Sessions do not use raw `gh issue create -R ...`.
- Adding a project = one `[project.<name>]` block in `projects.toml`; the dashboard lists it with no code change.
