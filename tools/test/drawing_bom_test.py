"""Parts lists on CAD drawings (2.16): a name written on two or three lines, the title block right under the list
(smaller text, or its own header row), material texts centred at different places, a copyright sentence on the
header line, left-aligned texts under centred headers; round sheet parts in the name ('Pl. fi180x10'); the thickness written last
('Pl. 120x58x6'); manganese steel however written (50Mn7, X120Mn12, Mn 12) -> MN, also in databases from before
2.16 (step 5); header words ('Masa 1 kos', 'Gradivo'); 're:' pattern rules in a company profile; printing drawings made in
model space (frame, format from the title block or the frame, scale)."""
import json
import os
import sqlite3
import sys
from pathlib import Path
from harness import suite, upload

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from kos import imports as I   # noqa: E402

H = 13.23
COLS = {"Poz.": 1147.4, "Naziv in mere": 1275.8, "Kol.": 1483.8, "Masa 1 kos": 1527.0, "Material": 1641.9,
        "Opomba": 1751.8, "Rev.": 1852.7, "Načrt": 1962.2}


def dxf(texts):
    """texts: (x, y, height, text) – TEXT entities as an AutoCAD drawing has them."""
    out = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1014", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for x, y, h, t in texts:
        out += ["0", "TEXT", "8", "0", "10", f"{x:.3f}", "20", f"{y:.3f}", "30", "0.0", "40", f"{h:.3f}", "1", t]
    out += ["0", "ENDSEC", "0", "EOF"]
    return ("\r\n".join(out) + "\r\n").encode("cp1250", errors="replace")


def header(y=515.5, extra=()):
    return [(x, y, H, t) for t, x in COLS.items()] + list(extra)


def row(y, pos, name, qty, mass, mat="", note="", plan="", mat_x=1644.9, note_x=1763.1):
    t = [(1160.1, y, H, pos), (1187.6, y, H, name), (1494.1, y, H, qty), (1543.2, y, H, mass), (1913.2, y, H, plan)]
    if mat:
        t.append((mat_x, y, H, mat))
    if note:
        t.append((note_x, y, H, note))
    return t


TITLE_SMALL = [(1149.9, 311.1, 10, "Posebne zahteve"), (1294.9, 311.1, 10, "Kvaliteta"), (1394.9, 311.1, 10, "Splošne"),
               (1539.9, 311.1, 10, "Hrapavost"), (1624.9, 311.1, 10, "Merilo:"), (1894.9, 311.1, 10, "Masa:"),
               (1294.9, 300.7, 10, "zvarov"), (1394.9, 300.7, 10, "tolerance"), (1684.0, 300.7, 10, "1:5")]


def rows_of(texts):
    return I.read_dxf(dxf(texts))[0]


with suite("Kosovnice – kosovnice na risbah (DXF), okrogli kosi, vzorci v profilu") as (chk, srv):
    chk.head("a name on several lines, the title block under the list")
    base = header() + row(487.9, "1", "Cev okrogla fi 88,9x5x1607", "1", "16.6 Kg", "St 37-2", plan="R-1 1p") \
        + row(460.2, "2", "Jeklo okr. fi 40x1912", "1", "18.86", "St 52-3", plan="R-1 2p") \
        + [(1187.6, 437.6, H, "Vijačnica fi200/fi90x250x1455 d=5")] + row(428.8, "3", "", "1", "6.48 kg", "St 37-2", "LEVA", "R-1 6p") \
        + [(1187.6, 420.0, H, "LEVA")] \
        + row(397.3, "4", "Pl. fi78,9x20", "2", "0.57 kg", "St 37-2", plan="R-1 7p") \
        + row(369.7, "5", "Pl. 5x132x147", "4", "0.7", "Hardox 400", plan="R-1 8p", mat_x=1627.7) \
        + row(342.1, "6", "Pl. fi200x5", "1", "0.98 kg", "St 37-2", plan="R-1 9p")
    r = rows_of(base + TITLE_SMALL)
    chk.ok("6 rows, title block (smaller text) left out", len(r) == 7, r)
    chk.ok("the name written over three lines is one row: 'Vijačnica … d=5 LEVA'", r[3][:3] == ["3", "Vijačnica fi200/fi90x250x1455 d=5 LEVA", "1"], r[3])
    chk.ok("the rows after it are not lost", [x[0] for x in r[1:]] == ["1", "2", "3", "4", "5", "6"], [x[0] for x in r])
    chk.ok("'Hardox 400' and 'St 37-2' (centred, start at different places) in one Material column",
           [x[4] for x in r[1:]] == ["St 37-2", "St 52-3", "St 37-2", "St 37-2", "Hardox 400", "St 37-2"], [x[4] for x in r])
    chk.ok("note stays in Opomba", r[3][5] == "LEVA", r[3])
    same_h = [(x, y, H, t) for x, y, _, t in TITLE_SMALL]
    r2 = rows_of(base + [(1149.9, 300, H, "Šifra"), (1260, 300, H, "Naziv - oblika in dimenzije"), (1500, 300, H, "Kosov"), (1650, 300, H, "Gradivo")])
    chk.ok("another header row under the list (an older template) ends it", len(r2) == 7 and r2[-1][0] == "6", r2[-3:])
    r3 = rows_of(base + same_h)
    chk.ok("title block in the same text size: its labels (Kvaliteta, Masa) make it a header – the list ends", len(r3) == 7, r3[-2:])
    plain = [(x, y, H, t) for x, y, t in ((1149.9, 311.1, "Konstruiral"), (1394.9, 311.1, "Pregledal"), (1684.0, 311.1, "1:5"))]
    r4 = rows_of(base + plain)
    chk.ok("a title block without such labels is read as a row (a company's 'end of list' word removes it)", len(r4) == 8, r4[-1])

    chk.head("header line with a sentence beside the table, left-aligned texts under centred headers")
    sent = [(190.1, 521.5, 60, "documentacion or use contrary to its intended"), (274.1, 521.5, 60, "purpose is NOT PERMITTED.")]
    many = header(extra=sent)
    for i in range(12):
        y = 487.9 - i * 27.6
        many += row(y, str(i + 1), f"Del {i + 1} - zvarjenec", "1", "5 Kg", "St 37-2" if i % 2 else "", ("SKF" if i % 3 == 0 else "dodelava") if i % 2 else "",
                    f"R-{i + 1}", note_x=1741.5 if i % 3 == 0 else 1783.2)
    r = rows_of(many)
    chk.ok("the sentence is not a header cell (no 'pos' in 'purpose')", r[0][:3] == ["Poz.", "Naziv in mere", "Kol."], r[0])
    chk.ok("positions 1–12 and names in their own columns", [x[0] for x in r[1:]] == [str(i) for i in range(1, 13)] and r[10][1] == "Del 10 - zvarjenec", r[9:12])

    chk.head("header words")
    chk.ok("'Masa 1 kos' is the mass (not the quantity), 'Gradivo' the material, 'Kosov' the quantity",
           (I._field_for("Masa 1 kos"), I._field_for("Gradivo:"), I._field_for("Kosov")) == ("mass", "mat", "qty"))
    chk.ok("a sentence is no header word", I._field_for("purpose is NOT PERMITTED.") is None and I._field_for("documentacion or use contrary") is None)
    chk.ok("long headers still known", (I._field_for("Naziv - oblika in dimenzije"), I._field_for("Blechdicke"), I._field_for("Werkstoff/Material")) == ("naziv", "thick", "mat"))

    chk.head("round sheet parts in the name")
    chk.ok("'Pl. fi180x10' -> Pl. 10, Ø180", I._disc("Pl. fi180x10") == {"naziv": "Pl. 10", "d_out": 180.0, "d_in": 0.0}, I._disc("Pl. fi180x10"))
    chk.ok("'PL 10 x Ø180', 'Pl. 10xfi40', 'Pločevina fi 300 x 8'", I._disc("PL 10 x Ø180")["d_out"] == 180 and I._disc("Pl. 10xfi40")["d_out"] == 40
           and I._disc("Pločevina fi 300 x 8")["naziv"] == "Pločevina 8")
    chk.ok("a ring 'Pl. fi200/fi60x5'", I._disc("Pl. fi200/fi60x5") == {"naziv": "Pl. 5", "d_out": 200.0, "d_in": 60.0})
    chk.ok("'Pl. D240x8' (D for the diameter) -> Pl. 8, Ø240; 'Pl. D200/D60x5' a ring", I._disc("Pl. D240x8") == {"naziv": "Pl. 8", "d_out": 240.0, "d_in": 0.0}
           and I._disc("Pl. D200/D60x5") == {"naziv": "Pl. 5", "d_out": 200.0, "d_in": 60.0} and I._disc("PL D 5x100") is None)
    chk.ok("not a disc: 'Pl. 5x132x147', 'PL fi5x10', 'Cev fi 33,7x2'", I._disc("Pl. 5x132x147") is None and I._disc("PL fi5x10") is None and I._disc("Cev fi 33,7x2") is None)
    c = srv.client()
    code, p = upload(c, "risba.dxf", dxf(base + TITLE_SMALL))
    L = {l["pos"]: l for l in p.get("lines", [])}
    chk.ok("import: 'Pl. fi200x5' -> PL 5 with Ø200 (a disc), 'Pl. fi78,9x20' -> PL 20 Ø78,9",
           (L["6"]["material"] or {}).get("name") == "PL 5" and L["6"]["d_out"] == 200 and (L["4"]["material"] or {}).get("name") == "PL 20" and L["4"]["d_out"] == 78.9,
           {k: (v["naziv_raw"], (v["material"] or {}).get("name"), v["d_out"]) for k, v in L.items()})
    chk.ok("import: the 'Masa 1 kos' column is not taken for the quantity", L["1"]["qty"] == 1 and L["5"]["qty"] == 4, [(k, v["qty"]) for k, v in L.items()])

    chk.head("pattern rules (re:) in a company profile")
    code, r = c.post("/api/import/companies", {"name": "Vzorci", "rules": {"replace": [["re:(a", "b"]]}})
    chk.ok("a broken pattern is refused with the reason", code == 400 and "ni veljaven vzorec" in str(r), (code, r))
    code, r = c.post("/api/import/companies", {"name": "Vzorci", "rules": {"replace": [["re:^Kotnik (\\d+)", "L \\2"]]}})
    chk.ok("a group the pattern does not have is refused", code == 400 and "skupino 2" in str(r), (code, r))
    rules = {"stop": ["Posebne zahteve"], "replace": [
        "re:^Kotnik enak\\.\\s*0*(\\d+)\\s*x\\s*(\\d+)\\s*x\\s*(\\d+) = L \\1x\\1x\\2 L=\\3",
        "re:^Cev kvadratna\\s*(\\d+)\\s*x\\s*(\\d+)\\s*x\\s*(\\d+)$ = CEV K \\1x\\1x\\2 L=\\3",
        "re:(\\d)\\s*h9\\s*x\\s*(\\d) = \\1 SV x\\2",
        "Jeklo okr. = D"]}
    code, co = c.post("/api/import/companies", {"name": "Vzorci", "rules": rules})
    chk.ok("rules saved ('re:… = …' lines split at ' = ')", code == 200 and co["rules"]["replace"][0][0].startswith("re:^Kotnik") and co["rules"]["replace"][0][1] == "L \\1x\\1x\\2 L=\\3", co.get("rules"))
    t = header() + row(487.9, "1", "Kotnik enak. 030x3x1300", "2", "1 Kg", "St 37-2") + row(460.2, "2", "Cev kvadratna 50x2x860", "1", "2", "St 37-2") \
        + row(432.6, "3", "Jeklo okr. fi 40 h9x1912", "1", "18", "St 52-3") \
        + [(1149.9, 405, H, "Posebne zahteve"), (1394.9, 405, H, "Konstruiral"), (1684.0, 405, H, "1:5")]
    code, p = upload(c, "vzorci.dxf", dxf(t), extra=f"&company={co['id']}")
    L = {l["pos"]: l for l in p.get("lines", [])}
    chk.ok("'Kotnik enak. 030x3x1300' -> L 30x30x3, 1300 mm", (L["1"]["material"] or {}).get("name") == "L 30x30x3" and L["1"]["length"] == 1300, L.get("1"))
    chk.ok("'Cev kvadratna 50x2x860' -> CEV K 50x50x2, 860 mm", (L["2"]["material"] or {}).get("name") == "CEV K 50x50x2" and L["2"]["length"] == 860, L.get("2"))
    chk.ok("'Jeklo okr. fi 40 h9x1912' -> D 40 SV, 1912 mm", (L["3"]["material"] or {}).get("name") == "D 40 SV" and L["3"]["length"] == 1912, L.get("3"))
    chk.ok("the title block in the same size ends at the company's word", sorted(L) == ["1", "2", "3"], sorted(L))
    _, exp = c.get(f"/api/import/companies/export?id={co['id']}")
    chk.ok("patterns go into the export as they are", exp["companies"][0]["rules"]["replace"][0] == co["rules"]["replace"][0])

    chk.head("thickness written last, manganese steel")
    chk.ok("'Pl. 120x58x6' -> Pl. 6, 120 x 58", I._sheet_order("Pl. 120x58x6") == {"naziv": "Pl. 6", "length": 120.0, "width": 58.0}, I._sheet_order("Pl. 120x58x6"))
    chk.ok("'Pl. 30x5x1952' -> Pl. 5 (the smallest usual thickness), 30 x 1952", I._sheet_order("Pl. 30x5x1952") == {"naziv": "Pl. 5", "length": 30.0, "width": 1952.0})
    chk.ok("thickness already first, or the smallest is no usual thickness: left as written",
           I._sheet_order("Pl. 10x100x150") is None and I._sheet_order("Pl. 16x50x80") is None and I._sheet_order("Cev 120x58x6") is None)
    t = header() + row(487.9, "1", "Pl. 120x58x6", "1", "1", "St 37-2") + row(460.2, "2", "Pl. 8x110x500", "2", "3", "50Mn7") \
        + row(432.6, "3", "Pl. 6x100x200", "1", "1", "X120Mn12") + row(405.0, "4", "Pl. 180x30x3", "1", "1", "mangan") \
        + row(377.4, "5", "Pl. 5x100x200", "1", "1", "Mn 12") + TITLE_SMALL
    code, p = upload(c, "mangan.dxf", dxf(t))
    L = {l["pos"]: l for l in p.get("lines", [])}
    nm = {k: ((v["material"] or {}).get("name"), v["length"], v["width"]) for k, v in L.items()}
    chk.ok("'Pl. 120x58x6' imported as PL 6, 120 x 58", nm.get("1") == ("PL 6", 120, 58), nm)
    chk.ok("50Mn7, X120Mn12, mangan, Mn 12 -> MN", [nm[k][0] for k in "2345"] == ["PL 8 MN", "PL 6 MN", "PL 3 MN", "PL 5 MN"], nm)
    if not os.environ.get("KOS_TEST_PG"):
        srv.stop()
        db = sqlite3.connect(str(srv.tmp / "data" / "kosovnice.sqlite"))
        db.execute("UPDATE mat_groups SET words=? WHERE suffix='MN'", (json.dumps(["MN", "MN12", "MOJA BESEDA"]),))
        db.execute("UPDATE settings SET v='4' WHERE k='schema_version'")
        db.commit(); db.close()
        srv.start()
        c = srv.client()
        db = sqlite3.connect(str(srv.tmp / "data" / "kosovnice.sqlite"))
        w = json.loads(db.execute("SELECT words FROM mat_groups WHERE suffix='MN'").fetchone()[0])
        v = db.execute("SELECT v FROM settings WHERE k='schema_version'").fetchone()[0]
        db.close()
        chk.ok("database from 2.15 (version 4) upgraded to 5: 50MN7 and the others added to MN, the user's own word kept",
               v == "5" and "50MN7" in w and "X120MN12" in w and "MOJA BESEDA" in w and w.count("MN12") == 1, (v, w))
        code, p = upload(c, "mangan.dxf", dxf(t))
        chk.ok("after the upgrade 50Mn7 -> PL 8 MN", next(((l["material"] or {}).get("name") for l in p["lines"] if l["pos"] == "2"), None) == "PL 8 MN")

    chk.head("printing drawings made in model space (older AutoCAD, no paper-space sheet)")
    try:
        import ezdxf
    except ImportError:
        ezdxf = None
        print("SKIP ezdxf not installed")
    if ezdxf:
        from kos import risbe

        def model_dxf(path, x1, y1, fmt=None, label=None, inner=0.0, extra=False):
            doc = ezdxf.new("R2000")
            msp = doc.modelspace()
            msp.add_lwpolyline([(inner, inner), (x1 - inner, inner), (x1 - inner, y1 - inner), (inner, y1 - inner)], close=True)
            msp.add_line((0, 0), (x1, 0)); msp.add_line((x1, 0), (x1, y1)); msp.add_line((x1, y1), (0, y1)); msp.add_line((0, y1), (0, 0))
            msp.add_circle((x1 / 2, y1 / 2), min(x1, y1) / 5)
            if fmt:
                blk = doc.blocks.new("GLAVA")
                blk.add_line((0, 0), (x1 / 3, 0))
                blk.add_attdef("FORMAT", (x1 / 3 - 10, 5), dxfattribs={"height": 2.5})
                ins = msp.add_blockref("GLAVA", (x1 * 0.6, 1))
                ins.add_auto_attribs({"FORMAT": fmt})
            if label:
                msp.add_text("Format", dxfattribs={"height": y1 / 120, "insert": (x1 * 0.9, y1 * 0.05)})
                msp.add_text(label, dxfattribs={"height": y1 / 100, "insert": (x1 * 0.93, y1 * 0.03)})
            if extra:   # the views stick out a little: the frame is still the longest lines
                msp.add_line((-30, y1 / 2), (x1 * 0.3, y1 / 2))
            doc.saveas(path)
            return path

        tmp = srv.tmp
        a = risbe.sheets(model_dxf(tmp / "m1.dxf", 4180, 2950, fmt="A3", inner=5))
        chk.ok("frame 4180 x 2950 with FORMAT A3 in the title block -> A3 landscape at 1:10, drawn", len(a) == 1 and a[0]["paper"] == "A3"
               and a[0]["scale"] == "1:10" and (a[0]["w"], a[0]["h"]) == (420.0, 297.0) and a[0]["format_from"] == "risba" and "<svg" in a[0]["svg"],
               [(x["paper"], x["scale"], x["w"], x["h"], x.get("format_from")) for x in a])
        a = risbe.sheets(model_dxf(tmp / "m2.dxf", 420, 594, fmt="A4"))
        chk.ok("420 x 594 marked A4 -> A4 portrait at 1:2 (not A2)", (a[0]["paper"], a[0]["scale"], a[0]["w"], a[0]["h"]) == ("A4", "1:2", 210.0, 297.0), a[0]["paper"])
        a = risbe.sheets(model_dxf(tmp / "m3.dxf", 420, 594, label="A2"))
        chk.ok("'Format' text with A2 next to it -> A2 1:1", (a[0]["paper"], a[0]["scale"]) == ("A2", "1:1"), (a[0]["paper"], a[0]["scale"]))
        def texts_h(path, hh):
            doc = ezdxf.readfile(path)
            for i in range(5):
                doc.modelspace().add_text(f"kota {i}", dxfattribs={"height": hh, "insert": (100 + i * 300, 1000)})
            doc.saveas(path)
            return path
        a = risbe.sheets(texts_h(model_dxf(tmp / "m4.dxf", 8360, 5900, extra=True), 60), render=False)
        chk.ok("no format written: frame + usual scale, text height decides A3 1:20 (3 mm text) over A1 1:10",
               (a[0]["paper"], a[0]["scale"], a[0]["format_from"]) == ("A3", "1:20", "okvir"), a)
        a = risbe.sheets(texts_h(model_dxf(tmp / "m4b.dxf", 8360, 5900), 30), render=False)
        chk.ok("… and A1 1:10 when the texts are 3 mm at 1:10", (a[0]["paper"], a[0]["scale"]) == ("A1", "1:10"), a)
        doc = ezdxf.new("R2000"); doc.modelspace().add_circle((0, 0), 50); doc.modelspace().add_line((0, 0), (300, 0)); doc.saveas(tmp / "m5.dxf")
        chk.ok("no frame (a sketch): no sheet", risbe.sheets(tmp / "m5.dxf", render=False) == [])
        chk.ok("frame not in A proportions: no sheet", risbe.sheets(model_dxf(tmp / "m6.dxf", 1000, 300), render=False) == [])
        # through the order's drawings page
        root = tmp / "NAR"
        rd = root / "N26-0900 Test" / "RISBE"
        rd.mkdir(parents=True)
        model_dxf(rd / "Z-100_R01.dxf", 2090, 1475, fmt="A3")
        _, comp = c.get("/api/company")
        comp["drawings"]["root"] = str(root)
        c.put("/api/company", comp)
        code, pl = c.post("/api/risbe/plan", {"number": "N26-0900", "drawings": [{"drawing_no": "Z-100"}]})
        chk.ok("plan: the file with a revision in its name belongs to the drawing", code == 200 and pl["rows"][0]["file"] == "Z-100_R01.dxf", pl)
        code, sh = c.get("/api/risbe/sheet?number=N26-0900&file=Z-100_R01.dxf")
        chk.ok("sheet drawn on the server: A3 1:5, not Inventor", code == 200 and sh["sheets"][0]["paper"] == "A3" and sh["sheets"][0]["scale"] == "1:5"
               and sh["sheets"][0]["inventor"] is False and "<svg" in sh["sheets"][0]["svg"], (code, str(sh)[:300]))
