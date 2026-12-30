# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6679 (29-30 Dec): an owner-action line of 206 characters made a to-do step over the console's 200 limit: HTTP 400 on every scan, the card never saved."""
    global working, steady
    import owner_todo as T, console_mirror as CM
    steady()
    saved = []
    def console(method, url, key, body=None):
        if len(body["title_he"]) > 300 or len(body["steps_he"]) > 3 or any(len(s) > 200 for s in body["steps_he"]): return 400, {"error": "bad request"}
        saved.append(body); return 200, {"ok": True}
    CM.http = console
    words = "after the merge, run the setup once more so the server's timers take the new version. Paste in PowerShell: ssh -t -o User=root factory python3 -B ~factory/factory/a/tools/move/data_user.py --factory factory"
    T._FAILS.clear()
    assert T.push({"url": "https://x.test", "push_key": "p"}, {"key": "infra:o.r:oa-5980", "issue": 5980, "title_he": words, "steps_he": [words]}), T.fail_reason()
    assert saved and " ".join(saved[0]["steps_he"]) == words and not T.fail_reason()
    working("a long card does not stop the factory")
