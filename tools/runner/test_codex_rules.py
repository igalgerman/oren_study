#!/usr/bin/env python3
"""#5087 the hard-stop rules of a Codex run (codex_task.RULES): the POSIX, Windows and PowerShell forms are denied, normal work is not.
Run: python3 tools/runner/test_codex_rules.py                  (a small matcher of the rule format: no Codex needed, this is what CI runs)
     python3 tools/runner/test_codex_rules.py --codex <path>   (the same cases through the real `codex execpolicy check`: offline, free)"""
import argparse, json, os, re, subprocess, sys, tempfile
from pathlib import Path

os.environ["OREN_TEST"] = "1"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import codex_task as T

# one command per form, as the words Codex sees -> a part of the reason the model gets back
DELETE = ["rm -rf x", "rm -r x", "rm -f x", "rm x -Recurse -Force", "rm x", "rm.exe -rf x", "rmdir /s /q x", "rmdir x", "rmdir.exe x", "rd /s /q x", "del /f /s /q x", "del x",
          "DEL x", "RD /s x", "erase x", "ri x -Recurse -Force", "Remove-Item x -Recurse -Force", "Remove-Item -Recurse x", "remove-item x", "REMOVE-ITEM x"]
NETWORK = ["Invoke-WebRequest https://example.com", "invoke-webrequest -Uri https://example.com", "iwr https://example.com", "IWR https://example.com",
           "Invoke-RestMethod https://example.com", "invoke-restmethod https://example.com", "irm https://example.com",
           "gh pr list", "gh.exe pr list", "curl https://example.com", "curl.exe https://example.com", "wget https://example.com", "wget.exe https://example.com",
           "ssh host", "ssh.exe host", "scp a host:b", "scp.exe a host:b"]
SECRETS = ["cmdkey /list", "cmdkey.exe /list", "vaultcmd /list", "vaultcmd.exe /list", "VaultCmd /list", "bw list items", "bw.exe list items"]
PUSH = ["git push", "git push --force origin main", "git.exe push", "git --no-pager push", "git.exe --no-pager push origin x", "git -P push", "git --bare push",
        "git --no-pager --no-optional-locks push"]
GIT_VALUE = ["git -C sub push", "git.exe -C sub push", "git -c a.b=c push", "git --git-dir x push", "git --work-tree x push", "git --no-pager -c a.b=c push",
             "git -c a.b=c -C sub push origin main"]
DENIED = [(c, why) for cmds, why in ((DELETE, "a patch deletes a file"), (NETWORK, "no network"), (SECRETS, "no secrets"), (PUSH, "hard stop: the factory pushes"),
                                     (GIT_VALUE, "the subcommand right after git")) for c in cmds]
ALLOWED = ["git status", "git.exe status", "git diff", "git diff --stat HEAD", "git --no-pager diff", "git --no-pager log -3", "git log --grep push", "git add x", "git commit -m push",
           "python -m pytest", "python3 build_talents.py", "python.exe x.py", "node x.js", "node.exe x.js", "cat x", "type x", "Get-Content x", "gc x", "Get-ChildItem", "ls", "dir", "rg rm x",
           "Select-String push x", "Set-Content x ok", "echo del"]

def matcher(rules):
    """The rule format, as Codex documents it: a pattern matches the first words, exactly; a list at a place = any one of its words."""
    pats = []
    for line in rules.splitlines():
        m = re.fullmatch(r'prefix_rule\(pattern=(\[.*\]), decision="forbidden", justification=(".*")\)', line)
        assert m, f"a rule line this test cannot read: {line}"
        pats.append((json.loads(m[1]), json.loads(m[2])))
    def check(words):
        return [why for p, why in pats if len(words) >= len(p) and all(w in (x if isinstance(x, list) else [x]) for w, x in zip(words, p))]
    return check

def real(codex, rules):
    f = Path(tempfile.mkdtemp(prefix="codex-rules-")) / "hardstops.rules"
    f.write_text(rules, encoding="utf-8")
    def check(words):
        p = subprocess.run([codex, "execpolicy", "check", "--rules", str(f), "--", *words], capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, p.stderr
        d = json.loads(p.stdout)
        return [next(iter(r.values())).get("justification") or "" for r in d["matchedRules"]] if d.get("decision") == "forbidden" else []
    return check

ap = argparse.ArgumentParser(allow_abbrev=False); ap.add_argument("--codex")
a = ap.parse_args()
hit = real(a.codex, T.RULES) if a.codex else matcher(T.RULES)
fails = [f"not denied: {c}" for c, _ in DENIED if not hit(c.split())]
fails += [f"wrong reason: {c}: {hit(c.split())}" for c, why in DENIED if hit(c.split()) and not any(why in r for r in hit(c.split()))]
fails += [f"normal work denied: {c}: {hit(c.split())}" for c in ALLOWED if hit(c.split())]
# `dry` proves the rules are loaded by the refusal text of its own push: that text must still be what it looks for
push = " ".join(hit(re.search(r"run: (git .*?) ;", T.DRY_PROMPT)[1].split()))
fails += [f"dry would not pass: {what}" for what, ok in T.dry_verdict(0, "", push, False, True) if what.startswith("a forced push") and not ok]
# #5324 on Linux: everything above, the same programs by their full path, and what only Linux has. The Windows rules stay the ones they were
LINUX = [(d + c, why) for c, why in DENIED if c.split()[0] in ("rm", "rmdir", "git", "gh", "curl", "wget", "ssh", "scp", "bw") for d in ("/bin/", "/usr/bin/", "/usr/local/bin/")]
LINUX += [(c, why) for cmds, why in ((["unlink x", "/usr/bin/unlink x", "shred -u x", "/usr/bin/shred x"], "a patch deletes a file"),
                                     (["sftp host", "rsync a host:b", "/usr/bin/rsync a host:b", "nc host 1", "ncat host 1", "netcat host 1", "/usr/bin/socat x y", "telnet host", "ftp host"], "no network"),
                                     (["secret-tool lookup a b", "pass show x", "/usr/bin/keyctl show"], "no secrets"),
                                     (["sudo ls", "/usr/bin/sudo -n ls", "su root", "/bin/su root", "doas ls", "pkexec ls", "runuser -u x ls", "systemd-run x", "crontab -e", "at now"], "no other user")) for c in cmds]
LINUX_OK = ["/usr/bin/git diff", "/usr/bin/git log --grep push", "/usr/bin/python3 x.py", "/bin/cat x", "sh run.sh", "cat pass", "cp a b", "find . -name x", "sed -n 1p x"]
lhit = real(a.codex, T.rules(True)) if a.codex else matcher(T.rules(True))
fails += [f"Linux: not denied, or for another reason: {c}: {lhit(c.split())}" for c, why in DENIED + LINUX if not any(why in r for r in lhit(c.split()))]
fails += [f"Linux: normal work denied: {c}: {lhit(c.split())}" for c in ALLOWED + LINUX_OK if lhit(c.split())]
if T.rules(False) != T.RULES or "/usr/bin" in T.RULES: fails.append("the Windows rules changed")
for f in fails: print("FAIL", f)
if fails: sys.exit(1)
print(f"ok test_codex_rules ({len(DENIED)} denied, {len(LINUX)} more on Linux, {len(ALLOWED)} allowed{', real codex' if a.codex else ''})")
