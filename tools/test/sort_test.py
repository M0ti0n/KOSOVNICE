"""Order list: sorting by drawing number (»Številka risbe«) and by Poz. from the column headings – A→Z, Z→A, back; numbers compared
naturally (…-2 before …-10); Poz. locked = positions stay in place, unlocked = each line keeps its own; lines
without a drawing number last; only the shown sklop is sorted; saved in the new order; confirmed order: no sorting."""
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
    dns = ["1561-03-10", "1561-03-2", "A-5", "1561-01-1", "b-1"]
    _, N = a.post("/api/narocila", {"number": "N26-0001", "lines": [{"pos": str(k + 1), "drawing_no": d, "qty": 1} for k, d in enumerate(dns)]})
    with sync_playwright() as pw:
        br = pw.chromium.launch(); p = br.new_page(viewport={"width": 1600, "height": 900})
        p.on("pageerror", lambda e: errs.append(str(e)))
        p.goto(base + "/"); p.wait_for_timeout(600); p.fill("#si_name", "Admin"); p.click(".si-go"); p.wait_for_timeout(800)
        p.evaluate("localStorage.removeItem('kos_poslock_nar')")
        p.goto(base + f"/#/narocilo/{N['id']}"); p.wait_for_timeout(1200)
        rows = lambda: p.evaluate("""() => [...document.querySelectorAll('#ngrid tbody tr[data-i]')].map(tr => [
            (tr.querySelector('input[data-f=pos]')||{}).value || (tr.querySelector('[data-f=pos]')||{}).textContent || '',
            tr.querySelector('input[data-f=drawing_no]').value]).filter(r => r[1])""")
        locked = p.evaluate("posLocked(NAR_LOCK)")
        if locked: p.click("#nl_lock"); p.wait_for_timeout(200)
        p.click("#nl_sort_drawing_no"); p.wait_for_timeout(400)
        r = rows()
        ok("A→Z, natural numbers, case ignored", [x[1] for x in r] == ["1561-01-1", "1561-03-2", "1561-03-10", "A-5", "b-1"], r)
        ok("unlocked Poz.: each line keeps its own position", [x[0] for x in r] == ["4", "2", "1", "3", "5"], r)
        ok("heading shows ▲ and the order is unsaved", p.text_content("#nl_sort_drawing_no").endswith("▲") and p.evaluate("Nar.dirty"))
        p.click("#nl_sort_drawing_no"); p.wait_for_timeout(400)
        r = rows()
        ok("Z→A", [x[1] for x in r] == ["b-1", "A-5", "1561-03-10", "1561-03-2", "1561-01-1"] and p.text_content("#nl_sort_drawing_no").endswith("▼"), r)
        p.click("#nl_sort_drawing_no"); p.wait_for_timeout(400)
        r = rows()
        ok("third click: back to the order before sorting", [x[1] for x in r] == dns and [x[0] for x in r] == ["1", "2", "3", "4", "5"] and p.text_content("#nl_sort_drawing_no").endswith("⇅"), r)
        # locked: positions stay in place
        p.click("#nl_lock"); p.wait_for_timeout(200)
        p.click("#nl_sort_drawing_no"); p.wait_for_timeout(400)
        r = rows()
        ok("locked Poz.: numbers stay 1…5 in the new order", [x[0] for x in r] == ["1", "2", "3", "4", "5"] and r[0][1] == "1561-01-1", r)
        p.keyboard.press("Control+s"); p.wait_for_timeout(1200)
        _, N2 = a.get(f"/api/narocila/{N['id']}")
        ok("saved in the sorted order", [(l["pos"], l["drawing_no"]) for l in N2["lines"]] ==
           [("1", "1561-01-1"), ("2", "1561-03-2"), ("3", "1561-03-10"), ("4", "A-5"), ("5", "b-1")], [(l["pos"], l["drawing_no"]) for l in N2["lines"]])
        # a line typed with only an artikel number goes last; the empty bottom row stays at the bottom
        n_rows = p.locator("#ngrid tbody tr[data-i]").count()
        ok("empty bottom row still last", p.evaluate("() => { const t = [...document.querySelectorAll('#ngrid tbody tr[data-i]')].pop(); return !t.querySelector('input[data-f=drawing_no]').value; }"))
        # manual move clears the arrow
        p.click('#ngrid tr[data-i="1"] input[data-f="qty"]'); p.keyboard.press("Alt+ArrowUp"); p.wait_for_timeout(300)
        ok("moving a line by hand clears the arrow", p.text_content("#nl_sort_drawing_no").endswith("⇅"), p.text_content("#nl_sort_drawing_no"))
        # sklop filter: only that sklop sorted, others stay
        p.evaluate("""() => { Nar.n.sklopi = [{id: 's1', name: 'POGON', color: ''}]; Nar.lines.forEach((l, i) => { if (i === 0 || i === 3) l.sklop = 's1'; }); Nar.skFilter = 's1'; Nar.render(); }""")
        p.wait_for_timeout(300)
        before = p.evaluate("Nar.lines.map(l => l.drawing_no)")
        p.click("#nl_sort_drawing_no"); p.click("#nl_sort_drawing_no"); p.wait_for_timeout(300)   # Z→A inside POGON
        after = p.evaluate("Nar.lines.map(l => l.drawing_no)")
        sk = sorted([before[0], before[3]])
        ok("filtered to a sklop: only its lines are sorted (Z→A), the others stay",
           after[1:3] == before[1:3] and after[4:] == before[4:] and [after[0], after[3]] == sk[::-1], (before, after))
        p.screenshot(path=str(Path(__file__).resolve().parents[2] / "test_screens" / "order_sort.png"), clip={"x": 0, "y": 130, "width": 960, "height": 260})
        # Poz. column: sorted by the numbers themselves (2 before 10), every line keeps its own number, lock or not
        p.evaluate("() => { Nar.skFilter = ''; Nar.render(); }"); p.wait_for_timeout(200)
        p.evaluate("""() => { const P = ['10', '2', '1a', '', '3']; Nar.lines.filter(l => !Nar.isEmpty(l)).forEach((l, i) => l.pos = P[i]); Nar.sortClear(); Nar.render(); }""")
        p.wait_for_timeout(200)
        pairs0 = p.evaluate("Nar.lines.filter(l => !Nar.isEmpty(l)).map(l => [l.pos, l.drawing_no])")
        for lock in (True, False):
            if p.evaluate("posLocked(NAR_LOCK)") != lock: p.click("#nl_lock"); p.wait_for_timeout(150)
            p.click("#nl_sort_pos"); p.wait_for_timeout(300)
            pairs = p.evaluate("Nar.lines.filter(l => !Nar.isEmpty(l)).map(l => [l.pos, l.drawing_no])")
            ok(f"Poz. ▲ ({'locked' if lock else 'unlocked'}): 1a, 2, 3, 10, empty last – each line keeps its number",
               [x[0] for x in pairs] == ["1a", "2", "3", "10", ""] and sorted(pairs) == sorted(pairs0) and p.text_content("#nl_sort_pos").endswith("▲"), pairs)
            p.click("#nl_sort_pos"); p.wait_for_timeout(300)
            ok(f"Poz. ▼ ({'locked' if lock else 'unlocked'})", [x[0] for x in p.evaluate("Nar.lines.filter(l => !Nar.isEmpty(l)).map(l => [l.pos])")] == ["10", "3", "2", "1a", ""])
            p.click("#nl_sort_pos"); p.wait_for_timeout(300)
            ok(f"Poz. third click: back ({'locked' if lock else 'unlocked'})", p.evaluate("Nar.lines.filter(l => !Nar.isEmpty(l)).map(l => [l.pos, l.drawing_no])") == pairs0)
        # switching column: drawing number ▲, then Poz. ▲ starts fresh; ⇅ on the other heading
        p.click("#nl_sort_drawing_no"); p.wait_for_timeout(200); p.click("#nl_sort_pos"); p.wait_for_timeout(300)
        ok("switching to Poz.: Poz. ▲, drawing number back to ⇅", p.text_content("#nl_sort_pos").endswith("▲") and p.text_content("#nl_sort_drawing_no").endswith("⇅"))
        p.click("#nl_sort_pos"); p.click("#nl_sort_pos"); p.wait_for_timeout(300)
        ok("third click restores the order from before the first sort (any column)", p.evaluate("Nar.lines.filter(l => !Nar.isEmpty(l)).map(l => [l.pos, l.drawing_no])") == pairs0)
        # confirmed order: no sort button
        _, C = a.post("/api/narocila", {"number": "N26-0002", "lines": [{"pos": "1", "drawing_no": "Z-1", "qty": 1}]})
        a.post(f"/api/narocila/{C['id']}/confirm")
        p.evaluate("Nar.dirty = false"); p.goto(base + f"/#/narocilo/{C['id']}"); p.wait_for_timeout(1200)
        ok("confirmed order: headings are plain text", p.locator("[data-sortcol]").count() == 0)
        br.close()
finally:
    proc.terminate()
ok("no JS errors", not errs, errs)
print(sum(R), "passed,", len(R) - sum(R), "failed")
