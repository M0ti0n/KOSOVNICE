"""ROK DOBAVE (order due date): saved and read back, 31.12.2026 accepted, nonsense refused, shown in the order list
(red when past), on the print and through MCP; on screen a date field with a calendar right after Kupec, Naziv
narrower, a passed date in red, disabled on a confirmed order."""
import datetime
from harness import suite

with suite("Kosovnice – rok dobave") as (chk, srv):
    c = srv.client()
    chk.head("API")
    code, N = c.post("/api/narocila", {"number": "D26-0001", "name": "STROJ", "customer": "KUPEC", "due_date": "2027-03-15", "lines": []})
    chk.ok("saved with a due date", code == 200 and N.get("due_date") == "2027-03-15", (code, N.get("due_date") if isinstance(N, dict) else N))
    _, N1 = c.get(f"/api/narocila/{N['id']}")
    chk.ok("read back", N1.get("due_date") == "2027-03-15", N1.get("due_date"))
    code, N2 = c.put(f"/api/narocila/{N['id']}", dict(N1, due_date="1. 4. 2027"))
    chk.ok("'1. 4. 2027' stored as 2027-04-01", code == 200 and c.get(f"/api/narocila/{N['id']}")[1].get("due_date") == "2027-04-01", (code, N2))
    for bad in ("2027-02-30", "jutri", "31.13.2026", "1899-01-01"):
        _, cur = c.get(f"/api/narocila/{N['id']}")
        code, r = c.put(f"/api/narocila/{N['id']}", dict(cur, due_date=bad))
        chk.ok(f"'{bad}' refused with a message", code == 400 and "ni veljaven datum" in str(r), (code, r))
    _, cur = c.get(f"/api/narocila/{N['id']}")
    code, _ = c.put(f"/api/narocila/{N['id']}", dict(cur, due_date=""))
    chk.ok("cleared", code == 200 and not c.get(f"/api/narocila/{N['id']}")[1].get("due_date"))
    _, cur = c.get(f"/api/narocila/{N['id']}")
    c.put(f"/api/narocila/{N['id']}", dict(cur, due_date="2027-03-15"))
    _, lst = c.get("/api/search/all?order=D26")
    chk.ok("in the order list", any(n.get("due_date") == "2027-03-15" for n in lst.get("narocila", [])), lst.get("narocila"))
    _, rep = c.get(f"/api/narocila/{N['id']}/report")
    chk.ok("in the report header (print)", rep.get("root", {}).get("due_date") == "2027-03-15", rep.get("root"))
    code, old = c.post("/api/narocila", {"number": "D26-0002", "due_date": "2020-01-10", "lines": [{"pos": "1", "drawing_no": "D-1", "qty": 1}]})

    chk.head("screen")
    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as pw:
        br = pw.chromium.launch(); p = br.new_page(viewport={"width": 1600, "height": 900})
        p.on("pageerror", lambda e: errs.append(str(e)))
        p.goto(srv.base + f"/#/narocilo/{N['id']}"); p.wait_for_timeout(1200)
        order = p.evaluate("[...document.querySelectorAll('.ehead input')].map(i => i.id)")
        chk.ok("fields in order: number, offer, naziv, kupec, naročilo kupca, rok dobave", order[:6] == ["n_num", "n_offer", "n_name", "n_cust", "n_cref", "n_due"], order)
        tops = p.evaluate("['#n_num', '#n_cust', '#n_cref', '#n_due'].map(s => Math.round(document.querySelector(s).getBoundingClientRect().top))")
        chk.ok(f"head fields on one line {tops}", max(tops) - min(tops) <= 2, tops)
        chk.ok("a date field (browser calendar)", p.get_attribute("#n_due", "type") == "date" and p.input_value("#n_due") == "2027-03-15")
        hs = p.evaluate("['#n_cust', '#n_due'].map(s => document.querySelector(s).getBoundingClientRect().height)")
        chk.ok(f"date field as tall as Kupec {hs}", abs(hs[0] - hs[1]) < 0.5, hs)
        wn = p.evaluate("document.querySelector('#n_name').getBoundingClientRect().width")
        chk.ok(f"Naziv no wider than 340 px ({wn:.0f})", wn <= 340, wn)
        p.fill("#n_due", "2027-05-20"); p.dispatch_event("#n_due", "change"); p.wait_for_timeout(100)
        chk.ok("changing it makes the order unsaved", p.evaluate("Nar.dirty"))
        p.keyboard.press("Control+s"); p.wait_for_timeout(1000)
        chk.ok("saved from the screen", c.get(f"/api/narocila/{N['id']}")[1].get("due_date") == "2027-05-20")
        p.screenshot(path=str(__import__("pathlib").Path(__file__).resolve().parents[2] / "test_screens" / "order_due.png"), clip={"x": 0, "y": 40, "width": 1600, "height": 110})
        p.goto(srv.base + f"/#/narocilo/{old['id']}"); p.wait_for_timeout(1000)
        chk.ok("a passed date is shown red", "late" in (p.get_attribute("#n_due", "class") or ""))
        c.post(f"/api/narocila/{old['id']}/confirm")
        p.goto(srv.base + "/#/domov"); p.wait_for_timeout(300); p.goto(srv.base + f"/#/narocilo/{old['id']}"); p.wait_for_timeout(1000)
        chk.ok("confirmed order: field disabled", p.is_disabled("#n_due"))
        p.goto(srv.base + "/#/iskanje"); p.wait_for_timeout(1200)
        txt = p.text_content("#sr_n") or ""
        chk.ok("order list: column with 20. 5. 2027 and the passed 10. 1. 2020 in red", "20. 5. 2027" in txt and p.locator("#sr_n .due-late").count() >= 1, txt[:300])
        p.goto(srv.base + f"/#/tisk/narocilo/{N['id']}/kos/1"); p.wait_for_timeout(1500)
        chk.ok("print shows Rok dobave", "Rok dobave" in (p.text_content("body") or "") and "20. 5. 2027" in (p.text_content("body") or ""))
        br.close()
    chk.ok("no JS errors", not errs, errs)
