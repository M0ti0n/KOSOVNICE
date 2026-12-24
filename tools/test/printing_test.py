"""Printing drawings straight from the server (2.18): Nastavitve → Tiskanje → Tiskalniki (paper format -> CUPS
queue), /api/printers, /api/risbe/print (one PDF per format, copies, media), refusals (no printer for the format,
a printer that is gone, a sheet of another format, a file outside RISBE), no CUPS on the server; screens: the
printer choice in Nastavitve and the '→ printer' buttons on the drawings page.
lp / lpstat are stand-ins (KOS_PRINT_BIN); rsvg-convert is the real one when installed."""
import json
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

BIN = Path(tempfile.mkdtemp(prefix="kos_prn_bin_"))
LOG = BIN / "lp.log"
os.environ["KOS_PRINT_BIN"] = str(BIN)


def script(name, body):
    p = BIN / name
    p.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)


script("lpstat", """case "$1" in
  -e) printf 'KONICA\\nPLOTTER\\nSTARI\\n' ;;
  -p) printf 'printer KONICA is idle.  enabled since Wed 23 Dec 2026\\nprinter PLOTTER is idle.  enabled since Wed 23 Dec 2026\\nprinter STARI disabled since Wed 23 Dec 2026 -\\n' ;;
  -d) printf 'system default destination: KONICA\\n' ;;
esac
""")
script("lp", f"""n=$(ls "{BIN}" | grep -c '^job')
for a; do last="$a"; done
cp "$last" "{BIN}/job$n.pdf"
printf '%s\\n' "$*" >> "{LOG}"
echo "request id is KONICA-$((n + 17)) (1 file(s))"
""")
if not shutil.which("rsvg-convert"):
    script("rsvg-convert", """out=""; while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift 2;; -f) shift 2;; *) shift;; esac; done
printf '%%PDF-1.4 fake' > "$out"
""")

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import suite  # noqa: E402

with suite("Kosovnice – tiskanje risb naravnost na tiskalnik") as (chk, srv):
    try:
        import ezdxf
    except ImportError:
        print("SKIP ezdxf not installed – sheets can't be drawn")
        ezdxf = None
    c = srv.client()

    chk.head("printers on the server")
    code, r = c.get("/api/printers")
    chk.ok("list: 3 queues with their state, default marked", code == 200 and [(q["name"], q["state"], q["ok"]) for q in r["printers"]] ==
           [("KONICA", "pripravljen", True), ("PLOTTER", "pripravljen", True), ("STARI", "izklopljen", False)] and r["printers"][0]["default"], r)
    _, comp = c.get("/api/company")
    chk.ok("settings: no printers chosen yet (browser printing)", comp["drawings"]["printers"] == {"A4": "", "A3": "", "A2": "", "A1": "", "A0": ""}, comp["drawings"].get("printers"))
    comp["drawings"]["printers"] = {"A4": "KONICA", "A3": "KONICA", "A2": "PLOTTER", "A1": "PLOTTER", "A0": "bad name; rm -rf"}
    if ezdxf:
        root = srv.tmp / "NAR"
        rd = root / "N26-0901 Test" / "RISBE"
        rd.mkdir(parents=True)
        comp["drawings"]["root"] = str(root)
        comp["drawings"].update(inventor_only=False, other=True)   # model-space drawings, A2 too

        def model_dxf(path, x1, y1, fmt):
            doc = ezdxf.new("R2000")
            msp = doc.modelspace()
            for a, b in (((0, 0), (x1, 0)), ((x1, 0), (x1, y1)), ((x1, y1), (0, y1)), ((0, y1), (0, 0))):
                msp.add_line(a, b)
            msp.add_circle((x1 / 2, y1 / 2), y1 / 5)
            blk = doc.blocks.new("GLAVA")
            blk.add_attdef("FORMAT", (0, 0), dxfattribs={"height": 2.5})
            msp.add_blockref("GLAVA", (x1 * 0.7, 5)).add_auto_attribs({"FORMAT": fmt})
            doc.saveas(path)

        model_dxf(rd / "Z-1.dxf", 2090, 1475, "A3")
        model_dxf(rd / "Z-2.dxf", 4180, 2950, "A3")
        model_dxf(rd / "Z-3.dxf", 420, 594, "A4")
        model_dxf(rd / "Z-4.dxf", 1184, 836, "A2")
    code, comp2 = c.put("/api/company", comp)
    chk.ok("format -> printer saved, a name that is no queue name dropped", code == 200 and comp2["drawings"]["printers"] ==
           {"A4": "KONICA", "A3": "KONICA", "A2": "PLOTTER", "A1": "PLOTTER", "A0": ""}, comp2.get("drawings"))

    if ezdxf:
        chk.head("printing")
        for f in ("Z-1.dxf", "Z-2.dxf", "Z-3.dxf", "Z-4.dxf"):
            c.get(f"/api/risbe/sheet?number=N26-0901&file={f}")
        code, r = c.post("/api/risbe/print", {"number": "N26-0901", "paper": "A3", "copies": 2,
                                              "items": [{"file": "Z-1.dxf", "sheet": 0}, {"file": "Z-2.dxf", "sheet": 0}]})
        chk.ok("two A3 sheets -> KONICA, job id back", code == 200 and r == {"queue": "KONICA", "job": "KONICA-17", "pages": 2}, (code, r))
        log = LOG.read_text(encoding="utf-8").splitlines() if LOG.exists() else []
        chk.ok("lp: queue, 2 copies collated, media A3, no scaling, title", log and log[-1].startswith("-d KONICA -n 2 -o collate=true -o media=A3 -o print-scaling=none -t N26-0901 A3 "), log)
        pdf = BIN / "job0.pdf"
        chk.ok("one PDF for the job", pdf.exists() and pdf.read_bytes()[:5] == b"%PDF-", pdf)
        try:
            from pypdf import PdfReader
            pages = PdfReader(str(pdf)).pages
            if shutil.which("rsvg-convert", path=os.environ.get("PATH")):
                mm = [(round(float(p.mediabox.width) / 72 * 25.4), round(float(p.mediabox.height) / 72 * 25.4)) for p in pages]
                chk.ok("PDF: 2 pages, A3 landscape each", mm == [(420, 297), (420, 297)], mm)
        except ImportError:
            print("SKIP pypdf not installed – pages not counted")
        for cp, want in (("abc", 1), ("3.0", 3), (99, 20), (-4, 1), (None, 1)):
            code, r = c.post("/api/risbe/print", {"number": "N26-0901", "paper": "A3", "copies": cp, "items": [{"file": "Z-1.dxf", "sheet": 0}]})
            chk.ok(f"copies {cp!r} -> {want}", code == 200 and f"-n {want} " in LOG.read_text(encoding="utf-8").splitlines()[-1], (code, r))
        code, r = c.post("/api/risbe/print", {"number": "N26-0901", "paper": "A3", "items": [{"file": "Z-1.dxf", "sheet": "x"}]})
        chk.ok("a sheet that is not a number refused, not a crash", code == 400, (code, r))
        code, r = c.post("/api/risbe/print", {"number": "N26-0901", "paper": "A2", "items": [{"file": "Z-4.dxf", "sheet": 0}]})
        chk.ok("A2 -> PLOTTER", code == 200 and r["queue"] == "PLOTTER" and "-d PLOTTER -n 1" in LOG.read_text(encoding="utf-8").splitlines()[-1], (code, r))
        code, r = c.post("/api/risbe/print", {"number": "N26-0901", "paper": "A4", "items": [{"file": "Z-1.dxf", "sheet": 0}]})
        chk.ok("a sheet of another format refused", code == 400 and "ni formata A4" in str(r), (code, r))
        code, r = c.post("/api/risbe/print", {"number": "N26-0901", "paper": "A0", "items": [{"file": "Z-1.dxf", "sheet": 0}]})
        chk.ok("no printer for the format: refused, says where to set it", code == 400 and "Nastavitve → Tiskanje → Tiskalniki" in str(r), (code, r))
        code, r = c.post("/api/risbe/print", {"number": "N26-0901", "paper": "A3", "items": [{"file": "../../etc/passwd", "sheet": 0}]})
        chk.ok("file outside RISBE refused", code == 400, (code, r))
        code, r = c.post("/api/risbe/print", {"number": "N26-0901", "paper": "A3", "items": []})
        chk.ok("nothing to print refused", code == 400, (code, r))
        comp2["drawings"]["printers"]["A3"] = "STAREGA-NI"
        c.put("/api/company", comp2)
        code, r = c.post("/api/risbe/print", {"number": "N26-0901", "paper": "A3", "items": [{"file": "Z-1.dxf", "sheet": 0}]})
        chk.ok("a printer that is no longer on the server: refused", code == 400 and "STAREGA-NI" in str(r), (code, r))
        comp2["drawings"]["printers"]["A3"] = "KONICA"
        c.put("/api/company", comp2)

        chk.head("screens")
        from playwright.sync_api import sync_playwright
        errs = []
        with sync_playwright() as pw:
            br = pw.chromium.launch(); pg = br.new_page(viewport={"width": 1500, "height": 850})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(srv.base + "/#/nastavitve"); pg.wait_for_timeout(1200)
            pg.click('.ns-nav a[data-sec="tisk"]'); pg.wait_for_timeout(1200)
            sel = pg.locator('[data-prn="A3"]')
            chk.ok("Nastavitve → Tiskanje: a printer for each format, A3 = KONICA", sel.count() == 1 and pg.input_value('[data-prn="A3"]') == "KONICA"
                   and pg.input_value('[data-prn="A0"]') == "" and "STARI – izklopljen" in pg.text_content("#t_prn"), pg.text_content("#t_prn") if pg.locator("#t_prn").count() else "")
            pg.goto(srv.base + "/"); pg.wait_for_timeout(600)
            job = {"id": None, "number": "N26-0901", "label": "test", "customer": "",
                   "drawings": [{"drawing_no": d, "name": ""} for d in ("Z-1", "Z-2", "Z-3", "Z-4")], "at": 0}
            pg.evaluate("j => localStorage.setItem('kos_risbe', JSON.stringify(j))", job)
            pg.goto(srv.base + "/#/tisk/risbe"); pg.wait_for_timeout(1500)
            for _ in range(40):
                if "za tisk" in (pg.text_content("#rs_state") or ""):
                    break
                pg.wait_for_timeout(500)
            btns = pg.text_content("#rs_btns") or ""
            chk.ok("drawings page: 'Natisni A3 ležeče (2) → KONICA' and 'Natisni A2 … → PLOTTER'", "→ KONICA" in btns and "→ PLOTTER" in btns and "(2)" in btns, btns)
            n0 = len(LOG.read_text(encoding="utf-8").splitlines())
            pg.click('[data-sp^="A3"]'); pg.wait_for_timeout(2500)
            lines = LOG.read_text(encoding="utf-8").splitlines()
            chk.ok("clicking it sends the A3 job to KONICA (no print window)", len(lines) == n0 + 1 and lines[-1].startswith("-d KONICA") and "media=A3" in lines[-1], lines[-1:])
            chk.ok("message says where it went", "Poslano na KONICA" in (pg.text_content("#toast") or ""), "")
            pg.screenshot(path=str(Path(__file__).resolve().parents[2] / "test_screens" / "printing_page.png"))
            chk.ok("the browser button stays beside it", pg.locator('[data-rp^="A3"]').count() == 1)
            br.close()
        chk.ok("no JS errors", not errs, errs)

    chk.head("no CUPS on the server")
    for f in ("lpstat", "lp"):
        (BIN / f).unlink()
    if not shutil.which("lpstat"):
        code, r = c.get("/api/printers")
        chk.ok("printer list says how to install it", code == 200 and r["printers"] == [] and "printers.sh" in r["error"], r)
    else:
        print("SKIP this computer has CUPS – the 'no CUPS' message is not checked")
