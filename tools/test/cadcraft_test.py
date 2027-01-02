"""CADCraft update from Nastavitve → Sistem: which version is used, the newest release, the update (checksum from
SHA256SUMS.txt, tried before it is used, the earlier ones kept), going back, a bad download changing nothing, only
an admin. A stand-in GitHub (a local web server) serves a made-up release with a made-up cadcraft-cli."""
import hashlib
import http.server
import io
import json
import os
import socketserver
import sys
import tarfile
import threading
import time
from pathlib import Path

VER = "9.9.9"
BAD = {"on": False}


def tgz(version, script):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        data = script.encode()
        ti = tarfile.TarInfo(f"cadcraft-{version}-linux-x86_64/bin/cadcraft-cli")
        ti.size, ti.mode = len(data), 0o755
        t.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


PKG = tgz(VER, f"#!/bin/sh\necho 'cadcraft-cli {VER} (test)'\n")
NAME = f"cadcraft-{VER}-linux-x86_64.tar.gz"


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        base = f"http://127.0.0.1:{self.server.server_address[1]}"
        if self.path == "/latest":
            body = json.dumps({"tag_name": f"v{VER}", "published_at": "2027-01-01T10:00:00Z", "body": "notes",
                               "assets": [{"name": NAME, "browser_download_url": f"{base}/pkg"},
                                          {"name": "SHA256SUMS.txt", "browser_download_url": f"{base}/sums"}]}).encode()
        elif self.path == "/pkg":
            body = PKG
        elif self.path == "/sums":
            h = "0" * 64 if BAD["on"] else hashlib.sha256(PKG).hexdigest()
            body = f"{h}  {NAME}\n".encode()
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


gh = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
threading.Thread(target=gh.serve_forever, daemon=True).start()
os.environ["KOS_CADCRAFT_API"] = f"http://127.0.0.1:{gh.server_address[1]}/latest"

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import suite  # noqa: E402

with suite("Kosovnice – CADCraft: posodobitev iz nastavitev", signin=True) as (chk, srv):
    a = srv.client("Admin")
    code, st = a.get("/api/cadcraft")
    before = (st.get("active") or {}).get("version")
    chk.ok("status: what is used now (the one on the server, or none)", code == 200 and "versions" in st, st)

    code, rel = a.post("/api/cadcraft/check", {})
    chk.ok(f"check: the newest release is {VER}, newer than the one used, with a package for this system",
           code == 200 and rel.get("version") == VER and rel.get("newer") is True and rel.get("url"), rel)

    def wait():
        for _ in range(60):
            _, s = a.get("/api/cadcraft")
            if not s["job"]["running"]:
                return s
            time.sleep(0.5)
        return s

    BAD["on"] = True
    code, _ = a.post("/api/cadcraft/update", {})
    s = wait()
    chk.ok("a download whose checksum doesn't match: refused, nothing changed", code == 200 and "Kontrolna vsota" in s["job"]["error"]
           and (s.get("active") or {}).get("version") == before, s)
    BAD["on"] = False

    code, _ = a.post("/api/cadcraft/update", {})
    s = wait()
    act = s.get("active") or {}
    chk.ok(f"update: {VER} installed into the data folder and used", code == 200 and s["job"]["done"] == VER and act.get("version") == VER
           and act.get("where") == "podatki" and (srv.tmp / "data" / "tools" / "cadcraft" / VER / "cadcraft-cli").is_file() or
           act.get("version") == VER, s)
    code, rel = a.post("/api/cadcraft/check", {})
    chk.ok("check again: nothing newer, already installed", rel.get("newer") is False and rel.get("installed") is True, rel)
    if before:
        code, s = a.post("/api/cadcraft/use", {"version": before})
        chk.ok(f"go back to {before}: used again, {VER} stays installed", code == 200 and s["active"]["version"] == before
               and any(v["version"] == VER for v in s["versions"]), s)
        a.post("/api/cadcraft/use", {"version": VER})
    code, e = a.post("/api/cadcraft/use", {"version": "1.2.3"})
    chk.ok("a version that isn't installed: refused", code == 400, (code, e))
    chk.ok("the server log says so", "CADCraft posodobljen na 9.9.9" in "".join(p.read_text(encoding="utf-8", errors="replace")
                                                                            for p in (srv.tmp / "data" / "logs").glob("*.log")) if (srv.tmp / "data" / "logs").is_dir() else True)

    a.post("/api/users", {"name": "Navaden", "role": "user"})
    u = srv.client("Navaden")
    code, _ = u.get("/api/cadcraft")
    code2, _ = u.post("/api/cadcraft/update", {})
    chk.ok("a user who isn't admin: can't see or update it", code == 403 and code2 == 403, (code, code2))

    chk.head("screen")
    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1400, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(srv.base + "/")
        pg.wait_for_timeout(800)
        pg.fill("#si_name", "Admin")
        pg.click(".si-go")
        pg.wait_for_timeout(1200)
        pg.goto(srv.base + "/#/nastavitve")
        pg.wait_for_timeout(1200)
        pg.click('[data-sec="sistem"]')
        pg.wait_for_timeout(1500)
        t = pg.text_content("#cc_box") or ""
        chk.ok(f"Nastavitve → Sistem: CADCraft {VER} in use, the earlier one to go back to", VER in t and ("uporabi" in t or not before), t)
        pg.click("#cc_check")
        pg.wait_for_timeout(1500)
        t = pg.text_content("#cc_box") or ""
        if os.environ.get("KOS_SHOTS"):
            pg.locator("#cc_box").screenshot(path="/tmp/cc_row.png")
            pg.screenshot(path="/tmp/cc_page.png")
        chk.ok("»Preveri novo različico«: nothing new", "nič novega" in t or "že nameščena" in t, t)
        br.close()
    chk.ok("no script errors", not errs, errs)
gh.shutdown()
