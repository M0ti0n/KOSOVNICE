"""Reading parts lists from XLSX / XLS / CSV / PDF / DXF / DWG and turning them
into proposals for review.

Every source ends up as a plain table (list of rows of cell texts). Then:
  1. find the header row by keywords (SLO / DE / EN),
  2. map columns to fields (a saved layout wins – also one that changed a little; a company profile adds rules),
  3. parse dimensions, match material names with the recognition table.
"""
import csv
import io
import json
import os
import re
import zipfile
import subprocess
import sys
import tempfile
from pathlib import Path

from . import recog
from .repo import nkey, fnum, snum
from .db import now

FIELDS = {
    "pos": ["POZ", "POZICIJA", "POS", "POSITION", "POSNR", "ITEM", "NR", "ŠT", "ST", "#"],
    "naziv": ["NAZIV", "BENENNUNG", "BEZEICHNUNG", "DESCRIPTION", "OPIS", "PROFIL", "HALBZEUG", "SEMIFINISHED",
              "DIMENZIJA", "NAZIVMATERIALA", "TITLE"],
    "mat": ["GRADIVO", "MATERIAL", "WERKSTOFF", "MAT", "KVALITETA", "GRADE", "MATERIJAL", "VRSTAMATERIALA"],
    "qty": ["KOS", "KOSIZD", "KOL", "KOLIČINA", "KOLICINA", "QTY", "QUANTITY", "MENGE", "STK", "STÜCK", "STUCK",
            "ANZ", "ANZAHL", "PCS", "KOM"],
    "length": ["DOLŽINA", "DOLZINA", "LENGTH", "LÄNGE", "LANGE", "L"],
    "width": ["ŠIRINA", "SIRINA", "WIDTH", "BREITE", "B"],
    "dims": ["MERE", "DIMENZIJE", "ABMESSUNG", "ABMESSUNGEN", "DIMENSIONS", "DIMENSION", "SIZE", "ROHMASS", "MASS"],
    "corr": ["KOREKCIJA"],
    "drawing_no": ["ŠTRISBE", "STRISBE", "RISBA", "ŠTEVILKARISBE", "STEVILKARISBE", "ZEICHNUNGSNR", "ZEICHNUNG",
                   "ZEICHNUNGSNUMMER", "DRAWING", "DRAWINGNO", "DRAWINGNUMBER", "DWGNO", "DWG", "TEILENR",
                   "TEILENUMMER", "PARTNO", "PARTNUMBER"],
    "artikel_no": ["ARTIKEL", "ŠIFRA", "SIFRA", "SAOP", "ŠIFRAARTIKLA", "ARTIKELNR"],
    "note": ["OPOMBA", "BEMERKUNG", "REMARK", "REMARKS", "NOTE", "NOTES"],
    "mass": ["MASA", "GEWICHT", "WEIGHT", "KG"],
    "thick": ["DEBELINA", "DEB", "DICKE", "BLECHDICKE", "STÄRKE", "STARKE", "THICKNESS", "THK"],
}
FIELD_LABELS = {"pos": "Poz.", "naziv": "Naziv", "mat": "Material", "qty": "Kos", "length": "Dolžina",
                "width": "Širina", "dims": "Mere", "corr": "Korekcija", "drawing_no": "Št. risbe",
                "artikel_no": "Artikel (SAOP)", "note": "Opomba", "mass": "Masa (prezri)",
                "thick": "Debelina (k nazivu)", "": "— prezri —"}

UPLOADS = {}  # token -> (filename, bytes); kept in memory between preview and apply
_UPLOADS_LOCK = __import__("threading").Lock()


def hnorm(s):
    return re.sub(r"[\s.\-_/:()\[\]]+", "", str(s or "").upper())


def cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return re.sub(r"\s+", " ", str(v)).strip()


# ---------------------------------------------------------------- reading sources
MAX_ROWS = 5000   # filled rows per sheet: a parts list or an order has a few hundred; more is the wrong file


class _Rows(list):
    """Collects the rows of one sheet; stops with a plain message past MAX_ROWS filled rows (a 3-million-row CSV
    is answered at once instead of filling the memory) and does not keep long runs of empty rows."""
    def __init__(self, filename, sheet=""):
        super().__init__()
        self.filename, self.sheet, self.filled, self.empty_run = filename, sheet, 0, 0

    def add(self, row):
        if any(str(c).strip() for c in row):
            self.filled += 1
            self.empty_run = 0
            if self.filled > MAX_ROWS:
                where = f" (list {self.sheet})" if self.sheet and self.sheet not in ("csv", "pdf", "dxf") else ""
                raise ValueError(f"Datoteka {self.filename}{where} ima več kot {MAX_ROWS:,} vrstic s podatki".replace(",", ".")
                                 + " – kosovnica ali seznam naročila jih ima kvečjemu nekaj sto. Je to prava datoteka? "
                                 "Razdeli jo na manjše dele.")
        else:
            self.empty_run += 1
            if self.empty_run > 200:
                return self
        self.append(row)
        return self


def _collect(filename, sheet, rows):
    out = _Rows(filename, sheet)
    for r in rows:
        out.add(r)
    while out and not any(str(c).strip() for c in out[-1]):
        out.pop()
    return list(out)


def read_sheets(filename, data, way=None):
    """-> list of (sheet_name, rows). A damaged file or a file of another kind under this name gives a plain
    message (ValueError), never a server error."""
    try:
        # (name, rows) or (name, rows, title) – a DXF also brings its title block
        return [(s[0], _collect(filename, s[0], s[1])) + tuple(s[2:]) for s in _read_sheets(filename, data, way)]
    except ValueError:
        raise
    except MemoryError:
        raise ValueError(f"Datoteka {filename} je prevelika za branje.")
    except Exception as e:  # noqa – every reader (pdfminer, openpyxl, csv, xlrd) has its own error types
        kind = Path(filename).suffix.lower().lstrip(".").upper() or "?"
        raise ValueError(f"Datoteke {filename} ni mogoče prebrati kot {kind} – je poškodovana ali v drugi obliki "
                         f"({type(e).__name__}).") from e


def _read_sheets(filename, data, way=None):
    ext = Path(filename).suffix.lower()
    if ext in (".csv", ".txt", ".pdf") and not data.strip():
        raise ValueError(f"Datoteka {filename} je prazna.")
    if ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True, keep_links=False)
            return [(ws.title, _collect(filename, ws.title, ([cell(v) for v in r] for r in ws.iter_rows(values_only=True))))
                    for ws in wb.worksheets]
        except (zipfile.BadZipFile, KeyError, OSError, EOFError) as e:
            if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":   # an old .xls renamed to .xlsx
                return read_sheets(Path(filename).with_suffix(".xls").name, data)
            raise ValueError(f"Datoteke {filename} ni mogoče odpreti kot .xlsx – je poškodovana ali v drugi obliki.") from e
    if ext == ".xls":
        try:
            import xlrd
        except ImportError:
            raise ValueError("Za .xls namesti paket xlrd (pip install xlrd) ali datoteko shrani kot .xlsx.")
        try:
            book = xlrd.open_workbook(file_contents=data)
        except Exception as e:  # noqa – xlrd raises its own error types
            if data[:2] == b"PK":   # a .xlsx renamed to .xls
                return read_sheets(Path(filename).with_suffix(".xlsx").name, data)
            raise ValueError(f"Datoteke {filename} ni mogoče odpreti kot .xls – je poškodovana ali v drugi obliki.") from e
        return [(sh.name, _collect(filename, sh.name, ([cell(c.value) for c in sh.row(i)] for i in range(sh.nrows)))) for sh in book.sheets()]
    if ext in (".csv", ".txt"):
        if data[:2] == b"PK" or data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" or b"\x00" in data[:4096]:
            raise ValueError(f"Datoteka {filename} ni besedilo (CSV) – je morda Excel? Shrani jo kot .xlsx ali .csv.")
        text = _decode(data)
        sample = text[:3000]
        delim = ";" if sample.count(";") > sample.count(",") else ("\t" if sample.count("\t") > sample.count(",") else ",")
        return [("csv", _collect(filename, "csv", ([cell(c) for c in r] for r in csv.reader(io.StringIO(text), delimiter=delim))))]
    if ext == ".pdf":
        if not data.lstrip()[:5].startswith(b"%PDF"):
            raise ValueError(f"Datoteka {filename} ni PDF – je poškodovana ali ima napačno končnico.")
        rows, info = read_pdf(data)
        return [("pdf", rows, info)]
    if ext in (".dxf", ".dwg"):
        if ext == ".dxf" and data[:22] == b"AutoCAD Binary DXF\r\n\x1a\x00":
            raise ValueError("Binarni DXF ni podprt – shrani risbo kot ASCII DXF.")
        return drawing_ways(filename, data, way)
    raise ValueError("Podprte datoteke: DWG, DXF, PDF, XLSX, XLS, CSV.")


def _decode(data):
    for enc in ("utf-8-sig", "cp1250", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


DWG_CONVERTER = os.environ.get("KOS_DWG_CONVERTER", "")


def find_converter():
    """Configured path, else the newest ODA File Converter in the standard install folder."""
    if DWG_CONVERTER and Path(DWG_CONVERTER).exists():
        return DWG_CONVERTER
    found = []
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base and Path(base, "ODA").is_dir():
            found += Path(base, "ODA").glob("ODAFileConverter*/ODAFileConverter.exe")
    if os.name != "nt":   # Linux: the ODA .deb puts a starter in /usr/bin, the program in /usr/bin/ODAFileConverter_*/
        for p in ("/usr/bin/ODAFileConverter", "/usr/local/bin/ODAFileConverter"):
            if Path(p).is_file():
                return p
        for base in ("/usr/bin", "/opt", "/usr/local"):
            found += [p for p in Path(base).glob("ODAFileConverter*/ODAFileConverter") if p.is_file()]
    if not found:
        return ""
    def ver(p):
        return [int(x) for x in re.findall(r"\d+", p.parent.name)]
    return str(max(found, key=ver))


def _headless(cmd):
    """ODA File Converter is a Qt program: on a Linux server without a screen it runs inside xvfb-run if that is
    installed (sudo apt install xvfb), otherwise with Qt's offscreen platform."""
    import shutil
    if os.name != "nt" and not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
        return ["xvfb-run", "-a"] + cmd
    return cmd


def _headless_env():
    import shutil
    env = dict(os.environ)
    if os.name != "nt" and not env.get("DISPLAY") and not shutil.which("xvfb-run"):
        env.setdefault("QT_QPA_PLATFORM", "offscreen")
    return env


# ---------------------------------------------------------------- a drawing read two ways
# 1. "kos": as before – a DWG converted by ODA File Converter, then KOS's own reader (read_dxf); a DXF read directly.
# 2. "sraka": SRAKA's engine (kos/sraka_engine.py, from github.com/M0ti0n/SRAKA) flattens the drawing first –
#    Inventor's views, blocks and own objects become plain lines and texts on the sheet – then the same reader.
#    A DWG needs CADCraft for it (the engine opens the DWG with it: deploy/ubuntu/cadcraft.sh, or config.ini
#    [dwg] cadcraft = path); a DXF needs nothing more.
# Both are read when they can be and the better parts list is used (found header, more rows); the review says
# which one and can switch to the other (preview(..., way=)).
CADCRAFT_PATH = os.environ.get("KOS_CADCRAFT", "")
WAYS = ("kos", "sraka")


def find_cadcraft():
    import shutil
    if CADCRAFT_PATH:                      # config.ini [dwg] cadcraft: that one, or none
        return CADCRAFT_PATH if Path(CADCRAFT_PATH).is_file() else ""
    from . import cadcraft                 # the one chosen in Nastavitve → Sistem (updated there), else the newest installed
    a = cadcraft.active()
    if a:
        return a["path"]
    places = [os.environ.get("CADCRAFT_CLI", "")]
    if os.name == "nt":
        places += [str(Path(os.environ[v], *q, "cadcraft-cli.exe")) for v, q in (("ProgramFiles", ("ArtCraft", "CADCraft")), ("LOCALAPPDATA", ("Programs", "CADCraft")),
                                                                              ("ProgramFiles", ("SRAKA", "cadcraft"))) if os.environ.get(v)]
    else:
        places += ["/opt/cadcraft/bin/cadcraft-cli", "/opt/sraka/cadcraft/cadcraft-cli", "/usr/local/bin/cadcraft-cli"]
    for p in places:
        if p and Path(p).is_file():
            return p
    return shutil.which("cadcraft-cli") or ""


def sraka_ready(ext=".dwg"):
    """Can SRAKA's engine read this kind of file here? (ezdxf, and CADCraft for a DWG)"""
    try:
        import ezdxf  # noqa: F401
    except ImportError:
        return False
    return ext == ".dxf" or bool(find_cadcraft())


def oda_version():
    """The ODA File Converter that would be used -> '25.12', '?' (found, version unknown) or '' (not installed)."""
    exe = find_converter()
    if not exe:
        return ""
    if os.name != "nt":
        try:
            v = subprocess.run(["dpkg-query", "-W", "-f=${Version}", "odafileconverter"], capture_output=True, text=True, timeout=5).stdout.strip()
            if v:
                return v
        except (OSError, subprocess.SubprocessError):
            pass
    m = re.findall(r"(\d{2}\.\d{1,2}(?:\.\d+)?)", str(Path(exe).resolve()))
    return m[-1] if m else "?"


def engine_info():
    """For KOSOVNICE → O programu."""
    return {"sraka": sraka_ready(".dxf"), "cadcraft": bool(find_cadcraft())}


_CACHE, _CACHE_LOCK = {}, __import__("threading").Lock()
_ENGINE = __import__("threading").Semaphore(2)     # CADCraft and the engine are heavy: two drawings at a time


def _cached(data, way, make):
    """A conversion is made once per file (the review reads the file again when a column is changed)."""
    import hashlib
    key = (hashlib.sha1(data).hexdigest(), way)
    with _CACHE_LOCK:
        if key in _CACHE:
            v = _CACHE.pop(key)
            _CACHE[key] = v
            if isinstance(v, Exception):
                raise v
            return v
    try:
        v = make()
    except ValueError as e:
        v = e
    with _CACHE_LOCK:
        _CACHE[key] = v
        while len(_CACHE) > 24:
            _CACHE.pop(next(iter(_CACHE)))
    if isinstance(v, Exception):
        raise v
    return v


def sraka_to_dxf(data, ext=".dwg"):
    """A drawing (DWG or DXF) -> the plain DXF of its sheet from SRAKA's engine. ValueError with the engine's reason."""
    if not sraka_ready(ext):
        raise ValueError("Za DWG potrebuje pogon SRAKA program CADCraft (deploy/ubuntu/cadcraft.sh)." if ext == ".dwg" else "ezdxf ni nameščen.")
    from . import sraka_engine as E
    cc = find_cadcraft()
    if cc:
        os.environ["CADCRAFT_CLI"] = cc           # the engine looks for it there first
    with _ENGINE, tempfile.TemporaryDirectory(prefix="kos-sraka-") as t:
        src = Path(t, "risba" + ext)
        src.write_bytes(data)
        try:
            r = E.convert(src, Path(t, "out"), "none")
        except E.Problem as e:
            raise ValueError(f"SRAKA: {e}") from None
        except Exception as e:  # noqa – a drawing the engine can't handle must not stop the other way
            raise ValueError(f"SRAKA: {type(e).__name__}: {e}") from None
        f = Path(t, "out", (r.get("files") or ["risba.dxf"])[0])
        if not f.is_file():
            raise ValueError("SRAKA ni naredila DXF.")
        return f.read_bytes()


def _score(rows, title):
    """How good a reading is: a parts list found, how many rows it has, how much of the title block."""
    hi = detect_header(rows)[0] if rows else None
    if hi is None:
        return (0, 0, len(title or {}))
    n = sum(1 for r in rows[hi + 1:] if sum(1 for c in r if str(c if c is not None else "").strip()) >= 2)
    return (1, n, len(title or {}))


def drawing_ways(filename, data, way=None):
    """A DWG or DXF read both ways -> [("dxf", rows, title)] of the better one, or of `way` when it was chosen in the
    review (and worked); title carries via (ODA / DXF / SRAKA), way (kos / sraka) and ways: what each gave."""
    ext = Path(filename).suffix.lower()
    got, ways = {}, []
    if True:
        label = "ODA" if ext == ".dwg" else "DXF"
        try:
            dxf = _cached(data, "oda", lambda: dwg_to_dxf(data)) if ext == ".dwg" else data
            got["kos"] = read_dxf(dxf)
            ways.append({"way": "kos", "label": label, "ok": True, "rows": _score(*got["kos"])[1], "list": bool(_score(*got["kos"])[0])})
        except ValueError as e:
            if ext == ".dwg" and not find_converter():
                e = ValueError("ODA File Converter ni nameščen.")
            ways.append({"way": "kos", "label": label, "ok": False, "error": str(e)})
    if sraka_ready(ext):
        try:
            got["sraka"] = read_dxf(_cached(data, "sraka", lambda: sraka_to_dxf(data, ext)))
            ways.append({"way": "sraka", "label": "SRAKA", "ok": True, "rows": _score(*got["sraka"])[1], "list": bool(_score(*got["sraka"])[0])})
        except ValueError as e:
            ways.append({"way": "sraka", "label": "SRAKA", "ok": False, "error": str(e)})
    else:
        ways.append({"way": "sraka", "label": "SRAKA", "ok": False,
                     "error": "Za DWG potrebuje pogon SRAKA program CADCraft." if ext == ".dwg" else "ezdxf ni nameščen."})
    if not got:
        why = " · ".join(w["error"] for w in ways if not w["ok"]) or "ni pretvornika"
        if ext == ".dwg":
            raise ValueError(f"DWG ni mogoče prebrati ({why}). Namesti ODA File Converter ali CADCraft (deploy/ubuntu/cadcraft.sh), ali risbo shrani kot DXF.")
        raise ValueError(why)
    # the better one; the same score: SRAKA's (its texts are whole, not pieces of Inventor's objects)
    best = way if way in got else max(got, key=lambda k: (_score(*got[k]), k == "sraka"))
    rows, title = got[best]
    label = next(w["label"] for w in ways if w["way"] == best)
    return [("dxf", rows, dict(title or {}, via=label, way=best, ways=ways))]


def dwg_to_dxf(data):
    """Convert with the free ODA File Converter (config.ini [dwg] converter, or found automatically)."""
    exe = find_converter()
    if not exe:
        raise ValueError("DWG pretvornik ni najden. Namesti ODA File Converter (privzeta mapa) in ponovno zaženi "
                         "aplikacijo, ali pot nastavi v config.ini ([dwg] converter = ...), ali risbo shrani kot DXF.")
    with tempfile.TemporaryDirectory() as tin, tempfile.TemporaryDirectory() as tout:
        Path(tin, "risba.DWG").write_bytes(data)
        subprocess.run(_headless([exe, tin, tout, "ACAD2013", "DXF", "0", "1", "*.DWG"]), check=True, timeout=120,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=_headless_env())
        out = [p for p in Path(tout).rglob("*") if p.suffix.lower() == ".dxf"]   # Linux: names are case-sensitive
        if not out:
            raise ValueError("Pretvorba DWG ni uspela.")
        return out[0].read_bytes()


# ---------------------------------------------------------------- PDF
QTY_RX = re.compile(r"(?<![\w.,])(?P<q>\d+(?:[.,]\d+)?)\s*(?P<u>KOSOV|KOSA|KOS|KOM|PCS|STK|STÜCK|KPL|SET)\b\.?", re.I)


def _text_of(chars):
    """Characters (in the order the PDF draws them) -> text, with a space where there is a gap."""
    out, prev = "", None
    for c in chars:
        if prev is not None and c["x0"] - prev["x1"] > 1.2 and not out.endswith(" ") and c["text"] != " ":
            out += " "
        out += c["text"]
        prev = c
    return re.sub(r"\s+", " ", out).strip()


def read_pdf_list(pdf):
    """Order / purchase list printed as text lines, not as a table (e.g. a customer's Naročilnica):
        '1.1018-02-11B  ROČICA  2kos  14. 09. 2026'   (+ a second line under the name -> note)
    Columns come from the header words (Naziv …, Količina …). The drawing number may run into the name
    column, so the split is where the name's own text starts (the PDF draws each cell as its own text).
    -> (table rows [header, …], {"list": True, "header_top", "dates": due date of each line}) or None"""
    hdr, rows, last, hdr_first = None, [], None, None
    for page in pdf.pages[:60]:
        words = page.extract_words()
        for w in words:
            t = hnorm(w["text"])
            if t.startswith("NAZIV"):
                same = [o for o in words if abs(o["top"] - w["top"]) < 2]
                q = next((o for o in same if _field_for(o["text"]) == "qty" and o["x0"] > w["x0"]), None)
                if q:
                    hdr = {"name": w["x0"], "qty": q["x0"], "top": w["top"], "page": page.page_number}
                    hdr_first = hdr_first or hdr
                    break
        if not hdr:
            continue
        lines = {}
        for c in page.chars:
            key = next((k for k in lines if abs(k - c["top"]) < 1.6), None)
            lines.setdefault(c["top"] if key is None else key, []).append(c)
        for top in sorted(lines):
            ch = lines[top]
            if not ch or (hdr["page"] == page.page_number and top <= hdr["top"] + 2):
                continue
            first = next((c for c in ch if c["text"].strip()), None)
            if first is None:
                continue
            if first["x0"] < hdr["name"] - 8:
                # a position line: 'N.' + drawing number (left), name, quantity
                at = [k for k, c in enumerate(ch) if k and abs(c["x0"] - hdr["name"]) < 0.25 and c["text"].strip()]
                # where the name's own text starts: back at the column's left edge (the number may run past it)
                i = next((k for k in at if ch[k - 1]["x1"] > ch[k]["x0"] + 1), at[0] if at else None)
                if i is None:
                    # the name is not exactly under the header word (padding, centred header): split at the gap
                    # between two words nearest to the column, not inside a word ('1.1001-02-11 RO' + 'CICA 1')
                    gaps = [k for k in range(1, len(ch)) if ch[k]["text"].strip() and ch[k]["x0"] - ch[k - 1]["x1"] > 1.2
                            and abs(ch[k]["x0"] - hdr["name"]) < 25 and ch[k]["x0"] < hdr["qty"] - 1]
                    i = min(gaps, key=lambda k: abs(ch[k]["x0"] - hdr["name"])) if gaps else None
                if i is None:
                    i = next((k for k, c in enumerate(ch) if c["x0"] >= hdr["name"] - 0.25), len(ch))
                left = _text_of(ch[:i])
                m = re.match(r"^(\d+)\s*[.)]\s*(\S.*)$", left)
                rest = _text_of(ch[i:])
                qm = list(QTY_RX.finditer(rest))   # the quantity with its unit; after it come dates, prices …
                if not m or not qm:
                    last = None
                    continue
                after = rest[qm[-1].end():]
                dm = DATE_RX.search(after)
                last = [m.group(1), m.group(2).strip(), rest[:qm[-1].start()].strip(" /,;-"), qm[-1].group("q"), "", top,
                        _date(dm.group(0)) if dm else ""]
                rows.append(last)
            elif last is not None and abs(first["x0"] - hdr["name"]) < 1 and top - last[5] < 25 and not last[4]:
                last[4] = _text_of([c for c in ch if c["x0"] < hdr["qty"] - 1])   # second line under the name
            else:
                last = None
    if not rows:
        return None
    if len(rows) < 2 and not re.search(r"naro[čc]il|bestell|order|auftrag", pdf.pages[0].extract_text() or "", re.I):
        return None        # one line that looks like a position is not enough, unless the paper is an order
    six = sum(1 for r in rows if re.fullmatch(r"\d{6}", r[1]))
    head = ["Poz.", "Artikel" if six > len(rows) * 0.8 else "Št. risbe", "Naziv", "Kos", "Opomba"]
    out = [head] + [r[:5] for r in rows]
    out_info = {"list": True, "header_top": hdr_first["top"] if hdr_first else None, "dates": [r[6] for r in rows]}
    return out, out_info


def _pdf_continued(best, at, tables):
    """A list printed over several pages is one table per page: the table with the header goes on with the
    tables of the same width on the following pages (a repeated header row on them is left out)."""
    ncol = len(best[0])
    hi = max(range(min(15, len(best))), key=lambda i: _header_score(best[i])[0])
    head = [hnorm(c) for c in best[hi]]
    out, page = list(best), at[0]
    for pi, ti, rows in tables:
        if (pi, ti) <= at or pi > page + 1:
            continue
        if len(rows[0]) != ncol:
            continue
        if pi == at[0]:
            continue   # another table on the header's own page (title block, notes …)
        k = 0
        while k < len(rows) and k < 15 and ([hnorm(c) for c in rows[k]] == head or _header_score(rows[k])[0] >= 2):
            k += 1     # the header printed again on top of the page
        out += rows[k:]
        page = pi
    return out


def read_pdf(data):
    import pdfplumber
    best, best_score, best_at = None, -1, None
    words_all, tables = [], []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for pi, page in enumerate(pdf.pages[:60]):
            for ti, t in enumerate(page.extract_tables() or []):
                rows = [[cell(c) for c in r] for r in t if r]
                if not rows:
                    continue
                tables.append((pi, ti, rows))
                sc = max((_header_score(r)[0] for r in rows[:15]), default=0) * 100 + len(rows)
                if sc > best_score:
                    best, best_score, best_at = rows, sc, (pi, ti)
            for w in page.extract_words(keep_blank_chars=False, use_text_flow=False):
                words_all.append({"x": w["x0"], "y": -w["top"] - page.page_number * 10000, "h": w["bottom"] - w["top"],
                                  "text": w["text"], "page": page.page_number})
        if best and best_score >= 200:
            return _pdf_continued(best, best_at, tables), pdf_info(pdf)
        listed = read_pdf_list(pdf)
        if listed:
            return listed[0], pdf_info(pdf, listed[1])
        info = pdf_info(pdf)
    rows = rows_from_positioned(words_all, merge_words=True, paged=True)
    return rows or (best or []), info


DATE_RX = re.compile(r"(?<!\d)(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})(?!\d)")
ORDER_RX = re.compile(r"(?:naro[čc]ilnica|naro[čc]ilo|bestellung|purchase\s+order|order)\s*(?:št\.?|stevilka|številka|nr\.?|no\.?|nummer)?"
                      r"\s*[:#]?\s*([A-Z]{0,4}[\d][\w/.\-]*\d)", re.I)
DUE_RX = re.compile(r"(?:datum\s+dobave|rok\s+dobave|dobavni\s+rok|liefertermin|lieferdatum|delivery\s+date)[^:\n]{0,60}:?\s*"
                    r"(\d{1,2}\.\s?\d{1,2}\.\s?\d{4})", re.I)


def _date(t):
    """'8. 1. 2027' -> '2027-01-08' ('' when it is no date)"""
    m = DATE_RX.search(str(t or ""))
    if not m:
        return ""
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        from datetime import date
        return date(y, mo, d).isoformat()
    except ValueError:
        return ""


def pdf_info(pdf, listed=None):
    """What an order on paper says besides its lines: the customer's order number, the delivery date and the text
    of its letterhead (to find the company that sent it). -> {"order": {...}, "letterhead": text, "list": bool}"""
    info = {"list": bool(listed), "order": {}, "letterhead": "", "dates": (listed or {}).get("dates") or []}
    try:
        p1 = pdf.pages[0]
        text = p1.extract_text() or ""
        top = (listed or {}).get("header_top") or p1.height * 0.4
        info["letterhead"] = " ".join(w["text"] for w in p1.extract_words() if w["top"] < top)[:3000]
    except Exception:  # noqa – a page that can't give its text: no extra information, the lines still come
        return info
    o = info["order"]
    m = ORDER_RX.search(text)
    if m:
        o["ref"] = m.group(1)[:40]
    m = DUE_RX.search(text)
    due = _date(m.group(1)) if m else ""
    dates = sorted({d for d in (listed or {}).get("dates") or [] if d})
    if dates:
        o["line_dates"] = dates
    if not due and dates:
        due = dates[0]        # the earliest a line is due
    if due:
        o["due_date"] = due
    return info


# ---------------------------------------------------------------- DXF
_MTEXT_CODES = re.compile(r"\\[ACcFfHhLlOoQqTtWw][^;\\]*;|\\[LlOoKk]|[{}]")


def clean_mtext(s):
    s = s.replace("\\P", " ").replace("\\~", " ")
    s = _MTEXT_CODES.sub("", s)
    s = re.sub(r"%%[cC]", "Ø", s)
    s = re.sub(r"%%[dD]", "°", s)
    s = re.sub(r"%%[pP]", "±", s)
    s = re.sub(r"\\U\+([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), s)
    return re.sub(r"\s+", " ", s).strip()


def _dxf_pairs(text):
    lines = text.splitlines()
    for i in range(0, len(lines) - 1, 2):
        try:
            yield int(lines[i].strip()), lines[i + 1].rstrip("\r")
        except ValueError:
            continue


def read_dxf(data):
    """Collect TEXT / MTEXT / ATTRIB with positions (block contents placed by INSERT),
    then rebuild the parts-list table. -> (rows, title_info)"""
    if data[:22] == b"AutoCAD Binary DXF\r\n\x1a\x00":
        raise ValueError("Binarni DXF ni podprt – shrani risbo kot ASCII DXF.")
    text = _decode(data)
    blocks, texts, inserts, attribs = {}, [], [], []
    section = None
    cur_block = None
    ent = None

    def flush():
        nonlocal ent
        if not ent:
            return
        t = ent
        ent = None
        if t["type"] in ("TEXT", "MTEXT", "ATTRIB", "ATTDEF") and t.get("text"):
            item = {"x": t.get("x", 0.0), "y": t.get("y", 0.0), "h": t.get("h", 2.5), "text": clean_mtext(t["text"]),
                    "tag": t.get("tag", "")}
            if t["type"] == "ATTDEF":
                return
            if section == "BLOCKS" and cur_block is not None and t["type"] != "ATTRIB":
                blocks.setdefault(cur_block, []).append(item)
            elif section == "ENTITIES":
                (attribs if t["type"] == "ATTRIB" else texts).append(item)
        elif t["type"] == "INSERT" and section == "ENTITIES":
            inserts.append(t)
        elif t["type"] == "INSERT" and section == "BLOCKS" and cur_block is not None:
            blocks.setdefault(cur_block, []).append({"insert": t})   # a block inside a block (Inventor DWG views)

    for code, val in _dxf_pairs(text):
        if code == 0:
            flush()
            v = val.strip()
            if v == "SECTION":
                section = "?"
                continue
            if v == "ENDSEC":
                section = None
                continue
            if v == "BLOCK":
                cur_block = ""
                continue
            if v == "ENDBLK":
                cur_block = None
                continue
            ent = {"type": v}
            continue
        if section == "?" and code == 2:
            section = val.strip()
            continue
        if cur_block == "" and code == 2 and ent is None:
            cur_block = val.strip()
            continue
        if ent is None:
            continue
        if code == 1:
            ent["text"] = ent.get("text", "") + val
        elif code == 3 and ent["type"] == "MTEXT":
            ent["text"] = ent.get("text", "") + val
        elif code == 2:
            if ent["type"] == "INSERT":
                ent["block"] = val.strip()
            else:
                ent["tag"] = val.strip()
        elif code == 10:
            ent["x"] = float(val)
        elif code == 20:
            ent["y"] = float(val)
        elif code == 40:
            ent["h"] = float(val) if ent["type"] != "INSERT" else ent.get("h", 2.5)
        elif code == 50 and ent["type"] == "INSERT":
            ent["rot"] = float(val)
        elif code == 41 and ent["type"] == "INSERT":
            ent["sx"] = float(val)
        elif code == 42 and ent["type"] == "INSERT":
            ent["sy"] = float(val)
    flush()
    items = list(texts) + list(attribs)
    # texts inside blocks, also blocks placed inside blocks (Inventor puts views and the parts list in nested blocks)
    import math

    def place(block, tf, sc, depth):
        if depth > 8:
            return
        for b in blocks.get(block, []):
            if "insert" in b:
                place(b["insert"].get("block", ""), _compose(tf, b["insert"]), sc * abs(b["insert"].get("sy", 1.0)), depth + 1)
            else:
                x, y = tf((b["x"], b["y"]))
                items.append({"x": x, "y": y, "h": b["h"] * sc, "text": b["text"], "tag": ""})

    def _compose(outer, ins):
        bx, by = ins.get("x", 0.0), ins.get("y", 0.0)
        sx, sy = ins.get("sx", 1.0), ins.get("sy", 1.0)
        a = math.radians(ins.get("rot", 0.0))
        ca, sa = math.cos(a), math.sin(a)
        return lambda p: outer((bx + p[0] * sx * ca - p[1] * sy * sa, by + p[0] * sx * sa + p[1] * sy * ca))

    for ins in inserts:
        place(ins.get("block", ""), _compose(lambda p: p, ins), abs(ins.get("sy", 1.0)), 0)
    # Inventor sheets: the views, the title block and the parts list are blocks (*I12, *I14 …) that the paper space
    # uses, but a converter may not write the paper space itself. If nothing readable came out, use every block
    # that no other block places, as it is (Inventor draws them all at 0,0 on the sheet).
    used = {b["insert"].get("block", "") for bl in blocks.values() for b in bl if "insert" in b} | {i.get("block", "") for i in inserts}
    roots = [n for n in blocks if n not in used and n.upper() != "*MODEL_SPACE"]
    paper = [n for n in roots if n.upper().startswith("*PAPER_SPACE")]
    for n in paper:
        place(n, lambda p: p, 1.0, 0)
    if detect_header(rows_from_positioned(list(items)))[0] is None:
        for n in roots:
            if n not in paper:
                place(n, lambda p: p, 1.0, 0)
    title = {}
    for a in attribs:
        tag = hnorm(a["tag"])
        if not a["text"]:
            continue
        if any(k in tag for k in ("DWGNO", "ZEICHNUNGSNR", "ZEICHNUNGSNUMMER", "DRAWINGNO", "STRISBE", "ŠTRISBE", "DRAWINGNUMBER")):
            title.setdefault("drawing_no", a["text"])
        elif any(k in tag for k in ("BENENNUNG", "TITLE", "NAZIV", "DESCRIPTION", "TITEL")):
            title.setdefault("drawing_name", a["text"])
        elif tag in ("REV", "REVISION", "INDEX", "ÄNDERUNG", "REVIZIJA"):
            title.setdefault("revision", a["text"])
    # plain title block: a label text with the value right of it (same line) or just below it
    labels = {"drawing_no": ("STEVILKARISBE", "STRISBE", "DRAWINGNO", "DRAWINGNUMBER", "DWGNO", "ZEICHNUNGSNR",
                             "ZEICHNUNGSNUMMER", "RISBA"),
              "drawing_name": ("NAZIVRISBE", "BENENNUNG", "TITLE", "TITEL", "DESCRIPTION")}
    plain = [t for t in items if t.get("text")]
    for key, words in labels.items():
        if key in title:
            continue
        for t in plain:
            lab = hnorm(t["text"]).replace("Š", "S").rstrip(":")
            if lab not in words:
                continue
            h = t.get("h") or 2.5
            right = [o for o in plain if o is not t and abs(o["y"] - t["y"]) < h * 0.8 and 0 < o["x"] - t["x"] < 60 * h]
            below = [o for o in plain if o is not t and 0 < t["y"] - o["y"] < h * 3 and abs(o["x"] - t["x"]) < 10 * h]
            ok = (lambda o: re.search(r"\d", o["text"])) if key == "drawing_no" else (lambda o: True)
            cand = sorted(filter(ok, right), key=lambda o: o["x"]) or sorted(filter(ok, below), key=lambda o: t["y"] - o["y"])
            if cand and hnorm(cand[0]["text"]).rstrip(":") not in sum(labels.values(), ()):
                title[key] = cand[0]["text"].strip()
                break
    return rows_from_positioned(items), title


def _group_lines(items, h, merge_words):
    items = sorted(items, key=lambda i: -i["y"])
    lines, cur = [], []
    for it in items:
        if cur and abs(cur[0]["y"] - it["y"]) > 0.6 * h:
            lines.append(cur)
            cur = []
        cur.append(it)
    if cur:
        lines.append(cur)
    for ln in lines:
        ln.sort(key=lambda i: i["x"])
    if merge_words:  # PDF words -> phrases
        merged = []
        for ln in lines:
            out = []
            for w in ln:
                if out and w["x"] - out[-1]["x2"] < 0.6 * h:
                    out[-1] = dict(out[-1], text=out[-1]["text"] + " " + w["text"], x2=w["x"] + len(w["text"]) * h * 0.5)
                else:
                    out.append(dict(w, x2=w["x"] + len(w["text"]) * h * 0.5))
            merged.append(out)
        lines = merged
    return lines


def _best_header(lines):
    best_i, best_s = None, 1
    for i, ln in enumerate(lines):
        s, _ = _header_score([c["text"] for c in ln])
        if s > best_s:
            best_i, best_s = i, s
    return best_i


def _align(cx, hx, spans=None):
    """Columns found in the data (left x of each) -> header cells, in order, as close as possible.
    Header labels are often centred over their column, so nearest-x alone is not enough.
    spans: (from, to) of each data column's texts – a header standing over them is at distance 0."""
    n, m = len(cx), len(hx)
    if not n or not m:
        return None
    INF = float("inf")
    if spans:
        def dist(i, j):
            a, b = spans[i]
            return 0.0 if a <= hx[j] <= b else min(abs(hx[j] - a), abs(hx[j] - b))
    else:
        dist = lambda i, j: abs(cx[i] - hx[j])
    if n <= m:   # each data column gets its own header cell
        d = [[INF] * (m + 1) for _ in range(n + 1)]
        d[0] = [0.0] * (m + 1)
        for i in range(1, n + 1):
            for j in range(i, m + 1):
                d[i][j] = min(d[i][j - 1], d[i - 1][j - 1] + dist(i - 1, j - 1))
        out, j = [0] * n, m
        for i in range(n, 0, -1):
            while j > i and d[i][j] == d[i][j - 1]:
                j -= 1
            out[i - 1] = j - 1
            j -= 1
        return out
    # more data columns than header cells: each goes to the nearest header, keeping the order
    out, last = [], 0
    for i in range(n):
        k = min(range(last, m), key=lambda j: dist(i, j))
        out.append(k)
        last = k
    return out


def rows_from_positioned(items, merge_words=False, paged=False):
    """Rebuild a table from positioned texts: find the header row, use its cells
    as column anchors, read the rows next to it (above or below).
    paged (PDF, items carry 'page'): a list without table lines printed over several pages goes on at the top
    of the next pages in the same columns – with or without the header printed again, under a page title."""
    items = [i for i in items if i["text"].strip()]
    if not items:
        return []
    hs = sorted(i["h"] or 2.5 for i in items)
    h = hs[len(hs) // 2] or 2.5
    lines = _group_lines(items, h, merge_words)
    best_i = _best_header(lines)
    if best_i is None:
        return [[c["text"] for c in ln] for ln in lines]
    # only the table's width: texts of the drawing beside it (dimensions, balloons) must not mix in
    rec = [c for c in lines[best_i] if _field_for(c["text"])]
    lo, hi = min(c["x"] for c in rec) - 3 * h, max(c["x"] for c in rec) + 20 * h
    hy = lines[best_i][0]["y"]
    lines = _group_lines([i for i in items if lo <= i["x"] <= hi], h, merge_words)
    best_i = min(range(len(lines)), key=lambda k: abs(lines[k][0]["y"] - hy))
    head = lines[best_i]
    xs = [c["x"] for c in head]
    bounds = [(xs[k] + xs[k + 1]) / 2 for k in range(len(xs) - 1)]

    def col_of(x):
        for k, b in enumerate(bounds):
            if x < b - h * 0.3:
                return k
        return len(xs) - 1

    ncols = lambda ln: len({col_of(c["x"]) for c in ln})

    def join(a, b):
        """One table row written on several text lines (a cell wrapped in two): top line first."""
        return a + b if a[0]["y"] >= b[0]["y"] else b + a

    def run(direction):
        out, prev_y = [], head[0]["y"]
        gap = None
        pend = None     # a wrapped cell's line that belongs to the next row
        rh = None       # text height of the table's rows: the title block under it is written smaller or bigger
        j = best_i + direction
        while 0 <= j < len(lines):
            ln = lines[j]
            y = ln[0]["y"]
            d = abs(prev_y - y)
            if gap is None:
                gap = d
            if d > max(gap * 2.5, h * 4):
                break
            lh = sorted(c.get("h") or h for c in ln)[len(ln) // 2]
            if rh and abs(lh - rh) > 0.2 * rh:
                break
            if _header_score([c["text"] for c in ln])[0] >= 2:
                break          # another header (the title block's own table, an older parts list): the list ended
            if ncols(ln) < 2:
                # a cell on two lines ('Vijačnica fi200/… d=5' / 'LEVA'): it goes to the closer full row, if one is close
                k = j + direction
                dn = abs(y - lines[k][0]["y"]) if 0 <= k < len(lines) and ncols(lines[k]) >= 2 else None
                dp = abs(prev_y - y) if out else None
                if dn is not None and dn <= 1.5 * h and (dp is None or dn < dp):
                    pend = join(pend, ln) if pend else ln
                elif dp is not None and dp <= 1.5 * h:
                    out[-1] = join(out[-1], ln)
                else:
                    break
                j += direction
                continue
            if pend:
                ln, pend = join(pend, ln), None
            rh = rh or lh
            out.append(ln)
            prev_y = y
            j += direction
        return out

    below, above = run(1), run(-1)
    body = below if len(below) >= len(above) else list(reversed(above))
    # columns as the data sits (left x of the cells), matched to the header cells in order
    col = col_of
    data = sorted((c["x"], c["x"] + len(c["text"]) * 0.6 * (c.get("h") or h), r) for r, ln in enumerate(body) for c in ln)
    clusters, ends, inrow = [], [], []
    for x, e, r in data:
        if clusters and x - clusters[-1][-1] <= 1.2 * h:
            clusters[-1].append(x)
            ends[-1] = max(ends[-1], e)
            inrow[-1].add(r)
        else:
            clusters.append([x])
            ends.append(e)
            inrow.append({r})
    # texts of one column that start at different places ('Hardox 400' / 'St 37-2' centred): they overlap, are
    # closest to the same header cell and never stand in the same row -> one column
    near = lambda x: min(range(len(xs)), key=lambda k: abs(x - xs[k]))
    k = 1
    while k < len(clusters):
        if clusters[k][0] < ends[k - 1] and not (inrow[k] & inrow[k - 1]) \
                and near(sum(clusters[k]) / len(clusters[k])) == near(sum(clusters[k - 1]) / len(clusters[k - 1])):
            clusters[k - 1] += clusters.pop(k)
            ends[k - 1] = max(ends[k - 1], ends.pop(k))
            inrow[k - 1] |= inrow.pop(k)
        else:
            k += 1
    if body and len(clusters) <= 3 * len(xs):
        starts = [cl[0] for cl in clusters]
        amap = _align([sum(cl) / len(cl) for cl in clusters], xs, [(cl[0], e) for cl, e in zip(clusters, ends)])
        if amap is not None:
            def col(x):
                k = max(i for i, st in enumerate(starts) if st <= x + 1e-9) if x >= starts[0] else 0
                return amap[k]

    def to_row(ln):
        r = [""] * len(xs)
        for c in ln:
            k = col(c["x"])
            r[k] = (r[k] + " " + c["text"]).strip()
        return r

    if paged and body is below and body and "page" in head[0]:
        last_page = max(c.get("page", 0) for ln in body for c in ln)
        pages = sorted({i["page"] for i in items if i.get("page", 0) > last_page})
        widths = sorted(len({col_of(c["x"]) for c in ln}) for ln in body)
        need = max(2, int(widths[len(widths) // 2] * 0.6 + 0.999))   # a data line fills most of the usual columns
        for pg in pages:
            if pg != last_page + 1:
                break
            plines = _group_lines([i for i in items if i.get("page") == pg and lo <= i["x"] <= hi], h, merge_words)
            got, prev_y, gap = [], None, None
            for ln in plines:
                ncol = len({col_of(c["x"]) for c in ln})
                big = max((c.get("h") or h) for c in ln) > 1.25 * h
                if not got and (ncol < need or big or _header_score([c["text"] for c in ln])[0] >= 2):
                    continue          # page title, the header printed again
                y = ln[0]["y"]
                if got:
                    d = abs(prev_y - y)
                    gap = gap or d
                    if d > max(gap * 2.5, h * 4) or ncol < 2:
                        break
                got.append(ln)
                prev_y = y
            if not got:
                break
            body = body + got
            last_page = pg

    return [[c["text"] for c in head]] + [to_row(ln) for ln in body]


# ---------------------------------------------------------------- header + mapping
def _field_for(text):
    t = hnorm(text)
    if not t:
        return None
    for f, keys in FIELDS.items():
        for k in keys:
            if t == hnorm(k):
                return f
    # a header word inside a longer cell: at the start of one of its words ('Masa 1 kos', 'Naziv - oblika …'),
    # or anywhere in a short cell ('Blechdicke'); a sentence beside the table ('purpose is NOT PERMITTED') is no header
    words = [hnorm(w) for w in re.split(r"[\s.\-_/:()\[\],;]+", str(text).upper()) if w]
    for i in range(len(words)):   # the first word that names a field decides ('Masa 1 kos' is a mass);
        rest = "".join(words[i:])    # a name of several words counts too ('Standard / Št. risbe')
        for f, keys in FIELDS.items():
            for k in keys:
                kk = hnorm(k)
                if len(kk) >= 3 and rest.startswith(kk):
                    return f
    if len(t) <= 14:
        for f, keys in FIELDS.items():
            for k in keys:
                kk = hnorm(k)
                if len(kk) >= 3 and kk in t:
                    return f
    return None


def _header_score(row):
    fields = [_field_for(c) for c in row]
    found = {f for f in fields if f}
    return len(found), fields


def detect_header(rows):
    best = (0, None, None)
    for i, r in enumerate(rows[:40]):
        s, fields = _header_score(r)
        if s > best[0]:
            best = (s, i, fields)
    if best[0] < 2:
        return None, {}
    mapping, used = {}, set()
    for k, f in enumerate(best[2]):
        if f and f not in used:
            mapping[k] = f
            used.add(f)
    return best[1], mapping


def signature(header_cells):
    return "|".join(hnorm(c) for c in header_cells)


# ---------------------------------------------------------------- old KOSOVNICA
def is_legacy(sheets):
    for sh in sheets:
        name, rows = sh[0], sh[1]
        for r in rows[:6]:
            t = [hnorm(c) for c in r[:8]]
            if len(t) > 5 and t[0] == "POZ" and t[5] == "NAZIV":
                return name, rows
    return None


RING = re.compile(r"^\s*[DØ]\s*([\d.,]+)\s*(?:/\s*[dDØ]?\s*([\d.,]+))?\s*$")


def parse_legacy(rows, divide=True):
    """Old KOSOVNICA layout: header rows (drawing in B, name in H) followed by positions."""
    drawings, machine_lines, current = [], [], None
    warnings, machine_name = [], ""
    for idx, raw in enumerate(rows[3:], start=4):
        r = [(raw[i] if i < len(raw) else "") for i in range(21)]
        pos, number, qty, mat = r[0], r[1], snum(r[3]), r[5]
        h_text = r[7]
        if not mat:
            if number or (h_text and not pos):
                if not number and not drawings and not machine_lines:
                    machine_name = machine_name or h_text
                    continue
                current = {"drawing_no": number or f"BREZ-ŠT-{len(drawings) + 1:02d}", "name": h_text,
                           "qty": qty or 1.0, "lines": [], "generated": not number}
                drawings.append(current)
            continue
        corr = fnum(r[17])
        line = {"pos": pos, "naziv_raw": mat, "mat_raw": r[9], "qty": qty or 0.0, "corr": abs(corr) if corr else corr,
                "qwarn": [f"korekcija {corr:g} je bila negativna – vpisano {abs(corr):g}, preveri"] if corr and corr < 0 else [],
                "length": None, "width": None, "d_out": None, "d_in": None, "old_net": fnum(r[10]),
                "unit_mass": fnum(r[6]), "calc": (r[19] or "").upper() or None}
        m = RING.match(h_text or "")
        if m and not re.fullmatch(r"[\d.,]+", h_text):
            line["d_out"], line["d_in"] = fnum(m.group(1)), fnum(m.group(2)) or 0.0
        else:
            line["length"], line["width"] = fnum(h_text), fnum(r[8])
        if divide and current and current["qty"] not in (0, 1):
            per = line["qty"] / current["qty"]
            if abs(per - round(per)) > 1e-9:
                warnings.append(f"Vrstica {idx}: {line['qty']:g} kos ni deljivo s {current['qty']:g} ({current['drawing_no']}).")
            line["qty"] = per
        (current["lines"] if current else machine_lines).append(line)
    return {"machine_name": machine_name, "machine_lines": machine_lines, "drawings": drawings, "warnings": warnings}


# ---------------------------------------------------------------- rows -> lines
def parse_dims(text):
    """'50x40' -> (50, 40); 'L=1250' -> (1250, None); 'Ø380/60' -> ring."""
    t = str(text or "").upper().replace("×", "X").replace(",", ".").strip()
    if not t:
        return {}
    m = re.match(r"^[ØD]\s*(\d+(?:\.\d+)?)\s*(?:/\s*[ØD]?\s*(\d+(?:\.\d+)?))?$", t)
    if m:
        return {"d_out": float(m.group(1)), "d_in": float(m.group(2) or 0)}
    m = re.search(r"L\s*=\s*(\d+(?:\.\d+)?)", t)
    if m:
        return {"length": float(m.group(1))}
    nums = re.findall(r"\d+(?:\.\d+)?", t)
    if len(nums) >= 2 and "X" in t:
        return {"length": float(nums[0]), "width": float(nums[1])}
    if len(nums) == 1:
        return {"length": float(nums[0])}
    return {}


def _row_has(r, words):
    """Does any cell of the row contain one of the words (case, spaces and dots ignored)?"""
    if not words:
        return False
    t = hnorm(" ".join(c if isinstance(c, str) else cell(c) for c in r))
    return any(w and w in t for w in words)


def _replacer(pairs):
    """Company words -> ours ('Flachstahl = lama'): whole words, case ignored. -> function(text) or None"""
    subs = []
    for a, b in pairs or []:
        a = str(a or "").strip()
        if not a:
            continue
        if a[:3].lower() == "re:":   # a pattern for whole notations: 're:Kotnik enak\. 0*(\d+)x(\d+) = L \1x\1x\2'
            rx = _rule_rx(a)
            if rx:
                subs.append((rx, _rule_tpl(b)))
            continue
        rx = re.escape(a)
        if re.match(r"\w", a):
            rx = r"(?<!\w)" + rx
        if re.search(r"\w$", a):
            rx += r"(?!\w)"
        b = str(b or "").strip()
        subs.append((re.compile(rx, re.I), lambda _m, b=b: b))
    if not subs:
        return None

    def run(text):
        t = str(text or "")
        if len(t) > 300:         # a name, not a page of text: the rules are for short names
            return t
        for rx, b in subs:
            try:
                t = rx.sub(b, t)
            except (re.error, IndexError):
                pass
        return re.sub(r"\s+", " ", t).strip()
    return run


def _rule_rx(a):
    try:
        return re.compile(a[3:].strip(), re.I)
    except re.error:
        return None


def _rule_tpl(b):
    b = str(b or "").strip()
    return lambda m: m.expand(b)


def _nested_repeat(p):
    """A repeated group that repeats inside ('(a+)+', '(\\d*x)*'): such patterns can take forever on a long name."""
    stack, i, n = [], 0, len(p)
    rep = lambda j: j < n and (p[j] in "*+" or (p[j] == "{" and re.match(r"\{\d*,\d*\}", p[j:]) and not re.match(r"\{\d+\}", p[j:])))
    inner = []          # per open group: does it repeat something inside
    while i < n:
        c = p[i]
        if c == "\\":
            i += 2
            if inner and rep(i):
                inner[-1] = True
            continue
        if c == "[":
            j = p.find("]", i + 2)
            i = j + 1 if j > 0 else n
            if inner and rep(i):
                inner[-1] = True
            continue
        if c == "(":
            stack.append(i)
            inner.append(False)
        elif c == ")" and stack:
            stack.pop()
            had = inner.pop()
            if had and rep(i + 1):
                return True
            if inner and (had or rep(i + 1)):
                inner[-1] = True
        elif inner and rep(i + 1) and c not in "|":
            inner[-1] = True
        i += 1
    return False


_PROBE = r"""
import json, re, sys
units = ["a", "1", "a1", "1x", "a ", "1,", "x1 ", "8x50 ", "\u00d8", " -", "..", "aA", "1.", "x", "-1", "L 5"]
probes = []
for u in units:
    t = u * (300 // len(u))
    probes += [t, t[:-1] + "!", t[:-1] + "\n"]
for i, p in enumerate(json.loads(sys.stdin.read())):
    rx = re.compile(p, re.I)
    for t in probes:
        rx.search(t)
    print(i, flush=True)
"""


def slow_patterns(pats, budget=2.0):
    """Patterns that take too long on a long name (tried on worst-case texts in a separate process, so a pattern that
    never ends does not stop the server). -> set of the slow ones"""
    import subprocess
    import sys
    slow, todo = set(), [p for p in dict.fromkeys(pats) if p]
    while todo:
        try:
            subprocess.run([sys.executable, "-I", "-c", _PROBE], input=json.dumps(todo), capture_output=True, text=True,
                           timeout=budget, check=True)
            break
        except subprocess.TimeoutExpired as e:
            out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
            k = len(out.split())
            slow.add(todo[k])
            todo = todo[k + 1:]
        except (OSError, subprocess.CalledProcessError):
            break           # no way to try them here: the other checks stay
    return slow


def rule_error(pair, probe=True):
    """Why a 're:' rule can't be used (shown when the company is saved), or ''."""
    a, b = pair
    if str(a)[:3].lower() != "re:":
        return ""
    if not str(a)[3:].strip():
        return "vzorec re: je prazen"
    rx = _rule_rx(a)
    if not rx:
        return f"»{a}« ni veljaven vzorec"
    if _nested_repeat(str(a)[3:]):
        return f"»{a}« ponavlja skupino, ki se že sama ponavlja (npr. (\\d+)+) – tak vzorec lahko ustavi strežnik"
    if probe and slow_patterns([str(a)[3:].strip()]):
        return f"»{a}« je pri dolgem nazivu prepočasen – tak vzorec lahko ustavi strežnik"
    for k in re.findall(r"\\(\d+)|\\g<(\d+)>", str(b)):
        n = int(k[0] or k[1])
        if n > rx.groups:
            return f"»{b}« uporablja skupino {n}, vzorec »{a}« jih ima {rx.groups}"
    return ""


UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0}

_N = r"(\d+(?:[.,]\d+)?)"
_SHEET = r"(PL\.?|PLOČEVINA|PLOCEVINA|PLOŠČA|PLOSCA|BL\.?|BLECH|PLATE)"
_DISC_DT = re.compile(r"^" + _SHEET + r"\s*(?:FI|Ø|⌀|D(?=\s*\d))\s*" + _N + r"(?:\s*/\s*(?:FI|Ø|⌀|D)?\s*" + _N + r")?\s*[X×*]\s*(?:T\s*=\s*)?" + _N + r"\s*$", re.I)
_DISC_TD = re.compile(r"^" + _SHEET + r"\s*(?:T\s*=\s*)?" + _N + r"\s*[X×*]\s*(?:FI|Ø|⌀)\s*" + _N + r"(?:\s*/\s*(?:FI|Ø|⌀)?\s*" + _N + r")?\s*$", re.I)


def _disc(name):
    """A round sheet part written in the name: 'Pl. fi180x10' / 'PL 10 x Ø180' / 'Pl. fi200/fi60x5'
    -> {"naziv": "Pl. 10", "d_out": 180, "d_in": 0} (the sheet and the ring sizes) or None."""
    t = str(name or "").strip()
    f = lambda v: float(v.replace(",", ".")) if v else 0.0
    m = _DISC_DT.match(t)
    if m:
        w, do, di, th = m.groups()
    else:
        m = _DISC_TD.match(t)
        if not m:
            return None
        w, th, do, di = m.groups()
    if f(do) <= f(th) or (di and f(di) >= f(do)):
        return None
    return {"naziv": f"{w} {th}", "d_out": f(do), "d_in": f(di)}


# usual sheet thicknesses: in 'Pl. 120x58x6' the smallest of these is the thickness, wherever it is written
STD_THICK = (1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 35, 40, 50)
_SHEET3 = re.compile(r"^" + _SHEET + r"\s*" + _N + r"\s*[X×*]\s*" + _N + r"\s*[X×*]\s*" + _N + r"\s*$", re.I)


def _sheet_order(name):
    """'Pl. 120x58x6' -> {"naziv": "Pl. 6", "length": 120, "width": 58}: the thickness is the smallest number when it
    is a usual thickness and not written first; None when the name is already 'PL t x a x b' or not a sheet."""
    m = _SHEET3.match(str(name or "").strip())
    if not m:
        return None
    w, *raw = m.groups()
    nums = [float(v.replace(",", ".")) for v in raw]
    t = min(nums)
    k = nums.index(t)
    if k == 0 or nums[0] == t or t not in STD_THICK:
        return None
    rest = [raw[i] for i in range(3) if i != k]
    f = lambda v: float(v.replace(",", "."))
    return {"naziv": f"{w} {raw[k]}", "length": f(rest[0]), "width": f(rest[1])}


def table_to_lines(rows, header_i, mapping, rules=None, purpose="artikel"):
    rules = rules or {}
    skip = [hnorm(w) for w in rules.get("skip") or [] if hnorm(w)]
    stop = [hnorm(w) for w in rules.get("stop") or [] if hnorm(w)]
    words = _replacer(rules.get("replace")) if purpose == "artikel" else None
    unit = UNITS.get(rules.get("unit") or "mm", 1.0)
    out = []
    for r in rows[header_i + 1:]:
        if _row_has(r, stop):
            break
        if _row_has(r, skip):
            continue
        d = {}
        for k, f in mapping.items():
            if f and k < len(r):
                d[f] = r[k] if isinstance(r[k], str) else cell(r[k])   # readers give text; numbers from elsewhere too
        if not any(str(v).strip() for v in d.values()):
            continue
        th = str(d.get("thick") or "").strip()
        if th and purpose == "artikel" and d.get("naziv"):
            # thickness in its own column: 'Blech' + '5' -> 'Blech 5' (not when the name already has that number)
            tn = th.replace(",", ".")
            if not re.search(r"(?<![\d.,])" + re.escape(tn).replace(r"\.", "[.,]") + r"(?![\d.,])", str(d["naziv"])):
                d["naziv"] = f"{d['naziv']} {th}"
        if words:
            for f in ("naziv", "mat"):
                if d.get(f):
                    d[f] = words(d[f])
        free = purpose == "artikel" and not d.get("dims") and not d.get("length") and not d.get("width")
        disc = (_disc(d.get("naziv")) or _sheet_order(d.get("naziv"))) if free else None
        if disc:
            d["naziv"] = disc.pop("naziv")
        if not (d.get("naziv") or d.get("drawing_no") or d.get("artikel_no")):
            continue
        qraw = str(d.get("qty") if d.get("qty") is not None else "").strip()
        qty = snum(qraw)
        warn = []
        if (fnum(d.get("corr")) or 0) < 0:
            warn.append(f"korekcija {fnum(d.get('corr')):g} je bila negativna – vpisano {abs(fnum(d.get('corr'))):g}, preveri")
        if qraw and (qty is None or qty <= 0):
            warn.append(f"količina »{qraw[:20]}« ni prebrana – vpisano 1, preveri")
        for f, lab in (("length", "dolžina"), ("width", "širina")):
            v = str(d.get(f) if d.get(f) is not None else "").strip()
            if v and snum(v) is None:
                warn.append(f"{lab} »{v[:20]}« ni prebrana – preveri")
        line = {"pos": d.get("pos", ""), "naziv_raw": d.get("naziv", ""), "mat_raw": d.get("mat", ""),
                "qty": qty if qty and qty > 0 else 1.0, "length": snum(d.get("length")), "width": snum(d.get("width")),
                "d_out": None, "d_in": None, "corr": abs(fnum(d.get("corr")) or 0) or fnum(d.get("corr")), "note": d.get("note", ""),
                "drawing_no": d.get("drawing_no", ""), "artikel_no": d.get("artikel_no", ""),
                "cells": r, "qwarn": warn}
        dims = disc or parse_dims(d.get("dims", ""))
        if not dims and line["length"] is None:
            m = re.search(r"\bL\s*=\s*(\d+(?:[.,]\d+)?)", line["naziv_raw"] or "", re.I)
            if m:
                dims = {"length": fnum(m.group(1))}
                line["naziv_raw"] = re.sub(r"\s*\bL\s*=\s*\d+(?:[.,]\d+)?", "", line["naziv_raw"], flags=re.I).strip()
        for k, v in dims.items():
            if line.get(k) is None:
                line[k] = v
        if unit != 1.0:
            for k in ("length", "width", "d_out", "d_in"):
                if line.get(k) is not None:
                    line[k] = round(line[k] * unit, 6)
        out.append(line)
    return out


def propose(lines, matcher, groups):
    """Attach a material proposal to each imported line."""
    for ln in lines:
        m, status, cands, info = matcher.match_row(ln.get("naziv_raw"), ln.get("mat_raw"))
        ln["status"] = status
        ln["target"] = info["target"]
        ln["group"] = info["group"]
        ln["color"] = info["color"]
        ln["notice"] = info["notice"]
        ln["fallback"] = info["fallback"]
        if info["fallback"] and status in ("ok", "ambiguous") and recog.GRADE_CHECK:
            # special rule: the drawing names a material we don't know – don't let it pass as plain steel unnoticed
            ln["status"] = "ambiguous"
            ln["notice"] = ((ln["notice"] + " · ") if ln["notice"] else "") + f"material »{ln.get('mat_raw') or ''}« ni prepoznan – preveri"
        if ln.get("qwarn"):
            ln["notice"] = " · ".join(([ln["notice"]] if ln["notice"] else []) + ln["qwarn"])
            if ln["status"] == "ok":
                ln["status"] = "ambiguous"
        ln.pop("qwarn", None)
        ln["material"] = _pub(m) if m else None
        ln["candidates"] = [_pub(c) for c in cands[:8]]
        if m and not any(c["id"] == m["id"] for c in ln["candidates"]):
            ln["candidates"].insert(0, _pub(m))
        if m and ln.get("length") is None and ln.get("width") is None and ln.get("d_out") is None:
            # sizes written after the profile in the name: 'Pl. 2x150x728', 'Cev pravokotna 40x20x2 x1117'
            pi = recog.parse_shape_info(ln.get("naziv_raw") or "", ln.get("mat_raw") or "")
            tr = (pi or {}).get("trail") or []
            if tr and m["calc"] == "B":
                ln["length"], ln["width"] = (tr[0], tr[1]) if len(tr) >= 2 else (tr[0], None)
            elif tr and m["calc"] == "A":
                ln["length"] = tr[-1]
        if m and m["calc"] == "B" and ln.get("width") is None and ln.get("d_out") is None and ln.get("length") is not None:
            ln.setdefault("warn", "plošča brez širine")
        ln.pop("cells", None)
    return lines


def _pub(m):
    return {k: m.get(k) for k in ("id", "name", "ident", "mat_short", "unit_mass", "calc", "scrap")}


def store_upload(filename, data):
    """Keep an uploaded file a little while (re-mapping columns, attaching) – at most ~200 MB in memory."""
    import secrets
    tok = secrets.token_hex(8)
    with _UPLOADS_LOCK:
        UPLOADS[tok] = (filename, data)
        while len(UPLOADS) > 40 or (len(UPLOADS) > 1 and sum(len(d) for _, d in UPLOADS.values()) > 200 * 1024 * 1024):
            UPLOADS.pop(next(iter(UPLOADS)))
    return tok


# ---------------------------------------------------------------- company profiles and table layouts
# A LAYOUT (import_profiles) is one header row with its columns, saved when an import is confirmed. A COMPANY
# (import_companies) groups the layouts of one sender with its customer names (an order for that customer picks
# it) and its reading rules: rows to skip, where the list ends, their words for materials, the length unit.
KEY_FIELDS = ("naziv", "drawing_no", "artikel_no")
FIT_AUTO = 0.8       # share of a layout's named columns found in a header row to use it on its own
FIT_CHOSEN = 0.5     # … when the company is known (chosen by hand or by the order's customer)


def clean_rules(r, keep_bad=False):
    """Rules of a company profile as they are kept. keep_bad: leave broken patterns in, so saving can say why."""
    r = r if isinstance(r, dict) else {}

    def words(v):
        v = v.splitlines() if isinstance(v, str) else (v or [])
        out = []
        for w in v:
            w = re.sub(r"\s+", " ", str(w or "")).strip()[:60]
            if w and w not in out:
                out.append(w)
        return out[:50]
    rep = []
    for x in (r.get("replace") or [])[:200]:
        if isinstance(x, str):
            x = x.split(" = ", 1) if " = " in x else x.split("=", 1) if "=" in x else None
        if isinstance(x, (list, tuple)) and len(x) >= 2 and str(x[0]).strip():
            a = str(x[0]).strip()
            if not keep_bad and a[:3].lower() == "re:" and (_nested_repeat(a[3:]) or not _rule_rx(a)):
                continue           # never kept: broken, or can take forever (an imported file is not checked by hand)
            rep.append([a[:200] if a[:3].lower() == "re:" else a[:60], str(x[1]).strip()[:120]])
    unit = r.get("unit") if r.get("unit") in UNITS else "mm"
    on = r.get("order_note") if r.get("order_note") in ORDER_NOTE else "note"
    return {"skip": words(r.get("skip")), "stop": words(r.get("stop")), "replace": rep, "unit": unit,
            "order_note": on, "sklopi": parse_sklopi(r.get("sklopi")), "print": clean_print(r.get("print"))}


# where the second line under an order line's name goes (a customer's order): its note, the name, or a sklop
ORDER_NOTE = ("note", "name", "sklop")


def parse_sklopi(v):
    """Suggested sklopi as kept: [{"name": "POGON", "match": ["1561-03-*", "ET-2"]}]. Takes that list, or lines of
    text 'POGON = 1561-03-*; ET-2' (a pattern with * or ? is a drawing number, other text is found in the line's
    note or name as whole words)."""
    if isinstance(v, str):
        v = v.splitlines()
    out, seen = [], set()
    for x in (v if isinstance(v, list) else [])[:300]:
        if isinstance(x, dict):
            name, match = x.get("name"), x.get("match")
        else:
            name, _, rest = str(x or "").partition("=")
            match = rest.split(";")
        name = re.sub(r"\s+", " ", str(name or "")).strip().upper()[:60]
        if not name or name in seen:
            continue
        seen.add(name)
        m = [re.sub(r"\s+", " ", str(p or "")).strip()[:60] for p in (match if isinstance(match, list) else [])]
        out.append({"name": name, "match": list(dict.fromkeys(p for p in m if p))[:20]})
    return out


def sklop_suggestions(companies, shared, customer="", company=None):
    """The sklopi offered on an order: the order's company's own first (by its customer, or the given company id),
    then the shared ones it doesn't have. -> {"company": name or None, "sklopi": [{name, match, from}]}"""
    co = companies.get(company) if company else customer_company(companies, customer)
    out, have = [], set()
    for src, lst in (("podjetje", (co or {}).get("rules", {}).get("sklopi") or []), ("skupno", parse_sklopi(shared))):
        for s in lst:
            if s["name"] not in have:
                have.add(s["name"])
                out.append(dict(s, **{"from": src}))
    return {"company": co["name"] if co else None, "sklopi": out}


PRINT_KEYS = ("a4", "a3", "other", "inventor_only", "mirror")


def clean_print(p):
    """The company's own settings for printing its drawings; {"own": False} = the shared ones (Nastavitve → Tiskanje)."""
    p = p if isinstance(p, dict) else {}
    if not p.get("own"):
        return {"own": False}
    suf = []
    for x in re.split(r"[;,\s]+", str(p.get("mirror_suffix") or "ZR")):
        x = re.sub(r"[^0-9A-ZČŠŽ]", "", x.upper())[:10]
        if x and x not in suf:
            suf.append(x)
    try:
        copies = max(1, min(20, int(float(p.get("copies") or 1))))
    except (TypeError, ValueError):
        copies = 1
    out = {"own": True, "copies": copies, "mirror_suffix": "; ".join(suf[:5]) or "ZR"}
    for k in PRINT_KEYS:
        out[k] = bool(p.get(k, k != "other"))
    return out


EXPORT_TAG = "kosovnice-profili-podjetij"


def export_profiles(db, company_id=None):
    """Companies with their layouts (and the layouts without a company, when all are exported) for another Kosovnice."""
    comp, lays = load_companies(db), {}
    for r in db.q("SELECT signature, mapping, headers, company_id FROM import_profiles"):
        try:
            heads = json.loads(r["headers"]) if r["headers"] else (r["signature"] or "").split("|")
            mapping = json.loads(r["mapping"] or "{}")
        except ValueError:
            continue
        lays.setdefault(r["company_id"] or 0, []).append({"signature": r["signature"], "headers": heads, "mapping": mapping})
    cs = [c for c in comp.values() if company_id is None or c["id"] == company_id]
    out = {"format": EXPORT_TAG, "version": 1, "exported": now(),
           "companies": [{"name": c["name"], "customer": c["customer"], "rules": c["rules"], "layouts": lays.get(c["id"], [])}
                         for c in sorted(cs, key=lambda c: c["name"].upper())]}
    if company_id is None:
        out["layouts"] = lays.get(0, [])
    return out


def import_profiles(db, data, mode="new", who=""):
    """Profiles from export_profiles. mode: check = only count, new = add what is missing (a company that exists
    keeps its rules, gets the layouts it lacks), replace = companies and layouts of the file overwrite ours."""
    if not isinstance(data, dict) or data.get("format") != EXPORT_TAG:
        raise ValueError("To ni datoteka s profili podjetij iz Kosovnic.")
    cos = data.get("companies") if isinstance(data.get("companies"), list) else []
    free = data.get("layouts") if isinstance(data.get("layouts"), list) else []
    if len(cos) > 500 or len(free) + sum(len(c.get("layouts") or []) for c in cos if isinstance(c, dict)) > 5000:
        raise ValueError("Datoteka ima preveč profilov.")
    have = {r["name"].strip().upper(): r["id"] for r in db.q("SELECT id, name FROM import_companies")}
    lay = {r["signature"]: r for r in db.q("SELECT id, signature, company_id FROM import_profiles")}
    rep = {"companies_new": [], "companies_existing": [], "layouts_new": 0, "layouts_changed": 0, "rules_dropped": []}
    rules_of = {}
    for i, c in enumerate(cos):
        if isinstance(c, dict):
            raw = clean_rules(c.get("rules"), keep_bad=True)["replace"]
            rules_of[i] = clean_rules(c.get("rules"))
            kept = {a for a, _ in rules_of[i]["replace"]}
            rep["rules_dropped"] += [f"{c.get('name')}: {a}" for a, _ in raw if a not in kept]
    slow = slow_patterns([a[3:].strip() for r in rules_of.values() for a, _ in r["replace"] if a[:3].lower() == "re:"])
    for i, r in rules_of.items():
        for a, _ in r["replace"]:
            if a[:3].lower() == "re:" and a[3:].strip() in slow:
                rep["rules_dropped"].append(f"{cos[i].get('name')}: {a}")
        r["replace"] = [x for x in r["replace"] if not (x[0][:3].lower() == "re:" and x[0][3:].strip() in slow)]

    def layout(L, cid):
        if not isinstance(L, dict):
            return
        heads = L.get("headers") if isinstance(L.get("headers"), list) else None
        sig = signature(heads) if heads else str(L.get("signature") or "")
        try:
            mapping = {int(k): v for k, v in (L.get("mapping") or {}).items() if v in FIELDS}
        except (TypeError, ValueError, AttributeError):
            return
        if not sig or not mapping:
            return
        old = lay.get(sig)
        if old and not (mode == "replace" or (cid and not old["company_id"])):
            return
        rep["layouts_changed" if old else "layouts_new"] += 1
        if mode == "check":
            return
        if old and mode != "replace":      # ours without a company: it goes to the company of the file
            db.exec("UPDATE import_profiles SET company_id=? WHERE id=?", (cid, old["id"]))
            return
        save_profile(db, sig, mapping, headers=[str(h) for h in heads] if heads else None, company_id=cid, commit=False)
        lay[sig] = {"id": None, "signature": sig, "company_id": cid}

    for i, c in enumerate(cos):
        if not isinstance(c, dict):
            continue
        name = re.sub(r"\s+", " ", str(c.get("name") or "")).strip()[:80]
        if not name:
            continue
        cid = have.get(name.upper())
        rep["companies_existing" if cid else "companies_new"].append(name)
        if mode == "check" and not cid:
            cid = -1                       # only counting: a company that would be created
        if mode != "check":
            row = {"name": name, "customer": str(c.get("customer") or "")[:400], "updated": now(), "who": who,
                   "rules": json.dumps(rules_of[i], ensure_ascii=False)}
            if not cid:
                cid = have[name.upper()] = db.insert("import_companies", row)
            elif mode == "replace":
                db.update("import_companies", cid, row)
        for L in (c.get("layouts") if isinstance(c.get("layouts"), list) else [])[:1000]:
            layout(L, cid)
    for L in free:
        layout(L, None)
    return rep


def load_companies(db):
    out = {}
    for r in db.q("SELECT id, name, customer, rules, updated, who FROM import_companies"):
        try:
            rules = clean_rules(json.loads(r["rules"] or "{}"))
        except ValueError:
            rules = clean_rules({})
        out[r["id"]] = {"id": r["id"], "name": r["name"] or "", "customer": r["customer"] or "", "rules": rules,
                        "updated": r["updated"], "who": r["who"] or ""}
    return out


def load_layouts(db):
    out = []
    for r in db.q("SELECT id, signature, mapping, headers, company_id, updated FROM import_profiles"):
        try:
            mapping = {int(k): v for k, v in json.loads(r["mapping"] or "{}").items() if v}
            headers = json.loads(r["headers"]) if r["headers"] else None
        except ValueError:
            continue
        if not isinstance(headers, list):   # saved before 2.14: only the signature (the header cells joined)
            headers = (r["signature"] or "").split("|")
        out.append({"id": r["id"], "signature": r["signature"] or "", "mapping": mapping,
                    "headers": [hnorm(h) for h in headers], "company_id": r["company_id"] or None, "updated": r["updated"]})
    return out


_LEGAL = re.compile(r"(?<![0-9A-ZČŠŽĆĐ])(D\.?\s*O\.?\s*O|D\.?\s*D|S\.?\s*P|K\.?\s*D|GMBH|AG|KG|LTD|LLC|INC|S\.?\s*R\.?\s*L|"
                    r"S\.?\s*P\.?\s*A|D\.?\s*O\.?\s*O\.?\s*E\.?\s*L|SE|BV|SAS)\.?(?![0-9A-ZČŠŽĆĐ])")


def _cust_words(s):
    """'Strojna d.o.o. Maribor' -> ['STROJNA', 'MARIBOR']: words of a customer name without the legal form."""
    return re.findall(r"[0-9A-ZČŠŽĆĐ]+", _LEGAL.sub(" ", str(s or "").upper()))


def _cust_in(short, long):
    """Are the words of one name a run of words of the other ('BO DA' ~ 'BODA' too)? -> matched length or 0"""
    j = "".join(short)
    if len(j) < 3:
        return 0
    for a in range(len(long)):
        acc = ""
        for b in range(a, len(long)):
            acc += long[b]
            if acc == j:
                return len(j)
            if len(acc) >= len(j) or not j.startswith(acc):
                break
    return 0


def customer_company(companies, customer):
    """The company whose customer names match the order's customer ('Strojna d.o.o. Maribor' ~ 'STROJNA'), by whole
    words – 'SISTEM d.o.o.' is not 'STEM d.o.o.'. The longest match wins, then the closest name."""
    k = _cust_words(customer)
    if len("".join(k)) < 3:
        return None
    best = None
    for c in sorted(companies.values(), key=lambda c: c["id"]):
        for n in re.split(r"[;\n]", c["customer"] or ""):
            nk = _cust_words(n)
            m = max(_cust_in(nk, k), _cust_in(k, nk))
            # the longest match, then the one with fewest other words ('Strojna d.o.o.' is Strojna, not Strojna group)
            score = (m, -abs(len("".join(nk)) - len("".join(k))))
            if m and (best is None or score > best[0]):
                best = (score, c)
    return best[1] if best else None


def layout_fit(layout, row_norm, sig):
    """How well a saved layout fits a header row: 1.01 the same header, else the share of its named columns found
    (by header text, wherever they are now). -> (score, mapping for this row) or (0, None)"""
    if layout["signature"] and sig == layout["signature"]:
        return 1.01, dict(layout["mapping"])
    lh, m, used = layout["headers"], {}, set()
    named = [(i, f) for i, f in layout["mapping"].items() if i < len(lh) and lh[i]]
    if not named:
        return 0, None
    for i, f in named:
        cands = [j for j, x in enumerate(row_norm) if x == lh[i] and j not in used]
        if cands:
            j = min(cands, key=lambda j: abs(j - i))
            m[j] = f
            used.add(j)
    found = len(m)
    for i, f in layout["mapping"].items():   # a column without a header keeps its place if it is empty here too
        if (i >= len(lh) or not lh[i]) and i < len(row_norm) and not row_norm[i] and i not in used:
            m[i] = f
    if found < min(2, len(named)) or not any(f in KEY_FIELDS for f in m.values()):
        return 0, None
    return found / len(named), m


def plan_sheet(rows, layouts, companies, company=None, customer="", doc_text="", fixed=False):
    """Header row, columns and company for one sheet.
    company: None = automatic (layout by header, else the order's customer, else a company named in the paper's
    letterhead – doc_text), 0 = none, id = that company. fixed: the columns are known (an order printed as text
    lines): no saved layouts – their header is ours, the same for every sender."""
    hi, kmap = detect_header(rows)
    kscore = _header_score(rows[hi])[0] if hi is not None else 0
    plan = {"header_i": hi if hi is not None else 0, "mapping": kmap, "layout": None, "fit": 0, "company": None,
            "reason": "", "kscore": kscore}
    if company == 0:
        return plan
    cust = customer_company(companies, customer) if company is None else None
    want = company if company is not None else (cust["id"] if cust else None)
    norm = [[hnorm(c if isinstance(c, str) else cell(c)) for c in r] for r in rows[:40]]
    best = None
    for L in ([] if fixed else layouts):
        if company is not None and L["company_id"] != company:
            continue
        for i, rn in enumerate(norm):
            sc, m = layout_fit(L, rn, "|".join(rn))
            if not m:
                continue
            rank = sc + (0.15 if want and L["company_id"] == want else 0)
            if best is None or rank > best[0]:
                best = (rank, sc, L, i, m)
    if best:
        _, sc, L, i, m = best
        mine = want is not None and L["company_id"] == want
        if sc >= FIT_AUTO or (mine and sc >= FIT_CHOSEN):
            if sc <= 1:   # not the same header: columns the layout never had get their field from the header word
                kf = _header_score(rows[i])[1]
                for j, f in enumerate(kf):
                    if f and j not in m and norm[i][j] not in L["headers"] and f not in m.values():
                        m[j] = f
            plan.update(header_i=i, mapping=m, layout=L, fit=sc)
            co = companies.get(L["company_id"]) if L["company_id"] else None
            if company is not None:
                plan["reason"] = "izbrano"
            elif co and cust and co["id"] == cust["id"] and sc < FIT_AUTO:
                plan["reason"] = "kupec"
            else:
                plan["reason"] = "glava" if sc > 1 else "podobna glava"
            plan["company"] = co if company is None else companies.get(company)
            return plan
    if want is not None and companies.get(want):
        plan["company"] = companies[want]
        plan["reason"] = "izbrano" if company is not None else "kupec"
    elif company is None and doc_text:
        co = customer_company(companies, doc_text)
        if co:
            plan.update(company=co, reason="dokument")
    return plan


def _sl_date(iso):
    y, m, d = iso.split("-")
    return f"{int(d)}. {int(m)}. {y}"


def order_lines(lines, rows, pinfo, co):
    """Order lines from a customer's order: a line due on another day than the order says so in its note; the
    second line under a name goes where the company's profile says (note, name, or sklop – chosen on screen)."""
    dates = pinfo.get("dates") or []
    by_pos = {str(r[0]): d for r, d in zip(rows[1:], dates) if d} if pinfo.get("list") else {}
    due = (pinfo.get("order") or {}).get("due_date") or ""
    join = bool(co and co["rules"].get("order_note") == "name")
    for l in lines:
        if join and l.get("note"):
            l["name"] = f"{l.get('name') or ''} {l['note']}".strip()[:200]
            l["note"] = ""
        d = by_pos.get(str(l.get("pos") or ""))
        if d and due and d != due:
            l["note"] = "; ".join(x for x in (l.get("note"), f"rok {_sl_date(d)}") if x)


def order_warnings(lines, purpose):
    if purpose != "narocilo":
        return []
    seen, twice = {}, []
    for l in lines:
        k = re.sub(r"[\s\-_.]+", "", str(l.get("drawing_no") or "")).upper()
        if k:
            if k in seen and k not in twice:
                twice.append(k)
            seen.setdefault(k, []).append(str(l.get("pos") or "?"))
    return [f"Risba {next(l['drawing_no'] for l in lines if re.sub(r'[\s\-_.]+', '', str(l.get('drawing_no') or '')).upper() == k)} "
            f"je v naročilu večkrat (poz. {', '.join(seen[k])}) – preveri, ali gre za isti kos." for k in twice]


def order_head(pinfo, co):
    """For the order screen: the customer's order number, the delivery date and the customer (the company's
    first customer name) – offered to fill the order's empty fields."""
    o = dict((pinfo or {}).get("order") or {})
    if co:
        o["customer"] = next((x.strip() for x in re.split(r"[;\n]", co["customer"] or "") if x.strip()), co["name"])
    if len(o.get("line_dates") or []) > 1:
        o["dates_note"] = "Postavke imajo različne roke dobave (" + ", ".join(_sl_date(d) for d in o["line_dates"][:6]) + \
            ") – rok naročila je najzgodnejši, drugačni so v opombi postavke."
    return o


def save_profile(db, sig, mapping, headers=None, company_id=False, commit=True):
    """Remember a confirmed layout; company_id False = leave its company as it is."""
    js = json.dumps({str(k): v for k, v in mapping.items()})
    data = {"mapping": js, "updated": now()}
    if headers is not None:
        data["headers"] = json.dumps([cell(h) if not isinstance(h, str) else h for h in headers])
    if company_id is not False:
        data["company_id"] = company_id or None
    r = db.one("SELECT id FROM import_profiles WHERE signature=?", (sig,))
    if r:
        db.update("import_profiles", r["id"], data)
    else:
        db.insert("import_profiles", dict(data, signature=sig))
    if commit:
        db.commit()


def preview(db, repo, matcher, filename, data, mapping_override=None, sheet=None, purpose="artikel",
            company=None, customer="", way=None):
    """-> dict for the review panel. way: read a drawing only one way ("kos" / "sraka"), see drawing_ways."""
    sheets = read_sheets(filename, data, way if way in WAYS else None)
    title = {}
    legacy = is_legacy(sheets)
    if legacy:
        parsed = parse_legacy(legacy[1])
        if purpose == "artikel":
            lines = list(parsed["machine_lines"])
            for d in parsed["drawings"]:
                lines += d["lines"]
            res = {"kind": "legacy", "headers": [], "mapping": {}, "lines": propose(lines, matcher, repo.groups),
                   "warnings": parsed["warnings"]
                   + ([f"Datoteka vsebuje {len(parsed['drawings'])} risb – za celo napravo jo uvozi v NAROČILO."]
                      if len(parsed["drawings"]) > 1 else []),
                   "title": {"drawing_no": parsed["drawings"][0]["drawing_no"], "drawing_name": parsed["drawings"][0]["name"]}
                   if len(parsed["drawings"]) == 1 else {}}
            return res
        for d in parsed["drawings"]:
            propose(d["lines"], matcher, repo.groups)
            ex = repo.artikel_by_drawing(d["drawing_no"])
            d["exists_id"] = ex["id"] if ex else None
            # an artikel that exists only as a drawing number (typed into an order, no kosovnica yet) gets filled
            d["exists_empty"] = bool(ex) and bool(repo.empty_artikel_for(d["drawing_no"]))
        return {"kind": "legacy_order", "machine_name": parsed["machine_name"], "drawings": parsed["drawings"],
                "machine_lines": propose(parsed["machine_lines"], matcher, repo.groups), "warnings": parsed["warnings"]}
    layouts, companies = load_layouts(db), load_companies(db)
    plans = {}

    def info_of(s):
        return (s[2] or {}) if s[0] == "pdf" and len(s) > 2 else {}

    def plan_of(s):
        i = info_of(s)
        return plan_sheet(s[1], layouts, companies, company, customer, i.get("letterhead", ""), bool(i.get("list")))
    if sheet:
        sh = next((s for s in sheets if s[0] == sheet), sheets[0])
    else:  # the sheet a saved layout fits, else the one with the best header
        def rank(s):
            plans[id(s)] = pl = plan_of(s)
            return (pl["fit"], pl["kscore"])
        sh = max(sheets, key=rank)
    plan = plans.get(id(sh)) or plan_of(sh)
    rows = sh[1]
    pinfo = info_of(sh)
    if len(sh) > 2 and sh[0] != "pdf":
        title = sh[2] or {}
    header_i, mapping = plan["header_i"], plan["mapping"]
    headers = rows[header_i] if rows else []
    sig = signature(headers)
    co = plan["company"]
    if mapping_override is not None:
        mapping = {int(k): v for k, v in mapping_override.items() if v}
    lines = table_to_lines(rows, header_i, mapping, co["rules"] if co else None, purpose) if mapping else []
    if purpose == "artikel":
        lines = propose([l for l in lines if l["naziv_raw"]], matcher, repo.groups)
    else:
        for l in lines:
            a = repo.artikel_by_no(l["artikel_no"]) if l.get("artikel_no") else None
            if not a and l.get("drawing_no"):
                a = repo.artikel_by_drawing(l["drawing_no"])
            num_only = bool(re.fullmatch(r"\d{5,8}", str(l.get("drawing_no") or "").strip()))
            if not a and num_only and not l.get("artikel_no"):
                # a SAOP artikel number in the drawing-number column: link by it, the line gets the artikel's drawing
                b = repo.artikel_by_no(l["drawing_no"].strip())
                if b:
                    a, l["artikel_no"], l["drawing_no"] = b, l["drawing_no"].strip(), b["drawing_no"]
                    l.setdefault("qwarn", []).append(f"številka: »{l['artikel_no']}« je številka artikla – povezano z risbo {b['drawing_no']}")
                else:
                    l.setdefault("qwarn", []).append(f"številka: »{l['drawing_no']}« je videti kot številka artikla SAOP, ne risbe – preveri stolpec")
            if not l.get("drawing_no") and l.get("naziv_raw") and not a:
                l["drawing_no"] = ""
            l["name"] = l.get("naziv_raw", "")
            l["artikel"] = {"id": a["id"], "drawing_no": a["drawing_no"], "drawing_name": a["drawing_name"]} if a else None
            l["warn"] = [w.replace("številka: ", "", 1) for w in l.pop("qwarn", []) if w.startswith(("količina", "številka: "))]
            l.pop("cells", None)
        order_lines(lines, rows, pinfo, co)
    return {"kind": "table", "sheet": sh[0], "sheets": [s[0] for s in sheets], "headers": headers,
            "mapping": {str(k): v for k, v in mapping.items()},
            "profile_used": bool(plan["layout"]) and mapping_override is None,
            "company": {"id": co["id"], "name": co["name"], "reason": plan["reason"], "rules": co["rules"]} if co else None,
            "company_sel": "auto" if company is None else company, "customer": customer or "",
            "companies": sorted(({"id": c["id"], "name": c["name"], "customer": c["customer"]} for c in companies.values()),
                                key=lambda c: c["name"].upper()),
            "signature": "" if pinfo.get("list") else sig, "lines": lines, "warnings": ([] if mapping else
            ["Glave tabele nisem prepoznal – določi stolpce ročno."]) + order_warnings(lines, purpose), "title": title,
            "order": order_head(pinfo, co) if purpose == "narocilo" else {},
            "note_sklop": bool(co and co["rules"].get("order_note") == "sklop"),
            "fields": FIELD_LABELS}
