"""Bulk import of the old Excel KOSOVNICE (one file per artikel) into Kosovnice.

    py -3 tools\\bulk_import.py "\\\\streznik\\kosovnice"            (dry run: only report, nothing is written)
    py -3 tools\\bulk_import.py "\\\\streznik\\kosovnice" --write    (import)

Every .xls/.xlsx/.xlsm file below the folder is read with the same reader as the app's "stara KOSOVNICA" import.
The file name gives the artikel:   "BOBEN POGONSKI 1567-52-12, 522674.xls"  ->  naziv, drawing number, SAOP number.

What a file becomes depends on what is inside:
  * one drawing (the one in the file name)  -> that artikel with its kosovnica
  * only some positions ("...-POZ-1-2-3")   -> artikel 1567-52-12-POZ-1-2-3, linked to the drawing as its parent
  * several drawings (a machine / assembly) -> the artikel from the file name with a sub-row for every drawing;
                                               each drawing becomes (or is linked to) its own artikel
A drawing that appears in many files is stored once. When two files disagree, the NEWER file wins
(--keep-first keeps the first one); every such case is listed in the report.

Safe to stop and run again: files already imported (same path and date) are skipped.
At the end a report (CSV, opens in Excel) lists every file: OK / opozorilo / napaka and why.
"""
import argparse
import configparser
import csv
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import server  # noqa: E402  (App: database + repo + matcher, configured from config.ini)
from kos import imports  # noqa: E402
from kos.repo import AppError, nkey  # noqa: E402

NAME_RX = re.compile(r"^(?P<naziv>.*?)\s+(?P<risba>[^\s,]*\d[^\s,]*)\s*(?:,\s*(?P<artikel>\d{6}))?\s*$")


def parse_filename(path):
    """'BOBEN POGONSKI 1567-52-12, 522674' -> ('BOBEN POGONSKI', '1567-52-12', '522674')"""
    stem = re.sub(r"\s+", " ", Path(path).stem).strip()
    # copies made by Windows/users: "… (2)", "… - kopija", "… - Copy"
    stem = re.sub(r"(\s*\(\d+\)|\s*-?\s*(kopija|copy|kopie)(\s*\(\d+\))?)+$", "", stem, flags=re.I).strip()
    m = NAME_RX.match(stem)
    if not m:
        return stem, "", ""
    return m.group("naziv").strip(" -,"), m.group("risba").strip(), m.group("artikel") or ""


def base_drawing(dn):
    """'1567-52-12-POZ-1-2-3' -> '1567-52-12' (the drawing a positions-artikel belongs to)."""
    m = re.match(r"^(.*?)[\s\-_]*POZ\b.*$", dn, re.I)
    return m.group(1) if m else ""


def to_art_lines(src, source):
    out = []
    for ln in src:
        m = ln.get("material")
        row = {"pos": ln.get("pos"), "qty": ln.get("qty"), "length": ln.get("length"), "width": ln.get("width"),
               "d_out": ln.get("d_out"), "d_in": ln.get("d_in"), "corr": ln.get("corr"),
               "mat_text": ln.get("mat_raw"), "source": source[:60]}
        if m:
            row["material_id"] = m["id"]
            row["flag"] = "ambiguous" if ln.get("status") == "ambiguous" else ""
        else:  # not in the base: keep the old file's mass so the kosovnica still adds up
            row.update(naziv=ln.get("target") or ln.get("naziv_raw"), unit_mass=ln.get("unit_mass"),
                       calc=ln.get("calc") or ("B" if ln.get("width") or ln.get("d_out") else "A"), flag="unknown")
        if ln.get("notice"):
            row["note"] = ln["notice"]
        out.append(row)
    return out


def same_lines(a, b):
    key = lambda l: (str(l.get("pos") or ""), l.get("material_id") or l.get("child_id") or (l.get("naziv") or "").upper(),
                     round(float(l.get("qty") or 0), 4), round(float(l.get("length") or 0), 2),
                     round(float(l.get("width") or 0), 2), round(float(l.get("d_out") or 0), 2))
    return sorted(map(key, a)) == sorted(map(key, b))


class Importer:
    def __init__(self, app, write, keep_first):
        self.app, self.repo, self.db = app, app.repo, app.db
        self.write, self.keep_first = write, keep_first
        if self.db.dialect == "sqlite":
            self.db.exec("""CREATE TABLE IF NOT EXISTS bulk_log (path TEXT, mtime TEXT, status TEXT, artikel_id INTEGER,
                            message TEXT, at TEXT)""")
            self.db.exec("CREATE TABLE IF NOT EXISTS bulk_src (artikel_id INTEGER, src_mtime TEXT, saved TEXT)")
        else:
            self.db.exec("""IF OBJECT_ID('bulk_log') IS NULL CREATE TABLE bulk_log (path NVARCHAR(900), mtime NVARCHAR(40),
                            status NVARCHAR(20), artikel_id INT, message NVARCHAR(MAX), at NVARCHAR(40))""")
            self.db.exec("""IF OBJECT_ID('bulk_src') IS NULL CREATE TABLE bulk_src (artikel_id INT, src_mtime NVARCHAR(40),
                            saved NVARCHAR(40))""")
        self.db.commit()
        self.dry = {}  # dry run: drawing key -> (lines, file date) as the import would have stored them

    # where an artikel's kosovnica came from: (file date, artikel.updated right after the import) or None
    def source_of(self, aid):
        r = self.db.one("SELECT src_mtime, saved FROM bulk_src WHERE artikel_id=?", (aid,))
        return (r["src_mtime"], r["saved"]) if r else None

    def remember_source(self, aid, mtime):
        a = self.repo.artikel(aid, with_lines=False)
        self.db.exec("DELETE FROM bulk_src WHERE artikel_id=?", (aid,))
        self.db.exec("INSERT INTO bulk_src (artikel_id, src_mtime, saved) VALUES (?,?,?)", (aid, mtime, a["updated"]))
        self.db.commit()

    def done_before(self, path, mtime):
        r = self.db.one("SELECT status FROM bulk_log WHERE path=? AND mtime=?", (str(path), mtime))
        return r and r["status"] in ("OK", "opozorilo")

    def log(self, path, mtime, status, aid, msg):
        if self.write:
            self.db.exec("DELETE FROM bulk_log WHERE path=?", (str(path),))
            self.db.exec("INSERT INTO bulk_log (path, mtime, status, artikel_id, message, at) VALUES (?,?,?,?,?,?)",
                         (str(path), mtime, status, aid, msg[:4000], datetime.now().isoformat(timespec="seconds")))
            self.db.commit()

    # ---- one drawing -> artikel (create, or replace when allowed)
    def put_artikel(self, dn, name, artikel_no, lines, mtime, notes, parent_id=None, positions="", assembly=False):
        """Rules when the drawing already exists:
        * made or edited in the app (not by this import, or changed after it) -> never overwritten
        * imported before from another file with a different kosovnica -> newer file wins (--keep-first: first)
        The SAOP number and name are filled in when they were missing."""
        clean = [self.repo._clean_line(l) for l in lines]
        key = nkey(dn)
        if not self.write:  # dry run: same decisions against what the run would have stored so far
            ex = self.repo.artikel_by_drawing(dn)
            prev = self.dry.get(key)
            if assembly:  # sub-rows only exist after a real import – nothing to compare in a dry run
                self.dry.setdefault(key, ([], mtime))
                return ex["id"] if ex else -1
            if ex and not prev:
                src = self.source_of(ex["id"])
                have = self.repo.artikel(ex["id"])["lines"]
                differs = bool(have) and not same_lines(have, clean)
                if not src or (ex["updated"] or "") > (src[1] or ""):
                    if differs:
                        notes.append(f"{dn}: že obstaja in je urejen v aplikaciji – obdržan, datoteka prezrta")
                    return ex["id"]
                if differs:
                    newer = mtime >= (src[0] or "") and not self.keep_first
                    notes.append(f"{dn}: kosovnica se razlikuje od prej uvožene – " + ("zamenjana z novejšo datoteko" if newer else "obdržana prejšnja"))
                    if not newer:
                        return ex["id"]
                self.dry[key] = (clean, mtime)
                return ex["id"]
            if prev and prev[0] and not same_lines(prev[0], clean):
                newer = mtime >= prev[1] and not self.keep_first
                notes.append(f"{dn}: kosovnica se razlikuje od prej uvožene – " + ("zamenjana z novejšo datoteko" if newer else "obdržana prejšnja"))
                if not newer:
                    return -1
            self.dry[key] = (clean, mtime)
            return ex["id"] if ex else -1

        ex = self.repo.artikel_by_drawing(dn)
        if artikel_no:
            other = self.repo.artikel_by_no(artikel_no)
            if other and (not ex or other["id"] != ex["id"]):
                notes.append(f"številka artikla {artikel_no} je že pri risbi {other['drawing_no']} – {dn} ostane brez nje")
                artikel_no = ""
        data = {"drawing_no": dn, "drawing_name": name, "artikel_no": artikel_no, "lines": lines,
                "_log": "uvoženo iz stare kosovnice", "parent_id": parent_id, "positions": positions}
        if not ex:
            aid = self.repo.save_artikel(data, None, "uvoz")
            self.remember_source(aid, mtime)
            return aid
        aid = ex["id"]
        have = self.repo.artikel(aid)["lines"]
        data["artikel_no"] = (ex["artikel_no"] or "") or artikel_no
        data["drawing_name"] = ex["drawing_name"] or name
        src = self.source_of(aid)
        edited_in_app = not src or (ex["updated"] or "") > (src[1] or "")
        replace = False
        if have and not same_lines(have, clean):
            if edited_in_app:
                notes.append(f"{dn}: že obstaja in je urejen v aplikaciji – obdržan, datoteka prezrta")
            elif self.keep_first or mtime < (src[0] or ""):
                notes.append(f"{dn}: kosovnica se razlikuje od prej uvožene – obdržana prejšnja")
            else:
                notes.append(f"{dn}: kosovnica se razlikuje od prej uvožene – zamenjana z novejšo datoteko")
                replace = True
        elif not have:
            replace = True  # empty artikel (e.g. created from an order): fill it
        header_new = data["artikel_no"] != (ex["artikel_no"] or "") or data["drawing_name"] != (ex["drawing_name"] or "")
        if replace:
            self.repo.save_artikel(data, aid, "uvoz")
            self.remember_source(aid, mtime)
        elif header_new:
            data["lines"] = [{k: l[k] for k in ("kind", "pos", "material_id", "child_id", "naziv", "mat_text", "unit_mass",
                                                "calc", "qty", "length", "width", "d_out", "d_in", "corr", "corr_expr", "note",
                                                "flag", "source")} for l in have]
            self.repo.save_artikel(data, aid, "uvoz")
            if src and not edited_in_app:
                self.remember_source(aid, src[0])
        return aid

    def import_file(self, path):
        mtime = datetime.fromtimestamp(os.path.getmtime(path)).isoformat(timespec="seconds")
        if self.write and self.done_before(path, mtime):
            return "preskočeno", None, "že uvoženo"
        naziv, risba, artikel_no = parse_filename(path)
        notes = []
        try:
            sheets = imports.read_sheets(path.name, path.read_bytes())
            leg = imports.is_legacy(sheets)
            if not leg:
                raise AppError("ni v obliki stare KOSOVNICE (glava POZ … NAZIV ni najdena)")
            parsed = imports.parse_legacy(leg[1])
            notes += parsed["warnings"]
            m = self.app.matcher
            for d in parsed["drawings"]:
                imports.propose(d["lines"], m, self.repo.groups)
            imports.propose(parsed["machine_lines"], m, self.repo.groups)
            drawings, mlines = parsed["drawings"], parsed["machine_lines"]
            all_lines = mlines + [l for d in drawings for l in d["lines"]]
            unknown = sum(1 for l in all_lines if l["status"] == "unknown")
            ambig = sum(1 for l in all_lines if l["status"] == "ambiguous")
            if unknown:
                notes.append(f"{unknown} vrstic z materialom, ki ga ni v bazi (masa iz stare datoteke)")
            if ambig:
                notes.append(f"{ambig} vrstic za preveriti (več enakih nazivov v bazi)")
            src = path.name
            if not risba:
                risba = drawings[0]["drawing_no"] if len(drawings) == 1 else ""
            if not risba:
                raise AppError("iz imena datoteke ne razberem številke risbe")

            single = len(drawings) == 1 and not mlines
            if single or (not drawings):
                d = drawings[0] if drawings else {"drawing_no": risba, "name": naziv, "lines": mlines}
                parent, pos = None, ""
                b = base_drawing(risba)
                if b:  # only some positions of a drawing
                    p = self.repo.artikel_by_drawing(b)
                    parent = p["id"] if p else None
                    pos = ",".join(re.findall(r"\d+[a-zA-Z]?", risba[len(b):]))
                    kind = "pozicije risbe"
                else:
                    kind = "ena risba"
                    if drawings and nkey(d["drawing_no"]) != nkey(risba):
                        notes.append(f"v datoteki je risba {d['drawing_no']}, v imenu {risba} – uporabljena iz imena")
                aid = self.put_artikel(risba, naziv or d.get("name") or "", artikel_no,
                                       to_art_lines(d["lines"], "stara kosovnica"), mtime, notes, parent, pos)
                msg = kind
            else:
                subs, own = [], []
                for d in [d for d in drawings if nkey(d["drawing_no"]) == nkey(risba)]:
                    # the file's own (assembly) drawing is listed inside it: its rows belong to the root itself
                    own += [dict(l, qty=(l.get("qty") or 0) * (d["qty"] or 1)) for l in d["lines"]]
                drawings = [d for d in drawings if nkey(d["drawing_no"]) != nkey(risba)]
                mlines = mlines + own
                for i, d in enumerate(drawings):
                    cid = self.put_artikel(d["drawing_no"], d["name"], "", to_art_lines(d["lines"], "stara kosovnica"), mtime, notes)
                    subs.append({"kind": "sub", "child_id": cid if cid and cid > 0 else None, "pos": str(i + 1),
                                 "qty": d["qty"]})
                lines = to_art_lines(mlines, "stara kosovnica") + [s for s in subs if s["child_id"]]
                aid = self.put_artikel(risba, naziv or parsed["machine_name"], artikel_no, lines, mtime, notes, assembly=True)
                msg = f"sestav: {len(drawings)} risb" + (f" + {len(mlines)} pozicij brez risbe" if mlines else "")
            status = "opozorilo" if notes else "OK"
            text = msg + ("; " + "; ".join(notes) if notes else "")
            self.log(path, mtime, status, aid if aid and aid > 0 else None, text)
            return status, aid, text
        except Exception as e:  # noqa – one bad file must not stop 50 000 others
            self.db.rollback()
            text = str(e) or e.__class__.__name__
            self.log(path, mtime, "napaka", None, text)
            return "napaka", None, text


def main():
    ap = argparse.ArgumentParser(description="Uvoz starih Excel kosovnic (ena datoteka = en artikel).")
    ap.add_argument("folder", help="mapa s kosovnicami (pregleda tudi podmape)")
    ap.add_argument("--write", action="store_true", help="res zapiši v bazo (brez tega samo poročilo)")
    ap.add_argument("--keep-first", action="store_true", help="pri razlikah obdrži prvo uvoženo, ne novejše")
    ap.add_argument("--limit", type=int, default=0, help="samo prvih N datotek (za preizkus)")
    ap.add_argument("--config", default=str(ROOT / "config.ini"))
    ap.add_argument("--data", help="mapa SQLite baze (namesto config.ini)")
    ap.add_argument("--report", default="", help="pot do poročila .csv")
    a = ap.parse_args()

    cfg = configparser.ConfigParser()
    cfg.read(a.config, encoding="utf-8-sig")
    for sec in ("server", "db", "dwg"):
        if not cfg.has_section(sec):
            cfg.add_section(sec)
    if a.data:
        cfg.set("db", "data_dir", a.data)
    tmp = None
    if not a.write and not cfg.get("db", "mssql", fallback="").strip():
        # trial run: work on a copy, so the real database is not even upgraded or created ("nič se ne zapiše")
        import shutil
        import tempfile
        src = Path(cfg.get("db", "data_dir", fallback="") or (ROOT / "data"))
        src = (src if src.is_absolute() else ROOT / src) / "kosovnice.sqlite"
        tmp = Path(tempfile.mkdtemp(prefix="kos_preizkus_"))
        if src.is_file():
            import sqlite3
            with sqlite3.connect(f"file:{src}?mode=ro", uri=True) as s_, sqlite3.connect(str(tmp / "kosovnice.sqlite")) as d_:
                s_.backup(d_)
        cfg.set("db", "data_dir", str(tmp))
    try:
        app = server.App(cfg)
    except server.MigrationError as e:
        sys.exit("Baza ni pripravljena: " + str(e) + "\nNajprej enkrat zaženi Kosovnice (py server.py).")
    imp = Importer(app, a.write, a.keep_first)

    files = sorted((p for p in Path(a.folder).rglob("*") if p.suffix.lower() in (".xls", ".xlsx", ".xlsm")
                    and not p.name.startswith("~$")), key=lambda p: os.path.getmtime(p))  # oldest first: newer wins
    if a.limit:
        files = files[:a.limit]
    report = Path(a.report or f"uvoz_kosovnic_{datetime.now():%Y%m%d_%H%M}{'' if a.write else '_PREIZKUS'}.csv")
    print(f"{len(files)} datotek · {'UVOZ' if a.write else 'PREIZKUS (nič se ne zapiše; za uvoz dodaj --write)'}")
    counts, t0 = {}, time.time()
    with open(report, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["Datoteka", "Stanje", "Artikel ID", "Opis"])
        for i, p in enumerate(files, 1):
            st, aid, text = imp.import_file(p)
            counts[st] = counts.get(st, 0) + 1
            w.writerow([str(p), st, aid if aid and aid > 0 else "", text])
            if a.write and (i % 200 == 0 or i == len(files)):
                imp.repo.bump_data_version()  # a running server picks up the new artikli in its search
            if i % 200 == 0 or i == len(files):
                el = time.time() - t0
                print(f"  {i}/{len(files)}  ({el / i * (len(files) - i) / 60:.0f} min do konca)  " +
                      " · ".join(f"{k} {v}" for k, v in counts.items()), flush=True)
    if tmp:
        try:
            app.db.conn.close()
        except Exception:  # noqa
            pass
        shutil.rmtree(tmp, ignore_errors=True)
    print("Poročilo:", report.resolve())
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
