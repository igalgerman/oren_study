#!/usr/bin/env bash
# Build and deploy "המסע של {{KID_NAME}}" to Cloudflare Pages (project oren-game, D1 binding DB + old KV binding SAVES).
# DEPLOY_BRANCH=pr-<n> (#618, .github/workflows/preview.yml): a preview at https://pr-<n>.oren-game.pages.dev instead of production (main);
# it has its own database + KV (#1682), never the production ones.
# Needs network access to api.cloudflare.com with a token (Pages:Edit, Workers KV Storage:Edit, D1:Edit, Account Settings:Read).
set -euo pipefail
cd "$(dirname "$0")/../.."          # oren2/
# #1379: the owner console (page, api, github hook, its migrations) lives in INFRA, tools/console/; make_worker.py reads the same folder. Without it a production deploy would drop the console: stop.
export CONSOLE_DIR="${CONSOLE_DIR:-../tools/console}"
# #1377: no production deploy (branch main) while the repo switch DEPLOY_ENABLED is off; pr-<n> previews and the PREVIEW project are always allowed
python3 ci/deploy_ci.py branchguard >/dev/null 2>&1 || { echo "STOPPED: deploy off in this repo (DEPLOY_ENABLED is not 1), no production deploy"; exit 1; }
[ "${PREVIEW:-}" = 1 ] || [ "${DEPLOY_BRANCH:-main}" != main ] || [ -d "$CONSOLE_DIR/migrations" ] || { echo "STOPPED: console folder missing ($CONSOLE_DIR), no production deploy"; exit 1; }   # previews of a game-only checkout may go without it
BUILD_ID=1 python3 build_talents.py # index.html + cf/public/index.html, with the build id (#1456; the committed copies keep the placeholder)
python3 cf/tools/make_worker.py     # cf/dist/_worker.js (site + save API in one file)
ACC="${CLOUDFLARE_ACCOUNT_ID:-4c3b50ff49c164a76d735099e5d0e932}"
# D1 (free plan): create the database "oren-game" once, make the tables, bind it as DB to the Pages project (idempotent).
# Needs the token permission "D1: Edit" (Account). The worker also creates the tables itself if they are missing.
API="https://api.cloudflare.com/client/v4/accounts/$ACC"; AUTH=(); [ -n "${CLOUDFLARE_API_TOKEN:-}" ] && AUTH=(-H "Authorization: Bearer $CLOUDFLARE_API_TOKEN")   # array: never word-split, never echoed (#109)
# #815: the saves stay where they are. The database is found by name and compared with the id the Pages project has bound; not found or a
# different id = stop (one line, no id). Create / rebind only with ALLOW_DB_CREATE=1. PREVIEW=1 (own project, own database) refuses the production id.
# #1682: a pr-<n> branch preview of the production project (not the separate PREVIEW project) runs on the project's `preview` config, which is bound to its OWN
# database (BRANCH_DB_NAME, created on first use, empty) and its own KV, never the live family save / play log. BRANCH=1 marks that mode.
BRANCH=0; if [ "${DEPLOY_BRANCH:-main}" != main ] && [ "${PREVIEW:-}" != 1 ]; then BRANCH=1; export BRANCH_DB_NAME="${BRANCH_DB_NAME:-oren-game-pr-preview}"; DB_NAME="$BRANCH_DB_NAME"; fi
PROJECT="${PAGES_PROJECT:-oren-game}"
GUARD=$(python3 ci/deploy_ci.py dbguard) || { echo "STOPPED: database check failed, nothing deployed"; exit 1; }
ACTION=${GUARD%% *}; DBID=${GUARD#* }
if [ "${PREVIEW:-}" = 1 ] && [ "$(curl -sS -o /dev/null -w '%{http_code}' "${AUTH[@]}" "$API/pages/projects/$PROJECT")" = 404 ]; then   # #815: the preview project once
  curl -sS -X POST "${AUTH[@]}" -H 'content-type: application/json' -d "{\"name\":\"$PROJECT\",\"production_branch\":\"main\"}" "$API/pages/projects" >/dev/null
fi
if [ "$ACTION" = create ]; then
  DBID=$(curl -sS -X POST "${AUTH[@]}" -H 'content-type: application/json' -d "{\"name\":\"${DB_NAME:-oren-game}\"}" "$API/d1/database" | python3 -c "import sys,json;d=json.load(sys.stdin);print((d.get('result') or {}).get('uuid') or '')") || true
  [ -z "$DBID" ] && { echo "STOPPED: database create failed"; exit 1; }
fi
for M in cf/migrations/*.sql "$CONSOLE_DIR"/migrations/*.sql; do
  [ -f "$M" ] || continue   # every migration is CREATE ... IF NOT EXISTS: safe to apply on each deploy (#869)
  curl -sS -X POST "${AUTH[@]}" -H 'content-type: application/json' -d "$(python3 -c "import json,sys;print(json.dumps({'sql':open(sys.argv[1]).read()}))" "$M")" "$API/d1/database/$DBID/query" >/dev/null || true
done
# the save history (0009) and the family device tables (0010) are in place: one line, no data (the loop above does not show SQL errors)
curl -sS --max-time 30 -X POST "${AUTH[@]}" -H 'content-type: application/json' -d "$(python3 -c "import json;print(json.dumps({'sql':\"SELECT count(*) AS n FROM sqlite_master WHERE name IN ('save_hist','saves_hist_u','saves_hist_d','famsave','famdev','famsave_hist_u','famsave_hist_d')\"}))")" "$API/d1/database/$DBID/query" \
  | python3 -c "import sys,json
try: n=json.load(sys.stdin)['result'][0]['results'][0]['n']
except Exception: n='?'
print('save history and devices:', n, 'of 7 parts')" || true
if [ "$ACTION" != ok ] || [ "${PREVIEW:-}" = 1 ] || [ "$BRANCH" = 1 ]; then   # binding changes only on an explicit create/rebind, the separate preview project, or a pr-<n> preview (its own database, `preview` config only, #1682)
  # #815: PREVIEW=1 also binds its own KV '<project>-saves' as SAVES (the worker's save DELETE needs it), never production's KV or DB
  python3 ci/deploy_ci.py bind "$DBID" || { echo "STOPPED: binding failed, nothing deployed"; exit 1; }
fi
# #5789: production only: the voice clips' own databases '<name>-voice1/2' (free plan), created once and bound as VOICE1 / VOICE2; a preview never gets them
if [ "$BRANCH" = 0 ] && [ "${PREVIEW:-}" != 1 ]; then
  python3 ci/deploy_ci.py voice "$DBID" || { echo "STOPPED: voice databases failed, nothing deployed"; exit 1; }
fi
# #1682: a pr-<n> preview is never deployed while the project's preview config is the production database / KV (or has none)
[ "$BRANCH" = 0 ] || python3 ci/deploy_ci.py previewguard || { echo "STOPPED: preview config check failed, nothing deployed"; exit 1; }
curl -sS -X POST "https://api.cloudflare.com/client/v4/accounts/$ACC/pages/projects/$PROJECT/deployments" \
  ${CLOUDFLARE_API_TOKEN:+-H "Authorization: Bearer $CLOUDFLARE_API_TOKEN"} \
  -F 'manifest={}' -F "branch=${DEPLOY_BRANCH:-main}" -F '_worker.js=@cf/dist/_worker.js;filename=_worker.js;type=application/javascript+module' \
  | python3 -c "import sys,json;d=json.load(sys.stdin);print('ok' if d.get('success') else d.get('errors'),(d.get('result') or {}).get('url'))"
