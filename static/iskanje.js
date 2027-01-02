/* ARTIKLI IN NAROČILA – ISKANJE (menu KOSOVNICE): filters on the left, artikli and orders as sortable tables.
   All filters work together; artikel filters also narrow the orders (orders that hold those artikli) and the
   order filter narrows the artikli (artikli in those orders). */
"use strict";

const SR = { f: null, seq: 0, last: null, asel: new Set() };   // asel: ids of ticked artikli
const SR_EMPTY = { artikel_no: "", drawing: "", name: "", order: "", material: "",
  created_on: false, created_date: "", created_op: "on", updated_on: false, updated_date: "", updated_op: "on",
  cby_on: false, created_by: "", uby_on: false, updated_by: "" };

// ------------------------------------------------------------ a small sortable table
// cols: {k, label, sort(r) -> value, html(r) -> cell html, cls, title}; state kept per table in localStorage
function sortTable(el, key, cols, rows, opts = {}) {
  let [sk, sd] = (lsGet("kos_sort_" + key, opts.def || "") || ":").split(":");
  if (!cols.some((c) => c.k === sk)) { sk = ""; sd = ""; }
  const empty = (v) => v === null || v === undefined || v === "";
  const cmp = (a, b) => {
    if (a === b) return 0;
    if (Array.isArray(a)) { for (let i = 0; i < a.length; i++) { const c = cmp(a[i], b[i]); if (c) return c; } return 0; }
    if (typeof a === "number" && typeof b === "number") return a - b;
    return String(a).localeCompare(String(b), "sl", { numeric: true, sensitivity: "base" });
  };
  const draw = () => {
    let list = rows.slice();
    const col = cols.find((c) => c.k === sk);
    if (col) {
      const get = col.sort || ((r) => r[col.k]);
      list.sort((x, y) => {
        const a = get(x), b = get(y);
        if (empty(a) || empty(b)) return empty(a) - empty(b);   // empty values last, in both directions
        if (col.group) { const g = col.group(x) - col.group(y); if (g) return g; }   // e.g. odd order numbers last, both directions
        const c = cmp(a, b);
        return sd === "desc" ? -c : c;
      });
    }
    if (opts.top) list = list.filter(opts.top).concat(list.filter((r) => !opts.top(r)));   // pinned first
    el.innerHTML = `<table class="stab"><thead><tr>${cols.map((c) => `<th class="${c.cls || ""} ${c.k === sk ? "on" : ""}" data-k="${c.k}" title="${esc(c.title || "Razvrsti")}">${c.label}${c.k === sk ? `<span class="sarr">${sd === "desc" ? "▼" : "▲"}</span>` : ""}</th>`).join("")}</tr></thead>
      <tbody>${list.length ? list.map((r) => `<tr data-href="${esc(opts.href(r))}" class="${opts.rowCls ? opts.rowCls(r) : ""}">${cols.map((c) => `<td class="${c.cls || ""}">${c.html ? c.html(r) : esc(r[c.k] ?? "")}</td>`).join("")}</tr>`).join("")
        : `<tr class="none"><td colspan="${cols.length}">${opts.empty || "Ni zadetkov."}</td></tr>`}</tbody></table>`;
    $$("th[data-k]", el).forEach((th) => (th.onclick = () => {
      if (th.dataset.k === "pin" || th.dataset.k === "sel") return;
      if (sk === th.dataset.k) sd = sd === "asc" ? "desc" : "asc"; else { sk = th.dataset.k; sd = th.dataset.k.match(/^(created|updated|n_)/) ? "desc" : "asc"; }
      lsSet("kos_sort_" + key, `${sk}:${sd}`);
      draw();
    }));
    $$("tbody tr[data-href]", el).forEach((tr) => (tr.onclick = (e) => {
      if (e.target.closest("[data-pin], [data-nonav]")) return;
      location.hash = tr.dataset.href;
    }));
    if (opts.after) opts.after(el, draw);
  };
  draw();
}
const whoCol = (k, label) => ({ k, label, cls: "who-c", html: (r) => esc(k === "created_by" ? r.created_by || r.author || "" : r.author || ""),
  sort: (r) => (k === "created_by" ? r.created_by || r.author || "" : r.author || "").toLowerCase() });
const dateCol = (k, label) => ({ k, label, cls: "d-c", html: (r) => `<span title="${esc(fmtWhen(r[k]))}">${esc(fmtWhen(r[k], false))}</span>`, sort: (r) => r[k] || "" });

// ------------------------------------------------------------ page
const OP_ICONS = {
  before: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 12H3M7 8l-4 4 4 4"/><path d="M18 4v16" stroke-dasharray="2 2.5"/></svg>',
  on: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 4v16M18 4v16" stroke-dasharray="2 2.5"/><circle cx="12" cy="12" r="2" fill="currentColor"/></svg>',
  after: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 12h11M17 8l4 4-4 4"/><path d="M6 4v16" stroke-dasharray="2 2.5"/></svg>',
};
const OP_TITLES = { before: "pred tem dnem", on: "na ta dan", after: "po tem dnevu" };

App.route(/^\/iskanje(?:\/.*)?$/, async () => {
  const f = (SR.f = SR.f || { ...SR_EMPTY });
  const txt = (id, k, label, ph, cls = "") => `<label class="fl">${label}<input class="f ${cls}" id="${id}" data-k="${k}" placeholder="${esc(ph)}" autocomplete="off" value="${esc(f[k])}"></label>`;
  const dateRow = (k, label) => `<div class="sf-row">
      <label class="sf-chk"><input type="checkbox" data-on="${k}_on" ${f[k + "_on"] ? "checked" : ""}> ${label}</label>
      <input type="date" class="f sf-date" data-k="${k}_date" value="${esc(f[k + "_date"])}">
      <span class="sf-ops" role="group" aria-label="${label}">${["before", "on", "after"].map((o) =>
        `<button type="button" class="${f[k + "_op"] === o ? "on" : ""}" data-op="${k}_op" data-v="${o}" title="${OP_TITLES[o]}" aria-label="${OP_TITLES[o]}">${OP_ICONS[o]}</button>`).join("")}</span></div>`;
  const userRow = (k, on, label) => `<div class="sf-row">
      <label class="sf-chk"><input type="checkbox" data-on="${on}" ${f[on] ? "checked" : ""}> ${label}</label>
      <input class="f sf-user" data-k="${k}" list="sr_users" placeholder="ime" autocomplete="off" value="${esc(f[k])}"></div>`;
  $("#view").innerHTML = `<div class="srch2">
    <aside class="sfilter">
      <div class="sf-title"><span>ARTIKLI IN NAROČILA</span><button type="button" class="btn primary sf-go" id="sf_go" title="Išči znova (iskanje teče že med tipkanjem)">ISKANJE</button></div>
      ${txt("sf_artno", "artikel_no", "Artikel", "iz SAOP", "mono")}
      ${txt("sf_drawing", "drawing", "Številka risbe", "npr. 1561-12-19", "mono")}
      ${txt("sf_name", "name", "Naziv risbe", "npr. BOBEN POGONSKI")}
      ${txt("sf_order", "order", "Številka naročila, ponudbe ali kupec", "npr. N26-0869 ali KUPEC")}
      ${txt("sf_mat", "material", "Material", "npr. PL 5, IPE 180, IDENT 00029, INOX")}
      <div class="sf-sep"></div>
      ${dateRow("created", "Ustvarjeno")}
      ${dateRow("updated", "Spremenjeno")}
      ${userRow("created_by", "cby_on", "Ustvaril")}
      ${userRow("updated_by", "uby_on", "Spremenil")}
      <datalist id="sr_users"></datalist>
      <div class="sf-foot"><button class="btn" id="sf_clear" type="button">Počisti iskanje</button><span class="small muted" id="sf_info"></span></div>
    </aside>
    <section class="sres"><div class="rh2" id="sr_ah"></div><div class="stwrap" id="sr_a"></div></section>
    <section class="sres"><div class="rh2" id="sr_nh"></div><div class="stwrap" id="sr_n"></div></section>
  </div>`;
  let t;
  const later = () => { clearTimeout(t); t = setTimeout(srSearch, 220); };
  $$(".sfilter [data-k]").forEach((inp) => (inp.oninput = () => {
    f[inp.dataset.k] = inp.value;
    // typing a date or a user switches its filter on
    const on = { created_date: "created_on", updated_date: "updated_on", created_by: "cby_on", updated_by: "uby_on" }[inp.dataset.k];
    if (on) { f[on] = !!inp.value.trim(); $(`.sfilter [data-on="${on}"]`).checked = f[on]; }
    later();
  }));
  $$(".sfilter [data-on]").forEach((c) => (c.onchange = () => { f[c.dataset.on] = c.checked; srSearch(); }));
  $$(".sfilter [data-op]").forEach((b) => (b.onclick = () => {
    f[b.dataset.op] = b.dataset.v;
    $$(`.sfilter [data-op="${b.dataset.op}"]`).forEach((x) => x.classList.toggle("on", x === b));
    const on = b.dataset.op.replace("_op", "_on");
    if (f[b.dataset.op.replace("_op", "_date")]) { f[on] = true; $(`.sfilter [data-on="${on}"]`).checked = true; }
    srSearch();
  }));
  $$(".sfilter input.f:not([type=date])").forEach((inp) => inp.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { const tr = $("#sr_a tbody tr[data-href]") || $("#sr_n tbody tr[data-href]"); if (tr) location.hash = tr.dataset.href; }
  }));
  $("#sf_go").onclick = () => srSearch();
  $("#sf_clear").onclick = () => { SR.f = { ...SR_EMPTY }; dispatch(); };
  (f.drawing || f.order || f.material || f.name ? $(`.sfilter [data-k="${f.material ? "material" : f.order ? "order" : f.name ? "name" : "drawing"}"]`) : $("#sf_drawing")).focus();
  srSearch();
});

async function srSearch() {
  const f = SR.f;
  if (!$("#sr_a")) return;
  const p = new URLSearchParams();
  ["artikel_no", "drawing", "name", "order", "material"].forEach((k) => f[k].trim() && p.set(k, f[k].trim()));
  for (const k of ["created", "updated"]) if (f[k + "_on"] && f[k + "_date"]) { p.set(k + "_date", f[k + "_date"]); p.set(k + "_op", f[k + "_op"]); }
  if (f.cby_on && f.created_by.trim()) p.set("created_by", f.created_by.trim());
  if (f.uby_on && f.updated_by.trim()) p.set("updated_by", f.updated_by.trim());
  const seq = ++SR.seq;
  const r = await App.api("GET", "/api/search/all?" + p.toString());
  if (seq !== SR.seq || !$("#sr_a")) return;
  $("#sr_users").innerHTML = (r.users || []).map((u) => `<option value="${esc(u)}">`).join("");
  $("#sf_info").textContent = [...p.keys()].length ? "" : "Brez pogojev: vsi artikli in naročila.";
  SR.last = { r, artF: ["artikel_no", "drawing", "name", "material"].some((k) => p.has(k)), hasMat: p.has("material") };
  srRender();
}

// which columns are shown: per table, this computer; columns marked fixed can't be hidden
function srHidden(key) { try { return new Set(JSON.parse(lsGet("kos_hide_" + key, "[]"))); } catch { return new Set(); } }
function colChooser(head, key, cols) {
  const hidden = srHidden(key);
  const wrap = document.createElement("span");
  wrap.className = "colpick";
  wrap.innerHTML = `<button type="button" class="btn sm" aria-haspopup="true" title="Izberi stolpce">Stolpci ▾</button>
    <div class="colmenu" hidden>${cols.filter((c) => c.label && !c.nomenu).map((c) => `<label class="${c.fixed ? "dis" : ""}">
      <input type="checkbox" data-col="${c.k}" ${hidden.has(c.k) && !c.fixed ? "" : "checked"} ${c.fixed ? "disabled" : ""}> ${c.label}</label>`).join("")}
      <button type="button" class="btn sm" data-all>Pokaži vse</button></div>`;
  head.appendChild(wrap);
  const menu = $(".colmenu", wrap);
  $("button", wrap).onclick = (e) => {
    e.stopPropagation();
    $$(".colmenu").forEach((m) => m !== menu && (m.hidden = true));
    menu.hidden = !menu.hidden;
  };
  menu.onclick = (e) => e.stopPropagation();
  $$("input[data-col]", menu).forEach((c) => (c.onchange = () => {
    const h = srHidden(key);
    c.checked ? h.delete(c.dataset.col) : h.add(c.dataset.col);
    lsSet("kos_hide_" + key, JSON.stringify([...h]));
    srRender(key);
  }));
  $("[data-all]", menu).onclick = () => { lsSet("kos_hide_" + key, "[]"); srRender(key); };
}
document.addEventListener("click", () => $$(".colmenu").forEach((m) => (m.hidden = true)));

async function srDeleteArtikli(list) {
  if (!list.length) return;
  const names = list.slice(0, 12).map((a) => `  ${a.drawing_no}${a.drawing_name ? " – " + a.drawing_name : ""}`).join("\n") + (list.length > 12 ? `\n  … in še ${list.length - 12}` : "");
  if (!(await ask(`${names}\n\nArtikli, ki so uporabljeni v naročilu ali v drugem artiklu, ostanejo. Brisanja ni mogoče razveljaviti.`,
    { title: `Izbrišem izbrane artikle (${list.length})?`, ok: "Izbriši", danger: true }))) return;
  const r = await App.api("POST", "/api/artikli/delete", { ids: list.map((a) => a.id) });
  r.deleted.forEach((d) => { SR.asel.delete(d.id); const k = Docs.key("artikel", d.id); if (Docs.find(k)) Docs.close(k, true); });
  const msg = r.deleted.length ? `Izbrisano: ${nn(r.deleted.length, "artiklov")}.` : "Nič ni izbrisano.";
  if (r.refused.length) {
    toast(`${msg} Ostalo: ${nn(r.refused.length, "artiklov")} – ${r.refused.slice(0, 3).map((x) => `${x.drawing_no}: ${x.reason}`).join(" · ")}${r.refused.length > 3 ? " …" : ""}`, true);
    r.refused.forEach((x) => SR.asel.add(x.id));
  } else toast(msg);
  srSearch();
}

function srRender(openMenu) {
  if (!SR.last || !$("#sr_a")) return;
  const { r, artF, hasMat } = SR.last;
  const visible = (key, cols) => { const h = srHidden(key); return cols.filter((c) => c.fixed || !h.has(c.k)); };

  // ---- artikli
  const shownIds = new Set(r.artikli.map((a) => a.id));
  for (const id of [...SR.asel]) if (!shownIds.has(id)) SR.asel.delete(id);   // only what is on screen stays ticked
  const allOn = r.artikli.length > 0 && r.artikli.every((a) => SR.asel.has(a.id));
  const acols = [
    { k: "sel", fixed: true, nomenu: true, cls: "sel-c", title: "označi vse prikazane", sort: (a) => (SR.asel.has(a.id) ? 0 : 1),
      label: `<input type="checkbox" class="rowchk" id="sr_aall" data-nonav ${allOn ? "checked" : ""} aria-label="Označi vse prikazane artikle">`,
      html: (a) => `<input type="checkbox" class="rowchk" data-asel="${a.id}" data-nonav ${SR.asel.has(a.id) ? "checked" : ""} aria-label="Označi artikel ${esc(a.drawing_no)}">` },
    { k: "artikel_no", label: "Artikel", cls: "mono", html: (a) => esc(a.artikel_no || "—") },
    { k: "drawing_no", label: "Št. risbe", cls: "mono b", fixed: true },
    { k: "drawing_name", label: "Naziv" },
    ...(hasMat ? [{ k: "mat", label: "Material", title: "kje je iskani material",
      sort: (a) => (a.mat_via ? "~" + a.mat_via : (a.mat_poz || []).join(",")),
      html: (a) => a.mat_via ? `<span class="badge navy" title="material je v podsestavu ${esc(a.mat_via)}">prek ${esc(a.mat_via)}</span>`
        : `<span title="${esc((a.mat_names || []).join(", "))}">poz. ${esc((a.mat_poz || []).join(", ") || "?")}</span>` }] : []),
    { k: "n_lines", label: "Poz.", cls: "num", title: "število pozicij v kosovnici" },
    { k: "state", label: "Stanje", sort: (a) => (!a.n_lines ? 0 : a.n_flags ? 1 : 2),
      html: (a) => !a.n_lines ? '<span class="badge bad">brez kosovnice</span>' : a.n_flags ? `<span class="badge warn">${a.n_flags} preveri</span>` : "" },
    { k: "n_orders", label: "Naročil", cls: "num", title: "v koliko naročilih je (tudi kot del večjega artikla)" },
    whoCol("created_by", "Ustvaril"), dateCol("created", "Ustvarjeno"), whoCol("author", "Spremenil"), dateCol("updated", "Spremenjeno"),
  ];
  $("#sr_ah").innerHTML = `<span><b>ARTIKLI</b> <span class="muted">(${r.n_artikli > r.artikli.length ? `prikazanih ${r.artikli.length} od ${r.n_artikli}` : r.n_artikli})</span></span>
    <button type="button" class="btn sm danger" id="sr_adel" disabled>Izbriši izbrane</button>`;
  colChooser($("#sr_ah"), "art", acols);
  const selUi = () => {
    const n = SR.asel.size, b = $("#sr_adel"), all = $("#sr_aall");
    if (b) { b.disabled = !n; b.textContent = `Izbriši izbrane${n ? ` (${n})` : ""}`; }
    if (all) { all.checked = n > 0 && r.artikli.every((a) => SR.asel.has(a.id)); all.indeterminate = n > 0 && !all.checked; }
  };
  sortTable($("#sr_a"), "art", visible("art", acols), r.artikli, { def: "updated:desc", href: (a) => `#/artikel/${a.id}`, empty: "Ni artiklov za te pogoje.",
    rowCls: (a) => (SR.asel.has(a.id) ? "picked" : ""),
    after: (el) => {
      $$("[data-asel]", el).forEach((c) => (c.onchange = () => {
        const id = Number(c.dataset.asel);
        c.checked ? SR.asel.add(id) : SR.asel.delete(id);
        c.closest("tr").classList.toggle("picked", c.checked);
        selUi();
      }));
      const all = $("#sr_aall", el);
      if (all) all.onchange = () => {
        r.artikli.forEach((a) => (all.checked ? SR.asel.add(a.id) : SR.asel.delete(a.id)));
        $$("[data-asel]", el).forEach((c) => { c.checked = all.checked; c.closest("tr").classList.toggle("picked", all.checked); });
        selUi();
      };
      selUi();
    } });
  $("#sr_adel").onclick = () => srDeleteArtikli(r.artikli.filter((a) => SR.asel.has(a.id)));

  // ---- orders
  const pins = NarPins.get();
  const ncols = [
    { k: "pin", label: "", fixed: true, cls: "pin-c", title: "pripeta naročila so vedno na vrhu", sort: (n) => (pins.has(n.id) ? 0 : 1),
      html: (n) => `<button type="button" class="pin ${pins.has(n.id) ? "on" : ""}" data-pin="${n.id}" title="${pins.has(n.id) ? "Odpni" : "Pripni na vrh (na tem računalniku)"}" aria-label="Pripni"><svg width="15" height="15" viewBox="0 0 24 24" fill="${pins.has(n.id) ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 17v5"/><path d="M9 3h6l-1 6 4 4v2H6v-2l4-4z"/></svg></button>` },
    { k: "number", label: "Naročilo", cls: "mono b", fixed: true, sort: (n) => { const k = narNumKey(narNo(n)); return [k[1], k[2], k[3]]; }, group: (n) => narNumKey(narNo(n))[0],
      title: "Razvrsti po letu in številki (N25-0869 = leto 25, naročilo 869)",
      html: (n) => `${esc(narNo(n))}${isOffer(n) ? ' <span class="badge warn">ponudba</span>' : n.offer_no ? ` <span class="small muted" title="iz ponudbe">· ${esc(n.offer_no)}</span>` : ""}` },
    { k: "name", label: "Naziv" },
    { k: "customer", label: "Kupec" },
    { k: "due_date", label: "Rok dobave", cls: "d-c", title: "rok dobave (rdeče = je že minil)", sort: (n) => n.due_date || "9999",
      html: (n) => n.due_date ? `<span class="${dueLate(n) ? "due-late" : ""}">${esc(fmtDue(n.due_date))}</span>` : "" },
    ...(artF ? [{ k: "hits", label: "Artikli", title: "artikli tega naročila, ki ustrezajo iskanju", sort: (n) => (n.hits || []).join(","),
      html: (n) => `<span class="mono small" title="${esc((n.hits || []).join(", "))}">${esc((n.hits || []).slice(0, 3).join(", "))}${(n.hits || []).length > 3 ? ` +${n.hits.length - 3}` : ""}</span>` }] : []),
    { k: "n_lines", label: "Postavk", cls: "num" },
    { k: "status", label: "Stanje", html: (n) => n.status === "potrjeno" ? '<span class="badge navy">potrjeno</span>' : '<span class="badge">osnutek</span>' },
    whoCol("created_by", "Ustvaril"), dateCol("created", "Ustvarjeno"), whoCol("author", "Spremenil"), dateCol("updated", "Spremenjeno"),
  ];
  $("#sr_nh").innerHTML = `<span><b>NAROČILA</b> <span class="muted">(${r.n_narocila})</span>${pins.size ? ' <span class="small muted">· pripeta so na vrhu</span>' : ""}</span>`;
  colChooser($("#sr_nh"), "nar", ncols);
  sortTable($("#sr_n"), "nar", visible("nar", ncols), r.narocila, {
    def: "updated:desc", href: (n) => `#/narocilo/${n.id}`, empty: "Ni naročil za te pogoje.", top: (n) => pins.has(n.id),
    rowCls: (n) => (pins.has(n.id) ? "pinned" : ""),
    after: (el) => $$("[data-pin]", el).forEach((b) => (b.onclick = (e) => { e.stopPropagation(); NarPins.toggle(Number(b.dataset.pin)); srRender(); })),
  });
  if (openMenu) { const m = $(`#${openMenu === "art" ? "sr_ah" : "sr_nh"} .colmenu`); if (m) m.hidden = false; }   // keep the menu open while ticking
}
