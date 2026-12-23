"""Database versions and upgrades (migrations).

The database remembers its version in settings.schema_version. On every start Database() compares it with
SCHEMA_VERSION of this program:

* a new, empty database is created with the current structure and marked with the current version;
* the same version: nothing to do;
* an older database: a copy is made first (SQLite: data/backup/…; SQL Server: the administrator backs it up
  and starts the program once with --migrate), then the missing steps below run one by one, each in its own
  transaction together with the new version number – a failed step is rolled back and the program stops;
* a newer database (an older program started on it, e.g. after going back a version): the program refuses
  to start, so it can't damage data it doesn't understand.

Rules for changing the structure:
* a NEW table or a NEW column only needs to be added to TABLES in db.py – it is created on start and an
  older program simply ignores it (no step, no new version);
* anything else (rename, change of type, moving or fixing data, dropping) is a new step at the end of STEPS.
  Never change or remove a step that has been released: databases out there already ran it.
"""
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path


class MigrationError(Exception):
    """The database can't be used by this program as it is; the message says what to do."""


# (version, description, function(db) or None). Each step runs inside a transaction; it must not commit.
def _v1_baseline(db):
    """Databases from before versioning: the structure is brought up to date by the additive check in db.py."""


def _v2_created_by(db):
    """Who created each artikel and order (author is the last one who saved it): the first entry in its history,
    or the last editor where there is no history."""
    for table, entity in (("artikli", "artikel"), ("narocila", "narocilo")):
        first = {}
        for r in db.q("SELECT entity_id, who, at FROM history WHERE entity=? ORDER BY at, id", (entity,)):
            if r["who"] and r["entity_id"] not in first:
                first[r["entity_id"]] = r["who"]
        for r in db.q(f"SELECT id, author FROM {table} WHERE created_by IS NULL OR created_by=''"):
            who = first.get(r["id"]) or r["author"] or ""
            if who:
                db.exec(f"UPDATE {table} SET created_by=? WHERE id=?", (who, r["id"]))


def _v3_corr_positive(db):
    """A correction is material taken away; from 2.8.1 it can't be negative. Typed numbers become positive
    (the minus was a typo – it made the piece heavier); a formula that comes out negative is left for the user."""
    db.exec("UPDATE art_lines SET corr=-corr WHERE corr<0 AND (corr_expr IS NULL OR corr_expr='')")


def _v4_artikel_no_from_orders(db):
    """Artikel numbers typed in orders before 2.10.3 stayed in the order only: an artikel without a number gets
    the one its order lines carry – only where that is clear (one number for the artikel, not used elsewhere)."""
    used = {r["artikel_no"] for r in db.q("SELECT artikel_no FROM artikli WHERE artikel_no IS NOT NULL AND artikel_no<>''")}
    cand = {}
    for r in db.q("""SELECT l.artikel_id, l.artikel_no FROM nar_lines l JOIN artikli a ON a.id = l.artikel_id
                     WHERE l.artikel_no IS NOT NULL AND l.artikel_no<>'' AND (a.artikel_no IS NULL OR a.artikel_no='')"""):
        cand.setdefault(r["artikel_id"], set()).add(r["artikel_no"])
    owners = {}
    for aid, nos in cand.items():
        if len(nos) == 1:
            owners.setdefault(next(iter(nos)), []).append(aid)
    for no, aids in owners.items():
        if len(aids) == 1 and no not in used:
            db.exec("UPDATE artikli SET artikel_no=? WHERE id=?", (no, aids[0]))


def _v5_mangan_words(db):
    """All ways of writing manganese steel go to the MN group (50Mn7 was read as plain steel before 2.16):
    the missing words are added to every group whose suffix is MN; words the user added stay."""
    import json
    from .recog import MANGAN_WORDS
    for g in db.q("SELECT id, suffix, words FROM mat_groups"):
        if str(g["suffix"] or "").strip().upper() != "MN":
            continue
        try:
            words = json.loads(g["words"] or "[]")
        except ValueError:
            continue
        have = {str(w).upper().replace(" ", "") for w in words}
        add = [w for w in MANGAN_WORDS if w.replace(" ", "") not in have]
        if add:
            db.exec("UPDATE mat_groups SET words=? WHERE id=?", (json.dumps(words + add, ensure_ascii=False), g["id"]))


STEPS = [
    (1, "začetek številčenja različic baze", _v1_baseline),
    (2, "kdo je ustvaril artikel / naročilo", _v2_created_by),
    (3, "korekcija brez minusa", _v3_corr_positive),
    (4, "številke artiklov iz naročil", _v4_artikel_no_from_orders),
    (5, "mangan: vsi zapisi (50Mn7, X120Mn12, Mn 12 …) v skupino MN", _v5_mangan_words),
]
SCHEMA_VERSION = STEPS[-1][0]
KEEP_BACKUPS = 10


def stored_version(db):
    """The version written in the database; 0 = from before versioning. None = an empty, new database."""
    tables = db._existing_tables()
    if not tables or "settings" not in tables:
        return None if not tables else 0
    cur = db.conn.cursor()
    cur.execute("SELECT v FROM settings WHERE k=?", ("schema_version",))
    r = cur.fetchone()
    if r is None:
        # settings without a version: either a fresh database the old program made, or a used one – both old
        return 0
    try:
        return int(str(r[0]).strip())
    except ValueError:
        raise MigrationError(f"V bazi je neveljavna različica »{r[0]}«.")


def _write_version(db, v):
    cur = db.conn.cursor()
    cur.execute("SELECT k FROM settings WHERE k=?", ("schema_version",))
    if cur.fetchone():
        cur.execute("UPDATE settings SET v=? WHERE k=?", (str(v), "schema_version"))
    else:
        cur.execute("INSERT INTO settings (k, v) VALUES (?, ?)", ("schema_version", str(v)))


def backup_sqlite(db, src_path, old, new):
    """A full copy of the SQLite file before an upgrade (the backup API also takes what is still in the WAL)."""
    folder = Path(src_path).parent / "backup"
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"kosovnice_v{old}_pred_v{new}_{datetime.now():%Y%m%d_%H%M%S}"
    dst, n = folder / f"{stem}.sqlite", 2
    while dst.exists():                      # never overwrite an earlier copy
        dst, n = folder / f"{stem}_{n}.sqlite", n + 1
    tmp = dst.with_suffix(".part")
    bk = sqlite3.connect(str(tmp))
    try:
        db.conn.backup(bk)
    finally:
        bk.close()
    # the copy must open and be complete before anything is changed
    chk = sqlite3.connect(str(tmp))
    try:
        if chk.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise MigrationError(f"Varnostna kopija {tmp} ni celovita – nadgradnja baze je ustavljena.")
    finally:
        chk.close()
    shutil.move(str(tmp), str(dst))
    olds = sorted(folder.glob("kosovnice_v*_pred_v*.sqlite"), key=lambda p: p.stat().st_mtime)
    for p in olds[:-KEEP_BACKUPS]:
        try:
            p.unlink()
        except OSError:
            pass
    return dst


def upgrade(db, sqlite_path=None, allow_mssql=False, log=print):
    """Called by Database() before it is used. Returns a short note about what happened (for /api/meta)."""
    v = stored_version(db)
    if v is not None and v > SCHEMA_VERSION:
        raise MigrationError(
            f"Baza je različice {v}, ta program pa pozna samo do različice {SCHEMA_VERSION}. "
            f"Nameščen je starejši program kot zadnjič – namesti novejšo različico Kosovnic "
            f"(ali obnovi bazo iz mape backup, če si se namerno vrnil na staro različico).")
    if v is None:                                   # empty database: create and mark as current
        db._ensure_schema()
        _write_version(db, SCHEMA_VERSION)
        db.conn.commit()
        return f"nova baza, različica {SCHEMA_VERSION}"
    if v == SCHEMA_VERSION:
        db._ensure_schema()                          # new columns of this version (additive, safe)
        return f"različica {v}"
    # ---- older database: back up, then upgrade step by step
    pending = [s for s in STEPS if s[0] > v]
    if db.dialect == "sqlite":
        dst = backup_sqlite(db, sqlite_path, v, SCHEMA_VERSION)
        log(f"Baza se nadgrajuje z različice {v} na {SCHEMA_VERSION}. Varnostna kopija: {dst}")
    elif db.dialect == "pg":
        try:
            dst = backup_pg(db, v, SCHEMA_VERSION)
            log(f"Baza PostgreSQL se nadgrajuje z različice {v} na {SCHEMA_VERSION}. Varnostna kopija: {dst}")
        except Exception as e:  # noqa
            if not allow_mssql:
                raise MigrationError(
                    f"Baza PostgreSQL je različice {v}, program potrebuje različico {SCHEMA_VERSION}. Samodejna kopija "
                    f"s pg_dump ni uspela ({e}). Naredi kopijo sam (pg_dump), nato program enkrat zaženi z: "
                    f"python3 server.py --migrate") from e
            log(f"Baza PostgreSQL se nadgrajuje z različice {v} na {SCHEMA_VERSION} (--migrate, brez samodejne kopije).")
    elif not allow_mssql:
        raise MigrationError(
            f"Baza na SQL Serverju je različice {v}, program potrebuje različico {SCHEMA_VERSION} "
            f"({len(pending)} korakov nadgradnje). Najprej naredi varnostno kopijo baze na SQL Serverju "
            f"(SSMS → baza → Tasks → Back Up…), nato program enkrat zaženi z: py server.py --migrate")
    else:
        log(f"Baza na SQL Serverju se nadgrajuje z različice {v} na {SCHEMA_VERSION} (--migrate).")
    try:
        db._ensure_schema()
    except Exception as e:
        db.conn.rollback()
        raise MigrationError(f"Dodajanje novih stolpcev ni uspelo: {e}") from e
    for ver, text, fn in pending:
        try:
            with db.lock:
                if db.dialect == "pg":
                    db.tx_depth += 1   # the step and its version number: one transaction
                try:
                    _step(db, ver, fn)
                finally:
                    if db.dialect == "pg":
                        db.tx_depth -= 1
        except Exception as e:
            db.conn.rollback()
            raise MigrationError(
                f"Korak nadgradnje baze {ver} ({text}) ni uspel: {e}. Baza je ostala na različici {ver - 1}"
                + (", kopija pred nadgradnjo je v mapi backup." if db.dialect in ("sqlite", "pg") else
                   "; po potrebi jo obnovi iz varnostne kopije.")) from e
        log(f"  korak {ver}: {text} – opravljeno")
    return f"nadgrajena z različice {v} na {SCHEMA_VERSION}"


def _step(db, ver, fn):
    """One upgrade step and its version number, committed together (or not at all)."""
    if db.dialect == "sqlite":   # explicit, so a step's ALTER/CREATE is rolled back too
        db.conn.commit()
        db.conn.execute("BEGIN IMMEDIATE")   # also keeps a second program (bulk import) out
        if (stored_version(db) or 0) >= ver:   # that other program already did this step
            db.conn.rollback()
            return
    if fn:
        fn(db)
    _write_version(db, ver)
    db.conn.commit()


def backup_pg(db, old, new):
    """pg_dump of the whole database before an upgrade, into data/backup (custom format, restore with pg_restore)."""
    import subprocess
    folder = Path(db.backup_dir or "data") / "backup"
    folder.mkdir(parents=True, exist_ok=True)
    dst = folder / f"kosovnice_v{old}_pred_v{new}_{datetime.now():%Y%m%d_%H%M%S}.dump"
    r = subprocess.run(["pg_dump", "--format=custom", f"--file={dst}", f"--dbname={_pg_url(db.pg_dsn)}"],
                       capture_output=True, text=True, timeout=1800)
    if r.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        raise RuntimeError((r.stderr or "pg_dump ni naredil kopije").strip()[:300])
    olds = sorted(folder.glob("kosovnice_v*_pred_v*.dump"), key=lambda p: p.stat().st_mtime)
    for p in olds[:-KEEP_BACKUPS]:
        try:
            p.unlink()
        except OSError:
            pass
    return dst


def _pg_url(dsn):
    """pg_dump takes the same connection text as the program (key=value or postgresql://)."""
    return dsn
