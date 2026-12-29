"""Required pack inputs and replacement tokens must survive until the build."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

GAME = Path(__file__).resolve().parents[1]
ENV = {key: value for key, value in os.environ.items()
       if key not in {"KID_NAME", "KID_NAME_REQUIRED"}}
ENV["BUILD_ID"] = "1"

cases = [
    ("arcade", {"arcade.js", "arcade.css"}, None),
    ("trials.json", {"trials.json"}, None),
    *[(token, set(), (file, token)) for file, token in [
        ("health.js", "/*PA_LABELS*/{}"),
        ("health.js", "/*PA_PANEL*/{}"),
        ("talents.js", "/*PA_PANEL*/{}"),
        ("trials.js", "/*TRIALS*/[]"),
        ("core.html", "/*VOICE_SPELL*/{}"),
        ("core.html", "/*VOICE_CMD*/{}"),
        ("core.html", "/*NUMBERS*/"),
        ("core.html", "/*/GAPSMATH*/"),
        ("core.html", "<!--/TALENTS-->"),
        ("core.html", "@@BUILD@@"),
    ]],
]

root = tempfile.mkdtemp(prefix="build-inputs-")
for number, (missing, omitted, edit) in enumerate(cases):
    fixture = Path(root) / str(number)
    fixture.mkdir()
    for source in GAME.iterdir():
        if source.is_file() and source.suffix in {".js", ".css", ".py", ".json", ".html"}:
            if source.name not in omitted and source.name != "index.html":
                shutil.copyfile(source, fixture / source.name)
    if edit:
        name, token = edit
        path = fixture / name
        source = path.read_text(encoding="utf-8")
        assert token in source
        path.write_text(source.replace(token, ""), encoding="utf-8")
    result = subprocess.run([sys.executable, "-B", "build_talents.py", "--force"],
                            cwd=fixture, env=ENV, capture_output=True, text=True)
    assert result.returncode != 0 and missing in result.stderr, (missing, result)
    assert not (fixture / "index.html").exists(), missing

print("Required build inputs checked")
