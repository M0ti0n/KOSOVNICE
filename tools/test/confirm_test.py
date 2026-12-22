"""Delete and other questions use the app's own dialog (ask), not the browser's confirm(): naročilo, artikel, closing a tab with unsaved changes."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_test as T
from playwright.sync_api import sync_playwright
tmp = Path(tempfile.mkdtemp()); proc, base = T.start_server(tmp, True); errs, R = [], []
def ok(n, c, i=""): R.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ("" if c else f"  -> {i}"))
try:
    a = T.Client(base); a.post("/api/auth/signin", {"name": "Admin", "password": ""})
    _, A = a.post("/api/artikli", {"drawing_no": "X-1", "drawing_name": "PODEST", "lines": []})
    _, A2 = a.post("/api/artikli", {"drawing_no": "X-2", "lines": []})
    _, N = a.post("/api/narocila", {"number": "N26-0001", "name": "STROJ", "customer": "KUPEC", "lines": [{"pos": "1", "drawing_no": "X-1", "qty": 1}]})
    with sync_playwright() as pw:
        br = pw.chromium.launch(); p = br.new_page(viewport={"width": 1600, "height": 900})
        native = []
        p.on("dialog", lambda d: (native.append(d.message), d.accept()))
        p.on("pageerror", lambda e: errs.append(str(e)))
        p.goto(base + "/"); p.wait_for_timeout(600); p.fill("#si_name", "Admin"); p.click(".si-go"); p.wait_for_timeout(800)
        p.goto(base + f"/#/narocilo/{N['id']}"); p.wait_for_timeout(1000)
        p.click("#n_del"); p.wait_for_timeout(300)
        ok("order: own dialog, no browser dialog", p.is_visible(".askbox") and not native and "N26-0001" in p.text_content(".askbox"), (native, p.is_visible(".askbox")))
        
        ok("order: Prekliči has the focus", p.evaluate("() => document.activeElement.hasAttribute('data-no')"))
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        ok("order: Esc = no, still there", not p.is_visible(".askbox") and a.get(f"/api/narocila/{N['id']}")[0] == 200)
        p.click("#n_del"); p.wait_for_timeout(300); p.click(".askbox [data-no]"); p.wait_for_timeout(300)
        ok("order: Prekliči = no", a.get(f"/api/narocila/{N['id']}")[0] == 200)
        p.click("#n_del"); p.wait_for_timeout(300); p.click(".askbox [data-yes]"); p.wait_for_timeout(1200)
        ok("order: Izbriši naročilo deletes it, tab closes, no browser dialog", a.get(f"/api/narocila/{N['id']}")[0] == 404 and "#/narocilo" not in p.url and not native, (p.url, native))
        p.goto(base + f"/#/artikel/{A2['id']}"); p.wait_for_timeout(1000)
        p.click("#a_del"); p.wait_for_timeout(300)
        ok("artikel: own dialog with drawing", p.is_visible(".askbox") and "X-2" in p.text_content(".askbox") and not native)
        p.click(".askbox [data-yes]"); p.wait_for_timeout(1200)
        ok("artikel: deleted, no browser dialog", a.get(f"/api/artikli/{A2['id']}")[0] == 404 and not native, native)
        # tab with unsaved changes: closing asks in the app
        p.goto(base + f"/#/artikel/{A['id']}"); p.wait_for_timeout(1000)
        p.fill("#h_name", "PODEST 2"); p.dispatch_event("#h_name", "input")
        p.click(f'#doctabs a[href="#/artikel/{A["id"]}"] [data-close]')
        p.wait_for_timeout(300)
        ok("closing a tab with unsaved changes asks in the app", p.is_visible(".askbox") and not native, native)
        
        br.close()
finally:
    proc.terminate()
ok("no JS errors", not errs, errs)
print(sum(R), "passed", len(R) - sum(R), "failed")
