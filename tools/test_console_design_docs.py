"""#3400 / #3729 tests: the console design guide states the rules, the seven screens with their one question, the
project switcher, the parity map, the best-practice checklist and the card-writing rules; the mock is self-contained
Hebrew RTL with the PC panel plus the seven screens and a switcher on each. Run: python3 tools/test_console_design_docs.py"""
import re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
guide = (ROOT / "docs/console/DESIGN.md").read_text(encoding="utf-8")
mock = (ROOT / "docs/console/mock.html").read_text(encoding="utf-8")

# guide: the seven new rules, the owner's wish, no conflicting old rule left
for n in range(1, 8): assert re.search(rf"^{n}\. \*\*", guide, re.M), f"rule {n} missing"
for needle in ("10 בדצמבר 2026", "#3313", "drill-down", "שלב הבדיקה", "RED"):
    assert needle.lower() in guide.lower(), needle
for old in ("עד 5 פריטים", "בלי תרשימים", "עמודה אחת", "מסך הבית", "R3", "At most 5"):
    assert old.lower() not in guide.lower(), "old rule left: " + old
assert re.search(r"[֐-׿]", guide), "guide has no Hebrew"

# #3729: seven screens, each with its ONE question, at most 7 rows then "more"
SCREENS = ["ראשי", "מחכה לך", "עבודה", "הסתיימו היום", "בריאות", "יומן", "פרויקטים"]
screens_sec = guide.split("## מסכים", 1)[1].split("\n## ", 1)[0]
for name in SCREENS:
    assert re.search(rf"^- \*\*{name}\*\*.*השאלה:", screens_sec, re.M), "screen without its question: " + name
assert re.search(r"^- \*\*ראשי\*\*.*היום עד עכשיו", screens_sec, re.M), "home screen lacks the today-so-far block"
assert "שבעה מסכים" in screens_sec and "7 שורות" in screens_sec and "עוד" in screens_sec
# project switcher: one row, All + one button per project, kept in the URL, on every screen
sw = guide.split("## מתג פרויקטים", 1)[1].split("\n## ", 1)[0]
for needle in ("הכול", "כפתור לכל פרויקט", "כתובת", "?p=", "כל מסך", "walk.js", "#745"):
    assert needle in sw, "switcher: " + needle
# parity map: every section of the PC panel (board.js view model) has a screen or a reason
parity = guide.split("## מפת התאמה", 1)[1].split("\n## ", 1)[0]
for key in ("header", "tiles", "strip", "needs", "working", "bar", "budget", "health", "list", "dialog", "topics", "credit", "headline", "footer", "sections"):
    assert re.search(rf"^\| `{key}` \|", parity, re.M), "parity row missing: " + key
assert "לא שורות הפרויקט" in parity and "פרויקטים: חלק" in parity, "#3735: topics are a section of the Projects screen, not project rows"
assert "'self'" in guide and "nonce" in guide, "CSP vs inline mock"
# best-practice checklist the review step uses
chk = guide.split("## רשימת שיטות עבודה מומלצות", 1)[1].split("\n## ", 1)[0]
for needle in ("Content-Security-Policy", "HSTS", "frame-ancestors", "nosniff", "no-referrer", "Origin", "WCAG 2.2 AA",
               "44", "HttpOnly", "SameSite", "Google", "קצב", "משקל", "ללא פרטים אישיים", "גיל הנתונים", "walk.js", "#745"):
    assert needle in chk, "checklist: " + needle
assert "צד שלישי" in chk
# Hebrew writing rules for owner question cards
card = guide.split("## כתיבת כרטיס שאלה", 1)[1].split("\n## ", 1)[0]
for needle in ("כותרת קצרה", "מה נשאל", "המלצה", "אם כן", "אם לא", "למה זה צריך אותך", "אנגלית"):
    assert needle in card, "card rule: " + needle
# the review line checks the new rules
rev = guide.split("## שלב הבדיקה", 1)[1]
assert "CONSOLE: PASS" in rev and "רשימת שיטות" in rev and "מתג" in rev and "כרטיס" in rev

# mock: self-contained, Hebrew RTL, six screens, a "why" on hover and tap
assert 'dir="rtl"' in mock and 'lang="he"' in mock
assert not re.search(r"""(?:src|href)\s*=\s*["']\s*(?:https?:)?//""", mock), "network reference"
assert not re.search(r"@import|url\(\s*['\"]?https?:|<script[^>]+src=|<link[^>]+rel=.stylesheet", mock), "external resource"
screens = re.findall(r'<section[^>]+data-screen="([a-z-]+)"', mock)
assert screens == ["panel", "home", "needs", "work", "health", "diary", "done", "projects"], screens
assert "data-switch" in mock and "?p=" in mock and "'.dev'" in mock, "no project switcher on every screen"
assert 'title="' in mock and 'class="why"' in mock and "addEventListener" in mock, "no hover/tap why"
assert "יומן" in mock and "אין נתונים" in mock and "נתונים מ" in mock
# visible text: no Latin words outside bdi/style/script/svg except the brand-neutral few
body = re.sub(r"<(style|script|svg)\b.*?</\1>", "", mock, flags=re.S)
text = re.sub(r"<bdi>.*?</bdi>|<[^>]+>", " ", body, flags=re.S)
latin = set(re.findall(r"[A-Za-z]{3,}", text)) - {"AI"}
assert not latin, "Latin text in visible mock: %s" % sorted(latin)
print("ok")
