#!/usr/bin/env bash
# Factory setup for a new Linux machine (#5320), the Linux twin of setup.ps1. Run from a checkout; safe to run again.
#   bash tools/setup/setup.sh [--install] [--check]
#   --install  also installs the missing programs that apt (root, or sudo without a password) / npm (into ~/.local, no root) can give
#   --check    dry run: changes nothing
# Each step prints OK / FIXED / MISSING <what to do> (SKIP = a provider that cannot run yet); exit 1 when something is MISSING or a step
# is left that only the owner can do (listed at the end), 2 on an unknown flag.
# Never prints, copies or creates a secret or a login. Starts no factory process and switches on no service (#5489: the autostart files
# are written only; the first move here, or tools/recover.sh --install, switches them on).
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
export PATH="$HOME/.local/bin:$PATH"   # the user's own programs (Claude Code goes there, #5515); ssh gives a short PATH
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
APT_LISTS=0
apt_install() {   # #5260: a fresh machine has no package lists: read them once, before the first install; an install that fails says why
  local out
  [ "$APT_LISTS" = 1 ] || { $SUDO apt-get update >/dev/null 2>&1; APT_LISTS=1; }
  out=$($SUDO apt-get install -y "$1" 2>&1) || echo "        apt-get install $1: ${out##*$'\n'}"
  hash -r
}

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
# #5661: tools and notes call plain `python`; a distribution may ship python3 only. A link of this user (no root); his own file there is kept
PYLINK="$HOME/.local/bin/python"
if [ -x "$(command -v python 2>/dev/null)" ]; then ok "python link"      # bash also names a file that cannot run
elif ! have python3 || { [ -e "$PYLINK" ] && [ ! -L "$PYLINK" ]; }; then missing "python link: ln -s \"\$(command -v python3)\" $PYLINK"
elif [ "$CHECK" = 1 ]; then would "python link $PYLINK -> python3"
elif mkdir -p "$HOME/.local/bin" && ln -sfn "$(command -v python3)" "$PYLINK"; then hash -r; done_ "python link $PYLINK -> python3"
else missing "python link: cannot write $PYLINK"
fi
program "python psutil" psutil_ok python3-psutil "apt-get install python3-psutil (or rerun with --install)"
# #5511: the SDK of the reviews on API credit. No apt package, and not in requirements.txt (setup.ps1 installs that file): pip, for this user only
sdk_ok()    { have python3 && python3 -B -c 'import claude_agent_sdk' >/dev/null 2>&1; }
SDK_PIP="pip install --user --break-system-packages claude-agent-sdk"
if sdk_ok; then ok "python claude-agent-sdk"
else
  if may_install && have python3; then
    python3 -m pip --version >/dev/null 2>&1 || apt_install python3-pip
    python3 -m $SDK_PIP >/dev/null 2>&1
  fi
  if sdk_ok; then done_ "python claude-agent-sdk (pip)"; else missing "python claude-agent-sdk (reviews on API credit): python3 -m $SDK_PIP (or rerun with --install)"; fi
fi
program openssl "have openssl" openssl "apt-get install openssl (or rerun with --install)"
if have claude; then ok claude
else
  # no root: the factory user owns this install, so the daily update (tool_update.py) can replace it
  if may_install && have npm; then npm install -g --prefix "$HOME/.local" @anthropic-ai/claude-code >/dev/null 2>&1; hash -r; fi
  if have claude; then done_ "claude (npm)"; else missing "claude: npm install -g --prefix ~/.local @anthropic-ai/claude-code"; fi
fi
program "herdr core (hc)" hc_ok "" "install herdr core: https://herdr.dev"
# #6183 Antigravity CLI: its version and `agy login --status`, asked as its own user (agy_launch.py). Not set up = named only
if [ -s "${AGY_SETTINGS:-${PRIV}agy.json}" ]; then
  said=$(python3 -B "$(dirname "${BASH_SOURCE[0]}")/../runner/agy_launch.py" check 2>/dev/null); rc=$?
  case $rc in
    0) ok "provider agy: $said" ;;
    3) echo "SKIP    provider agy: an agy run is going, not checked now" ;;
    *) missing "provider agy: ${said:-no answer from agy_launch.py}. Repair (root): tools/owner_scripts/6183_agy_server.py" ;;
  esac
else echo "SKIP    provider agy: not set up on this machine (root: tools/owner_scripts/6183_agy_server.py)"
fi
# #5511: a provider row of config.toml that no code can start yet, on Linux or Windows: named only, never a reason to fail
if have opencode; then state="program opencode found"; else state="program opencode not found"; fi
echo "SKIP    provider opencode: the factory has no launcher for it yet, so there is no login to check ($state)"

# 1b #5688: the factory's processes set Israel time themselves; every other tool on this machine reads the machine's own zone
if have python3; then
  il=$(python3 "$(dirname "${BASH_SOURCE[0]}")/../runner/israel_time.py" --offset 2>/dev/null)
  here=$(unset TZ; date +%z)
  if [ -n "$il" ] && [ "$here" = "$il" ]; then ok "local time is Israel time"
  else missing "local time is not Israel time (this machine $here, Israel ${il:-unknown}): sudo timedatectl set-timezone Asia/Jerusalem"
  fi
fi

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

# 3 checkouts: the factory's own, then the game and the data repo (config.toml). The current origin URL is never printed: it may hold a token
checkout() {   # <repo> <folder> <word after "origin" / "git ..." in the output>
  local repo=$1 dir=$2 tag=$3 url="https://github.com/$1.git" cur tail verb
  if [ -d "$dir/.git" ]; then ok "clone $dir"
  elif [ "$CHECK" = 1 ]; then would "clone $dir"
  elif GIT_TERMINAL_PROMPT=0 git clone "$url" "$dir" >/dev/null 2>&1; then done_ "clone $dir"
  else missing "clone $dir: git clone $url failed (gh auth login, then gh auth setup-git, then rerun)"
  fi
  [ -d "$dir/.git" ] || return
  cur=$(git -C "$dir" remote get-url origin 2>/dev/null); tail=${cur%/}; tail=${tail%.git}
  case "$tail" in
    *github.com[:/]"$repo") ok "origin$tag" ;;
    *) if [ "$CHECK" = 1 ]; then would "origin$tag"
       else
         verb=set-url; [ -n "$cur" ] || verb=add
         if git -C "$dir" remote $verb origin "$url"; then done_ "origin$tag"; else missing "origin$tag: set it to $url"; fi
       fi ;;
  esac
  if [ -n "$EMAIL" ]; then
    if [ "$(git -C "$dir" config --local user.email)" = "$EMAIL" ]; then ok "git email$tag"
    elif [ "$CHECK" = 1 ]; then would "git email$tag"
    elif git -C "$dir" config --local user.email "$EMAIL"; then done_ "git email$tag"
    else missing "git email$tag"
    fi
  fi
  # a name the machine already has is kept; without one git refuses to commit: the GitHub account of the repo
  if [ -n "$(git -C "$dir" config user.name)" ]; then ok "git user name$tag"
  elif [ "$CHECK" = 1 ]; then would "git user name$tag"
  elif git -C "$dir" config --local user.name "${repo%%/*}"; then done_ "git user name$tag"
  else missing "git user name$tag"
  fi
}
if [ -z "$REPO" ]; then missing "repo name: run this script from a checkout (no $CONF)"
elif ! have git; then missing "clone $REPO: git is missing"
else
  checkout "$REPO" "$MAIN" ""
  for key in game_repo data_repo; do
    other=$(conf_value $key "$CONF")
    [ -z "$other" ] || checkout "$other" "$ROOT/${other##*/}" " (${other##*/})"
  done
fi

# #1824 #5702: the pre-push name check of .githooks runs only with core.hooksPath set; a relative path, so every worktree of the checkout has it
if [ -d "$MAIN/.git" ]; then
  if [ "$(git -C "$MAIN" config --local core.hooksPath)" = .githooks ]; then ok "git hooks (.githooks)"
  elif [ "$CHECK" = 1 ]; then would "git hooks (.githooks)"
  elif git -C "$MAIN" config --local core.hooksPath .githooks; then done_ "git hooks (.githooks)"
  else missing "git hooks: git -C $MAIN config core.hooksPath .githooks"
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

# The owner's overrides: remove the # and set a value. While commented, config.toml's value holds. The old machine's values are not copied here: read them there.
# governor_week_stop = 99
# max_core = 8
# auto_week_reserve = 0
# fast_local = 1
# this_machine = "server"                  # this machine's name in [machines]; tools/owner_scripts/5605_machines.py on the PC writes it and the table below
# [machines.server]                        # see "#5322 the machines of the factory" in config.toml; tables go below the plain keys
# sessions = []
# [slack.channels]
# <topic> = "<channel id>"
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

# 5 Claude Code settings of this machine's user: the plugins the factory uses, no key, no permission. An existing file is the owner's: never touched
SETTINGS="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json"
if [ -f "$SETTINGS" ]; then ok "Claude settings $SETTINGS"
elif [ "$CHECK" = 1 ]; then would "Claude settings $SETTINGS"
elif mkdir -p "$(dirname "$SETTINGS")" && printf '{\n  "enabledPlugins": {"mattpocock-skills@claude-plugins-official": true}\n}\n' > "$SETTINGS"; then done_ "Claude settings $SETTINGS"
else missing "Claude settings $SETTINGS: cannot write it"
fi

# 5b the servers of the settings are in the herdr window here (#5510); a machine whose settings name none prints nothing
if [ -f "$MAIN/tools/move/window.py" ] && have python3; then
  flag=""; [ "$CHECK" = 1 ] && flag="--check"
  out=$(python3 -B "$MAIN/tools/move/window.py" $flag 2>&1); rc=$?
  [ -z "$out" ] || echo "$out"
  if [ "$rc" != 0 ]; then missing "servers in the herdr window: python3 $MAIN/tools/move/window.py --check"; fi
fi

# 5c #5514: what the role sessions need from the user's Claude Code, and the first-start dialogs. Read only, names only: the owner's command writes them
seen=0
if have python3; then
  while IFS=$'\t' read -r state text; do
    case "$state" in OK) ok "$text"; seen=1 ;; MISSING) missing "$text"; seen=1 ;; esac
  done < <(python3 "$(dirname "${BASH_SOURCE[0]}")/claude_user.py" "$ROOT" "$MAIN" 2>/dev/null)
fi
[ "$seen" = 1 ] || missing "Claude user settings: the check did not run (python3 tools/setup/claude_user.py)"

# 6 autostart: the user timers, written and NOT switched on (a second factory must not start by itself before the move)
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
for unit in recover beatcheck; do
  timer="$UNITS/factory-$unit.timer"
  if [ -f "$timer" ]; then ok "autostart factory-$unit"
  elif [ "$CHECK" = 1 ]; then would "autostart factory-$unit"
  elif [ -f "$MAIN/tools/runner/$unit.py" ] && python3 "$MAIN/tools/runner/$unit.py" --install --write-only >/dev/null 2>&1 && [ -f "$timer" ]; then
    done_ "autostart factory-$unit (written, not switched on)"
  else missing "autostart factory-$unit: run python3 $MAIN/tools/runner/$unit.py --install --write-only"
  fi
done

# 7 the private files that a tool may need: named when missing or empty, never read out. Only the two in step 8 stop the setup.
#   Not asked for: the play log and its read key: the factory never holds them (a server: their own user, tools/move/data_user.py, #5516).
has() {   # <name under the private folder> [other places the tool accepts]
  local f; for f in "$@"; do [ -s "${PRIV}$f" ] && return 0; done; return 1
}
OPTIONAL=()
want() { local what=$1; shift; has "$@" || OPTIONAL+=("$1: $what"); }
want "owner question cards on the console" console.json
want "Slack bridge" slack/bot_token slack/bot_token.txt slack-poc/token.txt
want "Slack bridge" slack/app_token slack/app_token.txt app-token.txt
want "Slack bridge" slack/owner_id slack/owner_id.txt
want "Slack bridge" slack/dot_id slack/dot_id.txt
want "Slack bridge" slack/dot_channel slack/dot_channel.txt
want "Slack bridge" slack/dot_from_channel slack/dot_from_channel.txt
want "Slack bridge" slack/owner_channel slack/owner_channel.txt
want "Slack bridge" slack/roy_id slack/roy_id.txt
want "Slack bridge" slack/bot_id slack/bot_id.txt
want "Codex, if wanted here (docs/agents/codex.md, \"On Linux\")" codex.json
want "backup" backup.toml
want "backup (made by backup.py new-key)" backup.pub
want "daily backup upload (drive.py connect)" drive_token.json
want "reviews on API credit" anthropic_key
want "Cloudflare database meter" cf_read.token
want "push key restore (vapid_secrets.py)" vapid_backup.json
want "private projects, if any (or comes with the move)" projects.local.toml
want "names of the private projects, if any (or comes with the move)" private_projects.txt
grep -q '^[[:space:]]*\(export \)\{0,1\}CLOUDFLARE_API_TOKEN=["'"'"']\{0,1\}[^"'"'"' ]' "$MAIN/.env" 2>/dev/null || OPTIONAL+=("CLOUDFLARE_API_TOKEN in $MAIN/.env: deploy and Cloudflare owner scripts")

# 8 what only the owner can do: is the file there, nothing is read. gh / claude are not run: they write into the home folder.
[ -s "${GH_CONFIG_DIR:-$HOME/.config/gh}/hosts.yml" ] || OWNER+=("log in to GitHub: gh auth login, then gh auth setup-git")
[ -s "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/.credentials.json" ] || OWNER+=("log in to Claude Code: claude /login")
[ -s "${PRIV}app.pem" ] || OWNER+=("put the GitHub App key in ${PRIV}app.pem, then chmod 600 it")
[ -s "${PRIV}private_names.txt" ] || OWNER+=("put the private names list in ${PRIV}private_names.txt")
# #5710: a private project here (both files come with the move) must have its names list, or its name is not removed from GitHub text
[ ! -s "${PRIV}projects.local.toml" ] || [ -s "${PRIV}private_projects.txt" ] || OWNER+=("put the private project names list in ${PRIV}private_projects.txt")

echo
if [ "$fixed" = 0 ] && [ "$missing" = 0 ] && [ ${#OWNER[@]} = 0 ]; then echo "nothing to do"
else echo "summary: $fixed FIXED, $missing MISSING"
fi
if [ ${#OPTIONAL[@]} != 0 ]; then
  echo "Private files not here (under $PRIV; each is needed only by the tool named, put by hand):"
  printf '  optional %s\n' "${OPTIONAL[@]}"
fi
echo "Only the owner can do:"
if [ ${#OWNER[@]} = 0 ]; then echo "  nothing"; else printf '  - %s\n' "${OWNER[@]}"; fi
[ "$missing" = 0 ] && [ ${#OWNER[@]} = 0 ]
