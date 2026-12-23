#!/usr/bin/env bash
# Kosovnice on an Ubuntu server (24.04 / 26.04 LTS) with its own PostgreSQL database.
#
#   sudo bash deploy/ubuntu/install.sh              (from the unpacked kosovnice folder)
#   sudo PORT=8090 bash deploy/ubuntu/install.sh    (another port)
#
# What it does – each step is skipped when it is already done, so running it again is safe:
#   1. system packages: python3-venv, postgresql (already there for GNEZDO), xvfb (for DWG via ODA)
#   2. Linux user "kosovnice" (no login), program in /opt/kosovnice, data in /var/lib/kosovnice
#   3. Python environment /opt/kosovnice/venv with the libraries
#   4. PostgreSQL: role "kosovnice" and its own database "kosovnice" (signs in through the local socket
#      as the Linux user of the same name – no password anywhere); other databases (GNEZDO) are not touched
#   5. /opt/kosovnice/config.ini (only if missing): PostgreSQL, port, sign-in on
#   6. systemd service "kosovnice" (starts with the server, restarts after a crash)
#   7. daily database copy (pg_dump) at 02:15 into /var/backups/kosovnice, last 30 kept
#   8. firewall: opens the port if ufw is active
set -euo pipefail

PORT="${PORT:-8080}"
APP=/opt/kosovnice
DATA=/var/lib/kosovnice
BACKUP="${BACKUP:-/var/backups/kosovnice}"
DBNAME="${DBNAME:-kosovnice}"
SVC_USER=kosovnice
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SKIP_SYSTEMD="${SKIP_SYSTEMD:-0}"          # 1 = everything but systemd/ufw (for a test in a container)
PSQL=(sudo -u postgres psql -v ON_ERROR_STOP=1 -X -q)
[ -n "${PGPORT:-}" ] && PSQL+=(-p "$PGPORT")
[ -n "${PGHOST:-}" ] && PSQL+=(-h "$PGHOST")

say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[31mNAPAKA: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "zaženi s sudo: sudo bash deploy/ubuntu/install.sh"
[ -f "$SRC/server.py" ] || die "server.py ni v $SRC – zaženi iz razpakirane mape kosovnice"

if [ "$SKIP_SYSTEMD" != 1 ] && ss -ltnH "( sport = :$PORT )" | grep -q . \
   && ! systemctl is-active --quiet kosovnice 2>/dev/null; then
  die "vrata $PORT že uporablja drug program (ss -ltnp | grep :$PORT). Izberi druga: sudo PORT=8090 bash $0"
fi

say "1/8 sistemski paketi"
if [ "${SKIP_APT:-0}" != 1 ]; then
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-venv python3-pip postgresql xvfb rsync >/dev/null
fi

say "2/8 uporabnik $SVC_USER in mape"
id -u "$SVC_USER" >/dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin "$SVC_USER"
mkdir -p "$APP" "$DATA" "$BACKUP"
rsync -a --delete \
  --exclude config.ini --exclude data/kosovnice.sqlite* --exclude 'data/backup/' --exclude 'data/cache/' \
  --exclude 'data/zaloga/' --exclude venv --exclude .git --exclude download --exclude test_screens \
  --exclude 'tools/test/results/' --exclude __pycache__ \
  "$SRC"/ "$APP"/
chown -R "$SVC_USER:$SVC_USER" "$APP" "$DATA" "$BACKUP"
chmod 750 "$DATA" "$BACKUP"

say "3/8 Python okolje (venv) in knjižnice"
[ -x "$APP/venv/bin/python" ] || sudo -u "$SVC_USER" python3 -m venv "$APP/venv"
sudo -u "$SVC_USER" "$APP/venv/bin/pip" install -q --upgrade pip
sudo -u "$SVC_USER" "$APP/venv/bin/pip" install -q -r "$APP/requirements.txt" -r "$APP/requirements-postgres.txt"

say "4/8 PostgreSQL: vloga $SVC_USER in baza $DBNAME"
"${PSQL[@]}" -tAc "SELECT 1 FROM pg_roles WHERE rolname='$SVC_USER'" | grep -q 1 \
  || "${PSQL[@]}" -c "CREATE ROLE $SVC_USER LOGIN"
"${PSQL[@]}" -tAc "SELECT 1 FROM pg_database WHERE datname='$DBNAME'" | grep -q 1 \
  || "${PSQL[@]}" -c "CREATE DATABASE $DBNAME OWNER $SVC_USER ENCODING 'UTF8' TEMPLATE template0"
"${PSQL[@]}" -c "REVOKE ALL ON DATABASE $DBNAME FROM PUBLIC"
PGDSN="dbname=$DBNAME"
[ -n "${PGHOST:-}" ] && PGDSN="$PGDSN host=$PGHOST"
[ -n "${PGPORT:-}" ] && PGDSN="$PGDSN port=$PGPORT"

say "5/8 config.ini"
if [ ! -f "$APP/config.ini" ]; then
  sed -e "s|^port = .*|port = $PORT|" \
      -e "s|^postgres =.*|postgres = $PGDSN|" \
      -e "s|^data_dir = .*|data_dir = $DATA|" \
      "$APP/config.example.ini" > "$APP/config.ini"
  chown "$SVC_USER:$SVC_USER" "$APP/config.ini"
  chmod 640 "$APP/config.ini"
  echo "   novi $APP/config.ini (vrata $PORT, PostgreSQL $PGDSN, podatki $DATA)"
else
  echo "   $APP/config.ini že obstaja – pustim ga, kot je"
fi

say "6/8 preizkus zagona (ustvari tabele in napolni bazo materialov)"
sudo -u "$SVC_USER" "$APP/venv/bin/python" - "$APP" <<'PY'
import configparser, sys
sys.path.insert(0, sys.argv[1])
import server
cfg = configparser.ConfigParser(); cfg.read(sys.argv[1] + "/config.ini", encoding="utf-8-sig")
for s in ("server", "db", "dwg"):
    cfg.has_section(s) or cfg.add_section(s)
app = server.App(cfg)
print("   baza:", app.db.dialect, "· shema", app.db.schema_version, "·", len(app.repo.materials()), "materialov")
PY

if [ "$SKIP_SYSTEMD" = 1 ]; then
  say "systemd in požarni zid preskočena (SKIP_SYSTEMD=1)"
  exit 0
fi

say "7/8 storitev kosovnice in dnevna kopija baze"
sed -e "s|@APP@|$APP|g" -e "s|@USER@|$SVC_USER|g" "$APP/deploy/ubuntu/kosovnice.service" > /etc/systemd/system/kosovnice.service
sed -e "s|@APP@|$APP|g" -e "s|@USER@|$SVC_USER|g" -e "s|@BACKUP@|$BACKUP|g" -e "s|@DB@|$DBNAME|g" \
    "$APP/deploy/ubuntu/kosovnice-backup.service" > /etc/systemd/system/kosovnice-backup.service
cp "$APP/deploy/ubuntu/kosovnice-backup.timer" /etc/systemd/system/kosovnice-backup.timer
systemctl daemon-reload
systemctl enable --now kosovnice.service kosovnice-backup.timer >/dev/null
systemctl restart kosovnice.service
sleep 3
systemctl is-active --quiet kosovnice || { journalctl -u kosovnice -n 30 --no-pager; die "storitev se ni zagnala"; }

say "8/8 požarni zid"
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow "$PORT/tcp" comment "Kosovnice" >/dev/null && echo "   ufw: vrata $PORT odprta"
else
  echo "   ufw ni vklopljen – nič za narediti"
fi

IP="$(hostname -I | awk '{print $1}')"
say "Kosovnice teče: http://$IP:$PORT"
cat <<EOF
   Prvič se prijavi kot  Admin  (brez gesla) in mu takoj v KOSOVNICE → Administracija nastavi geslo.
   Stanje:      systemctl status kosovnice
   Dnevnik:     journalctl -u kosovnice -f
   Kopije baze: $BACKUP (vsak dan ob 02:15, zadnjih 30)
EOF
