"""Checks for the findings of the QA audit of 2026-12-23 (version 2.11.8), so none of them comes back.
   python tools/test/audit_test.py"""
import io
import threading
import time
from pathlib import Path

import openpyxl

from harness import Server, suite, upload, find_material, first_material, csv_bytes, xlsx

with suite("Kosovnice – QA audit 2026-12-23") as (chk, srv):
    c = srv.client()
    PL5, PL10, IPE = find_material(c, "PL 5"), find_material(c, "PL 10"), find_material(c, "IPE 180")
    from urllib.parse import quote

    def mat(name):
        _, r = c.get("/api/materials?all=1&q=" + quote(name))
        return next((m for m in r["items"] if m["name"].upper() == name.upper()), None)

    PL25, PL5IN = mat("PL 25"), mat("PL 5 IN")
    PL10_52 = next((m for m in c.get("/api/materials?all=1&q=PL%2010")[1]["items"] if m["name"] == "PL 10" and "52" in (m.get("mat_short") or "")), None)

    # -------------------------------------------------- F-1 huge imports
    def f1():
        chk.head("F-1 huge imports")
        big = csv_bytes([["POZ", "NAZIV", "KOS"]] + [[i, f"DEL {i}", 1] for i in range(1, 30001)])
        t = time.time()
        code, r = upload(c, "big.csv", big)
        dt = time.time() - t
        chk.ok(f"30 000-row CSV refused at once with a plain message ({dt:.1f} s)", code == 400 and "vrstic" in str(r) and dt < 10, (code, str(r)[:200], dt))
        rows = [["POZ", "NAZIV", "KOS"]] + [[i, f"IPE {100 + (i % 30) * 20}", 1] for i in range(1, 3001)]
        t = time.time()
        code, r = upload(c, "rep.csv", csv_bytes(rows))
        dt = time.time() - t
        chk.ok(f"3000 lines with repeating names in {dt:.1f} s (was ~25 s)", code == 200 and len(r["lines"]) == 3000 and dt < 6, (code, dt))
    chk.guard("F-1", f1)

    # -------------------------------------------------- F-2 / F-7 material filter
    def f2():
        chk.head("F-2 / F-7 material filter in the search")
        arts = {"MF-PL5": PL5, "MF-PL25": PL25, "MF-PL10-52": PL10_52, "MF-PL5IN": PL5IN}
        for dn, m in arts.items():
            c.post("/api/artikli", {"drawing_no": dn, "lines": [{"pos": "1", "material_id": m["id"], "qty": 1, "length": 100, "width": 100}]})
        c.post("/api/artikli", {"drawing_no": "MF-SKLOP", "lines": [{"pos": "1", "kind": "sub", "child_id": c.get("/api/search/all?drawing=MF-PL5IN")[1]["artikli"][0]["id"], "qty": 1}]})

        def found(q):
            return sorted(a["drawing_no"] for a in c.get("/api/search/all?material=" + quote(q))[1].get("artikli", []) if a["drawing_no"].startswith("MF-"))
        chk.ok("'PL 5' → PL 5, PL 5 IN (and the assembly holding it) – not PL 25, not PL 10 in ST52", found("PL 5") == ["MF-PL5", "MF-PL5IN", "MF-SKLOP"], found("PL 5"))
        chk.ok("'PL5' finds the same as 'PL 5'", found("PL5") == found("PL 5"), found("PL5"))
        chk.ok(f"'IDENT {PL5['ident']}' (as the field's hint says) → PL 5 only", found(f"IDENT {PL5['ident']}") == ["MF-PL5"], found(f"IDENT {PL5['ident']}"))
        chk.ok(f"'{PL5['ident']}' alone → PL 5 only", found(PL5["ident"]) == ["MF-PL5"], found(PL5["ident"]))
        chk.ok("'INOX' → the stainless plate (and its assembly)", found("INOX") == ["MF-PL5IN", "MF-SKLOP"], found("INOX"))
        chk.ok("'PL 25' → only PL 25", found("PL 25") == ["MF-PL25"], found("PL 25"))
    chk.guard("F-2", f2)

    # -------------------------------------------------- F-4 artikel number in the drawing column of an order list
    def f4():
        chk.head("F-4 order list with an artikel number in the drawing column")
        _, A = c.post("/api/artikli", {"drawing_no": "F4-RISBA", "artikel_no": "900555", "lines": []})
        data = xlsx([["Pozicija", "Številka risbe", "Naziv", "Količina"], [1, "900555", "PO SAOP", 5], [2, "900999", "NEZNAN", 1], [3, "F4-RISBA", "", 2]])
        code, p = upload(c, "narocilo.xlsx", data, "narocilo")
        L = {str(l["pos"]): l for l in p.get("lines", [])}
        chk.ok("a known artikel number links to its drawing", L.get("1", {}).get("artikel") and L["1"]["drawing_no"] == "F4-RISBA" and L["1"].get("artikel_no") == "900555", L.get("1"))
        chk.ok("an unknown number that looks like an artikel number gets a note", any("številka artikla" in w for w in L.get("2", {}).get("warn", [])), L.get("2"))
        chk.ok("a normal drawing number unchanged", L.get("3", {}).get("artikel") and L["3"]["drawing_no"] == "F4-RISBA")
    chk.guard("F-4", f4)

    # -------------------------------------------------- F-9 / F-17 issues reported
    def f9():
        chk.head("F-9 / F-17 issues and status")
        screw = first_material(c, "C", "MATICA")
        noid = next((m for m in c.get("/api/materials?all=1&q=MATICA")[1]["items"] if not m.get("ident")), None)
        lines = [{"pos": "1", "material_id": PL5["id"], "qty": 1, "length": 300, "width": 200},
                 {"pos": "2", "kind": "mat", "naziv": "NEZNANO 123", "qty": 1, "flag": ""}]
        if noid:
            lines.append({"pos": "3", "material_id": noid["id"], "qty": 8})
        code, A = c.post("/api/artikli", {"drawing_no": "F9-1", "lines": lines})
        _, rep = c.get(f"/api/artikli/{A['id']}/report")
        chk.ok("a name that is not in the material base is listed under Za preveriti", any("NEZNANO 123" in i and "ni v bazi" in i for i in rep["issues"]), rep["issues"])
        _, a = c.get(f"/api/artikli/{A['id']}")
        chk.ok("the artikel carries the full issue count for the header badge", a.get("state_n") == len(rep["issues"]) and a.get("state_n", 0) >= 1, (a.get("state_n"), rep["issues"]))
        S["f9"] = A["id"]
    S = {}
    chk.guard("F-9", f9)

    # -------------------------------------------------- F-13 / F-14 print header and values export
    def f13():
        chk.head("F-13 / F-14 print header, values export")
        _, comp = c.get("/api/company")
        pr = comp.get("print", {})
        chk.ok("no example company data on printouts by default", not pr.get("company") and not pr.get("address") and not pr.get("contact"), pr)
        _, A = c.post("/api/artikli", {"drawing_no": "F14-1", "lines": [{"pos": "1", "material_id": PL5["id"], "qty": 2, "length": 300, "width": 200}]})
        code, x = c.call("GET", f"/api/artikli/{A['id']}/export.xlsx?vals=1")
        wb = openpyxl.load_workbook(io.BytesIO(x))
        left = [(ws.title, cl.coordinate) for ws in wb for row in ws.iter_rows() for cl in row if isinstance(cl.value, str) and cl.value.startswith("=")]
        chk.ok("values export holds no formula at all (also KOSOVNICA!V1, V3)", code == 200 and not left, left[:6])
        ws = wb["KOSOVNICA"]
        t1, t2, t3, v2 = (ws[k].value or 0 for k in ("T1", "T2", "T3", "V2"))
        want = 0.7853 * 7850 * (t1 * t1 - t2 * t2) * t3 * 1e-9
        chk.ok("V1 / V3 are the numbers the formulas gave", abs((ws["V1"].value or 0) - round(want, 6)) < 1e-6 and abs((ws["V3"].value or 0) - round(round(want, 6) * v2, 6)) < 1e-5,
               (ws["V1"].value, want, ws["V3"].value))
        code, x = c.call("GET", f"/api/artikli/{A['id']}/export.xlsx")
        wb = openpyxl.load_workbook(io.BytesIO(x))
        chk.ok("the normal export keeps its live formulas", isinstance(wb["KOSOVNICA"]["V1"].value, str) and wb["KOSOVNICA"]["V1"].value.startswith("="))
    chk.guard("F-13", f13)

    # -------------------------------------------------- screen checks
    def screen():
        from playwright.sync_api import sync_playwright
        errs = []
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            p = br.new_page(viewport={"width": 1920, "height": 1080})
            p.on("pageerror", lambda e: errs.append(str(e)))
            chk.head("F-10 page fits the window")
            _, N = c.post("/api/narocila", {"number": "F10-1", "lines": [{"pos": "1", "drawing_no": "F9-1", "qty": 1}, {"pos": "2", "drawing_no": "F3-NOV", "qty": 1}]})
            for h in ("#/domov", "#/iskanje", f"#/narocilo/{N['id']}"):
                p.goto(srv.base + "/" + h); p.wait_for_timeout(900)
                sh = p.evaluate("document.documentElement.scrollHeight")
                chk.ok(f"{h}: no page scroll bar at 1920×1080 (page {sh} px)", sh <= 1080, sh)

            chk.head("F-3 confirming an order with unfinished BOMs")
            p.click("#n_confirm")
            p.wait_for_timeout(400)
            box = p.text_content(".askbox") if p.is_visible(".askbox") else ""
            chk.ok("the question names the unfinished drawings", "F3-NOV" in box and "Vseeno potrdi" in box, box[:300])
            chk.ok("Prekliči has the focus (Enter does not confirm)", p.evaluate("() => document.activeElement && document.activeElement.hasAttribute('data-no')"))
            p.keyboard.press("Escape")

            chk.head("F-9 header badge")
            p.goto(srv.base + f"/#/artikel/{S.get('f9')}"); p.wait_for_timeout(1200)
            st = p.text_content(".ehead .status") or ""
            chk.ok("badge is not »V redu« while Za preveriti has entries", "V redu" not in st and "preveriti" in st, st)

            chk.head("F-6 typed name kept on Ctrl+S")
            _, A6 = c.post("/api/artikli", {"drawing_no": "F6-1", "lines": [{"pos": "1", "material_id": PL5["id"], "qty": 1, "length": 300, "width": 200}]})
            p.goto(srv.base + f"/#/artikel/{A6['id']}"); p.wait_for_timeout(1200)
            n = p.locator('#grid input[data-f="naziv"]').count()
            last = p.locator('#grid input[data-f="naziv"]').nth(n - 1)
            last.click(); p.keyboard.type("XYZ TEST 1", delay=10); p.wait_for_timeout(150)
            p.keyboard.press("Control+s"); p.wait_for_timeout(1800)
            _, a6 = c.get(f"/api/artikli/{A6['id']}")
            chk.ok("the typed text is saved as a line (»ni v bazi«), not dropped", any("XYZ TEST 1" in (l.get("naziv") or "") for l in a6["lines"]), [l.get("naziv") for l in a6["lines"]])

            chk.head("F-11 / F-12 impossible values marked while typing")
            _, A11 = c.post("/api/artikli", {"drawing_no": "F11-1", "lines": [{"pos": "1", "material_id": PL5["id"], "qty": 1, "d_out": 320, "d_in": 100}]})
            p.goto(srv.base + f"/#/artikel/{A11['id']}"); p.wait_for_timeout(1200)
            w = '#grid tr[data-i="0"] input[data-f="w"]'
            p.fill(w, "400"); p.dispatch_event(w, "input"); p.wait_for_timeout(200)
            chk.ok("hole bigger than the ring: cell red at once", "err" in (p.get_attribute(w, "class") or ""), p.get_attribute(w, "title"))
            chk.ok("its mass cell red with the reason", "neg" in (p.get_attribute('#grid tr[data-i="0"] [data-net]', "class") or ""))
            chk.ok("badge says there is something to check", "V redu" not in (p.text_content(".ehead .status") or ""))
            p.keyboard.press("Control+s"); p.wait_for_timeout(800)
            chk.ok("saving refused, the record unchanged", c.get(f"/api/artikli/{A11['id']}")[1]["lines"][0]["d_in"] == 100)

            chk.head("F-18 ~900 px window")
            p.set_viewport_size({"width": 900, "height": 1000})
            p.goto(srv.base + "/#/domov"); p.wait_for_timeout(300)
            p.goto(srv.base + f"/#/narocilo/{N['id']}"); p.wait_for_timeout(1200)
            L, Rr = p.evaluate("[...document.querySelectorAll('.split > .pane-l, .split > .pane-r')].map(e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.bottom]; })")
            chk.ok("order: list full width, side panel below it", L[2] > 800 and Rr[1] >= L[3] - 1, (L, Rr))
            dn = p.evaluate("(() => { const i = document.querySelector('#ngrid tr[data-i=\"0\"] input[data-f=drawing_no]'); return [i.scrollWidth, i.clientWidth]; })()")
            chk.ok("drawing numbers not cut off", dn[0] <= dn[1] + 1, dn)
            br.close()
        chk.ok("no JS errors", not errs, errs)
    chk.guard("screen", screen)

    # -------------------------------------------------- the auditor's own import files (tools/test/samples/qa_2026_12_23)
    def samples():
        chk.head("auditor's import files")
        root = Path(__file__).resolve().parent / "samples" / "qa_2026_12_23"
        want = {"narocilo.xlsx": ("narocilo", "table", 4), "seznam.csv": ("artikel", "table", 2), "stueckliste.xlsx": ("artikel", "table", 4),
                "tabela.dxf": ("artikel", "table", 5), "stara_kosovnica.xlsx": ("narocilo", "legacy_order", 2),
                "broken/renamed.xls": ("artikel", "table", 4), "broken/real_xls_named.xlsx": ("artikel", "table", 4)}
        for rel, (purpose, kind, n) in want.items():
            code, r = upload(c, Path(rel).name, (root / rel).read_bytes(), purpose)
            got = len(r.get("lines") or r.get("drawings") or []) if code == 200 else None
            chk.ok(f"{rel}: {kind} with {n} lines/drawings", code == 200 and r.get("kind") == kind and got == n, (code, r.get("kind") if code == 200 else r, got))
        bad = []
        for f in sorted(root.rglob("*")):
            if f.is_file():
                for purpose in ("artikel", "narocilo"):
                    code, r = upload(c, f.name, f.read_bytes(), purpose)
                    if code not in (200, 400):
                        bad.append((str(f.relative_to(root)), purpose, code))
        chk.ok("every file (also the broken ones and laser parts) answered 200 or 400", not bad, bad)
    chk.guard("samples", samples)

    # -------------------------------------------------- F-8 password guessing (a second server, sign-in on)
    def f8():
        chk.head("F-8 password guessing")
        from harness import Client
        with Server(signin=True) as s2:
            adm = Client(s2.base)
            adm.post("/api/auth/signin", {"name": "Admin", "password": ""})
            adm.post("/api/users", {"name": "Jana", "password": "pravo-geslo", "is_admin": False})
            adm.post("/api/users", {"name": "Bor", "password": "borovo", "is_admin": False})
            g = Client(s2.base)
            codes = [g.post("/api/auth/signin", {"name": "Jana", "password": f"x{i}"})[0] for i in range(5)]
            chk.ok("5 wrong passwords: 401 each", codes == [401] * 5, codes)
            code, r = g.post("/api/auth/signin", {"name": "Jana", "password": "pravo-geslo"})
            chk.ok("then the name is locked for a while – even the right password waits (429 with a message)", code == 429 and "poskus" in str(r), (code, r))
            code, _ = Client(s2.base).post("/api/auth/signin", {"name": "Bor", "password": "borovo"})
            chk.ok("other users can still sign in", code == 200, code)
            res, lock = [], threading.Lock()

            def guess(i):
                cc = Client(s2.base)
                code, _ = cc.post("/api/auth/signin", {"name": "Bor", "password": f"y{i}"})
                with lock:
                    res.append(code)
            t0 = time.time()
            th = [threading.Thread(target=guess, args=(i,)) for i in range(20)]
            [t.start() for t in th]
            [t.join(30) for t in th]
            chk.ok(f"20 guesses at once: at most 5 checked, the rest refused (429) – {res.count(401)}×401, {res.count(429)}×429",
                   res.count(401) <= 5 and res.count(429) >= 15 and len(res) == 20, res)
            # behind the HTTPS front (Caddy on the same server) every request comes from 127.0.0.1: the limit per
            # computer must follow the address the front passes on, not lock everybody out together
            import json as _json
            import urllib.request as _ur

            def via_front(ip, name, pw):
                rq = _ur.Request(s2.base + "/api/auth/signin", data=_json.dumps({"name": name, "password": pw}).encode(),
                                 headers={"Content-Type": "application/json", "X-Forwarded-For": ip}, method="POST")
                try:
                    return _ur.urlopen(rq, timeout=20).status
                except _ur.HTTPError as e:
                    return e.code
            adm.post("/api/users", {"name": "Cene", "password": "cenovo", "is_admin": False})
            codes = [via_front("10.0.0.7", f"neznan{i}", "x") for i in range(21)]
            chk.ok("behind the front: 20 wrong tries from one PC lock that PC (429)", codes[-1] == 429 and codes[:20].count(401) == 20, codes)
            chk.ok("… while another PC behind the same front signs in normally", via_front("10.0.0.8", "Cene", "cenovo") == 200)
    chk.guard("F-8", f8)
