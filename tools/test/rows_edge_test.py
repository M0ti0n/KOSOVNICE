"""Kosovnice – edge cases of moving rows (artikel and naročilo): Alt+↑/↓ while the material / drawing list is open
and a name is typed but not chosen, the current row after a drag, ticked rows dropped onto themselves, Esc after a
move, switching app tabs, filter "brez sklopa", grouped view, confirmed / unlocked orders, paste + move + copy.

    py tools/test/rows_edge_test.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_test as T   # noqa: E402
from playwright.sync_api import sync_playwright   # noqa: E402
tmp = Path(tempfile.mkdtemp()); proc, base = T.start_server(tmp, True)
errs, R = [], []
def ok(name, cond, info=""):
    R.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   -> {info}"))
try:
    a = T.Client(base); a.post("/api/auth/signin", {"name": "Admin", "password": ""})
    def mat(q, name):
        _, r = a.get("/api/materials?q=" + q.replace(" ", "%20")); return [x for x in (r if isinstance(r, list) else r["items"]) if x["name"] == name][0]
    pl5 = mat("pl 5", "PL 5")
    _, A = a.post("/api/artikli", {"drawing_no": "A-1", "lines": [dict(pos=str(i), material_id=pl5["id"], qty=i, length=100, width=100) for i in range(1, 6)]})
    for d in ("D-1", "D-2", "D-3", "D-4", "D-5"):
        a.post("/api/artikli", {"drawing_no": d, "lines": []})
    _, N = a.post("/api/narocila", {"number": "N26-0100", "sklopi": [{"id": "a", "name": "A"}], "lines": [{"pos": str(i), "drawing_no": f"D-{i}", "qty": i, "sklop": "a" if i in (2, 4) else ""} for i in range(1, 6)]})
    with sync_playwright() as pw:
        br = pw.chromium.launch(); p = br.new_page(viewport={"width": 1920, "height": 969})
        p.on("pageerror", lambda e: errs.append(str(e))); p.on("dialog", lambda d: d.accept())
        p.on("console", lambda m: m.type == "error" and "40" not in m.text and errs.append("console: " + m.text))
        p.goto(base + "/"); p.wait_for_timeout(600); p.fill("#si_name", "Admin"); p.click(".si-go"); p.wait_for_timeout(800)
        G = lambda: p.evaluate("() => ED.lines.filter(l => !isEmptyLine(l)).map(l => [l.pos, l.qty])")
        def drag(i, j, below, grid="#grid"):
            box = p.locator(f'{grid} tr[data-i="{j}"]').bounding_box()
            p.drag_and_drop(f'{grid} [data-drag="{i}"]', f'{grid} tr[data-i="{j}"]', target_position={"x": 300, "y": box["height"] - 3 if below else 3})
            p.wait_for_timeout(250)
        p.evaluate("() => { localStorage.setItem('kos_poslock','0'); localStorage.setItem('kos_poslock_nar','0') }")
        p.goto(base + f"/#/artikel/{A['id']}"); p.wait_for_timeout(1200)
        # 1 autocomplete open + Alt+Down
        inp = '#grid tr[data-i="1"] input[data-f="naziv"]'
        p.click(inp); p.fill(inp, "pl 6"); p.wait_for_timeout(600)
        ac_open = p.evaluate("() => !document.querySelector('#ac').hidden")
        p.keyboard.press("Alt+ArrowDown"); p.wait_for_timeout(500)
        ok("artikel: Alt+↓ with the material list open closes the list", not p.evaluate("() => !document.querySelector('#ac').hidden"), ac_open)
        ok("artikel: … the row moved and what was typed became its material (PL 6)", p.evaluate("() => [ED.lines[2].qty, ED.lines[2].material && ED.lines[2].material.name]") == [2, "PL 6"],
           p.evaluate("() => ED.lines.map(l => [l.qty, l.material && l.material.name])"))
        ok("artikel: focus is on the moved row", p.evaluate("() => document.activeElement.closest('tr').dataset.i") == "2")
        p.reload(); p.wait_for_timeout(1100)
        # 1b a name typed in another row (list open) when a drag starts: recognised, not lost
        inp = '#grid tr[data-i="2"] input[data-f="naziv"]'
        p.click(inp); p.fill(inp, "pl 6"); p.wait_for_timeout(700)
        drag(0, 1, True)
        p.wait_for_timeout(700)
        got = p.evaluate("() => ED.lines.filter(l => !isEmptyLine(l)).map(l => [l.qty, l.material && l.material.name])")
        ok("artikel: name typed in another row is recognised when a drag starts, and the drag still happens",
           got[:3] == [[2, "PL 5"], [1, "PL 5"], [3, "PL 6"]], got)
        p.reload(); p.wait_for_timeout(1100)
        # 2 detail panel follows the moved row
        p.click('#grid tr[data-i="0"] input[data-f="qty"]'); p.wait_for_timeout(200)
        drag(0, 3, True)
        cur = p.evaluate("() => [ED.cur, ED.lines[ED.cur].qty, document.querySelector('#grid tr.cur') && document.querySelector('#grid tr.cur').dataset.i]")
        ok("artikel: after a drag the current row (detail at the bottom) is the moved row", cur[1] == 1 and str(cur[0]) == cur[2], cur)
        ok("artikel: only one row marked current", p.locator("#grid tr.cur").count() == 1)
        p.reload(); p.wait_for_timeout(1100)
        # 3 drop onto one of the ticked (moving) rows
        p.check('#grid [data-chk="0"]'); p.check('#grid [data-chk="2"]')
        before = G()
        drag(0, 2, False)
        ok("artikel: ticked rows dropped onto one of themselves -> nothing changes", G() == before, G())
        p.reload(); p.wait_for_timeout(1100)
        # 4 empty row in the middle moves
        p.click('#grid tr[data-i="2"] input[data-f="qty"]'); p.keyboard.press("Control+i"); p.wait_for_timeout(300)
        n_empty = p.evaluate("() => ED.lines.filter(isEmptyLine).length")
        drag(2, 4, True)
        ok("artikel: a row inserted with Ctrl+I (no material yet) can be moved too", p.evaluate("() => !ED.lines[4].material && !ED.lines[2].naziv === false || !ED.lines[4].material"), G())
        p.reload(); p.wait_for_timeout(1100)
        # 5 Esc after a move does not undo something else
        p.click('#grid tr[data-i="0"] input[data-f="qty"]'); p.keyboard.press("Alt+ArrowDown"); p.wait_for_timeout(200); p.keyboard.press("Escape"); p.wait_for_timeout(150)
        ok("artikel: Esc right after Alt+↓ leaves the values as they are", [x[1] for x in G()] == [2, 1, 3, 4, 5], G())
        # 6 app tab switch keeps the moved state
        p.goto(base + f"/#/narocilo/{N['id']}"); p.wait_for_timeout(900)
        p.click(f'#doctabs a[href="#/artikel/{A["id"]}"]'); p.wait_for_timeout(800)
        ok("artikel: unsaved move survives switching app tabs", [x[1] for x in G()] == [2, 1, 3, 4, 5] and p.evaluate("() => ED.dirty"), G())
        p.keyboard.press("Control+s"); p.wait_for_timeout(1000)
        _, aa = a.get(f"/api/artikli/{A['id']}")
        ok("artikel: saved as shown", [(l["pos"], l["qty"]) for l in aa["lines"]] == [(x[0], x[1]) for x in G()], aa["lines"])
        # ===== ORDER
        NL = lambda: p.evaluate("() => Nar.lines.filter(l => !Nar.isEmpty(l)).map(l => [l.pos, l.qty, l.sklop])")
        p.click(f'#doctabs a[href="#/narocilo/{N["id"]}"]'); p.wait_for_timeout(900)
        # 7 drawing-number autocomplete open + Alt+Up
        di = '#ngrid tr[data-i="2"] input[data-f="drawing_no"]'
        p.click(di); p.keyboard.type("D-"); p.wait_for_timeout(700)
        p.keyboard.press("Alt+ArrowUp"); p.wait_for_timeout(500)
        ok("order: Alt+↑ with the drawing list open closes the list", not p.evaluate("() => !document.querySelector('#ac').hidden"))
        ok("order: … the line moved up with its typed drawing number, the line it passed is unchanged",
           p.evaluate("() => [Nar.lines[1].drawing_no, Nar.lines[1].qty, Nar.lines[2].drawing_no, Nar.lines[2].qty]") == ["D-3D-", 3, "D-2", 2],
           p.evaluate("() => Nar.lines.map(l => [l.drawing_no, l.qty])"))
        p.reload(); p.wait_for_timeout(1100)
        # 8 filter 'brez sklopa'
        p.select_option("#nl_skf", "-"); p.wait_for_timeout(300)
        drag(4, 0, False, "#ngrid")
        ok("order: filter 'brez sklopa' – only those lines move", [x[1] for x in NL()] == [5, 2, 1, 4, 3], NL())
        p.reload(); p.wait_for_timeout(1100)
        # 9 grouped view, drop under the empty last line
        p.click("#nl_view"); p.wait_for_timeout(300)
        order_disp = p.eval_on_selector_all("#ngrid tbody tr[data-i]", "els => els.map(e => e.dataset.i)")
        last = order_disp[-1]
        drag(1, int(last), True, "#ngrid")   # sklop A line under the empty line (last group is 'brez sklopa')
        ok("order grouped: A line dropped under the empty line is refused, nothing lost", sorted(x[1] for x in NL()) == [1, 2, 3, 4, 5])
        p.click("#nl_view"); p.wait_for_timeout(200)
        p.reload(); p.wait_for_timeout(1100)
        # 10 confirm, unlock: handles come back
        p.keyboard.press("Control+s"); p.wait_for_timeout(500)
        a.post(f"/api/narocila/{N['id']}/confirm", {})
        p.reload(); p.wait_for_timeout(1100)
        ok("order confirmed: no handles", p.locator("#ngrid [data-drag]").count() == 0)
        p.click('#ngrid tr[data-i="0"]'); p.keyboard.press("Alt+ArrowDown"); p.wait_for_timeout(200)
        ok("order confirmed: Alt+↓ changes nothing", [x[1] for x in NL()] == [1, 2, 3, 4, 5] and not p.evaluate("() => Nar.dirty"))
        a.post(f"/api/narocila/{N['id']}/unlock", {})
        p.reload(); p.wait_for_timeout(1100)
        ok("order unlocked again: handles back", p.locator("#ngrid [data-drag]").count() == 5)
        # 11 paste then move, move then copy
        p.check('#ngrid [data-chk="0"]'); p.click("#nl_copy"); p.uncheck('#ngrid [data-chk="0"]')
        p.click("#nl_paste"); p.wait_for_timeout(300)
        drag(5, 0, False, "#ngrid")
        ok("order: pasted line can be moved to the top", NL()[0][1] == 1 and NL()[0][0] == "6", NL())
        p.check('#ngrid [data-chk="0"]'); p.click("#nl_copy"); p.wait_for_timeout(100)
        clip = p.evaluate("() => JSON.parse(localStorage.getItem('kos_clip')).rows.map(r => r.pos)")
        ok("order: copying a moved line copies that line", clip == ["6"], clip)
        # 12 right panel after a move shows 'save first' and after save the material use again
        p.click("text=Poraba materiala") if p.locator("text=Poraba materiala").count() else None
        p.keyboard.press("Control+s"); p.wait_for_timeout(1500)
        ok("order saved after moves", not p.evaluate("() => Nar.dirty"))
        _, nn = a.get(f"/api/narocila/{N['id']}")
        ok("order: saved order equals the screen", [[l["pos"], l["qty"], l["sklop"]] for l in nn["lines"]] == NL(), (nn["lines"], NL()))
        br.close()
finally:
    proc.terminate()
log = (tmp / "server.log").read_text(encoding="utf-8", errors="replace")
ok("no JavaScript errors", not errs, errs[:5]); ok("no server traceback", "Traceback" not in log)
print(f"\n{sum(R)} passed, {len(R) - sum(R)} failed")
sys.exit(0 if all(R) else 1)
