"""Kosovnice as an MCP server (Model Context Protocol): an AI agent – a web model (e.g. Claude Desktop) or a local
one – connects to http://<server>/mcp and uses the tools below.

* Streamable HTTP transport, JSON responses (no server-sent events): POST /mcp with one JSON-RPC message.
* READ tools: the agent can look up artikli, orders, materials, material usage, warnings, how a material name is
  recognised, company profiles, an order's files and drawings (which file prints, format, scale), and read a drawing
  or a list the way the import does (proposed BOM lines – nothing is saved). It can't change anything in Kosovnice,
  and Kosovnice never writes to SAOP.
* One tool acts: print_order_drawings sends an order's drawings to the server's printers. It is offered only when
  an admin allows it (KOSOVNICE → Administracija → AI dostop → »AI sme tiskati risbe«).
* Access: an admin turns MCP on in KOSOVNICE → Administracija and gives a user an access key (Bearer token). The
  agent then works as that user; each call is written to the server log.
"""
import base64
import binascii
import hashlib
import json
import math
import secrets
from pathlib import Path

from . import VERSION, imports, orderdrw, risbe
from .db import now
from .repo import AppError, nar_label, nkey

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

INSTRUCTIONS = """Kosovnice is the bill-of-materials (BOM) program of a Slovenian metalworking shop. Words you will meet:
- artikel: a product with its own BOM ("kosovnica"), usually one technical drawing ("risba", drawing number like
  1651-11-02); artikel_no is the 6-digit item number in the shop's ERP (SAOP). A BOM line is a material, a
  sub-assembly (another artikel, "RISBA"/"podsestav") or free text. "poz." = position on the drawing.
- naročilo: a customer order (number like N26-0654) listing artikli with quantities ("kos" = pieces); lines can
  be grouped in "sklopi" (sections of a machine). Status "osnutek" = draft, "potrjeno" = confirmed (BOMs frozen).
- material: from the shop's material database, with IDENT (code in SAOP), unit mass and a calculation kind:
  A = bars/profiles by length (kg/m), B = sheets by area (kg/m², discs and rings by diameter), C = pieces (kg/piece).
- net ("neto") mass is what ends up in the product; gross ("bruto") adds scrap/cutting loss and is what to buy.
- states of an artikel in an order: ok, preveri (to check: unknown material, missing size, …), nov (no BOM yet),
  manjka (no artikel).
- company profile ("profil podjetja"): how the shop reads the BOM tables of one customer company (its table layouts,
  rows to skip, its words for materials) and how its drawings print. An order's files are in its folder on the
  file server; the drawings in its RISBE subfolder.
All tools only read, except print_order_drawings (offered only when an admin allows it): it prints on the shop's
printers – always say what will print (run it with dry_run first) and ask the user before printing for real.
preview_import reads a file and proposes BOM lines; nothing is saved – the user imports it in Kosovnice.
Sizes are in mm, masses in kg. Answer the user in the language they use (often Slovenian).
Give the "url" of an artikel or order when the user may want to open it."""


def _r(v, d=3):
    if isinstance(v, float):
        return round(v, d) if math.isfinite(v) else None
    return v


KEEP_EMPTY = {"number"}      # an order's number is there even when empty: an offer has none yet (its offer_no says it)


def _clean(d):
    """Drop empty values and round floats: shorter answers for the model."""
    if isinstance(d, dict):
        return {k: _clean(v) for k, v in d.items() if v not in (None, "", {}) or (k in KEEP_EMPTY and v == "")}
    if isinstance(d, list):
        return [_clean(x) for x in d]
    return _r(d)


UNIT = {"A": "kg/m", "B": "kg/m²", "C": "kg/kos"}


def _str(p, k, n=200):
    v = p.get(k)
    return str(v).strip()[:n] if v is not None else ""


def _int(p, k, d, lo, hi):
    try:
        v = int(p.get(k, d))
    except (TypeError, ValueError):
        v = d
    return max(lo, min(hi, v))


# ---------------------------------------------------------------- tools
TOOLS = [
    {"name": "search",
     "title": "Search artikli and orders",
     "description": "Find artikli (by drawing number, drawing name or artikel number) and orders (by order number, "
                    "name or customer) containing all words of `query`. With `material` (e.g. 'PL 15', 'IPE 180'), "
                    "lists the artikli whose BOM uses that material (also inside sub-assemblies) and the orders "
                    "holding them. Newest first.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string", "description": "words to look for; empty = newest"},
         "material": {"type": "string", "description": "material name or IDENT used in the BOM"},
         "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}}}},
    {"name": "get_artikel",
     "title": "Artikel with its BOM",
     "description": "One artikel with its BOM lines (material, IDENT, pieces, sizes, correction), its state and the "
                    "issues to check, mass of one piece, and where it is used (other artikli, orders). Give one of "
                    "id, drawing_no or artikel_no (id is only the artikel's id, never a number). With order (an order's "
                    "id from get_order / list_orders): for a confirmed order (status potrjeno) the artikel as it is frozen "
                    "in that order – the BOM the order's report uses, even if the artikel was changed or deleted since – "
                    "with frozen: true; otherwise today's, with frozen: false. Add line (line_id of the order line from "
                    "get_order, also for its sub-assemblies) to get exactly what that line uses: an artikel in two lines "
                    "may be frozen differently after one line's BOM was taken over anew; without line the newest counts.",
     "inputSchema": {"type": "object", "properties": {
         "id": {"type": "integer"}, "drawing_no": {"type": "string"}, "artikel_no": {"type": "string"},
         "order": {"type": "integer", "description": "id of an order: a confirmed order gives its frozen BOM"},
         "line": {"type": "integer", "description": "with order: line_id of the order line the artikel is in (or under)"}}}},
    {"name": "get_order",
     "title": "Order with its lines",
     "description": "One order (naročilo) with its lines (drawing, artikel, pieces, sklop, state) and sklopi. "
                    "Give id or number (e.g. N26-0654; N26-654 and a whole GNEZDO project name like 'N26-0654 MACHINE' work too); the "
                    "offer number it came from (offer_no, e.g. P-2026-12-16_1) finds it too. An offer not confirmed yet has offer: true and no order number. GNEZDO projects "
                    "may be named after either number.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "integer"}, "number": {"type": "string"}}}},
    {"name": "list_orders",
     "title": "List orders",
     "description": "Orders, newest change first, optionally filtered by words in number/offer number/name/customer "
                    "and by status ('osnutek' = draft, 'potrjeno' = confirmed). Offers (ponudbe: an offer number, no "
                    "order number yet) are left out unless include_offers is true. An order that came from an offer "
                    "has its offer_no.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string"}, "status": {"type": "string", "enum": ["osnutek", "potrjeno"]},
         "include_offers": {"type": "boolean", "default": False},
         "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 30}}}},
    {"name": "material_usage",
     "title": "Material usage (what to buy)",
     "description": "Materials needed for an artikel or an order, summed over all BOM levels: net and gross mass in "
                    "kg and the quantity in the material's unit (m for bars, m² for sheets, pieces), and the stock from "
                    "the SAOP export file when that is set up (stock; stock_free = minus other confirmed orders). `count` = how "
                    "many pieces of the artikel / sets of the order (default 1). For an order, `sklopi` can limit "
                    "it to some sklopi by name. Give artikel (id, drawing number or artikel number) or order (id or "
                    "number).",
     "inputSchema": {"type": "object", "properties": {
         "artikel": {"type": "string", "description": "id, drawing number or artikel number"},
         "order": {"type": "string", "description": "id or order number"},
         "count": {"type": "number", "default": 1},
         "sklopi": {"type": "array", "items": {"type": "string"}}}}},
    {"name": "search_materials",
     "title": "Search the material database",
     "description": "Materials whose name matches the query the way the BOM grid finds them ('pl 5', 'ipe 180', "
                    "'cev 60,3x2,9'): name, IDENT, material grade, unit mass and kind.",
     "inputSchema": {"type": "object", "required": ["query"], "properties": {
         "query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 15}}}},
    {"name": "recognize_material",
     "title": "Recognise a material name",
     "description": "How Kosovnice's import would recognise a material written on a drawing or in a list (e.g. "
                    "'Pločevina S235 t=5', 'FL 50x8'): status ok / ambiguous / unknown, the matched material and "
                    "candidates from the database. Only suggests – nothing is saved.",
     "inputSchema": {"type": "object", "required": ["text"], "properties": {
         "text": {"type": "string", "description": "the name as written (NAZIV)"},
         "material_text": {"type": "string", "description": "the MATERIAL column if separate, e.g. S355"}}}},
    {"name": "list_warnings",
     "title": "Things to check",
     "description": "What needs attention: problems in the material database (duplicate IDENT, missing IDENT, "
                    "not yet in SAOP …), artikli with BOM lines to check, and artikli used in orders that still "
                    "have no BOM.",
     "inputSchema": {"type": "object", "properties": {
         "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50}}}},
]
TOOLS += [
    {"name": "list_company_profiles",
     "title": "Company profiles",
     "description": "The company profiles for imports and printing: company name, the order customers it belongs "
                    "to, its reading rules (rows to skip, end of the list, its words for materials as 'theirs = ours', "
                    "length unit), its own drawing print settings, and how many table layouts it has.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "description": "words in the name or customers"}}}},
    {"name": "list_order_files",
     "title": "Files in an order's folder",
     "description": "Files in the order's folder on the file server (BOM lists, Excel files, drawings in RISBE …), "
                    "as paths to give to preview_import. Give the order (id or number).",
     "inputSchema": {"type": "object", "required": ["order"], "properties": {
         "order": {"type": "string"}, "pattern": {"type": "string", "description": "only names containing this, e.g. '.xlsx' or '1651-11'"},
         "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 200}}}},
    {"name": "preview_import",
     "title": "Read a drawing or list as the import does",
     "description": "Reads a file the way Kosovnice's import does and returns the proposed lines – for a BOM "
                    "(purpose 'artikel'): position, name, material text, pieces, sizes, the recognised material "
                    "(status ok / ambiguous / unknown, with candidates); for an order list (purpose 'narocilo'): "
                    "drawing numbers, names, pieces. Uses the company profile (by the table header, the order's "
                    "customer, or `company`). Nothing is saved. The file: `file` = a path in the order's folder "
                    "(from list_order_files) with `order`, or `content_base64` + `filename` for a file you have "
                    "(xlsx, xls, ods, csv, pdf, dxf, dwg; at most 15 MB).",
     "inputSchema": {"type": "object", "properties": {
         "order": {"type": "string", "description": "id or number of the order whose folder holds the file"},
         "file": {"type": "string", "description": "path in the order's folder, e.g. 'RISBE/1651-11-02.dwg'"},
         "filename": {"type": "string"}, "content_base64": {"type": "string"},
         "purpose": {"type": "string", "enum": ["artikel", "narocilo"], "default": "artikel"},
         "company": {"type": "string", "description": "company profile name; 'none' = no profile; empty = automatic"},
         "customer": {"type": "string", "description": "order customer (picks the company); default: the order's"},
         "limit": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 300}}}},
    {"name": "get_order_drawings",
     "title": "An order's drawings and how they print",
     "description": "For an order's drawings (all, or the given drawing numbers; with sub-assembly drawings): "
                    "the file found in the order's RISBE folder, mirrored parts printed with their base drawing, "
                    "and whether and why each prints. With sheets=true also each sheet's format, orientation and "
                    "scale (slower: drawings are read). Also the print settings in effect (shared or the company's "
                    "of the customer) and which printer each format goes to.",
     "inputSchema": {"type": "object", "required": ["order"], "properties": {
         "order": {"type": "string"}, "drawings": {"type": "array", "items": {"type": "string"}},
         "subs": {"type": "boolean", "default": True}, "sheets": {"type": "boolean", "default": False}}}},
]
PRINT_TOOL = {
    "name": "print_order_drawings",
    "title": "Print an order's drawings",
    "description": "Prints an order's drawings (all, or the given drawing numbers; with sub-assembly drawings) on "
                   "the shop's printers: each format goes to the printer set for it, with the print settings in "
                   "effect. `formats` limits it (e.g. ['A3']), `copies` overrides the copies. Formats without a "
                   "printer are not printed (the user prints them from the browser). ALWAYS call with dry_run=true "
                   "first, tell the user what would print where, and print only when the user agrees.",
    "inputSchema": {"type": "object", "required": ["order"], "properties": {
        "order": {"type": "string"}, "drawings": {"type": "array", "items": {"type": "string"}},
        "formats": {"type": "array", "items": {"type": "string", "enum": ["A4", "A3", "A2", "A1", "A0"]}},
        "copies": {"type": "integer", "minimum": 1, "maximum": 20}, "subs": {"type": "boolean", "default": True},
        "dry_run": {"type": "boolean", "default": True}}},
    "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": True},
}
for _t in TOOLS:
    _t["annotations"] = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
MAX_UPLOAD = 15 * 1024 * 1024


class ToolError(Exception):
    """Shown to the model as a tool result with isError (a wrong id, nothing found …)."""


class _Tools2:
    """Company profiles, an order's files and drawings, reading a file as the import does, printing (mixed into Mcp)."""

    def _order(self, v):
        nid = self._order_id(v)
        return nid, self.repo.narocilo_full(nid)

    def t_list_company_profiles(self, p):
        toks = [nkey(t) for t in _str(p, "query").split() if nkey(t)]
        comp = imports.load_companies(self.app.db)
        n = {}
        for r in self.app.db.q("SELECT company_id FROM import_profiles WHERE company_id IS NOT NULL"):
            n[r["company_id"]] = n.get(r["company_id"], 0) + 1
        out = []
        for c in sorted(comp.values(), key=lambda c: c["name"].upper()):
            if toks and not all(t in nkey(c["name"] + " " + c["customer"]) for t in toks):
                continue
            r = c["rules"]
            out.append({"name": c["name"], "customers": [x.strip() for x in c["customer"].split(";") if x.strip()],
                        "skip_rows_with": r["skip"], "list_ends_at": r["stop"],
                        "material_words": [f"{a} = {b}" for a, b in r["replace"]][:100], "length_unit": r["unit"],
                        "print": ({k: v for k, v in r["print"].items() if k != "own"} if r["print"].get("own") else "shared settings"),
                        "table_layouts": n.get(c["id"], 0), "updated": (c.get("updated") or "")})
        return {"found": len(out), "companies": out}

    def _folder(self, order):
        if not nar_label(order):     # an offer: by its offer number, as the drawings page looks for it
            raise ToolError("The order has no number – its folder is found by the number.")
        root = (self.repo.company().get("drawings") or {}).get("root") or ""
        od = risbe.order_folder(root, nar_label(order)) if root and Path(root).is_dir() else None
        if not od:
            orderdrw.risbe_dir(self.app, nar_label(order))   # the reason, as the drawings page says it
            raise ToolError(f"No folder for order {nar_label(order)}.")
        return od

    def t_list_order_files(self, p):
        nid, n = self._order(_str(p, "order"))
        od = self._folder(n)
        pat, lim = _str(p, "pattern").lower(), _int(p, "limit", 200, 1, 500)
        files = []
        for f in sorted(od.rglob("*")):
            if len(files) >= 5000:
                break
            if f.is_file() and not any(x.startswith(".") or x.startswith("~$") for x in f.relative_to(od).parts):
                rel = f.relative_to(od).as_posix()
                if not pat or pat in rel.lower():
                    files.append(rel)
        return {"order": nar_label(n), "folder": str(od), "found": len(files),
                "files": [{"path": f, "can_preview": Path(f).suffix.lower() in IMPORT_EXT} for f in files[:lim]]}

    def t_preview_import(self, p):
        purpose = _str(p, "purpose") or "artikel"
        if purpose not in ("artikel", "narocilo"):
            raise ToolError("purpose is 'artikel' (a BOM) or 'narocilo' (an order list).")
        cust = _str(p, "customer")
        if _str(p, "file"):
            nid, n = self._order(_str(p, "order"))
            od = self._folder(n)
            path = (od / _str(p, "file", 400)).resolve()
            if od.resolve() not in path.parents or not path.is_file():
                raise ToolError("The file is not in the order's folder (see list_order_files).")
            if path.stat().st_size > MAX_UPLOAD:
                raise ToolError("The file is larger than 15 MB.")
            fname, data = path.name, path.read_bytes()
            cust = cust or n.get("customer") or ""
        elif p.get("content_base64"):
            fname = _str(p, "filename") or "uvoz.xlsx"
            try:
                data = base64.b64decode(str(p["content_base64"]), validate=False)
            except (binascii.Error, ValueError):
                raise ToolError("content_base64 is not base64.")
            if len(data) > MAX_UPLOAD:
                raise ToolError("The file is larger than 15 MB.")
            if p.get("order") and not cust:
                cust = self._order(_str(p, "order"))[1].get("customer") or ""
        else:
            raise ToolError("Give the file: `file` with `order`, or `content_base64` with `filename`.")
        if Path(fname).suffix.lower() not in IMPORT_EXT:
            raise ToolError(f"Kosovnice does not import {Path(fname).suffix or 'this'} files ({', '.join(sorted(IMPORT_EXT))}).")
        co = _str(p, "company")
        if co.lower() in ("none", "brez", "0"):
            cid = 0
        elif co:
            comp = imports.load_companies(self.app.db)
            hit = [c for c in comp.values() if nkey(c["name"]) == nkey(co)] or [c for c in comp.values() if nkey(co) in nkey(c["name"])]
            if not hit:
                raise ToolError(f"No company profile '{co}' (see list_company_profiles).")
            cid = hit[0]["id"]
        else:
            cid = None
        try:
            prev = imports.preview(self.app.db, self.repo, self.app.matcher, fname, data, purpose=purpose, company=cid, customer=cust)
        except ValueError as e:
            raise ToolError(str(e))
        lim = _int(p, "limit", 300, 1, 1000)
        lines = [_line(l, purpose) for l in prev.get("lines") or []]
        heads = prev.get("headers") or []
        st = {}
        for l in lines:
            st[l.get("status") or "-"] = st.get(l.get("status") or "-", 0) + 1
        co_used = prev.get("company") or None
        return {"file": fname, "kind": prev.get("kind"), "sheet": prev.get("sheet"), "sheets": prev.get("sheets"),
                "title_block": prev.get("title") or None,
                "company_profile": {"name": co_used["name"], "chosen_by": {"glava": "table header", "podobna glava": "similar table header",
                                                                         "kupec": "order customer", "dokument": "name in the document's letterhead", "izbrano": "given"}.get(co_used["reason"], co_used["reason"])}
                if co_used else None,
                "columns": {str(heads[int(k)]) if int(k) < len(heads) else k: v for k, v in (prev.get("mapping") or {}).items()} or None,
                "customer_order": {k: v for k, v in {"customer_order_number": (prev.get("order") or {}).get("ref"),
                                                     "due_date": (prev.get("order") or {}).get("due_date"),
                                                     "customer": (prev.get("order") or {}).get("customer")}.items() if v} or None,
                "warnings": prev.get("warnings") or None, "lines_found": len(lines), "by_status": st or None,
                "lines": lines[:lim], "note": "Nothing was saved. The user imports the file in Kosovnice (UVOZ)."}

    def t_get_order_drawings(self, p):
        nid, n = self._order(_str(p, "order"))
        only = [str(x) for x in p.get("drawings") or [] if str(x).strip()] if isinstance(p.get("drawings"), list) else None
        P = orderdrw.order_drawings(self.app, n, p.get("subs", True) is not False, only, bool(p.get("sheets")))
        cond = P["print"]
        prn = (self.repo.company().get("drawings") or {}).get("printers") or {}
        return {"order": nar_label(n), "customer": n.get("customer"), "folder": P["risbe"], "files_in_risbe": P["n_files"],
                "print_settings": {"from": f"company profile {cond['company']}" if cond.get("company") else "shared settings",
                                   "formats": [k for k in ("A4", "A3") if cond.get(k.lower()) is not False] + (["A2", "A1", "A0"] if cond.get("other") else []),
                                   "inventor_only": cond.get("inventor_only") is not False, "copies": cond.get("copies"),
                                   "mirrored_suffix": cond.get("mirror_suffix") if cond.get("mirror") else None},
                "printers": {k: v or "browser (no printer on the server)" for k, v in prn.items()},
                "drawings": [{"drawing_no": r["drawing_no"], "name": r.get("name") or None, "sklop": r.get("sklop") or None,
                              "sub_of": r.get("parent") or None, "file": r.get("file") or None,
                              "other_files": r["files"][1:] or None, "also_for": r.get("also"), "status": r.get("status"),
                              "sheets": r.get("sheets")} for r in P["rows"]],
                "files_no_drawing_uses": P["extra"][:100] or None}

    def t_print_order_drawings(self, p):
        if not self.print_allowed():
            raise ToolError("Printing by AI is not allowed (KOSOVNICE → Administracija → AI dostop).")
        nid, n = self._order(_str(p, "order"))
        only = [str(x) for x in p.get("drawings") or [] if str(x).strip()] if isinstance(p.get("drawings"), list) else None
        fmts = {str(x).upper() for x in p.get("formats") or []} if isinstance(p.get("formats"), list) else set()
        P = orderdrw.order_drawings(self.app, n, p.get("subs", True) is not False, only, True)
        cond = P["print"]
        copies = _int(p, "copies", int(cond.get("copies") or 1), 1, 20)
        groups, skipped = {}, []
        for r in P["rows"]:
            if r.get("status") != "za tisk":
                skipped.append({"drawing_no": r["drawing_no"], "why": r.get("status")})
                continue
            for s in r.get("sheets") or []:
                if not s["prints"]:
                    continue
                if fmts and s["paper"] not in fmts:
                    continue
                groups.setdefault(s["paper"], []).append({"file": r["file"], "sheet": s["index"], "drawing_no": r["drawing_no"]})
        jobs, browser = [], []
        for paper, items in sorted(groups.items()):
            q = orderdrw.printer_for(self.app, paper)
            entry = {"format": paper, "sheets": len(items), "copies": copies, "drawings": sorted({i["drawing_no"] for i in items})}
            if not q:
                browser.append(dict(entry, why="no printer set for this format – print it from the browser"))
                continue
            entry["printer"] = q
            if p.get("dry_run", True) is not False:
                entry["would_print"] = True
            else:
                r = orderdrw.print_items(self.app, nar_label(n), paper, [{"file": i["file"], "sheet": i["sheet"]} for i in items], copies)
                entry["job"] = r["job"]
                self.repo.log("narocilo", nid, (self.user or {}).get("name") or "AI",
                              f"AI (MCP) natisnil risbe {paper}: {len(items)} listov × {copies} → {q}")
                self.app.db.commit()
            jobs.append(entry)
        return {"order": nar_label(n), "dry_run": p.get("dry_run", True) is not False, "printed" if p.get("dry_run", True) is False else "would_print": jobs,
                "not_on_a_printer": browser or None, "skipped_drawings": skipped or None,
                "print_settings_from": f"company profile {cond['company']}" if cond.get("company") else "shared settings"}


class Mcp(_Tools2):
    def __init__(self, app):
        self.app = app

    @property
    def repo(self):
        return self.app.repo

    # ------------------------------------------------------------ access keys
    def enabled(self):
        return self.app.signin and self.repo.setting("mcp_enabled", "0") == "1"

    def set_enabled(self, on, who):
        self.repo.set_setting("mcp_enabled", "1" if on else "0")
        self.repo.log("mcp", 0, who, "MCP " + ("vklopljen" if on else "izklopljen"))
        self.app.db.commit()

    def print_allowed(self):
        return self.repo.setting("mcp_print", "0") == "1"

    def set_print(self, on, who):
        self.repo.set_setting("mcp_print", "1" if on else "0")
        self.repo.log("mcp", 0, who, "AI " + ("sme tiskati risbe" if on else "ne sme več tiskati risb"))
        self.app.db.commit()

    def tools(self):
        return TOOLS + ([PRINT_TOOL] if self.print_allowed() else [])

    @staticmethod
    def _hash(token):
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def tokens(self):
        rows = self.app.db.q("""SELECT t.id, t.name, t.user_id, t.prefix, t.created, t.created_by, t.last_used,
                                       u.name AS user_name
                                FROM mcp_tokens t LEFT JOIN users u ON u.id = t.user_id ORDER BY t.id""")
        return rows

    def add_token(self, name, user_id, who):
        name = str(name or "").strip()[:60] or "AI"
        if not self.app.users.get(user_id):
            raise AppError("Uporabnik ne obstaja.")
        token = "kos_" + secrets.token_urlsafe(32)
        with self.app.db.transaction():
            tid = self.app.db.insert("mcp_tokens", {"name": name, "user_id": user_id, "token_hash": self._hash(token),
                                                    "prefix": token[:9], "created": now(), "created_by": who,
                                                    "last_used": ""})
            self.repo.log("mcp", tid, who, f"nov ključ MCP »{name}« za {self.app.users.get(user_id)['name']}")
        return token, tid

    def remove_token(self, tid, who):
        with self.app.db.transaction():
            r = self.app.db.one("SELECT name FROM mcp_tokens WHERE id=?", (tid,))
            if not r:
                raise AppError("Ključ ne obstaja.")
            self.app.db.exec("DELETE FROM mcp_tokens WHERE id=?", (tid,))
            self.repo.log("mcp", tid, who, f"ključ MCP »{r['name']}« preklican")

    def user_for(self, auth_header):
        """The user an 'Authorization: Bearer kos_…' header belongs to, or None."""
        h = str(auth_header or "")
        if not h.lower().startswith("bearer "):
            return None
        token = h[7:].strip()
        if not token.startswith("kos_") or len(token) > 100:
            return None
        r = self.app.db.one("SELECT id, user_id FROM mcp_tokens WHERE token_hash=?", (self._hash(token),))
        u = self.app.users.get(r["user_id"]) if r else None
        if not u:
            return None
        try:
            self.app.db.exec("UPDATE mcp_tokens SET last_used=? WHERE id=?", (now()[:16], r["id"]))
            self.app.db.commit()
        except Exception:  # noqa – a busy database must not refuse the call
            pass
        return u

    # ------------------------------------------------------------ JSON-RPC
    def handle(self, msg, user, base_url):
        """One JSON-RPC message → the response (a dict), or None for a notification."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method", ""), str):
            return _err(None, -32600, "Invalid Request")
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if "id" not in msg:                     # a notification (notifications/initialized …): no answer
            return None
        if not isinstance(params, dict):
            return _err(mid, -32602, "params must be an object")
        if method == "initialize":
            want = str(params.get("protocolVersion") or "")
            return _ok(mid, {"protocolVersion": want if want in PROTOCOLS else PROTOCOLS[0],
                             "capabilities": {"tools": {"listChanged": False}},
                             "serverInfo": {"name": "kosovnice", "title": "Kosovnice", "version": VERSION},
                             "instructions": INSTRUCTIONS})
        if method == "ping":
            return _ok(mid, {})
        if method == "tools/list":
            return _ok(mid, {"tools": self.tools()})
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            fn = getattr(self, "t_" + str(name), None) if any(t["name"] == name for t in self.tools()) else None
            if not fn:
                return _err(mid, -32602, f"Unknown tool: {name}")
            if not isinstance(args, dict):
                return _err(mid, -32602, "arguments must be an object")
            self.base = base_url
            self.user = user
            try:
                out = _clean(fn(args))
                return _ok(mid, {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
                                 "isError": False})
            except (ToolError, AppError) as e:
                return _ok(mid, {"content": [{"type": "text", "text": str(e)}], "isError": True})
        if method in ("resources/list", "prompts/list", "resources/templates/list"):
            return _ok(mid, {method.split("/")[0] if method != "resources/templates/list" else "resourceTemplates": []})
        return _err(mid, -32601, f"Method not found: {method}")

    # ------------------------------------------------------------ helpers
    def _url(self, kind, i):
        return f"{self.base}/#/{kind}/{i}"

    def _artikel_id(self, v):
        v = str(v if v is not None else "").strip()
        if not v:
            raise ToolError("Give an artikel: id, drawing number or artikel number.")
        a = (self.repo.artikel_by_drawing(v) or (self.repo.artikel_by_no(v) if v.isdigit() and len(v) == 6 else None)
             or (self.repo.artikel(int(v), with_lines=False) if v.isdigit() and int(v) < 2 ** 53 else None))
        if not a:
            raise ToolError(f"No artikel '{v}' (looked for id, drawing number and artikel number).")
        return a["id"]

    @staticmethod
    def _as_id(v):
        """An id as an app gives it: an integer (or only digits), else None. Never a number of something."""
        if isinstance(v, bool):
            return None
        if isinstance(v, int):
            return v if 0 < v < 2 ** 53 else None
        if isinstance(v, str) and v.strip().isdigit() and 0 < int(v.strip()) < 2 ** 53:
            return int(v.strip())
        return None

    def _artikel_by_id(self, v):
        i = self._as_id(v)
        if i is None or not self.repo.artikel(i, with_lines=False):
            raise ToolError(f"No artikel with the id {v!r}.")
        return i

    def _order_ref(self, v):
        """get_artikel's order: an order's id (an order number also works). Anything else: None, no error."""
        i = self._as_id(v)
        if i is not None:
            return i if self.repo.narocilo(i) else None
        if isinstance(v, str) and v.strip():
            hit = self.repo.narocilo_by_no(v.strip()[:120])
            return hit["id"] if hit else None
        return None

    def _order_id(self, v):
        v = str(v if v is not None else "").strip()
        if not v:
            raise ToolError("Give an order: id or number.")
        hit = self.repo.narocilo_by_no(v)      # order number, then offer number
        if hit:
            return hit["id"]
        if v.isdigit() and int(v) < 2 ** 53 and self.repo.narocilo(int(v)):
            return int(v)
        raise ToolError(f"No order '{v}'.")

    def _mat(self, m):
        return {"id": m["id"], "name": m["name"], "ident": m.get("ident"), "mat": m.get("mat_short") or m.get("grade"),
                "unit_mass": m.get("unit_mass"), "unit": UNIT.get(m.get("calc"), ""), "kind": m.get("calc"),
                "category": m.get("category"), "inactive": True if m.get("active") == 0 else None,
                "not_in_saop_yet": True if m.get("sap_pending") else None}

    # ------------------------------------------------------------ tools
    def t_search(self, p):
        q, mat, lim = _str(p, "query"), _str(p, "material"), _int(p, "limit", 20, 1, 100)
        if mat:
            r = self.repo.advanced_search({"material": mat}, limit=1000)
            toks = [nkey(t) for t in q.split() if nkey(t)]
            arts = [a for a in r["artikli"] if all(t in nkey(f"{a['artikel_no']} {a['drawing_no']} {a['drawing_name']}") for t in toks)]
            nars = [n for n in r["narocila"] if all(t in nkey(f"{n['number']} {n.get('offer_no') or ''} {n['name']} {n['customer']}") for t in toks)] if toks else r["narocila"]
        else:
            arts, nars = self.repo.search_artikli(q, 1000), self.repo.search_narocila(q)
        return {
            "artikli_found": len(arts),
            "artikli": [{"id": a["id"], "drawing_no": a["drawing_no"], "name": a["drawing_name"], "artikel_no": a["artikel_no"],
                         "bom_lines": a.get("n_lines"), "lines_to_check": a.get("n_flags") or None, "in_orders": a.get("n_orders"),
                         "updated": (a.get("updated") or ""), "by": a.get("author"), "url": self._url("artikel", a["id"])}
                        for a in arts[:lim]],
            "orders_found": len(nars),
            "orders": [{"id": n["id"], "number": n["number"], "offer_no": n.get("offer_no") or "", "offer": bool(n.get("offer")),
                        "name": n["name"], "customer": n["customer"], "customer_ref": n.get("customer_ref") or "", "due_date": n.get("due_date") or "", "status": n["status"],
                        "lines": n.get("n_lines"), "with_material_in": n.get("hits"), "updated": (n.get("updated") or ""),
                        "url": self._url("narocilo", n["id"])} for n in nars[:lim]],
        }

    def _bom_rows(self, lines, mat_of, child_of):
        rows = []
        for l in lines:
            m = mat_of(l) or {}
            kind = "sub-assembly" if l["kind"] == "sub" else ("material" if l.get("material_id") else "text")
            row = {"pos": l["pos"], "type": kind, "qty": l["qty"], "note": l.get("note"), "to_check": l.get("flag") or None}
            if kind == "sub-assembly":
                ch = child_of(l["child_id"]) or {}
                row.update(drawing_no=ch.get("drawing_no"), name=ch.get("drawing_name"), artikel_no=ch.get("artikel_no"),
                           artikel_id=l["child_id"])
            else:
                row.update(name=m.get("name") or l.get("naziv"), mat=l.get("mat_text") or m.get("mat_short"),
                           ident=m.get("ident"), unit_mass=m.get("unit_mass") if m else l.get("unit_mass"),
                           kind=m.get("calc") if m else l.get("calc"))
                if l.get("d_out"):
                    # a tube or round bar has a length as well; a disc or ring (by area) has none
                    row.update(diameter_mm=l["d_out"], inner_diameter_mm=l.get("d_in"))
                    if l.get("length"):
                        row.update(length_mm=l["length"])
                else:
                    row.update(length_mm=l.get("length"), width_mm=l.get("width"))
                row.update(correction=l.get("corr"), correction_formula=l.get("corr_expr"))
            rows.append(row)
        return rows

    @staticmethod
    def _used_in(a):
        return {"used_in_artikli": [{"id": u["id"], "drawing_no": u["drawing_no"], "name": u.get("drawing_name")} for u in a.get("used_in_art") or []][:50],
                "used_in_orders": [{"id": u["id"], "number": u["number"] or "", "offer_no": u.get("offer_no") or "", "offer": bool(u.get("offer")),
                                    "name": u.get("name") or "", "status": u.get("status"), "pieces": u.get("qty")} for u in a.get("used_in_nar") or []][:50]}

    def t_get_artikel(self, p):
        by_id = p.get("id") is not None
        key = "" if by_id else (_str(p, "drawing_no", 120) or _str(p, "artikel_no", 120))
        nid = self._order_ref(p.get("order")) if p.get("order") not in (None, "") else None
        live = None
        if by_id:
            i = self._as_id(p["id"])
            live = i if i is not None and self.repo.artikel(i, with_lines=False) else None
        elif key:
            try:
                live = self._artikel_id(key)
            except ToolError:
                live = None
        if nid:
            # a confirmed order: the artikel as frozen in it (also one renamed or deleted since)
            lid = self._as_id(p.get("line"))
            if by_id:
                fz = self.repo.frozen_artikel(nid, aid=self._as_id(p["id"]), line_id=lid) if self._as_id(p["id"]) is not None else None
            elif live is not None:
                fz = self.repo.frozen_artikel(nid, aid=live, line_id=lid)
            else:
                fz = self.repo.frozen_artikel(nid, drawing_no=_str(p, "drawing_no", 120), artikel_no=_str(p, "artikel_no", 120), line_id=lid)
            if fz:
                return self._frozen_answer(fz, live)
        aid = self._artikel_by_id(p["id"]) if by_id else self._artikel_id(key)
        a = self.repo.artikel_full(aid)
        st, rep = self.repo._art_state(aid)
        one = self.repo.report_artikel(aid, 1)
        out = {"id": aid, "drawing_no": a["drawing_no"], "name": a["drawing_name"], "artikel_no": a["artikel_no"],
               "state": st, "issues": rep["issues"][:30], "net_kg_per_piece": one["net"], "gross_kg_per_piece": one["gross"],
               "created": (a.get("created") or "")[:16], "created_by": a.get("created_by"),
               "updated": (a.get("updated") or ""), "updated_by": a.get("author"),
               "lines": self._bom_rows(a["lines"], lambda l: l.get("material"),
                                       lambda cid: self.repo.artikel(cid, with_lines=False)),
               **self._used_in(a),
               "url": self._url("artikel", aid)}
        if p.get("order") not in (None, ""):
            out["frozen"] = False      # asked for an order, but it is not confirmed (or the artikel is not in it): today's
        return out

    def _frozen_answer(self, fz, live):
        a, arts, mats, rep, n = fz["artikel"], fz["arts"], fz["mats"], fz["report"], fz["order"]
        now_a = self.repo.artikel_full(live) if live is not None else None
        return {"id": a["id"], "drawing_no": a.get("drawing_no"), "name": a.get("drawing_name"), "artikel_no": a.get("artikel_no"),
                "state": fz["state"], "issues": rep["issues"][:30], "net_kg_per_piece": rep["net"], "gross_kg_per_piece": rep["gross"],
                "created": (a.get("created") or "")[:16], "created_by": a.get("created_by"),
                "updated": (a.get("updated") or ""), "updated_by": a.get("author"),
                "lines": self._bom_rows(a.get("lines") or [], lambda l: mats.get(l.get("material_id")) if l.get("material_id") else None,
                                        lambda cid: arts.get(int(cid)) if cid is not None else None),
                "frozen": True,
                "frozen_in_order": {"id": n["id"], "number": n.get("number") or "", "offer_no": n.get("offer_no") or ""},
                "frozen_at": (fz.get("frozen_at") or "")[:16] or None,
                # today: changed since, or deleted (then still given, from the order)
                "changed_since": bool(now_a) and (now_a.get("updated") or "") != (a.get("updated") or ""),
                "deleted_since": now_a is None or None,
                **(self._used_in(now_a) if now_a else {"used_in_artikli": [], "used_in_orders": []}),
                "url": self._url("artikel", a["id"]) if now_a else self._url("narocilo", n["id"])}

    def t_get_order(self, p):
        if p.get("id") is not None:     # an id is only an id, never an order number with the same digits
            nid = self._as_id(p["id"])
            if nid is None or not self.repo.narocilo(nid):
                raise ToolError(f"No order with the id {p['id']!r}.")
        else:
            nid = self._order_id(p.get("number"))
        n = self.repo.narocilo_full(nid)
        sk = {s["id"]: s["name"] for s in n.get("sklopi") or []}
        return {"id": nid, "number": n["number"], "offer_no": n.get("offer_no") or "", "offer": bool(n.get("offer")),
                "name": n["name"], "customer": n["customer"], "customer_ref": n.get("customer_ref") or "", "due_date": n.get("due_date") or "", "status": n["status"],
                "confirmed": (n.get("confirmed_at") or "")[:16] or None, "confirmed_by": n.get("confirmed_by"),
                "created": (n.get("created") or "")[:16], "created_by": n.get("created_by"),
                "updated": (n.get("updated") or ""), "updated_by": n.get("author"), "note": n.get("note"),
                "sklopi": [s["name"] for s in n.get("sklopi") or []],
                "lines_with_bom": n.get("done"),
                "lines": [{"line_id": l["id"], "pos": l["pos"], "drawing_no": l["drawing_no"], "name": l["name"], "artikel_no": l["artikel_no"],
                           "artikel_id": l["artikel_id"], "qty": l["qty"], "sklop": sk.get(l.get("sklop")),
                           "state": l.get("state"), "net_kg_per_piece": l.get("net"), "note": l.get("note")} for l in n["lines"]],
                "url": self._url("narocilo", nid)}

    def t_list_orders(self, p):
        st = _str(p, "status")
        if st and st not in ("osnutek", "potrjeno"):
            raise ToolError("status is 'osnutek' or 'potrjeno'.")
        rows = self.repo.search_narocila(_str(p, "query"), st, "" if p.get("include_offers") is True else "narocila")
        lim = _int(p, "limit", 30, 1, 200)
        return {"found": len(rows), "orders": [{"id": n["id"], "number": n["number"], "offer_no": n.get("offer_no") or "",
                                               "offer": bool(n.get("offer")), "name": n["name"], "customer": n["customer"],
                                               "status": n["status"], "lines": n["n_lines"], "updated": (n["updated"] or ""),
                                               "by": n["author"], "url": self._url("narocilo", n["id"])} for n in rows[:lim]]}

    def t_material_usage(self, p):
        try:
            count = float(p.get("count", 1) or 1)
        except (TypeError, ValueError):
            raise ToolError("count must be a number.")
        if not (0 < count <= 1e6):
            raise ToolError("count must be between 0 and 1000000.")
        if p.get("order") not in (None, ""):
            nid = self._order_id(p.get("order"))
            n = self.repo.narocilo(nid)
            want = {nkey(s) for s in (p.get("sklopi") or []) if isinstance(s, str) and nkey(s)}
            sel = None
            if want:
                sel = [s["id"] for s in self.repo._sklopi_of(n) if nkey(s["name"]) in want]
                if not sel:
                    raise ToolError("None of these sklopi is in the order: " + ", ".join(p.get("sklopi")))
            rep = self.repo.report_narocilo(nid, count, sel)
            what = {"order": nar_label(n), "sklopi": rep.get("sklopi"), "url": self._url("narocilo", nid)}
        elif p.get("artikel") not in (None, ""):
            aid = self._artikel_id(p.get("artikel"))
            rep = self.repo.report_artikel(aid, count)
            what = {"artikel": rep["root"]["drawing_no"], "name": rep["root"]["drawing_name"], "url": self._url("artikel", aid)}
        else:
            raise ToolError("Give artikel or order.")
        unit = {"A": "m", "B": "m²", "C": "kos"}
        self.app.stock.annotate(rep, exclude_order=nid if p.get("order") not in (None, "") else None)
        st = rep.get("stock")
        return dict(what, count=count, net_kg=rep["net"], gross_kg=rep["gross"], issues=rep["issues"][:30],
                    stock_file_time=(st or {}).get("file_time"), stock_is_old=(st or {}).get("stale"),
                    stock_minus_other_confirmed_orders=(st or {}).get("subtract_other"),
                    materials=[{"name": m["name"], "mat": m.get("mat"), "ident": m.get("ident"), "net_kg": m["net"],
                                "gross_kg": m["gross"], "net_qty": m.get("net_qty"), "gross_qty": m.get("gross_qty"),
                                "unit": unit.get(m.get("calc"), m.get("unit")), "stock": m.get("stock"),
                                "stock_free": m.get("stock_free"), "stock_note": m.get("stock_note")} for m in rep["materials"]])

    def t_search_materials(self, p):
        q = _str(p, "query")
        if not q:
            raise ToolError("query is empty.")
        return {"materials": [self._mat(m) for m in self.app.matcher.search(q, limit=_int(p, "limit", 15, 1, 100))]}

    def t_recognize_material(self, p):
        text = _str(p, "text", 300)
        if not text:
            raise ToolError("text is empty.")
        m, status, cands, info = self.app.matcher.match_row(text, _str(p, "material_text", 100))
        return {"status": status, "read_as": info.get("target"), "shape": info.get("shape"), "group": info.get("group"),
                "notice": info.get("notice"), "match": self._mat(m) if m and status != "unknown" else None,
                "candidates": [self._mat(c) for c in cands[:8]] if status != "ok" else None}

    def t_list_warnings(self, p):
        lim = _int(p, "limit", 50, 1, 200)
        probs = self.repo.problems()
        att = self.repo.artikli_attention()
        return {"material_problems_found": len(probs),
                "material_problems": [{"what": x["title"], "detail": x.get("detail"), "severity": x.get("severity")} for x in probs[:lim]],
                "artikli_with_lines_to_check_found": att["flagged_total"],
                "artikli_with_lines_to_check": [{"id": a["id"], "drawing_no": a["drawing_no"], "name": a["drawing_name"],
                                                 "lines_to_check": a["n_flags"], "url": self._url("artikel", a["id"])} for a in att["flagged"][:lim]],
                "artikli_in_orders_without_bom_found": att["empty_total"],
                "artikli_in_orders_without_bom": [{"id": a["id"], "drawing_no": a["drawing_no"], "name": a["drawing_name"], "orders": a.get("orders"),
                                                   "url": self._url("artikel", a["id"])} for a in att["empty"][:lim]],
                # only in offers (PONUDBE, not confirmed – many are never won): apart, so they don't read as order work
                "artikli_only_in_offers_without_bom_found": att.get("in_offers_total", 0),
                "artikli_only_in_offers_without_bom": [{"id": a["id"], "drawing_no": a["drawing_no"], "name": a["drawing_name"], "offers": a.get("offers"),
                                                        "url": self._url("artikel", a["id"])} for a in att.get("in_offers", [])[:lim]]}


IMPORT_EXT = {".xlsx", ".xlsm", ".xls", ".ods", ".csv", ".pdf", ".dxf", ".dwg"}


def _line(l, purpose):
    m = l.get("material") or {}
    out = {"pos": l.get("pos")}
    if purpose == "narocilo":
        out.update(drawing_no=l.get("drawing_no"), name=l.get("name"), artikel_no=l.get("artikel_no"), qty=l.get("qty"), note=l.get("note"))
    else:
        out.update(name=l.get("naziv_raw"), material_text=l.get("mat_raw") or None, qty=l.get("qty"),
                   length_mm=l.get("length"), width_mm=l.get("width"), diameter_mm=l.get("d_out") or None,
                   inner_diameter_mm=l.get("d_in") or None, note=l.get("note") or None, status=l.get("status"),
                   material={"name": m.get("name"), "ident": m.get("ident"), "grade": m.get("mat_short") or m.get("grade")} if m else None,
                   candidates=[c.get("name") for c in (l.get("candidates") or [])[:4]] or None)
    return out


def _ok(mid, result):
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _err(mid, code, msg):
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": msg}}
