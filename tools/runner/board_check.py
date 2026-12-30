"""#5068 (owner order, 21 Dec 2026: "we must make this dashboard 100% correct"): every number and row on every screen of the owner's board against its real source.
`mismatches(runs, b, now)` = the list of plain lines "screen: what is shown, what the source says" ([] = the board is right). Local files only: no gh, no model, no network.
The screens: workers (tile and rows), work, needs-you, health, today, projects, budget, journal, the console's copy, and the panel copy the owner has installed.
The watchdog runs it every 10 min (board_check_tick) and raises ONE alarm to the inspector when a mismatch is there in two checks in a row (a source that moved between
two reads is not a mismatch). By hand: python3 tools/runner/board_check.py [RUNS_DIR] (exit 1 with the list). A number the board itself says is unknown or old is not compared."""
import calendar, json, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "herdr" / "factory-board"))
import board as B, journal_events as JE, lane_count as LC, owner_task as OT, no_lane as NL

EVERY_S = 600
PREVIEW = ("panel-preview", "panel", "board.json")      # a panel version installed for the owner's review (PR 3984) reads its own file
JOURNAL_S = 3600      # the journal lines of the last hour: older samples keep the words of their time

def _json(p):
    try: d = json.loads(Path(p).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}
def _int(x): return x if isinstance(x, int) and not isinstance(x, bool) else None
def _at(iso):
    try: return calendar.timegm(time.strptime(str(iso)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return None

def tile(b, key):
    """The value of a tile that claims to be current, else None (unknown or marked old = the board already says so)."""
    t = next((x for x in b.get("tiles") or [] if x.get("key") == key), {})
    return None if t.get("unknown") or t.get("stale") else t.get("value")

def workers(b, src):
    """The tile's numbers add up to the rows, and every row is work that really goes on."""
    out, rows, cn = [], b.get("running"), b.get("counts") or {}
    v = tile(b, "workers")
    if rows is not None and cn.get("working") is not None:
        n = cn["working"] + (cn.get("extra") or 0)
        busy = sum(not r.get("waits") for r in rows)      # #5272: a row that only waits uses no worker
        if n != busy: out.append(f"workers: the tile counts {n}, the work screen lists {busy} working rows")
        if v is not None and not str(v).lstrip("≈").startswith(f"{cn['working']} "): out.append(f"workers: the tile says {v!r}, the count is {cn['working']}")
    ll = src["lane_line"]
    if rows is not None and cn.get("working") is not None and ll:      # #5260: `extra` is made from the rows, so the sum above cannot catch a wrong split: the count against the lane line itself
        labels = {i.get("number"): B._names(i) for i in src["gh"].get("open") or [] if isinstance(i, dict)}
        lane = [r["n"] for r in rows if not r.get("waits") and not r.get("own") and not labels.get(r["n"], set()) & set(NL.NO_LANE)]
        k = len(set(lane) & set(ll.get("labels") or []) | set(LC.cloud_nums(src["runs"], lane, src["fixing"])))
        if k != cn["working"]: out.append(f"workers: {cn['working']} lane workers are counted, the lane line (working.json) and the cloud records give {k} of the listed rows")
    own = {w.get("issue"): w for w in src["owner"].get("workers") or []}
    gone = {a.get("issue") for a in src["owner"].get("alarms") or [] if a.get("kind") == "stale"}
    gh = src["gh"]; open_n = {i.get("number") for i in gh.get("open") or []}
    closed = {i.get("number") for i in gh.get("closed") or []} - open_n
    for r in rows or []:
        n = r.get("n"); w = own.get(n) or {}
        kept = r.get("still_on") and not w.get("reported_done")      # #5204: the board keeps it though an earlier merge or the closed issue says otherwise (#5090), never after RESULT: DONE
        why = "its issue is closed" if n in closed and not kept else "its worker tab is gone" if n in gone else f"its worker is {w['state']}" if w.get("state") and w["state"] not in OT.WORKING and r.get("own") and not (kept and w["state"] in B.OVER_STATES) else ""
        if why: out.append(f"workers: #{n} is shown as working, but {why}")
    shown = {r.get("n") for r in rows or []}
    if rows is not None:
        for n, w in own.items():
            if w.get("state") in OT.WORKING and n not in shown and n not in closed and n not in gone: out.append(f"workers: owner worker #{n} runs but has no row")
    return out

def work(b, src):
    W = b.get("work")
    if not W: return []
    p, out, cn = W["parts"], [], b.get("counts") or {}
    s = sum(x["n"] for x in p.values())
    if s != W["total"]: out.append(f"work: the parts add up to {s}, the total says {W['total']}")
    have = sum(1 for i in src["gh"].get("open") or [] if isinstance(i, dict) and isinstance(i.get("number"), int) and NL.is_task(i))
    known = {i.get("number") for i in src["gh"].get("open") or [] if isinstance(i, dict)}
    extra = sum(1 for r in b.get("running") or [] if r.get("n") not in known)
    if src["same_gh"] and W["total"] != have + extra: out.append(f"work: {W['total']} open tasks shown, GitHub's list has {have}")
    if b.get("running") is not None and p["working"]["n"] != len(b["running"]): out.append(f"work: 'in work' says {p['working']['n']}, {len(b['running'])} rows are listed")
    for k, x in p.items():
        bp = x.get("by_project") or {}
        if bp and sum(bp.values()) != x["n"]: out.append(f"work: {k} is {x['n']}, its projects add up to {sum(bp.values())}")
    if src.get("same_tree") and src.get("runs"):      # #5068 h: the tree line of the work screen is the state file's own numbers (compared only while the file is the version the board was built from)
        tr, st = W.get("tree"), B._tree(src["runs"], b.get("at") or src["now"])
        if tr != st: out.append(f"work: the task tree line says {tr}, tree_state.json says {st}")
    if tile(b, "can_start") is not None and cn.get("can_start") != tile(b, "can_start"): out.append(f"work: the can-start tile says {tile(b, 'can_start')}, the count is {cn.get('can_start')}")
    return out

def needs_you(b, src):
    v = tile(b, "needs_you")
    if v is None: return []
    out, rows = [], b.get("owner_qs")
    if rows is not None and len(rows) != v: out.append(f"needs-you: the tile says {v}, {len(rows)} rows are listed")
    bp = b.get("owner_q_by_project")
    if bp and sum(bp.values()) != v: out.append(f"needs-you: the tile says {v}, the projects add up to {sum(bp.values())}")
    m = src["insp"]; items = B.needs_you_items(m.get("data") or m, src["now"]) if m else None
    if src["same_insp"] and items is not None and len(items) != v: out.append(f"needs-you: the tile says {v}, the inspector's file has {len(items)}")
    return out

def health(b, src):
    rows, v, out = b.get("health"), tile(b, "health"), []
    if rows is None: return []
    bad = [r["key"] for r in rows if r["key"] in B.HEALTH_SHOWN and r["state"] == "failing"] + [x["id"] for x in (b.get("health_check") or {}).get("reds") or []]
    if v is not None and (v if isinstance(v, int) else 0) != len(bad): out.append(f"health: the tile says {v}, {len(bad)} rows fail ({', '.join(bad)})")
    for r in rows:
        if r["state"] != "ok" and r["key"] in B.HEALTH_SHOWN and not str(r["text"]).startswith((B.FOR_OWNER, B.FOR_AGENTS)): out.append(f"health: the row {r['key']} does not say if it is for the owner")
    A, inc = b.get("agent_alarms"), src["journal"].get("incidents")
    if A and isinstance(inc, dict) and src["same_journal"]:
        n = sum(1 for i in inc.values() if isinstance(i, dict) and i.get("kind") == "alarm" and isinstance(i.get("opened"), (int, float)))
        if A["count"] != n: out.append(f"health: {A['count']} agent alarms shown, {n} are open in the journal")
    return out

def today(b, src):
    v, out = tile(b, "done_today"), []
    if v is None: return []
    t = ((b.get("today") or {}).get("merged") or [None])[0]
    if t != v: out.append(f"today: the tile says {v} merged, the day's count is {t}")
    bp = b.get("done_by_project")
    if bp and sum(bp.values()) != v: out.append(f"today: {v} merged, the projects add up to {sum(bp.values())}")
    if src["same_gh"]:
        t0 = B._midnight(b["at"]); n = sum(1 for p in src["gh"].get("prs") or [] if (_at(p.get("mergedAt")) or 0) >= t0 and p.get("mergedAt"))
        if v < n: out.append(f"today: {v} merged shown, GitHub's list alone has {n}")
    return out

def projects(b, src):
    rows, out = b.get("projects") or [], []
    if not src["same_gh"] or not rows or any(r.get("issues") is None for r in rows): return []
    n, have = sum(r["issues"] for r in rows), sum(NL.is_task(i) for i in src["gh"].get("open") or [])
    if n != have: out.append(f"projects: the rows add up to {n} open issues, GitHub's list has {have}")
    return out

def budget(b, src):
    v, u = tile(b, "week"), src["usage"]
    if v is None or not src["same_usage"]: return []
    bk = next((x for x in u.get("buckets") or [] if isinstance(x, dict) and x.get("kind") == "seven_day"), {})
    pct = bk.get("pct", u.get("week_pct"))
    return [f"budget: the week tile says {v}%, the usage reading says {pct}%"] if isinstance(pct, (int, float)) and round(pct) != v else []

def journal(b, src):
    """Every sample with a missing worker (fewer than allowed) has a reason the screens have words for; one line per bad word."""
    bad = {}
    for e in src["samples"]:
        d = e.get("detail") or {}; w, a = _int(d.get("workers")), _int(d.get("allowed"))
        if w is not None and a is not None and w < a and d.get("why") not in JE.WHY_WORDS: bad[str(d.get("why"))] = bad.get(str(d.get("why")), 0) + 1
        if w is None and not d.get("why"): bad["no count and no word"] = bad.get("no count and no word", 0) + 1
    return ([f"journal: the store could not be read ({src['samples_error']}), so it was not checked"] if src.get("samples_error") else []) + [f"journal: {n} missing-worker lines of the last hour have no reason (word: {k})" for k, n in sorted(bad.items())]

def console(b, src):
    """The console's json is a cut of this board: the same numbers, row for row."""
    import console_now as CN
    s = CN.payload("x/y", b, "", False, "", scrub=lambda t: t)["state"]; out = []
    for x, t in zip(s["tiles"], b.get("tiles") or []):
        if x["unknown"] != t["unknown"] or (x["value"] != t["value"] and not str(t["value"]).startswith(str(x["value"]).rstrip("…"))): out.append(f"console: tile {t['key']} says {x['value']!r}, the board {t['value']!r}")
    rows = b.get("running") or []
    if len(s["running"]) != min(len(rows), CN.MAX_RUNNING): out.append(f"console: {len(s['running'])} working rows, the board lists {len(rows)}")
    bp = s.get("by_project")
    if bp and all(x["working"] is not None for x in bp.values()) and sum(x["working"] for x in bp.values()) != sum(not r.get("waits") for r in rows): out.append(f"console: the projects' workers add up to {sum(x['working'] for x in bp.values())}, the board lists {sum(not r.get('waits') for r in rows)} working rows")
    return out

def installed(b, src):
    """The panel copy installed for the owner shows the same tiles; compared only when it is alive and was written within 3 min of this board."""
    p = src["preview"]
    if not p or abs((p.get("at") or 0) - b["at"]) > 180: return []
    out = []
    for t in b.get("tiles") or []:
        o = next((x for x in p.get("tiles") or [] if x.get("key") == t["key"]), None)
        if o is None: out.append(f"installed panel: no tile {t['key']}"); continue
        mine = "old" if t.get("stale") or t.get("unknown") else str(t["value"]).split(" ועוד ")[0]
        his = "old" if o.get("stale") or o.get("unknown") else str(o["value"]).split(" ועוד ")[0]
        if mine != his and abs((o.get("at") or 0) - (t.get("at") or 0)) <= 86400 and (t["key"] in ("health", "week") or o.get("at") == t.get("at")):
            out.append(f"installed panel: tile {t['key']} says {o.get('value')!r}{' (old)' if his == 'old' else ''}, the main board says {t['value']!r}{' (old)' if mine == 'old' else ''}")
    return out

SCREENS = {"workers": workers, "work": work, "needs-you": needs_you, "health": health, "today": today, "projects": projects, "budget": budget, "journal": journal, "console": console, "installed panel": installed}

def sources(runs, b, now):
    """The source files, and for each whether it is still the version the board was built from (a source rewritten since is not compared: the next check sees it)."""
    runs = Path(runs)
    old = lambda name: (runs / name).exists() and (runs / name).stat().st_mtime <= b["at"]
    gh, samples_error = _json(runs / "gh_cache.json"), ""
    try:
        import factory_journal as J
        samples = J.read(since=now - JOURNAL_S, runs=runs, event="sample")
    except Exception as e: samples, samples_error = [], f"{type(e).__name__}: {e}"
    mode, ll = B._lane_line(runs, b["at"])
    fixing = LC.fix_rounds(runs, now, heads=LC.pr_heads(gh.get("prs")), issues=B._open_lane_issues(gh))
    return {"now": now, "runs": runs, "fixing": fixing, "lane_line": ll if mode == "ok" and old("working.json") else None, "same_tree": old("tree_state.json"), "gh": gh, "same_gh": isinstance(gh.get("ts"), (int, float)) and int(gh["ts"]) == b.get("gh_at") and bool(gh.get("open_complete")), "owner": _json(runs / "owner_task.json"),
            "insp": _json(runs / "inspector_mod.json"), "same_insp": old("inspector_mod.json"), "journal": _json(runs / "journal_state.json"), "same_journal": old("journal_state.json"),
            "usage": _json(runs / "usage.json"), "same_usage": old("usage.json"), "samples": samples, "samples_error": samples_error, "preview": _json(runs.joinpath(*PREVIEW))}

def mismatches(runs, b=None, now=None):
    now = time.time() if now is None else now
    b = b or _json(Path(runs) / "board.json")
    if not b.get("at"): return ["board: there is no board file"]
    src, out = sources(runs, b, now), []
    for name, f in SCREENS.items():
        try: out += f(b, src)
        except Exception as e: out.append(f"{name}: the check itself failed ({type(e).__name__}: {e})")
    return out

def tick(runs, st, alarm, now=None):
    """Every EVERY_S: ONE alarm with every mismatch that is in two checks in a row; told again only when the list changes (the subject names the screens, so alerts.py does not drop a changed list as a repeat). st = the caller's dict {last, seen, told}. -> the lasting list."""
    now = time.time() if now is None else now
    if now - st.get("last", 0) < EVERY_S: return None
    st["last"] = now
    found = mismatches(runs, now=now); kind = lambda s: "".join(c for c in s if not c.isdigit())
    lasting = [m for m in found if kind(m) in st.get("seen", ())]
    st["seen"] = [kind(m) for m in found]
    keys = sorted(kind(m) for m in lasting)
    if keys != st.get("told", []):
        st["told"] = keys
        if lasting: alarm("BOARD-MISMATCH", "board " + "+".join(sorted({m.split(":")[0] for m in lasting})), "WATCHDOG (#5068): the board does not match its sources, in two checks in a row: " + "; ".join(lasting[:8]) + (f"; and {len(lasting) - 8} more" if len(lasting) > 8 else "") + ". Full list: python3 tools/runner/board_check.py")
    return lasting

def main(argv):
    runs = Path(argv[0]) if argv else HERE / ".runs"
    found = mismatches(runs)
    print("\n".join(found) if found else "board check: every screen matches its sources")
    return 1 if found else 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
