"""Kosovnice and the other apps: what SOVA and DETEL read from KOS, how an AI app reaches it, and what other programs
get from it.

SOVA (production overview) and DETEL (operators' tablets) read orders from KOS over MCP – POST /mcp, JSON-RPC
'tools/call' with a Bearer key – using three tools: list_orders, get_order, get_artikel. This suite calls them the
way those apps do (their C# clients: Sova.Api/Kos.cs, Detel.Api/Kos.cs) and checks every field those apps read, its
type, and what they do with errors: 401 → wrong key, 404 → MCP switched off, a tool error → 'isError' with a text.
Changes in KOS must show up in the next call (DETEL watches 'updated'; an order deleted in KOS is gone from the list).

If clones of the other apps are given (KOS_SOVA_REPO, KOS_DETEL_REPO), the fields of their test fakes of KOS
(tests/fake_kos.py) are checked against the real KOS too: a field their fake has and KOS doesn't is drift.

Also: the stdio bridge for AI apps (tools/mcp_bridge.py), what a browser page may not do (Origin), the Excel files
other programs open (artikel, order, materials, profiles), and the shared-settings file. GNEZDO: KOS does not talk
to GNEZDO yet (GNEZDO has a read-only status API meant for KOS later) – nothing to test here."""
import io
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import suite  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# what SOVA's and DETEL's KOS clients read (see the module text) – field: allowed types (missing = not given)
LIST_ORDER = {"id": int, "number": str, "name": str, "customer": str, "status": str, "updated": str, "url": str, "lines": int}
ORDER = {"id": int, "number": str, "name": str, "customer": str, "status": str, "updated": str, "url": str, "sklopi": list, "lines": list}
ORDER_LINE = {"pos": str, "drawing_no": str, "artikel_no": str, "name": str, "artikel_id": int, "qty": (int, float), "sklop": str}
ARTIKEL = {"id": int, "drawing_no": str, "name": str, "url": str, "lines": list}
ART_LINE = {"pos": str, "type": str, "qty": (int, float), "name": str, "kind": str, "mat": str, "drawing_no": str, "artikel_id": int,
            "length_mm": (int, float), "width_mm": (int, float), "diameter_mm": (int, float), "inner_diameter_mm": (int, float)}


def bad_types(obj, spec, where):
    out = []
    for k, t in spec.items():
        if k in obj and obj[k] is not None and not isinstance(obj[k], t):
            out.append(f"{where}.{k} is {type(obj[k]).__name__}: {obj[k]!r}"[:160])
    return out


with suite("Kosovnice – povezave z drugimi programi (SOVA, DETEL, AI, datoteke)", signin=True) as (chk, srv):
    a = srv.client("Admin")

    def rpc(key, msg, headers=None, raw=None):
        h = {"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {}), **(headers or {})}
        req = urllib.request.Request(srv.base + "/mcp", data=raw if raw is not None else json.dumps(msg).encode(), method="POST", headers=h)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, None

    def call(key, tool, args):
        """As SOVA/DETEL do: the tool's text is JSON; isError → the text is the message."""
        code, r = rpc(key, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}})
        if code != 200 or not isinstance(r, dict):
            return code, None, None
        if "error" in r:
            return code, "rpc", r["error"].get("message")
        res = r["result"]
        txt = res["content"][0]["text"]
        if res.get("isError"):
            return code, "tool", txt
        return code, None, json.loads(txt)

    # ------------------------------------------------------------------ data an order of a real shape
    _, mats = a.get("/api/materials?q=pl%205")
    pl = mats["items"][0]
    _, mats = a.get("/api/materials?q=cev")
    cev = next((m for m in mats["items"] if m.get("calc") in ("O", "R")), mats["items"][0])
    _, sub = a.post("/api/artikli", {"drawing_no": "KT-200-01", "drawing_name": "NOSILEC", "lines": [
        {"pos": "1", "material_id": pl["id"], "qty": 2, "length": 300, "width": 120}]})
    _, top = a.post("/api/artikli", {"drawing_no": "KT-100-00", "drawing_name": "OKVIR", "artikel_no": "512345", "lines": [
        {"pos": "1", "material_id": pl["id"], "qty": 1, "length": 800, "width": 400},
        {"pos": "2", "material_id": cev["id"], "qty": 4, "length": 650, "d_out": 48.3, "d_in": 40.3},
        {"pos": "3", "kind": "sub", "child_id": sub["id"], "qty": 2},
        {"pos": "4", "naziv": "VIJAK M10X30", "qty": 8, "unit_mass": 0.03, "calc": "C"}]})
    _, N = a.post("/api/narocila", {"number": "N26-0700", "name": "Stroj KT", "customer": "Kupec d.o.o.", "customer_ref": "26/0700",
                                    "sklopi": [{"id": "s1", "name": "OKVIR"}, {"id": "s2", "name": "POGON"}],
                                    "lines": [{"pos": "1", "drawing_no": "KT-100-00", "qty": 1, "sklop": "s1"},
                                              {"pos": "2", "drawing_no": "KT-200-01", "qty": 3, "sklop": "s2"},
                                              {"pos": "3", "drawing_no": "KT-300-NOVA", "name": "NOVA RISBA", "qty": 1}]})

    chk.head("MCP access as SOVA/DETEL set it up")
    code, _ = rpc("", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    chk.ok("MCP off: 404 (SOVA/DETEL say 'MCP is off in KOS')", code == 404, code)
    a.put("/api/mcp", {"enabled": True})
    _, t = a.post("/api/mcp/tokens", {"name": "SOVA", "user_id": a.get("/api/users")[1][0]["id"]})
    key = t["token"]
    code, _ = rpc("", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    chk.ok("no key: 401 ('wrong key')", code == 401, code)
    code, _ = rpc("kos_wrong", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    chk.ok("wrong key: 401", code == 401, code)
    code, r = rpc(key, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = [x["name"] for x in (r or {}).get("result", {}).get("tools", [])]
    chk.ok("the three tools SOVA and DETEL use are there", {"list_orders", "get_order", "get_artikel"} <= set(names), names)
    code, _ = rpc(key, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers={"Origin": "http://evil.example"})
    chk.ok("a web page (Origin header) is refused (403)", code == 403, code)
    code, r = rpc(key, None, raw=b"{not json")
    chk.ok("broken JSON: a JSON-RPC error, not a crash", code in (200, 400) and (r is None or "error" in r), (code, r))

    chk.head("list_orders – as SOVA (limit 1 to test the link, query + 50) and DETEL (limit 200)")
    for args in ({"limit": 1}, {"query": "", "limit": 50}, {"query": "kt", "limit": 50}, {"limit": 200}):
        code, err, r = call(key, "list_orders", args)
        ok = code == 200 and not err and isinstance(r, dict) and isinstance(r.get("found"), int) and isinstance(r.get("orders"), list)
        chk.ok(f"list_orders {args}: found + orders", ok, (code, err, str(r)[:300]))
    code, err, r = call(key, "list_orders", {"query": "kt", "limit": 50})
    o = next((x for x in (r or {}).get("orders", []) if x.get("number") == "N26-0700"), None)
    chk.ok("the order found by its name ('kt' in 'Stroj KT')", o is not None, r)
    if o:
        chk.ok("every field SOVA/DETEL read is there: id, number, name, customer, status, updated, url, lines",
               all(k in o for k in LIST_ORDER), sorted(o))
        chk.ok("…with the right types (lines = a count)", not bad_types(o, LIST_ORDER, "order"), bad_types(o, LIST_ORDER, "order"))
        chk.ok("url opens the order in KOS", o.get("url", "").endswith(f"#/narocilo/{N['id']}"), o.get("url"))

    chk.head("get_order – the order with its sklopi and lines")
    code, err, g = call(key, "get_order", {"id": N["id"]})
    chk.ok("answers", code == 200 and not err and isinstance(g, dict), (code, err, str(g)[:300]))
    g = g or {}
    chk.ok("order fields", all(k in g for k in ORDER) and not bad_types(g, ORDER, "order"), (sorted(g), bad_types(g, ORDER, "order")))
    lines = g.get("lines") or []
    chk.ok("3 lines in order of pos", [l.get("pos") for l in lines] == ["1", "2", "3"], [l.get("pos") for l in lines])
    bt = [b for i, l in enumerate(lines) for b in bad_types(l, ORDER_LINE, f"lines[{i}]")]
    chk.ok("line fields have the types SOVA/DETEL expect", not bt, bt)
    chk.ok("each line names its drawing and quantity", all(l.get("drawing_no") and isinstance(l.get("qty"), (int, float)) for l in lines), lines)
    chk.ok("lines with an artikel carry artikel_id (SOVA/DETEL then call get_artikel)", lines and lines[0].get("artikel_id") == top["id"]
           and lines[1].get("artikel_id") == sub["id"], [(l.get("drawing_no"), l.get("artikel_id")) for l in lines])
    sk = g.get("sklopi") or []
    sk_names = [s if isinstance(s, str) else (s or {}).get("name") for s in sk]
    chk.ok("sklopi listed; a line's sklop is one of them (by name)", set(sk_names) >= {"OKVIR", "POGON"}
           and lines[0].get("sklop") in sk_names and lines[1].get("sklop") == "POGON", (sk, [l.get("sklop") for l in lines]))
    chk.ok("a line without a sklop has none (not an empty string)", "sklop" not in lines[2] or lines[2]["sklop"] in (None,), lines[2])

    chk.head("get_artikel – the kosovnica, sub-assemblies to follow")
    code, err, ar = call(key, "get_artikel", {"id": top["id"]})
    ar = ar or {}
    chk.ok("artikel fields", code == 200 and not err and all(k in ar for k in ARTIKEL) and not bad_types(ar, ARTIKEL, "artikel"),
           (code, err, sorted(ar), bad_types(ar, ARTIKEL, "artikel")))
    L = ar.get("lines") or []
    bt = [b for i, l in enumerate(L) for b in bad_types(l, ART_LINE, f"lines[{i}]")]
    chk.ok("line fields have the types SOVA/DETEL expect", not bt, bt)
    types = [l.get("type") for l in L]
    chk.ok("kinds: material, material, sub-assembly, and the bought part", len(L) == 4 and types[2] == "sub-assembly" and types[0] == "material", types)
    s = L[2] if len(L) > 2 else {}
    chk.ok("the sub-assembly names its drawing and artikel_id, ×2", s.get("drawing_no") == "KT-200-01" and s.get("artikel_id") == sub["id"] and s.get("qty") == 2, s)
    chk.ok("a plate: length and width in mm", L and L[0].get("length_mm") == 800 and L[0].get("width_mm") == 400, L[:1])
    chk.ok("a tube: length and diameters in mm", len(L) > 1 and L[1].get("length_mm") == 650 and L[1].get("diameter_mm") in (48.3,) and L[1].get("inner_diameter_mm") in (40.3, None),
           L[1:2])
    code, err, ar2 = call(key, "get_artikel", {"id": sub["id"]})
    chk.ok("following the sub-assembly works", code == 200 and not err and (ar2 or {}).get("drawing_no") == "KT-200-01", (err, ar2))

    chk.head("errors as SOVA/DETEL show them")
    for tool, args in (("get_order", {"id": 99999999}), ("get_artikel", {"id": 99999999}), ("get_order", {}), ("get_order", {"id": "abc"}),
                       ("list_orders", {"limit": -5}), ("list_orders", {"limit": "x"}), ("no_such_tool", {})):
        code, err, r = call(key, tool, args)
        chk.ok(f"{tool} {args}: HTTP 200 with an error and a readable message", code == 200 and err in ("tool", "rpc") and r and len(str(r)) < 600
               or (tool == "list_orders" and code == 200 and not err), (code, err, r))

    chk.head("changes in KOS reach the next call")
    before = g.get("updated")
    time.sleep(1.1)
    cur = a.get(f"/api/narocila/{N['id']}")[1]
    a.put(f"/api/narocila/{N['id']}", dict(cur, name="Stroj KT – spremenjen", lines=cur["lines"] + [{"pos": "4", "drawing_no": "KT-200-01", "qty": 1}],
                                          base_updated=cur.get("updated")))
    code, err, g2 = call(key, "get_order", {"id": N["id"]})
    chk.ok("name and new line seen", (g2 or {}).get("name") == "Stroj KT – spremenjen" and len((g2 or {}).get("lines", [])) == 4, g2)
    chk.ok("'updated' changed (DETEL refreshes by it)", (g2 or {}).get("updated") and (g2 or {}).get("updated") != before, (before, (g2 or {}).get("updated")))
    a.put(f"/api/artikli/{sub['id']}", dict(a.get(f"/api/artikli/{sub['id']}")[1], drawing_name="NOSILEC NOV"))
    code, err, ar3 = call(key, "get_artikel", {"id": sub["id"]})
    chk.ok("an edited artikel is seen", (ar3 or {}).get("name") == "NOSILEC NOV", ar3)
    _, N2 = a.post("/api/narocila", {"number": "N26-0701", "name": "Za brisanje", "lines": []})
    a.call("DELETE", f"/api/narocila/{N2['id']}")
    code, err, r = call(key, "list_orders", {"query": "N26-0701", "limit": 50})
    chk.ok("an order deleted in KOS is gone from list_orders", not any(o.get("number") == "N26-0701" for o in (r or {}).get("orders", [])), r)
    code, err, r = call(key, "get_order", {"id": N2["id"]})
    chk.ok("…and get_order says so", err in ("tool", "rpc"), (err, r))
    a.call("DELETE", f"/api/mcp/tokens/{t['id']}")
    code, _ = rpc(key, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    chk.ok("a removed key stops working at once (401)", code == 401, code)
    _, t = a.post("/api/mcp/tokens", {"name": "DETEL", "user_id": a.get("/api/users")[1][0]["id"]})
    key = t["token"]

    chk.head("the other apps' test fakes against the real KOS (drift)")
    for env, app in (("KOS_SOVA_REPO", "SOVA"), ("KOS_DETEL_REPO", "DETEL")):
        repo = os.environ.get(env, "")
        fake = Path(repo) / "tests" / "fake_kos.py" if repo else None
        if not fake or not fake.is_file():
            chk.ok(f"{app}: skipped (set {env} to a clone of {app} to compare its fake KOS with this one)", True)
            continue
        import importlib.util
        sys.path.insert(0, str(fake.parent))          # the fake imports its own sample data
        try:
            for m_ in ("sample", "fake_kos"):
                sys.modules.pop(m_, None)
            spec = importlib.util.spec_from_file_location(f"fake_{app}", fake)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        finally:
            sys.path.remove(str(fake.parent))
        fo, fa = mod.order(1), mod.artikel(1)
        real_o = call(key, "get_order", {"id": N["id"]})[2] or {}
        real_a = call(key, "get_artikel", {"id": top["id"]})[2] or {}
        miss = [k for k in fo if k not in real_o] + [f"lines.{k}" for k in fo["lines"][0] if k not in {kk for l in real_o.get("lines", []) for kk in l}]
        miss += [f"artikel.{k}" for k in fa if k not in real_a]
        miss += [f"artikel.lines.{k}" for k in {kk for l in fa["lines"] for kk in l} if k not in {kk for l in real_a.get("lines", []) for kk in l}]
        chk.ok(f"{app}: every field its fake KOS gives, the real KOS gives too", not miss, miss)
        lo = call(key, "list_orders", {"limit": 50})[2] or {}
        chk.ok(f"{app}: list_orders shape (found + orders)", "found" in lo and "orders" in lo, sorted(lo))

    chk.head("the stdio bridge for AI apps (tools/mcp_bridge.py)")
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_order", "arguments": {"id": N["id"]}}}]
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "mcp_bridge.py"), srv.base + "/mcp", "--key", key],
                       input="\n".join(json.dumps(m) for m in msgs) + "\n", capture_output=True, text=True, timeout=60)
    out = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
    ids = [o.get("id") for o in out]
    chk.ok("answers initialize, tools/list, tools/call – one line each, notification gets none", ids == [1, 2, 3], (ids, p.stderr[-400:]))
    chk.ok("the order comes through the bridge", out and "N26-0700" in json.dumps(out[-1], ensure_ascii=False), str(out[-1:])[:300])
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "mcp_bridge.py"), srv.base + "/mcp", "--key", "kos_wrong"],
                       input=json.dumps(msgs[2]) + "\n", capture_output=True, text=True, timeout=60)
    out = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
    chk.ok("wrong key through the bridge: a JSON-RPC error the AI app can show", out and "error" in out[0] and out[0].get("id") == 2, p.stdout[:300])
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "mcp_bridge.py"), "http://127.0.0.1:9/mcp", "--key", key, "--timeout", "3"],
                       input=json.dumps(msgs[2]) + "\n", capture_output=True, text=True, timeout=60)
    out = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
    chk.ok("KOS not running: a JSON-RPC error, the bridge keeps going", out and "error" in out[0], (p.stdout[:300], p.stderr[-300:]))

    chk.head("files other programs open")
    from openpyxl import load_workbook
    for path, what in ((f"/api/artikli/{top['id']}/export.xlsx", "artikel"), (f"/api/narocila/{N['id']}/export.xlsx?n=1", "order"),
                       ("/api/materials/export.xlsx", "materials")):
        code, x = a.get(path)
        try:
            wb = load_workbook(io.BytesIO(x))
            cells = [str(v) for ws in wb for row in ws.iter_rows(values_only=True) for v in row if v is not None]
            good = code == 200 and len(cells) > 5
        except Exception as e:  # noqa – not an Excel file
            good, cells = False, [repr(e)]
        chk.ok(f"{what} Excel opens (openpyxl) and has content", good, (code, cells[:6]))
    code, x = a.get(f"/api/artikli/{top['id']}/export.xlsx")
    wb = load_workbook(io.BytesIO(x))
    allc = " ".join(str(v) for ws in wb for row in ws.iter_rows(values_only=True) for v in row if v is not None)
    chk.ok("artikel Excel names the drawing, the SAOP number and the sub-assembly", "KT-100-00" in allc and "512345" in allc and "KT-200-01" in allc, allc[:300])
    code, ex = a.get("/api/import/companies/export")
    chk.ok("profiles export: the documented format (kosovnice-profili-podjetij v1)", code == 200 and ex.get("format") == "kosovnice-profili-podjetij" and ex.get("version") == 1, str(ex)[:200])
