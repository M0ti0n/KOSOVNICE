"""Kosovnice – automated browser test (Playwright + Chromium).

Starts its own Kosovnice with an empty temporary database (like api_test.py), fills it with a few artikli and
orders, then drives a real browser through every screen: sign-in, home, search, artikel editor (keyboard),
order, settings, materials, printouts, Administracija. Fails on any JavaScript error, failed API call (5xx) or
missing element. Screenshots of every screen go to the folder given with --shots (default: test_screens).

    pip install playwright
    playwright install chromium
    py tools/test/ui_test.py                       (headless)
    py tools/test/ui_test.py --headed --slow 300   (watch it, 300 ms between steps)
"""
import argparse
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_test as T   # noqa: E402  (server start, tiny client, check())


def seed(base):
    a = T.Client(base)
    a.post("/api/auth/signin", {"name": "Admin", "password": ""})
    a.post("/api/users", {"name": "Janez", "password": "j4nez", "is_admin": False})

    def mat(q, name=None):
        _, r = a.get("/api/materials?q=" + q.replace(" ", "%20"))
        rows = r if isinstance(r, list) else r.get("items", [])
        return [x for x in rows if not name or x["name"] == name][0]
    pl5, ipe = mat("pl 5", "PL 5"), mat("ipe 180")
    L = lambda pos, mid, **k: dict(dict(pos=pos, material_id=mid, qty=1, length=300, width=200), **k)
    _, sub = a.post("/api/artikli", {"drawing_no": "1651-11-02", "drawing_name": "NOSILEC", "artikel_no": "321565",
                                     "lines": [L("1", pl5["id"]), L("3", pl5["id"], qty=2), L("2", ipe["id"], width=None, length=1200)]})
    _, top = a.post("/api/artikli", {"drawing_no": "1651-11-00", "drawing_name": "VRATA SKLOP",
                                     "lines": [{"pos": "1", "kind": "sub", "child_id": sub["id"], "qty": 2}, L("2", ipe["id"], width=None, length=800)]})
    for i in range(25):
        a.post("/api/artikli", {"drawing_no": f"1561-12-{i:02d}", "drawing_name": f"BOBEN DEL {i}", "lines": []})
    for num, cust, dn in (("N26-834", "KUPEC A", "1651-11-00"), ("N25-0869", "KUPEC", "1651-11-02"), ("N26-0012", "KUPEC A", "1561-12-05")):
        a.post("/api/narocila", {"number": num, "name": "STROJ", "customer": cust, "lines": [{"pos": "1", "drawing_no": dn, "qty": 1}]})
    return sub["id"], top["id"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--slow", type=int, default=0)
    ap.add_argument("--shots", default="test_screens")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit("Install first:  pip install playwright  and  playwright install chromium")
    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="kos_ui_"))
    proc, base = T.start_server(tmp, True)
    print(f"Kosovnice under test: {base}   screenshots: {shots.resolve()}\n")
    errors = []
    try:
        sub_id, top_id = seed(base)
        with sync_playwright() as pw:
            br = pw.chromium.launch(headless=not args.headed, slow_mo=args.slow)
            ctx = br.new_context(viewport={"width": 1920, "height": 969}, locale="sl-SI")
            p = ctx.new_page()
            p.on("pageerror", lambda e: errors.append(f"JS error on {p.url}: {e}"))
            p.on("console", lambda m: m.type == "error" and not any(x in m.text for x in ("401", "403", "404", "409"))
                 and errors.append(f"console error on {p.url}: {m.text}"))
            p.on("response", lambda r: r.status >= 500 and errors.append(f"HTTP {r.status} {r.url}"))
            p.on("dialog", lambda d: d.accept())

            def go(h, shot=None, wait=900):
                p.goto(base + "/" + h)
                p.wait_for_timeout(wait)
                if shot:
                    p.screenshot(path=str(shots / f"{shot}.png"))

            # sign-in
            go("", "01_signin")
            T.check("sign-in screen shown", p.is_visible("#signin"))
            p.fill("#si_name", "Admin")
            p.click(".si-go")
            p.wait_for_timeout(1000)
            T.check("signed in as Admin", "Admin" in p.text_content("#btnUser"))
            # home
            go("#/domov", "02_home")
            T.check("home: two columns", p.locator(".homecol").count() == 2)
            p.click('[data-sort="desc"]')
            p.wait_for_timeout(300)
            nums = p.eval_on_selector_all("#ns_res a.r .k2", "els => els.map(e => e.textContent)")
            T.check("home: orders sorted by number ↓", nums[:3] == ["N26-834", "N26-0012", "N25-0869"], nums)
            # menu
            p.click("#brandBtn")
            p.wait_for_timeout(200)
            items = p.eval_on_selector_all(".brandmenu .mi", "els => els.map(e => e.textContent.trim())")
            want = ["Artikli in naročila", "Materiali", "Nastavitve", "Tiskanje", "Administracija", "O programu"]
            T.check("menu order", [next((w for w in want if i.startswith(w)), i) for i in items] == want, items)
            p.keyboard.press("Escape")
            # search
            go("#/iskanje", "03_search")
            p.fill("#sf_mat", "pl 5")
            p.wait_for_timeout(900)
            rows = p.locator("#sr_a tbody tr[data-href]").count()
            T.check("search by material PL 5: 2 artikli", rows == 2, rows)
            p.screenshot(path=str(shots / "04_search_material.png"))
            p.click('#sr_a th[data-k="drawing_no"]')
            p.click("#sr_ah .colpick button")
            p.click('#sr_ah .colmenu input[data-col="artikel_no"]')
            p.wait_for_timeout(300)
            T.check("column chooser hides a column", p.locator('#sr_a th[data-k="artikel_no"]').count() == 0)
            p.click("#sr_ah .colmenu [data-all]")
            p.click("#sf_clear")
            # artikel editor + keyboard
            go(f"#/artikel/{sub_id}", "05_artikel")
            p.click('#grid tr[data-i="0"] input[data-f="qty"]')
            for k in ("ArrowDown", "ArrowRight", "ArrowLeft", "ArrowUp"):
                p.keyboard.press(k)
                p.wait_for_timeout(100)
            where = p.evaluate("() => { const a = document.activeElement, tr = a.closest('tr'); return tr ? tr.dataset.i + '.' + a.dataset.f : '' }")
            T.check("grid: arrows return to the start cell", where == "0.qty", where)
            p.keyboard.type("5")
            p.keyboard.press("Escape")
            T.check("grid: Esc undoes the cell", p.input_value('#grid tr[data-i="0"] input[data-f="qty"]') == "1")
            # report 2.8: #9 '1.250' is 1250 mm; #8 a broken correction formula and #18 'x' pieces stop the save
            cell = lambda i, f: f'#grid tr[data-i="{i}"] input[data-f="{f}"]'
            p.fill(cell(2, "l"), "1.250")
            p.dispatch_event(cell(2, "l"), "input")
            T.check("#9 grid: '1.250' read as 1250 mm", p.evaluate("() => ED.lines[2].length") == 1250, p.evaluate("() => ED.lines[2].length"))
            p.fill(cell(0, "corr"), "=(600x25")
            p.dispatch_event(cell(0, "corr"), "input")
            p.keyboard.press("Control+s")
            p.wait_for_timeout(500)
            T.check("#8 grid: broken correction formula -> not saved", p.evaluate("() => ED.dirty") is True
                    and "Ni shranjeno" in (p.text_content("#toast") or p.text_content("body")))
            p.screenshot(path=str(shots / "05b_bad_cell.png"))
            p.fill(cell(0, "corr"), "")
            p.dispatch_event(cell(0, "corr"), "input")
            p.fill(cell(1, "qty"), "x")
            p.dispatch_event(cell(1, "qty"), "input")
            T.check("#18 grid: 'x' pieces -> red cell", "err" in (p.get_attribute(cell(1, "qty"), "class") or ""))
            p.keyboard.press("Control+s")
            p.wait_for_timeout(500)
            T.check("#18 grid: 'x' pieces -> not saved", p.evaluate("() => ED.dirty") is True)
            p.fill(cell(1, "qty"), "2")
            p.dispatch_event(cell(1, "qty"), "input")
            p.keyboard.press("Control+s")
            p.wait_for_timeout(900)
            T.check("grid: fixed cells -> saved", p.evaluate("() => ED.dirty") is False)
            # copy rows into another artikel, drag rows with the position lock off and on, Alt+↓
            names = lambda: p.evaluate("() => ED.lines.filter(l => l.material || l.child).map(l => l.pos + ':' + (l.material ? l.material.name : 'S') + 'x' + l.qty)")
            go(f"#/artikel/{sub_id}")
            p.check('#grid [data-chk="0"]'); p.check('#grid [data-chk="1"]')
            p.click("#g_copy")
            go(f"#/artikel/{top_id}")
            before = names()
            p.click("#g_paste")
            p.wait_for_timeout(300)
            T.check("rows pasted at the end with the next positions", names() == before + ["3:PL 5x1", "4:PL 5x2"], names())
            p.evaluate("() => localStorage.setItem('kos_poslock', '0')")
            p.click("#g_lock")   # -> locked
            T.check("POZ. lock toggles on", p.evaluate("() => localStorage.getItem('kos_poslock')") == "1")
            p.drag_and_drop('#grid [data-drag="3"]', '#grid tr[data-i="0"]', target_position={"x": 200, "y": 3})
            p.wait_for_timeout(300)
            T.check("drag with lock on: numbers stay, content moves", [x.split(":")[0] for x in names()] == ["1", "2", "3", "4"]
                    and names()[0] == "1:PL 5x2", names())
            p.click("#g_lock")   # -> unlocked
            box = p.locator('#grid tr[data-i="1"]').bounding_box()
            p.drag_and_drop('#grid [data-drag="0"]', '#grid tr[data-i="1"]', target_position={"x": 200, "y": box["height"] - 3})
            p.wait_for_timeout(300)
            T.check("drag with lock off: the row goes with its number", names()[1] == "1:PL 5x2", names())
            p.click('#grid tr[data-i="0"] input[data-f="qty"]')
            p.keyboard.press("Alt+ArrowDown")
            p.wait_for_timeout(300)
            T.check("Alt+↓ moves the row down", names()[1].startswith("2:"), names())
            p.screenshot(path=str(shots / "05c_moved_rows.png"))
            p.keyboard.press("Control+s")
            p.wait_for_timeout(900)
            T.check("moved and pasted rows saved", p.evaluate("() => ED.dirty") is False)
            # order
            go("#/domov")
            p.click("#ns_res a.r")
            p.wait_for_timeout(1000)
            p.screenshot(path=str(shots / "06_order.png"))
            for i in range(p.locator(".tabs a, .tabs button, [data-tab]").count()):
                try:
                    p.locator(".tabs a, .tabs button, [data-tab]").nth(i).click(timeout=800)
                    p.wait_for_timeout(200)
                except Exception:  # noqa
                    pass
            # other screens
            for h, name in (("#/materiali", "07_materials"), ("#/materiali/opozorila", "08_materials_warnings"),
                            ("#/materiali/prep", "09_recognition"), ("#/nastavitve", "10_settings"),
                            (f"#/tisk/artikel/{top_id}/kos", "11_print_bom"), (f"#/tisk/artikel/{top_id}/delavnica", "12_print_workshop"),
                            ("#/administracija", "13_admin"), ("#/artikel/new", "14_new_artikel"), ("#/narocilo/new", "15_new_order")):
                go(h, name)
            go("#/administracija")
            T.check("Administracija lists users", p.locator("#adm_users tr[data-id]").count() == 2)
            # a normal user
            ctx2 = br.new_context(viewport={"width": 1600, "height": 900})
            q = ctx2.new_page()
            q.on("pageerror", lambda e: errors.append(f"JS error (Janez) on {q.url}: {e}"))
            q.goto(base + "/")
            q.wait_for_timeout(700)
            q.fill("#si_name", "Janez")
            q.fill("#si_pw", "j4nez")
            q.click(".si-go")
            q.wait_for_timeout(900)
            q.click("#brandBtn")
            q.wait_for_timeout(200)
            T.check("non-admin: no Administracija in the menu", q.locator('.brandmenu a[href="#/administracija"]').count() == 0)
            q.keyboard.press("Escape")
            # #14: the session ends (admin sets a new password) while Janez is on another screen; the home screen
            # sends two requests at once – after one sign-in both lists must load
            adm = T.Client(base)
            adm.post("/api/auth/signin", {"name": "Admin", "password": ""})
            jid = next(u["id"] for u in adm.get("/api/users")[1] if u["name"] == "Janez")
            adm.put(f"/api/users/{jid}", {"password": "novo1"})
            q.goto(base + "/#/iskanje")
            q.wait_for_timeout(600)
            q.goto(base + "/#/domov")
            q.wait_for_timeout(900)
            T.check("#14 ended session: sign-in screen shown", q.is_visible("#signin"))
            q.fill("#si_pw", "novo1")
            q.click(".si-go")
            q.wait_for_timeout(1500)
            T.check("#14 after signing in again both home lists load",
                    q.locator("#as_res a.r").count() > 0 and q.locator("#ns_res a.r").count() > 0,
                    (q.locator("#as_res a.r").count(), q.locator("#ns_res a.r").count()))
            q.click("#btnUser")
            q.wait_for_timeout(300)
            q.screenshot(path=str(shots / "16_user_menu.png"))
            q.click("#pw_out")
            q.wait_for_timeout(1200)
            T.check("sign-out shows the sign-in screen", q.is_visible("#signin"))
            # #15: the server does not answer – a message on the card, no JavaScript error
            q.route("**/api/auth/signin", lambda r: r.abort())
            q.fill("#si_name", "Janez")
            q.click(".si-go")
            q.wait_for_timeout(600)
            T.check("#15 sign-in with the server down: message shown", "Strežnik" in (q.text_content("#si_err") or ""))
            q.unroute("**/api/auth/signin")
            # dark theme
            p.evaluate("() => { document.documentElement.dataset.theme = 'dark' }")
            go("#/iskanje", "17_dark_search")
            br.close()
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except Exception:  # noqa
            proc.kill()
    T.check("no JavaScript errors / server errors in the browser", not errors, "\n    ".join(errors[:20]))
    log = (tmp / "server.log").read_text(encoding="utf-8", errors="replace")
    T.check("server log has no Python traceback", "Traceback" not in log)
    failed = [r for r in T.RESULTS if not r[0]]
    print(f"\n{len(T.RESULTS) - len(failed)} passed, {len(failed)} failed   (screenshots in {shots.resolve()})")
    if not args.keep and not failed:
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print(f"Temporary folder kept: {tmp}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
