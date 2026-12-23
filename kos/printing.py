"""Printing an order's drawings straight from the server (no print window in the browser).

Each paper format goes to its own printer (Nastavitve → Tiskanje → Tiskalniki: A4/A3 → the copier, A2/A1 → the
plotter). The printers are CUPS queues on the server (deploy/ubuntu/printers.sh adds network printers without a
driver – IPP Everywhere). The drawn sheets (SVG, from the sheet cache) become one PDF per job (rsvg-convert) that
goes to the queue with lp.

KOS_PRINT_BIN (tests): a folder searched first for lp / lpstat / rsvg-convert.
"""
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

PAPERS = ("A4", "A3", "A2", "A1", "A0")
QUEUE_RX = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")


class PrintError(Exception):
    pass


def _path():
    extra = os.environ.get("KOS_PRINT_BIN")
    return (extra + os.pathsep if extra else "") + os.environ.get("PATH", "")


def _which(cmd):
    return shutil.which(cmd, path=_path())


def _run(args, timeout=60):
    env = dict(os.environ, PATH=_path(), LC_ALL="C", LANG="C")
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env)


def queues():
    """The server's printers: [{"name", "state", "ok", "default"}]. PrintError when CUPS is not installed."""
    lpstat = _which("lpstat")
    if not lpstat:
        raise PrintError("Na strežniku ni tiskanja (CUPS). Zaženi:  sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh")
    try:
        names = [n.strip() for n in _run([lpstat, "-e"], 15).stdout.splitlines() if n.strip()]
        states = _run([lpstat, "-p"], 15).stdout
        dflt = _run([lpstat, "-d"], 15).stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        raise PrintError(f"Tiskalnikov ni bilo mogoče prebrati ({type(e).__name__}).")
    m = re.search(r"destination:\s*(\S+)", dflt)
    out = []
    for n in names:
        if not QUEUE_RX.match(n):
            continue
        line = next((ln for ln in states.splitlines() if ln.startswith(f"printer {n} ")), "")
        ok = bool(line) and "disabled" not in line
        state = "pripravljen" if " idle" in line else "tiska" if "printing" in line else "izklopljen" if "disabled" in line else "?"
        out.append({"name": n, "state": state, "ok": ok, "default": bool(m and m.group(1) == n)})
    return out


def to_pdf(svgs, out):
    """SVG pages -> one PDF, each page in its own size."""
    rsvg = _which("rsvg-convert")
    if not rsvg:
        raise PrintError("Za tiskanje na strežniku manjka rsvg-convert. Zaženi:  sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh")
    r = _run([rsvg, "-f", "pdf", "-o", str(out), *map(str, svgs)], 600)
    if r.returncode or not Path(out).exists():
        raise PrintError(f"PDF za tisk ni nastal: {(r.stderr or r.stdout).strip()[:200]}")


def print_svgs(svgs, paper, queue, copies=1, title="Kosovnice"):
    """Send the sheets to a printer. -> the CUPS job id"""
    if paper not in PAPERS:
        raise PrintError(f"Neznan format {paper}.")
    if not svgs:
        raise PrintError("Ni listov za tisk.")
    names = {q["name"] for q in queues()}
    if not QUEUE_RX.match(queue or "") or queue not in names:
        raise PrintError(f"Tiskalnika »{queue}« na strežniku ni (Nastavitve → Tiskanje → Tiskalniki).")
    lp = _which("lp")
    if not lp:
        raise PrintError("Na strežniku ni ukaza lp (CUPS). Zaženi:  sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh")
    copies = max(1, min(20, int(copies or 1)))
    title = re.sub(r"[^\w .\-/]", "", str(title or "Kosovnice"))[:60] or "Kosovnice"
    with tempfile.TemporaryDirectory(prefix="kos_tisk_") as d:
        files = []
        for i, svg in enumerate(svgs):
            f = Path(d) / f"{i:03d}.svg"
            f.write_text(svg, encoding="utf-8")
            files.append(f)
        pdf = Path(d) / "tisk.pdf"
        to_pdf(files, pdf)
        # the sheet is already drawn to the paper size: no further scaling by the printer
        r = _run([lp, "-d", queue, "-n", str(copies), "-o", "collate=true", "-o", f"media={paper}",
                  "-o", "print-scaling=none", "-t", title, str(pdf)], 120)
    if r.returncode:
        raise PrintError(f"Tiskalnik {queue} ni sprejel posla: {(r.stderr or r.stdout).strip()[:200]}")
    m = re.search(r"request id is (\S+)", r.stdout)
    return m.group(1) if m else ""
