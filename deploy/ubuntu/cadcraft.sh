#!/usr/bin/env bash
# CADCraft (github.com/storytold/cadcraft, MIT / Apache-2.0) opens DWG drawings for SRAKA's engine, which Kosovnice
# uses as the second way of reading a drawing's parts list (Inventor's views and objects flattened). The same
# version as in SRAKA. update.sh and install.sh run this once by themselves; it can also be run by hand:
#
#   sudo bash /opt/kosovnice/deploy/ubuntu/cadcraft.sh
#
# It goes into /opt/cadcraft/bin/cadcraft-cli, where Kosovnice finds it (no restart needed).
set -euo pipefail
VER=0.22.1
URL="https://github.com/storytold/cadcraft/releases/download/v$VER/cadcraft-$VER-linux-x86_64.tar.gz"
SHA=591a1f8041c3142cabd25849e2771823ba9490b6f6a485b18eb8595e5c36cd2b
DEST=/opt/cadcraft
[ "$(id -u)" = 0 ] || { echo "zaženi s sudo:  sudo bash $0" >&2; exit 1; }
if [ -x "$DEST/bin/cadcraft-cli" ] && [ "$(cat "$DEST/VERSION" 2>/dev/null)" = "$VER" ]; then
  echo "  CADCraft $VER je že nameščen"; exit 0
fi
command -v curl >/dev/null || apt-get install -y -qq curl >/dev/null
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
echo "  prenašam CADCraft $VER (~95 MB) …"
curl -fsSL -o "$T/cc.tgz" "$URL"
echo "$SHA  $T/cc.tgz" | sha256sum -c --quiet - || { echo "CADCraft: kontrolna vsota se ne ujema – prenos ni pravi" >&2; exit 1; }
tar -xzf "$T/cc.tgz" -C "$T"
SRC="$T/cadcraft-$VER-linux-x86_64"
mkdir -p "$DEST/bin" "$DEST/doc"
install -m 755 "$SRC/bin/cadcraft-cli" "$DEST/bin/cadcraft-cli"
find "$SRC/share/doc" -maxdepth 2 -type f \( -name 'LICENSE*' -o -name 'NOTICE*' -o -name 'ATTRIBUTION*' \) -exec cp {} "$DEST/doc/" \; 2>/dev/null || true
echo "$VER" > "$DEST/VERSION"
"$DEST/bin/cadcraft-cli" --version >/dev/null 2>&1 || "$DEST/bin/cadcraft-cli" --help >/dev/null 2>&1 \
  || { echo "CADCraft se ne zažene na tem strežniku" >&2; exit 1; }
echo "  CADCraft $VER nameščen v $DEST – Kosovnice bere kosovnico z risbe DWG na dva načina (ODA in pogon SRAKA)"
