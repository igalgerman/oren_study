Job: post-merge audit. Target: the merged PRs {target} (comma list of PR numbers).
For each one read the diff (`gh pr diff <n>`) and its issue (`gh pr view <n>`), and look for bugs the review missed: wrong behaviour, a missed Acceptance point, a test that cannot fail, a broken edge case, a rule of CLAUDE.md or FLOW.md that the change breaks. Ignore the built index.html files.
Report only a real, specific bug with the file and line. No style remarks, no wishes. Lane: `core` if it touches the game core, `review` if it needs a human look, else `pack`.
