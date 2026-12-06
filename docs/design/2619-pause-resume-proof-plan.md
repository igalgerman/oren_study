# #2619 Pause/resume from the private Dot chat: acceptance proof plan (test profile)

Part 1 only (paper + read-only checks). No game command was run, no family or player data used. Evidence from the executor check of 6 Dec 2026 and the repo.

## Deployed?

| Item | Verdict | Evidence |
|---|---|---|
| #2330 pause/resume write path | deployed | Worker `mcp_part.js` (`pause_today` / `resume_today`, `POST /api/mcp`) is in production deploy 11f1fe16; unauthenticated GET returns 401, unknown path 404. The live tool list was not read (needs the read key). The one-time-code part runs from the factory checkout, not on production. |
| #2424 device receipts (sent / seen / applied) | not deployed | Factory-side Python only (`tools/parent_actions.py`: `send`, `kid_pull`, `receipt`). No production route and no device-side code, so no device receipt can exist yet. |
| #2426 one typed catalog | deployed | `oren2/parent_actions.json` feeds MCP `tools/list` and the panel; it is in the deployed build. |

Consequence: a full device-receipt proof is **not possible today** for the receipt half. The walkthrough below states what to expect once the receipt path is wired to a route and the device; until then steps 4-5 can only be dry-run on synthetic state (`tools/test_parent_actions.py`).

## Prerequisite: a TEST profile and device

None exists by name in repo, docs or config. Create one first: a throwaway profile on a spare device, name chosen by the owner, holding no real family data. Everything below runs only on it.

## Walkthrough

Receipt states: `sent` -> `seen` -> `applied` (or `expired` after the 2 h window / `failed`). The parent sees action id and state only.

| # | Step | Owner | Checkpoint | Expected |
|---|---|---|---|---|
| 1 | Create the test profile and device; note today's limit value (the "before" state) | Owner | Before-state written down (limit value, `set.lim.today`) | Test device opens, profile is the test one |
| 2 | In the private Dot chat ask `pause_today` for the test profile; enter the one-time code | Owner | Code counted for that request id and exact action (#2330) | Receipt `sent`; nothing changes on the device yet |
| 3 | Open the test device online | Owner | Device pulls the command | Receipt moves to `seen`, then `applied`; today's limit shows the pause |
| 4 | Read both receipts: parent-side (Dot chat) and device-side | Owner | Both show the same id and state | Both `applied`; no params, no kid data in either |
| 5 | In the Dot chat ask `resume_today`; enter the code | Owner | Code counted | Receipt `sent` -> `seen` -> `applied` |
| 6 | Restore check: compare with step 1 | Owner | Limit value equals the "before" value exactly (resume restores `set.mcpPrev`) | Identical to the before-state; no leftover pause |
| 7 | Negative check: send a pause, keep the device offline past the window | Owner | Receipt after expiry | `expired`, and the command never runs late |
| 8 | Write the outcome (pass/fail per step, no play data) in the issue | Orchestrator | One RESULT line | Pass = steps 2-6 as expected |

Rollback at any point: ask `resume_today` (or clear the test profile). Reversible by design.

## Part 2

Running this on a real device is an **owner decision** (needs the owner OK, a test profile and a device) and is not part of #2619. Recommended: do it only after the receipt path (#2424) has a production route and device code; ask for the OK then.
