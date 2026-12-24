"""Bring artikli (with their kosovnice) and orders from another Kosovnice – e.g. the local copy on a PC – into a
database that is already in use (the server). Unlike copy_db.py the target keeps everything it has; only what is
missing there is added, with new ids.

    python3 tools/merge_db.py --from kosovnice.sqlite --to-postgres "dbname=kosovnice" --dry-run
    python3 tools/merge_db.py --from kosovnice.sqlite --to-postgres "dbname=kosovnice"
    python3 tools/merge_db.py --from kosovnice.sqlite --to-postgres "dbname=kosovnice" --orders N26-0012,N26-0013
    python3 tools/merge_db.py --from kosovnice.sqlite --to-postgres "dbname=kosovnice" --drawings 1561-03-00
    (--to-sqlite path / --to-mssql "..." for other targets)

What is taken:
  * without --orders / --drawings: every artikel and order of the source that the target does not have;
    with them: those orders (with all artikli they use) / those artikli – always with their sub-assemblies
  * artikli: by drawing number (spaces, dashes and case do not matter). One the target already has is NOT
    changed – the copied orders and sub-assemblies point to the target's artikel (listed in the report)
  * orders: by number; one the target already has is skipped. Confirmed orders stay confirmed with their frozen
    kosovnice
  * materials: matched by name and IDENT; a material the target does not have (added by hand on the PC) is added
  * history and attachments of what is copied come along; users, settings and the material base are not touched
  * an artikel number the target already uses for another drawing is left out on the copy (listed)
  * without --orders / --drawings also the company profiles for imports (Profili podjetij) and their table layouts
    the target lacks; a company the target already has keeps its rules and only gets the layouts it lacks
    (--no-profiles leaves them out)
Everything is one transaction: either all of it or nothing. --dry-run shows the plan and changes nothing.
"""
import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kos import imports  # noqa: E402
from kos.db import Database  # noqa: E402


def nkey(s):
    return re.sub(r"[\s\-_]+", "", str(s or "").upper())


def mkey(name, ident):
    return (re.sub(r"\s+", " ", str(name or "").strip().upper()), str(ident or "").strip().lstrip("0"))


class _DryRun(Exception):
    pass


def merge(src, dst, orders=None, drawings=None, dry=False, log=print, profiles=True):
    rep = {"artikli_new": [], "artikli_kept": [], "orders_new": [], "orders_kept": [], "materials_new": [],
           "artikel_no_dropped": [], "missing": [], "companies_new": [], "layouts_new": []}
    # ---------------- what to take
    s_art = {r["id"]: r for r in src.q("SELECT * FROM artikli")}
    s_by_key = {nkey(a["drawing_no"]): a["id"] for a in s_art.values()}
    s_lines = {}
    for l in src.q("SELECT * FROM art_lines ORDER BY artikel_id, sort, id"):
        s_lines.setdefault(l["artikel_id"], []).append(l)
    s_nar = {r["id"]: r for r in src.q("SELECT * FROM narocila")}
    s_nlines = {}
    for l in src.q("SELECT * FROM nar_lines ORDER BY narocilo_id, sort, id"):
        s_nlines.setdefault(l["narocilo_id"], []).append(l)

    want_n = []
    if orders:
        by_num = {n["number"].upper(): i for i, n in s_nar.items()}
        for num in orders:
            i = by_num.get(num.strip().upper())
            (want_n.append(i) if i else rep["missing"].append(f"naročilo {num}"))
    elif not drawings:
        want_n = list(s_nar)
    want_a = []
    if drawings:
        for d in drawings:
            i = s_by_key.get(nkey(d))
            (want_a.append(i) if i else rep["missing"].append(f"risba {d}"))
    elif not orders:
        want_a = list(s_art)
    for nid in want_n:
        want_a += [l["artikel_id"] for l in s_nlines.get(nid, []) if l["artikel_id"]]
        snap = json.loads(s_nar[nid]["snapshot"]) if s_nar[nid].get("snapshot") else None
        if snap:   # artikli frozen in a confirmed order that are no longer in the source's list
            want_a += [int(k) for k in snap.get("artikli", {}) if int(k) in s_art]

    todo, seen = [], set()

    def add(aid):   # sub-assemblies first, so a parent's lines can point to them
        if aid in seen or aid not in s_art:
            return
        seen.add(aid)
        for l in s_lines.get(aid, []):
            if l["kind"] == "sub" and l["child_id"]:
                add(l["child_id"])
        todo.append(aid)
    for aid in want_a:
        add(aid)

    # ---------------- target as it is
    d_by_key = {r["dkey"] or nkey(r["drawing_no"]): r["id"] for r in dst.q("SELECT id, drawing_no, dkey FROM artikli")}
    d_artno = {str(r["artikel_no"]): r["id"] for r in dst.q("SELECT id, artikel_no FROM artikli WHERE artikel_no IS NOT NULL AND artikel_no<>''")}
    d_nums = {r["number"].upper() for r in dst.q("SELECT number FROM narocila")}
    d_mats = {}
    for m in dst.q("SELECT id, name, ident FROM materials"):
        d_mats.setdefault(mkey(m["name"], m["ident"]), m["id"])
    s_mats = {m["id"]: m for m in src.q("SELECT * FROM materials")}
    mat_cols = [c for c in s_mats[next(iter(s_mats))].keys() if c != "id"] if s_mats else []

    amap, mmap, lmap = {}, {}, {}

    def mat(mid):
        if not mid:
            return None
        if mid in mmap:
            return mmap[mid]
        m = s_mats.get(mid)
        if not m:
            return None
        k = mkey(m["name"], m["ident"])
        if k not in d_mats:
            d_mats[k] = dst.insert("materials", {c: m[c] for c in mat_cols})
            rep["materials_new"].append(f"{m['name']}" + (f" ({m['ident']})" if m.get("ident") else ""))
        mmap[mid] = d_mats[k]
        return mmap[mid]

    try:
        with dst.transaction():
            # ---------------- artikli
            for aid in todo:
                a = s_art[aid]
                k = nkey(a["drawing_no"])
                if k in d_by_key:
                    amap[aid] = d_by_key[k]
                    rep["artikli_kept"].append(a["drawing_no"])
                    continue
                row = {c: a[c] for c in a if c not in ("id",)}
                row["dkey"] = k
                row["parent_id"] = None
                if row.get("artikel_no") and str(row["artikel_no"]) in d_artno:
                    rep["artikel_no_dropped"].append(f"{a['drawing_no']}: artikel {row['artikel_no']} je na strežniku že pri drugi risbi")
                    row["artikel_no"] = ""
                new = dst.insert("artikli", row)
                amap[aid] = d_by_key[k] = new
                if row.get("artikel_no"):
                    d_artno[str(row["artikel_no"])] = new
                rep["artikli_new"].append(a["drawing_no"])
                for l in s_lines.get(aid, []):
                    lr = {c: l[c] for c in l if c != "id"}
                    lr["artikel_id"] = new
                    lr["material_id"] = mat(l["material_id"])
                    lr["child_id"] = amap.get(l["child_id"]) if l["child_id"] else None
                    dst.insert("art_lines", lr)
                for h in src.q("SELECT * FROM history WHERE entity='artikel' AND entity_id=? ORDER BY id", (aid,)):
                    dst.insert("history", {"entity": "artikel", "entity_id": new, "at": h["at"], "who": h["who"], "text": h["text"]})
                for f in src.q("SELECT * FROM attachments WHERE artikel_id=?", (aid,)):
                    dst.insert("attachments", {c: f[c] for c in f if c not in ("id", "artikel_id")} | {"artikel_id": new})
            for aid in todo:   # »new artikel from positions« keeps the link to its original when both are there
                p = s_art[aid].get("parent_id")
                if p and p in amap and s_art[aid]["drawing_no"] in rep["artikli_new"]:
                    dst.exec("UPDATE artikli SET parent_id=? WHERE id=?", (amap[p], amap[aid]))

            # ---------------- orders
            for nid in want_n:
                n = s_nar[nid]
                if n["number"].upper() in d_nums:
                    rep["orders_kept"].append(n["number"])
                    continue
                row = {c: n[c] for c in n if c not in ("id", "snapshot")}
                new = dst.insert("narocila", row)
                d_nums.add(n["number"].upper())
                for l in s_nlines.get(nid, []):
                    lr = {c: l[c] for c in l if c != "id"}
                    lr["narocilo_id"] = new
                    lr["artikel_id"] = amap.get(l["artikel_id"]) if l["artikel_id"] else None
                    lmap[l["id"]] = dst.insert("nar_lines", lr)
                if n.get("snapshot"):
                    snap = _remap_snapshot(json.loads(n["snapshot"]), amap, mat, lmap)
                    dst.exec("UPDATE narocila SET snapshot=? WHERE id=?", (json.dumps(snap, ensure_ascii=False), new))
                for h in src.q("SELECT * FROM history WHERE entity='narocilo' AND entity_id=? ORDER BY id", (nid,)):
                    dst.insert("history", {"entity": "narocilo", "entity_id": new, "at": h["at"], "who": h["who"], "text": h["text"]})
                dst.insert("history", {"entity": "narocilo", "entity_id": new, "at": n.get("updated") or "", "who": "",
                                       "text": "preneseno z druge namestitve Kosovnic"})
                rep["orders_new"].append(n["number"])
            if profiles and not orders and not drawings:
                # company profiles and table layouts of the PC: the ones the server lacks (its own stay as they are)
                pr = imports.import_profiles(dst, imports.export_profiles(src), "new", "prenos")
                rep["companies_new"] = pr["companies_new"]
                rep["layouts_new"] = [f"{pr['layouts_new'] + pr['layouts_changed']} oblik tabel"] if pr["layouts_new"] + pr["layouts_changed"] else []
            if dry:
                raise _DryRun()
    except _DryRun:
        pass
    return rep


def _remap_snapshot(snap, amap, mat, lmap):
    """A confirmed order's frozen kosovnice use ids of the source: artikli, their lines, materials, order lines."""
    def arts(d):
        out = {}
        for k, a in (d or {}).items():
            nk = amap.get(int(k), int(k))
            a = dict(a, id=nk)
            a["lines"] = [dict(l, artikel_id=nk, child_id=amap.get(l.get("child_id"), l.get("child_id")) if l.get("child_id") else None,
                               material_id=mat(l.get("material_id")) if l.get("material_id") else None) for l in a.get("lines", [])]
            out[str(nk)] = a
        return out

    def mats(d):
        out = {}
        for k, m in (d or {}).items():
            nk = mat(int(k)) or int(k)
            out[str(nk)] = dict(m, id=nk)
        return out
    snap = dict(snap)
    snap["artikli"], snap["mats"] = arts(snap.get("artikli")), mats(snap.get("mats"))
    snap["per_line"] = {str(lmap.get(int(k), k)): v for k, v in (snap.get("per_line") or {}).items()}
    if snap.get("line_over"):
        snap["line_over"] = {str(lmap.get(int(k), k)): dict(v, artikli=arts(v.get("artikli")), mats=mats(v.get("mats")))
                             for k, v in snap["line_over"].items()}
    return snap


def report(rep, dry):
    p = print
    p("\nPREGLED (nič ni spremenjeno – brez --dry-run se prenese)" if dry else "\nPRENESENO")
    for title, key in (("Novi artikli", "artikli_new"), ("Artikli, ki jih strežnik že ima (ostanejo, kot so)", "artikli_kept"),
                       ("Nova naročila", "orders_new"), ("Naročila, ki jih strežnik že ima (preskočena)", "orders_kept"),
                       ("Novi materiali (ročno dodani na računalniku)", "materials_new"),
                       ("Številka artikla izpuščena", "artikel_no_dropped"), ("Ni v izvorni bazi", "missing"),
                       ("Novi profili podjetij (uvoz)", "companies_new"), ("Nove oblike tabel pri uvozu", "layouts_new")):
        items = rep[key]
        if items:
            p(f"  {title}: {len(items)}")
            for x in items[:60]:
                p(f"    - {x}")
            if len(items) > 60:
                p(f"    … še {len(items) - 60}")
    if not rep["artikli_new"] and not rep["orders_new"] and not rep["companies_new"] and not rep["layouts_new"]:
        p("  Ni česa prenesti – strežnik že ima vse izbrano.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="src", required=True, help="SQLite file of the other Kosovnice (kosovnice.sqlite)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--to-postgres")
    g.add_argument("--to-mssql")
    g.add_argument("--to-sqlite")
    ap.add_argument("--orders", default="", help="only these orders (numbers, comma-separated) with their artikli")
    ap.add_argument("--drawings", default="", help="only these artikli (drawing numbers, comma-separated)")
    ap.add_argument("--dry-run", action="store_true", help="show what would be copied, change nothing")
    ap.add_argument("--no-profiles", action="store_true", help="leave the company profiles and table layouts of imports")
    a = ap.parse_args()
    if not Path(a.src).is_file():
        raise SystemExit(f"Datoteke {a.src} ni.")
    tmp = Path(tempfile.mkdtemp()) / "vir.sqlite"   # the source file is only read (a copy is opened)
    shutil.copy2(a.src, tmp)
    for ext in ("-wal", "-shm"):
        if Path(a.src + ext).exists():
            shutil.copy2(a.src + ext, str(tmp) + ext)
    src = Database(sqlite_path=tmp, log=lambda *x: None)
    if a.to_postgres:
        dst = Database(pg_conn=a.to_postgres)
    elif a.to_mssql:
        dst = Database(mssql_conn=a.to_mssql)
    else:
        dst = Database(sqlite_path=Path(a.to_sqlite))
    if src.schema_version != dst.schema_version:
        raise SystemExit(f"Različici baz se ne ujemata (vir {src.schema_version}, cilj {dst.schema_version}). "
                         "Najprej obe namestitvi posodobi na isto različico Kosovnic.")
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]
    rep = merge(src, dst, split(a.orders) or None, split(a.drawings) or None, a.dry_run, profiles=not a.no_profiles)
    report(rep, a.dry_run)


if __name__ == "__main__":
    main()
