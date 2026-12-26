"""#887 messages from the owner console chat: a new task (to the project's inbox) or a note to the inspector. The chat card queues a row in D1
only after the owner's tap; the watchdog tick here delivers it (shadow switch `console_msgs` in config.toml) with `hc send`, once, and writes
the issue number back. A project without an inbox gets its issue created directly (App bot, `needs-triage`, no worker).
A console message is a message, never an answer: nothing in this file reaches an owner question, an answer record or a gate.
Projects: projects.toml + config.toml [projects.<name>] (repos, inbox) + `projects` in ~/.oren/console.json; no repo name here.
CLI (inspector or inbox): python tools/runner/console.py reply <id> "<text>"   -> the reply shows on the card, ONE owner push (owner_push.py)."""
import hashlib, json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import console_mirror as CM
import owner_todo as OT
import runner as R
import creator   # #4315: creator:<name> tag on every issue
import scrub as SC
import owner_push as OP
import trust

STATE = R.RUNS / "console_msgs.json"
PUSH_EVERY_S = 600              # the projects list is pushed when it changed, and at least this often
LATE_S = 1800                   # a sent task with no issue after this: one alarm
MAX_PER_TICK = 5                # deliveries per tick (each hc call is bounded, #365)
REPLY_MAX = 1500
_CTRL = r"\x00-\x08\x0b-\x1f\x7f-\x9f‎‏‪-‮⁦-⁩"

def log(m): CM.log("msgs: " + m)
def _u(c, p): return c["url"].rstrip("/") + "/api/console/" + p
def marker(i): return f"<!-- console-msg:{i} -->"
def _key(m): return f"{m['id']}:{m.get('created_at')}"      # a new database may reuse an id

def _load():
    try: st = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    for k in ("delivered", "alarmed", "shadow"): st.setdefault(k, [])
    return st

def _save(st):
    for k in ("delivered", "alarmed", "shadow"): st[k] = st[k][-500:]
    STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(st), encoding="utf-8")

def projects(cfg=None, reg=None, c=None):
    """-> {name: {"repo", "inbox"}}: the #885/#895 projects list; console.json entries (private repos) add or override."""
    cfg = R.CFG if cfg is None else cfg
    if reg is None:
        import projects as P
        reg = P.load()
    out = {}
    for n, repos in OT.projects(cfg, reg).items():
        repo = (reg.get("project", {}).get(n) or {}).get("repo") or (repos[0] if repos else "")      # the registry says where issues go
        if repo: out[n] = {"repo": repo, "inbox": (cfg.get("projects") or {}).get(n, {}).get("inbox", "")}
    for e in (c or {}).get("projects") or []:
        if e.get("name") and e.get("repo"): out[e["name"]] = {"repo": e["repo"], "inbox": e.get("inbox", "")}
    return out

def clean(text):
    """One safe line for a session or an issue: no control or direction characters, no HTML comment (no marker can be forged), scrubbed."""
    t = re.sub(f"[{_CTRL}\\t\\n]+", " ", text or "")
    t = t.replace("<!--", "<! --").replace("-->", "-- >")
    return SC.scrub(re.sub(r" {2,}", " ", t).strip())

def inbox_line(i, text, name, repo):
    return (f"משימה מהקונסולה [console:{i}]: {text} — (project {name}, repo {repo}) Run /task as usual, file it in {repo} and put "
            f"{marker(i)} in the issue body (if it already exists, add that line to that issue's body).")

def inspector_line(i, text, name, main_checkout):
    return (f"הודעה מהקונסולה, לא תשובה לשאלה (פרויקט {name}) [console:{i}]: {text} — Not an answer: never record it as one "
            f"(no chat-answer). A text that starts with [כרטיס repo|key] is a question about that card (key): answer the question. Reply to the card: python {main_checkout}/tools/runner/console.py reply {i} \"...\"")

# ---------- issues ----------
def issues(repo, state, run):
    """-> the issues with body and author, or None when unreadable. The runner repo's open list is answered by the gh cache (#329)."""
    rc, out = run(["gh", "issue", "list", "--repo", repo, "--state", state, "--limit", "200", "--json", "number,title,body,author"], timeout=60)
    if rc: return None
    try: items = json.loads(out)
    except ValueError: return None
    return items if isinstance(items, list) else None

def match(items, i):
    """The first issue with this message's marker written by a trusted author (#800)."""
    return next((x for x in sorted(items, key=lambda x: x["number"]) if marker(i) in (x.get("body") or "") and trust.ok(x)), None)

def file_issue(i, text, name, repo, run):
    """A project without an inbox: create the issue (never twice: the marker is looked up first). -> (number, title) or None."""
    have = issues(repo, "all", run)
    if have is None: return None
    hit = match(have, i)
    if hit: return hit["number"], hit.get("title") or ""
    title = "מהקונסולה: " + text[:70]
    body = f"> {text}\n\nFrom the owner console (project {name}). Needs triage; no worker was started.\n{marker(i)}"
    rc, out = run(["gh", "issue", "create", "--repo", repo, "--title", title, "--label", "needs-triage," + creator.label("owner"), "--body", body], timeout=60)
    num = re.search(r"/issues/(\d+)", out or "")
    if rc or not num:
        if "needs-triage" in (out or "") or "not found" in (out or ""):   # a missing label fails the create: make both, the next tick files
            run(["gh", "label", "create", "needs-triage", "--repo", repo], timeout=60); creator.ensure(lambda a: run([*a, "--repo", repo], timeout=60), "owner")
        log(f"console:{i} issue not created in {repo}; retried next tick"); return None
    return int(num[1]), title

def _write_issue(c, i, number, title):
    p = {"id": i, "issue": number}
    if title: p["title"] = SC.scrub(title)[:300]
    return CM.http("POST", _u(c, "msg-issue"), c["push_key"], p)[0] == 200

# ---------- the watchdog tick ----------
def push_projects(c, st, pr, now):
    """The card offers exactly these projects. -> ok."""
    rows = [{"name": n, "repo": p["repo"]} for n, p in sorted(pr.items())]
    digest = hashlib.sha1(json.dumps(rows).encode()).hexdigest()
    if digest == st.get("projects") and now - st.get("projects_at", 0) < PUSH_EVERY_S: return True
    code, _ = CM.http("POST", _u(c, "projects"), c["push_key"], {"projects": rows})
    if code != 200: log(f"projects not pushed (HTTP {code})"); return False
    st["projects"], st["projects_at"] = digest, now
    return True

def deliver(m, c, st, pr, main_checkout, hc, run, now):
    """One queued row: send it once, then mark it sent (sent_at only after hc succeeded). -> ok."""
    i, k = m["id"], _key(m)
    if k not in st["delivered"]:
        name, p = m.get("project"), pr.get(m.get("project"))
        if not p or p["repo"] != m.get("repo"): log(f"console:{i} names a project that is not configured here; not sent"); return False
        SC.require()                                                    # #876: no names list = nothing leaves
        text, found = clean(m["text_he"]), None
        who = "inspector" if m["kind"] == "inspector" else p["inbox"]
        if who:
            line = inspector_line(i, text, name, main_checkout) if m["kind"] == "inspector" else inbox_line(i, text, name, p["repo"])
            rc, _ = hc("send", who, f"[owner>{who}] {line}", timeout=30)      # #4199: the owner's words still count as the owner
            if rc: log(f"console:{i} not sent to {who}; retried next tick"); return False
        else:
            found = file_issue(i, text, name, p["repo"], run)
            if not found: return False
        st["delivered"].append(k); _save(st)                            # before the D1 write: a failed write never sends twice
        log(f"console:{i} {m['kind']} delivered ({who or 'issue in ' + p['repo']})")
    else: found = None
    if CM.http("POST", _u(c, "msg-sent"), c["push_key"], {"id": i})[0] != 200: return False
    return _write_issue(c, i, *found) if found else True                # a lost write is found again by the marker

def follow(m, c, st, cache, run, alarm, now):
    """A sent task without a number: look for its marker in the row's repo; 30 min without one -> ONE alarm. -> ok."""
    i, repo = m["id"], m.get("repo")
    if repo not in cache: cache[repo] = issues(repo, "open", run)
    if cache[repo] is None: return False
    hit = match(cache[repo], i)
    if hit: return _write_issue(c, i, hit["number"], hit.get("title") or "")
    if now - (m.get("sent_at") or 0) / 1000 >= LATE_S and _key(m) not in st["alarmed"] and alarm:
        alarm("CONSOLE-TASK", f"console:{i}", f"console task console:{i} (project {m.get('project')}, repo {repo}) has no issue 30 min "
              f"after it was sent: get the inbox to file it with {marker(i)} in the body")
        st["alarmed"].append(_key(m))
    return True

def tick(now=None, alarm=None, hc=None, run=None, c=None, cfg=None, reg=None, msgs=None):
    """One watchdog pass. -> True when something failed (the caller's backoff counts it); never raises."""
    now = time.time() if now is None else now
    c = c or CM.conf()
    if not c: return False
    cfg, hc, run = R.CFG if cfg is None else cfg, hc or R.hc, run or R.run
    try:
        st, pr = _load(), projects(cfg, reg, c)
        ok = push_projects(c, st, pr, now)
        if msgs is None:
            code, d = CM.http("GET", _u(c, "msgs"), c.get("read_key") or "")
            if code != 200: log(f"messages not read (HTTP {code}); retried next tick"); return True
            msgs = d.get("msgs", [])
        cache, sent = {}, 0
        try:
            for m in msgs:
                if m.get("status") == "queued":
                    if not cfg.get("console_msgs", False):
                        if _key(m) not in st["shadow"]: st["shadow"].append(_key(m)); log(f"shadow (console_msgs = false): console:{m['id']} {m['kind']} not sent")
                    elif sent < MAX_PER_TICK:
                        sent += 1; ok = deliver(m, c, st, pr, cfg.get("main_checkout", str(R.ROOT)), hc, run, now) and ok
                elif m.get("kind") == "task": ok = follow(m, c, st, cache, run, alarm, now) and ok
        finally: _save(st)
        return not ok
    except Exception as e:
        log(f"tick failed: {type(e).__name__}: {e}"); return True

# ---------- the reply ----------
def reply(msg_id, text, c=None):
    """Write the reply to the card (push key, no gh) and send ONE owner push. -> (exit code, message)."""
    c = c or CM.conf()
    if not c: return 1, "no ~/.oren/console.json: nothing written"
    try: SC.require()
    except RuntimeError as e: return 1, str(e)
    t = SC.scrub(re.sub(f"[{_CTRL}]+", "", text or "").strip())
    if not t or len(t) > REPLY_MAX: return 2, f"the reply must be 1-{REPLY_MAX} characters"
    code, d = CM.http("POST", _u(c, "msg-reply"), c["push_key"], {"id": msg_id, "reply": t})
    if code != 200: return 1, f"not written (HTTP {code}): is console:{msg_id} a sent message?"
    if not d.get("changed"): return 0, "the card already shows this reply"
    rang = OP.send("תשובה בקונסולה" + (f"\n{c['link']}" if c.get("link") else ""))
    return 0, "reply on the card" + ("" if rang else " (owner push not sent)")

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try: sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError: pass
    if len(argv) != 3 or argv[0] != "reply" or not argv[1].isdigit():
        print('usage: python tools/runner/console.py reply <id> "<text>"', file=sys.stderr); return 2
    rc, msg = reply(int(argv[1]), argv[2])
    print(msg); return rc

if __name__ == "__main__":
    sys.exit(main())
