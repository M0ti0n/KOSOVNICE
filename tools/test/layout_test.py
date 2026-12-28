"""Does everything on screen stay where it belongs? Every screen, tab, settings section, menu, dialog and print page,
at 1920×1080 (the target), 1366×768, 1280×800 and 900×1000, in the light and the dark theme, with ordinary data and
with very long names (drawing numbers, names, customers, sklopi, notes, companies) – checked by measuring the page:

  text-overflow     the text of a button, tab, label, chip, heading … is wider than its box (spills out or is cut)
  text-overflow-y   a button's text wraps onto lines its box doesn't show
  text-outside      a text line of a button / tab / label lies outside the element (over its neighbours)
  cut-no-title      text cut with '…' and no tooltip to read the rest (listed separately: less serious)
  off-screen        part of an element is left or right of the window and nothing scrolls to it
  clipped           a button or field is partly hidden by a box around it (overflow hidden)
  covered           something else lies over the middle of a button, tab, link or field (it can't be clicked)
  overlap           two buttons / fields / tabs overlap each other
  must-see          a main button of the screen (Shrani, the number field …) is not fully visible at the top

Each check names width, theme and view; a failing view is saved as a picture in tools/test/results/layout/.
KOS_LAYOUT_QUICK=1: only 1920×1080 light (a few minutes); the full run takes 10–20 minutes.
KOS_LAYOUT_SIZES=900x1000,1366x768 and KOS_LAYOUT_THEMES=dark: only those."""
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import suite  # noqa: E402

SHOTS = Path(__file__).resolve().parent / "results" / "layout"
QUICK = os.environ.get("KOS_LAYOUT_QUICK") == "1"
SIZES = [(1920, 1080)] if QUICK else [(1920, 1080), (1366, 768), (1280, 800), (900, 1000)]
THEMES = ["light"] if QUICK else ["light", "dark"]
if os.environ.get("KOS_LAYOUT_SIZES"):          # e.g. "900x1000,1366x768": only these windows
    SIZES = [tuple(int(v) for v in x.lower().split("x")) for x in os.environ["KOS_LAYOUT_SIZES"].split(",") if "x" in x.lower()]
if os.environ.get("KOS_LAYOUT_THEMES"):         # "light", "dark" or "light,dark"
    THEMES = [t.strip() for t in os.environ["KOS_LAYOUT_THEMES"].split(",") if t.strip()]

AUDIT = r"""
(onlyIn) => {
  const W = innerWidth, H = innerHeight;
  const root = onlyIn ? document.querySelector(onlyIn) : document.body;
  if (!root) return [];
  const vis = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    for (let p = el; p; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (s.display === "none" || s.visibility === "hidden" || +s.opacity === 0) return false;
      if (p.hidden) return false;
      // the inside of a closed <details> is not shown (only its own <summary> is): no overlap or overflow to see there
      if (p.tagName === "DETAILS" && !p.open && !(el.closest("summary") && el.closest("summary").parentElement === p)) return false;
    }
    return true;
  };
  const desc = (el) => {
    if (!el) return "?";
    const t = (el.innerText || el.value || el.getAttribute("aria-label") || el.title || el.placeholder || "").trim().replace(/\s+/g, " ").slice(0, 40);
    const c = typeof el.className === "string" && el.className.trim() ? "." + el.className.trim().split(/\s+/).slice(0, 2).join(".") : "";
    return el.tagName.toLowerCase() + (el.id ? "#" + el.id : "") + c + (t ? ` "${t}"` : "");
  };
  const scrollsX = (el) => {
    for (let p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (/(auto|scroll)/.test(s.overflowX) && p.scrollWidth > p.clientWidth + 1) return true;
    }
    return false;
  };
  const clipper = (el) => {
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (/(hidden|clip)/.test(s.overflowX + s.overflowY)) return p;
      if (/(auto|scroll)/.test(s.overflowX + s.overflowY)) return null;    // a scroll box: the user can get there
    }
    return null;
  };
  const SEL = "button, a.btn, [role=tab], .maintabs a, #doctabs a, .ns-nav a, .mi, .chip, .badge, .tag, label, th, select, input:not([type=hidden]), textarea, h1, h2, h3, .rtabs button";
  const INTER = "button, a.btn, [role=tab], select, input:not([type=hidden]):not([type=file]), textarea, .maintabs a, #doctabs a, .ns-nav a, .mi";
  const els = [...root.querySelectorAll(SEL)].filter(vis);
  const out = [];
  const add = (kind, el, detail) => out.push({ kind, el: desc(el), detail });
  for (const el of els) {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    const field = /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName);
    if (!field && el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1 && !/(auto|scroll)/.test(s.overflowX)) {
      const ell = s.textOverflow === "ellipsis" && /(hidden|clip)/.test(s.overflowX);
      if (ell) { if (!el.title && !el.getAttribute("aria-label") && !(el.closest("[title]"))) add("cut-no-title", el, `${el.scrollWidth} > ${el.clientWidth} px`); }
      else add("text-overflow", el, `${el.scrollWidth} > ${el.clientWidth} px`);
    }
    if (!field && /^(BUTTON|A)$/.test(el.tagName) && el.clientHeight > 0 && el.scrollHeight > el.clientHeight + 2 && /(hidden|clip)/.test(s.overflowY))
      add("text-overflow-y", el, `${el.scrollHeight} > ${el.clientHeight} px`);
    if (/^(BUTTON|A|LABEL|TH)$/.test(el.tagName) || el.getAttribute("role") === "tab") {
      const rg = document.createRange();
      outer: for (const n of el.childNodes) {
        if (n.nodeType !== 3 || !n.textContent.trim()) continue;
        rg.selectNodeContents(n);
        for (const tr of rg.getClientRects()) {
          if (tr.width && (tr.right > r.right + 2 || tr.left < r.left - 2 || tr.bottom > r.bottom + 3 || tr.top < r.top - 3)) {
            add("text-outside", el, `text ${Math.round(tr.left)}–${Math.round(tr.right)} × ${Math.round(tr.top)}–${Math.round(tr.bottom)}, box ${Math.round(r.left)}–${Math.round(r.right)} × ${Math.round(r.top)}–${Math.round(r.bottom)}`);
            break outer;
          }
        }
      }
    }
    if ((r.right > W + 1 || r.left < -1) && !scrollsX(el) && getComputedStyle(el).position !== "fixed") add("off-screen", el, `x ${Math.round(r.left)}–${Math.round(r.right)} of ${W}`);
    if (el.matches(INTER)) {
      const cp = clipper(el);
      if (cp) {
        const c = cp.getBoundingClientRect();
        if (r.right > c.right + 1 || r.left < c.left - 1 || r.bottom > c.bottom + 1 || r.top < c.top - 1) add("clipped", el, `by ${desc(cp)}`);
      }
    }
  }
  // the part of a scroll or clipping box one sees: what is scrolled out of it (under a sticky footer, past an edge) is not on screen
  const inView = (el, x, y) => {
    for (let p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (/(auto|scroll|hidden|clip)/.test(s.overflowY + s.overflowX)) {
        const c = p.getBoundingClientRect();
        // 1 px margin: a row cut by the box edge, its middle a fraction of a pixel inside, is not "covered" by what follows the box
        if (x < c.left + 1 || x > c.right - 1 || y < c.top + 1 || y > c.bottom - 1) return false;
      }
    }
    return true;
  };
  const inter = els.filter((e) => e.matches(INTER));
  for (const el of inter) {
    const r = el.getBoundingClientRect();
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (x < 0 || y < 0 || x >= W || y >= H || !inView(el, x, y)) continue;
    const top = document.elementFromPoint(x, y);
    if (!top || top === el || el.contains(top) || top.contains(el)) continue;
    if (el.labels && [...el.labels].some((l) => l.contains(top))) continue;
    if (top.closest("label") && top.closest("label").contains(el)) continue;
    add("covered", el, "under " + desc(top));
  }
  for (let i = 0; i < inter.length; i++) for (let j = i + 1; j < inter.length; j++) {
    const a = inter[i], b = inter[j];
    if (a.contains(b) || b.contains(a)) continue;
    const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
    const w = Math.min(p.right, q.right) - Math.max(p.left, q.left), h = Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top);
    const ox = Math.max(p.left, q.left) + w / 2, oy = Math.max(p.top, q.top) + h / 2;
    if (w > 2 && h > 2 && inView(a, ox, oy) && inView(b, ox, oy)) add("overlap", a, `with ${desc(b)} (${Math.round(w)}×${Math.round(h)} px at x ${Math.round(Math.max(p.left, q.left))}, y ${Math.round(Math.max(p.top, q.top) + scrollY)})`);
  }
  const seen = new Set();
  return out.filter((o) => { const k = o.kind + o.el; if (seen.has(k)) return false; seen.add(k); return true; });
}
"""

MUST = {"artikel": ["#a_save", "#h_drawing"], "narocilo": ["#n_save", "#n_num"]}

LONG = "ZELO DOLGO IME KI SE NE KONČA " * 6
LONG_NO = "1234-56-78-90-ABCDEFGHIJKLMNOPQRSTUV-ZR"

with suite("Kosovnice – postavitev na zaslonu (besedilo in gumbi ostanejo na svojem mestu)") as (chk, srv):
    c = srv.client()
    SHOTS.mkdir(parents=True, exist_ok=True)
    for f in SHOTS.glob("*.png"):
        f.unlink()

    # ------------------------------------------------------------------ data: ordinary and very long
    _, mats = c.get("/api/materials?q=pl%205")
    pl = mats["items"][0]
    _, sub = c.post("/api/artikli", {"drawing_no": "1600-02-01", "drawing_name": "NOSILEC", "lines": [{"pos": "1", "material_id": pl["id"], "qty": 2, "length": 300, "width": 120}]})
    _, art = c.post("/api/artikli", {"drawing_no": "1600-01-01", "drawing_name": "OKVIR STROJA", "artikel_no": "512345", "note": "Opomba.", "lines": [
        {"pos": "1", "material_id": pl["id"], "qty": 1, "length": 800, "width": 400},
        {"pos": "2", "kind": "sub", "child_id": sub["id"], "qty": 2},
        {"pos": "3", "naziv": "VIJAK M10X30", "qty": 8, "unit_mass": 0.03, "calc": "C"}]})
    _, artl = c.post("/api/artikli", {"drawing_no": LONG_NO, "drawing_name": LONG.strip(), "artikel_no": "599999", "note": LONG * 3, "lines": [
        {"pos": str(i + 1), "material_id": pl["id"], "qty": 99999, "length": 9999999, "width": 9999999, "note": LONG} for i in range(6)]
        + [{"pos": "77", "naziv": LONG.strip()[:120], "qty": 1, "unit_mass": 123456.789, "calc": "C"}]})
    sk = [{"id": f"s{i}", "name": f"SKLOP {i} {LONG[:40].strip()}"} for i in range(12)]
    _, nar = c.post("/api/narocila", {"number": "N26-0800", "name": "Stroj", "customer": "Kupec d.o.o.", "customer_ref": "26/0800", "due_date": "2027-02-01",
                                      "sklopi": sk[:2], "lines": [{"pos": "1", "drawing_no": "1600-01-01", "qty": 1, "sklop": "s0"},
                                                                  {"pos": "2", "drawing_no": "1600-02-01", "qty": 4, "sklop": "s1"}]})
    _, narl = c.post("/api/narocila", {"number": "N26-" + "9" * 26, "name": LONG.strip(), "customer": LONG.strip()[:100], "customer_ref": "X" * 60,
                                       "note": LONG * 4, "due_date": "2020-01-01", "sklopi": sk,
                                       "lines": [{"pos": str(i + 1), "drawing_no": f"{LONG_NO}-{i}", "name": LONG.strip()[:100], "qty": 9999, "sklop": f"s{i % 12}",
                                                  "note": LONG[:80]} for i in range(40)]})
    c.post("/api/import/companies", {"name": "PODJETJE " + LONG.strip()[:60], "customer": LONG.strip()[:80], "rules": {"sklopi": "\n".join(s["name"] for s in sk)}})
    c.put("/api/company", {"sklopi": "\n".join(s["name"] for s in sk[:6])})

    VIEWS = [("home", "#/domov", None), ("artikel-new", "#/artikel/new", "artikel"), ("artikel", f"#/artikel/{art['id']}", "artikel"),
             ("artikel-long", f"#/artikel/{artl['id']}", "artikel"), ("order-new", "#/narocilo/new", "narocilo"),
             ("order", f"#/narocilo/{nar['id']}", "narocilo"), ("order-long", f"#/narocilo/{narl['id']}", "narocilo"),
             ("materials", "#/materiali", None), ("material-edit", f"#/materiali/{pl['id']}", None), ("recognition", "#/materiali/prep", None),
             ("warnings", "#/materiali/opozorila", None), ("search", "#/iskanje/" + "OKVIR", None), ("search-long", "#/iskanje/ZELO", None),
             ("print-drawings", "#/tisk/risbe", None), ("print-artikel", f"#/tisk/artikel/{art['id']}/kos/1", None),
             ("print-order", f"#/tisk/narocilo/{narl['id']}/delavnica/1", None), ("print-usage", f"#/tisk/narocilo/{narl['id']}/poraba/1", None),
             ("settings", "#/nastavitve", None)]

    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as pw:
        br = pw.chromium.launch()

        def settle(pg, ms=700):
            pg.wait_for_timeout(ms)
            if pg.is_visible(".askbox"):
                b = pg.locator(".askbox [data-alt], .askbox [data-no], .askbox [data-cancel]").first
                if b.count():
                    b.click()
                pg.wait_for_timeout(300)

        def audit(pg, name, only=None):
            if not only:
                pg.evaluate("window.scrollTo(0, 0)")     # measured at the top: a sticky bar over scrolled content is fine
                pg.wait_for_timeout(100)
            probs = pg.evaluate(AUDIT, only)
            serious = [p for p in probs if p["kind"] != "cut-no-title"]
            soft = [p for p in probs if p["kind"] == "cut-no-title"]
            if serious or soft:
                pg.screenshot(path=str(SHOTS / (re.sub(r"[^\w.-]+", "_", name)[:120] + ".png")), full_page=True)
            chk.ok(f"{name}: text and buttons in place", not serious, [f"{p['kind']}: {p['el']} – {p['detail']}" for p in serious[:8]])
            if soft:
                chk.ok(f"{name}: text cut with … has a tooltip", False, [f"{p['el']} – {p['detail']}" for p in soft[:6]])

        def must_see(pg, name, kind):
            for sel in MUST.get(kind, []):
                box = pg.evaluate(f"""(() => {{ const e = document.querySelector('{sel}'); if (!e) return null; const r = e.getBoundingClientRect();
                    return [r.left, r.top, r.right, r.bottom, innerWidth, innerHeight]; }})()""")
                ok = box is not None and box[0] >= 0 and box[1] >= 0 and box[2] <= box[4] and box[3] <= box[5]
                chk.ok(f"{name}: must-see {sel} fully visible", ok, box)

        for (w, h) in SIZES:
            for theme in THEMES:
                tag = f"{w}x{h} {theme}"
                pg = br.new_page(viewport={"width": w, "height": h})
                pg.on("pageerror", lambda e, t=tag: errs.append((t, str(e)[:200])))
                pg.on("dialog", lambda d: d.dismiss())
                pg.goto(srv.base + "/#/domov")
                settle(pg, 1200)
                pg.evaluate(f"PREFS.set('theme', '{theme}')")
                # many open documents: the document tabs must fold into 'more'
                for v in VIEWS:
                    if v[2] and not v[1].endswith("new"):
                        pg.goto(srv.base + "/" + v[1])
                        settle(pg, 500)
                for name, url, kind in VIEWS:
                    pg.goto(srv.base + "/" + url)
                    settle(pg, 1100)
                    if pg.evaluate("window.scrollX") != 0:
                        pg.evaluate("window.scrollTo(0, 0)")
                    audit(pg, f"{tag} {name}")
                    if kind:
                        must_see(pg, f"{tag} {name}", kind)
                    tabs = pg.locator(".rtabs button:not([disabled]), .ntabs button:not([disabled]), [role=tab]:not([disabled])")
                    n_tabs = min(tabs.count(), 8)
                    for i in range(n_tabs):
                        t = tabs.nth(i)
                        try:
                            label = (t.inner_text(timeout=800) or f"tab{i}").strip().split("\n")[0][:20]
                            t.click(timeout=1500)
                        except Exception:  # noqa – a tab that went away after the click before
                            continue
                        settle(pg, 600)
                        audit(pg, f"{tag} {name} › {label}")
                    if name == "settings":
                        for sec in pg.locator(".ns-nav a[data-sec]").all():
                            sid = sec.get_attribute("data-sec")
                            try:
                                sec.click(timeout=1500)
                            except Exception:  # noqa
                                continue
                            settle(pg, 700)
                            audit(pg, f"{tag} settings › {sid}")
                            if sid == "uvoz" and pg.locator("[data-cedit]").count():
                                pg.locator("[data-cedit]").first.click()
                                settle(pg, 600)
                                audit(pg, f"{tag} settings › uvoz › company dialog", "#modal")
                                pg.keyboard.press("Escape")
                                settle(pg, 300)
                    if pg.locator("details:not([open])").count():
                        # closed sections (Opozorila): measured again with every section opened, as a user would see them
                        pg.evaluate("document.querySelectorAll('details').forEach((d) => (d.open = true))")
                        settle(pg, 500)
                        audit(pg, f"{tag} {name} › all sections open")
                    if name == "artikel":
                        pg.click("#a_del")
                        pg.wait_for_timeout(500)
                        audit(pg, f"{tag} artikel › delete question", ".askbox")
                        pg.keyboard.press("Escape")
                        settle(pg, 300)
                # menus
                pg.goto(srv.base + "/#/domov")
                settle(pg, 800)
                pg.click("#brandBtn")
                pg.wait_for_timeout(400)
                audit(pg, f"{tag} main menu")
                pg.keyboard.press("Escape")
                pg.click("#btnUser")
                pg.wait_for_timeout(400)
                audit(pg, f"{tag} user button")
                settle(pg, 300)
                pg.evaluate("toast('Shranjeno: ' + 'zelo dolgo sporočilo '.repeat(12), true)")
                pg.wait_for_timeout(200)
                audit(pg, f"{tag} long error message", "#toast")
                pg.evaluate("PREFS.set('theme', 'light')")
                pg.close()
        # sign-in screen and administration
        from harness import Server
        with Server(signin=True) as s2:
            for (w, h) in SIZES[:1] + SIZES[-1:]:
                pg = br.new_page(viewport={"width": w, "height": h})
                pg.on("pageerror", lambda e: errs.append(("signin", str(e)[:200])))
                pg.goto(s2.base + "/")
                pg.wait_for_timeout(1200)
                audit(pg, f"{w}x{h} sign-in screen", "#signin")      # the sign-in box lies over the app on purpose
                pg.fill("#si_name", "Admin")
                pg.keyboard.press("Enter")
                pg.wait_for_timeout(1200)
                pg.goto(s2.base + "/#/administracija")
                pg.wait_for_timeout(1200)
                audit(pg, f"{w}x{h} administration")
                pg.close()
        br.close()
    chk.ok("no JavaScript errors", not errs, errs[:10])
