"""An order typed first (drawing numbers only), then the old KOSOVNICA of the whole machine imported into it:
the artikli the order created get the kosovnice from the file, artikel numbers and order quantities stay,
artikli that already have a kosovnica are only linked (or overwritten when chosen), new drawings are added.
Also through the screen: unsaved typed lines are saved first, then the file fills them."""
import sys, tempfile, io
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_test as T
import openpyxl
R = []
def ok(n, c, i=""): R.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ("" if c else f"  -> {i}"))


def legacy_xlsx():
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "KOSOVNICA"
    ws.append(["STROJ X"]); ws.append([])
    ws.append(["POZ", "ŠT. RISBE", "", "KOS", "", "NAZIV", "KG/M", "DIM", "ŠIR", "MATERIAL"])
    for row in (["", "L-1", "", 2, "", "", "", "NOSILEC"], ["1", "", "", 4, "", "PLOČEVINA", 39.25, 200, 100, "S235"],
                ["2", "", "", 2, "", "CEV OKROGLA", 2.5, 1000, "", "S235"],
                ["", "L-2", "", 1, "", "", "", "POKROV"], ["1", "", "", 1, "", "PLOČEVINA", 23.55, 300, 300, "S235"],
                ["", "L-3", "", 1, "", "", "", "VRATA"], ["1", "", "", 2, "", "PLOČEVINA", 23.55, 500, 400, "S235"],
                ["", "L-4", "", 1, "", "", "", "NOVA"], ["1", "", "", 1, "", "PLOČEVINA", 23.55, 50, 50, "S235"]):
        ws.append(row)
    b = io.BytesIO(); wb.save(b); return b.getvalue()


tmp = Path(tempfile.mkdtemp()); proc, base = T.start_server(tmp, True); errs = []
try:
    a = T.Client(base); a.post("/api/auth/signin", {"name": "Admin", "password": ""})
    # L-3 already has its own kosovnica (1 line) – must not be touched with "link"
    _, L3 = a.post("/api/artikli", {"drawing_no": "L-3", "drawing_name": "VRATA", "lines": [{"pos": "9", "naziv": "MOJA", "qty": 1, "length": 10}]})
    _, N = a.post("/api/narocila", {"number": "N26-0009", "lines": [{"pos": "1", "drawing_no": "L-1", "qty": 2},
              {"pos": "2", "drawing_no": "L-2", "artikel_no": "300123", "qty": 3}, {"pos": "3", "drawing_no": "L-3", "qty": 1}]})
    c, P = a.call("POST", "/api/import/preview?purpose=narocilo&filename=k.xlsx", raw=legacy_xlsx(), ctype="application/octet-stream")
    st = {d["drawing_no"]: (bool(d["exists_id"]), d.get("exists_empty")) for d in P["drawings"]}
    ok("preview: order-created artikli are 'empty', L-3 has a kosovnica, L-4 is new",
       st == {"L-1": (True, True), "L-2": (True, True), "L-3": (True, False), "L-4": (False, False)}, st)
    c, r = a.post("/api/import/legacy-order", {"preview": P, "narocilo_id": N["id"], "number": "N26-0009", "existing": "link"})
    ok("import: L-1, L-2 filled, L-3 linked, L-4 created", c == 200 and r["filled"] == ["L-1", "L-2"] and r["linked"] == ["L-3"] and r["created"] == ["L-4"], r)
    ok("import: different quantity reported, order keeps its own", any("L-2" in x and "3" in x for x in r["notes"]) and not any("L-1" in x for x in r["notes"]), r["notes"])
    _, N2 = a.get(f"/api/narocila/{N['id']}")
    arts = {l["drawing_no"]: a.get(f"/api/artikli/{l['artikel_id']}")[1] for l in N2["lines"]}
    ok("order: same lines + the new drawing, no duplicates", [l["drawing_no"] for l in N2["lines"]] == ["L-1", "L-2", "L-3", "L-4"], [l["drawing_no"] for l in N2["lines"]])
    ok("order: quantities kept", [l["qty"] for l in N2["lines"]][:3] == [2, 3, 1], [l["qty"] for l in N2["lines"]])
    ok("L-1 got its kosovnica and name (per piece: 2 + 1)", len(arts["L-1"]["lines"]) == 2 and arts["L-1"]["drawing_name"] == "NOSILEC"
       and [l["qty"] for l in arts["L-1"]["lines"]] == [2, 1], [(l["qty"]) for l in arts["L-1"]["lines"]])
    ok("L-2 got its kosovnica, artikel number kept", len(arts["L-2"]["lines"]) == 1 and arts["L-2"]["artikel_no"] == "300123", arts["L-2"].get("artikel_no"))
    ok("L-3 kept its own kosovnica", [l["naziv"] for l in arts["L-3"]["lines"]] == ["MOJA"], arts["L-3"]["lines"])
    ok("order lines show the artikli as having a kosovnica now", all(l.get("state") != "nov" for l in N2["lines"]), [l.get("state") for l in N2["lines"]])
    # second import with overwrite: L-3 replaced, artikel number of L-2 still kept
    a.put(f"/api/artikli/{arts['L-2']['id']}", {**{k: arts["L-2"][k] for k in ("drawing_no", "drawing_name", "artikel_no")}, "lines": arts["L-2"]["lines"]})
    c, P = a.call("POST", "/api/import/preview?purpose=narocilo&filename=k.xlsx", raw=legacy_xlsx(), ctype="application/octet-stream")
    c, r = a.post("/api/import/legacy-order", {"preview": P, "narocilo_id": N["id"], "number": "N26-0009", "existing": "overwrite"})
    _, A3 = a.get(f"/api/artikli/{L3['id']}"); _, A2 = a.get(f"/api/artikli/{arts['L-2']['id']}")
    ok("overwrite: L-3 replaced by the file, L-2 keeps its artikel number", c == 200 and [l["qty"] for l in A3["lines"]] == [2] and A2["artikel_no"] == "300123", (r, A2.get("artikel_no")))
    _, N3 = a.get(f"/api/narocila/{N['id']}")
    ok("overwrite: still 4 order lines", len(N3["lines"]) == 4, len(N3["lines"]))

    # through the screen: type drawing numbers (unsaved), import the file – saved first, then filled
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch(); p = br.new_page(viewport={"width": 1600, "height": 900})
        p.on("pageerror", lambda e: errs.append(str(e)))
        p.goto(base + "/"); p.wait_for_timeout(600); p.fill("#si_name", "Admin"); p.click(".si-go"); p.wait_for_timeout(800)
        p.goto(base + "/#/narocilo/new"); p.wait_for_timeout(1000)
        p.fill("#n_num", "N26-0010")
        for k, dn in enumerate(["M-1", "M-2"]):
            cell = p.locator(f'#ngrid tr[data-i="{k}"] input[data-f="drawing_no"]')
            cell.click(); p.keyboard.type(dn); p.keyboard.press("Escape"); p.keyboard.press("Tab"); p.wait_for_timeout(300)
        p.keyboard.press("Escape")
        f = tmp / "m.xlsx"
        f.write_bytes(legacy_xlsx().replace(b"", b""))
        wb = openpyxl.load_workbook(io.BytesIO(legacy_xlsx())); ws = wb.active
        for row in ws.iter_rows():
            for c_ in row:
                if isinstance(c_.value, str) and c_.value.startswith("L-"): c_.value = "M-" + c_.value[2:]
        wb.save(f)
        p.set_input_files("#n_imp [data-file]", str(f)); p.wait_for_timeout(1500)
        txt = p.text_content("#view")
        p.screenshot(path=str(Path(__file__).resolve().parents[2] / "test_screens" / "legacy_into_order.png"))
        ok("screen: panel says which artikli get filled", "dopolni" in txt, txt[-600:])
        p.click("#ni_ok"); p.wait_for_timeout(2500)
        _, lst = a.get("/api/narocila?q=N26-0010")
        rows = lst if isinstance(lst, list) else lst.get("items", lst)
        nid = rows[0]["id"] if rows else None
        _, N4 = a.get(f"/api/narocila/{nid}") if nid else (0, {"lines": []})
        got = {l["drawing_no"]: len(a.get(f"/api/artikli/{l['artikel_id']}")[1]["lines"]) for l in N4["lines"]}
        ok("screen: typed M-1, M-2 saved and filled from the file (+ M-3, M-4 added)", got.get("M-1") == 2 and got.get("M-2") == 1 and "M-4" in got, got)
        ok("screen: order shown again, not dirty", "#/narocilo/" + str(nid) in p.url and not p.evaluate("Nar.dirty"), p.url)
        br.close()
finally:
    proc.terminate()
ok("no JS errors", not errs, errs)
print(sum(R), "passed,", len(R) - sum(R), "failed")
