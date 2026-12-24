"""Customers' orders as PDF (2.20): a Naročilnica printed as text lines (not a table) – positions with the drawing
number, name (a second line under it), quantity with unit and due date, a cost-centre line under the number that
is no position, several pages, one position only; the order's head: the customer's order number, the delivery
date, the company found by the name in the letterhead; lines due on other days, a drawing twice, the company's
choice for the second line (note / name / sklop), no saved layout for such lists (the header is ours, the same
for every sender); Naročilo kupca on the order (saved, searched, for AI agents); the screen: 'Iz naročilnice'
fills the order's empty fields. The PDFs are made here (reportlab), in the layout of a customer's order (invented names and numbers)."""
import io
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import suite, upload  # noqa: E402


def _fonts():
    """A font with č, š, ž (the PDF's own Helvetica has none): DejaVu on Linux, Arial on Windows."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for reg, bold in (("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                      ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
                      ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf")):
        if Path(reg).is_file() and Path(bold).is_file():
            pdfmetrics.registerFont(TTFont("F", reg))
            pdfmetrics.registerFont(TTFont("FB", bold))
            return "F", "FB"
    return "Helvetica", "Helvetica-Bold"


def order_pdf(number, items, due="08.01.2027", sender="PESKAR Stroji in naprave d.o.o.", per_page=20, header_due=True):
    """items: (pos, drawing, name, second line or "", qty, unit, date or None)"""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    b = io.BytesIO()
    W, H = A4
    cv = canvas.Canvas(b, pagesize=A4)
    F, FB = _fonts()
    pages = [items[i:i + per_page] for i in range(0, len(items), per_page)] or [[]]
    cols = {"poz": 30, "art": 52, "name": 150, "qty": 335, "em": 362, "due": 392, "cena": 460, "zn": 520}
    for pi, chunk in enumerate(pages):
        cv.setFont(FB, 11)
        cv.drawString(30, H - 40, sender)
        cv.setFont(F, 8)
        cv.drawString(30, H - 52, f"Testna ulica 1, 1000 Ljubljana   www.{sender.split()[0].lower()}.example")
        y = H - 70
        if pi == 0:
            for t in ("KUPEC TEST D.O.O.", "Primerna cesta 9", "2000 Maribor", "Ljubljana, 23.12.2026"):
                cv.drawString(30, y, t)
                y -= 11
            cv.setFont(FB, 11)
            cv.drawString(30, y - 4, f"Naročilnica {number}")
            cv.setFont(F, 8)
            y -= 20
            if header_due:
                cv.drawString(30, y, f"Datum dobave blaga oz. opravljene storitve: {due}")
            cv.drawString(300, y, "Pogoji dobave: franko")
            y -= 11
            cv.drawString(30, y, "Šifra partnerja: 900001   Dni za plačilo: 30")
            y -= 20
        cv.setFont(FB, 8)
        for k, t in (("poz", "Poz."), ("art", "Artikel"), ("name", "Naziv artikla"), ("qty", "Količina"), ("em", "EM"),
                     ("due", "Rok dobave"), ("cena", "Cena"), ("zn", "Znesek")):
            cv.drawString(cols[k], y, t)
        y -= 14
        cv.setFont(F, 8)
        for pos, dn, name, second, qty, unit, d in chunk:
            cv.drawString(cols["poz"], y, f"{pos}.")
            cv.drawString(cols["art"], y, dn)
            cv.drawString(cols["name"], y, name)
            cv.drawRightString(cols["qty"] + 20, y, str(qty))
            cv.drawString(cols["em"], y, unit)
            cv.drawString(cols["due"], y, d or due)
            y -= 10
            if second:
                cv.drawString(cols["name"], y, second)
                y -= 10
            cv.drawString(cols["art"], y, "9901")      # a cost centre under the number under the number: no position
            y -= 12
        cv.drawString(30, 40, f"Naročilnica {number}   Stran: {pi + 1}/{len(pages)}")
        cv.showPage()
    cv.save()
    return b.getvalue()


BIG = [(1, "T100-01-01-1", "OKVIR OKNA", "", 1, "kos", None),
       (2, "T100-02-01", "KOLO fi 110", "OBEŠALO", 2, "kos", None),
       (3, "T100-03-06", "PUŠA", "OBEŠALO, fi 23x15, kaljeno", 4, "KOS", None),
       (4, "90123-030", "ŠČIT", "Mn 140x50x6", 6, "kos", None),
       (5, "T100-04-05ZR", "ROČICA ZR", "", 1, "kos", None),
       (6, "XT2-DE-02", "BOBEN", "ET-2", 1, "KOS", None)] + \
      [(7 + k, f"T200-0{k // 9 + 1}-{k % 9 + 1:02d}", f"Pozicija {k + 1}", "", k % 3 + 1, "KOS", None) for k in range(30)] + \
      [(37, "TP-50-8-13", "PODLOŽKA fi50x8", "", 1, "kos", None),
       (38, "TP-50-8-13", "PODLOŽKA fi50x8", "", 1, "kos", None)]

with suite("Kosovnice – naročila kupcev v PDF") as (chk, srv):
    c = srv.client()
    code, peskar = c.post("/api/import/companies", {"name": "PESKAR", "customer": "Peskar d.o.o.", "rules": {}})

    def lines(p):
        return [(l["pos"], l["drawing_no"], l["name"], l["qty"], l.get("note") or "") for l in p.get("lines", [])]

    chk.head("an order of many positions over two pages")
    code, p = upload(c, "NA1-26_0777.pdf", order_pdf("26/0777", BIG), purpose="narocilo")
    L = lines(p)
    chk.ok("all 38 positions, none from the cost-centre lines", code == 200 and len(L) == 38 and [x[0] for x in L] == [str(k) for k in range(1, 39)], L[:5])
    chk.ok("drawing number, name, quantity", L[0] == ("1", "T100-01-01-1", "OKVIR OKNA", 1.0, "") and L[2][3] == 4.0
           and L[4][1] == "T100-04-05ZR", L[:5])
    chk.ok("the second line under the name -> note", L[1][4] == "OBEŠALO" and L[2][4] == "OBEŠALO, fi 23x15, kaljeno" and L[5][4] == "ET-2", [x[4] for x in L[:6]])
    chk.ok("article codes too (90123-030)", L[3][1] == "90123-030", L[3])
    chk.ok("company found by the name in the letterhead", (p.get("company") or {}).get("name") == "PESKAR" and p["company"]["reason"] == "dokument", p.get("company"))
    o = p.get("order") or {}
    chk.ok("head: their order number, delivery date, the customer", o.get("ref") == "26/0777" and o.get("due_date") == "2027-01-08"
           and o.get("customer") == "Peskar d.o.o.", o)
    chk.ok("drawing twice -> a warning", any("TP-50-8-13" in w and "37, 38" in w for w in p.get("warnings", [])), p.get("warnings"))
    chk.ok("no table layout to learn (signature empty)", p.get("signature") == "", p.get("signature"))

    chk.head("one position only")
    code, p1 = upload(c, "NA1-26_0778.pdf", order_pdf("26/0778", [(1, "XT1-DE-02", "BOBEN", "ET-1", 1, "KOS", None)]), purpose="narocilo")
    chk.ok("read as one position, not a table", lines(p1) == [("1", "XT1-DE-02", "BOBEN", 1.0, "ET-1")], (p1.get("headers"), lines(p1)))
    chk.ok("its head", (p1.get("order") or {}).get("ref") == "26/0778", p1.get("order"))

    chk.head("lines due on other days")
    items = [(1, "A-1", "PRVI", "", 1, "kos", "15.01.2027"), (2, "A-2", "DRUGI", "ET-2", 2, "kos", "08.01.2027"), (3, "A-3", "TRETJI", "", 1, "kos", "15.01.2027")]
    code, pd = upload(c, "d.pdf", order_pdf("26/0779", items, header_due=False), purpose="narocilo")
    od = pd.get("order") or {}
    chk.ok("no date in the head: the earliest line date", od.get("due_date") == "2027-01-08", od)
    chk.ok("the later lines say so in their note", [l.get("note") for l in pd["lines"]] == ["rok 15. 1. 2027", "ET-2", "rok 15. 1. 2027"],
           [l.get("note") for l in pd["lines"]])
    chk.ok("the screen is told the dates differ", "različne roke" in (od.get("dates_note") or ""), od)

    chk.head("the company's choice for the second line")
    rules = dict(peskar["rules"], order_note="name")
    c.post("/api/import/companies", {"id": peskar["id"], "name": "PESKAR", "customer": "Peskar d.o.o.", "rules": rules})
    _, pn = upload(c, "NA1-26_0777.pdf", order_pdf("26/0777", BIG[:3]), purpose="narocilo")
    chk.ok("'k nazivu': joined to the name", [x[2] for x in lines(pn)] == ["OKVIR OKNA", "KOLO fi 110 OBEŠALO", "PUŠA OBEŠALO, fi 23x15, kaljeno"] and not any(x[4] for x in lines(pn)), lines(pn))
    c.post("/api/import/companies", {"id": peskar["id"], "name": "PESKAR", "customer": "Peskar d.o.o.", "rules": dict(rules, order_note="sklop")})
    _, ps = upload(c, "NA1-26_0777.pdf", order_pdf("26/0777", BIG[:3]), purpose="narocilo")
    chk.ok("'v sklop': notes kept, the screen ticks 'opombe kot SKLOPE'", ps.get("note_sklop") is True and lines(ps)[1][4] == "OBEŠALO", (ps.get("note_sklop"), lines(ps)))
    co = next(x for x in c.get("/api/import/companies")[1] if x["name"] == "PESKAR")
    chk.ok("the choice is kept with the company (and exported)", co["rules"]["order_note"] == "sklop"
           and '"order_note": "sklop"' in json.dumps(c.call("GET", f"/api/import/companies/export?id={co['id']}")[1], ensure_ascii=False), co["rules"])
    c.post("/api/import/companies", {"id": peskar["id"], "name": "PESKAR", "customer": "Peskar d.o.o.", "rules": dict(rules, order_note="note")})

    chk.head("another sender's list is not taken for PESKAR")
    # a layout saved with the list's header (as before 2.20) and given to PESKAR must not pick PESKAR for others
    c.post("/api/import/profile", {"signature": "POZ|STRISBE|NAZIV|KOS|OPOMBA", "mapping": {"0": "pos", "1": "drawing_no", "2": "naziv", "3": "qty", "4": "note"},
                                   "headers": ["Poz.", "Št. risbe", "Naziv", "Kos", "Opomba"], "company_id": peskar["id"]})
    _, po = upload(c, "x.pdf", order_pdf("77/1", BIG[:3], sender="DRUGA FIRMA d.o.o."), purpose="narocilo")
    chk.ok("other letterhead: no company, lines still read", po.get("company") is None and len(po["lines"]) == 3, (po.get("company"), len(po.get("lines", []))))
    _, pk = upload(c, "x.pdf", order_pdf("77/1", BIG[:3], sender="DRUGA FIRMA d.o.o."), purpose="narocilo", extra="&customer=Peskar")
    chk.ok("the order's customer still picks it", (pk.get("company") or {}).get("reason") == "kupec", pk.get("company"))

    chk.head("Naročilo kupca on the order")
    code, N = c.post("/api/narocila", {"number": "N26-0900", "customer": "Peskar d.o.o.", "customer_ref": " 26/0777 ", "due_date": "2027-01-08",
                                       "lines": [{"pos": "1", "drawing_no": "T100-01-01-1", "qty": 1}]})
    _, n = c.get(f"/api/narocila/{N['id']}")
    chk.ok("saved", code == 200 and n.get("customer_ref") == "26/0777", n.get("customer_ref"))
    _, found = c.get("/api/narocila?q=26/0777")
    rows = found if isinstance(found, list) else found.get("items", found)
    chk.ok("found by it", any(r["id"] == N["id"] for r in rows), rows)
    srv.restart()
    c = srv.client()
    chk.ok("kept after a restart", c.get(f"/api/narocila/{N['id']}")[1].get("customer_ref") == "26/0777")

    chk.head("screen")
    from playwright.sync_api import sync_playwright
    errs = []
    tmp = Path(tempfile.mkdtemp(prefix="kos_ord_"))
    f = tmp / "NA1-26_0777.pdf"
    f.write_bytes(order_pdf("26/0777", BIG[:6]))
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1600, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(srv.base + "/#/narocilo/new")
        pg.wait_for_timeout(1200)
        pg.fill("#n_num", "N26-0901")
        pg.fill("#n_due", "2027-02-01")
        pg.dispatch_event("#n_due", "input")
        pg.set_input_files("#n_imp [data-file]", str(f))
        pg.wait_for_timeout(2000)
        txt = pg.text_content("#view")
        chk.ok("'Iz naročilnice': number, date, customer", "Iz naročilnice" in txt and "26/0777" in txt and "8. 1. 2027" in txt and "Peskar d.o.o." in txt, txt[:800])
        chk.ok("empty fields ticked, a typed date not", pg.is_checked('[data-oh="customer_ref"]') and pg.is_checked('[data-oh="customer"]')
               and not pg.is_checked('[data-oh="due_date"]'))
        chk.ok("company shown: po imenu v dokumentu", "po imenu v dokumentu" in txt, txt[:600])
        pg.click("#ni_ok")
        pg.wait_for_timeout(800)
        chk.ok("customer and their order number filled, our date kept", pg.input_value("#n_cust") == "Peskar d.o.o." and pg.input_value("#n_cref") == "26/0777"
               and pg.input_value("#n_due") == "2027-02-01", (pg.input_value("#n_cust"), pg.input_value("#n_cref"), pg.input_value("#n_due")))
        pg.click("#n_save")
        pg.wait_for_timeout(1500)
        _, found = c.get("/api/narocila?q=N26-0901")
        rows = found if isinstance(found, list) else found.get("items", found)
        n2 = c.get(f"/api/narocila/{rows[0]['id']}")[1] if rows else {}
        chk.ok("saved with the 6 positions and Naročilo kupca", len(n2.get("lines", [])) == 6 and n2.get("customer_ref") == "26/0777"
               and n2.get("customer") == "Peskar d.o.o.", (len(n2.get("lines", [])), n2.get("customer_ref")))
        pg.goto(srv.base + "/#/nastavitve")
        pg.wait_for_timeout(1000)
        if pg.is_visible(".askbox"):
            pg.click(".askbox [data-alt], .askbox [data-yes]")
            pg.wait_for_timeout(600)
        pg.click('.ns-nav a[data-sec="uvoz"]')
        pg.wait_for_selector("[data-cedit]")
        pg.click("[data-cedit]")
        pg.wait_for_selector("#co_onote")
        pg.click('#co_onote button[data-v="name"]')
        pg.click("#co_ok")
        pg.wait_for_timeout(800)
        co = next(x for x in c.get("/api/import/companies")[1] if x["name"] == "PESKAR")
        chk.ok("company form: 'Druga vrstica pod nazivom' saved", co["rules"]["order_note"] == "name", co["rules"])
        br.close()
    chk.ok("no JS errors", not errs, errs)
