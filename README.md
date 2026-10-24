# KOSOVNICE

A self-hosted web app for writing bills of materials (*kosovnice*) from technical drawings, managing
production orders (*naročila*) and keeping a material database. It replaces an Excel workflow (a material
database and a KOSOVNICA template with macros) with one shared app that runs on a server or a single PC and
is used from any browser.

The user interface is in **Slovenian**. The full user manual (Slovenian) is in [NAVODILA.md](NAVODILA.md).

**Version 2.2** · 2026-10-24

## Download

**[⬇ Download kosovnice.zip](https://github.com/M0ti0n/KOSOVNICE/raw/main/download/kosovnice.zip)**
(the latest version, ready to run – also in the [`download`](download/) folder)

Unzip it and follow [INSTALL.txt](INSTALL.txt), or the short version under [Quick start](#quick-start).

## What it does

**ARTIKEL – the BOM of one drawing**
- Type rows by hand with search-as-you-type over the material base, or import them from
  **DWG, DXF, PDF, XLSX, XLS or CSV** drawings and parts lists.
- Recognises how drawings name materials (Slovenian, German and English: *pločevina 5*, *Flachstahl 50x8*,
  *Angle L50x50x6*, *TUBE 50x50x2.5* …) and maps them to the material base, with sizes taken from the name.
- Reads parts lists from Inventor DWG/DXF drawings and from text-only order PDFs.
- **Laser parts:** imports DXF contours named `DRAWING_P1_3KOS.dxf` and computes the exact cut area (holes and
  windows subtracted by a set percentage), thickness from the folder name, split positions (P1A/P1B), and
  mirrored parts (…ZR) whose files are shared with the base drawing.
- Formulas in the correction column (`=(600x25)+(600*850)`), rings (`D320/D100`), empty rows for missing
  positions, a new artikel from selected positions.

**NAROČILO – orders**
- Order lines link to existing artikli by drawing number or ERP article number; a missing artikel is created.
- Import the order list from an Excel file, an old KOSOVNICA of a whole machine, or a customer's PDF order.
- Import a whole `LASER` folder (`LASER/SKLOP/PL 5/*.dxf`) – fills the BOMs of all drawings at once.
- **SKLOPI:** split an order into production groups; material use and printouts per group.
- **Confirm** freezes all BOMs of the order.
- **Print the order's drawings:** finds the drawing files in the order folder (`<order>/RISBE`), draws
  Inventor A4/A3 sheets on the server and prints them 1:1, one print job per paper size.
- **Folder covers:** prints an A3 cover per sklop from a DXF template (customer, order, sklop, drawing list).

**MATERIALI – the material base**
- About 3,700 materials with weights per metre / m² / piece, grades, standards and ERP IDENT codes.
- Editable recognition rules (shape names, material grades and suffixes such as stainless, Hardox, manganese).
- Warnings: materials without IDENT, rows to check, drawings used in orders without a BOM.

**Output**
- Material use (net / gross with scrap, rounded to whole bars and sheets), print-ready pages, and `.xlsx`
  exports with live formulas that work in Excel and LibreOffice.
- Settings for rounding, scrap, special rules (e.g. a woven-mesh piece over 60 % of a sheet counts as a whole
  sheet), print layout and file names.

The app keeps its own database (SQLite, or Microsoft SQL Server). It **never writes to the ERP database**.

## Quick start

1. Install **Python 3** (64-bit) from [python.org](https://www.python.org/downloads/windows/) – tick
   *“Add python.exe to PATH”*.
2. For DWG files: install the free **[ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter)**
   in its default folder.
3. Unzip `kosovnice.zip`, open a command prompt in the `kosovnice` folder and install the libraries once:
   ```
   py -m pip install -r requirements.txt
   ```
4. Start it:
   ```
   py server.py
   ```
5. Open **http://localhost:8080** in a browser. Other PCs on the network use `http://<server-name>:8080`.

Settings (port, data folder, SQL Server connection, DWG converter path) go in `config.ini` – copy
`config.example.ini`. Running it as a Windows service, backups and SQL Server setup are described in
[NAVODILA.md](NAVODILA.md).

## Requirements

| | |
|---|---|
| Python 3.10 or newer | the server; users only need a browser |
| `openpyxl` | Excel import / export |
| `pdfplumber` | PDF import |
| `xlrd` | old `.xls` files |
| `ezdxf` | drawing printing (needs numpy) |
| `pyodbc` + ODBC Driver 18 | only with SQL Server (`requirements-sqlserver.txt`) |
| ODA File Converter | only for DWG files |

## Project layout

```
server.py            HTTP server and JSON API (Python standard library)
kos/                 business logic
  repo.py            database access, settings, orders, artikli
  calc.py            masses, scrap, whole-sheet rules, material use
  imports.py         reading XLSX/XLS/CSV/PDF/DXF/DWG, header detection
  recog.py, match.py recognising shapes and materials from drawing text
  dxfgeom.py         exact areas of laser-part contours
  risbe.py           finding and drawing an order's drawing sheets
  mapa.py            folder-cover template
  xlsx.py            .xlsx export with formulas
static/              the web app (plain JavaScript, no build step)
tools/               bulk import of old Excel BOMs, material-base converter
data/                material base seed, folder-cover template
download/            the ready-to-run zip
```

## Bulk import of old Excel BOMs

```
py tools\bulk_import.py "C:\path\to\old\kosovnice"          (dry run, writes a CSV report)
py tools\bulk_import.py "C:\path\to\old\kosovnice" --write  (import)
```
