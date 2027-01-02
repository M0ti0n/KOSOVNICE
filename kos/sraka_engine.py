# SRAKA engine – a copy of engine/convert.py from github.com/M0ti0n/SRAKA (commit ada39ae, SRAKA 0.2.3, AGPL-3.0).
# Kosovnice uses it to read the parts list of a drawing a second way (kos/imports.py: drawing_ways). Do not edit
# here: change it in SRAKA and copy the file over again (tools/test/sraka_test.py checks that it still works).
"""DWG (also from Inventor) -> plain DXF. The part of SRAKA that converts; it knows nothing of the window.

    convert.py --to <folder> [--real-size separate|same|none] [--json] <drawing.dwg | folder> ...

For every drawing, in the folder that was named:
    <name>.dxf       the sheet as it looks on paper [mm on paper], several sheets side by side
    <name>_1-1.dxf   from Inventor: every view in real size [mm], side by side, with its name on the layer VIEW_NAME
                     from any other program: the model in real size
A drawing that is only in the model, without a sheet, gives one file, <name>.dxf, in real size.
With --real-size same, what would be in the second file lies in the first one, to the right of the sheet; with none (or --no-1-1) it is not made.
A second file from an earlier run then stays as it is.
Both hold only lines, arcs, circles, ellipses, splines, texts and hatches in the model: no blocks, windows or Inventor objects.
The DWG is only read. It is opened with cadcraft-cli (CADCraft, MIT / Apache-2.0).

With --json every drawing gives one line of JSON on the output: see result() and Problem for what is in it.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import ezdxf
from ezdxf import bbox, recover
from ezdxf.addons.importer import Importer
from ezdxf.math import Matrix44

HERE = Path(__file__).resolve().parent
MADE_BY = "SRAKA"   # the name of the property in a DXF that says which drawing it was made from


class Problem(Exception):
    """Why a drawing could not be converted. `why` is for the window, which has its own words for it:
    missing, not_dwg, read, no_cadcraft, open, empty, result, folder, locked, write."""

    def __init__(self, why, text):
        super().__init__(text)
        self.why = why


# ---------------------------------------------------------------- DWG -> DXF
def cadcraft():
    name = "cadcraft-cli.exe" if os.name == "nt" else "cadcraft-cli"
    places = [HERE / "cadcraft" / name, HERE / name, *(Path(os.environ[v], *p) / name for v, p in (("ProgramFiles", ("ArtCraft", "CADCraft")), ("LOCALAPPDATA", ("Programs", "CADCraft")), ("LOCALAPPDATA", ("ArtCraft", "CADCraft"))) if v in os.environ)]
    exe = os.environ.get("CADCRAFT_CLI") or next((str(p) for p in places if p.exists()), None) or shutil.which(name)
    if not exe:
        raise Problem("no_cadcraft", f"{name} was not found. Install CADCraft, or put {name} into the folder {HERE}")
    return exe


def to_dxf(src, out):
    try:
        r = subprocess.run([cadcraft(), "convert", str(src), str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    except subprocess.TimeoutExpired:
        raise Problem("open", "CADCraft did not finish in 10 minutes") from None
    if r.returncode or not out.exists():
        raise Problem("open", "CADCraft could not open it: " + (r.stderr.strip().splitlines() or ["no reason given"])[-1])
    return [x.split(": ", 1)[-1] for x in r.stderr.splitlines() if "couldn't be read" in x]


# ---------------------------------------------------------------- Inventor's own objects
class Bits:
    """Numbers as DWG packs them."""

    def __init__(self, b, p=0):
        self.b, self.p = b, p

    def bits(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | ((self.b[self.p >> 3] >> (7 - (self.p & 7))) & 1)
            self.p += 1
        return v

    def bl(self, most):
        c = self.bits(2)
        v = int.from_bytes(bytes(self.bits(8) for _ in range(4)), "little") if c == 0 else self.bits(8) if c == 1 else 0
        if c == 3 or v > most:
            raise ValueError
        return v

    def bd(self):
        c = self.bits(2)
        return struct.unpack("<d", bytes(self.bits(8) for _ in range(8)))[0] if c == 0 else 1.0 if c == 1 else 0.0


def center_lines(data):
    """The lines and arcs of an Inventor center mark or center line. It holds them twice, first whole and then in dashes as they are shown:
    number of lines, from-to of each; a list that was always empty; number of arcs, of each center, axis, radius, start and angle.
    None when it is not understood; an empty mark is an empty list."""
    r, groups = Bits(data), []
    point = lambda: (r.bd(), r.bd(), r.bd())
    try:
        for _ in (1, 2):
            lines = [(point(), point()) for _ in range(r.bl(5000))]
            if r.bl(5000):
                return None
            arcs = []
            for _ in range(r.bl(5000)):
                c, axis, radius, start, angle = point(), point(), r.bd(), point(), r.bd()
                a = math.degrees(math.atan2(start[1], start[0]))
                turn = min(360.0, math.degrees(abs(angle)))
                arcs.append((c, radius, a - turn, a) if (axis[2] < 0) == (angle > 0) else (c, radius, a, a + turn))
            groups.append((lines, arcs))
    except (IndexError, struct.error, ValueError):
        return None
    lines, arcs = groups[1] if any(groups[1]) else groups[0]
    if not all(math.isfinite(v) and abs(v) < 1e7 for v in [v for a, b in lines for v in a + b] + [v for c, *rest in arcs for v in (*c, *rest)]):
        return None
    return [("LINE", a, b) for a, b in lines if math.dist(a, b) > 1e-6] + [("ARC", *a) for a in arcs if a[1] > 1e-6]


def plain_names(src, dst):
    """Views are blocks under Inventor's own name: INSERT instead. Returns their handles, and the data of center marks by handle."""
    text = src.read_bytes().decode("utf-8", "surrogateescape").replace("\r\n", "\n").split("\n")
    out, views, marks, i, n = [], set(), {}, 0, len(text) - 1
    while i < n:
        kind = text[i + 1].strip() if text[i].strip() == "0" else ""
        if kind not in ("ACDBVIEWREPBLOCKREFERENCE", "ACAD_PROXY_ENTITY"):
            out += text[i:i + 2]
            i += 2
            continue
        j, part = i + 2, []
        while j < n and text[j].strip() != "0":
            part.append((text[j].strip(), text[j + 1]))
            j += 2
        handle = next((v.strip() for c, v in part if c == "5"), "")
        if kind == "ACAD_PROXY_ENTITY":
            packed = [v.strip() for c, v in part if c == "310"][1:]
            try:
                marks[handle] = bytes.fromhex("".join(packed))
            except ValueError:
                pass
            out += text[i:j]
        else:
            views.add(int(handle, 16))
            out += ["  0", "INSERT"]
            for c, v in part:
                if c == "100" and v.strip() == "AcDbViewRepBlockReference":
                    break
                if c not in ("160", "310"):
                    out += [c, v]
        i = j
    out += text[i:]
    dst.write_bytes("\n".join(out).encode("utf-8", "surrogateescape"))
    return views, marks


def draw_marks(doc, marks):
    lost = 0
    for space in [*doc.layouts, *doc.blocks]:
        for e in list(space.query("ACAD_PROXY_ENTITY")):
            layer = e.dxf.get("layer", "0")
            made, look = center_lines(marks.get(e.dxf.handle, b"")), {"layer": layer, "linetype": "CONTINUOUS"}   # the dashes are drawn as such
            for kind, a, *b in made or ():
                if kind == "LINE":
                    space.add_line(a, b[0], dxfattribs=look)
                elif b[2] - b[1] >= 359.999:
                    space.add_circle(a, b[0], dxfattribs=look)
                else:
                    space.add_arc(a, *b, dxfattribs=look)
            lost += made is None
            space.delete_entity(e)
    return lost


def own_views(doc, handles):
    """All views of a sheet lie on top of each other in the model, and each is shown in its own window only: window -> its view.
    Inventor makes the window and then its view, so the view is the next one by handle; it also has to lie where the window looks.
    When something was drawn in the model with AutoCAD, the views lie in a hidden block (*U...) instead."""
    homes = {doc.modelspace().layout_key, *(r.dxf.handle for r in doc.block_records if r.dxf.name.upper().startswith("*U"))}
    views = {h: e for h in handles if (e := doc.entitydb.get(f"{h:X}")) is not None and e.dxftype() == "INSERT" and e.dxf.owner in homes}
    windows = {int(v.dxf.handle, 16): v for lay in doc.layouts if not lay.is_modelspace for v in lay.query("VIEWPORT")}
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
        last = None
    return out


# ---------------------------------------------------------------- views drawn with a piece left out
SAYS = re.compile(r"^(?:.*=\s*)?[~Ø□]?\s*(\d+(?:[.,]\d+)?)$")


def said(doc, lay):
    """The dimensions of the sheet: from, to and the size they say. Inventor writes each as a block: a text, lines and two arrowheads."""
    out = []
    for e in lay.query("INSERT"):
        block, texts, tips = doc.blocks.get(e.dxf.name), [], []
        for x in block or ():
            if x.dxftype() == "MTEXT":
                texts.append(" ".join(x.plain_text().split()))
            elif x.dxftype() == "HATCH" and len(x.paths) == 1:
                path = x.paths[0]
                p = [v[:2] for v in path.vertices] if hasattr(path, "vertices") else [tuple(d.start)[:2] for d in path.edges if hasattr(d, "start")]
                p = list(dict.fromkeys((round(a, 6), round(b, 6)) for a, b in p))
                if len(p) == 3:   # an arrowhead: its point is opposite its short side
                    i = min(range(3), key=lambda i: math.dist(p[(i + 1) % 3], p[(i + 2) % 3]))
                    tips.append((p[i], [(p[(i + 1) % 3][n] + p[(i + 2) % 3][n]) / 2 for n in (0, 1)]))
        size = [float(m[1].replace(",", ".")) for m in map(SAYS.match, texts) if m]
        if any(t.endswith("=") for t in texts):   # 3 x 230 = 690, in pieces
            size = size and [max(size)]
        elif any(re.search(r"\d", t) for t in texts if not SAYS.match(t)):
            continue
        if len(size) != 1 or not size[0] or len(tips) != 2:
            continue
        (a, a0), (b, b0) = tips
        d = math.dist(a, b)
        if d < 1 or any(abs((b[0] - a[0]) * (q[1] - p[1]) - (b[1] - a[1]) * (q[0] - p[0])) > 0.02 * d * (math.dist(p, q) or 1) for p, q in tips):
            continue
        m = e.matrix44()
        out.append((m.transform((*a, 0)), m.transform((*b, 0)), size[0]))
    return out


def break_marks(doc, view):
    """Where a piece is left out, Inventor draws the same line twice beside each other: straight, a zigzag in the middle, straight again."""
    seen = []
    for e in doc.blocks.get(view.dxf.name, ()):
        if e.dxftype() == "INSERT":
            if break_marks(doc, e):
                return True
        elif e.dxftype() == "LWPOLYLINE" and len(e) == 6 and not e.closed:
            p = [(float(q[0]), float(q[1])) for q in e]
            size = math.dist(p[0], p[5])
            off = [abs((p[5][0] - p[0][0]) * (q[1] - p[0][1]) - (p[5][1] - p[0][1]) * (q[0] - p[0][0])) / (size or 1) for q in p]
            if size > 0 and max(off[1], off[4]) < size * 1e-4 and min(off[2], off[3]) > size * 1e-3:
                shape = [(q[0] - p[0][0], q[1] - p[0][1]) for q in p]
                if any(all(math.dist(a, b) < size * 1e-3 for a, b in zip(shape, s)) for s in seen):
                    return True
                seen.append(shape)
    return False


def broken(windows, dims):
    out = []
    for a, b, size in dims:
        x, y, r = (a.x + b.x) / 2, (a.y + b.y) / 2, (b - a).magnitude / size
        gap = lambda v: math.hypot(max(0, abs(x - v.dxf.center.x) - v.dxf.width / 2), max(0, abs(y - v.dxf.center.y) - v.dxf.height / 2))
        near = sorted((v for v in windows if gap(v) < 60), key=gap)[:4]
        fits = lambda v: abs(r / scale(v) - 1) < 0.012 or abs(r - scale(v)) * size < 0.1
        if near and r < scale(near[0]) and not any(map(fits, near)) and near[0] not in out:
            out.append(near[0])
    return out


# ---------------------------------------------------------------- symbols
# Diameter, square, ... are letters of Inventor's symbol font: without it 'n 220' stands there instead of 'Ø 220'.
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
            part = "\\fArial|b0|i0;" if on else part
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


# ---------------------------------------------------------------- everything into plain lines
SKIP = {"VIEWPORT", "OLE2FRAME", "ATTDEF", "WIPEOUT", "ACAD_PROXY_ENTITY"}
HARMLESS = {"WIPEOUT"}   # it only covers what is behind it


def scale(v):
    return v.dxf.height / v.dxf.view_height if v.dxf.view_height else 0


def tidy(doc):
    """A drawing that is not from Inventor: a block on a frozen layer is not seen, whatever the layers in it are."""
    frozen = {l.dxf.name.lower() for l in doc.layers if l.is_frozen()}
    for block in doc.blocks if frozen else ():
        for e in list(block.query("INSERT")):
            if e.dxf.get("layer", "0").lower() in frozen:
                block.delete_entity(e)


def flat(e, lost, layer=None, color=None, depth=0):
    """The entity itself, or what a block holds, down to the last one. Layer 0 and color BYBLOCK come from the block."""
    kind = e.dxftype()
    if e.dxf.get("invisible", 0):   # not seen in the drawing either
        return
    if kind in SKIP or depth > 12:
        if kind not in ("VIEWPORT", "ATTDEF"):
            lost[kind] += 1
        return
    lay = layer if layer and e.dxf.get("layer", "0") == "0" else e.dxf.get("layer", "0")
    col = color if color is not None and e.dxf.get("color", 256) == 0 else e.dxf.get("color", 256)
    if kind in ("INSERT", "DIMENSION", "ARC_DIMENSION", "LEADER", "MULTILEADER"):
        try:
            if kind == "INSERT" and (b := e.block()) is not None and b.block.is_xref and not len(b):
                lost["XREF"] += 1   # it lies in another file
                return
            if kind == "INSERT" and e.mcount > 1:
                for x in e.multi_insert():
                    yield from flat(x, lost, layer, color, depth + 1)
                return
            for x in e.virtual_entities():
                yield from flat(x, lost, lay, col, depth + 1)
            for a in e.attribs if kind == "INSERT" else ():
                if not a.is_invisible:
                    yield from flat(a.virtual_mtext_entity() if a.has_embedded_mtext_entity else text_of(a), lost, lay, col, depth + 1)
        except (ezdxf.DXFError, AttributeError, TypeError, ValueError, ZeroDivisionError):
            lost[kind] += 1
        return
    c = e.copy() if not e.is_virtual else e
    c.dxf.layer, c.dxf.color = lay, col
    yield c


def text_of(a):
    from ezdxf.entities import Text
    keep = {k: v for k, v in a.dxfattribs().items() if k in ("text", "insert", "align_point", "height", "rotation", "width", "oblique", "style", "halign", "layer", "color")}
    return Text.new(dxfattribs=keep, doc=a.doc)


def box(e, cache):
    b = bbox.extents([e], fast=True, cache=cache)
    return (b.extmin.x, b.extmin.y, b.extmax.x, b.extmax.y) if b.has_data else None


def cut(e, w):
    """A line cut at the edge of the window (x0, y0, x1, y1), or None when all of it is outside."""
    a, b, t0, t1 = e.dxf.start, e.dxf.end, 0.0, 1.0
    for p, d, lo, hi in ((a.x, b.x - a.x, w[0], w[2]), (a.y, b.y - a.y, w[1], w[3])):
        if abs(d) < 1e-12:
            if not lo <= p <= hi:
                return None
            continue
        u, v = sorted(((lo - p) / d, (hi - p) / d))
        t0, t1 = max(t0, u), min(t1, v)
    if t0 >= t1:
        return None
    e.dxf.start, e.dxf.end = a.lerp(b, t0), a.lerp(b, t1)
    return e


def moved(ents, m, lost):
    for e in ents:
        try:
            e.transform(m)
            yield e
        except (ezdxf.DXFError, NotImplementedError, AttributeError, ValueError, ZeroDivisionError):
            lost[e.dxftype()] += 1


def window(v, ents, lost):
    """What a window of the sheet shows, on the sheet."""
    s, c, at = scale(v), v.dxf.view_center_point, v.dxf.center
    tw = v.dxf.get("view_twist_angle", 0)
    m = Matrix44.translate(-c.x, -c.y, 0) @ Matrix44.z_rotate(math.radians(tw)) @ Matrix44.scale(s, s, s) @ Matrix44.translate(at.x, at.y, 0)
    e0 = 0.01
    w = (at.x - v.dxf.width / 2 - e0, at.y - v.dxf.height / 2 - e0, at.x + v.dxf.width / 2 + e0, at.y + v.dxf.height / 2 + e0)
    cache = bbox.Cache()
    for e in moved(ents, m, lost):
        b = box(e, cache)
        if b and (b[2] < w[0] or b[0] > w[2] or b[3] < w[1] or b[1] > w[3]):
            continue
        if b and e.dxftype() == "LINE" and (b[0] < w[0] or b[2] > w[2] or b[1] < w[1] or b[3] > w[3]):
            if cut(e, w) is None:
                continue
        yield e


def sheet(doc, lay, own, lost, aside):
    out = [x for e in lay for x in flat(e, lost)]
    model = None
    d = lay.dxf_layout.dxf
    w, h = (d.get("paper_height", 0), d.get("paper_width", 0)) if d.get("plot_rotation", 0) in (1, 3) else (d.get("paper_width", 0), d.get("paper_height", 0))
    for v in lay.query("VIEWPORT"):
        if v.dxf.get("id", 0) == 1 or v.dxf.get("status", 0) == 0 or scale(v) <= 0:
            continue
        at = v.dxf.center
        if w and h and (at.x + v.dxf.width / 2 < 0 or at.x - v.dxf.width / 2 > w or at.y + v.dxf.height / 2 < 0 or at.y - v.dxf.height / 2 > h):
            aside.append(v)   # put beside the paper: it is not printed either
            continue
        if v in own:
            src = [own[v]]
        else:
            mine = set(own.values())
            src = model = model if model is not None else [e for e in doc.modelspace() if e not in mine]
        off = {n.lower() for n in v.frozen_layers}
        out += window(v, [x for e in src for x in flat(e, lost) if x.dxf.layer.lower() not in off], lost)
    return out


# ---------------------------------------------------------------- the plain DXF
def write(doc, ents, dst, lost, key, helpers):
    new = ezdxf.new("R2010", setup=False)
    new.units = ezdxf.units.MM
    new.header["$MEASUREMENT"] = 1
    new.header.custom_vars.append(MADE_BY, key)
    new.header["$LTSCALE"] = doc.header.get("$LTSCALE", 1)
    msp, imp = new.modelspace(), Importer(doc, new)
    imp.import_tables(("linetypes", "layers", "styles"))
    for n in [l.dxf.name for l in new.layers if l.dxf.name.startswith("*")]:   # a name that other programs refuse
        new.layers.remove(n)
    for l in new.layers:
        l.unlock()
        if helpers:   # layers that are off or frozen in Inventor's file only hide its helpers
            l.on(), l.thaw()
    for e in ents:
        if e.dxf.layer.startswith("*"):
            e.dxf.layer = "0"
        for k in ("material_handle", "visualstyle_handle", "plotstyle_handle", "owner", "handle", "paperspace"):
            e.dxf.discard(k)
        e.extension_dict = None   # not discard_extension_dict(): copies of one object share what is in it, and it can be thrown away only once
        e.discard_xdata("ACAD") if e.has_xdata("ACAD") else None
        e.reactors = None
        try:
            c = e.copy()
            c.doc = new
            if c.dxftype() == "HATCH":
                for p in c.paths:
                    p.source_boundary_objects = []
                c.dxf.associative = 0
            new.entitydb.add(c)
            msp.add_entity(c)
        except (ezdxf.DXFError, TypeError):
            lost[e.dxftype()] += 1
    a = new.audit()
    if a.has_errors:
        raise Problem("result", f"the result has {len(a.errors)} errors: {a.errors[0].message}")
    b = bbox.extents(msp, fast=True)
    if not b.has_data:
        raise Problem("empty", "the drawing is empty")
    new.header["$EXTMIN"], new.header["$EXTMAX"] = b.extmin, b.extmax
    new.set_modelspace_vport(height=max(b.size.y, b.size.x * 0.6) * 1.05, center=(b.center.x, b.center.y))
    new.saveas(dst)
    return len(msp), b.size


def beside(groups, lost, wide=None):
    """Groups of entities beside each other, in rows no wider than `wide`. A group: its name, its box (or None) and its entities."""
    from ezdxf.entities import MText
    out, x, y, high = [], 0.0, 0.0, 0.0
    for name, b, ents in groups:
        if b is None:
            e = bbox.extents(ents, fast=True)
            if not e.has_data:
                continue
            b = (e.extmin.x, e.extmin.y, e.extmax.x, e.extmax.y)
        w, h = b[2] - b[0], b[3] - b[1]
        gap, tall = max(30.0, w * 0.05), min(60.0, max(8.0, max(w, h) * 0.03)) if name else 0.0
        room = max(w, len(name) * tall * 0.75)   # the name of a small view is longer than the view
        if wide and x and x + room > wide:
            x, y, high = 0.0, y - high, 0.0
        if name:
            out.append(MText.new(dxfattribs={"layer": "VIEW_NAME", "insert": (x, y - h - tall * 0.8), "char_height": tall}))
            out[-1].text = name
        out += moved(ents, Matrix44.translate(x - b[0], y - b[3], 0), lost)
        x, high = x + room + gap, max(high, h + tall * 3 + 50)
    return out


def to_the_right(first, second, title, lost):
    """`second` to the right of `first`, with a title: one is on paper and the other in real size, and nobody should measure in the wrong one."""
    from ezdxf.entities import MText
    a, b = bbox.extents(first, fast=True), bbox.extents(second, fast=True)
    x, tall = a.extmax.x + max(100.0, a.size.x * 0.25) - b.extmin.x, min(100.0, max(10.0, max(b.size.x, b.size.y) * 0.02))
    t = MText.new(dxfattribs={"layer": "VIEW_NAME", "insert": (x + b.extmin.x, a.extmax.y + tall * 2), "char_height": tall})
    t.text = title
    return [t, *moved(second, Matrix44.translate(x, a.extmax.y - b.extmax.y, 0), lost)]


def name_of(doc, view):
    """The part a view shows: Inventor names its block '<file>_<sheet>_VIEW15'."""
    names = [e.dxf.name for e in doc.blocks.get(view.dxf.name, ()) if e.dxftype() == "INSERT"]
    return (names or [view.dxf.name])[0]


# ---------------------------------------------------------------- where the results go
def key_of(src):
    """Says which drawing a DXF was made from, without writing its path into the DXF."""
    return hashlib.sha256(os.path.normcase(os.path.realpath(src)).encode("utf-8", "surrogatepass")).hexdigest()[:16]


def made_from(dxf):
    """The key in a DXF that this program made; None for every other file."""
    try:
        with open(dxf, "rb") as f:
            lines = [x.strip() for x in f.read(400_000).splitlines()]
    except OSError:
        return None
    for i, x in enumerate(lines[:-2]):
        if x == b"$CUSTOMPROPERTYTAG" and lines[i + 2] == MADE_BY.encode():
            return lines[i + 6].decode("ascii", "replace") if len(lines) > i + 6 else None
        if x == b"ENDSEC":
            break
    return None


def names(folder, stem, key, two=True):
    """Two free names for the results. The results of the same drawing are replaced; any other file stays, and the new one gets a number."""
    n = 1
    while True:
        base = stem if n == 1 else f"{stem} ({n})"
        both = folder / f"{base}.dxf", folder / f"{base}_1-1.dxf"
        if all(not p.exists() or made_from(p) == key for p in both[:2 if two else 1]):
            return both
        n += 1


def put(src, dst):
    """Copies a finished result to its place, so that there is never half a file under its name."""
    part = dst.with_name(dst.name + ".part")
    try:
        shutil.copyfile(src, part)
        os.replace(part, dst)
    except OSError as e:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        if dst.exists():
            raise Problem("locked", f"{dst.name} cannot be replaced; it may be open in another program") from e
        raise Problem("write", f"{dst.name} cannot be written: {e.strerror or e}") from e


# ---------------------------------------------------------------- one drawing
def convert(src, folder, real_size="separate"):
    """Returns what was made and what to look at: files, made (what is in them: sheet, views, model; two of them in one file when real_size is "same"), views, short (views drawn with a piece left out), aside (views beside the paper),
    homeless (views in no window), unread (objects that CADCraft could not read) and lost (kinds of objects left out, with how many)."""
    lost = Counter()
    if src.suffix.lower() not in (".dwg", ".dxf"):
        raise Problem("not_dwg", "not a DWG")
    if not src.is_file():
        raise Problem("missing", "there is no such file")
    key = key_of(src)
    with tempfile.TemporaryDirectory(prefix="sraka-") as t:
        raw, fixed, unread = Path(t, "a.dxf"), Path(t, "b.dxf"), []
        try:
            shutil.copyfile(src, Path(t, "a" + src.suffix.lower()))   # CADCraft gets a simple name, whatever the drawing is called
        except OSError as e:
            raise Problem("read", f"the drawing cannot be read: {e.strerror or e}") from e
        if src.suffix.lower() == ".dwg":
            unread = to_dxf(Path(t, "a.dwg"), raw)
        handles, marks = plain_names(raw, fixed)
        try:
            doc, _ = recover.readfile(str(fixed))
        except (ezdxf.DXFError, OSError) as e:
            raise Problem("open", f"what CADCraft gave cannot be read: {e}") from e
        lost["CENTER LINE"] += draw_marks(doc, marks)
        symbols(doc)
        own = own_views(doc, handles)
        if not handles:
            tidy(doc)
        papers = [doc.layout(n) for n in doc.layouts.names_in_taborder() if not doc.layout(n).is_modelspace]
        sheets, short, aside = [], [], []
        for lay in papers:
            if not any(e.dxftype() != "VIEWPORT" or e in own for e in lay) and not any(e.dxf.get("id", 0) != 1 and e.dxf.get("status", 0) for e in lay.query("VIEWPORT")):
                continue
            ents = sheet(doc, lay, own, lost, aside)
            if ents:
                sheets.append(("", None, ents))
            mine = [v for v in lay.query("VIEWPORT") if v in own]
            found = broken([v for v in mine if scale(v) > 0], said(doc, lay))
            short += [v for v in mine if v in found or break_marks(doc, own[v])]
        # What is in the model of another program is the drawing itself; in Inventor's it is the views on top of each other
        model = [] if handles and sheets else [x for e in doc.modelspace() for x in flat(e, lost if not sheets else Counter())]
        first, second = beside(sheets or [("", None, model)], lost), []
        made, what = [Path(t, "1.dxf")], ["sheet" if sheets else "model"]
        if real_size != "none" and sheets and model and bbox.extents(model, fast=True).has_data:
            what.append("model")
            second = beside([("", None, model)], lost)
        if own and real_size != "none":
            groups = []
            for v, e in own.items():
                label = name_of(doc, e) + (" - BROKEN VIEW, TOO SHORT" if v in short else "")
                groups.append((label, None, list(flat(e, Counter()))))
            groups.sort(key=lambda g: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", g[0])])
            size = [b.size for g in groups if g[2] and (b := bbox.extents(g[2], fast=True)).has_data]
            if size:
                wide = max(max(s.x for s in size), math.sqrt(sum(s.x * s.y for s in size)) * 1.6)
                what.append("views")
                second = beside(groups, lost, wide)
        if second and real_size == "same":
            first += to_the_right(first, second, what[1].upper() + " 1:1", lost)
        write(doc, first, made[0], lost, key, bool(handles))
        if second and real_size == "separate":
            made.append(Path(t, "2.dxf"))
            write(doc, second, made[1], lost, key, bool(handles))
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise Problem("folder", f"the folder cannot be made: {e.strerror or e}") from e
        places = names(folder, src.stem, key, real_size == "separate")
        for a, b in zip(made, places):
            put(a, b)
        if real_size == "separate" and len(made) == 1 and places[1].exists():   # from an earlier run, when the drawing still had more
            try:
                places[1].unlink()
            except OSError:
                pass
    return {"files": [p.name for p, _ in zip(places, made)], "made": what, "views": len(own), "short": [name_of(doc, own[v]) for v in short if real_size != "none"], "aside": len(aside),
            "homeless": len(handles) - len(own), "unread": len(unread), "lost": {k: n for k, n in lost.items() if n and k not in HARMLESS}}


def result(src, folder, real_size="separate"):
    """convert(), but never an exception: one bad drawing does not stop the others."""
    try:
        return {"ok": True, **convert(src, folder, real_size)}
    except Problem as e:
        return {"ok": False, "why": e.why, "text": str(e)}
    except Exception as e:
        return {"ok": False, "why": "other", "text": f"{type(e).__name__}: {e}"}


def main():
    a = argparse.ArgumentParser(description="DWG (also from Inventor) to plain DXF")
    a.add_argument("--to", required=True, type=Path, help="the folder for the results")
    a.add_argument("--real-size", choices=("separate", "same", "none"), default="separate", help="the views or the model 1:1: in a file of their own (<name>_1-1.dxf), in the same file beside the sheet, or not at all")
    a.add_argument("--no-1-1", dest="real_size", action="store_const", const="none", help="the same as --real-size none")
    a.add_argument("--json", action="store_true", help="one line of JSON for every drawing")
    a.add_argument("drawings", nargs="+", type=Path)
    o = a.parse_args()
    bad = 0
    for d in o.drawings:
        for f in sorted(p for p in d.iterdir() if p.suffix.lower() == ".dwg") if d.is_dir() else [d]:
            r = result(f, o.to, o.real_size)
            bad += not r["ok"]
            if o.json:
                print(json.dumps(r), flush=True)
            else:
                print(f.name + ": " + (", ".join(r["files"]) if r["ok"] else "FAILED: " + r["text"]))
                for k in ("short", "homeless", "unread", "lost"):
                    if r.get(k):
                        print(f"   {k}: {r[k]}")
    return bad > 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
