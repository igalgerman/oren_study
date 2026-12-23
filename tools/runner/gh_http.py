"""#5068 (e): a plain GitHub read goes straight over HTTPS, not through a new `gh` process. Measured 21 Dec 2026 on the PC: one `gh api` read takes ~2.5 s (starting the program ~1 s of it), the same read over an
open connection ~0.2 s; the watchdog and the runner make 150-300 reads a minute, so steps were cut at 120 s after only 8-40 reads.
get() answers exactly what `gh api -i [-H If-None-Match: ..] <path>` prints (ghcache.cond_run builds that command; it reads the status, the headers and the body from the text), or None = the caller runs the
real gh as before. None for everything that is not a plain GET with an app token in the environment, for every status other than 200 / 304 (gh words the error), for a --jq read that has new data (gh runs the
jq), for any network error, behind a proxy, and in a test. It never writes. After BAD_MAX network errors in a row it stays out of the way for BAD_S seconds. The connection stays open per thread.
Accept, Accept-Encoding and the word `token` are the ones gh sends: GitHub's ETag depends on them, so an ETag stored from one is good for the other (a 304 costs nothing).
Test: test_5068_gh_http.py (a fake connection; no network)."""
import gzip, http.client, os, re, ssl, subprocess, sys, threading, time

HOST = "api.github.com"
TIMEOUT_S = 15             # then the real gh gets the time that is left (first)
BAD_MAX, BAD_S = 3, 300
_tl, _bad = threading.local(), {"n": 0, "until": 0.0}
_ctx = []

def parse(argv):
    """pure: (path, etag or None, has_jq) of a command cond_run builds (`gh api -i [-H If-None-Match: X] [--jq X] <path>`), else None."""
    a = list(argv)
    if len(a) < 4 or a[0] != "gh" or a[1:3] != ["api", "-i"]: return None
    path, etag, jq, i = None, None, False, 3
    while i < len(a):
        if a[i] == "-H" and i + 1 < len(a) and a[i + 1].startswith("If-None-Match: "): etag = a[i + 1][15:]; i += 2
        elif a[i] == "--jq" and i + 1 < len(a): jq = True; i += 2
        elif a[i].startswith("-") or path is not None: return None
        else: path = a[i]; i += 1
    if not path or not re.fullmatch(r"/?(repos|user|orgs)/[\x21-\x7e]+", path) or re.search(r"[{}\\#]", path) or (etag and not etag.isprintable()): return None
    return "/" + path.lstrip("/"), etag, jq

def _in_test(): return os.environ.get("OREN_TEST") == "1" or os.path.basename(str(sys.argv[0] if sys.argv else "")).startswith("test_")

def _connect(timeout):
    if not _ctx: _ctx.append(ssl.create_default_context())
    return http.client.HTTPSConnection(HOST, timeout=timeout, context=_ctx[0])

def _ask(path, headers, timeout, connect):
    """One GET over this thread's open connection; a connection the server closed meanwhile is opened again once. -> (status, reason, [(header, value)], bytes)"""
    for last in (False, True):
        c = getattr(_tl, "c", None); fresh = c is None
        if fresh: c = _tl.c = connect(timeout)
        try:
            if getattr(c, "sock", None) is not None: c.sock.settimeout(timeout)
            c.request("GET", path, headers=headers)
            r = c.getresponse(); return r.status, r.reason, r.getheaders(), r.read()
        except (OSError, http.client.HTTPException):
            _tl.c = None
            try: c.close()
            except OSError: pass
            if last or fresh: raise

def get(argv, env, timeout=None, connect=None, now=time.time):
    """-> subprocess.CompletedProcess as the real gh would give it, or None (run the real gh)."""
    try:
        if connect is None and _in_test(): return None
        want = parse(argv); tok = (env or {}).get("GH_TOKEN")
        if not want or not tok or now() < _bad["until"] or any((env or {}).get(k) for k in ("HTTPS_PROXY", "https_proxy", "GH_HOST")): return None
        path, etag, jq = want
        if jq and not etag: return None
        h = {"Authorization": f"token {tok}", "Accept": "*/*", "Accept-Encoding": "gzip", "User-Agent": "gh-read", "X-GitHub-Api-Version": "2022-11-28"}
        if etag: h["If-None-Match"] = etag
        st, reason, hs, body = _ask(path, h, max(1, min(timeout or TIMEOUT_S, TIMEOUT_S)), connect or _connect)
        _bad["n"] = 0
        if st not in (200, 304) or (jq and st == 200): return None
        if dict((k.lower(), v) for k, v in hs).get("content-encoding") == "gzip" and body: body = gzip.decompress(body)
        head = f"HTTP/2.0 {st} {reason}\n" + "".join(f"{k}: {v}\r\n" for k, v in hs) + "\r\n"
        return subprocess.CompletedProcess(list(argv), 0 if st == 200 else 1, head + body.decode("utf-8", "replace"), "" if st == 200 else "gh: HTTP 304\n")
    except (OSError, EOFError, http.client.HTTPException, ValueError):
        _bad["n"] += 1
        if _bad["n"] >= BAD_MAX: _bad.update(n=0, until=now() + BAD_S)
        return None

def first(argv, env, to, plain, real, clock=time.monotonic):
    """runner.run's one call: get() for a plain read, else (or when it has no answer) real(seconds) = the real program with the time that is LEFT of `to`, so a read never runs past its budget. None = no limit."""
    t0 = clock(); p = get(argv, env, to) if plain else None
    return p if p is not None else real(None if to is None else max(1, to - (clock() - t0)))
