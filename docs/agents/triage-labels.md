# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those roles to the actual label strings used in this repo's issue tracker.

| Label in mattpocock/skills | Label in our tracker | Meaning                                  |
| -------------------------- | -------------------- | ---------------------------------------- |
| `needs-triage`             | `needs-triage`       | Maintainer needs to evaluate this issue  |
| `needs-info`               | `needs-info`         | Waiting on reporter for more information |
| `ready-for-agent`          | `ready-for-agent`    | Fully specified, ready for an AFK agent  |
| `ready-for-human`          | `ready-for-human`    | Requires human implementation            |
| `wontfix`                  | `wontfix`            | Will not be actioned                     |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the corresponding label string from this table.

Edit the "Label in our tracker" column to match whatever vocabulary you actually use.

## Lane labels (this repo)

Every ticket also gets exactly one lane label, so parallel sessions don't collide (see `FLOW.md`):

| Label | Meaning |
|---|---|
| `core` | Touches core files (`talents.js`, `core.html` (the core, #791), `reading.js`, `build_talents.py`, `wire.js`, `tests/run.sh`). At most the core limit of `core` tickets in progress at once (rule in `tools/runner/core_limit.py`, #903, between `max_core_min` and `max_core_max`; `max_core` in `tools/runner/config.toml` is only the owner override). |
| `pack` | Only inside one pack file + its own test. Many can run in parallel. |
| `review` | Read-only check (content, clutter, screenshots). Produces a report, no code. |

## Area labels (project and sub-project tags, #3957)

Every issue gets exactly one project label `area:<key>` and, when that project has sub-projects, exactly one sub-project label `sub:<slug>` of that project.

- **Lists:** `[mission.areas]` (projects) and `[mission.subs.<key>]` (sub-projects, approved by the owner on 13 Dec) in `tools/runner/config.toml`; the meaning of each is its GitHub label description. Projects: `area:console`, `area:panel` (herdr panel, no sub-projects), `area:3-repos`, `area:factory` (runner, merge, lanes), `area:dot` (Dot and Slack), `area:credit` (usage and credit), `area:game`.
- **Who sets them:** the inbox at intake; `tools/file.py` (`--area`, `--sub`) and every automatic filer by themselves (paths and title; `mission.sub_for`: the earliest matching `words` in the title, else the table's `default`). Fix a wrong one by swapping the label.
- **New ones (owner rule, 13 Dec):** on every new task the inbox checks whether a new project or sub-project is needed. If so it proposes it to the owner (an owner question) and uses the closest existing one meanwhile; it never creates one on its own. After his OK: add it to the config AND create the GitHub label in the same change (`gh issue create` refuses a missing label).
- **Mechanical labels (#4834):** `tools/file.py issue` runs `tools/runner/triage_auto.py` (area/sub, and model:/effort: for the clear rows of `models.md`); the inbox checks judgment cases only (game files, no files, 4+ files: `triage_auto.py --last 20 --dry-run` lists them as "left for the inbox").
- **Panel:** one row per project at the end; it opens to its sub-project rows. Open issues with no project or sub-project show in their own row.
- **Hebrew title:** the inbox gives every issue it writes or triages one body line of its own, `שם בעברית: <short Hebrew title in plain words>`; the panel reads exactly that line. Never the kid's name. Automatic filers do not write it.

## Routing labels (runner)

| Label | Who acts | Set when |
|---|---|---|
| `blocked` + `needs-orchestrator` | the orchestrator (unblocks, splits, or asks the owner only if it is truly his decision) | worker `RESULT: STUCK`, runner error, reviewer asked for fixes twice |
| `blocked` + `ready-for-human` | the owner | a real owner question parked after `park_minutes`; or a task a human must do by hand |

The owner's lane (panel "YOUR LANE") shows only `ready-for-human` and `needs-triage`. The observer (`tools/runner/observer.py`) checks this every `observer_minutes`.

## Route labels (#793)

One rule picks the repo a cloud session works in (`repos.route`): `core` is always GAME; otherwise one label decides: `game` -> GAME, `infra` (or none) -> INFRA. Triage sets it at intake. A session that finds no files to change ends with `RESULT: STUCK wrong repo`; the runner flips the label once (`route-flipped`) and restarts; a second time goes to the orchestrator. Game starts use `game_checkout` (config.toml) as cwd.

## Priority labels

`P0` urgent, `P1` high, `P2` normal (default when missing), `P3` low.
Inbox P-level rule (#1827): the inbox sets the P-level itself, so "P2 default when missing" above only covers an issue with no label; a feature issue is `P1` by default. `P0` only for a broken live game, a leak (privacy or secrets) or a safety issue for the kid; everything else is never `P0`. (The inbox prompt in `tools/runner/desks.py` says the same.)
Tiers (#437): `tier-1` (default, no label), `tier-2`, `tier-3` — a later round of work; the owner's 26 Nov game picks are `tier-2`.
The inbox picks the tier of every new issue (like the P-level): `tier-1` (no label) = fixes / anything that blocks or breaks current work, the system or the kid's play today; `tier-2` = new features and improvements the owner adds; `tier-3` = nice-to-have, polish, later ideas; unsure -> `tier-2`. Its reply to the owner states the tier and a one-line reason.
The runner starts `express`, then P0 (any tier), then tier 1→3, then bugs, then P1→P3, then the oldest; the panel shows `Pn` (and `T2`/`T3`) in UP NEXT.

## Owner-reported bugs (#1626)
The inbox adds the label `owner-reported` to a bug the owner reported himself. Its worker lists ALL causes it found in ONE issue comment line `CAUSES: <n> (<cause>; <cause>)` and shows the REPORTED symptom gone; its reviewer gives FIX when either is missing (both prompts say it: `runner.ACCEPT`, `runner.REVIEW_REPORT`). The closing check (#1343, `runner.finish_issue`) closes it only with that line AND the `LIVE:` proof (docs/tooling issues are exempt from LIVE, not from the cause list); with no line the issue is reopened and goes back to a worker. Test: `tools/runner/test_runner.py` (#1626).

## Inbox for the dot's add_task (#2354)
`needs-triage` IS the Inbox for an issue made by the dot's `ADD TASK` (`tools/file.py issue --label needs-triage`): the inbox role gives it a P-level, an Acceptance list and a lane, then swaps it for `ready-for-agent`. No separate inbox entry exists. Each request id -> issue number -> label state is kept in the private `intake_trace.json` (`tools/runner/intake_trace.py`), the sender gets a `Receipt: request <id> -> #<n> (needs-triage)` line, and an issue from a request with neither `needs-triage` nor `ready-for-agent` for 30 min gets ONE alarm (inspector + dot).

## Evidence rule for new factory issues (#3337, epic #3309)
A new factory (infra) issue names the evidence it fixes: an incident issue, an alarm, or a number from the SCOREBOARD line (#3334). Factory = no `core`/`game` label, the same split as SCOREBOARD.
With none, the inbox labels it `later` and says why in one line ("no evidence named: add an incident, alarm or SCOREBOARD number").
Exempt, never held: `P0`, `main-red`, security, kid privacy, `owner-order` issues.
After one week the SCOREBOARD line shows the factory share of new issues; the baseline is in the PR body (#3592).
Out of scope: closing existing issues (topic 11).
