"""#971 telegram.edit(message_id, text): the question message is EDITED in place (editMessageText), never a second message.
Run: python3 tools/runner/test_telegram.py"""
import os, tempfile; os.environ["OREN_TEST"] = "1"
T = tempfile.mkdtemp(prefix="tg-test-")
os.environ["OREN_TELEGRAM_ENV"] = os.path.join(T, "no-telegram.env")
import http.server, json, sys, threading
from pathlib import Path
import telegram as TG

class Fake(http.server.BaseHTTPRequestHandler):
    calls, down = [], [False]
    def log_message(self, *a): pass
    def do_POST(self):
        tok, method = self.path.split("/")[1], self.path.split("/")[2]
        p = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
        Fake.calls.append((tok, method, p))
        if Fake.down[0]: self.send_response(502); self.end_headers(); return
        b = json.dumps({"ok": True, "result": {"message_id": p.get("message_id", 1), "text": p.get("text", "")}}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(b)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
TG.API = f"http://127.0.0.1:{srv.server_port}"

# not set up (no env file): nothing is called, False
assert TG.edit(5, "x") is False and not Fake.calls, Fake.calls

TG.ENV = Path(T) / "telegram.env"; TG.ENV.write_text('TELEGRAM_BOT_TOKEN=SECRET123:abc\nTELEGRAM_CHAT_ID="777"\n', encoding="utf-8")
# an edit: editMessageText with the chat, the message and the new text; True
assert TG.edit(42, "✓ נענה בצ'אט: כן") is True
tok, method, p = Fake.calls[-1]
assert tok == "botSECRET123:abc" and method == "editMessageText" and p == {"chat_id": "777", "message_id": 42, "text": "✓ נענה בצ'אט: כן"}, Fake.calls
assert not [c for c in Fake.calls if c[1] == "sendMessage"], "an edit never sends a new message"
# no message id (the question never reached Telegram): nothing is called, False
n = len(Fake.calls); assert TG.edit(0, "x") is False and TG.edit(None, "x") is False and len(Fake.calls) == n
# Telegram failing: False, never raises
Fake.down[0] = True; assert TG.edit(42, "y") is False; Fake.down[0] = False
srv.shutdown()
print("ok telegram edit")
