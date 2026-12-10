"""#2644 the owner-only areas, in ONE place. The owner confirmed (6 Dec 2026): a PR that is CI-green and passed an Opus medium+ review merges by
itself unless it touches one of these areas; those stay owner cards, and the card says which area in plain words.
  1 settings: CLAUDE.md, settings, permissions        2 secrets            3 money            4 privacy (the kid's data)
  5 force push / bypassing checks (+ irreversible deletes, the approval rules, workflows' permissions)
  6 stable release      7 hardware      8 outward sends      9 the three-repos cutover      10 owner scripts (#2837)
Areas 1-5 are decided by approver.needs_owner / merge_rules.owner_reason (existing); 6-10 are the PATH lists below (conservative: a false hit
only means the owner taps one card). Pure functions. Doc: docs/agents/owner-only-areas.md"""
RELEASE = ("tools/release_stable", "tools/promote_stable", "tools/stable_release")
HARDWARE = ("tools/hardware/", "tools/hw/", "tools/gpio", "tools/serial")
SENDS = ("tools/runner/slack_io.py", "tools/runner/slack_bridge.py", "tools/runner/owner_push.py", "tools/runner/roy_push.py", "tools/runner/dot_delivery.py")
CUTOVER = ("tools/runner/three_repos.py", "tools/runner/cutover_watch.py", "tools/runner/slack_cutover.py", ".claude/skills/three-repos/")
OWNER_SCRIPTS = ("tools/owner_scripts/", "tools/owner_run.py")     # #2837: a script the owner runs himself, its registry and its runner stay his
AREAS = (("stable release", "גרסה יציבה", RELEASE), ("hardware", "חומרה", HARDWARE), ("outward sends", "שליחה החוצה", SENDS),
         ("the three-repos cutover", "המעבר לשלושה מאגרים", CUTOVER),
         ("owner scripts", "סקריפט שהבעלים מריץ בעצמו", OWNER_SCRIPTS))

def _p(x): return (x or "").replace("\\", "/")

def path_area(path):
    """-> (english, hebrew) of the owner-only area a path belongs to (areas 6-10), or None."""
    p = _p(path)
    for en, he, pre in AREAS:
        if p.startswith(pre) or (en == "stable release" and ("stable_release" in p or "release_stable" in p)): return en, he
    return None

def extra_reason(files, patches=None):
    """'' or 'touches <area> (<path>)' for the first file (or rename source) in areas 6-10. #2781: a plain modification whose patch is comment-only
    (approver.comment_only_file; patches = {path: patch}) is no hit."""
    import approver
    for f in files or []:
        if approver.comment_only_file(f, patches): continue
        for q in (f.get("path") if isinstance(f, dict) else f, f.get("previous") if isinstance(f, dict) else ""):
            a = path_area(q)
            if a: return f"touches {a[0]} ({_p(q)})"
    return ""

HE = (("keep-owner", "סימון ידני של הבעלים"), ("approval rules", "חוקי האישור והמיזוג עצמם"), ("secrets, keys, logins or money", "סודות, מפתחות, כניסות או כסף"),
      ("deletes a file", "מחיקה שאי אפשר להחזיר"), ("workflow", "הרשאות או סודות בתהליכי GitHub"), ("rules, permissions or settings", "הוראות, הרשאות או הגדרות"),
      ("stable release", "גרסה יציבה"), ("hardware", "חומרה"), ("outward sends", "שליחה החוצה"), ("three-repos cutover", "המעבר לשלושה מאגרים"), ("owner scripts", "סקריפט שהבעלים מריץ בעצמו"),
      ("no readable file list", "לא ניתן לקרוא את רשימת הקבצים"), ("unreadable", "לא ניתן לקרוא את רשימת הקבצים"))

def plain_he(why, labels=()):
    """Pure: an owner_reason string (or Tier R labels) -> the plain Hebrew name of the area, for the owner's card ('' = none known)."""
    t = (why or "").lower()
    for k, he in HE:
        if k in t: return he
    names = [l.get("name") if isinstance(l, dict) else l for l in labels or []]
    return "שינוי שהוגדר כדורש את אישורך (תווית)" if {"owner-merge", "no-automerge"} & set(names) else ""
