#!/usr/bin/env bash
# HTTPS for Kosovnice (no "Not secure" bar; Edge can install it as an app): Caddy in front of Kosovnice with the
# server's own certificate authority (CA) – the same Caddy and CA as GNEZDO's https.sh, so PCs that already
# trust GNEZDO's certificate need nothing more.
#
#   https://<server name>:8443  and  https://<server address>:8443   ->  Kosovnice
#   http://<server>:8080 keeps working.
#
#   sudo bash /opt/kosovnice/deploy/ubuntu/https.sh                    (asks; Enter = the server's name and address)
#   sudo HTTPS_NAMES="nc-server 192.168.1.10" HTTPS_PORT=8443 bash /opt/kosovnice/deploy/ubuntu/https.sh
#
# Kosovnice's part lives in /etc/caddy/kosovnice.caddy, pulled in by one "import" line in /etc/caddy/Caddyfile.
# If GNEZDO's https.sh is run again later (it writes the whole Caddyfile anew), run this script again too.
set -euo pipefail

APP=/opt/kosovnice
CADDYFILE="${CADDYFILE:-/etc/caddy/Caddyfile}"
SITE="${SITE:-/etc/caddy/kosovnice.caddy}"
CA_SRC=/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt
CA_WEB=/var/www/kosovnice-ca
HTTPS_PORT="${HTTPS_PORT:-8443}"
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[31mNAPAKA: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "zaženi s sudo:  sudo bash $0"
PORT="$(sed -n '/^\[server\]/,/^\[/{s/^[[:space:]]*port[[:space:]]*=[[:space:]]*\([0-9]*\).*/\1/p}' "$APP/config.ini" 2>/dev/null | head -1)"
PORT="${PORT:-8080}"
DEF="$(hostname) $(hostname -I | awk '{print $1}')"
NAMES="${HTTPS_NAMES:-}"
if [ -z "$NAMES" ]; then
  read -rp "Imena in naslovi strežnika za https, s presledkom [$DEF]: " NAMES || true
  NAMES="${NAMES:-$DEF}"
fi
SITES="$(for n in $NAMES; do printf 'https://%s:%s, ' "$n" "$HTTPS_PORT"; done | sed 's/, $//')"
FIRST="${NAMES%% *}"

say "1/3 Caddy"
if ! command -v caddy >/dev/null; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq caddy curl >/dev/null
fi
mkdir -p "$(dirname "$CADDYFILE")"

say "2/3 nastavitve"
cat > "$SITE" <<CADDY
# Kosovnice over HTTPS (deploy/ubuntu/https.sh) – certificate from the server's own CA, as GNEZDO
$SITES {
	tls internal
	reverse_proxy 127.0.0.1:$PORT
}
CADDY
if [ ! -s "$CADDYFILE" ] || ! grep -q "local_certs" "$CADDYFILE"; then
  # no GNEZDO HTTPS on this server yet: a Caddyfile of our own, which also hands out the CA certificate on http
  [ -f "$CADDYFILE" ] && [ ! -f "$CADDYFILE.orig" ] && cp "$CADDYFILE" "$CADDYFILE.orig"
  HTTP_SITES="$(for n in $NAMES; do printf 'http://%s, ' "$n"; done | sed 's/, $//')"
  cat > "$CADDYFILE" <<CADDY
# Caddy for Kosovnice (deploy/ubuntu/https.sh). GNEZDO's https.sh may replace this file – then run this script again.
{
	# certificates from the server's own CA (office network, no internet needed)
	local_certs
}

# plain http: the CA certificate for the PCs
$HTTP_SITES {
	handle /ca.crt {
		root * $CA_WEB
		file_server
	}
	handle {
		redir https://{host}:$HTTPS_PORT{uri}
	}
}
CADDY
  OWN=1
else
  OWN=0
fi
grep -qxF "import $SITE" "$CADDYFILE" || printf '\n# Kosovnice (deploy/ubuntu/https.sh)\nimport %s\n' "$SITE" >> "$CADDYFILE"
caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1 || { caddy validate --config "$CADDYFILE" --adapter caddyfile; die "nastavitve Caddy niso veljavne"; }
systemctl enable --now caddy >/dev/null 2>&1 || true
systemctl reload caddy || systemctl restart caddy

say "3/3 certifikat in požarni zid"
for _ in $(seq 1 20); do [ -f "$CA_SRC" ] && break; sleep 1; done
mkdir -p "$CA_WEB"
[ -f "$CA_SRC" ] && cp "$CA_SRC" "$CA_WEB/ca.crt" && chmod 644 "$CA_WEB/ca.crt"
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow "$HTTPS_PORT/tcp" comment "Kosovnice HTTPS" >/dev/null
  [ "$OWN" = 1 ] && ufw allow 80/tcp comment "Caddy (CA certificate)" >/dev/null
  echo "   ufw: vrata $HTTPS_PORT odprta"
fi
sleep 2
if curl -fs --cacert "$CA_SRC" --resolve "$FIRST:$HTTPS_PORT:127.0.0.1" "https://$FIRST:$HTTPS_PORT/api/auth/state" >/dev/null 2>&1 \
   || curl -fsk "https://127.0.0.1:$HTTPS_PORT/api/auth/state" >/dev/null 2>&1; then
  echo "   https deluje"
else
  echo "   https se še ne odziva – preveri: journalctl -u caddy -n 30"
fi

say "Kosovnice: https://$FIRST:$HTTPS_PORT"
if [ "$OWN" = 1 ]; then
  cat <<EOF
   Vsak računalnik mora certifikat strežnika enkrat sprejeti (PowerShell na računalniku, kot navaden uporabnik):
     Invoke-WebRequest http://$FIRST/ca.crt -OutFile \$env:TEMP\\streznik-ca.crt; Import-Certificate -FilePath \$env:TEMP\\streznik-ca.crt -CertStoreLocation Cert:\\CurrentUser\\Root
   Nato Edge povsem zapri (Get-Process msedge | Stop-Process -Force) in odpri https://$FIRST:$HTTPS_PORT
EOF
else
  echo "   Računalniki, ki že zaupajo certifikatu GNEZDA, ne potrebujejo nič novega (isti certifikat strežnika)."
fi
echo "   Kot aplikacija: Edge ⋯ → Aplikacije → Namesti to spletno mesto kot aplikacijo."
