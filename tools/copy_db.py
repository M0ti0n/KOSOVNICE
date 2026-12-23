"""Copy a Kosovnice database to another one – e.g. the SQLite file from the test PC into the new PostgreSQL
database on the server. Everything is copied (materials, artikli, orders, users, settings, history,
attachments) with the same ids. The target may be new or just started once (only the material base and the Admin
user, as after install.sh) – it is emptied first; a target that already holds artikli or orders is refused.

    python3 tools/copy_db.py --from data/kosovnice.sqlite --to-postgres "dbname=kosovnice"
    python3 tools/copy_db.py --from data/kosovnice.sqlite --to-mssql "DRIVER={ODBC Driver 18 for SQL Server};..."

Stop Kosovnice (or copy from a copy of the file) while it runs. The source is only read.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kos.db import TABLES, Database  # noqa: E402


def copy(src, dst, log=print):
    if src.schema_version != dst.schema_version:
        raise SystemExit("Različici baz se ne ujemata.")
    filled = [t for t in ("artikli", "narocila", "art_lines", "nar_lines") if dst.one(f"SELECT COUNT(*) AS n FROM {t}")["n"]]
    if filled:
        raise SystemExit(f"Ciljna baza ni prazna – v njej so že artikli ali naročila ({', '.join(filled)}). "
                         "Kopira se samo v novo bazo ali v bazo takoj po namestitvi.")
    total = 0
    with dst.transaction():
        for t in TABLES:          # the starting material base and Admin of a fresh install make way for the copy
            dst.exec(f"DELETE FROM {t}")
        for t, cols in TABLES.items():
            names = [c for c, _ in cols]
            rows = src.q(f"SELECT * FROM {t}")
            if dst.dialect == "mssql" and any(ty == "ID" for _, ty in cols):
                dst.exec(f"SET IDENTITY_INSERT {t} ON")
            for r in rows:
                data = {c: r.get(c) for c in names if c in r}
                cl = list(data)
                dst.exec(f"INSERT INTO {t} ({','.join(cl)}) VALUES ({','.join('?' * len(cl))})", [data[c] for c in cl])
            if dst.dialect == "mssql" and any(ty == "ID" for _, ty in cols):
                dst.exec(f"SET IDENTITY_INSERT {t} OFF")
            if dst.dialect == "pg" and any(ty == "ID" for _, ty in cols):   # new ids continue after the copied ones
                dst.exec(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), COALESCE((SELECT MAX(id) FROM {t}), 0) + 1, false)")
            total += len(rows)
            log(f"  {t}: {len(rows)}")
    return total


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="src", required=True, help="SQLite file (kosovnice.sqlite)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--to-postgres", help="PostgreSQL connection, e.g. \"dbname=kosovnice\"")
    g.add_argument("--to-mssql", help="SQL Server ODBC connection string")
    a = ap.parse_args()
    if not Path(a.src).is_file():
        raise SystemExit(f"Datoteke {a.src} ni.")
    import shutil
    import tempfile
    tmp = Path(tempfile.mkdtemp()) / "kopija.sqlite"   # work on a copy: the original is not even upgraded
    shutil.copy2(a.src, tmp)
    for ext in ("-wal", "-shm"):
        if Path(a.src + ext).exists():
            shutil.copy2(a.src + ext, str(tmp) + ext)
    print("Berem", a.src)
    src = Database(sqlite_path=tmp, log=lambda *x: None)
    print("Pišem v", "PostgreSQL" if a.to_postgres else "SQL Server")
    dst = Database(pg_conn=a.to_postgres, allow_migrate=True) if a.to_postgres else Database(mssql_conn=a.to_mssql, allow_migrate=True)
    n = copy(src, dst)
    print(f"Skopirano: {n} vrstic. Zaženi Kosovnice s to bazo in preveri (O programu → Baza).")


if __name__ == "__main__":
    main()
