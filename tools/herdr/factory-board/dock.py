"""Dock / undock the factory board in a PERSONAL herdr-app layout (#1233).
The shipped layouts are read-only and replaced whole on every start, so the block goes into a personal copy
(`layouts/<name>.json`, default `factory`), never into a shipped file. Idempotent: the block exists exactly once.
  python3 dock.py add    <layout.json> [px]    add the board block next to `main` in the `work-body` row
  python3 dock.py remove <layout.json>         take the board block out again
"""
import json, sys

ID = "factory-board"


def _kids(node):
    for k in ("children", "items", "nodes"):
        if isinstance(node.get(k), list):
            return node[k]
    return None


def _walk(node):
    yield node
    for c in _kids(node) or []:
        yield from _walk(c)


def add(layout, px=320):
    if any(n.get("id") == ID for n in _walk(layout)):
        return layout
    host = next((n for n in _walk(layout) if n.get("id") == "work-body" and _kids(n) is not None), None) \
        or next((n for n in _walk(layout) if n.get("type") == "row" and _kids(n) is not None), None)
    if host is None:
        raise SystemExit("no `work-body` row (or any row) in the layout: cannot dock the board")
    _kids(host).append({"id": ID, "type": "block", "size": {"px": px}, "content": {"mod": ID}})
    return layout


def remove(layout):
    for n in _walk(layout):
        k = _kids(n)
        if k is not None:
            k[:] = [c for c in k if c.get("id") != ID]
    return layout


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("add", "remove"):
        raise SystemExit(__doc__)
    path = sys.argv[2]
    with open(path, encoding="utf-8") as f:
        lay = json.load(f)
    lay = add(lay, int(sys.argv[3]) if len(sys.argv) > 3 else 320) if sys.argv[1] == "add" else remove(lay)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(lay, f, indent=2); f.write("\n")
