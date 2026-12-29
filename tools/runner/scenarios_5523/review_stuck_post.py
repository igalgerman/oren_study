# Run by ../test_5523_scenarios.py, inside its namespace (R, DIR, ...).
def scenario():
    """#6463 (28 Dec): finished cloud reviews were lost on the post. The STUCK line was still asked for as inline `--body` text, and the one-context block named
    no post shape. A refused post is now reported from a file, and no review prompt asks for inline text."""
    global R
    import review_cut
    prompt = R.remote_review_prompt(701, 7010)
    block = review_cut.one_context_text("- a", 701, 7010, "o/r")
    assert "/issues/701/comments -F body=@/FULL/PATH/stuck.md" in prompt and "--body <" not in prompt, "the STUCK line is asked for as inline text"
    assert "/issues/7010/comments -F body=@/FULL/PATH/review.md" in block, "the one-context block names no post shape"
