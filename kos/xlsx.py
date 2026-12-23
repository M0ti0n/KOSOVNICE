"""Export to .xlsx in the layout of the old KOSOVNICA Excel template, with its formulas (IF, VLOOKUP, SUMIF, MID).
Opens the same in Excel, LibreOffice Calc and OnlyOffice."""
import io
import re
import zipfile
from copy import copy
from datetime import date
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill

from . import calc

UNIT = {"A": "kg/m", "B": "kg/m²", "C": "kg/kos"}
BOLD = Font(bold=True)
FLAG_FILL = PatternFill("solid", fgColor="FCE4C4")


def tint(hex_color, amount=0.82):
    h = (hex_color or "").lstrip("#")
    if len(h) != 6:
        return None
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    r, g, b = (round(c + (255 - c) * amount) for c in (r, g, b))
    return "%02X%02X%02X" % (r, g, b)


DEFAULT_OPTS = {"sheets": ("kos", "odpis"), "values": False, "colors": True, "bruto": "kos"}
TEMPLATE = Path(__file__).resolve().parent.parent / "data" / "kosovnica_predloga.xlsx"
FIRST = 4          # first BOM row on KOSOVNICA (as in the old KOSOVNICA template)
BASE_ROW = 23      # first material row on List1 (as in VESOLJSKA BAZA, List1!$B$23)
SUB_FILL_L = PatternFill("solid", fgColor="E4EAF2")


# characters the lookups would not take literally: VLOOKUP and SUMIF read * ? ~ as wildcards (Excel and Calc)
_WILD = str.maketrans({"*": "×", "?": "？", "~": "∼"})


def _clean(v):
    """Text for a cell: without the control characters Excel refuses (they come from copies and PDFs)."""
    return ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v


def _put(ws, ref, v):
    """Write a value; text is always text – never a formula, even when it starts with '=' (a name typed as
    '= VRATA (leva' would make Excel refuse the whole file, '=HYPERLINK(…)' would become a live link)."""
    v = _clean(v)
    c = ws[ref]
    c.value = v
    if isinstance(v, str) and v.startswith("="):
        c.data_type = "s"
    return c


def _dnum(v):
    """A diameter for the old ring text 'D320/D100' (decimal comma, as typed in Slovenian Excel)."""
    v = float(v or 0)
    return str(int(v)) if v.is_integer() else f"{v:g}".replace(".", ",")


def _copy_style(src, dst):
    dst.font, dst.border, dst.fill = copy(src.font), copy(src.border), copy(src.fill)
    dst.number_format, dst.alignment, dst.protection = src.number_format, copy(src.alignment), copy(src.protection)


def _base_rows(rep, base):
    """List1 rows (the material base the old formulas look up) and the NAZIV key of every material.
    The key is the material name; names used twice in the base (PL 5 in two grades) keep the plain name for
    the first one, as VLOOKUP would find it, and get the grade added for the others."""
    rows, key_of, used, by_key = [], {}, set(), {}

    def add(m):
        name = _clean((m.get("name") or "").strip()).translate(_WILD) or "×"
        key = name
        if key.upper() in used:
            extra = _clean((m.get("mat_short") or m.get("grade") or m.get("ident") or "").strip()).translate(_WILD)
            key = f"{name} {extra}".strip()
            n = 2
            while key.upper() in used:
                key, n = f"{name} ({n})", n + 1
        used.add(key.upper())
        rows.append(dict(m, key=key))
        by_key[key] = rows[-1]
        return key

    for m in sorted(base or [], key=lambda m: m.get("id") or 0):
        key_of[m["id"]] = add(m)
    taken = {}   # key -> the values a BOM line already set on it
    for t in rep["tree"]:
        if t["type"] != "mat":
            continue
        mid = t.get("material_id")
        vals = (t.get("unit_mass"), t.get("calc"), t.get("scrap"))
        if not mid or mid not in key_of:   # not in the base (unknown material): add it so the lookups work
            k = ("x", t["name"], t.get("unit_mass"), t.get("calc"))
            if k not in key_of:
                key_of[k] = add({"name": t["name"], "ident": t.get("ident"), "unit_mass": t.get("unit_mass"),
                                 "calc": t.get("calc"), "scrap": t.get("scrap"), "grade": t.get("mat")})
            key = key_of[k]
        else:
            key = key_of[mid]
            if key in taken and taken[key] != vals:
                # the same material frozen with other values (an order line re-taken later with "Prevzemi
                # novo" after the mass or scrap changed): its own row, so each line keeps its own numbers
                k = ("v", mid, vals)
                if k not in key_of:
                    b0 = by_key[key]
                    key_of[k] = add(dict({kk: vv for kk, vv in b0.items() if kk != "key"}, name=b0["key"] + " (zamrznjeno)"))
                key = key_of[k]
        t["_key"] = key
        taken.setdefault(key, vals)
        # the values the app calculated with win (a confirmed order keeps its frozen masses and scrap)
        b = by_key[key]
        b.update({"unit_mass": t.get("unit_mass"), "calc": t.get("calc"), "scrap": t.get("scrap"),
                  "ident": t.get("ident") or b.get("ident")})
    return rows


def export(rep, title, subtitle, count, kind_label, opts=None, base=None):
    """The BOM in the layout and with the formulas of the old KOSOVNICA Excel template (sheets ZA ODPIS
    MATERIALA and KOSOVNICA). The material base the formulas look up is the hidden sheet List1,
    laid out like List1 of VESOLJSKA BAZA, so the formulas are the old ones without the external link.
    opts: sheets (kos/odpis), values (numbers instead of live formulas), colors (group tints),
    bruto: "kos" = ZA ODPIS gross summed from KOSOVNICA (as the old file), "odpis" = gross from the net on ZA ODPIS."""
    o = dict(DEFAULT_OPTS, **(opts or {}))
    vals, colors, sheets = o["values"], o["colors"], set(o["sheets"]) or {"kos"}
    edit = o.get("bruto") == "odpis" and not vals   # gross on ZA ODPIS from its own net columns
    wb = load_workbook(TEMPLATE)
    ws, wo = wb["KOSOVNICA"], wb["ZA ODPIS MATERIALA"]
    brows = _base_rows(rep, base)
    keys_up = {m["key"].upper() for m in brows}
    end = max(6000, BASE_ROW + len(brows) + 50)
    L1 = f"List1!$B${BASE_ROW}:$G${end}"
    L1O = f"List1!$B${BASE_ROW}:$O${end}"

    # ---------------------------------------------------------------- List1 (material base)
    if not vals:
        wl = wb.create_sheet("List1")
        for col, h in zip("BCDGHIJKLNO", ("NAZIV", "MASA [kg/m, m2, kos]", "PRETVORNIK", "ENACBA", "MATERIAL", "IDENT",
                                         "DIN", "EN", "ŠT.JEKL.", "ŠIFRA KLASIFIKACIJE", "ŠKART")):
            wl[f"{col}{BASE_ROW - 1}"] = h
            wl[f"{col}{BASE_ROW - 1}"].font = BOLD
        for i, m in enumerate(brows):
            r = BASE_ROW + i
            _put(wl, f"B{r}", m["key"])
            wl[f"C{r}"], wl[f"D{r}"], wl[f"G{r}"] = m.get("unit_mass") or 0, 1, m.get("calc") or "C"
            for col, k in (("H", "grade"), ("I", "ident"), ("J", "din"), ("K", "en"), ("L", "wnr"), ("N", "klas")):
                _put(wl, f"{col}{r}", m.get(k) or None)
            wl[f"O{r}"] = m.get("scrap") or 0
        for col, wd in zip("BCDGHIJKLNO", (24, 10, 6, 6, 14, 9, 14, 14, 9, 8, 7)):
            wl.column_dimensions[col].width = wd
        wl["B1"] = "Baza materialov, kot jo berejo formule na listih KOSOVNICA in ZA ODPIS MATERIALA."
        wl.sheet_state = "hidden"

    # ---------------------------------------------------------------- KOSOVNICA
    tpl = {c.column_letter: copy(c._style) for c in ws[FIRST]}
    title, subtitle = _clean(title or ""), _clean(subtitle or "")
    _put(ws, "B1", title)
    _put(ws, "F1", f"{kind_label}: {title}")
    _put(ws, "F2", subtitle or None)
    ws["H1"] = date.today().strftime("%d.%m.%Y")
    ws["F1"].font, ws["F2"].font = Font(name="Arial CE", bold=True, size=12), Font(name="Arial CE", size=9)
    ws["F2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws["D2"] = count
    ws["W3"] = "OPOMBA"
    ws["W3"].font = Font(name="Arial CE", bold=True, size=10)
    r = FIRST
    parent_row = {}
    for t in rep["tree"]:
        lvl = t["level"]
        for col, st in tpl.items():
            ws[f"{col}{r}"]._style = copy(st)
        ws.row_dimensions[r].height = ws.row_dimensions[FIRST].height or 24.95
        _put(ws, f"A{r}", _num(t["pos"]))
        prow = parent_row.get(lvl - 1) if lvl > 0 else None
        if vals or prow is None:
            ws[f"D{r}"] = t["total_qty"] if vals else t["qty"]
        else:   # a part of a sub-assembly: pieces per product = pieces in the sub-assembly × sub-assemblies
            ws[f"D{r}"] = f"={_num(t['qty']) or 0}*D{prow}"
        ws[f"E{r}"] = t["total_qty"] * count if vals else f"=$D$2*D{r}"
        if t["type"] == "sub":
            parent_row[lvl] = r
            _put(ws, f"B{r}", t["drawing_no"])
            _put(ws, f"C{r}", t.get("artikel_no") or None)
            nm = _clean(t["name"] or "") or None
            if nm and nm.translate(_WILD).strip().upper() in keys_up:   # a drawing named like a material would be found by the lookups
                nm += " (sklop)"
            _put(ws, f"F{r}", nm)
            for col in "ABCDEFGHIJK":
                c = ws[f"{col}{r}"]
                c.font = Font(name="Arial CE", size=12, bold=True)
                c.fill = SUB_FILL_L
            r += 1
            continue
        key = t.get("_key") or t["name"]
        for col, v in (("C", t["ident"] or None), ("F", key), ("J", t.get("mat") or None), ("W", t.get("note") or None)):
            _put(ws, f"{col}{r}", v)
        ring = bool(t["d_out"]) and t["calc"] == "B"   # a diameter only counts on a sheet (B); elsewhere it would be #VALUE!
        if ring:
            ws[f"H{r}"] = f"D{_dnum(t['d_out'])}/D{_dnum(t['d_in'])}"
        else:
            ws[f"H{r}"] = t["length"]
            if t["calc"] == "B":
                ws[f"I{r}"] = t["width"]
        if t.get("corr_expr") and not vals:
            ws[f"R{r}"] = "=" + t["corr_expr"].lstrip("=").replace("x", "*").replace("X", "*").replace("×", "*").replace(",", ".")
        else:
            ws[f"R{r}"] = t["corr"] or None
        if vals:
            ws[f"G{r}"], ws[f"T{r}"], ws[f"V{r}"] = t["unit_mass"], t["calc"], t["scrap"]
            ws[f"K{r}"], ws[f"U{r}"] = t["net"] * count, t["gross"] * count
        else:
            f = f"F{r}"
            look = f"VLOOKUP({f},{L1},6,FALSE())"
            ws[f"G{r}"] = f"=(VLOOKUP({f},{L1},2,FALSE()))"
            ws[f"K{r}"] = (f'=IF({look}="A",D{r}*G{r}*(H{r}-R{r})*0.001*$D$2,'
                           f'IF(AND({look}="B",LEFT(H{r},1)="D"),(3.1415/4*((MID(H{r},2,SEARCH("/",H{r})-2))^2'
                           f'-(MID(H{r},(SEARCH("/",H{r})+2),(LEN(H{r})-(SEARCH("/",H{r})+1))))^2-R{r})*G{r})'
                           f'*0.000001*D{r}*$D$2,IF({look}="B",D{r}*G{r}*(H{r}*I{r}-R{r})*0.000001*$D$2,'
                           f'G{r}*D{r}*$D$2)))')
            ws[f"T{r}"] = f"=({look})"
            sel = f"VLOOKUP({f},$F${FIRST}:$T$5608,15,FALSE())"
            ws[f"U{r}"] = (f'=IF({sel}="A",E{r}*G{r}*(H{r}*(1+V{r}))*0.001,'
                           f'IF({sel}="B",K{r}*(1+V{r}),E{r}*G{r}*(1+V{r})))')
            ws[f"V{r}"] = f"=(VLOOKUP({f},{L1O},14,FALSE()))"
            rule = calc.whole_sheet_rule({"category": t.get("category"), "calc": t["calc"]}, rep.get("ws_rules"))
            if rule:
                # the app's whole-sheet rule (e.g. woven mesh): a piece over `over` % of the sheet takes the whole
                # sheet – the only gross formula that is not the old one. A disc or ring is cut from a D × D square.
                a = f"((MID(H{r},2,SEARCH(\"/\",H{r})-2))^2)" if ring else f"(H{r}*I{r})"
                sh = rule["w"] * rule["h"]
                full, g = f"E{r}*G{r}*{sh}/1000000", f"K{r}*(1+V{r})"
                ws[f"U{r}"] = (f"=IF(OR(E{r}=0,{a}<=0,{a}>{sh}),{g},"
                               f"IF(OR({a}>{round(sh * (rule.get('over') or 0) / 100, 3)!r},{g}>{full}),MAX({full},K{r}),{g}))")
        col = tint(t.get("color")) if colors else None
        if col:
            ws[f"F{r}"].fill = PatternFill("solid", fgColor=col)
        if t["flag"]:
            ws[f"A{r}"].fill = FLAG_FILL
        r += 1
    last = max(r - 1, FIRST)
    ws["K2"] = rep["net"] * count if vals else f"=SUM(K3:K{last})"
    for cf in list(ws.conditional_formatting):
        rules = cf.rules
        rng = str(cf.sqref).split(":")[0]
        ws.conditional_formatting._cf_rules.pop(cf)
        for rule in rules:
            ws.conditional_formatting.add(f"{rng}:{rng[0]}{last}", rule)
    if "MASA_SK" in wb.defined_names:
        wb.defined_names["MASA_SK"].attr_text = f"KOSOVNICA!$K${FIRST}:$K${last}"
    ws.print_area = f"A1:Q{last}"
    ws.print_title_rows = "1:3"

    # ---------------------------------------------------------------- ZA ODPIS MATERIALA
    otpl = {c.column_letter: copy(c._style) for c in wo[3]}
    mats, seen = [], set()
    for t in rep["tree"]:
        if t["type"] == "mat" and t["_key"] not in seen:
            seen.add(t["_key"])
            mats.append(t)
    totals = {}
    for t in rep["tree"]:
        if t["type"] == "mat":
            x = totals.setdefault(t["_key"], [0.0, 0.0])
            x[0] += t["net"] * count
            x[1] += t["gross"] * count
    mats.sort(key=lambda t: (t["_key"].upper()))
    rr = 3
    for t in mats:
        for col, st in otpl.items():
            wo[f"{col}{rr}"]._style = copy(st)
        k = t["_key"]
        _put(wo, f"A{rr}", k)
        if vals:
            um = t["unit_mass"] or 0
            n, g = totals[k]
            wo[f"B{rr}"], wo[f"C{rr}"], wo[f"D{rr}"], wo[f"F{rr}"] = um, t["ident"] or None, n, g
            wo[f"E{rr}"], wo[f"G{rr}"] = (n / um if um else None), (g / um if um else None)
        else:
            wo[f"B{rr}"] = f"=(VLOOKUP(A{rr},KOSOVNICA!$F${FIRST}:$G${last},2,FALSE()))"
            wo[f"C{rr}"] = f"=(VLOOKUP(A{rr},{L1O},8,FALSE()))"
            # "="&A: the name is compared as text, so one starting with > < = is not read as a condition
            wo[f"D{rr}"] = f'=SUMIF(KOSOVNICA!F:F,"="&A{rr},KOSOVNICA!K:K)'
            wo[f"E{rr}"] = f"=IF(B{rr}=0,0,D{rr}/B{rr})"
            if edit:
                # gross follows the net amount on this sheet (net quantity × unit mass × (1 + scrap)), so a
                # net mass or net quantity typed in here carries over; scrap is in column H and can be changed too
                wo[f"H{rr}"] = f"=(VLOOKUP(A{rr},{L1O},14,FALSE()))"
                wo[f"F{rr}"] = f"=IF(B{rr}=0,D{rr},E{rr}*B{rr})*(1+H{rr})"
            else:
                wo[f"F{rr}"] = f'=SUMIF(KOSOVNICA!F:F,"="&A{rr},KOSOVNICA!U:U)'
            wo[f"G{rr}"] = f"=IF(B{rr}=0,0,F{rr}/B{rr})"
        tc = tint(t.get("color")) if colors else None
        if tc:
            wo[f"A{rr}"].fill = PatternFill("solid", fgColor=tc)
        if not t["ident"]:
            wo[f"C{rr}"].fill = FLAG_FILL
        rr += 1
    olast = max(rr - 1, 3)
    if edit:
        _copy_style(wo["G2"], wo["H2"])
        wo["H2"] = "ŠKART"
        for i in range(3, olast + 1):
            _copy_style(wo[f"E{i}"], wo[f"H{i}"])
            wo[f"H{i}"].number_format = "0.0%"
        wo.column_dimensions["H"].width = 9
    if vals:
        wo["D1"], wo["F1"] = rep["net"] * count, rep["gross"] * count
    else:
        wo["D1"], wo["F1"] = f"=SUM(D3:D{olast})", f"=SUM(F3:F{olast})"
    _put(wo, "I1", f"{kind_label}: {title}")
    _put(wo, "I2", subtitle or None)
    wo["I1"].font = BOLD
    wo.print_area = f"A1:{'H' if edit else 'G'}{olast}"

    # ---------------------------------------------------------------- black text on coloured cells
    # the template's font colour is "automatic": Excel shows it black, LibreOffice turns it white on darker fills
    # (the green NETO / BRUTO boxes) – make it black wherever a cell is filled
    for sh in (ws, wo):
        for row in sh.iter_rows():
            for c in row:
                if c.fill is not None and c.fill.fill_type and (c.font.color is None or c.font.color.rgb is None
                                                                or c.font.color.auto):
                    f = copy(c.font)
                    f.color = "FF000000"
                    c.font = f

    # ---------------------------------------------------------------- page headers (as in the old template)
    # Excel refuses a header longer than 255 characters (all three parts together)
    firm = _clean(o.get("company") or "")[:50].replace("&", "&&")
    ttl = f"{title} {subtitle or ''}".strip()[:100].replace("&", "&&")
    ws.oddHeader.left.text = firm or None
    ws.oddHeader.center.text = f"KOSOVNICA – {kind_label}: {ttl}"
    ws.oddHeader.right.text = "DATUM: &D   LIST: &P / &N"
    # ZA ODPIS as in the old file: "NAZIV RISBA, ARTIKEL" (the old file name), the list's title and "-ČISTE MASE-"
    # in 16 pt, the page in 14 pt on the right; the header starts a little lower so printers don't cut it off
    nm, no, ex = [_clean(str(x or "")).strip() for x in (o.get("head") or (subtitle, title, ""))]
    line1 = (f"{nm} {no}".strip() + (f", {ex}" if ex else ""))[:120].replace("&", "&&")
    wo.oddHeader.left.text = None
    wo.oddHeader.center.text = f"{line1}\nSPISEK POSAMEZNIH PROFILOV IN PLOČEVIN\n&B-ČISTE MASE-&B"
    wo.oddHeader.center.size = 16
    wo.oddHeader.right.text = "&P/&N"
    wo.oddHeader.right.size = 14
    wo.page_margins.header = 0.3
    wo.page_margins.top = max(wo.page_margins.top or 0, 1.25)
    for s in (ws, wo):
        s.oddFooter.left.text = s.oddFooter.right.text = None

    # ---------------------------------------------------------------- the rest
    if "odpis" not in sheets:
        wb.remove(wo)
    if "kos" not in sheets and "odpis" in sheets:
        if vals:
            wb.remove(ws)
        else:  # ZA ODPIS reads from KOSOVNICA – keep it, hidden
            ws.sheet_state = "hidden"
    vis = [s for s in wb.worksheets if s.sheet_state == "visible"]
    act = ws if ws in vis else vis[0]
    wb.active = wb.worksheets.index(act)
    for s in wb.worksheets:
        s.sheet_view.tabSelected = s is act
    if vals:   # numbers only: also the template's own little formulas (the turned-part mass beside the table)
        for s in wb.worksheets:
            _formulas_to_values(s)
    wb.calculation.fullCalcOnLoad = True
    buf = io.BytesIO()
    wb.save(buf)
    return _header_newlines(buf.getvalue())


def _formulas_to_values(ws):
    """Replace formulas made only of cell references, numbers and + - * / ( ) by their value;
    anything else (functions, other sheets) becomes empty – a values export never holds a formula."""
    import ast
    import operator
    import re as _re
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.USub: operator.neg, ast.UAdd: operator.pos}
    memo, busy = {}, set()

    def num(ref):
        ref = ref.replace("$", "").upper()
        if ref in memo:
            return memo[ref]
        if ref in busy:
            raise ValueError("loop")
        busy.add(ref)
        v = ws[ref].value
        if isinstance(v, str) and v.startswith("="):
            v = calc(v[1:])
        elif v in (None, ""):
            v = 0.0
        elif not isinstance(v, (int, float)):
            v = float(str(v).replace(",", "."))
        busy.discard(ref)
        memo[ref] = float(v)
        return memo[ref]

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Name) and _re.fullmatch(r"R_[A-Z]{1,3}\d+", n.id):
            return num(n.id[2:])
        raise ValueError("not plain arithmetic")

    def calc(f):
        if not _re.fullmatch(r"[\sA-Za-z$\d.+\-*/()]+", f):
            raise ValueError("not plain arithmetic")
        expr = _re.sub(r"\$?([A-Za-z]{1,3})\$?(\d+)", lambda m: f"R_{m.group(1).upper()}{m.group(2)}", f)
        return ev(ast.parse(expr, mode="eval"))

    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("="):
                try:
                    v = num(c.coordinate)
                    c.value = round(v, 6)
                except (ValueError, ZeroDivisionError, SyntaxError, KeyError, TypeError):
                    c.value = None


def _header_newlines(data):
    """openpyxl writes a line break in a page header as the escape _x000a_, which Excel and LibreOffice print
    as text: put real line breaks back in the header parts of the sheets."""
    src, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for it in src.infolist():
            b = src.read(it.filename)
            if it.filename.startswith("xl/worksheets/sheet") and b"_x000a_" in b:
                b = re.sub(rb"<(oddHeader|oddFooter|evenHeader|firstHeader)>(.*?)</\1>",
                           lambda m: m.group(0).replace(b"_x000a_", b"&#10;"), b, flags=re.S)
            z.writestr(it, b)
    return out.getvalue()


def export_csv(rep, count):
    """Kosovnica as CSV for Slovenian Excel/LibreOffice: ';' separator, decimal comma, UTF-8 with BOM."""
    import csv

    def tx(v):
        """Text that Excel would run as a formula (=…, +…, @…, -text) gets a leading apostrophe."""
        v = _clean(str(v or ""))
        return "'" + v if v[:1] in ("=", "+", "@") or (v[:1] == "-" and not v[1:2].isdigit()) else v

    def n(v, d=3):
        return "" if v is None or v == "" else (f"{v:.{d}f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)).replace(".", ",")
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(["POZ.", "ŠT. RISBE", "NAZIV", "MAT.", "IDENT", "KOS / IZD.", "KOS SKUPAJ", "MASA / ENOTO", "ENOTA",
                "DOLŽINA / ØD", "ŠIRINA / d", "KOREKCIJA", "MASA NETO [kg]", "MASA BRUTO [kg]", "OPOMBA"])
    for t in rep["tree"]:
        ind = "  " * t["level"]
        if t["type"] == "sub":
            w.writerow([tx(t["pos"]), tx(t["drawing_no"]), ind + tx(t["name"]), "", t.get("artikel_no") or "", n(t["qty"]),
                        n(t["total_qty"] * count), "", "", "", "", "", n(t["net"] * count), n(t["gross"] * count), ""])
        else:
            l1, l2 = (("Ø" + n(t["d_out"]), n(t["d_in"] or 0)) if t["d_out"] else (n(t["length"]), n(t["width"])))
            w.writerow([tx(t["pos"]), tx(t["parent"]), ind + tx(t["name"]), tx(t.get("mat")), tx(t["ident"]), n(t["qty"]),
                        n(t["total_qty"] * count), n(t["unit_mass"]), UNIT.get(t["calc"], ""), l1, l2, n(t["corr"]),
                        n(t["net"] * count), n(t["gross"] * count), tx(t.get("note"))])
    w.writerow([])
    w.writerow(["", "", "SKUPAJ", "", "", "", "", "", "", "", "", "", n(rep["net"] * count), n(rep["gross"] * count), ""])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def _num(v):
    try:
        f = float(str(v).replace(",", "."))
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return v or None
