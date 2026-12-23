"""An artikel renamed in its own screen (drawing number, name, artikel number): orders that are not confirmed show
the new values (saved order, order tab with unsaved changes); a confirmed order keeps what it was confirmed with;
a name / artikel number typed differently in the order stays."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_test as T
from playwright.sync_api import sync_playwright
R, errs = [], []
def ok(n, c, i=""): R.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ("" if c else f"  -> {i}"))
tmp = Path(tempfile.mkdtemp()); proc, base = T.start_server(tmp, True)
try:
    a = T.Client(base); a.post("/api/auth/signin", {"name": "Admin", "password": ""})
    a.post("/api/artikli", {"drawing_no": "KEEP-1", "drawing_name": "ARTIKEL NAZIV", "lines": []})
    _, N = a.post("/api/narocila", {"number": "N26-0001", "lines": [{"pos": "1", "drawing_no": "OLD-1", "qty": 2},
                                                                   {"pos": "2", "drawing_no": "KEEP-1", "name": "MOJ NAZIV", "qty": 1}]})
    aid, kid = N["lines"][0]["artikel_id"], N["lines"][1]["artikel_id"]
    _, A = a.get(f"/api/artikli/{aid}")
    c, _ = a.put(f"/api/artikli/{aid}", {"drawing_no": "NEW-1", "drawing_name": "NOSILEC", "artikel_no": "", "lines": [], "base_updated": A["updated"]})
    _, N2 = a.get(f"/api/narocila/{N['id']}")
    l0 = N2["lines"][0]
    ok("API: order line shows the new drawing number and name", c == 200 and l0["drawing_no"] == "NEW-1" and l0["name"] == "NOSILEC", (c, l0["drawing_no"], l0["name"]))
    ok("API: order history says so", any("OLD-1 preimenovana v NEW-1" in h["text"] for h in N2.get("history", [])), N2.get("history"))
    _, K = a.get(f"/api/artikli/{kid}")
    a.put(f"/api/artikli/{kid}", {"drawing_no": "KEEP-2", "drawing_name": "DRUG NAZIV", "artikel_no": "300555", "lines": [], "base_updated": K["updated"]})
    _, N2 = a.get(f"/api/narocila/{N['id']}")
    l1 = N2["lines"][1]
    ok("API: a name typed differently in the order stays, number and artikel number follow",
       l1["drawing_no"] == "KEEP-2" and l1["name"] == "MOJ NAZIV" and l1["artikel_no"] == "300555", (l1["drawing_no"], l1["name"], l1["artikel_no"]))
    # confirmed order keeps its drawing number
    _, C = a.post("/api/artikli", {"drawing_no": "CONF-1", "lines": [{"pos": "1", "naziv": "X", "qty": 1, "length": 5}]})
    _, NC = a.post("/api/narocila", {"number": "N26-0002", "lines": [{"pos": "1", "drawing_no": "CONF-1", "qty": 1}]})
    a.post(f"/api/narocila/{NC['id']}/confirm")
    _, C1 = a.get(f"/api/artikli/{C['id']}")
    a.put(f"/api/artikli/{C['id']}", {"drawing_no": "CONF-2", "drawing_name": "", "artikel_no": "", "lines": C1["lines"], "base_updated": C1["updated"]})
    _, NC2 = a.get(f"/api/narocila/{NC['id']}")
    ok("API: confirmed order keeps the drawing number it was confirmed with", NC2["lines"][0]["drawing_no"] == "CONF-1", NC2["lines"][0]["drawing_no"])

    with sync_playwright() as pw:
        br = pw.chromium.launch(); p = br.new_page(viewport={"width": 1600, "height": 900})
        p.on("pageerror", lambda e: errs.append(str(e)))
        p.goto(base + "/"); p.wait_for_timeout(600); p.fill("#si_name", "Admin"); p.click(".si-go"); p.wait_for_timeout(800)
        # the user's steps: type a drawing number in the order, open it, rename it, save, go back to the order
        p.goto(base + "/#/narocilo/new"); p.wait_for_timeout(1000)
        p.fill("#n_num", "N26-0003")
        p.click('#ngrid tr[data-i="0"] input[data-f="drawing_no"]'); p.keyboard.type("TEST-77"); p.keyboard.press("Escape"); p.keyboard.press("Tab"); p.wait_for_timeout(300)
        p.click('#ngrid tr[data-i="0"] [data-open]') if p.locator('#ngrid tr[data-i="0"] [data-open]').count() else p.keyboard.press("Control+s")
        p.wait_for_timeout(1500)
        if "#/artikel/" not in p.url:
            p.click('#ngrid tr[data-i="0"] [data-open]'); p.wait_for_timeout(1500)
        ok("screen: artikel TEST-77 opened from the order", "#/artikel/" in p.url and p.input_value("#h_drawing") == "TEST-77", (p.url, p.input_value("#h_drawing") if p.locator("#h_drawing").count() else None))
        p.fill("#h_drawing", "TEST-78"); p.dispatch_event("#h_drawing", "input"); p.click("#a_save"); p.wait_for_timeout(1200)
        p.click('#doctabs a[href^="#/narocilo/"]'); p.wait_for_timeout(1500)
        v = p.input_value('#ngrid tr[data-i="0"] input[data-f="drawing_no"]')
        ok("screen: back in the order the line shows TEST-78", v == "TEST-78", v)
        # an order tab with unsaved changes gets the new number when shown again, and saving keeps it
        p.fill('#ngrid tr[data-i="0"] input[data-f="qty"]', "5"); p.dispatch_event('#ngrid tr[data-i="0"] input[data-f="qty"]', "input")
        p.dispatch_event('#ngrid tr[data-i="0"] input[data-f="qty"]', "change"); p.wait_for_timeout(200)
        p.click('#ngrid tr[data-i="0"] [data-open]'); p.wait_for_timeout(400)
        if p.is_visible(".askbox"):
            p.click(".askbox [data-alt]"); p.wait_for_timeout(1500)   # open without saving: the order tab keeps its change
        if "#/artikel/" in p.url:
            p.fill("#h_drawing", "TEST-79"); p.dispatch_event("#h_drawing", "input"); p.click("#a_save"); p.wait_for_timeout(1200)
            p.click('#doctabs a[href^="#/narocilo/"]'); p.wait_for_timeout(1800)
            v = p.input_value('#ngrid tr[data-i="0"] input[data-f="drawing_no"]')
            ok("screen: order tab shows TEST-79 after the second rename", v == "TEST-79", v)
            p.keyboard.press("Control+s"); p.wait_for_timeout(1200)
            _, lst = a.get("/api/narocila?q=N26-0003")
            rows = lst if isinstance(lst, list) else lst.get("items", [])
            _, N3 = a.get(f"/api/narocila/{rows[0]['id']}")
            ok("screen: saved order has TEST-79, one artikel (no TEST-78 / TEST-77 made again)",
               [l["drawing_no"] for l in N3["lines"]] == ["TEST-79"] and not any(x in str(a.get("/api/artikli?q=TEST-7")[1]) for x in ('"TEST-77"', '"TEST-78"')),
               ([l["drawing_no"] for l in N3["lines"]], a.get("/api/artikli?q=TEST-7")[1]))
        else:
            ok("screen: open from order", False, p.url)
        br.close()
finally:
    proc.terminate()
ok("no JS errors", not errs, errs)
print(sum(R), "passed,", len(R) - sum(R), "failed")
