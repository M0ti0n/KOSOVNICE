"""CADCraft for SRAKA's engine: which version is used, the newest on GitHub, and an update from Nastavitve → Sistem.

CADCraft (github.com/storytold/cadcraft, MIT / Apache-2.0) opens a DWG for SRAKA's engine, the second way of reading
a drawing's parts list (see imports.drawing_ways). The server's install puts the version SRAKA carries into
/opt/cadcraft (deploy/ubuntu/cadcraft.sh). The update here downloads a newer release into the data folder
(data/tools/cadcraft/<version>/ – the service may write there, not into /opt), checks it against the release's
SHA256SUMS.txt and that it starts, and switches to it. The earlier versions stay, so one click goes back if a new
one reads drawings worse. config.ini [dwg] cadcraft = a path always wins (then there is nothing to update here)."""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

REPO = "storytold/cadcraft"
API = os.environ.get("KOS_CADCRAFT_API", f"https://api.github.com/repos/{REPO}/releases/latest")
EXE = "cadcraft-cli.exe" if os.name == "nt" else "cadcraft-cli"
ASSET = re.compile(r"cadcraft-[\d.]+-windows-x64-portable\.zip$" if os.name == "nt" else r"cadcraft-[\d.]+-linux-x86_64\.tar\.gz$")
SYSTEM = [Path(os.environ[v], *q, EXE) for v, q in (("ProgramFiles", ("ArtCraft", "CADCraft")), ("LOCALAPPDATA", ("Programs", "CADCraft")))
          if os.environ.get(v)] if os.name == "nt" else [Path("/opt/cadcraft/bin/cadcraft-cli"), Path("/opt/sraka/cadcraft/cadcraft-cli")]
MAX_DOWNLOAD = 600 * 1024 * 1024
KEEP = 3                      # versions kept in the data folder (the one in use is never removed)

_dir = None                   # data/tools/cadcraft, set by the server (set_data_dir)
_lock = threading.Lock()
JOB = {"running": False, "step": "", "error": "", "done": ""}


def set_data_dir(data_dir):
    global _dir
    _dir = Path(data_dir) / "tools" / "cadcraft"


def _vkey(v):
    return [int(x) for x in re.findall(r"\d+", str(v))] or [0]


def version_of(exe):
    """'0.22.1' from `cadcraft-cli --version` ('cadcraft-cli 0.22.1 (…)'), else the VERSION file next to it."""
    exe = Path(exe)
    for f in (exe.parent / "VERSION", exe.parent.parent / "VERSION"):
        try:
            v = f.read_text(encoding="utf-8").strip()
            if v:
                return v
        except OSError:
            pass
    try:
        out = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=20).stdout
        m = re.search(r"(\d+\.\d+(?:\.\d+)?)", out)
        return m.group(1) if m else "?"
    except (OSError, subprocess.SubprocessError):
        return "?"


def versions():
    """[{version, path, where: 'podatki' | 'sistem'}] – what is installed, newest first."""
    out = []
    if _dir and _dir.is_dir():
        for d in _dir.iterdir():
            exe = d / EXE
            if d.is_dir() and exe.is_file():
                out.append({"version": d.name, "path": str(exe), "where": "podatki"})
    for exe in SYSTEM:
        if exe.is_file():
            v = version_of(exe)
            if not any(o["version"] == v for o in out):
                out.append({"version": v, "path": str(exe), "where": "sistem"})
    return sorted(out, key=lambda o: _vkey(o["version"]), reverse=True)


def _chosen():
    try:
        return (_dir / "active").read_text(encoding="utf-8").strip() if _dir else ""
    except OSError:
        return ""


def active():
    """The installed CADCraft to use: the one chosen here (Uporabi), else the newest. -> {version, path, where} or None"""
    vs = versions()
    want = _chosen()
    return next((v for v in vs if v["version"] == want), None) or (vs[0] if vs else None)


def use(version):
    vs = versions()
    if not any(v["version"] == version for v in vs):
        raise ValueError(f"CADCraft {version} ni nameščen.")
    _dir.mkdir(parents=True, exist_ok=True)
    (_dir / "active").write_text(version, encoding="utf-8")


def _get(url, limit=MAX_DOWNLOAD, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "Kosovnice", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Datoteka je prevelika.")
    return data


def latest():
    """The newest release on GitHub -> {version, date, asset, url, sums, notes}. ValueError when GitHub can't be reached."""
    try:
        rel = json.loads(_get(API, limit=5 * 1024 * 1024, timeout=20))
    except (OSError, ValueError) as e:
        raise ValueError(f"GitHub ni dosegljiv ({e.__class__.__name__}) – je strežnik povezan v internet?") from None
    assets = {a.get("name", ""): a.get("browser_download_url", "") for a in rel.get("assets") or []}
    name = next((n for n in assets if ASSET.search(n)), "")
    return {"version": str(rel.get("tag_name") or "").lstrip("v"), "date": (rel.get("published_at") or "")[:10], "asset": name,
            "url": assets.get(name, ""), "sums": next((u for n, u in assets.items() if n.upper().startswith("SHA256SUMS")), ""),
            "notes": (rel.get("body") or "")[:1500]}


def status():
    """For Nastavitve → Sistem (no network)."""
    from . import imports
    a = active()
    return {"active": a, "versions": versions(), "fixed": bool(imports.CADCRAFT_PATH), "fixed_path": imports.CADCRAFT_PATH,
            "writable": _dir is not None, "job": dict(JOB), "oda": imports.oda_version()}


def _install(rel):
    """Download, check, unpack, try, switch (runs in its own thread; JOB tells the screen how far it is)."""
    if not rel.get("url"):
        raise ValueError(f"V izdaji {rel.get('version')} ni paketa za ta sistem.")
    JOB["step"] = f"prenašam {rel['asset']} …"
    data = _get(rel["url"], timeout=600)
    if rel.get("sums"):
        JOB["step"] = "preverjam kontrolno vsoto …"
        sums = _get(rel["sums"], limit=1024 * 1024).decode("utf-8", "replace")
        want = next((ln.split()[0].lower() for ln in sums.splitlines() if ln.strip().endswith(rel["asset"])), "")
        if not want:
            raise ValueError("V SHA256SUMS.txt ni vrstice za ta paket.")
        if hashlib.sha256(data).hexdigest() != want:
            raise ValueError("Kontrolna vsota se ne ujema – prenos ni pravi, nič ni zamenjano.")
    else:
        raise ValueError("Izdaja nima SHA256SUMS.txt – brez kontrolne vsote ne namestim.")
    JOB["step"] = "razpakiram …"
    dest = _dir / rel["version"]
    tmp = Path(tempfile.mkdtemp(prefix="cadcraft-", dir=str(_dir)))
    try:
        exe_data = None
        if rel["asset"].endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                n = next((n for n in z.namelist() if n.endswith("/" + EXE) or n == EXE), None)
                exe_data = z.read(n) if n else None
        else:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
                m = next((m for m in t.getmembers() if m.isfile() and m.name.endswith("/bin/" + EXE)), None)
                exe_data = t.extractfile(m).read() if m else None
        if not exe_data:
            raise ValueError(f"V paketu ni {EXE}.")
        exe = tmp / EXE
        exe.write_bytes(exe_data)
        exe.chmod(0o755)
        (tmp / "VERSION").write_text(rel["version"], encoding="utf-8")
        JOB["step"] = "preizkušam …"
        r = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            raise ValueError("Novi CADCraft se na tem strežniku ne zažene – ostane prejšnji.")
        if dest.exists():
            shutil.rmtree(dest)
        tmp.rename(dest)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    use(rel["version"])
    # older ones in the data folder: the newest KEEP stay (and the one in /opt is never touched)
    mine = sorted([d for d in _dir.iterdir() if d.is_dir() and (d / EXE).is_file()], key=lambda d: _vkey(d.name), reverse=True)
    for d in mine[KEEP:]:
        shutil.rmtree(d, ignore_errors=True)


def start_update(rel, log=None):
    """Starts the update in the background; the screen asks status() how it goes. False when one is already running."""
    if _dir is None:
        raise ValueError("Mapa za podatke ni znana.")
    with _lock:
        if JOB["running"]:
            return False
        JOB.update(running=True, step="začenjam …", error="", done="")
    _dir.mkdir(parents=True, exist_ok=True)

    def run():
        try:
            _install(rel)
            JOB["done"] = rel["version"]
            if log:
                log(f"CADCraft posodobljen na {rel['version']}")
        except Exception as e:  # noqa – whatever went wrong is shown on the screen; the old one stays in use
            JOB["error"] = str(e) if isinstance(e, ValueError) else f"{type(e).__name__}: {e}"
            if log:
                log(f"CADCraft {rel.get('version')}: posodobitev ni uspela – {JOB['error']}")
        finally:
            JOB.update(running=False, step="")

    threading.Thread(target=run, daemon=True, name="cadcraft-update").start()
    return True
