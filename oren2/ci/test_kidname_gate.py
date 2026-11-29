# #791 the deploy gate (kidname_gate.py) on small fixture pages: the sentence list ignores comments, the record binds while
# the source is the recorded one, a changed sentence or nikud stops the deploy, the dummy name or a token in a real build
# always stops it; and the real record exists. Run: python3 oren2/ci/test_kidname_gate.py
import json, os, pathlib, sys
G = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(G / "ci")); sys.path.insert(0, str(G))
import kidname as K, kidname_gate as Q

FIX = {"he": "זיבו", "he_nikud": "זִיבוֹ", "en": "Zivo"}
SRC = "<script>/* the kid's note */ const a='שָׁלוֹם {{KID_NAME_NIKUD}}!'; // {{KID_NAME_EN}} plays\nconst b=`כל הכבוד ${x}, {{KID_NAME}}`;</script>"
real, dummy = K.fill(SRC, FIX), K.fill(SRC, K.dummy())
assert Q.literals("a='x' /* 'no' */ b=\"y\" // 'no'\nc=`z${q}w`") == ["x", "y", "z w"]
assert Q.literals(real) == ["שָׁלוֹם זִיבוֹ!", "כל הכבוד  , זיבו"]       # comments are not sentences
assert len(Q.named(FIX)) == 3 and all("{{" not in x for x in Q.named(FIX)) and any("זִיבוֹ" in x for x in Q.named(FIX))
WSRC = "const HTML=" + json.dumps("x" * Q.PAGE_COPY) + ";const S=['שלום {{KID_NAME}}'];"
WORKER, DW = K.fill(WSRC, FIX), K.fill(WSRC, K.dummy())
rec = {"src": Q.sentence_hash(dummy, DW, K.dummy()), "real": Q.sentence_hash(real, WORKER, FIX)}

ok, line = Q.check(dummy, DW, real, WORKER, FIX, rec); assert ok and "byte-identical" in line, line
# a comment edit (the kind #791 made) changes nothing; the embedded page copy in the worker is left out
ok, _ = Q.check(dummy, DW, real.replace("the kid's note", "a note"), WORKER.replace("x" * 9, "y" * 9), FIX, rec); assert ok
# a sentence or its nikud changed in the real build only (a wrong token form): stop
ok, line = Q.check(dummy, DW, real.replace("זִיבוֹ", "זיבו"), WORKER, FIX, rec); assert not ok and "differs" in line, line
ok, line = Q.check(dummy, DW, real, WORKER.replace("שלום זיבו", "שָׁלוֹם זיבו"), FIX, rec); assert not ok, line   # real worker only
# production never falls back to the dummy, never ships a token
ok, line = Q.check(dummy, DW, dummy, WORKER, FIX, rec); assert not ok and "dummy" in line, line
ok, line = Q.check(dummy, DW, real + "{{KID_NAME}}", WORKER, FIX, rec); assert not ok and "token" in line, line
# a later PR changed the sentences: the record no longer applies, the permanent checks still run
d2, r2 = dummy.replace("כל הכבוד", "יופי"), real.replace("כל הכבוד", "יופי")
ok, line = Q.check(d2, DW, r2, WORKER, FIX, rec); assert ok and "changed after" in line, line
ok, _ = Q.check(d2, DW, d2, WORKER, FIX, rec); assert not ok
# a later PR changed only a worker sentence (in both builds): the record no longer applies either, the deploy goes on
w2 = lambda w: w.replace("שלום", "שָׁלוֹם")
ok, line = Q.check(dummy, w2(DW), real, w2(WORKER), FIX, rec); assert ok and "changed after" in line, line
ok, _ = Q.check(dummy, w2(DW), real, w2(DW), FIX, rec); assert not ok
for l in (Q.check(dummy, DW, real.replace("זִיבוֹ", "זיבו"), WORKER, FIX, rec)[1], Q.check(dummy, DW, dummy, WORKER, FIX, rec)[1]):
    assert not any(v in l for v in FIX.values()), "the gate printed a form"
# the record #791 wrote: both hashes, and its src is the committed dummy build (until the sentences change)
R = json.loads(Q.RECORD.read_text(encoding="utf-8"))
assert len(R["src"]) == 64 and len(R["real"]) == 64 and R["src"] != R["real"]
# while #791 is still its own PR, a main merge that moves a page or worker sentence must fail here (secret-free), not make the
# first deploy skip the byte compare in silence; after the merge a later PR may change sentences (the gate's fallback)
if os.environ.get("GITHUB_HEAD_REF") == "lane/791":
    page = (G / "index.html").read_text(encoding="utf-8")
    assert R["src"] == Q.sentence_hash(page, Q.build_dummy_worker(), K.dummy()), \
        "kidname_gate.json src is stale (a main merge moved a sentence): record src and real again (#791)"
print("ok: kid-name deploy gate")
