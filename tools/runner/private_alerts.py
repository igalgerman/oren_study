"""#3208 private alert delivery slice. Two distinct notices from the #3123 presence result + a telemetry flag:
  inactive  = two days without a real session while the daily probe (#3151) arrives (verdict no_play)
  telemetry = logging broken (no probe arriving) or the telemetry run reported incomplete
One notice per condition until it clears, then one 'recovered' notice. State: a small json (flags only) in the private folder.
`send(kind, text)` is injected: tests use an in-memory inbox. With send=None nothing is sent (no real recipient until the owner approves
target address and sender). Text is fixed and neutral: no name, no numbers, no play data. Changes no merge gate."""
import json
from pathlib import Path

TEXT = {
    "inactive": "Game health: no real play was logged for two days, while the daily check session arrives. Logging works; nobody played.",
    "inactive_recovered": "Game health: real play is logged again.",
    "telemetry": "Game health: telemetry is failing or incomplete. Play may be happening without being recorded.",
    "telemetry_recovered": "Game health: telemetry is complete again.",
}

def conditions(pres, telemetry_ok=True):
    red = (pres or {}).get("c") == "r"
    v = (pres or {}).get("verdict")
    return {"inactive": red and v == "no_play", "telemetry": (red and v == "logging_broken") or not telemetry_ok}

def run(pres, telemetry_ok, state_path, send):
    """-> list of kinds sent this call. A failed send is not recorded, so the next call retries it."""
    if send is None: return []
    p = Path(state_path)
    try: st = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    st = st if isinstance(st, dict) else {}
    sent = []
    for name, on in conditions(pres, telemetry_ok).items():
        active = bool(st.get(name))
        if on == active: continue
        if name == "inactive" and not on and (pres or {}).get("c") != "g": continue   # recovered only when real play is seen again
        kind = name if on else name + "_recovered"
        try: send(kind, TEXT[kind])
        except Exception: continue
        st[name] = on; sent.append(kind)
    if sent:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(st), encoding="utf-8", newline="\n")
    return sent
