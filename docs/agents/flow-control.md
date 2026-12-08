# Control sessions and models (moved out of FLOW.md, #1322)
Read it when you hand off, restart or refresh a control role, or change its model.

Control sessions (#923): each role keeps a short rolling state file and hands off with `python tools/runner/handoff.py save <role>` (kept on this PC only, nothing public, #2964; private notes in `~/.oren/roles/`); `python tools/runner/recover.py refresh <role>` hands off and restarts an idle role fresh (same Remote Control name, never `--continue`).
Control models (#1128): `[control_models]` in `tools/runner/config.toml` is the ONE place for each control role's model + effort; every restart path starts from it, and a change is logged in `.runs/handoff.log`. A `/model` switch by hand lasts only until the next restart: change the config to keep it.

