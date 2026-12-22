#!/usr/bin/env python3
"""#1069 game health (G1): the ONLY module that writes GitHub for game health. It NEVER reads play data (#786, docs/design/1069-game-health.md section 3, 8).

Input: the conclusions list the engine wrote to `HOME/game_health/conclusions.json`: [{check, area_id, kind, since}].
Every field is checked against closed lists (check ids, kinds, an area id that exists in the game's committed universe.json, a `since` of the form 2026-W49); anything
else is dropped and counted by reason (never by value). The text is built ONLY from fixed templates: no numbers, no percentages, no minutes, no words of the kid.
Filing goes through `tools/file.py issue` (duplicate check, labels, repo registry; CLAUDE.md 'Where things go').

  python3 tools/game_health_file.py [--dry-run] [--conclusions PATH] [--universe PATH]     (default: file the conclusions of the private conclusions.json that state.json lists as red, #3077)
Exit 0 always for dropped rows (they are logged), 1 when the filer failed. The caps (3 new issues a day, 3 confusion a week) and the ladder are G11.
"""
import argparse, json, os, re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOME = Path(os.environ.get("OREN_HOME") or Path.home() / ".oren")   # the private folder of tools/playlog.py; only conclusions (ids) are read from it
UNIVERSE = ROOT / "oren2" / "ci" / "universe.json"   # game-tree-optional: a checkout without the game tree has no universe, so every area is unknown and nothing is filed

CHECKS = ("S1", "S2", "S3", "S4", "S5", "E1", "E2", "E3", "E4", "E5", "C1", "C2", "C3", "C4", "K1", "K2", "K3", "K4", "N1", "N2", "N3", "N4")
KIND_TEXT = {   # kind -> (task phrase for the title, one conclusion sentence, labels)
    "slow":   ("make {a} load faster", "{a} loads too slowly on real devices.", ("P2",)),
    "error":  ("fix the script error on {a}", "A script error keeps happening on {a}.", ("bug", "P1")),
    "save":   ("fix saving on {a}", "Saving fails on {a}.", ("bug", "P1")),
    "voice":  ("add the missing voice for {a}", "{a} has sentences without a voice.", ("P2",)),
    "image":  ("fix the broken image on {a}", "An image on {a} fails to load.", ("bug", "P2")),
    "hidden": ("show {a} better or remove it", "Nobody opens {a}: show it better or remove it (prefer removing, Simplicity first).", ("needs-triage", "P2")),
    "leave":  ("make {a} easier to leave", "Children get stuck on {a} and cannot leave it easily.", ("needs-triage", "P2")),
    "quit":   ("make {a} easier or shorter", "Children often give up on {a}.", ("needs-triage", "P2")),
    "idle":   ("make {a} clearer, children wait long", "Children often wait a long time on {a} without answering.", ("needs-triage", "P2")),
    "wrong":  ("make {a} clearer, wrong taps", "Children often tap wrongly on {a}.", ("needs-triage", "P2")),
    "bounce": ("find out why children leave {a} and come straight back", "Children leave {a} and come straight back, more than once.", ("needs-triage", "P2")),
    "hard":   ("make {a} easier", "{a} looks too hard.", ("needs-triage", "P2")),
    "easy":   ("make {a} a little harder", "{a} looks too easy.", ("needs-triage", "P2")),
    "broken": ("fix {a}, it fails to open", "{a} fails to open or breaks in the automatic walk.", ("bug", "P1")),
}
KINDS = tuple(KIND_TEXT)
KEYS = ("check", "area_id", "kind", "since")
SINCE = re.compile(r"\d{4}-W\d{2}")
AREA = re.compile(r"[A-Za-z0-9_.:\-]{1,60}")   # an id, never a sentence
DEVICES = {"phone": "phones", "tablet": "tablets"}   # S4 / E2 name a device class, not a screen: allowed as the area of the kinds slow and save only
TRIALS = ROOT / "oren2" / "trials.json"   # #1082 the committed trial registry (ids only; game-tree-optional like the universe)
PROJECT = "game"   # the projects.toml name of the game project: its issues go there

def load_universe(path=None):
    """The game's committed universe.json (ids of screens, worlds, items, missions) or {} when the game tree is not there."""
    try: return json.loads(Path(path or UNIVERSE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def areas(uni, kind=None):
    """{id: display name} of everything the universe lists (strings, or objects with an id and an optional name); a device class too for slow / save."""
    out = dict(DEVICES) if kind in ("slow", "save") else {}
    if kind == "slow": out["site"] = "the site"   # S3: the site's own speed (#1069 G7), the slow kind only
    for key in ("screens", "worlds", "items", "missions"):
        for x in (uni or {}).get(key) or []:
            if isinstance(x, str): out[x] = x
            elif isinstance(x, dict) and isinstance(x.get("id"), str): out[x["id"]] = str(x.get("name") or x["id"])
    return out

def validate(c, uni):
    """-> (ok, reason). The reason names the rule, never the value."""
    if not isinstance(c, dict): return False, "not an object"
    if set(c) != set(KEYS): return False, "keys differ from the contract"
    if any(not isinstance(c[k], str) for k in KEYS): return False, "a field is not a string"
    if c["check"] not in CHECKS: return False, "unknown check"
    if c["kind"] not in KINDS: return False, "kind outside the closed set"
    if not SINCE.fullmatch(c["since"]): return False, "since is not an ISO week"
    if not AREA.fullmatch(c["area_id"]) or re.fullmatch(r"[\d.:\-]+", c["area_id"]): return False, "area is free text or a number"
    if c["area_id"] not in areas(uni, c["kind"]): return False, "area not in the universe"
    return True, ""

def build(c, uni):
    """One valid conclusion -> {title, body, labels}. Closed templates only."""
    a = c["area_id"]; name = areas(uni, c["kind"]).get(a, a)
    task, sentence, labels = KIND_TEXT[c["kind"]]
    label = name if name == a else f"{name} ({a})"
    title = f"Game health: {c['check']} {a}: " + task.format(a=a)
    body = (f"{sentence.format(a=label)}\n\n"
            f"Check: {c['check']}\n\n"
            f"## Acceptance\n- The automatic game-health check {c['check']} for {a} is green after the change.\n"
            f"- Nothing outside {a} changes.\n\n"
            f"Source: game health {c['check']}\n")
    return {"title": title, "body": body, "labels": list(labels)}

def dry_run(conclusions, uni):
    """-> {issues: [{title, body, labels}], dropped: [reason, ...]}. Sends nothing."""
    issues, dropped, seen = [], [], set()
    for c in conclusions if isinstance(conclusions, list) else []:
        ok, why = validate(c, uni)
        if not ok: dropped.append(why); continue
        it = build(c, uni)
        if it["title"] in seen: continue   # the same (check, area, kind) twice in one run is one issue
        seen.add(it["title"]); issues.append(it)
    if not isinstance(conclusions, list): dropped.append("conclusions is not a list")
    return {"issues": issues, "dropped": dropped}

def only_red(conclusions, reds):
    """#3077: only a (check, area) the engine's own state lists as red is filed. reds = the `reds` list of state.json (None = state missing or unreadable -> nothing).
    -> (kept, dropped reasons). A yellow flag stays on the weekly page."""
    if not isinstance(conclusions, list): return conclusions, []
    if not isinstance(reds, list): return [], ["no readable engine state: nothing is filed"] if conclusions else []
    red = {(r.get("id"), r.get("area")) for r in reds if isinstance(r, dict)}
    kept, dropped = [], []
    for c in conclusions:
        if isinstance(c, dict) and (c.get("check"), c.get("area_id")) in red: kept.append(c)
        else: dropped.append("not red in the engine state")
    return kept, dropped

def file_all(conclusions, uni, dry=True, run=None):
    """Files every valid conclusion through tools/file.py (its duplicate check applies). dry = print nothing, call nothing."""
    out = dry_run(conclusions, uni); out["filed"] = []
    if dry: return out
    run = run or (lambda cmd, **kw: subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=(0x08000000 if os.name == "nt" else 0), **kw))
    for it in out["issues"]:
        cmd = [sys.executable, str(HERE / "file.py"), "issue", "--project", PROJECT, "--title", it["title"], "--body", it["body"], "--creator", "health", "--wait"]
        for l in it["labels"]: cmd += ["--label", l]
        r = run(cmd)
        out["filed"].append({"title": it["title"], "rc": r.returncode, "out": (r.stdout or "").strip()[-200:], "err": (r.stderr or "").strip()[-300:]})
    return out

# ---------- #1082 on/off trials: the conclusion of a finished trial is ONE word from a closed list for one registered trial id ----------
TRIAL_TEXT = {   # verdict -> (task phrase, conclusion sentence, acceptance point, labels)
    "keep":    ("keep the change and remove its switch", "The trial showed the change is better, or at least not worse, for the children.",
                "The change is always on and the trial switch {id} is removed from the game and the registry.", ("P2",)),
    "remove":  ("remove the change and its switch", "The trial showed the change is worse for the children.",
                "The change is removed from the game together with the trial switch {id} and the registry row.", ("P2",)),
    "unclear": ("decide: keep or remove the change", "The trial gave no clear difference between the two arms (or too few sessions). Prefer removing (Simplicity first).",
                "One of the two is done: the change stays on and the switch {id} is removed, or the change and the switch are both removed.", ("needs-triage", "P2")),
}
TRIAL_KEYS = ("trial", "verdict")

def trial_ids(reg):
    return {t.get("id"): t for t in (reg or {}).get("trials", []) if isinstance(t, dict) and isinstance(t.get("id"), str)}

def build_trial(c, t):
    task, sentence, acc, labels = TRIAL_TEXT[c["verdict"]]
    title = f"Game trial {c['trial']}: {task}"
    body = (f"The on/off trial {c['trial']} (from #{t['issue']}) is over. {sentence}\n\n"
            f"## Acceptance\n- {acc.format(id=c['trial'])}\n- Nothing else in the game changes.\n\n"
            f"Source: game health trials\n")
    return {"title": title, "body": body, "labels": list(labels)}

def dry_run_trials(conclusions, reg):
    """-> {issues: [{title, body, labels}], dropped: [reason, ...]}. Closed keys, a registered trial id and a verdict from the closed list; the numbers never get here."""
    issues, dropped, known, seen = [], [], trial_ids(reg), set()
    for c in conclusions if isinstance(conclusions, list) else []:
        if not isinstance(c, dict) or set(c) != set(TRIAL_KEYS): dropped.append("keys differ from the contract"); continue
        if c["verdict"] not in TRIAL_TEXT: dropped.append("verdict outside the closed set"); continue
        if c["trial"] not in known: dropped.append("trial not in the registry"); continue
        it = build_trial(c, known[c["trial"]])
        if it["title"] not in seen: seen.add(it["title"]); issues.append(it)
    if not isinstance(conclusions, list): dropped.append("conclusions is not a list")
    return {"issues": issues, "dropped": dropped}

def file_trials(conclusions, reg, dry=True, run=None):
    out = dry_run_trials(conclusions, reg); out["filed"] = []
    if dry: return out
    run = run or (lambda cmd, **kw: subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=(0x08000000 if os.name == "nt" else 0), **kw))
    for it in out["issues"]:
        cmd = [sys.executable, str(HERE / "file.py"), "issue", "--project", PROJECT, "--title", it["title"], "--body", it["body"], "--creator", "health", "--wait"]
        for l in it["labels"]: cmd += ["--label", l]
        r = run(cmd)
        out["filed"].append({"title": it["title"], "rc": r.returncode, "out": (r.stdout or "").strip()[-200:]})
    return out

# ---------- #3305: the game retro and the weekly verifier end with closed-form ACTION lines; Python files them (no model text reaches GitHub) ----------
ACTION = re.compile(r"^ACTION: ([A-Z]\d) \| ([A-Za-z0-9_.:\-]{1,60}) \| ([a-z]+)[ \t]*$", re.M)
CAP_DAY = 3   # shared with the red filer (game_health_act.CAP_DAY): `issues_new` of act.json is the one counter

def parse_actions(text, since):
    """-> conclusions [{check, area_id, kind, since}] of the lines `ACTION: <check> | <area id> | <kind>`. Any other line (free text, numbers, kid words) is ignored here
    and the values are checked again by validate() against the closed lists."""
    return [{"check": m[1], "area_id": m[2], "kind": m[3], "since": since} for m in ACTION.finditer(text or "")]

def save_report(name, text, home=None):
    """The full report, private and outside the repo: HOME/reports/<name>.md (the inspector reads it there). -> the path."""
    d = Path(home or HOME) / "reports"; d.mkdir(parents=True, exist_ok=True)
    p = d / f"{name}.md"; p.write_text(text or "", encoding="utf-8")
    return p

def file_report(text, name, since, now, home=None, uni=None, dry=False, run=None):
    """Save the report privately, then file its valid ACTION lines through file_all (tools/file.py dedupes), at most CAP_DAY new issues a day shared with the red
    filer (act.json `issues_new`). -> {filed, waiting, dropped} (counts only, never a value)."""
    home = Path(home or HOME)
    if not dry: save_report(name, text, home)
    cs = parse_actions(text, since)
    uni = load_universe() if uni is None else uni
    ap = home / "game_health" / "act.json"
    try: st = json.loads(ap.read_text(encoding="utf-8")); st = st if isinstance(st, dict) else {}
    except (OSError, ValueError): st = {}
    st["issues_new"] = [t for t in st.get("issues_new") or [] if now - t < 86400]
    out = {"filed": 0, "waiting": 0, "dropped": 0}
    for c in cs:
        ok, _ = validate(c, uni)
        if not ok: out["dropped"] += 1; continue
        if len(st["issues_new"]) >= CAP_DAY: out["waiting"] += 1; continue
        r = file_all([c], uni, dry=dry, run=run)
        if dry: out["filed"] += 1; continue
        f = (r["filed"] or [{"rc": 1}])[0]
        if f["rc"] == 0: st["issues_new"].append(int(now)); out["filed"] += 1
        elif f["rc"] == 2: pass   # a duplicate: file.py commented or refused; it never uses the cap
        else: out["dropped"] += 1
    if not dry:
        try: ap.parent.mkdir(parents=True, exist_ok=True); ap.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        except OSError: pass
    return out

def main(argv=None):
    a = argparse.ArgumentParser(prog="game_health_file.py")
    a.add_argument("--dry-run", action="store_true"); a.add_argument("--conclusions"); a.add_argument("--universe")
    a.add_argument("--state"); a.add_argument("--trial-conclusions"); a.add_argument("--trials")
    args = a.parse_args(argv)
    p = Path(args.conclusions) if args.conclusions else HOME / "game_health" / "conclusions.json"
    try: conc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): conc = []
    sp = Path(args.state) if args.state else HOME / "game_health" / "state.json"
    try: reds = json.loads(sp.read_text(encoding="utf-8")).get("reds")
    except (OSError, ValueError, AttributeError): reds = None
    conc, not_red = only_red(conc, reds)
    out = file_all(conc, load_universe(args.universe), dry=args.dry_run)
    out["dropped"] = not_red + out["dropped"]
    tp = Path(args.trial_conclusions) if args.trial_conclusions else HOME / "game_health" / "trial_conclusions.json"
    try: tconc = json.loads(tp.read_text(encoding="utf-8"))
    except (OSError, ValueError): tconc = []
    try: reg = json.loads(Path(args.trials or TRIALS).read_text(encoding="utf-8"))
    except (OSError, ValueError): reg = {}
    tout = file_trials(tconc, reg, dry=args.dry_run)
    for it in out["issues"] + tout["issues"]: print(("WOULD FILE: " if args.dry_run else "") + it["title"])
    dropped = out["dropped"] + tout["dropped"]
    if dropped: print(f"dropped {len(dropped)}: " + "; ".join(sorted(set(dropped))))
    return 1 if any(f["rc"] for f in out["filed"] + tout["filed"]) else 0

if __name__ == "__main__":
    sys.exit(main())
