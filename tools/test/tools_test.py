"""The command-line tools next to the app (tools/*.py) and the server scripts (deploy/ubuntu/*.sh), used as their help
texts say – the right way and the wrong way.

* bulk_import.py – the old Excel KOSOVNICE (one file per artikel, name "NAZIV DRAWING, SAOPNO.xlsx") into Kosovnice:
  trial run writes nothing (not even creates the database), --write imports, a second run skips what is in,
  --limit, --keep-first, the report CSV (opens in Excel: ; and BOM), POZ files linked to their drawing, a machine
  file split into drawings, a broken file listed as napaka, Excel lock files (~$…) left alone, a folder that does
  not exist.
* convert_baza.py – the old material base (List1 as CSV) to the material seed: sections, missing calc → A, missing
  scrap, IDENT padded to 5 digits, inch pipes keep their metric size.
* copy_db.py / merge_db.py – covered by pg_test.py and merge_test.py; here only: --help works, wrong arguments are
  refused with a message (not a traceback).
* mcp_bridge.py – covered by contract_test.py.
* deploy/ubuntu/*.sh – shell syntax (bash -n), a shebang and set -e; nothing is installed. With KOS_PRIVATE_WORDS
  (comma-separated: company name, server address, logins) also that none of them is in the scripts.
* tools/Kosovnice.url – a valid Windows Internet shortcut.

(NC View and its rotate tool belong to GNEZDO, not to Kosovnice – Kosovnice makes no NC programs.)"""
import csv
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import Checks, legacy_kosovnica, xlsx  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
os.environ.pop("KOS_TEST_PG", None)       # the tools here work on a SQLite file
chk = Checks()
print("Kosovnice – orodja (tools/*.py, deploy/ubuntu/*.sh)\n" + "=" * 52)


def run(args, timeout=300, cwd=None, inp=None):
    p = subprocess.run([PY, *args], capture_output=True, text=True, timeout=timeout, cwd=cwd or ROOT, input=inp,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return p.returncode, p.stdout, p.stderr


def no_traceback(name, rc, out, err):
    chk.ok(f"{name}: no Python traceback", "Traceback" not in out + err, (out + err)[-800:])


def db_counts(data):
    f = Path(data) / "kosovnice.sqlite"
    if not f.is_file():
        return None
    with sqlite3.connect(f) as c:
        return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("artikli", "art_lines")}


tmp = Path(tempfile.mkdtemp(prefix="kos_tools_"))
try:
    # ------------------------------------------------------------------ bulk_import
    chk.head("bulk_import.py – old Excel kosovnice")
    old = tmp / "stare"
    (old / "podmapa").mkdir(parents=True)
    one = legacy_kosovnica([("1567-52-12", "BOBEN POGONSKI", 1, [("1", 2, "PL 10", 78.5, 300, 200, "S235"), ("2", 1, "IPE 200", 22.4, 1000, "", "S235")])])
    (old / "BOBEN POGONSKI 1567-52-12, 522674.xlsx").write_bytes(one)
    poz = legacy_kosovnica([("1567-52-12", "BOBEN POGONSKI", 1, [("1", 2, "PL 10", 78.5, 300, 200, "S235")])])
    (old / "podmapa" / "BOBEN POGONSKI 1567-52-12-POZ-1, 522675.xlsx").write_bytes(poz)
    mach = legacy_kosovnica([("1600-01-01", "OKVIR", 1, [("1", 1, "PL 8", 62.8, 500, 400, "S235")]),
                             ("1600-02-01", "NOGA", 4, [("1", 4, "L 50X50X5", 3.77, 700, "", "S235")])],
                            machine="STROJ 1600", machine_lines=[("90", 8, "VIJAK M12X40", 0.05, "", "", "")])
    (old / "STROJ 1600 1600-00-00, 522700.xlsx").write_bytes(mach)
    (old / "POKVARJENA 1700-01-01, 522800.xlsx").write_bytes(b"PK\x03\x04 to ni excel")
    (old / "~$BOBEN POGONSKI 1567-52-12, 522674.xlsx").write_bytes(b"lock")
    (old / "beri me.txt").write_text("ni kosovnica")

    from harness import Server                              # the database is made by the app's first start
    (tmp / "srv").mkdir()
    s0 = Server(tmp=tmp / "srv")
    s0.start()
    s0.stop()
    data = tmp / "srv" / "data"
    before = db_counts(data)
    rep1 = tmp / "porocilo1.csv"
    rc, out, err = run(["tools/bulk_import.py", str(old), "--data", str(data), "--report", str(rep1)])
    no_traceback("trial run", rc, out, err)
    chk.ok("trial run: says PREIZKUS, 4 files (lock file and .txt skipped)", rc == 0 and "PREIZKUS" in out and "\n4 datotek" in "\n" + out, out[:400] + err[-400:])
    chk.ok("trial run writes nothing to the database", db_counts(data) == before, (before, db_counts(data)))
    rows = list(csv.reader(io.StringIO(rep1.read_text(encoding="utf-8-sig")), delimiter=";")) if rep1.is_file() else []
    chk.ok("report: header + one row per file, opens in Excel (BOM, ;)", rows and rows[0] == ["Datoteka", "Stanje", "Artikel ID", "Opis"] and len(rows) == 5, rows[:3])
    st = {Path(r[0]).name: r[1] for r in rows[1:]}
    chk.ok("the broken file is listed as napaka with a reason", st.get("POKVARJENA 1700-01-01, 522800.xlsx", "").lower().startswith("napaka"), st)

    rep2 = tmp / "porocilo2.csv"
    rc, out, err = run(["tools/bulk_import.py", str(old), "--data", str(data), "--write", "--report", str(rep2)])
    no_traceback("--write", rc, out, err)
    from harness import Server as S2
    s1 = S2(tmp=tmp / "srv")
    s1.start()
    try:
        c = s1.client()
        _, lst = c.get("/api/artikli?limit=100")
        items = lst.get("items", lst) if isinstance(lst, dict) else lst
        dn = {x["drawing_no"]: x for x in items}
        chk.ok("--write: the drawing, its POZ artikel, the machine and both machine drawings", {"1567-52-12", "1567-52-12-POZ-1", "1600-01-01", "1600-02-01"} <= set(dn),
               sorted(dn))
        chk.ok("SAOP numbers from the file names", (dn.get("1567-52-12") or {}).get("artikel_no") == "522674", dn.get("1567-52-12"))
        a = c.get(f"/api/artikli/{dn['1567-52-12']['id']}")[1] if "1567-52-12" in dn else {}
        chk.ok("its kosovnica: 2 lines, PL 10 300×200 ×2", len(a.get("lines", [])) == 2 and a["lines"][0]["qty"] == 2 and a["lines"][0]["length"] == 300, a.get("lines"))
        m = next((x for x in items if x.get("artikel_no") == "522700"), None)
        ma = c.get(f"/api/artikli/{m['id']}")[1] if m else {}
        subs = [l for l in ma.get("lines", []) if l.get("kind") == "sub"]
        chk.ok("the machine: sub-rows for both drawings (NOGA ×4) and its own bolt line", len(subs) == 2 and any(l["qty"] == 4 for l in subs)
               and any("VIJAK" in (l.get("naziv") or "") for l in ma.get("lines", [])), ma.get("lines"))
        n_before = len(items)
    finally:
        s1.stop()
    rep3 = tmp / "porocilo3.csv"
    rc, out, err = run(["tools/bulk_import.py", str(old), "--data", str(data), "--write", "--report", str(rep3)])
    rows3 = list(csv.reader(io.StringIO(rep3.read_text(encoding="utf-8-sig")), delimiter=";"))[1:] if rep3.is_file() else []
    chk.ok("second run: the imported files are skipped, nothing doubled", rc == 0 and sum(1 for r in rows3 if "preskoč" in (r[1] + r[3]).lower() or r[1].lower() in ("že", "preskočeno")) >= 3
           and db_counts(data)["artikli"] == n_before, (rows3, db_counts(data), n_before))
    rc, out, err = run(["tools/bulk_import.py", str(old), "--data", str(data), "--limit", "1", "--report", str(tmp / "p4.csv")])
    chk.ok("--limit 1: one file", rc == 0 and "\n1 datotek" in "\n" + out, out[:200])
    rc, out, err = run(["tools/bulk_import.py", str(tmp / "ni_mape"), "--data", str(data), "--report", str(tmp / "p5.csv")])
    no_traceback("a folder that does not exist", rc, out, err)
    chk.ok("a folder that does not exist: says so (0 files or a message)", rc in (0, 1, 2) and ("0 datotek" in out or "ne obstaja" in (out + err).lower()), out + err)
    rc, out, err = run(["tools/bulk_import.py"])
    chk.ok("no arguments: usage text, exit 2", rc == 2 and "usage" in err.lower(), err[:300])

    # ------------------------------------------------------------------ convert_baza
    chk.head("convert_baza.py – the old material base")
    rows = [[""] * 16 for _ in range(36)]
    rows += [["", "PLOČEVINA", "", "", "", "", "", "", "", "", "", "", "", "", "", ""],
             ["", "PL  5", "39,25", "", "", "", "B", "S235", "1687", "", "", "", "", "01", "0,2", ""],
             ["", "PL 6", "47,1", "", "", "", "", "S235", "", "", "", "", "", "", "", "opomba"],
             ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", ""],
             ["", "brez mase", "", "", "", "", "B", "", "", "", "", "", "", "", "", ""]]
    rows += [[""] * 16 for _ in range(2306 - 1 - len(rows))]
    rows += [["CEV D 21,3x2,65", "CEV 1/2X2,65", "1,58", "", "", "", "", "", "", "", "", "", "", "", "", ""]]
    src = tmp / "List1.csv"
    with open(src, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    dst = tmp / "seed.csv"
    rc, out, err = run(["tools/convert_baza.py", str(src), str(dst)])
    no_traceback("convert_baza", rc, out, err)
    got = list(csv.DictReader(open(dst, encoding="utf-8"))) if dst.is_file() else []
    chk.ok("3 materials (heading, empty row and one without mass skipped)", [g["name"] for g in got] == ["PL 5", "PL 6", "CEV 1/2X2,65"], [g.get("name") for g in got])
    if len(got) == 3:
        chk.ok("PL 5: category Pločevina, mass 39.25, IDENT 01687, calc B", got[0]["category"] == "Pločevina" and float(got[0]["unit_mass"]) == 39.25
               and got[0]["ident"] == "01687" and got[0]["calc"] == "B", got[0])
        chk.ok("PL 6: missing calc → A and scrap filled, noted", got[1]["calc"] == "A" and "dopolnjen" in got[1]["note"] and "opomba" in got[1]["note"], got[1])
        chk.ok("inch pipe keeps its metric size", got[2]["alt"] == "CEV D 21,3x2,65" and got[2]["category"].startswith("Cevi okrogle"), got[2])
    rc, out, err = run(["tools/convert_baza.py", str(tmp / "ni.csv"), str(tmp / "x.csv")])
    chk.ok("a file that does not exist: a message, not a traceback", rc != 0 and "Traceback" not in err, err[-300:])

    # ------------------------------------------------------------------ copy_db / merge_db arguments
    chk.head("copy_db.py / merge_db.py – help and wrong arguments")
    for tool in ("tools/copy_db.py", "tools/merge_db.py", "tools/mcp_bridge.py", "tools/bulk_import.py"):
        rc, out, err = run([tool, "--help"])
        chk.ok(f"{tool} --help", rc == 0 and "usage" in out.lower(), (rc, err[-200:]))
    rc, out, err = run(["tools/copy_db.py", "--from", str(tmp / "ni.sqlite"), "--to-postgres", "dbname=ni"])
    chk.ok("copy_db: a source that does not exist – a message", rc != 0 and "Traceback" not in err, (rc, out[-200:], err[-300:]))
    rc, out, err = run(["tools/merge_db.py", "--from", str(tmp / "ni.sqlite"), "--to-sqlite", str(data / "kosovnice.sqlite"), "--dry-run"])
    chk.ok("merge_db: a source that does not exist – a message", rc != 0 and "Traceback" not in err, (rc, out[-200:], err[-300:]))
    rc, out, err = run(["tools/merge_db.py", "--from", str(data / "kosovnice.sqlite"), "--to-sqlite", str(data / "kosovnice.sqlite"), "--dry-run"])
    chk.ok("merge_db: a database into itself – refused or harmless", "Traceback" not in err, (rc, out[-300:], err[-300:]))

    # ------------------------------------------------------------------ deploy scripts
    chk.head("deploy/ubuntu/*.sh – syntax only, nothing installed")
    for sh in sorted((ROOT / "deploy" / "ubuntu").glob("*.sh")):
        p = subprocess.run(["bash", "-n", str(sh)], capture_output=True, text=True)
        chk.ok(f"{sh.name}: bash -n", p.returncode == 0, p.stderr[-300:])
        txt = sh.read_text(encoding="utf-8")
        chk.ok(f"{sh.name}: starts with a shebang and stops on errors (set -e)", txt.startswith("#!") and ("set -e" in txt or "set -euo" in txt), txt[:120])
        # the words that must never be in the public repo (company name, server address, logins) are not written
        # here either: give them in KOS_PRIVATE_WORDS (comma-separated) to check for them
        private = [w.strip().lower() for w in os.environ.get("KOS_PRIVATE_WORDS", "").split(",") if w.strip()]
        if private:
            chk.ok(f"{sh.name}: none of KOS_PRIVATE_WORDS in it", not any(w in txt.lower() for w in private), sh.name)

    chk.head("tools/Kosovnice.url")
    u = (ROOT / "tools" / "Kosovnice.url").read_text(encoding="utf-8", errors="replace")
    chk.ok("an [InternetShortcut] with a URL=", "[InternetShortcut]" in u and "URL=" in u, u[:200])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

sys.exit(chk.summary())
