"""#1827 (6 + the orchestrator's addition 'b' of 3 Dec): is merge-in-Actions (#1696, .github/workflows/merge.yml) really on, and does it merge the green,
reviewed PRs? Reviewed green PRs waited 2-3 h four days running and nothing looked: with merge_where = "actions" the merge-gap pass (mergegap.py) does
nothing by design, so this is the only backstop. Plain script, no model; the watchdog calls tick() every 30 min (the gate is the state file).
What it reads (REST-free gh calls through the injected gh): the switch = `merge_where` of tools/runner/config.toml (there is no repo variable; the workflow
reads that file), the last runs of merge.yml, the last merged PRs (the last auto-merge), and the open PRs (mergegap.stalled, the same rule functions).
Problems (rule MERGE-ACTIONS, one alarm per problem per 24 h, to the orchestrator): `off` (merge_where is not "actions"), `not-running` (no run of the merge
workflow for 2 h; its schedule is every 15 min), `failing` (the last 3 runs all red), `stalled` (a green, reviewed, clean PR, not held by Tier R / blocked / the
tester, waited 90+ min while the switch is on). Once a day ONE log line says how it stands. An unreadable gh changes nothing."""
import json, time
from pathlib import Path

import mergegap, pr_list

WORKFLOW = "merge.yml"
RUN_SILENT_MIN, STALL_MIN, FAIL_RUNS, REPEAT_H = 120, 90, 3, 24

def _ts(iso):
    from datetime import datetime
    try: return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError): return 0.0

def _age_h(min_): return f"{max(0, int(min_ // 60))} h" if min_ >= 60 else f"{int(min_)} min"

def problems(where, runs, prs, issue_labels, now, stall_min=STALL_MIN):
    """Pure -> [(key, text)]. runs = `gh run list` rows (createdAt, conclusion, status), newest first; prs = `gh pr list --json` rows with mergegap.FIELDS."""
    if where != "actions":
        return [("off", "merge-in-Actions (#1696) is OFF: merge_where is not \"actions\" in tools/runner/config.toml, so the merge workflow merges nothing and "
                        "reviewed green PRs rely on the PC runner (needs the repo secrets MERGE_APP_ID / MERGE_APP_KEY first).")]
    out = []
    done = [r for r in runs or [] if r.get("status") == "completed"]
    newest = max([_ts(r.get("createdAt")) for r in runs or []] or [0.0])
    if not newest or now - newest > RUN_SILENT_MIN * 60:
        out.append(("not-running", f"merge-in-Actions is on but the merge workflow has not run for {RUN_SILENT_MIN}+ min (its schedule is every 15 min): "
                                   "disabled workflow, paused schedule or no Actions minutes. Look at the Actions tab, workflow `merge`."))
    elif len(done) >= FAIL_RUNS and all(r.get("conclusion") in ("failure", "timed_out", "startup_failure") for r in done[:FAIL_RUNS]):
        out.append(("failing", f"the last {FAIL_RUNS} runs of the merge workflow all failed (merge.py exit 3 or the App token / secrets): nothing merges in Actions."))
    rows = [r for r in mergegap.stalled(prs or [], now, issue_labels, stall_min) if not r["held"]]
    if rows:
        out.append(("stalled", f"merge-in-Actions is on but {len(rows)} reviewed green PR(s) waited {stall_min}+ min and are not merged: "
                               + ", ".join(f"#{r['pr']} ({_age_h((now - r['since']) / 60)})" for r in rows) + ". Open the latest `merge` run for the REFUSED line."))
    return out

def line(where, runs, merged, now):
    """The one daily line."""
    last = max([_ts(m.get("mergedAt")) for m in merged or []] or [0.0])
    seen = f"last merge {_age_h((now - last) / 60)} ago" if last else "no merge seen"
    r = max([_ts(x.get("createdAt")) for x in runs or []] or [0.0])
    return (f"merge-in-Actions (#1696): {'on' if where == 'actions' else 'OFF (merge_where = pc)'}; {seen}; "
            + (f"merge workflow last ran {_age_h((now - r) / 60)} ago" if r else "no run of the merge workflow seen"))

def _load(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def tick(gh, alarm, path, now=None, where="pc", log=print, gap_min=30):
    """One pass (at most every gap_min). -> the problems found, or None when gated / unreadable."""
    now = time.time() if now is None else now
    st = _load(path)
    if now - float(st.get("checked") or 0) < gap_min * 60: return None
    def read(*a):
        rc, out = gh(*a)
        try: return json.loads(out) if rc == 0 else None
        except ValueError: return None
    runs = read("run", "list", "--workflow", WORKFLOW, "--limit", "10", "--json", "createdAt,conclusion,status,event")
    prs = pr_list.read(gh, mergegap.FIELDS)                                      # #3274: retried on the small form when refused; unreadable = None
    merged = read("pr", "list", "--state", "merged", "--limit", "10", "--json", "number,mergedAt,mergedBy")
    il = read("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,labels")
    if runs is None or prs is None or merged is None: return None             # unreadable: nothing changes (checked is not set: retried next tick)
    labels = {i["number"]: {l["name"] for l in i.get("labels") or []} for i in il or []}
    found = problems(where, runs, prs, labels, now)
    told = st.setdefault("told", {})
    for key, text in found:
        if now - float(told.get(key) or 0) >= REPEAT_H * 3600:
            alarm("MERGE-ACTIONS", key, "WATCHDOG (#1827): " + text, every=REPEAT_H * 60); told[key] = now
    for k in [k for k in told if k not in {f[0] for f in found}]: told.pop(k)   # fixed: a later return of the problem is alarmed at once
    if now - float(st.get("line_at") or 0) >= REPEAT_H * 3600: log(line(where, runs, merged, now)); st["line_at"] = now
    st["checked"] = now
    try: Path(path).parent.mkdir(parents=True, exist_ok=True); Path(path).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return found
