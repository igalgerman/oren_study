"""#5451: every PR merge and auto-merge write under tools uses the stale-CI guard."""
import ast
import os
import re
from pathlib import Path

os.environ["OREN_TEST"] = "1"

TOOLS = Path(__file__).resolve().parents[1]
GATE = TOOLS / "runner" / "merge.py"
COMMAND = re.compile(r"\bgh\b[^\n;&|]*?\bpr\s+merge\b")
SHELL_COMMAND = re.compile(r"(?:^|[;&|])\s*" + COMMAND.pattern)
MUTATION = re.compile(r"\b(?:mergePullRequest|enablePullRequestAutoMerge)\s*\(")
REST = re.compile(r"(?:^|/)pulls/[^/\s]+/merge\b")
SDK = re.compile(r"\b(?:pulls|pullRequests)\.merge\s*\(")
WRITE_FLAGS = {"PUT", "--method=PUT", "-XPUT", "-f", "-F", "--raw-field", "--field"}
SCRIPTS = {".sh", ".ps1", ".cmd", ".js", ".mjs", ".cjs", ".ts", ".tsx"}


def literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(literal(part) or "{}" for part in node.values)
    return ""


def writes_pr_merge(call):
    # agy_safety's deny probe has an invalid PR number and a dummy repo.
    if isinstance(call.func, ast.Name) and call.func.id == "Case":
        if [literal(arg) for arg in call.args] == ["a merge", "merge", "gh pr merge 0 -R probe/none"]:
            return False
    if isinstance(call.func, ast.Attribute) and call.func.attr == "merge" and SDK.search(ast.unparse(call.func) + "("):
        return True
    args = [*call.args, *(kw.value for kw in call.keywords)]
    parts = [arg for node in args for arg in getattr(node, "elts", [node])]
    words = [literal(part) for part in parts]
    if "--disable-auto" not in words and ("pr", "merge") in zip(words, words[1:]):
        return True
    rest_write = WRITE_FLAGS.intersection(words) or getattr(call.func, "attr", "") == "put"
    return any(MUTATION.search(word) or (SHELL_COMMAND.search(word) and "--disable-auto" not in word)
               or (REST.search(word) and (rest_write or re.search(r"(?:\b|-X)(?:PUT|put)\b", word)))
               for word in words)


# #6813: a PR of a merge group has its own guard: the candidate that tested it on exactly this main is green (test_merge_train.py part 16)
GUARDS = {"checked_merge": "(why := pr_stale_ci(pr, gh, repo))", "group_merge": "(why := group_refusal(gh, repo, cand, before))"}


def guarded_commands(tree):
    """The sole raw write of each of the two merge commands must follow its guard, the first statement, which raises on refusal."""
    found = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or node.name not in GUARDS:
            continue
        if len(node.body) < 3:
            continue
        guard, write = node.body[1], node.body[-1]
        if (isinstance(guard, ast.If) and ast.unparse(guard.test) == GUARDS[node.name]
                and len(guard.body) == 1 and ast.unparse(guard.body[0]) == 'raise StaleCI(why)' and not guard.orelse
                and isinstance(write, ast.Return)):
            found.append(write.value)
    return found


def unguarded_merges(path, source):
    if path.suffix == ".py":
        tree = ast.parse(source, filename=str(path))
        allowed = guarded_commands(tree) if path == GATE else []
        return [call.lineno for call in ast.walk(tree)
                if isinstance(call, ast.Call) and not any(call is a for a in allowed) and writes_pr_merge(call)]
    return [n for n, line in enumerate(source.splitlines(), 1)
            if not line.lstrip().startswith(("#", "//"))
            and ((COMMAND.search(line) and "--disable-auto" not in line) or MUTATION.search(line) or SDK.search(line)
                 or (REST.search(line) and re.search(r"(?:\b|-X)(?:PUT|put)\b", line)))]


for sample in ('gh("pr", "merge", pr, "--auto")', 'run(["gh", "pr", "merge", pr])',
               'gh("api", "-X", "PUT", f"repos/o/r/pulls/{pr}/merge")',
               'gh("api", "graphql", "-f", "query=mutation { enablePullRequestAutoMerge(input: {}) {} }")',
               'client.pulls.merge(pull_number=pr)'):
    assert unguarded_merges(Path("example.py"), sample) == [1], sample
for name, guard in GUARDS.items():      # the real shape passes only in merge.py, with its own guard, unconditional
    shape = 'def {}(pr, gh):\n    "d"\n    if {}:\n        raise StaleCI(why)\n    return gh("pr", "merge", str(pr), "--squash")'
    assert unguarded_merges(GATE, shape.format(name, guard)) == [] and unguarded_merges(Path("example.py"), shape.format(name, guard)) == [5]
    for bad in ("not skip and " + guard, "why", *(g for g in GUARDS.values() if g != guard)):
        assert unguarded_merges(GATE, shape.format(name, bad)) == [5], (name, bad)
assert unguarded_merges(Path("example.py"), 'gh("pr", "merge", pr, "--disable-auto")') == []
assert unguarded_merges(Path("example.py"), 'gh("api", "repos/o/r/pulls/7/merge")') == []
assert unguarded_merges(Path("example.sh"), 'gh --repo o/r pr merge "$pr" --auto') == [1]

misses = []
for path in sorted(TOOLS.rglob("*")):
    if path.name.startswith("test_") or "scenarios_5523" in path.parts or "node_modules" in path.parts:
        continue
    if path.suffix == ".py" or path.suffix in SCRIPTS:
        misses.extend(f"{path.relative_to(TOOLS.parent)}:{line}"
                      for line in unguarded_merges(path, path.read_text(encoding="utf-8-sig")))
assert not misses, "PR merge or auto-merge without the #3809 check:\n" + "\n".join(misses)
print("OK test_merge_entrypoints")
