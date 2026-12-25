"""Robustness of the parsers with random input (fixed seed – the same run every time; --seed N for another):
numbers with units / thousands / decimal comma, dimensions, KOREKCIJA formulas compared with Python's own
arithmetic, header detection and table reading on random tables, damaged files, and random uploads to a running
server (never a server error).   python tools/test/fuzz_test.py [--seed N] [--rounds N]"""
import argparse
import io
import random
import string
import sys

from harness import ROOT, suite, upload, xlsx, csv_bytes  # noqa: F401  (ROOT puts the app on sys.path)
from kos import imports
from kos.calc import FormulaError, eval_formula
from kos.repo import snum

ap = argparse.ArgumentParser()
ap.add_argument("--seed", type=int, default=20261222)
ap.add_argument("--rounds", type=int, default=400)
args, _ = ap.parse_known_args()
sys.argv = sys.argv[:1]
R = random.Random(args.seed)
ALPH = string.ascii_letters + string.digits + " .,;:-+*/()xX×=ØøD/\\%&#'\"\t\nČŠŽčšžµ°±"


def rnd_text(n=12):
    return "".join(R.choice(ALPH) for _ in range(R.randint(0, n)))


def fmt_number(v):
    """v → how people write it: '1.250,5', '1250.5', '1 250', '12,5 mm', '4 kos' … and the value they mean.
    ('2,5 m' is left out on purpose: metres in a millimetre column are not read – the line is marked »preveri«.)"""
    style = R.choice(["plain", "comma", "thousand_dot", "space", "unit"])
    if style == "plain":
        return (f"{v:g}", v)
    if style == "comma":
        return (f"{v:g}".replace(".", ","), v)
    if style == "thousand_dot":
        iv = int(abs(v)) + 1000
        return (f"{iv:,}".replace(",", "."), float(iv))
    if style == "space":
        iv = int(abs(v)) + 1000
        return (f"{iv:,}".replace(",", " "), float(iv))
    return (f"{v:g}".replace(".", ",") + R.choice([" mm", " kos", "kos", " KOS", "mm"]), v)


def rnd_expr(depth=0):
    if depth > 3 or R.random() < 0.35:
        v = round(R.uniform(0, 900), R.choice([0, 0, 1, 2]))
        return (f"{v:g}", f"{v:g}")
    a, b = rnd_expr(depth + 1), rnd_expr(depth + 1)
    op = R.choice(["+", "-", "*", "x", "×", "/"])
    py = {"x": "*", "×": "*"}.get(op, op)
    if R.random() < 0.4:
        return (f"({a[0]}{op}{b[0]})", f"({a[1]}{py}{b[1]})")
    return (f"{a[0]}{op}{b[0]}", f"{a[1]}{py}{b[1]}")


with suite(f"Kosovnice – parser robustness (seed {args.seed}, {args.rounds} rounds)") as (chk, srv):
    N = args.rounds

    chk.head("numbers")
    bad = []
    for _ in range(N):
        s = rnd_text()
        try:
            v = snum(s)
            if v is not None and not isinstance(v, float):
                bad.append((s, v))
        except Exception as e:  # noqa
            bad.append((s, repr(e)))
    chk.ok(f"{N} random strings: snum never raises, gives a number or nothing", not bad, bad[:5])
    wrong = []
    for _ in range(N):
        txt, want = fmt_number(round(R.uniform(0.5, 9000), R.choice([0, 1, 2])))
        got = snum(txt)
        if got is None or abs(got - want) > 1e-9 * max(1, want):
            wrong.append((txt, got, want))
    chk.ok(f"{N} numbers written as people write them ('1.250', '12,5 mm', '1 250', '4 kos') read right", not wrong, wrong[:8])

    chk.head("dimensions")
    bad = []
    for _ in range(N):
        s = rnd_text(16)
        try:
            d = imports.parse_dims(s)
            if not isinstance(d, dict) or any(not isinstance(v, float) or v < 0 for v in d.values()):
                bad.append((s, d))
        except Exception as e:  # noqa
            bad.append((s, repr(e)))
    chk.ok(f"{N} random strings: parse_dims never raises, sizes are positive numbers", not bad, bad[:5])
    wrong = []
    for _ in range(N):
        a, b = R.randint(1, 3000), R.randint(1, 3000)
        sep = R.choice(["x", "X", " x ", "×", " × "])
        if imports.parse_dims(f"{a}{sep}{b}") != {"length": float(a), "width": float(b)}:
            wrong.append(f"{a}{sep}{b}")
        d, di = R.randint(50, 2000), R.randint(0, 40)
        txt = R.choice(["Ø", "D", "ø"]) + f"{d}" + (f"/{di}" if di else "")
        got = imports.parse_dims(txt)
        if got.get("d_out") != float(d) or (got.get("d_in") or 0) != float(di):
            wrong.append((txt, got))
    chk.ok(f"{N} sizes 'AxB' and rings 'ØD/d' read right", not wrong, wrong[:8])

    chk.head("KOREKCIJA formulas")
    bad, wrong = [], []
    for _ in range(N):
        s = rnd_text(14)
        try:
            v = eval_formula(s)
            if v is not None and not isinstance(v, float):
                bad.append((s, v))
        except FormulaError:
            pass
        except Exception as e:  # noqa
            bad.append((s, repr(e)))
        txt, py = rnd_expr()
        try:
            want = eval(py, {"__builtins__": {}})  # noqa: S307 – only digits and operators we built ourselves
        except ZeroDivisionError:
            want = None
        try:
            got = eval_formula("=" + txt)
        except FormulaError:
            got = None
        except Exception as e:  # noqa
            got = repr(e)
        if want is None:
            if got is not None and not isinstance(got, float):
                wrong.append((txt, got, "division by zero"))
        elif not isinstance(got, float) or abs(got - want) > 1e-6 * max(1, abs(want)):
            wrong.append((txt, got, want))
    chk.ok(f"{N} random strings: only a number or a FormulaError (never a crash)", not bad, bad[:5])
    chk.ok(f"{N} random formulas give the same as ordinary arithmetic (x and × = times, brackets, priority)", not wrong, wrong[:6])
    for txt in ("=__import__('os')", "=1+", "=(2*3", "=2**10", "=1e9", "=abc"):
        try:
            v = eval_formula(txt)
            okv = False if txt in ("=__import__('os')", "=abc", "=1+", "=(2*3") else True
        except FormulaError:
            okv = True
        except Exception:  # noqa
            okv = False
        chk.ok(f"formula {txt!r}: refused or computed, no code is run", okv)

    chk.head("tables")
    HEADS = [["POZ", "NAZIV", "MATERIAL", "KOS", "DOLŽINA", "ŠIRINA"], ["Pos", "Benennung", "Menge", "Länge"],
             ["Item", "Description", "Qty", "Size"], ["ŠT. RISBE", "NAZIV", "KOS"], ["a", "b", "c"]]
    bad = []
    for _ in range(N // 4):
        rows = [[rnd_text(6) for _ in range(R.randint(0, 7))] for _ in range(R.randint(0, 6))]
        rows.append(R.choice(HEADS)[:])
        R.shuffle(rows[-1])
        for _ in range(R.randint(0, 25)):
            rows.append([R.choice([rnd_text(8), str(R.randint(-5, 5000)), "", None, R.uniform(-10, 1e4), "IPE 200", "PL 10", "L=1200", "500x400"])
                         for _ in range(R.randint(0, 9))])
        try:
            hi, mp = imports.detect_header(rows)
            if hi is not None:
                for ln in imports.table_to_lines(rows, hi, mp):
                    if not (ln["qty"] > 0):
                        bad.append(("qty", ln["qty"]))
        except Exception as e:  # noqa
            bad.append((rows[:3], repr(e)))
    chk.ok(f"{N // 4} random tables: header detection and line reading never raise, quantity always > 0", not bad, bad[:3])

    chk.head("damaged files")
    good = xlsx([["POZ", "NAZIV", "KOS"], [1, "IPE 200", 2]])
    bad = []
    for k in range(60):
        b = bytearray(good)
        for _ in range(R.randint(1, 40)):
            b[R.randrange(len(b))] = R.randrange(256)
        if k % 3 == 0:
            b = b[: R.randint(0, len(b))]
        name = R.choice(["x.xlsx", "x.xls", "x.csv", "x.pdf", "x.dxf"])
        try:
            imports.read_sheets(name, bytes(b))
        except ValueError:
            pass
        except Exception as e:  # noqa
            bad.append((name, repr(e)[:120]))
    chk.ok("60 damaged files: read or refused with a plain message (ValueError), never another error", not bad, bad[:5])

    chk.head("random uploads to the server")
    c = srv.client()
    codes = []
    for k in range(40):
        rows = [R.choice(HEADS)[:]] + [[R.choice([rnd_text(8), R.randint(0, 3000), "", "IPE 200", "PL 10 500x400", "Ø300/40"])
                                        for _ in range(R.randint(1, 8))] for _ in range(R.randint(0, 30))]
        kind = k % 3
        data, name = ((xlsx(rows), "r.xlsx") if kind == 0 else (csv_bytes(rows, R.choice([";", ",", "\t"])), "r.csv") if kind == 1
                      else (bytes(R.randrange(256) for _ in range(R.randint(0, 3000))), R.choice(["r.xlsx", "r.pdf", "r.dxf", "r.csv"])))
        code, p = upload(c, name, data, R.choice(["artikel", "narocilo"]))
        codes.append(code)
    chk.ok("40 random uploads: every answer 200 or 400, none 500", all(x in (200, 400) for x in codes), codes)

    chk.head("found by the break-it suites (QA 2026-12-25)")
    import threading
    _, mats = c.get("/api/materials?q=pl%205")
    pl = mats["items"][0]
    code, a = c.post("/api/artikli", {"drawing_no": "QA-\x00NUL", "drawing_name": "A\x01B\x7fC", "note": "vrsta 1\nvrsta 2\tx",
                                      "lines": [{"pos": "1", "naziv": "TESNILO\x08", "qty": 1, "unit_mass": 1, "calc": "C"}]})
    chk.ok("control characters dropped, tab and new line in a note kept", code == 200 and a["drawing_no"] == "QA-NUL" and a["drawing_name"] == "ABC"
           and a["lines"][0]["naziv"] == "TESNILO", (code, a.get("drawing_no"), a.get("drawing_name")))
    m0 = {k: v for k, v in c.get(f"/api/materials/{pl['id']}")[1].items() if k not in ("id", "updated", "created", "used", "ident")}
    code, m = c.post("/api/materials", dict(m0, name="PL QA\x00NUL"))
    code2, _ = c.get("/api/materials/export.xlsx")
    chk.ok("a material name with NUL: stored without it, the material export works", code == 200 and m["name"] == "PL QANUL" and code2 == 200, (code, code2))
    for f in ("qty", "length", "width"):
        code, r = c.post("/api/artikli", {"drawing_no": f"QA-BIG-{f}", "lines": [{"pos": "1", "material_id": pl["id"], "qty": 1, "length": 100, "width": 100, f: 1e308}]})
        chk.ok(f"{f} 1e308 refused with a message (no infinite mass)", code == 400 and "prevelik" in str(r), (code, r))
    code, r = c.post("/api/artikli", {"drawing_no": "QA-OK", "lines": [{"pos": "1", "material_id": pl["id"], "qty": 1000, "length": 12000, "width": 3000}]})
    chk.ok("big but real numbers still fine", code == 200, (code, r))
    got, lock = [], threading.Lock()

    def same(i):
        # with a line: an artikel without lines is "empty" and a later save rightly fills it (an order made it)
        code, _ = srv.client().post("/api/artikli", {"drawing_no": "QA-ISTA", "drawing_name": f"V{i}",
                                                     "lines": [{"pos": "1", "material_id": pl["id"], "qty": 1, "length": 100, "width": 100}]})
        with lock:
            got.append(code)
    th = [threading.Thread(target=same, args=(i,)) for i in range(8)]
    [t.start() for t in th]
    [t.join(60) for t in th]
    _, lst = c.get("/api/artikli?q=QA-ISTA")
    items = lst.get("items", lst) if isinstance(lst, dict) else lst
    chk.ok("8 saves of one new drawing number at once: one artikel, the others refused", got.count(200) == 1
           and len([x for x in items if x["drawing_no"] == "QA-ISTA"]) == 1, (got, len(items)))
