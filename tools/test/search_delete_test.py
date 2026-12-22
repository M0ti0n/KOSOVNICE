"""Kosovnice – browser test: ticking artikli on the search screen (Artikli in naročila) and deleting them.

    py tools/test/search_delete_test.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_test as T   # noqa: E402
from playwright.sync_api import sync_playwright   # noqa: E402
tmp = Path(tempfile.mkdtemp()); proc, base = T.start_server(tmp, True); errs, R = [], []
def ok(n, c, i=""): R.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ("" if c else f"  -> {i}"))
try:
    a = T.Client(base); a.post("/api/auth/signin", {"name": "Admin", "password": ""})
    _, B = a.post("/api/artikli", {"drawing_no": "DEL-B", "drawing_name": "PODSESTAV", "lines": []})
    _, A = a.post("/api/artikli", {"drawing_no": "DEL-A", "drawing_name": "SKLOP", "lines": [{"pos": "1", "kind": "sub", "child_id": B["id"], "qty": 1}]})
    _, C = a.post("/api/artikli", {"drawing_no": "DEL-C", "drawing_name": "V NAROČILU", "lines": []})
    _, D = a.post("/api/artikli", {"drawing_no": "DEL-D", "drawing_name": "PROST", "lines": []})
    _, E = a.post("/api/artikli", {"drawing_no": "DEL-E", "drawing_name": "OSTANE", "lines": []})
    a.post("/api/narocila", {"number": "N-DEL", "lines": [{"pos": "1", "drawing_no": "DEL-C", "qty": 1}]})
    with sync_playwright() as pw:
        br = pw.chromium.launch(); p = br.new_page(viewport={"width": 1920, "height": 969})
        p.on("pageerror", lambda e: errs.append(str(e))); p.on("dialog", lambda d: d.accept())
        p.goto(base + "/"); p.wait_for_timeout(600); p.fill("#si_name", "Admin"); p.click(".si-go"); p.wait_for_timeout(800)
        p.goto(base + f"/#/artikel/{D['id']}"); p.wait_for_timeout(900)   # an open tab of an artikel that gets deleted
        p.goto(base + "/#/iskanje"); p.wait_for_timeout(1000)
        p.fill("#sf_drawing", "DEL-"); p.wait_for_timeout(900)
        ok("delete button off with nothing ticked", not p.is_enabled("#sr_adel"))
        url0 = p.url
        for dn in ("DEL-A", "DEL-B", "DEL-C", "DEL-D"):
            p.locator(f'#sr_a tr:has(td:text-is("{dn}")) [data-asel]').check()
        p.wait_for_timeout(200)
        ok("ticking does not open the artikel", p.url == url0, p.url)
        ok("button counts ticked", p.text_content("#sr_adel").strip() == "Izbriši izbrane (4)", p.text_content("#sr_adel"))
        ok("header box half-ticked", p.evaluate("() => document.querySelector('#sr_aall').indeterminate"))
        p.click('#sr_a th[data-k="drawing_no"]'); p.wait_for_timeout(200)
        ok("ticks stay after sorting", p.locator("#sr_a [data-asel]:checked").count() == 4)
        p.click("#sr_adel"); p.wait_for_timeout(300)
        ok("the app asks in its own dialog, naming the drawings", p.is_visible(".askbox") and "DEL-" in p.text_content(".askbox"), p.is_visible(".askbox"))
        p.click(".askbox [data-yes]"); p.wait_for_timeout(1500)
        left = sorted(x["drawing_no"] for x in a.get("/api/search/all?drawing=DEL-")[1]["artikli"])
        ok("A, B (after A) and D deleted; C (in an order) and E stay", left == ["DEL-C", "DEL-E"], left)
        ok("message names what stayed and why", "DEL-C" in (p.text_content("#toast") or "") and "N-DEL" in (p.text_content("#toast") or ""), p.text_content("#toast"))
        ok("list refreshed, C still ticked", p.locator("#sr_a [data-asel]").count() == 2 and p.locator("#sr_a [data-asel]:checked").count() == 1)
        ok("tab of the deleted artikel closed", p.locator(f'#doctabs a[href="#/artikel/{D["id"]}"]').count() == 0)
        p.uncheck('#sr_a [data-asel]:checked'); p.check("#sr_aall"); p.wait_for_timeout(150)
        ok("header box ticks all shown", p.locator("#sr_a [data-asel]:checked").count() == 2)
        br.close()
    c, r = a.post("/api/artikli/delete", {"ids": ["x"]}); ok("API: bad ids -> 400", c == 400)
    c, r = a.post("/api/artikli/delete", {"ids": [99999]}); ok("API: missing id reported, not a crash", c == 200 and r["refused"][0]["reason"] == "ne obstaja več", r)
finally:
    proc.terminate()
ok("no JS errors", not errs, errs); ok("no traceback", "Traceback" not in (tmp / "server.log").read_text())
print(sum(R), "passed,", len(R) - sum(R), "failed")
sys.exit(0 if all(R) else 1)
