"""tools/merge_db.py – BOMs and orders made in a local Kosovnice (PC) brought into the server's database that is
already in use: only what is missing is added; the server's own artikli and orders stay untouched; sub-assemblies,
hand-made materials, attachments, history and confirmed orders (frozen kosovnice) come along; artikel-number
clashes are reported; --dry-run changes nothing; a second run adds nothing; --orders takes just those orders.
Runs on SQLite, or on PostgreSQL when KOS_TEST_PG is set.   python tools/test/merge_test.py"""
import os
import subprocess
import sys

from harness import ROOT, Server, suite

with suite("Kosovnice – merging a PC's BOMs and orders into the server") as (chk, dst_srv):
    d = dst_srv.client()
    # ---------------- the PC (source, always SQLite like the local copy)
    saved = os.environ.pop("KOS_TEST_PG", None)
    pc = Server()
    pc.start()
    if saved is not None:
        os.environ["KOS_TEST_PG"] = saved
    s = pc.client()

    def mat(c, name):
        r = c.get("/api/materials?all=1&q=" + name.replace(" ", "%20"))[1]["items"]
        return next(m for m in r if m["name"] == name)
    ipe = mat(s, "IPE 200")
    code, own = s.post("/api/materials", {"name": "MOJ PROFIL 77", "calc": "A", "unit_mass": 3.5, "ident": ""})
    own_id = own.get("id") if isinstance(own, dict) else None
    chk.ok("PC: a hand-made material", code == 200 and own_id, (code, own))
    _, S = s.post("/api/artikli", {"drawing_no": "M-SUB", "lines": [{"pos": "1", "material_id": ipe["id"], "qty": 2, "length": 500}]})
    _, A = s.post("/api/artikli", {"drawing_no": "M-100", "drawing_name": "OKVIR", "artikel_no": "300500", "lines": [
        {"pos": "1", "material_id": own_id, "qty": 1, "length": 1000}, {"pos": "2", "kind": "sub", "child_id": S["id"], "qty": 3}]})
    _, B = s.post("/api/artikli", {"drawing_no": "M-200", "drawing_name": "PC VERZIJA", "lines": [{"pos": "1", "material_id": ipe["id"], "qty": 9, "length": 100}]})
    _, C = s.post("/api/artikli", {"drawing_no": "M-300", "lines": [{"pos": "1", "material_id": ipe["id"], "qty": 1, "length": 300}]})
    s.call("POST", f"/api/artikli/{A['id']}/attachments?filename=risba.pdf", raw=b"%PDF-1.4 test", ctype="application/pdf")
    _, N1 = s.post("/api/narocila", {"number": "N26-0101", "customer": "KUPEC", "due_date": "2027-03-01", "lines": [
        {"pos": "1", "drawing_no": "M-100", "qty": 2}, {"pos": "2", "drawing_no": "M-200", "qty": 1}]})
    s.post(f"/api/narocila/{N1['id']}/confirm")
    net_n1 = s.get(f"/api/narocila/{N1['id']}/report")[1]["net"]
    _, N2 = s.post("/api/narocila", {"number": "N26-0102", "lines": [{"pos": "1", "drawing_no": "M-300", "qty": 4}]})
    _, N3 = s.post("/api/narocila", {"number": "N26-0103", "lines": [{"pos": "1", "drawing_no": "M-300", "qty": 1}]})
    # company profiles made on the PC
    from harness import upload, xlsx
    s.post("/api/import/companies", {"name": "PC Firma", "customer": "PC kupec", "rules": {"skip": ["Summe"], "unit": "cm"}})
    s.post("/api/import/companies", {"name": "Skupna", "rules": {"unit": "m"}})
    pcc = {c["name"]: c["id"] for c in s.get("/api/import/companies")[1]}
    _, pp = upload(s, "pc.xlsx", xlsx([["Pos.", "Benennung", "Menge"], ["1", "lama 8x50", "2"]]))
    s.post("/api/import/profile", {"signature": pp["signature"], "mapping": pp["mapping"], "headers": pp["headers"], "company_id": pcc["PC Firma"]})
    pc.stop()
    src = pc.tmp / "data" / "kosovnice.sqlite"

    # ---------------- the server already in use
    _, Bd = d.post("/api/artikli", {"drawing_no": "m 200", "drawing_name": "STREŽNIK", "lines": [{"pos": "1", "material_id": mat(d, "IPE 200")["id"], "qty": 1, "length": 100}]})
    d.post("/api/artikli", {"drawing_no": "X-1", "artikel_no": "300500", "lines": []})
    d.post("/api/narocila", {"number": "N26-0102", "name": "STREŽNIKOVO", "lines": []})
    d.post("/api/import/companies", {"name": "skupna", "customer": "strežnikov", "rules": {"unit": "mm", "skip": ["x"]}})
    dst_srv.stop()
    if os.environ.get("KOS_TEST_PG"):
        from psycopg.conninfo import make_conninfo
        target = ["--to-postgres", make_conninfo(os.environ["KOS_TEST_PG"], dbname=(dst_srv.tmp / "pg_database").read_text().strip())]
    else:
        target = ["--to-sqlite", str(dst_srv.tmp / "data" / "kosovnice.sqlite")]

    def run(*extra):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "merge_db.py"), "--from", str(src), *target, *extra],
                           capture_output=True, text=True, cwd=str(ROOT))
        return r.returncode, r.stdout + r.stderr

    chk.head("dry run")
    code, out = run("--dry-run")
    chk.ok("plan printed, nothing changed", code == 0 and "PREGLED" in out and "M-100" in out, out[-800:])
    dst_srv.start(); d = dst_srv.client()
    chk.ok("server still without M-100", not d.get("/api/search/all?drawing=M-100")[1].get("artikli"))
    dst_srv.stop()

    chk.head("--orders N26-0103 only")
    code, out = run("--orders", "N26-0103")
    dst_srv.start(); d = dst_srv.client()
    found = sorted(a["drawing_no"] for a in d.get("/api/search/all?drawing=M-")[1].get("artikli", []) if a["id"] != Bd["id"])
    chk.ok("only that order and its artikel (M-300) came", code == 0 and found == ["M-300"] and
           any(n["number"] == "N26-0103" for n in d.get("/api/search/all?order=N26-0103")[1].get("narocila", [])), (found, out[-500:]))
    dst_srv.stop()

    chk.head("everything else")
    code, out = run()
    chk.ok("merge ran", code == 0 and "PRENESENO" in out, out[-1200:])
    dst_srv.start(); d = dst_srv.client()
    arts = {a["drawing_no"]: a for a in d.get("/api/search/all?drawing=M-")[1].get("artikli", [])}
    chk.ok("new artikli added (M-100, M-SUB), the server's own M-200 kept", {"M-100", "M-SUB", "M-300"} <= set(arts)
           and d.get(f"/api/artikli/{Bd['id']}")[1]["drawing_name"] == "STREŽNIK", sorted(arts))
    _, a100 = d.get(f"/api/artikli/{arts['M-100']['id']}")
    sub = next(l for l in a100["lines"] if l["kind"] == "sub")
    chk.ok("sub-assembly line points to the copied M-SUB", sub["child_id"] == arts["M-SUB"]["id"], sub)
    m_line = next(l for l in a100["lines"] if l["kind"] != "sub")
    chk.ok("the hand-made material was added and the line uses it", m_line.get("material_id") and
           d.get("/api/materials?all=1&q=MOJ%20PROFIL%2077")[1]["items"][0]["id"] == m_line["material_id"], m_line)
    chk.ok("artikel number 300500 left out (the server has it at X-1), reported", not a100.get("artikel_no") and "300500" in out, (a100.get("artikel_no"), out[-400:]))
    chk.ok("attachment came along", len(a100.get("attachments", [])) == 1 or "risba.pdf" in str(d.get(f"/api/artikli/{a100['id']}")[1]), a100.get("attachments"))
    nars = {n["number"]: n for n in d.get("/api/search/all?order=N26-01")[1].get("narocila", [])}
    _, n1 = d.get(f"/api/narocila/{nars['N26-0101']['id']}")
    chk.ok("confirmed order copied, still confirmed, due date kept", n1.get("status") == "potrjeno" and n1.get("due_date") == "2027-03-01", (n1.get("status"), n1.get("due_date")))
    chk.near("its frozen mass is the PC's (the server's own M-200 does not change it)", d.get(f"/api/narocila/{n1['id']}/report")[1].get("net"), net_n1)
    chk.ok("order line M-200 points to the server's M-200", next(l for l in n1["lines"] if l["drawing_no"].upper().replace(" ", "-") == "M-200")["artikel_id"] == Bd["id"],
           [(l["drawing_no"], l["artikel_id"]) for l in n1["lines"]])
    _, n2 = d.get(f"/api/narocila/{nars['N26-0102']['id']}")
    chk.ok("the server's own N26-0102 untouched (skipped)", n2.get("name") == "STREŽNIKOVO" and not n2["lines"] and "N26-0102" in out, n2.get("name"))
    chk.ok("history notes the transfer", any("preneseno" in h["text"] for h in n1.get("history", [])), n1.get("history"))
    cos = {c["name"]: c for c in d.get("/api/import/companies")[1]}
    chk.ok("the PC's company profile came along with its layout and rules", "PC Firma" in cos and cos["PC Firma"]["layouts"] == 1
           and cos["PC Firma"]["rules"]["unit"] == "cm" and cos["PC Firma"]["customer"] == "PC kupec" and "PC Firma" in out, (list(cos), out[-600:]))
    chk.ok("a company the server already has (same name) keeps the server's rules", cos["skupna"]["rules"]["unit"] == "mm"
           and cos["skupna"]["customer"] == "strežnikov" and "Skupna" not in cos, cos.get("skupna"))
    _, pd = upload(d, "pc.xlsx", xlsx([["Pos.", "Benennung", "Menge"], ["1", "lama 8x50", "2"]]))
    chk.ok("the server now reads the PC's table with that profile", (pd.get("company") or {}).get("name") == "PC Firma", pd.get("company"))
    dst_srv.stop()

    chk.head("second run")
    code, out = run()
    chk.ok("nothing new the second time", code == 0 and "Ni česa prenesti" in out, out[-500:])
    dst_srv.start()
    os.environ.pop("_x", None)
    import shutil
    shutil.rmtree(pc.tmp, ignore_errors=True)
