#!/bin/sh
# ONE copy command installs the board mod into herdr-app and docks it (an owner/executor step: it changes herdr-app's config folder). Nothing runs this by itself.
# The watchdog writes board.json every minute (board_tick) and copies a changed view into the mod folder itself (#3398), so there is no second step. herdr-app hot-reloads a saved mod folder and applies layout files live.
#   sh tools/herdr/factory-board/install.sh          install   (HERDR_APP_HOME overrides ~/.config/herdr-app)
#   sh tools/herdr/factory-board/install.sh remove   remove it again (the mod folder and the board block; the personal layout stays)
# Python (#1328): the first of BOARD_PYTHON, python3, python, `py -3` that really runs is used; none runs = stops before changing anything.
# Also deletes the stale #1119 copy in the old hooks folder (HERDR_OLD_MODS, default ~/.config/herdr/mods).
# Docking (#1233): a mod only shows where a layout puts it, and the shipped layouts are read-only. So the board goes into a PERSONAL layout
# (LAYOUT_NAME, default `factory`, cloned from LAYOUT_BASE, default `main`, with `herdr-app do layout.clone`; HERDR_APP_BIN overrides the command), once, in the `work-body` row.
set -e
APP="${HERDR_APP_HOME:-$HOME/.config/herdr-app}"
DEST="$APP/mods/factory-board"
OLD="${HERDR_OLD_MODS:-$HOME/.config/herdr/mods}/factory-board"
LAYOUT="$APP/layouts/${LAYOUT_NAME:-factory}.json"
HERE="$(cd "$(dirname "$0")" && pwd)"
# #1328: pick a Python that really RUNS (on the owner PC the Git Bash python3 can be the broken Store alias, found on PATH but "cannot execute").
# BOARD_PYTHON overrides the command. Checked BEFORE anything is changed, so a missing Python never leaves a half install.
PY=""
for c in "${BOARD_PYTHON:-}" python3 python "py -3"; do
  [ -n "$c" ] || continue
  if $c -c 'import sys; sys.exit(0)' >/dev/null 2>&1; then PY="$c"; break; fi
  [ -n "$BOARD_PYTHON" ] && break   # an explicit override that does not run is an error, not a hint to guess
done
if [ -z "$PY" ]; then echo "no working Python found (tried ${BOARD_PYTHON:-python3, python, py -3}); nothing was changed. Set BOARD_PYTHON to a python that runs, e.g. BOARD_PYTHON=\"py -3\" sh $0 $* (a path with a space does not work as BOARD_PYTHON: use py -3 or a short path)" >&2; exit 1; fi
rm -rf "$OLD"
if [ "$1" = "remove" ]; then
  rm -rf "$DEST"
  [ -f "$LAYOUT" ] && $PY "$HERE/dock.py" remove "$LAYOUT"
  echo "removed $DEST and its block in $LAYOUT"; exit 0
fi
RUNS="${RUNNER_RUNS:-$(cd "$HERE/../../runner" && pwd)/.runs}"   # absolute; the folder the watchdog writes board.json into
# native Windows herdr-app cannot open the Git Bash /c/... form: use C:/... (cygpath -m) where cygpath exists; BOARD_PATH_FORM overrides the folder text (tests)
if [ -n "$BOARD_PATH_FORM" ]; then RUNS="$BOARD_PATH_FORM"; elif command -v cygpath >/dev/null 2>&1; then RUNS="$(cygpath -m "$RUNS")"; fi
BOARD="$RUNS/panel/board.json"   # #3398: a folder that holds only the mirror of board.json, so the view can watch it
rm -rf "$DEST"; mkdir -p "$DEST"
cp "$HERE/mod.json" "$HERE/board.js" "$HERE/icon-cloud.svg" "$HERE/icon-local.svg" "$DEST/"   # + the place icons (owner 21 Dec)
ESC="$(printf '%s' "$BOARD" | sed 's/[&|\\]/\\&/g')"
sed "s|__BOARD_JSON__|$ESC|" "$HERE/main.js" > "$DEST/main.js"
echo "installed in $DEST; it reads $BOARD"
# dock: personal layout (never edit a shipped one)
BASE="${LAYOUT_BASE:-main}"; NAME="${LAYOUT_NAME:-factory}"
if [ ! -f "$LAYOUT" ]; then
  "${HERDR_APP_BIN:-herdr-app}" do layout.clone "{\"name\":\"$BASE\",\"as\":\"$NAME\"}" >/dev/null 2>&1 || true
  [ -f "$LAYOUT" ] || { [ -f "$APP/layouts/$BASE.json" ] && mkdir -p "$APP/layouts" && cp "$APP/layouts/$BASE.json" "$LAYOUT"; } || true
fi
if [ ! -f "$LAYOUT" ]; then echo "board NOT docked: no layout '$BASE' to copy in $APP/layouts (run: herdr-app do layout.clone '{\"name\":\"$BASE\",\"as\":\"$NAME\"}', then run this again)" >&2; exit 1; fi
$PY "$HERE/dock.py" add "$LAYOUT" 320
echo "docked in layout '$NAME' ($LAYOUT); it shows with no command. Switch layouts with ctrl-shift-l; ctrl-alt-shift-escape returns to main."
