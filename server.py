"""KOSOVNICE – BOM web app for the company network.

    python server.py                       SQLite file in ./data, port 8080
    python server.py --config config.ini   settings incl. SQL Server (see config.example.ini)

Needs Python 3.9+ and openpyxl. Optional: pdfplumber (PDF import), pyodbc (SQL Server),
xlrd (old .xls files). DWG needs the free ODA File Converter (path in config.ini).
"""
import argparse
import configparser
import csv
import io
import json
from http.cookies import SimpleCookie
import mimetypes
import re
import sqlite3
import sys

import kos
import tempfile
import time
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from kos import cadcraft as _cadcraft_mod, dxfgeom, imports, mapa, mcp as _mcp_mod, orderdrw, printing, risbe, xlsx  # noqa: F401  (kos.mcp)
from kos.stock import Stock, clean_settings as stock_clean
from kos.db import Database, now
from kos.diaglog import DiagLog, cut
from kos.migrate import MigrationError
from kos.match import Matcher
from kos.repo import AppError, Conflict, Forbidden, Locked, NotFound, Repo, file_name, fnum, nar_label, nkey
from kos.auth import TooManyTries, Users, clean_name

ROOT = Path(__file__).resolve().parent
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/x-icon", ".ico")
class AdminOnly(AppError):
    """Only an admin may (sign-in on)."""


STATIC = ROOT / "static"
mimetypes.add_type("font/woff", ".woff")   # Windows does not always know these
mimetypes.add_type("font/woff2", ".woff2")
MAX_UPLOAD = 60 * 1024 * 1024


class App:
    def __init__(self, cfg, migrate=False):
        mssql = cfg.get("db", "mssql", fallback="").strip()
        pg = cfg.get("db", "postgres", fallback="").strip()
        # data_dir: the SQLite file, and always the stock snapshot, caches and copies made before an upgrade
        data_dir = Path(cfg.get("db", "data_dir", fallback="") or (ROOT / "data"))
        if not data_dir.is_absolute():
            data_dir = ROOT / data_dir
        data_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir = data_dir
        # Nastavitve → Diagnostični dnevnik: what the server and the browsers did (data/logs, 30 days)
        self.diag = DiagLog(data_dir / "logs")
        if pg:
            self.db = Database(pg_conn=pg, allow_migrate=migrate, backup_dir=data_dir)
        elif mssql:
            self.db = Database(mssql_conn=mssql, allow_migrate=migrate)
        else:
            self.db = Database(sqlite_path=data_dir / "kosovnice.sqlite")
        self.repo = Repo(self.db, ROOT / "data" / "materials_seed.csv")
        # sign-in (KOSOVNICE → Administracija): on unless config.ini says [server] prijava = ne
        self.signin = cfg.get("server", "prijava", fallback="da").strip().lower() not in ("ne", "no", "0", "false", "off")
        self.users = Users(self.db, self.repo)
        self.mcp = kos.mcp.Mcp(self)
        self.stock = Stock(self, self.data_dir)
        if self.signin:
            self.users.ensure_admin()
        conv = cfg.get("dwg", "converter", fallback="").strip()
        if conv:
            imports.DWG_CONVERTER = conv
        kos.cadcraft.set_data_dir(self.data_dir)     # a CADCraft updated from Nastavitve → Sistem lives in data/tools
        cc = cfg.get("dwg", "cadcraft", fallback="").strip()    # CADCraft: opens a DWG for SRAKA's engine (found by itself in /opt/cadcraft)
        if cc:
            imports.CADCRAFT_PATH = cc
        self._matcher = None
        self._matcher_key = None
        self.diag.write("start", f"Kosovnice {kos.VERSION} zagnane ({'PostgreSQL' if pg else 'SQL Server' if mssql else 'SQLite'}"
                                 f"{', s prijavo' if self.signin else ''})")

    @property
    def matcher(self):
        key = getattr(self.repo, "mver", 0)  # bumped whenever materials or recognition groups change
        if self._matcher is None or self._matcher_key != key:
            self._matcher = Matcher(self.repo.materials(), self.repo.groups)
            self._matcher_key = key
        return self._matcher


def _company_arg(v):
    """Company for an import: None = automatic, 0 = none, else its id."""
    if v in (None, "", "auto"):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def mat_pub(m, groups=None):
    out = {k: m.get(k) for k in ("id", "name", "ident", "unit_mass", "calc", "scrap", "category", "mat_short",
                                 "grade", "en", "din", "wnr", "note", "active", "sap_pending", "updated", "updated_by", "alt")}
    if groups:
        g = groups.group_of_name(m["name"])
        out["group"] = g["name"] if g else ""
        out["color"] = (g or {}).get("color") or ""
    return out


_PY_MSG = re.compile(r"invalid literal|could not convert|codec can't|Expecting |not enough values|too many values|"
                     r"is not in list|out of range|unconverted data|does not match format|Invalid isoformat|"
                     r"math domain|substring not found|empty separator", re.I)


def _internal(e):
    """A Python error text ("invalid literal for int() …") rather than one of the app's own messages."""
    return bool(_PY_MSG.search(str(e))) or not str(e)


_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_controls(v):
    """Every text of a request without control characters (NUL & co., not tab or new line): PostgreSQL can't store
    NUL, Excel refuses them all, and nobody types them – they come from pasted or broken data."""
    if isinstance(v, str):
        return _CTRL.sub("", v)
    if isinstance(v, dict):
        return {clean_controls(k): clean_controls(x) for k, x in v.items()}
    if isinstance(v, list):
        return [clean_controls(x) for x in v]
    return v


class Handler(BaseHTTPRequestHandler):
    server_version = "Kosovnice/" + kos.VERSION
    app: App = None

    # ------------------------------------------------------------ plumbing
    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (datetime.now().strftime("%H:%M:%S"), fmt % args))

    @property
    def peer(self):
        """The computer behind the request. Behind the HTTPS front (Caddy on the same server, deploy/ubuntu/https.sh)
        every request comes from 127.0.0.1 – then the address the front passes on counts (only from the same
        machine, so nobody can fake it from the network). Used for the password-guessing limit per computer."""
        ip = self.client_address[0] if self.client_address else ""
        fwd = self.headers.get("X-Forwarded-For", "") if self.headers else ""
        if fwd and ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            return fwd.split(",")[-1].strip() or ip
        return ip

    def send_response(self, code, message=None):
        self._status = code           # for the diagnostic log
        super().send_response(code, message)

    def who(self):
        """For the diagnostic log: the user (signed in: who it really is), the browser's id and the computer."""
        user = self.user if self.app.signin else unquote(self.headers.get("X-User") or "")[:60]
        return (user or None, cut(self.headers.get("X-Kos-Browser") or "", 40) or None, self.peer or None)

    def send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        if code >= 400 and isinstance(body, dict) and body.get("error"):
            self._err = str(body["error"])
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if getattr(self, "_cookie", None):    # a renewed or new sign-in
            self.send_header("Set-Cookie", self._cookie)
            self._cookie = None
        self.end_headers()
        # in pieces of 8 KB: some antivirus programs that inspect HTTP on the PC (seen with Avast) now and then
        # reset or stall one large write – the browser then misses a script file
        try:
            for i in range(0, len(body), 8192):
                self.wfile.write(body[i:i + 8192])
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            self.close_connection = True   # the browser went away (page closed, reloaded)

    def ok(self, body):
        self.send(200, body)

    def body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise AppError("Napačna dolžina zahteve.")
        if n < 0:
            raise AppError("Napačna dolžina zahteve.")
        if n > MAX_UPLOAD:
            raise AppError("Datoteka je prevelika.")
        return self.rfile.read(n) if n else b""

    def js(self):
        b = self.body()
        try:
            d = json.loads(b.decode("utf-8")) if b else {}
        except (UnicodeDecodeError, ValueError):
            raise AppError("Zahteva ni veljaven JSON.")
        if not isinstance(d, dict):
            raise AppError("Zahteva mora biti JSON objekt.")
        return clean_controls(d)

    @property
    def me(self):
        """The signed-in user (a dict), or None. Cached for the request; renews the cookie when it is getting old."""
        if not hasattr(self, "_me"):
            self._me = None
            ck = SimpleCookie()
            try:
                ck.load(self.headers.get("Cookie") or "")
            except Exception:  # noqa – a broken cookie header: not signed in
                pass
            if "kos_auth" in ck:
                u, renew = self.app.users.from_token(ck["kos_auth"].value)
                self._me = u
                if u and renew:
                    self._cookie = Users.cookie(self.app.users.token(u))
        return self._me

    @property
    def user(self):
        if self.app.signin:
            return (self.me or {}).get("name", "")
        return unquote(self.headers.get("X-User") or "")[:60]

    def require_admin(self, strict=False):
        """Shared settings: with sign-in only an admin; without it the old password for shared settings."""
        if self.app.signin:
            if not (self.me and self.me["is_admin"]):
                raise AdminOnly("To lahko spremeni samo skrbnik (KOSOVNICE → Administracija).")
            return True
        return self.repo.check_admin(self.admin_pw, strict)

    @property
    def repo(self):
        return self.app.repo

    def download(self, data, filename, ctype, inline=False):
        self.send(200, data, ctype, {"Content-Disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(filename)}",
                                     "X-Content-Type-Options": "nosniff"})

    def route(self, method):
        """One request; then the diagnostic log gets a line for every call that changes something, fails or is slow
        (reading calls and the log's own calls only when they fail or take long)."""
        self.__dict__.pop("_me", None)      # the handler can serve more requests on one connection
        self._cookie = None
        self._status, self._err, self._tb = 0, "", ""
        t0 = time.time()
        try:
            self._route(method)
        finally:
            self._log_call(method, (time.time() - t0) * 1000)

    def _log_call(self, method, ms):
        d = self.app.diag
        if not d.enabled:
            return
        url = urlparse(self.path)
        path = url.path.rstrip("/") or "/"
        if not (path.startswith("/api/") or path == "/mcp"):
            return
        st = self._status
        quiet = method == "GET" or path.startswith("/api/logs") or path == "/mcp"   # MCP tool calls get their own line
        if quiet and st < 400 and ms <= 2000:
            return
        try:
            u, b, c = self.who()
        except Exception:  # noqa – who it was is a nicety; the line still goes in
            u = b = c = None
        q = f"?{url.query}" if url.query else ""
        msg = f"{method} {path}{cut(q, 300)} {st} {ms:.0f} ms" + (f" – {cut(self._err, 300)}" if self._err else "")
        d.write("error" if st >= 500 else "api", msg, {"error": self._tb} if self._tb else None, u, b, c)

    def _route(self, method):
        url = urlparse(self.path)
        path = url.path.rstrip("/") or "/"
        qs = {k: v[-1] for k, v in parse_qs(url.query).items()}
        try:
            if path == "/mcp":
                return self.mcp(method)
            if method == "GET" and not path.startswith("/api/"):
                return self.static(path)
            if self.app.signin and not path.startswith("/api/auth/") and not self.me:
                return self.send(401, {"error": "Prijava je potrebna.", "need_signin": True})
            for pattern, meth, fn in ROUTES:
                if meth == method:
                    m = re.fullmatch(pattern, path)
                    if m:
                        args = [int(g) if g.isdigit() else g for g in m.groups()]
                        if any(isinstance(a, int) and a >= 2 ** 53 for a in args):
                            return self.send(404, {"error": "Ni najdeno."})   # no such id (and too big for the database)
                        return fn(self, qs, *args)
            self.send(404, {"error": "Ni najdeno."})
        except Conflict as e:
            self.send(409, {"error": str(e)})
        except NotFound as e:
            self.send(404, {"error": str(e)})
        except AdminOnly as e:
            self.send(403, {"error": str(e), "admin_only": True})
        except Forbidden as e:
            self.send(403, {"error": str(e), "need_password": True})
        except Locked as e:
            self.send(423, {"error": str(e), "locked": True})
        except AppError as e:
            self.send(400, {"error": str(e)})
        except ValueError as e:
            if _internal(e):
                self.log_message("neveljavna zahteva %s %s: %s", method, path, str(e)[:200])
                self.send(400, {"error": "Neveljavna zahteva: številka ali besedilo ni veljavno."})
            else:   # the app's own messages ("Datoteke … ni mogoče odpreti …")
                self.send(400, {"error": str(e)})
        except (KeyError, AttributeError, TypeError, OverflowError) as e:
            # nearly always data of the wrong shape sent to the API: one line in the log, a plain message back
            self.log_message("neveljavna zahteva %s %s: %s: %s", method, path, type(e).__name__, str(e)[:200])
            try:
                self.app.db.rollback()
            except Exception:  # noqa
                pass
            what = (f"manjka podatek »{e.args[0]}«" if isinstance(e, KeyError) and e.args else
                    "številka je prevelika" if isinstance(e, OverflowError) else "podatki niso prave oblike")
            self.send(400, {"error": f"Neveljavna zahteva: {what}."})
        except Exception as e:  # noqa
            traceback.print_exc()
            self._tb = cut(traceback.format_exc(), 6000)
            try:
                self.app.db.rollback()
            except Exception:  # noqa
                pass
            self.send(500, {"error": f"Napaka na strežniku: {e}"})

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PUT(self):
        self.route("PUT")

    def do_DELETE(self):
        self.route("DELETE")

    def static(self, path):
        rel = "index.html" if path == "/" else path.lstrip("/")
        if rel.startswith("static/"):
            rel = rel[7:]
        f = (STATIC / rel).resolve()
        if not str(f).startswith(str(STATIC.resolve())) or not f.is_file():
            f = STATIC / "index.html"
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        if ctype.startswith("text/") or "javascript" in ctype:
            ctype += "; charset=utf-8"
        self.send(200, f.read_bytes(), ctype)

    # ------------------------------------------------------------ meta / groups
    def meta(self, qs):
        cats = sorted({m["category"] for m in self.repo.materials() if m["category"]})
        cats_ordered = []  # in the order of the old Excel database (its green category buttons)
        for m in sorted(self.repo.materials(), key=lambda m: m["id"]):
            if m["category"] and m["category"] not in cats_ordered:
                cats_ordered.append(m["category"])
        probs = self.repo.problems()
        cat_info = {}
        for m in self.repo.materials():
            if m["category"]:
                cat_info.setdefault(m["category"], []).append(m)
        cat_stats = {}
        for c, ms in cat_info.items():
            calcs = [m["calc"] for m in ms]
            calc_t = max(set(calcs), key=calcs.count)
            sc = sorted(m["scrap"] or 0 for m in ms)
            cat_stats[c] = {"n": len(ms), "calc": calc_t, "scrap_median": sc[len(sc) // 2],
                            "scrap_default": self.repo.default_scrap(c, calc_t)}
        self.ok({"groups": self.repo.groups_public(), "categories": cats, "categories_ordered": cats_ordered,
                 "problems": len(probs), "cat_stats": cat_stats,
                 "materials": len(self.repo.materials()), "dialect": self.app.db.dialect,
                 "ident_floor": self.repo.setting("ident_floor", ""), "ods": bool(soffice_path()),
                 "version": kos.VERSION, "version_date": kos.VERSION_DATE,
                 "schema": self.app.db.schema_version, "schema_note": self.app.db.schema_note, "python": sys.version.split()[0],
                 "artikli": self.app.db.one("SELECT COUNT(*) AS n FROM artikli")["n"],
                 "narocila": self.app.db.one("SELECT COUNT(*) AS n FROM narocila")["n"],
                 "dwg": bool(imports.find_converter()), **imports.engine_info()})

    def groups_get(self, qs):
        self.ok(self.repo.groups_public())

    def groups_put(self, qs):
        self.require_admin()
        self.repo.save_groups(self.js(), self.user)
        self.ok(self.repo.groups_public())

    def groups_test(self, qs):
        """Full recognition as on import: shape (oblike) + material (pripone) + lookup in the base."""
        m, status, cands, info = self.app.matcher.match_row(qs.get("naziv", ""), qs.get("mat", ""))
        g = next((x for x in self.repo.groups.rows if x["name"] == info["group"]), {})
        self.ok({"naziv": info["target"], "shape": info.get("shape", ""), "group": info["group"],
                 "color": info["color"], "suffix": g.get("suffix") or "", "fallback": info["fallback"],
                 "notice": info["notice"], "status": status,
                 "material": mat_pub(m) if m and status != "unknown" else None,
                 "candidates": [mat_pub(c) for c in cands[:5]] if status != "ok" else []})

    def shapes_get(self, qs):
        self.ok(self.repo.shapes())

    def shapes_put(self, qs):
        self.require_admin()
        self.ok(self.repo.save_shapes(self.js(), self.user))

    def shapes_reset(self, qs):
        self.require_admin()
        self.repo.reset_shapes(self.user)
        self.ok(self.repo.shapes())

    @property
    def unlocked(self):
        return self.headers.get("X-Unlock") == "1"

    @property
    def admin_pw(self):
        return unquote(self.headers.get("X-Admin") or "")

    def company_get(self, qs):
        self.ok(self.repo.company())

    def company_put(self, qs):
        self.require_admin()
        self.ok(self.repo.save_company(self.js(), self.user, self.admin_pw, self.unlocked))
        self.app.stock._next = 0   # stock settings may have changed: look at the file on the next round

    # ---------------------------------------------------------------- printing an order's drawings
    def _risbe_dir(self, number):
        return orderdrw.risbe_dir(self.app, number)

    def risbe_plan(self, qs):
        """Which file prints for each selected drawing (and its sub-assembly drawings), what is skipped and why."""
        d = self.js()
        self.ok(orderdrw.plan(self.app, str(d.get("number") or "").strip(), d.get("drawings") or [], bool(d.get("subs")),
                              d.get("customer") or ""))

    def risbe_sheet(self, qs):
        """The drawn sheets of one file in the order's RISBE folder (converted and cached on first use)."""
        rel = qs.get("file", "")
        self.ok({"file": rel, "sheets": orderdrw.sheets(self.app, qs.get("number", ""), rel)})

    def printers_list(self, qs):
        """The server's printers (CUPS) for Nastavitve → Tiskanje → Tiskalniki; error text when there is no CUPS."""
        try:
            self.ok({"printers": printing.queues(), "error": ""})
        except printing.PrintError as e:
            self.ok({"printers": [], "error": str(e)})

    def risbe_print(self, qs):
        """Sheets of the order's drawings straight to the printer set for their format."""
        d = self.js()
        self.ok(orderdrw.print_items(self.app, str(d.get("number") or ""), str(d.get("paper") or ""),
                                     d.get("items") if isinstance(d.get("items"), list) else [], d.get("copies") or 1))

    # ---------------------------------------------------------------- folder cover (MAPA) template
    def mapa_get(self, qs):
        raw = self.repo.setting("mapa_template")
        t = json.loads(raw) if raw else mapa.default_template()
        if t is not None:
            t["custom"] = bool(raw)
        self.ok(t)

    def mapa_put(self, qs):
        self.require_admin()
        fname = qs.get("filename", "mapa.dxf")
        data = self.body()
        if fname.lower().endswith(".dwg"):
            data = imports.dwg_to_dxf(data)
        try:
            t = mapa.parse(data)
        except ValueError as e:
            raise AppError(str(e))
        with self.app.db.transaction():
            self.repo.set_setting("mapa_template", json.dumps(t))
            self.repo.log("company", 0, self.user, f"predloga mape: {fname}")
        t["custom"] = True
        self.ok(t)

    def mapa_delete(self, qs):
        self.require_admin()
        with self.app.db.transaction():
            self.app.db.exec("DELETE FROM settings WHERE k=?", ("mapa_template",))
            self.repo.log("company", 0, self.user, "predloga mape: privzeta")
        self.mapa_get(qs)

    def admin_check(self, qs):
        self.require_admin(strict=qs.get("strict") == "1")
        self.ok({"ok": True})

    def materials_apply_scrap(self, qs):
        from kos.repo import require_unlock
        self.require_admin()  # a settings action: also needs the password when one is set
        require_unlock(self.unlocked)
        d = self.js()
        sc = fnum(d.get("scrap"))
        if sc is None or not d.get("category"):
            raise AppError("Manjka kategorija ali izmet.")
        self.ok({"count": self.repo.apply_scrap(d["category"], sc, self.user)})

    def profiles_list(self, qs):
        comp = imports.load_companies(self.app.db)
        rows = self.app.db.q("SELECT id, signature, mapping, headers, company_id, updated FROM import_profiles")
        out = []
        for r in sorted(rows, key=lambda r: r["updated"] or "", reverse=True):
            try:
                heads = json.loads(r["headers"]) if r["headers"] else (r["signature"] or "").split("|")
                mapping = json.loads(r["mapping"] or "{}")
            except ValueError:
                heads, mapping = (r["signature"] or "").split("|"), {}
            co = comp.get(r["company_id"]) if r["company_id"] else None
            out.append({"id": r["id"], "signature": r["signature"], "headers": heads, "mapping": mapping, "updated": r["updated"],
                        "company_id": co["id"] if co else None, "company": co["name"] if co else ""})
        self.ok(out)

    def profile_delete(self, qs):
        d = self.js()
        with self.app.db.transaction():
            if d.get("id"):
                self.app.db.exec("DELETE FROM import_profiles WHERE id=?", (int(d["id"]),))
            else:
                self.app.db.exec("DELETE FROM import_profiles WHERE signature=?", (d.get("signature", ""),))
        self.ok({"ok": True})

    def profile_assign(self, qs):
        """A saved table layout goes to a company (or to none)."""
        d = self.js()
        cid = int(d.get("company_id") or 0) or None
        if cid and not self.app.db.one("SELECT id FROM import_companies WHERE id=?", (cid,)):
            raise AppError("Tega podjetja ni več.")
        with self.app.db.transaction():
            self.app.db.exec("UPDATE import_profiles SET company_id=? WHERE id=?", (cid, int(d.get("id") or 0)))
        self.ok({"ok": True})

    def sklop_suggestions(self, qs):
        """Sklopi offered on an order: its company's (by the customer) and the shared ones."""
        cid = str(qs.get("company") or "")
        self.ok(imports.sklop_suggestions(imports.load_companies(self.app.db), self.app.repo.company().get("sklopi"),
                                          str(qs.get("customer") or ""), int(cid) if cid.isdigit() else None))

    def companies_list(self, qs):
        comp = imports.load_companies(self.app.db)
        n = {}
        for r in self.app.db.q("SELECT company_id FROM import_profiles WHERE company_id IS NOT NULL"):
            n[r["company_id"]] = n.get(r["company_id"], 0) + 1
        self.ok(sorted((dict(c, layouts=n.get(c["id"], 0)) for c in comp.values()), key=lambda c: c["name"].upper()))

    def company_save(self, qs):
        """New or changed company profile: name, customer names (an order for them picks it) and reading rules."""
        d = self.js()
        name = re.sub(r"\s+", " ", str(d.get("name") or "")).strip()[:80]
        if not name:
            raise AppError("Vpiši ime podjetja.")
        cust = "; ".join(x for x in (re.sub(r"\s+", " ", p).strip()[:80] for p in re.split(r"[;\n]", str(d.get("customer") or ""))) if x)[:400]
        bad = next((e for e in map(imports.rule_error, imports.clean_rules(d.get("rules"), keep_bad=True)["replace"]) if e), "")
        if bad:
            raise AppError(f"Besede za materiale: {bad}.")
        rules = imports.clean_rules(d.get("rules"))
        cid = int(d.get("id") or 0)
        db = self.app.db
        same = [r for r in db.q("SELECT id, name FROM import_companies") if r["name"].strip().upper() == name.upper() and r["id"] != cid]
        if same:
            raise AppError(f"Podjetje »{name}« že obstaja.")
        data = {"name": name, "customer": cust, "rules": json.dumps(rules, ensure_ascii=False), "updated": now(), "who": self.user}
        with db.transaction():
            if cid:
                if not db.one("SELECT id FROM import_companies WHERE id=?", (cid,)):
                    raise AppError("Tega podjetja ni več.")
                db.update("import_companies", cid, data)
            else:
                cid = db.insert("import_companies", data)
            if d.get("layout_signature"):
                # created from the import panel: the table on screen becomes this company's layout right away
                r = db.one("SELECT id FROM import_profiles WHERE signature=?", (d["layout_signature"],))
                if r:
                    db.exec("UPDATE import_profiles SET company_id=? WHERE id=?", (cid, r["id"]))
        self.ok(dict(imports.load_companies(db)[cid]))

    def companies_export(self, qs):
        cid = int(qs.get("id") or 0) or None
        data = imports.export_profiles(self.app.db, cid)
        if cid and not data["companies"]:
            raise AppError("Tega podjetja ni več.")
        name = re.sub(r"[^\w\- ]+", "", data["companies"][0]["name"]).strip() if cid else "vsa podjetja"
        self.download(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"),
                      f"Kosovnice profili - {name} - {now()[:10]}.json", "application/json; charset=utf-8")

    def companies_import(self, qs):
        mode = qs.get("mode", "check")
        if mode not in ("check", "new", "replace"):
            raise AppError("Neznan način uvoza.")
        if mode == "replace":
            self.require_admin()  # overwriting companies that exist (rules, print settings) is for an admin
        try:
            data = clean_controls(json.loads(self.body().decode("utf-8-sig")))
        except (ValueError, UnicodeDecodeError):
            raise AppError("Datoteka ni JSON – izberi datoteko, ki jo je izvozila Kosovnice.")
        try:
            with self.app.db.transaction():
                rep = imports.import_profiles(self.app.db, data, mode, self.user)
        except ValueError as e:
            raise AppError(str(e))
        self.ok(rep)

    def company_delete(self, qs):
        self.require_admin()      # deleting a company (its rules and print settings) is for an admin
        cid = int(self.js().get("id") or 0)
        with self.app.db.transaction():
            self.app.db.exec("UPDATE import_profiles SET company_id=NULL WHERE company_id=?", (cid,))
            self.app.db.exec("DELETE FROM import_companies WHERE id=?", (cid,))
        self.ok({"ok": True})

    def settings_put(self, qs):
        self.require_admin()
        d = self.js()
        if "ident_floor" in d:
            v = re.sub(r"\D", "", str(d["ident_floor"]))
            with self.app.db.transaction():
                self.repo.set_setting("ident_floor", v or "0")
        self.ok({"ok": True})

    # ------------------------------------------------------------ materials
    def materials_list(self, qs):
        q = qs.get("q", "").strip()
        mats = self.app.matcher.search(q, limit=100000) if q else sorted(
            self.repo.materials(qs.get("all") == "1"), key=lambda m: (m["category"] or "", m["id"]))
        if qs.get("cat"):
            mats = [m for m in mats if m["category"] == qs["cat"]]
        if qs.get("group"):
            mats = [m for m in mats if (self.repo.groups.group_of_name(m["name"]) or {}).get("name") == qs["group"]]
        if qs.get("issues") == "1":
            ids = set()
            for p in self.repo.problems():
                ids |= set(p["ids"])
            mats = [m for m in mats if m["id"] in ids]
        if qs.get("noident") == "1":
            mats = [m for m in mats if not m["ident"]]
        if qs.get("pending") == "1":
            mats = [m for m in mats if m["sap_pending"]]
        lim = int(qs.get("limit", 300))
        probs = {}
        for p in self.repo.problems():
            for i in p["ids"]:
                probs.setdefault(i, []).append(p["type"])
        items = []
        for m in mats[:lim]:
            d = mat_pub(m, self.repo.groups)
            d["problems"] = sorted(set(probs.get(m["id"], [])))
            items.append(d)
        self.ok({"total": len(mats), "items": items})

    def material_get(self, qs, mid):
        m = self.repo.material(mid)
        if not m:
            return self.send(404, {"error": "Material ne obstaja."})
        d = mat_pub(m, self.repo.groups)
        d["usage"] = self.repo.material_usage(mid)
        d["same_name"] = [mat_pub(x) for x in self.repo.materials() if nkey(x["name"]) == nkey(m["name"]) and x["id"] != mid]
        d["problems"] = [p for p in self.repo.problems() if mid in p["ids"]]
        d["history"] = self.repo.history("material", mid, 20)
        self.ok(d)

    def material_save(self, qs, mid=None):
        mid = self.repo.save_material(self.js(), mid, self.user, self.unlocked)
        self.material_get({}, mid)

    def material_propose(self, qs):
        self.ok(self.repo.new_material_proposal(qs.get("name", "")))

    def material_suggest_ident(self, qs):
        self.ok({"ident": self.repo.suggest_ident()})

    def materials_export(self, qs):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Materiali"
        cols = ["id", "name", "ident", "mat_short", "unit_mass", "calc", "scrap", "category", "grade", "en", "din",
                "wnr", "note", "active", "sap_pending", "alt"]
        ws.append(cols)
        from kos.xlsx import _clean
        for m in sorted(self.repo.materials(True), key=lambda m: m["id"]):
            ws.append([_clean(m[c]) for c in cols])
            for cell in ws[ws.max_row]:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    cell.data_type = "s"      # a name like "=1+1" stays text, never a formula
        buf = io.BytesIO()
        wb.save(buf)
        self.download(buf.getvalue(), f"materiali_{datetime.now():%Y%m%d}.xlsx",
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def materials_import(self, qs):
        """XLSX/CSV with the export's columns: rows with id update, rows without id are added.
        ?apply=1 writes; otherwise returns the changes for review."""
        sheets = imports.read_sheets(qs.get("filename", "materiali.xlsx"), self.body())
        rows = sheets[0][1]
        if not rows:
            raise AppError("Datoteka je prazna.")
        head = [str(h).strip().lower() for h in rows[0]]
        if "name" not in head and "naziv" in head:
            head = ["name" if h == "naziv" else h for h in head]
        if "name" not in head:
            raise AppError("Manjka stolpec 'name' (ali 'naziv').")
        new, changed, errors = [], [], []
        for i, r in enumerate(rows[1:], start=2):
            d = {h: (r[k] if k < len(r) else "") for k, h in enumerate(head)}
            if not str(d.get("name", "")).strip():
                continue
            mid = int(fnum(d.get("id")) or 0) or None
            old = self.repo.material(mid) if mid else None
            if old:
                merged = dict(old)
                merged.update({k: v for k, v in d.items() if k in old and k != "id" and str(v).strip() != ""})
                diff = {k: [old[k], merged[k]] for k in ("name", "ident", "unit_mass", "calc", "scrap", "mat_short", "category")
                        if str(old[k]) != str(merged[k]) and not (fnum(old[k]) is not None and fnum(old[k]) == fnum(merged[k]))}
                if diff:
                    changed.append({"id": mid, "name": merged["name"], "diff": diff, "data": merged})
            else:
                if not d.get("unit_mass") or not d.get("calc"):
                    prop = self.repo.new_material_proposal(d["name"])
                    d.setdefault("unit_mass", prop["unit_mass"])
                    d["unit_mass"] = d.get("unit_mass") or prop["unit_mass"]
                    d["calc"] = d.get("calc") or prop["calc"]
                    d["category"] = d.get("category") or prop["category"]
                    d["scrap"] = d.get("scrap") or prop["scrap"]
                if not fnum(d.get("unit_mass")):
                    errors.append(f"Vrstica {i}: {d['name']} – manjka masa")
                    continue
                new.append({"name": d["name"], "data": d})
        # check every row the same way saving would (IDENT format and uniqueness, names, masses) before anything is written
        names = {}
        for c in changed:
            try:
                self.repo.material_row(c["data"], c["id"], self.user, True)
            except AppError as e:
                errors.append(f"{c['name']}: {e}")
        for n in new:
            k = nkey(n["name"])
            if k in names:
                errors.append(f"{n['name']}: v datoteki je dvakrat")
            names[k] = 1
            try:
                self.repo.material_row(n["data"], None, self.user, True)
            except AppError as e:
                errors.append(f"{n['name']}: {e}")
        if qs.get("apply") == "1":
            if errors:
                raise AppError("Najprej popravi napake.")
            if any(k in c["diff"] for c in changed for k in ("unit_mass", "calc", "scrap")):
                from kos.repo import require_unlock
                require_unlock(self.unlocked)
            for c in changed:
                self.repo.save_material(c["data"], c["id"], self.user, True)
            for n in new:
                self.repo.save_material(n["data"], None, self.user)
        self.ok({"new": [n["name"] for n in new], "changed": [{k: c[k] for k in ("id", "name", "diff")} for c in changed],
                 "errors": errors, "applied": qs.get("apply") == "1"})

    def problems(self, qs):
        self.ok(self.repo.problems())

    # ------------------------------------------------------------ search (grid autocomplete)
    def search(self, qs):
        q = qs.get("q", "")
        mats = [mat_pub(m, self.repo.groups) for m in self.app.matcher.search(q, limit=int(qs.get("limit", 15)))]
        arts = []
        if qs.get("artikli", "1") == "1" and len(q.strip()) >= 2:
            arts = [{"id": a["id"], "drawing_no": a["drawing_no"], "drawing_name": a["drawing_name"],
                     "artikel_no": a["artikel_no"], "n_lines": a["n_lines"]}
                    for a in self.repo.search_artikli(q, 8) if a["id"] != int(qs.get("exclude", 0) or 0)]
        self.ok({"materials": mats, "artikli": arts})

    # ------------------------------------------------------------ artikli
    def artikli_attention(self, qs):
        self.ok(self.repo.artikli_attention())

    # ------------------------------------------------------------ sign-in and users (Administracija)
    def auth_state(self, qs):
        if not self.app.signin:
            return self.ok({"required": False, "user": None, "default_admin": False})
        self.ok({"required": True, "user": Users.view(self.me) if self.me else None,
                 "default_admin": self.app.users.default_admin_open()})

    # ------------------------------------------------------------ diagnostic log (Nastavitve → Diagnostični dnevnik)
    def logs_settings(self, qs):
        self.ok(self.app.diag.summary())

    def logs_switch(self, qs):
        d = self.js()
        self.require_admin()
        self.app.diag.set_enabled(bool(d.get("enabled")), self.user or cut(d.get("by"), 100) or None)
        self.ok(self.app.diag.summary())

    def logs_client(self, qs):
        """The browsers' own events: what was opened, done and what failed there."""
        d = self.js()
        if self.app.diag.enabled:
            u, b, c = self.who()
            evs = d.get("events") if isinstance(d.get("events"), list) else []
            for e in evs[:500]:
                if isinstance(e, dict):
                    self.app.diag.write(f"ui:{cut(e.get('kind'), 30)}", cut(e.get("msg"), 2000), e.get("data"),
                                        u or cut(d.get("user"), 100) or None, b or cut(d.get("browser"), 40) or None, c, cut(e.get("t"), 40))
        self.send(204, b"")

    def logs_report(self, qs):
        """Prijavi težavo: a marked line at this moment, with what this browser did just before."""
        d = self.js()
        text = str(d.get("text") or "").strip()
        if not text:
            raise AppError("Napiši, kaj je šlo narobe.")
        if not self.app.diag.enabled:
            raise Conflict("Dnevnik je izklopljen (Nastavitve → Diagnostični dnevnik).")
        u, b, c = self.who()
        self.app.diag.write("REPORT", f"PRIJAVLJENA TEŽAVA: {cut(text, 3000)}", d.get("context"), u, b, c)
        self.ok({"ok": True})

    def logs_download(self, qs):
        # with sign-in only an admin: the log holds what everybody did (without sign-in nobody is told apart anyway)
        if self.app.signin:
            self.require_admin()
        try:
            days = max(1, min(30, int(str(qs.get("days") or 3))))
        except ValueError:
            days = 3
        self.download(self.app.diag.zip(days), f"kosovnice-dnevnik-{datetime.now():%Y%m%d-%H%M}-{days}d.zip", "application/zip")

    def _signin_who(self, name):
        """The name typed on a failed sign-in goes into the log only when it is a user's name: a password typed
        into the name field by mistake must not end up in a file that is sent around."""
        try:
            u = self.app.users.by_name(clean_name(name) or "")
        except Exception:
            u = None
        return f"»{u['name']}«" if u else "neznano ime"

    def auth_signin(self, qs):
        if not self.app.signin:
            return self.send(404, {"error": "Prijava ni vklopljena."})
        d = self.js()
        try:
            u = self.app.users.sign_in(d.get("name"), d.get("password"), self.peer)
        except TooManyTries as e:
            self.app.diag.write("auth", f"Prijava zavrnjena za {self._signin_who(d.get('name'))} (preveč poskusov)", client=self.peer)
            return self.send(429, {"error": str(e), "retry_after": e.seconds})
        if not u:
            self.app.diag.write("auth", f"Prijava zavrnjena za {self._signin_who(d.get('name'))}", client=self.peer)
            return self.send(401, {"error": "Ime ali geslo ni pravo."})
        self._cookie = Users.cookie(self.app.users.token(u))
        self.app.diag.write("auth", f"{u['name']} se je prijavil", user=u["name"], browser=self.who()[1], client=self.peer)
        self.ok(Users.view(u))

    def auth_signout(self, qs):
        if self.me:
            self.app.diag.write("auth", f"{self.me['name']} se je odjavil", user=self.me["name"], browser=self.who()[1], client=self.peer)
        self._cookie = Users.cookie("", clear=True)
        self.ok({"ok": True})

    def auth_password(self, qs):
        if not (self.app.signin and self.me):
            return self.send(401, {"error": "Prijava je potrebna.", "need_signin": True})
        d = self.js()
        u = self.app.users.set_own_password(self.me, d.get("current"), d.get("password") or "")
        self._cookie = Users.cookie(self.app.users.token(u))   # this browser stays signed in, the others are signed out
        self.ok(Users.view(u))

    # ------------------------------------------------------------ MCP: AI agents (kos/mcp.py)
    def mcp(self, method):
        """POST /mcp – one JSON-RPC message from an AI agent; the agent's key (Bearer) says which user it is."""
        M = self.app.mcp
        if not M.enabled():
            return self.send(404, {"error": "MCP ni vklopljen (KOSOVNICE → Administracija → AI dostop)."})
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != (self.headers.get("Host") or ""):
            return self.send(403, {"error": "Origin not allowed."})   # a web page in a browser must not reach it
        if method != "POST":
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        u = M.user_for(self.headers.get("Authorization"))
        if not u:
            self.send_response(401)
            body = json.dumps({"error": "Manjka ali napačen ključ (Authorization: Bearer kos_…)."}).encode()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("WWW-Authenticate", 'Bearer realm="kosovnice"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        try:
            msg = json.loads(self.body().decode("utf-8") or "null")
        except (UnicodeDecodeError, ValueError):
            return self.send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
        base = f"http://{self.headers.get('Host') or 'localhost'}"
        msgs = msg if isinstance(msg, list) else [msg]
        out = []
        for m in msgs:
            if isinstance(m, dict) and m.get("method") == "tools/call":
                args = json.dumps((m.get("params") or {}).get("arguments") or {}, ensure_ascii=False)
                self.log_message("MCP %s: %s %s", u["name"], (m.get("params") or {}).get("name"), args[:160])
                self.app.diag.write("mcp", f"AI ({u['name']}): {(m.get('params') or {}).get('name')} {cut(args, 300)}", user=u["name"], client=self.peer)
            try:
                r = M.handle(m, u, base)
            except Exception as e:  # noqa – one broken call must not take the connection with it
                traceback.print_exc()
                self.app.db.rollback()
                r = {"jsonrpc": "2.0", "id": m.get("id") if isinstance(m, dict) else None,
                     "error": {"code": -32603, "message": f"Internal error: {type(e).__name__}"}}
            if r is not None:
                out.append(r)
        if not out:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send(200, out if isinstance(msg, list) else out[0])

    def mcp_state(self, qs):
        self._admin_users()
        M = self.app.mcp
        self.ok({"enabled": M.enabled(), "print": M.print_allowed(), "url": f"http://{self.headers.get('Host') or 'localhost'}/mcp",
                 "tokens": M.tokens(), "tools": [{"name": t["name"], "title": t["title"]} for t in M.tools()]})

    def mcp_put(self, qs):
        self._admin_users()
        d = self.js()
        if "enabled" in d:
            self.app.mcp.set_enabled(bool(d.get("enabled")), self.user)
        if "print" in d:
            self.app.mcp.set_print(bool(d.get("print")), self.user)
        self.mcp_state(qs)

    def mcp_token_add(self, qs):
        self._admin_users()
        d = self.js()
        token, tid = self.app.mcp.add_token(d.get("name"), d.get("user_id"), self.user)
        self.ok({"id": tid, "token": token})

    def mcp_token_delete(self, qs, tid):
        self._admin_users()
        self.app.mcp.remove_token(tid, self.user)
        self.ok({"ok": True})

    def _admin_users(self):
        if not self.app.signin:
            raise AppError("Prijava ni vklopljena (config.ini: [server] prijava = ne).")
        self.require_admin()

    def users_list(self, qs):
        self._admin_users()
        self.ok([Users.view(u) for u in self.app.users.all()])

    def users_add(self, qs):
        self._admin_users()
        self.ok(Users.view(self.app.users.add(self.js(), self.user)))

    def users_put(self, qs, uid):
        self._admin_users()
        u = self.app.users.update(uid, self.js(), self.user)
        if uid == self.me["id"]:
            self._cookie = Users.cookie(self.app.users.token(u))   # changing yourself keeps you signed in here
        self.ok(Users.view(u))

    def users_delete(self, qs, uid):
        self._admin_users()
        if uid == self.me["id"]:
            raise AppError("Sebe ne moreš odstraniti.")
        self.app.users.remove(uid, self.user)
        self.ok({"ok": True})

    def advanced_search(self, qs):
        self.ok(self.repo.advanced_search(qs))

    def material_search(self, qs):
        self.ok(self.repo.material_search(qs.get("q", ""), qs.get("key") or None))

    def artikli_list(self, qs):
        self.ok(self.repo.search_artikli(qs.get("q", ""), int(qs.get("limit", 60))))

    def artikel_get(self, qs, aid):
        a = self.repo.artikel_full(aid)
        if not a:
            return self.send(404, {"error": "Artikel ne obstaja."})
        self._with_state(a)
        self.ok(a)

    def _with_state(self, a):
        """The state the order screen shows for this artikel (also looks into its sub-assemblies)."""
        st, rep = self.repo._art_state(a["id"])
        a["state"], a["state_issues"], a["state_n"] = st, rep["issues"][:15], len(rep["issues"])

    def artikel_save(self, qs, aid=None):
        d = self.js()
        adopted = None if aid else self.repo.empty_artikel_for(d.get("drawing_no"))
        aid = self.repo.save_artikel(d, aid, self.user, d.get("base_updated"))
        a = self.repo.artikel_full(aid)
        self._with_state(a)
        if adopted:
            # tells the screen the kosovnica went into the artikel the order had already created
            a["adopted"] = {"orders": [n["label"] for n in a.get("used_in_nar", [])]}
        self.ok(a)

    def artikel_delete(self, qs, aid):
        self.repo.delete_artikel(aid, self.user)
        self.ok({"ok": True})

    def artikli_delete(self, qs):
        ids = self.js().get("ids")
        if not isinstance(ids, list) or not ids:
            raise AppError("Ni izbranih artiklov.")
        if len(ids) > 1000:
            raise AppError("Naenkrat lahko izbrišeš največ 1000 artiklov.")
        self.ok(self.repo.delete_artikli(ids, self.user))

    def artikel_copy(self, qs, aid):
        self.ok({"id": self.repo.copy_artikel(aid, self.js().get("drawing_no", ""), self.user)})

    def artikel_from_positions(self, qs, aid):
        self.ok({"id": self.repo.artikel_from_positions(aid, self.js().get("positions", []), self.user)})

    def artikel_report(self, qs, aid):
        self.ok(self.app.stock.annotate(self.repo.report_artikel(aid, fnum(qs.get("n")) or 1)))

    def _export(self, qs, rep, title, subtitle, kind, fname, head=None):
        """Export as the user set it in Nastavitve → Osebno → Izvoz (sent as query parameters)."""
        n = fnum(qs.get("n")) or 1
        fmt = qs.get("fmt", "xlsx")
        if qs.get("date") == "1":
            fname += f" {datetime.now():%Y-%m-%d}"
        if fmt == "csv":
            return self.download(xlsx.export_csv(rep, n), fname + ".csv", "text/csv; charset=utf-8")
        opts = {"sheets": [x for x in qs.get("sheets", "kos,odpis").split(",") if x],
                "values": qs.get("vals") == "1", "colors": qs.get("col", "1") == "1",
                "company": self.repo.company()["print"].get("company") or "",
                "bruto": "odpis" if qs.get("bruto") == "odpis" else "kos", "head": head}
        data = xlsx.export(rep, title, subtitle, n, kind, opts, self.repo.materials(include_inactive=True))
        if fmt == "ods":
            return self.download(_convert(data, "ods"), fname + ".ods", "application/vnd.oasis.opendocument.spreadsheet")
        if fmt == "xls":
            return self.download(_convert(data, "xls"), fname + ".xls", "application/vnd.ms-excel")
        self.download(data, fname + ".xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def artikel_xlsx(self, qs, aid):
        rep = self.repo.report_artikel(aid, 1)
        a = rep["root"]
        self._export(qs, rep, a["drawing_no"], a["drawing_name"] + (f"  (artikel {a['artikel_no']})" if a["artikel_no"] else ""),
                     "ARTIKEL", file_name(self.repo.company()["files"]["artikel"],
                                          {"naziv": a["drawing_name"], "risba": a["drawing_no"], "artikel": a["artikel_no"]}),
                     (a["drawing_name"], a["drawing_no"], a["artikel_no"]))

    def attachment_add(self, qs, aid):
        if not self.repo.artikel(aid, with_lines=False):
            return self.send(404, {"error": "Artikel ne obstaja."})
        name = qs.get("filename", "datoteka")
        self.repo.add_attachment(aid, name, mimetypes.guess_type(name)[0] or "application/octet-stream",
                                 self.body(), self.user)
        self.ok({"ok": True})

    def attachment_get(self, qs, att):
        a = self.repo.attachment(att)
        if not a:
            return self.send(404, {"error": "Ni datoteke."})
        mime = a["mime"] or "application/octet-stream"
        safe = mime in ("application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp")
        if not safe:  # never show uploaded HTML/SVG/scripts inside the app – download only
            mime = "application/octet-stream"
        self.download(bytes(a["data"]), a["filename"], mime, qs.get("inline") == "1" and safe)

    # ------------------------------------------------------------ import
    def import_preview(self, qs):
        fname = qs.get("filename", "uvoz.xlsx")
        data = self.body()
        tok = imports.store_upload(fname, data)
        prev = imports.preview(self.app.db, self.repo, self.app.matcher, fname, data,
                               purpose=qs.get("purpose", "artikel"), company=_company_arg(qs.get("company")),
                               customer=qs.get("customer", ""), way=qs.get("way") or None)
        prev["token"] = tok
        prev["filename"] = fname
        self.ok(prev)

    def import_part(self, qs):
        """One laser-part DXF (e.g. 1561-12-13_P1_3KOS.dxf): position, pieces and the exact area of its contour."""
        fname = qs.get("filename", "del.dxf")
        name = dxfgeom.parse_part_name(fname)
        try:
            data = self.body()
            if fname.lower().endswith(".dwg"):          # closed format: converted to DXF by ODA File Converter first
                data = imports.dwg_to_dxf(data)
            geo = dxfgeom.part_geometry(data)
            err = ""
        except ValueError as e:
            geo, err = None, str(e)
        except Exception:  # noqa – a broken file must not stop the other files
            geo, err = None, "DXF ni mogoče prebrati."
        self.ok({"filename": fname, "name": name, "geo": geo, "error": err})

    def import_remap(self, qs):
        d = self.js()
        fname, data = imports.UPLOADS.get(d["token"], (None, None))
        if data is None:
            raise AppError("Datoteka ni več na voljo – naloži jo znova.")
        prev = imports.preview(self.app.db, self.repo, self.app.matcher, fname, data,
                               mapping_override=d.get("mapping"), sheet=d.get("sheet"),
                               purpose=d.get("purpose", "artikel"), company=_company_arg(d.get("company")),
                               customer=d.get("customer") or "", way=d.get("way") or None)
        prev["way"] = d.get("way") or None      # a reading chosen in the review stays when a column is changed
        prev["token"] = d["token"]
        prev["filename"] = fname
        self.ok(prev)

    def import_profile(self, qs):
        d = self.js()
        cid = d.get("company_id", False)
        if cid not in (False, None):
            cid = int(cid or 0) or None
            if cid and not self.app.db.one("SELECT id FROM import_companies WHERE id=?", (cid,)):
                cid = False
        imports.save_profile(self.app.db, d["signature"], {int(k): v for k, v in d["mapping"].items() if v},
                             headers=d.get("headers") if isinstance(d.get("headers"), list) else None, company_id=cid)
        self.ok({"ok": True})

    def import_attach(self, qs):
        d = self.js()
        fname, data = imports.UPLOADS.get(d["token"], (None, None))
        if data is not None and self.repo.company()["files"].get("keep_imports"):
            self.repo.add_attachment(int(d["artikel_id"]), fname, mimetypes.guess_type(fname)[0] or "application/octet-stream",
                                     data, self.user)
        self.ok({"ok": True})

    def import_legacy_order(self, qs):
        """Apply an old KOSOVNICA of a whole machine: artikli for every drawing + an order."""
        d = self.js()
        prev, existing = d["preview"], d.get("existing", "link")
        lines = []
        created, filled, linked, notes = [], [], [], []
        # check the order first, so nothing is written when the order can't take the import
        nid = int(d.get("narocilo_id") or 0) or None
        if nid:
            cur = self.repo.narocilo(nid)
            if not cur:
                raise AppError("Naročilo ne obstaja.")
            if cur["status"] == "potrjeno":
                raise AppError("Naročilo je potrjeno. Za uvoz ga najprej odkleni.")
        else:
            number, offer_no = str(d.get("number") or "").strip(), str(d.get("offer_no") or "").strip()
            if not (number or offer_no):
                raise AppError("Vpiši številko naročila (ali številko ponudbe, če je to ponudba).")
            for r in self.app.db.q("SELECT number, offer_no FROM narocila"):
                for v in (number, offer_no):
                    if v and nkey(v) in (nkey(r["number"]), nkey(r["offer_no"])):
                        raise AppError(f"{v} že obstaja.")
        label = nar_label(cur) if nid else (str(d.get("number") or "").strip() or str(d.get("offer_no") or "").strip())

        def art_lines(src):
            out = []
            for l in src:
                m = l.get("material")
                row = {"pos": l.get("pos"), "qty": l.get("qty"), "length": l.get("length"), "width": l.get("width"),
                       "d_out": l.get("d_out"), "d_in": l.get("d_in"), "corr": l.get("corr"),
                       "mat_text": l.get("mat_raw"), "source": "stara kosovnica"}
                if m:
                    row["material_id"] = m["id"]
                    row["flag"] = "ambiguous" if l.get("status") == "ambiguous" else ""
                else:
                    row.update(naziv=l.get("target") or l.get("naziv_raw"), unit_mass=l.get("unit_mass"),
                               calc=l.get("calc") or ("B" if l.get("width") or l.get("d_out") else "A"), flag="unknown")
                if l.get("notice"):
                    row["note"] = l["notice"]
                out.append(row)
            return out
        # check every artikel and the order's quantities before anything is written
        def plan(dr):
            """-> (existing artikel or None, what to do: new / fill / link / overwrite)"""
            ex = self.repo.artikel_by_drawing(dr["drawing_no"])
            if not ex:
                return None, "new"
            if self.repo.empty_artikel_for(dr["drawing_no"]):
                return ex, "fill"       # e.g. typed into the order first: the file brings its kosovnica
            return ex, "link" if existing == "link" else "overwrite"

        for dr in prev["drawings"]:
            if (fnum(dr.get("qty")) or 0) <= 0:
                raise AppError(f"Risba {dr.get('drawing_no')}: kos mora biti večji od 0.")
            ex, what = plan(dr)
            if what != "link":
                self.repo.check_artikel({"drawing_no": dr["drawing_no"], "drawing_name": dr["name"],
                                         "lines": art_lines(dr["lines"])}, ex["id"] if ex else None)
        if prev.get("machine_lines"):
            self.repo.check_artikel({"drawing_no": f"{label}-SKUPNO", "lines": art_lines(prev["machine_lines"])},
                                    (self.repo.artikel_by_drawing(f"{label}-SKUPNO") or {}).get("id"))
        for dr in prev["drawings"]:
            ex, what = plan(dr)
            if what == "link":
                aid = ex["id"]
                linked.append(ex["drawing_no"])
            else:
                data = {"drawing_no": dr["drawing_no"], "drawing_name": dr["name"], "lines": art_lines(dr["lines"]),
                        "_log": "kosovnica uvožena iz stare kosovnice" if ex else "uvoženo iz stare kosovnice"}
                if ex:   # the artikel number (and a name the file lacks) stay as they were
                    data["drawing_no"] = ex["drawing_no"]
                    data["artikel_no"] = ex.get("artikel_no") or ""
                    data["drawing_name"] = dr["name"] or ex.get("drawing_name") or ""
                    if what == "fill":
                        data["base_updated"] = ex.get("updated")
                aid = self.repo.save_artikel(data, ex["id"] if ex else None, self.user,
                                             base_updated=data.pop("base_updated", None))
                (created if what == "new" else filled).append(ex["drawing_no"] if ex else dr["drawing_no"])
            lines.append({"artikel_id": aid, "drawing_no": dr["drawing_no"], "name": dr["name"], "qty": dr["qty"],
                          "pos": str(len(lines) + 1)})
        if prev.get("machine_lines"):
            dn = f"{label}-SKUPNO"
            ex = self.repo.artikel_by_drawing(dn)          # a second import into the same order reuses it
            aid = self.repo.save_artikel({"drawing_no": dn, "drawing_name": "pozicije brez risbe",
                                          "lines": art_lines(prev["machine_lines"])}, ex["id"] if ex else None, self.user)
            lines.insert(0, {"artikel_id": aid, "drawing_no": dn, "name": "pozicije brez risbe", "qty": 1, "pos": "0"})
        if nid:  # append to an existing order
            have = {l["artikel_id"] for l in cur["lines"]}
            filecnt = {l["artikel_id"]: l for l in lines}
            for l in cur["lines"]:   # the order already has this drawing: its quantity stays, a different one is reported
                f = filecnt.get(l["artikel_id"])
                if f and abs((fnum(l.get("qty")) or 0) - (fnum(f["qty"]) or 0)) > 1e-9:
                    notes.append(f"{l['drawing_no']}: v naročilu ostane {fnum(l['qty']):g} kos (v datoteki {fnum(f['qty']):g}).")
            lines = [{k: l.get(k) for k in ("pos", "drawing_no", "name", "artikel_no", "artikel_id", "qty", "note", "sklop")}
                     for l in cur["lines"]] + [l for l in lines if l["artikel_id"] not in have]
            # everything of the order stays (SKLOPI, due date, customer's order number, offer number); only lines are added
            nid, _ = self.repo.save_narocilo({"number": cur["number"], "offer_no": cur.get("offer_no") or "",
                                              "name": cur["name"] or prev.get("machine_name", ""),
                                              "customer": cur["customer"], "note": cur["note"], "lines": lines,
                                              "due_date": cur.get("due_date") or "", "customer_ref": cur.get("customer_ref") or "",
                                              "sklopi": self.repo._sklopi_of(cur)}, nid, self.user)
        else:
            nid, _ = self.repo.save_narocilo({"number": d.get("number") or "", "offer_no": d.get("offer_no") or "",
                                              "name": d.get("name") or prev.get("machine_name", ""),
                                              "customer": d.get("customer", ""), "due_date": d.get("due_date", ""),
                                              "lines": lines}, None, self.user)
        self.ok({"id": nid, "created": created, "filled": filled, "linked": linked, "notes": notes})

    # ------------------------------------------------------------ naročila
    # ---- CADCraft (opens DWG for SRAKA's engine): Nastavitve → Sistem
    def cadcraft_status(self, qs):
        self.require_admin()
        self.ok(kos.cadcraft.status())

    def cadcraft_check(self, qs):
        self.require_admin()
        try:
            rel = kos.cadcraft.latest()
        except ValueError as e:
            raise AppError(str(e))
        a = kos.cadcraft.active()
        rel["newer"] = bool(rel["version"]) and (not a or kos.cadcraft._vkey(rel["version"]) > kos.cadcraft._vkey(a["version"]))
        rel["installed"] = any(v["version"] == rel["version"] for v in kos.cadcraft.versions())
        self.ok(rel)

    def cadcraft_update(self, qs):
        self.require_admin()
        from kos import imports
        if imports.CADCRAFT_PATH:
            raise AppError("CADCraft je določen v config.ini ([dwg] cadcraft) – posodobi ga tam.")
        try:
            rel = kos.cadcraft.latest()
        except ValueError as e:
            raise AppError(str(e))
        if not kos.cadcraft.start_update(rel, log=lambda m: self.app.diag.write("sistem", m, user=self.user)):
            raise Conflict("Posodobitev že teče.")
        self.ok(kos.cadcraft.status())

    def cadcraft_use(self, qs):
        self.require_admin()
        v = str(self.js().get("version") or "")
        try:
            kos.cadcraft.use(v)
        except ValueError as e:
            raise AppError(str(e))
        self.app.diag.write("sistem", f"CADCraft: uporabljen {v}", user=self.user)
        self.ok(kos.cadcraft.status())

    def narocila_list(self, qs):
        self.ok(self.repo.search_narocila(qs.get("q", ""), qs.get("status", ""), qs.get("kind", "")))

    def narocila_next_offer(self, qs):
        self.ok({"offer_no": self.repo.next_offer_no()})

    def artikel_states(self, qs):
        self.ok(self.repo.artikel_states(self.js().get("ids", [])[:500]))

    def narocilo_get(self, qs, nid):
        n = self.repo.narocilo_full(nid)
        if not n:
            return self.send(404, {"error": "Naročilo ne obstaja."})
        self.ok(n)

    def narocilo_save(self, qs, nid=None):
        d = self.js()
        warn = []
        nid, created = self.repo.save_narocilo(d, nid, self.user, d.get("base_updated"),
                                               create_missing=d.get("create_missing", True), warnings=warn)
        n = self.repo.narocilo_full(nid)
        n["created_artikli"] = created
        n["warnings"] = warn
        self.ok(n)

    def narocilo_delete(self, qs, nid):
        # temp=1: an offer's temporary artikli (<offer>-01 …) that nothing else uses go with it
        self.repo.delete_narocilo(nid, self.user, drop_temp=qs.get("temp") == "1")
        self.ok({"ok": True})

    def narocilo_confirm(self, qs, nid):
        self.repo.confirm_narocilo(nid, self.user)
        self.narocilo_get({}, nid)

    def narocilo_refresh_line(self, qs, nid):
        self.repo.refresh_narocilo_line(nid, self.js().get("line_id"), self.user)
        self.narocilo_get({}, nid)

    def narocilo_unlock(self, qs, nid):
        self.repo.unlock_narocilo(nid, self.user)
        self.narocilo_get({}, nid)

    @staticmethod
    def _sk(qs):
        return [x for x in str(qs.get("sk") or "").split(",") if x]

    def narocilo_report(self, qs, nid):
        self.ok(self.app.stock.annotate(self.repo.report_narocilo(nid, fnum(qs.get("n")) or 1, self._sk(qs)), exclude_order=nid))

    # ------------------------------------------------------------ stock from SAOP (kos/stock.py)
    def stock_get(self, qs):
        admin = bool(self.me and self.me["is_admin"]) if self.app.signin else True
        self.ok({"cfg": self.app.stock.cfg(), "status": self.app.stock.get_status(), "admin": admin})

    def stock_probe(self, qs):
        self.require_admin()
        self.ok(self.app.stock.probe(stock_clean(self.js())))

    def stock_read(self, qs):
        self.require_admin()
        self.app.stock.check(force=True)
        self.stock_get(qs)

    def narocilo_sklopi(self, qs, nid):
        d = self.js()
        self.repo.save_sklopi(nid, d.get("sklopi"), d.get("lines"), self.user)
        self.narocilo_get({}, nid)

    def narocilo_xlsx(self, qs, nid):
        rep = self.repo.report_narocilo(nid, 1, self._sk(qs))
        r = rep["root"]
        sk = ", ".join(rep.get("sklopi") or [])
        self._export(qs, rep, r["label"], (r["name"] or "") + (f" · {r['customer']}" if r["customer"] else "")
                     + (f" · SKLOP: {sk}" if sk else "") + (" · POTRJENO" if r["status"] == "potrjeno" else ""),
                     "PONUDBA" if r.get("offer") else "NAROČILO",
                     file_name(self.repo.company()["files"]["narocilo"],
                               {"stevilka": r["label"], "naziv": r["name"], "kupec": r["customer"]})
                     + (" - " + re.sub(r'[\\/:*?"<>|]+', "-", sk)[:80] if sk else ""),
                     (r["name"], r["label"], r["customer"]))

    # ------------------------------------------------------------ backup
    def backup(self, qs):
        """A copy of the whole database – admins only. The key that signs the sign-in cookies is left out of the
        copy (with it anyone could make himself a sign-in for any user); a restored copy simply makes a new key
        and everybody signs in once more."""
        self.require_admin()
        db = self.app.db
        if db.dialect == "pg":
            raise AppError("Pri PostgreSQL varnostno kopijo naredi strežnik (pg_dump, glej NAVODILA → Varnostne kopije).")
        if db.dialect != "sqlite":
            raise AppError("Pri SQL Serverju uporabite varnostno kopijo SQL Serverja.")
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "b.sqlite"
            with db.lock:
                bk = sqlite3.connect(str(dst))
                db.conn.backup(bk)
                bk.execute("DELETE FROM settings WHERE k='auth_secret'")
                bk.commit()
                bk.execute("VACUUM")
                bk.close()
            self.download(dst.read_bytes(), f"kosovnice_{datetime.now():%Y%m%d_%H%M}.sqlite", "application/octet-stream")


SOFFICE = None


def soffice_path():
    """LibreOffice on the server (only needed for .ods and .xls export)."""
    import shutil
    if SOFFICE:
        return SOFFICE
    for name in ("soffice", "libreoffice"):
        p = shutil.which(name)
        if p:
            return p
    for p in (r"C:\Program Files\LibreOffice\program\soffice.exe", r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"):
        if Path(p).exists():
            return p
    return None


CONVERT = {"ods": ("ods", ".ods"), "xls": ("xls:MS Excel 97", ".xls")}


def _convert(data, fmt="ods"):
    """.xlsx → .ods or old Excel .xls (97–2003) through LibreOffice on the server."""
    import subprocess
    exe = soffice_path()
    if not exe:
        raise AppError(f"Za izvoz .{fmt} mora biti na strežniku nameščen LibreOffice. Izberi .xlsx (odpre se tudi v LibreOfficu).")
    target, ext = CONVERT[fmt]
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "izvoz.xlsx"
        src.write_bytes(data)
        # own profile per conversion: two exports at the same time (or an open LibreOffice) don't block each other
        prof = "-env:UserInstallation=" + (Path(tmp) / "lo").as_uri()
        try:
            subprocess.run([exe, prof, "--headless", "--calc", "--convert-to", target, "--outdir", tmp, str(src)],
                           check=True, timeout=180, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise AppError(f"Pretvorba v {ext} je trajala predolgo (LibreOffice se ni odzval). Izberi .xlsx.")
        except (subprocess.CalledProcessError, OSError) as e:
            raise AppError(f"Pretvorba v {ext} ni uspela ({e}). Izberi .xlsx.")
        out = Path(tmp) / ("izvoz" + ext)
        if not out.exists():
            raise AppError(f"Pretvorba v {ext} ni uspela.")
        return out.read_bytes()


def _safe(s):
    return re.sub(r"[^\w.\-]+", "_", str(s or "x"))


H = Handler
ROUTES = [
    (r"/api/meta", "GET", H.meta),
    (r"/api/groups", "GET", H.groups_get),
    (r"/api/groups", "PUT", H.groups_put),
    (r"/api/groups/test", "GET", H.groups_test),
    (r"/api/shapes", "GET", H.shapes_get),
    (r"/api/shapes", "PUT", H.shapes_put),
    (r"/api/shapes/reset", "POST", H.shapes_reset),
    (r"/api/settings", "PUT", H.settings_put),
    (r"/api/stock", "GET", H.stock_get),
    (r"/api/stock/probe", "POST", H.stock_probe),
    (r"/api/stock/read", "POST", H.stock_read),
    (r"/api/company", "GET", H.company_get),
    (r"/api/company", "PUT", H.company_put),
    (r"/api/mapa/template", "GET", H.mapa_get),
    (r"/api/risbe/plan", "POST", H.risbe_plan),
    (r"/api/risbe/sheet", "GET", H.risbe_sheet),
    (r"/api/risbe/print", "POST", H.risbe_print),
    (r"/api/printers", "GET", H.printers_list),
    (r"/api/mapa/template", "POST", H.mapa_put),
    (r"/api/mapa/template", "DELETE", H.mapa_delete),
    (r"/api/admin/check", "POST", H.admin_check),
    (r"/api/materials/apply-scrap", "POST", H.materials_apply_scrap),
    (r"/api/import/profiles", "GET", H.profiles_list),
    (r"/api/import/profiles/delete", "POST", H.profile_delete),
    (r"/api/import/profiles/assign", "POST", H.profile_assign),
    (r"/api/import/companies", "GET", H.companies_list),
    (r"/api/sklopi/predlogi", "GET", H.sklop_suggestions),
    (r"/api/import/companies", "POST", H.company_save),
    (r"/api/import/companies/delete", "POST", H.company_delete),
    (r"/api/import/companies/export", "GET", H.companies_export),
    (r"/api/import/companies/import", "POST", H.companies_import),
    (r"/api/materials", "GET", H.materials_list),
    (r"/api/materials", "POST", H.material_save),
    (r"/api/materials/propose", "GET", H.material_propose),
    (r"/api/materials/suggest-ident", "POST", H.material_suggest_ident),
    (r"/api/materials/export\.xlsx", "GET", H.materials_export),
    (r"/api/materials/import", "POST", H.materials_import),
    (r"/api/materials/(\d+)", "GET", H.material_get),
    (r"/api/materials/(\d+)", "PUT", H.material_save),
    (r"/api/problems", "GET", H.problems),
    (r"/api/search", "GET", H.search),
    (r"/api/search/material", "GET", H.material_search),
    (r"/api/search/all", "GET", H.advanced_search),
    (r"/api/auth/state", "GET", H.auth_state),
    (r"/api/logs/settings", "GET", H.logs_settings),
    (r"/api/logs/settings", "PUT", H.logs_switch),
    (r"/api/logs/client", "POST", H.logs_client),
    (r"/api/logs/report", "POST", H.logs_report),
    (r"/api/logs/download", "GET", H.logs_download),
    (r"/api/auth/signin", "POST", H.auth_signin),
    (r"/api/auth/signout", "POST", H.auth_signout),
    (r"/api/auth/password", "POST", H.auth_password),
    (r"/api/users", "GET", H.users_list),
    (r"/api/users", "POST", H.users_add),
    (r"/api/users/(\d+)", "PUT", H.users_put),
    (r"/api/users/(\d+)", "DELETE", H.users_delete),
    (r"/api/artikli", "GET", H.artikli_list),
    (r"/api/artikli/attention", "GET", H.artikli_attention),
    (r"/api/artikli", "POST", H.artikel_save),
    (r"/api/artikli/(\d+)", "GET", H.artikel_get),
    (r"/api/artikli/(\d+)", "PUT", H.artikel_save),
    (r"/api/artikli/delete", "POST", H.artikli_delete),
    (r"/api/artikli/(\d+)", "DELETE", H.artikel_delete),
    (r"/api/artikli/(\d+)/copy", "POST", H.artikel_copy),
    (r"/api/artikli/(\d+)/from-positions", "POST", H.artikel_from_positions),
    (r"/api/artikli/states", "POST", H.artikel_states),
    (r"/api/artikli/(\d+)/report", "GET", H.artikel_report),
    (r"/api/artikli/(\d+)/export\.xlsx", "GET", H.artikel_xlsx),
    (r"/api/artikli/(\d+)/attachments", "POST", H.attachment_add),
    (r"/api/attachments/(\d+)", "GET", H.attachment_get),
    (r"/api/import/preview", "POST", H.import_preview),
    (r"/api/import/part", "POST", H.import_part),
    (r"/api/import/remap", "POST", H.import_remap),
    (r"/api/import/profile", "POST", H.import_profile),
    (r"/api/import/attach", "POST", H.import_attach),
    (r"/api/import/legacy-order", "POST", H.import_legacy_order),
    (r"/api/cadcraft", "GET", H.cadcraft_status),
    (r"/api/cadcraft/check", "POST", H.cadcraft_check),
    (r"/api/cadcraft/update", "POST", H.cadcraft_update),
    (r"/api/cadcraft/use", "POST", H.cadcraft_use),
    (r"/api/narocila", "GET", H.narocila_list),
    (r"/api/narocila/ponudba", "GET", H.narocila_next_offer),
    (r"/api/narocila", "POST", H.narocilo_save),
    (r"/api/narocila/(\d+)", "GET", H.narocilo_get),
    (r"/api/narocila/(\d+)", "PUT", H.narocilo_save),
    (r"/api/narocila/(\d+)", "DELETE", H.narocilo_delete),
    (r"/api/narocila/(\d+)/confirm", "POST", H.narocilo_confirm),
    (r"/api/narocila/(\d+)/unlock", "POST", H.narocilo_unlock),
    (r"/api/narocila/(\d+)/refresh-line", "POST", H.narocilo_refresh_line),
    (r"/api/narocila/(\d+)/report", "GET", H.narocilo_report),
    (r"/api/narocila/(\d+)/sklopi", "PUT", H.narocilo_sklopi),
    (r"/api/narocila/(\d+)/export\.xlsx", "GET", H.narocilo_xlsx),
    (r"/api/backup", "GET", H.backup),
    (r"/api/mcp", "GET", H.mcp_state),
    (r"/api/mcp", "PUT", H.mcp_put),
    (r"/api/mcp/tokens", "POST", H.mcp_token_add),
    (r"/api/mcp/tokens/(\d+)", "DELETE", H.mcp_token_delete),
]


def main():
    # output redirected to a file or a service log uses the Windows code page (cp1250 …): a '→' or 'č' it cannot
    # write must not stop the server
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Kosovnice")
    ap.add_argument("--config", default=str(ROOT / "config.ini"))
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    ap.add_argument("--data", help="folder za SQLite bazo (če ni SQL Serverja)")
    ap.add_argument("--migrate", action="store_true",
                    help="nadgradi starejšo bazo na SQL Serverju / PostgreSQL brez samodejne kopije (najprej jo naredi sam)")
    ap.add_argument("--reset-password", action="store_true",
                    help="pozabljeno geslo: odstrani geslo skrbnikov (ali uporabnika iz --user) in končaj")
    ap.add_argument("--user", default="", help="z --reset-password: samo temu uporabniku")
    ap.add_argument("--new-signin-key", action="store_true",
                    help="nov ključ za prijave (vsi se morajo prijaviti znova) in konec – po izdani stari varnostni kopiji")
    a = ap.parse_args()
    cfg = configparser.ConfigParser()
    cfg.read(a.config, encoding="utf-8-sig")   # Notepad may save it with a BOM
    for sec in ("server", "db", "dwg"):
        if not cfg.has_section(sec):
            cfg.add_section(sec)
    if a.data:
        cfg.set("db", "data_dir", a.data)
    host = a.host or cfg.get("server", "host", fallback="0.0.0.0")
    port = a.port or cfg.getint("server", "port", fallback=8080)
    try:
        app = App(cfg, a.migrate)
    except MigrationError as e:
        print("\nKOSOVNICE SE NISO ZAGNALE\n" + str(e) + "\n")
        sys.exit(2)
    if a.new_signin_key:
        import secrets
        from kos.auth import new_stamp
        with app.db.transaction():
            app.repo.set_setting("auth_secret", secrets.token_hex(32))
            for u in app.db.q("SELECT id FROM users"):
                app.db.exec("UPDATE users SET stamp=? WHERE id=?", (new_stamp(), u["id"]))
            app.repo.log("uporabnik", 0, "strežnik", "nov ključ za prijave (--new-signin-key)")
        print("Nov ključ za prijave je nastavljen. Vsi uporabniki se morajo prijaviti znova.")
        return
    if a.reset_password:  # only someone who can run programs on the server can do this
        if not a.user.strip():   # the old password for shared settings (sign-in off) – not when one user is named
            app.db.exec("DELETE FROM settings WHERE k=?", ("admin_hash",))
            app.repo.log("company", 0, "strežnik", "geslo za skupne nastavitve izbrisano (--reset-password)")
            app.db.commit()
        names = app.users.reset_passwords(a.user.strip() or None)
        if a.user.strip() and not names:
            print(f"Uporabnika {a.user} ni.")
        elif names:
            print("Geslo odstranjeno: " + ", ".join(names) + ". Prijavi se brez gesla in ga v KOSOVNICE → Administracija "
                  "nastavi znova.")
        else:
            print("Geslo za skupne nastavitve je izbrisano.")
        return
    Handler.app = app
    srv = ThreadingHTTPServer((host, port), Handler)
    app.stock.start()   # looks at the SAOP stock file in the background (Nastavitve → Zaloga SAOP)
    print(f"Kosovnice teče: http://{'localhost' if host == '0.0.0.0' else host}:{port}  (baza: {Handler.app.db.dialect})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
