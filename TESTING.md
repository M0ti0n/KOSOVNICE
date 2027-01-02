# Kosovnice – test plan for a testing agent

This file is written for an AI agent (or a person) who tests Kosovnice. Follow it top to bottom. It has three
parts: **setup**, **automated tests** (two scripts that must pass), and an **exploratory test plan** by area,
with the expected result for every step. At the end is the **report format**.

Kosovnice is a self-hosted web app (Python standard-library server + plain JavaScript) for writing bills of
materials from technical drawings, managing production orders and keeping a material base. The UI is in
**Slovenian** – see the glossary at the end.

---

## 0. Rules for the tester

1. **Never test on real data.** Always run your own instance with a temporary data folder (the scripts do this
   by themselves; for manual testing see 1.3). Never point the app at a real `kosovnice.sqlite` or a production
   SQL Server, and never at the SAOP database.
2. **Do not change program files** while testing. If you find a bug, report it – don't fix it, unless you were
   asked to fix things too.
3. Every finding needs **steps to reproduce, expected vs. actual result, and evidence** (screenshot, server log
   lines, API response). See section 5.
4. A **server traceback** in the log (`Traceback (most recent call last)`) or an HTTP **5xx** is always a bug,
   even if the screen looks fine.
5. A **JavaScript error** in the browser console is always a bug.
6. Test at **1920×1080** (the target screen) and in both **light and dark theme**; check narrow windows
   (≈ 900 px) only for "nothing overlaps or becomes unusable".
7. Time-box: the automated tests take ~2 minutes; the exploratory plan takes a few hours. Do the areas in the
   order given – the first ones matter most.

---

## 1. Setup

### 1.1 Requirements

| Needed | Why |
|---|---|
| Python 3.10+ | the server |
| `pip install -r requirements.txt` | openpyxl, pdfplumber, xlrd, ezdxf |
| `pip install playwright` + `playwright install chromium` | the browser test (`ui_test.py`) and manual browser driving |
| LibreOffice (optional) | `.xls` / `.ods` export, and to recalculate exported Excel files when checking formulas |
| ODA File Converter (optional, Windows) | DWG import and drawing printing; without it those tests are skipped |

### 1.2 Sample files

Ask the person who gave you this task for the sample files, or use your own. Useful ones:

| File | Use |
|---|---|
| `1651-11-02.dxf` / `.dwg` (Inventor drawing) | ARTIKEL → Uvoz: should recognise positions P1–P6 from the parts list |
| `NA1-26_1352.pdf` (customer order, text PDF) | NAROČILO → Uvoz: about 173 lines with drawing numbers |
| `N26-658_ELEVATOR_ET3.xls` (old KOSOVNICA of a machine) | NAROČILO → Uvoz (stara KOSOVNICA) and bulk import |
| `KOSOVNICA_Z_IZRACUNOM_KOLOBARJA.xls` (old Excel template) | reference for the Excel export layout and formulas |
| `MAPA_TEMPLATE.dxf` | folder-cover template (Nastavitve → Tiskanje → Mapa za risbe) |
| A folder `LASER/<SKLOP>/PL 5/<drawing>_P1_3KOS.dxf` | laser-folder import into an order |

### 1.3 Your own instance (for manual / exploratory testing)

```
mkdir C:\kos-test            (or any empty folder; on Linux e.g. /tmp/kos-test)
```
Create `C:\kos-test\test.ini`:
```
[server]
host = 127.0.0.1
port = 8099
prijava = da
[db]
data_dir = C:\kos-test\data
```
Start it from the app folder: `py server.py --config C:\kos-test\test.ini` and open **http://127.0.0.1:8099**.
The first sign-in is **Admin** with no password. Keep the console window visible – it is the server log.
To start over, stop the server and delete `C:\kos-test\data`.

---

## 2. Automated tests (must pass first)

Every suite starts its **own** server on a free port with a **temporary, empty** database, so they are safe.
The quickest way – **one command runs them all** and writes a report:

```
py tools/test/run_all.py
```

```
py tools/test/run_all.py --quick
```

**On PostgreSQL:** set `KOS_TEST_PG` to a PostgreSQL connection that may create databases (e.g.
`KOS_TEST_PG="host=localhost user=postgres"`) – every suite then runs on its own throw-away PostgreSQL database
(created and dropped by the tests), and `pg_test.py` also checks copying a SQLite file over (`tools/copy_db.py`)
and the upgrade with a `pg_dump` copy. Test PDFs need `pip install -r requirements-test.txt`.

`--quick` leaves out the browser suites (no Playwright needed, ~3 minutes); `--only import,workflow` runs some;
`--list` shows them. Report: `tools/test/results/RESULTS.md` (table of suites, every failed check), `results.json`,
and each suite's full output in `results/<suite>.log`. Exit code 0 = everything passed.

The harness suites (shared helpers in `tools/test/harness.py` – server, checks, file builders, an independent mass
calculator written from the KOSOVNICA rules, not from the app's code):

* `import_test.py` – import logic file by file: Excel header anywhere / German / English / missing, units
  (`4 kos`, `1.250`, `12,5`, `1 250 mm`), unreadable and negative values marked »preveri«, dimensions (`500x400`,
  `L=1250`, `Ø380/60`, `L=` in the name, sizes after the profile), CSV (`;` `,` tab, UTF-8, BOM, Windows-1250),
  several sheets, re-mapping, remembered column profiles, PDF lists (with and without table lines, over several
  pages, header repeated or not), DXF parts-list tables, old KOSOVNICA (one drawing, whole machine, per-piece
  division, no duplicates on a second import), broken files, a 2000-line table, and the imported BOM's masses
  plus an export → import round trip.
* `workflow_test.py` – end to end: every calculation kind with KOREKCIJA formula, ring, sub-assemblies (loops
  refused), copy, artikel from positions, an order from typed drawing numbers to confirmation (frozen BOMs,
  changed artikel, refreshed line, unlock, sklopi reports, delete rules), two people saving the same artikel,
  16 parallel saves, 6 people creating the same order number at once, search, Excel exports, a server restart,
  the backup.
* `fuzz_test.py` – random input with a fixed seed (`--seed N` for another run): numbers, dimensions, KOREKCIJA
  formulas against ordinary arithmetic, random tables, damaged files, random uploads (never a server error).

The suites one by one:

```
py tools/test/import_test.py
py tools/test/workflow_test.py
py tools/test/fuzz_test.py
py tools/test/api_test.py --samples <folder with sample files>
py tools/test/api_test.py --no-signin
py tools/test/ui_test.py --shots test_screens
py tools/test/rows_test.py test_screens
py tools/test/rows_edge_test.py
py tools/test/order_link_test.py
py tools/test/search_delete_test.py
py tools/test/stock_test.py
py tools/test/confirm_test.py
py tools/test/hover_test.py
py tools/test/legacy_order_test.py
py tools/test/rename_test.py
py tools/test/sort_test.py
py tools/test/due_test.py
py tools/test/audit_test.py
py tools/test/merge_test.py
py tools/test/company_test.py
py tools/test/drawing_bom_test.py
py tools/test/printing_test.py
py tools/test/mcp_agent_test.py
```

`test_screens/` (screenshots of `ui_test.py --shots` and `rows_test.py`) is a local output folder – not in git.

* `api_test.py` – ~95 API checks: sign-in and user rules, materials and recognition, artikli (sheet, ring, bar,
  correction formula, sub-assemblies, validation, cycles, edit conflicts), orders (states, confirm/freeze,
  unlock), combined search, Excel export (old KOSOVNICA layout), robustness (bad JSON, broken upload, path
  traversal), imports of the sample files, and "no traceback in the server log". The checks marked `#1`–`#31`
  repeat the findings of the 2.8 test report (backup, units in imports, multi-page PDF, Excel wildcards and
  formulas, negative/zero pieces, confirmed-order delete, same-second saves, parallel saves, broken files …);
  some of them recalculate the exported file with LibreOffice or build a PDF with `reportlab` and SKIP without.
* `ui_test.py` – drives Chromium through every screen at 1920×1080: sign-in, home, menu, search (material,
  sorting, column chooser), artikel grid keyboard, order tabs, materials, settings, printouts, Administracija,
  a non-admin user, sign-out, dark theme, invalid grid cells (`1.250`, broken formula, `x` pieces), an ended
  session on the home screen and sign-in with the server down. Fails on any JS error or 5xx. Saves 18
  screenshots – **look at them**.
* `api_test.py` also checks **MCP** (`/mcp`): off by default, admin-only keys, 401/403/405, initialize, the 8
  read-only tools, odd arguments, revoked key and switched off.
* `rows_test.py` – ~70 checks of **Kopiraj / Prilepi** (between app tabs and browser windows, renumbering,
  values saved exactly, sub-assemblies, a sub-assembly into itself, orders with sklopi by name, confirmed orders,
  a filtered order) and **moving rows** (hand handle, position lock on/off, ticked rows together, below the empty
  row, onto its own place, Alt+↑/↓, saved order after reload, red cells keep their text) – in artikel and order
  (also an order filtered to one sklop or grouped by sklopi, and a confirmed order).
* `rows_edge_test.py` – edge cases of moving rows: Alt+↑/↓ and dragging while a material / drawing list is open
  and a name is typed but not chosen, ticked rows dropped onto themselves, the current row after a drag, Esc after
  a move, switching app tabs, filter "brez sklopa", confirmed and unlocked orders, paste + move + copy.
* `order_link_test.py` – an artikel number typed in an order reaches the artikel ("uredi →" saves the order
  first), an artikel with its own number keeps it, a number of another artikel is refused.
* `stock_test.py` – stock from a SAOP export file: a made-up export (Windows encoding, title row, `;`, decimal
  comma, leading zeros, kg / m, two warehouses), newest file in a folder, column suggestions, unit conversion,
  warehouses, "available", other confirmed orders, broken / old file, missing folder, admin-only, background reader.
* `search_delete_test.py` – ticking artikli on the search screen and deleting them (a sub-assembly after its
  parent, one used in an order stays with the reason, open tabs of deleted artikli close).
* `confirm_test.py` – deleting a naročilo / artikel and closing a tab with unsaved changes ask in the app's own
  dialog (never the browser's): Esc and Prekliči keep the record, the red button deletes it.
* `hover_test.py` – »Uvoz ▾« opens after resting the mouse on it for 2 s, an unused hover-opened menu closes when
  the mouse leaves, a used one stays, clicking works as before (artikel and naročilo).
* `legacy_order_test.py` – an order typed first, then the old KOSOVNICA of the whole machine imported into it: the
  empty artikli get their kosovnice, artikel numbers and order quantities stay, full artikli are linked or
  overwritten, new drawings are added; on screen unsaved typed lines are saved first.
* `rename_test.py` – an artikel renamed in its own screen: unconfirmed orders (saved, or a tab with unsaved
  changes) show the new drawing number / name / artikel number, a confirmed order keeps its own.
* `sort_test.py` – order list sorted by drawing number and by Poz. from the column headings (A→Z, Z→A, back),
  natural number order, Poz. lock (by Poz. every line keeps its number), sklop filter, saved order, switching
  columns, moving by hand clears the arrow, confirmed order can't be sorted.
* `audit_test.py` – the findings of the QA audit of 2026-12-23 (huge imports, material filter, confirm dialog,
  artikel numbers in order lists, typed names kept, issue badge, page height, ring checks, print header, values
  export, password guessing, 900 px layout) and the auditor's own import files in `samples/qa_2026_12_23/`.
* `merge_test.py` – `tools/merge_db.py`: a PC's BOMs and orders into a server database in use – only what is
  missing, the server's own artikli/orders untouched, sub-assemblies, hand-made materials, attachments, confirmed
  orders with frozen kosovnice, artikel-number clashes, `--dry-run`, `--orders`, a second run adds nothing,
  company profiles (new ones come, the server's own keep their rules).
* `company_test.py` – company profiles for imports: a layout learnt from a confirmed import, a header with moved and
  added columns, rules (skip, end of list, their words for materials, cm/m), the company by the order's customer,
  chosen by hand or none, order lists (words not applied), a thickness column, layouts from before 2.14, the
  company's own drawing-print settings (formats, copies, mirror suffixes), export and import of profiles (check,
  add only new, replace, odd files); screens: the company picker, a new company from the import panel,
  Nastavitve → Profili podjetij (print settings, download, import from a file).
* `flow_test.py` – company profiles end to end: which company an order's customer picks (whole words, SISTEM is not
  STEM, longest and closest name, no customer names), rules on BOM and order-list imports, layouts learnt for
  both, print settings by customer, rename and delete, patterns refused on save (broken, nested repeat, too slow,
  missing group), bad patterns left out of an imported file, export → import keeps every rule, header words;
  with sign-in only an admin deletes a company or replaces companies from a file (button hidden for others).
* `order_pdf_test.py` – customers' orders as PDF (made in the test, in a real customer's layout): many positions
  over two pages, cost-centre lines, one position only, the head (their order number, delivery date, company by
  the letterhead), lines due on other days, a drawing twice, the company's choice for the second line, no layout
  learnt from such lists, Naročilo kupca (saved, searched, kept); screen: 'Iz naročilnice' fills empty fields.
* `cadcraft_test.py` – updating CADCraft from Nastavitve → Sistem against a stand-in GitHub: status, the newest
  release, a wrong checksum changes nothing, the update (data folder, used), nothing newer after it, going back to
  the earlier one, a version not installed, only an admin, the screen.
* `sraka_test.py` – a drawing's parts list read two ways (directly / ODA, and SRAKA's engine): both ways on a made-up
  DXF, the same result → SRAKA's, the better one wins either way, the engine failing (reason kept), a way chosen in the
  review (kept when a column changes, the other still shown), a DWG with neither ODA nor CADCraft, the config path,
  the API (preview, remap with way) and the screen (»na dva načina«, »uporabi …«). With CADCraft and KOS_TEST_DWG: a
  real DWG through the engine.
* `imp_cols_test.py` – choosing the columns of an import: the drawing's BOM without sizes, then laser DXF with only
  sizes (pieces and materials stay, a different count in a file name marked, a position not in the list not added,
  choices remembered), and the other way (DXF first, then the drawing's material and pieces; DXF sizes stay, a replaced
  material marked, nothing deleted); nothing ticked = the old "Dopolni po pozicijah".
* `frozen_test.py` – frozen BOMs of a confirmed order over MCP: pieces counted from get_order + get_artikel {id, order}
  (sub-assemblies too) equal the order's report before and after a quantity, a name and a sub-assembly change;
  without order today's; an artikel deleted after confirmation still given; »Prevzemi novo« (newest version; with
  line = line_id exactly that line's, so the count matches the report again); unlocked → today's; a wrong order or
  line ignored; by drawing_no; an id is only an id in get_artikel and get_order.
* `ponudba_test.py` – offers (PONUDBA): the suggested number and its pattern (no spaces, needs {#}), numbers unique
  across orders and offers, offer lines with only a name (temporary drawing numbers), no freezing of an offer,
  lists and search (kind / nar_kind), print label and Excel, MCP (list_orders leaves offers out unless
  include_offers, get_order by either number), offer → order (same lines and artikli, history line, no way back),
  screen: + Nova ponudba, the fields, »V naročilo«, Vse / Naročila / Ponudbe on Domov, the customer's list compared
  with the offer's lines (changed quantities corrected, nothing added twice, missing lines kept). Also how other
  apps see offers: MCP number "" (key kept), get_artikel used_in_orders with offer/name/pieces, order files and
  drawings for an offer, list_warnings / Opozorila split (artikli only in offers apart), renaming an offer renames
  its temporary artikli (not ones used elsewhere), get_order by short number and by the whole GNEZDO project name,
  delete with temp=1, the warning before changing an order's offer number and the delete dialog on screen.
* `sklopi_test.py` – suggested sklopi: the shared list (admin only with sign-in) and a company's own (kept through
  export → import and restarts), which ones an order of a customer gets, the Sklop column's 'Predlagani', the Sklopi
  tab (one, or all with lines – note, name words, drawing patterns; lines in a sklop stay), import into them,
  editing both lists on screen.
* `upgrade_test.py` – a 2.13.5 database (made by that version, from git history) opened by this one: schema
  upgraded, manganese words, data and old layouts kept; new profiles, layouts, printers and settings survive a
  restart. Skipped without git history.
* `drawing_bom_test.py` – parts lists on CAD drawings: a name on several lines, the title block under the list
  (smaller text, its own labels, or a company's end word), another header row, centred material texts, a sentence
  on the header line, two-digit positions under centred headers; header words; round sheet parts in the name;
  the thickness written last; manganese steel however written -> MN, also after upgrading a 2.15 database;
  `re:` pattern rules (refused when broken, applied on import, exported); printing drawings made in model space
  (frame, format from a FORMAT attribute or 'Format' text, scale from the frame or 'Merilo', alike formats told
  apart by text height, no frame / not A proportions -> no sheet, through /api/risbe/sheet).
* `diaglog_test.py` – the diagnostic log (Nastavitve → Diagnostični dnevnik): changing, failing and slow calls written
  with who, reading calls not; refused sign-ins name the user, never the password; browser events and 'Prijavi
  težavo'; switching off (admin only with sign-in) stops writing and survives a restart; zip download; old days and
  over 200 MB cleaned; a folder that can't be written is skipped; the settings screen.
* `contract_test.py`, `tools_test.py`, `journey_test.py`, `layout_test.py` – the comprehensive harness, see 2.2
  (not in the normal run; `run_all.py --deep`).
* `inventor_test.py` – Inventor sheets with more than one view (no server; drawings made in the test): each window
  shows only its own view, also when AutoCAD moved the views into a hidden block; letters of Inventor's symbol font
  (AIGDT) become the signs (n → Ø, o → □), letters in other fonts stay; sheets in the order of the tabs.
* `printing_test.py` – drawings straight to the printer: the server's printers (CUPS, stand-ins for lp / lpstat),
  format -> printer in Nastavitve, one PDF per job (copies, media, no scaling), refusals (no printer for the
  format, a printer that is gone, a sheet of another format, a file outside RISBE), no CUPS; screens: the printer
  choice and the '→ printer' buttons.
* `mcp_agent_test.py` – AI agents (MCP, sign-in on): company profiles, an order's files, reading a file as the
  import does (from the order's folder or as base64; company by customer, by name or none; order lists; refusals),
  an order's drawings (files, status, sheets), printing (offered only when allowed, dry run first, formats without a
  printer left for the browser, history entry; lp / lpstat stand-ins).
* `due_test.py` – Rok dobave: saved, `1. 4. 2027` accepted, nonsense refused, in the order list (red when past),
  on the print; on screen a date field right after Kupec, Naziv narrower, disabled when confirmed.

Expected: `N passed, 0 failed` (SKIP lines for missing LibreOffice / ODA are fine). Report every FAIL with its
detail line. Add `--keep` to keep the temporary folder (database + `server.log`) for inspection; `--headed
--slow 300` shows the browser.

### 2.1 Break-it suites (find bugs; not part of the normal run)

Two suites try to **break** the app on purpose. Unlike the others they are expected to fail when the app has
bugs – every FAIL is a finding to report (or fix, if you were asked to). They are slow, so `run_all.py` leaves them
out unless asked:

```
py tools/test/run_all.py --abuse
```

```
py tools/test/run_all.py --only abuse_api
```

```
py tools/test/abuse_ui_test.py --keep
```

* `abuse_api_test.py` (~15 min, no browser) – every API route (read from `server.py`, so new routes are covered by
  themselves) with broken bodies (no body, not JSON, `[]`, `null`, cut-off JSON, bad bytes), odd ids (0, huge) and
  odd query values; every field of artikel, order, material, company profile, shared settings, groups and shapes
  set to ~36 nasty values in turn (None, "", huge / negative / `1e308` / `NaN` / `Infinity`, booleans, lists,
  objects, 20 000 characters, HTML, SQL, NUL and other control characters, right-to-left mark, emoji, other
  digits, `=formula`), then reads each accepted record back (GET, report, Excel, lists) – the mass must be a real
  number; text stored and shown exactly (č, emoji, HTML) and found by search; text starting with `=` must not
  become an Excel formula; broken and hostile files on both imports (empty, random bytes, broken PDF/DXF/DWG/zip,
  an .exe, UTF-16 CSV, `../` and 300-character names, an xlsx "zip bomb", a file over the size limit); two people
  saving the same artikel (409 for the second), 12 people saving and searching at once, 8 people creating the
  same drawing number / order number at once (exactly one made); big data: a 1500-line kosovnica, 40 nested
  sub-assemblies each ×2, a 3000-line order (save, open, report, Excel, confirm, lists – with time limits).
* `abuse_ui_test.py` (~8 min, browser) – every screen with an empty database (no JS error, no `undefined`/`NaN`/
  `[object Object]` on screen); a novice on a new artikel (save empty, junk in every cell, negative quantity, double
  click on Shrani → one artikel); HTML in every name (artikel, order, sklop, customer, company, settings) on every
  screen, tab and print page – must stay text (`window.__xss` stays unset); leaving with unsaved changes and coming
  back (kept), refresh (the browser asks); two tabs saving the same order (the second is told); 375, 900 and 1280 px
  windows (nothing wider than the window); the dark theme; keyboard only (Tab, Enter, arrows, Escape); a seeded
  "monkey" doing 60 random clicks / typing / selections on every screen (it never presses delete, sign-out,
  confirm, reset, export or print buttons); a 2000-line order opened, scrolled, edited and saved.

**Rules for these suites:** a status other than 2xx/4xx, a dropped connection, a server traceback or a browser
JavaScript error is always a FAIL; the check's detail shows one example per route and status, or the traceback
itself (`harness.tracebacks`). Don't weaken a check to make it pass – fix the app, or if the check expects
something the app deliberately does differently, change the check and say why in a comment. When you fix a
finding, add a small regression check to the suite of that area (not only here). Never put customer files, names
or drawing numbers in tests – the repository is public; make up names and numbers.

**What they found so far** (QA run on 2.21, 2026-12-25 – fixed in 2.21.1 and 2.21.2, with regression checks in
`fuzz_test.py` and `abuse_ui_test.py`):

1. Control characters (NUL & co.) in any text: PostgreSQL refused the save (500); SQLite stored them and the
   material Excel export then failed (500). Now every request's text loses them (tab and new line stay), and the
   material export cleans what an older version stored.
2. Quantity, length, width (and the other line numbers) of `1e308` made the mass infinite. Now more than
   10 000 000 is refused with a message.
3. A double click on Shrani on a new artikel saved it twice (two artikli, one drawing number); two people saving one
   new drawing number at once on PostgreSQL did the same. Now the save starts once, and the number is checked
   again inside the write.
4. Not a bug: "text starting with = becomes an Excel formula" – the exports already write such text as text; the
   check read values only and could not tell. It now looks at the cell type. `/api/backup` on PostgreSQL is
   refused on purpose (pg_dump makes the backup); the check accepts that.

5. At phone width (375 px) Domov and Iskanje were wider than the screen – fixed in 2.21.2; `abuse_ui_test.py` now
   checks 375 px too.

### 2.2 Comprehensive harness (every function, the other apps, intended and newcomer use, screen layout)

Four more suites find bugs rather than guard against them. Like 2.1 they are **expected to fail when the app has
bugs** – every FAIL is a finding. They are not in the normal run:

```
py tools/test/run_all.py --deep
```

```
py tools/test/run_all.py --all
```

```
py tools/test/run_all.py --only contract,journey,tools
```

```
set KOS_LAYOUT_QUICK=1 && py tools/test/layout_test.py
```

| Suite | Time | What it does |
|---|---|---|
| `contract_test.py` | 1 min | **The other apps.** SOVA and DETEL read KOS over MCP with three tools (`list_orders`, `get_order`, `get_artikel`); the suite calls them exactly as their C# clients do (Bearer key, JSON-RPC, the tool's text is JSON) and checks every field they read and its type, the errors they map (401 wrong key, 404 MCP off, `isError` with a text), that changes and deletions in KOS show in the next call, that a removed key stops at once. With `KOS_SOVA_REPO` / `KOS_DETEL_REPO` pointing at clones of those apps it also compares their test fakes of KOS with the real one (drift). Also: the stdio bridge for AI apps (`tools/mcp_bridge.py`), a web page (Origin) refused, the Excel files and the profiles format other programs open. |
| `tools_test.py` | 1 min | **The command-line tools.** `bulk_import.py` (trial run writes nothing, `--write`, second run skips, `--limit`, report CSV, POZ files, a machine file, a broken file, Excel lock files), `convert_baza.py` (sections, missing calc/scrap, IDENT padding, inch pipes), `--help` and wrong arguments of every tool, `bash -n`, shebang and `set -e` in `deploy/ubuntu/*.sh` (with `KOS_PRIVATE_WORDS` also no company name / server address / login in them), the Windows shortcut. |
| `journey_test.py` | 1 min | **Intended use and a newcomer.** A real day: customer order list → order with sklopi → kosovnice from an Excel BOM and a DXF table (plate, flat bar, tube, bought part, sub-assembly) → masses checked against an independent calculation written from the old KOSOVNICA rules, per piece, for N pieces and machines, by sklop → Excel totals → confirming freezes the order → search → the diagnostic log. Then a newcomer in the browser finding things by the words on screen: saves too early, types `pl5` and Tab, decimal commas, `300 mm`, an order without a number, the same number twice, a Word file, a print page of a missing order, Back after saving, a mistyped address. |
| `layout_test.py` | 10–20 min | **Text and buttons stay where they belong.** Every screen, tab, settings section, menu, dialog and print page at 1920×1080, 1366×768, 1280×800 and 900×1000, light and dark, with ordinary data and with very long names – measured in the page: text wider than its button/tab/label, text lines outside their element, cut text without a tooltip, elements off the window, buttons hidden by their box, something lying over a button's middle, overlapping buttons, the main buttons (Shrani, number field) not fully visible. Failing views are saved as pictures in `tools/test/results/layout/`. `KOS_LAYOUT_QUICK=1`: 1920×1080 light only. |

**Use models.** *Intended* = the office as it works: drawings come in, kosovnice are written, orders are put
together from the customers' lists, confirmed, printed, read by SOVA/DETEL and AI. *Newcomer / unfamiliar* =
somebody who has never been shown the app: reads only what is on screen, does steps in the wrong order, types
the way people talk (`pl5`, `pločevina 5`, `300 mm`, `1,5`), presses Tab, Enter, Escape, Back and Refresh at any time,
double-clicks. The rule for the newcomer: **it works, or the screen says clearly what to do** – never a silent
loss, never a JavaScript error.

**Not in Kosovnice:** NC programs, NC View and its rotate tool belong to **GNEZDO**; Kosovnice makes no NC files.
KOS does not call GNEZDO yet (GNEZDO's read-only status API is meant for it later) – there is nothing to test
between them now. Test those in GNEZDO's own harness.

**What the first runs found on 2.23 – all fixed in 2.24** (the checks now pass; they stay in the suites):

1. `get_artikel` dropped a tube's length when it gave its diameters → `length_mm` is there too (contract).
2. `updated` from MCP was cut to the minute → the full time, to the millisecond (contract; DETEL compares it as text).
3. Units after numbers (`2 kos`, `300 mm`, `4x`) and `1.250` were read differently by the server than by the grid
   (quantity 1, no length, 1.25) → the server reads them like the grid; text that is not a number is refused with
   "… ni število" (journey; QA by hand).
4. `pl5` + Tab at once (before the suggestions came) dropped the material → it is taken, and the focus goes on to
   KOS as with the list open, so what is typed next stays (journey).
5. `convert_baza.py` with a missing file: a traceback → a message (tools).
6. Layout: the "overlap" on Opozorila was inside a closed section (not visible) – the audit now skips closed
   `<details>` and measures them once more with every section opened; the 900 px warning badge with a very long
   name now wraps.
7. (QA by hand) The workshop sheet put an artikel's own lines written after a sub-assembly under that
   sub-assembly's heading → each line goes under the sub-assembly one level above it (journey).
8. (QA by hand) A failed sign-in wrote the name as typed – a password typed into the name field went into the log,
   which every user could download → only a user's real name is written ("neznano ime" otherwise), and with
   sign-in only an admin downloads the log (diaglog).

**Checks a script can't judge – do them by hand** (add them to the report like any other finding):
- Browser zoom 125 % and 150 % at 1920×1080: nothing overlaps, nothing needs sideways scrolling.
- Windows display scaling 125 % / 150 % on a real PC; print preview of every print page on A4 (cut margins?).
- Keyboard only for a whole task: new artikel with 5 lines, save, open the order, add it – no mouse.
- Read every error message once: is it Slovenian, does it say what to do?
- Tablets (SOVA/DETEL users may open KOS links on them): touch the main buttons with a finger – big enough?

---

## 3. Exploratory test plan

For every step: do it, compare with **Expected**, note any difference. Watch the server log and the browser
console the whole time.

### A. Sign-in and Administracija (KOSOVNICE → Administracija)
1. Open the app in a fresh browser. **Expected:** only the sign-in card; the hint says first sign-in is Admin
   without a password. Calling any `/api/...` URL directly (except `/api/auth/state`) gives 401.
2. Sign in as `admin` (lower case). **Expected:** works; name bubble top right shows "Admin · skrbnik".
3. Administracija: yellow warning "Admin … skrbnik brez gesla". Set Admin's password. **Expected:** warning
   disappears; you stay signed in.
4. Add users: one normal user with a password, one admin without a password, one user without a password.
   Try a duplicate name in other letter case. **Expected:** duplicate refused with a message; warning lists the
   admin without a password.
5. Untick "Skrbnik" on the last remaining admin, remove yourself. **Expected:** both refused with a message.
6. In a second browser (or private window) sign in as the normal user. **Expected:** no Administracija in the
   menu; opening `#/administracija` says only admins see it; Nastavitve → Tiskanje says only an admin can change
   shared settings, and saving them is refused.
7. As admin, rename that user / change their password / make them admin. **Expected:** the second browser is
   signed out at its next action and gets the sign-in card; unsaved work in its tabs is still there after
   signing in again.
8. Wrong password 5× quickly. **Expected:** each attempt takes ~0.5 s, clear message, no lock-up.
9. Name bubble → change own password (wrong current password, mismatched repeat, then correctly), remove own
   password, sign out. **Expected:** clear messages; sign-out returns to the sign-in card.
10. Create an artikel as the normal user, then send a request with a fake `X-User` header.
    **Expected:** "ustvaril" is always the signed-in user.
11. Stop the server, run `ponastavi_geslo.bat` (or `py server.py --config … --reset-password`), start again.
    **Expected:** admins can sign in without a password; data unchanged. `--user Name` affects only that user.
12. With `prijava = ne` in the config: **Expected:** no sign-in; name entered by hand; Administracija explains that
    sign-in is off.

### B. Home screen (house icon)
1. **Expected:** NOV ARTIKEL / NOVO NAROČILO tiles on top, artikli list left, orders right, equal 24 px margins
   at 1920×1080, lists scroll inside their cards.
2. Order list sorting: Nazadnje spremenjena / Številka ↓ / Številka ↑ with numbers like N25-0869, N26-0012,
   N26-834, N24-1200 and an odd one (NA1-26_1352). **Expected:** ↓ = newest year first, then number
   (N26-834 above N26-0012); odd formats last; choice remembered after reload.
3. Pin an order (pin icon), reload. **Expected:** stays in "Pripeta" at the top whatever the sorting.
4. Each row shows "ustvaril X · datum" and, if someone else saved later, "uredil Y · datum".
5. Search box + ↑/↓ + Enter opens the selected artikel; Enter in the order search opens the first order.

### C. Artikli in naročila – Iskanje (KOSOVNICE → Artikli in naročila)
1. Each filter alone: Artikel (SAOP no.), Številka risbe, Naziv risbe, Naročilo ali kupec, Material.
2. Material filter (e.g. `PL 5`, an IDENT, `INOX`): **Expected:** artikli using it directly show "poz. …";
   artikli that contain such an artikel as a sub-assembly show "prek <drawing>"; orders holding them appear with
   the matching artikli in the "Artikli" column.
3. Combine an artikel filter and an order filter. **Expected:** only artikli in those orders that also match;
   only orders that hold a matching artikel.
4. Dates: Ustvarjeno / Spremenjeno with before / on / after; typing a date ticks its box; untick → filter off.
   Users: Ustvaril / Spremenil with suggestions.
5. Every column header sorts (second click reverses), empty values always last, order numbers by year then
   number, pinned orders always on top. Sorting is remembered per table.
6. Stolpci ▾: hide / show columns, "Pokaži vse"; drawing / order number cannot be hidden; remembered after reload.
7. Click a row → opens it; Back → the filters are still there. "Počisti iskanje" clears everything.
8. Scroll bars visible on the right of both tables; headers stay while scrolling.

### D. ARTIKEL editor (the most important screen)
1. New artikel: drawing number, name, rows typed by hand. NAZIV autocomplete from the material base
   (`pl 5`, `ipe 180`, `cev p 80x40`, `Angle L50x50x6`, `Flachstahl 50x8`).
2. Keyboard like Excel: ↑↓←→ between cells, value kept when leaving; F2 / click = edit the text (←→ move the
   caret, leave the cell at the start/end); Esc restores the cell; ↓ on the last row adds a row; greyed cells
   are skipped; Enter/Tab next cell; Ctrl+S saves.
3. Mass: bar (A: length), sheet (B: length × width), ring (`D320/D100` in DOLŽ.), piece (C). Correction as number
   and as formula `=(600x25)+(600*850)`. **Expected:** NETO KG plausible (PL 5 300×200 ≈ 2.36 kg); totals at
   the bottom.
4. Rows without the sizes their material needs → "N za preveriti" in the header; the same artikel in an order
   shows "preveri"; fixing and saving clears both (also in an order tab with unsaved changes when you return).
5. Positions with gaps (P1, P5) after an import → empty rows P2–P4 created, flagged.
6. Delete rows: tick boxes → "Izbriši vrstice" (inactive with nothing ticked).
7. Sub-assembly row (other artikel); an artikel containing itself → refused. Delete an artikel used elsewhere →
   refused with the list of users.
8. Validation: negative quantity, inner diameter ≥ outer → clear message naming the position.
9. Two browsers edit the same artikel; save in both. **Expected:** the second save is refused (conflict), no data
   lost silently.
10. "Kopiraj kot nov", "nov artikel iz izbranih pozicij", attachments.

### E. Imports
1. ARTIKEL → Uvoz: DXF/DWG (Inventor sheet 1651-11-02: P1–P6 recognised), PDF, XLSX/XLS/CSV parts lists.
   Pregled uvoza: column mapping, material proposals, ZR (mirrored) parts, "merge / place" choices.
2. NAROČILO → Uvoz: customer PDF order (~173 lines), old KOSOVNICA .xls of a machine, Excel list.
3. Laser folder import (`LASER/SKLOP/PL 5/*.dxf`): exact cut areas, thickness from folder, P1A/P1B, ZR handling.
4. Broken / wrong files (renamed .xls ↔ .xlsx, random bytes, empty file, 50 MB file). **Expected:** clear
   message, never a 5xx.
5. Bulk import tool: `py tools/bulk_import.py <folder>` (dry run CSV), then `--write` into a test database only.

### F. NAROČILO (order)
1. Lines by drawing number / SAOP number: existing artikel linked, missing one created on save.
2. Stanje column (nov / preveri / ✓), "Kosovnice x/y".
3. Sklopi tab: add sklopi, assign by pattern (`1561-03-*`) and per line, filter, material use per sklop.
4. Potrdi naročilo (freeze) → editing blocked; change an artikel afterwards → line shows "spremenjeno", "Prevzemi
   novo" takes the new version; Odkleni.
5. Print: kosovnica, poraba, delavnica; folder covers (Tiskaj mape) with warnings for missing fields; drawing
   printing (Tiskaj risbe) – needs an order folder with RISBE and ODA (skip otherwise).

### G. Excel export (Izvoz)
Settings → Osebno → Izvoz: format (.xlsx / .xls / .ods / .csv), sheets, live formulas vs. values, "Bruto na
listu ZA ODPIS" (from KOSOVNICA / from net), colours, date in file name.
1. Export an artikel with a sheet, a bar with correction, a ring, a piece item, a sub-assembly and an unknown
   material. Open in LibreOffice (or recalculate headless: `soffice --headless --convert-to xlsx --outdir out file.xlsx`
   and read values with openpyxl `data_only=True`).
   **Expected:** sheets ZA ODPIS MATERIALA and KOSOVNICA (+ hidden List1); columns as in the old template
   (POZ., ST.RISBE, IDENT, KOS/IZD., KOSOV ZA IZDELAVO, NAZIV, MASA/m…, DOLZINA, SIRINA, MATERIAL, MASA, …,
   KOREKCIJA); K2 total ≈ app's net mass (rings and discs come out ~0.003 % lower because the old formula uses 3.1415 instead of π).
2. Change KOS/IZD. or DOLZINA on KOSOVNICA → masses and ZA ODPIS follow.
3. Mode "Iz neto": typing a net mass / net quantity on ZA ODPIS updates the gross columns.
4. Values mode: numbers only, same layout. `.xls`: opens in Excel 97-2003 format.

### H. MATERIALI and Nastavitve
1. Material base: search, edit (locked fields need 🔒 unlock), new material with proposal from a name, IDENT
   suggestion, import/export xlsx, Opozorila (missing IDENT etc.), Prepoznavanje (shape words, grades).
2. Nastavitve: Osebno (theme, density, font size, start screen, export), Tiskanje, Izračun, Pravila, Zaloga,
   Sistem. As admin changes save; as normal user they are refused.

### I. Database, upgrades, backups
1. Start a newer version on a database made by an older version (ask for one, or make one with an older
   release zip from the repo's history). **Expected:** console says "Baza se nadgrajuje …", a copy appears in
   `data/backup/`, data intact, "ustvaril" filled from history, O programu shows the database version.
2. Start an older program on a newer database. **Expected:** refuses to start with "KOSOVNICE SE NISO ZAGNALE"
   and an explanation.
3. Nastavitve → Sistem → "prenesi varnostno kopijo" downloads a working SQLite file.

### J. Look and feel
1. 1920×1080: nothing cut off, no horizontal page scroll, Barlow font everywhere (screens and printouts), white
   text in the top-bar tabs, scroll bars visible in long tables.
2. Dark theme: everything readable, no white boxes with white text.
3. ~900 px wide window: home and search stack vertically and stay usable.
4. Printouts (`#/tisk/...`): A4, fits the page, monochrome-friendly.

### K. Robustness and security
1. Path traversal: `/api/risbe/sheet?number=…&file=../../windows/win.ini` → refused.
2. Very long names, emoji, `<script>` in names and notes → shown as text, never executed.
3. Two people working at the same time (two browsers): no lost saves, conflicts reported.
4. Server restart while browsers are open → they carry on after the next action (sign-in kept, 30 days).
5. Push it to its limits (see 2.1 – the break-it suites do most of this automatically; repeat by hand what they
   can't judge): an order of several thousand lines, a kosovnica of 1500 lines, sub-assemblies 40 levels deep,
   a 15 MB import, many browser tabs open on the same order; note anything that becomes slow (> 3 s) or unusable.
6. Use it like a first-day user: no instructions, wrong order of steps (save before typing, import before naming
   the order, print an unsaved order), Back / Refresh in the middle of work, double clicks everywhere – nothing may
   be lost silently, every refusal must say what to do.

---

## 4. Glossary (UI words)

| Slovenian | Meaning |
|---|---|
| Artikel / artikli | an item = one drawing with its BOM |
| Kosovnica | bill of materials (BOM) |
| Naročilo / naročila | production order(s) |
| Sklop | group / assembly inside an order |
| Postavka | order line |
| Poz. (pozicija) | position number on the drawing |
| Neto / bruto | net / gross (with scrap) mass |
| Izmet / škart | scrap allowance |
| Korekcija | correction subtracted from the length or area |
| Kolobar | ring (D outer / D inner) |
| Uvoz / Izvoz | import / export |
| Tiskanje / Natisni | printing / print |
| Shrani / Izbriši / Prekliči | save / delete / cancel |
| Potrdi naročilo / Odkleni | confirm (freeze) order / unlock |
| Preveri | needs checking |
| Skrbnik | admin |
| Prijava / Odjava / Geslo | sign in / sign out / password |
| Ustvaril / Spremenil (uredil) | created by / changed by |
| Iskanje | search |
| Nastavitve | settings |
| Opozorila | warnings |

---

## 5. Report format

Write one report (Markdown). Start with a summary line: version tested (KOSOVNICE menu → O programu), date,
browser, OS, whether LibreOffice / ODA were available, and the results of the two scripts (`passed / failed`).

Then one entry per finding, most severe first:

```
### [S1|S2|S3|S4] Short title
Area: (A–K above)            Version: 2.8            Reproducible: always / sometimes (n of m)
Steps:
1. …
2. …
Expected: …
Actual: …
Evidence: screenshot file, server log lines, API request/response, console error
Notes: (workaround, suspected cause – optional)
```

Severity:
* **S1** – data loss or wrong numbers (masses, quantities, exports), security (access without sign-in, a normal
  user doing admin things), server crash / traceback.
* **S2** – a feature does not work or blocks work; JS error on a main screen.
* **S3** – works but confusing, wrong message, layout broken at 1920×1080.
* **S4** – cosmetic, wording, minor layout.

End with a list of what you **did not** test and why (missing files, no ODA, no SQL Server, …).
