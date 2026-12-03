#!/usr/bin/env python3
"""#1855 Recorded owner relay. The inbox writes the owner's EXACT words with a message id to a private record; the inspector verifies id + words with a tool call.
The record lives in the private data folder <OREN_HOME or ~/.oren>/relay/records.jsonl (never GitHub). No secret / kid-name / play-data text is ever recorded.
Usage:
  python3 tools/runner/relay.py record "<exact words>" [--kind reversible]   # prints the message id (the inbox forwards the request WITH this id)
  python3 tools/runner/relay.py verify <id> "<words>" [--kind reversible]    # exit 0 = verified, 1 = refused (reason printed)
A hard-stop kind (money, secrets, merges, deletes, kid data, external sends, ...) is refused even with a valid id: it needs the owner's direct yes."""
import hashlib, json, os, re, sys, time, secrets
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_bridge as B

HARD_STOPS = ("money", "secret", "kid_data", "delete", "force_push", "merge", "owner_ok", "claude_md", "permissions", "external_send", "shell")
ID_RE = re.compile(r"^rl-[0-9a-f]{12}$")

def home(h=None): return Path(h or os.environ.get("OREN_HOME") or Path.home() / ".oren")
def path(h=None): return home(h) / "relay" / "records.jsonl"
def _dig(words): return hashlib.sha256(words.encode("utf-8")).hexdigest()

def record(words, h=None, now=None, names=()):
    """Write the exact words; -> the message id. Refuses empty text and text with a secret / kid name / play data (-> ValueError)."""
    if not isinstance(words, str) or not words.strip(): raise ValueError("empty words")
    why = B.scan(words, names)
    if why: raise ValueError(f"not recorded: text holds {why}")
    mid = "rl-" + hashlib.sha256((secrets.token_hex(8) + words).encode("utf-8")).hexdigest()[:12]
    p = path(h); p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f: f.write(json.dumps({"id": mid, "at": now or time.time(), "sha": _dig(words), "words": words}, ensure_ascii=False) + "\n")
    try: p.chmod(0o600)
    except OSError: pass
    return mid

def lookup(mid, h=None):
    try: lines = path(h).read_text(encoding="utf-8").splitlines()
    except OSError: return None
    for l in lines:
        try: r = json.loads(l)
        except ValueError: continue
        if r.get("id") == mid: return r
    return None

def verify(mid, words, kind="reversible", h=None):
    """-> (ok, reason). Refused: missing/odd id, unknown id, words not EXACTLY the recorded ones (edited), a hard-stop kind (even with a valid id)."""
    if not mid or not isinstance(mid, str) or not ID_RE.match(mid): return False, "missing or malformed message id"
    if kind in HARD_STOPS: return False, f"hard stop ({kind}): needs the owner's direct yes, a relay never counts"
    r = lookup(mid, h)
    if not r: return False, "unknown message id"
    if not isinstance(words, str) or r.get("words") != words or r.get("sha") != _dig(words): return False, "words differ from the record (edited)"
    return True, "verified"

def main(argv):
    a = list(argv); kind = "reversible"
    if "--kind" in a:
        i = a.index("--kind"); kind = a[i + 1] if i + 1 < len(a) else ""; del a[i:i + 2]
    if a[:1] == ["record"] and len(a) == 2:
        import scrub                                                   # the kid names come from the private names file (#876)
        try: print(record(a[1], names=scrub.names())); return 0
        except ValueError as e: print(e); return 1
    if a[:1] == ["verify"] and len(a) == 3:
        ok, why = verify(a[1], a[2], kind); print(("OK " if ok else "REFUSED ") + why); return 0 if ok else 1
    print(__doc__); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
