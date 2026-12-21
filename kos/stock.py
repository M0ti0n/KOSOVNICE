"""Stock from SAOP: Kosovnice reads a CSV (or Excel) file that SAOP exports on a schedule, and shows the stock next
to the material use (Poraba materiala → Zaloga). It never writes to SAOP.

Settings (Nastavitve → Zaloga SAOP, admin): the file or the folder (newest file whose name matches a pattern), how
often to look, the file's format (found automatically, can be set), which column is which (IDENT and quantity are
needed; unit, warehouse, name and available quantity can be used), unit names, which warehouses count, and a
warning age. A background thread looks at the file; a file still being written is read on the next look. A file
that can't be read (or has no stock rows) does not replace the last good stock.
"""
import fnmatch
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from . import imports
from .repo import AppError, fnum, snum

DEFAULTS = {
    "enabled": False,
    "path": "",                     # a file, or a folder (then the newest file matching `pattern`)
    "pattern": "*.csv",
    "interval_min": 10,             # how often to look at the file
    "max_age_h": 24,                # older stock gets a warning
    "sep": "auto", "encoding": "auto", "header_row": 0,      # 0 = find the row with the column names
    "cols": {"ident": "", "qty": "", "unit": "", "warehouse": "", "name": "", "available": ""},
    "use_available": False,         # count the 'available' column instead of the quantity
    "ident_zeros": True,            # 00034 = 34
    "units": {"kg": "KG", "m": "M, MET, M1", "m2": "M2, M²", "kos": "KOS, KOM, PCS, KS"},
    "default_unit": "own",          # no unit column: 'own' = the material's own unit (m / m² / kos), or kg
    "warehouses": [],               # empty = all
    "subtract_other": False,        # minus what other confirmed orders still need
    "reserve_days": 60,             # … confirmed in the last N days
}

SUGGEST = {   # column names in exports → function
    "ident": ("ident", "šifra", "sifra", "šifra artikla", "koda", "code", "artikel", "šif"),
    "qty": ("zaloga", "količina", "kolicina", "stanje", "kol.", "qty", "quantity", "stock", "količina zaloge"),
    "unit": ("em", "e.m.", "enota", "enota mere", "mera", "me", "unit", "uom"),
    "warehouse": ("skladišče", "skladisce", "skl", "skl.", "warehouse", "lokacija"),
    "name": ("naziv", "opis", "naziv artikla", "name", "description"),
    "available": ("razpoložljivo", "razpolozljivo", "prosto", "available", "na voljo"),
}
FILE_TYPES = (".csv", ".txt", ".xlsx", ".xls", ".xlsm", ".ods")


def norm_ident(v, zeros=True):
    s = re.sub(r"\s+", "", str(v if v is not None else "")).upper()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]                    # Excel turned 00034 into 34.0
    if zeros and s.isdigit():
        s = s.lstrip("0") or "0"
    return s


def _hkey(s):
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


class Stock:
    def __init__(self, app, data_dir):
        self.app = app
        self.dir = Path(data_dir) / "zaloga"
        self.lock = threading.RLock()
        self.snap = None          # last good stock
        self.status = {"state": "off"}
        self._seen = None         # (file, mtime, size) of the last read
        self._next = 0.0
        self._reserved = (0.0, None, None)
        try:
            self.snap = json.loads((self.dir / "zaloga.json").read_text(encoding="utf-8"))
            self._seen = tuple(self.snap.get("seen") or ()) or None
        except (OSError, ValueError):
            self.snap = None

    # ------------------------------------------------------------ settings
    def cfg(self):
        c = dict(DEFAULTS)
        c.update({k: v for k, v in (self.app.repo.company().get("stock") or {}).items() if k in DEFAULTS})
        c["cols"] = dict(DEFAULTS["cols"], **(c.get("cols") if isinstance(c.get("cols"), dict) else {}))
        c["units"] = dict(DEFAULTS["units"], **(c.get("units") if isinstance(c.get("units"), dict) else {}))
        if not isinstance(c.get("warehouses"), list):
            c["warehouses"] = []
        return c

    # ------------------------------------------------------------ background
    def start(self):
        t = threading.Thread(target=self._loop, name="zaloga", daemon=True)
        t.start()

    def _loop(self):
        time.sleep(5)
        while True:
            try:
                c = self.cfg()
                if c["enabled"] and str(c["path"]).strip() and time.time() >= self._next:
                    self.check(c)
            except Exception as e:  # noqa – the thread must keep running
                with self.lock:
                    self.status.update(state="error", error=f"{type(e).__name__}: {e}")
            time.sleep(10)

    # ------------------------------------------------------------ the file
    def locate(self, c):
        p = Path(str(c["path"]).strip().strip('"'))
        if not str(p):
            raise AppError("Pot do datoteke ni nastavljena.")
        if p.is_dir():
            pat = (c.get("pattern") or "*").strip() or "*"
            files = [f for f in p.iterdir() if f.is_file() and f.suffix.lower() in FILE_TYPES
                     and fnmatch.fnmatch(f.name.lower(), pat.lower())]
            if not files:
                raise AppError(f"V mapi {p} ni datoteke »{pat}«.")
            return max(files, key=lambda f: f.stat().st_mtime)
        if p.is_file():
            return p
        raise AppError(f"Datoteke ali mape {p} ni mogoče najti (ali strežnik nima dostopa do nje).")

    def _rows(self, f, c):
        data = f.read_bytes()
        name = f.name
        if c["encoding"] != "auto" and f.suffix.lower() in (".csv", ".txt"):
            text = data.decode(c["encoding"], errors="replace")
            data = text.encode("utf-8")
        rows = imports.read_sheets(name, data)[0][1]
        if c["sep"] != "auto" and f.suffix.lower() in (".csv", ".txt"):
            import csv
            import io
            text = imports._decode(data)
            rows = [[x.strip() for x in r] for r in csv.reader(io.StringIO(text), delimiter={"tab": "\t"}.get(c["sep"], c["sep"]))]
        return [[("" if v is None else str(v)).strip() for v in r] for r in rows]

    @staticmethod
    def _header_index(rows, c):
        if int(c.get("header_row") or 0) > 0:
            return min(int(c["header_row"]) - 1, max(0, len(rows) - 1))
        best, bi = -1, 0
        for i, r in enumerate(rows[:30]):
            texts = [v for v in r if v and snum(v) is None]
            score = len(texts) + 3 * sum(1 for v in r for keys in SUGGEST.values() if _hkey(v) in keys)
            if score > best:
                best, bi = score, i
        return bi

    def probe(self, c):
        """For the settings page: the file found, its column names, a few rows and suggested columns."""
        f = self.locate(c)
        rows = self._rows(f, c)
        hi = self._header_index(rows, c)
        head = [h or f"(stolpec {i + 1})" for i, h in enumerate(rows[hi] if rows else [])]
        sug = {}
        for fn, keys in SUGGEST.items():
            hit = next((h for h in head if _hkey(h) in keys), None) or next(
                (h for h in head if any(_hkey(h).startswith(k) for k in keys)), None)
            sug[fn] = hit or ""
        cols = {k: (v if v in head else "") for k, v in c["cols"].items()}
        wh_col = cols.get("warehouse") or sug.get("warehouse")
        unit_col = cols.get("unit") or sug.get("unit")
        whs, units = set(), set()
        if wh_col in head or unit_col in head:
            for r in rows[hi + 1:]:
                if wh_col in head and head.index(wh_col) < len(r) and r[head.index(wh_col)]:
                    whs.add(r[head.index(wh_col)])
                if unit_col in head and head.index(unit_col) < len(r) and r[head.index(unit_col)]:
                    units.add(r[head.index(unit_col)].upper())
        st = f.stat()
        return {"file": str(f), "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                "size": st.st_size, "header_row": hi + 1, "headers": head, "sample": rows[hi + 1:hi + 6],
                "rows": max(0, len(rows) - hi - 1), "suggest": sug, "warehouses": sorted(whs)[:200], "units": sorted(units)[:50]}

    def _unit_map(self, c):
        m = {}
        for u, names in c["units"].items():
            for n in re.split(r"[,;]", str(names or "")):
                if n.strip():
                    m[n.strip().upper()] = u
        return m

    def parse(self, rows, c):
        hi = self._header_index(rows, c)
        head = [h or f"(stolpec {i + 1})" for i, h in enumerate(rows[hi] if rows else [])]
        col = {}
        for k, name in c["cols"].items():
            if name and name in head:
                col[k] = head.index(name)
        if "ident" not in col or ("qty" not in col and not (c["use_available"] and "available" in col)):
            raise AppError("Stolpca za IDENT in količino nista izbrana (Nastavitve → Zaloga SAOP → Stolpci).")
        qcol = col["available"] if c["use_available"] and "available" in col else col["qty"]
        umap, whs = self._unit_map(c), {w.strip().upper() for w in c["warehouses"] if str(w).strip()}
        items, bad, n, skipped_wh, units_unknown = {}, 0, 0, 0, set()
        get = lambda r, k: r[col[k]].strip() if k in col and col[k] < len(r) else ""
        for r in rows[hi + 1:]:
            ident = get(r, "ident")
            if not ident or not any(r):
                continue
            if whs and get(r, "warehouse").upper() not in whs:
                skipped_wh += 1
                continue
            q = snum(r[qcol]) if qcol < len(r) else None
            if q is None:
                bad += 1
                continue
            u_raw = get(r, "unit").upper()
            u = umap.get(u_raw) if u_raw else None
            if u_raw and not u:
                units_unknown.add(u_raw)
                u = "?" + u_raw
            key = norm_ident(ident, c["ident_zeros"])
            it = items.setdefault(key, {"ident": ident, "q": {}, "name": get(r, "name")[:80]})
            uk = u or ""
            it["q"][uk] = it["q"].get(uk, 0.0) + q
            wh = get(r, "warehouse")
            if wh:
                it.setdefault("wh", {})
                it["wh"][wh] = it["wh"].get(wh, 0.0) + q
            n += 1
        return {"items": items, "rows": n, "bad_rows": bad, "skipped_wh": skipped_wh,
                "units_unknown": sorted(units_unknown)[:20], "header_row": hi + 1}

    def check(self, c=None, force=False):
        """Look at the file; read it when it changed (or `force`). Returns the status."""
        c = c or self.cfg()
        now = time.time()
        self._next = now + max(1, int(fnum(c["interval_min"]) or 10)) * 60
        with self.lock:
            self.status.update(state="checking", last_check=datetime.now().isoformat(timespec="seconds"))
        try:
            f = self.locate(c)
            st = f.stat()
            seen = (str(f), int(st.st_mtime), st.st_size)
            if now - st.st_mtime < 3 and not force:
                self._next = now + 15            # still being written: look again soon
                with self.lock:
                    self.status.update(state="waiting", error="Datoteka se še piše – preberem jo čez nekaj sekund.")
                return self.get_status()
            if seen == self._seen and self.snap and not force:
                with self.lock:
                    self.status.update(state="ok", error="")
                return self.get_status()
            rows = self._rows(f, c)
            p = self.parse(rows, c)
            if not p["rows"]:
                raise AppError("V datoteki ni nobene vrstice z IDENT in količino – ostaja prejšnja zaloga.")
            snap = {"file": str(f), "file_time": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                    "read_at": datetime.now().isoformat(timespec="seconds"), "seen": list(seen),
                    "cfg_key": self._cfg_key(c), **p}
            with self.lock:
                self.snap, self._seen = snap, seen
                self.status.update(state="ok", error="")
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
                tmp = self.dir / "zaloga.json.tmp"
                tmp.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
                tmp.replace(self.dir / "zaloga.json")
            except OSError:
                pass
        except (AppError, ValueError, OSError) as e:
            with self.lock:
                self.status.update(state="error", error=str(e) if isinstance(e, (AppError, ValueError)) else f"{type(e).__name__}: {e}")
        return self.get_status()

    @staticmethod
    def _cfg_key(c):
        return json.dumps({k: c[k] for k in ("cols", "use_available", "ident_zeros", "units", "warehouses", "header_row", "sep", "encoding")},
                          sort_keys=True, ensure_ascii=False)

    def get_status(self):
        c = self.cfg()
        with self.lock:
            s = dict(self.status)
            snap = self.snap
        if not c["enabled"]:
            s["state"] = "off"
        if snap:
            age_h = (datetime.now() - datetime.fromisoformat(snap["file_time"])).total_seconds() / 3600
            mats = [m for m in self.app.repo.materials() if m.get("ident")]
            keys = {norm_ident(m["ident"], c["ident_zeros"]) for m in mats}
            items = snap["items"]
            s.update(file=snap["file"], file_time=snap["file_time"], read_at=snap["read_at"], rows=snap["rows"],
                     items=len(items), matched=sum(1 for k in items if k in keys),
                     materials_with_ident=len(mats), materials_found=sum(1 for k in keys if k in items),
                     unmatched=sorted((v["ident"] for k, v in items.items() if k not in keys), key=str)[:30],
                     bad_rows=snap.get("bad_rows", 0), units_unknown=snap.get("units_unknown", []),
                     age_h=round(age_h, 1), stale=age_h > float(fnum(c["max_age_h"]) or 24),
                     settings_changed=snap.get("cfg_key") != self._cfg_key(c))
        return s

    # ------------------------------------------------------------ use
    def annotate(self, rep, exclude_order=None):
        """Stock next to each material of a report (artikel or order): m['stock'] in the material's unit."""
        c = self.cfg()
        with self.lock:
            snap = self.snap
        if not c["enabled"] or not snap:
            return rep
        target = {"A": "m", "B": "m2", "C": "kos"}
        res = self._reserved_needs(c, exclude_order) if c["subtract_other"] else {}
        for m in rep.get("materials") or []:
            if not m.get("ident"):
                continue
            key = norm_ident(m["ident"], c["ident_zeros"])
            it = snap["items"].get(key)
            if not it:
                m["stock"], m["stock_note"] = 0.0, "ni v zalogi SAOP"
                continue
            tu, um = target.get(m.get("calc"), "kos"), float(m.get("unit_mass") or 0)
            total, kg, raw, unknown = 0.0, 0.0, [], []
            for u, q in it["q"].items():
                u2 = u or ("kg" if c["default_unit"] == "kg" else tu)
                raw.append(f"{q:g} {u[1:] if u.startswith('?') else (u or u2)}".replace("m2", "m²"))
                if u2 == tu:
                    total += q
                    kg += q * um
                elif u2 == "kg" and um > 0:
                    total += q / um
                    kg += q
                elif tu == "kg":
                    total += q * um
                else:
                    unknown.append(u2.lstrip("?"))
            m["stock"] = round(total, 4)
            m["stock_kg"] = round(kg, 3)
            m["stock_raw"] = ", ".join(raw)
            if unknown:
                m["stock_note"] = "enote ni mogoče pretvoriti: " + ", ".join(sorted(set(unknown)))
            if c["subtract_other"]:
                r = res.get(key)
                if r:
                    m["stock_reserved"] = round(r["qty"], 4)
                    m["stock_reserved_by"] = r["orders"][:10]
                m["stock_free"] = round(m["stock"] - (r["qty"] if r else 0.0), 4)
        age_h = (datetime.now() - datetime.fromisoformat(snap["file_time"])).total_seconds() / 3600
        rep["stock"] = {"file_time": snap["file_time"], "read_at": snap["read_at"], "subtract_other": c["subtract_other"],
                        "reserve_days": c["reserve_days"], "stale": age_h > float(fnum(c["max_age_h"]) or 24), "age_h": round(age_h, 1)}
        return rep

    def _reserved_needs(self, c, exclude_order):
        """What confirmed orders (of the last N days, without this one) need, per IDENT, in the material's unit."""
        days = max(1, int(fnum(c["reserve_days"]) or 60))
        since = datetime.fromtimestamp(time.time() - days * 86400).isoformat(timespec="seconds")
        orders = [n for n in self.app.repo.search_narocila("", "potrjeno")]
        sig = tuple(sorted((n["id"], n.get("updated") or "") for n in orders))
        t, key, cache = self._reserved
        if key != (sig, since[:13]) or time.time() - t > 120:
            cache = {}
            for n in orders:
                full = self.app.repo.narocilo(n["id"])
                if not full or (full.get("confirmed_at") or "") < since:
                    continue
                try:
                    rep = self.app.repo.report_narocilo(n["id"], 1)
                except AppError:
                    continue
                for m in rep["materials"]:
                    if m.get("ident"):
                        k = norm_ident(m["ident"], c["ident_zeros"])
                        e = cache.setdefault(k, {})
                        e[n["id"]] = (n["number"], e.get(n["id"], (n["number"], 0.0))[1] + m["gross_qty"])
            self._reserved = (time.time(), (sig, since[:13]), cache)
        out = {}
        for k, per in cache.items():
            rows = [(nid, num, q) for nid, (num, q) in per.items() if nid != exclude_order]
            if rows:
                out[k] = {"qty": sum(q for _, _, q in rows), "orders": [num for _, num, _ in rows]}
        return out


def clean_settings(d):
    """Shared settings of the stock reader, as saved (Nastavitve → Zaloga SAOP)."""
    d = d if isinstance(d, dict) else {}
    s = lambda k, n=200: str(d.get(k) if d.get(k) is not None else DEFAULTS[k]).strip()[:n]
    i = lambda k, lo, hi: max(lo, min(hi, int(fnum(d.get(k)) if fnum(d.get(k)) is not None else DEFAULTS[k])))
    pick = lambda k, ok: d.get(k) if d.get(k) in ok else DEFAULTS[k]
    cols = d.get("cols") if isinstance(d.get("cols"), dict) else {}
    units = d.get("units") if isinstance(d.get("units"), dict) else {}
    whs = d.get("warehouses") if isinstance(d.get("warehouses"), list) else []
    return {
        "enabled": bool(d.get("enabled")), "path": s("path", 400), "pattern": s("pattern", 80) or "*",
        "interval_min": i("interval_min", 1, 1440), "max_age_h": i("max_age_h", 1, 720),
        "sep": pick("sep", ("auto", ";", ",", "tab", "|")), "encoding": pick("encoding", ("auto", "utf-8", "cp1250", "latin-1")),
        "header_row": i("header_row", 0, 100),
        "cols": {k: str(cols.get(k) or "").strip()[:120] for k in DEFAULTS["cols"]},
        "use_available": bool(d.get("use_available")), "ident_zeros": bool(d.get("ident_zeros", True)),
        "units": {k: str(units.get(k) if units.get(k) is not None else DEFAULTS["units"][k]).strip()[:200] for k in DEFAULTS["units"]},
        "default_unit": pick("default_unit", ("own", "kg")),
        "warehouses": [str(w).strip()[:60] for w in whs if str(w).strip()][:200],
        "subtract_other": bool(d.get("subtract_other")), "reserve_days": i("reserve_days", 1, 3650),
    }
