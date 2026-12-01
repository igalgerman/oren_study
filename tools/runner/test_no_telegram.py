"""#896 Telegram is removed completely. Run: python3 tools/runner/test_no_telegram.py
Covers: no leftover answer path (grep), config has no telegram key, owner_push (console notice -> phone push, silent = dropped),
a reply to an old ping records nothing, the chat answer opens the gate without any Telegram step."""
import os, re, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-notg-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import tomllib

# 1) no leftover code: the module is gone and nothing in tools/ or the workflows talks to Telegram or reads a token file for it
assert not (HERE / "telegram.py").exists() and not (HERE / "test_telegram.py").exists()
try: import telegram; raise SystemExit("telegram module still importable")
except ImportError: pass
PAT = re.compile(r"import telegram|from telegram|__import__\(.telegram.\)|api\.telegram\.org|getUpdates|editMessageText|TELEGRAM_BOT_TOKEN|TELEGRAM_CHAT_ID|telegram\.env|TELEGRAM_API|OREN_TELEGRAM_ENV|\bTG\.|tg_poll|tg_send|tg_text|from_tg")
SELF = Path(__file__).resolve(); bad = []
for base in (ROOT / "tools", ROOT / ".github"):
    for p in base.rglob("*"):
        if not p.is_file() or p == SELF or {"__pycache__", "node_modules", ".runs"} & set(p.parts) or p.suffix in (".pyc", ".png", ".ico"): continue
        for i, l in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if PAT.search(l): bad.append(f"{p.relative_to(ROOT)}:{i}")
assert not bad, "leftover Telegram code: " + ", ".join(bad)

# 2) config: no telegram key, no telegram_mode (the owner said: no ping mode either)
cfg_text = (HERE / "config.toml").read_text(encoding="utf-8"); cfg = tomllib.loads(cfg_text)
assert not [k for k in cfg if "telegram" in k.lower()] and "telegram_mode" not in cfg_text, "a telegram config key is left"
assert "owner_push_mode" not in cfg and "ping" not in {str(v).lower() for v in cfg.values()}, "no ping mode"

# 3) owner_push: console notice first, else the phone push; a silent (info) line never reaches the phone
import owner_push as OP
calls = []
def con(ok): return lambda t: calls.append(("console", t)) or ok
def ph(ok): return lambda t: calls.append(("phone", t)) or ok
assert OP.send("a", console=con(True), phone=ph(True)) == 1 and calls == [("console", "a")], calls          # card took it: no phone
calls.clear(); assert OP.send("b", console=con(False), phone=ph(True)) == 1 and calls == [("console", "b"), ("phone", "b")], calls
calls.clear(); assert OP.send("c", silent=True, console=con(False), phone=ph(True)) == 0 and calls == [("console", "c")], calls   # silent: dropped
calls.clear(); assert OP.send("d", console=con(False), phone=ph(False)) == 0                                  # nothing took it
def boom(t): raise OSError("down")
assert OP.send("e", console=boom, phone=boom) == 0                                                             # never raises
assert OP.send("f", console=boom, phone=ph(True)) == 1

# 4) a reply to an old Telegram ping records nothing: qwin has no reader for it and no state key; the only writers of an answer record
#    are OQ.answer_body (page / console card / chat-answer), each tested in test_qwin.py. Here: the gate stays CLOSED without a record.
import owner_q as OQ, qwin as QW
for gone in ("TG", "tg_poll", "tg_send", "tg_text", "tg_answer", "TG_STATE"): assert not hasattr(QW, gone), gone
assert "from_tg" not in QW.answer.__code__.co_varnames and "tg" not in QW.answer.__code__.co_varnames
assert QW.main(["answer", "k", "yes"]) == 2                                                                    # the old `answer` CLI still refuses
comment = {"body": "OWNER ANSWER (question window, owner-q:abc): yes", "author": {"login": "igalgerman"}, "reactionGroups": []}
assert not OQ.gate(5, [comment], []), "a plain comment, whoever writes it, never opens a gate"
print("ok #896 no telegram")
