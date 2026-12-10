"""#3400 tests: the console design guide states the new rules, the old conflicting ones are gone, the mock is
self-contained Hebrew RTL with the six screens. Run: python3 tools/test_console_design_docs.py"""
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

# mock: self-contained, Hebrew RTL, six screens, a "why" on hover and tap
assert 'dir="rtl"' in mock and 'lang="he"' in mock
assert not re.search(r"""(?:src|href)\s*=\s*["']\s*(?:https?:)?//""", mock), "network reference"
assert not re.search(r"@import|url\(\s*['\"]?https?:|<script[^>]+src=|<link[^>]+rel=.stylesheet", mock), "external resource"
screens = re.findall(r'<section[^>]+data-screen="([a-z-]+)"', mock)
assert screens == ["panel", "home", "needs", "work", "health", "timeline"], screens
assert 'title="' in mock and 'class="why"' in mock and "addEventListener" in mock, "no hover/tap why"
assert "ציר הזמן" in mock and "אין נתונים" in mock and "נתונים מ" in mock
# visible text: no Latin words outside bdi/style/script/svg except the brand-neutral few
body = re.sub(r"<(style|script|svg)\b.*?</\1>", "", mock, flags=re.S)
text = re.sub(r"<bdi>.*?</bdi>|<[^>]+>", " ", body, flags=re.S)
latin = set(re.findall(r"[A-Za-z]{3,}", text)) - {"AI"}
assert not latin, "Latin text in visible mock: %s" % sorted(latin)
print("ok")
