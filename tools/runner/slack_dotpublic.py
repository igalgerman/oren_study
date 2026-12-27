"""#2035 make the two dot channels PUBLIC through the bridge's own topic command (run by the inspector, never an owner script).
For each dot channel: a non-public channel with that name is renamed (so the name is free) and then archived (Slack cannot rename an archived channel, so the rename comes first),
a PUBLIC channel with the final name is created, the owner and the dot are invited, and the new id is written to the private id file (dot_channel / dot_from_channel)
after a backup of those two id files (path printed; tokens and ids are never printed). --check = dry run: only reads the channel list.
Only names that start with factory- AND are the dot names of slack_allow.json are accepted."""
import json, re, shutil, time
from pathlib import Path

FILES = ("dot_channel", "dot_from_channel")
PREFIX = "factory-"
USER = r"[UW][A-Z0-9]{6,}"
ALLOW = Path(__file__).resolve().parent / "slack_allow.json"

def allowed_names():
    d = json.loads(ALLOW.read_text(encoding="utf-8"))["dot"]; return d["to_channel"], d["from_channel"]

def _rd(d, n):
    try: return (d / n).read_text(encoding="utf-8").strip()
    except OSError: return ""

def run(api, home, names, owner, dot, apply=False):
    """api(method, **kw) -> dict. -> (rc, lines): 0 done / nothing to do, 1 nothing changed (unexpected input), 2 refused name, 3 stopped half-way."""
    out = []; home = Path(home)
    ok = set(allowed_names())
    if len(names) != 2 or any(not n.startswith(PREFIX) or n not in ok for n in names):
        return 2, ["refused: a channel name is outside the allow list (factory- dot channels only). Nothing changed."]
    if not (re.fullmatch(USER, owner or "") and re.fullmatch(USER, dot or "")) or owner == dot:
        return 1, ["owner_id or dot_id is missing or unexpected. Nothing changed."]
    chans, cur = [], ""
    while True:    # follow the cursor, one page may not hold every channel
        r = api("conversations.list", types="public_channel,private_channel", exclude_archived="true", limit=1000, **({"cursor": cur} if cur else {}))
        chans += r.get("channels", []); cur = (r.get("response_metadata") or {}).get("next_cursor") or ""
        if not cur: break
    by = {}
    for c in chans: by.setdefault(c["name"], c)
    todo = []
    for n, f in zip(names, FILES):
        c = by.get(n); done = bool(c) and not c.get("is_private") and _rd(home, f) == c["id"]
        out.append(f"  {n}: {'public, id file ok' if done else ('exists, not public' if c else 'missing')}")
        if not done: todo.append((n, f, c))
    if not todo: return 0, out + ["Already done. Nothing changed."]
    if not apply: return 0, out + [f"CHECK: would back up the id files in {home}, rename+archive the old channel(s), create PUBLIC channel(s), invite the owner and the dot, write the id file(s). Nothing changed."]
    bak = None
    keep = [f for f in FILES if (home / f).is_file()]      # #5925 only what this run rewrites: the private folder also holds keys and private data
    if keep:
        bak = home.with_name(f"{home.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}"); bak.mkdir(mode=0o700)
        for f in keep: shutil.copy2(home / f, bak / f)
        out.append(f"Backup: {bak}")
    stamp = time.strftime("%m%d%H%M"); saved = []
    for n, f, c in todo:
        try:
            if c and c.get("is_private"):
                api("conversations.rename", channel=c["id"], name=f"{n}-old-{stamp}"[:80]); api("conversations.archive", channel=c["id"])
            elif c: raise RuntimeError("a public channel with that name already has another id; not touching it")
            cid = api("conversations.create", name=n, is_private="false")["channel"]["id"]
            try: api("conversations.invite", channel=cid, users=f"{owner},{dot}")
            except Exception as e:
                if "already_in_channel" not in str(e): raise
            home.mkdir(parents=True, exist_ok=True); (home / f).write_text(cid + "\n", encoding="utf-8")
            try: (home / f).chmod(0o600)
            except OSError: pass
            saved.append(f); out.append(f"  {n}: public, ready")
        except Exception as e:
            out.append(f"Stopped half-way at {n}: {type(e).__name__}: {str(e)[:120]}. Undo: " + (f"copy the files in {bak} back to {home}" if bak else "delete " + (", ".join(saved) or "nothing was saved")) + "; archive any channel it made in Slack.")
            return 3, out
    out.append("Done. Undo: " + (f"copy the files in {bak} back to {home}" if bak else "delete " + ", ".join(saved)) + " and archive the new channels in Slack. Then restart the bridge by pid."); return 0, out
