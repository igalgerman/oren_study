#!/usr/bin/env python3
"""#1855 Recorded owner relay. The inbox writes the owner's EXACT words with a message id to a private record; the inspector verifies id + words with a tool call.
The record lives in the private data folder <OREN_HOME or ~/.oren/>/relay/records.jsonl (never GitHub). No secret / kid-name / play-data text is ever recorded.
Usage:
  python3 tools/runner/relay.py record "<exact words>" [--kind reversible]   # prints the message id (the inbox forwards the request WITH this id)
  python3 tools/runner/relay.py verify <id> "<words>" [--kind reversible]    # exit 0 = verified, 1 = refused (reason printed)
  python3 tools/runner/relay.py slack-verify "<words>" <channel> <ts>      # #2266 exit 0 = the owner's own recent Slack message holds the words
A hard-stop kind (money, secrets, merges, deletes, kid data, external sends, ...) is refused even with a valid id: it needs the owner's direct yes."""
import hashlib, json, os, re, sys, time, secrets
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_bridge as B

HARD_STOPS = ("money", "secret", "kid_data", "delete", "force_push", "merge", "owner_ok", "claude_md", "permissions", "external_send", "shell")
ID_RE = re.compile(r"^rl-[0-9a-f]{12}$")

def home(h=None):
    """The private folder. #4502: under OREN_TEST=1 with no OREN_HOME the real ~/.oren/ is refused (a test must never touch it)."""
    if h: return Path(h)
    if os.environ.get("OREN_HOME"): return Path(os.environ["OREN_HOME"])
    if os.environ.get("OREN_TEST") == "1": raise RuntimeError("OREN_TEST=1 but OREN_HOME is not set: refusing the real private folder (#4502); set OREN_HOME to a temp folder")
    return Path.home() / Path("~/.oren/").name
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

RECORD_AGE = 24 * 3600      # #5925 an older relay record no longer verifies

def verify(mid, words, kind="reversible", h=None, now=None):
    """-> (ok, reason). Refused: missing/odd id, unknown id, words not EXACTLY the recorded ones (edited), a hard-stop kind (even with a valid id)."""
    if not mid or not isinstance(mid, str) or not ID_RE.match(mid): return False, "missing or malformed message id"
    if kind in HARD_STOPS: return False, f"hard stop ({kind}): needs the owner's direct yes, a relay never counts"
    r = lookup(mid, h)
    if not r: return False, "unknown message id"
    if not isinstance(words, str) or r.get("words") != words or r.get("sha") != _dig(words): return False, "words differ from the record (edited)"
    if (time.time() if now is None else now) - float(r.get("at") or 0) > RECORD_AGE: return False, "the record is too old: the owner says it again"
    return True, "verified"

MAX_AGE = 3600          # #2266 an owner message older than this (seconds) is not a valid source
def _norm(t): return re.sub(r"\s+", " ", t or "").strip().lower()

MIN_WORDS = 3          # #5925 fewer words than this count only when they are the whole message

def _holds(words, text):
    """#5925 the message is the request, or holds it as whole words (MIN_WORDS or more) that no negation precedes."""
    q, t = _norm(words), _norm(text)
    if q == t: return True
    if len(q.split()) < MIN_WORDS: return False
    return any(not re.search(r"(?:\b(?:not|never|no|don'?t|do ?n'?t|stop|without)|(?<!\w)(?:לא|אל|בלי))\W*$", t[:m.start()]) for m in re.finditer(r"(?<!\w)" + re.escape(q) + r"(?!\w)", t))

def _asked(words, h=None, mark=False):
    """#2266 has Roy already been asked 'did the owner ask?' for this request? mark=True records the ask. Private folder, hash only."""
    p = home(h) / "relay" / "askback.json"; k = _dig(_norm(words))
    try: d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    seen = k in d
    if mark and not seen:
        d[k] = time.time(); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d), encoding="utf-8")
    return seen

def decide_slack(words, kind, source, owner_id, fetch, now=None, h=None, max_age=MAX_AGE):
    """#2266 Roy relays a request; was it really the owner's? -> {'ok','action','reason'}, action = accept | ask_roy | owner.
    source = {'channel','ts'} of the owner's own Slack message (None = a bare 'the owner asked' claim). fetch(channel, ts) -> the Slack messages at ts (SlackMsgApi.read).
    accept only if: not a KEEP/hard-stop kind, the message exists at that ts, its author id is the owner id (not a bot), the ts is recent and not in the future, and its text holds the request.
    A bare claim (or a source that fails the check) is asked back to Roy once ('did the owner ask? quote his message'), then it goes to the owner. KEEP kinds always go to the owner."""
    now = time.time() if now is None else now
    out = lambda ok, act, why: {"ok": ok, "action": act, "reason": why}
    if kind in HARD_STOPS: return out(False, "owner", f"KEEP item ({kind}): needs the owner in his own channel, a relay never counts")
    why = "bare claim: no source message named"
    if isinstance(source, dict) and source.get("channel") and source.get("ts") and owner_id and isinstance(words, str) and words.strip():
        try:
            ts = float(source["ts"]); msgs = fetch(source["channel"], source["ts"]) or []
        except (ValueError, TypeError, OSError, RuntimeError) as e: ts, msgs, why = None, [], f"source not readable ({type(e).__name__})"
        else: why = "no such message"
        m = next((x for x in msgs if isinstance(x, dict) and x.get("ts") == source["ts"]), None)
        if ts is not None and m:
            if m.get("bot_id") or m.get("subtype") == "bot_message" or m.get("user") != owner_id: why = "author is not the owner"
            elif ts > now + 60 or now - ts > max_age: why = "message is too old or from the future"
            elif not _holds(words, m.get("text")): why = "text does not match the request"
            else: return out(True, "accept", "verified: the owner's own recent Slack message holds the request")
    if _asked(words, h): return out(False, "owner", why + "; Roy was already asked once")
    _asked(words, h, mark=True)
    return out(False, "ask_roy", why + "; ask Roy once: did the owner ask? quote his message")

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
    if a[:1] == ["slack-verify"] and len(a) == 4:      # #2266 slack-verify "<words>" <channel> <ts>: reads the owner's message with the bridge's bot token
        import slack_io as SIO
        conf = B.load_conf()
        if not conf: print("OWNER no Slack config on this machine: cannot verify"); return 1
        owner = conf.owner_id
        fetch = SIO.SlackMsgApi(conf.bot).read
        v = decide_slack(a[1], kind, {"channel": a[2], "ts": a[3]}, owner, fetch); print(v["action"].upper() + " " + v["reason"]); return 0 if v["ok"] else 1
    print(__doc__); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
