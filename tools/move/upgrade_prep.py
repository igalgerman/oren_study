#!/usr/bin/env python3
"""#6504: prepare a new system version of the factory server. It NEVER starts the upgrade: it only looks, takes the backup and writes the plan.

On the server, as the factory user, from the checkout:
    python3 tools/move/upgrade_prep.py --check    dry run: prints the plan, takes no backup, writes nothing
    python3 tools/move/upgrade_prep.py            backs up factory files (tools/backup/drive.py upload) and writes the plan to .runs/upgrade_prep.md
The new version itself is noticed by selfcheck.py (alarm once per version). Test with fakes: tools/move/test_selfcheck.py"""
import argparse, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import selfcheck
import atomic_io      # tools/runner, on the path through selfcheck

PLAN = "upgrade_prep.md"
BACKUP_S = 3600

def _run(argv): return selfcheck._run(argv, timeout=BACKUP_S)

def _first(run, argv):
    rc, out = run(argv)
    return out.strip().splitlines()[0] if not rc and out.strip() else "not found"

def _units(run, *scope):
    rc, out = run(["systemctl", *scope, "list-unit-files", "--state=enabled", "--no-legend", "--no-pager"])
    return "not known" if rc else ", ".join(l.split()[0] for l in out.splitlines() if l.split()) or "none"

def plan(run, root, backup):
    """-> the plan, from what this server says now. `backup` = the line about the backup."""
    root = Path(root)
    name = selfcheck.offered(run)
    try: now = dict(l.split("=", 1) for l in (root / "etc/os-release").read_text(encoding="utf-8").splitlines() if "=" in l).get("PRETTY_NAME", "").strip('"')
    except OSError: now = ""
    sources = sorted(p.name for p in (root / "etc/apt/sources.list.d").glob("*") if p.suffix in (".list", ".sources"))
    versions = "; ".join(f"{p}: {_first(run, [p, '--version'])}" for p in ("python3", "herdr", "claude", "codex"))
    return "\n".join([
        "# A new system version: the plan",
        "This script never starts the upgrade. The upgrade waits for the owner's quiet hour.",
        f"Now: {now or 'not known'}. Offered: {'not known' if name is None else name or 'none'}.",
        "",
        "## 1. The Drive backup and system snapshot",
        "- Factory files: encrypted, on Drive, read back and checked (tools/backup/drive.py upload).",
        f"- {backup}",
        "- The system: a snapshot of the whole server in the provider's console, taken just before. It is done by hand and may cost money: the owner decides.",
        "",
        "## 2. The way back",
        "- Restore the snapshot. There is no downgrade of an Ubuntu release upgrade.",
        "- Second way back: a new server on the old version, then `drive.py restore` (files only, not the system).",
        "- Restore logins, tokens and play data by hand on the new server.",
        "- Before: `python tools/backup/drive.py test-restore --key KEY_FILE --from factory` on the PC. Try the upgrade first on a copy made from the snapshot.",
        "",
        "## 3. What may break",
        f"- Versions now: {versions}",
        "- Python: scripts and root's cron use /usr/bin/python3; installed packages can go missing.",
        f"- Timers of the system: {_units(run, '--type=timer')}",
        f"- Services and timers of this user: {_units(run, '--user')}",
        f"- Third-party apt sources, which the upgrader switches off: {', '.join(sources) or 'none found'}",
        "- herdr (the window manager, outside apt), Claude Code and Codex with the AppArmor limits of their sandboxes (docs/agents/codex.md), ssh and ufw settings.",
        "",
        "## 4. How long the factory stands",
        "- Plan a 2 h window. The real time is not measured: a trial on the copy gives it.",
        "- Before: pause the runner. After the restart: harden.py --check, `selfcheck.py --read`, the roles, the timers, one backup, one task end to end.",
        ""])

def main(argv, run=_run, root="/", runs=None, now=None):
    ap = argparse.ArgumentParser(prog="upgrade_prep.py", allow_abbrev=False, description="prepare a new system version; never upgrades")
    ap.add_argument("--check", action="store_true", help="dry run: no backup, nothing written")
    try: a = ap.parse_args(argv)
    except SystemExit as e: return e.code
    if a.check:
        print("DRY RUN: no backup is taken and nothing is written.\n")
        print(plan(run, root, "backup: not taken in a dry run"))
        return 0
    rc, out = run([sys.executable, str(HERE.parent / "backup" / "drive.py"), "upload"])
    at = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(time.time() if now is None else now))
    said = " ".join(out.split())
    if rc:
        line = f"backup: FAILED {at}. NOT READY: do not upgrade. Run `python3 tools/backup/drive.py upload` and read its error."
    # Drive reports a checked but held copy on stdout and still exits successfully.
    elif any(line.startswith("much smaller, nothing was pruned.") for line in out.splitlines()):
        rc = 1
        line = f"backup: held {at}. NOT READY: do not upgrade. {said}"
    else:
        line = f"backup: done {at}: {said}"
    text = plan(run, root, line)
    atomic_io.write_text(Path(runs or HERE.parent / "runner" / ".runs") / PLAN, text)
    print(text)
    return 0 if rc == 0 else 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
