"""Kosovnice – automated API test (no browser).

Starts its OWN Kosovnice on a free port with an empty, temporary database (your real data is never touched),
runs the checks below and prints PASS / FAIL per check and a summary. Exit code 0 = all passed.

    py tools/test/api_test.py                 sign-in on (normal)
    py tools/test/api_test.py --no-signin     sign-in off ([server] prijava = ne)
    py tools/test/api_test.py --keep          keep the temporary folder (database, server log) for inspection
    py tools/test/api_test.py --samples DIR   also import the sample files in DIR (DXF, DWG, PDF, XLS, XLSX)

Needs only the Python standard library and the app's own requirements. Export to .xls / .ods is checked only
when LibreOffice is installed; DWG only when the ODA File Converter is installed.
"""
import argparse
import http.cookiejar
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = []


# ------------------------------------------------------------------ tiny test framework
def check(name, cond, detail=""):
    RESULTS.append((bool(cond), name, detail))
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond or not detail else f"   -> {detail}"))
    return bool(cond)


class Client:
    """One browser: its own cookies (sign-in)."""

    def __init__(self, base, user_header=""):
        self.base, self.user_header = base, user_header
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method, path, body=None, raw=None, ctype="application/json"):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        hdr = {"Content-Type": ctype}
        if self.user_header:
            hdr["X-User"] = urllib.parse.quote(self.user_header)
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=hdr)
        try:
            r = self.op.open(req, timeout=180)
            code, out, ct = r.status, r.read(), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            code, out, ct = e.code, e.read(), e.headers.get("Content-Type", "")
        if "json" in ct:
            try:
                return code, json.loads(out or b"{}")
            except ValueError:
                pass
        return code, out

    def get(self, p): return self.call("GET", p)
    def post(self, p, b=None): return self.call("POST", p, b if b is not None else {})
    def put(self, p, b): return self.call("PUT", p, b)
    def delete(self, p): return self.call("DELETE", p)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


_PG_MADE = []


def _pg_database(tmp):
    """KOS_TEST_PG = a PostgreSQL connection with the right to create databases (e.g.
    'host=localhost user=postgres'): every test server gets its own new, empty database (kept across a
    restart of the same server, dropped when the suite ends). Without it the tests use a SQLite file."""
    admin = os.environ.get("KOS_TEST_PG", "").strip()
    if not admin:
        return ""
    import psycopg
    from psycopg.conninfo import make_conninfo
    mark = tmp / "pg_database"
    if mark.exists():
        return make_conninfo(admin, dbname=mark.read_text().strip())
    name = "kos_test_" + os.urandom(5).hex()
    with psycopg.connect(make_conninfo(admin, dbname="postgres"), autocommit=True) as c:
        c.execute(f"CREATE DATABASE {name}")
    mark.write_text(name)
    if not _PG_MADE:
        import atexit
        atexit.register(_pg_drop_all, admin)
    _PG_MADE.append(name)
    return make_conninfo(admin, dbname=name)


def _pg_drop_all(admin):
    import psycopg
    from psycopg.conninfo import make_conninfo
    try:
        with psycopg.connect(make_conninfo(admin, dbname="postgres"), autocommit=True) as c:
            for n in _PG_MADE:
                c.execute(f"DROP DATABASE IF EXISTS {n} WITH (FORCE)")
    except Exception as e:  # noqa
        print("could not drop test databases:", e)


def start_server(tmp, signin):
    port = free_port()
    cfg = tmp / "test.ini"
    pg = _pg_database(tmp)
    cfg.write_text(f"[server]\nhost = 127.0.0.1\nport = {port}\nprijava = {'da' if signin else 'ne'}\n"
                   f"[db]\ndata_dir = {tmp / 'data'}\n" + (f"postgres = {pg}\n" if pg else ""), encoding="utf-8")
    log = open(tmp / "server.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, str(ROOT / "server.py"), "--config", str(cfg), "--port", str(port)],
                            cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/", timeout=2)
            return proc, base
        except Exception:  # noqa
            time.sleep(0.2)
    proc.kill()
    raise SystemExit("Server did not start – see " + str(tmp / "server.log"))


# ------------------------------------------------------------------ the checks
def run(base, signin, samples):
    a = Client(base, "Tester")
    # ---------- sign-in
    c, st = a.get("/api/auth/state")
    check("auth/state answers", c == 200 and st.get("required") == signin, st)
    if signin:
        check("API refused without sign-in", a.get("/api/meta")[0] == 401)
        check("wrong user refused", a.post("/api/auth/signin", {"name": "nobody", "password": ""})[0] == 401)
        c, me = a.post("/api/auth/signin", {"name": "admin", "password": ""})
        check("first sign-in as Admin (no password, any case)", c == 200 and me.get("is_admin"), me)
        c, u = a.post("/api/users", {"name": "Janez", "password": "j4nez", "is_admin": False})
        check("admin adds a user", c == 200 and u.get("has_password"), u)
        check("duplicate user name refused", a.post("/api/users", {"name": "JANEZ"})[0] == 400)
        check("last admin keeps admin right", a.put("/api/users/1", {"is_admin": False})[0] == 400)
        check("cannot remove yourself", a.delete("/api/users/1")[0] == 400)
        c, _ = a.put("/api/users/1", {"password": "tajno"})
        check("admin sets own password, stays signed in", c == 200 and a.get("/api/meta")[0] == 200)
        m = Client(base, "Spoofed")
        check("wrong password refused", m.post("/api/auth/signin", {"name": "Janez", "password": "x"})[0] == 401)
        check("user signs in", m.post("/api/auth/signin", {"name": "janez", "password": "j4nez"})[0] == 200)
        check("non-admin cannot list users", m.get("/api/users")[0] == 403)
        check("non-admin cannot change shared settings", m.put("/api/company", {})[0] == 403)
        c, art = m.post("/api/artikli", {"drawing_no": "AUTH-1", "drawing_name": "T", "lines": []})
        check("user name comes from sign-in, not from X-User", c == 200 and art.get("created_by") == "Janez", art)
        a.put(f"/api/users/{u['id']}", {"name": "Janez K"})
        check("rename signs the user out", m.get("/api/meta")[0] == 401)
        check("signs in with new name", m.post("/api/auth/signin", {"name": "Janez K", "password": "j4nez"})[0] == 200)
        check("own password: wrong current refused", m.post("/api/auth/password", {"current": "no", "password": "n"})[0] == 400)
        check("sign-out", m.post("/api/auth/signout")[0] == 200 and m.get("/api/meta")[0] == 401)
    c, meta = a.get("/api/meta")
    check("meta", c == 200 and meta.get("materials", 0) > 1000 and meta.get("schema", 0) >= 2, {k: meta.get(k) for k in ("materials", "schema", "version")})

    # ---------- materials
    def mat(q, name=None):
        c, r = a.get("/api/materials?q=" + urllib.parse.quote(q))
        rows = r if isinstance(r, list) else r.get("items", [])
        rows = [x for x in rows if not name or x["name"] == name]
        return rows[0] if rows else None
    pl5, ipe, flat = mat("pl 5", "PL 5"), mat("ipe 180"), mat("50x8")
    check("material search finds PL 5 / IPE 180 / 50x8", pl5 and ipe and flat)
    for text, want in (("Angle L50x50x6", "L 50X50X6"), ("pločevina 5", "PL 5"), ("Flachstahl 50x8", "50X8"), ("TUBE 50x50x2.5", "50X50X2")):
        c, pr = a.get("/api/materials/propose?name=" + urllib.parse.quote(text))
        check(f"recognition: '{text}' -> contains '{want}'", c == 200 and want in str(pr.get("name", "")).upper().replace(",", "."), pr.get("name"))

    # ---------- artikli
    L = lambda pos, mid, **k: dict(dict(pos=pos, material_id=mid, qty=1, length=300, width=200), **k)
    c, sub = a.post("/api/artikli", {"drawing_no": "T-100", "drawing_name": "PODSKLOP", "artikel_no": "900001", "lines": [
        L("1", pl5["id"], qty=2, corr=1000),
        L("2", pl5["id"], length=None, width=None, d_out=320, d_in=100),
        L("3", flat["id"], qty=4, length=1250, width=None, corr_expr="=(10x5)", corr=50),
    ]})
    check("save artikel (sheet, ring, bar, correction formula)", c == 200 and sub.get("id"), sub)
    c, top = a.post("/api/artikli", {"drawing_no": "T-200", "drawing_name": "GLAVNI", "lines": [
        {"pos": "1", "kind": "sub", "child_id": sub["id"], "qty": 3},
        L("2", ipe["id"], length=800, width=None),
        {"pos": "4", "naziv": "TESNILO GUMA", "qty": 1, "unit_mass": 0.2, "calc": "C"},
    ]})
    check("save artikel with sub-assembly and unknown material", c == 200, top)
    c, rep = a.get(f"/api/artikli/{top['id']}/report?n=2")
    check("report: mass > 0 and sub-assembly exploded", c == 200 and rep["net"] > 0 and any(t["type"] == "sub" for t in rep["tree"]), rep.get("net"))
    c, full = a.get(f"/api/artikli/{top['id']}")
    check("artikel GET has state and who", c == 200 and full.get("state") in ("ok", "preveri") and full.get("created_by"), full.get("state"))
    # validation
    bad = [({"material_id": pl5["id"], "qty": -1}, "negative qty"), ({"material_id": pl5["id"], "d_out": 10, "d_in": 20}, "d_in >= d_out"),
           ({"material_id": 99999999}, "missing material"), ({"kind": "sub", "child_id": 99999999}, "missing sub-assembly"),
           ({"material_id": "abc"}, "non-numeric material id"), ({"material_id": pl5["id"], "corr": -200}, "#34 negative correction"),
           ({"material_id": pl5["id"], "corr_expr": "=10-500"}, "#34 correction formula below 0")]
    for line, what in bad:
        c, r = a.put(f"/api/artikli/{top['id']}", {"drawing_no": "T-200", "drawing_name": "GLAVNI", "lines": [dict(line, pos="9")], "base_updated": full["updated"]})
        check(f"refused: {what}", c == 400, r)
    c, r = a.put(f"/api/artikli/{sub['id']}", {"drawing_no": "T-100", "drawing_name": "X", "lines": [{"pos": "1", "kind": "sub", "child_id": top["id"], "qty": 1}]})
    check("refused: artikel containing itself (cycle)", c == 400, r)
    c, r = a.put(f"/api/artikli/{top['id']}", {"drawing_no": "T-200", "drawing_name": "OLD", "lines": [], "base_updated": "2000-01-01T00:00:00"})
    check("conflict: saving over a newer version is refused", c == 409, r)
    c, r = a.post("/api/artikli", {"drawing_no": "T-100", "drawing_name": "dup", "lines": []})
    check("duplicate drawing number refused", c in (400, 409), r)
    c, miss = a.post("/api/artikli", {"drawing_no": "T-300", "drawing_name": "BREZ MER", "lines": [L("1", pl5["id"], length=None, width=None)]})
    c, mf = a.get(f"/api/artikli/{miss['id']}")
    check("row without sizes -> state 'preveri'", mf.get("state") == "preveri", mf.get("state_issues"))
    check("delete of an artikel used as sub-assembly refused", a.delete(f"/api/artikli/{sub['id']}")[0] == 400)
    c, cp = a.post(f"/api/artikli/{sub['id']}/copy", {"drawing_no": "T-101"})
    check("copy artikel", c == 200 and cp.get("id"), cp)

    # ---------- orders
    c, n = a.post("/api/narocila", {"number": "N26-0834", "name": "VRATA", "customer": "KUPEC d.o.o.",
                                    "lines": [{"pos": "1", "drawing_no": "T-200", "qty": 1}, {"pos": "2", "drawing_no": "NOVA-1", "qty": 2}],
                                    "sklopi": [{"name": "VRATA"}]})
    check("save order (links existing artikel, creates missing)", c == 200 and n.get("id"), n)
    nid = n["id"]
    c, nf = a.get(f"/api/narocila/{nid}")
    check("order lines have states", c == 200 and all("state" in l for l in nf["lines"]), [l.get("state") for l in nf.get("lines", [])])
    c, st = a.post("/api/artikli/states", {"ids": [top["id"], "x", None]})
    check("artikli/states tolerates bad ids", c == 200 and str(top["id"]) in st)
    check("order report", a.get(f"/api/narocila/{nid}/report")[0] == 200)
    check("duplicate order number refused (case / dashes ignored)", a.post("/api/narocila", {"number": "n26 0834", "lines": []})[0] in (400, 409))
    c, _ = a.post(f"/api/narocila/{nid}/confirm", {})
    check("confirm order (freeze)", c == 200)
    check("frozen order cannot be edited", a.put(f"/api/narocila/{nid}", {"number": "N26-0834", "lines": []})[0] in (400, 409, 423))
    check("frozen order export", a.get(f"/api/narocila/{nid}/export.xlsx?n=1")[0] == 200)
    check("unlock order", a.post(f"/api/narocila/{nid}/unlock", {})[0] == 200)

    # ---------- search
    c, r = a.get("/api/search/all?material=" + urllib.parse.quote("pl 5"))
    hits = {x["drawing_no"]: x for x in r.get("artikli", [])}
    check("search by material: direct use with positions", "T-100" in hits and hits["T-100"].get("mat_poz"), list(hits))
    check("search by material: parent marked 'via'", "T-200" in hits and hits["T-200"].get("mat_via") == "T-100")
    check("search by material: orders holding them", any(x["number"] == "N26-0834" for x in r.get("narocila", [])))
    c, r = a.get("/api/search/all?order=kupec&drawing=T-2")
    check("search: order filter + drawing filter combined", [x["drawing_no"] for x in r["artikli"]] == ["T-200"], [x["drawing_no"] for x in r["artikli"]])
    today = time.strftime("%Y-%m-%d")
    c1, r1 = a.get(f"/api/search/all?created_date={today}&created_op=before")
    c2, r2 = a.get(f"/api/search/all?created_date={today}&created_op=on")
    check("search: dates before/on today", r1["n_artikli"] == 0 and r2["n_artikli"] >= 4, (r1["n_artikli"], r2["n_artikli"]))
    check("search: garbage parameters do not crash", a.get("/api/search/all?created_date=xx&created_op=zz&material=%25%00")[0] == 200)

    # ---------- exports
    def xlsx_ok(path):
        c, data = a.get(path)
        if c != 200 or not isinstance(data, bytes):
            return False, c
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            names = z.read("xl/workbook.xml").decode()
            return ("KOSOVNICA" in names and "ZA ODPIS MATERIALA" in names), names[:0]
        except zipfile.BadZipFile:
            return False, "not a zip"
    for q in ("n=1", "n=2&vals=1", "n=1&bruto=odpis", "n=1&sheets=odpis"):
        ok, d = xlsx_ok(f"/api/artikli/{top['id']}/export.xlsx?{q}")
        check(f"xlsx export ({q}) has the old KOSOVNICA sheets", ok, d)
    c, data = a.get(f"/api/artikli/{top['id']}/export.xlsx?n=1&fmt=csv")
    check("csv export", c == 200 and isinstance(data, bytes) and len(data) > 20)
    if meta.get("ods"):
        c, data = a.get(f"/api/artikli/{top['id']}/export.xlsx?n=1&fmt=xls")
        check("xls export (LibreOffice)", c == 200 and isinstance(data, bytes) and data[:4] == b"\xd0\xcf\x11\xe0")
    else:
        print("SKIP  xls/ods export – LibreOffice not installed on this machine")

    report_28_cases(a, base, signin, mat, L, meta)
    mcp_cases(a, base, signin)
    artikel_no_cases(a)

    # ---------- robustness
    check("invalid JSON -> 400", a.call("POST", "/api/artikli", raw=b"{bad")[0] == 400)
    check("unknown artikel -> 404", a.get("/api/artikli/99999999")[0] == 404)
    c, r = a.call("POST", "/api/import/preview?filename=x.xlsx", raw=b"not really an xlsx", ctype="application/octet-stream")
    check("broken upload -> friendly 400, not 500", c == 400, r)
    check("path traversal in drawing sheet refused", a.get("/api/risbe/sheet?number=N1&file=../../etc/passwd")[0] in (400, 404))

    # ---------- sample files (optional)
    if samples:
        for f in sorted(Path(samples).iterdir()):
            ext = f.suffix.lower()
            if ext not in (".dxf", ".dwg", ".pdf", ".xls", ".xlsx", ".csv"):
                continue
            purpose = "narocilo" if ext == ".pdf" else "artikel"
            c, r = a.call("POST", f"/api/import/preview?filename={urllib.parse.quote(f.name)}&purpose={purpose}", raw=f.read_bytes(),
                          ctype="application/octet-stream")
            if ext == ".dwg" and c == 400 and "pretvornik" in str(r):
                print(f"SKIP  import preview {f.name} – ODA File Converter not installed on this machine")
                continue
            rows = len(r.get("lines", [])) if isinstance(r, dict) else 0
            check(f"import preview {f.name}: {rows} rows recognised", c == 200 and rows > 0, r if c != 200 else "")


def _upload(a, name, data, purpose="artikel"):
    return a.call("POST", f"/api/import/preview?filename={urllib.parse.quote(name)}&purpose={purpose}", raw=data,
                  ctype="application/octet-stream")


def _xlsx(a, path):
    from openpyxl import load_workbook
    c, data = a.get(path)
    return (load_workbook(io.BytesIO(data)) if c == 200 and isinstance(data, bytes) else None), c, data


def _recalc(data):
    """Values of an exported .xlsx as Excel would show them – LibreOffice recalculates; None without it."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    from openpyxl import load_workbook
    with tempfile.TemporaryDirectory() as t:
        Path(t, "in.xlsx").write_bytes(data)
        subprocess.run([soffice, "--headless", "--calc", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir",
                        str(Path(t, "out")), str(Path(t, "in.xlsx"))], capture_output=True, timeout=120)
        f = Path(t, "out", "in.xlsx")
        return load_workbook(f, data_only=True) if f.is_file() else None


def artikel_no_cases(a):
    """An artikel number typed in an order goes to the artikel (2.10.3)."""
    _, x = a.post("/api/artikli", {"drawing_no": "ANO-1", "lines": []})
    _, y = a.post("/api/artikli", {"drawing_no": "ANO-2", "artikel_no": "611111", "lines": []})
    _, z = a.post("/api/artikli", {"drawing_no": "ANO-3", "lines": []})
    c, n = a.post("/api/narocila", {"number": "ANO-N1", "lines": [{"pos": "1", "drawing_no": "ANO-1", "artikel_no": "622222", "qty": 1},
                                                                 {"pos": "2", "drawing_no": "ANO-2", "artikel_no": "633333", "qty": 1}]})
    check("artikel_no: typed in the order -> written into the artikel without one", a.get(f"/api/artikli/{x['id']}")[1]["artikel_no"] == "622222")
    check("artikel_no: artikel with its own number keeps it, the order shows it, with a warning",
          a.get(f"/api/artikli/{y['id']}")[1]["artikel_no"] == "611111" and n["lines"][1]["artikel_no"] == "611111" and n.get("warnings"), n.get("warnings"))
    c, r = a.put(f"/api/narocila/{n['id']}", {"number": "ANO-N1", "base_updated": n["updated"], "lines": [
        {"pos": "1", "drawing_no": "ANO-1", "qty": 1}, {"pos": "3", "drawing_no": "ANO-3", "artikel_no": "611111", "qty": 1}]})
    check("artikel_no: a number another artikel has is refused, nothing written",
          c == 400 and "ANO-2" in r.get("error", "") and a.get(f"/api/artikli/{z['id']}")[1]["artikel_no"] == "", r)
    c, r = a.post("/api/narocila", {"number": "ANO-N2", "lines": [{"pos": "1", "drawing_no": "ANO-3", "artikel_no": "644444", "qty": 1},
                                                                 {"pos": "2", "drawing_no": "NEW-ANO", "artikel_no": "644444", "qty": 1}]})
    check("artikel_no: one number on two different drawings in an order is refused", c == 400 and a.get(f"/api/artikli/{z['id']}")[1]["artikel_no"] == "", r)


def mcp_cases(a, base, signin):
    """MCP: AI agents (POST /mcp with a Bearer key) – read-only tools."""
    def rpc(key, msg, method="POST", hdr=None):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if key:
            h["Authorization"] = "Bearer " + key
        h.update(hdr or {})
        req = urllib.request.Request(base + "/mcp", data=json.dumps(msg).encode() if msg is not None else None, method=method, headers=h)
        try:
            with urllib.request.urlopen(req) as r:
                b = r.read()
                return r.status, (json.loads(b) if b else None)
        except urllib.error.HTTPError as e:
            b = e.read()
            try:
                return e.code, json.loads(b) if b else None
            except ValueError:
                return e.code, None
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    if not signin:
        check("MCP: needs sign-in (users) – off without it", rpc("kos_x", ping)[0] == 404)
        return
    check("MCP: off by default -> 404", rpc("kos_x", ping)[0] == 404)
    u = Client(base)
    u.post("/api/auth/signin", {"name": "Backup Test", "password": "bt"})
    check("MCP: only admins manage it", u.get("/api/mcp")[0] == 403 and u.put("/api/mcp", {"enabled": True})[0] == 403)
    check("MCP: admin turns it on", a.put("/api/mcp", {"enabled": True})[1].get("enabled") is True)
    c, t = a.post("/api/mcp/tokens", {"name": "Test AI", "user_id": a.get("/api/users")[1][0]["id"]})
    key = t.get("token", "")
    check("MCP: new key shown once (kos_…)", c == 200 and key.startswith("kos_") and len(key) > 40, t)
    st = a.get("/api/mcp")[1]
    check("MCP: key list keeps only a prefix, never the key", key not in json.dumps(st) and st["tokens"][0]["prefix"] == key[:9])
    check("MCP: no key / wrong key -> 401", rpc(None, ping)[0] == 401 and rpc("kos_" + "x" * 43, ping)[0] == 401)
    check("MCP: a web page (other Origin) -> 403", rpc(key, ping, hdr={"Origin": "http://example.com"})[0] == 403)
    check("MCP: GET -> 405", rpc(key, None, "GET")[0] == 405)
    c, r = rpc(key, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                                                     "clientInfo": {"name": "test", "version": "1"}}})
    check("MCP: initialize", c == 200 and r["result"]["protocolVersion"] == "2025-06-18" and r["result"]["serverInfo"]["name"] == "kosovnice", r)
    check("MCP: notification -> 202", rpc(key, {"jsonrpc": "2.0", "method": "notifications/initialized"})[0] == 202)
    c, r = rpc(key, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = [x["name"] for x in r["result"]["tools"]]
    check("MCP: 12 read-only tools", len(names) == 12 and all(x["annotations"]["readOnlyHint"] for x in r["result"]["tools"]), names)

    def call(name, args):
        c, r = rpc(key, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": name, "arguments": args}})
        res = (r or {}).get("result") or {}
        txt = (res.get("content") or [{}])[0].get("text", "")
        try:
            return res.get("isError"), json.loads(txt)
        except ValueError:
            return res.get("isError"), txt
    e, o = call("get_artikel", {"drawing_no": "T-100"})
    check("MCP get_artikel: BOM lines, state, mass", e is False and o.get("drawing_no") == "T-100" and o.get("lines") and o.get("net_kg_per_piece"), o)
    e, o = call("search", {"material": "IPE 180"})
    check("MCP search by material", e is False and o.get("artikli_found", 0) >= 1, o)
    e, o = call("list_orders", {})
    check("MCP list_orders", e is False and o.get("found", 0) >= 1, o)
    num = o["orders"][0]["number"] if o.get("orders") else ""
    e, o2 = call("get_order", {"number": num})
    check("MCP get_order", e is False and o2.get("number") == num, o2)
    e, o3 = call("material_usage", {"order": num, "count": 2})
    check("MCP material_usage", e is False and "materials" in o3, o3)
    e, o = call("recognize_material", {"text": "FL 50x8"})
    check("MCP recognize_material", e is False and o.get("status") in ("ok", "ambiguous"), o)
    e, o = call("search_materials", {"query": "pl 5", "limit": 3})
    check("MCP search_materials", e is False and len(o.get("materials", [])) == 3, o)
    e, o = call("list_warnings", {"limit": 3})
    check("MCP list_warnings", e is False and "material_problems_found" in o, o)
    e, o = call("get_artikel", {"drawing_no": "NI-TEGA-NI"})
    check("MCP: not found is a tool error, not a crash", e is True and "NI-TEGA-NI" in o, o)
    check("MCP: unknown tool / method -> JSON-RPC error",
          rpc(key, {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "delete_all"}})[1].get("error", {}).get("code") == -32602
          and rpc(key, {"jsonrpc": "2.0", "id": 5, "method": "tools/nope"})[1].get("error", {}).get("code") == -32601)
    for bad in ({"material": None, "limit": "x"}, {"query": 5, "limit": -3}, {"order": [1], "count": "abc"}, {"artikel": {"a": 1}}):
        c, r = rpc(key, {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "material_usage" if "order" in bad or "artikel" in bad else "search", "arguments": bad}})
        check(f"MCP: odd arguments {bad} -> answer, no crash", c == 200 and "result" in r, r)
    tid = a.get("/api/mcp")[1]["tokens"][0]["id"]
    check("MCP: key revoked -> 401", a.delete(f"/api/mcp/tokens/{tid}")[0] == 200 and rpc(key, ping)[0] == 401)
    a.put("/api/mcp", {"enabled": False})
    check("MCP: turned off -> 404", rpc(key, ping)[0] == 404)


def report_28_cases(a, base, signin, mat, L, meta):
    """The findings of the 2.8 test report (TEST_REPORT_2.8.md), so they stay fixed."""
    ipe = mat("ipe 180")
    # 1 – backup only for admins, and without the key that signs sign-ins
    if signin:
        u = Client(base)
        a.post("/api/users", {"name": "Backup Test", "password": "bt"})
        u.post("/api/auth/signin", {"name": "Backup Test", "password": "bt"})
        check("#1 backup refused for a normal user", u.get("/api/backup")[0] == 403)
        c, data = a.get("/api/backup")
        ok = False
        if c == 200 and isinstance(data, bytes):
            with tempfile.TemporaryDirectory() as t:
                Path(t, "b.sqlite").write_bytes(data)
                import sqlite3
                con = sqlite3.connect(str(Path(t, "b.sqlite")))
                ok = not con.execute("SELECT v FROM settings WHERE k='auth_secret'").fetchall()
                con.close()
        if os.environ.get("KOS_TEST_PG"):   # PostgreSQL: the copy is made with pg_dump on the server, not in the app
            check("#1 PostgreSQL: backup download refused with a pointer to pg_dump", c == 400 and "pg_dump" in str(data), (c, data))
        else:
            check("#1 admin backup holds no sign-in key", ok, c)
    # 2 – quantities with units, sizes with thousands separators
    csv_ = ("Poz.;Naziv;Kos;Dolžina\n1;IPE 180;2 kos;1.250,5\n2;IPE 180;4x;1.100\n3;IPE 180;3 pcs;1250 mm\n"
            "4;IPE 180;nekaj;500\n").encode("utf-8")
    c, r = _upload(a, "kol.csv", csv_)
    ls = r.get("lines", []) if isinstance(r, dict) else []
    got = [(l.get("qty"), l.get("length")) for l in ls]
    check("#2 import: '2 kos' / '4x' / '3 pcs' and 1.250,5 / 1.100 / 1250 mm read",
          got[:3] == [(2, 1250.5), (4, 1100), (3, 1250)], got)
    check("#2 import: unreadable quantity is marked to check", len(ls) == 4 and ls[3].get("status") != "ok"
          and "količina" in (ls[3].get("notice") or ""), ls[3:] and ls[3].get("notice"))
    c, r = _upload(a, "kor.csv", "Poz.;Naziv;Kos;Dolžina;Korekcija\n1;IPE 180;1;1000;-200\n".encode("utf-8"))
    l0 = (r.get("lines") or [{}])[0] if isinstance(r, dict) else {}
    check("#34 import: negative correction taken without the minus, marked to check",
          l0.get("corr") == 200 and l0.get("status") != "ok" and "korekcija" in (l0.get("notice") or ""), (l0.get("corr"), l0.get("notice")))
    # 3 – a PDF table over two pages
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
        buf = io.BytesIO()
        rows = [["Poz.", "Št. risbe", "Naziv", "Kos"]] + [[str(i), f"PDF-{i:03d}", f"DEL {i}", f"{i + 1} kos"] for i in range(1, 40)]
        t = Table(rows, repeatRows=1)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, (0, 0, 0)), ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        SimpleDocTemplate(buf, pagesize=A4).build([t])
        c, r = _upload(a, "dve_strani.pdf", buf.getvalue(), "narocilo")
        ls = r.get("lines", []) if isinstance(r, dict) else []
        check("#3 PDF table over 2 pages: all 39 lines, quantities read",
              len(ls) == 39 and ls[-1].get("drawing_no") == "PDF-039" and ls[-1].get("qty") == 40, (len(ls), ls[-1:] and ls[-1].get("qty")))
    except ImportError:
        print("SKIP  #3 multi-page PDF – reportlab not installed (pip install reportlab)")
    # 4, 12, 19, 25 – names Excel would misread
    c, w = a.post("/api/artikli", {"drawing_no": "=1+1", "drawing_name": "= VRATA (leva \x01", "lines": [
        {"pos": "1", "naziv": "TESNILO 10*50", "qty": 1, "unit_mass": 1, "calc": "C"},
        {"pos": "2", "naziv": "TESNILO 10*150", "qty": 1, "unit_mass": 10, "calc": "C"},
        {"pos": "3", "naziv": ">5 MM GUMA", "qty": 1, "unit_mass": 1, "calc": "C"},
        {"pos": "4", "naziv": "GUMA", "qty": 1, "unit_mass": 10, "calc": "C"},
        {"pos": "5", "naziv": "BREZ MASE", "qty": 1, "unit_mass": 0, "calc": "C"}]})
    check("#4 artikel with * and > in names saved", c == 200, w)
    if c == 200:
        wb, c, data = _xlsx(a, f"/api/artikli/{w['id']}/export.xlsx?n=1")
        check("#19 export with a control character in the name: 200", c == 200, data if c != 200 else "")
        if wb:
            ks = wb["KOSOVNICA"]
            check("#12 text starting with '=' stays text (no formula)", ks["B1"].data_type == "s" and ks["B1"].value == "=1+1",
                  (ks["B1"].data_type, ks["B1"].value))
            names = [wb["ZA ODPIS MATERIALA"][f"A{i}"].value or "" for i in range(3, 8)]
            check("#4 lookup keys hold no wildcards", not any(ch in n for n in names for ch in "*?~"), names)
            calc_wb = _recalc(data)
            if calc_wb:
                zo = calc_wb["ZA ODPIS MATERIALA"]
                vals = {zo[f"A{i}"].value: (zo[f"D{i}"].value, zo[f"F{i}"].value, zo[f"E{i}"].value) for i in range(3, 8)}
                want = {"TESNILO 10×50": 1, "TESNILO 10×150": 10, ">5 MM GUMA": 1, "GUMA": 10}
                check("#4 Excel totals per material equal the app (wildcards, '>' names)",
                      all(abs((vals.get(k) or (0,))[0] - v) < 1e-9 for k, v in want.items()) and abs(calc_wb["KOSOVNICA"]["K2"].value - 22) < 1e-9, vals)
                check("#25 no #DIV/0! for a material without mass", all(not isinstance(v[2], str) for v in vals.values()), vals)
            else:
                print("SKIP  #4 recalculated totals – LibreOffice not installed")
    # 5 – negative pieces in an order; 6 – a confirmed order cannot be deleted
    check("#5 order with -5 kos refused", a.post("/api/narocila", {"number": "NEG-1", "lines": [{"drawing_no": "T-200", "qty": -5}]})[0] == 400)
    c, n = a.post("/api/narocila", {"number": "DEL-1", "lines": [{"drawing_no": "T-200", "qty": 1}]})
    a.post(f"/api/narocila/{n['id']}/confirm", {})
    check("#6 confirmed order cannot be deleted", a.delete(f"/api/narocila/{n['id']}")[0] == 400 and a.get(f"/api/narocila/{n['id']}")[0] == 200)
    # 7 – two saves of the same version within one second
    c, s1 = a.post("/api/artikli", {"drawing_no": "SEC-1", "lines": [L("1", ipe["id"], width=None)]})
    body = {"drawing_no": "SEC-1", "base_updated": s1["updated"]}
    c1, _ = a.put(f"/api/artikli/{s1['id']}", dict(body, lines=[L("1", ipe["id"], width=None), L("2", ipe["id"], width=None)]))
    c2, _ = a.put(f"/api/artikli/{s1['id']}", dict(body, lines=[]))
    check("#7 second save from the same version (same second) -> 409", (c1, c2) == (200, 409), (c1, c2))
    # 10 – woven mesh disc: whole sheet in Excel too
    c, rr = a.get("/api/materials?q=" + urllib.parse.quote("mre 20x20"))
    mesh = next((m for m in (rr if isinstance(rr, list) else rr.get("items", [])) if (m.get("category") or "").startswith("Vibro")), None)
    if mesh:
        c, md = a.post("/api/artikli", {"drawing_no": "MESH-D", "lines": [L("1", mesh["id"], length=None, width=None, d_out=1200)]})
        c, rep = a.get(f"/api/artikli/{md['id']}/report?n=1")
        wb, c, data = _xlsx(a, f"/api/artikli/{md['id']}/export.xlsx?n=1")
        cw = _recalc(data) if wb else None
        if cw:
            g = cw["ZA ODPIS MATERIALA"]["F1"].value
            check("#10 mesh disc: Excel gross = app gross (whole sheet)", abs(g - rep["gross"]) < 0.01, (g, rep["gross"]))
        elif wb:
            check("#10 mesh disc: whole-sheet formula used", "MID(" in str(wb["KOSOVNICA"]["U4"].value), wb["KOSOVNICA"]["U4"].value)
    # 13 – broken files
    for name, data in (("x.pdf", b"\x00\x01random"), ("x.pdf", b""), ("x.csv", b"PK\x03\x04" + bytes(range(256)) * 4),
                       ("x.txt", bytes(range(256)) * 8)):
        c, r = _upload(a, name, data)
        check(f"#13 broken {name} ({len(data)} B) -> 400 with a message", c == 400 and "error" in r, (c, r))
    # 16 – the same order number from 8 requests at once
    import threading
    codes = []
    th = [threading.Thread(target=lambda: codes.append(Client(base).call("POST", "/api/narocila", {"number": "RACE-N", "lines": []})[0]
                                                         if not signin else a.post("/api/narocila", {"number": "RACE-N", "lines": []})[0]))
          for _ in range(8)]
    [t.start() for t in th]
    [t.join() for t in th]
    check("#16 8 parallel saves of one order number: one created", codes.count(200) == 1, codes)
    # 18 – a line without pieces
    c, z = a.post("/api/artikli", {"drawing_no": "ZERO-1", "lines": [L("1", ipe["id"], width=None, qty=0)]})
    c, zf = a.get(f"/api/artikli/{z['id']}")
    check("#18 0 kos -> state 'preveri'", zf.get("state") == "preveri", zf.get("state_issues"))
    # 21, 30, 31 – malformed requests
    check("#21 30-digit id -> 404", a.get("/api/artikli/" + "9" * 30)[0] == 404 and a.get("/api/narocila/" + "9" * 30)[0] == 404)
    c, r = a.call("POST", "/api/artikli", raw=b"[1,2]")
    check("#21 list as body -> 400", c == 400, r)
    c, r = a.post("/api/artikli", {"drawing_no": "BAD-L", "lines": ["x"]})
    check("#21 lines ['x'] -> 400", c == 400, r)
    c, r = a.post("/api/artikli", {"drawing_no": "BAD-C", "lines": [{"pos": "1", "kind": "sub", "child_id": "9" * 30}]})
    check("#21 30-digit child_id -> 400", c == 400, r)
    check("#31 delete of a missing artikel -> 404", a.delete("/api/artikli/99999998")[0] == 404)
    # 22 – a refused order leaves no new artikli behind
    a.post("/api/narocila", {"number": "LEFT-1", "lines": [{"drawing_no": "LEFT-A", "qty": 1}, {"drawing_no": "LEFT-B", "qty": -1}]})
    check("#22 refused order creates no artikel", a.get("/api/search/all?drawing=LEFT-A")[1].get("n_artikli") == 0)
    # 23 – a wrong-typed settings section is ignored
    a.put("/api/company", {"files": None, "print": "x"})
    check("#23 files:null does not break exports", a.get(f"/api/artikli/{z['id']}/export.xlsx?n=1")[0] == 200)
    # 24 – a length material with a diameter (API only)
    c, dd = a.post("/api/artikli", {"drawing_no": "DIA-A", "lines": [L("1", ipe["id"], width=None, length=1000, d_out=50)]})
    wb, c, _ = _xlsx(a, f"/api/artikli/{dd['id']}/export.xlsx?n=1")
    check("#24 length material with a diameter: no 'D…/D…' text in DOLŽINA", wb and not str(wb["KOSOVNICA"]["H4"].value).startswith("D"),
          wb and wb["KOSOVNICA"]["H4"].value)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-signin", action="store_true")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--samples", default="")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="kos_test_"))
    proc, base = start_server(tmp, not a.no_signin)
    print(f"Kosovnice under test: {base}   (temporary data in {tmp})\n")
    try:
        run(base, not a.no_signin, a.samples)
    except Exception as e:  # noqa
        import traceback
        traceback.print_exc()
        check("test run finished without an exception in the test itself", False, repr(e))
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    log = (tmp / "server.log").read_text(encoding="utf-8", errors="replace")
    check("server log has no Python traceback", "Traceback" not in log, "see server.log")
    failed = [r for r in RESULTS if not r[0]]
    print(f"\n{len(RESULTS) - len(failed)} passed, {len(failed)} failed")
    for _, name, detail in failed:
        print(f"  FAILED: {name}  {detail}")
    if a.keep or failed:
        print(f"Temporary folder kept: {tmp}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
