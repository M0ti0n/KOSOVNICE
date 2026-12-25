"""Using the screens like a novice, and trying to break them: every screen with an empty database and with data;
saving empty forms, letters in number fields, negative and huge numbers; double clicks; leaving and coming back
with unsaved changes; two tabs saving the same order; names with HTML in them shown on every screen (must stay
text); narrow windows (900 and 1280 px: nothing wider than the window) and the dark theme; keyboard only; a 'monkey' that clicks and types at
random on every screen; a big order opened and scrolled.

The rule everywhere: no JavaScript error, no 'undefined' / 'NaN' / '[object Object]' shown, the server keeps
running. Each check names the screen and what was done, so a failure says where to look."""
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import suite  # noqa: E402

random.seed(11)
XSS = "<img src=x onerror=window.__xss=1>"
JUNK_TEXT = ["", " ", "abc", "-5", "1e999", "99999999999", "0", "1,5", "=1+1", XSS, "😀ČŠŽ", "x" * 500, "NaN", "null"]
SCREENS = ["#/domov", "#/artikel/new", "#/narocilo/new", "#/materiali", "#/materiali/prep", "#/materiali/opozorila", "#/iskanje",
           "#/nastavitve", "#/administracija", "#/tisk/risbe"]
BAD_WORDS = ("undefined", "NaN", "[object Object]", "Infinity", "null null")
DANGER = ("izbriši", "brisanje", "odstrani", "odjava", "ponastavi", "zamenjaj", "odkleni", "potrdi naročilo", "prenesi", "izvozi", "natisni", "tiskaj")

with suite("Kosovnice – zaslon: kot začetnik in do meje") as (chk, srv):
    c = srv.client()
    from playwright.sync_api import sync_playwright

    _, mats = c.get("/api/materials?q=pl%205")
    pl = mats["items"][0]

    def bad_words(pg):
        """Words that mean a value went missing on screen (in visible text only, inputs excluded)."""
        txt = pg.evaluate("document.body.innerText")
        return [w for w in BAD_WORDS if w in txt]

    with sync_playwright() as pw:
        br = pw.chromium.launch()
        errs = []

        def page(w=1600, h=900):
            pg = br.new_page(viewport={"width": w, "height": h})
            pg.on("pageerror", lambda e, pg=pg: errs.append((pg.url, str(e)[:300])))
            pg.on("console", lambda m, pg=pg: m.type == "error" and "Failed to load resource" not in m.text and errs.append((pg.url, "console: " + m.text[:300])))
            pg.on("dialog", lambda d: d.dismiss())
            return pg

        def settle(pg, ms=700):
            pg.wait_for_timeout(ms)
            if pg.is_visible(".askbox"):          # a question popped up: a novice presses the safe button
                b = pg.locator(".askbox [data-no], .askbox [data-cancel], .askbox [data-alt]").first
                if b.count():
                    b.click()
                pg.wait_for_timeout(300)

        # ---------------------------------------------------------------- every screen, empty
        chk.head("every screen with an empty database")
        pg = page()
        for s in SCREENS:
            n0 = len(errs)
            pg.goto(srv.base + "/" + s)
            settle(pg, 1200)
            chk.ok(f"{s}: opens without errors", len(errs) == n0, errs[n0:n0 + 3])
            chk.ok(f"{s}: no missing values shown", not bad_words(pg), bad_words(pg))
        pg.close()

        # ---------------------------------------------------------------- a novice on a new artikel
        chk.head("new artikel like a novice")
        pg = page()
        pg.goto(srv.base + "/#/artikel/new")
        settle(pg, 1000)
        n0 = len(errs)
        pg.click("#a_save")
        settle(pg)
        chk.ok("save an empty artikel: a message, no error", len(errs) == n0 and pg.text_content("#toast").strip(), (errs[n0:], pg.text_content("#toast")))
        _, lst = c.get("/api/artikli")
        items = lst.get("items", lst) if isinstance(lst, dict) else lst
        chk.ok("nothing saved", not items, items[:2])
        pg.fill("#h_drawing", "NOVINEC-1")
        pg.fill("#h_name", XSS)
        for f in ("pos", "qty", "l", "w", "corr", "naziv"):
            for v in JUNK_TEXT:
                loc = pg.locator(f'[data-f="{f}"]').first
                if loc.count() and loc.is_editable():
                    loc.fill(v)
                    loc.press("Tab")
        settle(pg, 300)
        chk.ok("junk typed in every line field: no error", len(errs) == n0, errs[n0:n0 + 3])
        pg.locator('[data-f="pos"]').first.fill("1")
        if pg.locator('[data-f="qty"]').first.is_editable():
            pg.locator('[data-f="qty"]').first.fill("-5")
        pg.click("#a_save")
        settle(pg)
        chk.ok("negative quantity: refused with a message", "kos" in pg.text_content("#toast").lower() or "negat" in pg.text_content("#toast").lower()
               or pg.text_content("#toast").strip(), pg.text_content("#toast"))
        def fill_if(f, v):
            loc = pg.locator(f'[data-f="{f}"]').first
            if loc.count() and loc.is_editable():
                loc.fill(v)
                loc.press("Tab")
                settle(pg, 300)
        fill_if("qty", "2")
        fill_if("naziv", "PL 5")          # the material is recognised from the name
        settle(pg, 800)
        fill_if("l", "300")
        fill_if("w", "200")
        pg.locator("#a_save").dblclick()
        settle(pg, 1500)
        _, lst = c.get("/api/artikli?q=NOVINEC")
        items = lst.get("items", lst) if isinstance(lst, dict) else lst
        chk.ok("double click on Shrani: one artikel", len([x for x in items if x["drawing_no"] == "NOVINEC-1"]) == 1, [x["drawing_no"] for x in items])
        chk.ok("HTML in the name stays text", pg.evaluate("window.__xss") is None)
        chk.ok("no error on the way", len(errs) == n0, errs[n0:n0 + 3])
        pg.close()

        # ---------------------------------------------------------------- HTML names everywhere
        chk.head("names with HTML on every screen")
        _, a = c.post("/api/artikli", {"drawing_no": "X<b>1</b>", "drawing_name": XSS, "artikel_no": "", "note": XSS,
                                       "lines": [{"pos": "1", "material_id": pl["id"], "qty": 1, "length": 100, "width": 100, "note": XSS},
                                                 {"pos": "2", "naziv": XSS, "qty": 1, "unit_mass": 1, "calc": "C"}]})
        _, n = c.post("/api/narocila", {"number": "N<i>1</i>", "name": XSS, "customer": XSS, "customer_ref": XSS, "note": XSS,
                                        "sklopi": [{"id": "s1", "name": XSS, "color": "#2b6cb0"}],
                                        "lines": [{"pos": "1", "drawing_no": "X<b>1</b>", "qty": 1, "sklop": "s1", "note": XSS}]})
        c.post("/api/import/companies", {"name": XSS, "customer": XSS, "rules": {"skip": [XSS], "sklopi": XSS}})
        c.put("/api/company", {"sklopi": XSS})
        pg = page()
        for s in SCREENS + [f"#/artikel/{a['id']}", f"#/narocilo/{n['id']}", "#/iskanje/" + "img", f"#/tisk/artikel/{a['id']}/kos/1",
                            f"#/tisk/narocilo/{n['id']}/kos/1", f"#/tisk/narocilo/{n['id']}/delavnica/1", f"#/tisk/narocilo/{n['id']}/poraba/1"]:
            n0 = len(errs)
            pg.goto(srv.base + "/" + s)
            settle(pg, 1200)
            for tab in pg.locator('[role="tab"]:not([disabled])').all()[:8]:
                try:
                    tab.click(timeout=2000)
                    settle(pg, 400)
                except Exception:  # noqa – a tab that went away
                    pass
            chk.ok(f"{s}: HTML shown as text, no error", pg.evaluate("window.__xss") is None and len(errs) == n0, errs[n0:n0 + 3])
        pg.close()

        # ---------------------------------------------------------------- unsaved changes
        chk.head("leaving with unsaved changes")
        pg = page()
        pg.goto(srv.base + f"/#/artikel/{a['id']}")
        settle(pg, 1000)
        pg.fill("#h_name", "SPREMENJENO")
        pg.dispatch_event("#h_name", "input")
        pg.goto(srv.base + "/#/domov")
        settle(pg)
        pg.goto(srv.base + f"/#/artikel/{a['id']}")
        settle(pg, 1000)
        chk.ok("back on the artikel: the unsaved change is still there", pg.input_value("#h_name") == "SPREMENJENO", pg.input_value("#h_name"))
        asked = []
        pg.on("dialog", lambda d: (asked.append(d.type), d.dismiss()))
        try:
            pg.reload(timeout=5000)
        except Exception:  # noqa – dismissing 'leave page?' keeps the page: reload does not finish
            pass
        chk.ok("refresh with unsaved changes: the browser asks first", "beforeunload" in asked, asked)
        pg.close()

        # ---------------------------------------------------------------- two tabs, one order
        chk.head("two tabs save the same order")
        _, n2 = c.post("/api/narocila", {"number": "N26-DVA", "lines": [{"pos": "1", "drawing_no": "DVA-1", "qty": 1}]})
        p1, p2 = page(), page()
        for p_ in (p1, p2):
            p_.goto(srv.base + f"/#/narocilo/{n2['id']}")
            settle(p_, 1200)
        p1.fill("#n_name", "PRVI")
        p1.dispatch_event("#n_name", "input")
        p1.click("#n_save")
        settle(p1, 1000)
        p2.fill("#n_name", "DRUGI")
        p2.dispatch_event("#n_name", "input")
        p2.click("#n_save")
        settle(p2, 1000)
        chk.ok("the second tab is told someone saved in between", "medtem" in p2.text_content("#toast").lower() or "osveži" in p2.text_content("#toast").lower(),
               p2.text_content("#toast"))
        chk.ok("the first save is kept", c.get(f"/api/narocila/{n2['id']}")[1]["name"] == "PRVI")
        p1.close()
        p2.close()

        # ---------------------------------------------------------------- phone and tablet
        chk.head("narrow windows (the target is 1920×1080; 900 px must stay usable; a phone must not scroll sideways)")
        for w, h in ((375, 740), (900, 1000), (1280, 800)):
            pg = page(w, h)
            for s in SCREENS[:9] + [f"#/artikel/{a['id']}", f"#/narocilo/{n['id']}"]:
                pg.goto(srv.base + "/" + s)
                settle(pg, 900)
                over = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                chk.ok(f"{w}px {s}: not wider than the screen (+{over}px)", over <= 2, over)
            pg.close()

        chk.head("dark theme")
        pg = page()
        pg.goto(srv.base + "/#/domov")
        settle(pg, 800)
        pg.evaluate("PREFS.set('theme', 'dark')")
        for s in SCREENS[:9] + [f"#/artikel/{a['id']}", f"#/narocilo/{n['id']}"]:
            n0 = len(errs)
            pg.goto(srv.base + "/" + s)
            settle(pg, 900)
            dark = pg.evaluate("document.documentElement.dataset.theme || document.body.className")
            same = pg.evaluate("""(() => { const b = getComputedStyle(document.body); return b.color === b.backgroundColor; })()""")
            chk.ok(f"dark {s}: opens, text not the colour of the page", len(errs) == n0 and not same, (dark, errs[n0:n0 + 2]))
        pg.evaluate("PREFS.set('theme', 'light')")
        pg.close()

        # ---------------------------------------------------------------- keyboard only
        chk.head("keyboard only")
        pg = page()
        for s in ("#/artikel/new", "#/narocilo/new", "#/materiali", "#/nastavitve"):
            n0 = len(errs)
            pg.goto(srv.base + "/" + s)
            settle(pg, 900)
            for _ in range(40):
                pg.keyboard.press("Tab")
            for k in ("Enter", "Escape", "ArrowDown", "ArrowUp", "Escape"):
                pg.keyboard.press(k)
                pg.wait_for_timeout(80)
            settle(pg, 300)
            chk.ok(f"{s}: 40× Tab, Enter, arrows, Escape – no error", len(errs) == n0, errs[n0:n0 + 3])
        pg.close()

        # ---------------------------------------------------------------- the monkey
        chk.head("monkey: random clicks and typing on every screen")
        pg = page()
        for s in SCREENS[:9] + [f"#/artikel/{a['id']}", f"#/narocilo/{n['id']}"]:
            n0 = len(errs)
            pg.goto(srv.base + "/" + s)
            settle(pg, 900)
            done = 0
            for _ in range(60):
                if not pg.url.startswith(srv.base):
                    pg.goto(srv.base + "/" + s)
                    settle(pg, 600)
                els = pg.locator("button:visible, a:visible, input:visible, select:visible, textarea:visible, [data-tab]:visible").all()
                if not els:
                    break
                el = random.choice(els)
                try:
                    tag = el.evaluate("e => e.tagName")
                    label = (el.inner_text(timeout=500) if tag in ("BUTTON", "A") else "").lower()
                    if any(d in label for d in DANGER) or (tag == "A" and (el.get_attribute("href") or "").startswith("http")):
                        continue
                    if tag in ("INPUT", "TEXTAREA"):
                        typ = (el.get_attribute("type") or "").lower()
                        if typ in ("file", "checkbox", "radio", "date", "color"):
                            if typ in ("checkbox", "radio"):
                                el.click(timeout=800)
                        else:
                            el.fill(random.choice(JUNK_TEXT), timeout=800)
                            el.press(random.choice(["Tab", "Enter", "Escape"]), timeout=800)
                    elif tag == "SELECT":
                        opts = el.locator("option").all()
                        if opts:
                            v = random.choice(opts).get_attribute("value")
                            if v is not None and not v.startswith("__new"):
                                el.select_option(v, timeout=800)
                    else:
                        el.click(timeout=800)
                    done += 1
                    pg.wait_for_timeout(120)
                    if pg.is_visible(".askbox") or pg.is_visible(".modal"):
                        pg.keyboard.press("Escape")
                        pg.wait_for_timeout(150)
                except Exception:  # noqa – the element moved or went away while clicking: carry on
                    pass
            settle(pg, 400)
            chk.ok(f"{s}: {done} random actions – no error", len(errs) == n0, errs[n0:n0 + 4])
        code, _ = c.get("/api/meta")
        chk.ok("server alive after the monkey", code == 200)
        pg.close()

        # ---------------------------------------------------------------- big order on screen
        chk.head("a big order on screen")
        _, bn = c.post("/api/narocila", {"number": "N26-VELIKO", "lines": [{"pos": str(i + 1), "drawing_no": f"VU-{i // 10}-{i % 10}", "name": f"Del {i}", "qty": 1}
                                                                           for i in range(2000)]})
        pg = page()
        t = time.time()
        pg.goto(srv.base + f"/#/narocilo/{bn['id']}")
        pg.wait_for_selector("#n_save", timeout=60000)
        settle(pg, 500)
        took = time.time() - t
        chk.ok(f"2000 lines open ({took:.1f} s)", took < 20, took)
        t = time.time()
        for _ in range(20):
            pg.mouse.wheel(0, 3000)
            pg.wait_for_timeout(50)
        pg.fill("#n_name", "veliko")
        pg.dispatch_event("#n_name", "input")
        chk.ok(f"scrolls and types ({time.time() - t:.1f} s)", time.time() - t < 15)
        t = time.time()
        pg.click("#n_save")
        pg.wait_for_function("!document.querySelector('#n_save') || !document.querySelector('#n_save').disabled", timeout=60000)
        settle(pg, 1500)
        chk.ok(f"saves ({time.time() - t:.1f} s)", c.get(f"/api/narocila/{bn['id']}")[1]["name"] == "veliko" and time.time() - t < 60)
        pg.close()

        br.close()
        chk.ok("no JavaScript errors anywhere (all listed)", not errs, errs[:15])
    from harness import tracebacks
    chk.ok("server log has no traceback", "Traceback" not in srv.logs_text(), tracebacks(srv.logs_text()))
