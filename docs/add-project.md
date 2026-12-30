# Add a project to the factory (#5832)

One command, run by an agent from the repo root (dry run first with `--check`):

```
python3 tools/add_project.py <name> <owner/repo> --test "<test command>" --check
python3 tools/add_project.py <name> <owner/repo> --test "<test command>"
```

It checks write access, makes the labels (`project:<name>`, `pack`), clones the repo next to the main checkout (or `--checkout DIR`) and appends one block to `projects.toml`. Then commit that file on a lane branch and open a PR: the runner reads it from main.

Other options: `--path <prefix>/` (default `<name>/`, used by `file.py --path`). The repo's default branch must be `main`, and a repo that is registered already (the factory's and the game's too) is refused: one project per repo. A failed label or clone takes everything back (exit 1).

## The owner's steps
The command reads the state first and prints a yes/no line only for what is missing: write access to the repo, and the Claude GitHub App on it (cloud workers need it).

## Using it
- File: `python3 tools/file.py issue --project <name> --title ... --body ...`. The issue goes to the factory backlog with `project:<name>`.
- The worker runs in the cloud, in the project's repo, and opens its PR there with `Fixes <backlog repo>#<n>`.
- The runner reviews and merges that PR in the project's repo, on that repo's checks. A repo with no checks waits and is not merged.
- After the merge the issue closes like any non-game task: a `LIVE-CHECK:` line in the PR body (the worker writes it; it runs on the project's own fresh `main`; with a live point open a `grep` one does not close it, #6628) or a `LIVE:` comment.

## Undo
`python3 tools/add_project.py --undo <name>` (add `--check` to preview). Refused while the project has open tasks. It removes the block and the labels the command made that no issue uses. The checkout folder stays.

## Not covered
A project whose name must stay out of this public repo: write it by hand in `projects.local.toml` (see the head of `projects.toml`).
