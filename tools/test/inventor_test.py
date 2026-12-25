"""Inventor sheets with more than one view (kos/risbe.py): each window shows only its own view, also when AutoCAD moved the
views into a hidden block; the signs of Inventor's symbol font are signs; the sheets come in the order of the tabs.
The drawings are made up here; no server is needed."""
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    import ezdxf
except ImportError:
    print("SKIP ezdxf not installed")
    sys.exit(0)
from kos import risbe  # noqa: E402


def inventor(path, hidden=False):
    """The sheet of an Inventor DWG as a converter writes it: all views lie in one place of the model, as proxies of Inventor's own block references, and
    each belongs to the window made just before it. The diameter sign is a letter of Inventor's symbol font. The third view is drawn with a piece left out.
    hidden: somebody drew in the model with AutoCAD, which moves the views into a block of its own."""
    doc = ezdxf.new("R2010", setup=True); doc.units = 4; msp = doc.modelspace()
    lay = doc.layout("Layout1"); lay.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    for v in list(lay.query("VIEWPORT")): lay.delete_entity(v)
    home = doc.blocks.new_anonymous_block(type_char="U") if hidden else msp
    if hidden: msp.add_line((0, 0), (500, 0))
    for no, (w, h), at, k in ((1, (1000, 600), (120, 200), 5), (2, (300, 200), (330, 200), 2.5), (3, (800, 100), (120, 60), 10)):
        b = doc.blocks.new(f"Sheet_VIEW{no}"); b.add_lwpolyline([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)], close=True); b.add_circle((0, 0), 10 * no)
        lay.add_viewport(center=at, size=(w / k + 6, h / k + 6), view_center_point=(-11000, -11000), view_height=h + 6 * k); home.add_blockref(b.name, (-11000, -11000))
    for no, x0, x1, y, texts in ((1, 20, 220, 130, ["1000"]), (2, 270, 390, 150, ["300"]), (3, 80, 160, 45, ["n x 300 = ", "1200"])):
        b = doc.blocks.new(f"Dim{no}"); b.add_line((x0, y), (x1, y))
        for t, s in ((x0, 1), (x1, -1)): b.add_hatch().paths.add_polyline_path([(t, y), (t + 2.5 * s, y + .5), (t + 2.5 * s, y - .5)])
        for n, t in enumerate(texts): b.add_mtext(t, dxfattribs={"char_height": 3.5, "insert": ((x0 + x1) / 2 + 20 * n, y + 5)})
        lay.add_blockref(b.name, (0, 0))
    lay.add_mtext("\\fAIGDT|b0|i0;\\W1.;n", dxfattribs={"char_height": 5, "insert": (300, 270)}); lay.add_mtext("{\\fAIGDT|b0|i0;o}10 {\\fArial|b0|i0;n}", dxfattribs={"char_height": 5, "insert": (340, 270)})
    rec = {r.dxf.name: r.dxf.handle for r in doc.block_records}; doc.saveas(path)
    s = Path(path).read_text(encoding="utf-8").split("\n"); out, i = [], 0
    bits = lambda v: "00" + "".join(f"{x:08b}" for x in struct.pack("<d", v))
    while i < len(s) - 1:
        j, e = i + 2, {}
        if s[i].strip() == "0" and s[i + 1].strip() == "INSERT":
            while s[j].strip() != "0": e.setdefault(s[j].strip(), s[j + 1].strip()); j += 2
        if e.get("330") in (home.block_record_handle if hidden else msp.layout_key, lay.layout_key):
            t = bits(float(e["10"])) + bits(float(e["20"])) + "10" + "11" + "10"; t += "0" * (-len(t) % 8); data = bytes(int(t[n:n + 8], 2) for n in range(0, len(t), 8)).hex().upper()
            for a, b in (("0", "ACAD_PROXY_ENTITY"), ("5", e["5"]), ("330", e["330"]), ("100", "AcDbEntity"), ("8", "0"), ("160", "8"), ("310", "0800000000000000"), ("100", "AcDbProxyEntity"), ("90", "498"), ("91", "500"), ("95", "109345"), ("70", "0"), ("93", str(len(t))), ("310", data), ("340", rec[e["2"]]), ("94", "0")): out += [a, b]
            i = j
        else: out += s[i:i + 2]; i += 2
    Path(path).write_text("\n".join(out + s[i:]), encoding="utf-8")


bad = good_n = 0


def ok(what, good, info=""):
    global bad, good_n
    bad += not good
    good_n += bool(good)
    print("ok  " if good else "FAIL", what, "" if good else info)


def circles(path):
    """How many circles each window draws: every view of the sample has exactly one."""
    import ezdxf.addons.drawing.svg as dsvg
    n, cls = [], dsvg.SVGBackend
    enter = cls.enter_entity
    def count(self, e, p):
        if e.dxftype() == "CIRCLE":
            n.append(round(e.dxf.radius))
        return enter(self, e, p)
    cls.enter_entity = count
    try:
        res = risbe.sheets(path)
    finally:
        cls.enter_entity = enter
    return sorted(n), res


tmp = Path(tempfile.mkdtemp(prefix="kos_inv_"))
for name, hidden in (("inventor.dxf", False), ("inventor autocad.dxf", True)):
    inventor(tmp / name, hidden)
    n, res = circles(tmp / name)
    ok(f"{name}: three views, each drawn once", n == [10, 20, 30], n)
    ok(f"{name}: one A3 sheet, known as Inventor", [(s["paper"], s["inventor"]) for s in res] == [("A3", True)], res and [(s["paper"], s["inventor"]) for s in res])

doc = ezdxf.readfile(tmp / "inventor.dxf")
risbe.symbols(doc)
t = [e.plain_text() for e in doc.layout("Layout1").query("MTEXT")]
ok("the letters of the symbol font are signs, others stay letters", t == ["\u00d8", "\u25a110 n"], t)

doc = ezdxf.new("R2010")
a = doc.layout("Layout1")
b = doc.layouts.new("First")
for lay, order in ((a, 2), (b, 1)):
    lay.page_setup(size=(297, 210), margins=(0, 0, 0, 0), units="mm")
    lay.dxf_layout.dxf.taborder = order
    lay.add_line((10, 10), (100, 100))
doc.saveas(tmp / "order.dxf")
ok("the sheets in the order of the tabs", [s["name"] for s in risbe.sheets(tmp / "order.dxf")] == ["First", "Layout1"])
print(f"{good_n} passed, {bad} failed")      # the line run_all.py reads
sys.exit(1 if bad else 0)
