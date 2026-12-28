# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5302 (27 Dec 23:57): the tests list for main came back without a run that had finished 40 min earlier, and main_idle alarmed. It asks again by head_sha."""
    global Path, W, tempfile
    import main_idle as M
    head = {"sha": "a" * 40, "date": "2026-12-27T20:00:00Z"}
    said = []
    got = M.tick(1_830_000_000, lambda: (head, []), said.append, Path(tempfile.mkdtemp()) / "main_idle.json", log=lambda *a: None,
                 again=lambda sha: [{"head_sha": sha, "status": "completed", "conclusion": "success"}])
    assert got == "ok" and not said, (got, said)
