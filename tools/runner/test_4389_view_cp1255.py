# #4389: view.py prints the full text when stdout is cp1255 and the text holds U+2715; Hebrew stays intact; no PYTHONIOENCODING needed.
import io, json, os, sys
os.environ["OREN_TEST"] = "1"; os.environ.pop("PYTHONIOENCODING", None)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import view as V

BODY = "שלום \u2715 done"
D = {"number": 7, "title": "t \u2715", "body": BODY, "author": {"login": "igalgerman"}, "comments": []}
def fake(cmd, **kw): return 0, json.dumps(D)

def run(kind):
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1255", errors="strict", write_through=True)   # what the Windows console gives
    old, sys.stdout = sys.stdout, out
    try: rc = V.main([kind, "7"], run=fake)
    finally: sys.stdout = old
    out.flush()
    return rc, raw.getvalue()

for kind in ("issue", "pr"):
    rc, data = run(kind)
    assert rc == 0, (kind, rc)
    txt = data.decode("utf-8")
    assert "שלום" in txt and "\u2715" in txt, (kind, txt)
print("ok")
