#!/usr/bin/env python3
"""Owner one-time setup: create the ONE private Slack channel factory-owner for the owner only (#2084, #1486, #1673). Agents never run it.
Creates the channel (name = the prefix rule: factory- + owner) as the bridge's bot, invites the owner (the bot is a member as its creator), and writes its id to the
private file owner_channel in the private folder ~/.oren/slack (same as the dot channels script). owner-ask and news posts go there afterwards (restart the bridge). The dot is NOT invited.
An existing channel with that name is reused ONLY when it is private and its members are exactly the owner and the bot; otherwise nothing is changed. Ids are never printed.
Rules: backup first (outside the repo, path printed); change nothing if something is unexpected; undo is printed.
  --check  = dry run: changes NOTHING (no channel, no file, no backup; it only reads the channel list) and says what it would do.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
If the bot lacks a scope (groups:write to create, groups:read to list), nothing is changed and the scope and this script are named.
Run from the repo root: python3 tools/owner_scripts/2084_slack_owner_channel.py [--check]"""
import argparse, json, os, re, shutil, sys, time, urllib.parse, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

NAME = "factory-owner"      # PREFIX "factory-" (tools/runner/slack_bridge.py) + "owner"
FILE = "owner_channel"
SELF = _py.cmd("tools/owner_scripts/2084_slack_owner_channel.py")
USER = r"[UW][A-Z0-9]{6,}"

def folder():      # the same private folder as the dot channels script (one place decides it)
    import importlib.util
    spec = importlib.util.spec_from_file_location("s2010", Path(__file__).resolve().parent / "2010_slack_dot_channels.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m.folder()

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

def scope_hint(e): return f" Add the missing scope to the Slack app of the bot, then run again: {SELF}" if "missing_scope" in str(e) else ""

def main(check=False, d=None, api=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    d = d or folder(); owner, bot = rd(d, "owner_id"), rd(d, "bot_id")
    if not rd(d, "bot_token"): print("bot_token is missing in the private slack folder. Nothing changed."); return 1
    if not re.fullmatch(USER, owner): print("owner_id is missing or unexpected. Nothing changed."); return 1
    api = api or slack_api(rd(d, "bot_token"))
    try: found = {c["name"]: c for c in api("conversations.list", types="public_channel,private_channel", exclude_archived="true", limit=1000).get("channels", [])}      # read only
    except SlackError as e: print(f"Cannot read the channel list ({e}).{scope_hint(e)} Nothing changed."); return 1
    ch = found.get(NAME); cid = ch["id"] if ch else None
    if cid:
        if ch.get("is_private") is not True: print(f"{NAME} exists but is not a private channel. Make it private or archive it in Slack and run again. Nothing changed."); return 1   # #4263
        try: members = set(api("conversations.members", channel=cid, limit=1000).get("members", []))
        except SlackError as e: print(f"Cannot read the members of {NAME} ({e}).{scope_hint(e)} Nothing changed."); return 1
        want = {owner, bot} if bot else None
        if (want and members != want) or (not want and (owner not in members or len(members) != 2)):
            print(f"{NAME} exists but its members are not exactly the owner and the bot. Remove the others in Slack (or archive it) and run again. Nothing changed."); return 1
        if rd(d, FILE) == cid: print("Already done. Nothing changed."); return 0
    print(f"  {NAME}: {'exists (owner and bot only)' if cid else 'missing'}, id file {'ok' if cid and rd(d, FILE) == cid else 'to write'}")
    if check: print(f"CHECK: would back up {d}, {'reuse the channel' if cid else 'create the channel as private and invite the owner'}, write the id file. Nothing changed."); return 0
    bak = None
    if d.is_dir() and any(d.iterdir()):
        stamp = time.strftime("%Y%m%d-%H%M%S"); bak = d.with_name(f"slack.bak-{stamp}")
        for k in range(2, 100):
            if not bak.exists(): break
            bak = d.with_name(f"slack.bak-{stamp}-{k}")
        shutil.copytree(d, bak); print(f"Backup: {bak}")
    undo = (f"restore {bak}" if bak else f"delete {d / FILE}") + (" and archive the new channel in Slack" if not cid else "")
    try:
        if not cid:
            cid = api("conversations.create", name=NAME, is_private="true")["channel"]["id"]
            try: api("conversations.invite", channel=cid, users=owner)
            except SlackError as e:
                if "already_in_channel" not in str(e): raise
        d.mkdir(parents=True, exist_ok=True); (d / FILE).write_text(cid + "\n", encoding="utf-8")
        try: (d / FILE).chmod(0o600)
        except OSError: pass
    except (SlackError, OSError) as e:
        if "conversations.create" in str(e): print(f"Could not create {NAME} ({e}).{scope_hint(e)} No channel and no id file were made" + (f" (only the backup {bak})." if bak else ".")); return 1
        print(f"Stopped half-way: {e}.{scope_hint(e)} Undo: {undo}."); return 2
    print(f"Done. Undo: {undo}. Then restart the bridge."); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
