"""#1827 (2), retro 1 Dec: after a deploy, is the LIVE build the one the merge's deploy made, and did the voice step report? One script, no model.
- Build: the deploy job records the build id of the deployment it made on the merge's `deploy` commit status (`deployed build=<7 hex>`, the game CI deploy_ci.py
  deployed_build, #1456 id). The live page carries its own id (`const B0='<7 hex>'`). The newest commit whose deploy SUCCEEDED is the one that is live; its
  recorded id must equal the live page's. A different id, or none at all (a dummy build went live), = `build` problem. A status without `build=` (an older
  deploy) or an unreadable page is not a mismatch. While the newest commit has no `deploy` status yet it may still be deploying: no verdict for 40 min.
- Voice: the live deploy's commit has no `voice-missing` status (the pregen job's report, #400) 3 h after it was first seen = `voice` problem (the pregen job
  runs at most 2 h).
tick(): the watchdog calls it every pass on the cached deploy statuses (ghcache, no extra call; the page read is one GET per 10 min); ONE alarm (rule LIVE-BUILD)
per problem+sha (#3956: a new successful deploy skips the GAP_S gate once, `attempted` in the state), and again when it came back after being fixed; one `ok` line per sha. State .runs/live_check.json {seen: {sha: first seen}, told, ok}.
CLI: `python3 tools/runner/live_check.py` prints one line per problem and exits 1 (loud), 0 when fine (2 when the deploy statuses are unreadable)."""
import json, os, re, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
LIVE_URL = "https://oren-game.pages.dev/"
GRACE_S, VOICE_S, GAP_S = 40 * 60, 3 * 3600, 10 * 60
BUILD_RE = re.compile(r"const B0='([0-9a-f]{7})'")
DESC_RE = re.compile(r"\bbuild=([0-9a-f]{7})\b")

def build_id(html):
    m = BUILD_RE.search(html or ""); return m[1] if m else ""

def _ok(c, ctx): return str(((c.get("ctx") or {}).get(ctx) or {}).get("state", "")).upper() == "SUCCESS"
def _has(c, ctx): return ctx in (c.get("ctx") or {})

def check(commits, html, seen, now):
    """Pure (seen = {sha: first seen}, updated) -> [(key, text)]. commits: newest first (ghcache deploys_of); html: the live page, None = unreadable."""
    commits = commits or []
    if not any(_has(c, "deploy") for c in commits): return []
    for c in commits[:2]: seen.setdefault(c["oid"], now)
    if commits and not _has(commits[0], "deploy") and now - seen[commits[0]["oid"]] < GRACE_S: return []   # the newest merge may still be deploying
    lv = next((c for c in commits if _ok(c, "deploy")), None)
    if not lv: return []
    out, sha = [], lv["oid"][:7]
    want = (DESC_RE.search(((lv.get("ctx") or {}).get("deploy") or {}).get("description", "")) or [None, ""])[1]
    if html is not None and want:
        got = build_id(html)
        if got != want:
            out.append(("build", f"the live site shows {'build ' + got if got else 'no build id'} but the last deploy ({sha}, \"{(lv.get('title') or '')[:60]}\") made build {want}: "
                                 "the alias was not promoted, a later manual deploy overwrote it, or a build without the id went live."))
    seen.setdefault(lv["oid"], now)
    if not _has(lv, "voice-missing") and now - seen[lv["oid"]] >= VOICE_S:
        out.append(("voice", f"the voice step (pregen, `voice-missing` status) has not reported for the live deploy {sha} after {VOICE_S // 3600}+ h: new sentences may have no audio."))
    return out

def _load(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def fetch_live(url=LIVE_URL):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"user-agent": "live-check"}), timeout=30) as r: return r.read().decode("utf-8", "replace")
    except Exception: return None

def tick(cache, fetch, alarm, path, now=None, log=print, repo=None, note=None):
    """One pass. -> the problems [(key, text)] (all repos), or None when gated (GAP_S) / no deploy data.
    #3513: note(event, key, detail) keeps ONE neutral journal record per mismatch (the LIVE-BUILD alarm itself is removed and sends nothing)."""
    now = time.time() if now is None else now
    if not cache or not isinstance(cache.get("deploys"), dict): return None
    st = _load(path)
    newest = next((c["oid"] for x in sorted(cache["deploys"]) if not repo or x == repo for c in (cache["deploys"].get(x) or []) if _ok(c, "deploy")), "")
    if now - float(st.get("checked") or 0) < GAP_S and (not newest or newest == st.get("attempted")): return None   # #3956: a deploy not tried yet is checked at once
    html = fetch()
    seen, told, okd = st.setdefault("seen", {}), st.setdefault("told", {}), st.setdefault("ok", {})
    found = []
    for r in ([repo] if repo else sorted(cache["deploys"])):
        for key, text in check(cache["deploys"].get(r) or [], html, seen, now):
            sha = next((c["oid"][:7] for c in cache["deploys"][r] if _ok(c, "deploy")), "")
            found.append((key, text, f"{key}:{sha}"))
    for key, text, subject in found:
        if note:
            try: note("live_build_mismatch", f"live-build|{subject}", {"kind": key, "sha": subject.split(":")[-1]})
            except Exception: pass
        if subject not in told: alarm("LIVE-BUILD", subject, "WATCHDOG (#1827): " + text); told[subject] = now
    for s in [s for s in told if s not in {f[2] for f in found}]: told.pop(s)       # fixed: a later return is alarmed again
    if not found and html is not None:
        top = next((c["oid"][:7] for r in (cache["deploys"].get(x) or [] for x in sorted(cache["deploys"])) for c in r if _ok(c, "deploy")), "")
        if top and okd.get("sha") != top: log(f"live check ok: the live build equals the deploy of {top}"); okd["sha"] = top
    for k in list(seen)[:-40]: seen.pop(k)
    st["checked"] = now
    if newest: st["attempted"] = newest      # #3956: one extra read per deploy, whatever the result (problem, unreadable page)
    st["read"] = html is not None      # #3401: the board shows the game site unknown, never ok, when the live page could not be read
    try: Path(path).parent.mkdir(parents=True, exist_ok=True); Path(path).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return [(k, t) for k, t, _ in found]

def main(argv):
    if len(argv) == 2 and argv[0] == "--fixture":                      # tests: {"commits": [...], "html": "..."}
        d = json.loads(argv[1]); commits, html = d["commits"], d["html"]
    elif not argv:
        import ghcache
        cache = ghcache.load()
        if not cache or not isinstance(cache.get("deploys"), dict): print("live check: the deploy statuses are unreadable (no ghcache)"); return 2
        commits = next((v for k, v in sorted(cache["deploys"].items()) if any(_has(c, "deploy") for c in v)), []); html = fetch_live()
        if html is None: print("live check: the live page cannot be read"); return 2
    else:
        print(__doc__); return 2
    problems = check(commits, html, {}, time.time())
    for key, text in problems: print(f"LIVE CHECK FAILED ({key}): {text}")
    if not problems: print("live check ok")
    return 1 if problems else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
