"""#5832: a fixed project registry for tool tests: import it before any runner module. It sets PROJECTS_TOML to a copy of the registry
without the added projects (tools/add_project.py), so registering a real project does not change what these tests see."""
import os, re, sys, tempfile, tomllib
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parents[1]))
import projects as P

src = Path(os.environ.get("PROJECTS_TOML") or P.ROOT / "projects.toml").read_text(encoding="utf-8")
added = tuple(f"[project.{n}]" for n in P.added(tomllib.loads(src)))
REG = Path(tempfile.mkdtemp(prefix="testreg-")) / "projects.toml"
REG.write_text("".join(s for s in re.split(r"(?m)^(?=\[)", src) if not s.startswith(added)), encoding="utf-8")
os.environ["PROJECTS_TOML"] = str(REG)
os.environ.pop("PROJECTS_LOCAL_TOML", None)
