"""PONUDBA (offer): a naročilo with an offer number and no order number yet. It is calculated and nested (GNEZDO
project named after the offer number) before the customer confirms; then the order number is written into the same
record and both numbers stay with it, so nothing is imported or nested again.

Checked: saving an offer, the suggested offer number (pattern in Nastavitve → Ponudbe, next free number that day),
numbers unique across both kinds, offer lines with only a name (temporary drawing numbers), offer → order (history
line, can't go back), freezing only for orders, lists and search (Naročila / Ponudbe / Vse), the print header and the
Excel file, MCP as SOVA/DETEL see it (offers left out of list_orders, get_order by either number), the old-KOSOVNICA
import into an offer, and on screen: the Nova ponudba tile, the fields, »V naročilo«, the Domov filter, comparing the
customer's order with the offer's lines."""
import datetime
import json
import urllib.error
import urllib.request

from harness import suite

with suite("Kosovnice – ponudbe (offer → naročilo)", signin=True) as (chk, srv):
    a = srv.client("Admin")
    _, mats = a.get("/api/materials?q=pl%205")
    pl = mats["items"][0]
    today = datetime.date.today()
    dpart = f"{today:%Y}-{today:%m}-{today:%d}"

    chk.head("offer number")
    code, r = a.get("/api/narocila/ponudba")
    chk.ok("suggested: P-YYYY-MM-DD_1 (the default pattern, today)", code == 200 and r.get("offer_no") == f"P-{dpart}_1", (code, r))
    code, O = a.post("/api/narocila", {"offer_no": r["offer_no"], "name": "ELEVATOR", "customer": "Kupec d.o.o.", "lines": [
        {"pos": "1", "drawing_no": "PT-100-01", "name": "OKVIR", "qty": 2},
        {"pos": "2", "name": "CEVI PO SKICI", "qty": 1},
        {"pos": "3", "name": "LAME PO TELEFONU", "qty": 3}]})
    chk.ok("an offer saved without an order number", code == 200 and O.get("offer") is True and O.get("number") == "" and O.get("offer_no") == f"P-{dpart}_1",
           (code, {k: O.get(k) for k in ("number", "offer_no", "offer", "error")} if isinstance(O, dict) else O))
    dns = [l["drawing_no"] for l in O.get("lines", [])]
    chk.ok("offer lines with only a name get temporary drawing numbers <offer>-01, -02", dns == ["PT-100-01", f"P-{dpart}_1-01", f"P-{dpart}_1-02"], dns)
    chk.ok("…and their artikli exist (pipes and flats are calculated in them)", all(l.get("artikel_id") for l in O.get("lines", [])), O.get("lines"))
    _, r2 = a.get("/api/narocila/ponudba")
    chk.ok("next suggestion: _2", r2.get("offer_no") == f"P-{dpart}_2", r2)
    code, e = a.post("/api/narocila", {"offer_no": f"p-{dpart}_1", "lines": []})
    chk.ok("the same offer number again (other case): refused", code == 400 and "že obstaja" in str(e), (code, e))
    code, e = a.post("/api/narocila", {"offer_no": "P 2026 1", "lines": []})
    chk.ok("an offer number with spaces: refused (GNEZDO matches the first word)", code == 400 and "presledk" in str(e), (code, e))
    code, e = a.post("/api/narocila", {"name": "brez številk", "lines": []})
    chk.ok("neither number: refused with a message", code == 400 and "ponudbe" in str(e), (code, e))
    code, e = a.post("/api/narocila", {"number": f"P-{dpart}_1", "lines": []})
    chk.ok("an order number equal to an offer number: refused", code == 400 and "ponudbe" in str(e), (code, e))
    code, e = a.post(f"/api/narocila/{O['id']}/confirm", {})
    chk.ok("an offer can't be frozen (Potrdi is for orders)", code == 400 and "ponudba" in str(e).lower(), (code, e))

    chk.head("pattern in Nastavitve → Ponudbe")
    code, e = a.put("/api/company", {"offers": {"format": "PON {YYYY}-{#}"}})
    chk.ok("a pattern with a space: refused", code == 400 and "presledk" in str(e), (code, e))
    code, e = a.put("/api/company", {"offers": {"format": "PON-{YYYY}"}})
    chk.ok("a pattern without {#}: refused", code == 400 and "{#}" in str(e), (code, e))
    code, e = a.put("/api/company", {"offers": {"format": "PON-{YYYY}-{X}-{#}"}})
    chk.ok("an unknown {X}: refused", code == 400 and "{YYYY}" in str(e), (code, e))
    code, _ = a.put("/api/company", {"offers": {"format": "PON{YY}-{#}"}})
    _, r3 = a.get("/api/narocila/ponudba")
    chk.ok("a new pattern is used: PON26-1", code == 200 and r3.get("offer_no") == f"PON{today:%y}-1", (code, r3))
    a.put("/api/company", {"offers": {"format": "P-{YYYY}-{MM}-{DD}_{#}"}})

    chk.head("lists and search")
    _, N = a.post("/api/narocila", {"number": "N26-0901", "name": "DRUGO", "lines": []})
    _, lst = a.get("/api/narocila?kind=ponudbe")
    chk.ok("kind=ponudbe: only offers", [x["id"] for x in lst] == [O["id"]], [(x["number"], x["offer_no"]) for x in lst])
    _, lst = a.get("/api/narocila?kind=narocila")
    chk.ok("kind=narocila: only orders", [x["id"] for x in lst] == [N["id"]], [(x["number"], x["offer_no"]) for x in lst])
    _, lst = a.get("/api/narocila?q=" + f"P-{dpart}_1")
    chk.ok("search by the offer number", [x["id"] for x in lst] == [O["id"]], lst)
    _, res = a.get("/api/search/all?nar_kind=ponudbe")
    chk.ok("Artikli in naročila: nar_kind=ponudbe", [x["id"] for x in res["narocila"]] == [O["id"]], [x.get("offer_no") for x in res["narocila"]])
    _, art = a.get(f"/api/artikli/{O['lines'][0]['artikel_id']}")
    u = (art.get("used_in_nar") or [{}])[0]
    chk.ok("the artikel's 'used in' shows the offer with its number", u.get("label") == f"P-{dpart}_1" and u.get("offer") is True, art.get("used_in_nar"))
    _, rep = a.get(f"/api/narocila/{O['id']}/report")
    chk.ok("print header: the offer number as the label", rep["root"].get("label") == f"P-{dpart}_1" and rep["root"].get("offer") is True, rep["root"])
    code, xl = a.get(f"/api/narocila/{O['id']}/export.xlsx")
    chk.ok("Excel export of an offer works", code == 200, code)

    chk.head("MCP (SOVA / DETEL)")
    a.put("/api/mcp", {"enabled": True})
    _, t = a.post("/api/mcp/tokens", {"name": "SOVA", "user_id": a.get("/api/users")[1][0]["id"]})

    def call(tool, args):
        req = urllib.request.Request(srv.base + "/mcp", data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                     "params": {"name": tool, "arguments": args}}).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + t["token"]})
        with urllib.request.urlopen(req, timeout=60) as r:
            res = json.loads(r.read())["result"]
        return res.get("isError"), (res["content"][0]["text"] if res.get("isError") else json.loads(res["content"][0]["text"]))

    err, L = call("list_orders", {})
    chk.ok("list_orders: offers are left out (SOVA follows orders only)", not err and [o["number"] for o in L["orders"]] == ["N26-0901"], L)
    err, L = call("list_orders", {"include_offers": True})
    chk.ok("…include_offers: the offer too, offer: true", not err and any(o.get("offer") and o.get("offer_no") == f"P-{dpart}_1" for o in L["orders"]), L)
    err, G = call("get_order", {"number": f"P-{dpart}_1"})
    chk.ok("get_order by the offer number", not err and G.get("id") == O["id"] and G.get("offer") is True, (err, G))

    chk.head("offer → order")
    _, cur = a.get(f"/api/narocila/{O['id']}")
    code, C = a.put(f"/api/narocila/{O['id']}", dict(cur, number="N26-0902"))
    chk.ok("the order number written into the same record: an order, the offer number stays",
           code == 200 and C.get("number") == "N26-0902" and C.get("offer_no") == f"P-{dpart}_1" and C.get("offer") is False, (code, C.get("error") if isinstance(C, dict) else C))
    chk.ok("the lines and their artikli stay the same", [l["artikel_id"] for l in C.get("lines", [])] == [l["artikel_id"] for l in O["lines"]])
    chk.ok("history: 'ponudba … potrjena → naročilo N26-0902'", any("potrjena → naročilo N26-0902" in h.get("text", "") for h in C.get("history", [])), C.get("history"))
    err, G = call("get_order", {"number": f"P-{dpart}_1"})
    chk.ok("MCP: get_order by the OFFER number now finds the order (GNEZDO project named after the offer)",
           not err and G.get("number") == "N26-0902" and G.get("offer_no") == f"P-{dpart}_1", (err, G))
    err, L = call("list_orders", {})
    chk.ok("MCP: list_orders now has it, with its offer_no", not err and any(o["number"] == "N26-0902" and o.get("offer_no") == f"P-{dpart}_1" for o in L["orders"]), L)
    _, cur = a.get(f"/api/narocila/{O['id']}")
    code, e = a.put(f"/api/narocila/{O['id']}", dict(cur, number=""))
    chk.ok("an order can't go back to being an offer", code == 400 and "nazaj" in str(e), (code, e))
    code, e = a.post(f"/api/narocila/{O['id']}/confirm", {})
    chk.ok("now it can be frozen", code == 200, (code, e))
    a.post(f"/api/narocila/{O['id']}/unlock", {})

    chk.head("screen")
    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        p = br.new_page(viewport={"width": 1600, "height": 900})
        p.on("pageerror", lambda e: errs.append(str(e)))
        p.goto(srv.base + "/")
        p.wait_for_timeout(800)
        p.fill("#si_name", "Admin")
        p.click(".si-go")
        p.wait_for_timeout(1200)
        p.goto(srv.base + "/#/domov")
        p.wait_for_timeout(1200)
        chk.ok("Domov: a NOVA PONUDBA tile", p.locator("#nt_offer").count() == 1)
        p.click("#nt_offer")
        p.wait_for_timeout(1500)
        chk.ok("new offer: the suggested offer number is filled in, Naročilo empty",
               p.input_value("#n_offer") == f"P-{dpart}_2" and p.input_value("#n_num") == "", (p.input_value("#n_offer"), p.input_value("#n_num")))
        p.fill("#n_name", "PONUDBA PO SKICI")
        p.locator('#ngrid [data-f="name"]').first.fill("KONZOLA PO SKICI")
        p.keyboard.press("Control+s")
        p.wait_for_timeout(2000)
        h = p.evaluate("location.hash")
        dn = p.evaluate("[...document.querySelectorAll('#ngrid [data-f=\"drawing_no\"]')].map((i) => i.value).filter(Boolean)")
        chk.ok("saved as an offer (a line with only a name kept, with a temporary drawing number)",
               "/narocilo/" in h and p.locator("#n_tooffer").count() == 1 and p.locator("#n_confirm").count() == 0
               and dn == [f"P-{dpart}_2-01"], (h, dn))
        chk.ok("the tab is named after the offer number", f"P-{dpart}_2" in p.inner_text("#doctabs"), p.inner_text("#doctabs"))
        p.click("#n_tooffer")
        p.wait_for_timeout(500)
        p.fill("#to_num", "N26-0903")
        p.click("#to_ok")
        p.wait_for_timeout(2000)
        chk.ok("»V naročilo«: the order number saved, the offer number stays, Potrdi naročilo appears",
               p.input_value("#n_num") == "N26-0903" and p.input_value("#n_offer") == f"P-{dpart}_2" and p.locator("#n_confirm").count() == 1,
               (p.input_value("#n_num"), p.input_value("#n_offer")))
        p.goto(srv.base + "/#/domov")
        p.wait_for_timeout(1200)
        p.click('[data-nkind="ponudbe"]')
        p.wait_for_timeout(800)
        rows = p.locator("#ns_res a.r").all_inner_texts()
        chk.ok("Domov → Ponudbe: no offers left (all three confirmed)", not rows, rows)
        _, P2 = a.post("/api/narocila", {"offer_no": "P-TEST_9", "name": "ODPRTA PONUDBA", "lines": []})
        p.click('[data-nkind="narocila"]')
        p.wait_for_timeout(300)
        p.click('[data-nkind="ponudbe"]')
        p.wait_for_timeout(800)
        rows = p.locator("#ns_res a.r").all_inner_texts()
        chk.ok("…a new open offer shows there, marked 'ponudba'", len(rows) == 1 and "P-TEST_9" in rows[0] and "ponudba" in rows[0].lower(), rows)
        p.click('[data-nkind="narocila"]')
        p.wait_for_timeout(800)
        rows = p.locator("#ns_res a.r").all_inner_texts()
        chk.ok("Domov → Naročila: orders only; one from an offer shows where it came from",
               not any("P-TEST_9" in r for r in rows) and any("N26-0903" in r and f"P-{dpart}_2" in r for r in rows), rows)
        p.click('[data-nkind="vse"]')

        # the customer's order list dropped into an order that came from an offer: compared with the offer's lines
        import tempfile
        from pathlib import Path
        from harness import xlsx
        _, Q = a.post("/api/narocila", {"offer_no": "P-TEST_10", "lines": [{"pos": "1", "drawing_no": "PC-1", "qty": 2},
                                                                          {"pos": "2", "drawing_no": "PC-2", "qty": 1}, {"pos": "3", "drawing_no": "PC-3", "qty": 4}]})
        _, cur = a.get(f"/api/narocila/{Q['id']}")
        a.put(f"/api/narocila/{Q['id']}", dict(cur, number="N26-0910"))
        f = Path(tempfile.mkdtemp(prefix="kos_of_")) / "narocilnica.xlsx"
        f.write_bytes(xlsx([["Pos", "Zeichnungsnummer", "Benennung", "Menge"], ["1", "PC-1", "A", "3"], ["2", "PC-3", "C", "4"], ["3", "PC-9", "NOVA", "1"]]))
        p.goto(srv.base + f"/#/narocilo/{Q['id']}")
        p.wait_for_timeout(1500)
        p.set_input_files("#n_imp [data-file]", str(f))
        p.wait_for_timeout(2000)
        t = p.text_content("#nbody")
        chk.ok("import into it: compared with the offer's lines (1 changed quantity, 1 new, PC-2 not on the list)",
               "Primerjava s postavkami ponudbe" in t and "1 z drugo količino" in t and "1 novih" in t and "PC-2" in t and "2 → 3" in t, t[:600])
        chk.ok("…the unchanged line is not ticked, the changed and the new ones are",
               p.evaluate("[...document.querySelectorAll('[data-inc]')].map((c) => c.checked)") == [True, False, True])
        p.click("#ni_ok")
        p.wait_for_timeout(600)
        ls = p.evaluate("Nar.lines.filter((l) => l.drawing_no).map((l) => [l.drawing_no, Number(l.qty)])")
        chk.ok("applied: PC-1 now 3 pieces, PC-9 added, nothing twice, PC-2 kept (not deleted)",
               ls == [["PC-1", 3], ["PC-2", 1], ["PC-3", 4], ["PC-9", 1]], ls)
        br.close()
    chk.ok("no script errors", not errs, errs)
