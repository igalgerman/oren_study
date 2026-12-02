"""Factory board topics (#1362): owner-chosen rows (a title, a status in words, a link) kept in ONE small config, not in board code.
Config: `topics.json` next to this file (public, synthetic ids only) plus a LOCAL file `~/.oren/board_topics.json` (env OREN_BOARD_TOPICS_LOCAL;
never committed: the names of the owner's other project folders live only there). Same shape; a local topic with the same id replaces the shipped one,
`{"id": "x", "remove": true}` hides it.
  {"stale_min": 15, "topics": [{"id": "game", "title": "Game", "source": "project:game", "url": "https://..." (optional), "stale_min": 15 (optional)}]}
Sources: `project:<registry name>` (counts the board already has), `push` (an agent or a script calls `push`), `folder` (+ `path`: the watcher reads git,
READ ONLY, and pushes the result). A feed is `.runs/topics/<id>.json`; one older than stale_min says so in words. Plain script: no model calls, no network.
CLI: python3 board_topics.py push <id> <status> [--tone ok|warn|bad|plain] [--url https://..] [--owner] | watch | list   (runs dir: env OREN_BOARD_RUNS)"""
import argparse, json, os, re, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_STALE_MIN = 15
WATCH_EVERY_S = 300          # the folder watcher re-reads a folder at most every 5 min
SOURCES = ("push", "folder")
TONES = {"ok": "done", "warn": "need", "bad": "stuck", "plain": "plain", "unknown": "unknown"}   # what an agent says -> the board's tones
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")

def _home(): return Path(os.environ.get("USERPROFILE") or Path.home()) / ".oren"

def local_path():
    p = os.environ.get("OREN_BOARD_TOPICS_LOCAL")
    return Path(p) if p else _home() / "board_topics.json"

def _read(p):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception: return {}

def _valid(t, stale):
    if not isinstance(t, dict) or not isinstance(t.get("id"), str) or not ID_RE.fullmatch(t["id"]): return None
    if not isinstance(t.get("title"), str) or not t["title"].strip(): return None
    src = t.get("source", "push")
    if not (src in SOURCES or (isinstance(src, str) and src.startswith("project:") and len(src) > 8)): return None
    if src == "folder" and not (isinstance(t.get("path"), str) and t["path"]): return None
    sm = t.get("stale_min")
    return {"id": t["id"], "title": t["title"].strip(), "source": src, "url": t["url"] if isinstance(t.get("url"), str) and t["url"].startswith("https://") else "",
            "path": t.get("path") if src == "folder" else "", "stale_min": sm if isinstance(sm, (int, float)) and not isinstance(sm, bool) and sm > 0 else stale}

def load_config(shipped=None, local=None):
    """-> the topics in order: shipped ones, local ones replacing or added at the end, `remove` ones dropped. A broken local file is ignored."""
    base = _read(shipped or HERE / "topics.json")
    sm = base.get("stale_min")
    stale = sm if isinstance(sm, (int, float)) and not isinstance(sm, bool) and sm > 0 else DEFAULT_STALE_MIN
    out = {}
    for t in base.get("topics") or []:
        v = _valid(t, stale)
        if v: out[v["id"]] = v
    for t in _read(local or local_path()).get("topics") or []:
        if isinstance(t, dict) and t.get("remove") is True and isinstance(t.get("id"), str): out.pop(t["id"], None); continue
        v = _valid(t, stale)
        if v: out[v["id"]] = v
    return list(out.values())

def _feed_path(runs, tid): return Path(runs) / "topics" / f"{tid}.json"

def push(runs, tid, status, tone="plain", url="", owner=False, now=None):
    """Write the feed of one topic (atomic). `owner` = this needs the owner: the watchdog tells him once per change."""
    if not ID_RE.fullmatch(str(tid)): raise ValueError(f"bad topic id {tid!r}")
    p = _feed_path(runs, tid); p.parent.mkdir(parents=True, exist_ok=True)
    d = {"at": int(time.time() if now is None else now), "status": " ".join(str(status).split())[:140], "tone": tone if tone in TONES else "plain",
         "url": url if isinstance(url, str) and url.startswith("https://") else "", "owner": bool(owner)}
    tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8"); os.replace(tmp, p)

def _feed(runs, tid):
    """-> (feed dict, None) | (None, 'missing') | (None, 'unreadable')"""
    p = _feed_path(runs, tid)
    if not p.exists(): return None, "missing"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("at"), (int, float)) and isinstance(d.get("status"), str): return d, None
    except Exception: pass
    return None, "unreadable"

def folder_status(path, run=subprocess.run, isdir=os.path.isdir):
    """READ ONLY git look at a folder: -> (status, tone). Only `git status --porcelain` and `git log -1`; nothing is changed, fetched or pulled."""
    if not isdir(path): return "folder not found on this PC", "unknown"
    try:
        s = run(["git", "-C", path, "--no-optional-locks", "status", "--porcelain"], capture_output=True, text=True, timeout=20)
        l = run(["git", "-C", path, "log", "-1", "--format=%cr"], capture_output=True, text=True, timeout=20)
        if s.returncode != 0 or l.returncode != 0: return "git could not read the folder", "unknown"
    except Exception: return "git could not read the folder", "unknown"
    n = len([x for x in s.stdout.splitlines() if x.strip()])
    last = l.stdout.strip()
    return f"{'no changed files' if n == 0 else f'{n} changed file' + ('' if n == 1 else 's')}, {f'last commit {last}' if last else 'no commits yet'}", "plain"

def watch(runs, topics, now=None, run=subprocess.run, isdir=os.path.isdir, min_age_s=0):
    """The watcher: every `folder` topic is read (read only) and its result pushed as a feed. A fresh feed (< min_age_s) is left alone."""
    now = time.time() if now is None else now
    for t in topics:
        if t["source"] != "folder": continue
        f, _ = _feed(runs, t["id"])
        if f is not None and now - f["at"] < min_age_s: continue
        st, tone = folder_status(t["path"], run, isdir)
        push(runs, t["id"], st, tone, now=now)

def _plural(n, one, many=None): return f"{n} {one if n == 1 else many or one + 's'}"

def _project_row(t, projects, moving, first_name):
    """-> (status, tone, has_data). A project row never needs the owner: a stalled merge is the orchestrator's job and the #891 progress alarm
    (config.toml progress_alarm_min) already tells him; here 'stuck' is only a board colour. Owner pushes come only from explicit `--owner` feeds."""
    name = t["source"].split(":", 1)[1]
    r = next((p for p in projects or [] if p.get("name") == name), None)
    if r is None: return "no such project in the registry", "unknown", False
    if r.get("prs") is None or r.get("issues") is None: return "no GitHub data: the cache is old", "unknown", False
    if moving == "red" and name == first_name:
        return "stuck: pull requests wait and nothing merged for a while", "stuck", True   # no counts in it: the text stays the same while it is stuck
    return f"{_plural(r['prs'], 'PR')} and {_plural(r['issues'], 'issue')} open", "plain", True

def build(runs, now, topics, projects, moving, base_url):
    """-> one row per topic: {id, title, status, tone, url, stale, no_data, age_min, needs_owner}. A topic with no data says why in words (no_data=True);
    a stale feed says so (stale=True)."""
    first = (projects or [{}])[0].get("name") if projects else None
    rows = []
    for t in topics:
        row = {"id": t["id"], "title": t["title"], "url": t["url"], "stale": False, "no_data": False, "age_min": None, "needs_owner": False}
        if t["source"].startswith("project:"):
            row["status"], row["tone"], has = _project_row(t, projects, moving, first); row["no_data"] = not has
            row["url"] = row["url"] or (base_url if isinstance(base_url, str) and base_url.startswith("https://") else "")
        else:
            f, why = _feed(runs, t["id"])
            if f is None:
                row["status"], row["tone"], row["no_data"] = ("no status pushed yet" if why == "missing" else "status file unreadable"), "unknown", True
            else:
                age = max(0, round((now - f["at"]) / 60)); row["age_min"] = age
                row["url"] = f["url"] or row["url"]
                if now - f["at"] > t["stale_min"] * 60:
                    row.update(stale=True, tone="unknown", status=f"stale: no update for {age} min (last: {f['status']})")
                else: row.update(status=f["status"], tone=TONES.get(f.get("tone"), "plain"), needs_owner=bool(f.get("owner")))
        rows.append(row)
    return rows

def notify_changes(runs, rows, send):
    """Tell the owner (without him asking) once per CHANGE of a row that needs him. `send(text)` returns truthy when delivered; a failed send is retried next tick.
    A FRESH row with data that no longer needs him is forgotten, so the same problem coming back is told again. A stale row or one with no data
    says nothing new (a slow feed, a gh-cache gap), so the told state is kept and the same words after the gap are not told twice. -> messages sent."""
    p = Path(runs) / "topics_notified.json"
    try: st = json.loads(p.read_text(encoding="utf-8")); st = st if isinstance(st, dict) else {}
    except Exception: st = {}
    n = 0
    for r in rows:
        if not r["needs_owner"]:
            if not (r.get("stale") or r.get("no_data")): st.pop(r["id"], None)
            continue
        if st.get(r["id"]) == r["status"]: continue
        try: ok = send(f"לוח המפעל, {r['title']}: {r['status']}")
        except Exception: ok = False
        if ok: st[r["id"]] = r["status"]; n += 1
    try: tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8"); os.replace(tmp, p)
    except OSError: pass
    return n

def _runs():
    return Path(os.environ.get("OREN_BOARD_RUNS") or HERE.parents[1] / "runner" / ".runs")

def main(argv):
    ap = argparse.ArgumentParser(prog="board_topics.py", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("push"); p.add_argument("id"); p.add_argument("status"); p.add_argument("--tone", choices=sorted(TONES), default="plain")
    p.add_argument("--url", default=""); p.add_argument("--owner", action="store_true", help="this needs the owner: he is told once")
    sub.add_parser("watch"); sub.add_parser("list")
    a = ap.parse_args(argv[1:])
    topics = load_config()
    if a.cmd == "push":
        if a.id not in {t["id"] for t in topics}: print(f"unknown topic {a.id!r}; known: {', '.join(t['id'] for t in topics)}", file=sys.stderr); return 2
        push(_runs(), a.id, a.status, a.tone, a.url, a.owner); print("pushed"); return 0
    if a.cmd == "watch": watch(_runs(), topics); print("watched"); return 0
    for r in list_rows(_runs()): print(f"{r['id']}: {r['status']}")
    return 0

def list_rows(runs, now=None):
    """The `list` check: the rows exactly as the board builds them (registry + gh cache + feeds), so shipped project topics are not 'no such project'."""
    import board
    rows = board.build(runs, now).get("topics")
    if rows is None: raise SystemExit("board could not build the topics (see board_topics.load_config)")
    return rows

if __name__ == "__main__": sys.exit(main(sys.argv))
