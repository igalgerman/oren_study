#!/usr/bin/env python3
"""#5326 (part of #5303): move the whole factory to another machine in one go, and back.
  python3 tools/move/switch.py to NAME [--check] [--wait-min N]          NAME = a machine of [machines] in the settings
  python3 tools/move/switch.py back [--check] [--wait-min N] [--target-is-off]
  python3 tools/move/switch.py serve                                     the other side's command: one JSON request on stdin, one JSON line back
--check lists every step and what is missing, and changes nothing. Run it from a plain terminal: the role sessions are stopped.
Settings (config.local.toml): the machines as in tools/runner/link.py, on both machines, and here how to run this file on the other one:
      [machines.server]
      switch = ["ssh", "-o", "BatchMode=yes", "factory", "python3", "CHECKOUT/tools/move/switch.py", "serve"]
      herdr = "factory"      # #5510: its ssh host, added to the herdr app here (window.py); also needs `open` (link.py)
The rule: one side is started only after the other one said that it is stopped. `back` is the same move the other way round. The mark .runs/moved_away.json
(freeze.py) keeps a side off, also after a restart. If a step fails, the side that ran runs again and the other one is off; if the other one does not confirm that
it stopped, nothing is started here. `back` first updates this checkout (fast-forward to origin/main, #5516). Copied: ALLOW, and the private places of
Side._private (#5489: private notes, Claude memory, work-folder notes and reports), and of all that nothing with play data, a secret or a session transcript;
keys and logins are never copied (#5661: in the ask ledger a pasted token is replaced in the copy). A file that names the child stays too, except the exact keys of NAME_OK (#5604). The private places are only added to: a newer file
replaces an older one, nothing is deleted there. Except the owner's approval files (OWNER_WORD, #5551): they are as on the machine that ran.
Not tried with a real second machine yet (there is none): test_switch.py uses fakes."""
import argparse, base64, fnmatch, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
for _d in ("backup", "move", "", "runner"): sys.path.insert(0, str(TOOLS / _d))
import backup, freeze as F, handoff, link, localcfg, placement, recover, scrub, window

CALL_S = 600             # one call of the other side (the setup check asks GitHub and Claude; a copy can be large)
POLL_S = 10
HANDOFF_S = 600          # the roles get this long to write their handoffs
START_S = 900            # recover waits up to 5 minutes for the network
STOP_TRIES = 20
UPDATED = "SWITCH_UPDATED"      # #5516: set on the second start of `back`, after the checkout was updated
VIEW_TAIL = 3000         # lines of stats.jsonl that the PC's panel gets (away_view.py, #5327)
WAIT_MIN = 180           # default time for the running work to end

# What goes to the other machine: the factory's own state, so that work goes on there. Everything else in .runs stays: logs, caches, locks, process ids, what sessions printed.
# The last block (#5260): guard marks and `already told` marks; without them the other machine repeats an alarm or its work. What stays, with the reason: STAYS in test_switch.py.
ALLOW = tuple("runs/" + p for p in """
roles/*-state.md inspector_queue.jsonl inspector_off.jsonl inspector_queue.pos inspector_notes.json msg_open.json asks.json ask_ledger.json intake_trace.json intake_tried.json intake_cap.json
jobq/[0-9]*.json jobq/filed.json jobq/done.log lanes/[0-9]*.json
owner_q.json owner_action.json owner_days.json owner_issues.json owner_round.json owner_task.json owner_task.log owner_task_moves.json owner_task_places.json owner_todo.json owner_waiting.json owner_waits.json
owner_weekly.json owner_order_alarm.json qwin.json qwin_chat.json qwin_standing.json orch_*.json away.json manager_orders.json
governor.json override.json gov_*.json gov_decisions.jsonl pace.json week_fill.json usage.json usage_hist.jsonl usage_calib.json usage_roles.json freeze_spans.json
credit_*.json credit_*.jsonl core_limit.json core_wait.json express_cap.json model_starts.json stats.jsonl eta.jsonl providers.json grades.json grades_proposal.json site_grades.json
review_log.jsonl script_heads.jsonl hand_reviews.jsonl review_gap.json review_effort_guard.json fix_narrow_guard.json severity_shadow.jsonl issue_held.json dead_lanes.json remote_refused.json
cap_skip.json conflicts.json conflict_refused.json red_stale.json ci_gate.json main_only_carry.json live_check.json voice_health.json date_checks.json p0_watch.json
stuck.json stuck_ladder.json loop_gate_state.json loops_state.json loop_cases.json loop_causes.jsonl lessons.json repair_gate.json
groom_*.json groom_*.jsonl ticket_groom.json hygiene_*.json skeptic_*.json skeptic_log.jsonl start_gate_*.json start_gate_log.jsonl needs_update.json world_map.json
prestart_rules.json unblock_priority.json blocker_hygiene.json label_first_seen.json sweep_seen.json task_trigger.json creator_score.json
nightly.state.json trends.state.json observer.state.json ai_observer.state.json goals.json mission.json topics.json three_repos.json starts_per_pr.json
[0-9]*/where [0-9]*/remote.json [0-9]*/record.json [0-9]*/answer.json [0-9]*/rung [0-9]*/rung.blocked [0-9]*/resume [0-9]*/stacked_on [0-9]*/tester_wait
[0-9]*/post_pass [0-9]*/gate_wait_head [0-9]*/merge_ok_hold [0-9]*/main_red_hold.json [0-9]*/core_wait [0-9]*/net_head [0-9]*/next_try.json [0-9]*/day_starts.json [0-9]*/model_starts.json
[0-9]*/wait_checkpoint.json [0-9]*/stops.json
codex/approved-[0-9]*.json codex/toclaude-[0-9]*.json codex/fix*-[0-9]*.json codex/tested-[0-9]*.json codex/sessions/[0-9]*.json
mirror.json split_flip.json deploy_go.json deploy_watch.json main_red.json nightly_dated.json owner_merge_audit.json main_idle.json pool_wait.json pool_wait.gate crash_issue.json name_redo.json close_by_symptom.json
gate_unreadable.json actions_told.json mergegap.json mergegap-*.json canary.json backoff.json cutover_watch.json move_check.json effort_trial.json fold_followups_undo.json wait_relabel_undo.json
alerts.json pending_alarms.json alarm_text.json idle_alarm.json zero_lanes.json lane_count.json progress_alarm.json finish_alarm.json stall_alarm.json inbox_waits.json wait_checks.json wait_merges.json stuck_decide.json cutover_stall.json startable_alarm.json free_lane_alarm.json gap_check.json sos.json sos_held.json
usage_alarm.json usage_alarms.json usage_monitor.json usage_cuts.jsonl usage_prompt_last.json usage_report.json usage_review.json plan.json use_it_owner.json ramp_check.json lean_start.json
gh_limited.json gh_budget_watch.json gh_gql_alarm.json gh_webhook.json interaction_limit.json repo_access.json cloud_probe.json desks_state.json models_seen.json findwork.json
console_mirror.json console_msgs.json console_now.json console_probe.json console_state.json console_fastclose.json owner_count.json report_registry.json logkey_check.json
dot_request_seen.json roy_push.json slack_state.json slack_cutover.json spam_seen.json msg_line.json parked-at.json auto-batch.json value_gate.json skill_usage_state.json privacy_scrub.json
script_gate_pending.json world_map_fail.json topics_notified.json inspector_queue.alarmed health/act.json handsend/[0-9]*.json reports/*.read acceptance_ask.txt observer.last ai_observer.last garden.last
reviewer_eval.json reviewer_eval_replies.jsonl review_trial.json rule_trial.json rule_acts.jsonl auto_wait_pr.json""".split())
FILES = ("inspector_handoff", "executor_queue")         # single files outside .runs, by their settings key (their place differs per machine)
# #5489: what lives only on a machine, outside .runs. Names under the private folder (~/.oren/); no key, no play data, not the list of the child's names.
PRIVATE_HOME = ("roles/*.md", "relay/records.jsonl", "asks.json", "dot_tasks.json", "board_topics.json", "credit_budget.json", "api_credit.json",
                "slack/private_channels", "d1_meter_tick.json", "owner_apply/audit.jsonl", "owner_apply/changed.json", "projects.local.toml", "private_projects.txt",
                "ask_ledger.json", "intake_trace.json", "dot_reminders.json", "relay/askback.json", "audit/*.jsonl",
                "audit/dot_exec_alarm.json", "d1_size_tick.json", "owner_auto/round.json", "owner_auto/asked.jsonl", "owner_auto/applied.jsonl",
                "dot/relay_owner_order_used.json", "dot/relay_owner_order_count.json")      # #5260: marks of what was told, sent or used, no switch
# #5551: the owner's word on what runs without asking him. The machine that ran decides: it replaces also a newer file, and one it does not have is removed.
OWNER_WORD = ("owner_auto/approved.json", "owner_auto/self_managed.json", "owner_apply/approved.json")
NAME_OK = backup.NAME_OK      # #5604: the one list of the exact keys that skip the name check, here both ways; the backup uses it too
NOTES = (".md", ".txt", ".json", ".jsonl", ".csv")      # what counts as a report
# #5661: the owner's own words; he may paste a token into a message. It is replaced in the copy, so the ledger is not left behind. No other file.
LEDGER = ("runs/ask_ledger.json", "home/ask_ledger.json")

STEPS = ("check the setup of {dst}: programs, logins, terminal tool; no factory runs there; add it to the herdr app here",
         "freeze {src}: no new work starts, and wait for the running work to end",
         "the roles on {src} write their handoffs",
         "mark {src} as moved away, stop its role sessions and watchdog, and look that they are gone",
         "copy state, role handoffs and private notes to {dst} (allow list only)",
         "start the factory on {dst} and look that it is up; {src} stays off until `back`")

class Failed(Exception):
    """A step did not work: the one line to print."""

class Unreachable(Failed):
    """The other machine gave no answer: nothing is known about it."""


# ---------- this machine, as the steps need it ----------
class Machine:
    """The real effects: the terminal tool, processes, recover.py, the setup check. Tests replace the whole object."""
    def __init__(self):
        import runner as R
        self.R, self.runs = R, R.RUNS
        self.files = {k: Path(R.CFG[k]) for k in FILES if R.CFG.get(k)}
        self.conf_dir = R.HERE
        self.home, self.claude = scrub.HOME, Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        self.work = Path(R.CFG["main_checkout"]).parent if R.CFG.get("main_checkout") else None
        self.reports = Path(R.CFG["reports_dir"]) if R.CFG.get("reports_dir") else None
        self.checkout = TOOLS.parent

    def update(self):
        """#5516: bring this checkout to origin/main (fast-forward only) -> "new" when the code changed, "same" when it was up to date."""
        def git(*a):
            rc, out = self.R.run(["git", "-C", str(self.checkout), *a], timeout=CALL_S // 2)
            if rc != 0: raise Failed(f"git {a[0]}: " + " ".join(out.strip().splitlines()[-2:])[:300])
            return out.strip()
        before = git("rev-parse", "HEAD"); git("fetch", "-q", "origin", "main"); git("merge", "-q", "--ff-only", "FETCH_HEAD")
        return "same" if git("rev-parse", "HEAD") == before else "new"

    def terminals(self):
        rc, out = self.R.hc("ls", "--all", "--json", timeout=60)
        d = recover._last_json(out) if rc == 0 else None
        if not isinstance(d, dict) or not isinstance(d.get("terminals"), list): raise Failed("the terminal tool does not answer (hc ls)")
        return d["terminals"]

    def with_lanes(self, terms): return self.R.with_lanes(terms)

    def hc(self, *args): return self.R.hc(*args, timeout=120)

    def end(self, addr):
        for args in (("keep", addr, "--off"), ("kill", addr), ("rm", addr)): self.R.hc(*args, timeout=60)

    def ask(self, role, addr):
        recover._ask({"hc": lambda *a: self.R.hc(*a, timeout=60)}, role, addr, recover.handoff_now_text(role, str(self.R.HERE / "handoff.py"), str(self.runs / "roles")))

    def alive(self, pid): return self.R.pid_alive(pid)
    def stop_pid(self, pid): __import__("procs").stop(pid, tree=True)
    def sleep(self, s): time.sleep(s)

    def recover(self):
        """The normal recovery, in its own process (it can take minutes), and the start at boot. -> what to say, or ''."""
        import procs, slack_io
        script = [sys.executable, str(TOOLS / "runner" / "recover.py")]
        rc, out = self.R.run([*script, "--install"], timeout=120)
        with open(self.runs / "switch.log", "a", encoding="utf-8") as log: slack_io.spawn_detached(script, log, cwd=str(TOOLS.parent))
        if rc: return "it will not start by itself after a restart of the machine: `recover.py --install` failed"
        return next((l for l in out.splitlines() if "enable-linger" in l), "")      # #5510: without it nothing starts until a login

    def cli(self, script, *args):
        """-> what one of the runner's read-only commands printed, or None."""
        rc, out = self.R.run([sys.executable, str(TOOLS / "runner" / script), *args], timeout=30)
        return out if rc == 0 else None

    def mirror(self):
        """#5327: this side's board and panel show the machine the factory is on now."""
        sys.path.insert(0, str(TOOLS / "herdr" / "factory-board")); import away_view
        away_view.ensure(self.runs)

    def missing(self):
        """What is not ready for the factory on this machine. Reads only."""
        import alive
        setup = ["powershell", "-NoProfile", "-File", str(TOOLS / "setup" / "setup.ps1"), "-Check"] if os.name == "nt" else ["bash", str(TOOLS / "setup" / "setup.sh"), "--check"]
        rc, out = self.R.run(setup, timeout=CALL_S // 2)
        lines = [l.strip() for l in out.splitlines()]
        self.optional = [l.removeprefix("optional ") for l in lines if l.startswith("optional ")]      # #5260: named by the dry run, no reason to refuse
        bad = [l for l in lines if re.match(r"MISSING |- |(missing|empty) .*\(required\)", l)]
        bad = bad if rc else []
        if rc and not bad: bad = [f"the setup check failed (exit {rc})"]
        try: self.terminals()
        except Failed as e: bad.append(str(e))
        return bad + [f"{tool} login: {state}" for tool, state in alive.report(runs=self.runs)["tools"].items() if state != "ok"]


# ---------- one side ----------
WORK = re.compile(r"(run|resolve|issue|review|test|intake|owner-task)(-|$)")
# lanes-b ... lanes-e: a new poller while a retired one still runs (runner.POLLER_NAMES)
STOP_NAMES, STOP_LOCKS = re.compile(r"watchdog|lanes(-[a-z])?|governor"), ("watchdog", "slack_bridge", "recover")

def _matches(key, patterns): return any(fnmatch.fnmatchcase(key, p) and key.count("/") == p.count("/") for p in patterns)
def allowed(key, allow=ALLOW): return key in FILES or (".." not in key.split("/") and _matches(key, allow))

def private_allowed(key):
    """Pure: the key names a file of a private place (#5489): home/, reports/, work/ (notes at its top), memory/@<folder suffix>/."""
    area, *rel = key.split("/")
    if not rel or any(x in ("", ".", "..") or "\\" in x or ":" in x for x in rel): return False
    note = rel[-1].lower().endswith(NOTES)
    if area == "home" and len(rel) > 1 and rel[0] == "reports" and rel[-1].startswith(("game-retro-", "game-health-")): return False      # #5516: play reports stay with the play log
    if area == "home": return _matches("/".join(rel), PRIVATE_HOME + OWNER_WORD) or (rel[0] == "reports" and len(rel) > 1 and note)
    if area == "reports": return note
    if area == "work": return len(rel) == 1 and rel[0].lower().endswith(".md")
    return area == "memory" and len(rel) > 1 and re.fullmatch(r"@(-[A-Za-z0-9-]+)?", rel[0]) is not None and rel[-1].endswith(".md")

class Side:
    """What one machine does for a move, one short call each. The other machine's Side is reached through Remote."""
    OPS = ("state", "check", "freeze", "unfreeze", "running", "ask", "unsaved", "stop", "leave", "read", "write", "start", "up", "view")

    def __init__(self, name, io):
        self.name, self.io, self.runs = name, io, Path(io.runs)
        self.allow = getattr(io, "allow", ALLOW)      # the copy list of this machine's checkout
    def do(self, op, **args): return getattr(self, "op_" + op)(**args)

    def _locks(self):
        """{lock name: process id} of the locks that a living process holds."""
        out = {}
        for p in self.runs.glob("*.lock"):
            try: pid = int(p.read_text(encoding="utf-8").split("\n")[0])
            except (OSError, ValueError): continue
            if pid != os.getpid() and self.io.alive(pid): out[p.stem] = pid
        return out

    def _live(self): return [t for t in self.io.terminals() if t.get("state") == "live"]
    def _factory(self): return [t for t in self._live() if recover.control_role(t) or STOP_NAMES.fullmatch(t.get("name") or "")]
    def _ours(self): return {n: p for n, p in self._locks().items() if n in STOP_LOCKS}

    def op_state(self): return {**F.moved_mark(self.runs), "frozen": (self.runs / "frozen").exists(), "active": bool(self._ours()) or any(not recover.shell_only(t) for t in self._factory())}

    def op_check(self):
        """-> {missing: [what stops the move], optional: [what a single tool lacks]}. A notes or reports place that is a git checkout is found here, before anything is stopped (#5260)."""
        tops = [Path(t) for t in (getattr(self.io, a, None) for a in ("reports", "work")) if t]
        return {"missing": self.io.missing() + ([] if scrub.names() else ["the private names list is empty: files about the child cannot be told apart"])
                + [f"{t} is a git checkout: notes and reports are never copied into one" for t in tops if (t / ".git").exists()], "optional": getattr(self.io, "optional", [])}

    def op_freeze(self):
        """-> True when it was frozen already."""
        flag = self.runs / "frozen"; was = flag.exists(); self.runs.mkdir(parents=True, exist_ok=True); flag.touch(); return was
    def op_unfreeze(self): F.unfreeze(self.runs)

    def op_running(self):
        """The work that has not ended yet. A worker window that is idle between turns is not running."""
        terms = self.io.with_lanes(self.io.terminals()); locks = self._locks(); ours = set(self._ours().values())
        busy = {t["name"] for t in terms if t.get("state") == "live" and WORK.match(t.get("name") or "") and not recover.shell_only(t)
                and (t["name"].startswith(("run", "resolve")) or t.get("status") not in ("done", "idle"))}
        auto = self.runs / "codex" / "auto.lock"      # the automatic Codex pass writes a time, not a process id (codex_auto.py)
        try:
            if time.time() - auto.stat().st_mtime < 70 * 60: busy.add("codex")
        except FileNotFoundError: pass      # no pass runs
        return sorted(busy | {n for n, p in locks.items() if p not in ours and n not in ("move", "away_view")})

    def op_ask(self):
        """Ask every live role for its handoff. -> {role: the age mark of the file before}"""
        before = {}
        for t in self._live():
            role = recover.control_role(t)
            if not role or role in before or not t.get("address"): continue
            before[role] = self._saved(role); self.io.ask(role, t["address"])
        return before

    def _saved(self, role):
        try: return handoff.live_path(role, self.runs).stat().st_mtime
        except OSError: return 0

    def op_unsaved(self, before): return {r: "old" if self._saved(r) else "none" for r, at in before.items() if self._saved(r) == at}

    def op_stop(self, to, phase="away"):
        """Mark, then stop, then look twice: what was being started when the mark came shows up in the second look."""
        F.set_moved(self.runs, to, phase); clean = 0
        for _ in range(STOP_TRIES):
            terms, locks = self._factory(), self._ours()
            clean = 0 if terms or locks else clean + 1
            if clean == 2: (self.runs / "watchdog.beat").unlink(missing_ok=True); return
            if not F.moved(self.runs): raise Failed(f"{self.name} was started again during the stop")
            for t in terms: self.io.end(t.get("address", ""))
            for pid in set(locks.values()): self.io.stop_pid(pid)
            self.io.sleep(3)
        raise Failed(f"{self.name}: still running after the stop: " + ", ".join(sorted({str(t.get("name")) for t in terms} | set(locks))))

    def op_leave(self): F.set_moved(self.runs, F.moved(self.runs), "away")

    def _tracked(self):
        """{key: path} of every file here that the allow list names."""
        found = {f"runs/{p.relative_to(self.runs).as_posix()}": p for a in self.allow for p in self.runs.glob(a.removeprefix("runs/")) if p.is_file()}
        return {**found, **{k: p for k, p in self.io.files.items() if p.is_file()}}

    def _slug(self):
        """The start of the name of Claude's memory folders for the checkouts in the work folder: the path with - for every other sign."""
        return backup.slug(getattr(self.io, "work", None))

    def _private_path(self, key):
        """-> (the place's top folder, the file) on this machine, or None: not a private file, or this machine has no such place."""
        if not private_allowed(key): return None
        area, rel = key.split("/", 1)
        if area != "memory":
            top = getattr(self.io, area, None)
            return (Path(top), Path(top) / rel) if top else None
        claude, slug = getattr(self.io, "claude", None), self._slug()
        if not claude or not slug: return None
        suffix, rel = rel.split("/", 1); top = Path(claude) / "projects" / (slug + suffix[1:]) / "memory"
        return top, top / rel

    def _private(self):
        """{key: (top, path)} of every private file here."""
        found = []
        home, reports, work = (getattr(self.io, a, None) for a in ("home", "reports", "work"))
        if home: found += [f"home/{p.relative_to(home).as_posix()}" for pat in (*PRIVATE_HOME, *OWNER_WORD, "reports/**/*") for p in Path(home).glob(pat)]
        if reports: found += [f"reports/{p.relative_to(reports).as_posix()}" for p in Path(reports).rglob("*")]
        if work: found += [f"work/{p.name}" for p in Path(work).glob("*.md")]
        claude, slug = getattr(self.io, "claude", None), self._slug()
        if claude and slug:
            for d in (Path(claude) / "projects").glob("*"):
                suffix = d.name[len(slug):] if d.name.startswith(slug) else None
                if suffix is None or (suffix and not suffix.startswith("-")): continue
                found += [f"memory/@{suffix}/{p.relative_to(d / 'memory').as_posix()}" for p in (d / "memory").rglob("*.md")]
        own = {p.resolve() for p in self.io.files.values()}      # the handoff and the executor queue go by their settings key
        out = {}
        for key in found:
            at = self._private_path(key)
            if at and at[1].is_file() and at[1].resolve() not in own and at[1].resolve().is_relative_to(at[0].resolve()): out[key] = at      # no link that leads out
        return out

    def _fetch(self, p):
        """-> (time, bytes), or None: gone since it was listed (a job that was just done, #5604). Windows refuses a file that is being deleted: one more look (#5260)."""
        for last in (False, True):
            try: return p.stat().st_mtime, p.read_bytes()
            except FileNotFoundError: return None
            except PermissionError:
                if last: raise
                self.io.sleep(1)

    def op_read(self):
        """-> {files: {key: [text in base64, time]}, left: {key: why}}. The backup's rules (tools/backup) judge path and content of every file."""
        names, files, left, notes = scrub.names(), {}, {}, []
        if not names: raise Failed(f"{self.name}: the private names list is empty, so nothing is copied")
        tracked = {k: (self.runs if k.startswith("runs/") else p, p) for k, p in self._tracked().items()}
        for key, (top, p) in {**tracked, **self._private()}.items():
            got = self._fetch(p)
            if got is None: continue      # nothing to copy
            at, data = got
            if key in LEDGER: data = self._blanked(key, data, notes)
            why = backup.by_path(p.resolve(), top.resolve()) or backup.by_rules(data, b"", names, key in NAME_OK)
            if not why and backup.SECRET.search(backup.decode(data)): why = "looks like a secret"
            if why: left[key] = why
            else: files[key] = [base64.b64encode(data).decode(), at]
        return {"files": files, "left": left, "notes": self._own_settings() + notes}

    def _blanked(self, key, data, notes):
        """#5661: the ledger's bytes for the copy, without secret tokens; the note names the items (ids only), never a word of them."""
        try: ledger = json.loads(data.decode("utf-8-sig")); items = [i for i in ledger["items"]]
        except (ValueError, KeyError, TypeError): return data      # not the ledger's shape: the normal check judges it
        ids = []
        for i in items:
            if backup.blank_secrets(json.dumps(i, ensure_ascii=False))[1]: ids.append(str(i.get("id", "?")))
        text, n = backup.blank_secrets(data.decode("utf-8-sig"))
        if not n: return data
        notes.append(f"{key}: {n} secret-shaped word(s) replaced in the copy (items {', '.join(ids) or '?'}); {self.name}'s own file is unchanged")
        return text.encode("utf-8")

    def _own_settings(self):
        """#5755: the provider routing of this machine's own config.local.toml stays here, so say it: else the workers change provider unnoticed."""
        import tomllib
        conf = getattr(self.io, "conf_dir", None)
        try: table = tomllib.loads((Path(conf) / localcfg.LOCAL).read_text(encoding="utf-8")).get("role_routing") if conf else None
        except (OSError, ValueError): return []
        if not isinstance(table, dict) or not table: return []
        return [f"does not move: [role_routing] of {self.name}'s own {localcfg.LOCAL} (" + ", ".join(f'{k}="{v}"' for k, v in sorted(table.items())) + "); set it on the other machine too if wanted"]

    def op_write(self, files, frm, left=()):
        """The other side's state replaces ours: a file that ended there must not live on here. A file that we leave out of
        a copy stays: the other side never had it, so its absence there says nothing. So does our copy of a file that the other side has but left out
        (`left`, its keys, #5260). What was here is kept once, in .runs/before_move.
        A private file (#5489) is never deleted, and replaces only an older one; the owner's word (OWNER_WORD) is as the state, but `left` does not keep it."""
        private = {k: self._private_path(k) for k in files if k.split("/")[0] in ("home", "reports", "work", "memory")}
        bad = [k for k in files if not (private[k] if k in private else allowed(k, self.allow)) or (k in FILES and k not in self.io.files)]
        if bad or not files: raise Failed(f"{self.name}: refused the copy: " + (f"not on the allow list: {bad[0]}" if bad else "it is empty"))
        for key, (top, p) in private.items():      # those two places come from the settings: a wrong one must not fill a checkout
            if key.split("/")[0] in ("reports", "work") and any((d / ".git").exists() for d in p.parents if d == top or top in d.parents):
                raise Failed(f"{self.name}: refused the copy: {top} is a git checkout")
        stay = self.op_read()["left"]
        F.set_moved(self.runs, frm)
        keep = self.runs / "before_move"; shutil.rmtree(keep, ignore_errors=True)
        for key, p in self._tracked().items():
            (keep / key).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, keep / key)
            if key not in files and key not in stay and key not in left: p.unlink()
        for key in (f"home/{rel}" for rel in OWNER_WORD):
            at = self._private_path(key)
            if at and key not in files and key not in stay and at[1].is_file():
                (keep / key).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(at[1], keep / key); at[1].unlink()
        for key, (text, at) in files.items():
            if key in private:
                p = private[key][1]
                if p.is_file():
                    if p.stat().st_mtime >= at and key.removeprefix("home/") not in OWNER_WORD: continue
                    (keep / key).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, keep / key)
            else: p = self.io.files[key] if key in FILES else self.runs / key.removeprefix("runs/")
            tmp = backup.atomic_io.tmp_name(p); p.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(base64.b64decode(text)); os.utime(tmp, (at, at)); backup.atomic_io.replace(tmp, p)
        return len(files)

    def op_start(self):
        (self.runs / "watchdog.beat").unlink(missing_ok=True); F.unfreeze(self.runs); F.clear_moved(self.runs)
        return self.io.recover()

    def op_up(self):
        """The watchdog loop runs (a beat since the start) and every role session lives (#6835: but one that is off on purpose)."""
        import inspector_off
        return (self.runs / "watchdog.beat").exists() and "watchdog" in self._locks() and recover.live_roles(self._live()) >= set(recover.CONTROL) - set(inspector_off.away())


    def op_view(self):
        """#5327, read only: what the board and the oren-lanes pane of the PC show while the factory is here. -> {board: text|None, files: {name: text}, missing: [name]}
        `missing` (#5749): files whose side command was slow or failed; the caller keeps its last copy of them."""
        files, missing = {}, []
        def side(name, read):
            try: got = read()
            except (Failed, subprocess.TimeoutExpired) as e: got = None; print(f"view: {name}: {e}", file=sys.stderr)
            if got is None: missing.append(name)
            return got
        def text(p):
            try: return p.read_text(encoding="utf-8", errors="replace")
            except OSError: return None
        for name in ("gh_cache.json", "governor.json", "desks.json", "progress_alarm.json", "canary.json", "control_health.json", "pc.json", "remote_refused.json", "queue.json"):
            files[name] = text(self.runs / name)
        files.update({p.relative_to(self.runs).as_posix(): text(p) for p in self.runs.glob("[0-9]*/where")})
        stats = text(self.runs / "stats.jsonl")
        if stats is not None: files["stats.jsonl"] = "".join(stats.splitlines(keepends=True)[-VIEW_TAIL:])
        try: files["owner_q.json"] = json.dumps({"issue": json.loads(text(self.runs / "owner_q.json") or "")["issue"]})      # the number only, not the questions
        except (ValueError, KeyError, TypeError): pass
        try:      # the lane numbers only: the rest of the settings stays on its machine
            cfg = localcfg.load(self.io.conf_dir)
            files["lanes.toml"] = "".join(f"{k} = {cfg[k]}\n" for k in ("local_lanes", "remote_lanes", "express_lanes", "max_core", "governor_target") if k in cfg)
            files["show_sessions.json"] = json.dumps(cfg.get("show_sessions", ["inspector"]))      # #5303: which sessions sound on the PC
        except (OSError, ValueError): pass
        files["cloud.json"] = side("cloud.json", lambda: self.io.cli("remote.py", "cloud"))
        asked = side("questions.json", lambda: self.io.cli("owner_q.py", "open"))
        if asked is not None: files["questions.json"] = str(len(re.findall(r"(?m)^[0-9a-f]{12}\s", asked)))
        terms = side("windows.json", self.io.terminals)
        if terms is not None: files["windows.json"] = json.dumps({"terminals": terms})
        return {"board": text(self.runs / "board.json"), "files": {k: v for k, v in files.items() if v is not None}, "missing": missing}


# ---------- the other side ----------
def serve(request, cfg, side):
    """The called machine: one op for a machine of the same list. side = a function that gives this machine's Side."""
    me, all_ = link.machines(cfg); r = request if isinstance(request, dict) else {}
    if not me or r.get("to") != me or r.get("from") not in all_ or r["from"] == me:
        return {"failed": f"this is machine {cfg.get('this_machine')}; check this_machine and [machines] on both sides"}
    if r.get("op") not in Side.OPS: return {"failed": f"unknown step {r.get('op')!r}"}
    try: return {"ok": side(me).do(r["op"], **(r.get("args") or {}))}
    except Failed as e: return {"failed": str(e)}
    except Exception as e: return {"failed": f"{me}: {r['op']}: {e!r}"[:300]}

def _call(argv, request, timeout=CALL_S):
    """Run the settings' command with the request on its stdin -> its answer, or None (stderr then says why, #5749)."""
    import term_adapter, testguard, utf8run
    testguard.run("switch " + str(argv[0]))
    def none(why): print(f"switch: {request.get('op')}: {why}", file=sys.stderr, flush=True)
    try: p = utf8run.run(list(map(str, argv)), input=json.dumps(request), capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired: return none(f"no answer in {timeout} s")
    except OSError as e: return none(f"cannot start: {e}")
    for l in (p.stderr or "").splitlines():
        if l.startswith(f"{request.get('op')}: "): print(l[:300], file=sys.stderr, flush=True)      # #5260: what the step there says of itself, also when it worked
    if p.returncode: return none(f"exit {p.returncode}: {((p.stderr or '').strip().splitlines() or [''])[-1][:200]}")
    answer = term_adapter.parse_json(p.stdout)
    if not isinstance(answer, dict) or not {"ok", "failed"} & set(answer): return none("the answer is not readable")
    return answer

class Remote:
    def __init__(self, name, me, argv, call=_call): self.name, self.me, self.argv, self.call = name, me, argv, call
    def do(self, op, **args):
        a = self.call(self.argv, {"from": self.me, "to": self.name, "op": op, "args": args})
        if not isinstance(a, dict) or not {"ok", "failed"} & set(a): raise Unreachable(f"{self.name} does not answer")
        if "failed" in a: raise Failed(str(a["failed"]))
        return a["ok"]


# ---------- the move ----------
def _until(done, limit, clock, sleep):
    end = clock() + limit
    while not done():
        if clock() >= end: return False
        sleep(POLL_S)
    return True

def _is_up(side):
    try: return side.do("up")
    except Failed: return False      # still starting, or one lost call

FROZEN = "{} was frozen before the move: the move lifts that freeze, also when it fails; freeze again after it if wanted"      # #5260

def move(src, dst, say, clock, sleep, wait_s, stopped=False):
    """Steps 2-6 (STEPS). stopped = src was stopped for this move before (a `back` that ended half way).
    Raises Failed after it put things back. dst is started only after src confirmed its stop; src again only after dst did, or was never asked to start."""
    step = lambda n: say(f"{n}. " + STEPS[n - 1].format(src=src.name, dst=dst.name))
    asked = False
    try:
        if not stopped:
            step(2); work = []
            if src.do("freeze"): say(f"   {FROZEN.format(src.name)}")
            def ended(): work[:] = src.do("running"); return not work
            if not _until(ended, wait_s, clock, sleep): raise Failed(f"still running on {src.name} after {wait_s // 60} min: {', '.join(work)}")
            step(3); before = src.do("ask"); late = {}
            def saved(): late.clear(); late.update(src.do("unsaved", before=before)); return not late
            _until(saved, HANDOFF_S, clock, sleep)
            if "none" in late.values(): raise Failed("no handoff at all from: " + ", ".join(r for r, w in late.items() if w == "none"))
            for r in late: say(f"   {r} wrote no new handoff: its last one goes along")
            step(4); stopped = True; src.do("stop", to=dst.name, phase="leaving")
        step(5); got = src.do("read")
        for k, why in got["left"].items(): say(f"   left out, {why}: {backup.shown(k, scrub.names())}")
        for n in got.get("notes", []): say(f"   {n}")      # an older checkout on the other side sends none
        say(f"   {dst.do('write', files=got['files'], frm=src.name, left=list(got['left']))} files copied")
        step(6); src.do("leave"); asked = True; note = dst.do("start")
        if note: say(f"   {dst.name}: {note}")
        if not _until(lambda: _is_up(dst), START_S, clock, sleep): raise Failed(f"{dst.name} did not come up in {START_S // 60} min")
    except (Exception, KeyboardInterrupt) as e:
        why = str(e) if isinstance(e, Failed) else repr(e)
        say(f"FAILED: {why}"); raise Failed(_put_back(src, dst, stopped, asked, clock, sleep)) from e

def _put_back(src, dst, stopped, asked, clock, sleep):
    """-> the line that says where things stand now."""
    if asked:
        try: dst.do("stop", to=src.name)
        except Exception as e:
            return (f"{dst.name} did not confirm that it stopped ({e}), so {src.name} was NOT started: two factories must never run. "
                    f"Look at {dst.name}, then run `switch.py back` on the machine the move started from")
    try:
        if not stopped: src.do("unfreeze"); return f"nothing was moved: the factory runs on {src.name}"
        src.do("start")
        if _until(lambda: _is_up(src), START_S, clock, sleep): return f"nothing was moved: the factory runs on {src.name} again, {dst.name} is off"
    except Exception as e: return f"{dst.name} is off, but {src.name} could not be put back ({e}): run there `python3 tools/runner/runner.py --unfreeze` and recover, or this command again"
    return f"{dst.name} is off and {src.name} was started, but it is not fully up after {START_S // 60} min: look at its watchdog and roles"


# ---------- the commands ----------
SPLIT = "the settings give role groups to machines ([groups], #5323): the whole move is for a factory that is not split. Go back to not split first (docs/setup.md, the factory over machines)"

def problems(here, target, cfg, remote, say=print):
    """Why the factory cannot move to `target` now. Reads only. say: gets what is only a note."""
    me, all_ = link.machines(cfg)
    if not me: return ["the settings name no second machine, or this_machine is not in [machines] (tools/runner/config.local.toml)"]
    if target == me or target not in all_: return [f"{target!r} is not another machine of the settings; there are: " + ", ".join(n for n in all_ if n != me)]
    if placement.split(cfg): return [SPLIT]      # the target would start nothing: the record names the holder
    if why := placement.left_over(cfg): return [f"{why}: {target} would start nothing (docs/setup.md, the factory over machines)"]
    if F.moved(here.runs): return [f"the factory is on {F.moved(here.runs)}, not here: run `back` first"]
    bad = []
    try: here.do("state")
    except Failed as e: bad.append(f"{me}: {e}")
    if not scrub.names(): bad.append(f"{me}: the private names list is empty")
    if not all_[target].get("switch"): return bad + [f"no `switch` command under [machines.{target}] (see the top of tools/move/switch.py)"]
    bad += window.missing(cfg, target)
    try:
        there = remote(target)
        if there.do("state")["active"]: bad.append(f"{target}: a factory runs there already")      # its mark may name a machine the factory left since: it only says `off`
        got = there.do("check"); bad += [f"{target}: {m}" for m in got["missing"]]
        for m in got.get("optional", []): say(f"NOTE {target}: {m}")
    except Failed as e: bad.append(str(e))
    return bad

def _steps(src, dst, say, first=1):
    for n, s in enumerate(STEPS[first - 1:], first): say(f"{n}. " + s.format(src=src, dst=dst))

def to(here, target, cfg, remote, check=False, say=print, clock=time.time, sleep=time.sleep, wait_min=WAIT_MIN):
    bad = problems(here, target, cfg, remote, say)
    if check:
        _steps(here.name, target, say)
        try:
            say("running here now: " + (", ".join(here.do("running")) or "nothing")); got = here.do("read")
            if here.do("state")["frozen"]: say(FROZEN.format(here.name))
            say(f"to copy: {len(got['files'])} files, {sum(len(t) for t, _ in got['files'].values()) * 3 / 4e6:.1f} MB")
            for k, why in got["left"].items(): say(f"left out, {why}: {backup.shown(k, scrub.names())}")
            for n in got.get("notes", []): say(n)
        except Failed as e: say(str(e))
        failed, will = window.register(cfg, here.io.hc, say, check=True, only=target); bad += failed      # #5604: a list that fails is not `ready`
        for todo in will: say(f"the move will do it: {todo}")
    if not bad and not check: bad = window.register(cfg, here.io.hc, say, only=target)[0]      # #5510: before the move: never a factory the owner cannot drive
    for b in bad: say(f"MISSING: {b}")
    if bad: say("not ready; nothing was changed"); return 1
    if check: say("ready; nothing was changed"); return 0
    say("1. " + STEPS[0].format(src=here.name, dst=target) + ": ok")
    try: move(here, remote(target), say, clock, sleep, wait_min * 60)
    except Failed as e: say(str(e)); return 1
    try: here.io.mirror()
    except Exception as e: say(f"the board here does not show {target} yet ({e}); the heartbeat check tries again")
    say(f"DONE: the factory runs on {target}; {here.name} is off until `python3 tools/move/switch.py back`"); return 0

def update_first(here, target_is_off, restart, say=print):
    """#5516: the checkout here was not updated while the factory was away, so its copy list may be older than the other side's: update it, then run
    `back` again with the new code. -> the exit code of that second run, or None: go on with this code."""
    if not F.moved(here.runs): return None
    try: got = here.io.update()
    except Failed as e:
        if target_is_off: say(f"this checkout could not be updated ({e}); the other side is off, so nothing is copied and `back` goes on"); return None
        say(f"this checkout could not be updated ({e}). Nothing was changed: put the checkout right (git status), then run `back` again"); return 1
    if got != "new": return None
    say("this checkout was updated; `back` starts again with the new code")
    return restart()

def back(here, cfg, remote, check=False, target_is_off=False, say=print, clock=time.time, sleep=time.sleep, wait_min=WAIT_MIN):
    mark = F.moved_mark(here.runs); away = mark.get("to")
    if not away: say("nothing to do: the factory is not away"); return 0
    if placement.split(cfg): say(f"{SPLIT}. Nothing was changed"); return 1
    if why := placement.left_over(cfg): say(f"{why}: {here.name} would start nothing (docs/setup.md, the factory over machines). Nothing was changed"); return 1
    all_ = link.machines(cfg)[1]; there, st, why, answered = None, {}, f"{away} has no `switch` command in the settings", False
    if mark["phase"] == "leaving": why = ""      # the other side was never asked to start
    elif all_.get(away, {}).get("switch"):
        there = remote(away)
        try: st, why = there.do("state"), ""
        except Failed as e: why, answered = str(e), not isinstance(e, Unreachable)
    if st.get("to") not in (None, here.name): say(f"the factory went on from {away} to {st['to']}: run `back` on {away} first"); return 1
    if check:
        if there and not why:
            _steps(away, here.name, say, 2)
            if st.get("frozen") and not st.get("to"): say(FROZEN.format(away))
        elif not why: say(f"start {here.name}: the move to {away} ended before {away} was started")
        else: say(f"MISSING: {why}. Only if you know that {away} is off: `back --target-is-off` starts {here.name} with its state from before the move")
        say("nothing was changed"); return 1 if why else 0
    if why and (answered or not target_is_off):      # a machine that answers is not off, whatever the flag says
        say(f"{why}. Nothing was changed: it may still run the factory. Switch {away} off and look that it is off, then run `back --target-is-off`; "
            f"{here.name} then goes on with its state from before the move"); return 1
    try:
        if there and not why: move(there, here, say, clock, sleep, wait_min * 60, stopped=bool(st.get("to")))
        else:
            note = here.do("start")
            if note: say(note)
            if not _until(lambda: _is_up(here), START_S, clock, sleep): raise Failed(f"{here.name} was started, but it is not fully up after {START_S // 60} min: look at its watchdog and roles")
            if why: say(f"KEEP {away} OFF: when it is switched on again, its factory starts by itself")
    except Failed as e: say(str(e)); return 1
    say(f"DONE: the factory runs on {here.name}"); return 0

def main(argv):
    ap = argparse.ArgumentParser(prog="switch.py", description=__doc__.splitlines()[0], allow_abbrev=False); sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("to", "back"):
        p = sub.add_parser(name, allow_abbrev=False); p.add_argument("--check", action="store_true"); p.add_argument("--wait-min", type=int, default=WAIT_MIN)
        if name == "to": p.add_argument("machine")
        else: p.add_argument("--target-is-off", action="store_true")
    sub.add_parser("serve"); a = ap.parse_args(argv); cfg = link.load_cfg()
    side = lambda name: Side(name, Machine())
    if a.cmd == "serve":
        try: request = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        except ValueError: request = None
        out, sys.stdout = sys.stdout, sys.stderr      # stdout holds the answer and nothing else
        print(json.dumps(serve(request, cfg, side)), file=out); return 0
    if not a.check and os.environ.get("OREN_ROLE"): print(f"run this from a plain terminal: it would stop its own session ({os.environ['OREN_ROLE']})"); return 1
    here = side(cfg.get("this_machine") or "this machine"); remote = lambda n: Remote(n, here.name, cfg["machines"][n]["switch"])
    kw = dict(check=a.check, wait_min=a.wait_min)
    if a.cmd == "back" and not a.check and not os.environ.get(UPDATED):      # before the lock: the second run takes it
        again = lambda: subprocess.call([sys.executable, str(Path(__file__).resolve()), *argv], env={**os.environ, UPDATED: "1"},
                                        stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        rc = update_first(here, a.target_is_off, again)
        if rc is not None: return rc
    run = lambda: to(here, a.machine, cfg, remote, **kw) if a.cmd == "to" else back(here, cfg, remote, target_is_off=a.target_is_off, **kw)
    if a.check: return run()
    try:
        with here.io.R.FileLock("move"): return run()
    except here.io.R.Blocked: print("another move is running"); return 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
