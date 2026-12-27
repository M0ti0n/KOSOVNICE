"""One-time conversion of the legacy "VESOLJSKA BAZA Z IDENTI.xls" into the
app's flat material table (data/materials_seed.csv).

Usage:
    python tools/convert_baza.py <List1.csv | VESOLJSKA BAZA.xls> [out.csv]

The .xls can be read directly when the optional `xlrd` package is installed.
Otherwise open the file in LibreOffice/Excel, save sheet "List1" as CSV (UTF-8,
comma separated) and pass that CSV.

Section headings in the old sheet become the `category` column; the start rows
come from the named ranges the old navigation buttons jumped to.
"""
import csv
import re
import sys
from pathlib import Path

# (first sheet row, category) - from the named ranges in the old workbook
SECTIONS = [
    (37, "Pločevina"),
    (217, "Pločevina perforirana"),
    (233, "Vibro mreže"),
    (243, "Pločevina rebrasta"),
    (252, "Pločevina rebrasta AL"),
    (256, "Pločevina solzasta"),
    (264, "Pločevina ekspandirana"),
    (284, "Okroglo polno"),
    (564, "Betonsko rebrasto"),
    (581, "Kvadratno polno"),
    (660, "Mozniki"),
    (678, "Šestrobo"),
    (724, "Lame"),
    (1109, "Hladno oblikovani profili (HOP)"),
    (1173, "Cevi kvadratne varjene"),
    (1485, "Cevi pravokotne varjene"),
    (2306, "Cevi okrogle varjene"),
    (2671, "Cevi okrogle brezšivne"),
    (3514, "Cevi colske"),
    (3586, "L kotniki enakokraki"),
    (3756, "L kotniki raznokraki"),
    (3867, "L kotniki ostri robovi"),
    (3879, "T profili"),
    (3906, "U profili (UNP/UPS)"),
    (3942, "INP profili"),
    (3963, "IPE profili"),
    (3985, "HEA profili"),
    (4014, "HEB profili"),
    (4043, "ILS profili"),
    (4062, "HLS profili"),
    (4084, "HEM profili"),
    (4113, "Nb profili"),
    (4128, "Vodila"),
    (4135, "Rešetke in stopnice"),
    (4150, "Vijačni material"),
    (4410, "Bron palice"),
    (4446, "Bron cevi"),
]

FIELDS = ["id", "category", "name", "grade", "ident", "unit_mass", "calc",
          "din", "en", "wnr", "klas", "scrap", "note", "active", "alt"]


def read_rows(path):
    p = Path(path)
    if p.suffix.lower() == ".xls":
        import xlrd  # optional dependency
        sh = xlrd.open_workbook(str(p)).sheet_by_name("List1")
        rows = []
        for r in range(sh.nrows):
            out = []
            for c in sh.row(r):
                v = c.value
                if isinstance(v, float) and v.is_integer() and c.ctype == 2:
                    v = int(v)
                out.append(str(v))
            rows.append(out)
        return rows
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def num(s):
    s = (s or "").strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def category_for(row_no):
    cat = ""
    for start, name in SECTIONS:
        if row_no >= start:
            cat = name
    return cat


def convert(rows):
    out = []
    for i, r in enumerate(rows, start=1):
        if i < 37:
            continue
        r = r + [""] * (20 - len(r))
        name = re.sub(r"\s+", " ", r[1]).strip()
        mass = num(r[2])
        if not name or mass is None:
            continue  # headings, labels, blank rows, items without mass
        calc = r[6].strip().upper()
        notes = []
        if calc not in ("A", "B", "C"):
            # untyped rows in the old base were all pipes -> per length
            calc = "A"
            notes.append("tip izračuna dopolnjen (A)")
        scrap = num(r[14])
        if scrap is None:
            scrap = {"A": 0.045, "B": 0.2, "C": 0.015}[calc]
            notes.append("škart dopolnjen")
        ident = r[8].strip()
        if ident and ident.isdigit():
            ident = ident.zfill(5)
        out.append({
            "id": len(out) + 1,
            "category": category_for(i),
            "name": name,
            "grade": r[7].strip(),
            "ident": ident,
            "unit_mass": mass,
            "calc": calc,
            "din": r[9].strip(),
            "en": r[10].strip(),
            "wnr": r[11].strip(),
            "klas": r[13].strip(),
            "scrap": scrap,
            "note": "; ".join(notes + ([r[15].strip()] if r[15].strip() else [])),
            "active": 1,
            # column A: metric size of inch pipes ("CEV D 21,3x2,65" next to "CEV 1/2X2,65") – info only
            "alt": re.sub(r"\s+", " ", r[0]).strip() if r[0].strip().upper().startswith("CEV") else "",
        })
    return out


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        sys.exit("Uporaba: python3 tools/convert_baza.py baza.xlsx|baza.csv [izhod.csv]")
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else str(Path(__file__).parent.parent / "data" / "materials_seed.csv")
    if not Path(src).is_file():
        sys.exit(f"Datoteke {src} ni (preveri pot in ime).")
    try:
        mats = convert(read_rows(src))
    except Exception as e:   # not a material table, a damaged file, no rights to read it
        sys.exit(f"Datoteke {src} ni bilo mogoče prebrati: {e}")
    if not Path(dst).parent.is_dir():
        sys.exit(f"Mape za {dst} ni.")
    with open(dst, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(mats)
    print(f"{len(mats)} materials -> {dst}")


if __name__ == "__main__":
    main()
