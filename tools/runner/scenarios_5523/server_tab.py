# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5660 (24 Dec): on a server without the herdr app the watchdog restarted the inspector with no herdr.space label: the owner lost its tab on the PC."""
    global Path, R, W, alarm_keys, contextlib, io, tempfile
    import quiet
    quiet.has_desktop, ran = (lambda *a, **k: False), []
    R.hc = lambda *a, **k: (ran.append(a), (0, ""))[1]
    R.CFG.update(herdr_app="/no/such/herdr-app", main_checkout=tempfile.mkdtemp(prefix="main-test-"), inspector_handoff=str(Path(tempfile.mkdtemp(prefix="hand-test-")) / "h.md"), show_sessions=["inspector"])
    with contextlib.redirect_stdout(io.StringIO()):
        W.check_control([{"name": "inspector", "state": "finished", "address": "s/1"}])
    starts_ = [a for a in ran if a[0] == "run" and "inspector" in a]
    assert len(starts_) == 1 and "herdr.space=factory" in starts_[0], ran
    assert not alarm_keys(), alarm_keys()
