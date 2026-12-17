"""#1831 Slack bridge glue: stdlib-only Socket Mode WebSocket client, the few Slack web calls, the outbox, the process entry.
The pure rules live in slack_bridge.py (tested with fakes). The ONLY thing Slack input can trigger here is `hc send inspector <quoted data>`.
Tokens are read from ~/.oren/slack by slack_bridge.load_conf and used only in request headers / the connect URL: never printed or logged.
Usage:  python3 slack_io.py run                       (the bridge process; the watchdog starts it)
        python3 slack_io.py post --topic T --text X --as inspector   (the ONE posting entry: only the INSPECTOR; the item carries its marker,
                                                       the bridge refuses an item without it; text is filtered again and goes out AT ONCE (#1889: 1 per second, burst 10,
                                                       identical text once per 10 min); --topic dot = a top-level post in the dot channel)
        python3 slack_io.py dot --text X --as inspector              (a request for the dot in factory-to-dot: queued, posted top-level, rate limited; #1857)
        python3 slack_io.py dm --text X --as inspector               (an instant direct message to the owner; rate limited; the owner id never leaves the private folder; #1905)
        python3 slack_io.py answer <id> ok|no [--reason X] --as inspector   (the inspector's FACTORY OK|NO <id> for a Roy request, same thread; #1867)
        python3 slack_io.py task --number N --title X --labels a,b --as inspector   (a for-dot issue = one thread in factory-to-dot; #1867)
        python3 slack_io.py t2 <action> --as inspector               (a T2 action waits for the owner's reaction on its message; #1867)
        python3 slack_io.py topic create|archive T --as inspector    (the inspector manages a topic channel from the allow-list)"""
import argparse, re, base64, hashlib, json, os, socket, ssl, struct, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))   # #4051: tools/projects.py
import slack_bridge as B
import slack_threads as T
import tiers as TI
import dot_factory as DF
import dot_approve as DA
import dot_protocol as DP      # #2076
import slack_cutover as CUT      # #2194

RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
WAIT_S = float(os.environ.get("SLACK_WAIT_S") or 25)       # #2074 how long a write command waits for the bridge's read-back proof
RESULTS = RUNS / "slack_results"
BEAT, OUTBOX, FLAGS, LOG = RUNS / "slack_bridge.beat", RUNS / "slack_outbox", RUNS / "slack_flags.log", RUNS / "slack_bridge.log"
STATE, BOARD = RUNS / "slack_state.json", RUNS / "inspector_mod.json"      # digest gate + pinned view ids; the board file the watchdog writes (open questions)
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

# ---------- minimal RFC 6455 client (text frames, ping/pong, close) ----------
class WS:
    def __init__(self, url, timeout=20):
        u = urllib.parse.urlparse(url); port = u.port or 443
        self.sock = ssl.create_default_context().wrap_socket(socket.create_connection((u.hostname, port), timeout=timeout), server_hostname=u.hostname)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + ("?" + u.query if u.query else "")
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {u.hostname}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            c = self.sock.recv(4096)
            if not c: raise ConnectionError("handshake closed")
            head += c
        head, self.buf = head.split(b"\r\n\r\n", 1)
        want = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        if b" 101 " not in head.split(b"\r\n")[0] or want.lower() not in head.decode("latin-1").lower(): raise ConnectionError("handshake refused")
        self.msg = b""

    def _frame(self):
        """-> (opcode, fin, payload) from the buffer, or None when incomplete."""
        b = self.buf
        if len(b) < 2: return None
        n, i = b[1] & 0x7F, 2
        if n == 126:
            if len(b) < 4: return None
            n, i = struct.unpack(">H", b[2:4])[0], 4
        elif n == 127:
            if len(b) < 10: return None
            n, i = struct.unpack(">Q", b[2:10])[0], 10
        if n > 1 << 22: raise ConnectionError("frame too large")
        if len(b) < i + n: return None
        self.buf = b[i + n:]
        return b[0] & 0x0F, bool(b[0] & 0x80), b[i:i + n]

    def _send(self, op, data=b""):
        mask = os.urandom(4); n = len(data)
        head = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        self.sock.sendall(head + mask + bytes(c ^ mask[k % 4] for k, c in enumerate(data)))

    def send(self, text): self._send(1, text.encode("utf-8"))

    def recv(self, timeout):
        """-> a text message, or None when nothing arrived within `timeout` s. Ping is answered here; close raises ConnectionError."""
        end = time.time() + timeout
        while True:
            f = self._frame()
            if f is None:
                left = end - time.time()
                if left <= 0: return None
                self.sock.settimeout(left)
                try: c = self.sock.recv(65536)
                except (socket.timeout, ssl.SSLWantReadError): return None
                if not c: raise ConnectionError("closed")
                self.buf += c; continue
            op, fin, data = f
            if op == 9: self._send(10, data); return ""            # ping -> pong; "" counts as a frame for the heartbeat (json.loads would fail: caller skips)
            if op == 8: raise ConnectionError("closed by server")
            if op in (1, 0): self.msg += data
            if fin and op in (1, 0): m, self.msg = self.msg, b""; return m.decode("utf-8", "replace")

# ---------- Slack web API (tokens only in the Authorization header) ----------
def bridge_p0_open():
    """#1971 True when an open P0 issue names the Slack bridge (gh; any failure = False, the alarm stays as it was)."""
    try:
        r = subprocess.run(["gh", "issue", "list", "-R", __import__("projects").repo_for("infra", __import__("projects").load()), "--state", "open", "--label", "P0", "--limit", "100", "--json", "title,body"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, creationflags=__import__("runner").no_window())   # #1861: no console window
        return r.returncode == 0 and any(re.search(r"slack.?bridge", (i.get("title") or "") + " " + (i.get("body") or ""), re.I) for i in json.loads(r.stdout))
    except Exception: return False

def api(method, token, **params):
    __import__("testguard").http("slack api " + method)   # #2802
    form = {k: ("true" if v is True else "false" if v is False else str(v)) for k, v in params.items()}      # form-encoded: read methods ignore a JSON body
    req = urllib.request.Request("https://slack.com/api/" + method, data=urllib.parse.urlencode(form).encode(), headers={"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: d = json.loads(r.read().decode("utf-8"))
    except Exception as e: raise RuntimeError(f"slack {method}: {type(e).__name__}") from None    # never include the URL or headers
    if not d.get("ok"): raise RuntimeError(f"slack {method}: {d.get('error', 'error')}")
    return d

class SlackIO:
    """io for slack_bridge.run: open_url + connect."""
    def __init__(self, conf): self.conf = conf
    def open_url(self): return api("apps.connections.open", self.conf.app)["url"]
    def connect(self, url): return _PingSafe(WS(url))

class _PingSafe:
    """A pong-only frame returns '' from WS.recv: count it as a frame but hand the loop a harmless no-op envelope."""
    def __init__(self, ws): self.ws = ws
    def recv(self, timeout):
        m = self.ws.recv(timeout)
        return '{"type":"ping"}' if m == "" else m
    def send(self, text): self.ws.send(text)

class SlackTopicsApi:
    def __init__(self, bot): self.bot = bot
    def list(self): return api("conversations.list", self.bot, types="public_channel,private_channel", exclude_archived=True, limit=1000)["channels"]      # #2445 private topic channels are found too (else ensure() tries to create an existing name)
    def create(self, name): return api("conversations.create", self.bot, name=name)["channel"]["id"]
    def archive(self, cid): api("conversations.archive", self.bot, channel=cid)
    def rename(self, cid, name): api("conversations.rename", self.bot, channel=cid, name=name)      # #1900 by id: history and pins stay
    def list_all(self): return api("conversations.list", self.bot, types="public_channel,private_channel", exclude_archived=True, limit=1000)["channels"]      # #1900 rename step only: the private dot channel too

class SlackMsgApi:
    """The pinned view's calls (chat.postMessage / chat.update / pins.*)."""
    def __init__(self, bot): self.bot = bot
    def post(self, ch, text, thread_ts=None):
        return api("chat.postMessage", self.bot, channel=ch, text=text, unfurl_links=False, **({"thread_ts": thread_ts} if thread_ts else {}))["ts"]
    def reply(self, ch, thread_ts, text): return self.post(ch, text, thread_ts)      # #1873
    def read(self, ch, ts, thread_ts=None):      # #2074 the read-back: the one message at ts (needs channels:history / groups:history; a DM id raises missing_scope)
        if thread_ts: return api("conversations.replies", self.bot, channel=ch, ts=thread_ts, oldest=ts, latest=ts, inclusive=True, limit=5).get("messages", [])      # history never returns thread replies
        return api("conversations.history", self.bot, channel=ch, oldest=ts, latest=ts, inclusive=True, limit=1).get("messages", [])
    def history(self, ch, limit=200, pages=5):      # #2117 one-time migration read; note of PR #2130: follows next_cursor, at most `pages` pages
        out, cur = [], None
        for _ in range(pages):
            d = api("conversations.history", self.bot, channel=ch, limit=limit, **({"cursor": cur} if cur else {}))
            out += d.get("messages", []); cur = (d.get("response_metadata") or {}).get("next_cursor")
            if not cur: break
        return out
    def update(self, ch, ts, text):
        try: api("chat.update", self.bot, channel=ch, ts=ts, text=text)
        except RuntimeError as e:
            if "message_not_found" in str(e): raise B.Gone(str(e)) from None
            raise
    def pins(self, ch): return [(i.get("message") or {}).get("ts") for i in api("pins.list", self.bot, channel=ch).get("items", [])]
    def pin(self, ch, ts):
        try: api("pins.add", self.bot, channel=ch, timestamp=ts)
        except RuntimeError as e:
            if "already_pinned" not in str(e): raise

# ---------- glue ----------
def _status_now():
    """#2076 the live state for a status-type request: the same `status` op the dot uses (startup.py state). Raises when it cannot run (the request then goes to the inspector)."""
    import dot_ops
    r = dot_ops.call("status", {})
    if not r["ok"]: raise RuntimeError("status op failed")
    return r["out"]
def _hc_send(role, text):
    import runner as R
    return R.hc("send", "inspector", f"[owner>inspector] {text}", timeout=30)[0] if role == "inspector" else 1      # the ONLY command Slack input can trigger

def _outlog(line):
    """#1950 one result line per outbox item in slack_bridge.log (no message text)."""
    try: LOG.parent.mkdir(parents=True, exist_ok=True); LOG.open("a", encoding="utf-8").write(f"{int(time.time())} {line}\n")
    except OSError: pass

def _flag(why):
    try: FLAGS.parent.mkdir(parents=True, exist_ok=True); FLAGS.open("a", encoding="utf-8").write(f"{int(time.time())} dropped {why}\n")
    except OSError: pass

RESULT_TRIES, RESULT_WAIT = 8, 0.25    # #3240 about 2 s in all

def _write_result(rid, d):
    """#2074 the bridge's proof for the CLI that queued item `rid`."""
    rid = re.sub(r"[^A-Za-z0-9_-]", "", str(rid))[:40]
    if not rid: return
    RESULTS.mkdir(parents=True, exist_ok=True)
    tmp = RESULTS / (rid + ".tmp"); tmp.write_text(json.dumps(d), encoding="utf-8")
    for i in range(RESULT_TRIES):    # #3240 a second reader may lock the file for a moment (Windows): wait a little and try again
        try: tmp.replace(RESULTS / (rid + ".json")); break
        except PermissionError:
            if i == RESULT_TRIES - 1: raise PermissionError(f"{RESULTS / (rid + '.json')}")
            time.sleep(RESULT_WAIT)
    try:      # old results go away
        for f in RESULTS.glob("*.json"):
            if time.time() - f.stat().st_mtime > 3600: f.unlink()
    except OSError: pass

def queue_wait(item, role, fail="NOT VERIFIED"):
    """#2074 queue a write and wait for the bridge's read-back: print FOUND (channel, ts, link) -> 0, or NOT VERIFIED (+ why) -> 3. Never just 'queued'."""
    rid = f"{int(time.time() * 1000)}-{os.getpid()}"
    queue_as({**item, "rid": rid}, role)
    f = RESULTS / (rid + ".json"); end = time.time() + WAIT_S; d = None
    while time.time() < end:
        try: d = json.loads(f.read_text(encoding="utf-8")); break
        except (OSError, ValueError): time.sleep(min(0.5, WAIT_S / 10))
    try: f.unlink()
    except OSError: pass
    if d and d.get("status") == "FOUND": print(f"FOUND channel={d.get('channel')} ts={d.get('ts')} {d.get('link')}"); return 0
    print(fail + ": " + (d.get("why") if d else "no answer from the bridge in time (is it running? the item may still be posted later)") + " (nothing proves the owner or the dot can see it)"); return 3

def _outbox():
    items = []
    for f in sorted(OUTBOX.glob("*.json")) if OUTBOX.is_dir() else []:
        try: items.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError): pass
        try: f.unlink()
        except OSError: pass
    return items

def queue_as(item, role):
    """THE posting entry (only the inspector calls it): a call without the inspector's marker is refused; the item carries the marker."""
    if role != "inspector": raise PermissionError("only the inspector posts to Slack")
    OUTBOX.mkdir(parents=True, exist_ok=True)
    (OUTBOX / f"{int(time.time() * 1000)}-{os.getpid()}.json").write_text(json.dumps({**item, "by": "inspector"}), encoding="utf-8")

def questions():
    """The owner's open questions, one plain line each, from the board file the watchdog writes (it opens no gate and calls no question code).
    None = unknown (the view is left as it is)."""
    try: qs = json.loads(BOARD.read_text(encoding="utf-8")).get("qs")
    except (OSError, ValueError, AttributeError): return None
    if not isinstance(qs, list): return None
    return [str(q.get("text") or q.get("en") or "") for q in qs if isinstance(q, dict) and (q.get("text") or q.get("en"))]

def _load_state():
    try: d = json.loads(STATE.read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _saver(st, path=None, clock=time.time):
    """#3369: prune old closed entries, write only when the state changed, to a temp file that is then renamed (a crash never leaves half a file)."""
    last = [None]
    def save():
        f = Path(path or STATE)
        try:
            B.prune_state(st, clock()); data = json.dumps(st)
            if data == last[0]: return
            f.parent.mkdir(parents=True, exist_ok=True); tmp = f.with_name(f.name + ".tmp"); tmp.write_text(data, encoding="utf-8"); os.replace(tmp, f); last[0] = data
        except OSError: pass
    return save

def _names():
    try: import scrub; return scrub.names()
    except Exception: return []

def _old_prefix(conf, chans=None):
    """#1900 the old channel prefix: the private folder file old_prefix when it exists, else found from the channel list (chans: a list or a callable -> list; B.detect_old_prefix). "" when none; never in the repo."""
    try: v = (Path(conf.dir) / "old_prefix").read_text(encoding="utf-8").strip()
    except (OSError, AttributeError, TypeError): v = ""
    if v.endswith("-") and v != B.PREFIX: return v
    try: return B.detect_old_prefix(chans() if callable(chans) else chans)
    except Exception: return ""

def make_bridge(conf, send=_hc_send, msgs=None, topics=None, st=None, names=None, home=None, clock=time.time, auth=None):
    """The wired bridge (#1867): Tiers judge every inbound event, DotTasks run the factory-to-dot task threads, Roy's requests are answered in their thread.
    The Slack clients, hc send, names and the private folder are parameters so a test runs this exact wiring on fakes."""
    names = _names() if names is None else names
    st = _load_state() if st is None else st; msgs = msgs or SlackMsgApi(conf.bot); topics = topics or B.Topics(SlackTopicsApi(conf.bot), ids=st.setdefault("channel_ids", {}), legacy=_old_prefix(conf, lambda: SlackTopicsApi(conf.bot).list()))      # #1900 ids first
    post = (lambda ch, t: msgs.post(ch, t)) if names else None      # no names list: no outbound post (fail closed)
    br = B.Bridge(conf.owner_id, send=send, flag=_flag, names=names, api_topics=topics, roy_id=conf.roy_id, state=st, save=_saver(st, clock=clock), post=post, clock=clock, bot_id=conf.bot_id)
    br.outlog = _outlog      # #1950
    br.history = msgs.history if hasattr(msgs, "history") else None; br.readback = msgs.read if hasattr(msgs, "read") else None; br.result = _write_result      # #2074
    try: me = auth() if auth else api("auth.test", conf.bot); br.own_ids = {i for i in (me.get("user_id"), me.get("bot_id")) if i}      # #1896: Slack says which ids are our own app
    except Exception: br.own_ids = set()
    br.private_channels = tuple(getattr(conf, "private_channels", ()) or ())      # #2425 allow-list; the live check below decides at post time
    br.chan_names = {n: i for n, i in (("factory-to-dot", conf.dot_channel), ("factory-from-dot", conf.dot_from_channel), ("factory-owner", getattr(conf, "owner_channel", "")), ("owner", getattr(conf, "owner_channel", ""))) if i}
    def _is_private(ch):
        c = api("conversations.info", conf.bot, channel=ch)["channel"]
        return bool(c.get("is_private") or c.get("is_im") or c.get("is_mpim"))
    br.is_private = _is_private
    br.view = B.PinnedView(msgs, st, names=names) if names else None
    if names: br.threads = T.QuestionThreads(lambda ch, t: msgs.post(ch, t), conf.owner_id, st, flag=_flag, names=names)      # #1857
    if names and conf.dot_id and conf.bot_id and conf.dot_channel:      # #1857/#2010 dot link: only with both ids and the private factory-to-dot id
        br.dot = T.DotLink(lambda ch, t: msgs.post(ch, t), conf.dot_id, conf.bot_id, st, alarm=lambda m: br.send("inspector", m), channel=conf.dot_channel, clock=clock, p0_open=bridge_p0_open)
        br.dot.log = lambda l: br.outlog(l)      # #1959
        br.dot.verify = lambda ch, tss, lines: DP.verify(br, ch, tss, lines); br.dot.alarm_dot = lambda m: msgs.post(conf.dot_channel, m)      # #2626 read back; the alarm is posted INTO the dot channel (br.send serves only the inspector pane)
        if not br.dot.ids_ok(): br.dot = None; _flag("dot:ids-missing")
    else: _flag("dot:ids-missing")
    if names and conf.dot_channel and not conf.dot_from_channel: _flag("dot:from-channel-missing")      # #2010 the dot would have nowhere to ask or report
    if not names: _flag("no-names-list: outbound off")
    ids = {k: v for k, v in (("owner", conf.owner_id), ("dot", conf.dot_id), ("roy", conf.roy_id)) if v}      # #1867 sender ids from the private folder
    alarm = lambda m: br.send("inspector", m)
    br.dot_channel = conf.dot_channel or ""; br.dot_from_channel = conf.dot_from_channel or ""; br.owner_channel = getattr(conf, "owner_channel", "") or ""; br.cutover_channel = lambda t: CUT.post_channel(CUT.load(), t); br.cutover_reads = lambda: CUT.all_read_channels(CUT.load(), clock(), CUT.DOT_TOPICS); br.tiers = TI.Tiers(home, ids, alarm=alarm, clock=clock); br.home = home; br.bot_id = conf.bot_id
    if names: br.approvals = DA.Approvals(st.setdefault("approvals", {}), br, card_channel=(lambda: topics.ensure("inspector")), clock=clock, names=names)      # #1887
    if names: import dot_exec; br.dot_run = dot_exec.execute      # #2034
    if names: br.factory = DF.FactoryTasks(st.setdefault("factory", {}), br, clock=clock, names=names, sync=True)      # #1887
    def task_post(ch, text):      # #2010 a for-dot task is a thread in factory-to-dot (its id from the private folder); nothing else is a dot task channel
        if ch != T.dot_channels()[0] or not conf.dot_channel: raise RuntimeError("dot task channel unknown")
        return msgs.post(conf.dot_channel, text)
    if names: br.tasks = TI.DotTasks(br.tiers, task_post, br.send, alarm)
    import slack_private_notice as PN; br.private_notice = lambda: PN.run(getattr(topics, "api", None), lambda ch, t: msgs.post(ch, t), br.owner_channel, alarm, clock=clock, marker=RUNS / "slack_private_notice.done")      # #2445
    br.reply = (lambda ch, ts, t: msgs.post(ch, t, thread_ts=ts)) if names else None      # no names list: no reply post (fail closed, #1873)
    def subscribed():      # #2010 the channels the dot's requests count in: ONLY factory-to-dot and factory-from-dot (not the owner channel, questions or tasks)
        return set(br._dot_channels())
    br.roy_channels = subscribed
    if names: import dot_inbox; br.inbox = dot_inbox.DotInbox(br)      # #2588
    if names: br.proto = DP.RoyProtocol(br, status_fn=_status_now)      # #2076 receipt, ETA, nudge, status answers, own-request ack alarm
    return br

LOCK = RUNS / "slack_bridge.lock"

def take_lock(path=None, pid=None, alive=None):
    """#3369 single instance: write our pid in the lock file; False when another live process holds it."""
    f = Path(path or LOCK); pid = pid or os.getpid()
    if alive is None:
        import runner as R; alive = R.pid_alive
    try: other = int(f.read_text(encoding="utf-8").strip())
    except (OSError, ValueError): other = 0
    if other and other != pid and alive(other): return False
    try: f.parent.mkdir(parents=True, exist_ok=True); f.write_text(str(pid), encoding="utf-8")
    except OSError: pass
    return True

def lock_pid(path=None):
    try: return int(Path(path or LOCK).read_text(encoding="utf-8").strip())
    except (OSError, ValueError): return None

def main_run():
    if not take_lock(): print("slack bridge: another copy is running"); return 4
    conf = B.load_conf()
    if not conf: print("slack bridge: not configured (no tokens in the private folder)"); return 3
    B.run(SlackIO(conf), make_bridge(conf), B.Heartbeat(BEAT), outbox=_outbox, questions=questions)
    return 0

def detach_flags(os_name=None):
    """#2047: (flags, fallback) for a bridge that must outlive the watchdog. Windows: no window + own process group + BREAKAWAY from the
    watchdog's job object (a child inside the job dies with it; that was the cause); fallback = the same without breakaway, for a job
    that forbids it. Elsewhere: 0 (start_new_session does the detaching)."""
    if (os_name or os.name) != "nt": return 0, 0
    return 0x08000000 | 0x00000200 | 0x01000000, 0x08000000 | 0x00000200

def spawn_detached(cmd, out, cwd=None, os_name=None):
    """#2047: start `cmd` so it is NOT a child of this process's job / session (list args, no shell). -> the Popen."""
    __import__("testguard").popen("detached process")   # #2802
    flags, fallback = detach_flags(os_name)
    kw = {} if (os_name or os.name) == "nt" else {"start_new_session": True}
    try: return subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=cwd, creationflags=flags, **kw)
    except OSError:
        if not fallback: raise
        return subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=cwd, creationflags=fallback, **kw)

def start():
    """Watchdog: start the bridge process detached (list args, no shell); log to .runs/slack_bridge.log. -> 0 / 1."""
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        import runner as R   # #1890: pythonw, no console for the bridge
        exe = getattr(R, "pythonw", lambda: sys.executable)()   # #1895: an old runner module (kept by a watchdog started before the merge) has no pythonw: python.exe
        spawn_detached([exe, str(Path(__file__).resolve()), "run"], LOG.open("a"), cwd=str(HERE))
        return 0
    except OSError: return 1

def stop(beat):
    """Stop the process named in the heartbeat (if it is alive and not us). Windows: taskkill (os.kill would terminate with any signal)."""
    import runner as R
    for pid in {(beat or {}).get("pid"), lock_pid()}:      # #3369 also the pid in the lock file: a second copy is stopped too
        if not pid or int(pid) == os.getpid() or not R.pid_alive(int(pid)): continue
        if os.name == "nt": R.run(["taskkill", "/F", "/T", "/PID", str(int(pid))], timeout=30)
        else:
            try: os.kill(int(pid), 15)
            except OSError: pass

def read_beat():
    try: return json.loads(BEAT.read_text(encoding="utf-8"))
    except (OSError, ValueError): return None

def valid_task_number(v):
    """#1909 a dot task is a GitHub issue: only an issue number. -> (True, int) or (False, message). Free ids like w-1 are refused."""
    if isinstance(v, str) and re.fullmatch(r"[0-9]{1,6}", v.strip()): return True, int(v)
    return False, f"a dot task needs an issue number (digits only, got {str(v)[:20]!r}); free ids like w-1 are not accepted"

def dot_public(check, conf=None, call=None):
    """#2035 run directly (not through the outbox): needs the tokens and writes the id files; the inspector runs it once after merge."""
    import slack_dotpublic as DP
    conf = conf or B.load_conf()
    if not conf or not conf.dot_id: print("slack tokens or dot_id missing in the private folder. Nothing changed."); return 1
    call = call or (lambda m, **kw: api(m, conf.bot, **kw))
    rc, lines = DP.run(call, conf.dir, DP.allowed_names(), conf.owner_id, conf.dot_id, apply=not check)
    for l in lines: print(l)
    return rc

def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    p = sub.add_parser("post"); p.add_argument("--topic", required=True); p.add_argument("--text"); p.add_argument("text_pos", nargs="?", default=None); p.add_argument("--instant", action="store_true"); p.add_argument("--as", dest="role", default="")      # #1884 --instant: top-level post in the dot channel at once
    d = sub.add_parser("dot"); d.add_argument("--text", required=True); d.add_argument("--as", dest="role", default="")      # #1857 a request for the dot
    rp = sub.add_parser("report"); rp.add_argument("--id", required=True); rp.add_argument("--text", required=True); rp.add_argument("--as", dest="role", default="")      # #2440 a finished report to the private dot channel (numbered parts, receipt when read back)
    dm = sub.add_parser("dm"); dm.add_argument("--text", required=True); dm.add_argument("--as", dest="role", default="")      # #1905 direct message to the owner
    r = sub.add_parser("reply"); r.add_argument("--channel", required=True); r.add_argument("--thread", required=True); r.add_argument("--text", required=True); r.add_argument("--as", dest="role", default="")      # #1873 FACTORY OK|NO in the dot's thread
    co = sub.add_parser("correct"); co.add_argument("id"); co.add_argument("--text", required=True); co.add_argument("--as", dest="role", default="")      # #2775 a visible note after an automatic refusal
    an = sub.add_parser("answer"); an.add_argument("id"); an.add_argument("verdict", choices=("ok", "no", "eta", "blocked")); an.add_argument("--reason", default=""); an.add_argument("--text", default=""); an.add_argument("--as", dest="role", default="")      # #1867; #2076 ok needs --text (the visible answer), eta|blocked take --reason
    tk = sub.add_parser("task"); tk.add_argument("--number", required=True); tk.add_argument("--title", required=True); tk.add_argument("--labels", default=""); tk.add_argument("--as", dest="role", default="")
    ft = sub.add_parser("factory"); ft.add_argument("kind", choices=("research", "check")); ft.add_argument("--text", required=True); ft.add_argument("--for", dest="requester", choices=("inspector", "orchestrator"), default="inspector"); ft.add_argument("--as", dest="role", default="")      # #1887 a dot task
    ae = sub.add_parser("approval"); ae.add_argument("key"); ae.add_argument("cls", choices=("A", "B")); ae.add_argument("--as", dest="role", default="")      # #1887 register an open owner question for approval through the dot
    sub.add_parser("dot-tasks")      # #1887 the open dot tasks
    t2 = sub.add_parser("t2"); t2.add_argument("action"); t2.add_argument("--as", dest="role", default="")
    t = sub.add_parser("topic"); t.add_argument("op", choices=("create", "archive", "dot-public")); t.add_argument("topic", nargs="?", default=""); t.add_argument("--check", action="store_true"); t.add_argument("--as", dest="role", default="")      # #2035 dot-public [--check]: both dot channels PUBLIC
    a = ap.parse_args(argv)
    if a.cmd == "run": return main_run()
    if a.cmd == "dot-tasks":
        st = _load_state(); acks = st.get("factory_acks") or {}
        for k, v in (st.get("factory") or {}).items():
            if v.get("state") == "open": print(f"{k} {v['kind']} for {v['requester']} [{(acks.get(k) or {}).get('state', 'sent')}]")
        for k, a in acks.items():      # #1903 confirm/action posts (tasks are listed above)
            if k not in (st.get("factory") or {}) and not k.startswith("sy-"): print(f"{k} {a['kind'].lower()} [{a['state']}]")
        import dot_factory as DF; ds = DF.sync_state_lines(st, time.time())      # #1982 per sync: sent > acked > answered, age
        for l in ds: print(l)
        return 0
    if a.role != "inspector":
        if getattr(a, "instant", False): _flag("out:instant-role")      # #1884 flagged (reason word only)
        print("refused: only the inspector posts or manages channels (--as inspector)"); return 2
    if a.cmd == "post":
        a.text = a.text if a.text is not None else a.text_pos
        if a.text is None: print("refused: no text"); return 2
        if a.instant and a.topic != "dot": print("refused: --instant is for --topic dot only"); return 2
        if a.topic == "owner-ask":      # #2072 top-level QUESTION FOR OWNER with an owner mention in factory-from-dot
            return queue_wait({"op": "post", "topic": "owner-ask", "text": a.text}, a.role)      # posted at once, top-level in factory-from-dot with the owner mention
        if a.topic == "dot":      # #1889 the dot channel is a topic too: same limits as every post
            return queue_wait({"op": "instant", "topic": "dot", "text": a.text}, a.role)      # posted at once in the dot channel; a QUESTION FOR OWNER keeps its owner mention
    if a.cmd == "reply":
        if not B.REPLY_RE.match(a.text): print("refused: the text must start with FACTORY OK, NO, ACK, INFO, ETA or BLOCKED"); return 2
        return queue_wait({"op": "reply", "channel": a.channel, "thread": a.thread, "text": a.text}, a.role)
    if a.cmd == "report": return queue_wait({"op": "report", "id": a.id, "text": a.text}, a.role)
    if a.cmd == "dm": return queue_wait({"op": "dm", "text": a.text}, a.role)      # #2074 a DM cannot be read back (no scope): this prints NOT VERIFIED; owner questions go to `post --topic owner-ask`
    if a.cmd == "correct": return queue_wait({"op": "correct", "id": a.id, "text": a.text}, a.role)      # #2775
    if a.cmd == "answer": return queue_wait({"op": "answer", "id": a.id, "verdict": a.verdict, "reason": a.reason, "detail": a.text}, a.role)
    if a.cmd == "task":
        ok, v = valid_task_number(a.number)
        if not ok: print("refused: " + v); return 2
        queue_as({"op": "dot_task", "number": v, "title": a.title, "labels": [x for x in a.labels.split(",") if x]}, a.role); print("queued"); return 0
    if a.cmd == "factory": queue_as({"op": "factory_task", "kind": a.kind, "text": a.text, "requester": a.requester}, a.role); print("queued (posted top-level in the dot channel; see: slack_io.py dot-tasks)"); return 0
    if a.cmd == "approval": queue_as({"op": "approval_expect", "key": a.key, "cls": a.cls}, a.role); print("queued"); return 0
    if a.cmd == "t2": queue_as({"op": "t2", "action": a.action}, a.role); print("queued"); return 0
    if a.cmd == "dot":
        return queue_wait({"op": "dot", "text": a.text}, a.role, fail="FAILED")      # #2626 posted now, read back: FOUND or FAILED, never only queued (#2439 the bridge registers the ask under its dq- id)
    if a.cmd == "topic" and a.op == "dot-public": return dot_public(a.check)
    if a.topic not in B.ALLOWED_TOPICS: print("topic not on the allow-list: " + ", ".join(B.ALLOWED_TOPICS)); return 2
    if a.cmd == "post": return queue_wait({"op": "post", "topic": a.topic, "text": a.text}, a.role)
    queue_as({"op": a.op, "topic": a.topic}, a.role)
    print("queued"); return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
