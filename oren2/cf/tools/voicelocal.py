#!/usr/bin/env python3
"""#5761 the two local tools of the pronunciation checker (started by voicelocal.js), one JSON line in, one out:
  {"target": [nikud, ...]} -> {"out": [IPA, ...]}   phonikud (open, rules only, no model)
  {"hear": <clip, base64>} -> {"out": IPA}          faster-whisper with an open Hebrew speech-to-IPA model (VOICE_EAR = another one, or a folder)
The model files are downloaded once; after that nothing is fetched.
Needs: python 3.12 (phonikud), pip install phonikud==0.4.1 faster-whisper==1.2.1
Nothing leaves this machine. An error answers {"err": <its type>}, never a text."""
import base64
import io
import json
import os
import sys

EAR = os.environ.get("VOICE_EAR") or "thewh1teagle/whisper-heb-ipa-large-v3-turbo-ct2"
_ear = None


def target(words):
    from phonikud import phonemize
    return [phonemize(w, use_expander=False) for w in words]


def load():
    global _ear
    if _ear is None:
        from faster_whisper import WhisperModel
        _ear = WhisperModel(EAR, device="cpu", compute_type="int8")
    return _ear


def hear(clip):
    parts, _ = load().transcribe(io.BytesIO(clip), language="he", beam_size=5, temperature=0.0, condition_on_previous_text=False)
    return " ".join(p.text.strip() for p in parts)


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
