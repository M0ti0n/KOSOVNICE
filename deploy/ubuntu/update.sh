#!/usr/bin/env bash
# Update Kosovnice on the Ubuntu server straight from the GitHub repository (as GNEZDO's update.sh), after a
# database backup.
#
#   sudo bash /opt/kosovnice/deploy/ubuntu/update.sh          the newest version (main)
#   sudo bash /opt/kosovnice/deploy/ubuntu/update.sh 2.12     that version (also to go back to an older one)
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

# version → commit: "" / main = newest on main; 2.13 or v2.13 = that tag if there is one, else the main commit
# "Kosovnice 2.13: …" (every released version is one commit on main with that title)
resolve_ref() {
  local r="${1:-main}" h
  case "$r" in main|origin/main|latest|"") echo origin/main; return ;; esac
  r="${r#v}"
  if "${G[@]}" rev-parse -q --verify "refs/tags/v$r^{commit}" >/dev/null; then echo "tags/v$r"; return; fi
  h="$("${G[@]}" log origin/main --format='%H %s' | awk -v v="$r" '$2 == "Kosovnice" && $3 == v":" && !f {print $1; f=1}' || true)"
  [ -n "$h" ] && echo "$h"
  return 0
}
versions() { "${G[@]}" log origin/main --format=%s | sed -n 's/^Kosovnice \([0-9][0-9.]*\):.*/\1/p' | sed -n "1,${1:-10}p" | tr '\n' ' ' || true; }
"${G[@]}" fetch -q --tags --force origin main || die "repozitorija ni mogoče doseči (internet / GitHub)"
NEWEST="$("${G[@]}" show origin/main:kos/__init__.py 2>/dev/null | sed -n 's/^VERSION = "\(.*\)"/\1/p')"
NOW="$(ver)"
echo "zdaj: $NOW · najnovejša: ${NEWEST:-?}"
if [ "$WANT" = "--check" ]; then
  [ "$("${G[@]}" rev-parse HEAD)" = "$("${G[@]}" rev-parse origin/main)" ] && echo "Kosovnice so posodobljene." \
    || echo "Na voljo je $NEWEST:  sudo bash $APP/deploy/ubuntu/update.sh"
  exit 0
fi
TARGET="$(resolve_ref "$WANT")"
[ -n "$TARGET" ] || die "različice $WANT ni v repozitoriju (zadnje: $(versions))"
REF="${WANT:-$NEWEST}"
# versions from before this kind of server install (no PostgreSQL / no update script) can't run here
"${G[@]}" show "$TARGET:deploy/ubuntu/update.sh" 2>/dev/null | grep -c resolve_ref >/dev/null \
  || die "različica $REF še ne zna teči na tem strežniku (PostgreSQL, posodobitve iz repozitorija) – najstarejša je 2.13.2"
if [ "$("${G[@]}" rev-parse HEAD)" = "$("${G[@]}" rev-parse "$TARGET^{commit}")" ]; then
  echo "Že teče ${REF} – nič za narediti."; exit 0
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

# the font for signs on printed drawings (Ø, □ …) – added in 2.22; never stops the update
if ! dpkg -s fonts-dejavu-core >/dev/null 2>&1; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq fonts-dejavu-core >/dev/null 2>&1 \
    || echo "  (pisave fonts-dejavu-core ni bilo mogoče namestiti – znaki Ø na risbah: sudo apt install fonts-dejavu-core)"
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

# CADCraft for the second way of reading a drawing (SRAKA's engine) – once, since 2.28; never stops the update
if [ -f "$APP/deploy/ubuntu/cadcraft.sh" ] && [ ! -x /opt/cadcraft/bin/cadcraft-cli ]; then
  bash "$APP/deploy/ubuntu/cadcraft.sh" \
    || echo "  (CADCraft ni bil nameščen – kosovnica z risbe DWG se bere samo z ODA; kasneje: sudo bash $APP/deploy/ubuntu/cadcraft.sh)"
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
