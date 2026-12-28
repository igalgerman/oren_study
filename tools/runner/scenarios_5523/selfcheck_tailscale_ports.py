# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6441 (28 Dec): the server's self-check raised open-port alarms for Tailscale's own sockets and a loopback one; their ports change on restart, so it would repeat."""
    global W
    import sys, tempfile
    from pathlib import Path
    sys.path.insert(0, str(Path(W.__file__).resolve().parents[1] / "move"))
    import selfcheck as S
    ss = ["LISTEN 0 4096 0.0.0.0%lo:8053 0.0.0.0:*", "LISTEN 0 4096 100.101.102.103:41001 0.0.0.0:* cgroup:/system.slice/tailscaled.service", "LISTEN 0 4096 0.0.0.0:8080 0.0.0.0:*"]
    udp = ['UNCONN 0 0 0.0.0.0:34801 0.0.0.0:* users:(("cloudflared",pid=1,fd=3))', "UNCONN 0 0 0.0.0.0:41641 0.0.0.0:*"]
    def run(argv):
        if argv[0] == "ip": return 0, "3: tailscale0    inet 100.101.102.103/32 scope global tailscale0\n"
        return 0, "\n".join(ss if argv[-1] == "-ltn" else udp)
    found = S.ports({"run": run, "root": Path(tempfile.mkdtemp())}, {})
    assert list(found) == ["port-8080"], found
