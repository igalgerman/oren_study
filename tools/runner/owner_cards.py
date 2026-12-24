"""#2781 the owner's merge cards: ONE short list (a line per PR, one plain sentence why it is his) and the 7-day audit.
  python3 tools/runner/owner_cards.py list            open PRs that are the owner's now (Hebrew, one line each; empty = nothing waits)
  python3 tools/runner/owner_cards.py table          the open merge-OK cards as ONE table, a row per PR (#3596, the daily owner round)
  python3 tools/runner/owner_cards.py answer <table id> "1,2,1" --quote "<his words>"   one answer per row (1 = approve, 2 = not now) of the table with that id
  python3 tools/runner/owner_cards.py audit [days]    every PR updated in the last `days` (default 7): the rule that sent it to the owner (old rule),
                                                      and whether the narrower rule (approver.comment_only) still needs him
Read-only except `answer` (it records the owner's answers through qwin.chat_answer, once per shown row): GitHub REST reads only otherwise. No play data: PR numbers, titles, file paths and rule names only."""
import calendar, hashlib, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

def _names(labels): return [l.get("name") if isinstance(l, dict) else l for l in labels or []]

def reason(files, labels, patches, narrow=True):
    """Pure: '' when the owner is not needed, else the english reason (the rule that triggered): the owner_reason rules, or a Tier R label."""
    import merge_rules
    why = merge_rules.owner_reason(files, labels, patches, narrow)
    if why: return why
    return "carries the owner-merge / no-automerge label" if {"owner-merge", "no-automerge"} & set(_names(labels)) else ""

def classify(rows):
    """Pure: rows [{number, title, files, patches, labels}] -> [{number, title, owner, owner_before, why, why_before, he}]; `before` = the rule without comment_only."""
    import owner_areas
    out = []
    for r in rows:
        if r.get("unread"):                                   # #4851: GitHub could not be read now: not the owner's, retry later (never 'no readable file list')
            out.append({"number": r["number"], "title": r.get("title") or "", "owner": False, "owner_before": False, "why": "", "why_before": "", "he": "", "unread": True}); continue
        now = reason(r.get("files"), r.get("labels"), r.get("patches"), True)
        before = reason(r.get("files"), r.get("labels"), r.get("patches"), False)
        out.append({"number": r["number"], "title": r.get("title") or "", "owner": bool(now), "owner_before": bool(before), "why": now, "why_before": before,
                    "he": owner_areas.plain_he(now, r.get("labels")) or "שינוי במנגנון המיזוג או בתהליכי העבודה" if now else ""})
    return sorted(out, key=lambda d: d["number"])

UNREAD_HE = "לא ניתן לקרוא את השינוי מ-GitHub כרגע, נסו שוב בעוד כמה דקות"    # #4851: one plain line, no owner reason

def short_list(rows):
    """Pure: one line per owner card: '#n title - אצלך כי: <plain sentence>'. No cards -> one plain line."""
    d_all = classify(rows)
    cards, unread = [d for d in d_all if d["owner"]], [d for d in d_all if d.get("unread")]
    if not cards and not unread: return "אין כרגע שינויים שמחכים לאישורך."
    return "\n".join([f"#{d['number']} {d['title'][:70]} - {UNREAD_HE}" for d in unread] + [f"#{d['number']} {d['title'][:70]} - אצלך כי: {d['he']}" for d in cards])

def with_waits(text, waits):
    """Pure (#4549): the card list plus one line per open ask that waits on the owner (NEEDS OWNER / NEEDS YOU, from msg.waiting_owner); roles, id and minutes only."""
    return text + ("\nמחכים לתשובתך (שאלות בין תפקידים):\n" + "\n".join(waits) if waits else "")

def audit_table(rows):
    """Pure: a markdown table, one row per PR that was the owner's under the old rule or is now: the trigger and whether the owner is still needed."""
    lines = ["| PR | title | old trigger rule | owner needed now? |", "|---|---|---|---|"]
    for d in classify(rows):
        if d.get("unread"):
            lines.append(f"| #{d['number']} | {d['title'][:60].replace('|', '/')} | - | unknown: could not read the file list now, retry |"); continue
        if not (d["owner"] or d["owner_before"]): continue
        now = ("yes: " + d["why"]) if d["owner"] else "no (narrower rule: comment-only edit or test time-budget file)"
        lines.append(f"| #{d['number']} | {d['title'][:60].replace('|', '/')} | {d['why_before'] or '-'} | {now} |")
    return "\n".join(lines)

def _rows(days=None, state="open"):
    import runner as R
    cut = time.time() - days * 86400 if days else 0
    prs = []
    for page in range(1, 6):                                  # up to 500 PRs, newest update first
        rc, out = R.run(["gh", "api", f"repos/{R.REPO}/pulls?state={state}&sort=updated&direction=desc&per_page=100&page={page}"])
        batch = json.loads(out or "[]") if rc == 0 else []
        prs += batch
        if len(batch) < 100 or (cut and calendar.timegm(time.strptime(batch[-1]["updated_at"], "%Y-%m-%dT%H:%M:%SZ")) < cut): break
    prs = [p for p in prs if not (cut and calendar.timegm(time.strptime(p["updated_at"], "%Y-%m-%dT%H:%M:%SZ")) < cut)]
    def one(p):
        files, pt, st = R._approver_files_read(p["number"])  # 2 reads per PR (info + one page of files), the cost that made `list` take minutes when done one PR after the other (#3958)
        if st == "failed": files, pt, st = R._approver_files_read(p["number"])   # #4851: a failed read (transient) is read once more
        # 'cut' (GitHub lists fewer files than the PR changed, over 3000) -> [] -> 'no readable file list' -> the owner; still 'failed' -> unread: a retry line, not the owner's
        return {"number": p["number"], "title": p["title"], "files": files or [], "patches": pt, "labels": p.get("labels") or [], "unread": st == "failed"}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as ex: rows = list(ex.map(__import__("ghcache").carry(one), prs))   # map keeps the PR order
    return rows

# ---- #3596 point 4: the merge-OK cards left for the day are ONE table in the owner round, one answer per row ----
ROW_RE = re.compile(r"PR #(\d+) - (.*?)\. (?:בדיקה עצמאית|סקירת הקוד):")
import owner_why
WHY_RE = owner_why.MERGE_YOU_RE

def merge_rows(open_qs):
    """Pure: the open merge-OK questions (owner_q.open_list rows) -> [{n, pr, title, head, why, key}] ordered by PR, n = 1.. (the row number the owner answers by)."""
    import merge_ok
    out = []
    for q in open_qs or []:
        if not isinstance(q, dict): continue
        t = q.get("text") or ""
        if not merge_ok.is_merge_ok(t): continue
        m = ROW_RE.search(t); mk = merge_ok.mark_of(t) or merge_ok.mark_of(q.get("en"))
        h = re.search(r"גרסה ([0-9a-f]{7})\.", t)
        if not m: continue
        out.append({"pr": int(m[1]), "title": m[2].strip(), "head": h[1] if h else (mk[1][:7] if mk else ""), "why": (WHY_RE.search(t) or ["", ""])[1].strip(), "key": q.get("key") or "", "note": merge_ok.carry_note(int(m[1]))})
    out.sort(key=lambda r: (r["pr"], r["key"]))
    return [{**r, "n": i} for i, r in enumerate(out, 1)]

def table_id(rows):
    """Pure: a short id of exactly the rows shown (PR, version and card key of each, in order). The answer carries it: if the list changed since he saw it (a card answered, retired
    or added, a head moved) the id differs and nothing is recorded, so a digit can never land on a PR or version he was not shown."""
    return hashlib.sha1("|".join(f"{r['pr']}:{r['head']}:{r['key']}" for r in rows).encode()).hexdigest()[:8]

def day_table(open_qs):
    """Pure: ONE markdown table of every open merge-OK card (a row per PR: number, PR, what, why it is his, version) and the one-line how-to-answer. No card -> one plain line."""
    import merge_ok
    rows = merge_rows(open_qs)
    if not rows: return "אין כרגע אישורי מיזוג שמחכים לך."
    lines = ["| # | PR | מה משתנה | אצלך כי | גרסה |", "|---|---|---|---|---|"]
    lines += [f"| {r['n']} | #{r['pr']} | {r['title'][:80].replace('|', '/')}{(' (' + r['note'] + ')') if r.get('note') else ''} | {(r['why'] or '-')[:60].replace('|', '/')} | {r['head']} |" for r in rows]
    lines.append(f"תשובה אחת לכל שורה, לפי הסדר (למשל {','.join(['1'] * len(rows))}): 1 = {merge_ok.OK}, 2 = {merge_ok.LATER}.")
    lines.append(f"קוד הטבלה: {table_id(rows)}")
    return "\n".join(lines)

def picks(rows, text):
    """Pure: '1,2,1' (or spaces) -> [(key, option)] per row in row order; None when the count is not the row count or a digit is not 1 or 2 (then nothing is recorded)."""
    import merge_ok
    parts = [x for x in re.split(r"[\s,;]+", (text or "").strip()) if x]
    if not rows or len(parts) != len(rows) or any(x not in ("1", "2") for x in parts): return None
    return [(r["key"], merge_ok.OK if x == "1" else merge_ok.LATER) for r, x in zip(rows, parts)]

def answer_rows(rows, tid, text, quote, answer):
    """Records one answer per row through `answer(key, option, quote) -> (rc, msg)` (the inspector's chat path qwin.chat_answer; it refuses anyone else). `tid` = the table id he was
    shown: it must equal the id of `rows` read again now, else the list moved and NOTHING is recorded (show the table again). -> 0 all recorded, 1 a row was refused / not recorded
    (printed), 2 bad input (nothing recorded: another table, wrong count, a digit that is not 1 / 2, or no quote of his own words)."""
    if tid != table_id(rows): print("nothing recorded: the list of cards changed since the table was shown (table id differs). Show the table again."); return 2
    ps = picks(rows, text)
    if ps is None or not (quote or "").strip(): print("nothing recorded: one answer per row (1 or 2) and --quote with his words are required"); return 2
    rc = 0
    for (key, option), r in zip(ps, rows):
        c, msg = answer(key, option, quote)
        print(f"#{r['pr']} (row {r['n']}): {option}: {msg}")
        if c: rc = 1
    return rc

def main(argv):
    if argv[:1] == ["list"]:
        import msg
        print(with_waits(short_list(_rows()), msg.waiting_owner())); return 0
    if argv[:1] == ["table"]:
        import owner_q as OQ; qs = OQ.open_list()
        if qs is None: print("unreadable, retry: GitHub could not be read (this is not 'no card')"); return 1
        print(day_table(qs)); return 0
    if argv[:1] == ["answer"] and len(argv) >= 3:
        import owner_q as OQ, qwin; qs = OQ.open_list()
        if qs is None: print("unreadable, retry: GitHub could not be read"); return 1
        quote = argv[argv.index("--quote") + 1] if "--quote" in argv[:-1] else ""
        return answer_rows(merge_rows(qs), argv[1], argv[2], quote, qwin.chat_answer)
    if argv[:1] == ["audit"]:
        days = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 7
        print(audit_table(_rows(days, "all"))); return 0
    print(__doc__); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
