#!/usr/bin/env bash
# Factory setup for a new Linux machine (#5320), the Linux twin of setup.ps1. Run from a checkout; safe to run again.
#   bash tools/setup/setup.sh [--install] [--check]
#   --install  also installs the missing programs that apt / npm can give (root, or sudo without a password)
#   --check    dry run: changes nothing
# Each step prints OK / FIXED / MISSING <what to do>; exit 1 when something is MISSING, 2 on an unknown flag.
# Never prints, copies or creates a secret or a login. Starts no factory process and switches on no service.
# Test: tools/test_setup_linux.py
set -u

CHECK=0; INSTALL=0
for a in "$@"; do
  case "$a" in
    --check) CHECK=1 ;;
    --install) INSTALL=1 ;;
    *) echo "unknown flag: $a (flags: --check --install)" >&2; exit 2 ;;
  esac
done

ROOT="$HOME/factory"            # the work folder
MAIN="$ROOT/a"                  # the checkout
CONF="$(dirname "${BASH_SOURCE[0]}")/../runner/config.toml"
LOCAL="$MAIN/tools/runner/config.local.toml"
PRIV=~/.oren/                  # the private folder (keys, names list)
conf_value() { sed -n "s/^$1[[:space:]]*=[[:space:]]*\"\([^\"]*\)\".*/\1/p" "$2" 2>/dev/null; }
REPO="$(conf_value repo "$CONF")"
EMAIL="$(conf_value git_email "$CONF")"

fixed=0; missing=0; OWNER=()
ok()      { echo "OK      $1"; }
done_()   { echo "FIXED   $1"; fixed=$((fixed + 1)); }
missing() { echo "MISSING $1"; missing=$((missing + 1)); }
have()    { command -v "$1" >/dev/null 2>&1; }
would()   { missing "$1 (rerun without --check)"; }

SUDO=""; [ "$(id -u)" = 0 ] || SUDO="sudo -n"
may_install() { [ "$INSTALL" = 1 ] && [ "$CHECK" = 0 ]; }
apt_install() { $SUDO apt-get install -y "$1" >/dev/null 2>&1; hash -r; }

# program <name> <probe command> <apt package or ""> <hint>
program() {
  local name=$1 probe=$2 pkg=$3 hint=$4
  if $probe; then ok "$name"; return; fi
  if may_install && [ -n "$pkg" ]; then
    apt_install "$pkg"
    if $probe; then done_ "$name (apt $pkg)"; return; fi
  fi
  missing "$name: $hint"
}
node_ok()   { local v; have node || return 1; v=$(node --version 2>/dev/null); v=${v#v}; v=${v%%.*}; [ "${v:-0}" -ge 22 ] 2>/dev/null; }
python_ok() { local v; have python3 || return 1; v=$(python3 --version 2>&1); v=${v#Python 3.}; v=${v%%.*}; [ "${v:-0}" -ge 12 ] 2>/dev/null; }
psutil_ok() { have python3 && python3 -B -c 'import psutil' >/dev/null 2>&1; }
hc_path()   { command -v hc 2>/dev/null || { local p; p=$(conf_value hc "$LOCAL"); [ -x "$p" ] && echo "$p"; }; }
hc_ok()     { [ -n "$(hc_path)" ]; }

# 1 programs
program git "have git" git "apt-get install git (or rerun with --install)"
program gh "have gh" gh "install the GitHub CLI: https://cli.github.com"
program "node >= 22" node_ok "" "install node 22 or newer: https://nodejs.org"
program "python >= 3.12" python_ok python3 "install python 3.12 or newer"
program "python psutil" psutil_ok python3-psutil "apt-get install python3-psutil (or rerun with --install)"
program openssl "have openssl" openssl "apt-get install openssl (or rerun with --install)"
if have claude; then ok claude
else
  if may_install && have npm; then $SUDO npm install -g @anthropic-ai/claude-code >/dev/null 2>&1; hash -r; fi
  if have claude; then done_ "claude (npm)"; else missing "claude: npm install -g @anthropic-ai/claude-code"; fi
fi
program "herdr core (hc)" hc_ok "" "install herdr core: https://herdr.dev"

# 2 folders
folder() {   # <path> [mode]
  if [ -d "$1" ]; then ok "folder $1"
  elif [ "$CHECK" = 1 ]; then would "folder $1"
  elif mkdir -p "$1" && { [ -z "${2:-}" ] || chmod "$2" "$1"; }; then done_ "folder $1"
  else missing "folder $1: cannot create it"
  fi
}
for d in "$ROOT" "$ROOT/bin" "$ROOT/shots" "$ROOT/reports"; do folder "$d"; done
folder "${PRIV%/}" 700

# 3 checkout (the current origin URL is never printed: it may hold a token)
if [ -z "$REPO" ]; then missing "repo name: run this script from a checkout (no $CONF)"
elif ! have git; then missing "clone $REPO: git is missing"
else
  url="https://github.com/$REPO.git"
  if [ -d "$MAIN/.git" ]; then ok "clone $MAIN"
  elif [ "$CHECK" = 1 ]; then would "clone $MAIN"
  elif GIT_TERMINAL_PROMPT=0 git clone "$url" "$MAIN" >/dev/null 2>&1; then done_ "clone $MAIN"
  else missing "clone $MAIN: git clone $url failed (gh auth login, then gh auth setup-git, then rerun)"
  fi
  if [ -d "$MAIN/.git" ]; then
    cur=$(git -C "$MAIN" remote get-url origin 2>/dev/null); tail=${cur%/}; tail=${tail%.git}
    case "$tail" in
      *github.com[:/]"$REPO") ok "origin" ;;
      *) if [ "$CHECK" = 1 ]; then would "origin"
         else
           verb=set-url; [ -n "$cur" ] || verb=add
           if git -C "$MAIN" remote $verb origin "$url"; then done_ "origin"; else missing "origin: set it to $url"; fi
         fi ;;
    esac
    if [ -n "$EMAIL" ]; then
      if [ "$(git -C "$MAIN" config --local user.email)" = "$EMAIL" ]; then ok "git email"
      elif [ "$CHECK" = 1 ]; then would "git email"
      elif git -C "$MAIN" config --local user.email "$EMAIL"; then done_ "git email"
      else missing "git email"
      fi
    fi
  fi
fi

# 4 settings file of this machine: every key of config.toml that holds a path. An existing file is the owner's: never overwritten.
HC="$(hc_path)"
template() {
  cat <<EOF
# This machine's own values over tools/runner/config.toml (written once by tools/setup/setup.sh, yours to edit; never committed)
worktree_prefix = "$ROOT/wt-"
bash = "$(command -v bash)"
extra_path = "$ROOT/bin"
owner_python = "$(command -v python3 || echo /usr/bin/python3)"
main_checkout = "$MAIN"
shots_dir = "$ROOT/shots"
reports_dir = "$ROOT/reports"
system_root = ""
hc = "${HC:-/usr/local/bin/hc}"
herdr_app = "/usr/local/bin/herdr-app"
executor_queue = "$ROOT/executor_queue.md"
inspector_handoff = "$ROOT/INSPECTOR_HANDOFF.md"
github_app_key = "${PRIV}app.pem"
EOF
}
if [ ! -d "$MAIN/.git" ]; then missing "settings file: there is no checkout yet"
elif [ -f "$LOCAL" ]; then
  lack=""
  for k in $(template | sed -n 's/^\([a-z_]*\) = .*/\1/p'); do grep -q "^[[:space:]]*$k[[:space:]]*=" "$LOCAL" || lack="$lack $k"; done
  set_hc=$(conf_value hc "$LOCAL")
  if [ -n "$lack" ]; then missing "settings file $LOCAL: add the keys$lack"
  elif [ -n "$HC" ] && [ ! -x "$set_hc" ]; then missing "settings file $LOCAL: set hc = \"$HC\""
  else ok "settings file $LOCAL"
  fi
elif [ "$CHECK" = 1 ]; then would "settings file $LOCAL"
elif mkdir -p "$(dirname "$LOCAL")" && template > "$LOCAL"; then done_ "settings file $LOCAL"
else missing "settings file $LOCAL: cannot write it"
fi

# 5 what only the owner can do: is the file there, nothing is read. gh / claude are not run: they write into the home folder.
[ -s "${GH_CONFIG_DIR:-$HOME/.config/gh}/hosts.yml" ] || OWNER+=("log in to GitHub: gh auth login, then gh auth setup-git")
[ -s "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/.credentials.json" ] || OWNER+=("log in to Claude Code: claude /login")
[ -s "${PRIV}app.pem" ] || OWNER+=("put the GitHub App key in ${PRIV}app.pem, then chmod 600 it")
[ -s "${PRIV}private_names.txt" ] || OWNER+=("put the private names list in ${PRIV}private_names.txt")

echo
if [ "$fixed" = 0 ] && [ "$missing" = 0 ] && [ ${#OWNER[@]} = 0 ]; then echo "nothing to do"
else echo "summary: $fixed FIXED, $missing MISSING"
fi
echo "Only the owner can do:"
if [ ${#OWNER[@]} = 0 ]; then echo "  nothing"; else printf '  - %s\n' "${OWNER[@]}"; fi
[ "$missing" = 0 ] && [ ${#OWNER[@]} = 0 ]
