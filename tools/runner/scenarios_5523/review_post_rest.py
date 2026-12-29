# Run by ../test_5523_scenarios.py, inside its namespace (R, DIR, ...).
def scenario():
    """#6463 (29 Dec, after #6468): the finished cloud review of PR #6424 was lost again. The one post shape the prompt named, `gh pr comment`, needs GraphQL,
    which a cloud session refuses (HTTP 403), and the STUCK line was `gh issue comment`, lost the same way. Here GitHub refuses what the real one refuses."""
    global R
    import re, shlex
    def cloud_github(command):
        """What a cloud session can post: a REST comment from a file. `gh pr ...` and `gh issue ...` use GraphQL: 403."""
        words = shlex.split(command)
        if words[:2] in (["gh", "pr"], ["gh", "issue"]): return "HTTP 403: GitHub GraphQL is not available"
        ok = words[:2] == ["gh", "api"] and len(words) == 5 and re.fullmatch(r"repos/[\w.-]+/[\w.-]+/issues/\d+/comments", words[2]) and words[3] == "-F" and words[4].startswith("body=@/")
        return "" if ok else "HTTP 404"
    prompt = R.remote_review_prompt(701, 7010)
    named = [c for c in re.findall(r"`(gh [^`]*)`", prompt) if c.endswith((".md", "<file>"))]
    assert sorted(c.rsplit("/", 1)[-1] for c in named) == ["review.md", "stuck.md"], ("the verdict and the STUCK command", named)
    refused = {c: cloud_github(c) for c in named if cloud_github(c)}
    assert not refused, ("a cloud review cannot post with this", refused)
