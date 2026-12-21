"""Kosovnice – browser test of copying / pasting rows and moving rows (artikel and naročilo).

Starts its own Kosovnice with an empty temporary database (like ui_test.py) and checks: Kopiraj / Prilepi between
app tabs and browser windows, renumbering, saved values, sklopi by name, confirmed orders, the position lock, dragging
by the hand handle (one row, ticked rows, below the empty row, onto its own place), Alt+↑/↓, saving and reloading.

    py tools/test/rows_test.py
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_test as T   # noqa: E402
from playwright.sync_api import sync_playwright   # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "test_screens")
OUT.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp()); proc, base = T.start_server(tmp, True)
errs, R = [], []
def ok(name, cond, info=""):
    R.append((bool(cond), name)); print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))
try:
    a = T.Client(base); a.post("/api/auth/signin", {"name": "Admin", "password": ""})
    def mat(q, name):
        _, r = a.get("/api/materials?q=" + q.replace(" ", "%20"))
        return [x for x in (r if isinstance(r, list) else r["items"]) if x["name"] == name][0]
    pl5, pl6, ipe = mat("pl 5", "PL 5"), mat("pl 6", "PL 6"), mat("ipe 180", "IPE 180")
    _, SUB = a.post("/api/artikli", {"drawing_no": "SUB-1", "drawing_name": "PODSESTAV", "lines": [dict(pos="1", material_id=pl5["id"], qty=1, length=100, width=100)]})
    src_lines = [
        dict(pos="1", material_id=pl5["id"], qty=2, length=300, width=200, corr=1500, corr_expr="=(30*50)", note="opomba 1"),
        dict(pos="2", material_id=ipe["id"], qty=1, length=1200, corr=50),
        dict(pos="3", material_id=pl6["id"], qty=1, d_out=380, d_in=100),
        dict(pos="3a", material_id=pl6["id"], qty=4, length=50, width=50, mat_text="S355"),
        dict(pos="4", kind="sub", child_id=SUB["id"], qty=3),
        dict(pos="A", naziv="VIJAK M8X25", qty=40, unit_mass=0.012, calc="C"),
    ]
    _, SRC = a.post("/api/artikli", {"drawing_no": "SRC-1", "drawing_name": "IZVOR", "lines": src_lines})
    _, DST = a.post("/api/artikli", {"drawing_no": "DST-1", "drawing_name": "CILJ", "lines": [dict(pos=str(i), material_id=pl5["id"], qty=i, length=100 * i, width=100) for i in range(1, 6)]})
    _, N1 = a.post("/api/narocila", {"number": "N26-0001", "name": "STROJ 1", "sklopi": [{"id": "s1", "name": "POGON", "color": "#2b6cb0"}, {"id": "s2", "name": "OHIŠJE", "color": "#c05621"}],
        "lines": [{"pos": "1", "drawing_no": "SRC-1", "qty": 2, "sklop": "s1"}, {"pos": "2", "drawing_no": "DST-1", "qty": 1, "sklop": "s2"}, {"pos": "3", "drawing_no": "SUB-1", "qty": 4}]})
    _, N2 = a.post("/api/narocila", {"number": "N26-0002", "name": "STROJ 2", "sklopi": [{"id": "s1", "name": "OHIŠJE", "color": "#2f855a"}],
        "lines": [{"pos": "1", "drawing_no": "DST-1", "qty": 5, "sklop": "s1"}]})
    _, N3 = a.post("/api/narocila", {"number": "N26-0003", "lines": [{"pos": "1", "drawing_no": "SUB-1", "qty": 1}]})
    _, N4 = a.post("/api/narocila", {"number": "N26-0004", "sklopi": [{"id": "a", "name": "A", "color": "#2b6cb0"}, {"id": "b", "name": "B", "color": "#c05621"}],
        "lines": [{"pos": str(i), "drawing_no": d, "qty": i, "sklop": sk} for i, (d, sk) in enumerate(
            [("SRC-1", "a"), ("DST-1", "b"), ("SUB-1", "a"), ("SRC-1", "b"), ("DST-1", "a"), ("SUB-1", "b")], 1)]})
    a.post(f"/api/narocila/{N3['id']}/confirm", {})
    with sync_playwright() as pw:
        br = pw.chromium.launch(); ctx = br.new_context(viewport={"width": 1920, "height": 969})
        p = ctx.new_page(); p.on("pageerror", lambda e: errs.append("p: " + str(e))); p.on("dialog", lambda d: d.accept())
        p.goto(base + "/"); p.wait_for_timeout(700)
        if p.is_visible("#signin"):
            p.fill("#si_name", "Admin"); p.click(".si-go"); p.wait_for_timeout(900)
        G = lambda: p.evaluate("() => ED.lines.filter(l => !isEmptyLine(l)).map(l => [l.pos, l.material ? l.material.name : (l.child ? 'SUB:' + l.child.drawing_no : l.naziv), l.qty])")
        nav = lambda h: (p.goto(base + "/" + h), p.wait_for_timeout(1100))
        tab = lambda h: (p.click(f'#doctabs a[href="{h}"]'), p.wait_for_timeout(700))
        dirty = lambda: p.evaluate("() => ED.dirty")
        # ================= ARTIKEL COPY / PASTE
        nav(f"#/artikel/{DST['id']}"); nav(f"#/artikel/{SRC['id']}")
        ok("copy disabled without selection", not p.is_enabled("#g_copy"))
        p.check("#g_all"); p.wait_for_timeout(100)
        ok("copy button counts the rows", p.text_content("#g_copy").strip() == "Kopiraj (6)", p.text_content("#g_copy"))
        p.click("#g_copy"); p.wait_for_timeout(200)
        ok("copy does not change the source", not dirty())
        tab(f"#/artikel/{DST['id']}")
        ok("paste enabled in another app tab", p.is_enabled("#g_paste") and "(6)" in p.text_content("#g_paste"), p.text_content("#g_paste"))
        p.click("#g_paste"); p.wait_for_timeout(300)
        g = G()
        ok("paste: 6 rows added at the end, first rows untouched", len(g) == 11 and [x[0] for x in g[:5]] == ["1", "2", "3", "4", "5"], g)
        ok("paste: positions continue 6,7,8,8a,9,10", [x[0] for x in g[5:]] == ["6", "7", "8", "8a", "9", "10"], [x[0] for x in g[5:]])
        ok("paste: materials, sub-assembly and free text kept", [x[1] for x in g[5:]] == ["PL 5", "IPE 180", "PL 6", "PL 6", "SUB:SUB-1", "VIJAK M8X25"], g[5:])
        ok("paste marks the artikel unsaved", dirty())
        p.keyboard.press("Control+s"); p.wait_for_timeout(1000)
        ok("pasted artikel saved", not dirty())
        _, d = a.get(f"/api/artikli/{DST['id']}"); _, s = a.get(f"/api/artikli/{SRC['id']}")
        keys = ["material_id", "kind", "child_id", "naziv", "qty", "length", "width", "d_out", "d_in", "corr", "corr_expr", "mat_text", "note", "unit_mass", "calc"]
        same = [{k: x.get(k) for k in keys} for x in s["lines"]] == [{k: x.get(k) for k in keys} for x in d["lines"][5:]]
        ok("saved pasted rows equal the source rows (sizes, ring, formula, notes, units)", same,
           json.dumps([[{k: x.get(k) for k in keys} for x in s["lines"]][2], [{k: x.get(k) for k in keys} for x in d["lines"][5:]][2]]))
        ok("source artikel unchanged on the server", [(x["pos"], x["qty"]) for x in s["lines"]] == [(l["pos"], float(l["qty"])) for l in src_lines])
        _, rs = a.get(f"/api/artikli/{SRC['id']}/report?n=1"); _, rd = a.get(f"/api/artikli/{DST['id']}/report?n=1")
        _, r0 = a.get(f"/api/artikli/{SUB['id']}/report?n=1")
        p.click("#g_paste"); p.wait_for_timeout(300)
        ok("second paste continues the numbers (11,12,13,13a,14,15)", [x[0] for x in G()[11:]] == ["11", "12", "13", "13a", "14", "15"], [x[0] for x in G()[11:]])
        p.reload(); p.wait_for_timeout(1200)   # drop the unsaved second paste
        if p.evaluate("() => ED.dirty"): p.evaluate("() => { ED.dirty = false }")
        # self-reference
        nav(f"#/artikel/{SUB['id']}")
        p.click("#g_paste"); p.wait_for_timeout(300)
        ok("pasting into the sub-assembly itself skips the row that contains it", not any(str(x[1]).startswith("SUB:SUB-1") for x in G()) and len(G()) == 6, G())
        p.reload(); p.wait_for_timeout(1000)
        # another browser window: the paste button follows without reloading
        p2 = ctx.new_page(); p2.on("pageerror", lambda e: errs.append("p2: " + str(e)))
        p2.goto(base + f"/#/artikel/{DST['id']}"); p2.wait_for_timeout(1200)
        before = p2.text_content("#g_paste")
        nav(f"#/artikel/{SRC['id']}")
        p.uncheck("#g_all") if p.is_checked("#g_all") else None
        p.check('#grid [data-chk="1"]'); p.click("#g_copy"); p.wait_for_timeout(400)
        ok("other browser window sees the new clipboard at once", p2.text_content("#g_paste").strip() == "Prilepi (1)", (before, p2.text_content("#g_paste")))
        p2.close()
        # new, unsaved artikel as target
        nav("#/artikel/new")
        p.fill("#h_drawing", "NEW-1"); p.click("#g_paste"); p.wait_for_timeout(300)
        ok("paste into a new artikel: position 1", G() == [["1", "IPE 180", 1]], G())
        p.keyboard.press("Control+s"); p.wait_for_timeout(1200)
        ok("new artikel with pasted row saved", not dirty() and p.evaluate("() => !!ED.a.id"))
        # invalid cell copied along stays invalid
        nav(f"#/artikel/{DST['id']}")
        p.fill('#grid tr[data-i="0"] input[data-f="qty"]', "x"); p.dispatch_event('#grid tr[data-i="0"] input[data-f="qty"]', "input")
        p.check('#grid [data-chk="0"]'); p.click("#g_copy"); p.uncheck('#grid [data-chk="0"]')
        p.fill('#grid tr[data-i="0"] input[data-f="qty"]', "1"); p.dispatch_event('#grid tr[data-i="0"] input[data-f="qty"]', "input")
        p.click("#g_paste"); p.wait_for_timeout(300)
        last = p.evaluate("() => ED.lines.filter(l => !isEmptyLine(l)).length - 1")
        ok("a copied red cell stays red after pasting (save blocked until fixed)", "err" in (p.get_attribute(f'#grid tr[data-i="{last}"] input[data-f="qty"]', "class") or ""))
        p.reload(); p.wait_for_timeout(1100)
        # order clipboard is not offered in an artikel
        nav(f"#/narocilo/{N1['id']}")
        p.check('#ngrid [data-chk="0"]'); p.click("#nl_copy"); p.wait_for_timeout(200)
        nav(f"#/artikel/{DST['id']}")
        ok("order rows can't be pasted into an artikel", not p.is_enabled("#g_paste"))
        # ================= ORDER COPY / PASTE
        nav(f"#/narocilo/{N1['id']}")
        p.check("#nl_all"); p.click("#nl_copy"); p.wait_for_timeout(200)
        nav(f"#/narocilo/{N2['id']}")
        ok("order paste button", p.text_content("#nl_paste").strip() == "Prilepi (3)", p.text_content("#nl_paste"))
        p.click("#nl_paste"); p.wait_for_timeout(400)
        L = p.evaluate("() => Nar.lines.filter(l => !Nar.isEmpty(l)).map(l => [l.pos, l.drawing_no, l.qty, (Nar.skById(l.sklop) || {}).name || ''])")
        ok("order paste: rows at the end, positions 2-4, quantities kept",
           [x[:3] for x in L] == [["1", "DST-1", 5], ["2", "SRC-1", 2], ["3", "DST-1", 1], ["4", "SUB-1", 4]], L)
        ok("order paste: sklop by name – OHIŠJE reused, POGON created, none stays none", [x[3] for x in L] == ["OHIŠJE", "POGON", "OHIŠJE", ""], L)
        p.keyboard.press("Control+s"); p.wait_for_timeout(1200)
        _, n2 = a.get(f"/api/narocila/{N2['id']}")
        sk = {k["id"]: k["name"] for k in n2["sklopi"]}
        ok("order saved with the pasted lines and sklopi", [(l["pos"], l["drawing_no"], sk.get(l["sklop"], "")) for l in n2["lines"]]
           == [("1", "DST-1", "OHIŠJE"), ("2", "SRC-1", "POGON"), ("3", "DST-1", "OHIŠJE"), ("4", "SUB-1", "")], n2["lines"])
        ok("pasted lines linked to their artikli", all(l["artikel_id"] for l in n2["lines"]), [l["artikel_id"] for l in n2["lines"]])
        # confirmed order: copy yes, paste no
        nav(f"#/narocilo/{N3['id']}")
        ok("confirmed order: rows can be ticked and copied", p.locator('#ngrid [data-chk="0"]').count() == 1 and p.locator("#nl_copy").count() == 1)
        ok("confirmed order: no paste button", p.locator("#nl_paste").count() == 0)
        p.check('#ngrid [data-chk="0"]'); p.click("#nl_copy"); p.wait_for_timeout(200)
        ok("confirmed order stays unchanged after copy", not p.evaluate("() => Nar.dirty"))
        nav(f"#/narocilo/{N1['id']}")
        p.select_option("#nl_skf", "s1"); p.wait_for_timeout(300)
        p.click("#nl_paste"); p.wait_for_timeout(400)
        n1l = p.evaluate("() => Nar.lines.filter(l => !Nar.isEmpty(l)).map(l => [l.pos, l.drawing_no])")
        ok("paste from a confirmed order into a filtered order", n1l[-1] == ["4", "SUB-1"], n1l)
        ok("pasted row of another sklop is visible (filter switched to all)", p.input_value("#nl_skf") == "" and
           p.locator('#ngrid input[data-f="drawing_no"]').evaluate_all("els => els.map(e => e.value)")[-2] == "SUB-1")
        p.reload(); p.wait_for_timeout(1100)
        # ================= MOVING ROWS
        nav(f"#/artikel/{DST['id']}")
        def drag(i, j, below):
            box = p.locator(f'#grid tr[data-i="{j}"]').bounding_box()
            p.drag_and_drop(f'#grid [data-drag="{i}"]', f'#grid tr[data-i="{j}"]', target_position={"x": 300, "y": box["height"] - 3 if below else 3})
            p.wait_for_timeout(250)
        base_g = G()[:5]
        ok("start: 1..5 with qty 1..5", base_g == [[str(i), "PL 5", i] for i in range(1, 6)], base_g)
        p.evaluate("() => localStorage.setItem('kos_poslock','0')"); p.reload(); p.wait_for_timeout(1100)
        tot0 = p.text_content("#t_net")
        drag(0, 2, True)
        ok("unlocked: row 1 dragged below row 3 -> 2,3,1,4,5 (number goes along)", [x[0] for x in G()[:5]] == ["2", "3", "1", "4", "5"] and [x[2] for x in G()[:5]] == [2, 3, 1, 4, 5], G()[:5])
        ok("moving does not change the mass", p.text_content("#t_net") == tot0)
        drag(2, 0, False)
        ok("unlocked: dragged back up -> 1..5", [x[0] for x in G()[:5]] == ["1", "2", "3", "4", "5"], G()[:5])
        p.evaluate("() => { ED.dirty = false }")
        drag(1, 1, True); drag(1, 2, False)
        ok("dropped on its own place: nothing changes, not marked unsaved", [x[0] for x in G()[:5]] == ["1", "2", "3", "4", "5"] and not dirty())
        p.click("#g_lock"); p.wait_for_timeout(150)
        ok("lock on: icon green, title says numbers stay", "on" in p.get_attribute("#g_lock", "class") and "ostanejo" in p.get_attribute("#g_lock", "title"))
        ok("lock on: handle tooltip updated", "ostanejo na mestu" in p.get_attribute('#grid [data-drag="0"]', "title"))
        drag(4, 0, False)
        ok("locked: row 5 dragged to the top -> numbers 1..5 stay, qty 5,1,2,3,4", [x[0] for x in G()[:5]] == ["1", "2", "3", "4", "5"] and [x[2] for x in G()[:5]] == [5, 1, 2, 3, 4], G()[:5])
        # multi-row (non-adjacent) drag, locked
        p.check('#grid [data-chk="0"]'); p.check('#grid [data-chk="2"]')
        drag(0, 4, True)
        ok("locked: ticked rows 1 and 3 dragged to the end together -> qty 1,3,4,5,2", [x[2] for x in G()[:5]] == [1, 3, 4, 5, 2] and [x[0] for x in G()[:5]] == ["1", "2", "3", "4", "5"], G()[:5])
        ok("ticks stay on the moved rows", p.evaluate("() => ED.lines.filter(l => ED.sel.has(l)).map(l => l.qty)") == [5, 2])
        p.click("#g_lock")
        drag(3, 0, False)
        ok("unlocked: two ticked rows dragged to the top together, numbers go along", [x[2] for x in G()[:5]] == [5, 2, 1, 3, 4] and [x[0] for x in G()[:5]] == ["4", "5", "1", "2", "3"], G()[:5])
        p.uncheck('#grid [data-chk="0"]'); p.uncheck('#grid [data-chk="1"]')
        # below the empty bottom row
        n = len(G())
        drag(0, n, True)
        ok("dropped under the empty bottom row: goes last, the empty row stays last", G()[-1][2] == 5 and p.evaluate("() => isEmptyLine(ED.lines[ED.lines.length-1])"), G()[-3:])
        ok("empty bottom row has no handle", p.locator(f'#grid [data-drag="{n}"]').count() == 0)
        # Alt+arrows
        p.click('#grid tr[data-i="0"] input[data-f="qty"]'); p.keyboard.press("Alt+ArrowUp"); p.wait_for_timeout(150)
        ok("Alt+↑ on the first row does nothing", G()[0][2] == 2)
        p.keyboard.press("Alt+ArrowDown"); p.wait_for_timeout(200)
        ok("Alt+↓ moves the row down, focus follows", G()[1][2] == 2 and p.evaluate("() => document.activeElement.closest('tr').dataset.i") == "1")
        p.click(f'#grid tr[data-i="{n-1}"] input[data-f="qty"]'); before = G(); p.keyboard.press("Alt+ArrowDown"); p.wait_for_timeout(150)
        ok("Alt+↓ on the last row does nothing", G() == before)
        p.click(f'#grid tr[data-i="{n}"] input[data-f="naziv"]'); p.keyboard.press("Alt+ArrowUp"); p.wait_for_timeout(150)
        ok("Alt+↑ on the empty bottom row does nothing", G() == before)
        p.click("#g_lock"); p.click('#grid tr[data-i="0"] input[data-f="qty"]'); p.keyboard.press("Alt+ArrowDown"); p.wait_for_timeout(150)
        ok("Alt+↓ with lock on: numbers stay", [x[0] for x in G()[:2]] == [x[0] for x in before[:2]] and G()[0][2] == before[1][2], (before[:2], G()[:2]))
        # save and reload: order kept
        want = G()
        p.keyboard.press("Control+s"); p.wait_for_timeout(1000)
        p.reload(); p.wait_for_timeout(1200)
        ok("saved order of rows comes back after reload", G() == want, (want, G()))
        ok("lock setting remembered after reload", "on" in p.get_attribute("#g_lock", "class"))
        # invalid cell keeps its text through a move
        p.fill('#grid tr[data-i="0"] input[data-f="l"]', "abc"); p.dispatch_event('#grid tr[data-i="0"] input[data-f="l"]', "input")
        p.click("#g_lock"); drag(0, 2, True)
        ok("a red cell keeps its typed text when its row moves", p.input_value('#grid tr[data-i="2"] input[data-f="l"]') == "abc"
           and "err" in p.get_attribute('#grid tr[data-i="2"] input[data-f="l"]', "class"))
        # text dragged out of a cell is not a row move
        before = G()
        p.drag_and_drop('#grid tr[data-i="1"] input[data-f="naziv"]', '#grid tr[data-i="3"]')
        p.wait_for_timeout(200)
        ok("dragging a cell (not the handle) does not move rows", [x[2] for x in G()] == [x[2] for x in before])
        p.reload(); p.wait_for_timeout(1000)
        # ================= MOVING ORDER LINES
        NL = lambda: p.evaluate("() => Nar.lines.filter(l => !Nar.isEmpty(l)).map(l => [l.pos, l.qty, l.sklop])")
        Q = lambda: [x[1] for x in NL()]
        P = lambda: [x[0] for x in NL()]
        def ndrag(i, j, below):
            box = p.locator(f'#ngrid tr[data-i="{j}"]').bounding_box()
            p.drag_and_drop(f'#ngrid [data-drag="{i}"]', f'#ngrid tr[data-i="{j}"]', target_position={"x": 300, "y": box["height"] - 3 if below else 3})
            p.wait_for_timeout(250)
        p.evaluate("() => { localStorage.setItem('kos_poslock_nar','0'); localStorage.setItem('kos_poslock','1') }")
        nav(f"#/narocilo/{N4['id']}")
        ok("order: hand handles on lines, none on the empty last line", p.locator("#ngrid [data-drag]").count() == 6)
        ok("order: own lock, off while the artikel lock is on", "on" not in (p.get_attribute("#nl_lock", "class") or ""))
        ndrag(0, 2, True)
        ok("order unlocked: line 1 below line 3 -> numbers go along", P() == ["2", "3", "1", "4", "5", "6"] and Q() == [2, 3, 1, 4, 5, 6], NL())
        p.click("#nl_lock")
        ndrag(5, 0, False)
        ok("order locked: line 6 to the top -> numbers stay", P() == ["2", "3", "1", "4", "5", "6"] and Q() == [6, 2, 3, 1, 4, 5], NL())
        p.reload(); p.wait_for_timeout(1100)
        ok("order: unsaved moves dropped on reload, lock remembered", Q() == [1, 2, 3, 4, 5, 6] and "on" in p.get_attribute("#nl_lock", "class"))
        # ticked lines together (locked)
        p.check('#ngrid [data-chk="1"]'); p.check('#ngrid [data-chk="3"]')
        ndrag(1, 5, True)
        ok("order locked: ticked lines 2 and 4 to the end together", Q() == [1, 3, 5, 6, 2, 4] and P() == ["1", "2", "3", "4", "5", "6"], NL())
        p.reload(); p.wait_for_timeout(1100)
        # filtered to sklop A: B lines don't move and keep their numbers
        p.select_option("#nl_skf", "a"); p.wait_for_timeout(300)
        ok("order filtered: 3 lines shown", p.locator("#ngrid [data-drag]").count() == 3)
        ndrag(4, 0, False)   # A lines are 0,2,4 -> move line 5 (qty 5) above line 1
        full = NL()
        ok("order filtered + locked: A lines reorder, A numbers stay in A slots, B lines untouched",
           [x[1] for x in full] == [5, 2, 1, 4, 3, 6] and [x[0] for x in full] == ["1", "2", "3", "4", "5", "6"], full)
        p.reload(); p.wait_for_timeout(1100)
        p.click("#nl_lock")   # unlocked
        p.select_option("#nl_skf", "a"); p.wait_for_timeout(300)
        ndrag(4, 0, False)
        full = NL()
        ok("order filtered + unlocked: A lines reorder with their numbers, B untouched", [x[:2] for x in full] ==
           [["5", 5], ["2", 2], ["1", 1], ["4", 4], ["3", 3], ["6", 6]], full)
        p.reload(); p.wait_for_timeout(1100)
        # grouped by sklop: inside a group yes, across groups no
        p.click("#nl_view"); p.wait_for_timeout(300)
        ndrag(4, 0, False)
        ok("order grouped: move inside sklop A works", Q() == [5, 2, 1, 4, 3, 6], NL())
        before = NL()
        ndrag(1, 0, False)   # B line onto an A line
        ok("order grouped: moving into another sklop is refused (message)", NL() == before and "znotraj sklopa" in (p.text_content("#toast") or ""))
        p.click("#nl_view"); p.wait_for_timeout(200)
        p.reload(); p.wait_for_timeout(1100)
        # below the empty last line, Alt+arrows, save
        ndrag(0, 6, True)
        ok("order: dropped under the empty line goes last", Q() == [2, 3, 4, 5, 6, 1] and p.evaluate("() => Nar.isEmpty(Nar.lines[Nar.lines.length-1])"), NL())
        p.click('#ngrid tr[data-i="0"] input[data-f="qty"]'); p.keyboard.press("Alt+ArrowUp"); p.wait_for_timeout(150)
        ok("order: Alt+↑ on the first line does nothing", Q()[0] == 2)
        p.keyboard.press("Alt+ArrowDown"); p.wait_for_timeout(200)
        ok("order: Alt+↓ moves the line down, focus follows", Q()[:2] == [3, 2] and p.evaluate("() => document.activeElement.closest('tr').dataset.i") == "1"
           and p.evaluate("() => document.activeElement.dataset.f") == "qty", NL())
        want = NL()
        p.keyboard.press("Control+s"); p.wait_for_timeout(1200)
        _, n4 = a.get(f"/api/narocila/{N4['id']}")
        ok("order: moved lines saved in the new order", [[l["pos"], l["qty"], l["sklop"]] for l in n4["lines"]] == want, (want, n4["lines"]))
        # confirmed order: nothing to drag
        nav(f"#/narocilo/{N3['id']}")
        ok("confirmed order: no hand handles and no lock", p.locator("#ngrid [data-drag]").count() == 0 and p.locator("#nl_lock").count() == 0)
        nav(f"#/artikel/{DST['id']}")
        ok("artikel lock unaffected by the order lock", "on" in p.get_attribute("#g_lock", "class"))
        p.evaluate("() => document.documentElement.dataset.theme = 'dark'")
        p.hover('#grid [data-drag="1"]')
        p.screenshot(path=str(OUT / "dark.png"), clip={"x": 0, "y": 160, "width": 1150, "height": 330})
        br.close()
finally:
    proc.terminate()
log = (tmp / "server.log").read_text(encoding="utf-8", errors="replace")
ok("no JavaScript errors", not errs, errs)
ok("no server traceback", "Traceback" not in log, log[-1500:])
print(f"\n{sum(r[0] for r in R)} passed, {sum(not r[0] for r in R)} failed")
sys.exit(1 if any(not r[0] for r in R) else 0)
