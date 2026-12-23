"""Kosovnice – browser test: an artikel number typed in an order reaches the artikel ("uredi →" saves first),
an artikel with its own number keeps it (with a message), a number of another artikel is refused.

    py tools/test/order_link_test.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_test as T   # noqa: E402
from playwright.sync_api import sync_playwright   # noqa: E402

tmp = Path(tempfile.mkdtemp())
proc, base = T.start_server(tmp, True)
errs, R = [], []


def ok(n, c, i=""):
    R.append(bool(c))
    print(("PASS " if c else "FAIL ") + n + ("" if c else f"  -> {i}"))



try:
    a = T.Client(base); a.post("/api/auth/signin", {"name": "Admin", "password": ""})
    _, A1 = a.post("/api/artikli", {"drawing_no": "40193-06-000-00", "drawing_name": "PODEST", "lines": []})
    _, A2 = a.post("/api/artikli", {"drawing_no": "40193-06-001-00", "drawing_name": "NOGA", "artikel_no": "521000", "lines": []})
    _, A3 = a.post("/api/artikli", {"drawing_no": "40193-06-002-00", "drawing_name": "ROČAJ", "lines": []})
    _, N = a.post("/api/narocila", {"number": "N26-0932", "lines": [{"pos": "1", "drawing_no": "40193-06-000-00", "qty": 1},
        {"pos": "2", "drawing_no": "40193-06-001-00", "qty": 1}, {"pos": "3", "drawing_no": "40193-06-002-00", "qty": 1}]})
    with sync_playwright() as pw:
        br = pw.chromium.launch(); p = br.new_page(viewport={"width": 1920, "height": 969})
        p.on("pageerror", lambda e: errs.append(str(e))); p.on("dialog", lambda d: d.accept())
        p.goto(base + "/"); p.wait_for_timeout(600); p.fill("#si_name", "Admin"); p.click(".si-go"); p.wait_for_timeout(800)
        p.goto(base + f"/#/artikel/{A1['id']}"); p.wait_for_timeout(1000)   # artikel tab already open, no number
        p.goto(base + f"/#/narocilo/{N['id']}"); p.wait_for_timeout(1000)
        cell = '#ngrid tr[data-i="0"] input[data-f="artikel_no"]'
        p.fill(cell, "522420"); p.dispatch_event(cell, "input"); p.wait_for_timeout(200)
        p.click('#ngrid tr[data-i="0"] [data-open]'); p.wait_for_timeout(400)
        ok("uredi → with unsaved changes asks first (Shrani in odpri / Odpri brez shranjevanja)", p.is_visible(".askbox [data-alt]"))
        p.click(".askbox [data-yes]"); p.wait_for_timeout(1800)
        ok("uredi → »Shrani in odpri« saves the order and opens the artikel", "#/artikel/" in p.url and not p.evaluate("() => typeof Nar !== 'undefined' && Nar.dirty"), p.url)
        ok("the artikel shows the number typed in the order", p.input_value("#h_artno") == "522420", p.input_value("#h_artno") if p.locator("#h_artno").count() else "no field")
        _, aa = a.get(f"/api/artikli/{A1['id']}")
        ok("number saved in the artikel", aa["artikel_no"] == "522420", aa["artikel_no"])
        # different number on an artikel that already has one: kept, warning
        p.goto(base + f"/#/narocilo/{N['id']}"); p.wait_for_timeout(1000)
        c2 = '#ngrid tr[data-i="1"] input[data-f="artikel_no"]'
        p.fill(c2, "599999"); p.dispatch_event(c2, "input"); p.keyboard.press("Control+s"); p.wait_for_timeout(2200)
        _, aa = a.get(f"/api/artikli/{A2['id']}")
        ok("artikel with its own number keeps it; order shows the artikel's number", aa["artikel_no"] == "521000" and p.input_value(c2) == "521000", (aa["artikel_no"], p.input_value(c2)))
        ok("…and a warning says so", "521000" in (p.text_content("#toast") or ""), p.text_content("#toast"))
        # a number another artikel already has: refused, nothing written
        c3 = '#ngrid tr[data-i="2"] input[data-f="artikel_no"]'
        p.fill(c3, "521000"); p.dispatch_event(c3, "input"); p.keyboard.press("Control+s"); p.wait_for_timeout(1500)
        _, aa = a.get(f"/api/artikli/{A3['id']}")
        ok("a number of another artikel is refused with a message", aa["artikel_no"] == "" and "40193-06-001-00" in (p.text_content("#toast") or ""), (aa["artikel_no"], p.text_content("#toast")))
        br.close()
finally:
    proc.terminate()
ok("no JavaScript errors", not errs, errs)
ok("no server traceback", "Traceback" not in (tmp / "server.log").read_text(encoding="utf-8", errors="replace"))
print(f"\n{sum(R)} passed, {len(R) - sum(R)} failed")
sys.exit(0 if all(R) else 1)
