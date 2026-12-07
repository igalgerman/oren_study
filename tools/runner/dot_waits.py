#!/usr/bin/env python3
"""#2032 The dot may be a chat-app persona that answers only while its chat is open: minutes to hours of delay are normal. So every dot/Slack wait is ONE config value
with a tolerant default ([dot_waits] in config.toml; config.local.toml wins). The bridge's own health (process down, no heartbeat) is NOT here: that stays a short alarm.
ACK wait 15 min, quiet reposts after 15 min / 1 h / 4 h (at most 3), sync stale 2 h, request no-answer 4 h."""
from pathlib import Path
import localcfg   # #1837

HERE = Path(__file__).resolve().parent
def load(conf=None):
    """-> {ack_s, backoff_s, max_reposts, sync_stale_s, no_answer_s, alarm_gap_s}. conf = parsed toml (tests); else localcfg.load (config.toml + config.local.toml)."""
    if conf is None:
        try: conf = localcfg.load(HERE)
        except (OSError, ValueError): conf = {}
    c = conf.get("dot_waits", {})
    def num(k, d):
        try: v = float(c.get(k, d)); return v if v > 0 else d
        except (TypeError, ValueError): return d
    back = c.get("backoff_min", [15, 60, 240])
    try: back = tuple(int(float(x) * 60) for x in back) if back and all(float(x) > 0 for x in back) else (900, 3600, 14400)
    except (TypeError, ValueError): back = (900, 3600, 14400)
    return {"ack_s": int(num("ack_wait_min", 15) * 60), "backoff_s": back, "max_reposts": len(back),
            "sync_stale_s": int(num("sync_stale_min", 120) * 60), "no_answer_s": int(num("no_answer_min", 240) * 60), "alarm_gap_s": int(num("alarm_gap_min", 60) * 60), "substantive_s": int(num("substantive_min", 30) * 60)}
_C = load()
ACK_S, BACKOFF_S, MAX_REPOSTS = _C["ack_s"], _C["backoff_s"], _C["max_reposts"]
SYNC_STALE_S, NO_ANSWER_S, ALARM_GAP_S = _C["sync_stale_s"], _C["no_answer_s"], _C["alarm_gap_s"]
SUBSTANTIVE_S = _C["substantive_s"]      # #2739 a request with no substantive answer (not a receipt/ETA) by this: one alarm naming the holder
