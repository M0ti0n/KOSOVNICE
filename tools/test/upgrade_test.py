"""Upgrade and retention: a database made by Kosovnice 2.13.5 (what the server ran before the company profiles)
opened by this version – schema steps, new tables and columns, the saved table layouts of 2.13.5 still used,
manganese words added, orders / artikli / materials / settings untouched; then everything new survives a restart
(company profiles, layouts and their company, printers, the AI print switch). Also with KOS_TEST_PG.

Needs git and the repository history (the old version is checked out into a temporary worktree); skipped otherwise."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from harness import Server, suite, upload, xlsx

ROOT = Path(__file__).resolve().parents[2]
OLD = "271671a"      # Kosovnice 2.13.5

HEAD = ["Pozicija", "Opis", "Kol", "Kaj"]
BOM = xlsx([HEAD, ["1", "lama 8x50", "2", "x"], ["2", "PL 5 200x100", "1", "y"]])
MAP = {"0": "pos", "1": "naziv", "2": "qty", "3": "note"}

with suite("Kosovnice – nadgradnja baze 2.13.5 → zdaj in ohranjanje podatkov") as (chk, srv):
    wt = Path(tempfile.mkdtemp(prefix="kos_old_")) / "kos"
    ok = shutil.which("git") and subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", OLD], capture_output=True).returncode == 0
    if not ok:
        print("SKIP no git history here (release zip) – the upgrade is tested in the repository")
        sys.exit(0)
    subprocess.run(["git", "-C", str(ROOT), "worktree", "add", "--detach", "-f", str(wt), OLD], check=True, capture_output=True)
    try:
        srv.stop()
        tmp = Path(tempfile.mkdtemp(prefix="kos_up_"))   # a fresh data folder (and database) for the old version
        srv = Server(tmp=tmp)
        # ---- the old version makes the database
        import importlib.util
        spec = importlib.util.spec_from_file_location("old_api_test", wt / "tools" / "test" / "api_test.py")
        old_api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old_api)
        proc, base = old_api.start_server(tmp, False)
        from harness import Client
        c = Client(base)
        meta = c.get("/api/meta")[1]
        chk.ok("2.13.5 runs on the data folder", meta.get("version") == "2.13.5", meta.get("version"))
        code, a = c.post("/api/artikli", {"drawing_no": "U-100", "drawing_name": "Nosilec", "lines": [
            {"kind": "mat", "material_id": c.get("/api/materials?q=pl%205")[1]["items"][0]["id"], "qty": 2, "length": 200, "width": 100}]})
        chk.ok("old: artikel saved", code == 200, (code, str(a)[:200]))
        code, n = c.post("/api/narocila", {"number": "N26-0100", "name": "Stroj", "customer": "Strojna d.o.o.",
                                          "lines": [{"drawing_no": "U-100", "qty": 3}]})
        chk.ok("old: order saved", code == 200, (code, str(n)[:200]))
        code, p = upload(c, "old.xlsx", BOM)
        c.post("/api/import/profile", {"signature": p["signature"], "mapping": MAP})
        code, p2 = upload(c, "old.xlsx", BOM)
        chk.ok("old: column profile saved and used", p2.get("profile_used") and len(p2["lines"]) == 2, p2.get("mapping"))
        comp = c.get("/api/company")[1]
        comp["print"]["name"] = "Podjetje d.o.o."
        comp["drawings"]["root"] = str(tmp)
        c.put("/api/company", comp)
        old_mats = c.get("/api/materials?all=1")[1]["total"]
        proc.terminate(); proc.wait(10)

        # ---- this version opens it
        srv.start()
        c = srv.client()
        meta = c.get("/api/meta")[1]
        chk.ok("new version starts on the old database", meta.get("version") and meta["version"] != "2.13.5", meta.get("version"))
        chk.ok("database upgraded from version 4 to 5 (manganese words)", c.get("/api/meta")[1].get("schema") == 5, c.get("/api/meta")[1].get("schema"))
        _, rr = upload(c, "mn.xlsx", xlsx([["Poz.", "Naziv", "Kos", "Material"], ["1", "PL 8 100x100", "1", "50Mn7"]]))
        chk.ok("after the upgrade 50Mn7 is MN", (rr["lines"][0].get("material") or {}).get("name") == "PL 8 MN", rr["lines"][0].get("material"))
        _, a2 = c.get(f"/api/artikli/{a['id']}")
        chk.ok("artikel kept with its BOM line", a2.get("drawing_no") == "U-100" and len(a2.get("lines") or []) == 1, str(a2)[:200])
        _, n2 = c.get(f"/api/narocila/{n['id']}")
        chk.ok("order kept (customer, line)", n2.get("customer") == "Strojna d.o.o." and n2["lines"][0]["drawing_no"] == "U-100", str(n2)[:200])
        comp2 = c.get("/api/company")[1]
        chk.ok("shared settings kept (print name, drawings folder); printers added empty",
               comp2["print"]["name"] == "Podjetje d.o.o." and comp2["drawings"]["root"] == str(tmp)
               and comp2["drawings"].get("printers") == {"A4": "", "A3": "", "A2": "", "A1": "", "A0": ""}, comp2.get("drawings"))
        code, p3 = upload(c, "old.xlsx", BOM)
        chk.ok("the 2.13.5 column profile still reads the file", p3.get("profile_used") and [l["naziv_raw"] for l in p3["lines"]] == ["lama 8x50", "PL 5 200x100"], p3.get("mapping"))
        _, lays = c.get("/api/import/profiles")
        chk.ok("it is listed as a table layout without a company, headers from its signature",
               len(lays) == 1 and lays[0]["company_id"] is None and lays[0]["headers"] == ["POZICIJA", "OPIS", "KOL", "KAJ"], lays)
        _, cos = c.get("/api/import/companies")
        chk.ok("company profiles table there, empty", cos == [], cos)
        code, co = c.post("/api/import/companies", {"name": "Strojna", "customer": "Strojna d.o.o.",
                                                     "rules": {"skip": ["y"], "print": {"own": True, "a3": False, "copies": 3}}})
        c.post("/api/import/profiles/assign", {"id": lays[0]["id"], "company_id": co["id"]})
        code, p4 = upload(c, "old.xlsx", BOM)
        chk.ok("old layout given to a company: its rules apply now", (p4.get("company") or {}).get("name") == "Strojna" and len(p4["lines"]) == 1, p4.get("company"))
        mats = c.get("/api/materials?q=pl%208%20mn")[1]
        chk.ok("materials kept (same count) and searchable", c.get("/api/materials?all=1")[1]["total"] == old_mats and mats["items"], (old_mats, mats.get("total")))

        chk.head("everything new survives a restart")
        comp2["drawings"]["printers"] = {"A4": "KONICA", "A3": "KONICA", "A2": "", "A1": "PLOTTER", "A0": ""}
        c.put("/api/company", comp2)
        c.post("/api/import/companies", {"name": "Druga", "customer": "Druga d.d.", "rules": {"replace": ["re:^Kotnik (\\d+)x(\\d+) = L \\1x\\1x\\2"], "unit": "cm"}})
        before = {"cos": c.get("/api/import/companies")[1], "lays": c.get("/api/import/profiles")[1],
                  "printers": c.get("/api/company")[1]["drawings"]["printers"], "imp": [l["naziv_raw"] for l in upload(c, "old.xlsx", BOM)[1]["lines"]]}
        srv.restart()
        c = srv.client()
        after = {"cos": c.get("/api/import/companies")[1], "lays": c.get("/api/import/profiles")[1],
                 "printers": c.get("/api/company")[1]["drawings"]["printers"], "imp": [l["naziv_raw"] for l in upload(c, "old.xlsx", BOM)[1]["lines"]]}
        for k in before:
            chk.ok(f"after restart the same: {k}", before[k] == after[k], (before[k], after[k]))
        chk.ok("company print settings kept", next(x for x in after["cos"] if x["name"] == "Strojna")["rules"]["print"] == {
            "own": True, "a4": True, "a3": False, "other": False, "inventor_only": True, "mirror": True, "mirror_suffix": "ZR", "copies": 3},
            after["cos"])
        chk.ok("pattern rule kept", next(x for x in after["cos"] if x["name"] == "Druga")["rules"]["replace"] == [["re:^Kotnik (\\d+)x(\\d+)", "L \\1x\\1x\\2"]], after["cos"])
    finally:
        subprocess.run(["git", "-C", str(ROOT), "worktree", "remove", "--force", str(wt)], capture_output=True)
        subprocess.run(["git", "-C", str(ROOT), "worktree", "prune"], capture_output=True)
