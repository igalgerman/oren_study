# #791 the 'real name in source' check with a fake secret (an invented name): finds every written form, skips the ONE
# allowlist of technical identifiers, prints only paths + counts (never the name or a line), fails without the secret.
# Run: python3 oren2/ci/test_kidname_check.py
import contextlib, io, json, os, pathlib, shutil, sys, tempfile
G = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(G / "ci")); sys.path.insert(0, str(G))
import kidname_check as C

FIX = {"he": "זיבו", "he_nikud": "זִיבוֹ", "en": "Zivo"}
cnt = lambda t: C.count(t, FIX)
# Hebrew: plain, with nikud (also another spelling of the vowels), with prefixes; not inside a longer word
assert cnt("שלום זיבו!") == 1 and cnt("שָׁלוֹם זִיבוֹ") == 1 and cnt("זִיבֵו") == 1
assert cnt("לזיבו וּלְזִיבוֹ שזיבו מֵזִיבוֹ") == 4
assert cnt("זיבונים") == 0 and cnt("אזיבו") == 0 + (0)   # a longer word, a letter before (not a listed prefix)
# Latin: case-insensitive, not inside a longer word
assert cnt("Hi Zivo. ZIVO? zivo's day") == 2      # ZIVO alone = the upper-case identifier form (window.ZIVO) is allowed
assert cnt("Zivoland, unzivo") == 0
# the allowlist: technical identifiers stay
assert cnt("window.ZIVO.save; zivo2/; zivo4-v1; window.__zivo4; https://zivo-game.pages.dev; ~/.cache/zivo-pregen; https://zivo.test/") == 0
assert cnt("history.pushState({zivo:1},''); history.state.zivo; C:\\work\\Zivo_study") == 0
assert cnt("zivo-game but zivo plays") == 1
# #5254: the repo folder name in a path is not the name, whatever case the configured form has
paths = "cd C:\\work\\Zivo_study\\a; ~/zivo_study/x; github.com/x/ZIVO_study"
for en in ("Zivo", "zivo", "ZIVO"):
    assert C.count_forms(paths, [], [en]) == 0, en
    assert C.count_forms(paths + " zIvO plays", [], [en]) == 1, en

tmp = pathlib.Path(tempfile.mkdtemp(prefix="namecheck-"))
try:
    (tmp / "a.js").write_text("const t='שלום {{KID_NAME}}'; // the kid\nwindow.ZIVO.x=1;\n", encoding="utf-8")
    (tmp / "b.md").write_text("Zivo and לזיבו and זִיבוֹ\n", encoding="utf-8")
    (tmp / "c.png").write_bytes(b"Zivo")                       # not a text file
    assert C.scan(tmp, FIX) == [("b.md", 3)], C.scan(tmp, FIX)
    def run(env):
        old = dict(os.environ); os.environ.clear(); os.environ.update({k: v for k, v in old.items() if not k.startswith("KID_NAME")}, **env)
        try:
            b = io.StringIO()
            with contextlib.redirect_stdout(b): rc = C.main(["x", str(tmp)])
            return rc, b.getvalue()
        finally: os.environ.clear(); os.environ.update(old)
    rc, out = run({"KID_NAME": json.dumps(FIX, ensure_ascii=False)})
    assert rc == 1 and "b.md: 3" in out and "a.js" not in out, out
    assert not any(v in out for v in FIX.values()) and "Zivo" not in out.replace("zivo", ""), "the check printed a form"
    (tmp / "b.md").write_text("the kid\n", encoding="utf-8")
    rc, out = run({"KID_NAME": json.dumps(FIX, ensure_ascii=False)}); assert rc == 0 and "ok" in out, out
    rc, out = run({}); assert rc == 1 and "not set" in out, out          # the job needs the secret
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("ok: name check finds every form, keeps the allowlist, prints only paths and counts")
