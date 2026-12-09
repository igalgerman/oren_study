#!/usr/bin/env python3
"""#2027 two PRs that were each green merged cleanly into one module with the same top-level function name (journal_view `_incident`, 8 Dec):
the later def silently replaced the earlier one and 4 PR CI runs went red. A module-level def or class name may appear only once per file."""
import os; os.environ["OREN_TEST"] = "1"
import ast, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

def duplicates(src):
    """-> [(name, first line, second line)] for names defined twice at the top level of one source text."""
    seen, out = {}, []
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if n.name in seen: out.append((n.name, seen[n.name], n.lineno))
            else: seen[n.name] = n.lineno
    return out

def scan(root):
    bad = []
    for p in sorted(Path(root).rglob("*.py")):
        if any(x in p.parts for x in ("node_modules", ".git", ".runs", "testdata")): continue
        if p.name.startswith("test_"): continue                    # test files rebind helper names on purpose
        try: d = duplicates(p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError): continue
        bad += [f"{p.relative_to(root)}: {n} defined at line {a} and again at line {b}" for n, a, b in d]
    return bad

if __name__ == "__main__":
    assert duplicates("def a(): pass\ndef b(): pass\ndef a(): pass\n") == [("a", 1, 3)], "the detector finds a repeated name"
    assert duplicates("def a(): pass\nclass B:\n    def x(self): pass\n    def y(self): pass\n") == [], "methods and single defs are fine"
    bad = scan(ROOT / "tools")
    if bad:
        print("\n".join(bad)); print("FAIL: a top-level name is defined twice in one file (the later one wins silently)"); sys.exit(1)
    print("ok test_no_duplicate_defs")
