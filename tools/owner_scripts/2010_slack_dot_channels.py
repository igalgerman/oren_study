#!/usr/bin/env python3
"""Owner one-time setup: create the two private dot channels in Slack (#2010, #1486, #1673). Agents never run it.
Creates the channels named in tools/runner/slack_allow.json (block dot: to_channel = factory-to-dot, from_channel = factory-from-dot) with the bridge's bot,
invites the owner and the dot (owner_id and dot_id from the PRIVATE folder <OREN_HOME or ~/.oren>/slack), and writes their ids to the private files
dot_channel (= factory-to-dot) and dot_from_channel (= factory-from-dot). A channel that already exists is reused (no second one); an older dot_channel file that points to another channel is replaced (the backup keeps it). Ids are never printed.
Rules: backup first (outside the repo, path printed); change nothing if something is unexpected; undo is printed.
  --check  = dry run: changes NOTHING (no channel, no file, no backup; it only reads the channel list) and says what it would do.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
If the bot lacks the scope to create private channels (groups:write), nothing is changed and the missing scope is named.
Run from the repo root: python3 tools/owner_scripts/2010_slack_dot_channels.py [--check]"""
import argparse, json, os, re, shutil, sys, time, urllib.parse, urllib.request
from pathlib import Path

ALLOW = Path(__file__).resolve().parents[1] / "runner" / "slack_allow.json"
FILES = ("dot_channel", "dot_from_channel")      # private file for the to-dot id, then the from-dot id
USER = r"[UW][A-Z0-9]{6,}"

def folder(): return Path(os.environ.get("OREN_HOME") or Path.home() / ".oren") / "slack"

def rd(d, n):
    try: return (d / n).read_text(encoding="utf-8").strip()
    except OSError: return ""

class SlackError(Exception): pass

def slack_api(token):
    def call(method, **kw):
        req = urllib.request.Request("https://slack.com/api/" + method, urllib.parse.urlencode(kw).encode(), {"Authorization": "Bearer " + token})
        with urllib.request.urlopen(req, timeout=30) as r: j = json.loads(r.read().decode("utf-8"))
        if not j.get("ok"): raise SlackError(f"{method}: {j.get('error')}" + (f" (needs {j['needed']})" if j.get("needed") else ""))
        return j
    return call

def names(): d = json.loads(ALLOW.read_text(encoding="utf-8"))["dot"]; return d["to_channel"], d["from_channel"]

def main(check=False, d=None, api=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    d = d or folder(); chans = names(); owner, dot = rd(d, "owner_id"), rd(d, "dot_id")
    if not rd(d, "bot_token"): print("bot_token is missing in the private slack folder. Nothing changed."); return 1
    if not (re.fullmatch(USER, owner) and re.fullmatch(USER, dot)): print("owner_id or dot_id is missing or unexpected (run 1873_slack_dot_id.py first). Nothing changed."); return 1
    if owner == dot: print("owner_id and dot_id must differ. Nothing changed."); return 1
    api = api or slack_api(rd(d, "bot_token"))
    try: existing = {c["name"]: c["id"] for c in api("conversations.list", types="public_channel,private_channel", exclude_archived="true", limit=1000).get("channels", [])}      # read only
    except SlackError as e: print(f"Cannot read the channel list ({e}). Nothing changed."); return 1
    todo = [(n, c) for n, c in zip(FILES, chans) if not (existing.get(c) and rd(d, n) == existing[c])]      # a file counts only when it holds the id of the channel with that name (an old dot_channel file does not)
    for n, c in zip(FILES, chans): print(f"  {c}: {'exists' if existing.get(c) else 'missing'}, id file {'ok' if (existing.get(c) and rd(d, n) == existing[c]) else 'to write'}")
    if not todo: print("Already done. Nothing changed."); return 0
    if check: print(f"CHECK: would back up {d}, create the missing channel(s) as private (an existing one is reused), invite the owner and the dot, write the id file(s). Nothing changed."); return 0
    bak = None
    if d.is_dir() and any(d.iterdir()):
        bak = d.with_name(f"slack.bak-{time.strftime('%Y%m%d-%H%M%S')}"); shutil.copytree(d, bak); print(f"Backup: {bak}")
    saved = []
    for n, c in todo:
        try:
            cid = existing.get(c) or api("conversations.create", name=c, is_private="true")["channel"]["id"]
            try: api("conversations.invite", channel=cid, users=f"{owner},{dot}")
            except SlackError as e:
                if "already_in_channel" not in str(e): raise
            d.mkdir(parents=True, exist_ok=True); (d / n).write_text(cid + "\n", encoding="utf-8")
            try: (d / n).chmod(0o600)
            except OSError: pass
            saved.append(n); print(f"  {c}: ready")
        except (SlackError, OSError) as e:
            print(f"Stopped half-way at {c}: {e}. Undo: " + (f"restore {bak}" if bak else "delete " + (", ".join(str(d / x) for x in saved) or "nothing was saved")) + "; archive any channel it made in Slack.")
            return 2
    print("Done. Undo: " + (f"restore {bak}" if bak else "delete " + ", ".join(str(d / x) for x in saved)) + " and archive the new channels in Slack. Then restart the bridge."); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
