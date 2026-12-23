"""End-to-end workflows through the API, with every mass checked against an independent calculation:
artikel with all calculation kinds (per length / area / ring / piece, KOREKCIJA formula, sub-assemblies, loops
refused), copy and »new artikel from positions«, an order from typed drawing numbers to confirmation (frozen BOMs,
changed artikel, refreshed line, unlock, sklopi, delete rules), two people saving at once, parallel saves, search,
Excel exports, data surviving a server restart, the backup.   python tools/test/workflow_test.py"""
import io
import os
import threading

import openpyxl

from harness import suite, find_material, first_material, expect_line

with suite("Kosovnice – workflows") as (chk, srv):
    c = srv.client()
    IPE, PL, L50 = find_material(c, "IPE 200"), find_material(c, "PL 10"), find_material(c, "L 50x50x5")
    SCREW = first_material(c, "C", "VIJAK")
    M = {m["id"]: m for m in (IPE, PL, L50, SCREW) if m}
    S = {}

    def net_gross(lines):
        n = g = 0.0
        for l in lines:
            m = M[l["material_id"]]
            a, b = expect_line(m["calc"], m["unit_mass"], l["qty"], l.get("length"), l.get("width"), l.get("corr") or 0,
                               l.get("d_out"), l.get("d_in"), m.get("scrap") or 0)
            n += a
            g += b
        return n, g

    def report(kind, i, n=1):
        code, r = c.get(f"/api/{kind}/{i}/report?n={n}")
        return r if code == 200 else {}

    # ------------------------------------------------------------ W1 artikel: every kind of calculation
    def w1():
        chk.head("W1 artikel – calculation kinds")
        child = [{"pos": "1", "material_id": PL["id"], "qty": 2, "length": 300, "width": 200},
                 {"pos": "2", "material_id": SCREW["id"], "qty": 4}]
        code, C1 = c.post("/api/artikli", {"drawing_no": "W-SUB", "drawing_name": "PODSESTAV", "lines": child})
        chk.ok("sub-assembly saved", code == 200, C1)
        S["sub"], S["sub_lines"] = C1["id"], child
        lines = [{"pos": "1", "material_id": IPE["id"], "qty": 3, "length": 1250, "corr": 40},
                 {"pos": "2", "material_id": PL["id"], "qty": 1, "length": 600, "width": 850, "corr_expr": "=(600x25)+(100*20)"},
                 {"pos": "3", "material_id": PL["id"], "qty": 2, "d_out": 380, "d_in": 60},
                 {"pos": "4", "material_id": SCREW["id"], "qty": 12},
                 {"pos": "5", "material_id": L50["id"], "qty": 4, "length": 650},
                 {"pos": "6", "kind": "sub", "child_id": C1["id"], "qty": 3}]
        code, A = c.post("/api/artikli", {"drawing_no": "W-100", "drawing_name": "OKVIR", "artikel_no": "300100", "lines": lines})
        chk.ok("artikel with 5 material lines + a sub-assembly saved", code == 200, A)
        S["art"] = A["id"]
        code, A = c.get(f"/api/artikli/{A['id']}")
        L = {l["pos"]: l for l in A["lines"]}
        chk.ok("KOREKCIJA formula '=(600x25)+(100*20)' → 17000", abs((L["2"].get("corr") or 0) - 17000) < 1e-9, L["2"])
        own = [dict(l, corr=(17000 if l["pos"] == "2" else l.get("corr", 0))) for l in lines if l.get("kind") != "sub"]
        n1, g1 = net_gross(own)
        cn, cg = net_gross(child)
        S["art_net"] = n1 + 3 * cn
        rep = report("artikli", S["art"])
        chk.near("net = own lines + 3 × sub-assembly", rep.get("net"), n1 + 3 * cn)
        chk.near("gross = own lines + 3 × sub-assembly (scrap per material)", rep.get("gross"), g1 + 3 * cg)
        chk.near("ring Ø380/Ø60 counted as π/4·(D²−d²)", sum(m.get("net") or 0 for m in rep.get("materials", []) if m.get("material_id") == PL["id"]),
                 expect_line("B", PL["unit_mass"], 1, 600, 850, 17000)[0] + expect_line("B", PL["unit_mass"], 2, d_out=380, d_in=60)[0]
                 + 3 * expect_line("B", PL["unit_mass"], 2, 300, 200)[0], 1e-6)
        rep3 = report("artikli", S["art"], 3)
        chk.near("report for 3 pieces = 3 × one", rep3.get("net"), 3 * rep.get("net", 0))
        chk.ok("no issues on a clean artikel", not rep.get("issues"), rep.get("issues"))

        code, r = c.put(f"/api/artikli/{C1['id']}", {"drawing_no": "W-SUB", "drawing_name": "PODSESTAV",
                        "lines": child + [{"pos": "9", "kind": "sub", "child_id": S["art"], "qty": 1}]})
        chk.ok("a loop (sub-assembly containing its parent) is refused", code in (400, 409), (code, r))
        code, r = c.post("/api/artikli", {"drawing_no": "w-100", "lines": []})
        chk.ok("the same drawing number twice (other case) is refused", code in (400, 409), (code, r))
        code, r = c.post("/api/artikli", {"drawing_no": "W-BAD", "lines": [{"pos": "1", "material_id": IPE["id"], "qty": 1, "length": 100, "corr": -5}]})
        chk.ok("a negative KOREKCIJA is refused", code == 400, (code, r))
        code, r = c.post("/api/artikli", {"drawing_no": "W-BAD2", "lines": [{"pos": "1", "material_id": IPE["id"], "qty": 1, "length": 100, "corr_expr": "=12+abc"}]})
        chk.ok("a broken KOREKCIJA formula is refused with a message", code == 400, (code, r))
        code, r = c.post("/api/artikli", {"drawing_no": "W-ZERO", "lines": [{"pos": "1", "material_id": IPE["id"], "qty": 0, "length": 100}]})
        rep0 = report("artikli", r.get("id")) if code == 200 else {}
        chk.ok("0 pieces: saved but reported as an issue", code == 400 or rep0.get("issues"), (code, rep0.get("issues")))
    chk.guard("W1", w1)

    # ------------------------------------------------------------ W2 copy, new artikel from positions
    def w2():
        chk.head("W2 copy and »new artikel from positions«")
        code, r = c.post(f"/api/artikli/{S['art']}/copy", {"drawing_no": "W-100-B"})
        chk.ok("copy under a new drawing number", code == 200, r)
        if code == 200:
            chk.near("the copy weighs the same", report("artikli", r["id"]).get("net"), S["art_net"])
            _, cp = c.get(f"/api/artikli/{r['id']}")
            chk.ok("the copy has no artikel number (that belongs to the original)", not cp.get("artikel_no"), cp.get("artikel_no"))
        code, r = c.post(f"/api/artikli/{S['art']}/copy", {"drawing_no": "W-100"})
        chk.ok("copy onto an existing drawing number is refused", code in (400, 409), (code, r))
        code, r = c.post(f"/api/artikli/{S['art']}/from-positions", {"positions": ["1", "4"]})
        chk.ok("new artikel from positions 1 and 4", code == 200, r)
        if code == 200:
            _, P = c.get(f"/api/artikli/{r['id']}")
            chk.ok("it holds exactly those positions, named …-POZ-1-4", sorted(l["pos"] for l in P["lines"]) == ["1", "4"]
                   and "POZ-1-4" in P["drawing_no"], (P["drawing_no"], [l["pos"] for l in P["lines"]]))
    chk.guard("W2", w2)

    # ------------------------------------------------------------ W3 order lifecycle
    def w3():
        chk.head("W3 order – typed drawings to confirmation")
        code, N = c.post("/api/narocila", {"number": "W26-0001", "name": "LINIJA", "customer": "KUPEC D.O.O.", "lines": [
            {"pos": "1", "drawing_no": "W-100", "qty": 2},
            {"pos": "2", "drawing_no": "W-NEW-1", "artikel_no": "300777", "qty": 5},
            {"pos": "3", "artikel_no": "300100", "qty": 1}]})
        chk.ok("order saved", code == 200, N)
        S["nar"] = N["id"]
        dn = {l["pos"]: l for l in N["lines"]}
        chk.ok("a typed new drawing number creates an empty artikel", dn["2"]["artikel_id"] and dn["2"].get("state") == "nov", dn["2"])
        _, NEW = c.get(f"/api/artikli/{dn['2']['artikel_id']}")
        chk.ok("the artikel number typed in the order is written into the new artikel", NEW.get("artikel_no") == "300777", NEW.get("artikel_no"))
        chk.ok("a line typed with only an artikel number finds the artikel", dn["3"]["artikel_id"] == S["art"] and dn["3"]["drawing_no"] == "W-100", dn["3"])
        new_lines = [{"pos": "1", "material_id": IPE["id"], "qty": 1, "length": 2000}]
        c.put(f"/api/artikli/{NEW['id']}", {"drawing_no": "W-NEW-1", "drawing_name": "NOVA", "artikel_no": "300777", "lines": new_lines,
                                             "base_updated": NEW["updated"]})
        S["new"], S["new_net"] = NEW["id"], net_gross(new_lines)[0]
        want = 2 * S["art_net"] + 5 * S["new_net"] + 1 * S["art_net"]
        rep = report("narocila", S["nar"])
        chk.near("order net = Σ quantity × artikel net (sub-assemblies included)", rep.get("net"), want)
        chk.near("order for 2 machines = 2 × one", report("narocila", S["nar"], 2).get("net"), 2 * want)

        code, r = c.put(f"/api/narocila/{S['nar']}/sklopi", {"sklopi": [{"id": "s1", "name": "POGON", "color": ""}],
                                                             "lines": {str(dn["2"]["id"]): "s1"} if dn["2"].get("id") else {}})
        if code == 200:
            _, Nn = c.get(f"/api/narocila/{S['nar']}")
            sk = {l["pos"]: l.get("sklop") for l in Nn["lines"]}
            if sk.get("2") == "s1":
                code, rs = c.get(f"/api/narocila/{S['nar']}/report?sk=s1")
                chk.near("report of one sklop holds only its lines", rs.get("net"), 5 * S["new_net"])
                code, rs = c.get(f"/api/narocila/{S['nar']}/report?sk=-")
                chk.near("report of the lines without a sklop", rs.get("net"), 3 * S["art_net"])
            else:
                chk.ok("sklop assigned to a line", False, sk)
        else:
            chk.ok("sklopi saved", False, (code, r))

        code, r = c.post(f"/api/narocila/{S['nar']}/confirm")
        chk.ok("order confirmed", code == 200, r)
        _, A = c.get(f"/api/artikli/{S['new']}")
        c.put(f"/api/artikli/{S['new']}", {"drawing_no": "W-NEW-1", "drawing_name": "NOVA", "artikel_no": "300777",
                                           "lines": new_lines + [{"pos": "2", "material_id": SCREW["id"], "qty": 100}], "base_updated": A["updated"]})
        rep_after = report("narocila", S["nar"])
        chk.near("artikel changed after confirmation: the confirmed order keeps its frozen BOM", rep_after.get("net"), want)
        _, Nc = c.get(f"/api/narocila/{S['nar']}")
        line2 = next(l for l in Nc["lines"] if l["pos"] == "2")
        chk.ok("the order line shows the artikel changed after confirmation", line2.get("changed") or line2.get("changed_items"), line2)
        code, r = c.post(f"/api/narocila/{S['nar']}/refresh-line", {"line_id": line2["id"]})
        chk.near("refreshed line takes the current BOM (+100 screws × 5)", report("narocila", S["nar"]).get("net"),
                 want + 5 * 100 * SCREW["unit_mass"]) if code == 200 else chk.ok("refresh line", False, (code, r))
        code, r = c.delete(f"/api/narocila/{S['nar']}")
        chk.ok("a confirmed order cannot be deleted", code in (400, 409), (code, r))
        code, r = c.delete(f"/api/artikli/{S['new']}")
        chk.ok("an artikel used in an order cannot be deleted", code in (400, 409), (code, r))
        code, r = c.put(f"/api/narocila/{S['nar']}", dict(Nc, lines=Nc["lines"] + [{"pos": "9", "drawing_no": "W-100", "qty": 1}]))
        chk.ok("a confirmed order's lines cannot be changed", code in (400, 409), (code, r))
        code, r = c.post(f"/api/narocila/{S['nar']}/unlock")
        chk.ok("unlocked", code == 200, r)
        chk.near("unlocked order uses the current BOMs", report("narocila", S["nar"]).get("net"),
                 3 * S["art_net"] + 5 * (S["new_net"] + 100 * SCREW["unit_mass"]))
        code, N2 = c.post("/api/narocila", {"number": "W26-0001", "lines": []})
        chk.ok("a second order with the same number is refused", code in (400, 409), (code, N2))
        code, r = c.delete(f"/api/narocila/{S['nar']}")
        chk.ok("unlocked order deleted, its artikli stay", code == 200 and c.get(f"/api/artikli/{S['new']}")[0] == 200, (code, r))
    chk.guard("W3", w3)

    # ------------------------------------------------------------ W4 two people, parallel saves
    def w4():
        chk.head("W4 two people at once, parallel saves")
        a1, a2 = srv.client("Ana"), srv.client("Bor")
        _, A = a1.post("/api/artikli", {"drawing_no": "W-CONF", "lines": []})
        _, X = a1.get(f"/api/artikli/{A['id']}")
        code1, _ = a1.put(f"/api/artikli/{A['id']}", {"drawing_no": "W-CONF", "drawing_name": "ANA", "lines": [], "base_updated": X["updated"]})
        code2, r2 = a2.put(f"/api/artikli/{A['id']}", {"drawing_no": "W-CONF", "drawing_name": "BOR", "lines": [], "base_updated": X["updated"]})
        _, Y = a1.get(f"/api/artikli/{A['id']}")
        chk.ok("the second save on an old copy is refused (409), the first one stays", code1 == 200 and code2 == 409 and Y["drawing_name"] == "ANA", (code1, code2, Y.get("drawing_name")))
        res, lock = [], threading.Lock()

        def save(i):
            cc = srv.client(f"U{i}")
            code, r = cc.post("/api/artikli", {"drawing_no": f"W-PAR-{i:02d}", "lines": [{"pos": "1", "material_id": IPE["id"], "qty": i + 1, "length": 1000}]})
            with lock:
                res.append(code)
        th = [threading.Thread(target=save, args=(i,)) for i in range(16)]
        [t.start() for t in th]
        [t.join(60) for t in th]
        _, lst = c.get("/api/search/all?drawing=W-PAR")
        arts = lst.get("artikli", []) if isinstance(lst, dict) else []
        chk.ok("16 artikli saved in parallel: all 200, all there", res.count(200) == 16 and len(arts) == 16, (res, len(arts)))
        res.clear()

        def order(i):
            cc = srv.client(f"O{i}")
            code, r = cc.post("/api/narocila", {"number": "W26-0500", "lines": [{"pos": "1", "drawing_no": f"W-PAR-{i:02d}", "qty": 1}]})
            with lock:
                res.append(code)
        th = [threading.Thread(target=order, args=(i,)) for i in range(6)]
        [t.start() for t in th]
        [t.join(60) for t in th]
        chk.ok("6 people create order W26-0500 at once: exactly one succeeds", res.count(200) == 1 and all(x in (200, 400, 409) for x in res), res)
    chk.guard("W4", w4)

    # ------------------------------------------------------------ W5 search
    def w5():
        chk.head("W5 search")
        c.post("/api/narocila", {"number": "W26-0900", "name": "PRESA", "customer": "ACME", "lines": [{"pos": "1", "drawing_no": "W-100", "qty": 1}]})
        for label, q, want_art, want_nar in (("drawing number", "drawing=W-100", "W-100", None), ("artikel number", "artikel_no=300100", "W-100", None),
                                             ("name", "name=okvir", "W-100", None), ("material", "material=IPE%20200", "W-100", None),
                                             ("order", "order=W26-0900", "W-100", "W26-0900")):
            code, r = c.get("/api/search/all?" + q)
            arts = [a["drawing_no"] for a in r.get("artikli", [])] if code == 200 else []
            nars = [n["number"] for n in r.get("narocila", [])] if code == 200 else []
            chk.ok(f"by {label}: finds {want_art}" + (f" and order {want_nar}" if want_nar else ""), want_art in arts and (not want_nar or want_nar in nars), (code, arts[:8], nars[:8]))
        code, r = c.get("/api/search/all?drawing=NI-TAKE-RISBE")
        chk.ok("nothing found → empty lists, not an error", code == 200 and not r.get("artikli"), (code, r))
    chk.guard("W5", w5)

    # ------------------------------------------------------------ W6 exports
    def w6():
        chk.head("W6 Excel exports")
        code, x = c.call("GET", f"/api/artikli/{S['art']}/export.xlsx")
        try:
            wb = openpyxl.load_workbook(io.BytesIO(x))
            text = " ".join(str(v) for ws in wb for row in ws.iter_rows(values_only=True) for v in row if v is not None)
        except Exception as e:  # noqa
            wb, text = None, repr(e)
        chk.ok("artikel export opens and names the drawing and its materials", code == 200 and wb and "W-100" in text and "IPE 200" in text, text[:300])
        _, lst = c.get("/api/narocila")
        rows = lst if isinstance(lst, list) else lst.get("items", [])
        nid = next((n["id"] for n in rows if n["number"] == "W26-0900"), None)
        code, x = c.call("GET", f"/api/narocila/{nid}/export.xlsx")
        try:
            wb = openpyxl.load_workbook(io.BytesIO(x))
            text = " ".join(str(v) for ws in wb for row in ws.iter_rows(values_only=True) for v in row if v is not None)
        except Exception as e:  # noqa
            wb, text = None, repr(e)
        chk.ok("order export opens and names the order and drawing", code == 200 and wb and "W-100" in text, text[:300])
        code, x = c.call("GET", "/api/materials/export.xlsx")
        try:
            wb = openpyxl.load_workbook(io.BytesIO(x), read_only=True)
            n = sum(ws.max_row or 0 for ws in wb)
        except Exception:  # noqa
            n = 0
        chk.ok(f"material database export opens ({n} rows)", code == 200 and n > 1000, n)
    chk.guard("W6", w6)

    # ------------------------------------------------------------ W7 restart, backup
    def w7():
        chk.head("W7 data survives a restart, backup")
        before = (report("artikli", S["art"]).get("net"), c.get("/api/search/all?drawing=W-")[1])
        srv.restart()
        c2 = srv.client()
        after_net = c2.get(f"/api/artikli/{S['art']}/report")[1].get("net")
        after = c2.get("/api/search/all?drawing=W-")[1]
        chk.near("artikel mass the same after restart", after_net, before[0])
        chk.ok("same artikli and orders after restart", len(after.get("artikli", [])) == len(before[1].get("artikli", []))
               and len(after.get("narocila", [])) == len(before[1].get("narocila", [])),
               (len(before[1].get("artikli", [])), len(after.get("artikli", []))))
        code, b = c2.call("GET", "/api/backup")
        if os.environ.get("KOS_TEST_PG"):
            chk.ok("PostgreSQL: backup download refused, points to pg_dump", code == 400 and "pg_dump" in str(b), (code, b))
        else:
            chk.ok("backup is a SQLite database", code == 200 and isinstance(b, bytes) and b[:15] == b"SQLite format 3", (code, b[:20] if isinstance(b, bytes) else b))
    chk.guard("W7", w7)
