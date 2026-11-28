#!/bin/sh
# ONE copy command installs the board mod (an owner step: it changes herdr's config folder). Nothing runs this by itself.
# The watchdog writes board.json every minute (board_tick), so there is no second step.
#   sh tools/herdr/sw-factory-board/install.sh      install   (set HERDR_MODS to herdr's mods folder; default ~/.config/herdr/mods)
#   sh tools/herdr/sw-factory-board/install.sh remove   remove it again (deletes only the sw-factory-board folder)
set -e
DEST="${HERDR_MODS:-$HOME/.config/herdr/mods}/sw-factory-board"
if [ "$1" = "remove" ]; then rm -rf "$DEST"; echo "removed $DEST"; exit 0; fi
HERE="$(cd "$(dirname "$0")" && pwd)"
BOARD="$(cd "$HERE/../../runner" && pwd)/.runs/board.json"   # absolute; the same file the watchdog writes (RUNNER_RUNS overrides the folder)
[ -n "$RUNNER_RUNS" ] && BOARD="$RUNNER_RUNS/board.json"
rm -rf "$DEST"; mkdir -p "$DEST" && cp -R "$HERE/hooks" "$DEST/"
ESC="$(printf '%s' "$BOARD" | sed 's/[&|\\]/\\&/g')"
sed "s|__BOARD_JSON__|$ESC|" "$HERE/hooks/register.js" > "$DEST/hooks/register.js"
echo "installed in $DEST; it reads $BOARD"
