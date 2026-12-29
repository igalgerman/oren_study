"""#6511: the game checkout setup can be added as an owner settings to-do."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

state = tempfile.mkdtemp(prefix="game-checkout-todo-")
with patch.dict(os.environ, {"OREN_TEST": "1", "OREN_HOME": state, "RUNNER_RUNS": state}):
    import owner_todo

    cards = []

    def console_http(method, url, key, body=None):
        if method == "GET" and "/api/console/todos?" in url:
            return 200, {"todos": []}
        assert method == "POST" and url.endswith("/api/console/todo"), (method, url)
        cards.append(body)
        return 200, {"ok": True}

    script = Path(__file__).resolve().parents[1] / "owner_scripts" / "796_game_checkout.py"
    conf = {"url": "https://console.test", "push_key": "test", "read_key": "test"}
    with patch.object(owner_todo.CM, "http", console_http):
        rc = owner_todo.main([
            "add", "--project", "infra", "--repo", "o/r", "--issue", "6511",
            "--title", "הגדרת עותק של מאגר המשחק",
            "--script", str(script),
            "--steps", "python3 tools/owner_run.py --only 796b",
            "--no-check-why", "test the add path without a completion check",
        ], conf=conf)

    assert rc == 0 and len(cards) == 1, (rc, cards)
    assert cards[0]["why"]["keep"] == "settings", cards
    assert "[needs you:" in cards[0]["title_he"], cards
    import script_gate
    assert script_gate.registry_entry(script)["gate_reason"] == "never: a secret shown or sent"
