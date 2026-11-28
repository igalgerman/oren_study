#!/bin/sh
# ONE copy command installs the board mod (an owner step: it changes herdr's config folder). Nothing runs this by itself.
#   sh tools/herdr/sw-factory-board/install.sh      install   (set HERDR_MODS to herdr's mods folder; default ~/.config/herdr/mods)
#   sh tools/herdr/sw-factory-board/install.sh remove   remove it again (deletes only the sw-factory-board folder)
set -e
DEST="${HERDR_MODS:-$HOME/.config/herdr/mods}/sw-factory-board"
if [ "$1" = "remove" ]; then rm -rf "$DEST"; echo "removed $DEST"; exit 0; fi
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$DEST" && cp "$HERE/main.js" "$HERE/board.py" "$DEST/" && echo "installed in $DEST; start the writer: python3 $DEST/board.py <runner .runs folder> $DEST/board.json --loop"
