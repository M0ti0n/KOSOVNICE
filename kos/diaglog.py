"""The diagnostic log (Nastavitve → Diagnostični dnevnik), as in GNEZDO: what happened on the server and in the
browsers, one JSON line per event in a file per day (data/logs/kosovnice-2026-12-27.log), so a problem can be looked at
afterwards. Kept 30 days and at most 200 MB; it can be switched off (the switch is stored in the logs folder, so it
holds for the whole server and survives a restart). Writing never stops the program: a line that cannot be written is
skipped. Names of orders, artikli and users are in it; passwords and file contents never are."""
import io
import json
import threading
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

KEEP_DAYS = 30
MAX_BYTES = 200 * 1024 * 1024


def cut(s, n):
    s = "" if s is None else str(s)
    return s if len(s) <= n else s[:n] + "..."


class DiagLog:
    def __init__(self, folder):
        self.dir = Path(folder).resolve()
        self._lock = threading.Lock()
        self._day = ""
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        self.enabled = self._read_switch()
        self._cleanup()

    # ---------------------------------------------------------------- switch
    @property
    def _switch(self):
        return self.dir / "diagnostics.json"

    def _read_switch(self):
        try:
            return bool(json.loads(self._switch.read_text(encoding="utf-8")).get("enabled", True))
        except (OSError, ValueError, AttributeError):
            return True       # on by default

    def set_enabled(self, on, by):
        if not on:
            self.write("log", f"Dnevnik je izklopil {by or 'nekdo'}")
        self.enabled = bool(on)
        try:
            self._switch.write_text(json.dumps({"enabled": self.enabled, "by": by, "at": datetime.now().isoformat(timespec="seconds")},
                                               ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        if on:
            self.write("log", f"Dnevnik je vklopil {by or 'nekdo'}")

    # ---------------------------------------------------------------- writing
    def write(self, kind, msg, data=None, user=None, browser=None, client=None, at=None):
        """One event. kind: api, error, auth, mcp, report, log, ui:…; who: the user, browser and computer it came from."""
        if not self.enabled:
            return
        now = datetime.now()
        e = {"t": now.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3], "clientT": at, "kind": cut(kind, 40), "msg": cut(msg, 4000),
             "user": user or None, "browser": browser or None, "client": client or None, "data": data}
        try:
            line = json.dumps({k: v for k, v in e.items() if v is not None}, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            line = json.dumps({"t": e["t"], "kind": e["kind"], "msg": e["msg"]}, ensure_ascii=False)
        with self._lock:
            try:
                day = now.strftime("%Y-%m-%d")
                if day != self._day:
                    self._day = day
                    self._cleanup()
                with open(self.dir / f"kosovnice-{day}.log", "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                pass

    # ---------------------------------------------------------------- files
    def _files(self):
        try:
            return sorted(self.dir.glob("kosovnice-*.log"))
        except OSError:
            return []

    def _cleanup(self):
        """Older than 30 days, then the oldest while over 200 MB: deleted (the newest day always stays)."""
        try:
            files = self._files()
            limit = f"kosovnice-{(datetime.now() - timedelta(days=KEEP_DAYS)).strftime('%Y-%m-%d')}.log"
            for f in [f for f in files if f.name < limit]:
                f.unlink(missing_ok=True)
                files.remove(f)
            total = sum(f.stat().st_size for f in files)
            for f in list(files):
                if total <= MAX_BYTES or len(files) <= 1:
                    break
                total -= f.stat().st_size
                f.unlink(missing_ok=True)
                files.remove(f)
        except OSError:
            pass

    def summary(self):
        files = self._files()
        size = 0
        for f in files:
            try:
                size += f.stat().st_size
            except OSError:
                pass
        return {"enabled": self.enabled, "dir": str(self.dir), "files": len(files), "size_mb": round(size / 1048576, 1),
                "oldest": files[0].name[10:-4] if files else None, "keep_days": KEEP_DAYS}

    def zip(self, days):
        """The last days' files as one zip (Prenesi dnevnik)."""
        start = f"kosovnice-{(datetime.now() - timedelta(days=max(1, days) - 1)).strftime('%Y-%m-%d')}.log"
        bio = io.BytesIO()
        with self._lock, zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
            for f in self._files():
                if f.name >= start:
                    try:
                        z.write(f, f.name)
                    except OSError:
                        pass
        return bio.getvalue()
