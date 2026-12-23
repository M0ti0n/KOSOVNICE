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


def fix_inventor(doc, text):
    """Replace Inventor block-reference proxies (views, title block, parts list) with real INSERTs."""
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
                    sp.add_blockref(names[info["block"]], (x, y), dxfattribs={
                        "xscale": sx, "yscale": sy, "rotation": math.degrees(rot), "layer": e.dxf.layer})
                    placed += 1
            elif info and len(info["data"]) > 40 and "center" in e.dxf.layer.lower():
                # Inventor centre mark (cross of two lines) / centre line (one line): the points lie in the data
                for a, b in _center_lines(info["data"], 2 if "mark" in e.dxf.layer.lower() else 1):
                    sp.add_line(a, b, dxfattribs={"layer": e.dxf.layer})
            sp.delete_entity(e)
    return placed


# ---------------------------------------------------------------- sheets
def paper_name(w, h):
    a, b = sorted((round(w), round(h)))
    for name, (pw, ph) in PAPERS.items():
        if abs(a - pw) <= 3 and abs(b - ph) <= 3:
            return name
    return f"{round(w)}×{round(h)}"


def sheets(path, render=True):
    """-> [{"name": layout, "paper": "A3", "w": 420, "h": 297, "svg": "<svg …>"}] for every sheet (paper-space layout)."""
    try:
        import ezdxf
        from ezdxf.addons.drawing import Frontend, RenderContext, config, layout
        from ezdxf.addons.drawing import svg as dsvg
        from ezdxf.math import BoundingBox2d
    except ImportError:
        raise ValueError("Za tiskanje risb namesti paket ezdxf na strežniku (py -3 -m pip install ezdxf).")
    dxf = to_dxf(path)
    doc = ezdxf.readfile(str(dxf))
    text = Path(dxf).read_bytes().decode("latin-1").replace("\r\n", "\n")   # only handles and hex are needed
    inventor = fix_inventor(doc, text) > 0
    out = []
    for lay in doc.layouts:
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
    return out


def sheets_cached(path):
    """Rendered sheets, kept next to the converted DXF so a second print is instant."""
    import json
    CACHE.mkdir(parents=True, exist_ok=True)
    _prune()
    f = CACHE / (_cache_key(path) + ".json")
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
