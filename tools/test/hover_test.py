"""»Uvoz ▾« opens after the mouse rests on it for 2 s, closes again when the mouse leaves an unused menu,
stays open once used, and a click still opens / closes it as before."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_test as T
from playwright.sync_api import sync_playwright
tmp = Path(tempfile.mkdtemp()); proc, base = T.start_server(tmp, True); errs, R = [], []
def ok(n, c, i=""): R.append(bool(c)); print(("PASS " if c else "FAIL ") + n + ("" if c else f"  -> {i}"))
try:
    a = T.Client(base); a.post("/api/auth/signin", {"name": "Admin", "password": ""})
    _, A = a.post("/api/artikli", {"drawing_no": "H-1", "lines": []})
    with sync_playwright() as pw:
        br = pw.chromium.launch(); p = br.new_page(viewport={"width": 1600, "height": 900})
        p.on("pageerror", lambda e: errs.append(str(e)))
        p.goto(base + "/"); p.wait_for_timeout(600); p.fill("#si_name", "Admin"); p.click(".si-go"); p.wait_for_timeout(800)
        for where, url, dd in (("artikel", f"/#/artikel/{A['id']}", "#a_imp"), ("naročilo", "/#/narocilo/new", "#n_imp")):
            p.goto(base + url); p.wait_for_timeout(1000)
            btn, panel = f"{dd} [data-dd]", f"{dd} .ddp"
            p.mouse.move(5, 880); p.hover(btn); p.wait_for_timeout(1000)
            ok(f"{where}: still closed after 1 s, bar running", not p.is_visible(panel) and "dd-wait" in p.get_attribute(btn, "class"))
            p.wait_for_timeout(1300)
            ok(f"{where}: open after 2 s", p.is_visible(panel))
            bb = p.locator(f"{panel} .drop").bounding_box(); p.mouse.move(bb["x"] + 40, bb["y"] + 30, steps=8); p.wait_for_timeout(900)
            ok(f"{where}: moving the mouse from the button into the menu keeps it open", p.is_visible(panel))
            p.mouse.move(5, 880); p.wait_for_timeout(900)
            ok(f"{where}: unused menu closes when the mouse leaves", not p.is_visible(panel))
            p.hover(btn); p.wait_for_timeout(700); p.mouse.move(5, 880); p.wait_for_timeout(2000)
            ok(f"{where}: passing over the button does not open it", not p.is_visible(panel))
            p.hover(btn); p.wait_for_timeout(2300); p.click(f"{panel} [data-paste]"); p.mouse.move(5, 880); p.wait_for_timeout(900)
            ok(f"{where}: used menu stays open", p.is_visible(panel))
            p.mouse.click(5, 880); p.wait_for_timeout(200)
            ok(f"{where}: click elsewhere closes it", not p.is_visible(panel))
            p.hover(btn); p.wait_for_timeout(2300); p.click(btn); p.wait_for_timeout(200)
            ok(f"{where}: click on the hover-opened button keeps it open", p.is_visible(panel))
            p.click(btn); p.wait_for_timeout(200)
            ok(f"{where}: second click closes", not p.is_visible(panel))
            p.click(btn); p.wait_for_timeout(200); p.mouse.move(5, 880); p.wait_for_timeout(900)
            ok(f"{where}: clicked-open menu stays open when the mouse leaves", p.is_visible(panel))
            p.mouse.click(5, 880); p.wait_for_timeout(200)
        br.close()
finally:
    proc.terminate()
ok("no JS errors", not errs, errs)
print(sum(R), "passed,", len(R) - sum(R), "failed")
