# #5147: lookup.py prints a PR whose text holds U+2713 when stdout is cp1255 (the Windows console), text and --json; Hebrew stays intact.
import io, os, sys
os.environ["OREN_TEST"] = "1"; os.environ.pop("PYTHONIOENCODING", None)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lookup as V

def api(path):
    if "check-runs" in path: return {"check_runs": []}
    if "comments" in path: return [{"body": "VERDICT: PASS \u2713 שלום", "user": {"login": "igalgerman"}}]
    return {"number": 7, "title": "שלום \u2713", "state": "open", "labels": [], "body": "", "pull_request": {}, "head": {"sha": "abcdef012"}, "user": {"login": "igalgerman"}}

def run(args):
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1255", errors="strict", write_through=True)   # what the Windows console gives
    old, sys.stdout, real = sys.stdout, out, V.gh_api
    V.collect.__defaults__ = (api, None)
    try: rc = V.main(args)
    finally: sys.stdout = old; V.collect.__defaults__ = (real, None)
    out.flush()
    return rc, raw.getvalue()

for args in (["7"], ["7", "--json"]):
    rc, data = run(args)
    assert rc == 0, (args, rc)
    txt = data.decode("utf-8")
    assert "שלום \u2713" in txt and "VERDICT: PASS \u2713" in txt, (args, txt)
print("ok")
