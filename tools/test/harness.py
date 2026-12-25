"""Shared pieces for the Kosovnice test suites: a throw-away server, a checker that collects PASS / FAIL,
builders for import files (Excel, CSV, PDF, DXF, old KOSOVNICA) and an independent mass calculator.

Every suite: python tools/test/<suite>.py  – starts its own server on a free port with an empty database in a
temporary folder, prints PASS / FAIL per check and ends with "N passed, M failed" (exit code 0 = all passed).
tools/test/run_all.py runs all suites and writes a report.
"""
import csv
import io
import math
import subprocess
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import api_test as T  # noqa: E402  (Client, start_server)

Client = T.Client


# ------------------------------------------------------------------ checks
class Checks:
    def __init__(self):
        self.results, self.section = [], ""

    def head(self, title):
        self.section = title
        print(f"\n== {title}")

    def ok(self, name, cond, detail=""):
        cond = bool(cond)
        self.results.append((cond, f"{self.section}: {name}" if self.section else name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"\n       -> {str(detail)[:600]}"))
        return cond

    def near(self, name, got, want, tol=1e-6):
        good = got is not None and want is not None and abs(float(got) - float(want)) <= tol * max(1.0, abs(float(want)))
        return self.ok(name, good, f"got {got!r}, want {want!r}")

    def guard(self, name, fn, *a, **k):
        """Run a block of checks; an exception in the test itself is one FAIL, the suite goes on."""
        try:
            return fn(*a, **k)
        except Exception as e:  # noqa
            traceback.print_exc()
            self.ok(f"{name} – finished without an exception", False, repr(e))

    def summary(self, server_log=None):
        if server_log is not None:
            log = Path(server_log).read_text(encoding="utf-8", errors="replace") if Path(server_log).exists() else ""
            self.ok("server log has no Python traceback", "Traceback" not in log, tracebacks(log) or log[-1500:])
        bad = [r for r in self.results if not r[0]]
        print(f"\n{len(self.results) - len(bad)} passed, {len(bad)} failed")
        for _, n, d in bad:
            print(f"  FAILED: {n}  {str(d)[:300]}")
        return 1 if bad else 0


def tracebacks(log, limit=3):
    """The Python tracebacks in a server log (without the request lines around them), at most `limit`, so a
    failure shows where the server broke and not the last thousand GET lines."""
    out, cur = [], None
    for line in log.splitlines():
        if line.startswith("Traceback"):
            cur = [line]
        elif cur is not None:
            cur.append(line)
            if not line.startswith((" ", "\t")):      # the exception line ends a traceback
                out.append("\n".join(cur))
                cur = None
                if len(out) >= limit:
                    break
    return "\n---\n".join(out)


# ------------------------------------------------------------------ server
class Server:
    """with Server() as s: s.base, s.client('Ana'), s.restart(), s.log"""

    def __init__(self, signin=False, tmp=None):
        self.signin = signin
        self.tmp = Path(tmp) if tmp else Path(tempfile.mkdtemp(prefix="kos_h_"))
        self.proc = None

    def start(self):
        self.proc, self.base = T.start_server(self.tmp, self.signin)
        return self

    def stop(self):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None

    def restart(self):
        """Same data folder, new process (port may change) – data must survive."""
        log = (self.tmp / "server.log").read_text(encoding="utf-8", errors="replace") if (self.tmp / "server.log").exists() else ""
        self.stop()
        (self.tmp / "server.before-restart.log").write_text(log, encoding="utf-8")
        return self.start()

    @property
    def log(self):
        return self.tmp / "server.log"

    def logs_text(self):
        out = ""
        for p in (self.tmp / "server.before-restart.log", self.log):
            if p.exists():
                out += p.read_text(encoding="utf-8", errors="replace")
        return out

    def client(self, name="Tester", password=""):
        c = Client(self.base)
        if self.signin:
            code, _ = c.post("/api/auth/signin", {"name": name, "password": password})
            if code != 200:
                raise RuntimeError(f"sign-in as {name} failed: {code}")
        return c

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()


def upload(c, filename, data, purpose="artikel", extra=""):
    from urllib.parse import quote
    return c.call("POST", f"/api/import/preview?purpose={purpose}&filename={quote(filename)}{extra}",
                  raw=data, ctype="application/octet-stream")


def find_material(c, name):
    """Material by exact name (case-insensitive) from the material database."""
    from urllib.parse import quote
    _, r = c.get("/api/materials?q=" + quote(name))
    items = r.get("items", r) if isinstance(r, dict) else r
    for m in items:
        if m["name"].strip().upper() == name.strip().upper():
            return m
    return None


def first_material(c, calc, q=""):
    from urllib.parse import quote
    _, r = c.get("/api/materials?all=1" + (f"&q={quote(q)}" if q else ""))
    items = r.get("items", r) if isinstance(r, dict) else r
    good = [m for m in items if m["calc"] == calc and (m.get("unit_mass") or 0) > 0]
    return next((m for m in good if m.get("ident")), good[0] if good else None)   # one with an IDENT if there is one


# ------------------------------------------------------------------ independent mass calculation
def expect_line(calc, unit_mass, qty, length=None, width=None, corr=0.0, d_out=None, d_in=None, scrap=0.0):
    """(net, gross) kg for one BOM line – written from the rules in the old KOSOVNICA, not from kos/calc.py."""
    corr = corr or 0.0
    if calc == "A":
        L = length or 0.0
        return qty * unit_mass * (L - corr) / 1000.0, qty * unit_mass * L * (1 + scrap) / 1000.0
    if calc == "B":
        area = (length or 0.0) * (width or 0.0) if d_out is None else math.pi / 4 * (d_out ** 2 - (d_in or 0.0) ** 2)
        net = qty * unit_mass * (area - corr) / 1e6
        return net, net * (1 + scrap)
    net = qty * unit_mass
    return net, net * (1 + scrap)


# ------------------------------------------------------------------ import file builders
def xlsx(sheets):
    """sheets: {"name": [[row], …]} or a plain list of rows (one sheet)."""
    import openpyxl
    wb = openpyxl.Workbook()
    if isinstance(sheets, list):
        sheets = {"List1": sheets}
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet()
        ws.title = name
        first = False
        for r in rows:
            ws.append(list(r))
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def csv_bytes(rows, sep=";", encoding="utf-8", bom=False):
    s = io.StringIO()
    w = csv.writer(s, delimiter=sep, lineterminator="\r\n")
    for r in rows:
        w.writerow(["" if v is None else v for v in r])
    data = s.getvalue().encode(encoding)
    return (b"\xef\xbb\xbf" + data) if bom else data


def pdf_table(rows, rows_per_page=None, title="KOSOVNICA", ruled=False, repeat_header=True):
    """A drawing-style parts list as a real PDF (text, not a picture); optionally over several pages,
    with table lines (ruled – as CAD and ERP print them) or without, with the header repeated on every page or not."""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen import canvas
    b = io.BytesIO()
    W, H = landscape(A4)
    cv = canvas.Canvas(b, pagesize=(W, H))
    header, body = rows[0], rows[1:]
    per = rows_per_page or len(body)
    widths = [50, 210, 90, 50, 80, 80, 120][: len(header)]
    pages = [body[i:i + per] for i in range(0, len(body), per)] or [[]]
    for pi, chunk in enumerate(pages):
        cv.setFont("Helvetica-Bold", 12)
        cv.drawString(40, H - 40, f"{title}  –  list {pi + 1}/{len(pages)}")
        y = H - 80
        body_rows = ([header] if (pi == 0 or repeat_header) else []) + chunk
        xs = [40]
        for k in range(len(header)):
            xs.append(xs[-1] + (widths[k] if k < len(widths) else 80))
        for r in body_rows:
            cv.setFont("Helvetica-Bold" if r is header else "Helvetica", 9)
            for k, v in enumerate(r):
                cv.drawString(xs[k] + 3, y, "" if v is None else str(v))
            y -= 16
        if ruled and body_rows:
            top, bottom = H - 80 + 12, y + 12
            for k in range(len(body_rows) + 1):
                cv.line(xs[0], top - 16 * k, xs[-1], top - 16 * k)
            for x in xs:
                cv.line(x, top, x, bottom)
        cv.showPage()
    cv.save()
    return b.getvalue()


def dxf_table(rows, x0=0.0, y0=0.0, col_w=(15, 60, 30, 12, 25, 25), row_h=7.0):
    """A parts-list table drawn with TEXT entities in a DXF (as CAD title-block BOMs are)."""
    out = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1015", "0", "ENDSEC",
           "0", "SECTION", "2", "ENTITIES"]
    for i, r in enumerate(rows):
        y = y0 - i * row_h
        x = x0
        for k, v in enumerate(r):
            if v not in (None, ""):
                out += ["0", "TEXT", "8", "BOM", "10", f"{x + 1:.3f}", "20", f"{y:.3f}", "30", "0.0",
                        "40", "2.5", "1", str(v)]
            x += col_w[k] if k < len(col_w) else 25
    out += ["0", "ENDSEC", "0", "EOF"]
    return ("\r\n".join(out) + "\r\n").encode("cp1250", errors="replace")


def legacy_kosovnica(drawings, machine="STROJ TEST", machine_lines=()):
    """The old KOSOVNICA layout (one sheet, POZ … NAZIV header, drawing header rows + positions).
    drawings: [(drawing_no, name, qty, [(pos, qty, naziv, kg/m, dim, width, material), …]), …]"""
    rows = [[machine], [], ["POZ", "ŠT. RISBE", "", "KOS", "", "NAZIV", "KG/M", "DIM", "ŠIR", "MATERIAL"]]
    for p in machine_lines:
        rows.append([p[0], "", "", p[1], "", p[2], p[3], p[4], p[5], p[6]])
    for dn, name, q, lines in drawings:
        rows.append(["", dn, "", q, "", "", "", name])
        for p in lines:
            rows.append([p[0], "", "", p[1], "", p[2], p[3], p[4], p[5], p[6]])
    return xlsx({"KOSOVNICA": rows})


def lines_from_preview(prev, keep_unmatched=False):
    """Turn import-preview lines into BOM lines to save (what the review panel does on »Uporabi«)."""
    out = []
    for l in prev.get("lines", []):
        m = l.get("material")
        if not m and not keep_unmatched:
            continue
        out.append({"pos": l.get("pos") or "", "kind": "mat", "material_id": m["id"] if m else None,
                    "naziv": (m or {}).get("name") or l.get("naziv_raw") or "", "qty": l.get("qty") or 1,
                    "length": l.get("length"), "width": l.get("width"), "d_out": l.get("d_out"), "d_in": l.get("d_in"),
                    "corr": l.get("corr") or 0, "note": l.get("note") or "", "source": "import"})
    return out


@contextmanager
def suite(title, signin=False):
    """with suite('Import') as (chk, srv): … – prints the summary and exits with its code."""
    chk = Checks()
    srv = Server(signin=signin)
    print(f"{title}\n" + "=" * len(title))
    code = 1
    try:
        srv.start()
        print(f"server {srv.base}  data {srv.tmp}")
        yield chk, srv
    except Exception as e:  # noqa
        traceback.print_exc()
        chk.ok("suite finished without an exception in the test itself", False, repr(e))
    finally:
        srv.stop()
        log = srv.logs_text()
        chk.ok("server log has no Python traceback", "Traceback" not in log, log[-1500:])
        code = chk.summary()
    sys.exit(code)


def wait_until(fn, timeout=5.0, step=0.1):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    return fn()
