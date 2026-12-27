"""Kosovnice used as intended, start to end, and as a newcomer would use it.

INTENDED (the office's real day, through the API): a customer's order list comes in → an order with sklopi; each new
drawing gets its kosovnica (an Excel BOM and a DXF table import, plates, tubes, flat bar, bought parts, a
sub-assembly); the masses are checked against an independent calculation written from the old KOSOVNICA rules
(harness.expect_line), per piece and for N machines; the order's material usage adds up from its artikli; the Excel
exports carry the same totals; confirming freezes the order (later edits of an artikel don't change it); the AI
connector and the diagnostic log see what happened; search finds it all.

NEWCOMER (in the browser, finding things by the words on screen): starts from Domov with the big labels, saves too
early, types material names the way people say them (pl5, PL 5, pločevina 5), decimal commas, units after numbers,
deletes a material that is used, imports a Word file, opens a print page of an order that doesn't exist, presses
Back after saving. The rule: either it works, or the screen says clearly what to do – never a silent failure, never
a JavaScript error, nothing lost."""
import io
import json
import math
import sys
import time
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import dxf_table, expect_line, first_material, lines_from_preview, pdf_table, suite, upload, xlsx  # noqa: E402

close = lambda a, b, tol=0.005: abs((a or 0) - (b or 0)) <= tol * max(1.0, abs(b or 0))

with suite("Kosovnice – pot uporabe: kot je mišljeno in kot začetnik") as (chk, srv):
    c = srv.client()

    # ================================================================== INTENDED
    chk.head("intended: materials the office uses")
    plB = first_material(c, "B", "PL 8")
    flA = first_material(c, "A", "_50x10")                 # flat bar is written _50x10 in the base
    tubeA = first_material(c, "A", "CEV D 48")
    chk.ok("plate (B), flat bar (A) and tube (A) found in the material base", plB and flA and tubeA, (plB, flA, tubeA))

    chk.head("intended: the customer's order list → an order")
    olist = pdf_table([["Poz", "Št. risbe", "Naziv", "Kos"], ["1", "J-100-00", "OKVIR", "2"], ["2", "J-200-00", "POGON", "3"],
                       ["3", "J-300-00", "POKROV", "1"]])
    code, p = upload(c, "narocilnica.pdf", olist, purpose="narocilo")
    chk.ok("order list read: 3 positions with drawings and pieces", code == 200 and [(l["drawing_no"], l["qty"]) for l in p.get("lines", [])]
           == [("J-100-00", 2), ("J-200-00", 3), ("J-300-00", 1)], (code, p.get("lines")))
    code, N = c.post("/api/narocila", {"number": "N26-0900", "name": "Stroj J", "customer": "Kupec d.o.o.", "due_date": "2027-03-01",
                                       "sklopi": [{"id": "s1", "name": "OKVIR"}, {"id": "s2", "name": "POGON"}],
                                       "lines": [dict(pos=l["pos"], drawing_no=l["drawing_no"], name=l.get("name") or "", qty=l["qty"],
                                                      sklop={"J-100-00": "s1", "J-200-00": "s2"}.get(l["drawing_no"], "")) for l in p["lines"]]})
    chk.ok("order saved; the three drawings exist as empty artikli", code == 200 and all(l.get("artikel_id") for l in N["lines"]), (code, N.get("lines")))

    chk.head("intended: kosovnice from an Excel BOM and a DXF table")
    bom = xlsx([["Poz", "Naziv", "Kol", "Dolžina", "Širina"], ["1", plB["name"], "2", "600", "400"], ["2", flA["name"], "4", "500", ""],
                ["3", "VIJAK M12X40", "8", "", ""]])
    code, pv = upload(c, "J-200-00.xlsx", bom)
    got = lines_from_preview(pv)
    chk.ok("Excel BOM: plate and flat bar recognised", code == 200 and len(got) >= 2, (code, [(l.get("naziv_raw"), l.get("status")) for l in pv.get("lines", [])]))
    sub_lines = got + [{"pos": "3", "naziv": "VIJAK M12X40", "qty": 8, "unit_mass": 0.06, "calc": "C"}]
    code, sub = c.post("/api/artikli", {"drawing_no": "J-200-00", "drawing_name": "POGON", "lines": sub_lines})
    chk.ok("J-200-00 filled (the empty artikel from the order is used, not a second one)", code == 200 and sub["id"] == N["lines"][1]["artikel_id"], (code, sub.get("id")))
    dxf = dxf_table([["POZ", "NAZIV", "MATERIAL", "KOS", "DOLŽINA", "ŠIRINA"], ["1", plB["name"], "S235", "1", "1200", "800"],
                     ["2", tubeA["name"], "S235", "4", "750", ""]])
    code, pv = upload(c, "J-100-00.dxf", dxf)
    got = lines_from_preview(pv)
    chk.ok("DXF table on the drawing: 2 lines recognised", code == 200 and len(got) == 2, (code, [(l.get("naziv_raw"), l.get("status")) for l in pv.get("lines", [])]))
    top_lines = got + [{"pos": "3", "kind": "sub", "child_id": sub["id"], "qty": 2}]
    code, top = c.post("/api/artikli", {"drawing_no": "J-100-00", "drawing_name": "OKVIR", "artikel_no": "512001", "lines": top_lines})
    chk.ok("J-100-00 with J-200-00 as a sub-assembly ×2", code == 200 and top["id"] == N["lines"][0]["artikel_id"], (code, top.get("id")))

    chk.head("intended: masses against an independent calculation")

    def expected(lines):
        net = 0.0
        for l in lines:
            if l.get("kind") == "sub":
                net += l["qty"] * exp_net[l["child_id"]]
                continue
            m = l.get("material") or {}
            calc, um = (m.get("calc"), m.get("unit_mass")) if m else (l.get("calc"), l.get("unit_mass"))
            net += expect_line(calc, um or 0, l["qty"], l.get("length"), l.get("width"), l.get("corr") or 0, l.get("d_out"), l.get("d_in"))[0]
        return net
    exp_net = {}
    for art in (sub, top):
        a = c.get(f"/api/artikli/{art['id']}")[1]
        exp_net[art["id"]] = expected(a["lines"])
        _, r1 = c.get(f"/api/artikli/{art['id']}/report?n=1")
        _, r5 = c.get(f"/api/artikli/{art['id']}/report?n=5")
        chk.ok(f"{a['drawing_no']}: net per piece {r1['net']:.3f} kg = independent {exp_net[art['id']]:.3f}", close(r1["net"], exp_net[art["id"]]), (r1["net"], exp_net[art["id"]]))
        chk.ok(f"{a['drawing_no']}: 5 pieces = 5 × one", close(r5["net"], 5 * r1["net"]), (r5["net"], r1["net"]))
        chk.ok(f"{a['drawing_no']}: gross ≥ net (scrap added, never less)", r1["gross"] >= r1["net"] - 1e-9, (r1["gross"], r1["net"]))
        mats = sum(m["net"] for m in r1["materials"])
        chk.ok(f"{a['drawing_no']}: material summary adds up to the total", close(mats, r1["net"]), (mats, r1["net"]))

    chk.head("intended: the order's material usage")
    _, ro = c.get(f"/api/narocila/{N['id']}/report?n=1")
    want = 2 * exp_net[top["id"]] + 3 * exp_net[sub["id"]]
    chk.ok(f"order net {ro['net']:.3f} kg = 2 × J-100 + 3 × J-200 = {want:.3f}", close(ro["net"], want), (ro["net"], want))
    _, ro3 = c.get(f"/api/narocila/{N['id']}/report?n=3")
    chk.ok("3 machines = 3 × one machine", close(ro3["net"], 3 * ro["net"]), (ro3["net"], ro["net"]))
    chk.ok("J-300-00 without a kosovnica is named in the issues", "J-300-00" in json.dumps(ro.get("issues", []), ensure_ascii=False), ro.get("issues"))
    _, rs = c.get(f"/api/narocila/{N['id']}/report?n=1&sk=s2")
    chk.ok("only sklop POGON: 3 × J-200", close(rs["net"], 3 * exp_net[sub["id"]]), (rs["net"], 3 * exp_net[sub["id"]]))

    chk.head("intended: Excel exports carry the same totals")
    from openpyxl import load_workbook

    def nums(x):
        wb = load_workbook(io.BytesIO(x), data_only=False)
        out = []
        for ws in wb:
            for row in ws.iter_rows(values_only=True):
                out += [v for v in row if isinstance(v, (int, float))]
        return out
    code, x = c.get(f"/api/narocila/{N['id']}/export.xlsx?n=1")
    chk.ok("order Excel: the order's net mass is in it (±0.5 %)", code == 200 and any(close(v, ro["net"]) for v in nums(x)), ro["net"])
    code, x = c.get(f"/api/artikli/{top['id']}/export.xlsx")
    _, r1 = c.get(f"/api/artikli/{top['id']}/report?n=1")
    chk.ok("artikel Excel: its net mass is in it", code == 200 and any(close(v, r1["net"]) for v in nums(x)), r1["net"])

    chk.head("intended: confirming freezes the order")
    code, cf = c.post(f"/api/narocila/{N['id']}/confirm", {})
    chk.ok("confirmed", code == 200 and cf.get("frozen") is True, (code, cf.get("status")))
    a = c.get(f"/api/artikli/{sub['id']}")[1]
    code, _ = c.put(f"/api/artikli/{sub['id']}", dict(a, lines=[dict(l, qty=l["qty"] * 10) for l in a["lines"]]))
    _, ro_after = c.get(f"/api/narocila/{N['id']}/report?n=1")
    chk.ok("an artikel changed after confirming doesn't change the confirmed order", close(ro_after["net"], ro["net"]), (code, ro_after["net"], ro["net"]))
    _, hist = c.get(f"/api/narocila/{N['id']}")
    chk.ok("order history: saved and confirmed", any("potrjen" in h["text"] for h in hist.get("history", [])), hist.get("history"))

    chk.head("intended: found everywhere")
    for q in ("J-100", "okvir", "512001"):
        _, s = c.get("/api/search?q=" + quote(q))
        chk.ok(f"search '{q}' finds the artikel", "J-100-00" in json.dumps(s, ensure_ascii=False), str(s)[:200])
    for q in ("N26-0900", "kupec", "stroj j"):
        _, s = c.get("/api/narocila?q=" + quote(q))
        chk.ok(f"order search '{q}' finds the order", "N26-0900" in json.dumps(s, ensure_ascii=False), str(s)[:200])
    logs = (srv.tmp / "data" / "logs")
    txt = "".join(f.read_text(encoding="utf-8") for f in logs.glob("*.log")) if logs.is_dir() else ""
    chk.ok("the diagnostic log has the day: order saved, artikli saved, confirmed", "POST /api/narocila 200" in txt and f"/api/narocila/{N['id']}/confirm 200" in txt, txt[-300:])

    # ================================================================== NEWCOMER
    chk.head("newcomer: mistakes through the API")
    code, r = c.call("DELETE", f"/api/materials/{plB['id']}")
    still = c.get(f"/api/materials/{plB['id']}")[0] == 200
    chk.ok("deleting a material (materials are never deleted, only switched off): refused, still there", code in (400, 404, 405, 409) and still, (code, r, still))
    docx = b"PK\x03\x04" + b"word/document.xml" + bytes(200)
    code, r = upload(c, "ponudba.docx", docx)
    chk.ok("a Word file into an artikel: a clear message", code == 400 and len(str(r.get("error", ""))) > 10, (code, r))
    code, r = c.post("/api/narocila", {"number": "", "lines": [{"pos": "1", "drawing_no": "X-1", "qty": 1}]})
    chk.ok("an order without a number: refused with a reason", code == 400 and "števil" in str(r).lower(), (code, r))
    code, r = c.post("/api/narocila", {"number": "N26-0900", "lines": []})
    chk.ok("the same order number again: refused, says it exists", code in (400, 409) and ("obstaja" in str(r).lower() or "že" in str(r).lower()), (code, r))
    for typed in ("pl5", "PL5", "pl 5", "PL  5", "pločevina 5"):
        _, rec = c.get("/api/groups/test?name=" + quote(typed)) if False else (None, None)
    _, s = c.get("/api/materials?q=" + quote("pl5"))
    items = s.get("items", s) if isinstance(s, dict) else s
    chk.ok("'pl5' typed into material search finds PL 5", any(m["name"].replace(" ", "").upper().startswith("PL5") for m in items[:10]), [m["name"] for m in items[:5]])
    _, s = c.get("/api/materials?q=" + quote("pločevina 5"))
    items = s.get("items", s) if isinstance(s, dict) else s
    chk.ok("'pločevina 5' (the word people say) finds a 5 mm plate", any("5" in m["name"] and m.get("calc") == "B" for m in items[:15]), [m["name"] for m in items[:5]])
    code, r = c.post("/api/artikli", {"drawing_no": "NOV-1", "lines": [{"pos": "1", "material_id": plB["id"], "qty": "1,5", "length": "300,5", "width": "200"}]})
    chk.ok("decimal commas: 1,5 pieces and 300,5 mm", code == 200 and r["lines"][0]["qty"] == 1.5 and r["lines"][0]["length"] == 300.5, (code, r.get("lines") if code == 200 else r))
    code, r = c.post("/api/artikli", {"drawing_no": "NOV-2", "lines": [{"pos": "1", "material_id": plB["id"], "qty": "2 kos", "length": "300 mm", "width": "200mm"}]})
    chk.ok("units typed after numbers (2 kos, 300 mm): understood or refused with a message", (code == 200 and r["lines"][0]["length"] == 300 and r["lines"][0]["qty"] == 2)
           or (code == 400 and r.get("error")), (code, r.get("lines") if code == 200 else r))

    # QA 2.23: the server reads typed numbers the same way as the artikel grid, or refuses them
    code, r = c.post("/api/artikli", {"drawing_no": "NOV-3", "lines": [{"pos": "1", "material_id": plB["id"], "qty": "4x", "length": "1.250", "width": "1 000"}]})
    chk.ok("'4x', '1.250' and '1 000' read as on screen: 4 pieces, 1250 × 1000 mm", code == 200 and r["lines"][0]["qty"] == 4
           and r["lines"][0]["length"] == 1250 and r["lines"][0]["width"] == 1000, (code, r.get("lines") if code == 200 else r))
    code, r = c.post("/api/artikli", {"drawing_no": "NOV-4", "lines": [{"pos": "1", "material_id": plB["id"], "qty": "dva", "length": "300"}]})
    chk.ok("a quantity that is not a number ('dva'): refused with a message, not saved as 1", code == 400 and "ni število" in (r.get("error") or ""), (code, r))

    chk.head("newcomer: in the browser")
    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1600, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)[:300]))
        pg.on("dialog", lambda d: d.accept("Novinec") if d.type == "prompt" else d.dismiss())
        pg.goto(srv.base + "/#/domov")
        pg.wait_for_timeout(1500)
        txt = pg.inner_text("#view").upper()
        chk.ok("Domov shows the four starting points by their words", all(w in txt for w in ("NOV ARTIKEL", "OBSTOJEČI ARTIKEL", "NOVO NAROČILO", "OBSTOJEČE NAROČILO")), txt[:300])
        pg.get_by_text("Nov artikel", exact=False).first.click()
        pg.wait_for_timeout(1200)
        chk.ok("'Nov artikel' opens an empty artikel", pg.is_visible("#h_drawing") and pg.input_value("#h_drawing") == "", pg.url)
        pg.click("#a_save")
        pg.wait_for_timeout(700)
        t = pg.text_content("#toast") or ""
        chk.ok("saving before typing anything: the message says what is missing", "risb" in t.lower() or "številk" in t.lower(), t)
        pg.fill("#h_drawing", "NOVINEC-7")
        pg.dispatch_event("#h_drawing", "input")
        naz = pg.locator('[data-f="naziv"]').first
        naz.fill("pl5")
        naz.press("Tab")
        pg.wait_for_timeout(1200)
        chk.ok("'pl5' typed and Tab (as in Excel): the material is taken and length/width can be typed",
               pg.locator('[data-f="l"]').first.is_editable(), naz.input_value())
        # QA 2.23: Tab at once (paste and Tab, a fast typist) – before the list of suggestions has come
        naz = pg.locator('[data-f="naziv"]').nth(1)
        naz.click()
        naz.fill("pl5")
        pg.keyboard.press("Tab")
        pg.keyboard.type("3")
        pg.wait_for_timeout(1500)
        n2 = pg.locator('[data-f="naziv"]').nth(1).input_value()
        q2 = pg.locator('[data-f="qty"]').nth(1).input_value()
        chk.ok("'pl5' and Tab at once: PL 5 taken all the same, and what was typed next stays", "PL 5" in n2.upper()
               and pg.locator('[data-f="l"]').nth(1).is_editable() and q2 == "3", (n2, q2))
        naz = pg.locator('[data-f="naziv"]').first
        naz.click()
        naz.fill("pl5")
        pg.wait_for_timeout(900)
        pg.keyboard.press("Enter")                         # the suggestion list: Enter takes the first
        pg.wait_for_timeout(900)
        chk.ok("'pl5' and Enter: PL 5 taken", "PL 5" in (pg.locator('[data-f="naziv"]').first.input_value() or "").upper()
               and pg.locator('[data-f="l"]').first.is_editable(), pg.locator('[data-f="naziv"]').first.input_value())
        for f, v in (("qty", "2"), ("l", "300,5"), ("w", "200")):
            loc = pg.locator(f'[data-f="{f}"]').first
            if loc.count() and loc.is_editable():
                loc.fill(v)
                loc.press("Tab")
        pg.wait_for_timeout(500)
        pg.click("#a_save")
        pg.wait_for_timeout(1500)
        _, lst = c.get("/api/artikli?q=NOVINEC-7")
        items = lst.get("items", lst) if isinstance(lst, dict) else lst
        a7 = c.get(f"/api/artikli/{items[0]['id']}")[1] if items else {}
        chk.ok("saved with 300,5 mm as 300.5", items and a7.get("lines") and a7["lines"][0]["length"] == 300.5, a7.get("lines"))
        pg.go_back()
        pg.wait_for_timeout(1000)
        pg.go_forward()
        pg.wait_for_timeout(1000)
        _, lst = c.get("/api/artikli?q=NOVINEC-7")
        items = lst.get("items", lst) if isinstance(lst, dict) else lst
        chk.ok("Back and Forward after saving: still one artikel", len([x for x in items if x["drawing_no"] == "NOVINEC-7"]) == 1, len(items))
        pg.goto(srv.base + "/#/domov")
        pg.wait_for_timeout(1000)
        pg.get_by_text("Novo naročilo", exact=False).first.click()
        pg.wait_for_timeout(1200)
        pg.fill("#n_cust", "Kupec novinec")
        pg.dispatch_event("#n_cust", "input")
        pg.click("#n_save")
        pg.wait_for_timeout(700)
        t = pg.text_content("#toast") or ""
        chk.ok("an order saved without a number: the message says so", "števil" in t.lower(), t)
        # QA 2.23: on the workshop sheet an artikel's own lines written after a sub-assembly stayed under that sub-assembly
        _, sh_sub = c.post("/api/artikli", {"drawing_no": "DL-200", "drawing_name": "NOSILEC", "lines": [
            {"pos": "1", "material_id": plB["id"], "qty": 2, "length": 300, "width": 120}]})
        _, sh_top = c.post("/api/artikli", {"drawing_no": "DL-100", "drawing_name": "OKVIR", "lines": [
            {"pos": "1", "material_id": plB["id"], "qty": 1, "length": 800, "width": 400},
            {"pos": "2", "kind": "sub", "child_id": sh_sub["id"], "qty": 2},
            {"pos": "3", "naziv": "VIJAK M10X30", "qty": 8, "unit_mass": 0.03, "calc": "C"}]})
        pg.goto(srv.base + f"/#/tisk/artikel/{sh_top['id']}/delavnica/1")
        pg.wait_for_timeout(1500)
        groups = pg.evaluate("""[...document.querySelectorAll('table.shop')].map((t) => {
            const h = t.previousElementSibling && t.previousElementSibling.matches('h3') ? t.previousElementSibling.textContent : '';
            return [h, [...t.querySelectorAll('tbody tr')].map((r) => r.cells[1].textContent)]; })""")
        own = [g for g in groups if not g[0]]
        sub = [g for g in groups if "DL-200" in g[0]]
        chk.ok("workshop sheet: the artikel's own lines (also the one after the sub-assembly) under the artikel, the sub-assembly's under it",
               len(own) == 1 and sorted(own[0][1]) == sorted([plB["name"], "VIJAK M10X30"]) and len(sub) == 1 and sub[0][1] == [plB["name"]], groups)
        pg.goto(srv.base + "/#/tisk/narocilo/99999/kos/1")
        pg.wait_for_timeout(1500)
        v = pg.inner_text("#view")
        chk.ok("print page of an order that doesn't exist: a message, not an empty page", len(v.strip()) > 10, v[:200])
        pg.goto(srv.base + "/#/neobstaja/xyz")
        pg.wait_for_timeout(1000)
        chk.ok("a mistyped address leads home", pg.url.endswith("#/domov"), pg.url)
        br.close()
    chk.ok("no JavaScript errors", not errs, errs[:6])
