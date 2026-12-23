"""Mass calculation (same rules as the old KOSOVNICA) and KOREKCIJA formulas.

calc A  per length  kg/m    net = q * um * (L - korekcija) / 1000
                            gross = q * um * L * (1 + scrap) / 1000
calc B  per area    kg/m2   net = q * um * (area - korekcija) / 1e6
                            area = L * W, or pi/4 * (D^2 - d^2) for a disc / ring
                            gross = net * (1 + scrap)
calc C  per piece   kg/kos  net = q * um, gross = net * (1 + scrap)
Quantity to buy (m, m2, kos) = mass / unit mass.
"""
import math
import re

UNIT = {"A": "m", "B": "m²", "C": "kos"}
UNIT_MASS = {"A": "kg/m", "B": "kg/m²", "C": "kg/kos"}


# ---------------------------------------------------------------- formulas
class FormulaError(ValueError):
    pass


_TOK = re.compile(r"\s*(?:(\d+(?:[.,]\d+)?)|([+\-*/()xX×]))")


def eval_formula(text):
    """Safe arithmetic for KOREKCIJA: '=(600x25)+(600*850)', '373', '=12,5*40'.
    Returns float. Raises FormulaError on bad input. No names, no functions."""
    s = str(text or "").strip()
    if not s:
        return None
    if s.startswith("="):
        s = s[1:]
    pos, toks = 0, []
    while pos < len(s):
        m = _TOK.match(s, pos)
        if not m or m.end() == pos:
            if s[pos:].strip() == "":
                break
            raise FormulaError(f"Neznan znak »{s[pos:].strip()[:1]}«")
        if m.group(1):
            toks.append(("n", float(m.group(1).replace(",", "."))))
        else:
            op = m.group(2)
            toks.append(("o", "*" if op in "xX×" else op))
        pos = m.end()
    toks.append(("end", None))
    i = 0

    def peek():
        return toks[i]

    def take():
        nonlocal i
        t = toks[i]
        i += 1
        return t

    def expr():
        v = term()
        while peek() in (("o", "+"), ("o", "-")):
            op = take()[1]
            r = term()
            v = v + r if op == "+" else v - r
        return v

    def term():
        v = factor()
        while peek() in (("o", "*"), ("o", "/")):
            op = take()[1]
            r = factor()
            if op == "/" and r == 0:
                raise FormulaError("Deljenje z 0")
            v = v * r if op == "*" else v / r
        return v

    def factor():
        t = take()
        if t == ("o", "-"):
            return -factor()
        if t == ("o", "+"):
            return factor()
        if t[0] == "n":
            return t[1]
        if t == ("o", "("):
            v = expr()
            if take() != ("o", ")"):
                raise FormulaError("Manjka zaklepaj »)«")
            return v
        raise FormulaError("Nepopolna formula")

    v = expr()
    if peek()[0] != "end":
        raise FormulaError("Odvečen znak v formuli")
    return v


# ---------------------------------------------------------------- one line
def pos_ranges(pos):
    """['1','2','3','5','7a'] -> '1–3, 5, 7a'"""
    out, run = [], []
    def flush():
        if run:
            out.append(str(run[0]) if len(run) == 1 else f"{run[0]}, {run[1]}" if len(run) == 2 else f"{run[0]}–{run[-1]}")
            run.clear()
    for p in pos:
        if str(p).isdigit() and (not run or int(p) == run[-1] + 1):
            run.append(int(p))
            continue
        flush()
        if str(p).isdigit():
            run.append(int(p))
        else:
            out.append(str(p))
    flush()
    return ", ".join(out)


def line_material(line, mats):
    """-> (key, info) for a kosovnica material line."""
    m = mats.get(line.get("material_id")) if line.get("material_id") else None
    if m:
        return "m%d" % m["id"], m
    name = line.get("naziv") or "?"
    return "r:" + name.upper(), {
        "id": None, "name": name, "ident": "", "mat_short": line.get("mat_text") or "",
        "unit_mass": line.get("unit_mass") or 0.0, "calc": line.get("calc") if line.get("calc") in UNIT else "C",
        "scrap": 0.0, "category": "",
    }


# ---------------------------------------------------------------- whole sheet rule
# Woven mesh (MRE) is bought in whole sheets. When one piece takes more than `over` % of a sheet,
# the rest of the sheet is useless, so the gross is the whole sheet instead of net + scrap.
# A piece that fits on one sheet never counts more than one sheet. Set in Nastavitve → Posebna pravila.
WHOLE_SHEET = [{"category": "Vibro mreže", "w": 2000, "h": 1000, "over": 60}]   # replaced by the saved setting at start


def set_whole_sheet(rules):
    global WHOLE_SHEET
    WHOLE_SHEET = [r for r in (rules or []) if r.get("category") and (r.get("w") or 0) > 0 and (r.get("h") or 0) > 0]


def whole_sheet_rule(m, rules=None):
    """rules: the rule list to use (a confirmed order keeps the one active when it was confirmed); None = current."""
    cat = str(m.get("category") or "").strip().lower()
    if not cat or (m.get("calc") or "") != "B":
        return None
    return next((r for r in (WHOLE_SHEET if rules is None else rules) if str(r.get("category") or "").strip().lower() == cat), None)


def piece_outline(line):
    """mm² of the rectangle one piece is cut from (a disc or ring needs a D × D square)."""
    if line.get("d_out"):
        return (line.get("d_out") or 0.0) ** 2
    return (line.get("length") or 0.0) * (line.get("width") or 0.0)


def whole_sheet_gross(line, m, gross_piece, net_piece=0.0, rules=None):
    """-> (gross per piece, True if the rule changed it). Gross is never less than net."""
    r = whole_sheet_rule(m, rules)
    if not r:
        return gross_piece, False
    sheet = r["w"] * r["h"]
    a = piece_outline(line)
    if a <= 0 or a > sheet:
        return gross_piece, False
    full = (m.get("unit_mass") or 0.0) * sheet / 1e6
    if a > sheet * (r.get("over") or 0) / 100.0 or gross_piece > full:
        g = max(full, net_piece or 0.0)
        return g, abs(g - gross_piece) > 1e-12
    return gross_piece, False


def line_mass(line, m, mult=1.0, rules=None):
    q = (line.get("qty") or 0) * mult
    um = m.get("unit_mass") or 0.0
    s = m.get("scrap") or 0.0
    corr = line.get("corr") or 0.0
    calc = m.get("calc") or "C"
    if calc == "A":
        L = line.get("length") or 0.0
        net = q * um * (L - corr) / 1000.0
        gross = q * um * L * (1 + s) / 1000.0
    elif calc == "B":
        if line.get("d_out"):
            D, d = line.get("d_out") or 0.0, line.get("d_in") or 0.0
            area = math.pi / 4 * (D * D - d * d)
        else:
            area = (line.get("length") or 0.0) * (line.get("width") or 0.0)
        net = q * um * (area - corr) / 1e6
        gross = net * (1 + s)
        if q:
            g1, _ = whole_sheet_gross(line, m, gross / q, net / q, rules)
            gross = g1 * q
    else:
        net = q * um
        gross = net * (1 + s)
    return net, gross


# ---------------------------------------------------------------- explode
def explode(load_artikel, mats, roots, groups=None, rules=None):
    """roots: list of (artikel_id, qty, label_pos). load_artikel(id) -> artikel with 'lines'.
    Returns tree rows, material totals, net, gross, issues."""
    tree, totals, issues = [], {}, []
    cache = {}

    def art(aid):
        if aid not in cache:
            cache[aid] = load_artikel(aid)
        return cache[aid]

    def walk(aid, mult, level, path):
        a = art(aid)
        net_sum = gross_sum = 0.0
        if a is None:
            return 0.0, 0.0
        if not a["lines"]:
            issues.append(f"{a['drawing_no']}: kosovnica še ni vnesena")
        blanks = []
        for ln in a["lines"]:
            if ln["kind"] == "sub":
                ch = art(ln["child_id"])
                if ch is None:
                    issues.append(f"{a['drawing_no']} poz. {ln['pos'] or '?'}: podsestav ne obstaja več – masa ni šteta")
                    continue
                if ln["child_id"] in path:
                    issues.append(f"{a['drawing_no']} poz. {ln['pos'] or '?'}: {ch['drawing_no']} vsebuje samega sebe – izpuščeno")
                    continue
                total = (ln["qty"] or 0) * mult
                if not ln["qty"]:
                    issues.append(f"{a['drawing_no']} poz. {ln['pos'] or '?'}: {ch['drawing_no']} – ni količine (0 kos)")
                row = {"type": "sub", "level": level, "pos": ln["pos"], "artikel_id": ch["id"],
                       "drawing_no": ch["drawing_no"], "name": ch["drawing_name"], "artikel_no": ch["artikel_no"],
                       "qty": ln["qty"], "total_qty": total, "parent": a["drawing_no"]}
                tree.append(row)
                n, g = walk(ch["id"], total, level + 1, path | {ch["id"]})
                row["net"], row["gross"] = n, g
                net_sum += n
                gross_sum += g
                continue
            if not ln.get("material_id") and not (ln.get("naziv") or "").strip():
                blanks.append(ln["pos"] or "?")   # only the position number (e.g. from the DXF import): nothing to weigh yet
                continue
            key, m = line_material(ln, mats)
            n, g = line_mass(ln, m, mult, rules)
            total = (ln["qty"] or 0) * mult
            grp = groups.group_of_name(m["name"]) if groups else None
            tree.append({"type": "mat", "level": level, "pos": ln["pos"], "parent": a["drawing_no"],
                         "material_id": m["id"], "name": m["name"], "mat": ln.get("mat_text") or m.get("mat_short") or "",
                         "ident": m.get("ident") or "", "unit_mass": m["unit_mass"], "calc": m["calc"],
                         "scrap": m.get("scrap") or 0.0, "qty": ln["qty"], "total_qty": total,
                         "length": ln["length"], "width": ln["width"], "d_out": ln["d_out"], "d_in": ln["d_in"],
                         "corr": ln["corr"], "corr_expr": ln.get("corr_expr") or "", "note": ln["note"],
                         "flag": ln["flag"], "key": key, "net": n, "gross": g,
                         "whole_sheet": bool(total and whole_sheet_gross(ln, m, (n / total) * (1 + (m.get("scrap") or 0.0)), n / total, rules)[1]),
                         "color": (grp or {}).get("color") or "", "category": m.get("category") or ""})
            if ln["flag"]:
                issues.append(f"{a['drawing_no']} poz. {ln['pos'] or '?'}: {m['name']} – "
                              + ("ni v bazi" if ln["flag"] == "unknown" else "preveri izbiro materiala"))
            mc = m.get("calc") or "C"
            if mc == "A" and not ln.get("length"):
                issues.append(f"{a['drawing_no']} poz. {ln['pos'] or '?'}: {m['name']} – manjka dolžina")
            elif mc == "B" and not ln.get("d_out") and not (ln.get("length") and ln.get("width")):
                issues.append(f"{a['drawing_no']} poz. {ln['pos'] or '?'}: {m['name']} – manjka mera (dolžina × širina ali premer)")
            if not ln["qty"]:
                issues.append(f"{a['drawing_no']} poz. {ln['pos'] or '?'}: {m['name']} – ni količine (0 kos)")
            elif n < 0:
                issues.append(f"{a['drawing_no']} poz. {ln['pos'] or '?'}: "
                              + ("negativna količina" if ln["qty"] < 0 else "korekcija je večja od mere") + " – negativna masa")
            if m["id"] and not m.get("ident"):
                issues.append(f"{m['name']} nima IDENT ({a['drawing_no']} poz. {ln['pos'] or '?'})")
            elif not m["id"] and not ln["flag"]:   # typed text that is not a material of the database
                issues.append(f"{a['drawing_no']} poz. {ln['pos'] or '?'}: {m['name']} – ni v bazi materialov"
                              + (" – masa ni znana (0 kg)" if not (m.get("unit_mass") or 0) else " (ročna masa, brez IDENT)"))
            t = totals.setdefault(key, {"key": key, "material_id": m["id"], "name": m["name"],
                                        "mat": m.get("mat_short") or "", "ident": m.get("ident") or "",
                                        "unit_mass": m["unit_mass"], "calc": m["calc"], "unit": UNIT.get(m["calc"], "kg/kos"),
                                        "color": (grp or {}).get("color") or "", "category": m.get("category") or "",
                                        "net": 0.0, "gross": 0.0})
            t["net"] += n
            t["gross"] += g
            net_sum += n
            gross_sum += g
        if blanks:
            issues.append(f"{a['drawing_no']}: prazne pozicije {pos_ranges(blanks)} – vpiši material")
        return net_sum, gross_sum

    net = gross = 0.0
    for aid, qty, pos in roots:
        a = art(aid)
        if a is None:
            continue
        if pos is not None:
            row = {"type": "sub", "level": 0, "pos": pos, "artikel_id": a["id"], "drawing_no": a["drawing_no"],
                   "name": a["drawing_name"], "artikel_no": a["artikel_no"], "qty": qty, "total_qty": qty,
                   "parent": ""}
            tree.append(row)
            n, g = walk(aid, qty, 1, {aid})
            row["net"], row["gross"] = n, g
        else:
            n, g = walk(aid, qty, 0, {aid})
        net += n
        gross += g
    for t in totals.values():
        um = t["unit_mass"] or 1.0
        t["net_qty"] = t["net"] / um
        t["gross_qty"] = t["gross"] / um
    mats_list = sorted(totals.values(), key=lambda t: (t["name"].upper(), t["ident"]))
    seen, uniq = set(), []
    for i in issues:
        if i not in seen:
            seen.add(i)
            uniq.append(i)
    return {"tree": tree, "materials": mats_list, "net": net, "gross": gross, "issues": uniq}


def merge_reports(reps):
    """Several explode() results -> one (frozen orders compute every line from its own snapshot)."""
    tree, totals, issues, net, gross = [], {}, [], 0.0, 0.0
    for r in reps:
        tree += r["tree"]
        net += r["net"]
        gross += r["gross"]
        issues += [i for i in r["issues"] if i not in issues]
        for m in r["materials"]:
            t = totals.get(m["key"])
            if t is None:
                totals[m["key"]] = dict(m)
            else:
                t["net"] += m["net"]
                t["gross"] += m["gross"]
    for t in totals.values():
        um = t["unit_mass"] or 1.0
        t["net_qty"] = t["net"] / um
        t["gross_qty"] = t["gross"] / um
    mats_list = sorted(totals.values(), key=lambda t: (t["name"].upper(), t["ident"]))
    return {"tree": tree, "materials": mats_list, "net": net, "gross": gross, "issues": issues}
