#!/usr/bin/env bash
# New version of Kosovnice on the Ubuntu server:  sudo bash deploy/ubuntu/update.sh   (from the NEW unpacked folder)
# Keeps config.ini and all data; makes a database copy first; the program upgrades the database itself on start
# (with its own pg_dump copy in /var/lib/kosovnice/backup when the structure changes).
set -euo pipefail
APP=/opt/kosovnice
BACKUP="${BACKUP:-/var/backups/kosovnice}"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
[ "$(id -u)" = 0 ] || { echo "zaženi s sudo"; exit 1; }
[ -f "$APP/config.ini" ] || { echo "Kosovnice niso nameščene v $APP – najprej install.sh"; exit 1; }
echo "== kopija baze pred posodobitvijo"
sudo -u kosovnice pg_dump --format=custom --dbname="dbname=kosovnice" --file="$BACKUP/kosovnice_pred_posodobitvijo_$(date +%Y%m%d_%H%M).dump"
echo "== nove datoteke"
systemctl stop kosovnice
rsync -a --delete \
  --exclude config.ini --exclude 'data/backup/' --exclude 'data/cache/' --exclude 'data/zaloga/' --exclude 'data/kosovnice.sqlite*' \
  --exclude venv --exclude .git --exclude download --exclude test_screens --exclude 'tools/test/results/' --exclude __pycache__ \
  "$SRC"/ "$APP"/
chown -R kosovnice:kosovnice "$APP"
sudo -u kosovnice "$APP/venv/bin/pip" install -q -r "$APP/requirements.txt" -r "$APP/requirements-postgres.txt"
systemctl start kosovnice
sleep 3
systemctl is-active --quiet kosovnice && echo "== Kosovnice teče: $(sudo -u kosovnice "$APP/venv/bin/python" -c "import sys; sys.path.insert(0, '$APP'); from kos import VERSION; print(VERSION)")" \
  || { journalctl -u kosovnice -n 40 --no-pager; exit 1; }
