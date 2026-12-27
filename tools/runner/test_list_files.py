# #5281: list files stop colliding. python3 tools/runner/test_list_files.py
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE.parent / "owner_scripts"))
import _registry, mechsync, owner_run

SCRIPTS = HERE.parent / "owner_scripts"

def test_registry_is_one_file_per_script():
    assert not (SCRIPTS / "registry.json").exists(), "registry.json is gone: one file per script in tools/owner_scripts/registry/<id>.json"
    files = sorted((SCRIPTS / "registry").glob("*.json"))
    assert len(files) >= 67
    for f in files: assert json.loads(f.read_text(encoding="utf-8"))["id"] == f.stem, f"{f.name}: the file is named after its id"
    reg = owner_run.load_registry()
    assert sorted(e["id"] for e in reg) == sorted(f.stem for f in files)
    assert owner_run.problems(reg) == []
    assert _registry.load(SCRIPTS / "registry.json") == reg, "an old <folder>/registry.json path reads the folder next to it"

def test_a_single_registry_file_still_reads():
    d = Path(tempfile.mkdtemp()); (d / "registry.json").write_text(json.dumps({"scripts": [{"id": "x"}]}), encoding="utf-8")
    assert _registry.load(d / "registry.json") == [{"id": "x"}]

# ---- every list file: one entry per line, sorted
def blocks(path, text):
    """The sorted lists of a list file: all of a .json array, else each run of lines between the sorted-list marks."""
    lines = text.rstrip("\n").split("\n")
    if path.endswith(".json"):
        assert lines[0] == "[" and lines[-1] == "]", path + ": [ and ] on their own lines"
        return [lines[1:-1]]
    starts = [i for i, l in enumerate(lines) if l.strip().startswith("# sorted-list: start")]
    out = [lines[a + 1:lines.index(next(l for l in lines[a:] if l.strip() == "# sorted-list: end"), a)] for a in starts]
    assert out, path + ": no sorted-list marks"
    return out

def check_sorted(path, text):
    for rows in blocks(path, text):
        keys = [mechsync.entry_key(l) for l in rows]
        assert None not in keys, (path, rows[keys.index(None)])
        assert keys == sorted(set(keys)), (path, "not sorted, or a key twice", next((a, b) for a, b in zip(keys, keys[1:]) if a >= b))
    json.loads(text) if path.endswith(".json") else compile(text, path, "exec")

def test_list_files_hold_one_entry_per_line_sorted():
    assert set(mechsync.LIST_FILES) == {"tools/runner/alarm_names.py", "tools/runner/hygiene_flags.py", "tools/runner/test_state_formats.py", "tools/runner/owner_todo_seed.json",
                                       "tools/move/test_switch.py"}
    for path in mechsync.LIST_FILES: check_sorted(path, (ROOT / path).read_text(encoding="utf-8"))

# ---- two branches that each add an entry to every one of these files. A temp "origin" repo gets its main commits directly; the clone
# holds lane/1; mechsync.sync merges origin/main and sends the result back to lane/1 only.
def run(cmd, cwd=None, log=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8"); return r.returncode, r.stdout

def sh(cwd, *cmd):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, (cmd, r.stdout, r.stderr)
    return r.stdout

NEW_LINE = {"tools/runner/alarm_names.py": '    "{k}": "x",', "tools/runner/hygiene_flags.py": '    "{k}": "off",',
            "tools/runner/test_state_formats.py": 'OTHER["{k}"] = "x"', "tools/runner/owner_todo_seed.json": '{{"slug": "{k}"}}',
            "tools/move/test_switch.py": '    "{k}": CACHE,'}

def add(repo, path, key, line=None):
    """Add one entry at its sorted place, as a task would."""
    p = repo / path; lines = p.read_text(encoding="utf-8").rstrip("\n").split("\n")
    rows = blocks(path, "\n".join(lines))[-1]
    at = next((lines.index(l) for l in rows if mechsync.entry_key(l) > key), lines.index(rows[-1]) + 1)
    line = line or NEW_LINE[path].format(k=key)
    if path.endswith(".json"):
        if lines[at] == "]": lines[at - 1] += ","
        else: line += ","
    lines.insert(at, line)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

def add_script(repo, sid):
    (repo / "tools/owner_scripts/registry" / f"{sid}.json").write_text(json.dumps({"id": sid}) + "\n", encoding="utf-8")

def identity(repo):
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("core.autocrlf", "false")): sh(repo, "git", "config", k, v)

def commit(repo, msg): sh(repo, "git", "add", "-A"); sh(repo, "git", "commit", "-qm", msg)

def branches(edit_lane, edit_main, extra=()):
    d = Path(tempfile.mkdtemp()); origin, work = d / "origin", d / "work"
    sh(d, "git", "init", "-q", "-b", "main", str(origin)); identity(origin)
    for path in {*mechsync.LIST_FILES, *extra}:
        (origin / path).parent.mkdir(parents=True, exist_ok=True); shutil.copy(ROOT / path, origin / path)
    (origin / "tools/owner_scripts/registry").mkdir(parents=True); add_script(origin, "1")
    (origin / "other.txt").write_text("a\n", encoding="utf-8"); commit(origin, "base")
    sh(d, "git", "clone", "-q", str(origin), str(work)); identity(work)
    sh(work, "git", "checkout", "-q", "-b", "lane/1"); edit_lane(work); commit(work, "lane"); sh(work, "git", "push", "-q", "origin", "lane/1")
    sh(origin, "git", "checkout", "-q", "main"); edit_main(origin); commit(origin, "main side")
    sh(work, "git", "fetch", "-q", "origin")
    return work

def each(*keys):
    def edit(repo):
        for path in mechsync.LIST_FILES:
            for k in keys: add(repo, path, k)
    return edit

def git_of(work): return lambda a: run(["git", *a], cwd=str(work))

def test_two_branches_that_each_add_an_entry_leave_no_conflict():
    # "~" sorts after every key (the last line of a list: the .json comma case); "M-" lands in the middle
    for lane_keys, main_keys in ((["M-lane", "~lane"], ["M-main", "~main"]), (["~a"], ["~b"]), (["~b"], ["~a"])):
        def lane(r, k=lane_keys): each(*k)(r); add_script(r, "2")
        def main(r, k=main_keys): each(*k)(r); add_script(r, "3")
        work = branches(lane, main); old = sh(work, "git", "rev-parse", "HEAD").strip()
        rc, out, new = mechsync.sync(run, work, "origin", "main", "lane/1")
        assert rc == 0 and new, (rc, out)
        for path in mechsync.LIST_FILES:
            text = (work / path).read_text(encoding="utf-8")
            assert "<<<<<<<" not in text and all(f'"{k}"' in text for k in lane_keys + main_keys), path
            check_sorted(path, text)
        assert sorted(f.name for f in (work / "tools/owner_scripts/registry").iterdir()) == ["1.json", "2.json", "3.json"]
        assert mechsync.only_clean_merges(git_of(work), old, new, "origin/main"), "the script's merge counts as a clean merge of main"
        add(work, "tools/runner/alarm_names.py", "M-typed"); sh(work, "git", "commit", "-qa", "--amend", "--no-edit")
        assert not mechsync.only_clean_merges(git_of(work), old, "HEAD", "origin/main"), "a hand-typed line in the merge commit does not carry"

def test_the_scripted_merge_carries_the_review_and_the_owners_yes():
    work = branches(each("M-lane"), each("M-main")); old = sh(work, "git", "rev-parse", "HEAD").strip()
    rc, out, new = mechsync.sync(run, work, "origin", "main", "lane/1")
    assert rc == 0 and new and mechsync.pr_diff_unchanged(git_of(work), old, new, "origin/main"), (rc, out)

def refused(lane, main):
    work = branches(lane, main); head = sh(work, "git", "rev-parse", "HEAD")
    rc, out, new = mechsync.sync(run, work, "origin", "main", "lane/1")
    assert rc == 2 and not new and sh(work, "git", "rev-parse", "HEAD") == head and not sh(work, "git", "status", "--porcelain"), (rc, out)
    return out

def change(value):
    def edit(repo):
        p = repo / "tools/runner/hygiene_flags.py"; s = p.read_text(encoding="utf-8")
        assert '"alarm-text": "on"' in s; p.write_text(s.replace('"alarm-text": "on"', f'"alarm-text": "{value}"'), encoding="utf-8", newline="\n")
    return edit

def other_too(v):
    def edit(repo): each(f"~{v}")(repo); (repo / "other.txt").write_text(f"{v}\n", encoding="utf-8")
    return edit

def test_any_other_conflict_still_goes_to_the_resolver():
    assert "hygiene_flags.py" in refused(change("off"), change("log"))                 # a changed line, not an added one
    twice = lambda v: lambda r: add(r, "tools/runner/alarm_names.py", "~same", f'    "~same": "{v}",')
    assert "alarm_names.py" in refused(twice("x"), twice("y"))                          # the same new key, two values
    assert "other.txt" in refused(other_too("p"), other_too("q"))                      # a file that is not in the list

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"): fn(); print("ok", name)
