"""Folder cover (MAPA) template: a DXF drawn by the company, read once into a small JSON drawing.

Closed rectangles in these colours are the places for the order's data (they are not printed):
    blue (5) = kupec · magenta (6) = naziv naročila · yellow (2) = številka naročila
    green (3) = sklop · red (1) = seznam risb sklopa
Everything else (corner marks, lines, small tables …) is printed as it is.
The drawing may be at any scale (e.g. A3 drawn 5:1); it is scaled to the paper whose shape it matches.
"""
import math
from pathlib import Path

from .imports import _decode, _dxf_pairs, clean_mtext

FIELDS = {1: "risbe", 2: "stevilka", 3: "sklop", 5: "kupec", 6: "naziv"}
FIELD_LABELS = {"kupec": "kupec", "naziv": "naziv naročila", "stevilka": "številka naročila", "sklop": "sklop",
                "risbe": "seznam risb"}
PAPERS = {"A4": (297, 210), "A3": (420, 297), "A2": (594, 420), "A1": (841, 594), "A0": (1189, 841)}
DEFAULT_FILE = Path(__file__).resolve().parent.parent / "data" / "mapa_template.dxf"


def _read(data):
    if data[:22] == b"AutoCAD Binary DXF\r\n\x1a\x00":
        raise ValueError("Binarni DXF ni podprt – shrani predlogo kot ASCII DXF.")
    text = _decode(data)
    layers, blocks, top = {}, {}, []
    section = table = None
    cur_block = None
    ent = None

    def flush():
        nonlocal ent
        e, ent = ent, None
        if not e:
            return
        if e["type"] == "LAYER" and table == "LAYER":
            layers[e.get("name", "")] = {"color": abs(e.get("color", 7)), "lw": e.get("lw", -3)}
            return
        if section == "BLOCKS" and cur_block is not None:
            blocks.setdefault(cur_block, []).append(e)
        elif section == "ENTITIES":
            top.append(e)

    for code, val in _dxf_pairs(text):
        v = val.strip()
        if code == 0:
            flush()
            if v == "SECTION":
                section = "?"
            elif v == "ENDSEC":
                section = None
            elif v == "TABLE":
                table = "?"
            elif v == "ENDTAB":
                table = None
            elif v == "BLOCK":
                cur_block = ""
            elif v == "ENDBLK":
                cur_block = None
            else:
                ent = {"type": v, "pts": [], "bulge": []}
            continue
        if section == "?" and code == 2:
            section = v
            continue
        if table == "?" and code == 2:
            table = v
            continue
        if cur_block == "" and code == 2 and ent is None:
            cur_block = v
            continue
        if ent is None:
            continue
        t = ent["type"]
        try:
            if code == 8:
                ent["layer"] = v
            elif code == 62:
                ent["color"] = int(v)
            elif code == 370:
                ent["lw"] = int(v)
            elif code == 2:
                ent["name"] = v
            elif code == 1:
                ent["text"] = ent.get("text", "") + val
            elif code == 3 and t == "MTEXT":
                ent["text"] = ent.get("text", "") + val
            elif code == 7:
                ent["style"] = v
            elif code == 10:
                if t == "LWPOLYLINE":
                    ent["pts"].append([float(v), 0.0])
                    ent["bulge"].append(0.0)
                else:
                    ent["x"] = float(v)
            elif code == 20:
                if t == "LWPOLYLINE" and ent["pts"]:
                    ent["pts"][-1][1] = float(v)
                else:
                    ent["y"] = float(v)
            elif code == 11:
                ent["x2"] = float(v)
            elif code == 21:
                ent["y2"] = float(v)
            elif code == 40:
                ent["r" if t in ("CIRCLE", "ARC") else "h"] = float(v)
            elif code == 41:
                ent["sx"] = float(v)
            elif code == 42:
                if t == "LWPOLYLINE" and ent["bulge"]:
                    ent["bulge"][-1] = float(v)
                else:
                    ent["sy"] = float(v)
            elif code == 50:
                ent["a1" if t == "ARC" else "rot"] = float(v)
            elif code == 51:
                ent["a2"] = float(v)
            elif code == 70:
                ent["flags"] = int(v)
            elif code == 71:
                ent["attach"] = int(v)
            elif code == 72:
                ent["halign"] = int(v)
            elif code == 73:
                ent["valign"] = int(v)
            elif code == 67:
                ent["paper"] = int(v)
        except ValueError:
            continue
    flush()
    return layers, blocks, top


def _bulge_pts(p, q, b, n=8):
    """Arc between two polyline vertices with a bulge -> points (without p)."""
    th = 4 * math.atan(b)
    dx, dy = q[0] - p[0], q[1] - p[1]
    d = math.hypot(dx, dy)
    if d < 1e-12 or abs(th) < 1e-9:
        return [q]
    c = (d / 2) / math.tan(th / 2)
    cx, cy = (p[0] + q[0]) / 2 - dy / d * c, (p[1] + q[1]) / 2 + dx / d * c
    r = math.hypot(p[0] - cx, p[1] - cy)
    a0 = math.atan2(p[1] - cy, p[0] - cx)
    return [[cx + r * math.cos(a0 + th * k / n), cy + r * math.sin(a0 + th * k / n)] for k in range(1, n + 1)]


def parse(data):
    """DXF bytes -> {"paper": "A3", "w": 420, "h": 297, "items": [...], "fields": {...}} in paper mm, y up."""
    layers, blocks, top = _read(data)
    items, fields = [], {}

    def color_of(e, inherited):
        c = e.get("color", 256)
        if c == 0:
            return inherited
        if c == 256:
            lay = layers.get(e.get("layer", "0"), {})
            return lay.get("color", 7) if e.get("layer", "0") != "0" or inherited is None else inherited
        return abs(c)

    def lw_of(e):
        w = e.get("lw", -1)
        if w is None or w < 0:
            w = layers.get(e.get("layer", "0"), {}).get("lw", -3)
        return w / 100.0 if w and w > 0 else None

    def walk(ents, tf, sc, inherited, depth, top_level):
        if depth > 8:
            return
        for e in ents:
            t = e["type"]
            if e.get("paper") == 1:
                continue
            col = color_of(e, inherited)
            lw = lw_of(e)
            if t == "INSERT":
                bx, by = e.get("x", 0.0), e.get("y", 0.0)
                sx, sy = e.get("sx", 1.0), e.get("sy", e.get("sx", 1.0))
                a = math.radians(e.get("rot", 0.0))
                ca, sa = math.cos(a), math.sin(a)
                inner = (lambda bx, by, sx, sy, ca, sa: lambda p: tf((bx + p[0] * sx * ca - p[1] * sy * sa,
                                                                       by + p[0] * sx * sa + p[1] * sy * ca)))(bx, by, sx, sy, ca, sa)
                walk(blocks.get(e.get("name", ""), []), inner, sc * abs(sy), col, depth + 1, False)
            elif t == "LINE" and "x2" in e:
                items.append({"t": "l", "p": [*tf((e["x"], e["y"])), *tf((e["x2"], e["y2"]))], "c": col, "w": lw})
            elif t == "LWPOLYLINE" and len(e["pts"]) >= 2:
                closed = bool(e.get("flags", 0) & 1)
                pts = e["pts"]
                # a closed rectangle in a field colour on the drawing itself = a place for the order's data
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                is_rect = closed and len(pts) == 4 and not any(e["bulge"]) and all(
                    min(abs(p[0] - min(xs)), abs(p[0] - max(xs))) < 1e-6 * max(1, max(xs) - min(xs)) + 1e-6 for p in pts)
                if top_level and is_rect and col in FIELDS and FIELDS[col] not in fields:
                    a, b = tf((min(xs), min(ys))), tf((max(xs), max(ys)))
                    fields[FIELDS[col]] = [min(a[0], b[0]), min(a[1], b[1]), abs(b[0] - a[0]), abs(b[1] - a[1])]
                    continue
                out = [list(tf(pts[0]))]
                n = len(pts)
                for k in range(n if closed else n - 1):
                    p, q = pts[k], pts[(k + 1) % n]
                    seg = _bulge_pts(p, q, e["bulge"][k]) if e["bulge"][k] else [q]
                    out += [list(tf(s)) for s in seg]
                items.append({"t": "p", "p": [c for pt in out for c in pt], "c": col, "w": lw})
            elif t == "CIRCLE" and "r" in e:
                pts = [tf((e["x"] + e["r"] * math.cos(2 * math.pi * k / 48), e["y"] + e["r"] * math.sin(2 * math.pi * k / 48)))
                       for k in range(49)]
                items.append({"t": "p", "p": [c for pt in pts for c in pt], "c": col, "w": lw})
            elif t == "ARC" and "r" in e:
                a1, a2 = e.get("a1", 0.0), e.get("a2", 360.0)
                if a2 <= a1:
                    a2 += 360
                n = max(4, int((a2 - a1) / 7.5))
                pts = [tf((e["x"] + e["r"] * math.cos(math.radians(a1 + (a2 - a1) * k / n)),
                           e["y"] + e["r"] * math.sin(math.radians(a1 + (a2 - a1) * k / n)))) for k in range(n + 1)]
                items.append({"t": "p", "p": [c for pt in pts for c in pt], "c": col, "w": lw})
            elif t in ("TEXT", "MTEXT") and e.get("text"):
                txt = clean_mtext(e["text"]) if t == "MTEXT" else e["text"]
                if not txt.strip() or txt.startswith("!GENTITLE"):   # AutoCAD Mechanical's hidden title-block markers
                    continue
                aligned = t == "TEXT" and (e.get("halign") or e.get("valign")) and "x2" in e
                x, y = (e["x2"], e["y2"]) if aligned else (e.get("x", 0.0), e.get("y", 0.0))
                anchor = {0: "start", 1: "middle", 2: "end", 4: "middle"}.get(e.get("halign", 0), "start")
                if t == "MTEXT":
                    anchor = {1: "start", 2: "middle", 3: "end"}.get((e.get("attach", 1) - 1) % 3 + 1, "start")
                p0, p1 = tf((x, y)), tf((x + math.cos(math.radians(e.get("rot", 0.0))), y + math.sin(math.radians(e.get("rot", 0.0)))))
                items.append({"t": "t", "x": p0[0], "y": p0[1], "h": e.get("h", 2.5) * sc, "s": txt, "a": anchor,
                              "r": math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0])), "c": col})

    walk(top, lambda p: (p[0], p[1]), 1.0, None, 0, True)
    if "risbe" not in fields:
        raise ValueError("V predlogi ni rdečega pravokotnika (seznam risb). Polja so zaprte polilinije: modra = kupec, "
                         "vijolična = naziv, rumena = številka, zelena = sklop, rdeča = seznam risb.")
    # the page: everything drawn plus the fields, matched to a paper size
    xs, ys = [], []
    for it in items:
        if it["t"] == "t":
            xs.append(it["x"]); ys.append(it["y"])
        else:
            xs += it["p"][0::2]; ys += it["p"][1::2]
    for x, y, w, h in fields.values():
        xs += [x, x + w]; ys += [y, y + h]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    bw, bh = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    land = bw >= bh
    best = min(PAPERS.items(), key=lambda kv: abs((kv[1][0] / kv[1][1]) - (bw / bh if land else bh / bw)) * 10
               + (0 if kv[0] == "A3" else 0.01))
    pw, ph = best[1] if land else (best[1][1], best[1][0])
    k = min(pw / bw, ph / bh)
    ox, oy = (pw - bw * k) / 2, (ph - bh * k) / 2       # centred if the shape is not exactly the paper's

    def m(x, y):
        return round((x - x0) * k + ox, 3), round((y - y0) * k + oy, 3)

    for it in items:
        if it["t"] == "t":
            it["x"], it["y"] = m(it["x"], it["y"])
            it["h"] = round(it["h"] * k, 3)
            it["r"] = round(it["r"], 2)
        else:
            it["p"] = [c for i in range(0, len(it["p"]), 2) for c in m(it["p"][i], it["p"][i + 1])]
        if it.get("w"):
            it["w"] = round(it["w"], 2)
    out_f = {}
    for name, (x, y, w, h) in fields.items():
        a = m(x, y)
        out_f[name] = [a[0], a[1], round(w * k, 3), round(h * k, 3)]
    return {"paper": best[0], "w": pw, "h": ph, "scale": round(1 / k, 4), "items": items, "fields": out_f}


def default_template():
    return parse(DEFAULT_FILE.read_bytes()) if DEFAULT_FILE.exists() else None
