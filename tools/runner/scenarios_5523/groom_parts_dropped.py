# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6494 (25-29 Dec): a groom run over its token limit dropped every decision, and a 15 percent week with no measured forecast skipped the night run.
    Now the run works in parts: the day-3 week runs, and a cut in part 2 keeps what part 1 applied."""
    global os
    import groom as G, groom_fake as K
    os.environ["HYGIENE_GROOM"] = "on"
    gh = K.FakeGH([K.issue(n) for n in range(1, 9)]); calls = []
    def propose(text):
        calls.append(1); scope = next(l for l in text.splitlines() if l.startswith("STAGE:")).rsplit(": ", 1)[1].split(", ")
        return True, "\n".join(K.line(issue=int(n), action="IMPORTANCE", importance="low", reason="only untidy") for n in scope), 1000 if len(calls) == 1 else G.RUN_TOKENS
    runs = K.setup(G, gh, propose=propose, week={"week_pct": 15.0, "week_projected": 160.0})
    rec = G.run("nightly", K.NOW, runs)
    marked = sorted(n for n, i in gh.issues.items() if any(l.startswith(G.IMP) for l in i["labels"]))
    assert marked == [1, 2, 3, 4, 5] and rec["applied"] == 5, f"part 1 must stay: {marked} {rec['line']}"
    queue = G._read(runs / G.STATE, {}).get("queue") or {}
    assert sorted(map(int, queue)) == [6, 7, 8], f"the tasks not reached stay queued: {queue}"
    G.IO.clear()
