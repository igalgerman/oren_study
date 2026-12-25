#!/usr/bin/env python3
"""#5761 the two local tools of the pronunciation checker (started by voicelocal.js), one JSON line in, one out:
  {"target": [nikud, ...]} -> {"out": [IPA, ...]}   phonikud (open, rules only, no model)
  {"hear": <clip, base64>, "again": true for the second listen} -> {"out": IPA}   faster-whisper with an open Hebrew speech-to-IPA model (Apache-2.0)
Nothing is fetched while it hears. Once before that: python3 voicelocal.py --get-model (download + make it small, ~1.6 GB)
Needs: python 3.12 (phonikud), pip install phonikud==0.4.1 faster-whisper==1.2.1 av==17.1.0; for --get-model also torch and transformers
Nothing leaves this machine. An error answers {"err": <its type and code line>}, never a text."""
import base64
import io
import json
import os
import sys
import traceback

MODEL, REVISION = "notmax123/whisper-heb-ipa", "6f7c493615d163a99ed6ea09b2cb7241760d868b"
EAR = os.environ.get("VOICE_EAR") or os.path.join(os.path.expanduser("~"), ".cache", "voice-ear")   # the folder of the ready model
# the model writes ASCII; this is its own table back to IPA (its model card and training code)
ASCII = [("dZ", "dʒ"), ("tS", "tʃ"), ("S", "ʃ"), ("Z", "ʒ"), ("q", "ʔ"), ("'", "ˈ"), ("r", "ʁ"), ("x", "χ"), ("g", "ɡ")]
_ear = None


def target(words):
    from phonikud import phonemize
    return [phonemize(w, use_expander=False) for w in words]


def get_model():
    from ctranslate2.converters import TransformersConverter
    from huggingface_hub import snapshot_download
    src = snapshot_download(MODEL, revision=REVISION, allow_patterns=["*.json", "model.safetensors"])
    TransformersConverter(src, copy_files=["tokenizer.json"]).convert(EAR, quantization="int8", force=True)
    with open(os.path.join(EAR, "preprocessor_config.json"), "w") as f:   # large-v3 models hear 128 bands; faster-whisper reads it here
        json.dump({"feature_size": 128}, f)


def load():
    global _ear
    if _ear is None:
        from faster_whisper import WhisperModel
        _ear = WhisperModel(EAR, device="cpu", compute_type="int8")
    return _ear


def slower(clip, speed=0.92):
    """The same clip a little slower: another view of it for the second listen."""
    import numpy as np
    from faster_whisper.audio import decode_audio
    a = decode_audio(io.BytesIO(clip))
    return np.interp(np.arange(0, len(a), speed), np.arange(len(a)), a).astype("float32")


def hear(clip, again=False):
    parts, _ = load().transcribe(slower(clip) if again else io.BytesIO(clip), language="he", beam_size=5, temperature=0.0, condition_on_previous_text=False)
    text = " ".join(p.text.strip() for p in parts)
    for a, b in ASCII:
        text = text.replace(a, b)
    return text


def main():
    for line in sys.stdin:
        try:
            q = json.loads(line)
            out = {"out": target(q["target"]) if "target" in q else hear(base64.b64decode(q["hear"]), q.get("again"))}
        except Exception as e:  # noqa: BLE001  the type only: a message can hold the sentence
            at = traceback.extract_tb(e.__traceback__)[-1]
            out = {"err": "%s %s:%d" % (type(e).__name__, os.path.basename(at.filename), at.lineno)}
        sys.__stdout__.write(json.dumps(out) + "\n")
        sys.__stdout__.flush()


if __name__ == "__main__" and "--get-model" in sys.argv:
    get_model()
elif __name__ == "__main__":
    sys.stdout = sys.stderr  # a library's prints never reach the answers
    sys.stdin.reconfigure(encoding="utf-8")
    main()
