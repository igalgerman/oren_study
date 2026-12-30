# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6670 (29 and 30 Dec): another user's cloudflared raised UDP open-port alarms again after each restart. `ss` shows no process name for another user's socket, only its cgroup."""
    global W
    import sys, tempfile
    from pathlib import Path
    sys.path.insert(0, str(Path(W.__file__).resolve().parents[1] / "move"))
    import selfcheck as S
    root, group = Path(tempfile.mkdtemp()), "/user.slice/user-1001.slice/user@1001.service/app.slice/manager-t3.service"
    for path, text in (("proc/sys/net/ipv4/ip_local_port_range", "32768\t60999\n"), (f"sys/fs/cgroup{group}/cgroup.procs", "991\n"), ("proc/991/comm", "cloudflared\n")):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
    ports = [34801, 47308, 54078, 57616]
    def run(argv):
        if argv[0] == "ip": return 0, ""
        if argv[-1] == "-ltn": return 0, ""
        return 0, "\n".join(f"UNCONN 0 0 0.0.0.0:{p} 0.0.0.0:* cgroup:{group}" for p in ports)
    st = {}
    for _ in range(2):      # a UDP port is told only when it is there twice
        found = S.ports({"run": run, "root": root}, st)
        assert not found, found
        assert not st["udp"], st
    ports = [61000 + 1, 9004]      # outside the ephemeral range: the rule does not cover the whole service
    S.ports({"run": run, "root": root}, st)
    assert list(S.ports({"run": run, "root": root}, st)) == ["port-udp-61001", "port-udp-9004"]
