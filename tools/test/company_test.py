"""COMPANY PROFILES for imports (2.14) and drawing printing, export / import of profiles (2.15): a company groups the table layouts of one sender and holds its rules (rows to
skip, where the list ends, their words for materials, the length unit) and its customer names. At import the company
is found by the header (also one that changed a little), by the order's customer, or chosen by hand; a confirmed
import teaches the layout to the company. Thickness in its own column goes to the name. Screens: the company picker
above the columns, a new company from the import panel, Nastavitve → Uvoz."""
import json
from pathlib import Path
from harness import suite, upload, xlsx

HEAD = ["Teil", "Bez.", "Anz.", "Material", "Abm."]          # 'Bez.' and 'Abm.' are not known header words
ROWS = [["1", "Flachstahl 8x50", "2", "S235JR", "120"],
        ["2", "Bl. 5", "1", "S235JR", "50x40"],
        ["", "Summe", "", "", ""],
        ["Kaufteile", "", "", "", ""],
        ["3", "Schraube M8x20", "4", "8.8", ""]]
MAP = {"0": "pos", "1": "naziv", "2": "qty", "3": "mat", "4": "dims"}


def lines(prev):
    return [(l.get("pos"), l.get("naziv_raw"), l.get("qty"), l.get("length"), l.get("width")) for l in prev.get("lines", [])]


with suite("Kosovnice – profili podjetij pri uvozu") as (chk, srv):
    c = srv.client()
    data = xlsx([["KOSOVNICA FIRMA A"], [], HEAD] + ROWS)

    chk.head("table layout learnt from a confirmed import")
    code, p = upload(c, "a.xlsx", data)
    chk.ok("header found (2 known words), no name column yet -> no lines", code == 200 and p["kind"] == "table" and not p["lines"], (code, p.get("mapping"), p.get("lines")))
    chk.ok("no company, 'auto' selected, company list in the preview", p.get("company") is None and p.get("company_sel") == "auto" and p.get("companies") == [], p.get("company_sel"))
    code, p = c.post("/api/import/remap", {"token": p["token"], "mapping": MAP})
    chk.ok("columns set by hand -> 4 lines (rules not known yet; 'Kaufteile' has no name)", len(p["lines"]) == 4, lines(p))
    c.post("/api/import/profile", {"signature": p["signature"], "mapping": p["mapping"], "headers": p["headers"]})
    code, p = upload(c, "a.xlsx", data)
    chk.ok("same file again: the saved layout is used", p.get("profile_used") and len(p["lines"]) == 4, (p.get("profile_used"), lines(p)))

    chk.head("a header that changed a little")
    head2 = ["Gewicht", "Teil", "Anz.", "Bez.", "Material", "Abm.", "Bemerkung"]
    rows2 = [["1,2", "1", "2", "Flachstahl 8x50", "S235JR", "120", ""], ["0,8", "2", "1", "Bl. 5", "S235JR", "50x40", "x"]]
    code, p2 = upload(c, "a2.xlsx", xlsx([head2] + rows2))
    chk.ok("columns moved and two added: still read by the saved layout", p2.get("profile_used") and
           [(l[0], l[1], l[2]) for l in lines(p2)] == [("1", "Flachstahl 8x50", 2.0), ("2", "Bl. 5", 1.0)], (p2.get("mapping"), lines(p2)))

    chk.head("company profile with rules")
    code, co = c.post("/api/import/companies", {"name": "Firma A", "customer": "Strojna d.o.o.; STROJNA GROUP",
                                                "layout_signature": p["signature"],
                                                "rules": {"skip": ["Summe"], "stop": ["Kaufteile"], "unit": "cm",
                                                          "replace": [["Flachstahl", "lama"], ["Bl.", "PL"]]}})
    chk.ok("company saved", code == 200 and co.get("id") and co["rules"]["unit"] == "cm", (code, co))
    code, r = c.post("/api/import/companies", {"name": "firma a"})
    chk.ok("same name again refused", code == 400 and "že obstaja" in str(r), (code, r))
    code, r = c.post("/api/import/companies", {"name": "  "})
    chk.ok("empty name refused", code == 400, (code, r))
    _, lays = c.get("/api/import/profiles")
    chk.ok("the import's layout went to the company", any(l["company_id"] == co["id"] and l["company"] == "Firma A" for l in lays), lays)
    _, cos = c.get("/api/import/companies")
    chk.ok("company list: 1 layout", cos and cos[0]["layouts"] == 1 and cos[0]["customer"] == "Strojna d.o.o.; STROJNA GROUP", cos)

    code, p = upload(c, "a.xlsx", data)
    L = lines(p)
    chk.ok("company found by the header", (p.get("company") or {}).get("name") == "Firma A" and p["company"]["reason"] == "glava", p.get("company"))
    chk.ok("'Summe' skipped and everything from 'Kaufteile' on left out", [x[0] for x in L] == ["1", "2"], L)
    chk.ok("their words -> ours: 'Flachstahl 8x50' -> 'lama 8x50', 'Bl. 5' -> 'PL 5'", [x[1] for x in L] == ["lama 8x50", "PL 5"], L)
    chk.ok("lengths in cm -> mm (120 -> 1200, 50x40 -> 500x400)", L[0][3] == 1200 and (L[1][3], L[1][4]) == (500, 400), L)
    m0, m1 = p["lines"][0].get("material") or {}, p["lines"][1].get("material") or {}
    chk.ok("materials recognised after the words: a flat bar and a 5 mm sheet", m0.get("calc") == "A" and m1.get("calc") == "B" and "5" in (m1.get("name") or ""), (m0, m1))
    code, p2 = upload(c, "a2.xlsx", xlsx([head2] + rows2))
    chk.ok("changed header: same company, 'po podobni glavi'", (p2.get("company") or {}).get("reason") == "podobna glava", p2.get("company"))
    code, pn = c.post("/api/import/remap", {"token": p["token"], "company": 0})
    chk.ok("'brez profila': no company, no saved layout (keyword header has no name column -> no lines)", pn.get("company") is None and pn.get("company_sel") == 0 and
           len(pn["lines"]) == 0, (pn.get("company"), lines(pn)))   # the keyword header has no name column
    code, pm = c.post("/api/import/remap", {"token": p["token"], "company": "auto", "mapping": MAP})
    chk.ok("columns changed by hand keep the company's rules", (pm.get("company") or {}).get("name") == "Firma A" and len(pm["lines"]) == 2, lines(pm))

    chk.head("company by the order's customer")
    other = xlsx([["Pos.", "Benennung", "Menge", "Länge"], ["1", "Flachstahl 10x60", "3", "50"], ["", "Summe", "", ""]])
    code, p3 = upload(c, "b.xlsx", other, extra="&customer=" + "STROJNA%20d.o.o.%20Maribor")
    chk.ok("unknown header, order customer 'STROJNA d.o.o. Maribor' -> Firma A by the customer",
           (p3.get("company") or {}).get("name") == "Firma A" and p3["company"]["reason"] == "kupec", p3.get("company"))
    chk.ok("its rules apply (Summe skipped, cm, words)", lines(p3) == [("1", "lama 10x60", 3.0, 500.0, None)], lines(p3))
    code, p3b = upload(c, "b.xlsx", other, extra="&customer=DRUGI%20KUPEC")
    chk.ok("another customer: no company, plain reading", p3b.get("company") is None and len(p3b["lines"]) == 2, (p3b.get("company"), lines(p3b)))
    code, p3c = upload(c, "b.xlsx", other, extra=f"&company={co['id']}")
    chk.ok("company chosen by hand", (p3c.get("company") or {}).get("reason") == "izbrano" and len(p3c["lines"]) == 1, p3c.get("company"))
    c.post("/api/import/profile", {"signature": p3["signature"], "mapping": p3["mapping"], "headers": p3["headers"], "company_id": co["id"]})
    code, p3d = upload(c, "b.xlsx", other)
    chk.ok("confirmed once: next time found by the header, without the customer", (p3d.get("company") or {}).get("reason") == "glava", p3d.get("company"))

    chk.head("order import (list of drawings)")
    order = xlsx([["Pos.", "Zeichnungsnr.", "Benennung", "Menge"], ["1", "Z-100", "Flachstahl Halter", "2"], ["", "Summe", "", ""]])
    code, po = upload(c, "o.xlsx", order, purpose="narocilo", extra="&customer=Strojna")
    chk.ok("order list: company by customer, 'Summe' skipped, names NOT changed by material words",
           (po.get("company") or {}).get("name") == "Firma A" and [(l["drawing_no"], l["name"]) for l in po["lines"]] == [("Z-100", "Flachstahl Halter")],
           (po.get("company"), [(l.get("drawing_no"), l.get("name")) for l in po.get("lines", [])]))

    chk.head("thickness in its own column")
    th = xlsx([["Poz.", "Naziv", "Debelina", "Kos", "Dolžina", "Širina"],
               ["1", "Pločevina", "5", "1", "200", "100"], ["2", "PL 8", "8", "1", "100", "100"], ["3", "Pločevina", "2,5", "1", "10", "10"]])
    code, pt = upload(c, "t.xlsx", th)
    chk.ok("'Debelina' recognised as its own column", "thick" in pt["mapping"].values(), pt["mapping"])
    chk.ok("thickness added to the name, not twice", [l["naziv_raw"] for l in pt["lines"]] == ["Pločevina 5", "PL 8", "Pločevina 2,5"], [l["naziv_raw"] for l in pt["lines"]])
    chk.ok("'Pločevina 5' -> a sheet", (pt["lines"][0].get("material") or {}).get("calc") == "B", pt["lines"][0].get("material"))

    chk.head("company print settings for drawings")
    root = srv.tmp / "NAROCILA"
    rd = root / "N26-0001 Stroj" / "RISBE"
    rd.mkdir(parents=True)
    for n in ("Z-1", "Z-2", "Z-3"):
        (rd / f"{n}.dxf").write_text("0\nEOF\n")
    _, comp = c.get("/api/company")
    comp["drawings"]["root"] = str(root)
    code, _ = c.put("/api/company", comp)
    drw = [{"drawing_no": "Z-1"}, {"drawing_no": "Z-1ZR"}, {"drawing_no": "Z-2SP"}, {"drawing_no": "Z-3"}]
    code, pl = c.post("/api/risbe/plan", {"number": "N26-0001", "drawings": drw, "customer": "Strojna d.o.o."})
    chk.ok("company without own print settings: the shared ones", code == 200 and pl["print"]["company"] == "" and pl["print"]["a3"] is True and pl["print"]["copies"] == 1, pl.get("print"))
    chk.ok("shared: Z-1ZR printed with Z-1, Z-2SP has no file", [(r["drawing_no"], r.get("also"), r["file"]) for r in pl["rows"]] ==
           [("Z-1", ["Z-1ZR"], "Z-1.dxf"), ("Z-2SP", None, ""), ("Z-3", None, "Z-3.dxf")], [(r["drawing_no"], r.get("also"), r["file"]) for r in pl["rows"]])
    _, cos = c.get("/api/import/companies")
    rules = dict(cos[0]["rules"], print={"own": True, "a4": True, "a3": False, "other": True, "inventor_only": False, "mirror": True,
                                         "mirror_suffix": "zr, sp;;x-y", "copies": "2"})
    code, cop = c.post("/api/import/companies", {"id": co["id"], "name": "Firma A", "customer": cos[0]["customer"], "rules": rules})
    chk.ok("own print settings saved and cleaned (suffixes ZR; SP; XY, copies 2)", code == 200 and cop["rules"]["print"] ==
           {"own": True, "a4": True, "a3": False, "other": True, "inventor_only": False, "mirror": True, "mirror_suffix": "ZR; SP; XY", "copies": 2}, cop.get("rules"))
    chk.ok("the other rules stay", cop["rules"]["skip"] == ["Summe"] and cop["rules"]["unit"] == "cm", cop["rules"])
    code, pl = c.post("/api/risbe/plan", {"number": "N26-0001", "drawings": drw, "customer": "Strojna d.o.o."})
    chk.ok("order for that customer: the company's settings", pl["print"]["company"] == "Firma A" and pl["print"]["a3"] is False and pl["print"]["copies"] == 2
           and pl["print"]["inventor_only"] is False, pl["print"])
    chk.ok("their mirror suffix SP: Z-2SP printed with Z-2", [(r["drawing_no"], r.get("also")) for r in pl["rows"]] == [("Z-1", ["Z-1ZR"]), ("Z-2", ["Z-2SP"]), ("Z-3", None)],
           [(r["drawing_no"], r.get("also")) for r in pl["rows"]])
    code, pl = c.post("/api/risbe/plan", {"number": "N26-0001", "drawings": drw, "customer": "Drugi kupec"})
    chk.ok("another customer: shared settings", pl["print"]["company"] == "" and pl["print"]["a3"] is True, pl["print"])
    code, pl = c.post("/api/risbe/plan", {"number": "N26-0001", "drawings": drw})
    chk.ok("no customer (older page): shared settings", code == 200 and pl["print"]["company"] == "", pl.get("print"))

    chk.head("old profiles, assigning, deleting")
    old = xlsx([["Pozicija", "Opis", "Kol", "Kaj"], ["1", "lama 8x50", "1", "x"]])
    code, po1 = upload(c, "old.xlsx", old)
    c.post("/api/import/profile", {"signature": po1["signature"], "mapping": {"0": "pos", "1": "naziv", "2": "qty", "3": "note"}})   # client before 2.14
    code, po2 = upload(c, "old.xlsx", old)
    chk.ok("a layout saved without header cells (before 2.14) still works", po2.get("profile_used") and "note" in po2["mapping"].values(), po2.get("mapping"))
    _, lays = c.get("/api/import/profiles")
    lid = next(l["id"] for l in lays if l["signature"] == po1["signature"])
    code, _ = c.post("/api/import/profiles/assign", {"id": lid, "company_id": co["id"]})
    _, cos = c.get("/api/import/companies")
    chk.ok("layout assigned to the company in Nastavitve", code == 200 and cos[0]["layouts"] == 3, cos)
    code, r = c.post("/api/import/profiles/assign", {"id": lid, "company_id": 99999})
    chk.ok("assign to a missing company refused", code == 400, (code, r))
    chk.head("export")
    code, exp = c.get("/api/import/companies/export")
    chk.ok("export of all: format, the company with its 3 layouts and rules", code == 200 and exp.get("format") == "kosovnice-profili-podjetij" and len(exp["companies"]) == 1
           and len(exp["companies"][0]["layouts"]) == 3 and exp["companies"][0]["rules"]["print"]["copies"] == 2, (code, str(exp)[:300]))
    chk.ok("export of all has the list of layouts without a company (none now)", exp.get("layouts") == [], exp.get("layouts"))
    code, exp1 = c.get(f"/api/import/companies/export?id={co['id']}")
    chk.ok("export of one company: no loose layouts", code == 200 and len(exp1["companies"]) == 1 and "layouts" not in exp1, str(exp1)[:200])
    code, r = c.get("/api/import/companies/export?id=99999")
    chk.ok("export of a missing company refused", code == 400, (code, r))
    code, co2 = c.post("/api/import/companies", {"id": co["id"], "name": "Firma A d.o.o.", "customer": "Strojna", "rules": {"unit": "mm", "skip": ["Summe"]}})
    chk.ok("company changed (renamed, rules)", code == 200 and co2["name"] == "Firma A d.o.o." and co2["rules"]["replace"] == [], co2)
    code, _ = c.post("/api/import/companies/delete", {"id": co["id"]})
    _, lays = c.get("/api/import/profiles")
    _, cos = c.get("/api/import/companies")
    chk.ok("company deleted, its layouts kept without a company", code == 200 and cos == [] and lays and all(l["company_id"] is None for l in lays), (cos, lays))
    code, _ = c.post("/api/import/profiles/delete", {"id": lid})
    _, lays2 = c.get("/api/import/profiles")
    chk.ok("layout deleted by id", len(lays2) == len(lays) - 1)

    chk.head("import from a file")
    raw = json.dumps(exp).encode()
    imp = lambda mode, b=raw: c.call("POST", f"/api/import/companies/import?mode={mode}", raw=b, ctype="application/json")
    code, r = imp("check")
    chk.ok("check: 1 new company, 1 layout new, 2 of ours (left without a company) go to it", code == 200 and r["companies_new"] == ["Firma A"] and
           r["layouts_new"] == 1 and r["layouts_changed"] == 2, r)
    _, cos = c.get("/api/import/companies")
    chk.ok("check changes nothing", cos == [], cos)
    code, r = imp("new")
    _, cos = c.get("/api/import/companies")
    _, lays = c.get("/api/import/profiles")
    chk.ok("imported: Firma A back with its rules and 3 layouts", code == 200 and len(cos) == 1 and cos[0]["name"] == "Firma A" and cos[0]["layouts"] == 3
           and cos[0]["rules"]["print"]["mirror_suffix"] == "ZR; SP; XY" and cos[0]["rules"]["replace"] == [["Flachstahl", "lama"], ["Bl.", "PL"]], (r, cos))
    code, p = upload(c, "a.xlsx", data)
    chk.ok("the imported profile reads the file as before", (p.get("company") or {}).get("name") == "Firma A" and [x[1] for x in lines(p)] == ["lama 8x50", "PL 5"], lines(p))
    code, r = imp("check")
    chk.ok("same file again: the company exists, nothing new", r["companies_existing"] == ["Firma A"] and r["companies_new"] == [] and r["layouts_new"] == 0, r)
    c.post("/api/import/companies", {"id": cos[0]["id"], "name": "Firma A", "customer": "X", "rules": {"unit": "m"}})
    imp("new")
    _, cos = c.get("/api/import/companies")
    chk.ok("'Dodaj samo novo' keeps our changed rules", cos[0]["customer"] == "X" and cos[0]["rules"]["unit"] == "m", cos[0])
    imp("replace")
    _, cos = c.get("/api/import/companies")
    chk.ok("'Zamenjaj obstoječe' takes the file's rules", cos[0]["customer"] == "Strojna d.o.o.; STROJNA GROUP" and cos[0]["rules"]["unit"] == "cm", cos[0])
    bad = dict(exp, companies=[{"name": "Z", "customer": "", "rules": {"unit": "km", "replace": ["a = b", 5]},
                               "layouts": [{"headers": ["A", "B"], "mapping": {"0": "naziv", "1": "evil"}}, {"mapping": "x"}, 7]}, "nonsense"])
    code, r = imp("new", json.dumps(bad).encode())
    _, cos = c.get("/api/import/companies")
    z = next((x for x in cos if x["name"] == "Z"), None)
    chk.ok("odd content cleaned: unit mm, 'a = b' kept, unknown field dropped, bad entries skipped",
           code == 200 and z and z["rules"]["unit"] == "mm" and z["rules"]["replace"] == [["a", "b"]] and r["layouts_new"] == 1, (code, r, z))
    code, r = imp("new", b'{"format": "something else"}')
    chk.ok("not a profiles file: refused", code == 400 and "profili" in str(r), (code, r))
    code, r = imp("new", b"\x00\x01 not json")
    chk.ok("not JSON: refused", code == 400, (code, r))
    code, r = imp("everything")
    chk.ok("unknown mode refused", code == 400, (code, r))
    # clean up for the screens: no companies, no layouts
    for x in c.get("/api/import/companies")[1]:
        c.post("/api/import/companies/delete", {"id": x["id"]})
    for x in c.get("/api/import/profiles")[1]:
        c.post("/api/import/profiles/delete", {"id": x["id"]})

    chk.head("screen")
    from playwright.sync_api import sync_playwright
    errs = []
    shots = Path(__file__).resolve().parents[2] / "test_screens"
    shots.mkdir(exist_ok=True)
    f = srv.tmp / "firma.xlsx"
    f.write_bytes(data)
    with sync_playwright() as pw:
        br = pw.chromium.launch(); pg = br.new_page(viewport={"width": 1600, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(srv.base + "/#/artikel/new"); pg.wait_for_timeout(1200)
        pg.set_input_files("#a_imp [data-file]", str(f)); pg.wait_for_timeout(1500)
        chk.ok("company picker above the columns, nothing recognised", pg.locator("[data-co]").count() == 1 and "ni prepoznano" in pg.text_content("#view"))
        pg.select_option("[data-co]", "new"); pg.wait_for_timeout(500)
        chk.ok("'+ novo podjetje…' opens the company form", pg.is_visible("#co_name"))
        pg.fill("#co_name", "Firma B"); pg.fill("#co_skip", "Summe"); pg.fill("#co_stop", "Kaufteile")
        pg.fill("#co_rep", "Flachstahl = lama\nBl. = PL"); pg.click('#co_unit [data-v="cm"]')
        pg.click("#co_ok"); pg.wait_for_timeout(1500)
        txt = pg.text_content("#view")
        chk.ok("after saving: Firma B used on the table on screen (izbrano)", "Firma B" in txt and pg.input_value("[data-co]") != "auto", txt[:400])
        for k, v in MAP.items():
            pg.select_option(f'[data-map="{k}"]', v); pg.wait_for_timeout(500)
        txt = pg.text_content("#view")
        chk.ok("rules applied on screen: lama 8x50, PL 5, no Summe / Schraube", "lama 8x50" in txt and "PL 5" in txt and "Summe" not in txt and "Schraube" not in txt, txt[:800])
        pg.screenshot(path=str(shots / "company_import.png"))
        pg.click("#ri_ok"); pg.wait_for_timeout(1000)
        _, lays = c.get("/api/import/profiles")
        chk.ok("confirming the import saved the layout under Firma B", any(l["company"] == "Firma B" for l in lays), lays)
        # same file again in a new artikel: found by the header
        pg.goto(srv.base + "/#/artikel/new"); pg.wait_for_timeout(1000)
        if pg.is_visible(".askbox"):
            pg.click(".askbox [data-alt], .askbox [data-yes]"); pg.wait_for_timeout(800)
        pg.set_input_files("#a_imp [data-file]", str(f)); pg.wait_for_timeout(1500)
        txt = pg.text_content("#view")
        chk.ok("again: 'samodejno – Firma B', po glavi tabele", "samodejno – Firma B" in txt and "po glavi tabele" in txt, txt[:500])
        pg.select_option("[data-co]", "0"); pg.wait_for_timeout(800)
        chk.ok("'— brez profila —' drops the company", "brez pravil podjetja" in pg.text_content("#view"))
        pg.select_option("[data-co]", "auto"); pg.wait_for_timeout(800)
        pg.click("[data-coedit]"); pg.wait_for_timeout(500)
        chk.ok("'uredi' opens the company with its rules", pg.input_value("#co_name") == "Firma B" and "Flachstahl = lama" in pg.input_value("#co_rep"))
        pg.fill("#co_cust", "Kupec B"); pg.click("#co_ok"); pg.wait_for_timeout(1000)
        _, cos = c.get("/api/import/companies")
        chk.ok("customer saved from the import panel", any(x["customer"] == "Kupec B" for x in cos), cos)
        # Nastavitve → Uvoz
        pg.goto(srv.base + "/#/nastavitve"); pg.wait_for_timeout(1200)
        if pg.is_visible(".askbox"):
            pg.click(".askbox [data-alt], .askbox [data-yes]"); pg.wait_for_timeout(1000)
        pg.click('.ns-nav a[data-sec="uvoz"]'); pg.wait_for_timeout(1000)
        txt = pg.text_content("#view")
        chk.ok("Nastavitve → Profili podjetij lists the company and the layouts", "Profili podjetij" in txt and "Firma B" in txt and "Shranjene oblike tabel" in txt, txt[:600])
        chk.ok("no 'Shrani skupne nastavitve' button there (saved at once)", pg.locator("#ns_save").count() == 0)

        pg.click("#u_new"); pg.wait_for_timeout(400)
        pg.fill("#co_name", "Firma C"); pg.fill("#co_rep", "brez enačaja")
        chk.ok("print section hidden until 'lastne nastavitve'", not pg.is_visible("#co_print"))
        pg.check("#co_pown"); pg.uncheck('#co_print [data-pk="a3"]'); pg.fill("#co_msuf", "ZR; SP"); pg.fill("#co_copies", "3")
        pg.screenshot(path=str(shots / "company_form.png"))
        pg.click("#co_ok"); pg.wait_for_timeout(500)
        chk.ok("a word line without '=' is refused, form stays open", pg.is_visible("#co_name"))
        pg.fill("#co_rep", ""); pg.click("#co_ok"); pg.wait_for_timeout(1000)
        chk.ok("Firma C added in Nastavitve", "Firma C" in pg.text_content("#u_co"))
        _, cos = c.get("/api/import/companies")
        fc = next(x for x in cos if x["name"] == "Firma C")
        chk.ok("its own print settings saved from the form", fc["rules"]["print"]["own"] and fc["rules"]["print"]["a3"] is False
               and fc["rules"]["print"]["copies"] == 3 and fc["rules"]["print"]["mirror_suffix"] == "ZR; SP", fc["rules"]["print"])
        chk.ok("print settings shown in the list", "tisk: A4" in pg.text_content("#u_co") and "zrcaljeni ZR; SP" in pg.text_content("#u_co") and "3×" in pg.text_content("#u_co"), pg.text_content("#u_co"))
        with pg.expect_download() as dl:
            pg.click("#u_exp")
        ef = srv.tmp / "export.json"
        dl.value.save_as(str(ef))
        ej = json.loads(ef.read_text(encoding="utf-8"))
        chk.ok("'Izvozi vse…' downloads the profiles file", ej["format"] == "kosovnice-profili-podjetij" and {x["name"] for x in ej["companies"]} == {"Firma B", "Firma C"}
               and dl.value.suggested_filename.endswith(".json"), dl.value.suggested_filename)
        pg.select_option("[data-lco='0']", label="Firma C"); pg.wait_for_timeout(1000)
        _, lays = c.get("/api/import/profiles")
        chk.ok("layout moved to Firma C from the list", lays[0]["company"] == "Firma C", lays[0])
        pg.click("[data-cedit='1']"); pg.wait_for_timeout(400)   # sorted by name: Firma B, Firma C
        pg.click("#co_del"); pg.wait_for_timeout(400)
        pg.click(".askbox [data-yes]"); pg.wait_for_timeout(1000)
        chk.ok("company deleted with the in-app question", "Firma C" not in pg.text_content("#u_co"), pg.text_content("#u_co"))
        pg.set_input_files("#u_imp", str(ef)); pg.wait_for_timeout(1000)
        chk.ok("import from the file asks: 1 new, 1 existing", pg.is_visible(".askbox") and "Nova podjetja (1): Firma C" in pg.text_content(".askbox")
               and "Že obstajajo (1): Firma B" in pg.text_content(".askbox"), pg.text_content(".askbox") if pg.is_visible(".askbox") else "")
        pg.click(".askbox [data-alt]"); pg.wait_for_timeout(1200)
        pg.screenshot(path=str(shots / "company_settings.png"))
        chk.ok("'Dodaj samo novo': Firma C back", "Firma C" in pg.text_content("#u_co"), pg.text_content("#u_co"))
        br.close()
    chk.ok("no JS errors", not errs, errs)
