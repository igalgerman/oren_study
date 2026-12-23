"""#3735 parity: every section of the PC panel (the view model of tools/herdr/factory-board/board.js, read by running its layout()) has a screen in the console page
or a written reason in docs/console/DESIGN.md ('מפת התאמה לפאנל'). Fails with the LIST of sections that have neither, and with the screens the map names that the page
does not have. Run: python3 tools/test_console_panel_parity.py"""
import json, re, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "tools/herdr/factory-board/board.js"
PAGE = (ROOT / "tools/console/console_page.html").read_text(encoding="utf-8")
GUIDE = (ROOT / "docs/console/DESIGN.md").read_text(encoding="utf-8")
NOW = 1_800_000_000

def panel_sections():
    """The panel's section names: the keys of a fresh layout() minus the plain `view` flag, plus the parts of its `panel` (#3954: the new design) with `folds` replaced by the fold ids, plus the menu's sections (topics, credit)."""
    js = (f"import {{layout}} from '{PANEL.as_uri()}';"
          f"const l=layout({{at:{NOW}}},{NOW});"
          "console.log(JSON.stringify({keys:Object.keys(l),panel:Object.keys(l.panel),folds:l.panel.folds.map(f=>f.id),menu:l.sections.map(s=>s.id)}))")
    out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True)
    assert out.returncode == 0, "node could not read the panel: " + out.stderr[-300:]
    d = json.loads(out.stdout)
    return [k for k in d["keys"] if k not in ("view", "panel")] + [k for k in d["panel"] if k not in ("folds", "laterOpen")] + d["folds"] + d["menu"]

def console_screens():
    """The console page's own screens: the titles of its SCREENS table (plus the home, 'ראשי')."""
    m = re.search(r"const SCREENS=\{([^}]*)\}", PAGE)
    assert m, "no SCREENS table in the console page"
    return {"ראשי"} | set(re.findall(r":'([^']+)'", m.group(1)))

def parity_rows():
    sec = GUIDE.split("## מפת התאמה", 1)[1].split("\n## ", 1)[0]
    return {m.group(1): m.group(3).strip() for m in re.finditer(r"^\| `([a-z_]+)` \|([^|]*)\|(.*)\|\s*$", sec, re.M)}

def check(sections, rows, screens):
    """-> (the sections with no row or an empty one, the sections whose row names no screen and gives no reason, the screens a row names that the page lacks)"""
    ALL = ["ראשי", "מחכה לך", "עבודה", "בריאות", "יומן", "הסתיימו היום", "פרויקטים", "בקרה"]
    none, noreason, missing = [], [], set()
    for k in sections:
        cell = rows.get(k, "")
        if not cell: none.append(k); continue
        named = [w for w in ALL if w in cell]
        starts = cell.startswith("בכל מסך:") or any(re.match(re.escape(w) + r"($|[:;,])", cell) for w in ALL)      # #3942.2: the cell OPENS with its screen
        if not starts and not (cell.startswith("אין בקונסולה:") and len(cell) > 20): noreason.append(k)
        missing |= {w for w in named if w not in screens}
    return none, noreason, sorted(missing)

if __name__ == "__main__":
    assert shutil.which("node"), "node is needed to read the panel"
    secs, rows, screens = panel_sections(), parity_rows(), console_screens()
    assert {"header", "tiles", "budget", "health", "topics", "credit"} <= set(secs), "the panel's section list was not read: " + str(secs)
    # the check itself: a made-up panel section with no row must be reported, a reason or a screen must pass
    t_none, t_nr, _ = check(["zz_new", "zz_why", "zz_bad"], {"zz_why": "אין בקונסולה: סיבה כתובה ארוכה מספיק", "zz_bad": "x"}, screens)
    assert t_none == ["zz_new"] and t_nr == ["zz_bad"], (t_none, t_nr)
    # #3942.2: a screen name somewhere inside a cell is not a screen: the cell starts with one (or "בכל מסך:", or "אין בקונסולה:" and a reason)
    _, t_nr, _ = check(["a", "b", "c", "d"], {"a": "לא פרויקטים", "b": "בריאות: שורה", "c": "ראשי; נגיעה", "d": "בכל מסך: כותרת"}, screens)
    assert t_nr == ["a"], t_nr
    none, noreason, missing = check(secs, rows, screens)
    assert not none and not noreason and not missing, f"panel sections with no console screen and no written reason in DESIGN.md: {none + noreason}; screens named but missing from the page: {missing}"
    print("ok: console_panel_parity (%d sections)" % len(secs))
