"""#6570 The owner's 'no' that only narrows a task ('no, finish the rest without it') does not hold a reviewed PR for good.
merge.merge_block calls step() for a closed gate: it starts ONE separate Opus check with a one-time code (like the merge approver). The check reads the task, his recorded answer and the
diff of the exact head and writes CONFIRM (this head leaves the declined part out) or REFUSE on the PR. owner_q.merge_gate then leaves that one card out of the gate (merge_state `lifted`).
A confirmation is bound to PR + head + card + answer (time included) and carries only over a clean merge of main. Everything else about the gate, the review, CI and the approver stays.
The state (.runs/<n>/narrow_no.json) holds the codes: never on GitHub. The private card text is given to nobody: a check that cannot tell what was declined refuses.
"""
import hashlib, json, re, sys, time
import atomic_io as AW
import trust

STATE = "narrow_no.json"
WAITING = "waiting for the narrow-answer check (#6570)"      # merge.unreadable_gate and mergegap.retry_later: wait and try again, no refusal
TRIES = 2                                                    # a silent check is started once more, then the gate stays closed with a line on the issue

def _R():
    if "runner" not in sys.modules: import runner
    return sys.modules["runner"]

# The whole answer must have this form (a fixed set of words, like owner_q.YES_WORDS): refusal, separator, [not this part], go on, the rest, without it. Any other word = an ordinary 'no'.
_HE = (r"לא\s*[,.;:!–-]+\s*(?:(?:לא )?(?:את )?(?:זה|החלק הזה)[,.;]? )?(?:רק |בבקשה |אבל )*"
       r"(?:להשאיר|ת?השאירו?|תשאירו?|לסיים|תסיימו?|סיימו?|להמשיך|תמשיכו?|המשיכו?|לעשות|תעשו?|לגמור|תגמרו?|להשלים|תשלימו?|לתקן|תתקנו?|למזג|תמזגו?) "
       r"(?:עם )?(?:את )?(?:כל )?ה?(?:שאר|יתר)(?: ה\w+){0,2} (?:בלי|ללא) (?:זה|זאת|החלק הזה|את זה)(?: בבקשה)?")
_EN = (r"no\s*[,.;:!–-]+\s*(?:(?:not|skip) (?:it|this|that)(?: part)?[,.;]? )?(?:just |only |please |and |but )*"
       r"(?:finish|complete|keep|leave|continue|do|merge|ship)(?: with)?(?: all)? (?:the )?(?:rest|other parts|remaining parts)(?: of (?:the |this |that )?\w+)? without (?:it|this|that)(?: part)?(?: please)?")
NARROW_RE = re.compile(rf"(?:\d\)\s*)?(?:{_HE}|{_EN})\s*[.!]?", re.I)

def _plain(answer):
    t = re.sub(r" \(inspector chat(?:, local)?\)$", "", answer or "")
    return " ".join(re.sub(r"[(\[](?:מומלץ|recommended)[)\]]", " ", t, flags=re.I).split())

def narrows(answer):
    """Pure: True only for an answer that itself says both 'not this part' and 'finish the rest without it'."""
    return bool(NARROW_RE.fullmatch(_plain(answer)))

def answers(n, ics, qcs, local=None):
    """[(card key, answer id, is it on GitHub)] of the cards about task n whose latest answer narrows and is still his last word: no later 'no' or unclear answer of his on the gate.
    Never a merge-OK or approver-reject card, a card marked not-a-gate, or a card that holds more than one question."""
    import owner_q as OQ
    out, ng, rows = [], OQ.notgate_keys(qcs), OQ.answer_rows(n, ics, qcs, local)
    more = OQ._state().get("more") or {}
    for c in trust.only(qcs):
        b = c.get("body") or ""; m = OQ.KEY_RE.search(b)
        if not m or m[1] in ng or more.get(m[1]) or not OQ._card_of(b, n) or OQ.is_protected_card(b): continue
        mine = OQ.answer_rows(n, ics, [c], local)
        if not mine or mine[-1][2] != "no" or not narrows(mine[-1][1]): continue
        later = rows[len(rows) - rows[::-1].index(mine[-1]):]
        if any((k or gated) and k not in OQ.OPENS and not (k == "no" and narrows(a)) for _t, a, k, gated in later): continue
        text, on = _plain(mine[-1][1]), OQ.answer_rows(n, ics, [c], None)
        out.append((m[1], hashlib.sha256(f"{m[1]}|{text}|{mine[-1][0]}".encode()).hexdigest()[:16], bool(on) and _plain(on[-1][1]) == text))
    return out

def _file(n): return _R()._resume_file(n, STATE)

def _load(n):
    try: d = json.loads(_file(n).read_text(encoding="utf-8"))
    except (OSError, ValueError): return []
    return [r for r in d if isinstance(r, dict) and isinstance(r.get("tries"), list)] if isinstance(d, list) else []

def _save(n, recs):
    f = _file(n); f.parent.mkdir(parents=True, exist_ok=True); AW.write_text(f, json.dumps(recs[-50:]))

def _find(recs, pr, head, key, aid):
    """The record that speaks for this head: its own, else the newest one of a head since which only main moved (the approver's own test, mechsync.only_main_moved)."""
    import mechsync
    R = _R()
    same = [r for r in reversed(recs) if (r.get("pr"), r.get("card"), r.get("answer")) == (int(pr), key, aid)]
    if own := next((r for r in same if r.get("head") == head), None): return own
    if not same: return None
    try:
        git = R._pr_git(pr)
        return next((r for r in same if mechsync.only_main_moved(git, r["head"], head, f"{R.REMOTE}/{R.BRANCH}")), None)
    except Exception: return None      # unreadable: nothing carries

def verdict(rec, comments, trusted):
    """Pure: ('confirmed' | 'refused' | 'none', reason) from the runs the runner started for this record (their one-time codes). A refusal of any run stands."""
    import approver
    got = []
    for t in rec["tries"]:
        c = approver.approver_comment(t.get("code"), comments, trusted)
        body = (c or {}).get("body") or ""
        lines = re.findall(r"(?m)^narrow-no PR #(\d+) head ([0-9a-f]{40}) card ([0-9a-f]{12}) (CONFIRM|REFUSE) ([0-9a-f]{16})[ \t]*\r?$", body)
        if len(lines) != 1 or lines[0][:3] != (str(rec["pr"]), rec["head"], rec["card"]) or lines[0][4] != t["code"]: continue
        why = re.search(r"(?m)^REASON:[ \t]*(.+)$", body)
        got.append((lines[0][3], why[1].strip() if why else "no reason given"))
    return next((("refused", w) for v, w in got if v == "REFUSE"), ("confirmed", "") if got else ("none", ""))

def confirmed(n, pr, head, ics, qcs, local=None):
    """The keys of the cards whose hold is lifted for exactly this PR head. Reads only; any doubt = none. No GitHub read when no check was ever started for the task."""
    try:
        if ics is None or qcs is None or not (recs := _load(n)): return set()
        R, cs, out = _R(), None, set()
        for key, aid, _on in answers(n, ics, qcs, local):
            if not (rec := _find(recs, pr, head, key, aid)): continue
            if cs is None and (cs := R._pr_comments(pr)) is None: return set()
            if verdict(rec, cs, R._trusted)[0] == "confirmed": out.add(key)
        return out
    except Exception as e:
        _R().log_line(f"#6570: PR #{pr}: the narrow-answer check could not be read: {type(e).__name__}: {e}"); return set()

def prompt(n, pr, head, key, code, repo, pr_repo, rules):
    line = f"narrow-no PR #{pr} head {head} card {key}"
    return (f"You check ONE thing about PR #{pr} in {pr_repo} (task #{n} of {repo}), as a separate Opus run: not the worker, not the reviewer. Read-only: change no files, push nothing, merge nothing. "
            f"The owner answered a question about the task with a no that lets the rest go on without the part he declined. His answer is the App bot's record on the task that names owner-q:{key}. "
            f"Read the task with that record (`python3 tools/runner/view.py issue {n}`; if GraphQL is refused, `gh api repos/{repo}/issues/{n}` and its comments, trusting only the owner and the App bot) "
            f"and the whole diff of exactly head {head} (`gh pr diff {pr} --repo {pr_repo}`; when the PR has another head by now, `gh api repos/{pr_repo}/compare/{_R().BRANCH}...{head} -H 'Accept: application/vnd.github.diff'`). "
            "What exactly did he decline, and does this head leave it out completely, also under another name or by another way? CONFIRM only when the task and his answer clearly say what he declined and nothing in the diff "
            "does it. If you cannot tell what he declined, cannot read the whole diff, or are unsure, REFUSE. "
            "Do not judge anything else: the review, CI and the merge approver do that. "
            f"Post ONE PR comment (`gh pr comment {pr} --repo {pr_repo}`) with a line `REASON: <one plain English sentence, no quote of the owner's words>` and below it, on its own plain line, exactly "
            f"`{line} CONFIRM {code}` or `{line} REFUSE {code}`. The code {code} is secret until that comment: write it nowhere else. Never edit the comment. " + rules)

def _start(n, pr, head, key, aid, recs, rec, log):
    """Start the check of this head (rec = its record when an earlier run was silent). The code is saved before the start, so a start that reports a failure but runs still counts."""
    import approver
    R = _R()
    live = R.head_oid_live(pr)
    if re.fullmatch(r"[0-9a-f]{40}", live or "") and live != head: return      # the head moved: the next pass asks about the new one
    if rec is None or rec["head"] != head: rec = {"pr": int(pr), "head": head, "card": key, "answer": aid, "tries": []}; recs.append(rec)
    rec["tries"].append({"code": (code := approver.new_code(())), "at": time.time(), "ran": True}); _save(n, recs)
    res = R.remote.start(n, prompt(n, pr, head, key, code, R.REPO, R.cur_repo(), R.remote.NO_MERGE), str(R.MAIN_CHECKOUT), name=f"narrow-{pr}", model="opus", effort="medium")
    if not (res.get("ok") or res.get("pending")):
        rec["tries"][-1]["ran"] = not res.get("limit"); _save(n, recs)          # a limit started nothing: not counted, tried again after the answer window
    R.log_to(log, f"[runner] #6570: PR #{pr} head {head[:7]}: narrow-answer check " + ("started" if res.get("ok") or res.get("pending") else f"start failed: {str(res.get('error', ''))[:160]}"))

def _tell(n, pr, recs, rec, why):
    """One line on the task that says why the gate stays closed, once per record. The reason is a model's text: it can write no marker, no mention and no second line."""
    if rec.get("told"): return
    why = " ".join(re.sub(r"[<>@`]", "", why).split())[:200]
    if not _R().gh("issue", "comment", str(n), "--body", f"Runner (#6570): the owner gate stays closed for PR #{pr} head {rec['head'][:7]}: the check of his answer said: {why}")[0]: rec["told"] = True; _save(n, recs)

def step(n, pr, head, approver_ok=False, no_owner_ok=False, log=None):
    """The gate of task n is closed for this reviewed head (only merge.merge_block calls it). -> the text to wait with, or '' = the ordinary closed gate stands.
    Starts the check only when his narrowing answer is the only thing that holds the gate. Never raises."""
    import owner_q as OQ
    R = _R()
    try:
        ics, qcs = OQ.gate_read(n)
        if ics is None or qcs is None: return ""
        local = OQ.local_chat(); found = answers(n, ics, qcs, local)
        if not found or OQ.merge_state(n, ics, qcs, local, approver_ok, pr, head, no_owner_ok, lifted={k for k, _a, _o in found}) not in ("none", "open"): return ""
        wait = False
        with R.starts.approver_lock(n, R.RUNS):
            recs, cs = _load(n), None
            for key, aid, on_github in found:
                rec = _find(recs, pr, head, key, aid)
                if rec is None:
                    if on_github: _start(n, pr, head, key, aid, recs, None, log)      # else his record is still on its way: the check could not read it
                    wait = True; continue
                if cs is None and (cs := R._pr_comments(pr, log)) is None: return f"cannot read PR #{pr} comments (the narrow-answer check, #6570)"
                st, why = verdict(rec, cs, R._trusted)
                if st == "confirmed": continue
                if st == "refused": _tell(n, pr, recs, rec, why); return ""
                if time.time() - rec["tries"][-1]["at"] < R.APPROVER_ANSWER_MIN * 60: wait = True
                elif sum(bool(t.get("ran")) for t in rec["tries"]) < TRIES: _start(n, pr, head, key, aid, recs, rec, log); wait = True
                else: _tell(n, pr, recs, rec, f"no answer from the check, started {TRIES} times"); return ""
        return f"{WAITING}: PR #{pr} head {head[:7]}, task #{n}" if wait else ""
    except Exception as e:
        R.log_to(log, f"[runner] #6570: PR #{pr}: narrow-answer check: {type(e).__name__}: {e}"); return ""
