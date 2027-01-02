"""Import: choose the columns (Uvoz → »Vzemi iz uvoza«).

The workflow it is for: first the drawing's BOM (positions, names, materials, pieces – accurate on the drawing), then
the laser DXF files of the same drawing, taking only their accurate sizes. The DXF files can't then change the pieces
or add positions when a file was put into the wrong folder or has a wrong count in its name – those are pointed out
(»preveri«) instead. The other way round too: DXF first, then the drawing's names, materials and pieces onto them.

Checked on screen in an artikel: the drawing's table without sizes (Mere, Korekcija unticked) → lines without sizes;
the DXF import with only »mere in korekcijo« → sizes into the same positions, pieces and materials stay, a
different count in a file name marked »preveri«, a file of a position not in the list not added; the choices are
remembered; Dopolni po pozicijah with Naziv in material + Kos ticked over DXF rows → the drawing's material and pieces,
the DXF sizes stay, a replaced material marked; nothing ticked → as before (only new positions, differences marked)."""
import os
import tempfile
from pathlib import Path

from harness import suite, xlsx


def rect_dxf(w, h):
    """One closed rectangle w × h mm (a laser part)."""
    pts = [(0, 0), (w, 0), (w, h), (0, h), (0, 0)]
    out = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1015", "9", "$INSUNITS", "70", "4", "0", "ENDSEC",
           "0", "SECTION", "2", "ENTITIES"]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        out += ["0", "LINE", "8", "0", "10", f"{x1}", "20", f"{y1}", "30", "0", "11", f"{x2}", "21", f"{y2}", "31", "0"]
    out += ["0", "ENDSEC", "0", "EOF"]
    return ("\r\n".join(out) + "\r\n").encode("ascii")


with suite("Kosovnice – uvoz: izbira stolpcev", signin=True) as (chk, srv):
    a = srv.client("Admin")
    tmp = Path(tempfile.mkdtemp(prefix="kos_cols_"))
    bom = tmp / "IC-100-01.xlsx"
    bom.write_bytes(xlsx([["Pos", "Benennung", "Werkstoff", "Menge", "Länge", "Breite"],
                          ["1", "PL 5", "S235", "2", "999", "111"],
                          ["2", "PL 8", "S235", "4", "888", "222"],
                          ["3", "PL 5", "S235", "1", "777", "333"]]))
    dxf = tmp / "PL 5"
    dxf.mkdir()
    (dxf / "IC-100-01_P1_2KOS.dxf").write_bytes(rect_dxf(300, 120))     # right
    (dxf / "IC-100-01_P2_5KOS.dxf").write_bytes(rect_dxf(250, 100))     # pieces wrong in the name (drawing: 4)
    (dxf / "IC-100-01_P3_1KOS.dxf").write_bytes(rect_dxf(200, 80))      # right
    (dxf / "IC-100-01_P7_1KOS.dxf").write_bytes(rect_dxf(50, 50))       # a position the drawing doesn't have

    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        p = br.new_page(viewport={"width": 1600, "height": 950})
        p.on("pageerror", lambda e: errs.append(str(e)))
        p.goto(srv.base + "/")
        p.wait_for_timeout(800)
        p.fill("#si_name", "Admin")
        p.click(".si-go")
        p.wait_for_timeout(1200)
        rows = lambda: p.evaluate("ED.lines.filter((l) => l.material || l.naziv).map((l) => [l.pos, l.material ? l.material.name : l.naziv, Number(l.qty), l.length ?? null, l.width ?? null, l.flag || '', l.note || ''])")

        chk.head("1. the drawing's BOM without sizes")
        p.goto(srv.base + "/#/artikel/new")
        p.wait_for_timeout(1200)
        p.fill("#h_drawing", "IC-100-01")
        p.set_input_files("#a_imp [data-file]", str(bom))
        p.wait_for_timeout(2500)
        chk.ok("a new kosovnica: »Vzemi iz uvoza« with Naziv in material always on", p.locator('[data-col="naziv"]').is_disabled()
               and p.locator('[data-col="naziv"]').is_checked() and p.locator('[data-col="new"]').count() == 0)
        p.uncheck('[data-col="dims"]')
        p.wait_for_timeout(300)
        p.uncheck('[data-col="corr"]')
        p.wait_for_timeout(300)
        p.click("#ri_ok")
        p.wait_for_timeout(800)
        r = rows()
        chk.ok("positions, materials and pieces taken, sizes left empty", [x[:5] for x in r] == [["1", "PL 5", 2, None, None], ["2", "PL 8", 4, None, None], ["3", "PL 5", 1, None, None]], r)

        chk.head("2. the laser DXF files: only their sizes")
        p.set_input_files("#a_imp [data-file]", [str(f) for f in sorted(dxf.iterdir())])
        p.wait_for_timeout(3500)
        chk.ok("DXF review: »Vzemi iz DXF« with sizes, pieces, new positions", p.locator("#pi_dims").count() == 1 and p.locator("#pi_new").count() == 1)
        p.uncheck("#pi_qty")
        p.wait_for_timeout(300)
        p.uncheck("#pi_new")
        p.wait_for_timeout(500)
        t = p.text_content("#rpane") if p.locator("#rpane").count() else p.text_content("body")
        if os.environ.get("KOS_SHOTS"):
            p.screenshot(path="/tmp/ic_dxf.png")
        chk.ok("review: P7 'ne doda' (not in the list), P2 'kosovnica ima 4 kos, datoteka 5 – označi »preveri«'", "ne doda" in t and "kosovnica ima 4 kos, datoteka 5 – označi »preveri«" in t, t[:800])
        p.click("#pi_ok")
        p.wait_for_timeout(1200)
        r = rows()
        byp = {x[0]: x for x in r}
        chk.ok("sizes from the DXF into the same positions (300 × 120, 250 × 100, 200 × 80)",
               (byp["1"][3], byp["1"][4], byp["2"][3], byp["2"][4], byp["3"][3], byp["3"][4]) == (300, 120, 250, 100, 200, 80), r)
        chk.ok("pieces and materials from the drawing stay (2, 4, 1 · PL 5, PL 8, PL 5)", [(x[1], x[2]) for x in r] == [("PL 5", 2), ("PL 8", 4), ("PL 5", 1)], r)
        chk.ok("P2: the different count in the file name marked »preveri«", byp["2"][5] == "ambiguous" and "DXF 5 kos, kosovnica 4 kos" in byp["2"][6], byp["2"])
        chk.ok("P7 (not on the drawing) not added", "7" not in byp, list(byp))
        chk.ok("P1 and P3 not marked", byp["1"][5] == "" and byp["3"][5] == "", (byp["1"], byp["3"]))
        p.keyboard.press("Control+s")
        p.wait_for_timeout(1500)

        chk.head("the choices are remembered")
        p.set_input_files("#a_imp [data-file]", [str(dxf / "IC-100-01_P1_2KOS.dxf")])
        p.wait_for_timeout(2000)
        chk.ok("DXF: pieces and new positions still unticked next time", not p.is_checked("#pi_qty") and not p.is_checked("#pi_new") and p.is_checked("#pi_dims"))
        p.click("#ri_drop")
        p.wait_for_timeout(500)

        chk.head("3. the other way: DXF first, then the drawing's names and pieces")
        p.goto(srv.base + "/#/artikel/new")
        p.wait_for_timeout(1200)
        p.fill("#h_drawing", "IC-100-01X")
        for f in dxf.iterdir():
            f.rename(f.with_name(f.name.replace("IC-100-01_", "IC-100-01X_")))
        p.set_input_files("#a_imp [data-file]", [str(f) for f in sorted(dxf.iterdir())])
        p.wait_for_timeout(3500)
        p.check("#pi_qty")
        p.check("#pi_new")
        p.wait_for_timeout(300)
        p.fill("#pi_t", "5")          # a test upload has no folder (PL 5) – the thickness typed for all
        p.locator("#pi_t").dispatch_event("change")
        p.wait_for_timeout(500)
        p.click("#pi_ok")
        p.wait_for_timeout(1200)
        r = rows()
        chk.ok("DXF rows: PL 5 from the folder, pieces from the names, four positions", [(x[0], x[1], x[2]) for x in r] == [("1", "PL 5", 2), ("2", "PL 5", 5), ("3", "PL 5", 1), ("7", "PL 5", 1)], r)
        bom2 = tmp / "IC-100-01X.xlsx"
        bom2.write_bytes(bom.read_bytes())
        p.set_input_files("#a_imp [data-file]", str(bom2))
        p.wait_for_timeout(2500)
        chk.ok("the kosovnica has rows: Dopolni po pozicijah with 'dodaj nove pozicije'", p.locator('[data-col="new"]').count() == 1 and p.locator('[data-imode="merge"].on').count() == 1)
        for k in ("naziv", "qty"):
            p.check(f'[data-col="{k}"]')
            p.wait_for_timeout(300)
        for k in ("dims", "corr", "note"):
            p.uncheck(f'[data-col="{k}"]')
            p.wait_for_timeout(200)
        t = p.text_content("body")
        if os.environ.get("KOS_SHOTS"):
            p.screenshot(path="/tmp/ic_merge.png")
        chk.ok("review: P2 'zamenja material' PL 5 → PL 8, 'kos 5 → 4'", "zamenja material" in t and "kos 5 → 4" in t, t[t.find("Na risbi"):][:900])
        p.click("#ri_ok")
        p.wait_for_timeout(1000)
        r = rows()
        byp = {x[0]: x for x in r}
        chk.ok("the drawing's material and pieces taken (P2: PL 8, 4 pieces)", (byp["2"][1], byp["2"][2]) == ("PL 8", 4), byp["2"])
        chk.ok("the DXF sizes stay (P1 300 × 120, P2 250 × 100)", (byp["1"][3], byp["1"][4], byp["2"][3], byp["2"][4]) == (300, 120, 250, 100), r)
        chk.ok("the replaced material is marked »preveri« (uvoz: prej PL 5)", byp["2"][5] == "ambiguous" and "prej PL 5" in byp["2"][6], byp["2"])
        chk.ok("P7 (a DXF position not on the drawing) stays – the drawing import deletes nothing", "7" in byp, list(byp))
        p.keyboard.press("Control+s")
        p.wait_for_timeout(1200)

        chk.head("4. nothing ticked: as before")
        for k in ("naziv", "qty"):
            p.set_input_files("#a_imp [data-file]", str(bom2)) if k == "naziv" else None
            p.wait_for_timeout(2500 if k == "naziv" else 0)
            p.uncheck(f'[data-col="{k}"]')
            p.wait_for_timeout(300)
        t = p.text_content("body")
        chk.ok("with nothing ticked the rows only say 'že v kosovnici' / 'količina?', nothing is overwritten",
               "posodobi" not in t and "zamenja material" not in t, t[t.find("Na risbi"):][:600])
        p.click("#ri_drop")
        br.close()
    chk.ok("no script errors", not errs, errs)
