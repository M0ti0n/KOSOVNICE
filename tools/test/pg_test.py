"""PostgreSQL specifics (runs only with KOS_TEST_PG set, e.g. KOS_TEST_PG="host=localhost user=postgres"):
copying the test PC's SQLite file into a new PostgreSQL database (tools/copy_db.py) – same data, same ids, new
ids continue after them; an older database upgraded on start with a pg_dump copy first; the app on the copy.
All other suites run on PostgreSQL too when KOS_TEST_PG is set.   python tools/test/pg_test.py"""
import os
import subprocess
import sys
from pathlib import Path

from harness import ROOT, Server, suite

if not os.environ.get("KOS_TEST_PG"):
    print("KOS_TEST_PG is not set – PostgreSQL checks skipped.\n0 passed, 0 failed")
    sys.exit(0)

import psycopg  # noqa: E402
from psycopg.conninfo import make_conninfo  # noqa: E402

ADMIN = os.environ["KOS_TEST_PG"]


def new_db():
    name = "kos_test_" + os.urandom(5).hex()
    with psycopg.connect(make_conninfo(ADMIN, dbname="postgres"), autocommit=True) as c:
        c.execute(f"CREATE DATABASE {name}")
    MADE.append(name)
    return name, make_conninfo(ADMIN, dbname=name)


MADE = []
saved = os.environ.pop("KOS_TEST_PG")   # the source server below runs on SQLite
try:
    with suite("Kosovnice – PostgreSQL") as (chk, srv):
        os.environ["KOS_TEST_PG"] = saved
        c = srv.client()
        chk.head("source: a SQLite database with data")
        _, M = c.get("/api/materials?all=1&q=IPE%20200")
        ipe = next(m for m in M["items"] if m["name"] == "IPE 200")
        _, A = c.post("/api/artikli", {"drawing_no": "PG-1", "drawing_name": "OKVIR", "artikel_no": "300001",
                                       "lines": [{"pos": "1", "material_id": ipe["id"], "qty": 2, "length": 1500}]})
        _, B = c.post("/api/artikli", {"drawing_no": "PG-2", "lines": [{"pos": "1", "kind": "sub", "child_id": A["id"], "qty": 3}]})
        _, N = c.post("/api/narocila", {"number": "N26-0001", "customer": "KUPEC", "due_date": "2027-02-01",
                                        "lines": [{"pos": "1", "drawing_no": "PG-2", "qty": 2}]})
        c.post(f"/api/narocila/{N['id']}/confirm")
        net_src = c.get(f"/api/narocila/{N['id']}/report")[1]["net"]
        n_mat = len(c.get("/api/materials?all=1")[1]["items"])
        chk.ok("source ready", net_src > 0, net_src)
        from harness import upload, xlsx
        c.post("/api/import/companies", {"name": "PG Firma", "customer": "KUPEC", "rules": {"unit": "cm", "print": {"own": True, "copies": 2}}})
        co = c.get("/api/import/companies")[1][0]
        _, pp = upload(c, "pg.xlsx", xlsx([["Pos.", "Benennung", "Menge"], ["1", "lama 8x50", "2"]]))
        c.post("/api/import/profile", {"signature": pp["signature"], "mapping": pp["mapping"], "headers": pp["headers"], "company_id": co["id"]})
        srv.stop()

        chk.head("tools/copy_db.py SQLite → PostgreSQL")
        name, dsn = new_db()
        src = srv.tmp / "data" / "kosovnice.sqlite"
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "copy_db.py"), "--from", str(src), "--to-postgres", dsn],
                           capture_output=True, text=True, cwd=str(ROOT))
        chk.ok("copy ran", r.returncode == 0 and "Skopirano" in r.stdout, (r.returncode, r.stdout[-400:], r.stderr[-600:]))
        r2 = subprocess.run([sys.executable, str(ROOT / "tools" / "copy_db.py"), "--from", str(src), "--to-postgres", dsn],
                            capture_output=True, text=True, cwd=str(ROOT))
        chk.ok("a second copy into the now filled database is refused", r2.returncode != 0 and "ni prazna" in (r2.stdout + r2.stderr), r2.stdout[-200:] + r2.stderr[-200:])
        # a database that was started once (material base + Admin, as right after install.sh) is emptied and filled
        name0, dsn0 = new_db()
        t0 = srv.tmp.parent / (srv.tmp.name + "_fresh"); t0.mkdir(); (t0 / "pg_database").write_text(name0)
        with Server(tmp=t0, signin=True) as s0:
            s0.client("Admin")
        r3 = subprocess.run([sys.executable, str(ROOT / "tools" / "copy_db.py"), "--from", str(src), "--to-postgres", dsn0],
                            capture_output=True, text=True, cwd=str(ROOT))
        with psycopg.connect(dsn0) as cc:
            na = cc.execute("SELECT COUNT(*) FROM artikli").fetchone()[0]
            nm = cc.execute("SELECT COUNT(*) FROM materials").fetchone()[0]
        import sqlite3
        src_mat = sqlite3.connect(str(src)).execute("SELECT COUNT(*) FROM materials").fetchone()[0]
        chk.ok("copy into a database right after install (seeded materials, Admin) replaces them", r3.returncode == 0 and na == 2 and nm == src_mat, (r3.stdout[-200:], r3.stderr[-300:], na, nm, src_mat))

        pg_tmp = srv.tmp.parent / (srv.tmp.name + "_pg")
        pg_tmp.mkdir()
        (pg_tmp / "pg_database").write_text(name)
        with Server(tmp=pg_tmp) as s2:
            c2 = s2.client()
            chk.ok("the app runs on the copy (PostgreSQL)", c2.get("/api/meta")[1].get("dialect") == "pg")
            _, N2 = c2.get(f"/api/narocila/{N['id']}")
            chk.ok("same order, same id, still confirmed, due date kept", N2.get("number") == "N26-0001" and N2.get("status") == "potrjeno"
                   and N2.get("due_date") == "2027-02-01", (N2.get("number"), N2.get("status"), N2.get("due_date")))
            chk.near("same order mass", c2.get(f"/api/narocila/{N['id']}/report")[1].get("net"), net_src)
            chk.ok("same number of materials", len(c2.get("/api/materials?all=1")[1]["items"]) == n_mat)
            code, C = c2.post("/api/artikli", {"drawing_no": "PG-3", "lines": []})
            chk.ok("a new artikel gets the next free id (no clash with copied ids)", code == 200 and C["id"] > B["id"], (code, C))
            cos = c2.get("/api/import/companies")[1]
            chk.ok("company profile copied with its layout, rules and id", len(cos) == 1 and cos[0]["id"] == co["id"] and cos[0]["layouts"] == 1
                   and cos[0]["rules"]["unit"] == "cm" and cos[0]["rules"]["print"]["copies"] == 2, cos)
            code, C2 = c2.post("/api/import/companies", {"name": "Nova po kopiji"})
            chk.ok("a new company profile gets the next free id", code == 200 and len(c2.get("/api/import/companies")[1]) == 2, (code, C2))
            _, p2 = upload(c2, "pg.xlsx", xlsx([["Pos.", "Benennung", "Menge"], ["1", "lama 8x50", "2"]]))
            chk.ok("the copied layout is used for the same table", (p2.get("company") or {}).get("name") == "PG Firma", p2.get("company"))

            chk.head("upgrade of an older PostgreSQL database")
            with psycopg.connect(dsn, autocommit=True) as cc:
                cc.execute("UPDATE settings SET v='2' WHERE k='schema_version'")
            s2.restart()
            log = s2.logs_text()
            dumps = list((pg_tmp / "data" / "backup").glob("kosovnice_v2_pred_v*.dump"))
            chk.ok("a pg_dump copy was made before upgrading", dumps and dumps[0].stat().st_size > 1000, (dumps, log[-500:]))
            with psycopg.connect(dsn) as cc:
                v = cc.execute("SELECT v FROM settings WHERE k='schema_version'").fetchone()[0]
            from kos.migrate import SCHEMA_VERSION
            chk.ok(f"database now at version {SCHEMA_VERSION}", str(v) == str(SCHEMA_VERSION), v)
            chk.ok("the app answers after the upgrade", s2.client().get("/api/meta")[0] == 200)
            if dumps:
                rr = subprocess.run(["pg_restore", "--list", str(dumps[0])], capture_output=True, text=True)
                chk.ok("the copy is a valid pg_restore archive with the tables", rr.returncode == 0 and "TABLE DATA" in rr.stdout and "artikli" in rr.stdout, rr.stderr[-300:])
finally:
    os.environ["KOS_TEST_PG"] = saved
    try:
        with psycopg.connect(make_conninfo(saved, dbname="postgres"), autocommit=True) as c:
            for n in MADE:
                c.execute(f"DROP DATABASE IF EXISTS {n} WITH (FORCE)")
    except Exception as e:  # noqa
        print("could not drop", e)
