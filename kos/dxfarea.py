"""Laser parts: one DXF per position, named like 1561-12-13_P1_3KOS.dxf.

The file holds the outline of one part (one closed contour) and maybe engraving lines inside.
We read the geometry (no external libraries), join the pieces into closed loops, take the largest
loop as the outline and return its exact area and bounding box. In the kosovnica the part becomes
L × W = bounding box and KOREKCIJA = bounding box area − real area, so the net mass is exact.
"""
import math
import re
from pathlib import Path

# ---------------------------------------------------------------- file name
# 1561-12-13_P1_3KOS · 1561-12-13 P1A 1kos · 1561-12-13-P2-2 kosa · 1561-12-13_POZ3_4KOM
NAME_RX = re.compile(
    r"^(?P<dn>.+?)[\s_\-]+P(?:OZ|OS)?\.?\s*(?P<n>\d+)\s*(?P<x>[A-Z]?)"
    r"(?:[\s_\-]+(?P<q>\d+)\s*(?:KOS[A-Z]*|KOM[A-Z]*|X|PCS)?)?\s*$", re.I)


def parse_name(filename):
    """-> {'drawing_no', 'pos', 'qty'} or None when the name does not look like a laser part."""
    stem = Path(filename).stem.strip()
    stem = re.sub(r"\s*\(\d+\)$", "", stem)            # "… (2)" copies
    m = NAME_RX.match(stem)
    if not m:
        return None
    return {"drawing_no": m.group("dn").strip(" _-"), "pos": m.group("n").lstrip("0") + m.group("x").lower(),
            "qty": int(m.group("q")) if m.group("q") else None}


# ---------------------------------------------------------------- geometry
UNITS = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0}   # $INSUNITS -> mm
SKIP_LAYER = re.compile(r"grav|engrav|mark|text|napis|kota|dim|bend|zgib|hidden|center", re.I)
ARC_STEP = math.radians(1.0)


def _pairs(text):
    lines = text.splitlines()
    for i in range(0, len(lines) - 1, 2):
        try:
            yield int(lines[i].strip()), lines[i + 1].strip()
        except ValueError:
            continue


def _arc_pts(cx, cy, r, a0, a1):
    """Points on an arc from angle a0 to a1 (radians, counter-clockwise)."""
    while a1 <= a0:
        a1 += 2 * math.pi
    n = max(2, int(math.ceil((a1 - a0) / ARC_STEP)))
    return [(cx + r * math.cos(a0 + (a1 - a0) * k / n), cy + r * math.sin(a0 + (a1 - a0) * k / n)) for k in range(n + 1)]


def _bulge_pts(p0, p1, b):
    """Polyline segment with bulge (arc) -> points (without the start point)."""
    if abs(b) < 1e-9:
        return [p1]
    (x0, y0), (x1, y1) = p0, p1
    ang = 4 * math.atan(b)
    chord = math.hypot(x1 - x0, y1 - y0)
    if chord < 1e-12:
        return [p1]
    r = chord / (2 * math.sin(ang / 2))
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    d = r * math.cos(ang / 2)                 # centre distance from the chord middle (signed)
    nx, ny = -(y1 - y0) / chord, (x1 - x0) / chord
    cx, cy = mx + nx * d, my + ny * d
    a0 = math.atan2(y0 - cy, x0 - cx)
    n = max(2, int(math.ceil(abs(ang) / ARC_STEP)))
    return [(cx + abs(r) * math.cos(a0 + ang * k / n), cy + abs(r) * math.sin(a0 + ang * k / n)) for k in range(1, n + 1)]


def _bspline(degree, ctrl, knots, weights=None, samples=None):
    """Evaluate a (rational) B-spline with de Boor's algorithm."""
    n = len(ctrl)
    if n < 2:
        return list(ctrl)
    if not knots or len(knots) != n + degree + 1:
        knots = [0.0] * (degree + 1) + [float(i) for i in range(1, n - degree)] + [float(n - degree)] * (degree + 1)
    w = weights if weights and len(weights) == n else [1.0] * n
    lo, hi = knots[degree], knots[n]
    samples = samples or max(40, n * 16)
    out = []
    for s in range(samples + 1):
        t = lo + (hi - lo) * s / samples
        k = degree
        while k < n - 1 and t >= knots[k + 1]:
            k += 1
        d = [(ctrl[j][0] * w[j], ctrl[j][1] * w[j], w[j]) for j in range(k - degree, k + 1)]
        for r in range(1, degree + 1):
            for j in range(degree, r - 1, -1):
                i = j + k - degree
                den = knots[i + degree - r + 1] - knots[i]
                a = 0.0 if den == 0 else (t - knots[i]) / den
                d[j] = tuple((1 - a) * d[j - 1][c] + a * d[j][c] for c in range(3))
        x, y, ww = d[degree]
        out.append((x / ww, y / ww) if ww else (x, y))
    return out


def _entities(text):
    """Yield (type, {code: [values]}) for entities in ENTITIES and in BLOCKS (by block name)."""
    section, cur = None, None
    blocks, ents, header, block = {}, [], {}, None
    hvar = None
    for code, val in _pairs(text):
        if code == 0:
            if cur is not None:
                (blocks[block] if block is not None else ents).append(cur)
                cur = None
            if val == "SECTION":
                section = "?"
                continue
            if val == "ENDSEC":
                section = None
                continue
            if section == "BLOCKS" and val == "BLOCK":
                block = ""
                cur = None
                blocks.setdefault("", [])
                continue
            if section == "BLOCKS" and val == "ENDBLK":
                block = None
                continue
            if section in ("ENTITIES", "BLOCKS"):
                cur = (val, {})
            continue
        if section == "?" and code == 2:
            section = val
            continue
        if section == "HEADER":
            if code == 9:
                hvar = val
            elif hvar:
                header[hvar] = val
            continue
        if section == "BLOCKS" and block == "" and cur is None and code == 2:
            block = val
            blocks[block] = []
            continue
        if cur is not None:
            cur[1].setdefault(code, []).append(val)
    if cur is not None:
        (blocks[block] if block is not None else ents).append(cur)
    return ents, blocks, header


def _f(d, code, i=0, default=0.0):
    try:
        return float(d[code][i])
    except (KeyError, IndexError, ValueError):
        return default


def _shapes(ents, blocks, xf=(0.0, 0.0, 1.0, 1.0, 0.0), depth=0):
    """-> list of (points, closed) in drawing units, with INSERT transforms applied."""
    ox, oy, sx, sy, rot = xf
    cr, sr = math.cos(rot), math.sin(rot)

    def T(p):
        x, y = p[0] * sx, p[1] * sy
        return (ox + x * cr - y * sr, oy + x * sr + y * cr)

    out = []
    for typ, d in ents:
        layer = (d.get(8) or [""])[0]
        if SKIP_LAYER.search(layer):
            continue
        pts, closed = None, False
        if typ == "LINE":
            pts = [(_f(d, 10), _f(d, 20)), (_f(d, 11), _f(d, 21))]
        elif typ == "CIRCLE":
            pts, closed = _arc_pts(_f(d, 10), _f(d, 20), _f(d, 40), 0, 2 * math.pi)[:-1], True
        elif typ == "ARC":
            a0, a1 = math.radians(_f(d, 50)), math.radians(_f(d, 51))
            pts = _arc_pts(_f(d, 10), _f(d, 20), _f(d, 40), a0, a1)
            if _f(d, 230, default=1.0) < 0:     # mirrored arc (extrusion -Z)
                pts = [(-x, y) for x, y in pts]
        elif typ == "LWPOLYLINE":
            xs, ys = d.get(10, []), d.get(20, [])
            v = [(float(x), float(y)) for x, y in zip(xs, ys)]
            # bulges (42) belong to the vertex before them: rebuild order from the raw pairs is lost,
            # so read them by position – a 42 group only appears for vertices that have a bulge
            bul = _lw_bulges(d, len(v))
            closed = bool(int(_f(d, 70)) & 1)
            pts = _poly_with_bulges(v, bul, closed)
            if _f(d, 230, default=1.0) < 0:
                pts = [(-x, y) for x, y in pts]
        elif typ == "ELLIPSE":
            cx, cy, mx, my, ratio = _f(d, 10), _f(d, 20), _f(d, 11), _f(d, 21), _f(d, 40, default=1.0)
            t0, t1 = _f(d, 41), _f(d, 42, default=2 * math.pi)
            while t1 <= t0:
                t1 += 2 * math.pi
            a = math.hypot(mx, my)
            ang = math.atan2(my, mx)
            n = max(8, int((t1 - t0) / ARC_STEP))
            pts = []
            for k in range(n + 1):
                t = t0 + (t1 - t0) * k / n
                x, y = a * math.cos(t), a * ratio * math.sin(t)
                pts.append((cx + x * math.cos(ang) - y * math.sin(ang), cy + x * math.sin(ang) + y * math.cos(ang)))
            closed = abs((t1 - t0) - 2 * math.pi) < 1e-6
            if closed:
                pts = pts[:-1]
        elif typ == "SPLINE":
            deg = int(_f(d, 71, default=3))
            ctrl = [(float(x), float(y)) for x, y in zip(d.get(10, []), d.get(20, []))]
            fit = [(float(x), float(y)) for x, y in zip(d.get(11, []), d.get(21, []))]
            knots = [float(k) for k in d.get(40, [])]
            weights = [float(w) for w in d.get(41, [])]
            if ctrl:
                pts = _bspline(deg, ctrl, knots, weights)
            elif fit:
                pts = fit
            closed = bool(int(_f(d, 70)) & 1)
        elif typ == "INSERT" and depth < 6:
            name = (d.get(2) or [""])[0]
            if name in blocks:
                sub = (_f(d, 10), _f(d, 20), _f(d, 41, default=1.0), _f(d, 42, default=1.0), math.radians(_f(d, 50)))
                for p, c in _shapes(blocks[name], blocks, sub, depth + 1):
                    out.append(([T(q) for q in p], c))
            continue
        if pts and len(pts) >= 2:
            out.append(([T(p) for p in pts], closed))
    return out


def _lw_bulges(d, n):
    """LWPOLYLINE stores 42 (bulge) only for some vertices; the order is kept in d['_seq'] when known."""
    seq = d.get("_seq")
    if seq:
        b, i = [0.0] * n, -1
        for code, val in seq:
            if code == 10:
                i += 1
            elif code == 42 and 0 <= i < n:
                b[i] = float(val)
        return b
    bs = [float(x) for x in d.get(42, [])]
    return bs + [0.0] * (n - len(bs)) if len(bs) <= n else bs[:n]


def _poly_with_bulges(v, bul, closed):
    if not v:
        return []
    pts = [v[0]]
    m = len(v) if closed else len(v) - 1
    for i in range(m):
        pts += _bulge_pts(v[i], v[(i + 1) % len(v)], bul[i] if i < len(bul) else 0.0)
    if closed:
        pts = pts[:-1]
    return pts


def _chain(shapes, tol):
    """Join open pieces end to end into loops. -> (closed loops, number of pieces left open)."""
    loops = [p for p, c in shapes if c and len(p) >= 3]
    open_ = [list(p) for p, c in shapes if not c]
    for p in open_[:]:                             # a polyline/spline that ends where it started is a loop
        if len(p) >= 4 and math.dist(p[0], p[-1]) <= tol:
            loops.append(p[:-1])
            open_.remove(p)
    left = 0
    while open_:
        cur = open_.pop(0)
        grown = True
        while grown and math.dist(cur[0], cur[-1]) > tol:
            grown = False
            for i, p in enumerate(open_):
                if math.dist(cur[-1], p[0]) <= tol:
                    cur += p[1:]
                elif math.dist(cur[-1], p[-1]) <= tol:
                    cur += p[::-1][1:]
                elif math.dist(cur[0], p[-1]) <= tol:
                    cur = p[:-1] + cur
                elif math.dist(cur[0], p[0]) <= tol:
                    cur = p[::-1][:-1] + cur
                else:
                    continue
                open_.pop(i)
                grown = True
                break
        if len(cur) >= 4 and math.dist(cur[0], cur[-1]) <= tol:
            loops.append(cur[:-1])
        else:
            left += 1
    return loops, left


def _area(p):
    return abs(sum(p[i][0] * p[i - 1][1] - p[i - 1][0] * p[i][1] for i in range(len(p)))) / 2


def _inside(pt, poly):
    x, y, c = pt[0], pt[1], False
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i - 1], poly[i]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def _entities_seq(text):
    """Like _entities, but keeps the raw group order for LWPOLYLINE (needed for bulges)."""
    ents, blocks, header = _entities(text)
    # second pass only for LWPOLYLINEs: collect (code, value) sequences in file order
    seqs, cur = [], None
    for code, val in _pairs(text):
        if code == 0:
            if cur is not None:
                seqs.append(cur)
            cur = [] if val == "LWPOLYLINE" else None
        elif cur is not None and code in (10, 42):
            cur.append((code, val))
    if cur is not None:
        seqs.append(cur)
    it = iter(seqs)
    for coll in list(blocks.values()) + [ents]:     # BLOCKS come before ENTITIES in the file
        for typ, d in coll:
            if typ == "LWPOLYLINE":
                d["_seq"] = next(it, None)
    return ents, blocks, header


def _polylines(ents):
    """Old-style POLYLINE + VERTEX + SEQEND -> LWPOLYLINE-like entities."""
    out, poly = [], None
    for typ, d in ents:
        if typ == "POLYLINE":
            poly = {8: d.get(8, [""]), 70: d.get(70, ["0"]), 10: [], 20: [], "_seq": []}
            continue
        if typ == "VERTEX" and poly is not None:
            poly[10].append(d.get(10, ["0"])[0])
            poly[20].append(d.get(20, ["0"])[0])
            poly["_seq"].append((10, "0"))
            if 42 in d:
                poly["_seq"].append((42, d[42][0]))
            continue
        if typ == "SEQEND" and poly is not None:
            out.append(("LWPOLYLINE", poly))
            poly = None
            continue
        out.append((typ, d))
    return out


def part_area(data):
    """-> {'area', 'length', 'width', 'loops', 'open', 'inner', 'warnings'} (mm, mm²)."""
    if data[:22] == b"AutoCAD Binary DXF\r\n\x1a\x00":
        raise ValueError("Binarni DXF ni podprt – shrani kot ASCII DXF.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("cp1250", errors="replace")
    ents, blocks, header = _entities_seq(text)
    ents = _polylines(ents)
    blocks = {k: _polylines(v) for k, v in blocks.items()}
    k = UNITS.get(int(float(header.get("$INSUNITS", "4") or 4)), 1.0)
    shapes = [([(x * k, y * k) for x, y in p], c) for p, c in _shapes(ents, blocks)]
    if not shapes:
        raise ValueError("V DXF ni geometrije.")
    span = max(max(abs(x), abs(y)) for p, _ in shapes for x, y in p) or 1
    loops, left = _chain(shapes, max(0.02, span * 1e-6))
    warn = []
    if not loops:
        raise ValueError("Ni zaprte konture – obris dela ni sklenjen.")
    loops.sort(key=_area, reverse=True)
    outer = loops[0]
    inner = [l for l in loops[1:] if _inside(l[0], outer)]
    if inner:
        warn.append(f"{len(inner)} zaprtih kontur znotraj obrisa (gravura?) – niso odštete")
    if len(loops) - 1 - len(inner) > 0:
        warn.append(f"{len(loops) - 1 - len(inner)} zaprtih kontur zunaj obrisa – upoštevan samo največji")
    xs, ys = [p[0] for p in outer], [p[1] for p in outer]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    return {"area": round(_area(outer), 2), "length": round(max(w, h), 2), "width": round(min(w, h), 2),
            "loops": len(loops), "open": left, "inner": len(inner), "warnings": warn}
