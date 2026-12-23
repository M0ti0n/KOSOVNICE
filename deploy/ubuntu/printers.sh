#!/usr/bin/env bash
# Printers for Kosovnice: an order's drawings go straight from the server to the printer of their format
# (Nastavitve → Tiskanje → Tiskalniki). Network printers are added without a driver (IPP Everywhere / AirPrint),
# which office copiers and newer plotters understand.
#
#   sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh                         install CUPS, list the printers
#   sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh KONICA 192.168.1.50     add a printer by its address
#   sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh PLOTTER 192.168.1.51
#   sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh --remove PLOTTER
#   sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh --test KONICA           one test page (A4)
#
# The name is what Kosovnice shows (letters, digits, - _ .). Then in Kosovnice: Nastavitve → Tiskanje →
# Tiskalniki: A4, A3 → KONICA, A2, A1 → PLOTTER.
set -euo pipefail
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
die() { printf '\n\033[31mNAPAKA: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "zaženi s sudo:  sudo bash $0 $*"

need=()
command -v lpadmin >/dev/null 2>&1 || need+=(cups)
command -v lp >/dev/null 2>&1 || need+=(cups-client)
command -v rsvg-convert >/dev/null 2>&1 || need+=(librsvg2-bin)
command -v ipptool >/dev/null 2>&1 || need+=(cups-ipp-utils)
if [ ${#need[@]} -gt 0 ]; then
  say "Nameščam: ${need[*]}"
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${need[@]}" >/dev/null
fi
systemctl enable --now cups >/dev/null 2>&1 || true

case "${1:-}" in
  "")
    ;;
  --remove)
    [ -n "${2:-}" ] || die "katerega? printers.sh --remove IME"
    lpadmin -x "$2" && say "Tiskalnik $2 odstranjen."
    ;;
  --test)
    [ -n "${2:-}" ] || die "katerega? printers.sh --test IME"
    t="$(mktemp --suffix=.svg)"
    cat >"$t" <<'SVG'
<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 210 297">
<rect x="10" y="10" width="190" height="277" fill="none" stroke="black" stroke-width="0.5"/>
<text x="20" y="40" font-size="10" font-family="sans-serif">Kosovnice – poskusni izpis</text>
<text x="20" y="55" font-size="5" font-family="sans-serif">Okvir je 10 mm od roba lista A4.</text></svg>
SVG
    rsvg-convert -f pdf -o "${t%.svg}.pdf" "$t"
    lp -d "$2" -o media=A4 -o print-scaling=none -t "Kosovnice test" "${t%.svg}.pdf"
    rm -f "$t" "${t%.svg}.pdf"
    ;;
  *)
    name="$1"; addr="${2:-}"
    [[ "$name" =~ ^[A-Za-z0-9_.-]{1,64}$ ]] || die "ime tiskalnika: črke, številke, - _ . (npr. KONICA)"
    [ -n "$addr" ] || die "manjka naslov: printers.sh $name 192.168.1.50"
    uri=""
    for u in "ipp://$addr/ipp/print" "ipp://$addr/ipp" "ipp://$addr:631/ipp/print" "ipps://$addr/ipp/print"; do
      if timeout 20 ipptool -q -T 10 "$u" get-printer-attributes.test >/dev/null 2>&1; then uri="$u"; break; fi
    done
    [ -n "$uri" ] || die "tiskalnik na $addr se ne oglasi po IPP. Preveri naslov in da je na tiskalniku vklopljen IPP / AirPrint."
    say "Dodajam $name ($uri)"
    lpadmin -p "$name" -E -v "$uri" -m everywhere -D "$name" -o printer-error-policy=retry-job \
      || die "tiskalnik se oglasi, a ne zna tiskati brez gonilnika (IPP Everywhere / AirPrint). Vklopi AirPrint na tiskalniku ali dodaj njegov gonilnik (PPD) v CUPS."
    cupsenable "$name"; cupsaccept "$name"
    ;;
esac

say "Tiskalniki na strežniku"
lpstat -p 2>/dev/null || echo "(še ni nobenega – dodaj:  sudo bash $0 IME NASLOV)"
echo
echo "V Kosovnicah: Nastavitve → Tiskanje → Tiskalniki – izberi tiskalnik za vsak format."
