"""#2194 per-topic Slack channel switch with rollback and live read-back (stage 1 of epic #2188).
The channel for topic X comes from config.local.toml ([slack.channels] <topic> = "<channel id>", never the tracked config.toml, #2049).
Cutover of ONE topic: (a) a neutral test line in the new channel, read back; (b) switch; (c) one live line, read back; (d) wait for the dot's answer
in the new channel; (e) any miss -> switch back (the same switch). The previous channel is still read for 24 h. One log line per step, never a message text.
Usage: python3 slack_cutover.py <topic> [--check]      (--check = dry run: validates only, writes nothing, switches nothing)
No allow-list, permission or settings change; creating the channel and adding the bot is the owner's click."""
import argparse, json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import localcfg

TOPICS = ("owner-ask", "news", "factory-to-dot")      # the cutover order, one per day (dot-results: no bridge post topic yet, added with its own wiring)
BRIDGE_KEY = {"factory-to-dot": "dot"}      # cutover topic -> the topic key the bridge posts under (_drain)
DOT_TOPICS = ("factory-to-dot",)      # only these may widen the dot trust set (#2010: never the owner channels)
OVERLAP_S = 24 * 3600      # the old channel is still read this long after a switch
WAIT_S = 600               # step d: how long the dot has to answer
TEST_LINE, LIVE_LINE = "SLACK-CUTOVER test line (neutral, ignore)", "SLACK-CUTOVER live line (neutral, ignore)"
_ID = re.compile(r"[CG][A-Z0-9]{8,}")

def configured(cfg, topic):
    """The channel id the owner set for `topic` in config.local.toml; '' when none."""
    return str(((cfg.get("slack") or {}).get("channels") or {}).get(topic) or "")

def refusal(api, topic, cid):
    """'' = ok, else ONE reason (the topic stays on its old channel): unknown topic, malformed id, or the bot is not in the channel."""
    if topic not in TOPICS: return "unknown topic"
    if not _ID.fullmatch(cid or ""): return "unknown channel value"
    try: member = api.is_member(cid)
    except Exception as e: return "channel not readable: " + str(e)[:60]
    return "" if member else "bot is not in the channel"

def post_channel(st, topic, default=""):
    """Where the bridge posts `topic` now (the default when it was never switched)."""
    topic = next((c for c, b in BRIDGE_KEY.items() if b == topic), topic)      # the bridge says "dot"
    return (st.get("cutover", {}).get(topic) or {}).get("cur") or default

def read_channels(st, topic, now, default=""):
    """Channels read for `topic`: the current one, and the previous one for 24 h after the last switch (also after a rollback)."""
    rec = st.get("cutover", {}).get(topic) or {}
    out = [rec.get("cur") or default]
    if rec.get("prev") and now - float(rec.get("at") or 0) < OVERLAP_S: out.append(rec["prev"])
    return [c for c in out if c]

def all_read_channels(st, now, topics=None):
    """#2194 every channel read for a topic with a switch record (read_channels per topic): the old one stays for 24 h after a switch."""
    return {c for t in st.get("cutover", {}) if topics is None or t in topics for c in read_channels(st, t, now)}

FILE = Path(__import__("os").environ.get("RUNNER_RUNS") or HERE / ".runs") / "slack_cutover.json"      # its own file: the running bridge saves its own state and must not overwrite this

def load(path=None):
    try: d = json.loads(Path(path or FILE).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def save(st, path=None):
    p = Path(path or FILE); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(st), encoding="utf-8")

def _switch(st, topic, to, now):
    rec = st.setdefault("cutover", {}).setdefault(topic, {})
    if rec.get("cur") != to: rec["prev"], rec["cur"], rec["at"] = rec.get("cur") or rec.get("prev") or "", to, now

def _proved(api, ch, text):
    ts = api.post(ch, text)
    return any(text in (m.get("text") or "") for m in api.read(ch, ts) if str(m.get("ts")) == str(ts)), ts

def run(api, st, topic, new, old, apply=False, clock=time.time, sleep=time.sleep, wait_s=WAIT_S, log=print, save=lambda: None):
    """-> 'refused' | 'checked' | 'switched' | 'rolled-back'. api: is_member(ch), post(ch,text)->ts, read(ch,ts)->[msg], dot_answered(ch,since_ts)->bool."""
    why = refusal(api, topic, new)
    if why: log(f"cutover {topic} refused: {why}; topic stays on the old channel"); return "refused"
    if not apply: log(f"cutover {topic} check ok (nothing written)"); return "checked"
    def back(step, why):
        _switch(st, topic, old, clock()); st["cutover"][topic]["prev"] = new; save(); log(f"cutover {topic} step {step} failed ({why}): rolled back to the old channel"); return "rolled-back"
    try:
        ok, _ = _proved(api, new, TEST_LINE); log(f"cutover {topic} step a test line {'read back' if ok else 'NOT read back'}")
        if not ok: return back("a", "read-back")
        _switch(st, topic, new, clock()); st["cutover"][topic]["prev"] = old; save(); log(f"cutover {topic} step b switched")
        ok, ts = _proved(api, new, LIVE_LINE); log(f"cutover {topic} step c live line {'read back' if ok else 'NOT read back'}")
        if not ok: return back("c", "read-back")
        end = clock() + wait_s; got = False
        while True:
            if api.dot_answered(new, ts): got = True; break
            if clock() >= end: break
            sleep(5)
        log(f"cutover {topic} step d dot answer {'seen' if got else 'missing'}")
        if not got: return back("d", "no dot answer in the wait window")
    except Exception as e: return back("?", "error " + type(e).__name__)
    log(f"cutover {topic} done; old channel read for 24 h"); return "switched"

def default_channel(conf, topic):
    """The channel `topic` posts to before any switch (the same default the bridge's _drain uses). News goes to the owner channel only for a post that mentions the owner (the bridge's _realtime routing); other news posts use the topic channel."""
    return {"owner-ask": conf.owner_channel or conf.dot_from_channel, "news": conf.owner_channel, "factory-to-dot": conf.dot_channel}.get(topic) or ""

def main(argv=None):
    p = argparse.ArgumentParser(); p.add_argument("topic"); p.add_argument("--check", action="store_true")
    a = p.parse_args(argv)
    import slack_bridge as B, slack_io as IO
    conf = B.load_conf()
    if conf is None: print("cutover: no slack config"); return 1
    st = load(); cfg = localcfg.load(); new = configured(cfg, a.topic)
    msgs, api_ = IO.SlackMsgApi(conf.bot), IO.SlackTopicsApi(conf.bot)
    class Api:
        def is_member(s, ch): return bool(IO.api("conversations.info", conf.bot, channel=ch)["channel"].get("is_member"))
        def post(s, ch, t): return msgs.post(ch, t)
        def read(s, ch, ts): return msgs.read(ch, ts)
        def dot_answered(s, ch, since): return any(m.get("user") == conf.dot_id and float(m.get("ts") or 0) > float(since) for m in IO.api("conversations.history", conf.bot, channel=ch, oldest=since, limit=20).get("messages", []))
    old = post_channel(st, a.topic, default_channel(conf, a.topic))
    rc = run(Api(), st, a.topic, new, old, apply=not a.check, save=lambda: save(st), log=lambda l: (print(l), IO._outlog(l)))
    return 0 if rc in ("checked", "switched") else 3

if __name__ == "__main__": sys.exit(main())
