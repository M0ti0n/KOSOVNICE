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


def start_server(tmp, signin):
    port = free_port()
    cfg = tmp / "test.ini"
    cfg.write_text(f"[server]\nhost = 127.0.0.1\nport = {port}\nprijava = {'da' if signin else 'ne'}\n"
                   f"[db]\ndata_dir = {tmp / 'data'}\n", encoding="utf-8")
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
           ({"material_id": "abc"}, "non-numeric material id")]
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
