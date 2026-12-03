#!/bin/sh
# Startet den InvenTree-Webserver.
# Vorher werden die statischen Dateien (Weboberfläche, Icons) eingesammelt,
# sobald sich die InvenTree-Version geändert hat – das entspricht dem Schritt
# `invoke update` aus der offiziellen InvenTree-Anleitung.
# --no-clear: der eingebundene Ordner static/branding (schreibgeschützt) bleibt unberührt.
set -e

marker="/home/inventree/data/static/.collected-${INVENTREE_COMMIT_HASH:-unknown}"
if [ ! -f "$marker" ]; then
    echo "Stock'n'Roll: sammle statische Dateien ein (einmalig pro InvenTree-Version) ..."
    invoke static --no-clear
    touch "$marker"
fi

exec gunicorn -c ./gunicorn.conf.py InvenTree.wsgi \
    -b "${INVENTREE_WEB_ADDR:-0.0.0.0}:${INVENTREE_WEB_PORT:-8000}" \
    --chdir "${INVENTREE_BACKEND_DIR}/InvenTree"
