#!/usr/bin/env bash
# Install (or update) SRAKA on the Ubuntu server, for reading the parts list of DWG drawings – Inventor's too.
# SRAKA (github.com/M0ti0n/SRAKA) turns a DWG into a plain DXF: Inventor's own objects and blocks are flattened, so
# the parts list and the title block read better than from ODA File Converter. Kosovnice finds it by itself
# (/usr/bin/sraka); ODA stays for the rest (printing drawings, laser parts from DWG).
#
#   sudo bash /opt/kosovnice/deploy/ubuntu/sraka.sh            the newest release
#   sudo bash /opt/kosovnice/deploy/ubuntu/sraka.sh 0.2.3      that version
set -euo pipefail
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[31mNAPAKA: %s\033[0m\n' "$*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || die "zaženi s sudo:  sudo bash $0"
command -v curl >/dev/null || apt-get install -y -qq curl >/dev/null

WANT="${1:-}"
# the newest release with a .deb, pre-releases too (GitHub's "latest" leaves those out)
if [ -n "$WANT" ]; then
  API="https://api.github.com/repos/M0ti0n/SRAKA/releases/tags/v${WANT#v}"
else
  API="https://api.github.com/repos/M0ti0n/SRAKA/releases?per_page=20"
fi
say "iščem SRAKA ${WANT:-(najnovejša)}"
JSON="$(curl -fsSL "$API")" || die "GitHub ni odgovoril (je strežnik povezan v internet? je različica ${WANT:-?} izdana?)"
URL="$(printf '%s' "$JSON" | grep -o '"browser_download_url": *"[^"]*_amd64\.deb"' | head -1 | sed 's/.*"\(https[^"]*\)"/\1/')"
[ -n "$URL" ] || die "v izdaji ni paketa .deb"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
say "prenašam $(basename "$URL")"
curl -fsSL -o "$T/sraka.deb" "$URL" || die "prenos ni uspel"
say "nameščam"
chmod 755 "$T"; chmod 644 "$T/sraka.deb"
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$T/sraka.deb" >/dev/null || die "namestitev ni uspela"
say "SRAKA $(dpkg-query -W -f='${Version}' sraka) nameščena"
echo "   Kosovnice jo najde sama – v KOSOVNICE → O programu piše »Uvoz DWG: … s SRAKA«."
echo "   Ponovni zagon Kosovnice ni potreben."
