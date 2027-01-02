# Kosovnice on an Ubuntu server (PostgreSQL)

For Ubuntu Server 24.04 / 26.04 LTS. Kosovnice gets its **own** PostgreSQL database and role (`kosovnice`) in the
PostgreSQL that is already on the server; other databases on it are not touched. It runs as a systemd service
under its own Linux user, signs in to PostgreSQL through the local socket (no password stored anywhere), and
a timer makes a database copy every night.

Like GNEZDO, Kosovnice is installed **straight from the GitHub repository** and updated from it with one command.
Every version is one commit on `main` titled `Kosovnice X.Y: …`; the update takes the newest, or the one you name.

Replace `SERVER` with the server's address and `USER` with your login on it.

## 1. Get the install script

```
ssh USER@SERVER
```

```
sudo apt install -y git
```

```
git clone --depth 1 https://github.com/M0ti0n/KOSOVNICE.git
```

## 2. Install

```
sudo bash KOSOVNICE/deploy/ubuntu/install.sh
```

Another port than 8080 (the installer stops if 8080 is taken by another app):

```
sudo PORT=8090 bash KOSOVNICE/deploy/ubuntu/install.sh
```

A given version instead of the newest (2.13.2 or newer – older ones can't run this way):

```
sudo VERSION=2.13.2 bash KOSOVNICE/deploy/ubuntu/install.sh
```

The `KOSOVNICE` folder in your home is only needed for this first step; you can delete it afterwards.

The installer prints the address at the end, e.g. `http://SERVER:8080`. It can be run again safely; it keeps an
existing `config.ini` and the data.

What it sets up:

| | |
|---|---|
| Program | `/opt/kosovnice` – a clone of the repository (history without old file contents, ~2 MB), with its own Python environment `venv` |
| Settings | `/opt/kosovnice/config.ini` (`[db] postgres = dbname=kosovnice`) |
| Data folder | `/var/lib/kosovnice` (stock snapshot, caches, copies made before a database upgrade) |
| Database | PostgreSQL database `kosovnice`, owner role `kosovnice` |
| Service | `kosovnice.service` – starts with the server, restarts after a crash |
| Night copies | `/var/backups/kosovnice/kosovnice_YYYYMMDD_HHMM.dump`, 02:15, last 30 kept |
| HTTPS (step 3a) | `https://SERVER:8443` through Caddy, the same certificate as GNEZDO |

## 3. First sign-in

Open `http://SERVER:8080` in a browser, sign in as **Admin** (no password) and at once set a password in
KOSOVNICE → Administracija, then add the users.

## 3a. HTTPS (optional, recommended)

Without it the browser shows "Not secure" on `http://SERVER:8080`, and Edge won't install Kosovnice as an app.
The script puts Kosovnice behind the same Caddy and the same server certificate authority as GNEZDO's `https.sh`,
on port 8443:

```
sudo bash /opt/kosovnice/deploy/ubuntu/https.sh
```

Enter takes the server's name and address. Then Kosovnice is at `https://SERVER:8443`.

- **PCs that already trust GNEZDO's certificate need nothing more** – it is the same certificate authority.
- On a server without GNEZDO's HTTPS the script sets Caddy up itself and prints the one PowerShell line each PC
  runs once to trust the server's certificate (as in GNEZDO's guide); close Edge completely afterwards.
- As an app: Edge ⋯ → Apps → Install this site as an app.
- `http://SERVER:8080` keeps working.
- If GNEZDO's `https.sh` is run again later (it writes Caddy's settings anew), run this script again too.

## 4. Optional: bring the data from the test PC

The test PC keeps everything in `data\kosovnice.sqlite`. Stop Kosovnice there, copy the file to the server:

```
scp data\kosovnice.sqlite USER@SERVER:~
```

On the server, before anyone starts working (the copy replaces the starting material base and the Admin of a
fresh install, but refuses a database that already holds artikli or orders):

```
sudo systemctl stop kosovnice
```

```
sudo cp ~/kosovnice.sqlite /tmp/ && sudo chown kosovnice /tmp/kosovnice.sqlite
```

```
sudo -u kosovnice /opt/kosovnice/venv/bin/python /opt/kosovnice/tools/copy_db.py --from /tmp/kosovnice.sqlite --to-postgres "dbname=kosovnice"
```

```
sudo systemctl start kosovnice
```

Everything comes over with the same ids (materials, artikli, orders, users with their passwords, settings,
history, attachments).

## 4b. BOMs and orders from a PC when the server is already in use

`tools/merge_db.py` adds what the PC's Kosovnice has and the server does not – artikli with their kosovnice
(and sub-assemblies), orders (confirmed ones stay confirmed with their frozen kosovnice), hand-made materials,
attachments and history. The server's own artikli and orders are never changed: an artikel the server already
has (same drawing number) stays as it is and the copied orders use it; an order number it already has is
skipped. Company profiles for imports (Profili podjetij) and their table layouts come along too: the ones the server
lacks; a company it already has keeps its rules (`--no-profiles` leaves them out; with `--orders` / `--drawings`
they are not taken). All in one go or nothing.

On the PC: close Kosovnice (its window *and* the black server window, so everything is written into the file),
then from the Kosovnice folder in PowerShell:

```
scp data\kosovnice.sqlite USER@SERVER:~/pc.sqlite
```

On the server – first only look what would be copied:

```
sudo cp ~/pc.sqlite /tmp/ && sudo chown kosovnice /tmp/pc.sqlite
```

```
sudo -u kosovnice /opt/kosovnice/venv/bin/python /opt/kosovnice/tools/merge_db.py --from /tmp/pc.sqlite --to-postgres "dbname=kosovnice" --dry-run
```

If the list is right, copy (Kosovnice stops for a moment, so it picks everything up fresh):

```
sudo systemctl stop kosovnice
```

```
sudo -u kosovnice /opt/kosovnice/venv/bin/python /opt/kosovnice/tools/merge_db.py --from /tmp/pc.sqlite --to-postgres "dbname=kosovnice"
```

```
sudo systemctl start kosovnice
```

Only some of it: add `--orders N26-0012,N26-0013` (those orders with all their artikli) or
`--drawings 1561-03-00,1561-04-00` (those artikli with their sub-assemblies). Running it again adds only what is
still missing. The PC's file is only read. Both must run the same Kosovnice version's database (an older PC
file is upgraded in a temporary copy by itself).

## 5. Optional: DWG import (ODA File Converter)

Download the Linux `.deb` of ODA File Converter (opendesign.com → guestfiles → ODA File Converter), copy it to
the server and install it; Kosovnice finds `/usr/bin/ODAFileConverter` itself and runs it inside `xvfb-run`
(installed by the installer), since the server has no screen.

```
sudo apt install -y ./ODAFileConverter_QT6_lnxX64_*.deb
```

```
sudo systemctl restart kosovnice
```

Check: logo menu → O programu → DWG import is available.

## 5a. Optional: printers (drawings straight to the printer)

An order's drawings can go from the server straight to the printer of their format – for example A4 and A3 to
the copier, A2 and A1 to the plotter – without the browser's print window. The printers are added on the server
without a driver (IPP Everywhere / AirPrint); on the printer IPP (AirPrint) must be switched on.

Install the printing system and see what is there:

```
sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh
```

Add each printer with a short name and its IP address (examples – use your addresses):

```
sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh KONICA 192.168.1.50
```

```
sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh PLOTTER 192.168.1.51
```

One A4 test page:

```
sudo bash /opt/kosovnice/deploy/ubuntu/printers.sh --test KONICA
```

Then in Kosovnice: Nastavitve → Tiskanje → Tiskalniki – choose the printer for each format. A format left on
»v brskalniku« prints as before, from the browser's print window (that button stays on the drawings page too).

## 5b. CADCraft: the second way of reading a drawing (SRAKA's engine)

Kosovnice reads a drawing's parts list two ways and uses the better one: as before (a DWG converted by ODA, a DXF
directly) and through SRAKA's engine (built in, from [SRAKA](https://github.com/M0ti0n/SRAKA)), which flattens
Inventor's views, blocks and own objects into plain lines and texts first. For a DWG the engine needs CADCraft
(MIT / Apache-2.0, the same version SRAKA carries); `update.sh` and `install.sh` put it into `/opt/cadcraft` by
themselves (once, ~95 MB download, checked against its checksum). By hand:

```
sudo bash /opt/kosovnice/deploy/ubuntu/cadcraft.sh
```

A newer CADCraft can be installed later from the app itself: Nastavitve → Sistem → CADCraft → "Preveri novo
različico" / "Posodobi na …" (admin only). It goes into the data folder (`data/tools/cadcraft/<version>`, the
service can write there), is checked against the release's SHA256SUMS.txt and tried before it is used; the
earlier versions stay, one click goes back. The one in `/opt/cadcraft` is never changed.

Check: logo menu → O programu → "Uvoz DWG: ODA File Converter + pogon SRAKA (CADCraft)". The import review shows
SRAKA / ODA / DXF next to the file name and what the other way gave, with a link to switch.

## 6. Optional: order folders on the Windows server

Printing an order's drawings, laser folders and the SAOP stock file read Windows shares. Mount the share on the
Ubuntu server (read-only is enough) and enter the Linux path (e.g. `/mnt/narocila`) in Nastavitve.

```
sudo apt install -y cifs-utils
```

```
sudo mkdir -p /mnt/narocila
```

Put the Windows account into a file only root can read:

```
sudo nano /etc/kosovnice-smb
```

```
username=WINDOWS_USER
password=WINDOWS_PASSWORD
domain=WORKGROUP_OR_DOMAIN
```

```
sudo chmod 600 /etc/kosovnice-smb
```

Add one line to `/etc/fstab` (`sudo nano /etc/fstab`), with the real server and share name:

```
//WINDOWS_SERVER/NAROCILA  /mnt/narocila  cifs  credentials=/etc/kosovnice-smb,ro,iocharset=utf8,uid=kosovnice,gid=kosovnice,nofail,_netdev  0  0
```

```
sudo mount -a && ls /mnt/narocila | head
```

Then in Kosovnice: Nastavitve → Tiskanje → Risbe naročila → Mapa z naročili = `/mnt/narocila`.

## 7. Backups

Night copies are in `/var/backups/kosovnice`. A copy by hand:

```
sudo systemctl start kosovnice-backup
```

Restore a copy (stops Kosovnice, replaces the whole database):

```
sudo systemctl stop kosovnice
```

```
sudo -u kosovnice pg_restore --clean --if-exists --dbname="dbname=kosovnice" /var/backups/kosovnice/kosovnice_YYYYMMDD_HHMM.dump
```

```
sudo systemctl start kosovnice
```

Keep copies on another machine too (the server has one disk): mount a share of another server as in step 6
(read-write, without `ro`) and add its folder to the copy, or copy `/var/backups/kosovnice` there regularly.

## 8. Updates (from the repository)

Is a newer version out?

```
sudo bash /opt/kosovnice/deploy/ubuntu/update.sh --check
```

Update to the newest version:

```
sudo bash /opt/kosovnice/deploy/ubuntu/update.sh
```

A given version (also to go back to an older one; 2.13.2 or newer):

```
sudo bash /opt/kosovnice/deploy/ubuntu/update.sh 2.13.2
```

Each update makes a database copy first (`/var/backups/kosovnice/kosovnice_pred_posodobitvijo_…dump`), keeps
`config.ini`, the data and the database, installs new libraries if the version needs them, restarts the service
and checks that it answers. When the new version changes the database structure, the program upgrades it itself
on start (with one more copy in `/var/lib/kosovnice/backup`). Going back to an older version after such an
upgrade needs the database copy restored as well (see Backups) – the update says so if it happens. Afterwards
reload Kosovnice in the browsers (**Ctrl+F5**).

An installation made earlier from the zip becomes a repository clone by running the new `install.sh` once (as
in steps 1–2); `config.ini`, the data and the database stay.

## Everyday commands

```
systemctl status kosovnice
```

```
journalctl -u kosovnice -f
```

```
sudo systemctl restart kosovnice
```

Forgotten admin password (removes the passwords of all admins; data stays):

```
sudo -u kosovnice /opt/kosovnice/venv/bin/python /opt/kosovnice/server.py --config /opt/kosovnice/config.ini --reset-password
```

## Tests on the server (optional)

The whole test suite can run against a throw-away database on this PostgreSQL (it creates and drops its own
`kos_test_…` databases, never touches `kosovnice`). Once, the library that builds test PDFs:

```
sudo -u kosovnice /opt/kosovnice/venv/bin/pip install -r /opt/kosovnice/requirements-test.txt
```

Then:

```
cd /tmp && sudo -u postgres env KOS_TEST_PG="dbname=postgres" /opt/kosovnice/venv/bin/python /opt/kosovnice/tools/test/run_all.py --quick --out /tmp/kosovnice-test
```

The report is then in `/tmp/kosovnice-test/RESULTS.md`.
