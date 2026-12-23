"""Database access for SQLite (default, one file) and Microsoft SQL Server.

Only plain SQL with `?` placeholders is used; the few dialect differences
(column types, identity columns, getting the new id) live in this file.

SQL Server connection string example (config.ini or --mssql):
    DRIVER={ODBC Driver 18 for SQL Server};SERVER=streznik;DATABASE=Kosovnice;
    UID=kosovnice;PWD=...;TrustServerCertificate=yes
"""
import sqlite3
import threading
from datetime import datetime, timedelta


_last_now = [""]
_now_lock = threading.Lock()


def now():
    """Time of a change, to the millisecond, and never the same twice: 'updated' is also the version an
    edit starts from, so two saves (even in the same millisecond) must never get the same value."""
    with _now_lock:
        t = datetime.now().isoformat(timespec="milliseconds")
        if t <= _last_now[0]:
            d = datetime.fromisoformat(_last_now[0]) + timedelta(milliseconds=1)
            t = d.isoformat(timespec="milliseconds")
        _last_now[0] = t
        return t


# ---------------------------------------------------------------- schema
# Types: ID (auto id), S (short text), T (long text), F (float), I (int), B (binary)
TABLES = {
    "settings": [("k", "S PRIMARY KEY"), ("v", "T")],
    "mat_groups": [
        ("id", "ID"), ("sort", "I"), ("name", "S"), ("suffix", "S"), ("color", "S"),
        ("words", "T"), ("rules", "T"), ("notice", "T"), ("density", "F"), ("is_default", "I"),
    ],
    "materials": [
        ("id", "ID"), ("name", "S"), ("ident", "S"), ("unit_mass", "F"), ("calc", "S"),
        ("scrap", "F"), ("category", "S"), ("mat_short", "S"), ("grade", "S"), ("en", "S"),
        ("din", "S"), ("wnr", "S"), ("note", "T"), ("active", "I"), ("sap_pending", "I"),
        ("updated", "S"), ("updated_by", "S"), ("alt", "S"),
    ],
    "artikli": [
        ("id", "ID"), ("artikel_no", "S"), ("drawing_no", "S"), ("drawing_name", "S"),
        ("revision", "S"), ("note", "T"), ("parent_id", "I"), ("positions", "S"),
        ("created", "S"), ("updated", "S"), ("author", "S"), ("created_by", "S"), ("dkey", "S"),
    ],
    "art_lines": [
        ("id", "ID"), ("artikel_id", "I"), ("sort", "I"), ("pos", "S"), ("kind", "S"),
        ("material_id", "I"), ("child_id", "I"), ("naziv", "S"), ("mat_text", "S"),
        ("unit_mass", "F"), ("calc", "S"),
        ("qty", "F"), ("length", "F"), ("width", "F"), ("d_out", "F"), ("d_in", "F"),
        ("corr", "F"), ("corr_expr", "S"), ("note", "T"), ("flag", "S"), ("source", "S"),
    ],
    "narocila": [
        ("id", "ID"), ("number", "S"), ("name", "S"), ("customer", "S"), ("status", "S"),
        ("note", "T"), ("confirmed_at", "S"), ("confirmed_by", "S"), ("snapshot", "T"),
        ("created", "S"), ("updated", "S"), ("author", "S"), ("created_by", "S"),
        ("sklopi", "T"),   # SKLOPI: groups of order lines for production (JSON list of {id, name, color})
        ("due_date", "S"), # ROK DOBAVE: YYYY-MM-DD or ""
    ],
    "nar_lines": [
        ("id", "ID"), ("narocilo_id", "I"), ("sort", "I"), ("pos", "S"), ("artikel_id", "I"),
        ("drawing_no", "S"), ("name", "S"), ("artikel_no", "S"), ("qty", "F"), ("note", "T"),
        ("sklop", "S"),    # id of the SKLOP this line belongs to ("" = none)
    ],
    "users": [         # who may sign in (KOSOVNICE → Administracija); pw_hash "" = no password
        ("id", "ID"), ("name", "S"), ("name_key", "S"), ("pw_hash", "S"), ("is_admin", "I"), ("stamp", "S"),
        ("created", "S"), ("last_signin", "S"),
    ],
    "mcp_tokens": [    # access keys for AI agents (MCP, KOSOVNICE → Administracija); only a hash of the key is kept
        ("id", "ID"), ("name", "S"), ("user_id", "I"), ("token_hash", "S"), ("prefix", "S"), ("created", "S"),
        ("created_by", "S"), ("last_used", "S"),
    ],
    "history": [
        ("id", "ID"), ("entity", "S"), ("entity_id", "I"), ("at", "S"), ("who", "S"), ("text", "T"),
    ],
    "attachments": [
        ("id", "ID"), ("artikel_id", "I"), ("filename", "S"), ("mime", "S"), ("data", "B"),
        ("uploaded", "S"), ("who", "S"),
    ],
    "import_profiles": [("id", "ID"), ("signature", "T"), ("mapping", "T"), ("updated", "S")],
}

INDEXES = [
    ("ix_users_name", "users", "name_key"),
    ("ix_mcp_hash", "mcp_tokens", "token_hash"),
    ("ix_mat_name", "materials", "name"),
    ("ix_mat_ident", "materials", "ident"),
    ("ix_art_drawing", "artikli", "drawing_no"),
    ("ix_art_no", "artikli", "artikel_no"),
    ("ix_art_dkey", "artikli", "dkey"),
    ("ix_artl_flag", "art_lines", "flag"),
    ("ix_artl_art", "art_lines", "artikel_id"),
    ("ix_artl_child", "art_lines", "child_id"),
    ("ix_artl_mat", "art_lines", "material_id"),
    ("ix_nar_number", "narocila", "number"),
    ("ix_narl_nar", "nar_lines", "narocilo_id"),
    ("ix_narl_art", "nar_lines", "artikel_id"),
    ("ix_hist", "history", "entity_id"),
]

SQLITE_TYPES = {"ID": "INTEGER PRIMARY KEY AUTOINCREMENT", "S": "TEXT", "T": "TEXT",
                "F": "REAL", "I": "INTEGER", "B": "BLOB"}
MSSQL_TYPES = {"ID": "INT IDENTITY(1,1) PRIMARY KEY", "S": "NVARCHAR(400)", "T": "NVARCHAR(MAX)",
               "F": "FLOAT", "I": "INT", "B": "VARBINARY(MAX)"}


class Database:
    """Thin, thread-safe wrapper. All access goes through q/one/exec/insert."""

    def __init__(self, sqlite_path=None, mssql_conn=None, allow_migrate=False, log=print):
        """allow_migrate: upgrade an older SQL Server database (SQLite is always backed up and upgraded)."""
        self.lock = threading.RLock()
        if mssql_conn:
            import pyodbc  # optional dependency, only for SQL Server
            self.dialect = "mssql"
            self.conn = pyodbc.connect(mssql_conn, autocommit=False)
        else:
            self.dialect = "sqlite"
            self.conn = sqlite3.connect(str(sqlite_path), check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA journal_mode = WAL")
            self.conn.execute("PRAGMA foreign_keys = OFF")
        from . import migrate
        self.schema_note = migrate.upgrade(self, sqlite_path, allow_migrate, log)
        self.schema_version = migrate.SCHEMA_VERSION

    # ------------------------------------------------------------ schema
    def _existing_tables(self):
        if self.dialect == "sqlite":
            rows = self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            return {r[0].lower() for r in rows}
        cur = self.conn.cursor()
        cur.execute("SELECT name FROM sys.tables")
        return {r[0].lower() for r in cur.fetchall()}

    def _existing_columns(self, table):
        if self.dialect == "sqlite":
            return {r[1].lower() for r in self.conn.execute(f"PRAGMA table_info({table})").fetchall()}
        cur = self.conn.cursor()
        cur.execute("SELECT name FROM sys.columns WHERE object_id = OBJECT_ID(?)", (table,))
        return {r[0].lower() for r in cur.fetchall()}

    def _ensure_schema(self):
        types = SQLITE_TYPES if self.dialect == "sqlite" else MSSQL_TYPES
        with self.lock:
            have = self._existing_tables()
            cur = self.conn.cursor()
            for t, cols in TABLES.items():
                if t not in have:
                    defs = ", ".join(f"{c} {self._coltype(types, ty)}" for c, ty in cols)
                    cur.execute(f"CREATE TABLE {t} ({defs})")
                else:  # add columns introduced by newer versions
                    existing = self._existing_columns(t)
                    for c, ty in cols:
                        if c.lower() not in existing:
                            cur.execute(f"ALTER TABLE {t} ADD {c} {self._coltype(types, ty, alter=True)}")
            for name, t, col in INDEXES:
                try:
                    if self.dialect == "sqlite":
                        cur.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {t}({col})")
                    else:
                        cur.execute(f"IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='{name}') "
                                    f"CREATE INDEX {name} ON {t}({col})")
                except Exception:  # noqa - index on NVARCHAR(MAX) etc. is optional
                    pass
            self.conn.commit()

    @staticmethod
    def _coltype(types, ty, alter=False):
        if ty.startswith("S PRIMARY KEY"):
            return types["S"] + " PRIMARY KEY"
        if alter and ty == "ID":
            return types["I"]
        return types[ty]

    # ------------------------------------------------------------ queries
    def _rows(self, cur):
        if cur.description is None:
            return []
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    def q(self, sql, args=()):
        with self.lock:
            cur = self.conn.cursor()
            cur.execute(sql, tuple(args))
            return self._rows(cur)

    def one(self, sql, args=()):
        r = self.q(sql, args)
        return r[0] if r else None

    def exec(self, sql, args=()):
        with self.lock:
            cur = self.conn.cursor()
            cur.execute(sql, tuple(args))
            return cur.rowcount

    def insert(self, table, data):
        cols = list(data.keys())
        vals = [data[c] for c in cols]
        ph = ",".join("?" * len(cols))
        with self.lock:
            cur = self.conn.cursor()
            if self.dialect == "sqlite":
                cur.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({ph})", vals)
                return cur.lastrowid
            cur.execute(f"INSERT INTO {table} ({','.join(cols)}) OUTPUT INSERTED.id VALUES ({ph})", vals)
            return int(cur.fetchone()[0])

    def update(self, table, id_, data):
        cols = list(data.keys())
        sets = ",".join(f"{c}=?" for c in cols)
        return self.exec(f"UPDATE {table} SET {sets} WHERE id=?", [data[c] for c in cols] + [id_])

    def commit(self):
        with self.lock:
            self.conn.commit()

    def rollback(self):
        with self.lock:
            self.conn.rollback()

    def transaction(self):
        return _Tx(self)


class _Tx:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.lock.acquire()
        return self.db

    def __exit__(self, et, ev, tb):
        try:
            if et is None:
                self.db.conn.commit()
            else:
                self.db.conn.rollback()
        finally:
            self.db.lock.release()
        return False
