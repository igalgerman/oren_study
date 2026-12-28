# Run by ../test_5523_scenarios.py, inside its namespace (R, DIR, ...).
def scenario():
    """#6256 (28 Dec, after the #5370 guard fix): two finished cloud reviews (PR #6424, #6461) were never posted, the guard refused the post command. The
    prompt said only `--body-file <file>`, so each reviewer picked its own shape. Every prompt that makes a cloud reviewer post now names the one shape
    the guard lets through, and the named command really passes the guard."""
    global R, DIR
    import importlib.util, re, severity
    spec = importlib.util.spec_from_file_location("guard_6256", DIR.parents[2] / ".claude" / "hooks" / "guard.py")
    guard = importlib.util.module_from_spec(spec); spec.loader.exec_module(guard)
    post = "gh pr comment 7010 --repo o/r --body-file <file>"          # what runner.py hands the second reviewer and the tie-breaker of a cloud run
    finding = {"fp": "a1", "level": 1, "kind": "security", "where": "a.py:1", "text": "x"}
    for name, prompt in (("reviewer", R.remote_review_prompt(701, 7010)),
                         ("second reviewer", severity.second_prompt(7010, "o/r", [finding], post)),
                         ("tie-breaker", severity.tiebreak_prompt(7010, "o/r", "x", "h", post))):
        cmds = re.findall(r"`(gh pr comment [^`]*)`", prompt)
        assert len(cmds) == 1 and re.search(r" --body-file /[\w./-]+\.md$", cmds[0]), (name, "no literal .md post command", cmds)
        assert not guard.check(cmds[0], branch=lambda: "main"), (name, "the guard refuses the named command", guard.check(cmds[0], branch=lambda: "main"))
        assert "Write tool" in prompt and "never with a shell command" in prompt and "alone" in prompt, (name, "how to write the file and run the post is not said")
