"""An order's drawings: where their files are (the order's RISBE folder), which file prints for which drawing, the
print settings that apply (shared, or the company's of the order's customer), the drawn sheets, and printing them
on the server's printers. Used by the drawings page (server.py) and by AI agents (kos/mcp.py)."""
import re
import traceback
from pathlib import Path

from . import imports, printing, risbe
from .repo import AppError, nar_label, nkey


def risbe_dir(app, number):
    root = (app.repo.company().get("drawings") or {}).get("root") or ""
    if not root:
        raise AppError("Mapa z naročili ni nastavljena (Nastavitve → Tiskanje → Risbe).")
    if not Path(root).is_dir():
        raise AppError(f"Strežnik ne vidi mape z naročili: {root}")
    od = risbe.order_folder(root, number)
    if not od:
        raise AppError(f"V {root} ni mape naročila {number} (ime mape se mora začeti s številko naročila).")
    rd = risbe.risbe_folder(od)
    if not rd:
        raise AppError(f"V mapi {od.name} ni podmape RISBE.")
    return od, rd


def conditions(app, customer=""):
    """Print settings: the shared ones, or the company's own (Profili podjetij) for the order's customer."""
    dr = app.repo.company().get("drawings") or {}
    cond = {k: dr.get(k, True if k != "other" else False) for k in imports.PRINT_KEYS}
    cond.update(copies=dr.get("copies") or 1, mirror_suffix="ZR", company="")
    co = imports.customer_company(imports.load_companies(app.db), customer or "")
    if co and co["rules"]["print"].get("own"):
        cond.update({k: v for k, v in co["rules"]["print"].items() if k != "own"}, company=co["name"])
    return cond


def allowed(cond, paper):
    return cond.get("a4") is not False if paper == "A4" else cond.get("a3") is not False if paper == "A3" else bool(cond.get("other"))


def plan(app, number, drawings, subs, customer=""):
    """Which file prints for each drawing (and its sub-assembly drawings), the files no drawing uses."""
    od, rd = risbe_dir(app, number)
    files = risbe.list_files(rd)
    cond = conditions(app, customer)
    mirror = cond["mirror"]
    suffixes = [x for x in re.split(r"[;,\s]+", cond["mirror_suffix"]) if x] or ["ZR"]
    rows, seen, done = [], {}, set()

    def add(dn, name, sklop, level, parent):
        k = nkey(dn)
        if not k or k in done:
            return
        done.add(k)
        # ZR (mirrored part) is made from the base drawing: print that one, once
        base = risbe.mirror_base(dn, suffixes) if mirror else None
        cand = risbe.files_for(base, files) if base else []
        eff = base if cand else dn
        if not cand:
            cand = risbe.files_for(dn, files)
        ek = nkey(eff)
        if ek in seen:
            if nkey(dn) != ek:
                seen[ek].setdefault("also", []).append(dn)
        else:
            row = {"drawing_no": eff, "name": name or "", "sklop": sklop or "", "level": level, "parent": parent,
                   "files": [str(p.relative_to(rd)) for p in cand], "file": str(cand[0].relative_to(rd)) if cand else ""}
            if eff != dn:
                row["also"] = [dn]
            if cand:
                row.update(risbe.dwg_summary(cand[0]))
            rows.append(row)
            seen[ek] = row
        if subs:
            a = app.repo.artikel_by_drawing(dn)
            full = app.repo.artikel(a["id"]) if a else None
            for ln in (full or {}).get("lines") or []:
                if ln["kind"] == "sub" and ln["child_id"]:
                    ch = app.repo.artikel(ln["child_id"], with_lines=False)
                    if ch:
                        add(ch["drawing_no"], ch["drawing_name"], sklop, level + 1, dn)

    for x in drawings or []:
        add(str((x or {}).get("drawing_no") or "").strip(), (x or {}).get("name"), (x or {}).get("sklop"), 0, "")
    used = {f for r in rows for f in r["files"]}
    extra = sorted(str(p.relative_to(rd)) for p in files if str(p.relative_to(rd)) not in used)
    return {"folder": str(od), "risbe": str(rd), "rows": rows, "extra": extra[:200], "n_files": len(files), "print": cond}


def _file(rd, rel):
    path = (rd / str(rel or "")).resolve()
    if rd.resolve() not in path.parents or path.suffix.lower() not in risbe.EXTS or not path.is_file():
        raise AppError("Datoteka ni v mapi RISBE.")
    return path


def sheets(app, number, rel):
    """The drawn sheets of one file in the order's RISBE folder (converted and cached on first use)."""
    _, rd = risbe_dir(app, number)
    path = _file(rd, rel)
    try:
        return risbe.sheets_cached(path)
    except ValueError as e:
        raise AppError(str(e))
    except Exception as e:  # noqa – one broken drawing must not stop the others
        traceback.print_exc()
        raise AppError(f"Risbe ni bilo mogoče prebrati ({type(e).__name__}).")


def printer_for(app, paper):
    return ((app.repo.company().get("drawings") or {}).get("printers") or {}).get(paper) or ""


def print_items(app, number, paper, items, copies=1):
    """Sheets (file + sheet index) of one format to the printer set for it. -> {"queue", "job", "pages"}"""
    queue = printer_for(app, paper)
    if not queue:
        raise AppError(f"Za format {paper} ni nastavljen tiskalnik (Nastavitve → Tiskanje → Tiskalniki).")
    _, rd = risbe_dir(app, str(number or ""))
    if not items or len(items) > 500:
        raise AppError("Ni listov za tisk.")
    svgs, cache = [], {}
    for it in items:
        rel = str((it or {}).get("file") or "")
        path = _file(rd, rel)
        try:
            sh = cache.get(rel) or risbe.sheets_cached(path)
        except ValueError as e:
            raise AppError(str(e))
        cache[rel] = sh
        k = int((it or {}).get("sheet") or 0)
        if not 0 <= k < len(sh) or sh[k].get("paper") != paper or not sh[k].get("svg"):
            raise AppError(f"List {k + 1} risbe {rel} ni formata {paper}.")
        svgs.append(sh[k]["svg"])
    try:
        copies = max(1, min(20, int(float(copies or 1))))
    except (TypeError, ValueError):
        copies = 1
    try:
        job = printing.print_svgs(svgs, paper, queue, copies, f"{number} {paper}")
    except printing.PrintError as e:
        raise AppError(str(e))
    return {"queue": queue, "job": job, "pages": len(svgs)}


def order_drawings(app, order, subs=True, only=None, with_sheets=False):
    """An order's drawings as the drawings page shows them: for each drawing its file, sheets (format, scale) and
    whether and why it prints. only: drawing numbers to keep (with their sub-assemblies)."""
    sk = {s["id"]: s["name"] for s in order.get("sklopi") or []}
    keep = {nkey(x) for x in only or [] if nkey(x)}
    dr = [{"drawing_no": l["drawing_no"], "name": l.get("name") or "", "sklop": sk.get(l.get("sklop")) or ""}
          for l in order.get("lines") or [] if str(l.get("drawing_no") or "").strip() and (not keep or nkey(l["drawing_no"]) in keep)]
    if not nar_label(order):      # an offer is found by its offer number (as on the drawings page)
        raise AppError("Naročilo nima številke – po njej se najde mapa z risbami.")
    P = plan(app, nar_label(order), dr, subs, order.get("customer") or "")
    cond = P["print"]
    _, rd = risbe_dir(app, nar_label(order))
    for r in P["rows"]:
        if not r["file"]:
            r["status"] = "ni datoteke v RISBE"
            continue
        if not with_sheets:
            r["status"] = "ni Inventor – preskočeno" if cond.get("inventor_only") is not False and r.get("inventor") is False else "datoteka najdena"
            continue
        try:
            sh = risbe.sheets_cached(_file(rd, r["file"]))
        except Exception as e:  # noqa
            r["status"] = f"risbe ni bilo mogoče prebrati ({str(e)[:80] or type(e).__name__})"
            continue
        r["sheets"] = [{"index": i, "paper": s.get("paper"), "orientation": "ležeče" if s["w"] > s["h"] else "pokončno",
                        "scale": s.get("scale"), "inventor": s.get("inventor"), "prints": allowed(cond, s.get("paper"))
                        and not (cond.get("inventor_only") is not False and s.get("inventor") is False)} for i, s in enumerate(sh)]
        if cond.get("inventor_only") is not False and any(s.get("inventor") is False for s in sh):
            r["status"] = "ni Inventor – preskočeno"
        elif not sh:
            r["status"] = "risba nima lista za tisk – preskočeno"
        elif not any(s["prints"] for s in r["sheets"]):
            r["status"] = ", ".join(sorted({s["paper"] for s in r["sheets"]})) + " – preskočeno (Nastavitve)"
        else:
            r["status"] = "za tisk"
    return P
