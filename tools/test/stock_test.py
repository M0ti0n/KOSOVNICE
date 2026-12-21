"""Kosovnice – stock from a SAOP export file (Nastavitve → Zaloga SAOP): a made-up export in Windows encoding with
a title row, ';', decimal comma, leading zeros, kg / m units and two warehouses. Checks the folder (newest file),
column suggestions, reading, unit conversion, warehouses, 'available', other confirmed orders, a broken file,
an old file, a missing folder, admin-only and the background reader (~25 s).

    py tools/test/stock_test.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_test as T   # noqa: E402

tmp = Path(tempfile.mkdtemp())
proc, base = T.start_server(tmp, True)
R = []


def ok(n, c, i=""):
    R.append(bool(c))
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  -> {i}"))



try:
    a = T.Client(base); a.post("/api/auth/signin", {"name": "Admin", "password": ""})
    def mat(q, name):
        _, r = a.get("/api/materials?q=" + q.replace(" ", "%20")); return [x for x in (r if isinstance(r, list) else r["items"]) if x["name"] == name][0]
    pl5, ipe = mat("pl 5", "PL 5"), mat("ipe 180", "IPE 180")
    folder = tmp / "saop"; folder.mkdir()
    csv = ("Izpis zaloge na dan 21.12.2026;;;;;\n"
           "Šifra;Naziv;EM;Skladišče;Zaloga;Razpoložljivo\n"
           f"{pl5['ident']};PLOČEVINA 5 mm;KG;GLAVNO;1.177,5;1.000\n"          # 1177.5 kg of PL 5
           f"{pl5['ident']};PLOČEVINA 5 mm;KG;ODPAD;100;100\n"
           f"{int(ipe['ident'])};IPE 180;M;GLAVNO;12,5;12,5\n"                 # without leading zeros
           "99999;NEKAJ DRUGEGA;KOS;GLAVNO;7;7\n"
           "88888;BREZ KOLIČINE;KOS;GLAVNO;;\n")
    (folder / "zaloga_20261220.csv").write_bytes(csv.replace("1.177,5", "5,0").encode("cp1250"))
    time.sleep(0.2); os.utime(folder / "zaloga_20261220.csv", (time.time() - 86400 * 3, time.time() - 86400 * 3))
    (folder / "zaloga_20261221.csv").write_bytes(csv.encode("cp1250"))
    os.utime(folder / "zaloga_20261221.csv", (time.time() - 60, time.time() - 60))
    st = {"enabled": True, "path": str(folder), "pattern": "zaloga*.csv", "interval_min": 1}
    c, pr = a.post("/api/stock/probe", st)
    ok("probe: newest file, header row 2, columns suggested", c == 200 and pr["file"].endswith("20261221.csv") and pr["header_row"] == 2
       and pr["suggest"]["ident"] == "Šifra" and pr["suggest"]["qty"] == "Zaloga" and pr["suggest"]["unit"] == "EM" and pr["suggest"]["warehouse"] == "Skladišče", pr)
    ok("probe: warehouses and units listed", pr["warehouses"] == ["GLAVNO", "ODPAD"] and set(pr["units"]) == {"KG", "M", "KOS"}, pr)
    st["cols"] = {k: v for k, v in pr["suggest"].items()}
    _, comp = a.get("/api/company"); comp["stock"] = st
    c, r = a.put("/api/company", comp); ok("settings saved", c == 200 and r["stock"]["cols"]["ident"] == "Šifra", r.get("error"))
    c, r = a.post("/api/stock/read"); s = r["status"]
    ok("read: rows, items, matched", s["state"] == "ok" and s["rows"] == 4 and s["items"] == 3 and s["matched"] == 2 and s["bad_rows"] == 1, s)
    _, A = a.post("/api/artikli", {"drawing_no": "Z-1", "lines": [dict(pos="1", material_id=pl5["id"], qty=1, length=1000, width=1000), dict(pos="2", material_id=ipe["id"], qty=1, length=2000)]})
    _, rep = a.get(f"/api/artikli/{A['id']}/report?n=1")
    m = {x["name"]: x for x in rep["materials"]}
    want_pl = (1177.5 + 100) / pl5["unit_mass"]
    ok("PL 5 stock in m² from kg (both warehouses)", abs(m["PL 5"]["stock"] - want_pl) < 1e-3 and abs(m["PL 5"]["stock_kg"] - 1277.5) < 1e-6, m["PL 5"])
    ok("IPE 180 stock in m (IDENT without zeros matched)", abs(m["IPE 180"]["stock"] - 12.5) < 1e-9, m["IPE 180"])
    ok("report says when the file is from", rep["stock"]["file_time"] and rep["stock"]["stale"] is False, rep.get("stock"))
    # only warehouse GLAVNO, use 'available'
    comp["stock"].update(warehouses=["GLAVNO"], use_available=True); a.put("/api/company", comp); a.post("/api/stock/read")
    _, rep = a.get(f"/api/artikli/{A['id']}/report?n=1"); m = {x["name"]: x for x in rep["materials"]}
    ok("only GLAVNO, available column", abs(m["PL 5"]["stock"] - 1000 / pl5["unit_mass"]) < 1e-3, m["PL 5"])
    # subtract other confirmed orders
    comp["stock"].update(subtract_other=True); a.put("/api/company", comp)
    _, n1 = a.post("/api/narocila", {"number": "Z-N1", "lines": [{"drawing_no": "Z-1", "qty": 2}]}); a.post(f"/api/narocila/{n1['id']}/confirm", {})
    _, n2 = a.post("/api/narocila", {"number": "Z-N2", "lines": [{"drawing_no": "Z-1", "qty": 1}]})
    _, rep = a.get(f"/api/narocila/{n2['id']}/report?n=1"); m = {x["name"]: x for x in rep["materials"]}
    _, rep1 = a.get(f"/api/narocila/{n1['id']}/report?n=1"); m1 = {x["name"]: x for x in rep1["materials"]}
    ok("other confirmed order's need subtracted", abs(m["IPE 180"]["stock_free"] - (12.5 - m1["IPE 180"]["gross_qty"])) < 1e-6 and m["IPE 180"]["stock_reserved_by"] == ["Z-N1"], m["IPE 180"])
    ok("own order not subtracted from itself", "stock_reserved" not in m1["IPE 180"], m1["IPE 180"])
    # broken new file keeps last good
    (folder / "zaloga_20261222.csv").write_bytes(b"x;y\n1;2\n"); os.utime(folder / "zaloga_20261222.csv", (time.time() - 30, time.time() - 30))
    c, r = a.post("/api/stock/read"); s = r["status"]
    ok("broken newest file: error shown, previous stock kept", s["state"] == "error" and s["file"].endswith("20261221.csv"), s)
    os.remove(folder / "zaloga_20261222.csv")
    # stale warning
    comp["stock"].update(max_age_h=1); a.put("/api/company", comp)
    os.utime(folder / "zaloga_20261221.csv", (time.time() - 7200, time.time() - 7200)); a.post("/api/stock/read")
    _, rep = a.get(f"/api/artikli/{A['id']}/report?n=1"); ok("old file -> stale", rep["stock"]["stale"] is True, rep["stock"])
    # missing path
    comp["stock"].update(path=str(tmp / "ni_mape")); a.put("/api/company", comp)
    c, r = a.post("/api/stock/read"); ok("missing folder -> clear error", "ni mogoče najti" in r["status"]["error"], r["status"])
    # non-admin
    u = T.Client(base); a.post("/api/users", {"name": "Jure", "password": "j"}); u.post("/api/auth/signin", {"name": "Jure", "password": "j"})
    ok("non-admin can't probe/read", u.post("/api/stock/probe", st)[0] == 403 and u.post("/api/stock/read")[0] == 403 and u.get("/api/stock")[0] == 200)
    # background thread picks up a change
    comp["stock"].update(path=str(folder), max_age_h=24, interval_min=1); a.put("/api/company", comp)
    time.sleep(25)
    ok("background reader ran", a.get("/api/stock")[1]["status"].get("last_check"), a.get("/api/stock")[1]["status"])
finally:
    proc.terminate()
ok("no server traceback", "Traceback" not in (tmp / "server.log").read_text(encoding="utf-8", errors="replace"))
print(f"\n{sum(R)} passed, {len(R) - sum(R)} failed")
sys.exit(0 if all(R) else 1)
