#!/usr/bin/env python3
"""#6188 Once a week: the model grades and the usage per effort of aicodingdaily, read only through its MCP server, checked, then used by the router (providers.py).
OFF until config.toml [site_grades] author_ok holds the date of the site author's written OK (its terms forbid taking its data without it).
fetch()  the fixed requests | check()  a bad answer changes nothing | tick()  the weekly step; a read that changes which model a tier picks waits for an Opus check.
State, private: .runs/site_grades.json {since, tried, at (last good read), counts, seen, site: what is in use, undo, pending, alarmed}. No score is ever put in a message.
The tool and field names below are assumed, never seen live: another layout is an error, so nothing changes and the 14-day alarm says so.
Usage: python3 tools/runner/site_grades.py show | undo"""
import json, math, re, sys, threading, time, urllib.parse, urllib.request
from pathlib import Path
import providers as P

URL = "https://aicodingdaily.com/mcp/leaderboard"
GRADES, USAGE = ("leaderboard", "score"), ("subscription_usage", "usage")      # (tool, the number's field); each answers {"rows": [{model, effort, harness, <field>}]}
CLIENT, PROTOCOL = {"name": "mcp-client", "version": "1.0"}, "2025-06-18"
HARNESS = {"claude": "claude-code", "codex": "codex", "agy": "antigravity"}      # our provider -> the site's name of its harness
WEEK_S, DAY_S, SILENT_S = 7 * 86400 - 3600, 86400, 14 * 86400
MAX_BYTES, TIMEOUT_S, FEWER = 2_000_000, 20, 0.20

class Bad(Exception): """The answer is not usable: nothing changes."""

def on(c): return bool(re.fullmatch(r"\d{4}-\d\d-\d\d", str((c.get("site_grades") or {}).get("author_ok") or "")))

# ---------------------------------------------------------------- the read
class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a): return None      # a redirect (a login, another page) is an error

def fetch(url=URL):
    """-> (grade rows, usage rows) as the server gave them. Fixed requests, nothing of ours in them."""
    import testguard
    if testguard.active() and urllib.parse.urlsplit(url).hostname != "127.0.0.1": testguard._block("the grades site")
    opener, head = urllib.request.build_opener(_Stay), {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": f"{CLIENT['name']}/{CLIENT['version']}"}
    def post(method, params=None, id=None):
        body = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {}), **({"id": id} if id else {})}
        with opener.open(urllib.request.Request(url, json.dumps(body).encode(), head), timeout=TIMEOUT_S) as r:
            text, kind = r.read(MAX_BYTES + 1), r.headers.get("Content-Type") or ""
            if r.headers.get("Mcp-Session-Id"): head["Mcp-Session-Id"] = r.headers["Mcp-Session-Id"]
        if not id: return None
        if len(text) > MAX_BYTES: raise Bad("the answer is too big")
        text = text.decode("utf-8")
        found = [json.loads("\n".join(l[5:].strip() for l in ev.splitlines() if l.startswith("data:")) or "null") for ev in re.split(r"\r?\n\r?\n", text)] if "event-stream" in kind else [json.loads(text)]
        got = next((m for m in found if isinstance(m, dict) and m.get("id") == id), {})
        if not isinstance(got.get("result"), dict) or got["result"].get("isError"): raise Bad(f"no result for {method}")
        return got["result"]
    head["MCP-Protocol-Version"] = str(post("initialize", {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": CLIENT}, 1).get("protocolVersion") or PROTOCOL)
    post("notifications/initialized")
    def rows(tool, id):
        r = post("tools/call", {"name": tool, "arguments": {}}, id)
        d = r.get("structuredContent") or json.loads(next((x.get("text") for x in r.get("content") or [] if x.get("type") == "text"), "") or "null")
        return d.get("rows") if isinstance(d, dict) else None
    return rows(GRADES[0], 2), rows(USAGE[0], 3)

# ---------------------------------------------------------------- matching
def slug(t): return re.sub(r"^(claude|gpt)-", "", re.sub(r"[^a-z0-9]+", "-", str(t).lower()).strip("-"))

def names(c, provider):
    """{the site's model slug: our name} of one provider: the id we start ([model_pins], `ids`), else [site_grades] names."""
    p, extra = c["providers"][provider], (c.get("site_grades") or {}).get("names") or {}
    ids = {**extra, **(p.get("ids") or {}), **({k: v for k, v in (c.get("model_pins") or {}).items() if v} if provider == "claude" else {})}
    return {slug(ids[m]): m for m in p.get("models") or {} if ids.get(m)}

def provider_of(c, row): return next((k for k, p in (c.get("providers") or {}).items() if p.get("enabled") and slug(HARNESS.get(k, k)) == slug(row["harness"])), None)

def key_of(c, row):
    """'model.effort' of a row when it is one of ours: model, effort and harness all match [providers.*]; else None."""
    k = provider_of(c, row); m = names(c, k).get(slug(row["model"])) if k else None
    e = str(row["effort"]).strip().lower()
    return f"{m}.{e}" if m and e in c["providers"][k]["models"][m] else None

# ---------------------------------------------------------------- the checks
def table(c, rows, field, ok):
    if not isinstance(rows, list) or not rows: raise Bad(f"no {field} rows")
    out = {}
    for r in rows:
        if not isinstance(r, dict) or not all(isinstance(r.get(k), str) and r[k].strip() for k in ("model", "effort", "harness")): raise Bad(f"a {field} row without model, effort or harness")
        v = r.get(field)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or not ok(v): raise Bad(f"a {field} that is no valid number")
        k = key_of(c, r)
        if k in out: raise Bad(f"{k} is there twice")
        if k: out[k] = v
    return out

def check(c, st, got, runs):
    """-> {scores, usage, counts, fresh (models of our harnesses we do not have)}; raises Bad when the answer may not be used."""
    grades, usage = got
    scores, use = table(c, grades, GRADES[1], lambda v: 0 <= v <= 100), table(c, usage, USAGE[1], lambda v: v > 0)
    start, frozen = (c.get("grades") or {}).get("start") or {}, (c.get("grades") or {}).get("frozen") or []
    scores = {k: v for k, v in scores.items() if k in start and k.split(".")[0] not in frozen}
    ours = {f"{e['model']}.{e['effort']}" for e in P.entries(c) if e["model"] != "haiku" and e["model"] not in frozen}      # haiku never does a task
    if ours - set(scores): raise Bad("missing: " + ", ".join(sorted(ours - set(scores))))
    counts = [len(grades), len(usage)]
    if any(n < was * (1 - FEWER) for n, was in zip(counts, st.get("counts") or [0, 0])): raise Bad("over 20% fewer rows than the last time")
    used, live = P.site(c, runs), P._load(Path(runs) / "grades.json", {})
    before = P.with_site(c, {}, used.get("scores"), used.get("start"))
    for k, v in scores.items():
        if abs(v - P.grade_of(c, k, before)) > P.MAX_WEEK + 1e-9: raise Bad(f"{k} moved over {P.MAX_WEEK:g} points in a week")
        if abs(v + P.grade_of(c, k, live) - 2 * start[k]) > P.MAX_TOTAL + 1e-9: raise Bad(f"{k} is over {P.MAX_TOTAL:g} points from its start value")
    fresh = sorted({" ".join(re.sub(r"[^\w .-]", " ", r["model"], flags=re.A).split())[:40] for r in grades if (p := provider_of(c, r)) and slug(r["model"]) not in names(c, p)})
    return {"scores": scores, "usage": use, "counts": counts, "fresh": fresh}

def picks(c, live, costs):
    """{(tier, effort, lane, who is ahead of its week pace): the model picked}: what the router would answer, with nothing blocked."""
    on_ = [k for k, p in c["providers"].items() if p.get("enabled")]
    out = {}
    for t in P.TIERS:
        for eff in ("", "high", "xhigh"):
            for lane, skip in (("any", ()), ("Claude", [k for k in on_ if k != "claude"]), ("extra", ["claude"])):
                for ahead in ("", *on_):
                    e = P.pick(c, "worker", [f"tier:{t}", *([f"effort:{eff}"] if eff else [])], {}, {ahead: {"pct": 5}}, 0, live, skip=skip, costs=costs)
                    out[t, eff, lane, ahead] = f"{e['model']} {e['effort']}" if e else "nothing"
    return out

def changed(c, runs, now, site):
    """-> ['strong: sol low -> opus medium', ...]: the picks that `site` would change."""
    own, costs = P._load(Path(runs) / "grades.json", {}), P.measured(c, runs, now)
    a = picks(c, P.live_grades(c, runs), costs); b = picks(c, P.with_site(c, own, site["scores"], site["start"]), {**costs, "guess": site["usage"]})
    return sorted({f"{k[0]}: {a[k]} -> {b[k]}" for k in a if a[k] != b[k]})

# ---------------------------------------------------------------- the weekly step
PROMPT = """You are the independent checker of a change to a model router (#6188). You have no tools; judge only from this text.
Once a week the model grades (0-100) and a relative usage number per model and effort are read from a public leaderboard. The numbers passed the fixed checks (range, at most 5 points a week, at most 15 from the start value).
This read changes which model a tier picks. APPROVE only if the new numbers are plausible next to the old ones and the new picks are sensible for coding work; a pattern that looks like a broken or manipulated source = DENY. If unsure, DENY.
Reply with exactly one line: `VERDICT: APPROVE <short reason>` or `VERDICT: DENY <short reason>`.
Picks that change: {moves}
Start values of the config: {start}
In use now: {old}
New: {new}
"""

def _file(runs): return Path(runs or P.RUNS) / "site_grades.json"
def load(runs=None): return P._load(_file(runs), {})
def save(st, runs=None): P._save(_file(runs), st)

def _ask(prompt):
    import script_gate; return script_gate.claude_approver(prompt)

def use(st, site): st["undo"] = {"site": st.get("site") or {}}; st["site"] = site; st.pop("pending", None)

def settle(c, runs, now, tell, log, ask):
    """The waiting read (`pending`): no pick changes = in use at once; else one Opus check. No answer = it waits a day."""
    import script_gate
    st = load(runs); new = st["pending"]["site"]; moves = changed(c, runs, now, new)
    if not moves: use(st, new); save(st, runs); return
    st["pending"]["tried"] = now; save(st, runs)
    try: verdict, why = script_gate.verdict_of(ask(PROMPT.format(moves="; ".join(moves), start=json.dumps(c["grades"]["start"]), old=json.dumps(st.get("site") or {}), new=json.dumps(new))))
    except Exception as e: log(f"site grades: the Opus check could not run, it waits ({type(e).__name__}) (#6188)"); return
    st = load(runs)
    if (st.get("pending") or {}).get("site") != new: return      # undone or replaced meanwhile
    text = "; ".join(moves)
    if verdict == "APPROVE": use(st, new); line = f"MODEL GRADES: the weekly read changes picks ({text}), Opus check approved. To undo: python3 tools/runner/site_grades.py undo (#6188)"
    else: st.pop("pending"); line = f"MODEL GRADES: the weekly read would change picks ({text}); the Opus check refused, nothing changed (#6188)"
    save(st, runs); tell(line)

def tick(tell, alarm, log, now=None, c=None, runs=None, ask=_ask, fetch=fetch):
    c, runs, now = c or P.cfg(), Path(runs or P.RUNS), time.time() if now is None else now
    if not on(c): return
    st = load(runs); st.setdefault("since", now)
    if now - st.get("tried", 0) >= WEEK_S:
        st["tried"] = now; save(st, runs)
        try:
            got = check(c, st, fetch(), runs)
            fresh = [m for m in got["fresh"] if m not in st.get("seen", [])]
            st.update(at=now, counts=got["counts"], seen=st.get("seen", []) + fresh, alarmed=False,
                      pending={"tried": 0, "site": {"scores": got["scores"], "usage": got["usage"], "start": {k: c["grades"]["start"][k] for k in got["scores"]}, "at": now}})
            save(st, runs)
            if fresh: tell(f"MODEL GRADES: new on the site, not added: {', '.join(fresh[:10])}" + (f" and {len(fresh) - 10} more" if len(fresh) > 10 else "") + " (#6188)")
        except Exception as e: log(f"site grades: not used, the last good values stay: {type(e).__name__} {str(e)[:120]} (#6188)")
    if st.get("pending") and now - st["pending"]["tried"] >= DAY_S: settle(c, runs, now, tell, log, ask)
    st = load(runs)
    if now - st.get("at", st["since"]) >= SILENT_S and not st.get("alarmed"):
        st["alarmed"] = True; save(st, runs)
        alarm("SITE-GRADES", "", "MODEL GRADES: no good weekly read of the grades site for 14 days; the last good values stay in use. The reason is in the watchdog log (site grades) (#6188).")

_BUSY = globals().get("_BUSY") or threading.Lock()      # kept over a module reload: never two at once
def run_if_due(tell, alarm, log):
    """The watchdog's hook: in its own thread (the Opus check may take minutes)."""
    if not on(P.cfg()) or not _BUSY.acquire(blocking=False): return
    def go():
        try: tick(tell, alarm, log)
        except Exception as e: log(f"site grades failed: {e!r} (#6188)")
        finally: _BUSY.release()
    threading.Thread(target=go, daemon=True, name="site-grades").start()

def undo(c=None, runs=None):
    """The read in use -> the one before it (or the config values). -> False when there is nothing to undo."""
    st = load(runs)
    if "undo" not in st: return False
    st["site"] = st.pop("undo")["site"]; st.pop("pending", None); save(st, runs)
    return True

def main(argv):
    if argv == ["undo"]: print("Undone: the values before the last read are in use." if undo() else "Nothing to undo."); return 0
    if argv == ["show"]:
        c, st = P.cfg(), load(); print("on" if on(c) else "off (no author_ok date in config.toml [site_grades])")
        for k, v in sorted(P.live_grades(c).items()): print(f"{k}: {P.grade_of(c, k, {k: v}):g}")
        if st.get("pending"): print("a read waits for its Opus check")
        return 0
    print("usage: site_grades.py show | undo"); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
