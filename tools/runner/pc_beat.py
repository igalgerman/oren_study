"""#1701: the PC watchdog publishes its beat: repo variable PC_BEAT_TS = epoch seconds, about every 5 min, through `gh api`.
cloud_idle.py (#866) reads it: fresh = the PC is alive and speaks itself (#891); unset = silent. The repo comes from projects.toml
(project `pc_beat_project`, default infra), the variable name from config (`pc_beat_var`). A failed write never raises: logged once per failure streak, retried at the next beat."""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
INTERVAL_S = 300

def repo(cfg=None):
    import projects
    return projects.repo_for((cfg or {}).get("pc_beat_project", "infra"))

def gh_write(repo_, name, value, timeout=20):
    """Real writer: -> (ok, why). PATCH the variable; 404 = not created yet -> POST it. Never raises."""
    base = f"repos/{repo_}/actions/variables"
    try:
        r = subprocess.run(["gh", "api", "-X", "PATCH", f"{base}/{name}", "-f", f"name={name}", "-f", f"value={value}"], capture_output=True, text=True, timeout=timeout)
        if r.returncode and "404" in (r.stdout + r.stderr):
            r = subprocess.run(["gh", "api", "-X", "POST", base, "-f", f"name={name}", "-f", f"value={value}"], capture_output=True, text=True, timeout=timeout)
        return (r.returncode == 0), ("" if r.returncode == 0 else (r.stderr or r.stdout).strip()[:120])
    except Exception as e:
        return False, type(e).__name__

def tick(now, st, write, repo_, name="PC_BEAT_TS", log=lambda m: None, interval=INTERVAL_S):
    """Pure-ish: one beat when `interval` has passed since the last TRY (a failed try waits the same interval). write(repo, name, value) -> (ok, why).
    st = {'last': try time, 'failing': bool}. -> new st. Never raises."""
    if now - st.get("last", 0) < interval: return st
    st = dict(st, last=now)
    try: ok, why = write(repo_, name, str(int(now)))
    except Exception as e: ok, why = False, type(e).__name__
    if ok:
        if st.get("failing"): log("#1701 PC beat write works again")
        st["failing"] = False
    else:
        if not st.get("failing"): log(f"#1701 PC beat write failed ({why}); retrying every {interval // 60} min, logged once")
        st["failing"] = True
    return st
