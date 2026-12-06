"""#2397 the typed parent-action catalog (parent_actions.json) as the game's builds read it: ONE place that turns it into
the MCP tools/list (make_worker.py) and the panel's log labels (build_talents.py). tools/parent_actions.py is the validator over the same file."""
import json
from pathlib import Path

DATA = json.loads((Path(__file__).resolve().parent / "parent_actions.json").read_text(encoding="utf-8"))
_TYPES = {"str": "string", "id": "string", "int": "integer", "enum": "string"}


def mcp_tools():
    out = []
    for k, e in DATA["actions"].items():
        if not e.get("mcp"):
            continue
        props, req = {}, []
        for n, sp in e["params"].items():
            props[n] = {"type": _TYPES[sp["type"]]}
            if sp["type"] == "enum":
                props[n]["enum"] = sp["values"]
            if sp.get("desc"):
                props[n]["description"] = sp["desc"]
            if not sp.get("optional"):
                req.append(n)
        sch = {"type": "object", "properties": props}
        if req:
            sch["required"] = req
        out.append({"name": k, "description": e["mcp"]["desc"], "inputSchema": sch})
    return out


def panel_labels():
    return {k: e["label"] for k, e in DATA["actions"].items() if e.get("label")}
