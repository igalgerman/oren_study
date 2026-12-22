"""#5110: pin or unpin the Claude model version of every start with one config line.
config.toml [model_pins]: alias -> full model id ("" = the alias, the CLI picks the newest version). config.local.toml wins (#1837). Read at every start.
The short names (sonnet, opus) stay everywhere else (labels, floors, weights, merge gate); only what goes to `claude` changes.
  python3 tools/runner/model_pins.py <alias>    print what --model should get for this alias
Cloud: a start passes the full id in --model. The env variables do NOT reach the cloud machine, so a sub-agent a cloud session starts by
alias is not pinned; a message to a running session keeps its model."""
import json, re, sys
import localcfg

ALIASES = ("sonnet", "opus", "haiku")

def load():
    return localcfg.load()

def pins(cfg=None):
    """-> {alias: full id} of the pinned aliases. A value that is no model id of that family is ignored with a warning (never a broken start)."""
    try: table = (load() if cfg is None else cfg).get("model_pins") or {}
    except (OSError, ValueError): return {}
    out = {}
    for a in ALIASES:
        v = str(table.get(a) or "").strip()
        if not v: continue
        if re.fullmatch(rf"claude-{a}-[a-z0-9-]+(\[1m\])?", v): out[a] = v
        else: print(f"model_pins: {a} = {v!r} is no {a} model id, ignored", file=sys.stderr)
    return out

def model_id(model, cfg=None):
    """What `--model` gets: the pinned id of an alias, else the value as it is."""
    return pins(cfg).get(model, model)

def short(model):
    """The short name of a full sonnet / opus / haiku id (a command line read back from a running start); anything else as it is."""
    m = re.match(r"claude-(sonnet|opus|haiku)-", str(model or ""))
    return m[1] if m else model

def stamp(fields, cfg=None):
    """A stats line's extra fields -> {"model_id": full id} when its run's model is pinned, else {}. `model` keeps the short name; the
    id a session reports in its TOKENS line wins over this (runner.stat puts it on top)."""
    ran = fields.get("review_model") or fields.get("tester_model") or fields.get("model")
    full = model_id(ran, cfg) if ran else ran
    return {"model_id": full} if full != ran else {}

def env(cfg=None):
    """The variables that pin an alias inside a local session too (its sub-agents and skills that name sonnet / opus)."""
    return {f"ANTHROPIC_DEFAULT_{a.upper()}_MODEL": v for a, v in pins(cfg).items()}

def pin(argv, cfg=None):
    """A local start's argv -> the same with the pins: the full id after --model, the env in --settings. No pins = unchanged."""
    cfg = load() if cfg is None else cfg
    found = env(cfg)
    if not found or "--model" not in argv: return argv
    out = list(argv)
    at = out.index("--model")
    out[at + 1] = model_id(out[at + 1], cfg)
    if "--settings" in out:
        i = out.index("--settings") + 1
        st = json.loads(out[i])
        out[i] = json.dumps({**st, "env": {**(st.get("env") or {}), **found}})
    else:
        out[at:at] = ["--settings", json.dumps({"env": found})]
    return out

if __name__ == "__main__":
    print(model_id(sys.argv[1]) if len(sys.argv) == 2 else json.dumps(pins()))
