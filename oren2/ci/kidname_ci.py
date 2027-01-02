"""#5710 The kid's name in GitHub Actions jobs that get the KID_NAME secret. Stdlib only; prints no form except inside add-mask.
  python3 oren2/ci/kidname_ci.py mask          first step of the job: the log masks each form (GitHub masks only the whole secret)
  python3 oren2/ci/kidname_ci.py hide DIR...   before a cache save: every real form in the folder's files -> a placeholder
  python3 oren2/ci/kidname_ci.py show DIR...   after a cache restore: the placeholders -> the real forms
hide / show without a usable secret exit 1 (then the state is not saved)."""
import os, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import kidname

def forms(env=None):
    """-> {key: real form}; {} when the secret is unset or broken."""
    try: got, kind = kidname.forms(env)
    except RuntimeError: return {}
    return got if kind == "real" else {}

def pairs(fs):
    return {v.encode("utf-8"): b"__KIDNAME_%s__" % k.upper().encode() for k, v in fs.items()}

def swap(folder, table):
    """One pass per file (a placeholder is never matched again); the file keeps its time (voicemissing reports the list's age)."""
    rx = re.compile(b"|".join(re.escape(k) for k in sorted(table, key=len, reverse=True)))
    for f in pathlib.Path(folder).expanduser().rglob("*"):
        if f.is_symlink() or not f.is_file(): continue
        old = f.read_bytes(); new = rx.sub(lambda m: table[m.group(0)], old)
        if new == old: continue
        st = f.stat(); f.write_bytes(new); os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))

def main(argv, env=None):
    cmd, dirs = (argv or [""])[0], argv[1:]
    if cmd == "mask" and not dirs:
        for v in forms(env).values(): sys.stdout.buffer.write(b"::add-mask::" + v.encode("utf-8") + b"\n")
        return 0
    if cmd not in ("hide", "show") or not dirs: print(__doc__); return 2
    fs = forms(env)
    if not fs: print("kid name: no usable KID_NAME secret, nothing " + ("hidden" if cmd == "hide" else "shown")); return 1
    table = pairs(fs)
    if cmd == "show": table = {v: k for k, v in table.items()}
    for d in dirs: swap(d, table)
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
