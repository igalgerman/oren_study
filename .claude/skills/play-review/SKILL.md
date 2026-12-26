---
name: play-review
description: On-demand review of the play log for today (default), one day or a range; writes the full report privately, files bugs and improvements as issues, gives the owner a short summary. Use when the owner asks for a play review (via the inspector, run by the executor, Opus medium).
---
# Play review (#1595)

The owner tells the inspector; the inspector sends it to the executor (Opus, medium). Argument: none = today, `YYYY-MM-DD`, or `YYYY-MM-DD..YYYY-MM-DD`.

**Play data never goes to GitHub.** The play log, play numbers, the kid's answers or words, session recordings and per-day summaries are written ONLY to the private data folder of `tools/playlog.py` (its `HOME`, normally `~/.oren/`), never to an issue, PR, comment, label, commit or file in this repo. Never write the kid's name. A finding posted to GitHub is a conclusion about the game ('make mission X easier'), with no raw numbers, answers, minutes per day or quoted words. CI: `tools/test_no_playdata_to_github.py`.

No second pipeline: reuse `tools/playlog.py` for the data and the daily retro / observer outputs (`docs/agents/skills/retro.md`, `.runs/ai_observer.last`, the `Daily retro <date>` issues) for context.

## Steps
1. Get the data per day: `python3 tools/playlog.py day <date> --by review` (the game retro: `--by retro`; it saves the events under `<HOME>/playlog/<date>.json`; add `--all` only to look at automated sessions). Read the saved file for detail.
2. Read the previous review in `<HOME>/play-review/` (latest file) for the comparison.
3. Write the full report to `<HOME>/play-review/<from>[_<to>].md` (private, outside the repo). Sections:
   - **Sessions and flow**: sessions, paths, where the kid went next, how a session ended.
   - **What went well** and **what went badly**.
   - **Repetition**: missions or screens repeated, and whether it was wanted.
   - **New features** used or not.
   - **Bugs**: each with the screen and the likely cause.
   - **Ranked improvements**: most valuable first, each tied to evidence.
   - **Comparison with the last review**: better / worse / same, per section.
   - **Log quality**: which questions the log could NOT answer, and which events are missing. Each real gap becomes a task (a new event or field), not a note.
4. **Seen in play** (#3390): read `docs/agents/seen-in-play.md` (`python3 tools/seen_in_play.py` prints the waiting lines). Answer EVERY `waiting` line in the private report (section "Seen in play": fine / not fine / not reached, with the evidence, private). In the list set only its status: `seen fine`, `follow-up filed #n`, or leave `waiting` when the play did not reach it. File each "not fine" as an issue (step 5) that states only a conclusion about the game. The question stays neutral about the game: how the kid plays goes only in the private report, never in the list, an issue or a comment. Commit the list change through a normal PR (`tools/file.py pr`).
5. File the bugs, improvements and log gaps as issues. For each: **duplicate check first** (open and closed): `gh issue list -R igalgerman/oren_study --state all --limit 200 --json number,title,state,labels`, and search by key word too (the list is only the newest 200): `gh issue list -R igalgerman/oren_study --state all --search "<key word>" --json number,title,state`; already there = comment on it or reopen it, do not file again. `Blocked by: #n` only for a real dependency, not a shared file (#5268). File with `python3 tools/file.py issue --wait --title ... --body ... --path oren2/...` (`--wait`: step 6 needs the issue numbers). Every issue has an `## Acceptance` list and a P-level, and states a conclusion only (CLAUDE.md 'Play data never goes to GitHub').
6. Give the owner a **short summary** in plain English (a few lines, no numbers, no kid words) plus the list of issues filed or commented (#n and title). Send it via `python3 tools/runner/msg.py send inspector RESULT '<summary>'`; cloud session without `hc`: say so in the RESULT line.

## Never
- Post the report or any number from it to GitHub.
- File without the duplicate check.
- Add a pipeline of your own: if a tool is missing, file an issue for it.
