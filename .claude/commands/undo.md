---
description: Take the last change off the site (revert the newest game change through an issue and a PR)
---
1. `git fetch -q origin main`, then the newest change that changed a game file (not a tooling-only or tests-only one):
   `git log --first-parent -1 --format="%h %s" origin/main -- oren2/ ":(exclude,glob)**/tests/**"`
2. Show the owner that one line and ask for a yes. No yes: stop.
3. On yes, file it: `python3 tools/file.py issue --wait --title 'Undo: <that line>' --body '<below>' --path <a game file it changed> --label bug --label express --label ready-for-agent --label P0 --label <core or pack> --area <key> --creator owner` (an apostrophe inside the quotes is `'\''`). The body:

   ## Acceptance
   - [ ] `git revert --no-edit <sha>` (a merge commit: add `-m 1`) on a `lane/<n>` branch, built copies rebuilt, PR to main with `Fixes` this issue, then normal review, CI, merge and deploy
   - [ ] reopen the issue of the reverted change (the `Fixes` line of its PR) with a comment linking this one

   Out of scope: fixing the fault itself (the reopened issue does that).

4. Start the runner: `tools/runner/run.sh` (Windows: `tools/runner/run.cmd`). No push to main, no revert by hand, never run the game suites on the PC (#284). One line back: the change and the new issue number.
