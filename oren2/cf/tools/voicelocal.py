#!/usr/bin/env python3
"""#5761 the two local tools of the pronunciation checker (started by voicelocal.js), one JSON line in, one out:
  {"target": [nikud, ...]} -> {"out": [IPA, ...]}   phonikud (open, rules only, no model)
  {"hear": <clip, base64>} -> {"out": IPA}          a local open speech model
Nothing leaves this machine. An error answers {"err": <its type>}, never a text."""
import base64
import json
import sys


def target(words):
    from phonikud import phonemize
    return [phonemize(w, use_expander=False) for w in words]


def main():
    for line in sys.stdin:
        try:
            q = json.loads(line)
            out = {"out": target(q["target"]) if "target" in q else hear(base64.b64decode(q["hear"]))}
        except Exception as e:  # noqa: BLE001  the type only: a message can hold the sentence
            out = {"err": type(e).__name__}
        sys.__stdout__.write(json.dumps(out) + "\n")
        sys.__stdout__.flush()


if __name__ == "__main__":
    sys.stdout = sys.stderr  # a library's prints never reach the answers
    sys.stdin.reconfigure(encoding="utf-8")
    main()
