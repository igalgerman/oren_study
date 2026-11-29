#!/bin/sh
# ONE copy command installs the board mod into herdr-app (an owner/executor step: it changes herdr-app's config folder). Nothing runs this by itself.
# The watchdog writes board.json every minute (board_tick), so there is no second step. herdr-app hot-reloads a saved mod folder.
#   sh tools/herdr/factory-board/install.sh          install   (HERDR_APP_HOME overrides ~/.config/herdr-app)
#   sh tools/herdr/factory-board/install.sh remove   remove it again (deletes only the factory-board folders)
# Also deletes the stale #1119 copy in the old hooks folder (HERDR_OLD_MODS, default ~/.config/herdr/mods).
set -e
DEST="${HERDR_APP_HOME:-$HOME/.config/herdr-app}/mods/factory-board"
OLD="${HERDR_OLD_MODS:-$HOME/.config/herdr/mods}/factory-board"
rm -rf "$OLD"
if [ "$1" = "remove" ]; then rm -rf "$DEST"; echo "removed $DEST"; exit 0; fi
HERE="$(cd "$(dirname "$0")" && pwd)"
RUNS="${RUNNER_RUNS:-$(cd "$HERE/../../runner" && pwd)/.runs}"   # absolute; the folder the watchdog writes board.json into
# native Windows herdr-app cannot open the Git Bash /c/... form: use C:/... (cygpath -m) where cygpath exists; BOARD_PATH_FORM overrides the folder text (tests)
if [ -n "$BOARD_PATH_FORM" ]; then RUNS="$BOARD_PATH_FORM"; elif command -v cygpath >/dev/null 2>&1; then RUNS="$(cygpath -m "$RUNS")"; fi
BOARD="$RUNS/board.json"
rm -rf "$DEST"; mkdir -p "$DEST"
cp "$HERE/mod.json" "$HERE/board.js" "$DEST/"
ESC="$(printf '%s' "$BOARD" | sed 's/[&|\\]/\\&/g')"
sed "s|__BOARD_JSON__|$ESC|" "$HERE/main.js" > "$DEST/main.js"
echo "installed in $DEST; it reads $BOARD"
