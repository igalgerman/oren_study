"""#3345: agent-facing docs, skills and prompts show `msg.py send`, never a raw `hc send` (#3344). Lists every file that still shows one and fails.
Fixed runner mechanics (the code that calls R.hc("send", ...), HANDOFF NOW) stay in code and are not scanned: only text agents read.
Also checks the read-only counter tools/runner/count_raw_hc_send.py (counts only, never text). Run: python3 tools/runner/test_no_raw_hc_send_3345.py"""
import os; os.environ["OREN_TEST"] = "1"
import re, sys, json, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; HERE = Path(__file__).resolve().parent
RAW = re.compile(r"\bhc send\b")
OK_LINE = "not a raw `hc send`"          # free-to-talk.md names the thing it replaces
PROMPT_PY = ["tools/runner/recover.py", "tools/runner/runner.py", "tools/runner/watchdog.py", "tools/runner/qwin.py"]   # files that hold agent prompt strings
def files():
    out = [p for p in ROOT.glob("*.md")] + list((ROOT / "docs").rglob("*.md")) + list((ROOT / ".claude").rglob("*.md")) + [ROOT / p for p in PROMPT_PY]
    return sorted(set(p for p in out if p.is_file()))
def raw_lines(p):
    in_doc = False; res = []
    for n, l in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if p.suffix == ".py" and l.lstrip().startswith("#"): continue      # a code comment is not shown to an agent
        if RAW.search(l) and OK_LINE not in l: res.append(n)
    return res
bad = {str(p.relative_to(ROOT)): raw_lines(p) for p in files() if raw_lines(p)}
assert not bad, "raw `hc send` still shown to agents (use `python3 tools/runner/msg.py send <to> <KIND> \"<text>\"`): " + json.dumps(bad)

# the counter: counts raw hc send Bash calls in the last 24 h of transcripts, prints numbers only
sys.path.insert(0, str(HERE)); import count_raw_hc_send as C
d = Path(tempfile.mkdtemp()); (d / "p").mkdir()
now = time.time()
def line(cmd): return json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}})
(d / "p" / "a.jsonl").write_text("\n".join([line('hc send orchestrator "SECRET-WORD"'), line("python3 tools/runner/msg.py send orchestrator RESULT x"), line("echo hc sendx"), line("MSYS_NO_PATHCONV=1 hc send inspector hi")]) + "\n", encoding="utf-8")
old = d / "p" / "old.jsonl"; old.write_text(line("hc send a b") + "\n", encoding="utf-8"); os.utime(old, (now - 3 * 86400,) * 2)
r = C.count(d, now=now)
assert r == {"raw": 2, "msg": 1, "transcripts": 1}, r
out = C.render(r); assert "SECRET-WORD" not in out and "raw=2" in out, out

# #6831: only a real `hc send` call counts
REAL = ['hc send inbox "x"', "cd /a && hc send inbox x", "timeout 30 hc send inbox x", "echo a; hc send t:9 b", "if true; then hc send inbox x; fi", "/usr/bin/hc send inbox x",
        'out=$(hc send inbox x)', 'echo "$(hc send inbox x)"', "bash -c 'hc send inbox x'", "cat <<EOF\nbody\nEOF\nhc send inbox x", 'hc send inbox "see --help"', "hc send inbox a \\\n  b", "hc send inbox x 2>&1 | tail -1"]
NOT = ["hc send --help", "hc send -h", 'echo "hc send inbox x"', "echo 'a; hc send inbox x'", "cat > f <<'EOF'\nhc send inbox x\nEOF", 'git commit -m "$(cat <<\'EOF\'\nstop (raw) hc send inbox\nEOF\n)"',
       "cat <<-END\n\thc send inbox x\n\tEND", 'grep -rn "hc send" docs', "rg 'raw|hc send' .", "grep -rn hc send .", "git log --grep=hc\\ send", "# hc send inbox x", "ls # then; hc send inbox x", "command -v hc send", 'python3 -c "print(\'hc send\')"']
assert [c for c in REAL if not C.is_raw(c)] == [], [c for c in REAL if not C.is_raw(c)]
assert [c for c in NOT if C.is_raw(c)] == [], [c for c in NOT if C.is_raw(c)]
d2 = Path(tempfile.mkdtemp()); (d2 / "a.jsonl").write_text("\n".join(line(c) for c in NOT + REAL[:2]) + "\n", encoding="utf-8")
assert C.count(d2, now=time.time())["raw"] == 2
print("ok #3345 no raw hc send")
