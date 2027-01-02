/* NAROČILO – an order: list of artikli with quantities. Confirming freezes all kosovnice. */
"use strict";

// ================================================================ home screen: the NAROČILO half
// order number N25-0869 = year 25, order 869 of that year (numbers compared, so N25-869 = N25-0869)
// N25-0869 → year 25, number 869; also NA1-26_1352 (year 26, 1352): the last "two digits – separator – number"
function narNumKey(num) {
  const s = String(num || ""), all = [...s.matchAll(/(?:^|\D)(\d{2})(?:\s*[-_/.]\s*|\s+)(\d+)/g)], m = all[all.length - 1];
  const pre = (s.match(/^\s*([A-Za-z]*)/) || ["", ""])[1].toUpperCase();
  return m ? [0, parseInt(m[1], 10), parseInt(m[2], 10), pre] : [1, 0, 0, s.toUpperCase()];
}
const NarPins = {   // orders pinned to the top of the list (this computer)
  get() { try { return new Set(JSON.parse(lsGet("kos_pins", "[]")).map(Number)); } catch { return new Set(); } },
  toggle(id) { const s = NarPins.get(); s.has(id) ? s.delete(id) : s.add(id); lsSet("kos_pins", JSON.stringify([...s])); },
};
function homeNarocilo(host) {
  host.innerHTML = `
    <section class="startcard newcard">
      <a class="newtile" href="#/narocilo/new">
        <span class="nticon"><svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M10 8h7M10 12h7M10 16h7"/><path d="M6.5 8h.01M6.5 12h.01M6.5 16h.01" stroke-width="3"/></svg></span>
        <span class="nttitle">NOVO NAROČILO</span></a>
      <p>Vpiši številko naročila, nato dodaj postavke ročno ali uvozi seznam (PDF, preglednica ali stara KOSOVNICA). Obstoječi artikli se povežejo sami.</p>
      <a class="btn sm" id="nt_offer" href="#/narocilo/new" style="justify-self:start;align-self:start;width:auto" title="Ponudba pred naročilom: izračun in gnezdenje pod številko ponudbe. Ko kupec potrdi, vpišeš številko naročila v isti zapis – nič se ne uvaža ali gnezdi znova.">+ Nova ponudba</a>
    </section>
    <section class="startcard wide listcard">
      <div class="starticon"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"></circle><path d="M20 20l-4-4"></path></svg></div>
      <h2>OBSTOJEČE NAROČILO</h2>
      <label class="fl lc">Številka, ponudba, naziv ali kupec
        <input class="f big" id="ns_q" placeholder="npr. N26-658 ali elevator" autocomplete="off"></label>
      <div class="results" id="ns_res"></div>
    </section>`;
  const q = $("#ns_q");
  $("#nt_offer").onclick = () => lsSet("kos_newoffer", "1");      // the new tab opens as an offer
  const draw = async () => {
    const kind = lsGet("kos_nkind", "vse");
    narList($("#ns_res"), await App.api("GET", "/api/narocila?q=" + encodeURIComponent(q.value.trim()) + (kind === "vse" ? "" : "&kind=" + kind)), q.value.trim(),
      { empty: kind === "ponudbe" ? "Ni odprtih ponudb." : undefined, kind, onKind: (k) => { lsSet("kos_nkind", k); draw(); } });
  };
  let t;
  q.oninput = () => { clearTimeout(t); t = setTimeout(draw, 150); };
  q.onkeydown = (e) => { const a = $("#ns_res a.r"); if (e.key === "Enter" && a) location.hash = a.getAttribute("href"); };
  draw();
}

// a list of orders with sorting (last change / number ↓ / number ↑) and pins – home screen and Artikli in naročila
const NAR_SORTS = [["upd", "Nazadnje spremenjena", "Nazadnje spremenjena na vrhu"], ["desc", "Številka ↓", "Najnovejše naročilo (leto, nato številka) na vrhu"],
                   ["asc", "Številka ↑", "Najstarejše naročilo na vrhu"]];
function narRowHtml(r, pins, extra = "") {
  return `<a class="r" href="#/narocilo/${r.id}">
        <span class="k2">${esc(narNo(r))}${r.number && r.offer_no ? `<span class="small muted" title="iz ponudbe"> · ${esc(r.offer_no)}</span>` : ""}</span><span class="k3">${esc(r.name)}${r.customer ? ` <span class="muted">· ${esc(r.customer)}</span>` : ""}</span>
        ${extra}<span class="small muted">${nn(r.n_lines, "postavk")}</span>
        ${isOffer(r) ? '<span class="badge warn" title="še ni naročilo – ko kupec potrdi, vpiši številko naročila">ponudba</span>' : r.status === "potrjeno" ? '<span class="badge navy">potrjeno</span>' : '<span class="badge">osnutek</span>'}
        <button type="button" class="pin ${pins.has(r.id) ? "on" : ""}" data-pin="${r.id}" tabindex="-1"
          title="${pins.has(r.id) ? "Odpni" : "Pripni na vrh seznama (na tem računalniku)"}" aria-label="Pripni"><svg width="15" height="15" viewBox="0 0 24 24" fill="${pins.has(r.id) ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 17v5"/><path d="M9 3h6l-1 6 4 4v2H6v-2l4-4z"/></svg></button>
        ${whoInfo(r)}</a>`;
}
function narSort(rows, sort) {
  rows = rows.slice();
  if (sort === "upd") return rows;
  const dir = sort === "asc" ? 1 : -1;
  return rows.sort((x, y) => {
    const a = narNumKey(narNo(x)), b = narNumKey(narNo(y));
    if (a[0] !== b[0]) return a[0] - b[0];               // numbers that don't look like N25-0869 go last
    for (let i = 1; i < 4; i++) if (a[i] !== b[i]) return (a[i] < b[i] ? -1 : 1) * dir;
    return 0;
  });
}
// el gets the header (count + sort buttons) and the scrolling list; extra(r) adds html to a row
function narList(el, all, term, opts = {}) {
  const show = () => {
    const sort = lsGet("kos_nsort", "upd"), pins = NarPins.get(), rows = narSort(all, sort);
    const pinned = rows.filter((r) => pins.has(r.id)), rest = rows.filter((r) => !pins.has(r.id));
    const row = (r) => narRowHtml(r, pins, opts.extra ? opts.extra(r) : "");
    // home screen: all / orders only / offers only (PONUDBE – no order number yet)
    const kinds = opts.onKind ? `<span class="sortseg" role="group" aria-label="Prikaži">${[["vse", "Vse"], ["narocila", "Naročila"], ["ponudbe", "Ponudbe"]].map(([k, l]) =>
      `<button type="button" data-nkind="${k}" class="${(opts.kind || "vse") === k ? "on" : ""}" title="${k === "ponudbe" ? "ponudbe, ki še niso naročilo" : k === "narocila" ? "samo naročila" : "naročila in ponudbe"}">${l}</button>`).join("")}</span>` : "";
    el.innerHTML = `<div class="rh"><span>${opts.title || (term ? `Zadetki (${rows.length})` : `${opts.kind === "ponudbe" ? "Ponudbe" : opts.kind === "narocila" ? "Naročila" : opts.onKind ? "Vse" : "Naročila"} (${rows.length})`)}</span>
        <span style="display:flex;gap:8px;flex-wrap:wrap">${kinds}<span class="sortseg" role="group" aria-label="Razvrsti">${NAR_SORTS.map(([k, l, t]) => `<button type="button" data-sort="${k}" class="${sort === k ? "on" : ""}" title="${t}">${l}</button>`).join("")}</span></span></div>
      <div class="rl">` +
      (rows.length ? (pinned.length ? `<div class="rsub">Pripeta</div>${pinned.map(row).join("")}${rest.length ? '<div class="rsub">Ostala</div>' : ""}` : "") + rest.map(row).join("")
        : `<div class="empty">${opts.empty || (term ? "Ni zadetkov." : "Ni naročil.")}</div>`) + `</div>`;
    $$("[data-sort]", el).forEach((b) => (b.onclick = () => { lsSet("kos_nsort", b.dataset.sort); show(); }));
    $$("[data-nkind]", el).forEach((b) => (b.onclick = () => opts.onKind(b.dataset.nkind)));
    $$("[data-pin]", el).forEach((b) => (b.onclick = (e) => { e.preventDefault(); e.stopPropagation(); NarPins.toggle(Number(b.dataset.pin)); show(); }));
  };
  show();
}

// ================================================================ editor
const Nar = {
  n: null, lines: [], dirty: false, tab: "struktura", imp: null, count: 1,
  view: "", skFilter: "", pSel: [], sel: new Set(), mapSel: [],   // mapSel: sklopi ticked for printing folder covers   // sel: rows ticked for deleting   // SKLOPI: list grouped by sklop, list filter, sklopi chosen in Poraba

  empty() { return { pos: "", drawing_no: "", name: "", artikel_no: "", artikel_id: null, qty: 1, note: "", state: "", sklop: Nar.skFilter && Nar.skFilter !== "-" ? Nar.skFilter : "" }; },
  nextPos() { const ns = Nar.lines.map((l) => parseInt(l.pos, 10)).filter((x) => !isNaN(x)); return String(ns.length ? Math.max(...ns) + 1 : 1); },
  setDirty() { const was = Nar.dirty; Nar.dirty = true; const b = $("#n_save"); if (b) b.classList.add("primary"); if (!was) Docs.refresh(); },
  frozen() { return !!(Nar.n && Nar.n.frozen); },

  async open(id) {
    id = String(id);
    const nav = App.nav;
    if (id === "new") { id = Docs.newId("narocilo"); setHashSilently("#/narocilo/" + id); }   // every new order gets its own tab
    const prev = Docs.find(Docs.key("narocilo", id)), st = prev && prev.state;
    if (st && (st.dirty || st.imp)) {
      Docs.open("narocilo", id);
      NAR_KEYS.forEach((k) => (Nar[k] = st[k]));
      Nar.render();
      Docs.render();
      Nar.refreshStates(nav);
      return;
    }
    let n;
    if (id.startsWith("new")) {
      n = { id: null, number: lsGet("kos_newnar", ""), offer_no: "", name: "", customer: "", note: "", status: "osnutek", lines: [], history: [], done: 0, frozen: false, updated: null };
      lsSet("kos_newnar", "");
      if (lsGet("kos_newoffer", "") === "1") {    // NOVA PONUDBA: the suggested offer number, no order number
        lsSet("kos_newoffer", "");
        n.number = "";
        try { n.offer_no = (await App.api("GET", "/api/narocila/ponudba", undefined, { quiet: true })).offer_no || ""; } catch { n.offer_no = ""; }
        if (nav !== App.nav) return;
        n.newOffer = true;
      }
    } else {
      try { n = await App.api("GET", "/api/narocila/" + id); }
      catch { if (nav !== App.nav) return; if (prev) Docs.close(prev.key, true); $("#view").innerHTML = `<div class="empty-r">Naročilo ne obstaja. <a href="#/domov">Nazaj</a></div>`; return; }
      if (nav !== App.nav) return;          // the user went to another tab while this one was loading
    }
    Docs.open("narocilo", id);
    Nar.n = n;
    Nar.savedOffer = n.offer_no || "";   // what the offer number was when loaded: changing it on an order is asked about
    Nar.lines = Nar.n.lines.map((l) => ({ ...l }));
    if (!Nar.lines.length && !Nar.frozen()) Nar.lines.push(Nar.empty());
    Nar.dirty = false; Nar.imp = null; Nar.impOpts = {}; Nar.dsort = ""; Nar.dsortCol = ""; Nar.dsortBase = null;
    if (!Array.isArray(Nar.n.sklopi)) Nar.n.sklopi = [];
    Nar.view = st ? st.view : lsGet("kos_nar_view", ""); Nar.skFilter = st ? st.skFilter : ""; Nar.pSel = st ? st.pSel : []; Nar.mapSel = st && st.mapSel ? st.mapSel : [];
    Nar.tab = st ? st.tab : Nar.n.id ? "struktura" : "uvoz";
    Nar.count = st ? st.count || 1 : 1;
    Nar.render();
    Docs.render();
    if (!Nar.n.id) $(Nar.n.number || Nar.n.newOffer ? "#n_name" : "#n_num").focus();
  },


  render() {
    // drawn again on the same order (a sklop chosen, a view switched): keep where the lists were scrolled to
    const key = Nar.n.id || Nar.n, keep = Nar._drawn === key && $("#ngrid") ? { g: ($(".pane-l.bom > .gridwrap") || {}).scrollTop || 0,
      r: ($("#nbody") || {}).scrollTop || 0, w: window.scrollY, tab: Nar.tab } : null;
    Nar._drawn = key;
    const n = Nar.n, fr = Nar.frozen(), offer = isOffer(n) || !!n.newOffer && !String(n.number || "").trim();
    const real = Nar.lines.filter((l) => l.drawing_no || l.artikel_id);
    const changed = Nar.lines.filter((l) => l.changed_after).length;
    $("#view").innerHTML = `
    <section class="ehead">
      <label class="fl" style="flex:0 1 170px">${offer ? "Naročilo" : "Naročilo *"}<input class="f big mono" id="n_num" value="${esc(n.number)}" ${fr || offer && n.id ? "disabled" : ""} placeholder="${offer ? "—" : "N26-0654"}"
        title="${offer && n.id ? "To je ponudba. Ko kupec potrdi, klikni »V naročilo« in vpiši številko naročila." : "Številka naročila"}"></label>
      <label class="fl" style="flex:0 1 190px" title="Številka ponudbe. GNEZDO projekt poimenuj po njej – po potrditvi ostane povezan z naročilom.">Ponudba${offer ? " *" : ""}<input class="f big mono" id="n_offer" value="${esc(n.offer_no || "")}" ${fr ? "disabled" : ""} placeholder="—"></label>
      <label class="fl" style="flex:1 1 200px;max-width:340px">Naziv${n.id ? `<span class="lwho">${whoInfo(n, true)}</span>` : ""}<input class="f big" id="n_name" value="${esc(n.name)}" ${fr ? "disabled" : ""} placeholder="npr. ELEVATOR ET3"></label>
      <label class="fl" style="flex:0 1 220px">Kupec<input class="f big" id="n_cust" value="${esc(n.customer)}" ${fr ? "disabled" : ""}></label>
      <label class="fl" style="flex:0 1 130px" title="Številka naročila kupca (njihova naročilnica)">Naročilo kupca<input class="f big mono" id="n_cref" value="${esc(n.customer_ref || "")}" ${fr ? "disabled" : ""} placeholder="26/0123"></label>
      <label class="fl" style="flex:0 0 172px" title="Rok dobave – klik na koledar ali vpiši datum">Rok dobave<input class="f big ${dueLate(n) ? "late" : ""}" id="n_due" type="date" min="2000-01-01" max="2100-12-31" value="${esc(n.due_date || "")}" ${fr ? "disabled" : ""}></label>
      ${offer ? '<span class="status warn" title="še ni naročilo">Ponudba</span>' : ""}
      ${n.id ? `<span class="status ${fr ? "navy" : n.done === real.length && real.length ? "ok" : "warn"}">${fr ? "Potrjeno" : `Kosovnice ${n.done}/${real.length}`}</span>` : `<span class="status">Novo · ni shranjeno</span>`}
      <div class="actions">
        ${n.id ? `<button class="btn" id="n_print">Natisni</button><button class="btn" id="n_xlsx">Izvoz</button>` : `<button class="btn" id="n_cancel">Prekliči</button>`}
        ${n.id && !fr ? `<button class="btn danger" id="n_del">Izbriši</button>` : ""}
        <button class="btn" disabled title="pride v naslednji različici">Izvoz SAOP (XML)</button>
        ${n.id ? (fr ? `<button class="btn" id="n_unlock">Odkleni</button>` : offer && n.offer
          ? `<button class="btn" id="n_tooffer" title="Kupec je potrdil ponudbo: vpiši številko naročila. Postavke, artikli in GNEZDO projekt ostanejo.">V naročilo</button>`
          : `<button class="btn" id="n_confirm">Potrdi naročilo</button>`) : ""}
        ${fr ? "" : `<button class="btn ${Nar.dirty ? "primary" : ""}" id="n_save">Shrani <kbd>Ctrl+S</kbd></button>`}
      </div>
    </section>
    ${fr ? `<div class="banner">Potrjeno ${esc((n.confirmed_at || "").replace("T", " ").slice(0, 16))}${n.confirmed_by ? " · " + esc(n.confirmed_by) : ""} – kosovnice so zamrznjene. Kasnejše spremembe artiklov ne vplivajo na to naročilo.
      ${changed ? `<span class="badge warn">po potrditvi spremenjeno: ${nn(changed, "artiklov")}</span>` : ""}</div>` : ""}
    <div class="split">
      <section class="pane-l bom" aria-label="Postavke naročila">
        <div class="ptool">
          <h2>Postavke</h2><span class="small muted">${nn(real.length, "artiklov")}</span>
          ${Nar.skToolbar()}
          <span class="sp"></span>
          <button class="btn sm" id="nl_copy" disabled title="kopiraj postavke, označene s kljukico – prilepiš jih v to ali drugo naročilo">Kopiraj</button>
          ${fr ? "" : `<button class="btn sm" id="nl_paste" disabled>Prilepi</button>
          <button class="btn sm" id="nl_add">+ postavka</button>
          <button class="btn sm danger" id="nl_del" disabled title="izbriši postavke, označene s kljukico (Ctrl+Del)">Izbriši postavke</button>
          <button class="btn sm" id="nl_print" disabled title="natisni risbe označenih postavk (Inventor A4/A3 – Nastavitve → Tiskanje → Risbe)">Tiskaj risbe</button>
          ${Importer.html("n_imp", "narocilo", `<label style="display:flex;gap:8px;align-items:center;font-size:13px"><input type="checkbox" data-opt="link_existing" checked> Pri stari KOSOVNICI: obstoječe risbe samo poveži (ne prepiši)</label>`)}`}
        </div>
        <div class="gridwrap">
          <table class="g" id="ngrid">
            <thead><tr><th style="width:24px"><input type="checkbox" id="nl_all" class="rowchk" tabindex="-1" aria-label="Izberi vse postavke" title="izberi vse prikazane"></th><th style="width:8px"></th><th style="width:68px;white-space:nowrap" class="${Nar.dsort && Nar.dsortCol === "pos" ? "on" : ""}">${Nar.frozen() ? "Poz." : Nar.sortHead("pos", "Poz.")}${Nar.frozen() ? "" : `<button class="poslock ${posLocked(NAR_LOCK) ? "on" : ""}" id="nl_lock" tabindex="-1" aria-pressed="${posLocked(NAR_LOCK)}" title="${POSLOCK_TITLE(posLocked(NAR_LOCK))}">${LOCK_SVG(posLocked(NAR_LOCK))}</button>`}</th><th style="width:200px" class="${Nar.dsort && Nar.dsortCol === "drawing_no" ? "on" : ""}">${Nar.frozen() ? "Številka risbe" : Nar.sortHead("drawing_no", "Številka risbe")}</th><th>Naziv</th>
              <th style="width:140px">Sklop</th><th style="width:86px">Artikel</th><th style="width:70px" class="num">Kos</th><th style="width:130px">Stanje</th></tr></thead>
            <tbody></tbody>
          </table>
        </div>
        <div class="pfoot">
          <span class="tot" id="n_tot"></span><span style="flex:1"></span>
          <span class="keys">${fr ? "" : "Enter naprej · vpiši številko risbe ali artikla – obstoječi artikel se poveže, nov se ustvari ob shranjevanju"}</span>
        </div>
      </section>
      <aside class="pane-r" aria-label="Orodja naročila">
        <div class="rtabs" role="tablist">
          ${[["struktura", "Struktura"], ["sklopi", "Sklopi" + (n.sklopi.length ? ` (${n.sklopi.length})` : "")], ["poraba", "Poraba materiala"], ["uvoz", "Pregled uvoza" + (Nar.imp ? " ●" : "")], ["zgod", "Zgodovina"]]
            .map(([k, l]) => `<button role="tab" data-tab="${k}" class="${Nar.tab === k ? "on" : ""}" ${!n.id && k !== "uvoz" && k !== "sklopi" ? "disabled" : ""}>${l}</button>`).join("")}
        </div>
        <div class="rbody" id="nbody"></div>
      </aside>
    </div>`;
    const bindH = (sel, k) => { const el = $(sel); el.oninput = () => { n[k] = el.value; Nar.setDirty(); Docs.refresh(); }; };
    bindH("#n_num", "number"); bindH("#n_offer", "offer_no"); bindH("#n_name", "name"); bindH("#n_cust", "customer"); bindH("#n_cref", "customer_ref"); bindH("#n_due", "due_date");
    $("#n_due").addEventListener("change", (e) => e.target.classList.toggle("late", dueLate(n)));
    $("#n_cust").addEventListener("change", () => Nar.loadSug());    // another customer: its company's sklopi
    Nar.loadSug();
    $("#n_due").style.setProperty("--due-h", $("#n_cust").offsetHeight + "px");   // the calendar field as tall as the others
    if ($("#n_save")) $("#n_save").onclick = Nar.save;
    if ($("#n_cancel")) $("#n_cancel").onclick = () => Docs.close(Docs.active);
    if ($("#n_xlsx")) $("#n_xlsx").onclick = () => download(`/api/narocila/${n.id}/export.xlsx?n=${Nar.count}${exportQuery()}`);
    if ($("#n_print")) $("#n_print").onclick = () => { if (Nar.dirty) { toast("Najprej shrani.", true); return; } window.open(`#/tisk/narocilo/${n.id}/kos/${Nar.count}`, "_blank"); };
    if ($("#n_del")) $("#n_del").onclick = Nar.del;
    if ($("#n_confirm")) $("#n_confirm").onclick = Nar.confirm;
    if ($("#n_tooffer")) $("#n_tooffer").onclick = Nar.toOrder;
    if ($("#n_unlock")) $("#n_unlock").onclick = Nar.unlock;
    if ($("#nl_skf")) $("#nl_skf").onchange = (e) => {
      Nar.skFilter = e.target.value;
      const t = Nar.lines[Nar.lines.length - 1];      // the empty bottom row belongs to the sklop being shown
      if (t && Nar.isEmpty(t)) t.sklop = Nar.skFilter && Nar.skFilter !== "-" ? Nar.skFilter : "";
      Nar.drawRows();
    };
    if ($("#nl_view")) $("#nl_view").onclick = () => { Nar.view = Nar.view === "sklop" ? "" : "sklop"; lsSet("kos_nar_view", Nar.view); Nar.render(); };
    if ($("#nl_del")) $("#nl_del").onclick = () => Nar.delSelected();
    if ($("#nl_copy")) $("#nl_copy").onclick = () => Nar.copyRows();
    if ($("#nl_paste")) $("#nl_paste").onclick = () => Nar.pasteRows();
    $$("[data-sortcol]").forEach((b) => (b.onclick = () => Nar.sortBy(b.dataset.sortcol)));
    if ($("#nl_lock")) $("#nl_lock").onclick = () => {
      lsSet(NAR_LOCK, posLocked(NAR_LOCK) ? "0" : "1");
      const b = $("#nl_lock"), on = posLocked(NAR_LOCK);
      b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); b.title = POSLOCK_TITLE(on); b.innerHTML = LOCK_SVG(on);
      $$("[data-sortcol]").forEach((h) => (h.title = Nar.sortTitle(h.dataset.sortcol)));
      Nar.drawRows();
      toast(on ? "Pozicije zaklenjene – premik postavke zamenja samo vsebino, številke ostanejo." : "Pozicije odklenjene – postavka se premakne skupaj s številko.");
    };
    if ($("#nl_print")) $("#nl_print").onclick = () => Nar.printDrawings(Nar.lines.filter((l) => Nar.sel.has(l)), `${Nar.sel.size} izbranih postavk`);
    if ($("#nl_all")) $("#nl_all").onchange = (e) => {
      $$("#ngrid [data-chk]").forEach((c) => {
        const l = Nar.lines[Number(c.dataset.chk)];
        if (Nar.isEmpty(l)) return;
        c.checked = e.target.checked;
        e.target.checked ? Nar.sel.add(l) : Nar.sel.delete(l);
      });
      Nar.selChanged();
    };
    if ($("#nl_add")) $("#nl_add").onclick = () => { Nar.ensureTail(); Nar.drawRows([Nar.lines.length - 1, "drawing_no"]); };   // the empty bottom row
    if ($("#n_imp")) Importer.bind($("#n_imp"), "narocilo", (prev, opts) => { Nar.imp = prev; Nar.impOpts = opts; Nar.tab = "uvoz"; Nar.render(); },
      () => ({ customer: Nar.n.customer || "" }));
    $$(".rtabs button").forEach((b) => (b.onclick = () => { if (b.disabled) return; Nar.tab = b.dataset.tab; $$(".rtabs button").forEach((x) => x.classList.toggle("on", x === b)); Nar.right(); }));
    Nar.drawRows();
    Nar.right();
    if (keep) {
      const g = $(".pane-l.bom > .gridwrap");
      if (g) g.scrollTop = keep.g;
      if (keep.tab === Nar.tab && $("#nbody")) $("#nbody").scrollTop = keep.r;
      window.scrollTo(window.scrollX, keep.w);
    }
  },

  stateHtml(l) {
    if (l.changed_after) return `<span class="badge warn" title="Po potrditvi spremenjeno: ${esc((l.changed_items || []).join(", "))} – naročilo še uporablja zamrznjeno kosovnico">spremenjen</span>
      <button class="btn sm" data-refresh="${l.id}" title="V tem naročilu zamenjaj zamrznjeno kosovnico s trenutno (npr. nova revizija risbe). Ostale postavke ostanejo zamrznjene." style="padding:1px 8px">Prevzemi novo</button>`;
    return { ok: '<span class="badge ok">✓</span>', preveri: '<span class="badge warn">preveri</span>', nov: '<span class="badge bad">nov</span>',
      potrjeno: '<span class="badge navy" title="kosovnica zamrznjena ob potrditvi">✓ zamrznjeno</span>', manjka: '<span class="badge bad">ni artikla</span>' }[l.state] ||
      (l.drawing_no ? '<span class="badge" title="poveže se ob shranjevanju">ob shranjevanju</span>' : "");
  },

  // always one empty row at the bottom (not on a confirmed order); typing into it adds the next one
  isEmpty(l) { return !l.drawing_no && !l.artikel_id && !l.artikel_no && !l.name && !String(l.pos || "").trim() && (l.qty == null || l.qty === 1); },
  ensureTail() {
    if (Nar.frozen()) return;
    const L = Nar.lines;
    while (L.length > 1 && Nar.isEmpty(L[L.length - 1]) && Nar.isEmpty(L[L.length - 2])) L.pop();
    if (!L.length || !Nar.isEmpty(L[L.length - 1])) L.push(Nar.empty());
  },
  growTail(k, typed) {
    if (Nar.frozen() || k !== Nar.lines.length - 1 || (Nar.isEmpty(Nar.lines[k]) && !typed)) return;
    Nar.lines.push(Nar.empty());
    const tb = $("#ngrid tbody"), i = Nar.lines.length - 1;
    tb.insertAdjacentHTML("beforeend", Nar.rowHtml(Nar.lines[i], i));
    const tr = tb.lastElementChild;
    $$("input.c", tr).forEach((inp) => Nar.bindCell(inp));
    $$("select[data-sk]", tr).forEach((sel) => (sel.onchange = () => Nar.setSklop(Number(sel.dataset.sk), sel.value, sel)));
    Nar.bindRowButtons(tr);
  },
  // Poraba materiala for chosen SKLOPI only (nothing chosen = whole order)
  pSelHtml() {
    const sk = Nar.n.sklopi || [];
    if (!sk.length) return "";
    const names = Nar.pSel.map((id) => (id === "-" ? "brez sklopa" : (Nar.skById(id) || {}).name)).filter(Boolean);
    return `<div class="pskl"><span class="small">Sklopi:</span>
      <div class="dd"><button class="btn sm" id="ps_b" aria-haspopup="true">${names.length ? esc(names.join(", ")) : "vsi (celo naročilo)"} ▾</button>
        <div class="ddp" id="ps_p" hidden style="min-width:240px;padding:8px">
          ${sk.concat([{ id: "-", name: "brez sklopa" }]).map((k) => `<label class="ns-ck" style="display:flex;gap:8px;padding:4px 2px">
            <input type="checkbox" data-ps="${esc(k.id)}" ${Nar.pSel.includes(k.id) ? "checked" : ""}>
            <span style="display:inline-block;width:10px;height:10px;border-radius:2px;margin-top:4px;background:${k.color || "var(--line-2)"}"></span>${esc(k.name)}</label>`).join("")}
          <div style="display:flex;gap:6px;margin-top:8px;border-top:1px solid var(--line-2);padding-top:8px">
            <button class="btn sm" id="ps_all">Vsi</button><span style="flex:1"></span><button class="btn sm primary" id="ps_ok">Prikaži</button></div>
        </div></div>
      ${names.length ? `<span class="badge navy">samo izbrani sklopi</span>` : ""}</div>`;
  },
  pSelBind(box) {
    const b = $("#ps_b", box);
    if (!b) return;
    const p = $("#ps_p", box);
    b.onclick = (e) => { e.stopPropagation(); p.hidden = !p.hidden; };
    p.onclick = (e) => e.stopPropagation();
    $("#ps_all", box).onclick = () => { Nar.pSel = []; Nar.right(); };
    $("#ps_ok", box).onclick = () => { Nar.pSel = $$("[data-ps]", box).filter((c) => c.checked).map((c) => c.dataset.ps); Nar.right(); };
  },

  // ---------------------------------------------------------------- SKLOPI (groups of order lines)
  skById(id) { return (Nar.n.sklopi || []).find((x) => x.id === id) || null; },
  // suggested sklopi (Nastavitve → Profili podjetij: shared ones and the order's company's by its customer)
  skSug: { key: null, list: [], company: null },
  async loadSug() {
    const n = Nar.n, key = `${n.id || "new"}|${n.customer || ""}`;
    if (Nar.skSug.key === key) return;
    Nar.skSug.key = key;
    let r;
    try { r = await App.api("GET", "/api/sklopi/predlogi?customer=" + encodeURIComponent(n.customer || ""), undefined, { quiet: true }); }
    catch { return; }
    if (Nar.n !== n || Nar.skSug.key !== key) return;
    const before = JSON.stringify(Nar.skSug.list);
    Nar.skSug = { key, list: r.sklopi || [], company: r.company };
    if (JSON.stringify(Nar.skSug.list) !== before) Nar.render();
  },
  // suggestions not yet in this order
  skFree() { const have = new Set((Nar.n.sklopi || []).map((x) => x.name.toUpperCase())); return Nar.skSug.list.filter((s) => !have.has(s.name)); },
  // add suggested sklopi and put the lines without a sklop that fit them in (names: those sklopi; all = every one with hits)
  skApplySug(names, lines, order, list) {
    const o = order || Nar.n, L = lines || Nar.lines, out = { made: [], placed: 0 };
    for (const s of (list || Nar.skSug.list).filter((x) => !names || names.includes(x.name))) {
      const hit = L.filter((l) => !l.sklop && (l.drawing_no || l.artikel_no) && Importer.skMatches(s, l));
      const have = (o.sklopi || []).find((x) => x.name.toUpperCase() === s.name);
      if (!hit.length && !have && !names) continue;      // "all": only the ones that have lines
      const k = have || Nar.skAdd(s.name, o);
      if (!have) out.made.push(s.name);
      hit.forEach((l) => (l.sklop = k.id));
      out.placed += hit.length;
    }
    return out;
  },
  skColor(l) { const k = l.sklop && Nar.skById(l.sklop); return k ? k.color : ""; },
  skSelect(l, i) {
    const sk = Nar.n.sklopi || [], k = l.sklop && Nar.skById(l.sklop);
    return `<select class="c sksel" data-sk="${i}" tabindex="-1" title="Sklop – razdelitev naročila za proizvodnjo" style="${k && k.color ? `border-left:4px solid ${k.color}` : ""}">
      <option value="">—</option>${sk.map((x) => `<option value="${esc(x.id)}" ${x.id === l.sklop ? "selected" : ""}>${esc(x.name)}</option>`).join("")}
      ${(() => { const f = Nar.frozen() && !Nar.n.id ? [] : Nar.skFree(); return f.length ? `<optgroup label="Predlagani">${f.map((s) => `<option value="__sug:${esc(s.name)}">${esc(s.name)}</option>`).join("")}</optgroup>` : ""; })()}
      <option value="__new">+ nov sklop…</option></select>`;
  },
  skToolbar() {
    const sk = Nar.n.sklopi || [];
    if (!sk.length) return "";
    return `<label class="small" style="display:flex;align-items:center;gap:6px;margin-left:14px;min-width:0;max-width:100%">Sklop
        <select class="f" id="nl_skf" style="padding:3px 6px;font-size:13px;min-width:0;max-width:min(320px, calc(100vw - 120px));text-overflow:ellipsis"><option value="">vsi</option>${sk.map((x) => `<option value="${esc(x.id)}" ${Nar.skFilter === x.id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}<option value="-" ${Nar.skFilter === "-" ? "selected" : ""}>brez sklopa</option></select></label>
      <button class="btn sm" id="nl_view" aria-pressed="${Nar.view === "sklop"}" title="Prikaži postavke razvrščene po sklopih (vrstni red v naročilu ostane)">${Nar.view === "sklop" ? "✓ " : ""}Razvrsti po sklopih</button>`;
  },
  // rows in display order: filtered to one sklop and/or grouped by sklop (the saved order of lines does not change)
  rowsHtml() {
    const L = Nar.lines, tail = L.length - 1, sk = Nar.n.sklopi || [];
    let idx = L.map((_, i) => i).filter((i) => i === tail && !Nar.frozen() || !Nar.skFilter || (L[i].sklop || "-") === Nar.skFilter || (Nar.skFilter !== "-" && !L[i].sklop && Nar.isEmpty(L[i])));
    if (Nar.view !== "sklop" || !sk.length) return idx.map((i) => Nar.rowHtml(L[i], i)).join("");
    const rank = (i) => { const r = sk.findIndex((x) => x.id === L[i].sklop); return r < 0 ? sk.length : r; };
    const body = idx.filter((i) => !(i === tail && Nar.isEmpty(L[i])));
    body.sort((a, b) => rank(a) - rank(b) || a - b);
    let out = "", last = null;
    for (const i of body) {
      const r = rank(i);
      if (r !== last) {
        const k = sk[r], n = body.filter((j) => rank(j) === r).length;
        out += `<tr class="skhead"><td colspan="9"><span class="skdot" style="background:${(k && k.color) || "var(--line-2)"}"></span>${esc(k ? k.name : "brez sklopa")} <span class="muted">· ${nn(n, "postavk")}</span></td></tr>`;
        last = r;
      }
      out += Nar.rowHtml(L[i], i);
    }
    if (idx.includes(tail) && Nar.isEmpty(L[tail])) out += Nar.rowHtml(L[tail], tail);
    return out;
  },
  // ---- moving lines (hand handle, Alt+↑/↓): within the list as it is shown – filtered to a sklop or grouped by
  // sklopi, the hidden lines and the other sklopi stay where they are
  shown() {   // indexes of the lines on screen, in screen order, without the empty last line
    return $$("#ngrid tbody tr[data-i]").map((tr) => Number(tr.dataset.i)).filter((i) => !(i === Nar.lines.length - 1 && Nar.isEmpty(Nar.lines[i])));
  },
  moveRows(from, t, below, focusF) {
    const L = Nar.lines, tail = L.length - 1;
    if (Nar.frozen()) return;
    acClose();
    leaveCell("#ngrid");
    if (t === tail && Nar.isEmpty(L[tail])) { t = Nar.shown().slice(-1)[0]; below = true; }   // under the empty row = last
    if (t == null || from.includes(t)) return;
    let D = Nar.shown();
    if (Nar.view === "sklop" && (Nar.n.sklopi || []).length) {   // grouped: only inside one sklop
      const g = (i) => L[i].sklop || "";
      if (from.some((i) => g(i) !== g(t))) {
        toast("V pogledu »Razvrsti po sklopih« premikaš postavke znotraj sklopa. Sklop zamenjaš v stolpcu Sklop.", true);
        return;
      }
      D = D.filter((i) => g(i) === g(t));
    }
    const slots = [...D].sort((a, b) => a - b), pos = slots.map((s) => L[s].pos);
    const moving = from.filter((i) => D.includes(i)).sort((a, b) => D.indexOf(a) - D.indexOf(b)).map((i) => L[i]);
    const rest = D.map((i) => L[i]).filter((l) => !moving.includes(l));
    const at = rest.indexOf(L[t]) + (below ? 1 : 0);
    const order = [...rest.slice(0, at), ...moving, ...rest.slice(at)];
    if (order.every((l, k) => l === L[D[k]])) return;            // dropped where it was
    const before = slots.map((s) => L[s]);
    order.forEach((l, k) => (L[slots[k]] = l));
    if (posLocked(NAR_LOCK)) order.forEach((l, k) => (l.pos = pos[k]));
    if (before.every((l, k) => l === L[slots[k]])) return;
    Nar.setDirty();
    if (Nar.dsort) Nar.sortClear();
    Nar.drawRows([L.indexOf(moving[0]), focusF || "drawing_no"]);
  },
  // ---- sorting from the column heading (Številka risbe, Poz.): A→Z (▲), Z→A (▼), back to the order before the
  // first click (⇅). The lines really move (saved, printed and exported in that order), like dragging them.
  // By drawing number the Poz. lock decides the numbers: locked = 1, 2, 3 … stay in place, unlocked = each line
  // keeps its own. By Poz. every line always keeps its own number (that is what is sorted).
  // Only the lines on screen are sorted (one sklop when filtered); lines without a value go last.
  SORT_COLS: { drawing_no: "številki risbe", pos: "poziciji" },
  sortHead(col, label) {
    const on = Nar.dsort && Nar.dsortCol === col;
    return `<button type="button" class="thsort" data-sortcol="${col}" id="nl_sort_${col}" tabindex="-1" title="${esc(Nar.sortTitle(col))}">${label}<span class="sarr" aria-hidden="true">${on ? (Nar.dsort === "asc" ? "▲" : "▼") : "⇅"}</span></button>`;
  },
  sortTitle(col) {
    const on = Nar.dsort && Nar.dsortCol === col;
    const lock = col === "pos" ? "Vsaka postavka obdrži svojo pozicijo."
      : posLocked(NAR_LOCK) ? "Poz. je zaklenjena – številke pozicij ostanejo na mestu." : "Poz. ni zaklenjena – vsaka postavka obdrži svojo pozicijo.";
    return (on && Nar.dsort === "asc" ? "Razvrščeno naraščajoče. Klik: padajoče" : on ? "Razvrščeno padajoče. Klik: vrni vrstni red pred razvrščanjem"
      : `Razvrsti po ${Nar.SORT_COLS[col]} (klik: naraščajoče, še klik: padajoče, tretji: nazaj)`) + "\n" + lock;
  },
  sortClear() {
    Nar.dsort = ""; Nar.dsortCol = ""; Nar.dsortBase = null;
    $$("[data-sortcol]").forEach((h) => { $(".sarr", h).textContent = "⇅"; h.title = Nar.sortTitle(h.dataset.sortcol); h.parentElement.classList.remove("on"); });
  },
  sortBy(col) {
    if (Nar.frozen() || !Nar.SORT_COLS[col]) return;
    acClose();
    leaveCell("#ngrid");
    const L = Nar.lines, same = Nar.dsort && Nar.dsortCol === col;
    const next = !same ? "asc" : Nar.dsort === "asc" ? "desc" : "";
    const real = (l) => !Nar.isEmpty(l);
    if (!next) {   // third click: the order (and positions) from before the first click, if the lines are still the same
      const b = Nar.dsortBase, now = L.filter(real);
      if (b && b.length === now.length && b.every((x) => now.includes(x.l))) {
        const tail = L.filter((l) => !real(l));
        b.forEach((x) => (x.l.pos = x.pos));
        Nar.lines = [...b.map((x) => x.l), ...tail];
        Nar.setDirty();
      }
      Nar.dsort = ""; Nar.dsortCol = ""; Nar.dsortBase = null;
      Nar.render();
      return;
    }
    if (!Nar.dsort || !Nar.dsortBase) Nar.dsortBase = L.filter(real).map((l) => ({ l, pos: l.pos }));   // kept across columns
    const D = Nar.shown(), slots = [...D].sort((a, b) => a - b), pos = slots.map((s) => L[s].pos);
    const dir = next === "asc" ? 1 : -1;
    const key = (l) => String(l[col] || "").trim();
    const order = slots.map((s) => L[s]).sort((x, y) => {
      const a = key(x), b = key(y);
      if (!a || !b) return (!a) - (!b) || L.indexOf(x) - L.indexOf(y);      // no value: last
      return dir * a.localeCompare(b, "sl", { numeric: true, sensitivity: "base" }) || L.indexOf(x) - L.indexOf(y);
    });
    const before = slots.map((s) => L[s]);
    order.forEach((l, k) => (L[slots[k]] = l));
    const renumber = col !== "pos" && posLocked(NAR_LOCK);
    const posBefore = order.map((l) => l.pos);
    if (renumber) order.forEach((l, k) => (l.pos = pos[k]));
    Nar.dsort = next; Nar.dsortCol = col;
    if (!before.every((l, k) => l === L[slots[k]]) || order.some((l, k) => l.pos !== posBefore[k])) Nar.setDirty();
    Nar.render();
  },
  nextRowInput(k) {
    // next row as shown on screen (the list can be grouped by sklop)
    let tr = $(`#ngrid tr[data-i="${k}"]`);
    do { tr = tr && tr.nextElementSibling; } while (tr && tr.dataset.i === undefined);
    return tr ? $('input[data-f="drawing_no"]', tr) : null;
  },
  async setSklop(i, v, sel) {
    const l = Nar.lines[i];
    if (v.startsWith("__sug:")) {
      const k = Nar.skAdd(v.slice(6), Nar.n);      // the order is given: an existing one of that name is reused
      if (!k) { sel.value = l.sklop || ""; return; }
      v = k.id;
    } else if (v === "__new") {
      const name = (prompt("Ime novega sklopa (npr. TRANSPORTERJI, POGON, NAKLADALNIK):") || "").trim();
      if (!name) { sel.value = l.sklop || ""; return; }
      const k = Nar.skAdd(name);
      if (!k) { sel.value = l.sklop || ""; return; }
      v = k.id;
    }
    l.sklop = v;
    await Nar.skChanged();
    const again = $(`#ngrid select[data-sk="${i}"]`);
    if (again) again.focus({ preventScroll: true });   // the next sklop can be chosen with the keyboard right away
  },
  // order: which order (an import may add to an order that is not on screen); reuse = return an existing one of that name
  skAdd(name, order) {
    const o = order || Nar.n, sk = o.sklopi || (o.sklopi = []);
    const have = sk.find((x) => x.name.toUpperCase() === name.toUpperCase());
    if (have) { if (order) return have; toast(`Sklop »${name}« že obstaja.`, true); return null; }
    const PAL = ["#2b6cb0", "#c05621", "#2f855a", "#9b2c2c", "#6b46c1", "#b7791f", "#2c7a7b", "#b83280", "#4a5568", "#276749"];
    let i = sk.length + 1;
    while (sk.some((x) => x.id === "s" + i)) i++;
    const k = { id: "s" + i, name: name.toUpperCase(), color: PAL[sk.length % PAL.length] };
    sk.push(k);
    return k;
  },
  // a sklop is only a label: on a confirmed order it is saved right away (the kosovnice stay frozen)
  async skChanged() {
    if (Nar.frozen() && Nar.n.id) {
      const n = Nar.n, before = JSON.parse(JSON.stringify(n.sklopi)), lines = {};
      const lineBefore = Nar.lines.map((l) => l.sklop);
      Nar.lines.forEach((l) => { if (l.id) lines[l.id] = l.sklop || ""; });
      let r;
      try { r = await App.api("PUT", `/api/narocila/${n.id}/sklopi`, { sklopi: n.sklopi, lines }); }
      catch {
        n.sklopi = before;                  // not saved: show what the server has
        if (Nar.n === n) { Nar.lines.forEach((l, i) => (l.sklop = lineBefore[i])); Nar.render(); }
        return;
      }
      Object.assign(n, { sklopi: r.sklopi || [], history: r.history, updated: r.updated, author: r.author });
      toast("Sklopi shranjeni.");
      if (Nar.n !== n) return;              // another tab is on screen now
    } else Nar.setDirty();
    Nar.render();
  },

  // drawings of the chosen order lines: the print page finds the files in the order's RISBE folder
  printDrawings(lines, label) {
    const n = Nar.n, ls = (lines || []).filter((l) => String(l.drawing_no || "").trim());
    if (!ls.length) { toast("Izbrane postavke nimajo številk risb.", true); return; }
    if (!narNo(n)) { toast("Naročilo nima številke – po njej se najde mapa z risbami.", true); return; }
    const sk = (id) => ((Nar.skById(id) || {}).name || "");
    lsSet("kos_risbe", JSON.stringify({ id: n.id || null, number: narNo(n), label: label || "", customer: n.customer || "",
      drawings: ls.map((l) => ({ drawing_no: l.drawing_no, name: l.name || "", sklop: sk(l.sklop) })), at: Date.now() }));
    window.open("#/tisk/risbe", "_blank");
  },

  // folder covers for the ticked sklopi ("" = the whole order, "-" = drawings without a sklop): warn about what is missing first
  printMaps(sel) {
    const n = Nar.n, sk = n.sklopi || [];
    const L = Nar.lines.filter((l) => String(l.drawing_no || "").trim());
    const warn = [];
    if (!narNo(n)) warn.push("Naročilo nima <b>številke</b>.");
    if (!String(n.name || "").trim()) warn.push("Naročilo nima <b>naziva</b>.");
    if (!String(n.customer || "").trim()) warn.push("Naročilo nima <b>kupca</b>.");
    for (const id of sel) {
      const ls = id === "" ? L : L.filter((l) => (id === "-" ? !l.sklop : l.sklop === id));
      const name = id === "" ? "Naročilo" : id === "-" ? "Brez sklopa" : `Sklop <b>${esc((Nar.skById(id) || {}).name || "?")}</b>`;
      if (!ls.length) warn.push(`${name} nima dodeljenih risb.`);
    }
    const go = () => {
      lsSet("kos_mapa", JSON.stringify({ id: n.id || null, number: narNo(n), offer: isOffer(n), name: n.name || "", customer: n.customer || "", sklopi: sk,
        lines: L.map((l) => ({ drawing_no: l.drawing_no, sklop: l.sklop || "" })), sel: sel.filter((x) => x !== ""), at: Date.now() }));
      window.open("#/tisk/mapa/x", "_blank");
    };
    if (!warn.length) { go(); return; }
    modal(`<h2>Pred tiskanjem map</h2>
      <ul style="margin:6px 0 12px;padding-left:20px;line-height:1.7">${warn.map((w) => `<li>${w}</li>`).join("")}</ul>
      <p class="small muted" style="margin:0 0 12px">Ta polja na mapi ostanejo prazna. Lahko jih najprej izpolniš ali natisneš vseeno.</p>
      <div class="mactions"><button class="btn" data-close>Prekliči in izpolni</button><button class="btn primary" id="mw_go">Natisni vseeno</button></div>`,
    (box, close) => { $("#mw_go", box).onclick = () => { close(); go(); }; });
  },

  async renderSklopi(box) {
    const sk = Nar.n.sklopi, L = Nar.lines.filter((l) => l.drawing_no || l.artikel_id);
    const cnt = (id) => L.filter((l) => (l.sklop || "") === id);
    const kg = (ls) => ls.reduce((s, l) => s + (l.net || 0) * (l.qty || 0), 0);
    const none = cnt("");
    await Nar.loadSug();
    const free = Nar.frozen() && !Nar.n.id ? [] : Nar.skFree();
    const auto = L.filter((l) => !l.sklop && Nar.skSug.list.some((s) => Importer.skMatches(s, l))).length;
    box.innerHTML = `
      <p class="small muted" style="margin:0 0 10px">Sklop je oznaka za proizvodnjo (npr. transporterji, pogon, nakladalnik) – na kosovnice ne vpliva.
        Risbo dodeliš v stolpcu <b>Sklop</b> na levi ali tukaj po številki risbe. ${Nar.frozen() ? "Pri potrjenem naročilu se sklopi shranijo takoj." : "Shrani naročilo, ko končaš."}</p>
      <div style="display:flex;gap:6px;margin-bottom:${free.length ? 6 : 12}px"><input class="f" id="sk_new" placeholder="Nov sklop, npr. TRANSPORTERJI" style="flex:1" list="sk_sug">
        <button class="btn sm primary" id="sk_add">+ Dodaj sklop</button></div>
      <datalist id="sk_sug">${free.map((s) => `<option value="${esc(s.name)}">`).join("")}</datalist>
      ${free.length ? `<div class="sk-sug" style="display:flex;flex-wrap:wrap;gap:4px;align-items:center;margin-bottom:12px">
        <span class="small muted" title="Nastavitve → Profili podjetij${Nar.skSug.company ? ` · podjetje ${esc(Nar.skSug.company)}` : ""}">Predlagani${Nar.skSug.company ? ` (${esc(Nar.skSug.company)})` : ""}:</span>
        ${free.map((s) => { const n = L.filter((l) => !l.sklop && Importer.skMatches(s, l)).length;
          return `<button class="btn sm" data-sksug="${esc(s.name)}" title="${s.match.length ? `dodaj sklop in vanj postavke brez sklopa, ki ustrezajo: ${esc(s.match.join("; "))}` : "dodaj sklop"}">+ ${esc(s.name)}${n ? ` <span class="muted">(${n})</span>` : ""}</button>`; }).join("")}
        ${auto ? `<button class="btn sm primary" id="sk_auto" title="dodaj predlagane sklope, ki imajo postavke, in vanje postavke brez sklopa">Razporedi po predlogih (${auto})</button>` : ""}</div>` : ""}
      <div class="sk-printbar">
        <span class="small muted">${sk.length ? "Označi sklope in natisni naslovnice map (A3)." : "Naslovnica mape za celo naročilo (A3)."} Predloga: Nastavitve → Tiskanje.</span>
        <span style="flex:1"></span><button class="btn sm" id="sk_draw" title="natisni risbe izbranih sklopov (Inventor A4/A3)">Tiskaj risbe</button><button class="btn sm primary" id="sk_print" ${sk.length ? "" : "data-one"}>Tiskaj mapo</button></div>
      ${sk.length ? `<table class="t sktab">
        <tr><th style="width:22px"><input type="checkbox" id="sk_all" title="izberi vse za tiskanje map" aria-label="vse"></th><th></th><th>Sklop</th><th class="num">Risb</th><th class="num">Neto kg</th><th>Dodeli risbe po številki</th><th></th></tr>
        ${sk.map((k, i) => { const ls = cnt(k.id); return `<tr>
          <td><input type="checkbox" data-skm="${esc(k.id)}" ${Nar.mapSel.includes(k.id) ? "checked" : ""} title="natisni mapo tega sklopa" aria-label="izberi"></td>
          <td><input type="color" data-skc="${i}" value="${k.color || "#4a5568"}" title="barva" style="width:28px;height:24px;border:0;padding:0;background:none"></td>
          <td><input class="f" data-skn="${i}" value="${esc(k.name)}" style="width:100%;min-width:120px;padding:3px 6px"></td>
          <td class="num">${ls.length}</td><td class="num">${fmt(kg(ls), 1)}</td>
          <td style="white-space:nowrap"><input class="f mono" data-skp="${i}" placeholder="npr. 1561-03-*" style="width:130px;padding:3px 6px" title="* = karkoli · dodeli vse postavke, katerih številka risbe ustreza"> <button class="btn sm" data-ska="${i}">Dodeli</button></td>
          <td style="white-space:nowrap"><button class="rowx" data-sku="${i}" title="gor">↑</button><button class="rowx" data-skd="${i}" title="dol">↓</button><button class="rowx" data-skx="${i}" title="izbriši sklop">✕</button></td></tr>`; }).join("")}
        <tr><td>${none.length ? `<input type="checkbox" data-skm="-" ${Nar.mapSel.includes("-") ? "checked" : ""} title="mapa za risbe brez sklopa" aria-label="izberi">` : ""}</td><td></td><td class="muted">brez sklopa</td><td class="num">${none.length}</td><td class="num">${fmt(kg(none), 1)}</td><td colspan="2"></td></tr>
      </table>` : `<div class="empty-r"><b>Ni še sklopov</b>Dodaj prvi sklop zgoraj.</div>`}`;
    const add = () => { const v = $("#sk_new", box).value.trim(); if (!v) return; if (Nar.skAdd(v)) Nar.skChanged(); };
    // folder covers: tick the sklopi, TISKAJ
    const selSync = () => {
      const n = Nar.mapSel.length, b = $("#sk_print", box), all = $("#sk_all", box);
      const dr = $("#sk_draw", box);
      if (dr) { dr.disabled = sk.length && !n; dr.textContent = sk.length ? `Tiskaj risbe${n ? ` (${n})` : ""}` : "Tiskaj risbe"; }
      if (b && !sk.length) { b.disabled = false; b.textContent = "Tiskaj mapo"; }
      else if (b) { b.disabled = !n; b.textContent = `Tiskaj mape${n ? ` (${n})` : ""}`; }
      const ids = $$("[data-skm]", box).map((c) => c.dataset.skm);
      if (all) { const on = ids.filter((i) => Nar.mapSel.includes(i)).length; all.checked = !!on && on === ids.length; all.indeterminate = !!on && on < ids.length; }
    };
    $$("[data-skm]", box).forEach((c) => (c.onchange = () => {
      const id = c.dataset.skm;
      Nar.mapSel = Nar.mapSel.filter((x) => x !== id);
      if (c.checked) Nar.mapSel.push(id);
      selSync();
    }));
    if ($("#sk_all", box)) $("#sk_all", box).onchange = (e) => {
      $$("[data-skm]", box).forEach((c) => (c.checked = e.target.checked));
      Nar.mapSel = e.target.checked ? $$("[data-skm]", box).map((c) => c.dataset.skm) : [];
      selSync();
    };
    if ($("#sk_print", box)) $("#sk_print", box).onclick = () => Nar.printMaps(sk.length ? Nar.mapSel : [""]);
    if ($("#sk_draw", box)) $("#sk_draw", box).onclick = () => {
      const sel = sk.length ? Nar.mapSel : [""];
      const ls = Nar.lines.filter((l) => l.drawing_no && sel.some((id) => (id === "" ? true : id === "-" ? !l.sklop : l.sklop === id)));
      Nar.printDrawings(ls, sk.length ? sel.map((id) => (id === "-" ? "brez sklopa" : (Nar.skById(id) || {}).name)).filter(Boolean).join(", ") : "celo naročilo");
    };
    selSync();
    $("#sk_add", box).onclick = add;
    const sugDone = (r) => {
      toast(r.made.length || r.placed ? `${r.made.length ? `Dodan${r.made.length > 1 ? "i" : ""}: ${r.made.join(", ")}` : ""}${r.placed ? `${r.made.length ? " · " : ""}razporejenih ${nn(r.placed, "postavk")}` : ""}.` : "Ni postavk za predlagane sklope.");
      if (r.made.length || r.placed) Nar.skChanged();
    };
    $$("[data-sksug]", box).forEach((b) => (b.onclick = () => sugDone(Nar.skApplySug([b.dataset.sksug]))));
    if ($("#sk_auto", box)) $("#sk_auto", box).onclick = () => sugDone(Nar.skApplySug(null));
    $("#sk_new", box).onkeydown = (e) => { if (e.key === "Enter") add(); };
    $$("[data-skn]", box).forEach((inp) => (inp.onchange = () => {
      const v = inp.value.trim().toUpperCase(), k = sk[Number(inp.dataset.skn)];
      if (!v || sk.some((x) => x !== k && x.name.toUpperCase() === v)) { toast(v ? `Sklop »${v}« že obstaja.` : "Sklop mora imeti ime.", true); inp.value = k.name; return; }
      k.name = v; Nar.skChanged();
    }));
    $$("[data-skc]", box).forEach((inp) => (inp.onchange = () => { sk[Number(inp.dataset.skc)].color = inp.value; Nar.skChanged(); }));
    const mv = (i, d) => { if (i + d < 0 || i + d >= sk.length) return; const [k] = sk.splice(i, 1); sk.splice(i + d, 0, k); Nar.skChanged(); };
    $$("[data-sku]", box).forEach((b) => (b.onclick = () => mv(Number(b.dataset.sku), -1)));
    $$("[data-skd]", box).forEach((b) => (b.onclick = () => mv(Number(b.dataset.skd), 1)));
    $$("[data-skx]", box).forEach((b) => (b.onclick = async () => {
      const k = sk[Number(b.dataset.skx)], n = cnt(k.id).length;
      if (!(await ask(`Sklop ${k.name} bo izbrisan.${n ? `\n\nPostavke v tem sklopu (${n}) ostanejo brez sklopa.` : ""}`, { title: "Izbriši sklop?", ok: "Izbriši sklop", danger: true }))) return;
      Nar.lines.forEach((l) => { if (l.sklop === k.id) l.sklop = ""; });
      sk.splice(sk.indexOf(k), 1);
      if (Nar.skFilter === k.id) Nar.skFilter = "";
      Nar.pSel = Nar.pSel.filter((x) => x !== k.id);
      Nar.skChanged();
    }));
    $$("[data-ska]", box).forEach((b) => (b.onclick = () => {
      const i = Number(b.dataset.ska), k = sk[i], pat = $(`[data-skp="${i}"]`, box).value.trim();
      if (!pat) { toast("Vpiši vzorec številke risbe, npr. 1561-03-*", true); return; }
      const rx = new RegExp("^" + pat.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".") + "$", "i");
      const hit = L.filter((l) => rx.test(l.drawing_no || ""));
      if (!hit.length) { toast(`Nobena risba ne ustreza »${pat}«.`, true); return; }
      const moved = hit.filter((l) => l.sklop && l.sklop !== k.id).length;
      hit.forEach((l) => (l.sklop = k.id));
      toast(`${k.name}: dodeljenih ${hit.length} risb${moved ? ` (${moved} prej v drugem sklopu)` : ""}.`);
      Nar.skChanged();
    }));
  },

  rowHtml(l, i) {
    const fr = Nar.frozen();
    return `<tr data-i="${i}" class="${l.state === "nov" || l.state === "manjka" ? "bad" : l.state === "preveri" || l.changed_after ? "flag" : ""}">
      <td>${fr && Nar.isEmpty(l) ? "" : `<input type="checkbox" class="rowchk" data-chk="${i}" ${Nar.sel.has(l) ? "checked" : ""} tabindex="-1" aria-label="Izberi postavko">`}</td>
      <td class="stripe"><span style="background:${Nar.skColor(l) || (l.artikel_id ? "var(--navy-2)" : "transparent")}"></span></td>
      <td><input class="c" data-f="pos" value="${esc(l.pos)}" ${fr ? "disabled" : ""}></td>
      <td><input class="c nm mono" data-f="drawing_no" value="${esc(l.drawing_no)}" ${fr ? "disabled" : ""} placeholder="risba ali artikel"></td>
      <td><div style="display:flex;align-items:center"><input class="c" data-f="name" value="${esc(l.name)}" ${fr ? "disabled" : ""}>${fr || (i === Nar.lines.length - 1 && Nar.isEmpty(l)) ? "" : `<span class="grip" draggable="true" data-drag="${i}" title="Povleci gor ali dol (Alt+↑/↓) · ${posLocked(NAR_LOCK) ? "številke pozicij ostanejo na mestu" : "postavka gre skupaj s številko pozicije"}">${GRIP_SVG}</span>`}</div></td>
      <td>${Nar.skSelect(l, i)}</td>
      <td><input class="c mono" data-f="artikel_no" value="${esc(l.artikel_no || "")}" ${fr ? "disabled" : ""} maxlength="6"></td>
      <td><input class="c n" data-f="qty" value="${fmtIn(l.qty)}" ${fr ? "disabled" : ""}></td>
      <td style="white-space:nowrap">${Nar.stateHtml(l)} ${l.artikel_id ? `<a href="#/artikel/${l.artikel_id}" data-open="${l.artikel_id}" title="odpri in uredi kosovnico artikla" style="text-decoration:none">uredi →</a>` : ""}</td>
    </tr>`;
  },
  drawRows(focus) {
    Nar.ensureTail();
    Nar.sel = new Set(Nar.lines.filter((l) => Nar.sel && Nar.sel.has && Nar.sel.has(l)));
    const tb = $("#ngrid tbody");
    tb.innerHTML = Nar.rowsHtml() || `<tr><td colspan="9" class="muted" style="padding:20px">Ni postavk.</td></tr>`;
    $$("select[data-sk]", tb).forEach((sel) => (sel.onchange = () => Nar.setSklop(Number(sel.dataset.sk), sel.value, sel)));
    $$("input.c", tb).forEach((inp) => Nar.bindCell(inp));
    Nar.bindRowButtons(tb);
    if (!Nar.frozen()) bindRowDrag(tb, {
      from: (i) => { const L = Nar.lines, vis = Nar.shown();
        return Nar.sel.has(L[i]) && Nar.sel.size > 1 ? vis.filter((k) => Nar.sel.has(L[k])) : [i]; },
      drop: (f, t, below) => Nar.moveRows(f, t, below),
    });
    Nar.selChanged();
    Nar.totals();
    if (focus) { const el = $(`#ngrid tr[data-i="${focus[0]}"] input[data-f="${focus[1]}"]`); if (el) { el.focus(); el.select(); } }
  },
  bindRowButtons(tb) {
    $$("[data-open]", tb).forEach((a) => (a.onclick = async (e) => {
      // unsaved changes (e.g. an artikel number just typed) are saved first, so the artikel opens with them
      if (Nar.dirty && !Nar.frozen()) {
        e.preventDefault();
        const l = Nar.lines[Number(a.closest("tr").dataset.i)];
        const how = await ask(`${isOffer(Nar.n) ? "Ponudba" : "Naročilo"} ${narNo(Nar.n)} ima neshranjene spremembe.\n\n»Shrani in odpri« jih shrani (številka artikla, vpisana v naročilu, se prenese v artikel). »Odpri brez shranjevanja« jih pusti v zavihku naročila neshranjene.`,
          { title: "Shranim naročilo?", ok: "Shrani in odpri", alt: "Odpri brez shranjevanja" });
        if (!how) return;
        if (how === "alt") {
          if (!l.artikel_id) { toast("Ta postavka še nima artikla – najprej shrani naročilo.", true); return; }
          lsSet("kos_back", JSON.stringify({ hash: location.hash, number: narNo(Nar.n), frozen: Nar.frozen(),
            ids: Nar.lines.map((x) => x.artikel_id).filter(Boolean), at: Date.now() }));
          location.hash = `#/artikel/${l.artikel_id}`;
          return;
        }
        await Nar.save();
        if (Nar.dirty) return;   // not saved (the message says why)
        const id = (Nar.lines.find((x) => x === l || (x.pos === l.pos && x.drawing_no === l.drawing_no)) || {}).artikel_id || Number(a.dataset.open);
        lsSet("kos_back", JSON.stringify({ hash: "#/narocilo/" + Nar.n.id, number: narNo(Nar.n), frozen: Nar.frozen(),
          ids: Nar.lines.map((x) => x.artikel_id).filter(Boolean), at: Date.now() }));
        location.hash = `#/artikel/${id}`;
        return;
      }
      // remember where we came from: the artikel shows a way back (and what to do on a confirmed order)
      lsSet("kos_back", JSON.stringify({ hash: "#/narocilo/" + Nar.n.id, number: narNo(Nar.n), frozen: Nar.frozen(),
        ids: Nar.lines.map((x) => x.artikel_id).filter(Boolean), at: Date.now() }));
    }));
    $$("[data-refresh]", tb).forEach((b) => (b.onclick = () => Nar.refreshLine(Number(b.dataset.refresh))));
    $$("[data-chk]", tb).forEach((b) => (b.onchange = () => {
      const l = Nar.lines[Number(b.dataset.chk)];
      b.checked ? Nar.sel.add(l) : Nar.sel.delete(l);
      Nar.selChanged();
    }));
  },
  // ---- copy / paste of order lines (also into another order, in another tab)
  copyRows() {
    const rows = Nar.lines.filter((l) => Nar.sel.has(l) && !Nar.isEmpty(l));
    if (!rows.length) return;
    RowClip.put("narocilo", narNo(Nar.n) || "novega naročila", rows.map((l) => ({
      pos: l.pos, drawing_no: l.drawing_no, name: l.name, artikel_no: l.artikel_no, artikel_id: l.artikel_id, qty: l.qty,
      note: l.note, state: l.state === "potrjeno" ? "ok" : l.state, net: l.net, sklop_name: (Nar.skById(l.sklop) || {}).name || "" })));
    toast(`Kopirano: ${nn(rows.length, "postavk")} – v tem ali drugem naročilu klikni Prilepi.`);
  },
  pasteRows() {
    const clip = RowClip.get("narocilo");
    if (!clip || Nar.frozen()) return;
    const rows = RowClip.renumber(JSON.parse(JSON.stringify(clip.rows)), Nar.lines.map((l) => l.pos)).map((r) => {
      const k = r.sklop_name ? Nar.skAdd(r.sklop_name, Nar.n) : null;   // the same sklop by name; made if this order has none
      delete r.sklop_name;
      return Object.assign(Nar.empty(), r, { sklop: k ? k.id : "" });
    });
    Nar.ensureTail();
    const L = Nar.lines, at = L.length && Nar.isEmpty(L[L.length - 1]) ? L.length - 1 : L.length;
    L.splice(at, 0, ...rows);
    // a list filtered to one sklop would hide pasted rows of another sklop: show all
    const hidden = Nar.skFilter && rows.some((r) => (r.sklop || "-") !== Nar.skFilter);
    if (hidden) Nar.skFilter = "";
    Nar.setDirty();
    Nar.render();
    toast(`Prilepljeno: ${nn(rows.length, "postavk")} (poz. ${rows[0].pos}–${rows[rows.length - 1].pos})${hidden ? " – prikazani so vsi sklopi" : ""}.`);
  },
  selChanged() {
    const n = Nar.sel.size, del = $("#nl_del"), all = $("#nl_all");
    const cp = $("#nl_copy"), ps = $("#nl_paste"), clip = RowClip.get("narocilo");
    if (cp) { cp.disabled = !n; cp.textContent = `Kopiraj${n ? ` (${n})` : ""}`; }
    if (ps) { ps.disabled = !clip; ps.textContent = `Prilepi${clip ? ` (${clip.rows.length})` : ""}`;
      ps.title = clip ? `prilepi na konec ${nn(clip.rows.length, "postavk")} iz naročila ${clip.from}` : "najprej označi postavke in klikni Kopiraj (lahko v drugem naročilu)"; }
    if (del) { del.disabled = !n; del.textContent = `Izbriši postavke${n ? ` (${n})` : ""}`; }
    const pr = $("#nl_print");
    if (pr) { pr.disabled = !n; pr.textContent = `Tiskaj risbe${n ? ` (${n})` : ""}`; }
    const shown = $$("#ngrid [data-chk]").map((c) => Nar.lines[Number(c.dataset.chk)]).filter((l) => !Nar.isEmpty(l));
    const on = shown.filter((l) => Nar.sel.has(l)).length;
    if (all) { all.checked = !!on && on === shown.length; all.indeterminate = !!on && on < shown.length; }
  },
  delSelected() {
    if (!Nar.sel.size || Nar.frozen()) return;
    for (let i = Nar.lines.length - 1; i >= 0; i--) if (Nar.sel.has(Nar.lines[i])) Nar.lines.splice(i, 1);   // in place: an import may hold this array
    Nar.sel = new Set();
    Nar.setDirty();
    Nar.drawRows();
  },
  totals() {
    const real = Nar.lines.filter((l) => l.drawing_no || l.artikel_id);
    const net = real.reduce((s, l) => s + (l.net || 0) * (l.qty || 0), 0);
    const el = $("#n_tot");
    if (el) el.innerHTML = `${nn(real.length, "postavk")} · ${fmt(real.reduce((s, l) => s + (l.qty || 0), 0), 0)} kosov${net ? ` · neto <b>${fmt(net, 1)}</b> kg` : ""}`;
  },
  bindCell(inp) {
    const f = inp.dataset.f, i = () => Number(inp.closest("tr").dataset.i);
    inp.addEventListener("focus", () => { if (f !== "drawing_no") inp.select(); });
    if (f === "drawing_no") {
      acAttach(inp, {
        source: async (q) => {
          const r = await App.api("GET", "/api/artikli?limit=12&q=" + encodeURIComponent(q));
          const items = r.map((a) => ({ group: "Obstoječi artikli", a, html: `<span class="sw" style="background:var(--navy-2)"></span><span class="nm mono">${esc(a.drawing_no)}</span><span class="meta">${esc(a.drawing_name)}${a.artikel_no ? " · " + esc(a.artikel_no) : ""}</span><span class="um">${a.n_lines ? a.n_lines + " poz." : '<span class="badge bad">brez kosovnice</span>'}</span>` }));
          if (q.trim() && !r.some((a) => a.drawing_no.toUpperCase() === q.trim().toUpperCase()))
            items.push({ add: true, q, html: `+ Nov artikel <b class="mono">${esc(q.trim())}</b> (ustvari se ob shranjevanju, kosovnico vneseš kasneje)` });
          return items;
        },
        onPick: (it) => {
          const l = Nar.lines[i()];
          if (it.add) Object.assign(l, { drawing_no: it.q.trim(), artikel_id: null, state: "" });
          else Object.assign(l, { drawing_no: it.a.drawing_no, name: l.name || it.a.drawing_name, artikel_no: it.a.artikel_no || "", artikel_id: it.a.id,
            state: it.a.n_lines ? (it.a.n_flags ? "preveri" : "ok") : "nov" });
          if (!l.pos) l.pos = Nar.nextPos();
          inp.value = l.drawing_no;   // the old input may still fire "change" when it is replaced; keep it from undoing the pick
          Nar.setDirty();
          Nar.drawRows([i(), "qty"]);
        },
        onCancel: () => {
          const l = Nar.lines[i()], v = inp.value.trim();
          if (v && v !== l.drawing_no) { Object.assign(l, { drawing_no: v, artikel_id: null, state: "" }); if (!l.pos) l.pos = Nar.nextPos(); Nar.setDirty(); }
          else inp.value = l.drawing_no;
        },
      });
      inp.addEventListener("change", () => {
        const l = Nar.lines[i()];
        if (inp.value.trim() !== l.drawing_no) { Object.assign(l, { drawing_no: inp.value.trim(), artikel_id: null, state: "" }); if (!l.pos) l.pos = Nar.nextPos(); Nar.setDirty(); }
      });
      inp.addEventListener("input", () => Nar.growTail(i(), !!inp.value.trim()));
    } else {
      inp.addEventListener("input", () => {
        const l = Nar.lines[i()];
        if (f === "qty") l.qty = num(inp.value) ?? 0;
        else if (f === "artikel_no") { l.artikel_no = inp.value.replace(/\D/g, ""); if (!l.drawing_no) l.artikel_id = null; }
        else l[f] = inp.value;
        if (!Nar.isEmpty(l) && !l.pos && f !== "pos") { l.pos = Nar.nextPos(); const pe = $('input[data-f="pos"]', inp.closest("tr")); if (pe) pe.value = l.pos; }
        Nar.setDirty();
        Nar.totals();
        Nar.growTail(i());
      });
    }
    inp.addEventListener("keydown", (e) => {
      const order = ["pos", "drawing_no", "name", "artikel_no", "qty"];
      const k = i(), j = order.indexOf(f);
      if ((e.ctrlKey || e.metaKey) && e.key === "Delete") { e.preventDefault(); Nar.delSelected(); return; }   // only rows ticked with the checkbox
      if (e.altKey && !e.ctrlKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {   // move the line one place up / down
        e.preventDefault();
        const D = Nar.shown(), p = D.indexOf(k), n = D[p + (e.key === "ArrowUp" ? -1 : 1)];
        if (p < 0 || n == null) return;
        acClose();
        const l = Nar.lines[k], v = inp.value.trim();   // a drawing number typed but not chosen is kept (as when leaving the cell)
        if (f === "drawing_no" && v !== l.drawing_no) { Object.assign(l, { drawing_no: v, artikel_id: null, state: "" }); if (!l.pos) l.pos = Nar.nextPos(); Nar.setDirty(); }
        Nar.moveRows([k], n, e.key === "ArrowDown", f);
        return;
      }
      // Tab from the last cell goes to the next row, not over to the right panel
      if (e.key === "Tab" && !e.shiftKey && !e.ctrlKey && !e.altKey && f === "qty") {
        e.preventDefault();
        Nar.growTail(k);
        const el = Nar.nextRowInput(k);
        if (el) el.focus();
        return;
      }
      if (e.key !== "Enter" || (f === "drawing_no" && !$("#ac").hidden)) return;
      e.preventDefault();
      if (j < order.length - 1) { const el = $(`#ngrid tr[data-i="${k}"] input[data-f="${order[j + 1]}"]`); el.focus(); el.select(); return; }
      Nar.growTail(k);
      const el = Nar.nextRowInput(k);
      if (el) el.focus();
    });
  },
  addRow(at) { const l = Nar.empty(); l.pos = Nar.nextPos(); Nar.lines.splice(at, 0, l); Nar.setDirty(); Nar.drawRows([at, "drawing_no"]); },

  // ---------------------------------------------------------------- right
  async right() {
    const box = $("#nbody"), n = Nar.n;
    if (!box) return;
    if (Nar.tab === "uvoz") return Nar.renderImport(box);
    if (Nar.tab === "zgod") {
      box.innerHTML = `<ul style="margin:0;padding-left:18px;font-size:13px;color:var(--ink-2);display:flex;flex-direction:column;gap:3px">
        ${(n.history || []).map((h) => `<li>${esc((h.at || "").replace("T", " ").slice(0, 16))} · ${esc(h.who || "—")} · ${esc(h.text)}</li>`).join("") || "<li>—</li>"}</ul>`;
      return;
    }
    if (Nar.tab === "sklopi") return Nar.renderSklopi(box);
    if (Nar.dirty) { box.innerHTML = `<div class="empty-r"><b>Najprej shrani</b>Struktura in poraba se izračunata iz shranjenega naročila.</div>`; return; }
    box.innerHTML = `<div class="muted">Računam…</div>`;
    const skq = Nar.tab === "poraba" && Nar.pSel.length ? "&sk=" + Nar.pSel.join(",") : "";
    const r = await App.api("GET", `/api/narocila/${n.id}/report?n=${Nar.count}${skq}`);
    if (Nar.tab === "poraba") {
      box.innerHTML = porabaHtml(r, "Število kompletov", Nar.pSelHtml());
      bindPoraba(box, r, (c) => { Nar.count = c; Nar.right(); }, () => download(`/api/narocila/${n.id}/export.xlsx?n=${Nar.count}${skq}${exportQuery()}`),
        () => window.open(`#/tisk/narocilo/${n.id}/poraba/${Nar.count}${Nar.pSel.length ? "?sk=" + Nar.pSel.join(",") : ""}`, "_blank"));
      Nar.pSelBind(box);
      return;
    }
    // struktura
    const open = new Set(JSON.parse(lsGet("kos_struct_open", "[]")));
    box.innerHTML = `
      <div class="stats"><div class="stat"><div class="v">${fmt(r.net, 1)} kg</div><div class="l">neto</div></div>
        <div class="stat"><div class="v">${fmt(r.gross, 1)} kg</div><div class="l">bruto</div></div>
        <span class="small muted" style="margin-left:auto">${nn(r.tree.filter((t) => t.type === "sub").length, "artiklov")} · ${r.tree.filter((t) => t.type === "mat").length} materialnih pozicij</span></div>
      ${r.issues.length ? `<div class="issues"><b>Za preveriti (${r.issues.length})</b><ul>${r.issues.slice(0, 25).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
      <table class="t" id="stree" style="font-size:12px">
        <tr><th>Poz.</th><th>Artikel / material</th><th class="num">Kos</th><th class="num">Skupaj</th><th class="num">Neto kg</th></tr>
        ${r.tree.map((t, k) => {
          const pad = 8 + t.level * 16;
          if (t.type === "sub") return `<tr class="click" data-sub="${k}" data-lvl="${t.level}" style="background:${t.level ? "" : "var(--sub-bg)"}">
            <td class="mono">${esc(t.pos || "")}</td><td style="padding-left:${pad}px"><span class="tw">▸</span> <b class="mono">${esc(t.drawing_no)}</b> ${esc(t.name || "")}</td>
            <td class="num">${fmtIn(t.qty)}</td><td class="num">${fmtIn(t.total_qty)}</td><td class="num"><b>${fmt(t.net, 2)}</b></td></tr>`;
          return `<tr data-mat="${k}" data-lvl="${t.level}" class="${t.flag ? "flagrow" : ""}"><td class="mono muted">${esc(t.pos || "")}</td>
            <td style="padding-left:${pad + 14}px"><span style="display:inline-block;width:4px;height:12px;border-radius:2px;margin-right:5px;vertical-align:middle;background:${t.color || "transparent"}"></span>${esc(t.name)} ${t.flag ? '<span class="badge warn">preveri</span>' : ""}</td>
            <td class="num">${fmtIn(t.qty)}</td><td class="num">${fmtIn(t.total_qty)}</td><td class="num">${fmt(t.net, 2)}</td></tr>`;
        }).join("")}
      </table>`;
    const rows = $$("#stree tr[data-lvl]", box);
    const apply = () => {
      let hideBelow = Infinity;
      for (const tr of rows) {
        const lvl = Number(tr.dataset.lvl);
        if (lvl > hideBelow) { tr.hidden = true; continue; }
        hideBelow = Infinity;
        tr.hidden = false;
        if (tr.dataset.sub !== undefined) {
          const key = r.tree[tr.dataset.sub].drawing_no + "@" + lvl;
          const isOpen = open.has(key);
          $(".tw", tr).textContent = isOpen ? "▾" : "▸";
          if (!isOpen) hideBelow = lvl;
        }
      }
    };
    rows.filter((tr) => tr.dataset.sub !== undefined).forEach((tr) => (tr.onclick = (e) => {
      const t = r.tree[tr.dataset.sub];
      if (e.detail === 2) { location.hash = "#/artikel/" + t.artikel_id; return; }
      const key = t.drawing_no + "@" + t.level;
      open.has(key) ? open.delete(key) : open.add(key);
      lsSet("kos_struct_open", JSON.stringify([...open].slice(-300)));
      apply();
    }));
    apply();
  },

  // ---------------------------------------------------------------- laser DXF folder for the whole order
  // LASER/<SKLOP>/<PL 5>/1561-12-13_P1_3KOS.dxf → every drawing gets its areas, the sub-folder names become SKLOPI
  async prepParts(p) {
    const groups = new Map();
    p.parts.forEach((f, k) => {
      const segs = String(f.path || "").split("/").slice(0, -1);
      const last = segs[segs.length - 1] || "", tOK = folderThick(last) != null;
      let sk = tOK ? segs[segs.length - 2] : last;
      if (!sk || sk === segs[0] || segs.length < 2) sk = "";           // the dropped top folder (e.g. LASER) is not a sklop
      f.sklopName = sk;
      const key = f.name ? dkey(f.name.drawing_no) : "?";
      if (!groups.has(key)) groups.set(key, { key, dn: f.name ? f.name.drawing_no : "", files: [], sk: {} });
      const g = groups.get(key);
      g.files.push({ k, f });
      if (sk) g.sk[sk] = (g.sk[sk] || 0) + 1;
    });
    const L = Nar.lines;                       // this order's lines, even if another tab gets opened meanwhile
    let i = 0;
    for (const g of groups.values()) {
      i++;
      if (i % 10 === 0) toast(`Iščem artikle … ${i}/${groups.size}`);
      g.sklop = Object.keys(g.sk).sort((a, b) => g.sk[b] - g.sk[a])[0] || "";
      if (g.key === "?") { g.status = "bad"; continue; }
      const li = L.findIndex((l) => l.drawing_no && dkey(l.drawing_no) === g.key);
      let id = li >= 0 ? L[li].artikel_id : null;
      if (!id) {
        try { const r = await App.api("GET", "/api/artikli?limit=60&q=" + encodeURIComponent(g.dn), undefined, { quiet: true }); id = (r.find((a) => dkey(a.drawing_no) === g.key) || {}).id || null; }
        catch { id = null; }
      }
      g.lineIdx = li;
      if (id) {
        try { g.a = await App.api("GET", "/api/artikli/" + id, undefined, { quiet: true }); } catch { g.a = null; }
      }
      if (!g.a) g.a = { id: null, artikel_no: "", drawing_no: g.dn, drawing_name: "", lines: [], used_in_art: [], updated: null };
      g.lines = g.a.lines.map((l) => ({ ...l }));
      // a drawing already inside another artikel's kosovnica is a sub-assembly: it is not added to the order on its own
      g.sub = !!(g.a.id && li < 0 && (g.a.used_in_art || []).length);
      g.status = li >= 0 ? "order" : g.a.id ? (g.sub ? "sub" : "exists") : "new";
      g.on = true;
      // the mirrored part (…ZR) in this order is made from the same DXF files (their quantity covers both)
      const zi = L.findIndex((l) => l.drawing_no && mirrorBase(l.drawing_no) && dkey(mirrorBase(l.drawing_no)) === g.key);
      if (zi >= 0) {
        const zl = L[zi];
        let za = null, zid = zl.artikel_id || null;
        if (!zid) {
          try { const r = await App.api("GET", "/api/artikli?limit=60&q=" + encodeURIComponent(zl.drawing_no), undefined, { quiet: true }); zid = (r.find((a) => dkey(a.drawing_no) === dkey(zl.drawing_no)) || {}).id || null; }
          catch { zid = null; }
        }
        if (zid) { try { za = await App.api("GET", "/api/artikli/" + zid, undefined, { quiet: true }); } catch { za = null; } }
        if (!za) za = { id: null, artikel_no: "", drawing_no: zl.drawing_no, drawing_name: zl.name || "", lines: [], updated: null };
        if (li >= 0) g.zr = { dn: zl.drawing_no, a: za, lines: za.lines.map((l) => ({ ...l })), lineIdx: zi };
        else {
          // only the mirrored part is ordered: the files (named by the base drawing) are its kosovnica, quantity as it is
          Object.assign(g, { viaBase: g.dn, dn: zl.drawing_no, key: dkey(zl.drawing_no), a: za, lines: za.lines.map((l) => ({ ...l })),
            lineIdx: zi, status: "order", sub: false });
        }
      }
    }
    let all = [...groups.values()];
    // only the ZR part is ordered and it also has files of its own: the base files join its group (own positions win)
    for (const g of all.filter((x) => x.viaBase)) {
      const g2 = all.find((x) => x !== g && x.key === g.key);
      if (!g2) continue;
      const own = new Set(g2.files.filter(({ f }) => f.name).map(({ f }) => f.name.pos));
      g2.files = g2.files.concat(g.files.filter(({ f }) => f.name && !own.has(f.name.pos)));
      g2.viaBase = g.viaBase;
      all = all.filter((x) => x !== g);
    }
    p.groups = all.sort((a, b) => (a.sklop || "~").localeCompare(b.sklop || "~") || a.dn.localeCompare(b.dn));
  },
  async renderParts(box, p) {
    if (!p.groups) { box.innerHTML = `<div class="muted">Berem ${p.parts.length} DXF in iščem artikle …</div>`; await Nar.prepParts(p); if (Nar.imp !== p) return; }
    const o = p.opts || (p.opts = { ...partOpts(), qty: true, swap: false, dims: true, newPos: true, sklopi: true, addNew: true });   // not the choices remembered in an artikel
    if (o.zrSplit == null) o.zrSplit = true;
    // Mirrored parts (…ZR): a position without its own ZR file is cut from the base file, whose quantity covers both
    // (1602-01-08_P1_2KOS = 1 + 1) – each kosovnica gets half. A position with its own file (1602-01-08ZR_P3_1KOS,
    // e.g. asymmetric or engraved) is separate: the base file is for the base drawing only.
    const half = ({ k, f }) => ({ k, f: { ...f, name: { ...f.name, qty: f.name.qty != null ? f.name.qty / 2 : null }, zrOdd: f.name.qty != null && f.name.qty % 2 !== 0, zrMerged: true } });
    const byKey = new Map(p.groups.map((g) => [g.key, g]));
    p.groups.forEach((g) => { g.zrRows = null; g.merged = null; });
    p.zrMode = p.zrMode || {};       // per base file: "both" (÷2, both kosovnice) / "base" / "zr" – naming differs from person to person
    p.groups.forEach((g) => {
      if (g.key === "?" || !g.zr || !o.zrSplit) return;
      const g2 = byKey.get(dkey(g.zr.dn));
      const own = new Set(g2 ? g2.files.filter(({ f }) => f.name).map(({ f }) => f.name.pos) : []);
      g.zrDefault = (x) => (x.f.name && own.has(x.f.name.pos) ? "base" : "both");
      const mode = (x) => p.zrMode[x.k] || g.zrDefault(x);
      g.files2 = g.files.filter((x) => mode(x) !== "zr").map((x) => (x.f.name && mode(x) === "both" ? half(x) : x));
      const merged = g.files2.filter((x) => x.f.zrMerged).concat(g.files.filter((x) => mode(x) === "zr"));
      if (g2) g2.merged = { from: g.dn, files: merged };
      else g.zrMerged = merged;
    });
    p.groups.forEach((g) => {
      if (g.key === "?") return;
      g.rows = planPartFiles(g.zr && o.zrSplit && g.files2 ? g.files2 : g.files, g.lines, o, null);
      if (g.merged) g.rows = planPartFiles(g.files.concat(g.merged.files), g.lines, o, null);   // the ZR drawing's own files + the shared ones
      if (g.zr && o.zrSplit && !byKey.get(dkey(g.zr.dn))) g.zrRows = planPartFiles(g.zrMerged || [], g.zr.lines, o, null);
      g.rows.concat(g.zrRows || []).forEach((r) => { if (r.f.zrOdd) r.warn.push(`${r.f.name.qty * 2} kos ni deljivo z 2 (osnovna + ZR) – preveri`); });
    });
    const ok = (r) => r.geo && r.name && !r.error;
    const st = { order: '<span class="badge ok">v naročilu</span>', exists: '<span class="badge">obstaja · ni v naročilu</span>',
      sub: '<span class="badge navy" title="risba je že v kosovnici drugega artikla">podsestav</span>', new: '<span class="badge bad">nov artikel</span>' };
    const anySk = p.groups.some((g) => g.sklop), anyHoles = p.parts.some((f) => f.geo && f.geo.holes.length);
    const good = p.groups.filter((g) => g.key !== "?");
    const bad = p.groups.find((g) => g.key === "?");
    box.innerHTML = `
      <div style="display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;margin-bottom:8px">
        <span class="mono" style="font-weight:600">${esc(p.filename)}</span>
        <span class="small muted">${nn(good.length, "risb")} · ${p.parts.filter((f) => f.geo).length} kontur${anySk ? ` · ${new Set(good.map((g) => g.sklop).filter(Boolean)).size} sklopov` : ""}</span>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:6px 16px;margin-bottom:8px;font-size:13px">
        <label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="np_qty" ${o.qty ? "checked" : ""}> število kosov iz imen datotek</label>
        ${anySk ? `<label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="np_sk" ${o.sklopi ? "checked" : ""}> podmape → SKLOPI naročila</label>` : ""}
        <label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="np_add" ${o.addNew ? "checked" : ""}> risbe, ki jih ni v naročilu, dodaj (kos 1 – preveri)</label>
        <label style="display:flex;gap:6px;align-items:center">Debelina, kjer je mapa ne pove <input class="f num" id="np_t" value="${o.thick != null ? fmtIn(o.thick) : ""}" placeholder="mm" style="width:56px;padding:2px 6px"> mm</label>
        ${p.groups.some((g) => g.zr) ? `<label style="display:flex;gap:6px;align-items:center" title="npr. 1602-01-08_P1_2KOS v naročilu z 1602-01-08 in 1602-01-08ZR: vsaka kosovnica dobi 1 kos"><input type="checkbox" id="np_zr" ${o.zrSplit ? "checked" : ""}> zrcaljeni deli (ZR): ista DXF, količina razdeljena na osnovno risbo in ZR</label>` : ""}
        <label style="display:flex;gap:6px;align-items:center" title="npr. P14 in P20 → vrstice 1 … 20; manjkajoče imajo samo številko pozicije"><input type="checkbox" id="np_fill" ${o.fill !== false ? "checked" : ""}> prazne vrstice za manjkajoče pozicije</label>
        <label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="np_swap" ${o.swap ? "checked" : ""}> zamenjaj debelino v kosovnici po mapi</label>
        ${anyHoles ? `<label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="np_holes" ${o.holes ? "checked" : ""}> odštej luknje in okna (${fmtIn(holeRule().pct ?? 100)} %)</label>` : ""}
      </div>
      ${bad ? `<div class="issues">${bad.files.length} datotek nima imena v obliki RISBA_P1_3KOS – preskočene: ${bad.files.slice(0, 6).map(({ f }) => esc(f.filename)).join(", ")}${bad.files.length > 6 ? " …" : ""}</div>` : ""}
      <div style="border:1px solid var(--line-2);border-radius:8px;overflow:auto">
      <table class="t" style="font-size:12px">
        <tr><th style="width:18px"><input type="checkbox" id="np_all" checked aria-label="vse"></th><th>Risba</th><th>Sklop (mapa)</th><th class="num">DXF</th><th>Artikel</th><th>Opozorila</th></tr>
        ${good.map((g, gi) => {
          const rows = g.rows || [], nOk = rows.filter(ok).length, warn = rows.reduce((s, r) => s + r.warn.length + (r.error ? 1 : 0) + (r.action === "new" && !(r.sheet && r.sheet.t != null) ? 1 : 0) + ((r.geo && r.geo.warnings || []).some((w) => /spline \(/.test(w)) ? 1 : 0), 0);
          const det = rows.slice().sort((x, y) => (x.name ? x.name.n : 1e9) - (y.name ? y.name.n : 1e9) || String(x.name && x.name.x).localeCompare(String(y.name && y.name.x)));
          return `<tr><td><input type="checkbox" data-ng="${gi}" ${g.on && nOk ? "checked" : ""} ${nOk ? "" : "disabled"}></td>
            <td class="click" data-nx="${gi}" style="cursor:pointer"><span class="tw">${g.open ? "▾" : "▸"}</span> <b class="mono">${esc(g.dn)}</b> ${g.a && g.a.drawing_name ? `<span class="muted">${esc(g.a.drawing_name)}</span>` : ""}${g.viaBase ? `<div class="small muted" style="margin-left:18px">zrcaljeno · iz datotek ${esc(g.viaBase)}</div>` : ""}${g.merged && g.merged.files.length ? `<div class="small muted" style="margin-left:18px">+ ${g.merged.files.length} pozicij iz datotek ${esc(g.merged.from)}</div>` : ""}${g.zr ? `<div class="small" style="margin-left:18px">${o.zrSplit ? `+ <b class="mono">${esc(g.zr.dn)}</b> <span class="muted">zrcaljeno · razdelitev v podrobnostih</span>` : `<span class="muted">${esc(g.zr.dn)} ni vpisan</span>`}</div>` : ""}</td>
            <td>${g.sklop ? esc(g.sklop) : '<span class="muted">—</span>'}</td><td class="num">${nOk}${nOk < rows.length ? `/${rows.length}` : ""}</td>
            <td>${st[g.status] || ""}</td><td>${warn ? `<span class="badge warn">${warn}</span>` : '<span class="badge ok">✓</span>'}</td></tr>
            <tr ${g.open ? "" : "hidden"} data-nd="${gi}"><td></td><td colspan="5" style="background:var(--head);padding:4px 8px">
              ${g.zr && o.zrSplit && g.zrDefault ? `<div class="small" style="margin:2px 0 6px">Datoteke ${esc(g.dn)} → <b>${esc(g.dn)}</b> / <b>${esc(g.zr.dn)}</b>:
                ${g.files.filter(({ f }) => f.name).sort((a, b) => a.f.name.n - b.f.name.n || a.f.name.x.localeCompare(b.f.name.x)).map((x) => `<span style="display:inline-flex;gap:4px;align-items:center;margin:2px 10px 2px 0">
                  <b class="mono">${esc(x.f.name.pos)}</b>${x.f.name.qty != null ? ` ${x.f.name.qty}×` : ""}
                  <select class="f" data-zm="${x.k}" style="padding:0 4px;font-size:11px">${[["both", "÷2 obema"], ["base", "samo " + g.dn], ["zr", "samo " + g.zr.dn]]
                    .map(([v, l]) => `<option value="${v}" ${(p.zrMode[x.k] || g.zrDefault(x)) === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></span>`).join("")}</div>` : ""}
              <table class="t" style="font-size:11px;margin:0">${det.map((r) => `<tr><td class="mono" style="width:34px"><b>${r.name ? esc(r.name.pos) : "?"}</b></td><td class="num" style="width:34px">${r.name && r.name.qty != null ? r.name.qty + "×" : ""}</td>
                <td class="num" style="width:50px;white-space:nowrap">${r.sheet && r.sheet.t != null ? fmtIn(r.sheet.t) + " mm" : ""}</td><td class="num" style="width:70px;white-space:nowrap">${r.geo ? fmt(partValues(r, o).area / 1e6, 4) + " m²" : ""}</td>
                <td>${partActionHtml(r, g.lines)}${r.warn.concat((r.geo && r.geo.warnings || []).filter((w) => /spline \(/.test(w))).map((w) => ` <span class="badge warn" style="white-space:normal;display:inline-block">${esc(w)}</span>`).join("")}</td></tr>`).join("")}</table></td></tr>`;
        }).join("")}
      </table></div>
      <div style="display:flex;gap:8px;align-items:center;margin-top:10px">
        <span class="small muted">Klikni risbo za podrobnosti. Kosovnice se shranijo takoj; cevi, profile ipd. dodaš kasneje ročno.</span>
        <span style="flex:1"></span><button class="btn sm" id="np_drop">Zavrzi</button><button class="btn primary sm" id="np_ok">Vpiši v kosovnice</button>
      </div>`;
    const rerender = () => Nar.renderParts(box, p);
    $$("[data-nx]", box).forEach((td) => (td.onclick = () => {
      const g = good[Number(td.dataset.nx)]; g.open = !g.open;
      $(`[data-nd="${td.dataset.nx}"]`, box).hidden = !g.open; $(".tw", td).textContent = g.open ? "▾" : "▸";
    }));
    $("#np_all", box).onchange = (e) => $$("[data-ng]:not(:disabled)", box).forEach((c) => (c.checked = e.target.checked));
    $$("[data-ng]", box).forEach((c) => (c.onchange = () => { good[Number(c.dataset.ng)].on = c.checked; }));
    $("#np_qty", box).onchange = (e) => { o.qty = e.target.checked; };
    if ($("#np_sk", box)) $("#np_sk", box).onchange = (e) => { o.sklopi = e.target.checked; };
    $("#np_add", box).onchange = (e) => { o.addNew = e.target.checked; };
    $("#np_fill", box).onchange = (e) => { o.fill = e.target.checked; };
    $("#np_t", box).onchange = (e) => { o.thick = num(e.target.value); rerender(); };
    $("#np_swap", box).onchange = (e) => { o.swap = e.target.checked; rerender(); };
    if ($("#np_holes", box)) $("#np_holes", box).onchange = (e) => { o.holes = e.target.checked; rerender(); };
    if ($("#np_zr", box)) $("#np_zr", box).onchange = (e) => { o.zrSplit = e.target.checked; rerender(); };
    $$("[data-zm]", box).forEach((sel) => (sel.onchange = () => { p.zrMode[sel.dataset.zm] = sel.value; rerender(); }));
    $("#np_drop", box).onclick = () => { Nar.imp = null; Nar.render(); };
    $("#np_ok", box).onclick = async () => {
      if (Nar.frozen()) { toast("Naročilo je potrjeno – za uvoz ga najprej odkleni.", true); return; }
      const todo = good.filter((g) => g.on && (g.rows || []).some(ok));
      if (!todo.length) { toast("Nič izbranega.", true); return; }
      const n = Nar.n, L = Nar.lines;           // the order this import belongs to (the user may switch tabs meanwhile)
      $("#np_ok", box).disabled = true;
      const found = {}, done = [], failed = [];
      for (const [i, g] of todo.entries()) {
        toast(`Vpisujem ${i + 1}/${todo.length}: ${g.dn}`);
        const sel = g.rows.filter(ok);
        await applyPartRows(sel, g.lines, o, found);
        const a = g.a, body = artikelBody({ artikel_no: a.artikel_no, drawing_no: a.drawing_no || g.dn, drawing_name: a.drawing_name, updated: a.updated }, g.lines);
        try {
          const saved = await App.api(a.id ? "PUT" : "POST", a.id ? `/api/artikli/${a.id}` : "/api/artikli", body, { quiet: true });
          g.saved = saved;
          done.push(g);
        } catch (e) { failed.push(`${g.dn}: ${e.message}`); }
        if (g.zrRows && g.saved) {
          await applyPartRows(g.zrRows.filter(ok), g.zr.lines, o, found);
          const z = g.zr.a, zb = artikelBody({ artikel_no: z.artikel_no, drawing_no: z.drawing_no || g.zr.dn, drawing_name: z.drawing_name || g.saved.drawing_name || "", updated: z.updated }, g.zr.lines);
          try { await App.api(z.id ? "PUT" : "POST", z.id ? `/api/artikli/${z.id}` : "/api/artikli", zb, { quiet: true }); }
          catch (e) { failed.push(`${g.zr.dn}: ${e.message}`); }
        }
      }
      // the order: new drawings as lines, sub-folders as SKLOPI
      let changed = false;
      const nextPos = () => { const ns = L.map((l) => parseInt(l.pos, 10)).filter((x) => !isNaN(x)); return String(ns.length ? Math.max(...ns) + 1 : 1); };
      for (const g of done) {
        let li = L.findIndex((l) => l.drawing_no && dkey(l.drawing_no) === g.key);
        if (li < 0 && o.addNew && !g.sub) {
          const tail = L.length && Nar.isEmpty(L[L.length - 1]) ? L.length - 1 : L.length;
          L.splice(tail, 0, { pos: nextPos(), drawing_no: g.saved.drawing_no, name: g.saved.drawing_name || "", artikel_no: g.saved.artikel_no || "",
            artikel_id: g.saved.id, qty: 1, note: "", state: "", sklop: "" });
          li = tail;
          changed = true;
        }
        if (li >= 0 && o.sklopi && g.sklop && !L[li].sklop) {
          const k = Nar.skAdd(g.sklop.toUpperCase(), n);
          if (k) { L[li].sklop = k.id; changed = true; }
        }
        const zl = g.zr && g.zrRows ? L.find((l) => l.drawing_no && dkey(l.drawing_no) === dkey(g.zr.dn)) : null;
        if (zl && o.sklopi && g.sklop && !zl.sklop) {          // the mirrored part goes into the same sklop
          const k = Nar.skAdd(g.sklop.toUpperCase(), n);
          if (k) { zl.sklop = k.id; changed = true; }
        }
      }
      if (Nar.n !== n) {
        // another tab is on screen now: the changes go into this order's put-aside state; it saves when opened
        const d = Docs.list.find((x) => x.state && x.state.n === n);
        if (d && changed) { Object.assign(d.state, { dirty: true, imp: null }); d.dirty = true; Docs.render(); }
        toast(`DXF: posodobljenih ${done.length} kosovnic${failed.length ? ` · ${failed.length} napak` : ""}${changed ? ` – naročilo ${narNo(n)} ima nove postavke/sklope, odpri ga in shrani` : ""}.`, !!failed.length);
        return;
      }
      Nar.imp = null;
      if (failed.length) toast(`Shranjenih ${done.length} kosovnic · ${failed.length} napak: ${failed.slice(0, 3).join(" · ")}`, true);
      else toast(`DXF: posodobljenih ${done.length} kosovnic.`);
      if (changed || Nar.dirty) {
        Nar.setDirty();
        if (narNo(Nar.n)) await Nar.save();
        else { Nar.render(); toast("Vpiši številko naročila in shrani – nove postavke in sklopi še niso shranjeni.", true); }
      } else if (Nar.n.id) Nar.open(Nar.n.id);     // reload: the lines' state (nov → ✓) changed
      else Nar.render();
    };
  },

  // ---------------------------------------------------------------- import
  renderImport(box) {
    const p = Nar.imp;
    if (!p) {
      box.innerHTML = `<div class="empty-r"><b>Ni odprtega uvoza</b>Klikni <strong>Uvoz ▾</strong> in spusti seznam postavk (PDF, preglednica) ali staro KOSOVNICO cele naprave.</div>`;
      return;
    }
    if (p.kind === "legacy_order") return Nar.renderLegacy(box, p);
    if (p.kind === "parts") return Nar.renderParts(box, p);
    if (p.kind === "legacy") { box.innerHTML = `<div class="issues">To je kosovnica ene risbe – uvozi jo v ARTIKEL.</div>`; return; }
    const lines = p.lines.filter((l) => l.drawing_no || l.artikel_no);
    const notes = lines.some((l) => l.note);
    // the order already has lines (e.g. the offer it came from): compare the customer's list with them, so what is
    // already there is not added twice and a changed quantity or a dropped drawing is seen
    const dk = (v) => String(v || "").toUpperCase().replace(/[\s\-_]+/g, "");
    const have = Nar.lines.filter((x) => x.drawing_no || x.artikel_id);
    const same = (l) => have.find((x) => (l.artikel && x.artikel_id === l.artikel.id) || (l.drawing_no && dk(x.drawing_no) === dk(l.drawing_no))
      || (l.artikel_no && x.artikel_no && x.artikel_no === l.artikel_no));
    const cmp = have.length ? lines.map(same) : lines.map(() => null);
    const qDiff = lines.map((l, k) => cmp[k] && Math.abs((Number(cmp[k].qty) || 0) - (Number(l.qty) || 0)) > 1e-9);
    const nDiff = qDiff.filter(Boolean).length, nSame = cmp.filter(Boolean).length;
    const dropped = have.length ? have.filter((x) => !cmp.includes(x)) : [];
    if (p.note_sklop && Nar.impNoteSkFor !== p.token) { Nar.impNoteSk = true; Nar.impNoteSkFor = p.token; }   // the company's profile says: sklopi
    // suggested sklopi of the company the import found (else of the order's customer) – fetched once per import
    if (Nar.impSugFor !== p.token) {
      Nar.impSugFor = p.token; Nar.impSug = [];
      const q = p.company && p.company.id ? "company=" + p.company.id : "customer=" + encodeURIComponent(Nar.n.customer || "");
      App.api("GET", "/api/sklopi/predlogi?" + q, undefined, { quiet: true }).then((r) => {
        if (Nar.imp !== p || !(r.sklopi || []).length) return;
        Nar.impSug = r.sklopi; Nar.renderImport(box);
      }).catch(() => {});
    }
    const sugHits = (Nar.impSug || []).length ? p.lines.filter((l) => (l.drawing_no || l.artikel_no) && Nar.impSug.some((s) => Importer.skMatches(s, l))).length : 0;
    // what the customer's order says about the order itself: offered for the order's fields (empty ones ticked)
    const o = p.order || {}, n = Nar.n;
    const fmtD = (d) => (d ? d.split("-").reverse().map((x, i) => (i < 2 ? String(Number(x)) : x)).join(". ") : "");
    const head = [["customer_ref", "Naročilo kupca", o.ref, o.ref], ["due_date", "Rok dobave", o.due_date, fmtD(o.due_date)], ["customer", "Kupec", o.customer, o.customer]]
      .filter(([k, , v]) => v && String(n[k] || "") !== v);
    const headHtml = head.length && !Nar.frozen() ? `<div class="issues" style="background:var(--bg2,#f4f6fa);border-color:var(--line,#d8dde6)">
        <b>Iz naročilnice:</b> ${head.map(([k, lab, v, show]) => `<label style="margin-right:14px;white-space:nowrap"><input type="checkbox" data-oh="${k}" ${n[k] ? "" : "checked"}> ${lab}: <b>${esc(show)}</b>${n[k] ? ` <span class="muted small">(zdaj ${esc(k === "due_date" ? fmtD(n[k]) : n[k])})</span>` : ""}</label>`).join("")}
        ${o.dates_note ? `<div class="small muted">${esc(o.dates_note)}</div>` : ""}</div>` : "";
    box.innerHTML = `
      <div style="margin-bottom:8px"><span class="mono" style="font-weight:600">${esc(p.filename)}</span> <span class="small muted">· ${nn(lines.length, "postavk")}</span> ${Importer.waysHtml(p)}</div>
      ${(p.warnings || []).length ? `<div class="issues">${p.warnings.map(esc).join("<br>")}</div>` : ""}
      ${headHtml}
      ${have.length ? `<div class="issues" style="background:var(--bg2,#f4f6fa);border-color:var(--line,#d8dde6)">
        <b>Primerjava s postavkami ${isOffer(Nar.n) || Nar.n.offer_no ? "ponudbe" : "naročila"}:</b> ${nSame} že vpisanih${nDiff ? `, od tega <b>${nDiff} z drugo količino</b>` : ""} · ${lines.length - nSame} novih${dropped.length ? ` · <b>${dropped.length} ni na seznamu</b>: <span class="mono">${dropped.slice(0, 12).map((x) => esc(x.drawing_no)).join(", ")}${dropped.length > 12 ? " …" : ""}</span>` : ""}
        ${nDiff ? `<label style="display:flex;gap:6px;align-items:center;font-size:13px;margin-top:4px"><input type="checkbox" id="ni_qty" checked> popravi količine po seznamu (${nDiff})</label>` : ""}
        <div class="small muted">Že vpisane postavke se ne dodajo še enkrat.${dropped.length ? " Postavk, ki jih ni na seznamu, uvoz ne briše – preveri jih sam." : ""}</div></div>` : ""}
      ${Importer.mappingHtml(p)}
      ${notes ? `<label style="display:flex;gap:6px;align-items:center;font-size:13px;margin:0 0 8px" title="npr. »B10x10S - Obloge« pod nazivom postavke"><input type="checkbox" id="ni_sk" ${Nar.impNoteSk ? "checked" : ""}> opombe uporabi kot SKLOPE (postavke z isto opombo v isti sklop)</label>` : ""}
      ${sugHits ? `<label style="display:flex;gap:6px;align-items:center;font-size:13px;margin:0 0 8px" title="Nastavitve → Profili podjetij: predlagani sklopi z vzorci"><input type="checkbox" id="ni_sug" ${Nar.impSugOff ? "" : "checked"}> razporedi po predlaganih sklopih (${nn(sugHits, "postavk")} ustreza)</label>` : ""}
      <table class="t" style="font-size:12px">
        <tr><th><input type="checkbox" id="ni_all" checked aria-label="vse"></th><th>Poz.</th><th>Risba / artikel</th><th>Naziv</th><th class="num">Kos</th>${notes ? "<th>Opomba</th>" : ""}<th>Povezava</th></tr>
        ${lines.map((l, k) => `<tr><td><input type="checkbox" data-inc="${k}" ${cmp[k] && !qDiff[k] ? "" : "checked"}></td><td>${esc(l.pos)}</td>
          <td class="mono">${esc(l.drawing_no || "")}${l.artikel_no ? ` <span class="muted">${esc(l.artikel_no)}</span>` : ""}</td><td>${esc(l.name || "")}</td>
          <td class="num">${fmtIn(l.qty)}${(l.warn || []).map((w) => `<div><span class="badge warn" style="white-space:normal">${esc(w)}</span></div>`).join("")}</td>${notes ? `<td class="small muted">${esc(l.note || "")}</td>` : ""}<td>${cmp[k] ? (qDiff[k] ? `<span class="badge warn" title="v naročilu ${fmtIn(cmp[k].qty)} kos">vpisano · ${fmtIn(cmp[k].qty)} → ${fmtIn(l.qty)}</span>` : '<span class="badge ok">že vpisano</span>')
          : l.artikel ? '<span class="badge ok">obstaja</span>' : '<span class="badge bad">nov</span>'}</td></tr>`).join("")}
      </table>
      <div style="display:flex;gap:8px;align-items:center;margin-top:10px">
        <span class="small muted">obstoječi: ${lines.filter((l) => l.artikel).length} · novi artikli: ${lines.filter((l) => !l.artikel).length}</span>
        <span style="flex:1"></span><button class="btn sm" id="ni_drop">Zavrzi</button><button class="btn primary sm" id="ni_ok">Dodaj postavke</button>
      </div>`;
    Importer.bindMapping(box, p, "narocilo", (np) => { Nar.imp = np; Nar.renderImport(box); });
    $("#ni_all", box).onchange = (e) => $$("[data-inc]", box).forEach((c) => (c.checked = e.target.checked));
    if ($("#ni_sk", box)) $("#ni_sk", box).onchange = (e) => { Nar.impNoteSk = e.target.checked; };
    if ($("#ni_sug", box)) $("#ni_sug", box).onchange = (e) => { Nar.impSugOff = !e.target.checked; };
    $("#ni_drop", box).onclick = () => { Nar.imp = null; Nar.render(); };
    $("#ni_ok", box).onclick = () => {
      const picked = $$("[data-inc]", box).filter((c) => c.checked).map((c) => Number(c.dataset.inc));
      // already in the order: only its quantity is corrected (when asked), no second line
      const fixQty = !!($("#ni_qty", box) && $("#ni_qty", box).checked);
      let fixed = 0;
      picked.filter((k) => cmp[k]).forEach((k) => { if (qDiff[k] && fixQty) { cmp[k].qty = lines[k].qty; fixed++; } });
      const inc = picked.filter((k) => !cmp[k]).map((k) => lines[k]);
      const add = inc.map((l) => ({ ...Nar.empty(), pos: l.pos || "", drawing_no: l.artikel ? l.artikel.drawing_no : l.drawing_no || "",
        name: l.name || (l.artikel ? l.artikel.drawing_name : ""), artikel_no: l.artikel_no || "", artikel_id: l.artikel ? l.artikel.id : null, qty: l.qty || 1,
        note: String(l.note || "").slice(0, 500) }));
      if (notes && Nar.impNoteSk) add.forEach((l) => { const t = l.note.trim(); if (t) { const k = Nar.skAdd(t.slice(0, 60), Nar.n); if (k) l.sklop = k.id; } });
      const sg = sugHits && $("#ni_sug", box) && $("#ni_sug", box).checked ? Nar.skApplySug(null, add, Nar.n, Nar.impSug) : null;
      const filled = [];
      $$("[data-oh]", box).filter((c) => c.checked).forEach((c) => {
        const h = head.find(([k]) => k === c.dataset.oh);
        if (h) { Nar.n[h[0]] = h[2]; filled.push(h[1].toLowerCase()); }
      });
      Nar.lines = Nar.lines.filter((l) => l.drawing_no || l.artikel_id).concat(add);
      Importer.saveProfile(p);
      Nar.imp = null; Nar.tab = "uvoz";
      Nar.setDirty();
      Nar.render();
      toast(`Dodanih ${add.length} postavk${fixed ? ` · popravljenih količin: ${fixed}` : ""}${sg && sg.placed ? ` · v predlagane sklope: ${sg.placed}` : ""}${filled.length ? ` · vpisano: ${filled.join(", ")}` : ""} – shrani, da se povežejo.`);
    };
  },
  renderLegacy(box, p) {
    // drawings already typed into this order (saved or not) get the kosovnica from the file, no second line
    const dk = (s) => String(s || "").toUpperCase().replace(/[\s\-_]+/g, "");
    const typed = new Set(Nar.lines.filter((l) => l.drawing_no).map((l) => dk(l.drawing_no)));
    const inOrder = (d) => typed.has(dk(d.drawing_no)) || Nar.lines.some((l) => l.artikel_id && l.artikel_id === d.exists_id);
    const fills = (d) => (d.exists_id && d.exists_empty) || (!d.exists_id && inOrder(d));
    const nFill = p.drawings.filter(fills).length, nNew = p.drawings.filter((d) => !d.exists_id && !fills(d)).length;
    const over = Nar.impOpts && Nar.impOpts.link_existing === false, nFull = p.drawings.length - nNew - nFill;
    const io = (d) => (inOrder(d) ? " · v naročilu" : "");
    const badge = (d) => fills(d) ? `<span class="badge ok" title="Risba je vpisana brez kosovnice – kosovnica iz datoteke se vpiše vanjo, artikel ostane isti.">dopolni${io(d)}</span>`
      : !d.exists_id ? '<span class="badge bad">nov</span>'
      : `<span class="badge ${over ? "warn" : "ok"}" title="${over ? "Kosovnica artikla se zamenja s tisto iz datoteke." : "Artikel že ima kosovnico – samo se poveže, kosovnica ostane."}">${over ? "prepiše" : "obstaja"}${io(d)}</span>`;
    const what = [nNew ? `ustvari ${nNew} novih artiklov s kosovnicami` : "", nFill ? `vpiše kosovnico v ${nFill} že vpisanih risb brez kosovnice` : "",
      nFull ? (over ? `prepiše kosovnico ${nFull} obstoječih artiklov` : `${nFull} obstoječih artiklov s kosovnico samo poveže`) : ""].filter(Boolean).join(", ");
    box.innerHTML = `
      <div style="margin-bottom:8px"><span class="mono" style="font-weight:600">${esc(p.filename)}</span>
        <span class="small muted">· stara KOSOVNICA ${esc(p.machine_name || "")} · ${nn(p.drawings.length, "risb")}</span></div>
      ${(p.warnings || []).length ? `<div class="issues">${p.warnings.map(esc).join("<br>")}</div>` : ""}
      <table class="t" style="font-size:12px">
        <tr><th>Risba</th><th>Naziv</th><th class="num">Kos</th><th class="num">Poz.</th><th></th></tr>
        ${p.machine_lines.length ? `<tr><td class="mono">${esc(narNo(Nar.n) || "…")}-SKUPNO</td><td>pozicije brez risbe</td><td class="num">1</td><td class="num">${p.machine_lines.length}</td><td><span class="badge bad">nov</span></td></tr>` : ""}
        ${p.drawings.map((d) => {
          const bad = d.lines.filter((l) => l.status !== "ok").length;
          return `<tr><td class="mono">${esc(d.drawing_no)}</td><td>${esc(d.name)}</td><td class="num">${fmtIn(d.qty)}</td><td class="num">${d.lines.length}${bad ? ` <span class="badge warn">${bad}</span>` : ""}</td>
          <td>${badge(d)}</td></tr>`; }).join("")}
      </table>
      <p class="small muted">Uvoz ${esc(what)}. Risbe, ki so že v naročilu, ostanejo s svojo količino; ostale se dodajo. Postavke z oranžno oznako preveri v artiklu.</p>
      <div style="display:flex;gap:8px;justify-content:flex-end">
        <button class="btn sm" id="ni_drop">Zavrzi</button><button class="btn primary sm" id="ni_ok">Ustvari artikle in ${Nar.n.id ? "dodaj v naročilo" : "naročilo"}</button>
      </div>`;
    $("#ni_drop", box).onclick = () => { Nar.imp = null; Nar.render(); };
    $("#ni_ok", box).onclick = async () => {
      if (!narNo(Nar.n)) { toast("Najprej vpiši številko naročila (ali ponudbe).", true); $("#n_num").focus(); return; }
      if (Nar.dirty || !Nar.n.id && Nar.lines.some((l) => l.drawing_no || l.artikel_no)) {
        // the list typed so far is saved first (its drawing numbers become artikli), then the file fills them
        await Nar.save();
        if (Nar.dirty || !Nar.n.id) return;
      }
      const r = await App.api("POST", "/api/import/legacy-order", { preview: p, number: String(Nar.n.number || "").trim(), offer_no: String(Nar.n.offer_no || "").trim(), name: Nar.n.name, customer: Nar.n.customer, due_date: Nar.n.due_date || "",
        narocilo_id: Nar.n.id, existing: Nar.impOpts && Nar.impOpts.link_existing === false ? "overwrite" : "link" });
      Nar.dirty = false;
      Nar.imp = null;
      toast([`Uvoženo · novih artiklov: ${r.created.length}`, (r.filled || []).length ? `dopolnjenih: ${r.filled.length}` : "",
        (r.linked || []).length ? `samo povezanih: ${r.linked.length}` : ""].filter(Boolean).join(" · ")
        + ((r.notes || []).length ? "\n" + r.notes.join("\n") : ""), false, (r.notes || []).length ? 9000 : 0);
      if (Nar.n.id === r.id) Nar.open(r.id);
      else { if (!Nar.n.id) Docs.rekey("narocilo", location.hash.split("/")[2], r.id); location.hash = "#/narocilo/" + r.id; }
      App.refreshMeta();
    };
  },

  // ---------------------------------------------------------------- actions
  async save() {
    const n = Nar.n;
    if (Nar.frozen() || Nar.saving) return;
    if (!narNo(n)) { toast(n.newOffer ? "Vpiši številko ponudbe." : "Vpiši številko naročila (ali številko ponudbe, če je to ponudba).", true); $(n.newOffer ? "#n_offer" : "#n_num").focus(); return; }
    // an order that came from an offer: its offer number links it to the offer's GNEZDO project – changing it is asked
    const k = (v) => String(v || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (n.id && String(n.number || "").trim() && Nar.savedOffer && k(Nar.savedOffer) !== k(n.offer_no)) {
      const to = String(n.offer_no || "").trim();
      if (!(await ask(`Številka ponudbe ${Nar.savedOffer} povezuje to naročilo z GNEZDO projektom te ponudbe.\n\n`
        + `Če jo ${to ? `spremeniš v ${to}` : "pobrišeš"}, KOS, SOVA in DETEL delov iz projekta ${Nar.savedOffer} ne bodo več povezali s tem naročilom.`,
        { title: to ? "Spremenim številko ponudbe?" : "Pobrišem številko ponudbe?", ok: to ? "Spremeni" : "Pobriši" }))) return;
    }
    const withName = !!String(n.offer_no || "").trim();   // an offer line may have only a name (phone / sketch): KOS gives it a temporary drawing number
    const body = { number: String(n.number || "").trim(), offer_no: String(n.offer_no || "").trim(), name: n.name, customer: n.customer, customer_ref: n.customer_ref || "", due_date: n.due_date || "", note: n.note, base_updated: n.updated, sklopi: n.sklopi,
      lines: Nar.lines.filter((l) => l.drawing_no || l.artikel_no || l.artikel_id || withName && String(l.name || "").trim()).map((l) => ({ pos: l.pos, drawing_no: l.drawing_no, name: l.name, artikel_no: l.artikel_no, artikel_id: l.artikel_id, qty: l.qty, note: l.note, sklop: l.sklop || "" })) };
    const key = Docs.active, oldId = key ? key.split(":")[1] : null, isNew = !n.id;
    Nar.saving = true;
    const btn = $("#n_save"); if (btn) btn.disabled = true;
    let r;
    try { r = await App.api(n.id ? "PUT" : "POST", n.id ? `/api/narocila/${n.id}` : "/api/narocila", body); }
    catch { return; }
    finally { Nar.saving = false; const b2 = $("#n_save"); if (b2) b2.disabled = false; }
    toast(r.created_artikli && r.created_artikli.length ? `Shranjeno · novi artikli brez kosovnice: ${r.created_artikli.join(", ")}` : `Shranjeno: ${narNo(r)}`);
    if (r.warnings && r.warnings.length) setTimeout(() => toast(r.warnings.join(" · "), true), 1200);
    if (Docs.active !== key || Nar.n !== n) {
      // another tab is on screen now: keep that one as it is, just point this tab at the saved order
      const d = isNew && oldId ? Docs.rekey("narocilo", oldId, r.id) : Docs.find(key);
      if (d && d.state && d.state.n === n) { Object.assign(n, { id: r.id, updated: r.updated }); Object.assign(d, { label: narNo(r) }); }
      Docs.render();
      return;
    }
    Nar.n = r;
    Nar.savedOffer = r.offer_no || "";
    if (!Array.isArray(Nar.n.sklopi)) Nar.n.sklopi = [];
    Nar.lines = r.lines.map((l) => ({ ...l }));
    Nar.dirty = false;
    if (isNew) { setHashSilently(`#/narocilo/${r.id}`); Docs.rekey("narocilo", oldId, r.id); Nar.tab = "struktura"; }
    Docs.refresh();
    Nar.render();
  },

  // PONUDBA → NAROČILO: the customer confirmed the offer; the order number goes into the same record
  async toOrder() {
    if (Nar.dirty) { toast("Najprej shrani.", true); return; }
    const n = Nar.n;
    const num = await new Promise((done) => {
      modal(`<h2>Ponudba ${esc(n.offer_no)} potrjena</h2>
        <p class="small muted" style="max-width:460px">Vpiši številko naročila. Postavke, artikli in sklopi ostanejo, številka ponudbe tudi
          – GNEZDO projekt, poimenovan po ponudbi, ostane povezan. Naročilnico kupca lahko nato spustiš v <b>Uvoz ▾</b>: pokaže, kaj se razlikuje od ponudbe.</p>
        <label class="fl">Številka naročila<input class="f big mono" id="to_num" placeholder="N26-0654" autocomplete="off"></label>
        <div class="actions" style="margin-top:14px;justify-content:flex-end"><button class="btn" id="to_no" data-close>Prekliči</button><button class="btn primary" id="to_ok">V naročilo</button></div>`,
      (box, close) => {
        const inp = $("#to_num", box), ok = () => { const v = inp.value.trim(); if (!v) { inp.focus(); return; } close(); done(v); };
        inp.onkeydown = (e) => { if (e.key === "Enter") ok(); };
        $("#to_ok", box).onclick = ok;
      });
    });
    if (!num) return;
    const was = n.number;
    n.number = num;
    Nar.dirty = true;
    await Nar.save();
    if (Nar.dirty) { n.number = was; Nar.dirty = false; Nar.render(); return; }   // refused (e.g. the number exists): still an offer
    toast(`Ponudba ${n.offer_no} je zdaj naročilo ${num}.`);
  },

  async confirm() {
    if (Nar.dirty) { toast("Najprej shrani.", true); return; }
    const open = Nar.lines.filter((l) => !Nar.isEmpty(l) && l.state !== "ok"), notDone = open.length;
    const list = open.slice(0, 8).map((l) => `• ${l.drawing_no || l.artikel_no || "?"} – ${l.state === "nov" ? "brez kosovnice" : "za preveriti"}`).join("\n")
      + (open.length > 8 ? `\n• … še ${open.length - 8}` : "");
    // with unfinished BOMs the safe answer (Prekliči) has the focus and the button is red, so Enter does not confirm by accident
    if (!(await ask(`Kosovnice vseh artiklov naročila ${Nar.n.number} se zamrznejo – kasnejše spremembe artiklov tega naročila ne spremenijo.`
      + (notDone ? `\n\nPozor – ${nn(notDone, "postavk")} ni v stanju ✓:\n${list}` : ""),
      { title: notDone ? "Potrdi naročilo z nedokončanimi kosovnicami?" : "Potrdi naročilo?", ok: notDone ? "Vseeno potrdi" : "Potrdi naročilo", danger: notDone > 0 }))) return;
    Nar.n = await App.api("POST", `/api/narocila/${Nar.n.id}/confirm`);
    Nar.lines = Nar.n.lines.map((l) => ({ ...l }));
    toast("Naročilo potrjeno.");
    Nar.render();
  },
  // the tab kept its unsaved lines, but their artikli may have been edited since (e.g. "preveri" fixed): ask anew
  async refreshStates(nav) {
    if (Nar.frozen()) return;
    const ids = [...new Set(Nar.lines.filter((l) => l.artikel_id).map((l) => l.artikel_id))];
    if (!ids.length) return;
    const key = Docs.active;
    let r;
    try { r = await App.api("POST", "/api/artikli/states", { ids }); } catch { return; }
    if (nav !== App.nav || Docs.active !== key) return;
    let changed = false;
    Nar.lines.forEach((l) => {
      const x = l.artikel_id && r[String(l.artikel_id)];
      if (!x) return;
      if (x.state !== l.state || x.net !== l.net) { l.state = x.state; l.net = x.net; changed = true; }
      // the artikel was renamed in its own tab meanwhile: this (unsaved) order shows the new drawing number too;
      // the line's own name / artikel number only where they were the artikel's (or empty)
      const was = l.artikel || {};
      if (x.drawing_no && x.drawing_no !== l.drawing_no) { l.drawing_no = x.drawing_no; changed = true; }
      if (x.drawing_name !== (was.drawing_name || "") && (!l.name || l.name === was.drawing_name)) { l.name = x.drawing_name; changed = true; }
      if (x.artikel_no !== (was.artikel_no || "") && (!l.artikel_no || l.artikel_no === was.artikel_no)) { l.artikel_no = x.artikel_no; changed = true; }
      l.artikel = { ...was, id: l.artikel_id, drawing_no: x.drawing_no, drawing_name: x.drawing_name, artikel_no: x.artikel_no };
    });
    if (!changed) return;
    Nar.n.done = Nar.lines.filter((l) => l.artikel_id && l.state && l.state !== "nov").length;
    Nar.render();
  },

  async refreshLine(lineId) {
    const l = Nar.lines.find((x) => x.id === lineId);
    if (!(await ask(`Spremenjeno po potrditvi: ${(l.changed_items || []).join(", ")}\n\nZamenja se samo ta postavka (z vsemi podsestavi), ostale ostanejo zamrznjene. Sprememba se zapiše v zgodovino naročila.`,
      { title: `Prevzamem trenutno kosovnico ${l.drawing_no}?`, ok: "Prevzemi" }))) return;
    Nar.n = await App.api("POST", `/api/narocila/${Nar.n.id}/refresh-line`, { line_id: lineId });
    Nar.lines = Nar.n.lines.map((x) => ({ ...x }));
    const h = (Nar.n.history || [])[0];
    toast(h ? h.text : "Prevzeto.");
    Nar.render();
  },
  async unlock() {
    if (!(await ask("Zamrznjene kosovnice se zavržejo – naročilo bo spet uporabljalo trenutne kosovnice artiklov.", { title: "Odklenem naročilo?", ok: "Odkleni", danger: true }))) return;
    Nar.n = await App.api("POST", `/api/narocila/${Nar.n.id}/unlock`);
    Nar.lines = Nar.n.lines.map((l) => ({ ...l }));
    if (!Nar.lines.length) Nar.lines.push(Nar.empty());
    Nar.render();
  },
  async del() {
    const n = Nar.n, what = [n.name, n.customer].filter(Boolean).join(" · "), kind = isOffer(n) ? "ponudba" : "naročilo";
    // an offer's temporary artikli (<offer>-01 …, made for lines with only a name) go with it, when nothing else uses them
    const off = String(n.offer_no || "").trim();
    const temps = off ? [...new Set(Nar.lines.map((l) => String(l.drawing_no || "")).filter((d) => d.toUpperCase().startsWith(off.toUpperCase() + "-") && /-\d{2,3}$/.test(d)))] : [];
    if (!(await ask(`${kind === "ponudba" ? "Izbrisana bo ponudba" : "Izbrisano bo naročilo"} ${narNo(n)}${what ? ` (${what})` : ""}, ${nn(Nar.lines.filter((l) => !Nar.isEmpty(l)).length, "postavk")}.\n\n`
      + (temps.length ? `Začasni artikli ${temps.join(", ")} se izbrišejo ${kind === "ponudba" ? "z njo" : "z njim"} (če jih ne uporablja nič drugega). Drugi artikli in njihove kosovnice ostanejo.` : "Artikli in njihove kosovnice ostanejo.")
      + " Brisanja ni mogoče razveljaviti.",
      { title: isOffer(n) ? "Izbriši ponudbo?" : "Izbriši naročilo?", ok: isOffer(n) ? "Izbriši ponudbo" : "Izbriši naročilo", danger: true }))) return;
    await App.api("DELETE", `/api/narocila/${Nar.n.id}${temps.length ? "?temp=1" : ""}`);
    Nar.dirty = false;
    Docs.close(Docs.key("narocilo", Nar.n.id), true);
  },
};

const NAR_LOCK = "kos_poslock_nar";   // the order grid's lock at POZ. (the artikel grid has its own)
const NAR_KEYS = ["n", "lines", "dirty", "tab", "imp", "impOpts", "count", "view", "skFilter", "pSel", "sel", "mapSel", "dsort", "dsortCol", "dsortBase"];
Docs.hooks.narocilo = {
  stash() { const st = {}; NAR_KEYS.forEach((k) => (st[k] = Nar[k])); return st; },
  info: () => ({ label: narNo(Nar.n), title: (Nar.n && Nar.n.name) || "", dirty: !!Nar.dirty }),
};
App.route(/^\/narocilo\/(new(?:-\d+)?|\d+)$/, (id) => Nar.open(id));
