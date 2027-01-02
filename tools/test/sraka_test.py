"""SRAKA for a drawing's parts list: a DWG is read through SRAKA when it is installed (ODA otherwise), a DXF in which
no parts list is found is tried once more through SRAKA, the review says which one read it (title "via").

The real SRAKA needs CADCraft; here a stand-in with SRAKA's command line (--to FOLDER --real-size none --json FILE)
writes a DXF with a parts list, or fails, as asked. Run with KOS_TEST_REAL_SRAKA=<folder of convert.py> (and
CADCRAFT_CLI) to use the real one on a real Inventor drawing in KOS_TEST_DWG."""
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import Checks, dxf_table  # noqa: E402
from kos import imports  # noqa: E402

print("Kosovnice – SRAKA za kosovnico z risbe")
chk = Checks()
tmp = Path(tempfile.mkdtemp(prefix="kos_srk_"))
table = dxf_table([["Poz", "Naziv", "Št.kos", "Material"], ["1", "Pl. 10x120x300", "2", "S235"], ["2", "Cev 40x20x2 x630", "1", "S235"]])
(tmp / "table.dxf").write_bytes(table)
fake = tmp / "sraka"
fake.write_text(f"""#!{sys.executable}
import json, sys, shutil
from pathlib import Path
a = sys.argv[1:]
out = Path(a[a.index("--to") + 1]); src = Path(a[-1])
mode = Path({str(tmp)!r}, "mode").read_text().strip() if Path({str(tmp)!r}, "mode").exists() else "ok"
Path({str(tmp)!r}, "calls").open("a").write(" ".join(a[:-1]) + " " + src.suffix + "\\n")
if mode == "fail":
    print(json.dumps({{"ok": False, "why": "open", "text": "CADCraft could not open it"}})); sys.exit(1)
out.mkdir(parents=True, exist_ok=True)
shutil.copy({str(tmp / 'table.dxf')!r}, out / (src.stem + ".dxf"))
print(json.dumps({{"ok": True, "files": [src.stem + ".dxf"], "made": ["sheet"]}}))
""")
fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
calls = tmp / "calls"
mode = tmp / "mode"

chk.head("finding SRAKA")
imports.SRAKA_PATH = str(fake)
chk.ok("config.ini [dwg] sraka = the starter: found", imports.find_sraka() == [str(fake)], imports.find_sraka())
imports.SRAKA_PATH = str(tmp / "ni-je")
chk.ok("a path where it isn't: not found (no guessing past the setting)", imports.find_sraka() == [], imports.find_sraka())
imports.SRAKA_PATH = str(fake)

chk.head("DWG")
sh = imports.read_sheets("R-1.dwg", b"AC1032 not really a dwg")
chk.ok("a DWG is read through SRAKA (sheet only: --real-size none)", "--real-size none" in calls.read_text() and ".dwg" in calls.read_text(), calls.read_text())
chk.ok("…its parts list comes out", len(sh) == 1 and imports.detect_header(sh[0][1])[0] is not None, sh[0][1][:3])
chk.ok("…and the review is told: via SRAKA", sh[0][2].get("via") == "SRAKA", sh[0][2])
mode.write_text("fail")
old_conv = imports.DWG_CONVERTER
imports.DWG_CONVERTER = str(tmp / "ni-oda")
try:
    imports.read_sheets("R-2.dwg", b"AC1032")
    chk.ok("SRAKA fails and there is no ODA: a message with SRAKA's reason", False)
except ValueError as e:
    chk.ok("SRAKA fails and there is no ODA: a message with SRAKA's reason", "CADCraft could not open it" in str(e) and "ODA" in str(e), str(e))
imports.DWG_CONVERTER = old_conv
mode.write_text("ok")

chk.head("DXF")
calls.write_text("")
sh = imports.read_sheets("R-3.dxf", table)
chk.ok("a DXF with a parts list: read as it is, SRAKA not asked", calls.read_text() == "" and not sh[0][2].get("via"), (calls.read_text(), sh[0][2]))
empty = dxf_table([["OGRAJA"], ["1:10"]])
sh = imports.read_sheets("R-4.dxf", empty)
chk.ok("a DXF without a parts list: tried once more through SRAKA, whose list is used", ".dxf" in calls.read_text()
       and imports.detect_header(sh[0][1])[0] is not None and sh[0][2].get("via") == "SRAKA", (calls.read_text(), sh[0][2]))
mode.write_text("fail")
sh = imports.read_sheets("R-5.dxf", empty)
chk.ok("…SRAKA fails too: the DXF as it was (no error)", not sh[0][2].get("via"), sh[0][2])
mode.write_text("ok")

chk.head("without SRAKA")
imports.SRAKA_PATH = str(tmp / "ni-je")
calls.write_text("")
sh = imports.read_sheets("R-6.dxf", empty)
chk.ok("not installed: a DXF reads as before", calls.read_text() == "" and not sh[0][2].get("via"))
chk.ok("version for O programu: '' when not installed", imports.sraka_version() == "")

real = os.environ.get("KOS_TEST_REAL_SRAKA")
if real and os.environ.get("KOS_TEST_DWG"):
    chk.head("the real SRAKA")
    imports.SRAKA_PATH = real
    sh = imports.read_sheets(Path(os.environ["KOS_TEST_DWG"]).name, Path(os.environ["KOS_TEST_DWG"]).read_bytes())
    chk.ok("a real Inventor drawing: parts list through SRAKA", sh[0][2].get("via") == "SRAKA" and imports.detect_header(sh[0][1])[0] is not None,
           (sh[0][2], sh[0][1][:3]))

chk.summary()
