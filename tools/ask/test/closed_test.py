"""#2096: a page the owner closed (no /alive beat any more) ends ask.py with exit 4 and a <key>.closed file; qwin does not reopen it.
Run: python3 tools/ask/test/closed_test.py"""
import json, os, re, subprocess, sys, tempfile, urllib.request
here = os.path.dirname(os.path.abspath(__file__))
d = tempfile.mkdtemp(); q = os.path.join(d, "q.json")
json.dump({"title": "t", "intro": "", "questions": [{"id": "a", "text": "?", "options": ["x", "y"]}]}, open(q, "w", encoding="utf-8"))
p = subprocess.Popen([sys.executable, os.path.join(here, "..", "ask.py"), q, "--timeout-min", "1"],
                     env={**os.environ, "ASK_NO_BROWSER": "1", "ASK_CLOSE_S": "1"}, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
try:
    url = p.stderr.readline().strip()
    assert b"/alive" in urllib.request.urlopen(url, timeout=5).read(), "the page sends its beat"
    urllib.request.urlopen(url + "alive", timeout=5)
    assert p.wait(timeout=15) == 4 and os.path.exists(os.path.join(d, "q.closed"))
    print("ok ask closed page exits 4 with .closed")
finally:
    p.kill()
