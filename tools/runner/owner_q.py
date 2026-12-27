"""#193 One place for owner questions: the pinned GitHub issue 'Questions for the owner' (assigned to the owner, so GitHub mobile notifies him).
Every question from any window (worker, reviewer, intake, remote QUESTION comment, orchestrator) is one comment there:
issue link, the question, options if any, and a hidden key `<!-- owner-q:KEY -->` (no duplicates per window+question).
A question is answered when its comment has a reaction, or a comment `ANSWERED owner-q:KEY ...` exists.
Usage:
  python tools/runner/owner_q.py ask <window|#n> "<question>" --why "<one sentence>" --keep <kind> --title "<=60 chars>" --reco "<recommendation>" --yes "<on yes>" --no "<on no>" [--why-you "..."] [--gates 64,65]   # the orchestrator's own question (prints the url);
                                                                # #3399: --keep = money|secret|privacy|delete|account-click|settings|merge-system|judgment (the KEEP kinds of CLAUDE.md 'Owner load');
                                                                # #5487: while the owner's self-managed rules are on, judgment and merge-system are refused too; --urgent skips the one daily round (and keeps the 10-minute push, #5654);
                                                                # no kind = refused, exit 2, 'not an owner question: the orchestrator decides'; --why says why he is asked (shown on the card with why it is his and what it blocks)
                                                                # #630: --gates = the issues whose owner gate this answer opens
  python tools/runner/owner_q.py ask --repo <project> <window|#n> "<question>" --why "..." --keep <kind> --title ... --reco ... --yes ... --no ...   # #977: the same, in another console project's repo (name from [console.projects] / ~/.oren/console.json)
  python tools/runner/owner_q.py open                           # open questions: key, window, text, url
  python tools/runner/owner_q.py answered <KEY> "<answer>"       # mark answered (after relaying the answer)
  python tools/runner/owner_q.py replace <KEY> "<question>"      # #2589: retire an open card (ANSWERED record) and post a new one for its window, same gates
  python tools/runner/owner_q.py drop <KEY> "<reason>"           # #1117: remove one pending (unposted) question and log why; flush_pending also drops those of closed issues
  python tools/runner/owner_q.py archive [--apply]               # #912: move answered questions older than a month out of the pinned issue (dry-run without --apply)
  python tools/runner/owner_q.py notgate <KEY> "<reason>"       # #3607: mark a card as NOT a gate card (an answer recorded on the wrong card): it counts for no gate; the answer stays as history; unknown key or a merge-ok / approver-reject card = exit 2
  python tools/runner/owner_q.py repair-lost                     # #4790: repost a lost merge-OK answer record from the App's ANSWERED line (the watchdog runs it every tick)
  python tools/runner/owner_q.py gate <#n>                      # #608: the owner's answers for issue n (exit 0 = gate open, 1 = closed)
  python tools/runner/owner_q.py gate '#<n>' --yes              # #5701: open only on a yes, never on a picked option (owner_apply, owner_auto)
  python tools/runner/owner_q.py gate '#<n>' --pr <PR>          # #5429: the merge guard's answer for that PR's current head (exit 0 open, 1 closed, 2 unreadable)
  python tools/runner/owner_q.py gate <project|owner/repo>#<n>  # #977: the same for issue n of another console project's repo
A PR whose issue is owner-gated (an owner question about it exists) never merges while that gate is CLOSED (#636, merge_gate).
#2838, #5701: only an approving answer opens a gate: the owner's latest answer must be a real yes, the card's yes option or (a card without one) a picked option; a no / not now / thumbs-down
and any other free text (unclear) keep it CLOSED, so a question needs no "do not answer" warning.
"""
import atomic_io as AW
import no_lane as NL
import calendar, contextlib, hashlib, json, os, re, shutil, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import runner as R
import model_pins
import creator   # #4315: creator:<name> tag on every issue
import ghcache, ghauth, trust, remote
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper

TITLE = NL.OWNER_Q_TITLE
OWNER = R.REPO.split("/")[0]
STATE = R.RUNS / "owner_q.json"
LOG = R.RUNS / "owner_q.log"      # #1117: drops of pending questions (key, issue, reason)
GH = R.gh             # tests swap in a fake gh
KEY_RE = re.compile(r"<!-- owner-q:([0-9a-f]{12}) -->")
MARK = "<!-- owner_q -->"  # #211: every post of this tool (same GitHub account as the owner) -> never counted as his answer
QUICK_S = 10        # #469: an owner question never waits longer than this on GitHub (a limit -> other identity, else queued); UI only (panel, dashboard)
SLOW_S = 30         # #6319: the budget of a queue pass that starts with a card whose own check did not fit in QUICK_S (a PR with many tasks)
LONG_S = 60         # #912: gate / open reads and answer-record writes wait this long per try (a PC at 100% CPU is slow, not down)
CACHE_TTL = 60      # #912: the #205 comments are read from GitHub at most once per this many seconds (our own writes make it dirty)
CACHE = R.RUNS / "owner_q_comments.json"
ANSWER_RE = re.compile(r"<!-- owner-answer:([0-9a-f]{12}) -->")   # #608: the record qwin.answer writes on the asking issue
CHAT_RE = re.compile(r"<!-- owner-answer:([0-9a-f]{12}) via=inspector-chat -->")   # #803: the chat answer record (never matches ANSWER_RE)
FINAL_RE = re.compile(r"<!-- owner-answer-final:([0-9a-f]{12}) -->")              # #803: written by the watchdog when the chat answer is in force
UNDO_RE = re.compile(r"<!-- owner-answer-undo:([0-9a-f]{12}) -->")                # #803: an undo from before #1360; read only, so an undone answer stays undone
CHAT_STATE = R.RUNS / "qwin_chat.json"                                             # #803: chat-answer state (qwin.py)
STANDING_STATE = R.RUNS / "qwin_standing.json"                                     # #4488: the owner's standing merge approvals for named tasks (qwin.py chat-standing)
GATES_RE = re.compile(r"<!-- gates: ([#\d ,]+) -->")   # #630: the issues this question gates (any window)
ARCH_REACT_RE = re.compile(r"<!-- archived-reaction:([^\s]+?)(?: at=(\S+))? -->")   # #912: written by archive() when the owner had reacted to the moved question
ARCH_TITLE = "Questions for the owner (archive "

# ---------- #977: several repos (console projects) ----------
# One tool, one questions issue per repo. `in_repo(repo)` points every function below at that repo's questions issue, state file and cache;
# without it (or for R.REPO) nothing changes. The projects come from config.toml `[console.projects] name = "owner/repo"` and the owner-private
# ~/.oren/console.json "projects" (same shape); the main repo is always there under `console_project`.
_T = threading.local()
CONSOLE_JSON = Path(os.environ.get("OREN_CONSOLE_JSON") or Path.home() / ".oren" / "console.json")
REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")

def repo_now(): return getattr(_T, "repo", None) or R.REPO

class in_repo:
    """`with in_repo(r):` the owner-question functions of this thread work on repo r (a falsy r = the main repo)."""
    def __init__(self, repo): self.repo = repo
    def __enter__(self): self.prev = getattr(_T, "repo", None); _T.repo = self.repo or None
    def __exit__(self, *a): _T.repo = self.prev

class cache_age:
    """#4959: `with cache_age(s):` a comments() read of this thread with no max_age of its own accepts the cached list up to s seconds old (our own writes still
    make it fresh). Only the chat answer's card lookup uses it (it must not wait on a slow GitHub); the merge gate reads as before."""
    def __init__(self, seconds): self.s = seconds
    def __enter__(self): self.prev = getattr(_T, "age", None); _T.age = self.s
    def __exit__(self, *a): _T.age = self.prev

def console_projects(conf=None):
    """-> {project name: owner/repo}: the main repo first, then config.toml, then console.json (a later entry of the same name wins)."""
    if conf is None:
        try: conf = json.loads(CONSOLE_JSON.read_text(encoding="utf-8"))
        except (OSError, ValueError): conf = {}
    out = {str(R.CFG.get("console_project", "oren")): R.REPO}
    for src in ((R.CFG.get("console") or {}).get("projects"), (conf or {}).get("projects")):
        if isinstance(src, dict): out.update({str(k): v for k, v in src.items() if isinstance(v, str) and REPO_RE.match(v)})
    return out

def repo_of(name):
    """A project name or a configured owner/repo -> the repo; '' = the main repo; None = unknown (never written to)."""
    if not name: return R.REPO
    ps = console_projects()
    return ps[name] if name in ps else name if name in ps.values() else None

def all_repos():
    return list(dict.fromkeys(console_projects().values()))

def _g(gh=None):
    """The gh callable for the current repo: the given one, aimed at repo_now() (issue commands; graphql names its repo itself)."""
    gh, repo = gh or GH, repo_now()
    if repo == R.REPO: return gh
    if _is_real_gh(gh): return lambda *a, **kw: R.run(["gh", *a, "--repo", repo], **kw)
    return lambda *a, **kw: gh(*a, "--repo", repo, **kw)

def _state_path():
    r = repo_now()
    return STATE if r == R.REPO else STATE.with_name(f"{STATE.stem}.{r.replace('/', '__')}{STATE.suffix}")

def _ck(n):
    """Cache / dirty-log key of issue n: bare for the main repo, `owner/repo#n` for another."""
    return str(n) if repo_now() == R.REPO else f"{repo_now()}#{n}"

def key_of(window, question, repo=None):
    """sha1(window|question)[:12]; another repo mixes its name in: sha1(repo|window|question)[:12] (keys unique across repos).
    The main repo keeps the old repo-prefix formula, but #902 now hashes the issue number instead of the window for review-<n>/issue-<n>/intake-<n>/remote-<n>:
    those keys CHANGED (an already answered question still on screen after the deploy may be asked once more); other windows keep their keys."""
    repo = repo_now() if repo is None else repo
    w = issue_ref(window) or window                    # #902: the issue number, not the window: review-5, issue-5 and #5 ask ONE decision
    k = hashlib.sha1((f"{w}|{question.strip()}" if repo == R.REPO else f"{repo}|{w}|{question.strip()}").encode()).hexdigest()[:12]
    return TEST_PREFIX + k[len(TEST_PREFIX):] if is_test_window(window) else k

TEST_PREFIX = "7e57"                                   # #905: a test question key ('test') starts with this; a test window is named test-...
def is_test_window(window): return str(window or "").startswith("test-")
def is_test_key(key): return str(key or "").startswith(TEST_PREFIX)

def issue_ref(window):
    m = re.match(r"(?:issue|review|intake|remote)-(\d+)", window or "") or re.match(r"#(\d+)$", window or "")
    return f"#{m[1]}" if m else ""

def gates_of(b):
    """#630: issue numbers a question comment gates (its hidden `<!-- gates: #64 -->` marker), else []."""
    m = GATES_RE.search(b or "")
    return [int(x) for x in re.findall(r"\d+", m[1])] if m else []

HE = re.compile(r"[א-ת]"); LAT = re.compile(r"[A-Za-z]")
TR_TIMEOUT_S = 15     # #699: a translation never holds a watchdog tick (bound 60 s, #365) longer than this
FALLBACK_HE = "הודעה מהמערכת. הפרטים ב-GitHub:"   # #699: shown instead of English when no Hebrew version exists
TRANSLATE = None      # text -> Hebrew text or None; tests swap in a fake (default: one short call to a cheap model)

def is_hebrew(t):
    return len(HE.findall(t or "")) >= len(LAT.findall(t or ""))

def _claude_hebrew(text):
    """#696: one short plain Hebrew version of an English text (haiku, no tools); None when it fails or under tests."""
    if os.environ.get("OREN_TEST"): return None
    import usage_entities as UE; UE.log_start("owner-q-hebrew", "haiku")   # #1482
    try:
        p = subprocess.run(model_pins.pin([shutil.which("claude") or "claude", "-p", "--model", "haiku", "--no-session-persistence", "--tools", ""]),   # #1329: no tools loaded
                           input="Write this text for a parent in short, plain Hebrew (no nikud). Keep every option, number and #issue as is. "
                                 "Output only the Hebrew text.\n\n" + text, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=TR_TIMEOUT_S, stdin=None, cwd=str(R.ROOT), creationflags=R.no_window())
    except (OSError, subprocess.TimeoutExpired): return None
    out = (p.stdout or "").strip()
    return out if p.returncode == 0 and out and is_hebrew(out) else None

def _bounded(fn, text, secs):
    """#699: fn(text) in a daemon thread, at most `secs` s; a slow or failing translator -> None."""
    box = []
    def run():
        try: box.append(fn(text))
        except Exception: pass
    t = threading.Thread(target=run, daemon=True); t.start(); t.join(secs)
    return box[0] if box and not t.is_alive() else None

ROUND_RE = re.compile(r"\s*<!--\s*round:[a-z-]+(?:\s+min:\d+)?\s*-->")   # #1079: owner_round.marker(); it rides in the question text, never in what is translated or shown

def split_round(question):
    """-> (question without the round marker, the marker or '')."""
    m = ROUND_RE.search(question or "")
    return (ROUND_RE.sub("", question).strip(), m[0].strip()) if m else (question, "")

def _to_translate(question):
    """The English text that needs a Hebrew version, or '' (empty, Hebrew, or a merge-ok question: Hebrew by design, #904)."""
    q = re.sub(r"^QUESTION:\s*", "", split_round(question)[0] or "").strip()
    return "" if not q or is_hebrew(q) or q.startswith("אישור מיזוג") else q

def hebrew_of(question):
    """#696: the question as Hebrew; a Hebrew text stays; None = a Hebrew text or empty. #699: an English text whose translation
    failed or timed out -> the fixed Hebrew fallback line (the caller adds the issue link), never the English.
    A failed translation is not retried: the card keeps FALLBACK_HE."""
    q = _to_translate(question)
    if not q: return None
    return _bounded(TRANSLATE or _claude_hebrew, q, TR_TIMEOUT_S) or FALLBACK_HE

def console_link():
    """#877: the console address (owner-private ~/.oren/console.json) for the pointer line; '' when there is none."""
    try: return json.loads(CONSOLE_JSON.read_text(encoding="utf-8")).get("url", "").rstrip("/")
    except Exception: return ""

def shown_text(question, tail="", he=None, window=""):
    """The question as the owner reads it (Hebrew; the English original folded) -> (text, english original or '')."""
    q = re.sub(r"^QUESTION:\s*", "", question).strip() or ("(מחכה לתשובה) " + (tail.strip().splitlines() or [""])[-1].strip())
    if not he: return q, ""
    ref = issue_ref(window); n = ref[1:] if ref else _state().get("issue", "")
    return (he if he != FALLBACK_HE else f"{FALLBACK_HE} https://github.com/{repo_now()}/issues/{n}"), q

def body(key, window, question, tail="", gates=(), he=None):
    """#877: the #205 comment (public repo): the key, the issue/window, the gates marker and a console pointer. NEVER the question text
    (it goes to the private local store `texts` of the state, and from there to the console D1). A round marker (#1079) moves into the header."""
    question, rnd = split_round(question)
    ref = issue_ref(window)
    head = f"**{ref}**" + (f" (חלון `{window}`)" if window and window != ref else "") if ref else f"חלון `{window}`"
    g = f"<!-- gates: {' '.join(f'#{n}' for n in gates)} -->" if gates else ""
    link = console_link()
    mk = re.search(r"merge-ok PR #\d+ head [0-9a-f]{40}", question or "")          # the machine marker the merge gate reads (merge_ok.MARK_RE): not question text
    return (f"{MARK}<!-- owner-q:{key} -->{g}{rnd}\n{head}\n\n**שאלה:** בקונסולה (הטקסט לא נשמר כאן)" + (f" {link}" if link else "")
            + (f"\n\n{mk[0]}" if mk else "") + "\n\nענה בקונסולה או בדף השאלה, או בתגובת אמוג׳י על ההודעה הזו: אלה נחשבות מיד. תשובה כתובה מועברת על ידי האורקסטרטור. אחרי שהתשובה הועברה: `ANSWERED owner-q:" + key + "`")

def owner_reacted(c):
    """#800: a reaction counts only from the owner login: the reaction group must list its users and the owner must be one.
    #2980: and only a thumbs-up / thumbs-down is an answer (ANSWER_REACTIONS): an EYES / CONFUSED leaves the question card open, like the gate."""
    return any(g.get("content") in ANSWER_REACTIONS and trust.OWNER in {u.get("login") for u in (g.get("users") or {}).get("nodes") or []} for g in c.get("reactionGroups") or [])

ANSWERED_RE = re.compile(r"(?m)^\s*ANSWERED owner-q:([0-9a-f]{12})[ \t]*(.*)$")

def _answer_lines(comments):
    """[(key, text, comment)] of the ANSWERED lines that count: only from the App bot (#800)."""
    return [(k, t.strip(), c) for c in trust.only(comments) if trust.answer_ok(c) for k, t in ANSWERED_RE.findall(c.get("body") or "")]

def answered_keys(comments):
    return {k for k, _t, _c in _answer_lines(comments)} | {m[1] for c in trust.only(comments) if (m := KEY_RE.search(c.get("body") or "")) and owner_reacted(c)}

# #6060: the ANSWERED texts that close a card with no answer of the owner; each writer uses the constant (merge_ok: CLOSED_BY_RUNNER and its `retired:` lines)
REPLACED, NOT_DECISION, AUTO_ANSWER = "replaced by a new card (#2589)", "not an owner decision (#2379), sent to the orchestrator", "No answer in "

def no_answer(text):
    """Pure (#6060): True when the text of an ANSWERED line is no answer of the owner (a bare line proves nothing, #4790)."""
    import merge_ok as MO
    return not text or text.startswith((REPLACED, NOT_DECISION, AUTO_ANSWER, MO.CLOSED_BY_RUNNER, "retired:"))

def owner_answers(comments=()):
    """#6060: {key: when he answered (epoch seconds; 0 = no readable time)} of the cards the owner himself answered: ANSWERED lines, reactions (also of an archived card), the records that
    still wait in the queue and the inspector's local chat record (#2634). The earliest known time: a record can be posted long after he answered."""
    out = {}
    def add(k, t):
        if not out.get(k) or t and t < out[k]: out[k] = t
    for k, t, c in _answer_lines(comments):
        if not no_answer(t): add(k, _iso(c.get("createdAt")))
    for c in trust.only(comments):
        b = c.get("body") or ""; m = KEY_RE.search(b)
        if not m: continue
        if owner_reacted(c): add(m[1], min((_iso(t) for r, t in reaction_times(c).items() if r in ANSWER_REACTIONS), default=0))
        if trust.is_bot(c) and (a := ARCH_REACT_RE.search(b)) and a[1] in ANSWER_REACTIONS: add(m[1], _iso(a[2]))
    for p in _state().get("pending_answers", []):
        t = p.get("text") or ""; r = record_answer(t) or chat_record(t)
        for k in [k for k, x in ANSWERED_RE.findall(t) if not no_answer(x.strip())] + ([r[0]] if r else []): add(k, int(p.get("at") or 0))
    for k, v in local_chat().items():
        if isinstance(v, dict) and v.get("final") and not v.get("undo") and v.get("answer"): add(k, _iso(v.get("at")))
    return out

def _covers(answers, entry):
    """Pure (#6060): True when the owner answered the card of an `added` entry [card key, time added] after the question was on it."""
    return answers.get(entry[0], 0) >= int(entry[1])

def _settle_added(comments=()):
    """#6060: `added` = {key of a question added to a card: [the card's key, time added]}. He answered the card after that: the question is recorded as posted, never asked again.
    He answered before it was added (he never saw it): it leaves the card and is asked normally."""
    s = _state(); added = s.get("added") or {}
    ans = owner_answers(comments) if added else {}
    hit = [k for k, e in added.items() if e[0] in ans and k not in s.get("posted", [])]
    if not hit: return
    s["posted"] = (s.get("posted", []) + [k for k in hit if _covers(ans, added[k])])[-500:]
    s["added"] = {k: e for k, e in added.items() if k not in hit or _covers(ans, e)}; _save(s)

def _pick_mark(text, card):
    """#5701: the hidden mark of an answer record whose meaning only the private card text shows (his pick '2' or 'blue'): a session without that text (cloud) reads it here."""
    k = answer_kind(text, card)
    return "" if k == answer_kind(text) else f"<!-- owner-pick:{k or 'unclear'} -->"

def answer_body(key, text, via="", card=""):
    """#608: the owner's answer as recorded on the asking issue (only qwin.answer writes it): the one thing that counts as him.
    #872: `via` (console|chat-card) is named in the visible line only; the marker, and so the gate, stay the same. #5701: `card` = the card's text (for _pick_mark)."""
    v = f" via {via}" if via else ""
    return f"OWNER ANSWER (question window, owner-q:{key}{v}): {text}\n<!-- owner-answer:{key} -->{_pick_mark(text, card)}"

def chat_answer_body(key, text, quote, card=""):
    """#803: the inspector-chat answer record. Not an `owner-answer` record (ANSWER_RE needs no `via=`): it counts only with the final marker."""
    return f"OWNER ANSWER (inspector chat, owner-q:{key}): {text}\nQuote: {quote}\n<!-- owner-answer:{key} via=inspector-chat -->{_pick_mark(text, card)}"

def chat_record(body):
    """Pure (#803): (key, answer, quote) of an inspector-chat record, else None."""
    m = CHAT_RE.search(body or "")
    a = re.match(r"^OWNER ANSWER \(inspector chat, owner-q:([0-9a-f]{12})\):\s*(.*?)(?:\nQuote:\s*(.*?))?\n?<!-- owner-answer:", (body or "").strip(), re.S)
    if not (m and a and a[1] == m[1]): return None
    return m[1], a[2].strip(), (a[3] or "").strip()

def chat_states(issue_comments):
    """Pure (#803): {key: {'answer', 'final', 'undo', 'at'}} (#2965: 'at' = time of the last chat record) of the bot-written chat records and final markers on one issue, oldest first.
    #1360: 'undo' = a legacy undo marker after the key's last chat record (a newer record clears it)."""
    out, blank = {}, lambda: {"answer": "", "quote": "", "final": False, "undo": False, "at": "", "pick": None}
    for c in trust.bots(issue_comments):
        b = c.get("body") or ""; r = chat_record(b)
        if r: out.setdefault(r[0], blank()).update(answer=r[1], quote=r[2], undo=False, at=c.get("createdAt") or "", pick=pick_of(b))   # #2965: the time the owner answered
        for k in FINAL_RE.findall(b): out.setdefault(k, blank())["final"] = True
        for k in UNDO_RE.findall(b): out.setdefault(k, blank())["undo"] = True
    return {k: v for k, v in out.items() if v["answer"]}

ANSWERED_AT_RE = re.compile(r"\n<!-- answered-at:(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) -->\s*\Z")      # #5685: the last line of a record that was posted late (flush_answers)

def late_text(p):
    """Pure (#5685): the text to post of a queued record `p` ({text, at}): a plain answer record also says when he answered (the queue time), so a late post never looks like a later answer."""
    t = p.get("text") or ""
    if not record_answer(t) or ANSWERED_AT_RE.search(t) or not p.get("at"): return t
    return t + time.strftime("\n<!-- answered-at:%Y-%m-%dT%H:%M:%SZ -->", time.gmtime(p["at"]))

def record_time(c):
    """Pure (#5685): when the owner gave the answer of record comment `c`: its answered-at line when it is earlier than the post, else the time of the post."""
    m, at = ANSWERED_AT_RE.search(c.get("body") or ""), c.get("createdAt")
    return m[1] if m and 0 < _iso(m[1]) and (not _iso(at) or _iso(m[1]) < _iso(at)) else at

def record_answer(body):
    """Pure (#608): (key, answer text) of an owner_q answer record, else None. Free comment text never is one."""
    m = ANSWER_RE.search(body or "")
    a = re.match(r"^OWNER ANSWER \(question window, owner-q:([0-9a-f]{12})(?: via [\w-]+)?\):\s*(.*)", (body or "").strip(), re.S)
    if not (m and a and a[1] == m[1]): return None
    return m[1], ANSWER_RE.sub("", PICK_RE.sub("", ANSWERED_AT_RE.sub("", a[2]))).strip()

PICK_RE = re.compile(r"<!-- owner-answer:[0-9a-f]{12}(?: via=inspector-chat)? --><!-- owner-pick:(yes|choice|no|unclear) -->")

def pick_of(body):
    """Pure (#5701): the kind _pick_mark wrote on an answer record ('' = unclear); None = no mark."""
    m = PICK_RE.search(body or "")
    return None if not m else "" if m[1] == "unclear" else m[1]

def local_chat():
    """#2634: the inspector's local chat-answer record ({key: {answer, final, undo, ...}}), the owner's answer as the watchdog holds it
    even while its GitHub record is still queued (no App token). {} when unreadable."""
    try: d = json.loads(CHAT_STATE.read_text(encoding="utf-8"))
    except Exception: return {}
    return d if isinstance(d, dict) else {}

def local_standing():
    """#4488: the owner's standing merge approvals he gave in the inspector chat ([{issues, quote, at, revoked?}], written only by `qwin.py chat-standing`);
    [] when unreadable (an unreadable record approves nothing)."""
    try: d = json.loads(STANDING_STATE.read_text(encoding="utf-8"))
    except Exception: return []
    return d if isinstance(d, list) else []

ANSWER_REACTIONS = ("THUMBS_UP", "THUMBS_DOWN")     # #2980: any other reaction (EYES, CONFUSED, ...) is not an answer: it neither opens the gate nor changes an earlier yes or no

NOTGATE_RE = re.compile(r"(?m)^\s*NOTGATE owner-q:([0-9a-f]{12})\b")

def notgate_body(key, reason):
    """#3607: the visible record that card `key` is not a gate card (written by the App bot only, like ANSWERED)."""
    return f"NOTGATE owner-q:{key} {reason}".strip() + "\n" + MARK

def is_protected_card(body):
    """#3607: a merge-ok card (machine marker) or an approver-reject card (merge_ok.WHY_REJECTED) is a real gate: NOTGATE never applies to it."""
    import merge_ok as MO
    return bool(MO.MARK_RE.search(body or "") or MO.WHY_REJECTED in (body or ""))

def notgate_keys(question_comments):
    """Pure (#3607): keys of the cards marked not-a-gate by an App-bot NOTGATE record; a merge-ok or approver-reject card is never in it."""
    protected = {m[1] for c in question_comments or [] if (m := KEY_RE.search(c.get("body") or "")) and is_protected_card(c.get("body"))}
    return {k for c in trust.only(question_comments) if trust.answer_ok(c) for k in NOTGATE_RE.findall(c.get("body") or "")} - protected

def gate(n, issue_comments, question_comments, local=None):
    """Pure (#608): the owner's answers to the owner questions about issue n, oldest first (#2965: by the time of each answer, across records,
    chat, local chat and reactions); [] = the owner gate is closed.
    A #n question = asked from #n's window, or one that gates #n (#630, any window).
    Counts only an answer record on issue n with the key of a #n question in the questions issue, or a reaction on that question."""
    return [r[1] for r in answer_rows(n, issue_comments, question_comments, local)]

def answer_rows(n, issue_comments, question_comments, local=None):
    """Pure (#5685, #5701): the rows behind gate(), oldest first: (epoch seconds, 0 = no readable time; answer; its answer_kind, is its card marked `--gates n`)."""
    keys, items = {}, []                              # items: (time, answer as shown, kind, card key) in source order
    kind = lambda k, text, pick=None: answer_kind(text, card_text(k)) if pick is None else pick
    ng = notgate_keys(question_comments)              # #3607: a card marked not-a-gate is no card of any gate
    for c in trust.only(question_comments):
        b = c.get("body") or ""; m = KEY_RE.search(b)
        if m and m[1] not in ng and _card_of(b, n): keys[m[1]] = c   # #630: or it gates #n
    for c in issue_comments or []:                   # #800: an answer record counts only from the App bot (or the owner login before trust_since)
        if not trust.answer_ok(c): continue
        r = record_answer(c.get("body"))
        if r and r[0] in keys: items.append((record_time(c), r[1], kind(r[0], r[1], pick_of(c.get("body"))), r[0]))
    chat = {k: v for k, v in chat_states(issue_comments).items() if k in keys and v["final"]}   # #803/#1360: a chat answer counts with the bot's final marker (written at once, no undo wait)
    extra = []
    for k, v in (local or {}).items():                  # #2634: the local chat record opens the gate at once; the GitHub post may wait for the App token
        if not (k in keys and isinstance(v, dict) and v.get("final") and not v.get("undo") and v.get("answer")): continue
        if k in chat and chat[k]["answer"] == v["answer"]:   # #2965: the same answer posted to GitHub: one answer, timed when the owner gave it (the local record), not when the post landed
            if _iso(v.get("at")): chat[k]["at"] = v["at"]
        else: extra.append((v.get("at"), f"{v['answer']} (inspector chat, local)", kind(k, v["answer"]), k))
    items += [(v.get("at"), f"{v['answer']} (inspector chat)", kind(k, v["answer"], v["pick"]), k) for k, v in chat.items()] + extra
    for k, c in keys.items():
        if trust.is_bot(c) and (m := ARCH_REACT_RE.search(c.get("body") or "")) and m[1] in ANSWER_REACTIONS: items.append((m[2], f"reaction {m[1]}", answer_kind(f"reaction {m[1]}"), k))   # #912: the owner's reaction, copied when the question moved to an archive issue (#2965: with its time)
        times = reaction_times(c)
        items += [(times.get(g.get("content")), f"reaction {g['content']}", answer_kind(f"reaction {g['content']}"), k) for g in c.get("reactionGroups") or [] if g.get("content") in ANSWER_REACTIONS and trust.OWNER in {u.get('login') for u in (g.get('users') or {}).get('nodes') or []}]   # #800: owner login only; #2980: only thumbs-up / thumbs-down are answers
    rows = sorted(((_answer_order(t, kd, i), a, kd, k) for i, (t, a, kd, k) in enumerate(items)), key=lambda x: x[0])
    return [(o[1], a, kd, n in gates_of(keys[k].get("body"))) for o, a, kd, k in rows]

def reaction_times(c):
    """#2965: {content: time of the owner's latest such reaction} on a question comment, from the `reactions` nodes (owner login only); missing = no time read."""
    out = {}
    for r in (c.get("reactions") or {}).get("nodes") or []:
        if isinstance(r, dict) and (r.get("user") or {}).get("login") == trust.OWNER and r.get("createdAt"):
            out[r.get("content")] = max(out.get(r.get("content"), ""), r["createdAt"])
    return out

def _answer_order(t, kind, i):
    """#2965: sort key of one answer: by its time. No readable time: a refusal (#5701: or an unclear answer) sorts last (an answer with no time never opens a gate
    over it), an approving answer keeps its source place as the oldest (it never overrides a timed answer)."""
    e = _iso(t)
    if e: return (1, e, i)
    return (0 if kind in OPENS else 2, 0, i)

YES_RE = re.compile(r"^\s*(1(\W|$)|כן|yes\b)", re.I)
NO_RE = re.compile(r"^\s*(2(\W|$)|לא|no\b)", re.I)

def yes_in(out):
    """Pure (#1381): True only for the `gate` output `OPEN: <answers>` where an answer is a yes and none is a no. A bare reaction is not a yes."""
    if not (out or "").startswith("OPEN: "): return False
    ans = [a.strip() for a in out[6:].splitlines()[0].split(" | ")]
    return any(YES_RE.match(a) for a in ans) and not any(NO_RE.match(a) for a in ans)

REFUSAL_RE = re.compile(r"^\s*(?:\d\)\s*)?(לא\b|עוד לא|no\b|nope\b|not now\b|not yet\b|wait\b|stop\b|hold\b|later\b|אחר כך|reaction (?:THUMBS_DOWN|-1)\b)", re.I)

def refusal(a):
    """Pure (#2838, #2980): True for a 'no' / 'not now' / hold-word ('wait', 'stop', 'nope', 'עוד לא') answer (also a chat answer with its read-back suffix, a thumbs-down reaction). A bare '2)' is not one: it may be a design option."""
    return bool(REFUSAL_RE.match(a or ""))

# #5701: a gate opens on what he clearly said, never on 'anything that is not a no'
REAL_YES_RE = re.compile(r"^\s*(?:yes|yep|yeah|ok|okay|sure|approved?|agreed?|go ahead|do it|reaction (?:THUMBS_UP|\+1)|כן|מאשרת?|מאושר|אשר|בסדר|אוקיי?)\b|^\s*👍", re.I)
# the only words that may follow a yes word: any other word ("ok, reject it", "בסדר, מחר") makes it unclear
YES_WORDS = frozenset("""yes yep yeah ok okay sure approve approved agree agreed go ahead do it please thanks merge this that the pr now all reaction thumbs up
כן מאשר מאשרת מאושר אשר בסדר אוקי אוקיי בבקשה תודה למזג תמזג מיזוג להמשיך תמשיך קדימה את זה הכל""".split())
# an option with one of these is no go-ahead on a card that has no yes option
DECLINE_RE = re.compile(r"\?|n't\b|\b(?:no|not|dont|never|cancel|stop|wait|hold|later|reject|decline|leave|keep|skip|close|drop|postpone|לא|אל ת\w+|בטל|לבטל|ביטול|לעצור|לחכות|אחר כך|לדחות|להשאיר|לדלג|לסגור|לוותר)\b", re.I)
LABEL_RE = re.compile(r"^(?:(?:option|אפשרות)\s+)?\(?([1-9A-Ha-hא-ט])(?:\s*[).:]\s*(.*))?$", re.S)      # '2', '2) blue', 'option 2'
OPENS = ("yes", "choice")

def real_yes(t):
    """Pure (#5701): a yes word followed only by YES_WORDS, a number or a diff code (wording_gate)."""
    return bool(REAL_YES_RE.match(t)) and "?" not in t and all(w in YES_WORDS or re.fullmatch(r"\d+|[0-9a-f]{7,40}", w) for w in re.findall(r"[^\W_]+", t.lower()))

def answer_kind(answer, card=""):
    """Pure (#5701): what one answer means for a gate: 'yes' (a real yes, or the card's yes option), 'choice' (an option of a card that has no yes option, e.g. a colour),
    'no' (a refusal, or another option than the yes option), '' = unclear (any other free text, or a declining option of a card without a yes option). `card` = the card's text ('' = not known here: only a real yes or a refusal is clear)."""
    a = re.sub(r" \(inspector chat(?:, local)?\)$", "", answer or "").replace("\u2019", "'").strip()
    opts, m = card_options(card), LABEL_RE.match(a)
    plain = lambda t: " ".join(re.sub(r"[(\[]?(?:מומלץ|recommended)[)\]]?", " ", t.replace("\u2019", "'"), flags=re.I).split()).strip(" ,;.").lower()
    i, rest = (("123456789".find(m[1]) if m[1].isdigit() else max("abcdefgh".find(m[1].lower()), "אבגדהוזחט".find(m[1]))), (m[2] or "").strip()) if m else (-1, "")
    named = opts[i] if 0 <= i < len(opts) else None                      # the option his number names
    opt = named if named and (not rest or plain(rest) == plain(named)) else next((o for o in opts if plain(o) == plain(a)), None)
    if opt:
        if REAL_YES_RE.match(opt): return "yes"
        if refusal(opt) or any(REAL_YES_RE.match(o) for o in opts): return "no"
        return "" if DECLINE_RE.search(opt.replace("\u2019", "'")) else "choice"
    if refusal(a): return "no"
    if named and not REAL_YES_RE.match(named): return ""                 # '2) yes' where option 2 is something else
    return "yes" if real_yes(rest or a) else ""

def card_options(card):
    """The options of a card's text as the console shows them (qwin.headline), [] when there are none."""
    if not card: return []
    import qwin; return qwin.headline({"text": card})[1]

def card_text(key, shown=""):
    """#5701: the private text of card `key` (the local store, else what the answer channels kept, else `shown`); '' = not on this machine, or a card that holds more than one question
    (#5721: no option of the first answers them all)."""
    s = _state()
    if (s.get("more") or {}).get(key): return ""
    if t := ((s.get("texts") or {}).get(key) or {}).get("text"): return t
    for f in (R.RUNS / "qwin.json", CHAT_STATE):
        try: t = (json.loads(f.read_text(encoding="utf-8")).get(key) or {}).get("text")
        except Exception: continue
        if t: return t
    return shown

def verdict(n, issue_comments, question_comments, local=None, yes_only=False):
    """#2838, #5701: the owner's LATEST answer decides: 'open' (a yes, or a pick on a choice card), 'closed' (a no, or an unclear answer), '' = no deciding answer.
    An unclear answer to an ordinary question about #n (no `--gates n`, e.g. where a file is) decides nothing. `yes_only`: a pick decides nothing either (owner_apply, owner_auto)."""
    k = deciding(answer_rows(n, issue_comments, question_comments, local), yes_only)
    return "" if k is None else "open" if k in OPENS else "closed"

def deciding(rows, yes_only=False):
    """Pure (#5701): the answer_kind of the answer that decides (verdict) among answer_rows; None = none does."""
    return next((k for _t, _a, k, gated in reversed(rows) if (k or gated) and not (yes_only and k == "choice")), None)

def _own_cards(n, question_comments):
    """Pure (#6060): the question comments without the plain questions about n (asked from its window, no `--gates n`, not the reviewer's own, #2114). NOTGATE and ANSWERED lines stay.
    An answer to a plain question never opens a gate card."""
    plain = lambda b: KEY_RE.search(b) and _card_of(b, n) and n not in gates_of(b) and f"`review-{n}`" not in b
    return [c for c in question_comments if not plain(c.get("body") or "")]

def held_by_card(n, question_comments):
    """Pure (#6060): a `--gates n` card about the task exists (no merge-OK card: that is per PR head; no reviewer question; no NOTGATE card)."""
    import merge_ok as MO
    ng = notgate_keys(question_comments)
    return any((m := KEY_RE.search(b := c.get("body") or "")) and m[1] not in ng and n in gates_of(b) and f"`review-{n}`" not in b and not MO.MARK_RE.search(b) for c in trust.only(question_comments))

def gate_child_cmd(n):
    return [sys.executable, str(HERE / "owner_q.py"), "gate", f"#{n}"]

def yes_gate(n):
    """#1381: the one gate for irreversible owner-approved tools (move_to_data): open only on a real yes for issue n, not on any answer.
    #1679: the child is read as UTF-8 (a Hebrew answer is not decodable in cp1255); a read failure is printed and raises GateUnreadable, never a silent CLOSED."""
    try:
        r = subprocess.run(gate_child_cmd(n), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}, creationflags=R.no_window())
    except Exception as e:
        raise GateUnreadable(f"gate could not be read: {type(e).__name__}: {e}")
    if not (r.stdout or "").startswith(("OPEN", "CLOSED")):      # the child answers OPEN:/CLOSED: (exit 1 = closed); anything else = unreadable
        raise GateUnreadable(f"gate could not be read: child exit {r.returncode}: {(getattr(r, 'stderr', '') or r.stdout or '').strip()[-300:]}")
    return yes_in(r.stdout)

class GateUnreadable(Exception):
    """#1679: the gate child failed or could not be decoded: callers say 'could not be read', never 'CLOSED'."""

def merge_state(n, issue_comments, question_comments, local=None, approver_ok=False, pr=None, head=None, no_owner_ok=False):
    """Pure (#636): the owner gate as the merge sees it -> 'none' (no owner question about #n: not owner-gated), 'open', 'closed',
    or 'error' (unreadable: the caller refuses). #739: only a question marked `--gates n` counts for the none/gated decision; a plain worker question (access, how-to) does not.
    Once gated, an answer to ANY card of the gate opens it, also to the reviewer's own question with only the **#n** header (#2114); a plain question about #n (no `--gates n`) never opens it (#6060, `_own_cards`),
    but a later 'no' to it still closes. His latest answer decides (verdict, #5701). The reviewer's PURPLE question (window review-<n>) is no merge gate:
    'hold' parks the issue anyway, 'merge-safe' merges by design."""
    if issue_comments is None or question_comments is None: return "error"
    ng = notgate_keys(question_comments)               # #3607
    gq = [c for c in question_comments if (m := KEY_RE.search(c.get("body") or "")) and m[1] not in ng and n in gates_of(c.get("body"))]   # #739: only a question marked as a gate (--gates n) gates the merge; a plain worker question never does
    qs = [c for c in gq if f"`review-{n}`" not in (c.get("body") or "")]
    if not qs: return "none"
    if no_owner_ok and pr is not None and head:     # #5428: the head needs no owner OK (no owner label): a merge card the runner retired for an older head, never answered, is no gate
        kept = _drop_retired_cards(n, pr, head, qs, issue_comments, question_comments, local)
        if len(kept) < len(qs):
            ans = verdict(n, issue_comments, question_comments, local)
            if not kept and not ans: return "none"
            own_v = verdict(n, issue_comments, _own_cards(n, question_comments), local)
            return "open" if ans == "open" and (own_v == "open" or not kept and not own_v) else "closed"
    if approver_ok and pr is not None and head:     # #3520: the Opus approver approved the current head: an unanswered merge-OK card of the SAME PR and an OLDER head (not carried forward to this head) is no gate; the current head's card, a no, or any other open owner question still is
        import merge_ok as MO
        # #3768: a merge card the runner retired (ANSWERED `retired:` / closed as stale; never an owner answer) is no open gate card: the approver decides. A card the owner answered (a 'no') is not dropped.
        qs = [c for c in qs if not (MO.MARK_RE.search(c.get("body") or "") and MO.closed_stale(c, question_comments) and not gate(n, issue_comments, [c], local))]
        keep = MO.chain(pr, head, MO.carry_map())
        def _old(c):
            m = MO.MARK_RE.search(c.get("body") or "")
            if m and m[1] != str(pr): return True       # #4901: a merge-OK card of ANOTHER PR (a sibling under the same parent issue) is no gate for this PR; the approver's approval of this head decides
            return bool(m) and m[2] != head and m[2] not in keep
        other = [c for c in qs if not _old(c)]
        ans = verdict(n, issue_comments, question_comments, local)
        if not other and not ans: return "none"
        if other and verdict(n, issue_comments, other, local) != "open": return "closed"
        if verdict(n, issue_comments, _own_cards(n, question_comments), local) == "closed": return "closed"      # #6060: a plain yes never opens over his refusal
        return "closed" if ans == "closed" else "open"
    # #2096: an answer to ANY question of this gate (the reviewer's own too) opens it; a duplicate closed by an ANSWERED marker alone keeps nothing closed
    # #2114: the answer may sit on the reviewer's question with only the '**#n**' header (no gates marker); #6060: never on another plain question (_own_cards)
    both = (question_comments, _own_cards(n, question_comments))
    return "open" if all(verdict(n, issue_comments, q, local) == "open" for q in both) else "closed"     # #2838: a 'no' / 'not now' keeps the held work held; #5701: so does an unclear answer

def _drop_retired_cards(n, pr, head, cards, issue_comments, question_comments, local):
    """#5428: -> the cards that still gate. An answer noted only locally (merge_ok.noted) keeps its card too.
    Dropped: a merge-OK card retired by an App-bot line (trust.answer_ok, #3913), never answered by him, of an older head of `pr` (not carried forward to
    `head`) or of another PR (#4901)."""
    import merge_ok as MO
    if not _read_state()[1]: return cards      # #5559: a locally noted 'no' may be in the unreadable state file: every card is kept
    keep, bot_lines = MO.chain(pr, head, MO.carry_map()), [c for c in question_comments if trust.answer_ok(c)]
    kept = []
    for c in cards:
        mk = MO.mark_of(c.get("body")); key = KEY_RE.search(c.get("body"))[1]
        if not mk or (mk[0] == int(pr) and mk[1] in keep): kept.append(c); continue
        if (gate(n, issue_comments, [c], local) or MO.noted(*mk) or owner_reacted(c) or answered_elsewhere(key) or key in (local or {}) or MO.owner_answered_line(key, question_comments)
                or not MO.closed_stale(c, bot_lines)): kept.append(c)
    return kept

GATE_TRIES = (LONG_S, LONG_S, LONG_S)               # #908/#912: a read that times out (PC at 100% CPU) is retried, 3 tries, never quick()
RL_WAITS, RL_CAP = 2, 300                          # #911: waits for a rate-limit reset per try, longest single wait (s)
GATE_BACKOFF = (5, 15)                              # seconds to wait before retry 2 and 3

def _gate_read(n, secs):
    prev, _T.focus = getattr(_T, "focus", None), int(n)     # #5312: the cards of n are never taken from an older read
    try:
        with ghcache.quick(secs):
            qcs = question_comments()
            ics = comments(n) if qcs is not None else None
    finally: _T.focus = prev
    return ics, qcs

def gate_read(n, tries=None, backoff=None, sleep=time.sleep):
    """#908: (issue comments, question comments) of issue n; a failed read is retried with a longer timeout and backoff. (None, ...) = still unreadable."""
    tries, backoff = tries or GATE_TRIES, GATE_BACKOFF if backoff is None else backoff
    wait = ghcache.waiting_allowed() and not ghcache.tick_cap()     # #4745: a watchdog tick (answers_tick's retire pass) never sleeps either: it slept 5+15 s backoff and reset waits per unreadable card
    if not wait: tries = tries[:1]                            # #911: a runner pass holds pass.lock: one try, no waits, no backoff; the next pass reads again
    for i, secs in enumerate(tries):
        ics, qcs = _gate_read(n, secs)
        if ics is not None and qcs is not None: break
        for _ in range(RL_WAITS if wait else 0):              # #911: rate limited -> wait for the reset, read again (never an error while a reset is near)
            w = ghcache.reset_wait()
            if not w: break
            sleep(min(w, RL_CAP))
            ics, qcs = _gate_read(n, secs)
            if ics is not None and qcs is not None: return ics, qcs
        if i + 1 < len(tries): sleep(backoff[min(i, len(backoff) - 1)] if backoff else 0)
    return ics, qcs

def merge_gate(n, approver_ok=False, pr=None, head=None, no_owner_ok=False, **kw):
    """#636: merge_state of issue n read from GitHub (the questions issue + issue n). #908: reads retried before 'error'."""
    ics, qcs = gate_read(n, **kw)
    return merge_state(n, ics, qcs, local_chat(), approver_ok=approver_ok, pr=pr, head=head, no_owner_ok=no_owner_ok)

def gate_no_owner_ok(n, pr, head):
    """#5428: merge_gate without the retired merge cards of older heads. Tests swap this."""
    return merge_gate(n, pr=pr, head=head, no_owner_ok=True)

def plain_gate(pr, head, gate_of):
    """#5428: the merge guard's gate check for a head that needs no owner OK: `gate_of(n)` (runner.GATE); only a 'closed' one is read again."""
    def check(n):
        st = gate_of(n)
        return gate_no_owner_ok(n, pr, head) if st == "closed" and head else st
    return check

def carry_first(pr, head, issues):
    """#5559: a head moved by a session's own merge of main has no recorded carry yet: try the auto-carry (#3596) before the reject check and the card drop,
    so an approver REJECT of the older head is seen. An unreadable read carries nothing (the gate read after it refuses as unreadable)."""
    import merge_ok as MO
    if not head or not issues or f"{pr}:{head}" in MO.carry_map(): return
    runs = R._approver_mark(pr, head, issues).parent.glob("approver_*")      # only an approver that ran on an older head can have a REJECT to miss: else no read
    if not any(re.fullmatch(r"approver_(lost_|rcarry_)?[0-9a-f]{12}", f.name) and not f.name.endswith(head[:12]) for f in runs): return
    _ics, qcs = gate_read(issues[0])
    if qcs: MO.auto_carry_live(pr, head, qcs)

def waiting_card(n, pr, head):
    """#5429: the key of the unanswered card the gate of #n waits for on this head (the head's merge card, else another gated question); '' = none / unreadable."""
    try:
        import merge_ok as MO
        ics, qcs = gate_read(n, tries=(LONG_S,))
        if ics is None or qcs is None: return ""
        ng, local = notgate_keys(qcs), local_chat()
        gated = [c for c in qcs if (m := KEY_RE.search(c.get("body") or "")) and m[1] not in ng and n in gates_of(c.get("body"))]
        cards = MO.cards_of(pr, head, gated, MO.carry_map())[::-1] + [c for c in gated[::-1] if not MO.MARK_RE.search(c.get("body"))]
        return next((KEY_RE.search(c["body"])[1] for c in cards if not gate(n, ics, [c], local)), "")
    except Exception as e: _log(f"waiting_card #{n}: {type(e).__name__}: {e}"); return ""

def plain_reject_why(pr, head, issues):
    """#5428: the refusal when the approver rejected this head (or one it was carried from) and the owner's own yes is not open; '' otherwise."""
    import merge_ok as MO
    for h in MO.chain(pr, head, MO.carry_map()) if head else []:
        if why := R.approver_head_rejected_why(pr, h, issues): return "" if R.MERGE_OK(pr, head, issues) == "open" else why
    return ""

def open_questions(comments):
    """Pure: unanswered question comments, oldest first -> [{key, window, text, en, url}]. en = the English original (the body() fold), else ''."""
    done, out = answered_keys(comments), []
    for c in trust.only(comments):
        b = c.get("body") or ""
        m = KEY_RE.search(b)
        if not m or m[1] in done or b.lstrip().startswith("ANSWERED") or is_test_key(m[1]): continue   # #905: a test key is never open
        q = re.search(r"\*\*שאלה:\*\*\s*(.*?)(?=\n\n- |\n\n<details>|\n\nענה |\Z)", b, re.S); w = re.search(r"\*\*(#\d+)\*\*|חלון `([^`]+)`", b)
        src = re.search(r"חלון `([^`]+)`", b)                       # #220: the asking window (remote-<n> gets its answer sent)
        window = (w[1] or w[2]) if w else ""
        en = re.search(r"<details><summary>English original</summary>\s*(.*?)\s*</details>", b, re.S)   # #1233: the factory board shows this line
        mk = re.search(r"merge-ok PR #(\d+) head ([0-9a-f]{40})", b)           # #3553 the machine marker of a merge-OK card (exact PR and head), so the Dot route binds a yes to it
        out.append({"key": m[1], "window": window, "source": src[1] if src else window, **({"mark": [int(mk[1]), mk[2]]} if mk else {}),
                    "text": q[1].strip() if q else "", "round": (ROUND_RE.search(b) or [""])[0].strip(), "en": en[1].strip() if en else "", "gates": gates_of(b), "url": c.get("url", ""), "at": c.get("createdAt", "")})
    return out

# ---------- GitHub side ----------
_SEEN_BAD = set()                      # #3278: (path, sha) of unreadable state files already alarmed in this process; cleared by a good read

def state_alarm(msg):
    """#3278: one alarm to the inspector through alerts.py (INSPECTOR_ONLY, the route the file already uses). Tests swap this."""
    import alerts
    try: alerts.raise_alarm("owner-q-state-unreadable", "owner_q", msg)
    except Exception as e: _log(f"alarm failed: {type(e).__name__}: {e}")

LOCK_TRIES = 5                          # #3613: a transient Windows lock (two writers, antivirus, sync) on the state file: a load makes 5 tries, 0.2-1 s apart (a save: atomic_io.replace)
def _retry_sleep(secs): time.sleep(secs)    # tests swap this

def _retry_perm(fn):
    """#3613: fn() with up to LOCK_TRIES tries on PermissionError; the last error is raised. Other errors are not retried."""
    for i in range(LOCK_TRIES):
        try: return fn()
        except PermissionError:
            if i == LOCK_TRIES - 1: raise
            _retry_sleep(min(1.0, 0.2 * (i + 1)))      # 0.2, 0.4, 0.6, 0.8 s

class _Unloaded(dict):
    """#3613: the empty state of a failed load. _save refuses it, even when the lock has ended by then."""

def _read_state():
    """-> (state, ok). A missing file is a normal first start (empty state, ok). An unreadable one (bad JSON, partial file, OSError) is not ok:
    its bytes are copied aside once and one alarm goes out (#3278)."""
    path = _state_path(); empty = {"issue": 0, "posted": []}
    try:
        s = json.loads(_retry_perm(lambda: path.read_text(encoding="utf-8")))   # #3613: retried, one alarm only after the last try
        _SEEN_BAD.difference_update([k for k in _SEEN_BAD if k[0] == str(path)])   # #3613: readable again: a later failure is a new one and alarms again
        return s, True
    except FileNotFoundError: return empty, True
    except Exception as e:
        try: raw = path.read_bytes()
        except Exception: raw = None
        key = (str(path), hashlib.sha1(raw or b"").hexdigest()[:12])
        if key not in _SEEN_BAD:                                   # once per file content, not once per call
            _SEEN_BAD.add(key)
            aside = path.with_name(f"{path.name}.unreadable-{key[1]}")
            if not aside.exists():                                 # also once across processes: the copy is the memory
                if raw is not None:
                    try: aside.write_bytes(raw)
                    except Exception as ce: _log(f"state copy aside failed: {type(ce).__name__}: {ce}")
                state_alarm(f"owner_q state file {path.name} is unreadable ({type(e).__name__}); it is left untouched"
                            + (f", a copy is kept as {aside.name}" if raw is not None else "") + ". Saves are blocked until it is fixed.")
        return _Unloaded(empty), False

def _state():
    return _read_state()[0]

def _save(s):
    """#3278: temp file in the same folder, then os.replace; never overwrites a state file that cannot be read, nor saves the state of a failed load (no empty state replaces the real one)."""
    R.RUNS.mkdir(parents=True, exist_ok=True)
    path = _state_path()
    if isinstance(s, _Unloaded) or not _read_state()[1]: return
    AW.sweep(path)                                           # #3379: old temp files of this helper (> 1 h)
    tmp = AW.tmp_name(path)                                  # #4587: per process AND thread: answers_tick now saves beside the main loop
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(s)); f.flush(); os.fsync(f.fileno())
        try: AW.replace(tmp, path, sleep=_retry_sleep)                       # #3613: retried (atomic_io.REPLACE_WAITS); the old file stays whole while it fails
        except PermissionError as e:
            state_alarm(f"owner_q state file {path.name} could not be saved after {AW.TRIES} tries ({type(e).__name__}); the old file is untouched. Saves are failing until the lock goes.")
            raise
    finally:
        with contextlib.suppress(OSError): tmp.unlink()

def find_issue(gh=None):
    """Number of the open 'Questions for the owner' issue; created (assigned to the owner, pinned) when missing. 0 if gh fails."""
    global LAST_WHY
    gh = _g(gh)
    s = _state()
    if s.get("issue"): return s["issue"]
    rc, out = gh("issue", "list", "--state", "open", "--search", f'"{TITLE}" in:title', "--json", "number,title")
    if rc:
        LAST_WHY = ghcache.short_error(out)
        return 0
    n = next((i["number"] for i in json.loads(out or "[]") if i["title"] == TITLE), 0)
    if not n:
        gh("label", "create", creator.label("owner"), "--color", "ededed", "--force"); gh("label", "create", NL.MAILBOX, "--color", "ededed", "--force")
        rc, out = gh("issue", "create", "--title", TITLE, "--assignee", OWNER, "--label", NL.MAILBOX + "," + creator.label("owner"), "--body",
                     "כל שאלה שמחכה לך מופיעה כאן כתגובה (מכל חלון). ענה בתגובה; האורקסטרטור מעביר את התשובה.\n\n"
                     "(#193: the runner ignores this issue: a pinned mailbox, label `standing` (#5068).)")
        m = re.search(r"/issues/(\d+)", out or "")
        if rc or not m:
            LAST_WHY = ghcache.short_error(out if rc else "no issue URL returned")
            return 0
        n = int(m[1])
        gh("issue", "pin", str(n))
    s["issue"] = n; _save(s)
    return n

_CQ_HEAD = "query($o:String!,$r:String!,$n:Int!,$c:String){repository(owner:$o,name:$r){issue(number:$n){comments(first:100,after:$c){totalCount pageInfo{hasNextPage endCursor} nodes{id body createdAt url author{login}"
_CQ_TAIL = "}}}} rateLimit{cost}}"
_REACTIONS = " reactionGroups{content users(first:20){totalCount nodes{login}}} reactions(first:30){nodes{content createdAt user{login}}}"
_CQ = _CQ_HEAD + _REACTIONS + _CQ_TAIL    # the pinned questions issue: the owner's thumbs-up is read from it (~9 points a page)
_CQ_PLAIN = _CQ_HEAD + _CQ_TAIL                                                                    # #911: every other issue is read for its answer records only (~1 point a page)
MAX_PAGES = 30
_CARD_NODES = "... on IssueComment{id body createdAt url author{login}" + _REACTIONS + "}"   # #5312: old cards read again by node id, in the same query as the last page
IDS_PER_QUERY = 100                                  # GitHub's cap of nodes(ids:)

def _with_cards(q, ids):
    return q.replace(" rateLimit{cost}}", " cards: nodes(ids:" + json.dumps(ids) + "){" + _CARD_NODES + "} rateLimit{cost}}") if ids else q

def _card_of(body, n):
    """The one rule for 'this question card is about issue n' (gate() and the #5312 refresh): asked from #n's window, or it gates #n (#630)."""
    return bool(re.search(rf"\*\*#{n}\*\*", body) or n in gates_of(body))

def _refresh_ids(cards, focus):
    """Pure (#5312): node ids of the cached cards to read again: every card of the gated issue `focus` (answered or not: a reaction changes without a new
    comment) and the open cards. A gate read stays in one query: the open cards only fill what the focus cards leave."""
    done = answered_keys(cards); mine, open_ = [], []
    for c in cards:
        b = c.get("body") or ""; m = KEY_RE.search(b)
        if not m: continue
        if focus is not None and _card_of(b, focus): mine.append(c["id"])
        elif m[1] not in done: open_.append(c["id"])
    return open_ if focus is None else mine + open_[:max(0, IDS_PER_QUERY - len(mine))]

def _stale_for(n, focus):
    """#5312: True when the cached list of issue n holds a card of issue `focus` that the last incremental read did not read again (never a gate answer)."""
    if focus is None: return False
    e = _cache_load().get(_ck(n)) or {}
    old = set(e.get("stale") or [])
    return bool(old) and any(c.get("id") in old and _card_of(c.get("body") or "", focus) for c in e["comments"])

def _api(*args):
    return R.run(["gh", *args])        # args start with "api"

_PARSED, _PARSED_LOCK = {"key": None, "c": {}}, threading.Lock()

def _cache_load():
    """The comment cache {issue key: {ts, comments}}. #4587: parsed once per file version (path, mtime, size, inode), not once per read: one retire
    pass asks it hundreds of times (every card reads each gated issue, the questions issue and its archives) and the file is several MB.
    -> a shallow copy (_store and touch add and pop keys)."""
    try: s = CACHE.stat()
    except OSError: return {}
    key = (str(CACHE), s.st_mtime_ns, s.st_size, s.st_ino)
    with _PARSED_LOCK:
        if _PARSED["key"] != key:
            try: c = json.loads(CACHE.read_text(encoding="utf-8"))
            except Exception: return {}                  # a failed parse is not kept
            _PARSED["key"], _PARSED["c"] = key, c
        return dict(_PARSED["c"])

def _cache_save(c):
    """A new file each time (atomic replace): no reader sees half a file, and the new inode makes _cache_load parse it."""
    AW.write_text(CACHE, json.dumps(c), retries=4)     # #726: Windows refuses the replace while a reader holds the file

def _cached(n, now=None, ttl=None):
    """#912: the cached comments of issue n when younger than CACHE_TTL (#4587: or `ttl`, a reader that can live with older) and no write of ours touched n since; else None."""
    now = time.time() if now is None else now; ttl = CACHE_TTL if ttl is None else ttl
    if CACHE_TTL <= 0: return None
    e = _fresh_entry(n, now, ttl)
    return list(e["comments"]) if e else None       # the caller's own list (the parsed cache is shared)

def _fresh_entry(n, now, max_age):
    """#4870: the one cache-entry check (_cached and _unchanged): issue n's entry when under `max_age` s old and no write of ours touched n since; else None."""
    e = _cache_load().get(_ck(n))
    if not e or not (0 <= now - e["ts"] < max_age) or {_ck(n), "*"} & ghcache._dirty_since(e["ts"]): return None
    return e

def _store(n, cs, now=None, **extra):
    """extra (#5312): bounds = [[comments read, cursor after them], ...], stale = ids of cards not read again. ts=0 = a base for the next read, never a hit."""
    c = _cache_load(); ts = time.time() if now is None else now
    c[_ck(n)] = {"ts": int(ts * 1000) / 1000, "comments": cs, **extra}        # ms floor: the dirty log has 3 decimals
    try: R.RUNS.mkdir(parents=True, exist_ok=True); _cache_save(c)
    except OSError: pass

def touch(n, drop=False):
    """#912: our own write to issue n (post, answer record, ANSWERED line, archive move): the next read of n is fresh (also in other processes).
    #5312: a paged questions list is kept as the base of that read (only what changed is asked for); drop=True forgets it (archive: a full read)."""
    ghcache.mark_dirty(_ck(n))
    c = _cache_load()
    e = c.pop(_ck(n), None)
    if e is not None:
        if e.get("bounds") and not drop: c[_ck(n)] = {**e, "ts": 0}
        try: _cache_save(c)
        except OSError: pass

def _is_real_gh(f):
    """#1329: the runner's gh wrapper (it appends --repo): R.gh itself or a copy of it (reloaded module); a test fake is not."""
    try: return f is R.gh or (f.__name__ == "gh" and f.__code__.co_filename == R.gh.__code__.co_filename)
    except AttributeError: return False

READ_SLEEP = lambda s: time.sleep(s)                 # #2127: tests set it to a no-op (the 1 s + 2 s retry waits cost ~70 s in test_owner_q)
READ_TRIES = 3                                       # #2093: a failed GraphQL read is tried again before comments() gives up

def _read_retry(call, args, tries=None):
    """#2093: call('api', *args) up to READ_TRIES times with a short sleep; each failure logs the gh return code and the first line of stderr once. -> (rc, text) of the last try."""
    tries = 1 if ghcache.tick_cap() else (tries or READ_TRIES)      # #3632: inside a watchdog tick one try, no 1 s + 2 s sleeps (the next loop retries)
    for i in range(tries):
        rc, txt = call("api", *args)
        if not rc or not_an_issue(txt): return rc, txt       # #4974: no issue of that number: asking again cannot help
        first = (str(txt or "").strip().splitlines() or [""])[0][:200]
        num = next((m[1] for a in args if (m := re.search(r"(?:^n=|/pulls/)(\d+)$", str(a)))), "?")
        try: print(f"owner_q: gh read failed of #{num} (try {i + 1}/{tries}) rc={rc}: {first}", file=sys.stderr)
        except Exception: pass
        if i < tries - 1:
            if not ghcache.waiting_allowed(): break      # #911 (note of PR #2099): a runner pass holds pass.lock, no retry sleeps (as gate_read); the next pass reads again
            left = ghcache.quick_left()                  # inside a quick() budget (post, ask): no sleeping past it, the queue retries later
            if left is not None and left <= 1 + i: break
            READ_SLEEP(1 + i)
    return rc, txt

LAST_WHY = ""                                        # #2095: reason of the last failed comments() read ('' = none)

def not_an_issue(txt):
    """Pure (#4974): True when a failed GraphQL read says the repository exists but NO ISSUE has that number (data.repository.issue is null with a NOT_FOUND on that path):
    a PR number (a PR body's 'fixed #4586' names PRs), or a deleted or unknown number (_is_pull_request tells them apart). A missing repository, a rate limit or garbage is False.
    #4956: the real text is the JSON answer followed by gh's own error line (R.run returns stdout + stderr); only the line of that same error may follow."""
    try:
        text = (txt or "").strip()
        d, end = json.JSONDecoder().raw_decode(text)
        errs = d.get("errors") or []
        return isinstance(d.get("data", {}).get("repository"), dict) and d["data"]["repository"].get("issue", 1) is None and bool(errs) \
            and all(e.get("type") == "NOT_FOUND" and list(e.get("path") or []) == ["repository", "issue"] for e in errs) \
            and text[end:].strip() in ("", *(f"gh: {e.get('message')}" for e in errs))
    except (ValueError, AttributeError, TypeError): return False

def _is_pull_request(n, call):
    """#4956: the second read before a number that is no issue counts as 'no owner gate': True only when GitHub says #n is a pull request
    (an unknown or deleted number, or a failed read, is False: the gate stays unreadable)."""
    with ghcache.gate_read():
        rc, txt = _read_retry(call, [f"repos/{repo_now()}/pulls/{int(n)}"])
    try: return not rc and json.JSONDecoder().raw_decode((txt or "").strip())[0].get("number") == int(n)
    except (ValueError, AttributeError, TypeError): return False

def _read_why(n, txt):
    """#4956: the reason of a failed read, one line, naming the number. At the end: readers match the start (console_mirror 'skipped:')."""
    return f"{' '.join((txt or '').split())[:180]} (#{int(n)})"

def _is_question_issue(n):
    s = _state()
    return n == s.get("issue") or n in (s.get("archives") or [])

def comments(n, gh=None, max_age=None):
    """All comments of issue n, oldest first, with author login, url and the reacting users (`gh issue view --json comments` has no
    reaction logins, so every owner thumbs-up was invisible). GraphQL, first:100 + after-cursor loop. None when unreadable.
    A test fake gh is called as gh('api', 'graphql', ...); the real one runs plain `gh api`.
    #911: reaction users are fetched only for the pinned questions issue (gate() and the archive read reactions of question comments only;
    an archived question carries its reaction as a marker): a read of any other issue costs ~1 point instead of ~9 per page.
    #2095: the reason of a failed read (e.g. the budget guard's 'retry in N s') is left in LAST_WHY (#4267: the one way, no `why` list); the pinned questions issue and its
    archives are exempt from slow mode (the merge-path rule: only the critical rule stops them).
    #4587: `max_age` (s) = this reader accepts the cached list up to that old (default CACHE_TTL); our own writes still make it fresh. The one cache for every reader."""
    global LAST_WHY
    LAST_WHY = ""
    if max_age is None: max_age = getattr(_PASS, "s", None) or getattr(_T, "age", None)      # #4959: or the chat answer's cache_age; #4745: inside a watch_pass (answers_tick, retire_merge_ok; this thread only) one read per issue serves every card (our own writes still make it fresh)
    hit = _cached(n) if max_age is None else _cached(n, ttl=max_age)
    w = ghcache.reset_wait() if ghcache.tick_cap() else 0      # #4870: checked once, first, so the shared updated-issues search (GraphQL) is not spent while limited
    limited = w > 0
    if hit is None and not limited and getattr(_PASS, "s", None) and n != _state().get("issue"): hit = _unchanged(n)   # #4745 fix round: an older list still exact (the issue did not change since); fix round 3: an archive issue too (its cards carry their reaction as a marker), only the pinned questions issue is read live
    focus = getattr(_T, "focus", None)               # #5312: the issue a gate read is about (_gate_read)
    if hit is not None and _stale_for(n, focus): hit = None
    if hit is not None: return hit                    # #912: 60 s cache (the App-token GraphQL query runs at most once a minute per issue)
    if limited:       # #3632: a watchdog tick never spends GraphQL (or sleeps) while it is refused: skip, the next loop reads again
        LAST_WHY = _read_why(n, f"GitHub GraphQL limited, retry in {w} s (tick skips the read)")
        return None
    call = gh or GH
    if _is_real_gh(call): call = _api               # the real gh wrapper appends --repo, which `gh api` does not know (#1329: also a reloaded runner's copy)
    got = _read_pages(n, call, focus, incremental=_is_question_issue(n))
    return _read_pages(n, call, focus, incremental=False) if got is _REREAD else got

_REREAD = object()

def _read_pages(n, call, focus, incremental):
    """The pages of issue n. #5312: with a cached list of a questions issue only the pages from its last full boundary are asked for, plus the old cards
    that matter (_refresh_ids) by node id; -> _REREAD when that does not add up (a comment was deleted). A read that failed half way is kept, so the
    next try goes on from there instead of from page 1."""
    owner, name = repo_now().split("/", 1)
    base, bounds, idx, cur = [], [], 0, ""
    if incremental:
        e = _cache_load().get(_ck(n)) or {}
        if e.get("bounds") and all(c.get("id") for c in e["comments"]):
            base, old_stale = e["comments"], e.get("stale") or []
            for i, c in e["bounds"]:
                if i < len(base): bounds.append([i, c]); idx, cur = i, c          # at least one cached comment is read again (the overlap check)
    prefix, tail, fresh, total = base[:idx], [], {}, None
    ids = _refresh_ids(prefix, focus) if prefix else []
    def joined():
        stale = [c["id"] for c in prefix if c["id"] not in fresh and KEY_RE.search(c.get("body") or "")]
        return [fresh.get(c.get("id"), c) for c in prefix] + tail, {"bounds": bounds, "stale": stale} if incremental and bounds else {}
    def failed():
        out, extra = joined()
        if extra and len(out) > len(base): _store(n, out, now=0, **extra)
        return None
    more, pages = True, 0
    while more or ids:
        if pages >= MAX_PAGES: return None           # absurdly long: refuse rather than decide on a partial list
        pages += 1
        chunk, ids = ids[:IDS_PER_QUERY], ids[IDS_PER_QUERY:]
        q = _with_cards(_CQ if n == _state().get('issue') else _CQ_PLAIN, chunk)
        args = ["graphql", "-f", f"query={q}", "-f", f"o={owner}", "-f", f"r={name}", "-F", f"n={int(n)}"] + (["-f", f"c={cur}"] if cur else [])
        with ghcache.gate_read(), (ghcache.merge_reads() if _is_question_issue(n) else contextlib.nullcontext()):   # #911: owner login fallback; #2095: no slow mode
            rc, txt = _read_retry(call, args)                  # #2093: retried
        global LAST_WHY
        if rc and not_an_issue(txt):
            # #4974/#4956: a PR number named in a PR body is no issue: no question gates it (was: 'gate unreadable' for ever). Never for a questions issue
            # or archive (it would read as 'no questions'), and only when a second read confirms a pull request.
            if not _is_question_issue(n) and _is_pull_request(n, call): _store(n, []); return []
            print(f"owner_q: gh read failed of #{n}: no such issue, and not a confirmed pull request that may be skipped", file=sys.stderr)
        if rc and chunk and "Could not resolve to a node" in (txt or ""): return _REREAD     # #5312: a cached card was deleted
        if rc:
            LAST_WHY = _read_why(n, txt)
            return failed()
        try:
            data = json.loads(txt)["data"]
            ghcache.log_cost("gate", (data.get("rateLimit") or {}).get("cost"))          # #911: measured, `ghcache.py graphql` sums it
            if chunk:
                got = {c["id"]: c for c in data["cards"] if c}
                if len(got) != len(chunk): return _REREAD
                fresh.update(got)
            if not more: continue                     # only the cards were left to read
            c = data["repository"]["issue"]["comments"]
            nodes, page, total = c["nodes"], c["pageInfo"], c.get("totalCount")
            if idx and not tail and (not nodes or nodes[0].get("url") != base[idx].get("url")): return _REREAD
            tail += nodes
        except (ValueError, KeyError, TypeError): return failed()
        more = bool(page.get("hasNextPage"))
        cur = page.get("endCursor") or ""
        if cur: bounds.append([idx + len(tail), cur])
        elif more: return None
    out, extra = joined()
    if idx and total is not None and len(out) != total: return _REREAD
    _store(n, out, **extra)
    return out

def question_comments(gh=None):
    """#912: the question comments the gate reads: the pinned issue plus its archive issues (answered questions moved out of it).
    None when unreadable."""
    q = find_issue(gh)
    cs = comments(q, gh) if q else None
    if cs is None: return None
    for a in _state().get("archives", []):
        more = comments(a, gh)
        if more is None: return None
        cs = cs + more
    return cs

_UNSET = object()
ALARM_TRIES = int(R.CFG.get("owner_q_post_tries", 5))   # #1329: a queued question that still fails after this many ticks -> one alarm

_MISSING_TEXT = re.compile(
    r"(reviewer|review|worker)\s+(text|comment|feedback|findings?)[^.?!]{0,60}(missing|not (delivered|received|sent|passed)|never (arrived|delivered))"
    r"|(missing|no|without)\s+(the\s+)?(reviewer|review|worker)\s+(text|comment|feedback)"
    r"|which fix(es)? does the review(er)? want", re.I)
_PLACEHOLDER = re.compile(r"(message from the system[,.;:]?\s*)?(details on github\.?)?|<placeholder>|placeholder( text)?|lorem ipsum", re.I)
WORKER_WINDOW = re.compile(r"(issue|lane|worker)-\d+")
_KEEP_WORDS = re.compile(r"money|paid|budget|\bUSD\b|\$|credit|limit|secret|\bkeys?\b|token|login|password|privacy|delete|irreversible|merge ok|owner-merge|tier r\b|"
                         r"כסף|סוד|מפתח|סיסמ|פרטיות|מחיק|מחוק|אישור מיזוג", re.I)
_PR_REF = re.compile(r"PR\s*#?\d+|/pull/\d+|#\d+", re.I)
_RECO = re.compile(r"recommend|המלצ", re.I)

_ASK_END = r"(?=\s*(?:[?.!]|$|(?:a question|this|that|now|whether)\b|about\b(?! (?:every|each|all|any)\b)))"      # not "ask you for the key" / "ask you before paying": real questions
_ASK_WHETHER = re.compile(      # #5721: a card that only asks whether to ask (or whether the agents should take the task back)
    r"האם (?:לשאול|שאשאל|שנשאל) (?:אותך|את הבעלים)(?! (?:לפני|בכל|כל|על כל|מתי)(?!\w))"
    r"|(?:להחזיר|להעביר)(?: (?:(?:את )?(?:ה?משימה|זה|זאת|אותה|אותו)(?: הזאת| הזו)?(?: #\d+)?|(?:את )?#\d+))?(?: בחזרה)? (?:לסוכנים|לבירור)|לא נרשמה שאלה"
    r"|\b(?:should|shall|may|can) (?:i|we|the agents?) ask (?:you|the owner)\b" + _ASK_END +
    r"|\bwant (?:me|us) to ask(?: (?:you|the owner))?\b" + _ASK_END + r"|\bno question (?:was |is )?recorded\b"
    r"|\b(?:return|send|give) (?:it|this|the task|#\d+) back to the agents\b", re.I)

def non_decision(question, window=""):
    """#2379: -> why this is no owner decision, or ''. Missing reviewer/worker text, bare placeholder text (the WHOLE question after 'QUESTION:'),
    and a cloud-worker QUESTION (window issue-N) that is not a KEEP kind or lacks a PR link or a recommendation: all go to the orchestrator."""
    q = re.sub(r"^\s*QUESTION:\s*", "", question or "").strip()
    if _ASK_WHETHER.search(q): return "asks whether to ask (#5721)"
    if _MISSING_TEXT.search(q): return "missing reviewer/worker text"
    if q and _PLACEHOLDER.fullmatch(q): return "placeholder text"
    if q and WORKER_WINDOW.fullmatch(str(window or "")):     # an empty question is a permission prompt of the window (tail only): a different kind, unchanged
        if not _KEEP_WORDS.search(q): return "worker question, not a KEEP kind"
        if not _PR_REF.search(q): return "card names no PR"
        if not _RECO.search(q): return "card has no recommendation"
    return ""

class Refused(str):
    """#2379: post() result for a refused question: falsy like '' (callers treat it as nothing posted), but the CLI can tell it apart from 'already posted'."""

class Held(str):
    """#4597: post() result for a card kept for the ONE daily round: falsy (nothing posted), but never '' ('already posted'); the CLI prints it."""
    def __bool__(self): return False

AUTO_HOME = None      # #4597: the private owner_auto folder (tests swap it; None = the real one)

def _round_hour():
    import owner_auto; return owner_auto.ROUND_HOUR

def _round_on():
    """#4597: the one-round hold is on only while the owner approved the class list (gate #4594)."""
    try: import owner_auto; return owner_auto.approved(AUTO_HOME)
    except Exception as e: _log(f"round hold off, owner_auto unreadable: {type(e).__name__}: {e}"); return False

def _self_managed():
    """#5487: the owner's self-managed rules (owner_auto.self_managed)."""
    try: import owner_auto; return owner_auto.self_managed(AUTO_HOME)
    except Exception: return False

def _cap_pending(pend):
    """#4597: pending keeps its last 50 entries, but a held card is never dropped (it waits up to 24 h)."""
    rest = [p for p in pend if not p.get("held_until_round")]; keep = {id(p) for p in rest[-50:]}
    return [p for p in pend if p.get("held_until_round") or id(p) in keep]

def post(window, question, tail="", gh=None, gates=(), why="", keep="", card=None, why_you="", release=False, now=None, auto=None, urgent=False):
    """Post the question once per window+question. #3399: `why` (one or two sentences) and `keep` (a KEEP kind, owner_why.KEEP) are kept in the private state with
    the 'what it blocks' list; a merge card gets them by itself from its own text. The CLI refuses a question with no kind; this function never does (old queued entries). -> comment url when posted now, '' when already there, None when gh failed:
    then it is queued (state 'pending') and answers_tick posts it later (#469: never lost, never more than QUICK_S s on GitHub).
    #1329: the Hebrew translation (up to TR_TIMEOUT_S) runs BEFORE the quick GitHub budget and is kept with the queued entry."""
    nd = non_decision(question, window)
    if not nd and any(_ASK_WHETHER.search(str(v)) for v in (card or {}).values()): nd = "asks whether to ask (#5721)"
    if not nd and not _bare(question) and not (tail or "").strip(): nd = "no question text"   # #2589: a text-less card is never shown
    if nd:
        nd_alarm(f"#2379: no owner card for {window}: {nd}: {question[:120]!r}. Orchestrator: handle it (re-deliver the text, or answer the worker).", window)
        return Refused("")
    if auto and _auto_apply(window, question, tail, keep, card, auto): return ""
    s = _state()
    old = next((p for p in s.get("pending", []) if (p["window"], p["question"]) == (window, question)), None)
    key = key_of(window, question or tail[-600:])
    if key not in s.get("posted", []) and not old: warn_no_choices(window, question, key)
    try:
        _note_why(key, question, gates, why, keep, card, why_you)
        if urgent: _set_meta(key, {"urgent": True})                # #5654: card_push still rings for it while the self-managed rules are on
    except Exception as e: _log(f"why fields not kept: {type(e).__name__}: {e}")      # #3399: the fields never stop a question from being asked
    if not old and key not in s.get("posted", []):      # #2895: a NEW question in the factory journal (window + key only, never the text); never raises
        try: import journal_events; journal_events.on_owner_question(R.RUNS, window, key)
        except Exception: pass
    if (not release and not is_test_window(window) and key not in s.get("posted", []) and key not in queued_keys()
            and (old is None or old.get("held_until_round")) and _round_on()):
        # #4597: hold for the ONE daily round; a held card stays in pending (never '' / 'already posted'); flush_pending releases it at the round hour
        if old is None and (url := _add_if_open(window, question, gates, gh, tail)): return url      # #5721: an open card of the topic takes it now, no round wait
        if key in _state().get("posted", []): return ""      # #6060: _add_if_open found it answered
        if old is None:
            pend = s.get("pending", []) + [{"window": window, "question": question, "tail": tail[-1500:], "gates": list(gates), "tries": 0, "alarmed": False, "held_until_round": True, "held_at": time.time() if now is None else now}]      # no "he": post() translates it on release
            s["pending"] = _cap_pending(pend); _save(s)
        return Held(f"held for the {_round_hour():02d}:00 round")
    if old and "he" in old: he = old["he"]
    elif key in s.get("posted", []) or (old is None and key in queued_keys()): he = None      # already posted: nothing to translate
    elif _to_translate(question) and _in_comments(key): he = None                                          # #2927: already in the issue comments: nothing to translate
    else: he = hebrew_of(question)
    global LAST_WHY
    LAST_WHY = ""
    with ghcache.quick(QUICK_S):
        r = _post(window, question, tail, gh, gates, he)
    if r is None:
        reason = ghcache.short_error(LAST_WHY or "could not read the owner questions issue")
        _log(f"post pending {key} ({window}): {R.redact(reason)}")
    s = _state(); pend = [p for p in s.get("pending", []) if (p["window"], p["question"]) != (window, question)]
    if r is None: pend.append({"window": window, "question": question, "tail": tail[-1500:], "gates": list(gates), "he": he,
                               "tries": (old or {}).get("tries", 0) + 1, "alarmed": (old or {}).get("alarmed", False), "tried": (old or {}).get("tried", 0), "slow": (old or {}).get("slow", False)})
    elif _round_on() and not is_test_window(window):      # #4597: marked forwarded ONLY after _post worked
        try: import owner_auto; owner_auto.mark_forwarded(key, now, AUTO_HOME)
        except Exception as e: _log(f"mark_forwarded failed: {type(e).__name__}: {e}")
    if pend != s.get("pending", []): s["pending"] = _cap_pending(pend); _save(s)
    return r

def _auto_apply(window, question, tail, keep, card, auto):
    """#4598: a card of an approved class (owner_auto.decide) is NOT asked: run its recommended answer and log it for the daily digest. -> True when applied.
    auto = {cls, evidence, paths, apply(reco), undo, home}. Off until the owner approves the class list; any error means: ask as today."""
    try:
        import owner_auto as OA
        home = auto.get("home"); reco = ((card or {}).get("reco") or "").strip()
        if not OA.approved(home): return False
        d = OA.decide({"key": key_of(window, question or tail[-600:]), "title": (card or {}).get("title") or "", "text": question or "", "keep": keep or "judgment",
                       "reco": reco, "cls": auto.get("cls"), "paths": auto.get("paths") or []}, auto.get("evidence"), True)
        if not d["apply"]: return False
        auto["apply"](reco)
        OA.log_applied(home, key_of(window, question or tail[-600:]), d["class"], (card or {}).get("title") or reco, d["why"], auto.get("undo") or "reopen the item", time.time())
        return True
    except Exception as e:
        _log(f"auto-apply failed, asking as today: {type(e).__name__}: {e}"); return False

def _note_why(key, question, gates, why, keep, card=None, why_you=""):
    """#3399: remember the card's fields in the private state: given why/keep, plus the tasks behind its gate, plus (merge card) why / why-you read from its own text."""
    import owner_why as OW
    blocks = (meta_of(key).get("blocks") or OW.blocks_of(gates, _issue_title)) if gates else {}      # a repeat post reads no GitHub again
    mw, my = OW.merge_fields(question)
    meta = OW.make(mw or why, "merge-system" if mw else keep, my or why_you, blocks, card) if (mw or why or keep or card) else OW.make(blocks=blocks)
    if meta: _set_meta(key, meta)

def _in_comments(key):
    """#2927: True when a trusted comment of the questions issue already holds this key (a read failure -> False: translate as before)."""
    try:
        n = _state().get("issue")                              # read only: never creates or looks up the issue
        with ghcache.quick(2): cs = n and comments(n, GH)
        return bool(cs) and any(KEY_RE.search(c.get("body") or "") and key in c["body"] for c in trust.only(cs))
    except Exception: return False

def _issue_closed(n, gh=None):
    """#1117: True only when GitHub says issue n is CLOSED; a gh failure, rate limit or unreadable answer -> False (the entry stays)."""
    try:
        rc, out = _g(gh)("issue", "view", str(n), "--json", "state")
        return not rc and (json.loads(out) or {}).get("state") == "CLOSED"
    except Exception: return False

def warn_no_choices(window, question, key):
    """#4442: a card posted with no parseable choices (no answer buttons on the phone) logs ONE warning line; never refuses. Never raises."""
    try:
        import qwin
        if not qwin.headline({"text": question or ""})[1]: _log(f"WARN: card {key} ({window}) has no parseable choices: no answer buttons")
    except Exception: pass

def _log(text):
    R.RUNS.mkdir(parents=True, exist_ok=True); R.log_to(LOG, f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}")

def _note_tried(p):
    """#6317: remember when this queued question last had its turn; the queue starts with the one that waited longest."""
    s = _state()
    for q in s.get("pending", []):
        if (q["window"], q["question"]) == (p["window"], p["question"]): q["tried"] = time.time()
    _save(s)

def _note_skipped(p):
    """#6319: this queued card could not be checked in its turn: one log line, and it counts as a failed try (the not-posted alarm); `slow` gives its next turn SLOW_S."""
    why = "GitHub could not be read" if ghcache.quick_left() else "its check used up the time"
    s = _state()
    for q in s.get("pending", []):
        if (q["window"], q["question"]) == (p["window"], p["question"]): q["tries"] = q.get("tries", 0) + 1; q["slow"] = True
    _save(s); _log(f"skipped pending {key_of(p['window'], p['question'])} ({p['window']}): {why}")

def drop_pending(key, reason):
    """#1117: remove ONE pending question (never answers, answer records, posted keys or gates) and log why. -> True when it existed."""
    s = _state(); pend = s.get("pending", [])
    hit = [p for p in pend if key_of(p["window"], p["question"]) == key]
    if not hit: return False
    s["pending"] = [p for p in pend if p not in hit]; _save(s)
    _log(f"dropped pending {key} ({hit[0]['window']}): {reason}")
    return True

def flush_pending(gh=None, now=None):
    """#469: post the questions that could not be posted earlier (GitHub limited); each stays queued until it is posted.
    #1117: a question whose issue is closed is dropped (logged), never posted."""
    _release_held(now)
    for repo in all_repos():                                  # #977: each console project has its own queue
        with in_repo(repo): _flush_one(gh, now)

def _release_held(now):
    """#4597: at the round hour the held cards of ALL console repos leave ONCE through ONE owner_auto.open_round call (it has one round_day); they stay pending
    (mark off) so a failed post is retried with its tries growing. Approval withdrawn: the marks are cleared, the cards post as before."""
    held, on = [], _round_on()
    for repo in all_repos():
        with in_repo(repo):
            s = _state(); h = [p for p in s.get("pending", []) if p.get("held_until_round")]
            if h and not on:
                for p in h: p.pop("held_until_round", None)
                _save(s)
            held += [(repo, p["window"], p["question"]) for p in h]
    if not held or not on: return
    import owner_auto
    out = {c["key"] for c in owner_auto.open_round([{"key": key_of(w, q)} for _, w, q in held], now, AUTO_HOME)}
    if not out: return
    for repo in dict.fromkeys(r for r, _, _ in held):
        with in_repo(repo):
            s = _state()
            for p in s.get("pending", []):
                if p.get("held_until_round") and key_of(p["window"], p["question"]) in out: p.pop("held_until_round", None)
            _save(s)

def _flush_one(gh=None, now=None):
    import merge_ok as MO
    # #5993: give worker questions first use of the shared budget. #6317: then the one tried longest ago (a new one first), so a slow card uses up one pass, never every pass.
    pending = sorted(_state().get("pending", []), key=lambda p: (MO.is_merge_ok(p["question"]), p.get("tried", 0)))
    first = next((p for p in pending if not p.get("held_until_round")), {})
    with ghcache.quick(SLOW_S if first.get("slow") else QUICK_S):      # #2633: ONE budget for all queued questions (post() nests quick(), the smaller deadline wins)
        for p in pending:
            if not ghcache.quick_left(): break
            if p.get("held_until_round"): continue            # #4597: waits for the round
            ref = issue_ref(p["window"])
            if ref and _issue_closed(ref[1:], gh): drop_pending(key_of(p["window"], p["question"]), f"issue {ref} is closed"); continue
            _note_tried(p)
            why = MO.pending_stale(p["question"])            # #1389: recheck the PR state and head before posting
            if why is None or (not why and not ghcache.quick_left()): _note_skipped(p); continue      # #6319: also a worker question whose issue read used up the time
            if why: drop_pending(key_of(p["window"], p["question"]), f"merge-OK question is stale: {why}"); continue
            if (mk := MO.mark_of(p["question"]) if MO.is_merge_ok(p["question"]) else None):  # #3935: a head already answered is never posted again
                a = MO.answered_head(mk[0], mk[1], p.get("gates") or None)
                if a is None or (not a and not ghcache.quick_left()): _note_skipped(p); continue
                if a: drop_pending(key_of(p["window"], p["question"]), "the owner already answered this head (#3935)"); continue
            if not ghcache.quick_left(): break
            post(p["window"], p["question"], p.get("tail", ""), gh, p.get("gates", ()), **({"release": True, "now": now} if _round_on() else {}))
    flush_answers(gh)

def flush_answers(gh=None, keys=None):
    """#800: post the queued answer records (they wait for the App token; #4959: a chat answer always queues its records), oldest first; a posted one leaves the queue.
    `keys` = only the records naming one of these question keys (qwin.chat_flush); None = all. -> how many were posted."""
    done = 0
    _settle_added()                                    # #6060: by the queue time, before the time of the post replaces it
    for p in list(_state().get("pending_answers", [])):
        if keys is not None and not set(keys) & record_keys(p.get("text") or ""): continue     # #4973: by the marker, never a substring
        if post_app(p["n"], late_text(p), gh):
            s = _state(); s["pending_answers"] = [x for x in s.get("pending_answers", []) if x != p]; _save(s); done += 1
    return done

def answered_elsewhere(key):
    """#902: True when an answer to this key exists in another channel (console, chat) whose GitHub record is not there."""
    try: st = json.loads((R.RUNS / "qwin.json").read_text(encoding="utf-8"))
    except Exception: st = {}
    try: chat = json.loads(CHAT_STATE.read_text(encoding="utf-8"))
    except Exception: chat = {}
    return bool((st.get(key) or {}).get("answered") or (chat.get(key) or {}).get("answer"))

def alarm(msg):
    """#902: one alarm through alerts.py (#844: the orchestrator and the inspector, repeat rules, digest). Tests swap this."""
    import alerts
    k = re.search(r"owner question ([0-9a-f]{12})", msg)
    try: alerts.raise_alarm("owner-q-no-record", k[1] if k else "", msg)
    except Exception as e: _log(f"alarm failed: {type(e).__name__}: {e}")

def nd_alarm(msg, window=""):
    """#2379: its own alarm rule, so the repeat counting and the digest show a worker that keeps asking non-decisions (if it repeats)."""
    import alerts
    try: alerts.raise_alarm("owner-q-non-decision", str(window), msg)
    except Exception as e: _log(f"alarm failed: {type(e).__name__}: {e}")

def card_alarm(msg, window=""):
    """#3737: a question refused for its card (a field missing, too long, not Hebrew): its own alerts rule, to the orchestrator (never the owner). Tests swap this."""
    import alerts
    try: alerts.raise_alarm("owner-q-card-incomplete", str(window), msg + " Orchestrator: the asking session must send the whole card (owner_q.py ask --title --reco --why --yes --no).")
    except Exception as e: _log(f"alarm failed: {type(e).__name__}: {e}")

def worker_card(ref=""):
    """#3737 the fixed Hebrew card the post() producers (reviewer question, parked cloud session, watchdog, due, key check) pass."""
    import owner_card; return owner_card.generic(ref)

CARD_CHECK = True      # #3737: tests of older behaviour switch it off; production always checks

_FALLBACK_ONLY = re.compile(re.escape(FALLBACK_HE) + r"\s*(https?://\S+)?\s*")

def card_non_decision(q):
    """#2379: why an open card {text, en} is no owner decision, or ''. The English original (`en`) first: for a translated card `text` is
    the Hebrew and the patterns are English. Then `text` (an untranslated card). The Hebrew fallback line (plus its link) with no English
    original left carries no question at all: a placeholder."""
    en, text = (q.get("en") or "").strip(), (q.get("text") or "").strip()
    if en and (why := non_decision(en, "")): return why
    if text and (why := non_decision(text, "")): return why
    if not en and _FALLBACK_ONLY.fullmatch(text): return "placeholder text"
    return ""

def sweep(apply=False, gh=None):
    """#2379: the open cards that are no owner decision (old ones, written before the rule). apply=True closes each with an answer record. -> list of keys, None = unreadable."""
    qs = open_list(gh)
    if qs is None: return None
    bad = [q for q in qs if card_non_decision(q)]
    if apply:
        for q in bad: mark_answered(q["key"], NOT_DECISION, gh)
    return [q["key"] for q in bad]

def _topic(window, gates):
    """#5721: the tasks a question is about: its own issue, else the issues it gates."""
    ref = issue_ref(window)
    return {int(ref[1:])} if ref else {int(g) for g in gates}

def _held_gates(window, gates):
    """The gates a card really holds for merge_state: a reviewer's own question (window review-n) is no gate of n."""
    return {int(g) for g in gates if window != f"review-{int(g)}"}

MORE_MAX = 10      # #6060: a card shows at most this many added questions; the next one gets its own card

def _same_decision(window, question, cs, gates=(), key=""):
    """#902/#5721: the open question of the SAME topic (any window or session, English or Hebrew), else None. A merge-OK question is per PR head: never merged.
    Only a card that holds exactly the gates of the new question: a gate the card lacks would be lost (merge_state 'none'), and a gate only the card holds would be opened by an
    answer meant for the new question (#6060). So a plain question never joins the reviewer's own question (window review-n): its answer opens gate n (#2114). The reviewer's may join
    a plain card: an answer there opens nothing. `key` = the new question's key: one already on a full card stays there."""
    want = _topic(window, gates)
    if not want or question.lstrip().startswith(("אישור מיזוג", "QUESTION: אישור מיזוג")): return None
    s = _state(); tx, more, on = s.get("texts", {}), s.get("more") or {}, ((s.get("added") or {}).get(key) or [""])[0]
    gone = notgate_keys(cs) | queued_keys() | set(owner_answers())
    review = lambda w: str(w).startswith("review-")
    for q in open_questions(cs):
        ref = issue_ref(q["window"])
        if (want & (({int(ref[1:])} if ref else set()) | set(q["gates"])) and not q.get("mark") and q["key"] not in gone
                and _held_gates(window, gates) == _held_gates(q["source"], q["gates"]) and {int(g) for g in gates} == set(q["gates"])
                and (review(window) or not review(q["source"])) and (len(more.get(q["key"], [])) < MORE_MAX or on == q["key"])
                and not (tx.get(q["key"], {}).get("text") or "").startswith("אישור מיזוג")): return q
    return None

def _raise_meta(card_key, key):
    """#5721: an added question keeps its urgent mark and its keep kind on the open card: an owner-only kind replaces 'judgment' / 'merge-system' / none, never the other way."""
    import owner_why as OW
    new, old = meta_of(key), meta_of(card_key); up = {}
    if new.get("urgent") and not old.get("urgent"): up["urgent"] = True
    if new.get("keep") and (not old.get("keep") or old["keep"] in OW.DECIDED and new["keep"] not in OW.DECIDED):
        up.update({k: new[k] for k in ("keep", "why_you") if new.get(k)})
    if up: _set_meta(card_key, up)

def _add_to_open(card, question, he, key, window="", gates=(), tail=""):
    """#5721: the second question of a topic (its own key: `key`) is added to the open card, once, in the private state only (#877: never on GitHub)."""
    _raise_meta(card["key"], key)
    s = _state(); added = s.setdefault("added", {})
    if key == card["key"] or (added.get(key) or [""])[0] == card["key"]: return      # already on it; #6060: the first time stays (he saw it since then)
    t = he if he and he != FALLBACK_HE else _bare(split_round(question)[0]) or shown_text("", tail)[0]
    text = " ".join(R.redact(t).split()); line = "שאלה נוספת: " + text
    added.pop(key, None); added[key] = [card["key"], time.time()]                   # #6060: his later answer to the card answers this question too (_settle_added)
    if len(added) > 300: s["added"] = dict(list(added.items())[-300:])
    _save(s)
    more = s.setdefault("more", {}); have = more.get(card["key"], [])
    base = (s.get("texts", {}).get(card["key"]) or {}).get("text") or card["text"]
    if line in have or text == " ".join(base.split()): return
    more[card["key"]] = have + [line]
    if len(more) > 300: s["more"] = dict(list(more.items())[-300:])
    _save(s)
    _count_card(window, question, key, gates)   # #5723: an added question is an ask too

def held_issues(now=None):
    """#5953: the issues whose card or question exists and waits for its daily round (owner_auto.round_held): its own issue and every issue it gates."""
    import owner_auto
    held = [p for p in _state().get("pending", []) if owner_auto.round_held(p, time.time() if now is None else now)]
    return {int(ref[1:]) for p in held if (ref := issue_ref(p["window"]))} | {int(g) for p in held for g in p.get("gates") or ()}

def _add_if_open(window, question, gates, gh=None, tail=""):
    """#5721: -> the url of the open card of this topic after the question was added to it, else '' (also when GitHub cannot be read now)."""
    if is_test_window(window): return ""
    key = key_of(window, question or tail[-600:])          # the same key as post()
    n = _state().get("issue")                              # read only: never creates or looks up the issue
    with ghcache.quick(QUICK_S): cs = n and comments(n, gh or GH)
    if cs: _settle_added(cs)
    if key in _state().get("posted", []): return ""      # #6060: answered with the card it was added to
    same = _same_decision(window, question, cs, gates, key) if cs else None
    if not same: return ""
    _add_to_open(same, question, hebrew_of(question), key, window, gates, tail)
    return same["url"]

def owner_done():
    """#6060: the keys of the questions that no longer wait for him: he answered the card (also after the question was added to it), or the card was closed as decided without him
    (the 24 h rule, a bare ANSWERED line; such a line says nothing about an added question). Unreadable -> OSError."""
    with ghcache.quick(LONG_S): cs = question_comments()
    if cs is None: raise OSError("the questions issue could not be read")
    ans = owner_answers(cs)
    return (set(ans) | {k for k, t, _c in _answer_lines(cs) if not t or t.startswith(AUTO_ANSWER)}
            | {k for k, e in (_state().get("added") or {}).items() if e[0] in ans and _covers(ans, e)})

def has_question(n):
    """#5721: True when the question channel holds a question of task n that waits for him (open, held for the round or queued; #6060: an answered one or a NOTGATE card is none). Unreadable -> OSError."""
    with ghcache.quick(LONG_S):
        q = find_issue()
        cs = comments(q) if q else None
    if cs is None: raise OSError("the questions issue could not be read")
    if any(n in _topic(p["window"], p.get("gates") or ()) for p in _state().get("pending", [])): return True
    gone = notgate_keys(cs) | queued_keys() | set(owner_answers())
    return any(q["key"] not in gone and (q["window"] == f"#{n}" or n in q["gates"]) for q in open_questions(cs))

def _store_text(key, question, tail, he, window):
    t, en = shown_text(question, tail, he, window)
    s = _state(); s.setdefault("texts", {})[key] = {"text": t, "en": en}
    if len(s["texts"]) > 300: s["texts"] = dict(list(s["texts"].items())[-300:])
    _save(s)

def _issue_title(n):
    """#3399: the title of issue n for the 'what it blocks' line ('' when it cannot be read now: left out, never invented)."""
    rc, out = _g(None)("issue", "view", str(n), "--json", "title")
    try: return (json.loads(out).get("title") or "") if not rc else ""
    except (ValueError, AttributeError): return ""

def meta_of(key):
    """#3399: the why / keep / why-you / blocks fields of a card, from the PRIVATE state (never the public pinned issue); {} for an old card."""
    return (_state().get("why") or {}).get(key) or {}

def _set_meta(key, meta):
    s = _state(); w = s.setdefault("why", {}); w[key] = {**w.get(key, {}), **meta}
    if len(w) > 300: s["why"] = dict(list(w.items())[-300:])
    _save(s)

def _post(window, question, tail="", gh=None, gates=(), he=_UNSET):
    raw = gh or GH; gh = _g(raw)                          # #977: gh aims at repo_now(); `raw` is for the graphql reads (they name their repo)
    key = key_of(window, question or tail[-600:])
    s = _state()
    if is_test_window(window):                            # #905: a test question never goes to #205 (nor to the owner): it stays in the local state
        s.setdefault("test_posted", []); s["test_posted"] = (s["test_posted"] + [key])[-100:]; _save(s)
        _store_text(key, question, tail, None, window); return f"test-question {key} (not posted)"
    if key in s.get("posted", []) or key in queued_keys(): return ""     # #897: answered, record queued: never asked again
    if answered_elsewhere(key) and not s.get("alarmed", {}).get(key):    # #902: answered, record missing: alarm, never ask again
        s.setdefault("alarmed", {})[key] = time.time(); _save(s)
        alarm(f"ALARM: owner question {key} ({window}) already has an answer in another channel but no record on GitHub; NOT asked again. Check qwin.json / the answer record (owner_q.py repair {key}).")
        return ""
    if answered_elsewhere(key): return ""
    n = find_issue(raw)
    if not n: return None
    cs = comments(n, raw)
    if cs is None: return None
    if any(KEY_RE.search(c.get("body") or "") and key in c["body"] for c in trust.only(cs)):
        s = _state(); s.setdefault("posted", []).append(key); _save(s); return ""
    _settle_added(cs)
    if key in _state().get("posted", []): return ""       # #6060: it was added to a card the owner has answered since
    same = _same_decision(window, question, cs, gates, key)
    if same:                                              # #902/#5721: one question per topic: it is added to the open card, print that url
        _add_to_open(same, question, hebrew_of(question) if he is _UNSET else he, key, window, gates, tail)
        return same["url"]                                # the added key is recorded only when `same` is answered (_settle_added, #6060); a card closed with no answer: this question is asked normally
    he = hebrew_of(question) if he is _UNSET else he
    rc, out = gh("issue", "comment", str(n), "--body", R.redact(body(key, window, question, tail, gates, he)))
    if rc:
        global LAST_WHY; LAST_WHY = (out or "").strip()[:200]       # #2633: the real cause for the 'queued' message
        return None
    touch(n); _store_text(key, R.redact(question), R.redact(tail), he and R.redact(he), window)
    s = _state(); s["posted"] = (s.get("posted", []) + [key])[-500:]; s.get("added", {}).pop(key, None); _save(s)      # #6060: its own card now
    _count_card(window, question, key, gates)   # #5487
    return (out or "").strip().splitlines()[-1] if (out or "").strip() else f"https://github.com/{repo_now()}/issues/{n}"

def _count_card(window, question, key, gates):
    """#5723: count the card just posted (or the question just added to an open card), with its owner-only kind (merge card: from its own 'why it is yours' text; question: its --keep) and its issue."""
    try:
        import merge_ok, owner_count, owner_why as OW
        merge = merge_ok.is_merge_ok(question)
        keep = owner_count.keep_of_merge(OW.merge_fields(question)[1]) if merge else meta_of(key).get("keep", "")
        m = re.search(r"(?:#|\b(?:issue|review|remote|lane)-)(\d+)", window or "")
        issue = str(gates[0]).lstrip("#") if gates else m[1] if m else ""
        owner_count.note("merge-ok" if merge else "question", key, keep=keep, issue=int(issue) if issue.isdigit() else None)
    except Exception: pass      # counting never stops a card

def _busy_text(why=None):
    """#2633: the line printed when a question was queued: names the real cause (rate limit, auth, 404 ...) instead of always 'busy'."""
    why = (LAST_WHY if why is None else why or "").strip().splitlines()
    why = why[0][:120] if why else ""
    if not why: return "GitHub did not take it now: queued, the watchdog posts it within a minute or two"
    kind = "GitHub is busy (rate limit)" if re.search(r"rate limit|secondary|abuse", why, re.I) else "GitHub refused it"
    return f"{kind} ({why}): queued, the watchdog posts it within a minute or two"

def _bare(q): return re.sub(r"^\s*QUESTION:\s*", "", q or "").strip()

def replace(key, question, tail="", gh=None, gates=()):
    """#2589: retire the open card `key` (ANSWERED record) and post a new card with `question` for the same window.
    -> (new url or '' / Refused / None, error text). The new text is checked FIRST: a refused text leaves the old card alone."""
    q = next((x for x in (open_list(gh) or []) if x["key"] == key), None)
    if not q: return None, f"no open card with key {key}"
    window = q["window"]
    question = _bare(question) if __import__("merge_ok").MARK_RE.search(question or "") else "QUESTION: " + _bare(question)      # #3015: a merge card keeps its own first words (a QUESTION: prefix made merge_ok.is_merge_ok False)
    if non_decision(question, window) or not _bare(question):
        return Refused(""), "the new text is no owner decision (empty or placeholder); old card kept"
    if key_of(window, question) == key: question += "\n(card re-posted)"      # same text -> same key: salt it so the dedup does not return the old card
    mark_answered(key, REPLACED, gh)
    old = meta_of(key); nk = key_of(window, question)
    if old: _set_meta(nk, {k: v for k, v in old.items() if k in ("why", "keep", "why_you", "card")})     # #3399: the new card keeps the old card's reason
    return post(window, question, tail, gh, tuple(gates) or tuple(q.get("gates") or ())), ""      # the new card keeps the old card's gates (#630)

def open_list(gh=None):
    gh = gh or GH
    with ghcache.quick(LONG_S):                       # #912: not quick()
        n = find_issue(gh)
        cs = comments(n, gh) if n else None
    if cs is None: return None
    qk = queued_keys()                                # #897: answered, record queued: not open (no popup, no second ask)
    tx = _state().get("texts", {})                    # #877: the text is not on GitHub: it comes from the private local store (no entry: the pointer line stays)
    more = _state().get("more") or {}                 # #5721: the questions added to an open card
    wy = _state().get("why") or {}                    # #3399: why / keep / why_you / blocks: private, from the local state
    out = [{**q, "issue": n, **({"text": tx[q["key"]]["text"], "en": tx[q["key"]].get("en", "")} if q["key"] in tx else {}), **(wy.get(q["key"]) or {})}
           for q in open_questions(cs) if q["key"] not in qk]
    return [{**q, "text": "\n".join([q["text"], *more[q["key"]]]), "more": more[q["key"]]} if q["key"] in more else q for q in out]

def mark_answered(key, answer="", gh=None):
    """#800: the ANSWERED line is written by the App bot only (gh=None; a test passes a fake gh). True = posted now; False = queued
    (flush_pending retries) or no questions issue. Never under the owner login."""
    with ghcache.quick(LONG_S):                       # #912: answer-record write, longer timeout
        n = find_issue(gh)
        return bool(n) and post_or_queue(n, f"ANSWERED owner-q:{key} {answer}".strip() + "\n" + MARK, gh)

def mark_notgate(key, reason, gh=None):
    """#3607: record (as the App, like ANSWERED) that card `key` is not a gate card. None = unknown key (nothing written), True = posted, False = queued."""
    with ghcache.quick(LONG_S):
        n = find_issue(gh)
        cs = comments(n, gh) if n else None
        cards = [c for c in question_comments(gh) or [] if (m := KEY_RE.search(c.get("body") or "")) and m[1] == key]
        if cs is None or not cards or any(is_protected_card(c.get("body")) for c in cards): return None   # unknown key, or a merge-ok / reject card: refused, nothing written
        return post_or_queue(n, notgate_body(key, reason), gh)

def post_app(n, text, gh=None):
    """#800: an owner-answer record / ANSWERED line is written ONLY by the App bot. gh=None: R.gh as the App with no owner fallback
    (no App token -> False, the caller queues it); a test passes a fake gh.
    #897: R.gh itself (a caller's `gh`) is NOT a fake: it falls back to the owner login on an App rate limit (#469), so it too goes the App-only way."""
    if gh is R.gh: gh = None
    if gh is not None: ok = _g(gh)("issue", "comment", str(n), "--body", R.redact(text))[0] == 0
    else:
        env = {**os.environ, remote.APP_ONLY: "1"}
        rc, out = remote.sh(["gh", "api", "-X", "POST", f"repos/{repo_now()}/issues/{n}/comments", "-f", f"body={R.redact(text)}"], env=env)   # #2249: REST: a GraphQL refusal does not block it
        ok = rc == 0
        if not ok: _log(f"post_app #{n} failed rc={rc}: {(out or '')[:120]!r}")
    if ok: touch(n)                                   # #912: the next read of n is fresh
    return ok

def app_why():
    """#2634: why the App post cannot be written, for the alarm and the owner card: the missing token says what the owner must add."""
    try: last = [l for l in LOG.read_text(encoding="utf-8").splitlines() if "post_app" in l][-1]
    except Exception: last = ""
    if not last or "failed" not in last: return "the last App post did not fail: the record waits for the next flush"
    if "no App token" in last: return "no App token on this PC: owner card 'put the App key on the PC': run tools/owner_run.py (the script asks for the path of the .pem file, never the key in chat)"
    return "token present, the post failed: " + last[-120:]

# #2634: a queued record leaves pending_answers after flush_pending posts it; the PC chat record then drops out and the GitHub record keeps the gate open.
def queue_answer(n, text, now=None):
    s = _state(); p = s.setdefault("pending_answers", [])
    if not any(x.get("n") == n and x.get("text") == text for x in p): p.append({"n": n, "text": text, "at": time.time() if now is None else now})
    s["pending_answers"] = p[-50:]; _save(s)

QUEUE_KEY_RE = re.compile(r"owner-q:([0-9a-f]{12})|owner-answer:([0-9a-f]{12})")
ALARM_S = int(R.CFG.get("owner_q_alarm_min", 10)) * 60   # #897/#912: a queued answer record still stuck after this (config.toml, default 10 min) -> one alarm

def record_keys(text):
    """#4973: the question keys a queued record names by its markers (owner-q:, owner-answer:, owner-answer-final:), exact 12-hex keys."""
    return {m[1] or m[2] for m in QUEUE_KEY_RE.finditer(text)} | set(FINAL_RE.findall(text))

def queued_keys():
    """#897: keys of the owner answers whose record waits in pending_answers (the owner HAS answered; the App has not posted it yet)."""
    return {m[1] or m[2] for p in _state().get("pending_answers", []) for m in QUEUE_KEY_RE.finditer(p.get("text", ""))}

def post_or_queue(n, text, gh=None):
    """#800: App post, or queue (flush_pending retries, answers_tick alarms) when the App token is missing. -> True when posted now."""
    if post_app(n, text, gh): return True
    queue_answer(n, text); return False

def repair(keys, gh=None):
    """#897, one-time: re-post, as the App, the answer records that were written under the owner login after `trust_since` (the #800 rule ignores
    them). Only the given keys; the record text is copied from the owner-login comment on each issue, so the owner's words stay exact.
    -> {key: number of issues re-posted}; a record already there from the App is not posted twice."""
    out = {}
    q = find_issue(gh); qcs = comments(q, gh) if q else None
    if qcs is None: return out
    for k in keys:                                   # the ANSWERED line lives in the questions issue itself (#205), not on the asking issue
        line = re.compile(rf"(?m)^\s*ANSWERED owner-q:{k}\b")
        if any(trust.is_bot(c) and line.search(c.get("body") or "") for c in qcs): continue
        src = next((c for c in qcs if trust.login(c) == trust.OWNER and not trust.answer_ok(c) and line.search(c.get("body") or "")), None)
        if src: post_or_queue(q, src["body"], gh); out[k] = out.get(k, 0) + 1
    # the issues to repair: the one the question was asked from (`**#n**` in its comment) and the ones it gates (`--gates`)
    issues = {int(m[1]) for c in trust.only(qcs) for m in [re.search(r"\*\*#(\d+)\*\*", c.get("body") or "")] if m and any(k in (c.get("body") or "") for k in keys)}
    for n in sorted(issues | {x for c in qcs if any(k in (c.get("body") or "") for k in keys) for x in gates_of(c.get("body") or "")}):
        cs = comments(n, gh) or []
        for k in keys:
            if any(trust.is_bot(c) and f"<!-- owner-answer:{k} -->" in (c.get("body") or "") for c in cs): continue
            src = next((c for c in cs if trust.login(c) == trust.OWNER and not trust.answer_ok(c) and f"<!-- owner-answer:{k} -->" in (c.get("body") or "")), None)
            if src: post_or_queue(n, src["body"], gh); out[k] = out.get(k, 0) + 1
    return out

# #4882 (PR 4932 review): the ONE answer record the legacy exception covers: the owner's yes on PR 4627's card, answered on 19 Dec before notes
# kept `via`. Card key, PR, the head it was answered for, the OK option, and the note's own time: the note sits in the runner's private state
# (not readable from here), so its `at` is bound to the bot's ANSWERED line for this card (issue 205 comment 7871605672, 2026-12-19 17:36:08 UTC)
# +- 1 h, and must be before merge_ok.VIA_SINCE. Used once (legacy_reposted); any other note, key, head, time or answer is skipped.
LEGACY = {"pr": "4627", "head": "ac38317f431ed0b3311d77ba2000a26e2b4f62e1", "key": "a95992af7467", "at": (1797701768.0 - 3600, 1797701768.0 + 3600)}

def legacy_note(pr, head, proof, answer):
    """#4882: the one narrow exception to the console proof of repost_lost: exactly the LEGACY record (PR 4627's card key, its head, the OK
    option, a note without `via` written in LEGACY's time window before merge_ok.VIA_SINCE). The caller still demands the bot's ANSWERED line
    and uses it once. Every other note without a channel is a relayed answer: never."""
    import merge_ok as MO
    at, lo_hi = proof.get("at"), LEGACY["at"]
    return (str(pr) == LEGACY["pr"] and head == LEGACY["head"] and proof.get("key") == LEGACY["key"] and "via" not in proof
            and answer == MO.OK and proof.get("answer") == MO.OK and isinstance(at, (int, float)) and lo_hi[0] <= at <= lo_hi[1] and at < MO.VIA_SINCE)

def repost_lost(qcs=_UNSET, read=None, post=None, log=None):
    """#4790: the owner answered a merge-OK card (the App bot's `ANSWERED owner-q:<key> <OK|LATER>` line in the questions issue), but the answer
    record on a gated issue was lost (GitHub timeout, nothing queued): repost that record from the ANSWERED line, once, so the gate reads his answer.
    Only the trusted bot's line counts (never the owner login, never a chat quote), only a merge-OK card, only his two answers (merge_ok.owner_answered_line):
    the runner's closing lines (`retired:`, CLOSED_BY_RUNNER, a bare marker) are never reposted. An unreadable issue repairs nothing (the next tick reads again).
    The ANSWERED line alone is no proof (`owner_q.py answered` writes it as the App for any caller): the local note of his answer to this card's head
    (merge_ok.note_answer) must name the same key and answer with a `via` in merge_ok.CONSOLE_VIA (his console login, #2869); a relayed answer is never reposted.
    #4882: the one exception is legacy_note (exactly one old record: PR 4627's card, its head, OK, its note time), once.
    -> [(issue, key)] reposted (or queued) now; each is logged."""
    import merge_ok as MO
    qcs = question_comments() if qcs is _UNSET else qcs
    if qcs is None: return []
    read, log = read or comments, log or _log
    post = post or (lambda n, text: post_or_queue(n, text))
    st0 = _state()      # #4870: read once, not per card
    queued, out, ok = queued_keys(), [], set(st0.get("lost_ok") or [])   # lost_ok: `key:n` already seen with its record: never read again (no GraphQL per tick)
    notes, seen, used = st0.get("merge_answers") or {}, [], []
    # #4587: the bot's ANSWERED lines, read ONCE into {key: his answer, the first line per key} (was: every card searched every bot comment with its own regex)
    line_re = re.compile(rf"(?m)^\s*ANSWERED owner-q:([0-9a-f]{{12}})\s+({re.escape(MO.OK)}|{re.escape(MO.LATER)})\s*$")
    said = {}
    for l in trust.bots(qcs):
        for x in line_re.finditer(l.get("body") or ""): said.setdefault(x[1], x[2])
    for c in trust.only(qcs):
        b = c.get("body") or ""; m, mk = KEY_RE.search(b), MO.MARK_RE.search(b)      # #4870: the marker match is reused below
        if not (m and mk) or m[1] in queued: continue
        a = said.get(m[1])
        if not a: continue
        proof = notes.get(f"{mk[1]}:{mk[2]}")
        if not (isinstance(proof, dict) and proof.get("key") == m[1] and proof.get("answer") == a): continue
        legacy = f"{mk[1]}:{mk[2]}" if legacy_note(mk[1], mk[2], proof, a) else ""
        if proof.get("via") not in MO.CONSOLE_VIA and not (legacy and legacy not in (st0.get("legacy_reposted") or [])): continue   # #4790 review: no console proof, no repost (#4882: one old note, once)
        for n in dict.fromkeys(gates_of(b)):
            if f"{m[1]}:{n}" in ok: continue
            cs = read(n)
            if cs is None: continue
            if any(trust.answer_ok(x) and (r := record_answer(x.get("body"))) and r[0] == m[1] for x in cs): seen.append(f"{m[1]}:{n}"); continue
            post(n, answer_body(m[1], a, "repair")); out.append((n, m[1]))
            if legacy and proof.get("via") not in MO.CONSOLE_VIA: used.append(legacy)
            log(f"repost_lost owner-q:{m[1]} -> #{n} (record lost, reposted from the App's ANSWERED line, #4790" + (", old note without via, #4882)" if legacy and proof.get("via") not in MO.CONSOLE_VIA else ")"))
    if used:
        s = _state(); s["legacy_reposted"] = list(dict.fromkeys((s.get("legacy_reposted") or []) + used))[-50:]; _save(s)
    if seen:
        s = _state(); s["lost_ok"] = list(dict.fromkeys((s.get("lost_ok") or []) + seen))[-500:]; _save(s)
    return out

# ---------- #912: archive answered questions out of the pinned issue ----------
ARCHIVE_DAYS = 30
def archive_max(): return int(R.CFG.get("owner_q_archive_max", 100))

def _cid(c):
    m = re.search(r"issuecomment-(\d+)", c.get("url") or "")
    return m[1] if m else ""

def _iso(t):
    try: return int(time.mktime(time.strptime(t, "%Y-%m-%dT%H:%M:%SZ"))) - time.timezone
    except (TypeError, ValueError): return 0

def archive_plan(cs, now=None):
    """Pure: which comments of the questions issue move out. A question that is answered (ANSWERED line or the owner's reaction) and older
    than ARCHIVE_DAYS moves, with its ANSWERED lines; when the issue has more than archive_max() comments, every answered one moves.
    -> [{key, month, comments: [comment, ...]}] oldest first. Open questions and the owner's own free comments never move."""
    now = time.time() if now is None else now
    done = answered_keys(cs); big = len(cs) > archive_max(); out = {}
    for c in trust.only(cs):
        b = c.get("body") or ""; m = KEY_RE.search(b)
        if m and m[1] in done and not b.lstrip().startswith("ANSWERED"):
            t = _iso(c.get("createdAt"))
            if big or (t and now - t >= ARCHIVE_DAYS * 86400):
                out[m[1]] = {"key": m[1], "month": (c.get("createdAt") or "")[:7] or time.strftime("%Y-%m", time.localtime(now)), "comments": [c]}
    for c in trust.only(cs):
        b = c.get("body") or ""
        for k in out:
            if b.lstrip().startswith("ANSWERED") and re.search(rf"owner-q:{k}\b", b): out[k]["comments"].append(c)
    return sorted((v for v in out.values() if _cid(v["comments"][0])), key=lambda v: v["comments"][0].get("createdAt") or "")

def archive(apply=False, gh=None, now=None):
    """#912: dry-run by default (-> the plan, nothing written). apply=True: post each moved question (and its ANSWERED lines) into the issue
    'Questions for the owner (archive YYYY-MM)' (label standing, not pinned; created when missing), THEN delete the originals from the pinned issue.
    State follows: `archives` lists the archive issues (gate reads them too), `seen` drops by the moved comments, `posted` keys stay (never asked again).
    A question the owner reacted to keeps that reaction as a hidden marker in the archived copy. -> dict(plan=[...], moved=n)."""
    gh = gh or GH
    q = find_issue(gh)
    if q: touch(q, drop=True)          # #5312: the reactions copied into the archive come from a full read
    cs = comments(q, gh) if q else None
    if cs is None: return {"plan": [], "moved": 0, "error": "unreadable"}
    plan = archive_plan(cs, now)
    res = {"plan": [{"key": p["key"], "month": p["month"], "comments": len(p["comments"])} for p in plan], "moved": 0}
    if not apply or not plan: return res
    _settle_added(cs)                  # #6060: before the answered cards leave the issue it reads
    s = _state(); arch = dict(s.get("archive_by_month", {})); removed_idx = set()
    for p in plan:
        month = p["month"]; n = arch.get(month)
        if not n:
            gh("label", "create", creator.label("owner"), "--color", "ededed", "--force"); gh("label", "create", NL.MAILBOX, "--color", "ededed", "--force")
            rc, out = gh("issue", "create", "--title", f"{ARCH_TITLE}{month})", "--label", NL.MAILBOX + "," + creator.label("owner"), "--body",
                         "Archive of answered owner questions moved out of the pinned issue (#912). Not pinned; the gate still reads it.")
            m = re.search(r"/issues/(\d+)", out or "")
            if rc or not m: continue
            n = arch[month] = int(m[1])
            s = _state(); s["archive_by_month"] = arch; s["archives"] = sorted(set(s.get("archives", [])) | {n}); _save(s)
        ok = True
        for c in p["comments"]:
            body = c.get("body") or ""
            if c is p["comments"][0]:
                react = next((g.get("content") for g in c.get("reactionGroups") or [] if g.get("content") in ANSWER_REACTIONS and trust.OWNER in {u.get("login") for u in (g.get("users") or {}).get("nodes") or []}), "")
                if react:
                    at = reaction_times(c).get(react)
                    body += f"\n<!-- archived-reaction:{react}{' at=' + at if at else ''} -->"   # #2965: with its time when read
            rc, _ = gh("issue", "comment", str(n), "--body", R.redact(body)); ok = ok and rc == 0
        touch(n)
        if not ok: continue                           # never delete an original whose copy is not there
        for c in p["comments"]:
            rc, _ = (_api if _is_real_gh(gh) else gh)("api", "-X", "DELETE", f"repos/{R.REPO}/issues/comments/{_cid(c)}")
            if rc == 0: removed_idx.add(id(c)); res["moved"] += 1
    if removed_idx:
        touch(q, drop=True)
        gone = sum(1 for i, c in enumerate(cs[:s.get("seen", len(cs))]) if id(c) in removed_idx)
        s = _state(); s["seen"] = max(0, s.get("seen", len(cs)) - gone); _save(s)
    return res

def archive_tick(gh=None, now=None):
    """Watchdog: archive for real only after the owner's OK for the first move (`owner_q.py archive --apply` sets archive_ok); before that nothing moves."""
    if not _state().get("archive_ok"): return None
    return archive(True, gh, now)

# #5160: factory sessions post as the owner's account, mostly without MARK: a line start, the session footer or the ticket cleanup's mark gives a notice away
NOTICE_RE = re.compile(r"\A\s*(?:Runner|Observer|STATUS|RESULT|VERDICT|TEST|QUESTION):|_Generated by \[Claude Code\]|\(#2783\)\s*\Z")

def new_answers(cs, seen):
    """Pure: the owner's replies among the comments after the first `seen`: his account only (#5160: never the bot), without the tool's marks (MARK, question key,
    ANSWERED line) and not a factory notice (NOTICE_RE)."""
    tool = lambda b: MARK in b or KEY_RE.search(b) or b.lstrip().startswith("ANSWERED") or NOTICE_RE.search(b)
    return [c for c in cs[seen:] if trust.login(c) == trust.OWNER and not tool(c.get("body") or "")]

_PASS = threading.local()     # #4745: per thread, set only inside watch_pass (answers_tick, retire_merge_ok): the pass context (s = accepted cache age, gh, upd = the updated-issues memo; #4870: was _PASS_AGE)
RETIRE_CACHE_S = 120              # a retire pass accepts a cached comment list up to this old (never below CACHE_TTL)

UNCHANGED_KEEP_S = 3600           # #4745 fix round: a cached list up to this old is kept while GitHub says the issue was not updated after it was read
UNCHANGED_SKEW_S = 300            # an update this close before our read still counts as after it (clock skew, search index lag; #4870: about one watchdog loop)

def _updated_since(since):
    """#4745 fix round: {issue number: updatedAt epoch} of the current repo's issues updated since `since` (epoch), ONE read per pass and repo; None = unreadable or cut off."""
    memo = _PASS.__dict__.setdefault("upd", {}); k = repo_now()
    if k not in memo:
        iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since))
        rc, out = _g(getattr(_PASS, "gh", None))("issue", "list", "--state", "all", "--limit", "200", "--search", f"updated:>={iso}", "--json", "number,updatedAt")
        try: lst = json.loads(out) if rc == 0 and (out or "").strip() else None
        except ValueError: lst = None
        memo[k] = {int(d["number"]): _utc(d.get("updatedAt")) for d in lst if isinstance(d, dict) and "number" in d} if isinstance(lst, list) and len(lst) < 200 else None
    return memo[k]

def _utc(t):
    try: return calendar.timegm(time.strptime(t, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError): return float("inf")      # unparseable = treat as changed now

def _unchanged(n, now=None):
    """#4745 fix round: the cached comments of issue n (up to UNCHANGED_KEEP_S old, no write of ours since) when the pass's one updated-issues read says n did not change after
    that read; else None (read it). The watchdog loop is longer than RETIRE_CACHE_S, so without this every pass read every gated issue again."""
    now = time.time() if now is None else now
    e = _fresh_entry(n, now, UNCHANGED_KEEP_S)
    if not e: return None
    upd = _updated_since(now - UNCHANGED_KEEP_S)
    if upd is None: return None
    t = upd.get(int(n))
    return list(e["comments"]) if t is None or t < e["ts"] - UNCHANGED_SKEW_S else None

@contextlib.contextmanager
def watch_pass(gh=None):
    """#4745: ONE pass context for this thread (accepted cache age, gh, the one updated-issues memo); a nested call joins the open one, the outermost clears it."""
    if getattr(_PASS, "s", None) or getattr(_PASS, "on", False):     # nested: join the open pass (the outermost one sets and clears it)
        yield; return
    _PASS.s = max(CACHE_TTL, RETIRE_CACHE_S) if CACHE_TTL > 0 else None
    _PASS.gh, _PASS.upd, _PASS.on = gh, {}, True
    try: yield
    finally: _PASS.s, _PASS.gh, _PASS.upd, _PASS.on = None, None, {}, False

def retire_merge_ok(gh=None):
    with watch_pass(gh): return _retire_merge_ok(gh)

def _retire_merge_ok(gh=None):
    """#1389: every project's OPEN merge-OK question whose PR is merged/closed or whose head moved is marked done (ANSWERED line only: no answer
    for the owner, the gate is untouched) and leaves the owner's list. Never raises; an unreadable list or PR leaves the question. -> retired keys."""
    import merge_ok as MO
    out = []
    for repo in all_repos():
        try:
            with in_repo(repo), MO.pass_reads():             # #4587: one PR read per card (pr_live keeps the body and labels approver_working needs)
                qs = open_list(gh) or []
                gone = MO.retire_stale(qs, MO.pr_live, lambda key, text="": mark_answered(key, text, gh), rejected=MO.approver_rejected, rerouted=MO.approver_working, declined_head=MO.declined, conflicting=MO.pr_conflicting, fixed=MO.reject_to_fix,
                                     escalate=lambda q, pr, head: MO.escalate_rejected(q, pr, head, gh=gh))      # #3015: a rejected head's PASS card is replaced by the card that says the approver rejected
                out += gone + MO.retire_duplicates([q for q in qs if q["key"] not in gone], lambda key, text="": mark_answered(key, text, gh))      # #3935: a second card for a head the owner answered leaves his list (no answer recorded)
        except Exception as e: _log(f"retire_merge_ok {repo}: {type(e).__name__}: {e}")
    return out

def answers_tick(tell, gh=None, alarm=None):
    """Watchdog: the owner replied in the questions issue -> tell the orchestrator (reply + open questions) so it relays the answer.
    #4745 fix round 3: the whole tick is ONE pass (watch_pass): retire, repost_lost, the archive issues and the new-answer read share the one updated-issues search."""
    with watch_pass(gh): return _answers_tick(tell, gh, alarm)

def _answers_tick(tell, gh=None, alarm=None):
    flush_pending(gh)                                # gh=None here: queued answer records go out as the App only (#800), never via R.gh's owner fallback
    retire_merge_ok(gh)                              # #1389
    try: repost_lost()                               # #4790: an owner answer record lost after his yes is reposted from the App's ANSWERED line
    except Exception as e: _log(f"repost_lost failed: {e!r}")
    gh = gh or GH
    try: archive_tick(gh)                            # #912: no-op until the owner's OK for the first move
    except Exception: pass
    s = _state(); stuck = [p for p in s.get("pending", []) if p.get("tries", 0) >= ALARM_TRIES and not p.get("alarmed")]
    if stuck:                                        # #1329: ONE alarm line per question that keeps failing to post
        for p in stuck: p["alarmed"] = True
        _save(s)
        tell(f"ALARM: owner question not posted after {ALARM_TRIES} ticks: " + "; ".join(f"{p['window']}" for p in stuck))
    now = time.time(); s = _state(); late = [p for p in s.get("pending_answers", []) if now - p.get("at", now) >= ALARM_S and not p.get("alarmed")]
    for p in s.get("pending_answers", []): p.setdefault("at", now)          # records queued by an older runner get their clock now
    if late:                                         # #897: ONE alarm per record, to the orchestrator
        msg = f"ALARM: an owner answer record has waited {ALARM_S // 60}+ min in the queue ({len(late)}): the GitHub App cannot write ({app_why()}). The answer already counts (the gate reads the local chat record, #2634). Nothing is posted under the owner login (#800, #897); the question is not asked again."
        (alarm or tell)(msg)                         # #3356: alarm = alerts.py route (orchestrator, the inspector only as its fallback)
        for p in late: p["alarmed"] = True
    _save(s)
    with ghcache.quick(LONG_S):
        n = find_issue(gh)
        cs = comments(n, gh) if n else None
    if cs is None: return
    _settle_added(cs)                                # #6060
    s = _state(); seen = s.get("seen", len(cs))
    new = new_answers(cs, seen)
    if new:
        try: import journal_events; journal_events.on_owner_answers(R.RUNS, len(new))      # #2895: how many answers, never their text
        except Exception: pass
        try: import health_score; [health_score.event("answer", "orchestrator") for _ in new]   # #1224 H13: one event line per owner answer (counts only); never raises
        except Exception: pass
        tx = _state().get("texts", {})                    # #877: the text is in the private local store, not on GitHub
        qs = "; ".join(f"{q['key']} {q['window']}: {(tx.get(q['key'], {}).get('text') or q['text'])[:120]}" for q in open_questions(cs)) or "none"
        tell("OWNER ANSWERED in 'Questions for the owner' (#%d): %s\nOpen questions: %s\nRelay it to the waiting window/issue, then "
             "python tools/runner/owner_q.py answered <key> \"<answer>\"." % (n, " | ".join((c.get("body") or "")[:300] for c in new), qs))
    if seen != len(cs) or "seen" not in s:
        s = _state(); s["seen"] = len(cs); _save(s)

def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    if argv[:1] == ["ask"] and "--repo" in argv[:-1]:          # #977: ask --repo <project> <window> "<question>": that project's own questions issue
        i = argv.index("--repo"); repo = repo_of(argv[i + 1]); rest = argv[:i] + argv[i + 2:]
        if not repo: print(f"unknown project '{argv[i + 1]}'; known: {', '.join(console_projects())}"); return 2
        with in_repo(repo): return main(rest)
    if argv[:1] == ["gate"] and (len(argv) == 2 or argv[2:] == ["--yes"]) and (m := re.match(r"^(.*)#(\d+)$", argv[1])) and m[1]:   # #977: gate <project|owner/repo>#n
        repo = repo_of(m[1])
        if not repo: print(f"unknown project '{m[1]}'; known: {', '.join(console_projects())}"); return 2
        with in_repo(repo): return main(["gate", f"#{m[2]}", *argv[2:]])
    why = keep = ""; cf = {}; urgent = False
    if argv[:1] == ["ask"]:      # #3399: --why "<one or two sentences>" --keep money|secret|privacy|delete|account-click|settings|merge-system|judgment [--urgent]
        import owner_why as OW
        argv, why, keep = OW.split_flags(argv)
        if OW.check(keep): print(OW.REFUSAL); return 2                         # the Owner load rule in code: no KEEP kind = the orchestrator decides
        if keep in OW.DECIDED and _self_managed():                             # #5487
            print(OW.REFUSAL + " (self-managed: take the recommended option and report it in one line)"); return 2
        urgent = "--urgent" in argv; argv = [a for a in argv if a != "--urgent"]     # #5487: only this skips the one daily round
        import owner_card as OC
        argv, cf = OC.split_flags(argv)                                        # #3737: --title --reco --yes --no [--why-you]
    gates = []
    if argv[:1] == ["ask"] and "--gates" in argv:     # #630: ask ... --gates 64,65
        i = argv.index("--gates"); gates = [int(x) for x in re.findall(r"\d+", argv[i + 1])] if i + 1 < len(argv) and re.fullmatch(r"#?\d+(,#?\d+)*", argv[i + 1].replace(" ", "")) else []
        if not gates: print("usage: --gates needs issue numbers, e.g. --gates 64,65"); return 2     # #3105: never silently ignored
        argv = argv[:i] + argv[i + 2:]
    rnd = ""
    if argv[:1] == ["ask"] and "--round" in argv[:-1]:     # #1079: ask ... --round voice|story|screen|weekly-report [--min 5]: a judgment question for the owner round
        import owner_round as ORD
        i = argv.index("--round"); kind = argv[i + 1]; argv = argv[:i] + argv[i + 2:]; mins = None
        if "--min" in argv[:-1]: j = argv.index("--min"); mins = argv[j + 1]; argv = argv[:j] + argv[j + 2:]
        try: rnd = " " + ORD.marker(kind, int(mins) if mins is not None else None)
        except ValueError as e: print(e); return 2
    card = None
    if len(argv) == 3 and argv[0] == "ask" and CARD_CHECK:      # #3737: every field, short, in Hebrew; else refused, nothing posted, the alarm goes to the orchestrator
        full = {**cf, "asked": re.sub(r"^QUESTION:\s*", "", argv[2]), "why": why, "why_you": cf.get("why_you") or OW.KEEP.get(keep, "")}
        bad = OC.problems(full)
        if bad:
            card_alarm(f"#3737: no owner card for {argv[1]}: {'; '.join(bad)}.", argv[1])
            print("refused: the card is not complete or not in Hebrew (" + "; ".join(bad) + "). " + OC.usage()); return 2
        card = OC.card_of(full)
    if len(argv) == 3 and argv[0] == "ask":
        url = post(argv[1], "QUESTION: " + re.sub(r"^QUESTION:\s*", "", argv[2]) + rnd, gates=gates, why=why, keep=keep, card=card, why_you=(cf.get("why_you") or "") if card else "", release=urgent, urgent=urgent)
        if isinstance(url, Refused): print("refused: not an owner decision, sent to the orchestrator"); return 0
        if isinstance(url, Held): print(url); return 0      # #4597: held for the 09:00 round
        print(url or ("already posted" if url == "" else _busy_text())); return 0
    if argv == ["open"]:
        qs = open_list()
        if qs is None: print("unreadable, retry: could not read GitHub (gh), this is NOT 'no open questions'" + (": " + LAST_WHY if LAST_WHY else "")); return 1
        rows = [f"{q['key']}  {q['window']}  {q['text']}  {q['url']}" for q in qs] + [f"{k}  answered, record queued (the App posts it when it can write)" for k in sorted(queued_keys())]   # #897
        print("\n".join(rows) or "no open questions"); return 0
    if len(argv) in (2, 3) and argv[0] == "answered":
        import codex_role, role_switch
        if (me := os.environ.get("OREN_ROLE")) and codex_role.on_codex(me, R.RUNS): print(f"refused: {role_switch.NO_ANSWER}"); return 2
        ok = mark_answered(argv[1], argv[2] if len(argv) == 3 else "")
        print("marked answered" if ok else "could not mark now (no App token or gh failed): queued, the watchdog posts it as the App"); return 0 if ok else 1
    if argv[:1] == ["notgate"]:                              # #3607: owner_q.py notgate KEY "reason"
        if len(argv) != 3 or not re.fullmatch(r"[0-9a-f]{12}", argv[1]) or not argv[2].strip(): print('usage: owner_q.py notgate <KEY> "<reason>"'); return 2
        r = mark_notgate(argv[1], argv[2].strip())
        if r is None: print(f"unknown card key {argv[1]}: nothing written"); return 2
        print("marked not a gate card" if r else "queued: the watchdog posts it as the App"); return 0
    if argv[:1] == ["sweep"] and set(argv[1:]) <= {"--apply"}:          # #2379: python3 tools/runner/owner_q.py sweep [--apply]: close open cards that are no owner decision
        r = sweep("--apply" in argv)
        print("unreadable, retry" if r is None else (f"{len(r)} card(s) not an owner decision: " + " ".join(r) if r else "no open card is a non-decision")); return 1 if r is None else 0
    if argv[:1] == ["replace"]:                              # #2589: owner_q.py replace <KEY> "<question>": retire an open card, post a new one for its window
        if len(argv) != 3 or not argv[2].strip(): print('usage: owner_q.py replace <KEY> "<question>"'); return 2
        url, err = replace(argv[1], argv[2])
        if err: print(err); return 1
        print(url or _busy_text()); return 0
    if argv[:1] == ["drop"]:                                 # #1117: python3 tools/runner/owner_q.py drop KEY "reason"
        if len(argv) != 3 or not argv[2].strip(): print('usage: owner_q.py drop <KEY> "<reason>"'); return 2
        if drop_pending(argv[1], argv[2]): print(f"dropped pending question {argv[1]}"); return 0
        print(f"no pending question with key {argv[1]}"); return 1
    if argv[:1] == ["archive"]:                              # #912: dry-run unless --apply (the first --apply needs the owner's OK)
        apply = "--apply" in argv
        if apply: s = _state(); s["archive_ok"] = True; _save(s)
        r = archive(apply); print(json.dumps(r, ensure_ascii=False)); return 0 if "error" not in r else 1
    if argv == ["repair-lost"]:                              # #4790: repost lost answer records now (the watchdog does it every tick)
        print(f"reposted: {repost_lost() or 'nothing lost'}"); return 0
    if len(argv) >= 2 and argv[0] == "repair":              # #897: python3 tools/runner/owner_q.py repair KEY KEY (the two 28 Nov answers)
        done = repair([k for k in argv[1:] if re.fullmatch(r"[0-9a-f]{12}", k)]); print(f"re-posted as the App (or queued): {done or 'nothing to repair'}"); return 0
    if len(argv) == 4 and argv[0] == "gate" and argv[2] == "--pr":      # #5429: the merge guard's own answer for that PR's current head
        n, pr = int(argv[1].lstrip("#")), int(argv[3].lstrip("#"))
        try: st, head, why = R.pr_owner_gate(n, pr)
        except Exception as e: st, head, why = "error", "", f"{type(e).__name__}: {e}"
        if st == "error": print(f"unreadable, retry: this is NOT an answer: {why}"); return 2
        if st == "open": print(f"OPEN: the merge guard's owner gate lets head {head[:7]} of PR #{pr} through for #{n}"); return 0
        print(f"CLOSED: {why}"); return 1
    if argv[:1] == ["gate"] and (len(argv) == 2 or argv[2:] == ["--yes"]):
        n = int(argv[1].lstrip("#"))
        ics, qcs = gate_read(n)                              # #908: retried with a longer timeout
        if qcs is None or ics is None: print("unreadable, retry: could not read GitHub (gh), this is NOT an answer" + (": " + LAST_WHY if LAST_WHY else "")); return 2
        local = local_chat(); rows = answer_rows(n, ics, qcs, local); yes_only = len(argv) == 3
        last = deciding(rows, yes_only)
        if last in OPENS and held_by_card(n, qcs):          # #6060: only the answers to the gate's own cards count and are printed (yes_gate reads this line)
            rows = answer_rows(n, ics, _own_cards(n, qcs), local); last = deciding(rows, yes_only)
            if not rows: print(f"CLOSED: only a question without --gates {n} was answered; the card that gates #{n} still waits"); return 1
        got = [r[1] for r in rows]
        if got and last not in OPENS:     # #2838, #5701
            why = {"no": "the owner said no / not now", "choice": "the owner picked an option, that is no yes"}.get(rows[-1][2] if last is None else last, "the owner's last answer is unclear (no yes, no option of the card): it opens nothing")
            print(f"CLOSED: {why} for #{n}: " + " | ".join(got)); return 1
        print(("OPEN: " + " | ".join(got)) if got else f"CLOSED: no owner_q answer for #{n} (free comments never count, #608)")
        if got: print(f"(about the task, not a PR head; what may merge: owner_q.py gate '#{n}' --pr <PR>)")
        return 0 if got else 1
    print(__doc__); return 2

READ_CMDS = ("open", "gate")      # #2270: the read commands of the CLI

def cli_reads(argv):
    """#2270: True when this command line only READS (open, gate, also `gate project#n` and `--repo X open`): it runs in ghcache.cli_mode."""
    a = list(argv)
    if a[:1] == ["--repo"]: a = a[2:]
    return bool(a) and a[0] in READ_CMDS

if __name__ == "__main__":
    with (ghcache.cli_mode() if cli_reads(sys.argv[1:]) else contextlib.nullcontext()):    # #2270: a limited GitHub never holds the CLI for minutes
        sys.exit(main(sys.argv[1:]))
