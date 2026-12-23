#!/usr/bin/env bash
# Update Kosovnice on the Ubuntu server straight from the GitHub repository (as GNEZDO's update.sh), after a
# database backup.
#
#   sudo bash /opt/kosovnice/deploy/ubuntu/update.sh          newest released version
#   sudo bash /opt/kosovnice/deploy/ubuntu/update.sh 2.12     that version (also to go back to an older one)
#   sudo bash /opt/kosovnice/deploy/ubuntu/update.sh main     the newest state of the main branch
#   sudo bash /opt/kosovnice/deploy/ubuntu/update.sh --check  only say whether a newer version is out
#
# config.ini, the Python environment, the data folder and the database are kept. The program upgrades the
# database structure itself on start (with one more pg_dump copy in /var/lib/kosovnice/backup when it does).
set -euo pipefail

# this file is replaced by the update itself: run from a copy, so bash never reads a half-changed script
if [ -z "${KOS_UPDATE_COPY:-}" ]; then
  T="$(mktemp /tmp/kosovnice-update.XXXXXX.sh)"; cp "$0" "$T"
  KOS_UPDATE_COPY=1 exec bash "$T" "$@"
fi

APP=/opt/kosovnice
BACKUP="${BACKUP:-/var/backups/kosovnice}"
SVC_USER=kosovnice
WANT="${1:-}"
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[31mNAPAKA: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "zaženi s sudo:  sudo bash $APP/deploy/ubuntu/update.sh"
[ -d "$APP/.git" ] || die "$APP ni klon repozitorija – najprej enkrat zaženi novi install.sh (podatki ostanejo)"
G=(sudo -u "$SVC_USER" git -C "$APP")
ver() { sudo -u "$SVC_USER" "$APP/venv/bin/python" -c "import sys; sys.path.insert(0, '$APP'); from kos import VERSION; print(VERSION)" 2>/dev/null || echo "?"; }
port() { sed -n '/^\[server\]/,/^\[/{s/^[[:space:]]*port[[:space:]]*=[[:space:]]*\([0-9]*\).*/\1/p}' "$APP/config.ini" 2>/dev/null | head -1; }

"${G[@]}" fetch -q --tags --force origin main || die "repozitorija ni mogoče doseči (internet / GitHub)"
NEWEST="$("${G[@]}" tag -l 'v*' --sort=-v:refname | head -1)"
NOW="$(ver)"
echo "zdaj: $NOW · najnovejša objavljena: ${NEWEST:-–}"
if [ "$WANT" = "--check" ]; then
  [ "v$NOW" = "$NEWEST" ] && echo "Kosovnice so posodobljene." || echo "Na voljo je $NEWEST:  sudo bash $APP/deploy/ubuntu/update.sh"
  exit 0
fi
REF="${WANT:-$NEWEST}"
[ -z "$REF" ] && REF=main
case "$REF" in main|origin/main) TARGET=origin/main ;; v*) TARGET="tags/$REF" ;; *) TARGET="tags/v$REF" ;; esac
"${G[@]}" rev-parse -q --verify "$TARGET^{commit}" >/dev/null || die "različice $REF ni v repozitoriju (na voljo: $("${G[@]}" tag -l 'v*' --sort=-v:refname | head -8 | tr '\n' ' '))"
if [ "$("${G[@]}" rev-parse HEAD)" = "$("${G[@]}" rev-parse "$TARGET^{commit}")" ]; then
  echo "Že teče $REF – nič za narediti."; exit 0
fi
BEFORE="$("${G[@]}" rev-parse --short HEAD)"

say "1/3 kopija baze pred posodobitvijo"
mkdir -p "$BACKUP"; chown "$SVC_USER:$SVC_USER" "$BACKUP"
DB="$(sed -n '/^\[db\]/,/^\[/{s/^[[:space:]]*postgres[[:space:]]*=[[:space:]]*//p}' "$APP/config.ini" | head -1)"
if [ -n "$DB" ]; then
  F="$BACKUP/kosovnice_pred_posodobitvijo_v${NOW}_$(date +%Y%m%d_%H%M).dump"
  sudo -u "$SVC_USER" pg_dump --format=custom --dbname="$DB" --file="$F"
  echo "   $F"
else
  echo "   baza ni PostgreSQL – kopijo naredi sam (SQLite se pred nadgradnjo kopira sam v data/backup)"
fi

say "2/3 nova različica: $REF"
systemctl stop kosovnice
"${G[@]}" checkout -q -f --detach "$TARGET"
sudo -u "$SVC_USER" "$APP/venv/bin/pip" install -q --no-cache-dir -r "$APP/requirements.txt" -r "$APP/requirements-postgres.txt"
# the service file may have changed with the version
if [ -f "$APP/deploy/ubuntu/kosovnice.service" ]; then
  sed -e "s|@APP@|$APP|g" -e "s|@USER@|$SVC_USER|g" "$APP/deploy/ubuntu/kosovnice.service" > /etc/systemd/system/kosovnice.service
  systemctl daemon-reload
fi

say "3/3 zagon"
systemctl start kosovnice
P="$(port)"; P="${P:-8080}"
for _ in $(seq 1 30); do curl -fs "http://localhost:$P/api/auth/state" >/dev/null && break; sleep 2; done
if systemctl is-active --quiet kosovnice && curl -fs "http://localhost:$P/api/auth/state" >/dev/null; then
  echo
  echo "POSODOBLJENO: $NOW → $(ver)"
  echo "V brskalnikih osveži Kosovnice (Ctrl+F5)."
else
  echo "KOSOVNICE SE NISO ZAGNALE:"; journalctl -u kosovnice -n 40 --no-pager
  echo "Nazaj na prejšnjo različico:  sudo bash $APP/deploy/ubuntu/update.sh $NOW"
  echo "Če je nova različica bazo že nadgradila, stara ne bo hotela teči na njej – takrat obnovi kopijo iz $BACKUP"
  echo "(deploy/ubuntu/README.md → Backups → Restore)."
  exit 1
fi
