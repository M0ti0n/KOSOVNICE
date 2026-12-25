"""Breaking the API on purpose: every route with broken bodies and odd ids, every field of the main records
(artikel, order, material, company profile, shared settings, groups) with wrong types, huge, negative, NaN, HTML,
SQL and control characters; broken and hostile files; two people saving the same thing; many requests at once;
big orders and kosovnice; what is stored must come back unchanged and every list must still open afterwards.

The rule everywhere: the server answers 2xx/4xx – never a 500 or a Python traceback – and keeps running."""
import io
import json
import random
import sys
import threading
import time
import zipfile
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import Server, suite, upload, xlsx  # noqa: E402

random.seed(7)
OK = {200, 201, 204, 400, 401, 403, 404, 405, 409, 413, 423}   # 423: a locked field (unlock first)

NASTY = [None, "", "   ", 0, -1, -0.0, 1e308, -1e308, 2 ** 63, 10 ** 30, "NaN", "Infinity", "-inf", "1e999", "1,5", "12abc",
         True, False, [], {}, [1, 2], {"a": {"b": [1]}}, "x" * 20000, "<img src=x onerror=window.__xss=1>",
         "' OR '1'='1", "Robert'); DROP TABLE artikli;--", "a\x00b", "\u202eTXET", "😀 ČŠŽ ćđ ß", "../../etc/passwd",
         "%s%n%x", "${7*7}{{7*7}}", "\r\n\tX", "=CMD|' /C calc'!A0", "２０２６", "١٢٣"]

with suite("Kosovnice – zloraba API (nepravilni vnosi, meje, sočasnost)") as (chk, srv):
    c = srv.client()
    errs = []

    def call(method, path, body=None, raw=None, ctype="application/json"):
        try:
            code, r = c.call(method, path, body, raw, ctype)
        except Exception as e:  # noqa – connection dropped: the worst case
            code, r = 599, repr(e)
        if code not in OK:
            errs.append((method, path, code, str(r)[:200], str(body)[:200] if body is not None else str(raw)[:80]))
        return code, r

    def alive(what):
        code, _ = c.get("/api/meta")
        return chk.ok(f"server alive after {what}", code == 200, code)

    _, mats = c.get("/api/materials?q=pl%205")
    pl = mats["items"][0]
    _, mats = c.get("/api/materials?q=ipe")
    ipe = mats["items"][0]

    # ------------------------------------------------------------------ every route, broken bodies
    chk.head("every route: broken bodies, odd ids, odd query values")
    import re
    routes = []
    for line in (Path(__file__).resolve().parents[2] / "server.py").read_text(encoding="utf-8").splitlines():
        m = re.match(r'\s+\(r"(/api[^"]+)", "([A-Z]+)", H\.(\w+)', line)
        if m:
            routes.append((m.group(2), m.group(1), m.group(3)))
    chk.ok(f"{len(routes)} routes found", len(routes) > 80, len(routes))
    SKIP = {"backup"}            # a whole database download – tried once below
    ids = ["0", "1", "999999999", "99999999999999999999999"]
    bodies = [None, b"", b"not json", b"[]", b"null", b'{"a":', b'"text"', b"123", json.dumps({"x": NASTY}).encode(),
              b"\xff\xfe\x00garbage"]
    for method, pat, h in routes:
        if h in SKIP:
            continue
        paths = [pat.replace("\\.", ".").replace("(\\d+)", i) for i in ids] if "(\\d+)" in pat else [pat.replace("\\.", ".")]
        for p in paths:
            if method == "GET":
                for q in ("", "?q=%00%ff", "?q=" + quote("ČŠŽ<script>") + "&n=-1&id=abc&sk=x,y&file=../../x&number=%27&customer=" + "x" * 3000,
                          "?n=1e999&limit=-5&offset=99999999999&all=1&page=NaN&company=-1&mode=x"):
                    call("GET", p + q)
            else:
                for b in bodies:
                    call(method, p, raw=b if b is not None else None)
    seen = {}
    for e in errs:
        seen.setdefault((e[0], re.sub(r"/\d+", "/<id>", e[1].split("?")[0]), e[2]), e)
    chk.ok("no 500 / dropped connection on any route (one example per route and status)", not errs, list(seen.values())[:15])
    errs.clear()
    code, b = c.get("/api/backup")
    chk.ok("backup downloads (on PostgreSQL: refused, pg_dump makes it)", (code == 200 and len(b) > 1000) or (code == 400 and "pg_dump" in str(b)), (code, str(b)[:200]))
    alive("the route sweep")

    # ------------------------------------------------------------------ field fuzz on the main records
    def fuzz(name, make, send, fields, readback=None):
        """make() -> a valid payload; send(payload) -> (code, r); each field set to each nasty value."""
        before = len(errs)
        bad_store = []
        for f in fields:
            for v in NASTY:
                p = make()
                cur = p
                *path, last = f.split(".")
                for k in path:
                    cur = cur[int(k)] if k.isdigit() else cur[k]
                if last.isdigit():
                    cur[int(last)] = v
                else:
                    cur[last] = v
                code, r = send(p)
                if code == 200 and readback:
                    problem = readback(r, f, v)
                    if problem:
                        bad_store.append((f, repr(v)[:40], problem))
        chk.ok(f"{name}: no 500 for any field × value ({len(fields)} × {len(NASTY)})", len(errs) == before, errs[before:before + 8])
        if readback:
            chk.ok(f"{name}: what is accepted comes back sane", not bad_store, bad_store[:8])

    chk.head("artikel fields")
    seq = iter(range(1, 10 ** 6))

    def make_art():
        return {"drawing_no": f"FZ-{next(seq)}", "drawing_name": "FUZZ", "artikel_no": "", "note": "",
                "lines": [{"pos": "1", "material_id": pl["id"], "qty": 2, "length": 300, "width": 200, "corr": 0, "note": ""},
                          {"pos": "2", "material_id": ipe["id"], "qty": 1, "length": 800},
                          {"pos": "3", "naziv": "TESNILO", "qty": 1, "unit_mass": 0.2, "calc": "C"}]}

    def art_back(r, f, v):
        code, a = c.get(f"/api/artikli/{r['id']}")
        if code != 200:
            return f"GET {code}"
        code, rep = c.get(f"/api/artikli/{r['id']}/report?n=1")
        if code != 200:
            return f"report {code}"
        if not isinstance(rep.get("net"), (int, float)) or rep["net"] != rep["net"] or rep["net"] in (float("inf"),):
            return f"mass {rep.get('net')}"
        code, x = c.get(f"/api/artikli/{r['id']}/export.xlsx")
        if code != 200:
            return f"xlsx {code}"
        return ""
    fuzz("artikel", make_art, lambda p: call("POST", "/api/artikli", p),
         ["drawing_no", "drawing_name", "artikel_no", "note", "lines", "lines.0", "lines.0.pos", "lines.0.material_id", "lines.0.qty",
          "lines.0.length", "lines.0.width", "lines.0.corr", "lines.0.corr_expr", "lines.0.kind", "lines.0.child_id", "lines.0.note",
          "lines.1.d_out", "lines.1.d_in", "lines.2.unit_mass", "lines.2.calc", "lines.2.naziv"], art_back)

    chk.head("order fields")
    _, a1 = c.post("/api/artikli", {"drawing_no": "NZ-1", "drawing_name": "ZA NAROČILO", "lines": [{"pos": "1", "material_id": pl["id"], "qty": 1, "length": 100, "width": 100}]})
    nseq = iter(range(1, 10 ** 6))

    def make_nar():
        return {"number": f"FZ{next(nseq)}", "name": "FUZZ", "customer": "Kupec", "customer_ref": "1/2", "due_date": "2027-01-08", "note": "",
                "sklopi": [{"id": "s1", "name": "POGON", "color": "#2b6cb0"}],
                "lines": [{"pos": "1", "drawing_no": "NZ-1", "qty": 2, "sklop": "s1", "note": ""},
                          {"pos": "2", "drawing_no": "NOVA-9", "name": "NOVA", "qty": 1}]}

    def nar_back(r, f, v):
        nid = r.get("id")
        code, n = c.get(f"/api/narocila/{nid}")
        if code != 200:
            return f"GET {code}"
        for p in (f"/api/narocila/{nid}/report?n=1", f"/api/narocila/{nid}/export.xlsx?n=1", "/api/narocila", "/api/narocila?q=" + quote(str(v)[:50])):
            code, _ = c.get(p)
            if code != 200:
                return f"{p} {code}"
        return ""
    fuzz("order", make_nar, lambda p: call("POST", "/api/narocila", p),
         ["number", "name", "customer", "customer_ref", "due_date", "note", "sklopi", "sklopi.0", "sklopi.0.name", "sklopi.0.color",
          "sklopi.0.id", "lines", "lines.0.pos", "lines.0.drawing_no", "lines.0.qty", "lines.0.sklop", "lines.0.note", "lines.1.name",
          "lines.1.artikel_no"], nar_back)

    chk.head("material fields")
    _, m0 = c.get(f"/api/materials/{pl['id']}")
    mseq = iter(range(1, 10 ** 6))

    def make_mat():
        m = {k: v for k, v in m0.items() if k not in ("id", "updated", "created", "used", "ident")}
        m["name"] = f"PL FUZZ {next(mseq)}"
        return m
    mfields = [k for k in make_mat().keys() if not isinstance(m0.get(k), (dict, list))][:18]

    def mat_back(r, f, v):
        mid = r.get("id")
        code, _ = c.get(f"/api/materials/{mid}")
        code2, _ = c.get("/api/materials?q=" + quote("PL FUZZ"))
        return "" if code == 200 and code2 == 200 else f"GET {code}/{code2}"
    fuzz("material", make_mat, lambda p: call("POST", "/api/materials", p), mfields, mat_back)
    code, _ = c.get("/api/materials/export.xlsx")
    chk.ok("material export still works", code == 200, code)
    code, _ = c.get("/api/problems")
    chk.ok("problems list still works", code == 200, code)

    chk.head("company profile fields")
    cseq = iter(range(1, 10 ** 6))

    def make_co():
        return {"name": f"FZ firma {next(cseq)}", "customer": "FZ d.o.o.", "rules": {"skip": ["a"], "stop": ["b"], "unit": "cm",
                "replace": [["lama", "LAMA"]], "order_note": "note", "sklopi": "POGON = 1-*", "print": {"own": True, "copies": 2}}}
    fuzz("company", make_co, lambda p: call("POST", "/api/import/companies", p),
         ["name", "customer", "rules", "rules.skip", "rules.stop", "rules.unit", "rules.replace", "rules.replace.0", "rules.replace.0.0",
          "rules.order_note", "rules.sklopi", "rules.print", "rules.print.copies", "rules.print.mirror_suffix"])
    for p in ("/api/import/companies", "/api/import/companies/export", "/api/sklopi/predlogi?customer=FZ"):
        code, _ = c.get(p)
        chk.ok(f"{p} still opens", code == 200, code)

    chk.head("shared settings and groups")
    _, comp0 = c.get("/api/company")
    keys = [k for k in comp0 if k not in ("has_password",)]
    fuzz("shared settings", lambda: json.loads(json.dumps(comp0)), lambda p: call("PUT", "/api/company", p), keys)
    c.put("/api/company", comp0)
    _, comp1 = c.get("/api/company")
    chk.ok("settings opened after the fuzz", isinstance(comp1, dict) and "drawings" in comp1, str(comp1)[:200])
    _, g0 = c.get("/api/groups")
    fuzz("groups", lambda: json.loads(json.dumps(g0)), lambda p: call("PUT", "/api/groups", p), list(g0.keys())[:6] if isinstance(g0, dict) else [])
    c.put("/api/groups", g0)
    _, s0 = c.get("/api/shapes")
    fuzz("shapes", lambda: json.loads(json.dumps(s0)), lambda p: call("PUT", "/api/shapes", p), list(s0.keys())[:6] if isinstance(s0, dict) else [])
    c.post("/api/shapes/reset")
    alive("the field fuzz")

    # ------------------------------------------------------------------ stored exactly, shown safely
    chk.head("what is stored comes back exactly")
    weird = "Ploščica »ČŠŽ« ćđ 😀 <b>x</b> & ' \" \\ \t ﬁ"
    import re as _re
    norm = lambda t: _re.sub(r"\s+", " ", str(t)).strip()       # the app keeps text on one line, single spaces (by design)
    code, a = c.post("/api/artikli", {"drawing_no": "RT-ČŠŽ/1", "drawing_name": weird, "note": weird, "lines": [{"pos": "1", "naziv": weird, "qty": 1, "unit_mass": 1, "calc": "C"}]})
    _, back = c.get(f"/api/artikli/{a['id']}")
    chk.ok("artikel name unchanged (spaces aside)", back["drawing_name"] == norm(weird), (back["drawing_name"], norm(weird)))
    chk.ok("artikel note unchanged (a note may keep its lines and tabs)", norm(back["note"]) == norm(weird), back["note"])
    chk.ok("line name upper-cased as designed, nothing lost", back["lines"][0]["naziv"] == norm(weird).upper(), back["lines"][0]["naziv"])
    _, s = c.get("/api/search?q=" + quote("ploščica"))
    chk.ok("found by search with č", "RT-ČŠŽ/1" in json.dumps(s, ensure_ascii=False), str(s)[:300])
    code, x = c.get(f"/api/artikli/{a['id']}/export.xlsx")
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(x))
    cells = [str(v) for ws in wb for row in ws.iter_rows(values_only=True) for v in row if v is not None]
    chk.ok("Excel export carries the text", any(norm(weird) in norm(v) or norm(weird).upper() in norm(v) for v in cells), cells[:12])
    code, a2 = c.post("/api/artikli", {"drawing_no": "=1+1", "drawing_name": "=HYPERLINK(\"http://x\",\"klik\")", "lines": []})
    code, x = c.get(f"/api/artikli/{a2['id']}/export.xlsx")
    wb = load_workbook(io.BytesIO(x))
    # a real formula has data_type 'f'; the export's own formulas (SUM, VLOOKUP …) are fine, the typed text must stay 's'
    forms = [c_.value for ws in wb for row in ws.iter_rows() for c_ in row if c_.data_type == "f"]
    texts = [c_.value for ws in wb for row in ws.iter_rows() for c_ in row if c_.data_type == "s" and str(c_.value).startswith("=")]
    chk.ok("text starting with = is exported as text, not as an Excel formula", not any("HYPERLINK" in str(f) or f == "=1+1" for f in forms)
           and any("HYPERLINK" in t for t in texts), (forms[:6], texts[:4]))
    code, m_ = c.post("/api/materials", dict({k: v for k, v in c.get(f"/api/materials/{pl['id']}")[1].items() if k not in ("id", "updated", "created", "used", "ident")},
                                             name="=1+1 PL X"))
    code, x = c.get("/api/materials/export.xlsx")
    wb = load_workbook(io.BytesIO(x))
    forms = [c_.value for ws in wb for row in ws.iter_rows() for c_ in row if c_.data_type == "f"]
    chk.ok("material export: a name starting with = stays text", code == 200 and not forms, forms[:4])

    # ------------------------------------------------------------------ files
    chk.head("broken and hostile files")
    files = {"empty.xlsx": b"", "random.xlsx": bytes(random.getrandbits(8) for _ in range(5000)), "text.pdf": b"%PDF-1.4 broken",
             "random.dxf": b"0\nSECTION\n2\nENTITIES\n0\nLINE\n" + b"x" * 5000, "random.dwg": b"AC1032" + bytes(3000),
             "notzip.zip": b"PK\x03\x04garbage", "x.exe": b"MZ\x90\x00", "noext": b"a,b,c\n1,2,3", "bom.csv": "Poz;Naziv;Kol\n1;Lama;2\n".encode("utf-16"),
             "../../../etc/passwd.xlsx": xlsx([["Poz", "Naziv", "Kol"], ["1", "a", "1"]]), ("č" * 300) + ".xlsx": xlsx([["Poz", "Naziv", "Kol"], ["1", "a", "1"]])}
    # an xlsx whose shared strings blow up when unpacked (a 'zip bomb')
    bio = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(xlsx([["a"]])), "r") as src, zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as dst:
        for it in src.infolist():
            data = src.read(it)
            if it.filename == "xl/sharedStrings.xml":
                data = b'<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' + b"<si><t>" + b"A" * 300_000_000 + b"</t></si></sst>"
            dst.writestr(it, data)
    files["bomb.xlsx"] = bio.getvalue()
    for purpose in ("artikel", "narocilo"):
        for name, data in files.items():
            t = time.time()
            code, r = call("POST", f"/api/import/preview?purpose={purpose}&filename={quote(name)}", raw=data, ctype="application/octet-stream")
            chk.ok(f"{purpose}: {name[:30]} ({len(data)} B) -> {code}, {time.time() - t:.1f} s", code in OK and time.time() - t < 60, str(r)[:200])
    code, r = call("POST", "/api/import/preview?purpose=artikel&filename=big.xlsx", raw=b"0" * (16 * 1024 * 1024), ctype="application/octet-stream")
    chk.ok("a file over the limit is refused with a message", code in (400, 413), (code, str(r)[:200]))
    alive("the hostile files")

    # ------------------------------------------------------------------ two people, many at once
    chk.head("two people, many requests at once")
    _, base = c.post("/api/artikli", {"drawing_no": "KONF-1", "drawing_name": "A", "lines": []})
    u1, u2 = srv.client(), srv.client()
    r1 = u1.put(f"/api/artikli/{base['id']}", {"drawing_no": "KONF-1", "drawing_name": "PRVI", "lines": [], "base_updated": base["updated"]})
    r2 = u2.put(f"/api/artikli/{base['id']}", {"drawing_no": "KONF-1", "drawing_name": "DRUGI", "lines": [], "base_updated": base["updated"]})
    chk.ok("the second save over the same version is refused (409), the first kept", r1[0] == 200 and r2[0] == 409
           and c.get(f"/api/artikli/{base['id']}")[1]["drawing_name"] == "PRVI", (r1[0], r2[0]))
    res, lock = [], threading.Lock()

    def worker(i):
        cl = srv.client()
        for k in range(5):
            code, r = cl.post("/api/artikli", {"drawing_no": f"PAR-{i}-{k}", "drawing_name": "P", "lines": [{"pos": "1", "material_id": pl["id"], "qty": 1, "length": 100, "width": 100}]})
            code2, r2 = cl.post("/api/narocila", {"number": f"PARN-{i}-{k}", "lines": [{"pos": "1", "drawing_no": f"PAR-{i}-{k}", "qty": 1}]})
            code3, _ = cl.get("/api/search?q=PAR")
            with lock:
                res.append((code, code2, code3))
    th = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
    t = time.time()
    [x.start() for x in th]
    [x.join(120) for x in th]
    chk.ok(f"12 people × 5 artikli + orders + searches at once: all fine ({time.time() - t:.1f} s)", len(res) == 60 and all(r == (200, 200, 200) for r in res),
           [r for r in res if r != (200, 200, 200)][:6])
    _, lst = c.get("/api/artikli?q=PAR-&limit=500")
    items = lst.get("items", lst) if isinstance(lst, dict) else lst
    chk.ok("all 60 artikli are there once", len({x["drawing_no"] for x in items if x["drawing_no"].startswith("PAR-")}) == 60, len(items))
    same = []

    def dup(i):
        code, r = srv.client().post("/api/artikli", {"drawing_no": "ISTA-1", "drawing_name": f"V{i}", "lines": []})
        with lock:
            same.append(code)
    th = [threading.Thread(target=dup, args=(i,)) for i in range(8)]
    [x.start() for x in th]
    [x.join(60) for x in th]
    _, lst = c.get("/api/artikli?q=ISTA-1")
    items = lst.get("items", lst) if isinstance(lst, dict) else lst
    chk.ok("8 people make the same drawing number at once: exactly one artikel", len([x for x in items if x["drawing_no"] == "ISTA-1"]) == 1
           and all(s in (200, 400, 409) for s in same), (same, len(items)))
    nums = []

    def dupn(i):
        code, r = srv.client().post("/api/narocila", {"number": "N26-ISTA", "lines": []})
        with lock:
            nums.append(code)
    th = [threading.Thread(target=dupn, args=(i,)) for i in range(8)]
    [x.start() for x in th]
    [x.join(60) for x in th]
    _, nl = c.get("/api/narocila?q=N26-ISTA")
    rows = nl.get("items", nl) if isinstance(nl, dict) else nl
    chk.ok("8 people make the same order number at once: exactly one order", len([x for x in rows if x["number"] == "N26-ISTA"]) == 1
           and all(s in (200, 400, 409) for s in nums), (nums, len(rows)))
    alive("the crowd")

    # ------------------------------------------------------------------ big
    chk.head("big orders and kosovnice")
    t = time.time()
    code, big = c.post("/api/artikli", {"drawing_no": "VELIK-1", "drawing_name": "1500 VRSTIC", "lines": [
        {"pos": str(i + 1), "material_id": (pl if i % 2 else ipe)["id"], "qty": i % 7 + 1, "length": 100 + i, "width": 50 if i % 2 else None} for i in range(1500)]})
    chk.ok(f"kosovnica of 1500 lines saved ({time.time() - t:.1f} s)", code == 200 and time.time() - t < 30, (code, str(big)[:200]))
    for p, lim in ((f"/api/artikli/{big['id']}", 10), (f"/api/artikli/{big['id']}/report?n=3", 20), (f"/api/artikli/{big['id']}/export.xlsx", 30)):
        t = time.time()
        code, _ = c.get(p)
        chk.ok(f"{p.split('/')[-1][:22]} ({time.time() - t:.1f} s)", code == 200 and time.time() - t < lim, code)
    subs = []
    for i in range(40):
        _, s_ = c.post("/api/artikli", {"drawing_no": f"SUB-{i}", "drawing_name": "S", "lines": [{"pos": "1", "material_id": pl["id"], "qty": 1, "length": 100, "width": 100}]
                                        + ([{"pos": "2", "kind": "sub", "child_id": subs[-1], "qty": 2}] if subs else [])})
        subs.append(s_["id"])
    t = time.time()
    code, rep = c.get(f"/api/artikli/{subs[-1]}/report?n=1")
    chk.ok(f"40 levels deep, each ×2 (2^39 pieces at the bottom): report answers ({time.time() - t:.1f} s)", code in (200, 400) and time.time() - t < 30, (code, str(rep)[:200]))
    if code == 200:
        chk.ok("its mass is a real number", isinstance(rep.get("net"), (int, float)) and rep["net"] == rep["net"] and rep["net"] < 1e300, rep.get("net"))
    t = time.time()
    code, bn = c.post("/api/narocila", {"number": "N26-VELIKO", "name": "3000 postavk", "lines": [
        {"pos": str(i + 1), "drawing_no": f"V-{i // 10}-{i % 10}", "name": f"Del {i}", "qty": i % 5 + 1} for i in range(3000)]})
    chk.ok(f"order of 3000 lines (2990 new artikli) saved ({time.time() - t:.1f} s)", code == 200 and time.time() - t < 90, (code, str(bn)[:200]))
    for p, lim in ((f"/api/narocila/{bn['id']}", 15), (f"/api/narocila/{bn['id']}/report?n=1", 30), (f"/api/narocila/{bn['id']}/export.xlsx?n=1", 60),
                   ("/api/narocila", 10), ("/api/artikli?limit=200", 10), ("/api/search?q=V-1", 10), ("/api/artikli/attention", 15)):
        t = time.time()
        code, _ = c.get(p)
        chk.ok(f"{p[:40]} ({time.time() - t:.1f} s)", code == 200 and time.time() - t < lim, code)
    t = time.time()
    code, r = c.post(f"/api/narocila/{bn['id']}/confirm", {})
    chk.ok(f"confirming it answers ({code}, {time.time() - t:.1f} s)", code in (200, 400, 409) and time.time() - t < 60, str(r)[:200])
    alive("the big ones")

    from harness import tracebacks
    chk.ok("server log has no traceback", "Traceback" not in srv.logs_text(), tracebacks(srv.logs_text()))
