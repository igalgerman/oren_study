#!/usr/bin/env python3
"""Allow quoted HTML document heredocs outside the checkout (#5787).

Owner only. Run with --check to preview the change. The normal run saves
the original guard outside the checkout before writing the new version.
"""
import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _py


ROOT = Path(__file__).resolve().parents[2]
GUARD = Path(".claude/hooks/guard.py")
SCRIPT = "tools/owner_scripts/5787_guard_html.py"
OLD = b'    elif last == "cat": ok = TO_DOC.fullmatch(redirect[0]) and not tail.strip(" \\t") if redirect else TO_DOC.fullmatch(tail)   # #5874: `cat > run.sh<<\'EOF\'.md` writes run.sh\n'
NEW = rb'''    elif last == "cat":
        # #5874: nothing may be glued to the heredoc marker after a redirect.
        if redirect and tail.strip(" \t"):
            ok = False
        else:
            destination = redirect[0] if redirect else tail
            ok = TO_DOC.fullmatch(destination) or outside_html_document(destination)
'''
HTML_RULE = rb'''HTML_DOCUMENT = re.compile(r"[ \t]*>>?[ \t]*(/(?:(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*)/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*\.html)[ \t]*")


def outside_html_document(redirect):
    """#5787: accept a single literal absolute HTML destination outside the checkout."""
    match = HTML_DOCUMENT.fullmatch(redirect)
    if not match:
        return False
    try:
        path = Path(os.path.abspath(match[1]))
        resolved = path.resolve()
        root = Path(__file__).resolve().parents[2]
        if resolved != path or root == resolved or root in resolved.parents:
            return False
        # Existing aliases and non-regular files are outside this exception.
        if path.exists():
            return path.is_file() and path.stat().st_nlink == 1
        return True
    except (OSError, RuntimeError, ValueError):
        return False


'''
ANCHOR = b"def drop_data_heredoc(cmd):\n"


def updated_guard(original):
    """Return edited bytes, or raise if the parser differs from the expected version."""
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    old, new, rule, anchor = (
        block.replace(b"\n", newline) for block in (OLD, NEW, HTML_RULE, ANCHOR)
    )
    if original.count(rule) == original.count(new) == original.count(anchor) == 1 and old not in original:
        return original
    if (original.count(old) != 1 or original.count(anchor) != 1
            or new in original or b"HTML_DOCUMENT" in original or b"outside_html_document" in original):
        raise ValueError("the guard's heredoc parser differs from the expected version")
    updated = original.replace(anchor, rule + anchor).replace(old, new)
    compile(updated, str(GUARD), "exec")
    return updated


def replace_guard(guard, contents):
    """Stage beside the guard so the final replace works on the same filesystem."""
    with tempfile.NamedTemporaryFile(dir=guard.parent, prefix=".5787-", delete=False) as staged:
        staged.write(contents)
    path = Path(staged.name)
    shutil.copymode(guard, path)
    path.replace(guard)


def main(check=False, undo=None, *, root=ROOT):
    guard = root / GUARD
    try:
        if guard.resolve() != guard or not guard.is_file() or guard.stat().st_nlink != 1:
            raise ValueError("the guard must be a regular file at the expected path")
        original = guard.read_bytes()
        if undo is not None:
            backup = undo.read_bytes()
            applied = updated_guard(backup)
            if applied == backup or original != applied:
                raise ValueError("the current guard does not match the applied change for this backup")
            replace_guard(guard, backup)
            print("Restored the original guard.")
            return 0
        updated = updated_guard(original)
    except (OSError, RuntimeError, SyntaxError, ValueError) as exc:
        print(f"Refused: {exc}")
        return 1
    if updated == original:
        print("The HTML heredoc rule is already installed.")
        return 0
    if check:
        print("CHECK: would back up the guard and allow HTML document heredocs outside the checkout.")
        return 0
    try:
        backup = Path(tempfile.mkdtemp(prefix="5787-guard-")) / "guard.py"
        shutil.copy2(guard, backup)
        if backup.read_bytes() != original:
            raise ValueError("the guard changed while it was being backed up")
    except (OSError, ValueError) as exc:
        print(f"Refused: {exc}")
        return 1
    print(f"Backup: {backup}")
    try:
        if guard.read_bytes() != original:
            print("Refused: the guard changed after backup.")
            return 1
        replace_guard(guard, updated)
    except OSError as exc:
        print(f"Write failed: {exc}. The original is in the backup above.")
        return 2
    print("Undo: " + _py.cmd(f'{SCRIPT} --undo "{backup}"'))
    return 0


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="preview the change without writing")
    mode.add_argument("--undo", type=Path, help="restore the named backup if the guard still matches")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse(sys.argv[1:])
    if args.undo is not None:
        args.undo = args.undo.resolve()
    import _start
    _start.begin(__file__)
    sys.exit(main(check=args.check, undo=args.undo))
