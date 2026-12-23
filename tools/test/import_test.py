"""Import logic, file by file: Excel tables (header anywhere, other languages, units, decimal comma, thousands dot,
dimensions in one column, L= in the name), CSV (separators, encodings), several sheets, re-mapping columns and
remembered column profiles, PDF parts lists (also over several pages), DXF parts-list tables, the old KOSOVNICA
(one drawing, a whole machine, per-piece division), broken files – and the imported BOM's masses checked against
an independent calculation.   python tools/test/import_test.py"""
from harness import (suite, upload, find_material, first_material, expect_line, xlsx, csv_bytes, pdf_table,
                     dxf_table, legacy_kosovnica, lines_from_preview)

HDR = ["POZ", "NAZIV", "MATERIAL", "KOS", "DOLŽINA", "ŠIRINA"]


def by_pos(prev):
    return {str(l.get("pos")): l for l in prev.get("lines", [])}


with suite("Kosovnice – import logic") as (chk, srv):
    c = srv.client()
    PL10, IPE200 = find_material(c, "PL 10"), find_material(c, "IPE 200")
    L505 = find_material(c, "L 50x50x5")
    SCREW = first_material(c, "C", "VIJAK")
    chk.head("material database")
    chk.ok("reference materials exist (PL 10 / IPE 200 / L 50x50x5 / a screw)", PL10 and IPE200 and L505 and SCREW,
           (PL10, IPE200, L505, SCREW))

    # ------------------------------------------------------------ A: header detection
    def header_cases():
        chk.head("Excel – header detection")
        rows = [["KOSOVNICA ZA RISBO 1234-01", None, None, None], ["Datum: 1.1.2026"], [], [], HDR,
                [1, "PL 10", "S235", 2, 200, 100], [2, "IPE 200", "S235JR", 4, 1250, None]]
        code, p = upload(c, "a.xlsx", xlsx(rows))
        chk.ok("title rows above the header are skipped", code == 200 and len(p["lines"]) == 2 and p["headers"][:2] == ["POZ", "NAZIV"], p)
        chk.ok("columns mapped: pos, naziv, mat, qty, length, width",
               p.get("mapping") == {"0": "pos", "1": "naziv", "2": "mat", "3": "qty", "4": "length", "5": "width"}, p.get("mapping"))
        L = by_pos(p)
        chk.ok("PL 10 recognised as plate (calc B)", (L["1"].get("material") or {}).get("calc") == "B" and L["1"]["status"] == "ok", L["1"])
        chk.ok("IPE 200 recognised (calc A), 4 pieces × 1250", (L["2"].get("material") or {}).get("name") == "IPE 200"
               and L["2"]["qty"] == 4 and L["2"]["length"] == 1250, L["2"])

        de = [["Pos.", "Benennung", "Werkstoff", "Menge", "Länge", "Breite"], [10, "IPE 200", "S235JR", 3, 500, None]]
        code, p = upload(c, "de.xlsx", xlsx(de))
        chk.ok("German header (Pos./Benennung/Werkstoff/Menge/Länge)", code == 200 and len(p["lines"]) == 1
               and p["lines"][0]["qty"] == 3 and p["lines"][0]["length"] == 500, p)
        en = [["Item", "Description", "Material", "Qty", "Length", "Width"], [1, "PL 10", "S235", 1, 300, 200]]
        code, p = upload(c, "en.xlsx", xlsx(en))
        chk.ok("English header (Item/Description/Material/Qty/Length/Width)", code == 200 and len(p["lines"]) == 1
               and p["lines"][0]["width"] == 200, p)

        deep = [[f"opomba {i}"] for i in range(25)] + [HDR, [1, "PL 10", "S235", 1, 100, 100]]
        code, p = upload(c, "deep.xlsx", xlsx(deep))
        chk.ok("header on row 26 still found", code == 200 and len(p["lines"]) == 1, p.get("warnings"))

        nohdr = [["a", "b", "c"], [1, 2, 3]]
        code, p = upload(c, "nohdr.xlsx", xlsx(nohdr))
        chk.ok("no header: preview answers with a warning to map columns by hand", code == 200 and p.get("warnings")
               and not p.get("mapping"), p)

        skip = [HDR, [1, "PL 10", "S235", 1, 100, 100], [None, None, None, None, None, None], ["", "", "", 5, "", ""],
                [3, "IPE 200", "", 1, 600, None]]
        code, p = upload(c, "skip.xlsx", xlsx(skip))
        chk.ok("empty rows and rows without a name / drawing are skipped", [l["pos"] for l in p["lines"]] == ["1", "3"],
               [l["pos"] for l in p["lines"]])
    chk.guard("header detection", header_cases)

    # ------------------------------------------------------------ B: numbers and units
    def number_cases():
        chk.head("Excel – numbers, units, warnings")
        rows = [HDR,
                [1, "IPE 200", "S235", "4 kos", "1.250", None],       # unit in qty, thousands dot
                [2, "IPE 200", "S235", "2", "12,5", None],            # text number, decimal comma
                [3, "IPE 200", "S235", 1, "1 250 mm", None],          # space thousands + unit
                [4, "IPE 200", "S235", "?", 300, None],               # unreadable qty
                [5, "IPE 200", "S235", -2, 300, None],                # negative qty
                [6, "PL 10", "S235", 1, 200, "abc"],                  # unreadable width
                [7, "IPE 200", "S235", 0, 300, None]]                 # zero qty
        code, p = upload(c, "num.xlsx", xlsx(rows))
        L = by_pos(p)
        chk.ok("'4 kos' → 4, '1.250' → 1250", L["1"]["qty"] == 4 and L["1"]["length"] == 1250, L["1"])
        chk.ok("'12,5' → 12.5", L["2"]["length"] == 12.5 and L["2"]["qty"] == 2, L["2"])
        chk.ok("'1 250 mm' → 1250", L["3"]["length"] == 1250, L["3"])
        chk.ok("unreadable qty → 1 and marked 'preveri'", L["4"]["qty"] == 1 and L["4"]["status"] != "ok" and "ni prebrana" in (L["4"]["notice"] or ""), L["4"])
        chk.ok("negative qty → 1 and marked", L["5"]["qty"] == 1 and L["5"]["status"] != "ok", L["5"])
        chk.ok("unreadable width marked", L["6"]["status"] != "ok" and "širina" in (L["6"]["notice"] or ""), L["6"])
        chk.ok("zero qty → 1 and marked", L["7"]["qty"] == 1 and L["7"]["status"] != "ok", L["7"])

        corr = [HDR + ["KOREKCIJA"], [1, "PL 10", "S235", 1, 500, 400, -373], [2, "PL 10", "S235", 1, 500, 400, 120]]
        code, p = upload(c, "corr.xlsx", xlsx(corr))
        L = by_pos(p)
        chk.ok("negative KOREKCIJA taken as absolute and marked", L["1"]["corr"] == 373 and L["1"]["status"] != "ok"
               and "negativna" in (L["1"]["notice"] or ""), L["1"])
        chk.ok("positive KOREKCIJA kept", L["2"]["corr"] == 120, L["2"])
    chk.guard("numbers", number_cases)

    # ------------------------------------------------------------ C: dimensions
    def dims_cases():
        chk.head("Excel – dimensions")
        rows = [["POZ", "NAZIV", "KOS", "MERE"],
                [1, "PL 10", 1, "500x400"], [2, "PL 10", 1, "500 × 400"], [3, "IPE 200", 1, "L=1250"],
                [4, "PL 10", 1, "Ø380/60"], [5, "PL 10", 1, "D200"], [6, "IPE 200", 1, "1500"], [7, "PL 10", 1, "400,5x300"]]
        code, p = upload(c, "dims.xlsx", xlsx(rows))
        L = by_pos(p)
        chk.ok("'500x400' → L 500, W 400", (L["1"]["length"], L["1"]["width"]) == (500, 400), L["1"])
        chk.ok("'500 × 400' (multiplication sign) → 500 / 400", (L["2"]["length"], L["2"]["width"]) == (500, 400), L["2"])
        chk.ok("'L=1250' → length 1250", L["3"]["length"] == 1250, L["3"])
        chk.ok("'Ø380/60' → ring Ø380 / Ø60", (L["4"]["d_out"], L["4"]["d_in"]) == (380, 60), L["4"])
        chk.ok("'D200' → disc Ø200", L["5"]["d_out"] == 200 and not L["5"]["d_in"], L["5"])
        chk.ok("'1500' alone → length", L["6"]["length"] == 1500, L["6"])
        chk.ok("'400,5x300' decimal comma → 400.5 / 300", (L["7"]["length"], L["7"]["width"]) == (400.5, 300), L["7"])

        rows = [["POZ", "NAZIV", "KOS"], [1, "IPE 200 L=2400", 2], [2, "PL 10", 1]]
        code, p = upload(c, "lname.xlsx", xlsx(rows))
        L = by_pos(p)
        chk.ok("'L=2400' inside the name → length, name cleaned, material found", L["1"]["length"] == 2400
               and L["1"]["naziv_raw"] == "IPE 200" and (L["1"].get("material") or {}).get("name") == "IPE 200", L["1"])
        chk.ok("plate without width gets a warning", L["2"].get("warn") or L["2"]["status"] != "ok" or L["2"]["length"] is None, L["2"])

        rows = [["POZ", "NAZIV", "KOS"], [1, "PL 10x150x728", 1], [2, "L 50x50x5 x1117", 3]]
        code, p = upload(c, "trail.xlsx", xlsx(rows))
        L = by_pos(p)
        chk.ok("sizes after the profile in the name: 'PL 10x150x728' → plate 150 × 728",
               (L["1"].get("material") or {}).get("calc") == "B" and {L["1"]["length"], L["1"]["width"]} == {150, 728}, L["1"])
        chk.ok("'L 50x50x5 x1117' → angle, length 1117", (L["2"].get("material") or {}).get("name", "").upper() == "L 50X50X5"
               and L["2"]["length"] == 1117 and L["2"]["qty"] == 3, L["2"])
    chk.guard("dimensions", dims_cases)

    # ------------------------------------------------------------ D: CSV
    def csv_cases():
        chk.head("CSV")
        rows = [HDR, [1, "PL 10", "S235", 2, "200", "100"], [2, "IPE 200", "S235", 1, "1250,5", ""]]
        for label, data in (("semicolon, UTF-8", csv_bytes(rows, ";")), ("comma, UTF-8", csv_bytes([[str(x).replace(",", ".") for x in r] for r in rows], ",")),
                            ("semicolon, UTF-8 with BOM", csv_bytes(rows, ";", bom=True)),
                            ("semicolon, Windows-1250 (Excel 'CSV' in Slovenia)", csv_bytes(rows, ";", "cp1250")),
                            ("tab separated", csv_bytes(rows, "\t"))):
            code, p = upload(c, "t.csv", data)
            L = by_pos(p) if code == 200 else {}
            chk.ok(f"{label}: 2 lines, 'DOLŽINA' header read, 1250.5", code == 200 and len(p.get("lines", [])) == 2
                   and L.get("2", {}).get("length") == 1250.5 and L.get("1", {}).get("width") == 100,
                   (code, p if code != 200 else [(l["pos"], l["length"], l["width"]) for l in p["lines"]]))
    chk.guard("csv", csv_cases)

    # ------------------------------------------------------------ E: sheets, re-mapping, profiles
    def sheet_cases():
        chk.head("several sheets, re-mapping, remembered profiles")
        data = xlsx({"Naslovnica": [["Projekt X"], ["Kupec: Y"]],
                     "Kosovnica": [HDR, [1, "PL 10", "S235", 1, 100, 100]],
                     "Opombe": [["NAZIV", "KOS"], ["IPE 200", 1], ["IPE 200", 2]]})
        code, p = upload(c, "multi.xlsx", data)
        chk.ok("the sheet with the best header is chosen", code == 200 and p.get("sheet") == "Kosovnica" and len(p["lines"]) == 1, (p.get("sheet"), p.get("sheets")))
        chk.ok("all sheet names offered", [s if isinstance(s, str) else s.get("name") for s in p.get("sheets", [])] == ["Naslovnica", "Kosovnica", "Opombe"], p.get("sheets"))
        code, p2 = c.post("/api/import/remap", {"token": p["token"], "sheet": "Opombe", "purpose": "artikel"})
        chk.ok("another sheet chosen by hand", code == 200 and p2.get("sheet") == "Opombe" and len(p2["lines"]) == 2, p2)

        odd = [["X1", "OPIS DELA", "KOM", "DOLZ"], ["1", "IPE 200", "3", "700"]]
        code, p = upload(c, "odd.xlsx", xlsx(odd))
        mp = {"0": "pos", "1": "naziv", "2": "qty", "3": "length"}
        code, p2 = c.post("/api/import/remap", {"token": p["token"], "mapping": mp, "purpose": "artikel"})
        chk.ok("columns re-mapped by hand", code == 200 and p2["lines"][0]["length"] == 700 and p2["lines"][0]["qty"] == 3, p2)
        code, _ = c.post("/api/import/profile", {"signature": p2["signature"], "mapping": mp})
        code2, p3 = upload(c, "odd2.xlsx", xlsx([odd[0], ["2", "IPE 200", "5", "900"]]))
        chk.ok("the same header next time uses the saved profile", code == 200 and p3.get("profile_used")
               and p3["lines"][0]["length"] == 900 and p3["lines"][0]["qty"] == 5, p3)
        code, profs = c.get("/api/import/profiles")
        chk.ok("profile listed", code == 200 and any(p2["signature"] in str(x) for x in (profs if isinstance(profs, list) else profs.get("items", profs.values() if isinstance(profs, dict) else []))), profs)
        code, r = c.post("/api/import/remap", {"token": "nope", "mapping": mp})
        chk.ok("an expired upload token gives a clear message (not a crash)", code == 400 and "znova" in str(r), (code, r))
    chk.guard("sheets", sheet_cases)

    # ------------------------------------------------------------ F: PDF
    def pdf_cases():
        chk.head("PDF parts list")
        try:
            import reportlab  # noqa: F401
        except ImportError:
            print("reportlab is not installed (pip install -r requirements-test.txt) – PDF checks skipped")
            return
        rows = [["POZ", "NAZIV", "MATERIAL", "KOS", "DOLŽINA", "ŠIRINA"]] + \
               [[str(i), "IPE 200" if i % 2 else "PL 10", "S235", str(i), str(100 * i), "" if i % 2 else "50"] for i in range(1, 9)]
        code, p = upload(c, "list.pdf", pdf_table(rows))
        L = by_pos(p) if code == 200 else {}
        chk.ok("one page: 8 lines, quantities and lengths read", code == 200 and len(L) == 8 and L["3"]["qty"] == 3
               and L["8"]["length"] == 800 and L["8"]["width"] == 50, (code, p if code != 200 else [(l["pos"], l["qty"], l["length"], l["width"]) for l in p["lines"]]))
        for label, kw in (("ruled table, header repeated", dict(ruled=True)), ("ruled table, header only on page 1", dict(ruled=True, repeat_header=False)),
                          ("text without lines, header repeated", dict()), ("text without lines, header only on page 1", dict(repeat_header=False))):
            code, p = upload(c, "list3.pdf", pdf_table(rows, rows_per_page=3, **kw))
            chk.ok(f"3 pages, {label}: one list of 8 lines in order", code == 200
                   and [l["pos"] for l in p["lines"]] == [str(i) for i in range(1, 9)]
                   and by_pos(p)["8"]["length"] == 800, (code, [(l.get("pos"), l.get("length")) for l in p.get("lines", [])]))
        code, p = upload(c, "ruled1.pdf", pdf_table(rows, ruled=True))
        chk.ok("one page, ruled table: 8 lines", code == 200 and len(p.get("lines", [])) == 8, (code, p.get("warnings")))
    chk.guard("pdf", pdf_cases)

    # ------------------------------------------------------------ G: DXF
    def dxf_cases():
        chk.head("DXF parts-list table")
        rows = [["POZ", "NAZIV", "MATERIAL", "KOS", "DOLŽINA", "ŠIRINA"], ["1", "IPE 200", "S235", "2", "1500", ""],
                ["2", "PL 10", "S235", "1", "300", "200"], ["3", "L 50x50x5", "S235", "4", "650", ""]]
        code, p = upload(c, "bom.dxf", dxf_table(rows))
        L = by_pos(p) if code == 200 else {}
        chk.ok("TEXT entities in a grid read as a table (3 lines)", code == 200 and len(L) == 3, (code, p))
        chk.ok("values in the right columns", L and L["1"]["length"] == 1500 and L["2"]["width"] == 200 and L["3"]["qty"] == 4,
               [(l["pos"], l["qty"], l["length"], l["width"]) for l in p.get("lines", [])] if code == 200 else p)
        code, p = upload(c, "bom_up.dxf", dxf_table([rows[0]] + rows[1:][::-1], y0=0, row_h=-7.0))
        chk.ok("table drawn upwards (header at the bottom, as in title blocks)", code == 200 and len(p.get("lines", [])) == 3, (code, p.get("warnings") if code == 200 else p))
    chk.guard("dxf", dxf_cases)

    # ------------------------------------------------------------ H: old KOSOVNICA
    def legacy_cases():
        chk.head("old KOSOVNICA")
        one = legacy_kosovnica([("R-100", "NOSILEC", 2, [("1", 4, "PL 10", 78.5, 200, 100, "S235"), ("2", 2, "IPE 200", 22.4, 1000, "", "S235")])])
        code, p = upload(c, "k1.xlsx", one, "artikel")
        chk.ok("one drawing into an artikel: kind legacy, title from the header row", code == 200 and p.get("kind") == "legacy"
               and p.get("title", {}).get("drawing_no") == "R-100" and p["title"].get("drawing_name") == "NOSILEC", p.get("title"))
        L = by_pos(p)
        chk.ok("quantities divided per piece (4 → 2, 2 → 1 for 2 pieces of R-100)", L["1"]["qty"] == 2 and L["2"]["qty"] == 1, (L["1"]["qty"], L["2"]["qty"]))
        two = legacy_kosovnica([("R-1", "A", 1, [("1", 1, "PL 10", 78.5, 100, 100, "S235")]),
                                ("R-2", "B", 3, [("1", 6, "IPE 200", 22.4, 500, "", "S235")])],
                               machine_lines=[("90", 1, "VIJAK M5X10", 0.005, "", "", "")])
        code, p = upload(c, "k2.xlsx", two, "artikel")
        chk.ok("whole machine into an artikel: warns to import it into an order", code == 200 and any("NAROČILO" in w for w in p.get("warnings", [])), p.get("warnings"))
        code, p = upload(c, "k2.xlsx", two, "narocilo")
        chk.ok("whole machine into an order: 2 drawings + machine lines", code == 200 and p.get("kind") == "legacy_order"
               and [d["drawing_no"] for d in p["drawings"]] == ["R-1", "R-2"] and len(p.get("machine_lines", [])) == 1, p)
        chk.ok("R-2: 6 pieces for 3 machines' parts → 2 per piece", p["drawings"][1]["lines"][0]["qty"] == 2, p["drawings"][1]["lines"][0])
        code, r = c.post("/api/import/legacy-order", {"preview": p, "number": "N26-0100", "existing": "link"})
        chk.ok("creates the order and both artikli", code == 200 and sorted(r.get("created", [])) == ["R-1", "R-2"], (code, r))
        if code == 200:
            _, N = c.get(f"/api/narocila/{r['id']}")
            dn = [l["drawing_no"] for l in N["lines"]]
            chk.ok("order lines: R-1 ×1, R-2 ×3 (+ machine parts line)", "R-1" in dn and "R-2" in dn
                   and next(l for l in N["lines"] if l["drawing_no"] == "R-2")["qty"] == 3, [(l["drawing_no"], l["qty"]) for l in N["lines"]])
            code, again = c.post("/api/import/legacy-order", {"preview": p, "narocilo_id": r["id"], "number": "N26-0100", "existing": "link"})
            _, N2 = c.get(f"/api/narocila/{r['id']}")
            chk.ok("importing the same file again adds no duplicate lines", code == 200 and len(N2["lines"]) == len(N["lines"]), (len(N["lines"]), len(N2["lines"])))
    chk.guard("legacy", legacy_cases)

    # ------------------------------------------------------------ I: broken files
    def broken_cases():
        chk.head("broken and odd files")
        for name, data in (("broken.xlsx", b"PK\x03\x04 this is not a workbook"), ("empty.xlsx", b""), ("rand.pdf", b"%PDF-1.4 garbage"),
                           ("text.xls", b"not an old excel file"), ("x.dxf", b"0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n"),
                           ("bin.csv", bytes(range(256)) * 4), ("photo.jpg", b"\xff\xd8\xff\xe0 JFIF")):
            code, p = upload(c, name, data)
            chk.ok(f"{name}: friendly answer, no server error", code in (200, 400) and (code == 400 or p.get("warnings") or not p.get("lines")),
                   (code, str(p)[:200]))
        big = [HDR] + [[i, "IPE 200", "S235", 1, 100 + i, None] for i in range(1, 2001)]
        import time
        t = time.time()
        code, p = upload(c, "big.xlsx", xlsx(big))
        dt = time.time() - t
        chk.ok(f"2000-line table imported ({dt:.1f} s, limit 30 s)", code == 200 and len(p["lines"]) == 2000 and dt < 30, (code, dt))
    chk.guard("broken", broken_cases)

    # ------------------------------------------------------------ J: import → BOM → masses
    def mass_cases():
        chk.head("imported BOM: masses against an independent calculation")
        rows = [HDR + ["KOREKCIJA"], [1, "PL 10", "S235", 2, 500, 400, 0], [2, "IPE 200", "S235", 3, 1250, None, 50],
                [3, "L 50x50x5", "S235", 4, 650, None, 0], [4, SCREW["name"] if SCREW else "VIJAK M5X10", "", 8, None, None, 0],
                [5, "PL 10", "S235", 1, 500, 400, 20000]]
        code, p = upload(c, "mass.xlsx", xlsx(rows))
        lines = lines_from_preview(p)
        chk.ok("all 5 lines matched to materials", len(lines) == 5, [(l["pos"], l.get("naziv_raw"), l["status"]) for l in p["lines"]])
        code, A = c.post("/api/artikli", {"drawing_no": "IMP-1", "drawing_name": "UVOZ TEST", "lines": lines})
        chk.ok("saved as artikel", code == 200, A)
        code, rep = c.get(f"/api/artikli/{A['id']}/report")
        mats = {m["id"]: m for m in [x.get("material") for x in p["lines"]] if m}
        want_net = want_gross = 0.0
        for l in lines:
            m = mats[l["material_id"]]
            n, g = expect_line(m["calc"], m["unit_mass"], l["qty"], l["length"], l["width"], l["corr"], scrap=m.get("scrap") or 0)
            want_net += n
            want_gross += g
        chk.near("net mass = Σ lines by the KOSOVNICA rules", rep.get("net"), want_net, 1e-6)
        chk.near("gross mass (with scrap) = Σ lines", rep.get("gross"), want_gross, 1e-6)
        chk.ok("report lists every material once", len(rep.get("materials", [])) == len({l["material_id"] for l in lines}),
               [m.get("name") for m in rep.get("materials", [])])
        code, x = c.call("GET", f"/api/artikli/{A['id']}/export.xlsx")
        import io as _io
        import openpyxl
        try:
            wb = openpyxl.load_workbook(_io.BytesIO(x if isinstance(x, bytes) else b""))
            ok_x = len(wb.sheetnames) >= 1
        except Exception as e:  # noqa
            ok_x = False
        chk.ok("Excel export of the imported artikel opens", code == 200 and ok_x, code)
        # export → import round trip: the exported KOSOVNICA reads back with the same lines
        code, p2 = upload(c, "roundtrip.xlsx", x if isinstance(x, bytes) else b"")
        got = sorted((str(l.get("pos")), round(l.get("qty") or 0, 3)) for l in p2.get("lines", []))
        want = sorted((str(l["pos"]), round(l["qty"], 3)) for l in lines)
        chk.ok("exported Excel imports back with the same positions and quantities", code == 200 and got == want, (got, want))
    chk.guard("masses", mass_cases)
