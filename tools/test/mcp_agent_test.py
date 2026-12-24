"""AI agents (MCP) – 2.19 tools: company profiles, an order's files, reading a file as the import does
(preview_import: from the order's folder or sent as base64), an order's drawings (files, status, formats), and
printing them (print_order_drawings: offered only when an admin allows it; dry run first; formats without a printer
are left for the browser; each print written to the order's history). lp / lpstat are stand-ins (KOS_PRINT_BIN)."""
import base64
import json
import os
import shutil
import stat
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

BIN = Path(tempfile.mkdtemp(prefix="kos_mcp_bin_"))
LOG = BIN / "lp.log"
os.environ["KOS_PRINT_BIN"] = str(BIN)


def script(name, body):
    p = BIN / name
    p.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)


script("lpstat", """case "$1" in
  -e) printf 'KONICA\\nPLOTTER\\n' ;;
  -p) printf 'printer KONICA is idle.  enabled\\nprinter PLOTTER is idle.  enabled\\n' ;;
  -d) printf 'system default destination: KONICA\\n' ;;
esac
""")
script("lp", f"""printf '%s\\n' "$*" >> "{LOG}"
echo "request id is $2-7 (1 file(s))"
""")
if not shutil.which("rsvg-convert"):
    script("rsvg-convert", """out=""; while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift 2;; -f) shift 2;; *) shift;; esac; done
printf '%%PDF-1.4 fake' > "$out"
""")

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import suite, xlsx  # noqa: E402

with suite("Kosovnice – AI agent (MCP): profili, datoteke, uvoz, risbe, tisk", signin=True) as (chk, srv):
    a = srv.client("Admin")

    def rpc(key, msg):
        req = urllib.request.Request(srv.base + "/mcp", data=json.dumps(msg).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, None

    a.put("/api/mcp", {"enabled": True})
    _, t = a.post("/api/mcp/tokens", {"name": "Test AI", "user_id": a.get("/api/users")[1][0]["id"]})
    key = t["token"]

    def tools():
        return [x["name"] for x in rpc(key, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[1]["result"]["tools"]]

    def call(name, args):
        c, r = rpc(key, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": name, "arguments": args}})
        res = (r or {}).get("result") or {}
        txt = (res.get("content") or [{}])[0].get("text", "")
        try:
            return res.get("isError"), json.loads(txt)
        except ValueError:
            return res.get("isError"), txt

    # an order with its folder: a BOM list and two drawings drawn in model space
    try:
        import ezdxf
    except ImportError:
        ezdxf = None
    root = srv.tmp / "NAR"
    od = root / "N26-0777 Stroj"
    rd = od / "RISBE"
    rd.mkdir(parents=True)
    bom = xlsx([["Pos.", "Benennung", "Menge", "Länge"], ["1", "Flachstahl 10x60", "3", "50"], ["2", "Blech 5", "1", ""], ["", "Summe", "", ""]])
    (od / "kosovnica Z-1.xlsx").write_bytes(bom)
    (od / "~$kosovnica Z-1.xlsx").write_bytes(b"lock")
    (od / "opis.txt").write_text("x")
    if ezdxf:
        def model_dxf(path, x1, y1, fmt):
            doc = ezdxf.new("R2000")
            msp = doc.modelspace()
            for p0, p1 in (((0, 0), (x1, 0)), ((x1, 0), (x1, y1)), ((x1, y1), (0, y1)), ((0, y1), (0, 0))):
                msp.add_line(p0, p1)
            msp.add_circle((x1 / 2, y1 / 2), y1 / 5)
            blk = doc.blocks.new("GLAVA")
            blk.add_attdef("FORMAT", (0, 0), dxfattribs={"height": 2.5})
            msp.add_blockref("GLAVA", (x1 * 0.7, 5)).add_auto_attribs({"FORMAT": fmt})
            doc.saveas(path)
        model_dxf(rd / "Z-1.dxf", 2090, 1475, "A3")
        model_dxf(rd / "Z-2_R01.dxf", 1184, 836, "A2")
    _, comp = a.get("/api/company")
    comp["drawings"].update(root=str(root), inventor_only=False, other=True, printers={"A4": "KONICA", "A3": "KONICA", "A2": "", "A1": "PLOTTER", "A0": ""})
    a.put("/api/company", comp)
    a.post("/api/import/companies", {"name": "Firma A", "customer": "Strojna d.o.o.",
                                     "rules": {"skip": ["Summe"], "unit": "cm", "replace": ["Flachstahl = lama", "Blech = PL"],
                                               "print": {"own": True, "a4": True, "a3": True, "other": True, "inventor_only": False, "copies": 2}}})
    code, n = a.post("/api/narocila", {"number": "N26-0777", "name": "Stroj", "customer": "STROJNA d.o.o.",
                                       "lines": [{"drawing_no": "Z-1", "name": "Nosilec", "qty": 1}, {"drawing_no": "Z-2", "name": "Okvir", "qty": 1},
                                                 {"drawing_no": "Z-3", "name": "Brez risbe", "qty": 1}]})
    chk.ok("order made", code == 200, (code, str(n)[:200]))

    chk.head("tools offered")
    names = tools()
    chk.ok("12 tools, all read-only; no printing while it is not allowed", len(names) == 12 and "print_order_drawings" not in names
           and {"list_company_profiles", "list_order_files", "preview_import", "get_order_drawings"} <= set(names), names)
    e, o = call("print_order_drawings", {"order": "N26-0777"})
    chk.ok("print tool called anyway -> refused", e is None or rpc(key, {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
           "params": {"name": "print_order_drawings", "arguments": {"order": "N26-0777"}}})[1].get("error", {}).get("code") == -32602)

    chk.head("company profiles")
    e, o = call("list_company_profiles", {})
    c0 = (o.get("companies") or [{}])[0] if isinstance(o, dict) else {}
    chk.ok("profile with customers, rules and its own print settings", e is False and c0.get("name") == "Firma A" and c0["customers"] == ["Strojna d.o.o."]
           and c0["material_words"] == ["Flachstahl = lama", "Blech = PL"] and c0["length_unit"] == "cm" and c0["print"]["copies"] == 2, o)
    e, o = call("list_company_profiles", {"query": "nobena"})
    chk.ok("filter by words", e is False and o["found"] == 0, o)

    chk.head("order files and reading a file as the import does")
    e, o = call("list_order_files", {"order": "N26-0777"})
    paths = [f["path"] for f in o.get("files", [])] if isinstance(o, dict) else []
    chk.ok("files of the order's folder (Office lock files left out), importable ones marked", e is False and "kosovnica Z-1.xlsx" in paths
           and "~$kosovnica Z-1.xlsx" not in paths and (not ezdxf or "RISBE/Z-1.dxf" in paths)
           and next(f for f in o["files"] if f["path"] == "opis.txt")["can_preview"] is False, o)
    e, o = call("list_order_files", {"order": "N26-0777", "pattern": ".xlsx"})
    chk.ok("pattern", e is False and [f["path"] for f in o["files"]] == ["kosovnica Z-1.xlsx"], o)
    e, o = call("preview_import", {"order": "N26-0777", "file": "kosovnica Z-1.xlsx"})
    chk.ok("BOM from the order's folder: company by the order's customer, its rules", e is False and o["company_profile"] == {"name": "Firma A", "chosen_by": "order customer"}
           and [(x.get("pos"), x.get("name"), x.get("length_mm")) for x in o.get("lines", [])] == [("1", "lama 10x60", 500.0), ("2", "PL 5", None)], o)
    chk.ok("lines carry the recognised material and the status", o["lines"][0]["status"] in ("ok", "ambiguous") and o["lines"][0]["material"]
           and o["lines"][1]["material"]["name"] == "PL 5" and o["by_status"] and "Nothing was saved" in o["note"], o["lines"])
    e, o = call("preview_import", {"filename": "list.xlsx", "content_base64": base64.b64encode(bom).decode(), "company": "none"})
    chk.ok("file sent as base64, no profile: read as written", e is False and o.get("company_profile") is None and len(o["lines"]) == 3
           and o["lines"][0]["name"] == "Flachstahl 10x60", o)
    e, o = call("preview_import", {"filename": "list.xlsx", "content_base64": base64.b64encode(bom).decode(), "company": "Firma"})
    chk.ok("company given by (part of) its name", e is False and o["company_profile"]["chosen_by"] == "given" and len(o["lines"]) == 2, o.get("company_profile"))
    ol = xlsx([["Pos.", "Zeichnungsnr.", "Benennung", "Menge"], ["1", "Z-100", "Halter", "2"]])
    e, o = call("preview_import", {"filename": "o.xlsx", "content_base64": base64.b64encode(ol).decode(), "purpose": "narocilo"})
    chk.ok("an order list: drawing numbers and pieces", e is False and o["lines"][0]["drawing_no"] == "Z-100" and o["lines"][0]["qty"] == 2, o)
    e, o = call("preview_import", {"order": "N26-0777", "file": "../../etc/passwd"})
    chk.ok("a path outside the order's folder refused", e is True and "not in the order's folder" in o, o)
    e, o = call("preview_import", {"order": "N26-0777", "file": "opis.txt"})
    chk.ok("a file type the import does not read refused", e is True and ".txt" in o, o)
    e, o = call("preview_import", {"filename": "x.xlsx", "content_base64": "!!!"})
    chk.ok("broken base64 / not a spreadsheet: a tool error, no crash", e is True, o)
    e, o = call("preview_import", {"company": "Firma A"})
    chk.ok("no file given: says how", e is True and "content_base64" in o, o)
    e, o = call("preview_import", {"filename": "x.xlsx", "content_base64": base64.b64encode(bom).decode(), "company": "Nobena"})
    chk.ok("unknown company refused", e is True and "list_company_profiles" in o, o)

    if ezdxf:
        chk.head("an order's drawings")
        e, o = call("get_order_drawings", {"order": "N26-0777"})
        st = {d["drawing_no"]: (d.get("file"), d.get("status")) for d in o.get("drawings", [])} if isinstance(o, dict) else {}
        chk.ok("files found (Z-2 by its revision file), missing one said", e is False and st == {"Z-1": ("Z-1.dxf", "datoteka najdena"),
               "Z-2": ("Z-2_R01.dxf", "datoteka najdena"), "Z-3": (None, "ni datoteke v RISBE")}, o)
        chk.ok("print settings of the customer's company, printers by format", o["print_settings"]["from"] == "company profile Firma A"
               and o["print_settings"]["copies"] == 2 and o["printers"]["A3"] == "KONICA" and o["printers"]["A2"].startswith("browser"), o["print_settings"])
        e, o = call("get_order_drawings", {"order": "N26-0777", "drawings": ["Z-1"], "sheets": True})
        d = o["drawings"][0] if isinstance(o, dict) and o.get("drawings") else {}
        chk.ok("with sheets: format, orientation, scale; status 'za tisk'", len(o.get("drawings", [])) == 1 and d["status"] == "za tisk"
               and d["sheets"] == [{"index": 0, "paper": "A3", "orientation": "ležeče", "scale": "1:5", "inventor": False, "prints": True}], o)

        chk.head("printing")
        c, st = a.put("/api/mcp", {"print": True})
        chk.ok("admin allows printing", c == 200 and st["print"] is True and "print_order_drawings" in [x["name"] for x in st["tools"]], st)

        a.post("/api/users", {"name": "Delavec", "password": "dd"})
        u = srv.client("Delavec", "dd")
        chk.ok("a user who is no admin can't allow it", u.put("/api/mcp", {"print": True})[0] == 403)
        names = tools()
        chk.ok("13 tools now; the print tool is not read-only", len(names) == 13 and "print_order_drawings" in names
               and next(x for x in rpc(key, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[1]["result"]["tools"]
                        if x["name"] == "print_order_drawings")["annotations"]["readOnlyHint"] is False, names)
        n0 = len(LOG.read_text().splitlines()) if LOG.exists() else 0
        e, o = call("print_order_drawings", {"order": "N26-0777"})
        chk.ok("dry run by default: what would print where, nothing sent", e is False and o["dry_run"] is True
               and o["would_print"] == [{"format": "A3", "sheets": 1, "copies": 2, "drawings": ["Z-1"], "printer": "KONICA", "would_print": True}]
               and (o.get("not_on_a_printer") or [{}])[0].get("format") == "A2" and o.get("skipped_drawings") == [{"drawing_no": "Z-3", "why": "ni datoteke v RISBE"}]
               and (len(LOG.read_text().splitlines()) if LOG.exists() else 0) == n0, o)
        e, o = call("print_order_drawings", {"order": "N26-0777", "dry_run": False, "copies": 1})
        lines = LOG.read_text().splitlines() if LOG.exists() else []
        chk.ok("printed: the A3 sheet to KONICA, 1 copy", e is False and o["printed"][0]["job"] == "KONICA-7" and len(lines) == n0 + 1
               and lines[-1].startswith("-d KONICA -n 1") and "media=A3" in lines[-1], (o, lines[-1:]))
        hist = a.get(f"/api/narocila/{n['id']}")[1].get("history") or []
        chk.ok("written to the order's history", any("AI (MCP) natisnil risbe A3" in h["text"] and "KONICA" in h["text"] for h in hist), hist[:3])
        e, o = call("print_order_drawings", {"order": "N26-0777", "formats": ["A1"], "dry_run": False})
        chk.ok("formats filter: nothing of A1 -> nothing printed", e is False and o.get("printed") == [] and len(LOG.read_text().splitlines()) == n0 + 1, o)
        a.put("/api/mcp", {"print": False})
        chk.ok("print allowance off again: tool gone", "print_order_drawings" not in tools())
