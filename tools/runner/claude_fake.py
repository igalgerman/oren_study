"""Tests only (#6180): what the real `claude -p --output-format json` prints (read from version 2.1.358), and a fake to put in claude_call.RUN."""
import json, subprocess

def out(text="ok", **over):
    return json.dumps({"type": "result", "subtype": "success", "is_error": False, "duration_ms": 900, "num_turns": 1, "result": text, "stop_reason": "end_turn", "terminal_reason": "completed",
                       "total_cost_usd": 0.01, "usage": {"input_tokens": 100, "output_tokens": 20}, **over}, ensure_ascii=False)

class Fake:
    """Stands in for subprocess.run: keeps each (command, keywords); answers with `text`, or prints `raw` as it is; exit code `rc`; timeout = never ends in time; gate = waits for it."""
    def __init__(self, text="ok", rc=0, raw=None, err="", timeout=False, gate=None, **over): self.raw, self.rc, self.err, self.timeout, self.gate, self.calls = out(text, **over) if raw is None else raw, rc, err, timeout, gate, []
    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if self.gate: self.gate.wait(5)
        if self.timeout: raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
        return subprocess.CompletedProcess(cmd, self.rc, self.raw, self.err)
