def scenario():
    """#6378 (27 Dec): with Slack set up on the server, the watchdog's Slack step parsed the bridge's whole import graph on every run (5-19 s). Only a changed file is parsed again."""
    global ast, os, tempfile
    import slack_bridge as SB
    real, parsed = ast.parse, []
    d = tempfile.mkdtemp(); r = os.path.join(d, "tools", "runner"); os.makedirs(r)
    for name, src in (("slack_bridge.py", "import helper\n"), ("helper.py", "")):
        with open(os.path.join(r, name), "w", encoding="utf-8") as f: f.write(src)
    ast.parse = lambda src, *a, **k: parsed.append(1) or real(src, *a, **k)
    try:
        first = SB.bridge_files(d); n = len(parsed)
        assert n == 2 and SB.bridge_files(d) == first and len(parsed) == n, parsed
    finally: ast.parse = real
