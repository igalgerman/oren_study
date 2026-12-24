# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5686 (24 Dec): on the Linux server every worker prompt lost its middle (Acceptance proofs, LIVE-CHECK) to the Windows line limit."""
    global R
    import remote
    prompt, sent = R.remote_worker_prompt(701, "pack"), []
    remote.MAX_CMD_CHARS = remote.default_cmd_chars("posix")
    remote.launch(701, prompt, ".", run=lambda c, env=None: (sent.append(c), (0, ""))[1])
    task = next(c for c in sent if "run" in c)[-1]
    assert remote.one_line(prompt.replace('"', "'")) in task and "left out" not in task, task[:200]
