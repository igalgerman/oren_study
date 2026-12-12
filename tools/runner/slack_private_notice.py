"""#2445 One message to the owner, once: 'make the 5 channels private now'. Posted only when the bridge can list private channels
(a live probe: the channel is in the list). #3767: sent the Dot route: `route_channel` below is the private DOT channel id (the owner is not on Slack, there is no private owner channel). A marker file makes it one time; a failed post alarms once. Neutral text only."""
import time
from pathlib import Path

CHANNELS = ("3repos", "slack-io", "game", "usage-governor", "infra")
RETRY_S = 600

_last = [0.0]

def _link(chans, name):
    for c in chans:
        if c.get("name") in (name, "factory-" + name): return f"<#{c['id']}>"
    return name

def run(api, post, route_channel, alarm, clock=time.time, marker=None):
    """-> 'done' (marker exists), 'no-channel', 'wait' (throttled / probe failed), 'posted', 'failed'."""
    marker = Path(marker)
    if marker.exists(): return "done"
    if not route_channel: return "no-channel"
    if clock() - _last[0] < RETRY_S and _last[0]: return "wait"
    _last[0] = clock()
    try: chans = api.list()      # no api (a fake): AttributeError = wait
    except Exception: return "wait"
    if not any(c.get("id") == route_channel for c in chans): return "wait"      # private channels are not listed yet: not live
    text = "Please make these channels private now: " + ", ".join(_link(chans, n) for n in CHANNELS)
    try: post(route_channel, text)
    except Exception as e:
        alarm(f"SLACK PRIVATE NOTICE FAILED (#2445): {type(e).__name__}"); return "failed"
    marker.parent.mkdir(parents=True, exist_ok=True); marker.write_text("1", encoding="utf-8"); return "posted"
