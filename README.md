# KOSOVNICE

A self-hosted web app for writing bills of materials (*kosovnice*) from technical drawings, managing
production orders (*naročila*) and keeping a material database. It replaces an Excel workflow (a material
database and a KOSOVNICA template with macros) with one shared app that runs on a server or a single PC and
is used from any browser.

The user interface is in **Slovenian**. The full user manual (Slovenian) is in [NAVODILA.md](NAVODILA.md).

**Version 2.13.4** · 2026-12-23

## Download

**[⬇ Download kosovnice.zip](https://github.com/M0ti0n/KOSOVNICE/raw/main/download/kosovnice.zip)**
(the latest version, ready to run – also in the [`download`](download/) folder)

Unzip it and follow [INSTALL.txt](INSTALL.txt), or the short version under [Quick start](#quick-start).

## What it does

**Home screen and search**
- **Home** (house icon): new artikel / new order tiles, and lists of existing artikli and orders. Orders sort by
  last change or by number (N25-0869 = year 25, order 869), and can be pinned to the top.
- **Artikli in naročila – Iskanje** (KOSOVNICE menu): filters on the left – artikel, drawing number, name, order
  or customer, **material used**, created / changed before / on / after a date, created / changed by – and two
  sortable tables on the right with selectable columns. Artikel filters also narrow the orders (orders holding
  those artikli, also inside larger assemblies) and the order filter narrows the artikli.
- Every artikel and order shows who created it and who last changed it, and when.

**Users and sign-in (KOSOVNICE → Administracija)**
- Only signed-in users can use the app. An admin adds users (name, optional password, admin right); a new
  database starts with **Admin**, an admin without a password. Passwords are stored as salted PBKDF2 hashes;
  a sign-in lasts 30 days per browser and ends when the user's name, password or rights change.
- Only admins change shared settings and material recognition. Forgotten admin password: run
  `ponastavi_geslo.bat` on the server. Sign-in can be turned off for a single test PC (`[server] prijava = ne`).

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
- Spreadsheet-like keyboard: arrow keys move between cells, F2 edits the text, Esc undoes the cell.
- Rows without the sizes their material needs are flagged, the same way in the artikel and in its orders.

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
- Material use (net / gross with scrap, rounded to whole bars and sheets) and print-ready pages.
- Excel export (`.xlsx`, or old `.xls` / `.ods` when LibreOffice is on the server) in the layout and with the
  formulas of the old KOSOVNICA template (sheets ZA ODPIS MATERIALA and KOSOVNICA; the material base the formulas
  look up travels in the file as a hidden sheet).
- Settings for rounding, scrap, special rules (e.g. a woven-mesh piece over 60 % of a sheet counts as a whole
  sheet), print layout and file names.

**Stock from SAOP**
- Reads a stock file that SAOP exports on a schedule (CSV or Excel; a file or the newest file in a folder),
  every N minutes and when it changes, and shows stock next to the material use (in m / m² / pieces, converted
  from kg with the unit mass; red when short; optionally minus other confirmed orders' needs).
- Columns, units, warehouses and format are set in Nastavitve → Zaloga SAOP (with column suggestions from the
  file's header); a broken file keeps the last good stock; an old file is flagged. Nothing is written to SAOP.

**AI access (MCP)**
- Kosovnice is an MCP server (Model Context Protocol, Streamable HTTP at `/mcp`), so an AI agent – a web model
  such as Claude Desktop or a local model – can answer questions about artikli, orders and material use.
- Eight **read-only** tools: search (also by material), artikel with BOM, order with lines, list orders, material
  usage (artikel or order, by sklop, for N sets), material search, material-name recognition, things to check.
- Off by default; an admin turns it on and issues per-user access keys (Bearer tokens, only a hash is stored) in
  Administracija. `tools/mcp_bridge.py` connects apps that start MCP servers over stdio (Claude Desktop).

The app keeps its own database (SQLite, PostgreSQL or Microsoft SQL Server). It **never writes to the ERP database**.
The database knows its version and upgrades itself on start; a SQLite database is copied to `data/backup` first,
a PostgreSQL one with `pg_dump`. `tools/copy_db.py` moves a SQLite database into PostgreSQL or SQL Server.
The app ships the **Barlow** font (SIL Open Font License), so it looks the same on every PC, also offline.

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
5. Open **http://localhost:8080** in a browser and sign in as **Admin** (no password), then set its password and
   add users in KOSOVNICE → Administracija. Other PCs on the network use `http://<server-name>:8080`.

Settings (port, data folder, SQL Server connection, DWG converter path) go in `config.ini` – copy
`config.example.ini`. Running it as a Windows service, backups and SQL Server setup are described in
[NAVODILA.md](NAVODILA.md). **Ubuntu server with PostgreSQL** (one install command, systemd service, nightly
`pg_dump` copies): [deploy/ubuntu/README.md](deploy/ubuntu/README.md).

## Requirements

| | |
|---|---|
| Python 3.10 or newer | the server; users only need a browser |
| `openpyxl` | Excel import / export |
| `pdfplumber` | PDF import |
| `xlrd` | old `.xls` files |
| `ezdxf` | drawing printing (needs numpy) |
| `pyodbc` + ODBC Driver 18 | only with SQL Server (`requirements-sqlserver.txt`) |
| `psycopg` 3 | only with PostgreSQL (`requirements-postgres.txt`) |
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
  migrate.py         database versions and upgrades
  auth.py            users, passwords and sign-in
  mapa.py            folder-cover template
  mcp.py             MCP server for AI agents (read-only tools, access keys)
  stock.py           stock from the SAOP export file (reader, background check, report annotation)
  xlsx.py            .xlsx export with formulas
static/              the web app (plain JavaScript, no build step), fonts in static/fonts
tools/               bulk import of old Excel BOMs, material-base converter, mcp_bridge.py (stdio ↔ /mcp)
tools/test/          automated API and browser tests (see TESTING.md)
data/                material base seed, folder-cover template, Excel export template
download/            the ready-to-run zip
```

## Testing

[TESTING.md](TESTING.md) is a full test plan (written so another agent can follow it). The two scripts start their
own server with a temporary database:

```
py tools/test/api_test.py --samples <folder with sample drawings>
py tools/test/ui_test.py            (needs: pip install playwright, playwright install chromium)
```

## Bulk import of old Excel BOMs

```
py tools\bulk_import.py "C:\path\to\old\kosovnice"          (dry run, writes a CSV report)
py tools\bulk_import.py "C:\path\to\old\kosovnice" --write  (import)
```
