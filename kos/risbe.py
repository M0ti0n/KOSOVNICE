"""Printing an order's drawings (for now: Inventor drawings, A4 and A3).

Where the files are: <root>/<order folder starting with the order number>/RISBE/*.dwg|*.dxf
A file belongs to a drawing when its name starts with the drawing number (1651-11-02.dwg, 1651-11-02_A.dwg,
1651-11-02 Ograja.dwg …). Inventor writes the drawing number into the DWG's summary (Part Number) too.

Drawing a sheet: DWG -> DXF (ODA File Converter, cached) -> ezdxf draws the paper-space layout to SVG.
Inventor sheets place their views and the title block with its own objects (AcIdBlockReference), which reach the
DXF only as proxy entities; they are turned back into ordinary block references here before drawing.
"""
import hashlib
import math
import os
import re
import struct
import threading
from pathlib import Path

from . import imports

EXTS = (".dwg", ".dxf")
PAPERS = {"A4": (210, 297), "A3": (297, 420), "A2": (420, 594), "A1": (594, 841), "A0": (841, 1189)}
CACHE = Path(__file__).resolve().parent.parent / "data" / "cache" / "risbe"
_LOCK = threading.Lock()
RENDER_VERSION = 3      # drawn sheets kept in the cache are drawn again when this changes (2: model-space drawings, 3: Inventor views each in its own window)


def nkey(s):
    return re.sub(r"[^0-9A-Z]+", "", str(s or "").upper())


# ---------------------------------------------------------------- finding the files
def order_folder(root, number):
    """<root>/<folder whose name starts with the order number> -> Path or None"""
    if not root or not number:
        return None
    base = Path(root)
    if not base.is_dir():
        return None
    # N26-834 finds the folder "N26-0834 ..." too: numbers compared without leading zeros
    okey = lambda t: "".join(str(int(p)) if p.isdigit() else p.upper() for p in re.findall(r"[^\W\d_]+|\d+", str(t)))
    k = okey(number)
    best = None
    for d in base.iterdir():
        if not d.is_dir():
            continue
        m = re.match(r"^\s*([^\s]+)", d.name)
        if m and okey(m.group(1)) == k:
            best = d if best is None or d.stat().st_mtime > best.stat().st_mtime else best
    return best


def risbe_folder(order_dir):
    if not order_dir:
        return None
    for d in order_dir.iterdir():
        if d.is_dir() and nkey(d.name) == "RISBE":
            return d
    return None


def list_files(folder):
    if not folder:
        return []
    out = []
    for p in folder.rglob("*"):
        if p.is_file() and p.suffix.lower() in EXTS and not p.name.startswith("~"):
            out.append(p)
    return out


def _norm(s):
    """'1651 11_02' / '1651-11-02' -> '1651-11-02' (separators unified, upper case)"""
    return re.sub(r"[\s_\-.]+", "-", str(s or "").upper()).strip("-")


def mirror_base(drawing_no, suffixes=("ZR",)):
    """'1602-01-08ZR' -> '1602-01-08' (ZR = mirrored part, made from the same drawing); otherwise None.
    suffixes: what a company writes for a mirrored part (its profile), ZR by default."""
    for suf in suffixes or ("ZR",):
        m = re.match(r"^(.*?\d[0-9A-Z]*?)[\s_\-]*" + re.escape(suf) + "$", str(drawing_no or "").strip(), re.I)
        if m:
            return m.group(1).strip(" _-")
    return None


def files_for(drawing_no, files):
    """Files whose name is the drawing number, or the number followed by a separator and anything
    (1651-11-02.dwg, 1651-11-02_rev1.dwg, 1651-11-02 Ograja.dwg). '1602-01-08ZR' or '1651-11-021' is another
    drawing, so it does not belong to 1602-01-08 / 1651-11-02."""
    k = _norm(drawing_no)
    if not k:
        return []
    hits = []
    for p in files:
        stem = _norm(p.stem)
        if stem == k or stem.startswith(k + "-"):
            hits.append(p)
    # exactly the number first (1651-11-02.dwg before 1651-11-02_staro.dwg), DWG before DXF, newest first
    hits.sort(key=lambda p: (_norm(p.stem) != k, p.suffix.lower() != ".dwg", -p.stat().st_mtime))
    return hits


# ---------------------------------------------------------------- quick look into a DWG (no conversion)
def dwg_summary(path):
    """Inventor? drawing number? – from the DWG's uncompressed summary block at the start of the file."""
    try:
        with open(path, "rb") as f:
            head = f.read(600_000)
    except OSError:
        return {}
    info = {}
    if Path(path).suffix.lower() == ".dxf":
        info["inventor"] = b"AcIdBlockReference" in head or b"*IDW_" in head or b"ACIDBLOCKREFERENCE" in head
        return info
    strs = [s.decode("utf-16-le", "replace") for s in re.findall(rb"(?:[\x20-\x7e\xa0-\xff]\x00){2,}", head[:20_000])]
    for i, s in enumerate(strs[:-1]):
        if s == "Part Number":
            info["part_number"] = strs[i + 1]
        elif s == "Merilo":
            info["scale"] = strs[i + 1]
    info["inventor"] = "Autodesk Inventor".encode("utf-16-le") in head or b"AcIdViewObj" in head
    return info


# ---------------------------------------------------------------- DWG -> DXF (cached)
def _cache_key(path):
    st = os.stat(path)
    return hashlib.sha1(f"{Path(path).resolve()}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:20]


def to_dxf(path):
    """Path of a DXF for this drawing (the DWG converted once, kept in data/cache/risbe)."""
    path = Path(path)
    if path.suffix.lower() == ".dxf":
        return path
    CACHE.mkdir(parents=True, exist_ok=True)
    out = CACHE / (_cache_key(path) + ".dxf")
    if not out.exists():
        data = imports.dwg_to_dxf(path.read_bytes())
        _write(out, data)
    return out


def _write(path, data):
    """Write via a temporary file of its own: two requests for the same drawing must not collide."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


_PRUNED = False


def _prune(days=120):
    """Drawn sheets not used for a long time are removed (they are drawn again when needed)."""
    global _PRUNED
    if _PRUNED or not CACHE.is_dir():
        return
    _PRUNED = True
    import time
    old = time.time() - days * 86400
    for f in CACHE.iterdir():
        try:
            if f.stat().st_mtime < old or f.suffix == ".tmp" and f.stat().st_mtime < time.time() - 3600:
                f.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------- Inventor proxies -> block references
class _Bits:
    def __init__(self, b):
        self.b, self.p = b, 0

    def bit(self):
        v = (self.b[self.p >> 3] >> (7 - (self.p & 7))) & 1
        self.p += 1
        return v

    def bits(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v

    def rd(self):
        return struct.unpack("<d", bytes(self.bits(8) for _ in range(8)))[0]

    def bd(self):
        c = self.bits(2)
        return self.rd() if c == 0 else 1.0 if c == 1 else 0.0

    def dd(self, d):
        c = self.bits(2)
        if c == 0:
            return d
        if c == 3:
            return self.rd()
        raw = bytearray(struct.pack("<d", d))
        if c == 1:
            raw[0:4] = bytes(self.bits(8) for _ in range(4))
        else:
            raw[4] = self.bits(8)
            raw[5] = self.bits(8)
            raw[0:4] = bytes(self.bits(8) for _ in range(4))
        return struct.unpack("<d", bytes(raw))[0]


def _insert_data(b):
    """AcIdBlockReference data = an INSERT's data in DWG bit coding: point, scale, rotation."""
    if not b:
        return 0.0, 0.0, 1.0, 1.0, 0.0
    r = _Bits(b)
    x, y = r.bd(), r.bd()
    r.bd()
    fl = r.bits(2)
    if fl == 3:
        sx = sy = 1.0
    elif fl == 1:
        sx, sy = 1.0, r.dd(1.0)
        r.dd(1.0)
    elif fl == 2:
        sx = sy = r.rd()
    else:
        sx = r.rd()
        sy = r.dd(sx)
        r.dd(sx)
    return x, y, sx, sy, r.bd()


def _raw_proxies(text):
    out = {}
    lines = text.split("\n")
    n = len(lines)
    i = 0
    while i < n - 1:
        if lines[i].strip() == "0" and lines[i + 1].strip() == "ACAD_PROXY_ENTITY":
            j, d = i + 2, []
            while j < n - 1 and lines[j].strip() != "0":
                d.append((lines[j].strip(), lines[j + 1].strip()))
                j += 2
            dd = dict(d)
            chunks = [v for c, v in d if c == "310"]
            try:
                data = bytes.fromhex("".join(chunks[1:])) if len(chunks) > 1 else b""
            except ValueError:
                data = b""
            if "5" in dd:
                out[dd["5"]] = {"block": dd.get("340"), "data": data}
            i = j
            continue
        i += 2
    return out


def _center_lines(data, n):
    """First n line segments (two 3D points each) of an Inventor centre mark / centre line."""
    r = _Bits(data)
    r.p = 10
    out = []
    try:
        for _ in range(n):
            a = (r.bd(), r.bd(), r.bd())
            b = (r.bd(), r.bd(), r.bd())
            if not all(math.isfinite(v) and abs(v) < 1e6 for v in a + b) or a == b:
                return []
            out.append(((a[0], a[1]), (b[0], b[1])))
    except (IndexError, struct.error):
        return []
    return out


def fix_inventor(doc, text, made=None):
    """Replace Inventor block-reference proxies (views, title block, parts list) with real INSERTs.
    made: a dict that gets each new INSERT under the handle (int) of the proxy it replaces."""
    px = _raw_proxies(text)
    names = {br.dxf.handle: br.dxf.name for br in doc.block_records}
    placed = 0
    for sp in list(doc.layouts) + list(doc.blocks):
        for e in list(sp.query("ACAD_PROXY_ENTITY")):
            info = px.get(e.dxf.handle)
            if info and info["block"] in names:
                try:
                    x, y, sx, sy, rot = _insert_data(info["data"])
                except (IndexError, struct.error):
                    x, y, sx, sy, rot = 0.0, 0.0, 1.0, 1.0, 0.0
                if all(map(math.isfinite, (x, y, sx, sy, rot))) and sx and sy:
                    new = sp.add_blockref(names[info["block"]], (x, y), dxfattribs={
                        "xscale": sx, "yscale": sy, "rotation": math.degrees(rot), "layer": e.dxf.layer})
                    if made is not None:
                        made[int(e.dxf.handle, 16)] = new
                    placed += 1
            elif info and len(info["data"]) > 40 and "center" in e.dxf.layer.lower():
                # Inventor centre mark (cross of two lines) / centre line (one line): the points lie in the data
                for a, b in _center_lines(info["data"], 2 if "mark" in e.dxf.layer.lower() else 1):
                    sp.add_line(a, b, dxfattribs={"layer": e.dxf.layer})
            sp.delete_entity(e)
    return placed


def own_views(doc, made):
    """Inventor puts all views of a sheet on top of each other in the model and shows each in its own window only: window -> its view.
    It makes the window and then its view, so the view is the next one by handle; it also has to lie where the window looks.
    When something was drawn in the model with AutoCAD, the views lie in a hidden block (*U…) instead; those come back into the model."""
    model = doc.modelspace()
    homes = {model.layout_key: None, **{r.dxf.handle: r.dxf.name for r in doc.block_records if r.dxf.name.upper().startswith("*U")}}
    views = {h: e for h, e in made.items() if e.dxf.owner in homes}
    windows = {int(v.dxf.handle, 16): v for lay in doc.layouts if not lay.is_modelspace for v in lay.query("VIEWPORT") if v.dxf.handle}
    out, last = {}, None
    for h in sorted([*views, *windows]):
        if h in windows:
            last = windows[h]
            continue
        if last is not None:
            c, p, high = last.dxf.view_center_point, views[h].dxf.insert, last.dxf.view_height
            wide = high * last.dxf.width / last.dxf.height if last.dxf.height else 0
            if abs(p.x - c.x) <= wide and abs(p.y - c.y) <= high:
                out[last] = views[h]
                if homes[views[h].dxf.owner]:
                    doc.blocks.get(homes[views[h].dxf.owner]).move_to_layout(views[h], model)
        last = None
    return out


# ---------------------------------------------------------------- symbols
# The symbols of a drawing are letters of a font a server does not have: without it 'n 220' would stand there instead of 'Ø 220'.
SYMBOLS = {"a": "∠", "b": "⊥", "c": "▱", "d": "∩", "e": "○", "f": "∥", "h": "↗", "i": "=", "j": "⊕", "k": "∩", "l": "(L)", "m": "(M)", "n": "Ø", "o": "□", "p": "(P)", "q": "℄", "r": "◎", "s": "(S)", "t": "⇗", "u": "─",
           "v": "⊔", "w": "∨", "x": "↧", "y": "▷", "z": "◿"}
MTEXT_PART = re.compile(r"\\[fF][^;]*;|\\[HWQTACcSp][^;]*;|\\.|[{}]|.", re.S)


def _gdt(name):
    return "GDT" in (name or "").upper()


def _symbols_in(text):
    """An MTEXT with the letters of a symbol font as the symbols they stand for."""
    out, on, around = [], False, []
    for part in MTEXT_PART.findall(text):
        if part[:2] in ("\\f", "\\F"):
            on = _gdt(re.split(r"[|;]", part[2:])[0])
            part = "\\fDejaVu Sans|b0|i0;" if on else part
        elif part == "{":
            around.append(on)
        elif part == "}":
            on = around.pop() if around else False
        elif on:
            part = SYMBOLS.get(part, part)
        out.append(part)
    return "".join(out)


def symbols(doc):
    styles = {s.dxf.name.lower() for s in doc.styles if _gdt(s.dxf.font) or _gdt(s.get_extended_font_data()[0])}
    for block in doc.blocks:   # the sheets and the model are blocks too
        for e in block:
            kind = e.dxftype()
            if kind == "MTEXT":
                own = str(e.dxf.get("style", "")).lower() in styles
                if own or "GDT" in e.text.upper():
                    e.text = _symbols_in("\\fGDT;" + e.text if own else e.text)
            elif kind in ("TEXT", "ATTRIB") and str(e.dxf.get("style", "")).lower() in styles:
                e.dxf.text = "".join(SYMBOLS.get(c, c) for c in e.dxf.text)
                e.dxf.style = "Standard"


# ---------------------------------------------------------------- sheets
def paper_name(w, h):
    a, b = sorted((round(w), round(h)))
    for name, (pw, ph) in PAPERS.items():
        if abs(a - pw) <= 3 and abs(b - ph) <= 3:
            return name
    return f"{round(w)}×{round(h)}"


# ---------------------------------------------------------------- drawings in model space (older AutoCAD)
# No paper-space sheet: the drawing frame is drawn in model space at the drawing's scale (an A3 frame of
# 4180 x 2950 is A3 at 1:10). The frame = the longest horizontal and vertical lines; the format is read from the
# title block (a FORMAT attribute, or 'Format' with A0…A4 by it), else worked out from the frame and usual scales.
SCALES = (1, 2, 5, 10, 20, 50, 2.5, 4, 15, 25, 100, 0.5, 0.2)
MARGIN = 5.0          # mm the printer can't reach: the frame is fitted inside
TEXT_MM = 2.5         # usual text height on paper (dimensions): decides between alike formats


def _flat(entities, depth=0):
    for e in entities:
        if e.dxftype() == "INSERT" and depth < 3:
            try:
                yield from _flat(list(e.virtual_entities()), depth + 1)
            except Exception:  # noqa – a broken block must not stop the sheet
                continue
        else:
            yield e


def _segments(entities):
    out = []
    for e in entities:
        t = e.dxftype()
        try:
            if t == "LINE":
                out.append((e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y))
            elif t in ("LWPOLYLINE", "POLYLINE"):
                pts = ([(p[0], p[1]) for p in e.get_points("xy")] if t == "LWPOLYLINE"
                       else [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices])
                if (e.closed if t == "LWPOLYLINE" else e.is_closed) and pts:
                    pts.append(pts[0])
                out += [(a[0], a[1], b[0], b[1]) for a, b in zip(pts, pts[1:])]
        except Exception:  # noqa
            continue
    return out


def model_frame(segs):
    """(x0, y0, x1, y1) of the drawing frame: the box of the longest horizontal and vertical lines, or None."""
    tol = 1e-6
    hs = [s for s in segs if abs(s[1] - s[3]) < tol and abs(s[0] - s[2]) > tol]
    vs = [s for s in segs if abs(s[0] - s[2]) < tol and abs(s[1] - s[3]) > tol]
    if not hs or not vs:
        return None
    lh = max(abs(s[0] - s[2]) for s in hs)
    lv = max(abs(s[1] - s[3]) for s in vs)
    bh = [s for s in hs if abs(s[0] - s[2]) >= 0.9 * lh]
    bv = [s for s in vs if abs(s[1] - s[3]) >= 0.9 * lv]
    if len(bh) < 2 or len(bv) < 2:
        return None
    xs = [x for s in bh for x in (s[0], s[2])] + [s[0] for s in bv]
    ys = [s[1] for s in bh] + [y for s in bv for y in (s[1], s[3])]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    w, h = x1 - x0, y1 - y0
    if not w or not h or not 1.36 <= max(w, h) / min(w, h) <= 1.47:   # not a sheet (A formats are 1 : 1.414)
        return None
    return x0, y0, x1, y1


def model_format(entities, frame):
    """(format, scale) from the title block: a FORMAT attribute or the text 'Format' with A0…A4 by it, and the
    scale written by 'Merilo' (1:5 -> 5). Either can be None."""
    x0, y0, x1, y1 = frame
    inside = lambda p: x0 - 1 <= p.x <= x1 + 1 and y0 - 1 <= p.y <= y1 + 1
    rx = re.compile(r"^\s*(A[0-4])\s*$", re.I)
    texts = []
    for e in entities:
        t = e.dxftype()
        try:
            if t == "INSERT":
                for a in e.attribs:
                    m = rx.match(a.dxf.text or "")
                    if m and ("FORMAT" in (a.dxf.tag or "").upper() or "SIZE" in (a.dxf.tag or "").upper()) and inside(a.dxf.insert):
                        return m.group(1).upper(), None
            elif t in ("TEXT", "ATTRIB", "MTEXT"):
                txt = e.plain_text() if t == "MTEXT" else e.dxf.text
                if inside(e.dxf.insert):
                    texts.append((str(txt or ""), e.dxf.insert, e.dxf.get("height", 2.5) or 2.5))
        except Exception:  # noqa
            continue
    fmt = _beside(texts, r"^\s*(FORMAT|FORMATO|BLATTGR(Ö|OE)SSE|SIZE|PAPER)\b", rx)
    scale = _beside(texts, r"^\s*(MERILO|SCALE|MA(SS|ß)STAB)\b", re.compile(r"^\s*(\d+(?:[.,]\d+)?\s*:\s*\d+(?:[.,]\d+)?)\s*$"))
    sc = None
    if scale:
        a, b = (float(v.replace(",", ".")) for v in scale.split(":"))
        sc = b / a if a and b else None
    return (fmt.upper() if fmt else None), sc


def _beside(texts, label, value_rx):
    """The value written right of a label or just under it ('Format' A3, 'Merilo:' 1:5) -> its text or None."""
    for lab, p, h in texts:
        if re.match(label, lab, re.I):
            m = value_rx.match(lab.split(":", 1)[1]) if ":" in lab and value_rx.match(lab.split(":", 1)[1]) else None
            if m:
                return m.group(1)
            near = [(abs(q.x - p.x) + abs(q.y - p.y), value_rx.match(t).group(1)) for t, q, _ in texts
                    if value_rx.match(t) and -2 * h <= q.x - p.x <= 40 * h and -6 * h <= q.y - p.y <= 2 * h]
            if near:
                return min(near)[1]
    return None


def model_scale(w, h, fmt=None, text_h=None, scale=None):
    """(paper, scale) for a frame w x h: with the format known the scale is what makes it fit, else the format
    and a usual scale that give the frame's size (the frame is the paper or a little smaller). A formats are alike
    (A1 at 1:10 = A3 at 1:20): then the text decides – on paper it is usually about 3 mm high."""
    a, b = sorted((w, h))
    if fmt in PAPERS:
        pa, pb = PAPERS[fmt]
        return fmt, float(max(a / pa, b / pb))
    fit = lambda name, sc: PAPERS[name][0] * 0.96 <= a / sc <= PAPERS[name][0] * 1.005 and PAPERS[name][1] * 0.96 <= b / sc <= PAPERS[name][1] * 1.005
    if scale:
        got = [n for n in PAPERS if fit(n, scale)]
        if got:
            return got[0], float(scale)
    # a frame drawn smaller than the paper (2:1) is rare: guessed only at 1:1 or larger scales
    fits = [(name, sc) for sc in SCALES if sc >= 1 for name in PAPERS if fit(name, sc)]
    if not fits:
        return None, None
    if text_h and len(fits) > 1:
        return min(fits, key=lambda f: abs(math.log(text_h / f[1] / TEXT_MM)))
    return fits[0]


def model_sheet(doc):
    """The model-space drawing as one sheet: {"name", "paper", "w", "h", "frame", "scale"} or None."""
    msp = doc.modelspace()
    ents = list(_flat(msp))
    fr = model_frame(_segments(ents))
    if not fr:
        return None
    w, h = fr[2] - fr[0], fr[3] - fr[1]
    fmt, written = model_format(list(msp) + [e for e in ents if e.dxftype() in ("TEXT", "MTEXT")], fr)
    hs = []
    for e in ents:
        try:
            if e.dxftype() == "TEXT":
                hs.append(float(e.dxf.get("height", 0) or 0))
            elif e.dxftype() == "MTEXT":
                hs.append(float(e.dxf.get("char_height", 0) or 0))
        except Exception:  # noqa
            continue
    hs = sorted(v for v in hs if v > 0)
    paper, sc = model_scale(w, h, fmt, hs[len(hs) // 2] if hs else None, written)
    if not paper:
        return None
    pa, pb = PAPERS[paper]
    pw, ph = (pb, pa) if w > h else (pa, pb)
    near = min(SCALES, key=lambda v: abs(v - sc) / v)    # the frame is a little smaller than the paper: 1:4.98 is 1:5
    if abs(near - sc) / near <= 0.03:
        sc = near
    nice = f"1:{sc:g}" if sc >= 1 else f"{1 / sc:g}:1"
    return {"name": "Model", "paper": paper, "w": float(pw), "h": float(ph), "frame": [round(float(v), 3) for v in fr],
            "scale": nice, "format_from": "risba" if fmt else "merilo" if written and sc == written else "okvir"}


def sheets(path, render=True):
    """-> [{"name": layout, "paper": "A3", "w": 420, "h": 297, "svg": "<svg …>"}] for every sheet (paper-space layout)."""
    try:
        import ezdxf
        from ezdxf.addons.drawing import Frontend as _Frontend, RenderContext, config, layout
        from ezdxf.addons.drawing import svg as dsvg
        from ezdxf.math import BoundingBox2d
    except ImportError:
        raise ValueError("Za tiskanje risb namesti paket ezdxf na strežniku (py -3 -m pip install ezdxf).")
    class Frontend(_Frontend):     # one broken entity (a spline with wrong knots …) must not lose the sheet
        def draw_entity(self, entity, properties):
            try:
                super().draw_entity(entity, properties)
            except Exception:  # noqa
                pass

        def draw_viewport(self, vp):   # only its own Inventor view: the others lie in the same place of the model
            hide = [e for w, e in own.items() if w is not vp and not e.dxf.get("invisible", 0)] if vp in own else []
            for e in hide:
                e.dxf.invisible = 1
            try:
                super().draw_viewport(vp)
            finally:
                for e in hide:
                    e.dxf.discard("invisible")

    dxf = to_dxf(path)
    doc = ezdxf.readfile(str(dxf))
    text = Path(dxf).read_bytes().decode("latin-1").replace("\r\n", "\n")   # only handles and hex are needed
    made = {}
    inventor = fix_inventor(doc, text, made) > 0
    own = own_views(doc, made)
    if "GDT" in text.upper():
        symbols(doc)
    out = []
    for lay in (doc.layout(n) for n in doc.layouts.names_in_taborder()):   # in the order of the tabs, as in the CAD program
        if lay.is_modelspace:
            continue
        L = lay.dxf_layout.dxf
        w, h = L.paper_width or 0, L.paper_height or 0
        if L.plot_rotation in (1, 3):
            w, h = h, w
        if not w or not h or not len(lay):
            continue
        sh = {"name": lay.name, "paper": paper_name(w, h), "w": round(w, 1), "h": round(h, 1), "inventor": inventor}
        if render:
            with _LOCK:   # ezdxf drawing is not meant to run in parallel threads
                ctx = RenderContext(doc)
                be = dsvg.SVGBackend()
                cfg = config.Configuration(color_policy=config.ColorPolicy.BLACK,
                                           background_policy=config.BackgroundPolicy.WHITE)
                Frontend(ctx, be, config=cfg).draw_layout(lay)
                page = layout.Page(w, h, layout.Units.mm, margins=layout.Margins.all(0))
                box = BoundingBox2d([(0, 0), (w, h)])
                sh["svg"] = be.get_string(page, settings=layout.Settings(fit_page=False, scale=1), render_box=box)
        out.append(sh)
    if not out:
        # no paper-space sheet: an older drawing made in model space with its frame (AutoCAD R14 …)
        sh = model_sheet(doc)
        if sh:
            sh["inventor"] = inventor
            if render:
                with _LOCK:
                    ctx = RenderContext(doc)
                    be = dsvg.SVGBackend()
                    cfg = config.Configuration(color_policy=config.ColorPolicy.BLACK,
                                               background_policy=config.BackgroundPolicy.WHITE)
                    Frontend(ctx, be, config=cfg).draw_layout(doc.modelspace())
                    x0, y0, x1, y1 = sh["frame"]
                    page = layout.Page(sh["w"], sh["h"], layout.Units.mm, margins=layout.Margins.all(MARGIN))
                    sh["svg"] = be.get_string(page, settings=layout.Settings(fit_page=True),
                                              render_box=BoundingBox2d([(x0, y0), (x1, y1)]))
            out.append(sh)
    return out


def sheets_cached(path):
    """Rendered sheets, kept next to the converted DXF so a second print is instant."""
    import json
    CACHE.mkdir(parents=True, exist_ok=True)
    _prune()
    f = CACHE / (_cache_key(path) + f".v{RENDER_VERSION}.json")
    if f.exists():
        try:
            res = json.loads(f.read_text(encoding="utf-8"))
            os.utime(f)          # still in use: keep it
            return res
        except (ValueError, OSError):
            pass
    res = sheets(path)
    _write(f, json.dumps(res).encode("utf-8"))
    # the converted DXF (~10 MB) is not needed any more once the sheets are drawn
    dxf = CACHE / (_cache_key(path) + ".dxf")
    if Path(path).suffix.lower() == ".dwg" and dxf.exists():
        try:
            dxf.unlink()
        except OSError:
            pass
    return res
