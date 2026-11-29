"""#791 The kid's name never lives in the game source: the source holds tokens, the build fills them.
Tokens (the ONE table: kidname.json): {{KID_NAME}} Hebrew, {{KID_NAME_NIKUD}} Hebrew with nikud, {{KID_NAME_EN}} Latin;
a Hebrew prefix goes inside the token, from the token's own list: {{KID_NAME|ל}}, {{KID_NAME_NIKUD|לְ}} = prefix + the form.
Real forms: env KID_NAME (the GitHub Actions secret), JSON {"he": .., "he_nikud": .., "en": ..}, byte-exact.
KID_NAME unset = the dummy (one fixed neutral name): tests, PR previews, local builds; never an error.
KID_NAME_REQUIRED=1 (the production deploy and pregen jobs): unset or broken -> RuntimeError, so nothing is uploaded.
Nothing here prints a form."""
import json, os, pathlib, re

TABLE = json.loads((pathlib.Path(__file__).resolve().parent / "kidname.json").read_text(encoding="utf-8"))["tokens"]
TOKEN = re.compile(r"\{\{(KID_NAME(?:_[A-Z]+)?)(?:\|([^{}|]*))?\}\}")
MISSING = "KID_NAME secret is not set: production never builds with the dummy name (#791)"

def dummy():
    return {t["key"]: t["dummy"] for t in TABLE.values()}

def forms(env=None):
    """-> (forms {key: text}, 'real'|'dummy'). Raises RuntimeError only when KID_NAME_REQUIRED is set and the secret is missing/broken."""
    env = os.environ if env is None else env
    raw, need = (env.get("KID_NAME") or "").strip(), env.get("KID_NAME_REQUIRED") == "1"
    if not raw:
        if need: raise RuntimeError(MISSING)
        return dummy(), "dummy"
    try: got = json.loads(raw)
    except ValueError: got = None
    keys = [t["key"] for t in TABLE.values()]
    if not isinstance(got, dict) or any(not isinstance(got.get(k), str) or not got[k].strip() for k in keys):
        raise RuntimeError("KID_NAME secret is not JSON with the keys " + ", ".join(keys) + " (#791; tools/kid_name_secret.py sets it)")
    return {k: got[k] for k in keys}, "real"

def fill(text, fs):
    """Every token -> prefix + form. An unknown token or prefix raises ValueError (never shipped half-filled)."""
    def one(m):
        name, pre = m.group(1), m.group(2) or ""
        t = TABLE.get(name)
        if t is None: raise ValueError("unknown kid-name token {{%s}} (#791, kidname.json)" % name)
        if pre and pre not in t["prefixes"]: raise ValueError("prefix not in the kidname.json list of {{%s}} (#791)" % name)
        return pre + fs[t["key"]]
    out = TOKEN.sub(one, text)
    if "{{KID_NAME" in out: raise ValueError("a malformed kid-name token is left (#791)")
    return out
