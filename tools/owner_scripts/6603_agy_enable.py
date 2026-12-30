#!/usr/bin/env python3
"""Enable Antigravity after the purchase and all readiness checks pass.

Run on the server as the factory user. --check reports readiness without login
or config changes. --undo restores the prior config if it is still safe to do so.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tomllib

HERE = Path(__file__).resolve().parent
RUNNER = HERE.parent / "runner"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(RUNNER))
if (RUNNER / "agy_launch.py").is_file():
    import agy_launch as A
    import atomic_io
    import localcfg
else:
    A = atomic_io = localcfg = None
import _py
import shlex


def enabled_text(before):
    """Edit the agy table and verify that every other parsed setting is preserved."""
    expected = tomllib.loads(before)
    agy = expected.setdefault("providers", {}).setdefault("agy", {})
    if agy.get("enabled") is True:
        return before
    agy["enabled"] = True
    header = re.search(r"(?m)^[ \t]*\[providers\.agy\][ \t]*(?:#.*)?$", before)
    if header:
        start = header.end()
        tail = before[start:]
        next_table = re.search(r"(?m)^[ \t]*\[", tail)
        end = next_table.start() if next_table else len(tail)
        block = tail[:end]
        line = r"(?m)^([ \t]*enabled[ \t]*=[ \t]*)false\b"
        edited, count = re.subn(line, r"\g<1>true", block, count=1)
        if not count:
            edited = "\nenabled = true" + (block or "\n")
        after = before[:start] + edited + tail[end:]
    else:
        after = before + ("\n\n" if before else "") + "[providers.agy]\nenabled = true\n"
    if tomllib.loads(after) != expected:
        raise ValueError("the config edit would change other settings")
    return after


def snapshot(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def digest(data):
    return hashlib.sha256(data).hexdigest()


def launch_as_factory(mode):
    if mode != "status":
        return A.main([mode])
    lines = []
    rc = A.main(["status"], say=lines.append)
    for line in lines:
        print(line)
    if rc == 1 and lines not in (["signed out"], ["the login is not on disk"]):
        return 2
    return rc


def main(argv, path=None, backup=None, launch=launch_as_factory):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--undo", action="store_true")
    args = ap.parse_args(argv)
    if A is None:
        print("The Antigravity runner is missing. Config unchanged.")
        return 1
    path = path or RUNNER / localcfg.LOCAL
    backup = backup or A.scrub.HOME / "agy-enable-before.json"
    try:
        if path.is_symlink() or backup.is_symlink():
            raise ValueError("the config or backup is a symlink")
        original = snapshot(path)
        if args.undo:
            if not backup.exists():
                print("There is no Antigravity config change to undo.")
                return 0
            saved = json.loads(backup.read_text(encoding="utf-8"))
            before = saved["before"]
            if original == (None if before is None else before.encode()):
                print("The prior config is already in place.")
                return 0
            if original is None or digest(original) != saved["enabled_sha256"]:
                raise ValueError("the config has changed since enablement")
            if before is None:
                path.unlink()
            else:
                atomic_io.write_text(path, before)
            print("Restored the prior config.")
            return 0

        before = (original or b"").decode()
        after = enabled_text(before)
        if not args.check:
            status = launch("status")
            if status not in (0, 1) or (status == 1 and launch("login") != 0):
                print("Login could not be verified. Config unchanged.")
                return 1
        if launch("readiness") != 0:
            print("Readiness checks are incomplete. Config unchanged.")
            return 1
        if args.check:
            print("CHECK: all prerequisites ready. Config unchanged.")
            return 0
        if after == before:
            print("Antigravity is already enabled in the local config.")
            return 0
        if snapshot(path) != original:
            raise ValueError("the config changed during the checks")
        atomic_io.write_text(backup, json.dumps({
            "before": before if original is not None else None,
            "enabled_sha256": digest(after.encode()),
        }))
        print(f"Backup: {backup}")
        atomic_io.write_text(path, after)
        print("Antigravity enabled. Undo: " + _py.cmd(f"-B {shlex.quote(str(Path(__file__).resolve()))} --undo", python=shlex.quote(sys.executable)))
        return 0
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
        print(f"Config operation stopped ({type(e).__name__}).")
        return 1


if __name__ == "__main__":
    import _start
    _start.begin(__file__)
    os.umask(0o077)
    sys.exit(main(sys.argv[1:]))
