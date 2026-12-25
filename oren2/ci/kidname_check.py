#!/usr/bin/env python3
"""#791 'real name in source' check: the kid's real name must not appear in the game source tree (oren2/, every committed
text file, the committed dummy builds too). The forms come from the KID_NAME secret (JSON, kidname.py); Latin is compared
case-insensitively, Hebrew with any nikud between and after the letters and an optional one/two-letter prefix.
It NEVER prints a form or a matching line: only file paths and counts. A missing secret fails (the job needs it).
ALLOW is the ONE list (#1369: the export verify step of tools/split reads it from here too, count_forms) of technical identifiers that contain the Latin form and are not renamed (plan decision #791):
<n> = the Latin form in lower case (in any case for the entries in ANY_CASE), <U> = upper case, <N> = as written. Usage: python3 oren2/ci/kidname_check.py [dir]"""
import os, pathlib, re, subprocess, sys

G = pathlib.Path(__file__).resolve().parents[1]          # oren2/
sys.path.insert(0, str(G))
import kidname

ALLOW = [
    "<U>",                     # the game's global object window.<U> (+ <U>_LOOK); upper case only
    "<n>2", "<n>3", "<n>4",    # the game folder <n>2/ and the save / localStorage keys (<n>3-v1, <n>4-..., window.__<n>4, old-<n>3 fixtures)
    "<n>-game",                # the Cloudflare Pages project and its D1 database (<n>-game.pages.dev)
    "<n>-pregen", "<n>-voicecheck", "<n>-page-", "<n>-audio-",   # cache and tool folders, service-worker caches
    "<n>-dayq", "<n>-console", "<n>-day", "<n>-deploy-smoke",   # a storage key, MCP server names, the smoke-check user agent
    "<n>.test", "<n>\\.test",   # the fake origin of the tests (also inside a regex)
    "<n>_study",  # the PC folder C:\\work\\<N>_study and the repo name in docs and paths, in any letter case (#5254)
    "<n>-lanes", "<n>-model", "space `<n>`",   # the INFRA tool folders tools/mods/<n>-lanes, <n>-model (named in tests.yml) and the Herdr space name in GLOSSARY.md
    "<n>-study-bot", "~/.<n>/", "`<N> beatcheck`",   # #1371: the runner's bot login (trust.py, the GAME config stub), the private folder ~/.<n>/ and the Windows task name in FLOW.md
    "pushState({<n>:", "history.state.<n>",   # the back-button history marker
]
ANY_CASE = {"<n>_study"}    # #5260: named here, not guessed from the entry's ending
TEXT = re.compile(r"\.(js|mjs|py|sh|html|css|md|txt|json|toml|yml|yaml|webmanifest|svg|sql|csv)$", re.I)
MARK = "[\u0591-\u05C7]*"

def allow_res(en):
    out = []
    for e in ALLOW:
        for ph, form in (("<n>", en.lower()), ("<U>", en.upper()), ("<N>", en)):
            if ph in e:
                k = e.index(ph)
                out.append((k, re.compile(re.escape(e[:k]) + re.escape(form) + re.escape(e[k + len(ph):]), re.I if e in ANY_CASE else 0)))
    return out

def patterns(fs):
    he = re.sub(MARK, "", fs["he"])
    heb = re.compile(r"(?<![\u05D0-\u05EA\u0591-\u05C7])(?:[ולבכמשה]" + MARK + r"){0,2}" + MARK.join(map(re.escape, he)) + MARK +
                     r"(?![\u05D0-\u05EA])")
    lat = re.compile(r"(?<![A-Za-z])" + re.escape(fs["en"]) + r"(?![A-Za-z])", re.I)
    return heb, lat

def count_forms(text, hes, ens, _cache={}):
    """Hits of every Hebrew form `hes` and Latin form `ens` in `text`, outside ALLOW. The ONE counter of the CI name check
    and of the export verify step (tools/split/common.py, #1369)."""
    key = (tuple(hes), tuple(ens))
    if key not in _cache:
        _cache[key] = ([patterns({"he": h, "en": ""})[0] for h in hes if h],
                       [(patterns({"he": "x", "en": e})[1], allow_res(e)) for e in ens if e])
    hebs, lats = _cache[key]
    n = sum(len(h.findall(text)) for h in hebs)
    for lat, allow in lats:
        for m in lat.finditer(text):
            if not any(m.start() >= k and r.match(text, m.start() - k) for k, r in allow): n += 1
    return n

def count(text, fs):
    return count_forms(text, [fs["he"]], [fs["en"]])

def files(root):
    try: r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=root, capture_output=True, text=True, encoding="utf-8")
    except OSError: r = None
    names = r.stdout.splitlines() if r and r.returncode == 0 else [p.relative_to(root).as_posix() for p in pathlib.Path(root).rglob("*") if p.is_file()]
    return [f for f in names if TEXT.search(f) and "node_modules/" not in f and "/.tmp/" not in f]

def scan(root, fs):
    """-> [(path, count)] of files that hold a real form (outside ALLOW)."""
    out = []
    for f in files(root):
        try: t = (pathlib.Path(root) / f).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError): continue
        n = count(t, fs)
        if n: out.append((f, n))
    return out

def shown(path, fs):
    """#5924: a path as it may be printed: one that holds a form of the name is masked."""
    if not count(path, fs): return path
    heb, lat = patterns(fs)
    return lat.sub("<name>", heb.sub("<name>", path))

def main(argv):
    root = argv[1] if len(argv) > 1 else str(G)
    try: fs, kind = kidname.forms(dict(os.environ, KID_NAME_REQUIRED="1"))
    except RuntimeError as e: print("name check: " + str(e)); return 1
    bad = scan(root, fs)
    for f, n in bad: print(f"{shown(f, fs)}: {n}")
    print(f"name check: the real name appears {sum(n for _, n in bad)} times in {len(bad)} files" if bad else
          "name check: ok, the real name is not in the game source")
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv))
