#!/usr/bin/env python3
"""#791 deploy gate: the sentences of the REAL build (the kid's name filled from the KID_NAME secret) are byte-identical to
the last build before the name moved out of the source, so no sentence or nikud changes and no audio goes missing.
The sentence list = every string literal of the built page (oren2/index.html) and of the worker (cf/dist/_worker.js),
comments skipped, + pregen.js's own NAMED lines; hashed (sha256), never printed.
Record (kidname_gate.json, written once by #791): `src` = the hash of the same list (page + worker + NAMED) in the dummy build
of that source,
`real` = the hash of today's live sentence list. Gate: while the committed dummy build still has `src`, the real build must
have `real`, else exit 1 before any upload. Once the sentences change (a later PR) the record no longer applies; the gate
then checks that the real build holds no dummy name and no token (production never falls back to the dummy).
Usage (in the deploy job, env KID_NAME + KID_NAME_REQUIRED=1): python3 oren2/ci/kidname_gate.py"""
import hashlib, json, os, pathlib, subprocess, sys

G = pathlib.Path(__file__).resolve().parents[1]          # oren2/
sys.path.insert(0, str(G))
import kidname

RECORD = pathlib.Path(__file__).with_name("kidname_gate.json")

def literals(src):
    """Every string literal ('..', "..", `..`; ${..} -> a space) outside // and /* */ comments (as tests/kidtext.test.js)."""
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c == "/" and src[i + 1:i + 2] == "/":
            j = src.find("\n", i); i = n if j < 0 else j; continue
        if c == "/" and src[i + 1:i + 2] == "*":
            j = src.find("*/", i + 2); i = n if j < 0 else j + 2; continue
        if c in "'\"`":
            j, s = i + 1, []
            while j < n:
                x = src[j]
                if x == "\\": s.append(src[j + 1:j + 2]); j += 2; continue
                if c == "`" and x == "$" and src[j + 1:j + 2] == "{":
                    d, j = 1, j + 2
                    while j < n and d:
                        d += {"{": 1, "}": -1}.get(src[j], 0); j += 1
                    s.append(" "); continue
                if x == c or (c != "`" and x == "\n"): break
                s.append(x); j += 1
            out.append("".join(s)); i = j + 1; continue
        i += 1
    return out

def named(fs):
    """pregen.js's NAMED lines, filled (read from the tool's source, so the gate needs no node)."""
    src = (G / "cf" / "tools" / "pregen.js").read_text(encoding="utf-8")
    k = src.index("const NAMED = [")
    return [kidname.fill(x, fs) for x in literals(src[k:src.index("];", k)])]

def digest(texts):
    return hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()

PAGE_COPY = 200000   # a worker from before #6242 embeds the whole page as one literal (its comments too): a literal this long is that copy,
                     # left out (the page's own literals count); every worker sentence is far shorter

def sentence_hash(page, worker, fs):
    return digest(literals(page) + [x for x in literals(worker or "") if len(x) < PAGE_COPY] + named(fs))

def run_build(cmds, env):
    for cmd in cmds:
        r = subprocess.run([sys.executable, *cmd], cwd=G, env=env, capture_output=True, text=True)
        if r.returncode: raise RuntimeError(cmd[-1] + " failed: " + (r.stdout + r.stderr).strip()[-300:])
    return (G / "cf" / "dist" / "_worker.js").read_text(encoding="utf-8")

def build_dummy_worker(env=None):
    """make_worker.py with no secret (the dummy) from the committed dummy cf/public/index.html -> the worker text."""
    env = {k: v for k, v in (os.environ if env is None else env).items() if k not in ("KID_NAME", "KID_NAME_REQUIRED")}
    return run_build([["cf/tools/make_worker.py"]], env)

def build_real(env=None):
    """build_talents.py + make_worker.py with the secret (KID_NAME_REQUIRED=1). -> (page, worker) text."""
    env = dict(os.environ if env is None else env, KID_NAME_REQUIRED="1")
    worker = run_build([["build_talents.py"], ["cf/tools/make_worker.py"]], env)
    return (G / "index.html").read_text(encoding="utf-8"), worker

def check(dummy_page, dummy_worker, real_page, real_worker, fs, rec):
    """-> (ok, one line). Never names a form. `src` covers the same list as `real` (page + worker + NAMED), so a later
    worker-only sentence change moves `src` too and the record stops applying."""
    src = sentence_hash(dummy_page, dummy_worker, kidname.dummy())
    if "{{KID_NAME" in real_page or "{{KID_NAME" in real_worker: return False, "gate: a kid-name token is left in the real build"
    if any(v in real_page or v in real_worker for v in kidname.dummy().values()):
        return False, "gate: the real build holds the dummy name (the KID_NAME secret was not used)"
    if src != rec.get("src"):
        return True, "gate: ok (the sentences changed after the #791 record; checked: no token, no dummy name in the real build)"
    if sentence_hash(real_page, real_worker, fs) != rec.get("real"):
        return False, "gate: the real build's sentence list differs from the last build before #791: a sentence or its nikud changed"
    return True, "gate: ok (the real build's sentence list is byte-identical to the last build before #791)"

def main():
    try: fs, kind = kidname.forms(dict(os.environ, KID_NAME_REQUIRED="1"))
    except RuntimeError as e: print("gate: " + str(e)); return 1
    dummy_page = (G / "index.html").read_text(encoding="utf-8")      # the committed copy: the dummy build (CI buildcheck)
    if kidname.dummy()["he"] not in dummy_page: print("gate: oren2/index.html is not the committed dummy build"); return 1
    try: dummy_worker = build_dummy_worker(); page, worker = build_real()
    except RuntimeError as e: print("gate: " + str(e)); return 1
    ok, line = check(dummy_page, dummy_worker, page, worker, fs, json.loads(RECORD.read_text(encoding="utf-8")))
    print(line)
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
