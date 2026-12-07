# #814: python tools/split/test_game_settings.py  (fake gh answers; no network)
import io, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_settings as S

SECRET = "ghp_SECRET_VALUE_123"
def answers(prot=True, issues=False, limit="collaborators_only", fork="all_external_contributors", auto=True, squash=True, delb=True,
            force=False, delete=False, admins=True, readable=True):
    def fake(path):
        if not readable: return 1, "HTTP 404"
        if path.endswith("/branches/main/protection"):
            if not prot: return 1, "HTTP 404 Branch not protected"
            return 0, json.dumps({"required_status_checks": {"contexts": ["tests"], "token": SECRET}, "enforce_admins": {"enabled": admins},
                                  "allow_force_pushes": {"enabled": force}, "allow_deletions": {"enabled": delete}})
        if path.endswith("/interaction-limits"): return 0, json.dumps({"limit": limit, "expires_at": "x"} if limit else {})
        if path.endswith("/fork-pr-contributor-approval"): return 0, json.dumps({"approval_policy": fork})
        return 0, json.dumps({"allow_auto_merge": auto, "allow_squash_merge": squash, "delete_branch_on_merge": delb, "has_issues": issues, "secret": SECRET})
    return fake

def run_check(game_fake, infra_fake):
    def fake(path): return (game_fake if "learn-quest" in path else infra_fake)(path)
    S.RUN = fake; buf = []
    rc = S.check("o/learn-quest", "o/oren_study", out=buf.append)
    return rc, "\n".join(buf)

# everything right: OK, exit 0, no secret value printed
rc, out = run_check(answers(), answers(issues=True))
assert rc == 0 and "DIFF" not in out and "UNREADABLE" not in out and SECRET not in out, out
assert out.count("OK") == 10 and "issues off: game=True infra=False want=True" in out

# every setting wrong or missing is reported, each on its own line
rc, out = run_check(answers(prot=False, issues=True, limit=None, fork="none", auto=False, squash=False, delb=False), answers())
assert rc == 1 and SECRET not in out
for name in ("required check tests", "no force push", "no deletion", "rule holds for admins", "auto-merge allowed", "squash merge allowed",
             "head branches deleted", "issues off", "interaction limit", "fork PR workflows approval"):
    assert any(l.startswith("UNREADABLE") or l.startswith("DIFF") for l in out.splitlines() if f" {name}:" in l), name
rc, out = run_check(answers(force=True, delete=True, admins=False), answers())
assert rc == 1 and out.count("DIFF") == 3 and "no force push: game=False" in out and "rule holds for admins: game=False" in out
rc, out = run_check(answers(readable=False), answers()); assert rc == 1 and out.count("UNREADABLE") == 9 and "DIFF       interaction limit" in out   # no answer for the limit = no limit set
print("ok check")

# apply: needs the typed repo name; the tool never runs it by itself
ran = []; S.EXEC = lambda c, body=None: (ran.append((c, body)), (0, ""))[1]
lines = []
assert S.apply("o/learn-quest", ask=lambda p: "yes", out=lines.append) == 2 and not ran            # wrong confirmation: nothing changes
assert S.apply("o/learn-quest", ask=lambda p: "o/learn-quest", out=lines.append) == 0 and len(ran) == 5
# #1370: protection with the required check is set FIRST; auto-merge is turned on only after it, in its own call
names = [" ".join(c) for c, _ in ran]
prot_i = next(i for i, n in enumerate(names) if "branches/main/protection" in n)
auto_i = [i for i, n in enumerate(names) if "allow_auto_merge" in n]
assert prot_i == 0 and auto_i == [len(ran) - 1] and prot_i < auto_i[0], names
joined = " ".join(" ".join(c) for c, _ in ran) + " ".join(b or "" for _, b in ran)
assert "has_issues=false" in joined and "allow_auto_merge=true" in joined and "delete_branch_on_merge=true" in joined and "collaborators_only" in joined
body = json.loads([b for _, b in ran if b][0]); assert body["enforce_admins"] is True and body["allow_force_pushes"] is False and body["required_status_checks"]["contexts"] == ["tests"]
assert all("o/learn-quest" in " ".join(c) for c, _ in ran) and not any("oren_study" in " ".join(c) for c, _ in ran)   # only ever GAME
# a failed protection call leaves auto-merge off: that call is never made
ran.clear()
S.EXEC = lambda c, body=None: (ran.append((c, body)), (1, "HTTP 404 no main") if "protection" in " ".join(c) else (0, ""))[1]
lines = []; assert S.apply("o/learn-quest", ask=lambda p: "o/learn-quest", out=lines.append) == 1
assert ran and not any("allow_auto_merge" in " ".join(c) for c, _ in ran), ran
assert any("auto-merge" in l and "not turned on" in l for l in lines), lines
S.EXEC = lambda c, body=None: (1, "boom SECRET")
lines = []; assert S.apply("o/learn-quest", ask=lambda p: "o/learn-quest", out=lines.append) == 1 and "SECRET" not in "\n".join(lines)
print("test_game_settings ok")

# ---- #1633: INFRA target mode (fresh sw-factory) + old-repo archive check, read-only
LABELS = list(S.REQUIRED_LABELS)
def infra_fake(prot=True, issues=True, limit="collaborators_only", fork="all_external_contributors", auto=True, squash=True, delb=True,
               force=False, delete=False, admins=True, email="1+x@users.noreply.github.com", labels=None, empty=False):
    base = answers(prot=prot, issues=issues, limit=limit, fork=fork, auto=auto, squash=squash, delb=delb, force=force, delete=delete, admins=admins)
    def fake(path):
        if path.endswith("/commits?per_page=1"):
            return (1, "HTTP 409 Git Repository is empty") if empty else (0, json.dumps([{"commit": {"author": {"email": email}, "committer": {"email": email}}}]))
        if "/labels?" in path: return 0, json.dumps([{"name": n} for n in (LABELS if labels is None else labels)])
        return base(path)
    return fake
def run_infra(fake):
    S.RUN = fake; buf = []; rc = S.check_infra("o/sw-factory", out=buf.append); return rc, "\n".join(buf)
rc, out = run_infra(infra_fake()); assert rc == 0 and "MISSING" not in out and SECRET not in out and out.count("OK ") >= 12, out
rc, out = run_infra(infra_fake(prot=False, issues=False, limit=None, fork="none", auto=False, squash=False, delb=False, email="me@example.com", labels=["core"]))
assert rc == 1 and SECRET not in out
for name in ("required check tests", "no force push", "no deletion", "rule holds for admins", "auto-merge allowed", "squash merge allowed", "head branches deleted",
             "issues on", "interaction limit", "fork PR workflows approval", "e-mail privacy", "labels present"):
    assert any(l.startswith("MISSING") for l in out.splitlines() if f" {name}:" in l), (name, out)
assert "P1" in out and "ready-for-agent" in out            # the exact missing labels are named
rc, out = run_infra(infra_fake(force=True, admins=False)); assert rc == 1 and out.count("MISSING") == 2, out
rc, out = run_infra(infra_fake(labels=[l for l in LABELS if l != "P2"])); assert rc == 1 and "P2" in out and out.count("MISSING") == 1, out
rc, out = run_infra(infra_fake(empty=True)); assert rc == 1 and "e-mail privacy" in out        # an empty repo: the commit e-mail cannot be read
S.RUN = lambda p: (1, "HTTP 500"); buf = []; assert S.check_infra("o/sw-factory", out=buf.append) == 1 and "UNREADABLE" in "\n".join(buf)

def archive_fake(archived=True, private=True, actions=False, readable=True):
    def fake(path):
        if not readable: return 1, "HTTP 500"
        if path.endswith("/actions/permissions"): return 0, json.dumps({"enabled": actions})
        return 0, json.dumps({"archived": archived, "private": private})
    return fake
def run_arch(fake):
    S.RUN = fake; buf = []; rc = S.check_archive("o/old", out=buf.append); return rc, "\n".join(buf)
rc, out = run_arch(archive_fake()); assert rc == 0 and "MISSING" not in out and out.count("OK ") == 3, out
rc, out = run_arch(archive_fake(archived=False, private=False, actions=True)); assert rc == 1 and out.count("MISSING") == 3, out
rc, out = run_arch(archive_fake(actions=True)); assert rc == 1 and out.count("MISSING") == 1 and "no workflow can run" in out, out
rc, out = run_arch(archive_fake(readable=False)); assert rc == 1 and out.count("UNREADABLE") == 3, out
assert "infra" in S.REQUIRED_LABELS and "spec" not in S.REQUIRED_LABELS   # #2710
print("test_game_settings infra ok")
