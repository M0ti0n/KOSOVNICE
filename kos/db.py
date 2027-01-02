"""Database access for SQLite (default, one file), PostgreSQL and Microsoft SQL Server.

Only plain SQL with `?` placeholders is used; the few dialect differences
(column types, identity columns, getting the new id, placeholders) live in this file.

SQL Server connection string example (config.ini [db] mssql):
    DRIVER={ODBC Driver 18 for SQL Server};SERVER=streznik;DATABASE=Kosovnice;
    UID=kosovnice;PWD=...;TrustServerCertificate=yes
PostgreSQL (config.ini [db] postgres), libpq style or URL:
    dbname=kosovnice                       (the service runs as Linux user kosovnice – no password)
    host=localhost dbname=kosovnice user=kosovnice password=...
    postgresql://kosovnice:geslo@localhost/kosovnice
"""
import decimal
import re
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
        ("customer_ref", "S"),  # NAROČILO KUPCA: the customer's own order number (e.g. 26/0123)
        ("offer_no", "S"),      # PONUDBA: offer number; a record with an offer number and no order number is an offer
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
    # one table layout (header row) and its columns; company_id: the company (import_companies) it belongs to
    "import_profiles": [("id", "ID"), ("signature", "T"), ("mapping", "T"), ("updated", "S"),
                        ("headers", "T"), ("company_id", "I")],
    # COMPANY PROFILES for imports: who sends the tables, which order customers they are, and their reading rules
    "import_companies": [("id", "ID"), ("name", "S"), ("customer", "S"), ("rules", "T"), ("updated", "S"), ("who", "S")],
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
    ("ix_nar_offer", "narocila", "offer_no"),
    ("ix_narl_nar", "nar_lines", "narocilo_id"),
    ("ix_narl_art", "nar_lines", "artikel_id"),
    ("ix_hist", "history", "entity_id"),
]

SQLITE_TYPES = {"ID": "INTEGER PRIMARY KEY AUTOINCREMENT", "S": "TEXT", "T": "TEXT",
                "F": "REAL", "I": "INTEGER", "B": "BLOB"}
MSSQL_TYPES = {"ID": "INT IDENTITY(1,1) PRIMARY KEY", "S": "NVARCHAR(400)", "T": "NVARCHAR(MAX)",
               "F": "FLOAT", "I": "INT", "B": "VARBINARY(MAX)"}
PG_TYPES = {"ID": "INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY", "S": "TEXT", "T": "TEXT",
            "F": "DOUBLE PRECISION", "I": "INTEGER", "B": "BYTEA"}

_QMARK = re.compile(r"'(?:[^']|'')*'|\?|%")


def _pg_sql(sql):
    """'?' placeholders → '%s' and a literal '%' → '%%' (outside quoted strings), for psycopg."""
    # psycopg reads '%' everywhere, also inside quoted strings; '?' is a placeholder only outside them
    return _QMARK.sub(lambda m: "%s" if m.group(0) == "?" else "%%" if m.group(0) == "%" else m.group(0).replace("%", "%%"), sql)


def _pg_args(args):
    # PostgreSQL is strict about types: True/False go into INTEGER columns as 1/0, as SQLite and SQL Server take them
    return tuple(int(a) if isinstance(a, bool) else a for a in args)


class _PgCursor:
    """A psycopg cursor that takes the same '?' SQL as sqlite3 / pyodbc."""

    def __init__(self, cur):
        self._c = cur

    def execute(self, sql, args=()):
        args = tuple(args or ())
        return self._c.execute(_pg_sql(sql), _pg_args(args)) if args else self._c.execute(sql)

    def __getattr__(self, k):
        return getattr(self._c, k)


class _PgConn:
    def __init__(self, conn):
        self._c = conn

    def cursor(self):
        return _PgCursor(self._c.cursor())

    def execute(self, sql, args=()):
        cur = self.cursor()
        cur.execute(sql, args)
        return cur

    def __getattr__(self, k):
        return getattr(self._c, k)


class Database:
    """Thin, thread-safe wrapper. All access goes through q/one/exec/insert."""

    def __init__(self, sqlite_path=None, mssql_conn=None, allow_migrate=False, log=print, pg_conn=None, backup_dir=None):
        """allow_migrate: upgrade an older SQL Server / PostgreSQL database without the automatic copy
        (SQLite is always backed up and upgraded; PostgreSQL is copied with pg_dump to backup_dir first)."""
        self.lock = threading.RLock()
        self.tx_depth = 0
        self.pg_dsn, self.backup_dir = pg_conn, backup_dir
        if pg_conn:
            import psycopg  # optional dependency, only for PostgreSQL
            self.dialect = "pg"
            self.conn = _PgConn(psycopg.connect(pg_conn, autocommit=False))
        elif mssql_conn:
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
        if self.dialect == "pg":
            cur = self.conn.cursor()
            cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()")
            return {r[0].lower() for r in cur.fetchall()}
        cur = self.conn.cursor()
        cur.execute("SELECT name FROM sys.tables")
        return {r[0].lower() for r in cur.fetchall()}

    def _existing_columns(self, table):
        if self.dialect == "sqlite":
            return {r[1].lower() for r in self.conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if self.dialect == "pg":
            cur = self.conn.cursor()
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() "
                        "AND table_name = ?", (table.lower(),))
            return {r[0].lower() for r in cur.fetchall()}
        cur = self.conn.cursor()
        cur.execute("SELECT name FROM sys.columns WHERE object_id = OBJECT_ID(?)", (table,))
        return {r[0].lower() for r in cur.fetchall()}

    def _ensure_schema(self):
        types = {"sqlite": SQLITE_TYPES, "pg": PG_TYPES}.get(self.dialect, MSSQL_TYPES)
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
                    if self.dialect == "pg":   # a failed statement would spoil the whole transaction: a savepoint
                        cur.execute("SAVEPOINT ix")
                        try:
                            cur.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {t}({col})")
                            cur.execute("RELEASE SAVEPOINT ix")
                        except Exception:  # noqa
                            cur.execute("ROLLBACK TO SAVEPOINT ix")
                    elif self.dialect == "sqlite":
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
        rows = [dict(zip(names, r)) for r in cur.fetchall()]
        if self.dialect == "pg":   # numeric aggregates come as Decimal, binary as memoryview
            for r in rows:
                for k, v in r.items():
                    if isinstance(v, decimal.Decimal):
                        r[k] = float(v) if v != v.to_integral_value() else int(v)
                    elif isinstance(v, memoryview):
                        r[k] = bytes(v)
        return rows

    def _run(self, fn):
        """PostgreSQL: a statement outside a transaction block is committed (or rolled back) on its own, so the
        one shared connection never stays 'idle in transaction' or poisoned by a failed statement – as SQLite and
        SQL Server behave here. Inside db.transaction() nothing changes."""
        if self.dialect != "pg" or self.tx_depth:
            return fn()
        try:
            out = fn()
            self.conn.commit()
            return out
        except Exception:
            self.conn.rollback()
            raise

    def q(self, sql, args=()):
        with self.lock:
            def go():
                cur = self.conn.cursor()
                cur.execute(sql, tuple(args))
                return self._rows(cur)
            return self._run(go)

    def one(self, sql, args=()):
        r = self.q(sql, args)
        return r[0] if r else None

    def exec(self, sql, args=()):
        with self.lock:
            def go():
                cur = self.conn.cursor()
                cur.execute(sql, tuple(args))
                return cur.rowcount
            return self._run(go)

    def insert(self, table, data):
        cols = list(data.keys())
        vals = [data[c] for c in cols]
        ph = ",".join("?" * len(cols))
        with self.lock:
            cur = self.conn.cursor()
            if self.dialect == "sqlite":
                cur.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({ph})", vals)
                return cur.lastrowid
            if self.dialect == "pg":
                def go():
                    cur.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({ph}) RETURNING id", vals)
                    return int(cur.fetchone()[0])
                return self._run(go)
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
        self.db.tx_depth += 1
        return self.db

    def __exit__(self, et, ev, tb):
        try:
            self.db.tx_depth -= 1
            if self.db.dialect == "pg" and self.db.tx_depth:
                return False          # nested: the outer block commits or rolls back the whole
            if et is None:
                self.db.conn.commit()
            else:
                self.db.conn.rollback()
        finally:
            self.db.lock.release()
        return False
