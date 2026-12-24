"""Company profiles end to end (2.19.2): which company an order's customer picks (whole words – SISTEM is not STEM,
the longest name wins, a company without customer names is found only by its tables), a company's rules on BOM and
order imports and its print settings on the drawings page, what renaming and deleting do, patterns refused on save
(broken, nested repeats, too slow) and left out of an imported file, an export → import that keeps every rule as it
was, and the header reading fixes ('Standard / Št. risbe')."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import suite, upload, xlsx  # noqa: E402

from kos import imports  # noqa: E402

with suite("Kosovnice – profili podjetij: tok podatkov in ohranjanje") as (chk, srv):
    c = srv.client()

    def company(name, customer="", **rules):
        code, r = c.post("/api/import/companies", {"name": name, "customer": customer, "rules": rules})
        assert code == 200, (code, r)
        return r

    def who(p):
        return ((p.get("company") or {}).get("name"), (p.get("company") or {}).get("reason"))

    table = xlsx([["Pos.", "Bezeichnung", "Stk", "Länge"], ["1", "Flachstahl 8x50", "2", "50"]])

    chk.head("which company an order's customer picks")
    stem = company("STEM", "STEM d.o.o.", unit="cm")
    company("Strojna", "Strojna d.o.o.", unit="m")
    company("Strojna group", "Strojna group Maribor", unit="mm", skip=["x"])
    company("Brez kupca", "", unit="cm")
    for cust, want in (("SISTEM d.o.o.", None), ("stem d.o.o., Ljubljana", "STEM"), ("STEM", "STEM"),
                       ("Strojna d.o.o. Maribor", "Strojna"), ("STROJNA GROUP MARIBOR", "Strojna group"),
                       ("Strojnarstvo Novak", None), ("d.o.o.", None), ("", None)):
        from urllib.parse import quote
        _, p = upload(c, "t.xlsx", table, extra="&customer=" + quote(cust))
        chk.ok(f"customer {cust!r} -> {want}", who(p)[0] == want and (want is None or who(p)[1] == "kupec"), who(p))
    _, p = upload(c, "t.xlsx", table, extra="&customer=STEM")
    chk.ok("STEM's rules apply (cm: 50 -> 500 mm)", p["lines"] and p["lines"][0].get("length") == 500, [l.get("length") for l in p["lines"]])

    chk.head("rename and delete")
    code, r = c.post("/api/import/companies", {"id": stem["id"], "name": "strojna", "customer": "STEM d.o.o."})
    chk.ok("rename to a name in use (other case) refused", code == 400 and "že obstaja" in str(r), (code, r))
    code, r = c.post("/api/import/companies", {"id": stem["id"], "name": "STEM Tehnika", "customer": "STEM d.o.o.", "rules": {"unit": "cm"}})
    chk.ok("renamed", code == 200 and r["name"] == "STEM Tehnika", r)
    _, p = upload(c, "t.xlsx", table, extra="&customer=STEM")
    chk.ok("orders of that customer get the renamed company", who(p)[0] == "STEM Tehnika", who(p))
    c.post("/api/import/profile", {"signature": p["signature"], "mapping": p["mapping"], "headers": p["headers"], "company_id": stem["id"]})
    _, p = upload(c, "t.xlsx", table)
    chk.ok("its table learnt: found by the header without the customer", who(p) == ("STEM Tehnika", "glava"), who(p))
    code, r = c.post("/api/import/companies", {"id": 99999, "name": "Nikogar"})
    chk.ok("saving a company that is gone refused", code == 400, (code, r))

    chk.head("an order list (narocilo) learns the layout too")
    olist = xlsx([["Pos", "Zeichnungsnummer", "Benennung", "Menge"], ["1", "S-100", "Halter", "2"], ["2", "S-200", "Platte", "1"]])
    _, po = upload(c, "o.xlsx", olist, purpose="narocilo", extra="&customer=Strojna%20d.o.o.")
    chk.ok("order list: company by the customer", who(po) == ("Strojna", "kupec") and [l["drawing_no"] for l in po["lines"]] == ["S-100", "S-200"], (who(po), po.get("lines")))
    strojna = next(x for x in c.get("/api/import/companies")[1] if x["name"] == "Strojna")
    c.post("/api/import/profile", {"signature": po["signature"], "mapping": po["mapping"], "headers": po["headers"], "company_id": strojna["id"]})
    _, po2 = upload(c, "o.xlsx", olist, purpose="narocilo")
    chk.ok("next time: by the header", who(po2) == ("Strojna", "glava"), who(po2))

    chk.head("print settings follow the customer")
    root = srv.tmp / "NAR"
    rd = root / "N26-0500 Stroj" / "RISBE"
    rd.mkdir(parents=True)
    (rd / "A-1.dxf").write_text("0\nEOF\n")
    _, comp = c.get("/api/company")
    comp["drawings"]["root"] = str(root)
    c.put("/api/company", comp)
    code, r = c.post("/api/import/companies", {"id": strojna["id"], "name": "Strojna", "customer": "Strojna d.o.o.",
                                               "rules": dict(strojna["rules"], print={"own": True, "a4": True, "a3": False, "copies": 3})})
    chk.ok("print settings saved to the company", code == 200 and r["rules"]["print"]["own"], (code, r))
    _, pl = c.post("/api/risbe/plan", {"number": "N26-0500", "drawings": [{"drawing_no": "A-1"}], "customer": "STROJNA d.o.o."})
    chk.ok("the company's own print settings", pl["print"]["company"] == "Strojna" and pl["print"]["copies"] == 3 and pl["print"]["a3"] is False, pl["print"])
    _, pl = c.post("/api/risbe/plan", {"number": "N26-0500", "drawings": [{"drawing_no": "A-1"}], "customer": "SISTEM d.o.o."})
    chk.ok("a look-alike customer gets the shared ones", pl["print"]["company"] == "", pl["print"])
    c.post("/api/import/companies/delete", {"id": strojna["id"]})
    _, pl = c.post("/api/risbe/plan", {"number": "N26-0500", "drawings": [{"drawing_no": "A-1"}], "customer": "STROJNA d.o.o."})
    chk.ok("company deleted: the shared settings again", pl["print"]["company"] == "" and pl["print"]["copies"] == 1, pl["print"])
    _, po3 = upload(c, "o.xlsx", olist, purpose="narocilo")
    chk.ok("its order-list layout still reads the table (without a company)", po3.get("profile_used") and who(po3)[0] is None
           and [l["drawing_no"] for l in po3["lines"]] == ["S-100", "S-200"], (po3.get("profile_used"), who(po3)))

    chk.head("patterns refused when saving")
    for pat, why in (("re:PL (\\d+", "ni veljaven"), ("re:(\\d+x)+5", "ponavlja skupino"), ("re:(a|aa)+$", "prepočasen"),
                     ("re:L (\\d+) = L \\1x\\3", "skupino 3")):
        a, b = pat.split(" = ") if " = " in pat else (pat, "x")
        code, r = c.post("/api/import/companies", {"name": "Vzorci", "rules": {"replace": [[a, b]]}})
        chk.ok(f"{a} refused: {why}", code == 400 and why in str(r), (code, r))
    chk.ok("nothing was saved", not any(x["name"] == "Vzorci" for x in c.get("/api/import/companies")[1]))
    t = time.time()
    code, r = c.post("/api/import/companies", {"name": "Vzorci", "rules": {"replace": [["re:Kotnik enak\\. 0*(\\d+)x(\\d+)", "L \\1x\\1x\\2"]]}})
    chk.ok("a usual pattern is saved quickly", code == 200 and time.time() - t < 1.5, (code, r, time.time() - t))

    chk.head("export → import keeps every rule")
    rules = {"skip": ["Summe", "Gesamt Ø"], "stop": ["Kaufteile"], "unit": "cm",
             "replace": [["Flachstahl", "lama"], ["re:Rohr (\\d+)x(\\d+)", "Cev \\1x\\2"], ["Ø", "D"], ["re:Bl\\.? ?(\\d+)", "PL \\g<1>"]],
             "print": {"own": True, "a4": True, "a3": True, "other": True, "inventor_only": False, "mirror": True, "mirror_suffix": "ZR; SP", "copies": 2}}
    code, rc = c.post("/api/import/companies", {"name": "Čevljar Š.", "customer": "Čevljar d.o.o.; ČEV", "rules": rules})
    chk.ok("company with every kind of rule saved", code == 200, (code, rc))
    code, exp = c.call("GET", f"/api/import/companies/export?id={rc['id']}")
    exp = json.loads(exp) if isinstance(exp, (bytes, str)) else exp
    c.post("/api/import/companies/delete", {"id": rc["id"]})
    code, r = c.call("POST", "/api/import/companies/import?mode=new", raw=json.dumps(exp, ensure_ascii=False).encode(), ctype="application/json")
    back = next((x for x in c.get("/api/import/companies")[1] if x["name"] == "Čevljar Š."), None)
    chk.ok("back exactly as it was (names, customer, rules, print)", back and back["customer"] == rc["customer"] and back["rules"] == rc["rules"]
           and rc["rules"]["replace"] == rules["replace"], (back, rc.get("rules")))

    chk.head("an imported file with bad patterns")
    bad = {"format": "kosovnice-profili-podjetij", "version": 1, "companies": [{"name": "Uvožena", "rules": {
        "unit": "m", "replace": [["lama", "LAMA"], ["re:(\\d+)+x", "a"], ["re:(a|aa)+$", "b"], ["re:[x", "c"], ["re:PL (\\d+)", "PL \\1"]]}}]}
    body = json.dumps(bad).encode()
    code, r = c.call("POST", "/api/import/companies/import?mode=check", raw=body, ctype="application/json")
    chk.ok("the check lists the 3 patterns left out", code == 200 and len(r.get("rules_dropped", [])) == 3, r)
    code, r = c.call("POST", "/api/import/companies/import?mode=new", raw=body, ctype="application/json")
    u = next((x for x in c.get("/api/import/companies")[1] if x["name"] == "Uvožena"), {})
    chk.ok("imported with the good rules only", u.get("rules", {}).get("replace") == [["lama", "LAMA"], ["re:PL (\\d+)", "PL \\1"]]
           and u["rules"]["unit"] == "m", u.get("rules"))
    _, p = upload(c, "l.xlsx", xlsx([["Pos.", "Bezeichnung", "Stk"], ["1", "a" * 40 + "!", "1"]]), extra=f"&company={u.get('id')}")
    chk.ok("a long odd name reads fine with its rules", len(p.get("lines", [])) == 1)

    chk.head("reading fixes")
    for text, want in (("Standard/št.risbe", "drawing_no"), ("Št. risbe", "drawing_no"), ("Masa 1 kos", "mass"), ("Naziv - oblika", "naziv"),
                       ("Blechdicke", "thick")):
        got = imports._field_for(text)
        chk.ok(f"header {text!r} -> {want}", got == want, got)
    for p_, want in (("(a+)+", True), ("(\\d+x)*", True), ("([a-z]*)*", True), ("(\\d{2,})+", True), ("(\\d{3})+", False),
                     ("(a|b)+", False), ("Kotnik enak\\. 0*(\\d+)x(\\d+)", False), ("VIJAK M(\\d+)x(\\d+)", False)):
        chk.ok(f"nested repeat {p_!r}: {want}", bool(imports._nested_repeat(p_)) == want)

    chk.head("only an admin deletes or replaces companies (sign-in on)")
    from harness import Server
    with Server(signin=True) as s2:
        adm = s2.client("Admin")
        adm.post("/api/users", {"name": "Janez", "password": "j4nez", "is_admin": False})
        u = s2.client("Janez", "j4nez")
        code, co = u.post("/api/import/companies", {"name": "Janezova", "customer": "JK", "rules": {"unit": "cm"}})
        chk.ok("a user creates a company", code == 200, (code, co))
        code, co2 = u.post("/api/import/companies", {"id": co["id"], "name": "Janezova", "customer": "JK d.o.o.", "rules": {"unit": "m"}})
        chk.ok("a user edits it", code == 200 and co2["rules"]["unit"] == "m", (code, co2))
        code, r = u.post("/api/import/companies/delete", {"id": co["id"]})
        chk.ok("a user can't delete it (403, admin only)", code == 403 and r.get("admin_only"), (code, r))
        chk.ok("still there", any(x["id"] == co["id"] for x in u.get("/api/import/companies")[1]))
        _, ex = u.call("GET", "/api/import/companies/export")
        exb = ex if isinstance(ex, bytes) else json.dumps(ex).encode()
        exj = json.loads(exb)
        exj["companies"][0]["rules"]["unit"] = "mm"
        exj["companies"].append({"name": "Nova iz datoteke", "rules": {}})
        body2 = json.dumps(exj).encode()
        code, r = u.call("POST", "/api/import/companies/import?mode=replace", raw=body2, ctype="application/json")
        chk.ok("a user can't replace existing companies from a file", code == 403, (code, r))
        code, r = u.call("POST", "/api/import/companies/import?mode=new", raw=body2, ctype="application/json")
        cos2 = {x["name"]: x for x in u.get("/api/import/companies")[1]}
        chk.ok("a user adds only what is new (ours kept)", code == 200 and "Nova iz datoteke" in cos2 and cos2["Janezova"]["rules"]["unit"] == "m", (code, r))
        code, r = adm.call("POST", "/api/import/companies/import?mode=replace", raw=body2, ctype="application/json")
        chk.ok("the admin replaces", code == 200 and {x["name"]: x for x in adm.get("/api/import/companies")[1]}["Janezova"]["rules"]["unit"] == "mm", (code, r))
        code, r = adm.post("/api/import/companies/delete", {"id": co["id"]})
        chk.ok("the admin deletes", code == 200 and not any(x["id"] == co["id"] for x in adm.get("/api/import/companies")[1]), (code, r))

        from playwright.sync_api import sync_playwright
        errs = []
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            for name, pwd, want in (("Janez", "j4nez", False), ("Admin", "", True)):
                pg = br.new_page()
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.goto(s2.base + "/")
                pg.fill("#si_name", name)
                pg.fill("#si_pw", pwd)
                pg.keyboard.press("Enter")
                pg.wait_for_timeout(600)
                pg.goto(s2.base + "/#/nastavitve")
                pg.wait_for_timeout(1000)
                if pg.is_visible(".askbox"):
                    pg.click(".askbox [data-alt], .askbox [data-yes]")
                    pg.wait_for_timeout(600)
                pg.click('.ns-nav a[data-sec="uvoz"]')
                pg.wait_for_selector("[data-cedit]")
                pg.click("[data-cedit]")
                pg.wait_for_selector("#co_name")
                chk.ok(f"{name}: 'Izbriši podjetje' {'shown' if want else 'hidden'}", (pg.locator("#co_del").count() == 1) == want)
                pg.close()
            br.close()
        chk.ok("no JS errors", not errs, errs)
