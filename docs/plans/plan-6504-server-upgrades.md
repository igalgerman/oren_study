# Plan #6504: new system versions, waiting restarts, and one tap instead of a pasted command

Follows the design comment of 28 Dec on #6444. The upgrade, a restart and the one-tap runner are **not** done or built here.

## 1. The server readings

**Not read yet.** The cloud run that wrote this page cannot reach the server, so nothing below is measured there. To read (read only, as the factory user, from the
checkout): `python3 tools/move/selfcheck.py --read`. Put the three lines here, start a line with "Read from the server on <date>", and correct the page where they differ from the code.

| Question | What the code says | Read on the server |
|---|---|---|
| Do security updates install by themselves? | `tools/move/harden.py` installs unattended-upgrades and turns both daily settings on | not read |
| Is a restart waiting? | the code sets no `Automatic-Reboot`; with the Ubuntu default a new kernel waits for a restart | not read |
| Which system version is offered? | #6444 says Ubuntu 26.04.1 | not read |

## 2. What is watched now

`tools/move/selfcheck.py` (from the watchdog, only on a hardened server) alarms the orchestrator, once per problem:
- a restart that has waited over 48 hours (`/var/run/reboot-required`); a new alarm only after a restart ended the wait;
- once per new system version: `do-release-upgrade -c` is asked once a week (a look only). A server without that command stays silent.

The restart itself stays a manual step: nothing restarts the server.

## 3. A new system version

`python3 tools/move/upgrade_prep.py --check` prints the plan from the server as it is. Without `--check` it also takes the full backup of the factory files and
writes the plan to `tools/runner/.runs/upgrade_prep.md`. It never starts the upgrade.

The plan holds: the backup (files on Drive, plus a server snapshot taken by hand: it may cost money, so the owner decides), the way back (restore the snapshot;
there is no downgrade), what may break (Python, timers and services, third-party apt sources, herdr, Claude Code and Codex, ssh and ufw) and how long the factory
stands (a 2 h window as a placeholder, not measured; a trial on a copy gives the number). The owner is asked once, for a quiet hour.

## 4. One tap instead of a pasted command (not built)

Already there: `tools/owner_run.py` (script registry, `--check` first, backup, undo, one ready command) and `tools/runner/script_gate.py` (static rules, a fresh
reviewer, the run pinned to the reviewed checksum, an audit line; agent-kind scripts only).

Missing: nothing runs as root without a paste. The gate, its checksum and its log live where the factory user can change them, so it cannot be the root guard.
There is no trusted tap and no off switch.

A risk of today's way: a command such as `sudo python3 <factory checkout>/tools/move/harden.py` runs, as root, a file the factory user can edit.

Shape:
- A runner owned by root, outside the checkout, updated only by hand. With a read-only key held by root it takes the script and all it imports from the current tip
  of main, copies them to a root folder and runs only that copy with `python3 -I`.
- A small page served by that runner, on the Tailscale network only, on a port below 1024. The card shows fixed facts from root's side (script, pull request,
  reviewer verdict, checksum, files changed), the `--check` output and the undo. The tap is a passkey on the owner's phone that signs checksum + arguments + a
  one-time number + a short expiry. Root holds only the public key.
- Log: root's file, append only, agents may read it. Off switch: a button and a root-owned file; turning it on again only as root.
- Stays manual: money, typed secrets and logins, irreversible deletes, privacy, settings and permissions, the system upgrade, changes to the runner or its keys,
  and anything the script gate refused for one of these.

### How an agent could misuse it, and how each way is closed

| Way | Closed by |
|---|---|
| Forge the tap (agents hold the App key and the console key) | only the passkey signature counts, never a GitHub comment or a console record |
| Show a fake copy of the page | a passkey is bound to the real page's address; a signature made elsewhere is refused |
| Listen in the runner's place while it is down | a port below 1024, which the factory user cannot open |
| Enrol an agent's own passkey | enrolling only as root, in a terminal |
| Swap the file after the review | root copies first, then checksums, shows and runs that copy |
| Offer an old merged script with a known fault | only the current tip of main is taken |
| Poison imports or the environment | a clean environment, `-I`, no path inside the factory checkout |
| Attack through `--check`, which runs as root | only merged, allowed scripts; a read-only file system and no network |
| Lie in the card text | script output is shown as untrusted text, beside the fixed facts |
| Flood cards to get a careless tap | one open card at a time, a daily limit |
| Replay an old tap | one-time number and expiry |
| Change the runner | root-owned, no self-update; the weekly drift check compares its checksum |
| Merge a bad script, or post a fake review verdict | **not fully closed**: review is a first filter; the owner relies on the card's facts and on the review |
| Feed a good script bad input from a file the factory user can write | **not fully closed**: a review rule, a root script reads no such file; the card cannot prove it |

## 5. The question for the owner (ready, not sent)

> Shall we build the one-tap button for server steps? It needs a new small service on the server that runs with full rights, plus a passkey on your phone and a
> read-only key, each set up once by hand. Two risks stay: a bad script that passed review, and bad input to a good one.

**Recommendation: yes, as in part 4**, as its own page, not on the current console (agents deploy that page and hold its key).

The building task is #6506, held with `Hold: the owner's yes to a new right`.
