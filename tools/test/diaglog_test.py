"""Diagnostic log (2.23, as in GNEZDO – Nastavitve → Diagnostični dnevnik): one JSON line per event in a file per day in
data/logs; every call that changes something, fails or is slow is written with who (user, browser id, computer),
reading calls are not; a server error carries its traceback; sign-ins (also refused ones, never the password),
MCP tool calls, the browsers' own events and 'Prijavi težavo'; switching off (admin only with sign-in) stops writing
and survives a restart; download as a zip of the last days; old days and too big a log cleaned away; the screen."""
import io
import json
import os
import sys
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import Server, suite  # noqa: E402

from kos import diaglog  # noqa: E402


def lines(srv):
    d = srv.tmp / "data" / "logs"
    out = []
    for f in sorted(d.glob("kosovnice-*.log")):
        out += [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    return out


with suite("Kosovnice – diagnostični dnevnik") as (chk, srv):
    c = srv.client()

    chk.head("what is written")
    L = lines(srv)
    chk.ok("server start written", any(e["kind"] == "start" and "zagnane" in e["msg"] for e in L), L[:3])
    n0 = len(lines(srv))
    c.get("/api/artikli")
    c.get("/api/materials?q=pl")
    chk.ok("reading calls are not written", len(lines(srv)) == n0, lines(srv)[n0:])
    _, mats = c.get("/api/materials?q=pl%205")
    code, a = c.post("/api/artikli", {"drawing_no": "LOG-1", "drawing_name": "ZA DNEVNIK", "lines": [
        {"pos": "1", "material_id": mats["items"][0]["id"], "qty": 1, "length": 100, "width": 100}]})
    L = lines(srv)
    save = [e for e in L if e["kind"] == "api" and e["msg"].startswith("POST /api/artikli 200")]
    chk.ok("a save: method, path, status, time, computer", save and save[-1].get("client") and " ms" in save[-1]["msg"], save[-1:] or L[-3:])
    code, r = c.post("/api/artikli", {"drawing_no": "LOG-1", "drawing_name": "DRUGI", "lines": []})
    L = lines(srv)
    chk.ok("a refused save: status and the message given", any(e["msg"].startswith("POST /api/artikli 409") and "LOG-1" in e["msg"] for e in L)
           or any(e["msg"].startswith("POST /api/artikli 400") for e in L), [e["msg"] for e in L[-3:]])
    c.get("/api/artikli/99999999")
    chk.ok("a failed read is written (404)", any(e["msg"].startswith("GET /api/artikli/99999999 404") for e in lines(srv)), [e["msg"] for e in lines(srv)[-2:]])
    for e in lines(srv):
        assert "password" not in json.dumps(e).lower() or "geslo" in e["msg"], e

    chk.head("browsers, problem reports")
    code, _ = c.call("POST", "/api/logs/client", {"user": "x", "browser": "b-test", "events": [
        {"t": "2026-12-27T10:00:00Z", "kind": "nav", "msg": "#/narocilo/5"}, {"t": "2026-12-27T10:00:01Z", "kind": "error", "msg": "Napaka na strani: x is undefined", "data": {"at": "core.js:1:2"}}]})
    L = lines(srv)
    ui = [e for e in L if e["kind"].startswith("ui:")]
    chk.ok("browser events: kind, message, the browser's time, data", code == 204 and [e["kind"] for e in ui[-2:]] == ["ui:nav", "ui:error"]
           and ui[-1]["clientT"] == "2026-12-27T10:00:01Z" and ui[-1]["data"]["at"] == "core.js:1:2", ui[-2:])
    code, r = c.post("/api/logs/report", {"text": "  ", "context": {}})
    chk.ok("an empty report refused", code == 400, (code, r))
    code, r = c.post("/api/logs/report", {"text": "Uvoz se ustavi pri 2. strani", "context": {"page": "#/narocilo/5"}})
    rep = [e for e in lines(srv) if e["kind"] == "REPORT"]
    chk.ok("'Prijavi težavo': a marked line with the page", code == 200 and rep and "PRIJAVLJENA TEŽAVA: Uvoz se ustavi" in rep[-1]["msg"]
           and rep[-1]["data"]["page"] == "#/narocilo/5", rep[-1:])

    chk.head("settings, download, switching off")
    code, s = c.get("/api/logs/settings")
    chk.ok("settings: on, folder, one day, size", code == 200 and s["enabled"] is True and s["files"] == 1 and s["keep_days"] == 30
           and s["dir"].endswith("logs"), s)
    code, z = c.get("/api/logs/download?days=3")
    names = zipfile.ZipFile(io.BytesIO(z)).namelist()
    chk.ok("download: a zip with today's file", code == 200 and names == [f"kosovnice-{datetime.now():%Y-%m-%d}.log"], names)
    code, z = c.get("/api/logs/download?days=abc")
    chk.ok("download with a bad number of days still works", code == 200)
    code, s = c.put("/api/logs/settings", {"enabled": False, "by": "Tester"})
    n1 = len(lines(srv))
    c.post("/api/artikli", {"drawing_no": "LOG-2", "lines": []})
    c.post("/api/logs/client", {"events": [{"kind": "nav", "msg": "x"}]})
    code, r = c.post("/api/logs/report", {"text": "x"})
    chk.ok("switched off: nothing more written, report refused (409)", s["enabled"] is False and len(lines(srv)) == n1 and code == 409, (len(lines(srv)), n1, code))
    chk.ok("who switched it off is the last line", "izklopil Tester" in lines(srv)[-1]["msg"], lines(srv)[-1])
    srv.restart()
    c = srv.client()
    chk.ok("still off after a restart", c.get("/api/logs/settings")[1]["enabled"] is False)
    c.put("/api/logs/settings", {"enabled": True, "by": "Tester"})
    chk.ok("on again: written", "vklopil Tester" in lines(srv)[-1]["msg"] and c.get("/api/logs/settings")[1]["enabled"] is True)

    chk.head("only an admin switches it (sign-in on)")
    with Server(signin=True) as s2:
        adm = s2.client("Admin")
        adm.post("/api/users", {"name": "Janez", "password": "j4nez", "is_admin": False})
        u = s2.client("Janez", "j4nez")
        code, r = u.put("/api/logs/settings", {"enabled": False})
        chk.ok("a user can't switch it off", code == 403 and u.get("/api/logs/settings")[1]["enabled"] is True, (code, r))
        code, r = u.post("/api/logs/report", {"text": "Janez prijavlja"})
        L = lines(s2)
        chk.ok("a user can report; the line names him (signed in: who it really is)", code == 200
               and any(e["kind"] == "REPORT" and e["user"] == "Janez" for e in L), [e for e in L if e["kind"] == "REPORT"])
        chk.ok("his sign-in is written", any(e["kind"] == "auth" and e["msg"] == "Janez se je prijavil" for e in L))
        from api_test import Client
        Client(s2.base).post("/api/auth/signin", {"name": "Janez", "password": "napačno-geslo-123"})
        L = lines(s2)
        chk.ok("a refused sign-in: the name, never the password", any(e["kind"] == "auth" and "zavrnjena" in e["msg"] and "Janez" in e["msg"] for e in L)
               and "napačno-geslo-123" not in json.dumps(L, ensure_ascii=False), [e for e in L if e["kind"] == "auth"][-2:])
        # QA 2.23: a password typed into the name field ended up in the log, and every user could download it
        Client(s2.base).post("/api/auth/signin", {"name": "geslo-v-imenu-77", "password": ""})
        L = lines(s2)
        chk.ok("a refused sign-in with a name nobody has: 'neznano ime', not what was typed",
               "geslo-v-imenu-77" not in json.dumps(L, ensure_ascii=False) and any(e["kind"] == "auth" and "neznano ime" in e["msg"] for e in L),
               [e for e in L if e["kind"] == "auth"][-2:])
        code, _ = u.get("/api/logs/download?days=1")
        chk.ok("signed in: a user (not admin) can't download the log", code == 403, code)
        code, _ = Client(s2.base).get("/api/logs/download?days=1")
        chk.ok("…nor anybody not signed in", code == 401, code)
        code, _ = adm.get("/api/logs/download?days=1")
        chk.ok("…an admin can", code == 200, code)
        c2 = s2.client("Admin")
        c2.post("/api/artikli", {"drawing_no": "LOG-S", "lines": []})
        chk.ok("signed in: the save names the user", any(e["msg"].startswith("POST /api/artikli 200") and e.get("user") == "Admin" for e in lines(s2)))

    chk.head("cleaning old days and size")
    import tempfile
    d = Path(tempfile.mkdtemp(prefix="kos_log_"))
    old = d / f"kosovnice-{(datetime.now() - timedelta(days=40)):%Y-%m-%d}.log"
    old.write_text('{"t":"x"}\n')
    keep = d / f"kosovnice-{(datetime.now() - timedelta(days=3)):%Y-%m-%d}.log"
    keep.write_text('{"t":"y"}\n')
    lg = diaglog.DiagLog(d)
    chk.ok("a day older than 30 days deleted, newer kept", not old.exists() and keep.exists())
    big = d / f"kosovnice-{(datetime.now() - timedelta(days=2)):%Y-%m-%d}.log"
    with open(big, "wb") as f:
        f.truncate(diaglog.MAX_BYTES + 10)
    lg._day = ""
    lg.write("api", "nov dan")
    chk.ok("over 200 MB: the oldest days go first, today stays", not keep.exists() and (d / f"kosovnice-{datetime.now():%Y-%m-%d}.log").exists(),
           sorted(p.name for p in d.iterdir()))
    os.chmod(d, 0o500)
    try:
        lg.write("api", "ne gre")      # a folder that can't be written: skipped, never an error
        chk.ok("a log that can't be written is skipped", True)
    finally:
        os.chmod(d, 0o700)

    chk.head("screen")
    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1600, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(srv.base + "/#/domov")
        pg.wait_for_timeout(1500)
        pg.goto(srv.base + "/#/materiali")
        pg.wait_for_timeout(800)
        pg.evaluate("window.setTimeout(() => { throw new Error('preizkusna napaka') }, 0)")
        pg.wait_for_timeout(1500)
        L = lines(srv)
        chk.ok("the browser's opening, page changes and errors reach the log", any(e["kind"] == "ui:open" for e in L)
               and any(e["kind"] == "ui:nav" and "materiali" in e["msg"] for e in L)
               and any(e["kind"] == "ui:error" and "preizkusna napaka" in e["msg"] for e in L), [e["kind"] + " " + e["msg"][:40] for e in L[-6:]])
        chk.ok("with the browser's id", any(e["kind"] == "ui:error" and (e.get("browser") or "").startswith("b-") for e in L))
        pg.goto(srv.base + "/#/nastavitve")
        pg.wait_for_timeout(1000)
        if pg.is_visible(".askbox"):
            pg.click(".askbox [data-alt], .askbox [data-yes]")
            pg.wait_for_timeout(500)
        pg.click('.ns-nav a[data-sec="dnevnik"]')
        pg.wait_for_selector("#lg_on")
        chk.ok("settings section: on, days kept, folder", pg.is_checked("#lg_on") and "shranjen" in pg.text_content("#lg_box") and "logs" in pg.text_content("#lg_box"))
        pg.fill("#lg_text", "Preizkus s strani")
        pg.click("#lg_send")
        pg.wait_for_timeout(800)
        chk.ok("'Prijavi' writes the report", any(e["kind"] == "REPORT" and "Preizkus s strani" in e["msg"] for e in lines(srv)))
        pg.select_option("#lg_days", "7")
        chk.ok("download link follows the days", pg.get_attribute("#lg_dl", "href").endswith("days=7"))
        with pg.expect_download() as dl:
            pg.click("#lg_dl")
        chk.ok("download gives a zip", dl.value.suggested_filename.startswith("kosovnice-dnevnik-") and dl.value.suggested_filename.endswith("7d.zip"), dl.value.suggested_filename)
        pg.uncheck("#lg_on")
        pg.wait_for_timeout(800)
        chk.ok("switched off from the screen", c.get("/api/logs/settings")[1]["enabled"] is False and pg.is_disabled("#lg_text"))
        pg.check("#lg_on")
        pg.wait_for_timeout(800)
        chk.ok("and on again", c.get("/api/logs/settings")[1]["enabled"] is True)
        br.close()
    chk.ok("no JavaScript errors (besides the test's own)", not [e for e in errs if "preizkusna napaka" not in e], errs)
