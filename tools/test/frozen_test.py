"""Frozen BOMs of a confirmed order over MCP, as SOVA and DETEL read them.

A confirmed order (status potrjeno) keeps its BOMs as they were at confirmation (the snapshot); the order's report
uses them. SOVA and DETEL read an order with get_order and then each drawing with get_artikel – with order = the
order's id, get_artikel gives the artikel as frozen in that order (frozen: true), so they count the same pieces as
KOS's report, even after somebody changed an artikel for another order.

Checked: the pieces counted from get_order + get_artikel {id, order} (sub-assemblies too) equal the order's report,
before and after a quantity, a name and a sub-assembly are changed; without order today's BOM; »Prevzemi novo« for a
line gives the new one, and with line (line_id from get_order) exactly what that line uses; an unlocked order gives today's (frozen: false); an artikel deleted after confirmation is
still given; a wrong or missing order is ignored; by drawing_no too; and an id is only an id (an artikel number or
an order number with the same digits doesn't count)."""
import json
import urllib.request

from harness import suite

with suite("Kosovnice – zamrznjene kosovnice potrjenega naročila (MCP)", signin=True) as (chk, srv):
    a = srv.client("Admin")
    a.put("/api/mcp", {"enabled": True})
    _, t = a.post("/api/mcp/tokens", {"name": "SOVA", "user_id": a.get("/api/users")[1][0]["id"]})

    def call(tool, args):
        req = urllib.request.Request(srv.base + "/mcp", data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                     "params": {"name": tool, "arguments": args}}).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + t["token"]})
        with urllib.request.urlopen(req, timeout=60) as r:
            res = json.loads(r.read())["result"]
        return res.get("isError"), (res["content"][0]["text"] if res.get("isError") else json.loads(res["content"][0]["text"]))

    _, mats = a.get("/api/materials?q=pl%203")
    pl = next(m for m in mats["items"] if m["name"].upper().startswith("PL 3"))
    _, sub = a.post("/api/artikli", {"drawing_no": "FZ-200", "drawing_name": "NOSILEC", "lines": [
        {"pos": "1", "material_id": pl["id"], "qty": 2, "length": 300, "width": 100}]})
    _, sub2 = a.post("/api/artikli", {"drawing_no": "FZ-210", "drawing_name": "OPORA", "lines": [
        {"pos": "1", "material_id": pl["id"], "qty": 5, "length": 100, "width": 100}]})
    _, top = a.post("/api/artikli", {"drawing_no": "FZ-100", "drawing_name": "OKVIR", "lines": [
        {"pos": "1", "material_id": pl["id"], "qty": 2, "length": 800, "width": 400},
        {"pos": "2", "kind": "sub", "child_id": sub["id"], "qty": 3},
        {"pos": "3", "kind": "sub", "child_id": sub2["id"], "qty": 1}]})
    _, N = a.post("/api/narocila", {"number": "N27-0050", "name": "STROJ FZ", "lines": [
        {"pos": "1", "drawing_no": "FZ-100", "qty": 4},
        {"pos": "2", "drawing_no": "FZ-200", "qty": 1}]})

    def report_pieces():
        _, rep = a.get(f"/api/narocila/{N['id']}/report")
        return sum(r.get("total_qty") or 0 for r in rep["tree"] if r["type"] == "mat" and r.get("material_id") == pl["id"]), rep["net"]

    def sova_pieces(with_order=True, with_line=False):
        """Counted as SOVA does: get_order, then get_artikel for each line and each sub-assembly."""
        _, G = call("get_order", {"id": N["id"]})
        tot, net = 0.0, 0.0

        def walk(aid, mult, line):
            nonlocal tot
            _, A = call("get_artikel", {"id": aid, **({"order": N["id"]} if with_order else {}), **({"line": line} if with_line else {})})
            for l in A["lines"]:
                if l["type"] == "sub-assembly":
                    walk(l["artikel_id"], mult * l["qty"], line)
                elif l.get("ident") == pl.get("ident") and l.get("name") == pl["name"]:
                    tot += mult * l["qty"]
            return A
        for ln in G["lines"]:
            A = walk(ln["artikel_id"], ln["qty"], ln["line_id"])
            net += ln["qty"] * A["net_kg_per_piece"]
        return tot, net

    chk.head("a draft order: today's BOM")
    _, A = call("get_artikel", {"id": top["id"], "order": N["id"]})
    chk.ok("not confirmed yet: today's, frozen: false", A.get("frozen") is False and A.get("name") == "OKVIR", {k: A.get(k) for k in ("frozen", "name")})

    chk.head("confirmed, then changed for another order")
    code, _ = a.post(f"/api/narocila/{N['id']}/confirm")
    chk.ok("order confirmed", code == 200, code)
    want = report_pieces()
    got = sova_pieces()
    chk.ok("pieces of PL 3 from get_order + get_artikel {id, order} = the order's report", got[0] == want[0], (got, want))
    # change a quantity (2 → 9) in the sub-assembly, the name of the top, and swap a sub-assembly
    _, S = a.get(f"/api/artikli/{sub['id']}")
    a.put(f"/api/artikli/{sub['id']}", dict(S, lines=[dict(S["lines"][0], qty=9)], base_updated=S["updated"]))
    _, T = a.get(f"/api/artikli/{top['id']}")
    _, new_sub = a.post("/api/artikli", {"drawing_no": "FZ-220", "drawing_name": "NOVA OPORA", "lines": [
        {"pos": "1", "material_id": pl["id"], "qty": 7, "length": 100, "width": 100}]})
    tl = [dict(l) for l in T["lines"]]
    tl[2] = dict(tl[2], child_id=new_sub["id"])
    code, r = a.put(f"/api/artikli/{top['id']}", dict(T, drawing_name="OKVIR NOV", lines=tl, base_updated=T["updated"]))
    chk.ok("artikli changed after confirmation", code == 200, (code, r if code != 200 else ""))
    after = report_pieces()
    chk.ok("the order's report is the same (frozen)", after == want, (after, want))
    got = sova_pieces()
    chk.ok("get_artikel {id, order}: still the same pieces as the report (was 99 vs 78 in SOVA)", got[0] == want[0], (got, want))
    chk.near("…and the same net mass (Σ line qty × net_kg_per_piece)", got[1], want[1], 1e-6)
    today = sova_pieces(with_order=False)
    chk.ok("get_artikel {id}: today's BOM (more pieces now)", today[0] > want[0], (today, want))
    _, A = call("get_artikel", {"id": top["id"], "order": N["id"]})
    subs = [(l["drawing_no"], l["name"]) for l in A["lines"] if l["type"] == "sub-assembly"]
    chk.ok("frozen top: its old name, frozen: true, the order it is frozen in", A.get("name") == "OKVIR" and A.get("frozen") is True
           and (A.get("frozen_in_order") or {}).get("number") == "N27-0050" and A.get("changed_since") is True, {k: A.get(k) for k in ("name", "frozen", "frozen_in_order", "changed_since")})
    chk.ok("…its old sub-assemblies with their names and numbers", subs == [("FZ-200", "NOSILEC"), ("FZ-210", "OPORA")], subs)
    _, A2 = call("get_artikel", {"id": top["id"]})
    chk.ok("without order: the new name and the new sub-assembly, no frozen key", A2.get("name") == "OKVIR NOV" and "frozen" not in A2
           and any(l.get("drawing_no") == "FZ-220" for l in A2["lines"]), {k: A2.get(k) for k in ("name", "frozen")})
    _, A3 = call("get_artikel", {"drawing_no": "FZ-200", "order": N["id"]})
    chk.ok("by drawing_no with order: frozen too (2 pieces, not 9)", A3.get("frozen") is True and A3["lines"][0]["qty"] == 2, A3.get("lines"))
    fr_lines = A["lines"][0]
    chk.ok("the shape of a line is the same (pos, type, qty, length_mm, width_mm, ident)",
           all(k in fr_lines for k in ("pos", "type", "qty", "length_mm", "width_mm", "ident")), fr_lines)

    chk.head("an artikel deleted after the confirmation")
    # FZ-210 is only a sub-assembly of FZ-100 (now replaced by FZ-220), so it can be deleted
    code, r = a.delete(f"/api/artikli/{sub2['id']}")
    chk.ok("FZ-210 deleted (no longer used anywhere)", code == 200, (code, r))
    err, D = call("get_artikel", {"id": sub2["id"], "order": N["id"]})
    chk.ok("get_artikel {id, order}: still given from the order, deleted_since: true", not err and D.get("frozen") is True
           and D.get("drawing_no") == "FZ-210" and D.get("deleted_since") is True and D["lines"][0]["qty"] == 5, (err, D))
    err, D2 = call("get_artikel", {"id": sub2["id"]})
    chk.ok("…without order: not found (as before)", err and "No artikel" in D2, (err, D2))
    got = sova_pieces()
    chk.ok("the count still equals the report", got[0] == want[0], (got, want))

    chk.head("»Prevzemi novo« for one line")
    _, Nc = a.get(f"/api/narocila/{N['id']}")
    l2 = next(l for l in Nc["lines"] if l["pos"] == "2")
    code, r = a.post(f"/api/narocila/{N['id']}/refresh-line", {"line_id": l2["id"]})
    chk.ok("line 2 (FZ-200) taken over anew", code == 200, (code, r))
    _, A4 = call("get_artikel", {"id": sub["id"], "order": N["id"]})
    chk.ok("FZ-200 with order: the new one (9 pieces) – the newest frozen version counts", A4.get("frozen") is True and A4["lines"][0]["qty"] == 9, A4.get("lines"))
    rp = report_pieces()
    chk.ok("the report changed by the taken-over line only (1 × 9 instead of 1 × 2 pieces)", rp[0] == want[0] + 7, (rp, want))
    # FZ-200 is now frozen twice: inside FZ-100 in line 1 (2 pieces) and in line 2, taken over (9 pieces)
    _, A9 = call("get_artikel", {"id": sub["id"], "order": N["id"], "line": Nc["lines"][0]["id"]})
    chk.ok("with line = line 1: FZ-200 as line 1 uses it (2 pieces)", A9.get("frozen") is True and A9["lines"][0]["qty"] == 2, A9.get("lines"))
    got = sova_pieces(with_line=True)
    chk.ok("counted with line (line_id from get_order): equals the report again", got[0] == rp[0], (got, rp))
    chk.near("…and the net mass", got[1], rp[1], 1e-6)
    _, G = call("get_order", {"id": N["id"]})
    chk.ok("get_order lines carry line_id", all(isinstance(l.get("line_id"), int) for l in G["lines"]), G["lines"])
    err, A10 = call("get_artikel", {"id": sub["id"], "order": N["id"], "line": 999999})
    chk.ok("a line not in the order: as without line (the newest), no error", not err and A10["lines"][0]["qty"] == 9, (err, A10))

    chk.head("unlocked, wrong order, ids")
    a.post(f"/api/narocila/{N['id']}/unlock")
    _, A5 = call("get_artikel", {"id": top["id"], "order": N["id"]})
    chk.ok("unlocked (osnutek): today's, frozen: false", A5.get("frozen") is False and A5.get("name") == "OKVIR NOV", {k: A5.get(k) for k in ("frozen", "name")})
    for bad in (999999, "abc", True, [1], -3, 0):
        err, A6 = call("get_artikel", {"id": top["id"], "order": bad})
        chk.ok(f"order={bad!r}: as without order, no error", not err and A6.get("name") == "OKVIR NOV", (err, str(A6)[:120]))
    # an artikel number with the digits of another artikel's id
    _, X = a.post("/api/artikli", {"drawing_no": "FZ-900", "drawing_name": "ZAMENJAVA", "artikel_no": f"{top['id']:06d}", "lines": []})
    err, A7 = call("get_artikel", {"id": top["id"]})
    chk.ok("get_artikel {id}: only the id counts (an artikel number with the same digits is another artikel)",
           not err and A7.get("id") == top["id"], (err, str(A7)[:150]))
    err, A8 = call("get_artikel", {"id": 987654})
    chk.ok("get_artikel {id} that doesn't exist: an error, not some artikel with that number", err, (err, str(A8)[:150]))
    _, Y = a.post("/api/narocila", {"number": str(N["id"]), "name": "ŠTEVILKA KOT ID", "lines": []})
    err, G = call("get_order", {"id": N["id"]})
    chk.ok("get_order {id}: only the id counts (an order numbered like the id is another order)",
           not err and G.get("number") == "N27-0050", (err, str(G)[:150]))
    err, G2 = call("get_order", {"number": str(N["id"])})
    chk.ok("get_order {number}: the order with that number", not err and G2.get("id") == Y["id"], (err, str(G2)[:150]))
