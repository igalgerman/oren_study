#!/usr/bin/env python3
"""#5903: every external `uses:` under .github/ is pinned to a full 40-character commit SHA with the version in a comment
(`owner/repo@<sha> # v1.2.3`). A tag can be moved to other code by the action's owner. Local `./` actions are exempt.
Updating an action: read the SHA of the new tag from the action's own repository (`git ls-remote --tags https://github.com/<owner>/<repo>`,
for an annotated tag the `^{}` line), never from a fork."""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
USES = re.compile(r"""(?:^\s*(?:-\s+)?|[{,]\s*)["']?uses["']?\s*:\s*(.*)$""")
PINNED = re.compile(r"""^(["']?)[\w.-]+/[\w./-]+@[0-9a-f]{40}\1\s+#\s*v\d+\.\d+\.\d+\b""")

def unpinned(name, text):
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        m = USES.search(line)
        if not m: continue
        ref = m.group(1).strip()
        if ref.lstrip("\"'").startswith("./") or PINNED.match(ref): continue
        out.append(f"{name}:{n}: {ref}")
    return out

def selftest():
    sha = "0123456789abcdef0123456789abcdef01234567"
    for ok in (f"      - uses: actions/checkout@{sha}   # v4.4.0", f"        uses: actions/cache/save@{sha} # v4.3.0  # why",
               "        uses: ./.github/actions/playwright", "      # uses: actions/checkout@v4", "      run: echo 'uses a tag'"):
        assert unpinned("x.yml", ok) == [], ok
    for bad in ("      - uses: actions/checkout@v4", "        uses: actions/create-github-app-token@v1.11.0", f"      - uses: actions/checkout@{sha}",
                f"      - uses: actions/checkout@{sha[:7]} # v4.4.0", f"      - uses: actions/checkout@{sha} # v4", "      - { uses: actions/checkout@main }",
                "      - 'uses': actions/checkout@v4", "      - uses: docker://alpine:3"):
        assert len(unpinned("x.yml", bad)) == 1, bad

if __name__ == "__main__":
    selftest()
    files = sorted(p for p in (ROOT / ".github").rglob("*") if p.suffix in (".yml", ".yaml"))
    assert files, "no workflow files found under .github/"
    bad = [h for p in files for h in unpinned(p.relative_to(ROOT).as_posix(), p.read_text(encoding="utf-8"))]
    if bad:
        print("unpinned actions (use owner/repo@<40-character SHA> # vX.Y.Z):\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("ok: every external action is pinned to a commit SHA")
