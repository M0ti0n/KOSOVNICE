"""A drawing's parts list read two ways: "kos" (a DWG through ODA File Converter, a DXF directly, then KOS's reader)
and "sraka" (SRAKA's engine, kos/sraka_engine.py, flattens the drawing first; a DWG needs CADCraft). The better
reading is used (a parts list found, more rows; the same = SRAKA's), the review says which and what the other gave,
and can switch (remap with way), which stays when a column is changed.

Made-up drawings only. With CADCraft here (/opt/cadcraft, or CADCRAFT_CLI) and KOS_TEST_DWG=<a DWG>, the real DWG
is read through the engine too."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import dxf_table, suite, upload  # noqa: E402
from kos import imports  # noqa: E402

TABLE = dxf_table([["Poz", "Naziv", "Št.kos", "Material"], ["1", "Pl. 10x120x300", "2", "S235"], ["2", "Cev 40x20x2 x630", "1", "S235"],
                   ["3", "Pl. 5x50x60", "4", "S235"]])

with suite("Kosovnice – kosovnica z risbe na dva načina (ODA / pogon SRAKA)", signin=True) as (chk, srv):
    try:
        import ezdxf  # noqa: F401
        have_ezdxf = True
    except ImportError:
        have_ezdxf = False

    chk.head("a DXF, both ways")
    sh = imports.read_sheets("R-1.dxf", TABLE)
    t = sh[0][2]
    ways = {w["way"]: w for w in t.get("ways", [])}
    chk.ok("read directly: the parts list, 3 rows", ways.get("kos", {}).get("ok") and ways["kos"].get("rows") == 3, t.get("ways"))
    if have_ezdxf:
        chk.ok("…and through SRAKA's engine: the same 3 rows", ways.get("sraka", {}).get("ok") and ways["sraka"].get("rows") == 3, t.get("ways"))
        chk.ok("the same result: SRAKA's reading is used (via SRAKA)", t.get("via") == "SRAKA" and t.get("way") == "sraka", t)
    sh = imports.read_sheets("R-1.dxf", TABLE, way="kos")
    chk.ok("way=kos (chosen in the review): the direct reading, the other still shown", sh[0][2].get("via") == "DXF"
           and "kos" in [w["way"] for w in sh[0][2]["ways"]], sh[0][2])
    if have_ezdxf:
        sh = imports.read_sheets("R-1.dxf", TABLE, way="sraka")
        chk.ok("way=sraka: SRAKA's", sh[0][2].get("via") == "SRAKA", sh[0][2])

    chk.head("the better one wins")
    empty = dxf_table([["OGRAJA"], ["1 : 10"]])
    real_sraka = imports.sraka_to_dxf
    imports._CACHE.clear()
    imports.sraka_to_dxf = lambda data, ext=".dwg": TABLE          # SRAKA finds the list the direct reading misses
    try:
        if have_ezdxf:
            sh = imports.read_sheets("R-2.dxf", empty)
            chk.ok("only SRAKA finds a parts list: SRAKA's is used", sh[0][2].get("via") == "SRAKA" and imports.detect_header(sh[0][1])[0] is not None, sh[0][2])
        imports._CACHE.clear()
        imports.sraka_to_dxf = lambda data, ext=".dwg": empty       # and the other way round
        sh = imports.read_sheets("R-3.dxf", TABLE)
        chk.ok("only the direct reading finds it: that one is used", sh[0][2].get("via") == "DXF", sh[0][2])
        imports._CACHE.clear()

        def broken(data, ext=".dwg"):
            raise ValueError("SRAKA: the drawing is empty")
        imports.sraka_to_dxf = broken
        sh = imports.read_sheets("R-4.dxf", TABLE)
        w = {x["way"]: x for x in sh[0][2]["ways"]}
        chk.ok("SRAKA's engine fails: the direct reading, the reason kept for the review", sh[0][2].get("via") == "DXF"
               and (not have_ezdxf or (w["sraka"]["ok"] is False and "empty" in w["sraka"]["error"])), sh[0][2])
    finally:
        imports.sraka_to_dxf = real_sraka
        imports._CACHE.clear()

    chk.head("DWG")
    old_oda, old_cc = imports.DWG_CONVERTER, imports.CADCRAFT_PATH
    imports.DWG_CONVERTER, imports.CADCRAFT_PATH = "/ni/oda", "/ni/cadcraft"
    try:
        chk.ok("config.ini [dwg] cadcraft = a path that isn't there: not found (no guessing past the setting)", imports.find_cadcraft() == "", imports.find_cadcraft())
        try:
            imports.read_sheets("R-5.dwg", b"AC1032 not a real dwg")
            chk.ok("no ODA and no CADCraft: a message naming both", False)
        except ValueError as e:
            chk.ok("no ODA and no CADCraft: a message naming both", "ODA" in str(e) and "CADCraft" in str(e), str(e))
    finally:
        imports.DWG_CONVERTER, imports.CADCRAFT_PATH = old_oda, old_cc
    dwg = os.environ.get("KOS_TEST_DWG")
    if dwg and imports.find_cadcraft() and have_ezdxf:
        sh = imports.read_sheets(Path(dwg).name, Path(dwg).read_bytes())
        w = {x["way"]: x for x in sh[0][2]["ways"]}
        chk.ok("a real DWG through CADCraft + SRAKA's engine: a parts list", w.get("sraka", {}).get("list") is True, sh[0][2]["ways"])

    chk.head("the review (API)")
    a = srv.client("Admin")
    code, p = upload(a, "R-6.dxf", TABLE, "artikel")
    chk.ok("preview: title with via and both ways", code == 200 and p["title"].get("via") in ("SRAKA", "DXF")
           and len(p["title"].get("ways", [])) == 2, (code, p.get("title") if isinstance(p, dict) else p))
    code, r = a.post("/api/import/remap", {"token": p["token"], "purpose": "artikel", "way": "kos"})
    chk.ok("remap way=kos: read directly, and the choice is kept (way in the answer)", code == 200 and r["title"].get("via") == "DXF"
           and r.get("way") == "kos", (code, r.get("title"), r.get("way")))
    chk.ok("…the lines come out the same", len(r.get("lines", [])) == 3, len(r.get("lines", [])))

    if have_ezdxf:
        chk.head("the review (screen)")
        from playwright.sync_api import sync_playwright
        f = Path(tempfile.mkdtemp(prefix="kos_srk_")) / "R-7.dxf"
        f.write_bytes(TABLE)
        errs = []
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            pg = br.new_page(viewport={"width": 1500, "height": 900})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(srv.base + "/")
            pg.wait_for_timeout(800)
            pg.fill("#si_name", "Admin")
            pg.click(".si-go")
            pg.wait_for_timeout(1200)
            pg.goto(srv.base + "/#/artikel/new")
            pg.wait_for_timeout(1200)
            pg.set_input_files("#a_imp [data-file]", str(f))
            pg.wait_for_timeout(3000)
            t = pg.text_content("body")
            chk.ok("the review: 'na dva načina: SRAKA … · DXF …' and 'uporabi DXF'", "na dva načina" in t and pg.locator('[data-way="kos"]').count() == 1,
                   t[t.find("R-7.dxf"):][:300])
            pg.click('[data-way="kos"]')
            pg.wait_for_timeout(2000)
            chk.ok("…clicked: read directly, and the link now offers SRAKA", pg.locator('[data-way="sraka"]').count() == 1,
                   pg.text_content("body")[:0])
            pg.locator('[data-map]').first.select_option(index=0) if pg.locator('[data-map]').count() else None
            pg.wait_for_timeout(1500)
            chk.ok("…a column changed: still read directly", pg.locator('[data-way="sraka"]').count() == 1)
            br.close()
        chk.ok("no script errors", not errs, errs)
