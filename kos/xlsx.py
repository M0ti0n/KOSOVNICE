"""Export to .xlsx with live, suite-neutral formulas (arithmetic, SUM, SUMIF, PI).
Opens the same in Excel, LibreOffice Calc, OnlyOffice and Google Sheets."""
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import calc

HEAD = ["POZ.", "ŠT. RISBE", "NAZIV", "MAT.", "IDENT", "KOS / IZD.", "KOS SKUPAJ", "MASA / ENOTO", "ENOTA",
        "TIP", "DOLŽINA / ØD", "ŠIRINA / d", "KOREKCIJA", "IZMET", "MASA NETO [kg]", "MASA BRUTO [kg]",
        "OPOMBA", "KLJUČ"]
KEYS = ["pos", "number", "name", "mat", "ident", "qty", "total", "um", "unit", "calc", "l", "w", "corr", "scrap",
        "net", "gross", "note", "key"]
C = {k: get_column_letter(i + 1) for i, k in enumerate(KEYS)}
UNIT = {"A": "kg/m", "B": "kg/m²", "C": "kg/kos"}
BOLD = Font(bold=True)
SUB_FILL = PatternFill("solid", fgColor="DDE6F0")
HEAD_FILL = PatternFill("solid", fgColor="1F3954")
FLAG_FILL = PatternFill("solid", fgColor="FCE4C4")
GRID = Border(bottom=Side(style="thin", color="B0B7C0"))


def tint(hex_color, amount=0.82):
    h = (hex_color or "").lstrip("#")
    if len(h) != 6:
        return None
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    r, g, b = (round(c + (255 - c) * amount) for c in (r, g, b))
    return "%02X%02X%02X" % (r, g, b)


DEFAULT_OPTS = {"sheets": ("kos", "odpis", "opozorila"), "values": False, "colors": True}


def export(rep, title, subtitle, count, kind_label, opts=None):
    """opts: sheets (kos/odpis/opozorila), values (numbers instead of live formulas), colors (group tints)."""
    o = dict(DEFAULT_OPTS, **(opts or {}))
    vals, colors, sheets = o["values"], o["colors"], set(o["sheets"]) or {"kos"}
    wb = Workbook()
    ws = wb.active
    ws.title = "KOSOVNICA"
    ws["A1"] = f"KOSOVNICA – {kind_label}"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"], ws["C2"] = kind_label + ":", title
    ws["E2"] = subtitle
    ws["A3"], ws["C3"] = "Število kosov:", count
    ws["H2"], ws["J2"] = "Datum:", date.today().strftime("%d.%m.%Y")
    ws["H3"] = "SKUPAJ neto / bruto [kg]:"
    for c in ("C2", "C3", "E2"):
        ws[c].font = BOLD
    ws["C3"].fill = PatternFill("solid", fgColor="FFF2B3")
    hr = 5
    for i, h in enumerate(HEAD, start=1):
        c = ws.cell(row=hr, column=i, value=h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    ws.row_dimensions[hr].height = 30
    r = first = hr + 1
    parent_row = {}
    for t in rep["tree"]:
        lvl = t["level"]
        parent = "$C$3" if lvl == 0 else f"{C['total']}{parent_row.get(lvl - 1, hr)}"
        ws[f"{C['pos']}{r}"] = _num(t["pos"])
        ws[f"{C['qty']}{r}"] = t["qty"]
        ws[f"{C['total']}{r}"] = t["total_qty"] * count if vals else f"={C['qty']}{r}*{parent}"
        ind = "    " * lvl
        if t["type"] == "sub":
            parent_row[lvl] = r
            ws[f"{C['number']}{r}"] = t["drawing_no"]
            ws[f"{C['name']}{r}"] = ind + (t["name"] or "")
            ws[f"{C['ident']}{r}"] = t.get("artikel_no") or None
            for ci in range(1, len(HEAD) + 1):
                ws.cell(row=r, column=ci).fill = SUB_FILL
                ws.cell(row=r, column=ci).font = BOLD
        else:
            ws[f"{C['number']}{r}"] = t["parent"]
            ws[f"{C['name']}{r}"] = ind + t["name"]
            ws[f"{C['mat']}{r}"] = t.get("mat") or None
            ws[f"{C['ident']}{r}"] = t["ident"] or None
            ws[f"{C['um']}{r}"] = t["unit_mass"]
            ws[f"{C['unit']}{r}"] = UNIT.get(t["calc"], "")
            ws[f"{C['calc']}{r}"] = t["calc"]
            ws[f"{C['scrap']}{r}"] = t["scrap"]
            ws[f"{C['scrap']}{r}"].number_format = "0.0%"
            ws[f"{C['note']}{r}"] = t.get("note") or None
            ws[f"{C['key']}{r}"] = t["key"]
            corr_cell = f"{C['corr']}{r}"
            if t.get("corr_expr") and not vals:
                ws[corr_cell] = "=" + t["corr_expr"].lstrip("=").replace("x", "*").replace("X", "*").replace("×", "*").replace(",", ".")
            else:
                ws[corr_cell] = t["corr"]
            E, H, K, L, M, N = (f"{C[k]}{r}" for k in ("total", "um", "l", "w", "corr", "scrap"))
            if vals:  # plain numbers (e.g. for sending to a supplier)
                if t["d_out"]:
                    ws[K], ws[L] = t["d_out"], t["d_in"] or 0
                    ws[K].number_format = ws[L].number_format = '"Ø"0.##'
                else:
                    ws[K], ws[L] = t["length"], t["width"]
                ws[f"{C['net']}{r}"], ws[f"{C['gross']}{r}"] = t["net"] * count, t["gross"] * count
            elif t["calc"] == "A":
                ws[K] = t["length"]
                ws[f"{C['net']}{r}"] = f"={E}*{H}*({K}-{M})/1000"
                ws[f"{C['gross']}{r}"] = f"={E}*{H}*{K}*(1+{N})/1000"
            elif t["calc"] == "B":
                if t["d_out"]:
                    ws[K], ws[L] = t["d_out"], t["d_in"] or 0
                    ws[K].number_format = ws[L].number_format = '"Ø"0.##'
                    ws[f"{C['net']}{r}"] = f"={E}*{H}*(PI()/4*({K}^2-{L}^2)-{M})/1000000"
                else:
                    ws[K], ws[L] = t["length"], t["width"]
                    ws[f"{C['net']}{r}"] = f"={E}*{H}*({K}*{L}-{M})/1000000"
                ws[f"{C['gross']}{r}"] = f"={C['net']}{r}*(1+{N})"
                rule = calc.whole_sheet_rule({"category": t.get("category"), "calc": "B"}, rep.get("ws_rules"))
                if rule:
                    # whole sheet rule (woven mesh): piece over `over` % of the sheet → gross = whole sheet,
                    # never more than one sheet while the piece fits on one
                    a = f"({K}^2)" if t["d_out"] else f"({K}*{L})"
                    sh = rule["w"] * rule["h"]
                    full = f"{E}*{H}*{sh}/1000000"
                    g = f"{C['net']}{r}*(1+{N})"
                    ws[f"{C['gross']}{r}"] = (f"=IF(OR({E}=0,{a}<=0,{a}>{sh}),{g},"
                                              f"IF(OR({a}>{round(sh * (rule.get('over') or 0) / 100, 3)!r},{g}>{full}),MAX({full},{C['net']}{r}),{g}))")
            else:
                ws[f"{C['net']}{r}"] = f"={E}*{H}"
                ws[f"{C['gross']}{r}"] = f"={C['net']}{r}*(1+{N})"
            col = tint(t.get("color")) if colors else None
            if col:
                ws[f"{C['mat']}{r}"].fill = PatternFill("solid", fgColor=col)
                ws[f"{C['name']}{r}"].fill = PatternFill("solid", fgColor=col)
            if t["flag"]:
                ws[f"{C['pos']}{r}"].fill = FLAG_FILL
        for ci in range(1, len(HEAD) + 1):
            ws.cell(row=r, column=ci).border = GRID
        ws[f"{C['net']}{r}"].number_format = ws[f"{C['gross']}{r}"].number_format = "0.000"
        r += 1
    last = max(r - 1, first)
    if vals:
        ws["N3"], ws["P3"] = rep["net"] * count, rep["gross"] * count
    else:
        ws["N3"] = f"=SUM({C['net']}{first}:{C['net']}{last})"
        ws["P3"] = f"=SUM({C['gross']}{first}:{C['gross']}{last})"
    for c in ("N3", "P3"):
        ws[c].number_format = "0.00"
        ws[c].font = BOLD
    widths = dict(pos=6, number=16, name=30, mat=9, ident=8, qty=8, total=8, um=9, unit=7, calc=5, l=10, w=10,
                  corr=12, scrap=7, net=11, gross=11, note=22, key=6)
    for k, col in C.items():
        ws.column_dimensions[col].width = widths[k]
    ws.column_dimensions[C["key"]].hidden = True
    ws.freeze_panes = ws[f"A{hr + 1}"]
    ws.print_title_rows = f"{hr}:{hr}"
    ws.page_setup.orientation = "landscape"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0

    if "odpis" in sheets:
        _odpis(wb, rep, title, subtitle, count, first, last, vals, colors)
    if rep["issues"] and "opozorila" in sheets:
        wi = wb.create_sheet("OPOZORILA")
        wi["A1"] = "Opozorila"
        wi["A1"].font = BOLD
        for i, msg in enumerate(rep["issues"], start=2):
            wi[f"A{i}"] = msg
        wi.column_dimensions["A"].width = 100
    if "kos" not in sheets and len(wb.worksheets) > 1:
        if vals:
            wb.remove(ws)
        else:  # the other sheets' formulas read from KOSOVNICA – keep it, hidden
            ws.sheet_state = "hidden"
            wb.active = 1
    wb.calculation.fullCalcOnLoad = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _odpis(wb, rep, title, subtitle, count, first, last, vals, colors):
    wo = wb.create_sheet("ZA ODPIS MATERIALA")
    wo["A1"] = f"ZA ODPIS MATERIALA – {title} {subtitle}  (× {count:g})"
    wo["A1"].font = Font(bold=True, size=13)
    heads = ["NAZIV", "MAT.", "IDENT", "ENOTA", "MASA / ENOTO", "NETO MASA [kg]", "NETO KOLIČINA",
             "BRUTO MASA [kg]", "ZA NABAVO (BRUTO)", "KLJUČ"]
    for i, h in enumerate(heads, start=1):
        c = wo.cell(row=3, column=i, value=h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD_FILL
        c.alignment = Alignment(horizontal="center", wrap_text=True)
    src = "'KOSOVNICA'!"
    kc, nc, gc = C["key"], C["net"], C["gross"]
    rr = 4
    for t in rep["materials"]:
        wo[f"A{rr}"], wo[f"B{rr}"], wo[f"C{rr}"] = t["name"], t["mat"] or None, t["ident"] or None
        wo[f"D{rr}"], wo[f"E{rr}"], wo[f"J{rr}"] = t["unit"], t["unit_mass"], t["key"]
        if vals:
            um = t["unit_mass"] or 1
            wo[f"F{rr}"], wo[f"H{rr}"] = t["net"] * count, t["gross"] * count
            wo[f"G{rr}"], wo[f"I{rr}"] = t["net"] * count / um, t["gross"] * count / um
        else:
            wo[f"F{rr}"] = f"=SUMIF({src}${kc}${first}:${kc}${last},$J{rr},{src}${nc}${first}:${nc}${last})"
            wo[f"G{rr}"] = f"=F{rr}/E{rr}"
            wo[f"H{rr}"] = f"=SUMIF({src}${kc}${first}:${kc}${last},$J{rr},{src}${gc}${first}:${gc}${last})"
            wo[f"I{rr}"] = f"=H{rr}/E{rr}"
        for col in "FH":
            wo[f"{col}{rr}"].number_format = "0.00"
        for col in "GI":
            wo[f"{col}{rr}"].number_format = "0.000"
        tc = tint(t.get("color")) if colors else None
        if tc:
            wo[f"A{rr}"].fill = wo[f"B{rr}"].fill = PatternFill("solid", fgColor=tc)
        if not t["ident"]:
            wo[f"C{rr}"].fill = FLAG_FILL
        for ci in range(1, 11):
            wo.cell(row=rr, column=ci).border = GRID
        rr += 1
    wo[f"A{rr + 1}"] = "SKUPAJ"
    wo[f"A{rr + 1}"].font = BOLD
    if vals:
        wo[f"F{rr + 1}"], wo[f"H{rr + 1}"] = rep["net"] * count, rep["gross"] * count
    else:
        wo[f"F{rr + 1}"] = f"=SUM(F4:F{max(rr - 1, 4)})"
        wo[f"H{rr + 1}"] = f"=SUM(H4:H{max(rr - 1, 4)})"
    for c in (f"F{rr + 1}", f"H{rr + 1}"):
        wo[c].number_format = "0.00"
        wo[c].font = BOLD
    for col, wd in zip("ABCDEFGHIJ", (30, 9, 9, 7, 11, 13, 13, 13, 15, 6)):
        wo.column_dimensions[col].width = wd
    wo.column_dimensions["J"].hidden = True
    wo.freeze_panes = "A4"


def export_csv(rep, count):
    """Kosovnica as CSV for Slovenian Excel/LibreOffice: ';' separator, decimal comma, UTF-8 with BOM."""
    import csv

    def n(v, d=3):
        return "" if v is None or v == "" else (f"{v:.{d}f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)).replace(".", ",")
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(["POZ.", "ŠT. RISBE", "NAZIV", "MAT.", "IDENT", "KOS / IZD.", "KOS SKUPAJ", "MASA / ENOTO", "ENOTA",
                "DOLŽINA / ØD", "ŠIRINA / d", "KOREKCIJA", "MASA NETO [kg]", "MASA BRUTO [kg]", "OPOMBA"])
    for t in rep["tree"]:
        ind = "  " * t["level"]
        if t["type"] == "sub":
            w.writerow([t["pos"], t["drawing_no"], ind + (t["name"] or ""), "", t.get("artikel_no") or "", n(t["qty"]),
                        n(t["total_qty"] * count), "", "", "", "", "", n(t["net"] * count), n(t["gross"] * count), ""])
        else:
            l1, l2 = (("Ø" + n(t["d_out"]), n(t["d_in"] or 0)) if t["d_out"] else (n(t["length"]), n(t["width"])))
            w.writerow([t["pos"], t["parent"], ind + t["name"], t.get("mat") or "", t["ident"] or "", n(t["qty"]),
                        n(t["total_qty"] * count), n(t["unit_mass"]), UNIT.get(t["calc"], ""), l1, l2, n(t["corr"]),
                        n(t["net"] * count), n(t["gross"] * count), t.get("note") or ""])
    w.writerow([])
    w.writerow(["", "", "SKUPAJ", "", "", "", "", "", "", "", "", "", n(rep["net"] * count), n(rep["gross"] * count), ""])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def _num(v):
    try:
        f = float(str(v).replace(",", "."))
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return v or None
