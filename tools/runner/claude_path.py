"""Prefer the factory user's Claude in non-login SSH shells and child tools."""
import os
import shutil
from pathlib import Path

if os.name != "nt":   # #6062: non-login SSH and child tools must find the factory user's Claude first
    user_bin = str(Path.home() / ".local" / "bin")
    inherited_path = os.environ.get("PATH", os.defpath).split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join([user_bin, *(entry for entry in inherited_path if entry != user_bin)])


def claude():
    """Resolve the executable against the current PATH."""
    return shutil.which("claude") or "claude"
