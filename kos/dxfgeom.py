"""Laser parts: one DXF per position, named like the drawing position, e.g.
    1561-12-13_P1_3KOS     1561-12-13 P1A 1kos     1561-12-13-P2B-2 kosa
-> drawing 1561-12-13, position 1 (part A/B of a split position), 3 pieces.

The DXF holds one closed outer contour (lines, arcs, polylines with bulges, circles, splines, ellipses) and maybe
engraving lines inside. The exact area of the outer contour goes into the kosovnica: length × width of the part's
bounding box, korekcija = box area − contour area, so the net mass is exactly the cut part.
Pure standard library: arcs and bulges are integrated exactly (Green's theorem), splines/ellipses as fine polylines.
"""
import math
import re
from collections import defaultdict
from pathlib import Path

NAME_RX = re.compile(
    r"^(?P<dn>.+?)[\s_\-]+(?:P|POZ|POS)\.?\s*(?P<n>\d+)\s*(?P<x>[A-Za-z]?)"
    r"(?:[\s_\-]+(?P<q>\d+)\s*(?:KOS|KOSA|KOSI|KOM|PCS|X)?\.?)?\s*$", re.I)
COPY_RX = re.compile(r"(\s*\(\d+\)|\s*-?\s*(kopija|copy|kopie)(\s*\(\d+\))?)+$", re.I)

UNIT_MM = {0: 1.0, 1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0}   # $INSUNITS → mm (0 = not set: mm)


def parse_part_name(filename):
    """'1561-12-13_P1A_2kos.dxf' -> {'drawing_no': '1561-12-13', 'pos': '1a', 'n': 1, 'x': 'a', 'qty': 2} or None."""
    stem = COPY_RX.sub("", Path(filename).stem).strip()
    m = NAME_RX.match(stem)
    if not m:
        return None
    x = (m.group("x") or "").lower()
    return {"drawing_no": m.group("dn").strip(" _-"), "n": int(m.group("n")), "x": x, "pos": f"{int(m.group('n'))}{x}",
            "qty": int(m.group("q")) if m.group("q") else None}


# ---------------------------------------------------------------- DXF reading
def _pairs(text):
    lines = text.split("\n")                      # only \n: other "line breaks" may sit inside text values
    for i in range(0, len(lines) - 1, 2):
        try:
            yield int(lines[i].strip()), lines[i + 1].strip()
        except ValueError:
            continue


NUM_CODES = {10, 20, 11, 21, 40, 41, 42, 43, 44, 50, 51, 67, 70, 71, 72, 73, 74, 210, 220, 230}


def _read(data):
    if data[:22] == b"AutoCAD Binary DXF\r\n\x1a\x00":
        raise ValueError("Binarni DXF ni podprt – shrani kot ASCII DXF.")
    text = None
    for enc in ("utf-8-sig", "cp1250", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    units, section, cur_block, ent, var = 0, None, None, None, None
    ents, blocks = [], {}

    def flush():
        nonlocal ent
        if ent is not None and int(ent.get(67, 0) or 0) != 1:     # 67=1: paper space (title frame …) – not the part
            (blocks.setdefault(cur_block, []) if cur_block is not None else ents).append(ent)
        ent = None

    for code, val in _pairs(text):
        if code == 0:
            if ent is not None and ent["t"] == "POLYLINE" and val in ("VERTEX", "SEQEND"):
                # old-style polyline: vertices follow as their own entities
                if val == "VERTEX":
                    ent.setdefault("verts", []).append({})
                    ent["_v"] = True
                else:
                    ent["_v"] = False
                continue
            flush()
            if val == "SECTION":
                section = "?"
            elif val == "ENDSEC":
                section = None
            elif val == "BLOCK" and section == "BLOCKS":
                cur_block = ""
            elif val == "ENDBLK":
                cur_block = None
            elif section in ("ENTITIES", "BLOCKS"):
                ent = {"t": val}
            continue
        if section == "?" and code == 2:
            section = val
            continue
        if section == "HEADER":
            if code == 9:
                var = val
            elif var == "$INSUNITS" and code == 70:
                try:
                    units = int(float(val))
                except ValueError:
                    pass
            continue
        if cur_block == "" and code == 2 and ent is None:
            cur_block = val
            continue
        if ent is None:
            continue
        try:
            if ent.get("_v"):                       # vertex of an old-style polyline
                v = ent["verts"][-1]
                if code in (10, 20, 42):
                    v[code] = float(val)
                continue
            if ent["t"] == "LWPOLYLINE" and code in (10, 20, 42):
                if code == 10:
                    ent.setdefault("verts", []).append({10: float(val)})
                elif ent.get("verts"):
                    ent["verts"][-1][code] = float(val)
                continue
            if ent["t"] == "SPLINE" and code in (10, 20, 11, 21, 40, 41):
                if code in (10, 11):
                    ent.setdefault("ctrl" if code == 10 else "fit", []).append([float(val), 0.0])
                elif code in (20, 21):
                    lst = ent.get("ctrl" if code == 20 else "fit")
                    if lst:
                        lst[-1][1] = float(val)
                else:
                    ent.setdefault("knots" if code == 40 else "weights", []).append(float(val))
                continue
            if code == 2 and ent["t"] == "INSERT":
                ent["block"] = val
            elif code in NUM_CODES:
                ent[code] = float(val)
        except ValueError:
            continue
    flush()
    return ents, blocks, UNIT_MM.get(units, 1.0)


# ---------------------------------------------------------------- edges
# edge: ("L", p0, p1) straight, or ("B", p0, p1, bulge) – a circular arc from p0 to p1 (DXF bulge = tan(angle/4),
# + counter-clockwise). Arcs and circles become bulge edges too, so everything is integrated exactly.
def _arc_edge(cx, cy, r, a0, a1):
    while a1 <= a0:
        a1 += 2 * math.pi
    p0 = (cx + r * math.cos(a0), cy + r * math.sin(a0))
    p1 = (cx + r * math.cos(a1), cy + r * math.sin(a1))
    return ("B", p0, p1, math.tan((a1 - a0) / 4))


def _bulge_edge(p0, p1, b):
    if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 1e-12:
        return None
    return ("L", p0, p1) if abs(b) < 1e-12 else ("B", p0, p1, b)


def _poly_edges(verts, closed):
    pts = [((v.get(10) or 0.0), (v.get(20) or 0.0), v.get(42) or 0.0) for v in verts if 10 in v]
    out = []
    n = len(pts)
    for i in range(n if closed else n - 1):
        a, b = pts[i], pts[(i + 1) % n]
        e = _bulge_edge((a[0], a[1]), (b[0], b[1]), a[2])
        if e:
            out.append(e)
    return out


def _nurbs(ctrl, deg, knots, weights, steps=480):
    """Rational B-spline (NURBS) by de Boor – the knots and weights from the file, or a clamped uniform spline."""
    n = len(ctrl)
    if n < 2:
        return [tuple(c) for c in ctrl]
    k = max(1, min(int(deg or 3), n - 1))
    if not knots or len(knots) != n + k + 1:
        knots = [0.0] * (k + 1) + [float(i) for i in range(1, n - k)] + [float(n - k)] * (k + 1)
    w = weights if weights and len(weights) == n else [1.0] * n
    P = [(c[0] * w[i], c[1] * w[i], w[i]) for i, c in enumerate(ctrl)]   # homogeneous
    t0, t1 = knots[k], knots[n]
    out = []
    for s in range(steps + 1):
        t = t0 + (t1 - t0) * s / steps
        j = k
        while j < n - 1 and knots[j + 1] <= t:
            j += 1
        if t >= t1:
            j = n - 1
            while j > k and knots[j] >= t1:
                j -= 1
        d = [list(P[j - k + i]) for i in range(k + 1)]
        for r in range(1, k + 1):
            for i in range(k, r - 1, -1):
                lo, hi = knots[j - k + i], knots[j + 1 + i - r]
                al = 0.0 if hi == lo else (t - lo) / (hi - lo)
                d[i] = [(1 - al) * d[i - 1][c] + al * d[i][c] for c in range(3)]
        x, y, ww = d[k]
        out.append((x / ww, y / ww) if ww else (x, y))
    return out


def _catmull(pts, closed, sub=32):
    """Smooth curve through fit points (when a spline has no control points) – centripetal Catmull-Rom."""
    if len(pts) < 3:
        return pts
    ring = closed or math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-9
    P = pts[:-1] if ring and pts[0] == pts[-1] else list(pts)
    n = len(P)
    get = (lambda i: P[i % n]) if ring else (lambda i: P[max(0, min(n - 1, i))])
    out = []
    for i in range(n if ring else n - 1):
        p0, p1, p2, p3 = get(i - 1), get(i), get(i + 1), get(i + 2)
        d = lambda a, b: max(math.hypot(b[0] - a[0], b[1] - a[1]) ** 0.5, 1e-9)
        t0 = 0.0; t1 = t0 + d(p0, p1); t2 = t1 + d(p1, p2); t3 = t2 + d(p2, p3)
        for k in range(sub):
            t = t1 + (t2 - t1) * k / sub
            def L(a, b, ta, tb):
                return ((tb - t) / (tb - ta) * a[0] + (t - ta) / (tb - ta) * b[0], (tb - t) / (tb - ta) * a[1] + (t - ta) / (tb - ta) * b[1])
            A1, A2, A3 = L(p0, p1, t0, t1), L(p1, p2, t1, t2), L(p2, p3, t2, t3)
            B1, B2 = L(A1, A2, t0, t2), L(A2, A3, t1, t3)
            out.append(L(B1, B2, t1, t2))
    out.append(P[0] if ring else P[-1])
    return out


def _mirror_ocs(e, tf):
    """Entities with extrusion (0,0,-1) – mirrored arcs/circles/polylines from CAD: x is flipped."""
    if (e.get(230, 1.0) or 1.0) < 0:
        return lambda p, tf=tf: tf((-p[0], p[1]))
    return tf


def _entity_edges(e, closed_loops, edges, tf, flags):
    t = e["t"]
    if t in ("ARC", "CIRCLE", "LWPOLYLINE", "POLYLINE"):
        tf = _mirror_ocs(e, tf)
    if t == "LINE":
        edges.append(("L", tf((e.get(10, 0), e.get(20, 0))), tf((e.get(11, 0), e.get(21, 0)))))
    elif t == "ARC":
        cx, cy, r = e.get(10, 0), e.get(20, 0), e.get(40, 0)
        a0, a1 = math.radians(e.get(50, 0)), math.radians(e.get(51, 0))
        sweep = (a1 - a0) % (2 * math.pi)
        if r > 0 and (sweep < 1e-9 or sweep > 2 * math.pi - 1e-9):        # an ARC 0…360 is a full circle
            closed_loops.append([_tf_edge(_arc_edge(cx, cy, r, a0, a0 + math.pi), tf), _tf_edge(_arc_edge(cx, cy, r, a0 + math.pi, a0 + 2 * math.pi), tf)])
        elif r > 0:
            edges.append(_tf_edge(_arc_edge(cx, cy, r, a0, a1), tf))
    elif t == "CIRCLE":
        cx, cy, r = e.get(10, 0), e.get(20, 0), e.get(40, 0)
        if r > 0:
            closed_loops.append([_tf_edge(_arc_edge(cx, cy, r, 0, math.pi), tf), _tf_edge(_arc_edge(cx, cy, r, math.pi, 2 * math.pi), tf)])
    elif t in ("LWPOLYLINE", "POLYLINE"):
        closed = bool(int(e.get(70, 0)) & 1)
        es = [_tf_edge(x, tf) for x in _poly_edges(e.get("verts", []), closed)]
        if closed and es:
            closed_loops.append(es)
        else:
            edges.extend(es)
    elif t == "ELLIPSE":
        cx, cy, mx, my, ratio = e.get(10, 0), e.get(20, 0), e.get(11, 0), e.get(21, 0), e.get(40, 1)
        p0, p1 = e.get(41, 0.0), e.get(42, 2 * math.pi)
        while p1 <= p0:
            p1 += 2 * math.pi
        a = math.hypot(mx, my)
        rot = math.atan2(my, mx)
        steps = max(96, int(720 * (p1 - p0) / (2 * math.pi)))
        pts = []
        for i in range(steps + 1):
            u = p0 + (p1 - p0) * i / steps
            x, y = a * math.cos(u), a * ratio * math.sin(u)
            pts.append(tf((cx + x * math.cos(rot) - y * math.sin(rot), cy + x * math.sin(rot) + y * math.cos(rot))))
        es = [("L", pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        if abs((p1 - p0) - 2 * math.pi) < 1e-9:
            closed_loops.append(es)
        else:
            edges.extend(es)
    elif t == "SPLINE":
        flags["splines"] = flags.get("splines", 0) + 1
        closed = bool(int(e.get(70, 0)) & 1)
        if len(e.get("ctrl") or []) >= 2:
            pts = _nurbs(e["ctrl"], e.get(71, 3), e.get("knots"), e.get("weights"))
        else:
            pts = _catmull([tuple(p) for p in (e.get("fit") or [])], closed)
            if len(pts) >= 2:
                flags["fit_spline"] = True
        pts = [tf(p) for p in pts]
        es = [("L", pts[i], pts[i + 1]) for i in range(len(pts) - 1) if pts[i] != pts[i + 1]]
        if closed and es:
            if pts[-1] != pts[0]:
                es.append(("L", pts[-1], pts[0]))
            closed_loops.append(es)
        else:
            edges.extend(es)


def _tf_edge(e, tf):
    """Placed block: translation, rotation and scale; a mirrored placement flips the bulge."""
    if e is None:
        return None
    if e[0] == "L":
        return ("L", tf(e[1]), tf(e[2]))
    o, ux, uy = tf((0.0, 0.0)), tf((1.0, 0.0)), tf((0.0, 1.0))
    det = (ux[0] - o[0]) * (uy[1] - o[1]) - (ux[1] - o[1]) * (uy[0] - o[0])
    return ("B", tf(e[1]), tf(e[2]), e[3] if det >= 0 else -e[3])


def _expand(ents, blocks, tf, closed, edges, flags, depth=0):
    for e in ents:
        if e["t"] != "INSERT":
            _entity_edges(e, closed, edges, tf, flags)
            continue
        if depth > 8:
            continue
        bx, by = e.get(10, 0.0), e.get(20, 0.0)
        sx, sy = e.get(41, 1.0) or 1.0, e.get(42, 1.0) or 1.0
        if abs(abs(sx) - abs(sy)) > 1e-9:
            flags["nonuniform"] = True
        ang = math.radians(e.get(50, 0.0))
        ca, sa = math.cos(ang), math.sin(ang)
        inner = lambda p, bx=bx, by=by, sx=sx, sy=sy, ca=ca, sa=sa: (bx + p[0] * sx * ca - p[1] * sy * sa, by + p[0] * sx * sa + p[1] * sy * ca)
        outer = _mirror_ocs(e, tf)
        _expand(blocks.get(e.get("block", ""), []), blocks, lambda p, i=inner, o=outer: o(i(p)), closed, edges, flags, depth + 1)


# ---------------------------------------------------------------- contours
def _arc_geo(e):
    """centre, radius, signed sweep of a bulge edge"""
    (x0, y0), (x1, y1), b = e[1], e[2], e[3]
    c = math.hypot(x1 - x0, y1 - y0)
    th = 4 * math.atan(b)
    r = c / (2 * abs(math.sin(th / 2)))
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    nx, ny = -(y1 - y0) / c, (x1 - x0) / c          # left of the chord
    d = (c / 2) / math.tan(th / 2)
    return (mx + nx * d, my + ny * d), r, th


def _loop_area(loop):
    """Signed area: chords by the shoelace formula, plus/minus the exact circular segment of every arc."""
    s = 0.0
    for e in loop:
        (x0, y0), (x1, y1) = e[1], e[2]
        s += (x0 * y1 - x1 * y0) / 2
        if e[0] == "B":
            _, r, th = _arc_geo(e)
            seg = r * r / 2 * (abs(th) - math.sin(abs(th)))
            s += seg if th > 0 else -seg
    return s


def _loop_points(loop):
    pts = []
    for e in loop:
        if e[0] == "L":
            pts += [e[1], e[2]]
        else:
            (cx, cy), r, th = _arc_geo(e)
            a0 = math.atan2(e[1][1] - cy, e[1][0] - cx)
            n = max(8, int(abs(th) / math.radians(1)))
            pts += [(cx + r * math.cos(a0 + th * i / n), cy + r * math.sin(a0 + th * i / n)) for i in range(n + 1)]
    return pts


def _inside(pt, poly):
    x, y = pt
    c = False
    for i in range(len(poly)):
        (x0, y0), (x1, y1) = poly[i - 1], poly[i]
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / ((y1 - y0) or 1e-30) + x0:
            c = not c
    return c


def _dirs(e):
    """direction of travel at the start and at the end of an edge (angles)"""
    (x0, y0), (x1, y1) = e[1], e[2]
    a = math.atan2(y1 - y0, x1 - x0)
    if e[0] == "L":
        return a, a
    th = 4 * math.atan(e[3])
    return a - th / 2, a + th / 2


def _rev(e):
    return ("L", e[2], e[1]) if e[0] == "L" else ("B", e[2], e[1], -e[3])


def _graph_loops(edges, tol):
    """Loose edges → closed contours. End points closer than tol are one node (grid lookup, fast for big files);
    lines hanging free (engraving, marks touching the outline) are removed; then the faces are traced so that
    a line across the part (bend line) does not break the outline. Returns (outer boundaries, removed edges)."""
    nodes, grid = [], {}

    def node(p):
        cx, cy = int(math.floor(p[0] / tol)), int(math.floor(p[1] / tol))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in grid.get((cx + dx, cy + dy), ()):
                    q = nodes[i]
                    if abs(q[0] - p[0]) <= tol and abs(q[1] - p[1]) <= tol:
                        return i
        nodes.append(p)
        grid.setdefault((cx, cy), []).append(len(nodes) - 1)
        return len(nodes) - 1

    E, seen = [], set()
    for e in edges:
        if not e:
            continue
        u, v = node(e[1]), node(e[2])
        if u == v:
            continue
        snapped = (e[0], nodes[u], nodes[v]) + e[3:]        # the gap is closed exactly at the shared node
        key = (u, v, round(e[3], 6) if e[0] == "B" else 0)
        rkey = (v, u, round(-e[3], 6) if e[0] == "B" else 0)
        if key in seen or rkey in seen:                     # the same edge drawn twice
            continue
        seen.add(key)
        E.append([u, v, snapped])
    adj = defaultdict(set)
    for i, (u, v, _) in enumerate(E):
        adj[u].add(i)
        adj[v].add(i)
    alive = set(range(len(E)))
    stack = [n for n in adj if len(adj[n]) == 1]
    removed = 0
    while stack:                                            # prune dangling lines
        n = stack.pop()
        if len(adj[n]) != 1:
            continue
        i = adj[n].pop()
        if i not in alive:
            continue
        alive.discard(i)
        removed += 1
        u, v, _ = E[i]
        o = v if u == n else u
        adj[o].discard(i)
        if len(adj[o]) == 1:
            stack.append(o)
    # half-edges: (edge index, forward?) – oriented edge, start node, end node, leaving / arriving direction
    out = defaultdict(list)
    H = {}
    for i in alive:
        u, v, e = E[i]
        for fw in (True, False):
            oe = e if fw else _rev(e)
            s0, s1 = (u, v) if fw else (v, u)
            a_out, a_in = _dirs(oe)
            H[(i, fw)] = (oe, s0, s1, a_out, a_in)
            out[s0].append((a_out % (2 * math.pi), (i, fw)))
    for n in out:
        out[n].sort()
    used, faces = set(), []
    for h in H:
        if h in used:
            continue
        face, cur, guard = [], h, 0
        while cur not in used and guard < len(H) + 2:
            guard += 1
            used.add(cur)
            oe, s0, s1, a_out, a_in = H[cur]
            face.append(oe)
            back = (a_in + math.pi) % (2 * math.pi)
            cand = out[s1]
            # the next edge clockwise from the way back = keep the face on the left
            nxt = None
            for ang, hh in reversed(cand):
                if hh[0] != cur[0] and ang < back - 1e-12:
                    nxt = hh
                    break
            if nxt is None:
                for ang, hh in reversed(cand):
                    if hh[0] != cur[0]:
                        nxt = hh
                        break
            if nxt is None:
                break
            cur = nxt
        if len(face) >= 1 and face[-1][2] == face[0][1] or (len(face) > 1 and math.hypot(face[-1][2][0] - face[0][1][0], face[-1][2][1] - face[0][1][1]) < 1e-9):
            faces.append(face)
    # the outer boundary of each connected piece is the face traced clockwise (negative area)
    outer = [f for f in faces if _loop_area(f) < 0]
    return outer, removed


def part_geometry(data):
    """-> {'area': mm², 'length': mm, 'width': mm, 'holes': [mm², …], 'loops': n, 'open': n, 'warnings': [...]}"""
    ents, blocks, scale = _read(data)
    closed, edges, flags = [], [], {}
    _expand(ents, blocks, lambda p: p, closed, edges, flags)
    edges = [e for e in edges if e]
    closed = [[e for e in l if e] for l in closed if l]
    all_pts = [p for e in edges for p in (e[1], e[2])] + [p for l in closed for e in l for p in (e[1], e[2])]
    if not all_pts:
        raise ValueError("V DXF ni nobene konture.")
    # work near the origin: far-away coordinates would cost precision in the area sums
    ox, oy = min(p[0] for p in all_pts), min(p[1] for p in all_pts)
    mv = lambda e: (e[0], (e[1][0] - ox, e[1][1] - oy), (e[2][0] - ox, e[2][1] - oy)) + e[3:]
    edges = [mv(e) for e in edges]
    closed = [[mv(e) for e in l] for l in closed]
    size = max(max(p[0] for p in all_pts) - ox, max(p[1] for p in all_pts) - oy, 1.0)
    loops, open_n = _graph_loops(edges, max(0.01, size * 1e-6))
    if open_n and edges:
        more, open_n2 = _graph_loops(edges, max(0.1, size * 1e-4))   # drawings with small gaps
        if open_n2 < open_n:
            loops, open_n = more, open_n2
    loops += closed
    if not loops:
        raise ValueError("V DXF ni zaprte konture – preveri, da je obris sklenjen.")
    info = sorted(((abs(_loop_area(l)), l) for l in loops), key=lambda t: -t[0])
    outer_area, outer = info[0]
    pts = _loop_points(outer)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    # windows / holes: closed contours inside the outline. A contour inside a hole (an island that falls out with it)
    # is already part of that hole's area, so only the first level counts. The same contour drawn twice counts once.
    holes, hole_pts, outside, seen = [], [], 0, []
    for a, l in info[1:]:
        lp = _loop_points(l)
        p0 = lp[0]
        cx, cy = sum(p[0] for p in lp) / len(lp), sum(p[1] for p in lp) / len(lp)
        if a <= 1e-9:
            continue
        if not _inside(p0, pts):
            outside += 1
            continue
        if any(_inside(p0, hp) for hp in hole_pts):
            continue
        if any(abs(a - sa) < 1e-6 * max(a, 1) and math.hypot(cx - sx, cy - sy) < 1e-3 for sa, sx, sy in seen):
            continue
        seen.append((a, cx, cy))
        holes.append(a)
        hole_pts.append(lp)
    warnings = []
    if open_n:
        warnings.append(f"{open_n} odprtih črt (gravura?) – ne vplivajo na površino")
    if outside:
        warnings.append(f"še {outside} zaprtih kontur zunaj obrisa – niso upoštevane (več delov v eni datoteki?)")
    if flags.get("nonuniform"):
        warnings.append("blok je raztegnjen različno po X in Y – loki niso točni, preveri")
    if flags.get("splines"):
        # the laser software does not take splines – they are converted to polylines before cutting
        warnings.append(f"DXF še vsebuje spline ({flags['splines']}×) – pred laserjem pretvori v polilinijo")
    if flags.get("fit_spline"):
        warnings.append("spline brez kontrolnih točk – njegov del površine je približen")
    if scale != 1.0:
        warnings.append("enote risbe preračunane v mm")
    k2 = scale * scale
    return {"area": outer_area * k2, "length": (max(xs) - min(xs)) * scale, "width": (max(ys) - min(ys)) * scale,
            "holes": [h * k2 for h in holes], "loops": len(loops), "open": open_n, "warnings": warnings}
