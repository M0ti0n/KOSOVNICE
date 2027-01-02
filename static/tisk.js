/* TISK – printable pages (browser print / save as PDF), laid out by Nastavitve → Tiskanje. */
"use strict";

const PRINT_KINDS = [["kos", "Kosovnica"], ["delavnica", "Delavniški list"], ["poraba", "Poraba materiala"]];

App.route(/^\/tisk\/(artikel|narocilo)\/(\d+)\/(kos|delavnica|poraba)(?:\/([\d.]+))?(?:\?sk=([\w,-]*))?$/, async (src, id, kind, n, sk) => {
  const count = Number(n) || 1;
  sk = sk || "";                       // SKLOPI of an order: print only these (empty = whole order)
  const q = sk ? "?sk=" + sk : "";
  const c = App.company || (await App.api("GET", "/api/company"));
  const p = c.print;
  const rep = await App.api("GET", `/api/${src === "artikel" ? "artikli" : "narocila"}/${id}/report?n=1${sk ? "&sk=" + sk : ""}`);
  const skNames = (rep.sklopi || []).join(", ");
  const root = rep.root;
  const title = src === "artikel" ? root.drawing_no : narNo(root);
  const name = src === "artikel" ? root.drawing_name : root.name;
  // the browser offers document.title as the PDF file name – same naming rule as exports
  const files = c.files || {};
  const base = src === "artikel"
    ? fileName(files.artikel, { naziv: root.drawing_name, risba: root.drawing_no, artikel: root.artikel_no })
    : fileName(files.narocilo, { stevilka: narNo(root), naziv: root.name, kupec: root.customer });
  document.title = base + (skNames ? ` - ${skNames}` : "") + (kind === "kos" ? "" : ` - ${({ delavnica: "Delavniški list", poraba: "Poraba materiala" })[kind]}`);

  const meta = src === "artikel"
    ? [root.artikel_no ? ["Artikel", root.artikel_no] : null, ["Število kosov", fmtIn(count)]]
    : [root.customer ? ["Kupec", root.customer] : null, root.due_date ? ["Rok dobave", fmtDue(root.due_date)] : null, skNames ? ["Sklop", skNames] : null, ["Kompletov", fmtIn(count)],
      root.number && root.offer_no ? ["Ponudba", root.offer_no] : null,
      root.status === "potrjeno" ? ["Stanje", "potrjeno " + (root.confirmed_at || "").slice(0, 10).split("-").reverse().join(".")] : ["Stanje", "osnutek"]];
  const body = kind === "kos" ? printKos(rep, count, p, src) : kind === "delavnica" ? printShop(rep, count, src) : printUse(rep, count);
  const today = new Date().toLocaleDateString("sl-SI");

  $("#view").innerHTML = `
  <div class="print-bar">
    <a class="btn sm" href="#/${src}/${id}">← Nazaj</a>
    <div class="seg">${PRINT_KINDS.map(([k, l]) => `<a class="${k === kind ? "on" : ""}" href="#/tisk/${src}/${id}/${k}/${count}${q}">${l}</a>`).join("")}${src === "narocilo" ? `<a href="#/tisk/mapa/${id}${q}" title="naslovnice map za risbe, ena za vsak sklop">Mape (A3)</a>` : ""}</div>
    <label class="small">${src === "artikel" ? "Kosov" : "Kompletov"} <input class="f num" id="pr_n" value="${fmtIn(count)}" style="width:64px;padding:3px 6px"></label>
    <span style="flex:1"></span>
    <span class="small muted">Postavitev: Nastavitve → Tiskanje</span>
    <button class="btn primary sm" id="pr_go">Natisni / PDF</button>
  </div>
  <article class="sheet ${p.colors ? "" : "bw"}" style="--pf:${p.font || 9}pt">
    <style>@page { size: A4 ${p.orientation === "landscape" ? "landscape" : "portrait"}; margin: 12mm 10mm 14mm;
      @bottom-right { content: "stran " counter(page) " / " counter(pages); font: 8pt sans-serif; color: #555; }
      @bottom-left { content: "${String(title || "").replace(/["\\<>]/g, "")} · ${today}"; font: 8pt sans-serif; color: #555; } }</style>
    <header class="ph">
      <div class="ph-co">${p.logo ? `<img src="${p.logo}" alt="">` : ""}
        <div>${[p.company ? `<b>${esc(p.company)}</b>` : "", esc(p.address || ""), esc(p.contact || "")].filter(Boolean).join("<br>")}</div></div>
      <div class="ph-doc">
        <div class="ph-kind">${({ kos: "KOSOVNICA", delavnica: "DELAVNIŠKI LIST", poraba: "PORABA MATERIALA" })[kind]} · ${src === "artikel" ? "ARTIKEL" : isOffer(root) ? "PONUDBA" : "NAROČILO"}</div>
        <div class="ph-title">${esc(title)}</div>
        <div class="ph-name">${esc(name || "")}</div>
        <div class="ph-meta">${meta.filter(Boolean).map(([k, v]) => `<span>${k}: <b>${esc(v)}</b></span>`).join("")}</div>
      </div>
    </header>
    ${body}
    ${rep.issues.length && kind !== "delavnica" ? `<div class="p-issues"><b>Za preveriti (${rep.issues.length}):</b> ${rep.issues.slice(0, 12).map(esc).join(" · ")}${rep.issues.length > 12 ? " …" : ""}</div>` : ""}
    ${p.note ? `<p class="p-note">${esc(p.note)}</p>` : ""}
    <footer class="pf">
      ${p.footer.made ? `<span>Izdelal: <b>${esc(App.user() || "")}</b></span><span>Datum: <b>${today}</b></span>` : ""}
      ${p.footer.checked ? "<span>Pregledal: ____________________</span>" : ""}
      ${p.footer.sign ? "<span>Podpis: ____________________</span>" : ""}
    </footer>
  </article>`;
  $("#pr_go").onclick = () => window.print();
  $("#pr_n").onchange = (e) => { location.hash = `#/tisk/${src}/${id}/${kind}/${num(e.target.value) || 1}${q}`; };
});

function pDims(t) {
  if (t.d_out) return [`Ø${fmtIn(t.d_out)}`, fmtIn(t.d_in || 0)];
  return [fmtIn(t.length), fmtIn(t.width)];
}
const pMat = (t, colors) => t.mat ? `<span class="p-mat" style="${colors && t.color ? `border-left:3px solid ${t.color};padding-left:3px` : ""}">${esc(t.mat)}</span>` : "";

function printKos(rep, n, p, src) {
  const c = p.cols, d = kgDec();
  const cols = [["Poz.", "pos"], ...(src === "narocilo" ? [["Risba", "dn"]] : []), ["Naziv", "name"], ...(c.mat ? [["Mat.", "mat"]] : []),
    ...(c.ident ? [["IDENT", "ident"]] : []), ["Kos", "qty", 1], ["Skupaj", "tot", 1],
    ...(c.dims ? [["Dolž. / ØD", "l", 1], ["Šir. / d", "w", 1]] : []), ...(c.corr ? [["Korekcija", "corr", 1]] : []),
    ...(c.mass ? [["Neto kg", "net", 1], ["Bruto kg", "gross", 1]] : [])];
  const cell = (t, k) => {
    const sub = t.type === "sub";
    switch (k) {
      case "pos": return esc(t.pos || "");
      case "dn": return sub ? `<b>${esc(t.drawing_no)}</b>` : "";
      case "name": return `<span style="padding-left:${t.level * 12}px">${sub ? `<b>${esc(src === "artikel" ? t.drawing_no + " " : "")}${esc(t.name || "")}</b>` : esc(t.name)}${t.flag ? " ⚠" : ""}</span>`;
      case "mat": return sub ? "" : pMat(t, p.colors);
      case "ident": return esc(sub ? t.artikel_no || "" : t.ident || "");
      case "qty": return fmtIn(t.qty);
      case "tot": return fmtIn(t.total_qty * n);
      case "l": return sub ? "" : pDims(t)[0];
      case "w": return sub ? "" : pDims(t)[1];
      case "corr": return sub || !t.corr ? "" : (t.corr_expr ? "ƒ " : "") + fmtIn(t.corr);
      case "net": return fmt(t.net * n, d);
      case "gross": return fmt(t.gross * n, d);
    }
    return "";
  };
  return `<table class="pt">
    <thead><tr>${cols.map(([l, , r]) => `<th class="${r ? "r" : ""}">${l}</th>`).join("")}</tr></thead>
    <tbody>${rep.tree.map((t) => `<tr class="${t.type === "sub" ? "psub" : ""}">${cols.map(([, k, r]) => `<td class="${r ? "r" : ""}${["mat", "ident", "pos"].includes(k) ? " nw" : ""}">${cell(t, k)}</td>`).join("")}</tr>`).join("")}</tbody>
    ${c.mass ? `<tfoot><tr><td colspan="${cols.length - 2}" class="r"><b>SKUPAJ</b></td><td class="r"><b>${fmt(rep.net * n, d)}</b></td><td class="r"><b>${fmt(rep.gross * n, d)}</b></td></tr></tfoot>` : ""}
  </table>`;
}

// workshop sheet: what to cut, how many, what size – no masses, no IDENT; grouped by drawing
function printShop(rep, n, src) {
  // a line belongs to the sub-assembly one level above it, not to whichever sub-assembly came last:
  // an artikel's own lines written after a sub-assembly stay with the artikel
  const top = { head: null, rows: [] }, groups = [top], open = [];
  for (const t of rep.tree) {
    const lv = t.level || 0;
    if (t.type === "sub") { const g = { head: t, rows: [] }; groups.push(g); open.length = lv; open[lv] = g; }
    else (lv > 0 && open[lv - 1] || top).rows.push(t);
  }
  return groups.filter((g) => g.rows.length).map((g) => `
    ${g.head ? `<h3 class="p-grp">${esc(g.head.drawing_no)} ${esc(g.head.name || "")} <span>× ${fmtIn(g.head.total_qty * n)}${g.head.level > 0 && g.head.parent ? ` · v ${esc(g.head.parent)}` : ""}</span></h3>` : ""}
    <table class="pt shop">
      <thead><tr><th>Poz.</th><th>Naziv</th><th>Mat.</th><th class="r">Kos skupaj</th><th class="r">Dolž. / ØD</th><th class="r">Šir. / d</th><th>Opomba</th><th class="ck">✓</th></tr></thead>
      <tbody>${g.rows.map((t) => { const [l, w] = pDims(t); return `<tr><td>${esc(t.pos || "")}</td><td><b>${esc(t.name)}</b></td><td class="nw">${pMat(t, true)}</td>
        <td class="r"><b>${fmtIn(t.total_qty * n)}</b></td><td class="r">${l}</td><td class="r">${w}</td><td class="small">${esc(t.note || "")}</td><td class="ck">☐</td></tr>`; }).join("")}</tbody>
    </table>`).join("") || "<p>Kosovnica je prazna.</p>";
}

function printUse(rep, n) {
  const d = kgDec(), C = pcols(), buy = C.has("buy") && rep.materials.some(purchaseRound);
  const cols = [["Naziv", null], C.has("mat") && ["Mat.", "mat"], C.has("ident") && ["IDENT", "ident"], C.has("net") && ["Neto kg", "net", 1],
    C.has("gross") && ["Bruto kg", "gross", 1], C.has("qty") && ["Za nabavo", "qty", 1], buy && ["Kupiti", "buy", 1], C.has("stock") && [rep.stock && rep.stock.subtract_other ? "Prosto" : "Zaloga", "stock", 1]].filter(Boolean);
  const cell = (m, k) => {
    const mm = { ...m, gross_qty: m.gross_qty * n };
    switch (k) {
      case "mat": return pMat(m, true);
      case "ident": return esc(m.ident || "—");
      case "net": return fmt(m.net * n, d);
      case "gross": return fmt(m.gross * n, d);
      case "qty": return `<b>${fmt(m.gross_qty * n, m.unit === "m²" ? 3 : 2)} ${m.unit}</b>`;
      case "buy": return esc(purchaseRound(mm));
      case "stock": { const v = rep.stock && rep.stock.subtract_other && m.stock_free != null ? m.stock_free : m.stock;
        return v != null ? fmt(v, m.unit === "kos" ? 0 : m.unit === "m²" ? 3 : 2) : ""; }
    }
    return "";
  };
  const firstNum = cols.findIndex((c) => c[2]);
  return `<table class="pt">
    <thead><tr>${cols.map(([l, , r]) => `<th class="${r ? "r" : ""}">${l}</th>`).join("")}</tr></thead>
    <tbody>${rep.materials.map((m) => `<tr><td><b>${esc(m.name)}</b></td>${cols.slice(1).map(([, k, r]) => `<td class="${r ? "r" : ""}${k === "mat" || k === "ident" ? " nw" : ""}">${cell(m, k)}</td>`).join("")}</tr>`).join("")}</tbody>
    ${C.has("net") || C.has("gross") ? `<tfoot><tr>${cols.map(([, k], i) => i === 0 ? "" : "").join("")}<td colspan="${Math.max(1, firstNum)}" class="r"><b>SKUPAJ</b></td>${cols.slice(Math.max(1, firstNum)).map(([, k]) => `<td class="r"><b>${k === "net" ? fmt(rep.net * n, d) : k === "gross" ? fmt(rep.gross * n, d) : ""}</b></td>`).join("")}</tr></tfoot>` : ""}
  </table>`;
}


// ================================================================ MAPA – folder cover per sklop (A3), from the company's DXF template
let MAPA_T = null;
async function mapaTemplate(fresh) {
  if (!MAPA_T || fresh) MAPA_T = await App.api("GET", "/api/mapa/template");
  return MAPA_T;
}
const _mctx = document.createElement("canvas").getContext("2d");
// width of a text at font size 1 (mm units in the SVG)
function textW(s, bold) { _mctx.font = `${bold ? "bold " : ""}100px Arial, Helvetica, sans-serif`; return _mctx.measureText(String(s)).width / 100; }
// one value in its box: as big as fits (max `cap` mm), on two lines if one would be too small
function fitText(s, w, h, cap, bold) {
  s = String(s || "").trim();
  if (!s) return null;
  const pad = Math.min(2, w * 0.04), W = w - 2 * pad;
  const one = Math.min(cap, h * 0.62, W / textW(s, bold));
  let best = { lines: [s], size: one };
  const words = s.split(/\s+/);
  if (words.length > 1 && one < h * 0.3) {
    let pick = null;
    for (let i = 1; i < words.length; i++) {
      const a = words.slice(0, i).join(" "), b = words.slice(i).join(" ");
      const size = Math.min(cap, h / 2.5, W / Math.max(textW(a, bold), textW(b, bold)));
      if (!pick || size > pick.size) pick = { lines: [a, b], size };
    }
    if (pick && pick.size > one * 1.15) best = pick;
  }
  return best;
}
const svgEsc = (s) => esc(String(s == null ? "" : s));
function mapaSvg(t, d, opts = {}) {
  const H = t.h, Y = (y) => H - y, f = t.fields || {};
  const lw = (it) => (it.w ? it.w : 0.25);
  let g = "";
  for (const it of t.items) {
    if (it.t === "l") g += `<line x1="${it.p[0]}" y1="${Y(it.p[1])}" x2="${it.p[2]}" y2="${Y(it.p[3])}" stroke-width="${lw(it)}"/>`;
    else if (it.t === "p") {
      const pts = [];
      for (let i = 0; i < it.p.length; i += 2) pts.push(`${it.p[i]},${Y(it.p[i + 1])}`);
      g += `<polyline points="${pts.join(" ")}" stroke-width="${lw(it)}"/>`;
    } else if (it.t === "t") {
      g += `<text x="${it.x}" y="${Y(it.y)}" font-size="${it.h}" text-anchor="${it.a}" stroke="none" fill="#000"${it.r ? ` transform="rotate(${-it.r} ${it.x} ${Y(it.y)})"` : ""}>${svgEsc(it.s)}</text>`;
    }
  }
  const box = (name, s, cap, bold) => {
    const b = f[name];
    if (!b) return "";
    const [x, y, w, h] = b;
    const top = Y(y + h);
    let out = opts.boxes ? `<rect x="${x}" y="${top}" width="${w}" height="${h}" fill="${opts.boxes[name] || "none"}" fill-opacity=".12" stroke="${opts.boxes[name] || "#999"}" stroke-width=".3" stroke-dasharray="1.5 1"/>` : "";
    const ft = fitText(s, w, h, cap, bold);
    if (!ft) return out;
    const lh = ft.size * 1.2, y0 = top + h / 2 - (lh * (ft.lines.length - 1)) / 2;
    ft.lines.forEach((ln, i) => {
      out += `<text x="${x + w / 2}" y="${y0 + i * lh}" font-size="${ft.size.toFixed(2)}" text-anchor="middle" dominant-baseline="central" stroke="none" fill="#000"${bold ? ' font-weight="bold"' : ""}>${svgEsc(ln)}</text>`;
    });
    return out;
  };
  let fx = box("kupec", d.kupec, 9) + box("naziv", d.naziv, 9) + box("stevilka", d.stevilka, 14, true) + box("sklop", d.sklop, 16, true);
  // the drawings of the sklop: as many columns as needed, the biggest letters that fit
  const r = f.risbe;
  if (r) {
    const [x, y, w, h] = r, top = Y(y + h), list = d.risbe || [];
    if (opts.boxes) fx += `<rect x="${x}" y="${top}" width="${w}" height="${h}" fill="${opts.boxes.risbe}" fill-opacity=".12" stroke="${opts.boxes.risbe}" stroke-width=".3" stroke-dasharray="1.5 1"/>`;
    if (list.length) {
      const pad = 2, G = 3, wid = Math.max(...list.map((s) => textW(s)));   // G: gap between columns, a line in the middle
      let best = null;
      for (let cols = 1; cols <= 4; cols++) {
        const rows = Math.ceil(list.length / cols), colW = (w - 2 * pad) / cols;
        const size = Math.min(6, (h - 2 * pad) / (rows * 1.3), (colW - (cols > 1 ? G : 0)) / wid);
        if (!best || size > best.size + 0.05) best = { cols, rows, size, colW };
      }
      const MIN = 2.2;
      let shown = list, more = 0;
      if (best.size < MIN) {          // too many even in 4 columns: show what fits, then "… še N"
        const rows = Math.floor((h - 2 * pad) / (MIN * 1.3)), cols = Math.max(1, Math.min(4, Math.floor((w - 2 * pad) / (wid * MIN + G))));
        const cap = Math.max(1, rows * cols - 1);
        shown = list.slice(0, cap); more = list.length - cap;
        best = { cols, rows, size: MIN, colW: (w - 2 * pad) / cols };
        shown = shown.concat([`… še ${more}`]);
      }
      const lh = best.size * 1.3, cols = Math.ceil(shown.length / best.rows);
      // columns side by side, each as wide as its longest number, with a thin line in the gap between them
      const colWs = [];
      for (let c = 0; c < cols; c++) colWs.push(Math.max(...shown.slice(c * best.rows, (c + 1) * best.rows).map((s) => textW(s) * best.size)));
      // the room left over goes between the columns (up to 8 mm), so the numbers stay as big as they were
      const gap = cols > 1 ? Math.max(G, Math.min(8, (w - 2 * pad - colWs.reduce((a, b) => a + b, 0)) / (cols - 1))) : G;
      let cx = x + pad;
      for (let c = 0; c < cols; c++) {
        const part = shown.slice(c * best.rows, (c + 1) * best.rows);
        if (c) {
          const lx = cx - gap / 2, n = Math.max(part.length, Math.min(best.rows, shown.length - (c - 1) * best.rows));
          fx += `<line x1="${lx.toFixed(2)}" y1="${(top + pad).toFixed(2)}" x2="${lx.toFixed(2)}" y2="${(top + pad + lh * n + best.size * 0.35).toFixed(2)}" stroke-width="0.25"/>`;
        }
        part.forEach((s, rr) => {
          fx += `<text x="${cx.toFixed(2)}" y="${(top + pad + lh * rr + best.size).toFixed(2)}" font-size="${best.size.toFixed(2)}" stroke="none" fill="#000">${svgEsc(s)}</text>`;
        });
        cx += colWs[c] + gap;
      }
    }
  }
  return `<svg class="mapa-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${t.w} ${t.h}" ${opts.print ? `width="${t.w}mm" height="${t.h}mm"` : ""}
    font-family="Arial, Helvetica, sans-serif" fill="none" stroke="#000" stroke-linecap="round" stroke-linejoin="round">${g}${fx}</svg>`;
}
const MAPA_BOXES = { kupec: "#2b6cb0", naziv: "#b83280", stevilka: "#d69e2e", sklop: "#2f855a", risbe: "#c53030" };

// the sklop's name without the machine already written in NAZIV: "B10X10S - OBLOGE" on "Stroj B10x10S" -> "OBLOGE"
function mapaSklopName(name, naziv) {
  const nz = " " + String(naziv || "").toUpperCase().replace(/[^0-9A-ZČŠŽĆĐ]+/g, " ") + " ";
  let s = String(name || "").trim();
  for (;;) {
    const m = s.match(/^(.+?)\s*(?:-|–|\/|:)\s+(.+)$/);
    if (!m) break;
    const head = m[1].toUpperCase().replace(/[^0-9A-ZČŠŽĆĐ]+/g, " ").trim();
    if (!head || !nz.includes(" " + head + " ")) break;
    s = m[2].trim();
  }
  return s;
}
// which pages: one per sklop that has drawings (+ "brez sklopa"), or one for the whole order when it has no sklopi
function mapaPages(n, keepEmpty) {
  const L = (n.lines || []).filter((l) => l.drawing_no);
  const uniq = (ls) => [...new Set(ls.map((l) => String(l.drawing_no).trim()).filter(Boolean))];
  const sk = n.sklopi || [];
  if (!sk.length) return [{ id: "", name: "", risbe: uniq(L) }];
  const pages = sk.map((k) => ({ id: k.id, name: k.name, risbe: uniq(L.filter((l) => l.sklop === k.id)) })).filter((p) => keepEmpty || p.risbe.length);
  const none = L.filter((l) => !l.sklop);
  if (none.length) pages.push({ id: "-", name: "", label: "brez sklopa", risbe: uniq(none), optional: true });
  return pages;
}

// /tisk/mapa/<id>: a saved order · /tisk/mapa/x: what NAROČILO → Sklopi handed over (unsaved changes included)
App.route(/^\/tisk\/mapa\/(\d+|x)(?:\?sk=([\w,-]*))?$/, async (id, sk) => {
  const nav = App.nav;
  let n;
  if (id === "x") {
    try { n = JSON.parse(lsGet("kos_mapa", "null")); } catch { n = null; }
    if (!n) { $("#view").innerHTML = `<div class="banner" style="margin:20px">Ni podatkov za tiskanje – odpri naročilo in v zavihku Sklopi klikni Tiskaj.</div>`; return; }
    sk = sk || (n.sel || []).join(",");
    id = n.id || "";
  } else n = await App.api("GET", "/api/narocila/" + id);
  const t = await mapaTemplate(true);
  if (nav !== App.nav) return;
  if (!t) { $("#view").innerHTML = `<div class="banner" style="margin:20px">Ni predloge mape. Naloži jo v Nastavitve → Tiskanje.</div>`; return; }
  const pages = mapaPages(n, !!sk);
  pages.forEach((p) => (p.name = mapaSklopName(p.name, n.name)));
  // like a window plot "fit to paper" in AutoCAD: the whole sheet (corner marks too) inside the printer's margins
  const MARGIN = 5, fit = Math.min((t.w - 2 * MARGIN - 1) / t.w, (t.h - 2 * MARGIN - 1) / t.h);   // 1 mm spare: no blank page from rounding
  const want = sk ? new Set(sk.split(",")) : null;
  pages.forEach((p) => (p.on = want ? want.has(p.id || "") : !p.optional));
  const files = (App.company && App.company.files) || {};
  document.title = fileName(files.narocilo, { stevilka: narNo(n), naziv: n.name, kupec: n.customer }) + " - mape";
  const draw = () => {
    const on = pages.filter((p) => p.on);
    $("#mp_pages").innerHTML = on.map((p) => `<div class="mapa-page" style="--pw:${(t.w * fit).toFixed(2)}mm;--ph:${(t.h * fit).toFixed(2)}mm;aspect-ratio:${t.w} / ${t.h}">${mapaSvg(t, { kupec: n.customer, naziv: n.name, stevilka: narNo(n), sklop: p.name, risbe: p.risbe }, { print: true })}</div>`).join("")
      || `<div class="empty-r" style="margin:40px auto"><b>Ni izbranih map</b>Izberi sklope zgoraj.</div>`;
    $("#mp_go").disabled = !on.length;
    $("#mp_cnt").textContent = `${on.length} ${on.length === 1 ? "mapa" : on.length === 2 ? "mapi" : on.length < 5 ? "mape" : "map"}`;
  };
  $("#view").innerHTML = `
    <div class="print-bar">
      ${id ? `<a class="btn sm" href="#/narocilo/${id}">← Nazaj</a>` : ""}
      <b class="mono">${esc(narNo(n))}</b>
      ${pages.length > 1 || pages[0].id ? pages.map((p, i) => `<label class="small" style="display:flex;gap:5px;align-items:center"><input type="checkbox" data-mp="${i}" ${p.on ? "checked" : ""}>
        ${esc(p.label || p.name)} <span class="muted">(${p.risbe.length})</span></label>`).join("") : ""}
      <span style="flex:1"></span>
      <span class="small muted" id="mp_cnt"></span>
      <span class="small muted" title="v oknu za tiskanje izberi A3 in merilo 100 % (dejanska velikost)">A3 · 100 %</span>
      <button class="btn primary sm" id="mp_go">Natisni / PDF</button>
    </div>
    <style>@page { size: ${t.w}mm ${t.h}mm; margin: ${MARGIN}mm; }</style>
    <div id="mp_pages" class="mapa-pages"></div>`;
  $$("[data-mp]").forEach((c) => (c.onchange = () => { pages[Number(c.dataset.mp)].on = c.checked; draw(); }));
  $("#mp_go").onclick = () => window.print();
  draw();
});

// ================================================================ RISBE – printing an order's drawings (Inventor A4 / A3)
// NAROČILO hands over the chosen drawings in localStorage (kos_risbe); this page finds the files in the order's RISBE
// folder, draws them on the server and prints them grouped by paper size (one print job per size).
App.route(/^\/tisk\/risbe$/, async () => {
  const nav = App.nav;
  let job;
  try { job = JSON.parse(lsGet("kos_risbe", "null")); } catch { job = null; }
  if (!job || !(job.drawings || []).length) { $("#view").innerHTML = `<div class="banner" style="margin:20px">Ni izbranih risb – v naročilu označi postavke ali sklope in klikni Tiskaj risbe.</div>`; return; }
  const c = App.company || (await App.api("GET", "/api/company"));
  const cond = Object.assign({}, c.drawings || {});   // + the company's own print settings, from the plan
  const S = { subs: job.subs != null ? job.subs : cond.subs !== false, rows: [], plan: null, busy: false, err: "" };
  document.title = `${job.number || ""} - risbe`;
  $("#view").innerHTML = `
    <div class="print-bar">
      ${job.id ? `<a class="btn sm" href="#/narocilo/${job.id}">← Nazaj</a>` : ""}
      <b class="mono">${esc(job.number || "")}</b><span class="small muted">${esc(job.label || "")}</span>
      <label class="small" style="display:flex;gap:5px;align-items:center"><input type="checkbox" id="rs_subs" ${S.subs ? "checked" : ""}> tudi risbe podsestavov</label>
      <span style="flex:1"></span>
      <span class="small muted" id="rs_state"></span>
      <span id="rs_btns" style="display:flex;gap:6px"></span>
    </div>
    <div id="rs_body" style="padding:14px 20px"><div class="muted">Iščem risbe …</div></div>
    <div id="rs_print"></div>
    <style id="rs_page"></style>`;
  const allowed = (p) => (p === "A4" ? cond.a4 !== false : p === "A3" ? cond.a3 !== false : !!cond.other);
  const status = (r) => {
    if (!r.file) return { cls: "bad", t: "ni datoteke v RISBE" };
    if (r.error) return { cls: "bad", t: r.error };
    if (cond.inventor_only !== false && r.inventor === false) return { cls: "", t: "ni Inventor – preskočeno" };
    if (!r.sheets) return { cls: "", t: r.loading ? "pripravljam …" : "čaka" };
    if (!r.sheets.length) return { cls: "", t: "risba nima lista za tisk – preskočeno" };
    const ok = r.sheets.filter((s) => allowed(s.paper)), no = r.sheets.filter((s) => !allowed(s.paper));
    if (!ok.length) return { cls: "", t: `${[...new Set(no.map((s) => s.paper))].join(", ")} – preskočeno (Nastavitve)` };
    return { cls: "ok", t: [...new Set(ok.map((s) => s.paper + (s.scale ? ` ${s.scale}` : "")))].join(", ") + (r.sheets.length > 1 ? ` · ${ok.length} listov` : "") + (no.length ? ` · ${no.length} preskočenih` : "") };
  };
  const table = () => {
    const P = S.plan;
    const multi = S.rows.filter((r) => r.files.length > 1).length;
    $("#rs_body").innerHTML = `
      <div class="small muted" style="margin-bottom:8px">Mapa: <span class="mono">${esc(P.risbe)}</span> · ${nn(P.n_files, "datotek")}${P.print && P.print.company ? ` · nastavitve tiskanja podjetja <b>${esc(P.print.company)}</b>` : ""}${multi ? ` · <b>${multi}</b> risb ima več datotek – preveri izbiro` : ""}</div>
      <table class="t" style="font-size:12px;background:var(--card)">
        <tr><th>Risba</th><th>Naziv</th><th>Sklop</th><th>Datoteka</th><th>Stanje</th><th></th></tr>
        ${S.rows.map((r, i) => { const st = status(r); return `<tr>
          <td class="mono" style="padding-left:${6 + r.level * 16}px">${r.level ? "↳ " : ""}<b>${esc(r.drawing_no)}</b>${(r.also || []).map((a) => `<div class="small muted" title="zrcaljeni del – izdela se po isti risbi">+ ${esc(a)}</div>`).join("")}</td>
          <td>${esc(r.name)}</td><td class="small">${esc(r.sklop)}</td>
          <td class="small mono">${r.files.length > 1 ? `<select class="f" data-rf="${i}" style="padding:1px 4px;font-size:12px">${r.files.map((f) => `<option ${f === r.file ? "selected" : ""}>${esc(f)}</option>`).join("")}</select>` : esc(r.file || "—")}</td>
          <td><span class="badge ${st.cls}">${esc(st.t)}</span></td>
          <td>${r.sheets && r.sheets.length ? `<button class="btn sm" data-rv="${i}" style="padding:1px 8px">Predogled</button>` : ""}</td></tr>`; }).join("")}
      </table>
      ${P.extra.length ? `<details style="margin-top:10px"><summary class="small muted">${P.extra.length} datotek v RISBE ni v izboru</summary><div class="small mono" style="columns:3;margin-top:6px">${P.extra.map(esc).join("<br>")}</div></details>` : ""}`;
    $$("[data-rf]").forEach((s) => (s.onchange = () => { const r = S.rows[Number(s.dataset.rf)]; r.file = s.value; r.sheets = null; r.error = ""; r.inventor = undefined; run(); }));
    $$("[data-rv]").forEach((b) => (b.onclick = () => {
      const r = S.rows[Number(b.dataset.rv)];
      modal(`<h2>${esc(r.drawing_no)}</h2>${r.sheets.map((s) => `<div class="small muted">${esc(s.name)} · ${esc(s.paper)}</div><div style="border:1px solid var(--line-2);background:#fff;margin-bottom:10px">${s.svg.replace(/<\?xml[^>]*>/, "").replace(/width="[^"]*mm" height="[^"]*mm"/, 'style="width:100%;height:auto;display:block"')}</div>`).join("")}
        <div class="mactions"><button class="btn" data-close>Zapri</button></div>`, (box) => { box.style.maxWidth = "min(1200px, 95vw)"; });
    }));
    buttons();
  };
  const groups = () => {
    const g = {};
    for (const r of S.rows) {
      if (!r.sheets || status(r).cls !== "ok") continue;
      r.sheets.forEach((s, idx) => {
        if (!allowed(s.paper)) return;
        const k = `${s.paper} ${s.w > s.h ? "ležeče" : "pokončno"}`;
        (g[k] = g[k] || { w: s.w, h: s.h, paper: s.paper, list: [], items: [] }).list.push(s);
        g[k].items.push({ file: r.file, sheet: idx });
      });
    }
    return g;
  };
  const buttons = () => {
    const g = groups(), copies = Math.max(1, Number(cond.copies) || 1);
    const pending = S.rows.filter((r) => r.file && !r.sheets && !r.error && !(cond.inventor_only !== false && r.inventor === false)).length;
    $("#rs_state").textContent = pending ? `pripravljam … še ${pending}` : `za tisk: ${Object.values(g).reduce((a, x) => a + x.list.length, 0) * copies} listov`;
    const prn = (p) => ((c.drawings || {}).printers || {})[p] || "";
    $("#rs_btns").innerHTML = Object.entries(g).map(([k, x]) => prn(x.paper)
      ? `<span style="display:inline-flex;gap:2px"><button class="btn ${pending ? "" : "primary"} sm" data-sp="${esc(k)}" title="naravnost na tiskalnik ${esc(prn(x.paper))}">Natisni ${esc(k)} (${x.list.length * copies}) → ${esc(prn(x.paper))}</button>
          <button class="btn sm" data-rp="${esc(k)}" title="v brskalniku (okno za tiskanje)">🖶</button></span>`
      : `<button class="btn ${pending ? "" : "primary"} sm" data-rp="${esc(k)}">Natisni ${esc(k)} (${x.list.length * copies})</button>`).join("");
    $$("[data-sp]").forEach((b) => (b.onclick = async () => {
      const x = groups()[b.dataset.sp];
      if (!x) return;
      b.disabled = true;
      const t = b.textContent;
      b.textContent = "pošiljam …";
      try {
        const r = await App.api("POST", "/api/risbe/print", { number: job.number, paper: x.paper, items: x.items, copies });
        toast(`Poslano na ${r.queue}: ${nn(r.pages * copies, "listov")}${r.job ? ` (posel ${r.job})` : ""}.`);
      } catch (e) { /* message shown by App.api */ }
      b.disabled = false;
      b.textContent = t;
    }));
    $$("[data-rp]").forEach((b) => (b.onclick = () => {
      const x = groups()[b.dataset.rp];
      if (!x) return;
      // one print job per paper size: the browser uses one paper format per job
      $("#rs_page").textContent = `@page { size: ${x.w}mm ${x.h}mm; margin: 0; }`;
      $("#rs_print").innerHTML = x.list.flatMap((s) => Array(copies).fill(s)).map((s) => `<div class="rs-sheet">${s.svg.replace(/<\?xml[^>]*>/, "")}</div>`).join("");
      setTimeout(() => window.print(), 50);
    }));
  };
  // draw the sheets on the server, two at a time
  const run = async () => {
    if (S.busy) { table(); return; }
    S.busy = true;
    table();
    const todo = () => S.rows.filter((r) => r.file && !r.sheets && !r.error && !r.loading && !(cond.inventor_only !== false && r.inventor === false));
    const worker = async () => {
      for (;;) {
        if (nav !== App.nav) return;
        const r = todo()[0];
        if (!r) return;
        r.loading = true;
        const file = r.file;
        try {
          const res = await App.api("GET", `/api/risbe/sheet?number=${encodeURIComponent(job.number)}&file=${encodeURIComponent(file)}`, undefined, { quiet: true });
          if (r.file === file) { r.sheets = res.sheets; if (res.sheets.some((s) => s.inventor)) r.inventor = true; else if (r.inventor == null) r.inventor = false; }
        } catch (e) { if (r.file === file) r.error = e.message || "napaka"; }
        r.loading = false;
        if (nav === App.nav) table();
      }
    };
    await Promise.all([worker(), worker()]);
    S.busy = false;
    if (nav === App.nav) { table(); if (todo().length) run(); }
  };
  const plan = async () => {
    try {
      S.plan = await App.api("POST", "/api/risbe/plan", { number: job.number, drawings: job.drawings, subs: S.subs, customer: job.customer || "" }, { quiet: true });
      Object.assign(cond, S.plan.print || {});
    } catch (e) {
      if (nav === App.nav) $("#rs_body").innerHTML = `<div class="issues">${esc(e.message)}</div>`;
      return;
    }
    if (nav !== App.nav) return;
    S.rows = S.plan.rows;
    run();
  };
  $("#rs_subs").onchange = (e) => { S.subs = e.target.checked; $("#rs_body").innerHTML = `<div class="muted">Iščem risbe …</div>`; plan(); };
  plan();
});
