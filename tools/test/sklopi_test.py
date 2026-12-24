"""Suggested sklopi (2.21): a shared list in Nastavitve → Profili podjetij (saved by an admin) and each company's own
(in its profile, kept on export/import), written as lines 'POGON = 1561-03-*; ET-2'; which ones an order gets (its
company's by the customer first, then the shared); on the order: the Sklop column offers them, the Sklopi tab adds
one or all with the lines that fit (drawing number pattern, words of name or note – lines already in a sklop stay),
and an imported order list is put into them."""
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import Server, suite, upload, xlsx  # noqa: E402

from kos import imports  # noqa: E402

with suite("Kosovnice – predlagani sklopi") as (chk, srv):
    c = srv.client()

    chk.head("writing them")
    got = imports.parse_sklopi("pogon = 1561-03-*;  ET-2 \n\nTRANSPORTER\nPogon = x\n  nakladalnik =  ; \n" + "A" * 80)
    chk.ok("lines -> names (upper case, once) and patterns", got[:3] == [{"name": "POGON", "match": ["1561-03-*", "ET-2"]},
           {"name": "TRANSPORTER", "match": []}, {"name": "NAKLADALNIK", "match": []}] and len(got[3]["name"]) == 60, got)

    chk.head("shared list and a company's own")
    code, comp = c.put("/api/company", {"sklopi": "TRANSPORTERJI\nPOGON = *-03-*\nOGRAJE = ograja"})
    chk.ok("shared list saved", code == 200 and [s["name"] for s in comp["sklopi"]] == ["TRANSPORTERJI", "POGON", "OGRAJE"], comp.get("sklopi"))
    code, co = c.post("/api/import/companies", {"name": "STROJAR", "customer": "Strojar d.o.o.",
                                               "rules": {"sklopi": "ELEVATOR = ET-1; ET-2\nPOGON = 1561-*\nPOLŽ = polž"}})
    chk.ok("company's own saved", code == 200 and co["rules"]["sklopi"][0] == {"name": "ELEVATOR", "match": ["ET-1", "ET-2"]}, co.get("rules"))
    _, s1 = c.get("/api/sklopi/predlogi?customer=STROJAR%20d.o.o.%20Celje")
    chk.ok("order of that customer: the company's first, then the shared it lacks", s1["company"] == "STROJAR"
           and [(s["name"], s["from"]) for s in s1["sklopi"]] == [("ELEVATOR", "podjetje"), ("POGON", "podjetje"), ("POLŽ", "podjetje"),
                                                                   ("TRANSPORTERJI", "skupno"), ("OGRAJE", "skupno")], s1)
    chk.ok("the company's POGON pattern wins over the shared one", s1["sklopi"][1]["match"] == ["1561-*"], s1["sklopi"][1])
    _, s2 = c.get("/api/sklopi/predlogi?customer=Nekdo%20drug")
    chk.ok("another customer: only the shared", s2["company"] is None and [s["name"] for s in s2["sklopi"]] == ["TRANSPORTERJI", "POGON", "OGRAJE"], s2)
    _, s3 = c.get(f"/api/sklopi/predlogi?company={co['id']}")
    chk.ok("by company id (an import that found the company)", s3["company"] == "STROJAR", s3["company"])
    _, ex = c.call("GET", f"/api/import/companies/export?id={co['id']}")
    c.post("/api/import/companies/delete", {"id": co["id"]})
    import json
    c.call("POST", "/api/import/companies/import?mode=new", raw=json.dumps(ex).encode(), ctype="application/json")
    back = next(x for x in c.get("/api/import/companies")[1] if x["name"] == "STROJAR")
    chk.ok("kept through export → import", back["rules"]["sklopi"] == co["rules"]["sklopi"], back["rules"].get("sklopi"))
    srv.restart()
    c = srv.client()
    chk.ok("kept after a restart", [s["name"] for s in c.get("/api/company")[1]["sklopi"]] == ["TRANSPORTERJI", "POGON", "OGRAJE"])

    chk.head("only an admin changes the shared list (sign-in on)")
    with Server(signin=True) as s2v:
        adm = s2v.client("Admin")
        adm.post("/api/users", {"name": "Janez", "password": "j4nez", "is_admin": False})
        u = s2v.client("Janez", "j4nez")
        code, r = u.put("/api/company", {"sklopi": "X"})
        chk.ok("a user can't", code == 403, (code, r))
        code, r = u.post("/api/import/companies", {"name": "Moja", "rules": {"sklopi": "MOJ SKLOP"}})
        chk.ok("a user can give a company its own", code == 200 and r["rules"]["sklopi"][0]["name"] == "MOJ SKLOP", (code, r))

    chk.head("screen")
    code, N = c.post("/api/narocila", {"number": "N26-0950", "customer": "Strojar d.o.o.", "lines": [
        {"pos": "1", "drawing_no": "1561-03-01", "name": "GRED", "qty": 1},
        {"pos": "2", "drawing_no": "1561-03-02", "name": "PUŠA", "qty": 2},
        {"pos": "3", "drawing_no": "XT2-DE-02", "name": "BOBEN", "note": "ET-2", "qty": 1},
        {"pos": "4", "drawing_no": "9999-01", "name": "POLŽ TRANSPORTNI", "qty": 1},
        {"pos": "5", "drawing_no": "9999-02", "name": "OGRAJA ZADNJA", "qty": 1},
        {"pos": "6", "drawing_no": "7777-01", "name": "NOSILEC", "qty": 1}]})
    chk.ok("order made", code == 200, (code, N))
    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1600, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(srv.base + f"/#/narocilo/{N['id']}")
        pg.wait_for_timeout(1500)
        opts = pg.evaluate("[...document.querySelectorAll('select[data-sk=\"0\"] optgroup option')].map(o => o.textContent)")
        chk.ok("Sklop column offers the suggestions", opts == ["ELEVATOR", "POGON", "POLŽ", "TRANSPORTERJI", "OGRAJE"], opts)
        pg.select_option('select[data-sk="5"]', "__sug:TRANSPORTERJI")
        pg.wait_for_timeout(400)
        chk.ok("choosing one makes the sklop and puts the line in", pg.evaluate("Nar.n.sklopi.map(s => s.name)") == ["TRANSPORTERJI"]
               and pg.evaluate("Nar.lines[5].sklop") == pg.evaluate("Nar.n.sklopi[0].id"))
        pg.click('[data-tab="sklopi"]')
        pg.wait_for_timeout(800)
        chips = pg.evaluate("[...document.querySelectorAll('[data-sksug]')].map(b => b.dataset.sksug)")
        chk.ok("Sklopi tab: the ones not yet in the order", chips == ["ELEVATOR", "POGON", "POLŽ", "OGRAJE"], chips)
        chk.ok("with the company named", "STROJAR" in pg.text_content(".sk-sug"))
        pg.click('[data-sksug="POGON"]')
        pg.wait_for_timeout(500)
        sk = pg.evaluate("Object.fromEntries(Nar.n.sklopi.map(s => [s.id, s.name]))")
        place = pg.evaluate("Nar.lines.filter(l => l.drawing_no).map(l => l.sklop)")
        chk.ok("one added: POGON with both 1561-* lines", [sk.get(x, "") for x in place] == ["POGON", "POGON", "", "", "", "TRANSPORTERJI"], [sk.get(x, "") for x in place])
        pg.click("#sk_auto")
        pg.wait_for_timeout(500)
        sk = pg.evaluate("Object.fromEntries(Nar.n.sklopi.map(s => [s.id, s.name]))")
        place = [sk.get(x, "") for x in pg.evaluate("Nar.lines.filter(l => l.drawing_no).map(l => l.sklop)")]
        chk.ok("'Razporedi po predlogih': note ET-2 -> ELEVATOR, 'polž' in the name -> POLŽ, 'ograja' -> OGRAJE, the rest kept",
               place == ["POGON", "POGON", "ELEVATOR", "POLŽ", "OGRAJE", "TRANSPORTERJI"], place)
        chk.ok("sklopi without lines are not added", "TRANSPORTERJI" in sk.values() and len(sk) == 5, sk)
        pg.click("#n_save")
        pg.wait_for_timeout(1200)
        n2 = c.get(f"/api/narocila/{N['id']}")[1]
        chk.ok("saved", sorted(s["name"] for s in n2["sklopi"]) == ["ELEVATOR", "OGRAJE", "POGON", "POLŽ", "TRANSPORTERJI"], n2.get("sklopi"))

        # an order list imported into a new order of that customer
        tmp = Path(tempfile.mkdtemp(prefix="kos_sk_"))
        f = tmp / "seznam.xlsx"
        f.write_bytes(xlsx([["Pos", "Zeichnungsnummer", "Benennung", "Menge"], ["1", "1561-03-07", "Gred", "1"], ["2", "8888-01", "Polž", "2"], ["3", "8888-02", "Ploščica", "1"]]))
        pg.goto(srv.base + "/#/narocilo/new")
        pg.wait_for_timeout(1200)
        pg.fill("#n_num", "N26-0951")
        pg.fill("#n_cust", "Strojar d.o.o.")
        pg.dispatch_event("#n_cust", "input")
        pg.dispatch_event("#n_cust", "change")
        pg.set_input_files("#n_imp [data-file]", str(f))
        pg.wait_for_timeout(2000)
        chk.ok("import: 'razporedi po predlaganih sklopih' ticked (2 lines fit)", pg.is_checked("#ni_sug") and "2 postavki ustreza" in pg.text_content("#view"))
        pg.click("#ni_ok")
        pg.wait_for_timeout(600)
        sk = pg.evaluate("Object.fromEntries(Nar.n.sklopi.map(s => [s.id, s.name]))")
        place = [sk.get(x, "") for x in pg.evaluate("Nar.lines.filter(l => l.drawing_no).map(l => l.sklop)")]
        chk.ok("lines put into POGON and POLŽ", place == ["POGON", "POLŽ", ""], place)
        pg.goto(srv.base + "/#/nastavitve")
        pg.wait_for_timeout(1000)
        if pg.is_visible(".askbox"):
            pg.click(".askbox [data-alt], .askbox [data-yes]")
            pg.wait_for_timeout(600)
        pg.click('.ns-nav a[data-sec="uvoz"]')
        pg.wait_for_selector("#u_sk")
        chk.ok("settings show the shared list as text", pg.input_value("#u_sk") == "TRANSPORTERJI\nPOGON = *-03-*\nOGRAJE = ograja", pg.input_value("#u_sk"))
        pg.fill("#u_sk", "TRANSPORTERJI\nPODESTI = podest; lestev")
        pg.click("#u_sksave")
        pg.wait_for_timeout(700)
        chk.ok("saved from the screen", [s["name"] for s in c.get("/api/company")[1]["sklopi"]] == ["TRANSPORTERJI", "PODESTI"])
        pg.click("[data-cedit]")
        pg.wait_for_selector("#co_sk")
        chk.ok("company form shows its list", pg.input_value("#co_sk").startswith("ELEVATOR = ET-1; ET-2"), pg.input_value("#co_sk"))
        pg.fill("#co_sk", "ELEVATOR = ET-1; ET-2\nZALOGOVNIK")
        pg.click("#co_ok")
        pg.wait_for_timeout(800)
        back = next(x for x in c.get("/api/import/companies")[1] if x["name"] == "STROJAR")
        chk.ok("company list saved from the form", [s["name"] for s in back["rules"]["sklopi"]] == ["ELEVATOR", "ZALOGOVNIK"], back["rules"]["sklopi"])
        br.close()
    chk.ok("no JS errors", not errs, errs)
