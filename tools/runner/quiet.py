# Run a command with no console window: python(w) quiet.py <argv...>. Used by the herdr panel mod (pythonw has no console).
import os, subprocess, sys

def _write(fd, stream, data):
    if not data: return
    if stream is not None and hasattr(stream, "buffer"):
        stream.buffer.write(data); stream.buffer.flush()
    else:
        try: os.write(fd, data)
        except OSError: pass

def has_desktop(env=None, os_name=None, platform=None):
    """#5318: is there a screen to show a window or play a sound on: always on Windows and a Mac, on Linux only with a display."""
    env = os.environ if env is None else env
    return (os_name or os.name) == "nt" or (platform or sys.platform) == "darwin" or bool(env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"))

_said = set()
def no_desktop(what, log):
    """True = no desktop here: the caller does nothing. The log gets ONE line per kind of thing left out."""
    if has_desktop(): return False
    if what not in _said: _said.add(what); log(f"{what}: this machine has no desktop, nothing is shown or played (#5318)")
    return True

def main(argv):
    if not argv: return 2
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        p = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL, creationflags=flags)
    except OSError as e:
        _write(2, sys.stderr, f"quiet.py: {e}\n".encode()); return 127
    _write(1, sys.stdout, p.stdout); _write(2, sys.stderr, p.stderr)
    return p.returncode

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
