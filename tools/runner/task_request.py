#!/usr/bin/env python3
"""#2755 A task keeps the exact request (source, model, effort, urgency, scope). When verification or availability blocks any of them,
the blocker is reported and NOTHING is substituted until someone allowed to consent does. Requested vs actual is logged and shown in the result.
 - Opus is owner-only (#1264, #1482, unchanged): a non-owner source asking for Opus is blocked; a substitute to Opus needs the owner's consent.
 - consent: the owner, or (for a non-Opus substitute) the task's own source. Never the inspector/executor on their own say-so.
 - resolve() is pure; log() writes one line to <private folder>/audit/task_requests.jsonl (no text, no play data)."""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tiers as TI

def make(source, model, effort, urgency, scope):
    return {"source": str(source), "model": str(model).lower(), "effort": str(effort).lower(), "urgency": str(urgency).lower(), "scope": str(scope)}

def _may_consent(req, who, model):
    return who == "owner" or (who == req["source"] and "opus" not in str(model).lower())

def resolve(req, models, urgencies, substitute=None, consent=None):
    """-> {'requested', 'actual' (dict or None = nothing starts), 'blocked' [reasons], 'consent'}"""
    blocked = []
    if "opus" in req["model"] and req["source"] != "owner": blocked.append("model: Opus is for a request from the owner only; this one is not verified as his")
    elif req["model"] not in models: blocked.append(f"model: {req['model']} is not available")
    if req["urgency"] not in urgencies: blocked.append(f"urgency: {req['urgency']} is not available")
    out = {"requested": req, "actual": None, "blocked": blocked, "consent": ""}
    if not blocked:
        out["actual"] = {k: req[k] for k in ("model", "effort", "urgency")}; return out
    sub = substitute or {}; who = (consent or {}).get("by", "")
    if sub and who and _may_consent(req, who, sub.get("model", req["model"])):
        act = {k: sub.get(k, req[k]) for k in ("model", "effort", "urgency")}
        if act["model"] in models and act["urgency"] in urgencies: out["actual"], out["consent"] = act, who
    return out

def log(req, res, home=None, now=None):
    p = TI.home(home) / "audit" / "task_requests.jsonl"; p.parent.mkdir(parents=True, exist_ok=True)
    row = {"at": time.time() if now is None else now, "requested": req, "actual": res["actual"], "blocked": res["blocked"], "consent": res["consent"]}
    with p.open("a", encoding="utf-8") as f: f.write(json.dumps(row, ensure_ascii=False) + "\n")

def _fmt(d): return f"model={d['model']} effort={d['effort']} urgency={d['urgency']}"

def result_line(req, res):
    """The line shown in the result: requested vs actual (+ blockers, + who consented)."""
    a = res["actual"]
    s = f"REQUESTED {_fmt(req)} | ACTUAL " + (_fmt(a) if a else "none")
    if res["consent"]: s += f" consent={res['consent']}"
    if res["blocked"]: s += " | BLOCKED " + "; ".join(res["blocked"])
    return s
