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

## 5a. CADCraft: the second way of reading a drawing (SRAKA's engine)

Kosovnice reads a drawing's parts list two ways and uses the better one: as before (a DWG converted by ODA, a DXF
directly) and through SRAKA's engine (built in, from [SRAKA](https://github.com/M0ti0n/SRAKA)), which flattens
Inventor's views, blocks and own objects into plain lines and texts first. For a DWG the engine needs CADCraft
(MIT / Apache-2.0, the same version SRAKA carries); `update.sh` and `install.sh` put it into `/opt/cadcraft` by
themselves (once, ~95 MB download, checked against its checksum). By hand:

```
sudo bash /opt/kosovnice/deploy/ubuntu/cadcraft.sh
```

Check: logo menu → O programu → "Uvoz DWG: ODA File Converter + pogon SRAKA (CADCraft)". The import review shows
SRAKA / ODA / DXF next to the file name and what the other way gave, with a link to switch.
