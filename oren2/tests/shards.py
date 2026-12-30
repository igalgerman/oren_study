#!/usr/bin/env python3
"""CI shard assignment from measured suite times (#846).
  shards.py assign <n> <i> <key>...   print the suite keys that belong to shard i of n (list order kept)
  shards.py regen <n> <times.tsv>...  rewrite shards.txt: greedy, longest suite to the shortest shard
shards.txt lines: "<suite-key> <shard> <seconds>". A suite missing from it goes to the currently shortest shard (the median time counts as its load)."""
import os, sys, statistics, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
LIST = os.environ.get("SHARDS_FILE", os.path.join(HERE, "shards.txt"))

def read_list():
    out = {}
    try:
        for ln in open(LIST):
            p = ln.split("#")[0].split()
            if len(p) >= 3: out[p[0]] = (int(p[1]), float(p[2]))
    except OSError:
        pass
    return out

def assign(n, keys):
    known = read_list()
    load = [0.0] * n
    where = {}
    for k in keys:
        if k in known and 1 <= known[k][0] <= n:
            where[k] = known[k][0]; load[where[k] - 1] += known[k][1]
    med = statistics.median([known[k][1] for k in where]) if where else 1.0
    for k in keys:
        if k not in where:
            s = load.index(min(load)); where[k] = s + 1; load[s] += med
    return where

def regen(n, files):
    secs = {}
    for f in files:
        for ln in list(open(f))[1:]:
            p = ln.rstrip("\n").split("\t")
            if len(p) >= 2 and p[1].isdigit(): secs[p[0]] = max(secs.get(p[0], 0), int(p[1]))
    # PR timing artifacts omit the nightly-only phone suites. Use the checked-in
    # estimates only when none of the supplied timing files measured the suite.
    with open(os.path.join(HERE, "nightly-times.tsv")) as fallback:
        nightly = {key: int(seconds) for key, seconds in
                   (line.split() for line in list(fallback)[1:])}
    for key, seconds in nightly.items():
        secs.setdefault(key, seconds)
    try:  # keep only real suites (a renamed or removed suite in an old artifact must not stay in the list)
        listed = subprocess.run(["bash", os.path.join(HERE, "run.sh")], env=dict(os.environ, LIST_ONLY="1", NIGHTLY="1"), capture_output=True, text=True, check=True).stdout.splitlines()
        real = {s.strip().replace(" ", "-").replace("/", "-") for s in listed}   # #6672: run.sh prints names ("learn desktop"), the times files hold keys (learn-desktop)
        secs = {k: v for k, v in secs.items() if k in real}
    except Exception: pass
    load = [0.0] * n
    rows = []
    # Balance PR shards first, then place the extra nightly work.
    for k, t in sorted(secs.items(), key=lambda x: (x[0] in nightly, -x[1], x[0])):
        s = load.index(min(load)); load[s] += max(t, 1); rows.append((k, s + 1, max(t, 1)))
    with open(LIST, "w") as fh:
        fh.write("# CI shard list (#846): suite shard seconds. Regenerate: python3 tests/shards.py regen 6 times-*/times.tsv (add nightly timing files when available)\n")
        for k, s, t in sorted(rows, key=lambda r: (r[1], -r[2], r[0])): fh.write(f"{k} {s} {t}\n")
    print("loads:", " ".join(str(int(x)) for x in load))

if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "assign":
        n, i = int(sys.argv[2]), int(sys.argv[3]); w = assign(n, sys.argv[4:])
        print("\n".join(k for k in sys.argv[4:] if w[k] == i))
    elif len(sys.argv) >= 4 and sys.argv[1] == "regen":
        regen(int(sys.argv[2]), sys.argv[3:])
    else:
        print(__doc__); sys.exit(2)
