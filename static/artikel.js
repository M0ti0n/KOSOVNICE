/* ARTIKEL – start screen and editor (kosovnica on the left, tools on the right). */
"use strict";

// one artikel in a list (home screen, Artikli in naročila); extra = html before the counts
function artRowHtml(r, cls = "", extra = "") {
  return `<a class="r ${cls}" href="#/artikel/${r.id}">
        <span class="k1">${esc(r.artikel_no || "—")}</span><span class="k2">${esc(r.drawing_no)}</span>
        <span class="k3">${esc(r.drawing_name)}</span>${extra}
        <span class="small muted">${r.n_lines ? r.n_lines + " poz." : '<span class="badge bad">brez kosovnice</span>'}${r.n_flags ? ` · <span class="badge warn">${r.n_flags} preveri</span>` : ""}</span>
        ${whoInfo(r)}</a>`;
}
// ================================================================ home screen: the ARTIKEL half
function homeArtikel(host) {
  host.innerHTML = `
    <section class="startcard newcard">
      <a class="newtile" href="#/artikel/new">
        <span class="nticon"><svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 7v10h10z"/><path d="M10 14h1.5"/></svg></span>
        <span class="nttitle">NOV ARTIKEL</span></a>
      <p>Odpre prazen artikel. Podatke vpišeš ročno ali jih uvoziš iz risbe (DWG, DXF, PDF) ali preglednice.</p>
    </section>
    <section class="startcard wide listcard">
      <div class="starticon"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"></circle><path d="M20 20l-4-4"></path></svg></div>
      <h2>OBSTOJEČI ARTIKEL</h2>
      <label class="fl lc">Številka artikla, risbe ali naziv
        <input class="f big key" id="as_q" placeholder="npr. 321565, ET3-DE ali boben" autocomplete="off"></label>
      <div class="results" id="as_res"></div>
      <span class="keys">↑↓ izberi · Enter odpri</span>
    </section>`;
  const q = $("#as_q");
  let sel = 0, rows = [];
  const draw = async () => {
    const term = q.value.trim();
    rows = await App.api("GET", "/api/artikli?limit=" + (term ? 100 : 50) + "&q=" + encodeURIComponent(term));
    sel = 0;
    $("#as_res").innerHTML = `<div class="rh">${term ? `Zadetki (${rows.length})` : "Nazadnje spremenjeni"}</div><div class="rl">` +
      (rows.length ? rows.map((r, i) => artRowHtml(r, i === 0 ? "sel" : "")).join("")
        : `<div class="empty">Ni zadetkov.${term ? ` <a href="#/artikel/new" id="as_new">Ustvari nov artikel ${esc(term)}</a>` : ""}</div>`) + `</div>`;
    const n = $("#as_new");
    if (n) n.onclick = () => lsSet("kos_newdrawing", term);
  };
  let t;
  q.oninput = () => { clearTimeout(t); t = setTimeout(draw, 150); };
  q.onkeydown = (e) => {
    const els = $$("#as_res a.r");
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      sel = Math.max(0, Math.min(els.length - 1, sel + (e.key === "ArrowDown" ? 1 : -1)));
      els.forEach((a, i) => a.classList.toggle("sel", i === sel));
      if (els[sel]) els[sel].scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter" && els[sel]) location.hash = els[sel].getAttribute("href");
  };
  draw();
}

// ================================================================ editor
const ED = { a: null, lines: [], dirty: false, tab: "uvoz", imp: null, impOpts: {}, cur: 0, sel: new Set(), count: 1, pendingToken: null };
const FIELDS = ["pos", "naziv", "mat", "qty", "l", "w", "corr"];

const ED_KEYS = ["a", "lines", "dirty", "tab", "imp", "impOpts", "cur", "sel", "count", "pendingToken"];
Docs.hooks.artikel = {
  stash() {
    const st = {};
    ED_KEYS.forEach((k) => (st[k] = ED[k]));
    const g = $(".pane-l.bom .gridwrap");
    st.scroll = g ? g.scrollTop : 0;
    return st;
  },
  info: () => ({ label: (ED.a && ED.a.drawing_no) || "", title: (ED.a && ED.a.drawing_name) || "", dirty: !!ED.dirty }),
  // leaving the tab while a material name is typed but not picked: keep the text as an unresolved line
  beforeStash() {
    const inp = document.activeElement;
    if (!inp || inp.dataset.f !== "naziv" || !inp.closest("#grid")) return;
    const ln = ED.lines[Number(inp.closest("tr").dataset.i)], txt = inp.value.trim();
    if (!ln || !txt || txt === labelOf(ln).trim()) return;
    Object.assign(ln, { kind: "mat", material: null, material_id: null, child: null, child_id: null, naziv: txt.toUpperCase(), flag: "unknown" });
    if (!ln.pos) ln.pos = nextPos();
    ED.dirty = true;
  },
};
App.route(/^\/artikel\/(new(?:-\d+)?|\d+)$/, async (id) => {
  const nav = App.nav;
  if (id === "new") { id = Docs.newId("artikel"); setHashSilently("#/artikel/" + id); }   // every "Nov artikel" gets its own tab
  const prev = Docs.find(Docs.key("artikel", id)), st = prev && prev.state;
  if (st && (st.dirty || st.imp)) {
    // unsaved work (or an import waiting for review) in this tab: bring it back exactly as it was
    Docs.open("artikel", id);
    ED_KEYS.forEach((k) => (ED[k] = st[k]));
    renderArtikel();
    Docs.render();
    const g = $(".pane-l.bom .gridwrap"); if (g) g.scrollTop = st.scroll || 0;
    return;
  }
  let a;
  if (id.startsWith("new")) {
    a = { id: null, artikel_no: "", drawing_no: st ? st.a.drawing_no : lsGet("kos_newdrawing", ""), drawing_name: "", lines: [], used_in_art: [], used_in_nar: [], attachments: [], history: [], updated: null };
    lsSet("kos_newdrawing", "");
  } else {
    try { a = await App.api("GET", "/api/artikli/" + id); }
    catch { if (nav !== App.nav) return; if (prev) Docs.close(prev.key, true); $("#view").innerHTML = `<div class="empty-r">Artikel ne obstaja. <a href="#/domov">Nazaj</a></div>`; return; }
    if (nav !== App.nav) return;          // the user went to another tab while this one was loading
  }
  Docs.open("artikel", id);
  ED.a = a;
  ED.lines = ED.a.lines.map((l) => ({ ...l }));
  if (!ED.lines.length) ED.lines.push(emptyLine());
  ED.dirty = false; ED.imp = null; ED.impOpts = {}; ED.sel = new Set(); ED.cur = 0; ED.pendingToken = null;
  ED.tab = st ? st.tab : ED.a.id ? (ED.a.lines.length ? "poraba" : "uvoz") : "uvoz";
  ED.count = st ? st.count || 1 : 1;
  renderArtikel();
  Docs.render();
  if (st) { const g = $(".pane-l.bom .gridwrap"); if (g) g.scrollTop = st.scroll || 0; }
  if (!ED.a.id) { $("#h_drawing").focus(); if (ED.a.drawing_no) checkDrawingNo(); }
});

// new artikel: say straight away if this drawing number is already in the database
async function checkDrawingNo() {
  const box = $("#dn_hint"), dn = String(ED.a.drawing_no || "").trim();
  if (!box) return;
  box.innerHTML = "";
  if (!dn || ED.a.id) return;
  const key = (x) => String(x || "").toUpperCase().replace(/[\s\-_]+/g, "");
  let r = [];
  try { r = await App.api("GET", "/api/artikli?limit=10&q=" + encodeURIComponent(dn), undefined, { quiet: true }); } catch { return; }
  const ex = r.find((x) => key(x.drawing_no) === key(dn));
  if (!ex || key(ED.a.drawing_no) !== key(dn)) return;
  box.innerHTML = ex.n_lines
    ? `<div class="warnbox" style="margin:0 20px">Artikel z risbo <b class="mono">${esc(ex.drawing_no)}</b> že obstaja s kosovnico (${ex.n_lines} poz.). <a href="#/artikel/${ex.id}" target="_blank" rel="noopener">Odpri ga v novem zavihku</a> (kar si vnesel tukaj, ostane) ali vpiši drugo številko.</div>`
    : `<div class="banner" style="margin:0 20px;border-radius:8px">Risba <b class="mono">${esc(ex.drawing_no)}</b> že obstaja kot artikel brez kosovnice (npr. iz naročila). Kosovnica, ki jo vneseš, se ob shranjevanju zapiše vanj${ex.artikel_no ? ` (artikel ${esc(ex.artikel_no)})` : ""}.</div>`;
  if (!ex.n_lines && !ED.a.drawing_name && ex.drawing_name) { ED.a.drawing_name = ex.drawing_name; $("#h_name").value = ex.drawing_name; }
}
function emptyLine() {
  return { kind: "mat", material: null, child: null, material_id: null, child_id: null, naziv: "", mat_text: "", pos: "", qty: 1,
    length: null, width: null, d_out: null, d_in: null, corr: null, corr_expr: "", note: "", flag: "", source: "" };
}
// there is always exactly one empty row at the bottom: typing into it adds the next one
function isEmptyLine(l) {
  return !l.material && !l.child && !l.naziv && !l.mat_text && l.length == null && l.width == null && l.d_out == null && l.corr == null
    && !String(l.pos || "").trim() && (l.qty == null || l.qty === 1);
}
function ensureTail() {
  while (ED.lines.length > 1 && isEmptyLine(ED.lines[ED.lines.length - 1]) && isEmptyLine(ED.lines[ED.lines.length - 2])) ED.lines.pop();
  if (!ED.lines.length || !isEmptyLine(ED.lines[ED.lines.length - 1])) ED.lines.push(emptyLine());
}
// row k got something typed in: if it is the bottom row, add a new empty one under it without redrawing the grid
function growTail(k, typed) {
  if (k !== ED.lines.length - 1 || (isEmptyLine(ED.lines[k]) && !typed)) return;
  ED.lines.push(emptyLine());
  const tb = $("#grid tbody"), i = ED.lines.length - 1;
  tb.insertAdjacentHTML("beforeend", rowHtml(ED.lines[i], i));
  const tr = tb.lastElementChild;
  $$("input.c", tr).forEach(bindCell);
  bindRowButtons(tr);
}
function nextPos() {
  const ns = ED.lines.map((l) => parseInt(l.pos, 10)).filter((n) => !isNaN(n));
  return ns.length ? String(Math.max(...ns) + 1) : "1";
}
function dirty() { const was = ED.dirty; ED.dirty = true; const b = $("#a_save"); if (b) b.classList.add("primary"); if (!was) Docs.refresh(); }
const calcOfLine = (ln) => (ln.kind === "sub" ? "S" : ln.material ? ln.material.calc : ln.calc || "C");

// same checks as the server's "preveri" (kos/calc.py explode + repo._art_state), so the artikel and the
// order it is used in agree: flagged rows, empty positions and material rows without the size they need
// why a line comes out negative (shown on the red mass cell; saving is refused or marked »preveri«)
function negWhy(l) {
  if ((l.qty || 0) < 0) return "negativna količina";
  if (l.d_out && l.d_in != null && l.d_in >= l.d_out) return "notranji premer je večji od zunanjega – negativna masa";
  return "korekcija je večja od mere – negativna masa";
}
function lineProblem(l) {
  if (!isEmptyLine(l) && l.kind !== "sub" && lineMass(l).net < 0) return true;   // weighs less than nothing
  if (l.flag || BAD_KEYS.some((k) => l[k])) return true;
  if (!isEmptyLine(l) && !Number(l.qty) && (l.kind === "sub" || l.material || l.naziv)) return true;   // 0 kos
  if (l.kind === "sub") return false;
  if (isPlaceholder(l)) return true;
  const c = l.material ? l.material.calc : l.naziv ? l.calc || "C" : null;
  if (c === "A") return !l.length;
  if (c === "B") return !l.d_out && !(l.length && l.width);
  return false;
}
function artStatus() {
  const flags = ED.lines.filter(lineProblem).length;
  if (!ED.a.id) return `<span class="status">Nov · ni shranjeno</span>`;
  if (!ED.a.lines.length) return `<span class="status warn">Kosovnica še ni vnesena</span>`;
  if (flags) return `<span class="status warn" title="označene vrstice, prazne pozicije ali manjkajoče mere">${flags} za preveriti</span>`;
  // nothing marked in the rows, but the saved kosovnica has notes (a sub-assembly, a material without IDENT,
  // a name that is not in the database): the badge says so – the same count as »Za preveriti« in Poraba
  const iss = ED.a.state_issues || [];
  if (!ED.dirty && iss.length) {
    const own = iss.some((x) => x.includes(ED.a.drawing_no));
    return `<span class="status warn" title="${esc(iss.join("\n"))}">${own ? `${ED.a.state_n || iss.length} za preveriti` : "Preveri podsestave"}</span>`;
  }
  return `<span class="status ok">V redu</span>`;
}

function renderArtikel() {
  const a = ED.a;
  const identOn = lsGet("kos_ident", "1") === "1";
  $("#view").innerHTML = `
  <section class="ehead">
    <label class="fl" style="flex:0 1 120px">Artikel
      <input class="f big mono" id="h_artno" maxlength="6" inputmode="numeric" value="${esc(a.artikel_no || "")}" placeholder="iz SAOP" title="6-mestna številka artikla iz SAOP – lahko kasneje"></label>
    <label class="fl" style="flex:0 1 240px">Številka risbe *
      <input class="f big mono ${a.id ? "" : "key"}" id="h_drawing" value="${esc(a.drawing_no)}" placeholder="npr. 1561-12-19"></label>
    <label class="fl" style="flex:1 1 260px">Naziv risbe${a.id ? `<span class="lwho">${whoInfo(a, true)}</span>` : ""}
      <input class="f big" id="h_name" value="${esc(a.drawing_name)}" placeholder="npr. BOBEN POGONSKI"></label>
    ${artStatus()}
    <div class="actions">
      ${a.id ? `<button class="btn" id="a_copy">Kopiraj kot nov</button><button class="btn" id="a_print">Natisni</button><button class="btn" id="a_xlsx">Izvoz</button><button class="btn danger" id="a_del">Izbriši</button>` : `<button class="btn" id="a_cancel">Prekliči</button>`}
      <button class="btn" disabled title="pride v naslednji različici">Izvoz SAOP (XML)</button>
      <button class="btn ${ED.dirty ? "primary" : ""}" id="a_save">Shrani <kbd>Ctrl+S</kbd></button>
    </div>
  </section>
  ${backBanner()}
  <div id="dn_hint"></div>
  ${a.parent ? `<div class="banner">Ustvarjeno iz pozicij ${esc(a.positions || "")} risbe <a href="#/artikel/${a.parent.id}">${esc(a.parent.drawing_no)}</a></div>` : ""}
  <div class="split">
    <section class="pane-l bom" aria-label="Kosovnica">
      <div class="ptool">
        <h2>Kosovnica</h2><span class="small muted">količine na 1 kos artikla</span>
        <span class="sp"></span>
        <button class="btn sm" id="g_add">+ vrstica</button>
        <button class="btn sm danger" id="g_del" ${ED.sel.size ? "" : "disabled"} title="izbriši vrstice, označene s kljukico (Ctrl+Del)">Izbriši vrstice${ED.sel.size ? ` (${ED.sel.size})` : ""}</button>
        <button class="btn sm" id="g_copy" disabled title="kopiraj vrstice, označene s kljukico – prilepiš jih v ta ali drug artikel">Kopiraj</button>
        <button class="btn sm" id="g_paste" disabled>Prilepi</button>
        <button class="btn sm" id="g_fromsel" ${ED.sel.size && a.id ? "" : "hidden"}>Nov artikel iz izbranih pozicij (${ED.sel.size})</button>
        <button class="btn sm" id="g_ident" aria-pressed="${identOn}">IDENT: ${identOn ? "prikazan" : "skrit"}</button>
        ${Importer.html("a_imp", "artikel", `
          <div style="display:flex;flex-direction:column;gap:6px;font-size:13px">
            <label style="display:flex;gap:8px;align-items:center" title="obstoječe pozicije (npr. iz DXF za laser) ostanejo, dodajo se manjkajoče, razlike so označene"><input type="radio" name="imode" data-opt="mode" value="merge" checked> Dopolni kosovnico (po pozicijah)</label>
            <label style="display:flex;gap:8px;align-items:center"><input type="radio" name="imode" data-opt="mode" value="append"> Dodaj vse na konec kosovnice</label>
            <label style="display:flex;gap:8px;align-items:center"><input type="radio" name="imode" data-opt="mode" value="replace"> Zamenjaj celo kosovnico</label>
            <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" data-opt="fill_head" checked> Izpolni št. in naziv risbe iz glave (če sta prazna)</label>
          </div>`)}
      </div>
      <div class="gridwrap ${identOn ? "" : "hide-ident"}">
        <table class="g" id="grid">
          <thead><tr>
            <th style="width:24px"><input type="checkbox" id="g_all" class="rowchk" tabindex="-1" aria-label="Izberi vse vrstice" title="izberi vse"></th><th style="width:8px"></th>
            <th style="width:46px;white-space:nowrap">Poz.<button class="poslock ${posLocked() ? "on" : ""}" id="g_lock" tabindex="-1" aria-pressed="${posLocked()}" title="${POSLOCK_TITLE(posLocked())}">${LOCK_SVG(posLocked())}</button></th><th>Naziv / risba</th><th style="width:76px">Mat.</th><th class="c-ident" style="width:62px">IDENT</th>
            <th style="width:56px" class="num">Kos</th><th style="width:84px" class="num" title="Dolžina · rondela: D380 · obroč (rondela z luknjo): D320/D100">Dolž. / ØD</th>
            <th style="width:72px" class="num" title="Širina; pri rondeli notranji premer d">Šir. / d</th>
            <th style="width:96px" class="num" title="A: mm od dolžine · B: mm² od površine · formula npr. =(600x25)+(600*850)">Korekcija</th>
            <th style="width:80px" class="num">Neto kg</th><th style="width:28px"></th>
          </tr></thead><tbody></tbody>
        </table>
      </div>
      <div class="detailbar" id="detail"></div>
      <div class="pfoot">
        <span class="tot">Masa kosa: neto <b id="t_net"></b> kg · bruto <b id="t_gross"></b> kg</span>
        <span style="flex:1"></span>
        <span class="keys">Enter naprej · ↑↓←→ med celicami (kot v Excelu; F2 ali klik = popravljanje besedila) · Esc razveljavi celico · Ctrl+D podvoji · Ctrl+Del briši označene · Ctrl+I vstavi nad · Ctrl+Shift+I vstavi pod · Alt+↑↓ ali ročka premakne vrstico · Ctrl+S shrani</span>
      </div>
    </section>
    <aside class="pane-r" aria-label="Orodja artikla">
      <div class="rtabs" role="tablist">
        ${[["uvoz", "Pregled uvoza" + (ED.imp ? " ●" : "")], ["risba", "Risba"], ["poraba", "Poraba materiala"], ["uporaba", "Uporaba in zgodovina"]]
          .map(([k, l]) => `<button role="tab" data-tab="${k}" class="${ED.tab === k ? "on" : ""}" ${!a.id && (k === "poraba" || k === "uporaba") ? "disabled" : ""}>${l}</button>`).join("")}
      </div>
      <div class="rbody" id="rbody"></div>
    </aside>
  </div>`;
  $("#h_artno").oninput = (e) => { ED.a.artikel_no = e.target.value.replace(/\D/g, ""); dirty(); };
  $("#h_drawing").oninput = (e) => { ED.a.drawing_no = e.target.value; dirty(); Docs.refresh(); };
  if (!a.id) $("#h_drawing").onchange = () => checkDrawingNo();
  $("#h_name").oninput = (e) => { ED.a.drawing_name = e.target.value; dirty(); Docs.refresh(); };
  $("#a_save").onclick = saveArtikel;
  if ($("#a_cancel")) $("#a_cancel").onclick = () => Docs.close(Docs.active);
  if (a.id) {
    $("#a_copy").onclick = copyArtikel;
    $("#a_del").onclick = deleteArtikel;
    $("#a_xlsx").onclick = () => download(`/api/artikli/${a.id}/export.xlsx?n=${ED.count}${exportQuery()}`);
    $("#a_print").onclick = () => { if (ED.dirty) { toast("Najprej shrani – natisne se shranjena kosovnica.", true); return; } window.open(`#/tisk/artikel/${a.id}/kos/${ED.count}`, "_blank"); };
  }
  $("#g_add").onclick = () => { ensureTail(); drawRows([ED.lines.length - 1, "naziv"]); };   // the empty bottom row
  $("#g_ident").onclick = () => { lsSet("kos_ident", identOn ? "0" : "1"); renderArtikel(); };
  $("#g_fromsel").onclick = fromPositions;
  $("#g_copy").onclick = copyRows;
  $("#g_paste").onclick = pasteRows;
  $("#g_lock").onclick = () => { lsSet("kos_poslock", posLocked() ? "0" : "1"); const b = $("#g_lock"), on = posLocked();
    b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); b.title = POSLOCK_TITLE(on); b.innerHTML = LOCK_SVG(on); drawRows();
    toast(on ? "Pozicije zaklenjene – premik vrstice zamenja samo vsebino, številke ostanejo." : "Pozicije odklenjene – vrstica se premakne skupaj s številko."); };
  $("#g_del").onclick = delSelected;
  $("#g_all").onchange = (e) => {
    ED.sel = new Set(e.target.checked ? ED.lines.filter((l) => !isEmptyLine(l)) : []);
    $$("#grid [data-chk]").forEach((c) => (c.checked = ED.sel.has(ED.lines[Number(c.dataset.chk)])));
    selChanged();
  };
  Importer.bind($("#a_imp"), "artikel", (prev, opts) => { ED.imp = prev; ED.impOpts = opts; ED.tab = "uvoz"; renderArtikel(); }, () => {
    // the customer of the order(s) this drawing is in – when it is one customer, its company profile is used
    const cs = [...new Set((ED.a.used_in_nar || []).map((n) => String(n.customer || "").trim()).filter(Boolean))];
    return { customer: cs.length === 1 ? cs[0] : "" };
  });
  $$(".rtabs button").forEach((b) => (b.onclick = () => { if (b.disabled) return; ED.tab = b.dataset.tab; renderRight(); $$(".rtabs button").forEach((x) => x.classList.toggle("on", x === b)); }));
  drawRows();
  renderRight();
}

document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
    if ($("#a_save")) { e.preventDefault(); saveArtikel(); }
    else if ($("#n_save")) { e.preventDefault(); Nar.save(); }
  }
});

// ---------------------------------------------------------------- grid
function rowHtml(ln, i) {
  const c = calcOfLine(ln), isSub = ln.kind === "sub", ring = !!ln.d_out;
  const m = ln.material;
  const color = m ? m.color : "";
  let label = ln.naziv || "", tag = "";
  if (isSub && ln.child) { label = `${ln.child.drawing_no} — ${ln.child.drawing_name || ""}`; tag = `<span class="ctag badge navy">RISBA</span>`; }
  else if (m) label = m.name;
  if (ln.flag === "ambiguous") tag = `<button class="ctag badge warn" data-fix="${i}" tabindex="-1">preveri ▾</button>`;
  if (ln.flag === "unknown" || (!m && !isSub && ln.naziv)) tag = `<button class="ctag badge bad" data-add="${i}" tabindex="-1">ni v bazi · + dodaj</button>`;
  if (isPlaceholder(ln)) tag = `<span class="ctag badge warn" title="pozicija brez materiala – vpiši ga">prazno</span>`;
  if (ln.note && /preveri|redek|v bazi je/.test(ln.note)) tag += `<span class="ctag badge warn" title="${esc(ln.note)}">!</span>`;
  const dis1 = isSub || c === "C" ? "disabled" : "", dis2 = isSub || c !== "B" ? "disabled" : "", dis3 = isSub || c === "C" ? "disabled" : "";
  const { net } = lineMass(ln);
  const matTxt = ln.mat_text || (m ? m.mat_short : "") || "";
  const matSt = color ? `background:${tint(color)};color:${shade(color)};border-radius:4px` : "";
  const corrShow = ln.corr_expr ? fmtIn(ln.corr) : fmtIn(ln.corr);
  const cls = [i === ED.cur ? "cur" : "", ln.flag === "ambiguous" ? "flag" : "", (ln.flag === "unknown" || (!m && !isSub && ln.naziv)) ? "bad" : "", isSub ? "sub" : ""].join(" ");
  return `<tr data-i="${i}" class="${cls}">
    <td><input type="checkbox" class="rowchk" data-chk="${i}" ${ED.sel.has(ln) ? "checked" : ""} tabindex="-1" aria-label="Izberi vrstico"></td>
    <td class="stripe"><span style="background:${color || "transparent"}"></span></td>
    <td><input class="c" data-f="pos" value="${esc(ln.pos)}"></td>
    <td><div style="display:flex;align-items:center"><input class="c nm" data-f="naziv" value="${esc(label)}" placeholder="Išči: pl 5, ipe 180, cev p 80x40… ali risbo">${tag}${i === ED.lines.length - 1 && isEmptyLine(ln) ? "" : `<span class="grip" draggable="true" data-drag="${i}" title="Povleci gor ali dol (Alt+↑/↓) · ${posLocked() ? "številke pozicij ostanejo na mestu" : "vrstica gre skupaj s številko pozicije"}">${GRIP_SVG}</span>`}</div></td>
    <td><input class="c" data-f="mat" value="${esc(matTxt)}" style="${matSt}" ${isSub ? "disabled" : ""}></td>
    <td class="c-ident"><span class="ident">${isSub ? esc((ln.child || {}).artikel_no || "") : m ? (m.ident ? esc(m.ident) : '<span class="badge warn">ni IDENT</span>') : ""}</span></td>
    <td><input class="c n${cellErr(ln, "qty")}" data-f="qty" value="${esc(cellVal(ln, "qty", fmtIn(ln.qty)))}"></td>
    <td><input class="c n${cellErr(ln, "l")}" data-f="l" ${dis1} value="${esc(cellVal(ln, "l", ring ? "Ø" + fmtIn(ln.d_out) : fmtIn(ln.length)))}" placeholder="${c === "A" ? "mm" : c === "B" ? "mm / Ø" : ""}"></td>
    <td><input class="c n${cellErr(ln, "w")}" data-f="w" ${dis2} value="${esc(cellVal(ln, "w", ring ? fmtIn(ln.d_in) : fmtIn(ln.width)))}" placeholder="${c === "B" ? (ring ? "d" : "mm") : ""}"></td>
    <td class="corrc">${ln.corr_expr ? '<span class="fxmark" title="formula">ƒ</span>' : ""}<input class="c n ${ln.corr_expr ? "fx" : ""}${ln.corr_bad ? " err" : ""}" data-f="corr" ${dis3} value="${esc(ln.corr_bad && ln.raw && ln.raw.corr != null ? ln.raw.corr : corrShow)}" title="${esc(ln.corr_expr || "")}" placeholder="${c === "A" ? "mm" : c === "B" ? "mm²" : ""}"></td>
    <td class="massc${net < 0 ? " neg" : ""}" data-net title="${net < 0 ? esc(negWhy(ln)) : ""}">${fmt(net, 3)}</td>
    <td style="white-space:nowrap"><button class="rowx" data-ins="${i}" tabindex="-1" title="Vstavi vrstico pod to (pozicije pod njo se premaknejo) · Ctrl+I vstavi nad trenutno · razdeljeno pozicijo označi z 2a, 2b …">+</button></td>
  </tr>`;
}

function bindRowButtons(tb) {
  $$("[data-ins]", tb).forEach((b) => (b.onclick = () => insertRow(Number(b.dataset.ins) + 1)));
  $$("[data-chk]", tb).forEach((b) => (b.onchange = () => {
    const i = Number(b.dataset.chk);
    b.checked ? ED.sel.add(ED.lines[i]) : ED.sel.delete(ED.lines[i]);
    selChanged();
  }));
}
// row checkboxes → the buttons that act on the selection
function selChanged() {
  const n = ED.sel.size, btn = $("#g_fromsel"), del = $("#g_del"), all = $("#g_all");
  if (btn) { btn.hidden = !(n && ED.a.id); btn.textContent = `Nov artikel iz izbranih pozicij (${n})`; }
  if (del) { del.disabled = !n; del.textContent = `Izbriši vrstice${n ? ` (${n})` : ""}`; }
  const cp = $("#g_copy"), ps = $("#g_paste"), clip = RowClip.get("artikel");
  if (cp) { cp.disabled = !n; cp.textContent = `Kopiraj${n ? ` (${n})` : ""}`; }
  if (ps) { ps.disabled = !clip; ps.textContent = `Prilepi${clip ? ` (${clip.rows.length})` : ""}`;
    ps.title = clip ? `prilepi na konec kosovnice ${nn(clip.rows.length, "vrstic")} iz ${clip.from}` : "najprej označi vrstice in klikni Kopiraj (lahko v drugem artiklu)"; }
  const rows = ED.lines.filter((l) => !isEmptyLine(l)).length;
  if (all) { all.checked = !!n && n >= rows; all.indeterminate = !!n && n < rows; }
}
function delSelected() {
  if (!ED.sel.size) return;
  const first = ED.lines.findIndex((l) => ED.sel.has(l));
  for (let i = ED.lines.length - 1; i >= 0; i--) if (ED.sel.has(ED.lines[i])) ED.lines.splice(i, 1);   // in place: an import may hold this array
  if (!ED.lines.length) ED.lines.push(emptyLine());
  ED.sel = new Set();
  dirty();
  drawRows([Math.min(first, ED.lines.length - 1), "naziv"]);
}
// ---------------------------------------------------------------- copy / paste / move rows
function copyRows() {
  const rows = ED.lines.filter((l) => ED.sel.has(l) && !isEmptyLine(l));
  if (!rows.length) return;
  const from = [ED.a.drawing_no, ED.a.drawing_name].filter(Boolean).join(" ") || "novega artikla";
  RowClip.put("artikel", from, JSON.parse(JSON.stringify(rows)).map((l) => { delete l.id; return l; }));
  toast(`Kopirano: ${nn(rows.length, "vrstic")} – v tem ali drugem artiklu klikni Prilepi.`);
}
function pasteRows() {
  const clip = RowClip.get("artikel");
  if (!clip) return;
  let rows = JSON.parse(JSON.stringify(clip.rows));
  const self = rows.filter((l) => l.kind === "sub" && l.child && ED.a.id && l.child.id === ED.a.id);
  rows = rows.filter((l) => !self.includes(l));
  if (self.length) toast("Vrstica s tem artiklom samim je izpuščena – artikel ne more vsebovati sebe.", true);
  if (!rows.length) return;
  RowClip.renumber(rows, ED.lines.map((l) => l.pos));
  ensureTail();
  const at = ED.lines.length - 1;            // before the empty row at the bottom
  ED.lines.splice(at, 0, ...rows);
  dirty();
  drawRows([at, "naziv"]);
  updateTotals();
  toast(`Prilepljeno: ${nn(rows.length, "vrstic")} (pozicije ${rows[0].pos}–${rows[rows.length - 1].pos}).`);
}
// drag by the hand handle (or Alt+↑/↓): the row – or all ticked rows, when the dragged one is ticked – goes to the new place
function moveLines(from, to, focusF) {
  // a material name typed (list open, nothing chosen) in another row when the drag started: recognise it first, as
  // when leaving the cell, then move the same rows
  const pend = AC.input && AC.input.isConnected && AC.input.dataset.f === "naziv" && AC.input.closest("#grid tr[data-i]");
  if (pend) {
    const k = Number(pend.dataset.i), ln = ED.lines[k];
    if (ln && AC.input.value.trim() !== labelOf(ln).trim()) {
      const objs = from.map((i) => ED.lines[i]), toObj = ED.lines[to];
      acClose();
      resolveTyped(k).then(() => moveLines(objs.map((o) => ED.lines.indexOf(o)).filter((i) => i >= 0),
        toObj ? ED.lines.indexOf(toObj) : ED.lines.length, focusF));
      return;
    }
  }
  acClose();
  leaveCell("#grid");
  const at = moveRows(ED.lines, from, to, posLocked(), isEmptyLine(ED.lines[ED.lines.length - 1]));
  dirty();
  drawRows([at, focusF || "naziv"]);
  updateTotals();
  return at;
}
function bindDrag(tb) {
  bindRowDrag(tb, {
    from: (i) => (ED.sel.has(ED.lines[i]) && ED.sel.size > 1 ? ED.lines.map((l, k) => (ED.sel.has(l) ? k : -1)).filter((k) => k >= 0) : [i]),
    drop: (f, t, below) => {
      if (f.length > 1 && f.includes(t)) return;   // ticked rows dropped onto one of themselves
      const to = t + (below ? 1 : 0);
      if (f.length === 1 && (to === f[0] || to === f[0] + 1)) return;   // dropped where it was
      moveLines(f, to);
    },
  });
}

function drawRows(focus) {
  ensureTail();
  const tb = $("#grid tbody");
  ED.sel = new Set(ED.lines.filter((l) => ED.sel && ED.sel.has && ED.sel.has(l)));   // selected rows (the row objects, so inserts/moves keep them)
  tb.innerHTML = ED.lines.map(rowHtml).join("");
  $$("input.c", tb).forEach(bindCell);
  bindRowButtons(tb);
  bindDrag(tb);
  selChanged();
  $$("[data-fix]", tb).forEach((b) => (b.onclick = () => {
    const i = Number(b.dataset.fix), inp = $(`tr[data-i="${i}"] input[data-f="naziv"]`);
    inp.focus();
    inp.value = (ED.lines[i].material || {}).name || ED.lines[i].naziv;
    acQuery(inp, nazivSource(i), true);
  }));
  $$("[data-add]", tb).forEach((b) => (b.onclick = () => {
    const i = Number(b.dataset.add);
    materialDialog(ED.lines[i].naziv, (m) => { setMaterial(i, m); drawRows([i, "qty"]); updateTotals(); });
  }));
  updateTotals();
  showDetail();
  if (focus) {
    const el = $(`#grid tr[data-i="${focus[0]}"] input[data-f="${focus[1]}"]`);
    if (el) { el.focus(); el.select(); }
  }
}

function setMaterial(i, m) {
  const ln = ED.lines[i];
  const mat = { id: m.id, name: m.name, ident: m.ident, unit_mass: m.unit_mass, calc: m.calc, scrap: m.scrap, mat_short: m.mat_short, alt: m.alt || "", category: m.category || "", color: m.color || (App.groupOf(m.name) || {}).color || "" };
  Object.assign(ln, { kind: "mat", material: mat, material_id: m.id, child: null, child_id: null, naziv: m.name, unit_mass: null, calc: null, flag: "" });
  if (!ln.mat_text || ln.source === "") ln.mat_text = "";
  if (m.calc === "C") Object.assign(ln, { length: null, width: null, d_out: null, d_in: null, corr: null, corr_expr: "" });
  if (m.calc === "A") Object.assign(ln, { width: null, d_out: null, d_in: null });
  if (!ln.pos) ln.pos = nextPos();
  dirty();
}

function nazivSource(i) {
  return {
    source: async (q) => {
      const r = await App.api("GET", `/api/search?limit=20&exclude=${ED.a.id || 0}&q=` + encodeURIComponent(q));
      const items = r.materials.map((m) => ({ group: "Materiali", m, html: materialItemHtml(m) }));
      r.artikli.forEach((a) => items.push({ group: "Artikli (podsestav)", a, html: `<span class="sw" style="background:var(--navy-bg)"></span><span class="nm mono">${esc(a.drawing_no)}</span><span class="meta">${esc(a.drawing_name)}${a.artikel_no ? " · " + esc(a.artikel_no) : ""}</span><span class="um"><span class="badge navy">RISBA</span></span>` }));
      items.push({ add: true, q, html: `+ Dodaj v bazo materialov: <b>${esc(q.toUpperCase())}</b>` });
      return items;
    },
    onPick: async (it, input) => {
      if (it.add) { materialDialog(it.q, (m) => { setMaterial(i, m); drawRows([i, "qty"]); }); return; }
      if (it.m) { setMaterial(i, it.m); drawRows([i, calcOfLine(ED.lines[i]) === "C" ? "qty" : "qty"]); return; }
      const rep = await App.api("GET", `/api/artikli/${it.a.id}/report?n=1`);
      Object.assign(ED.lines[i], { kind: "sub", child_id: it.a.id, child: { id: it.a.id, drawing_no: it.a.drawing_no, drawing_name: it.a.drawing_name, artikel_no: it.a.artikel_no, net: rep.net, gross: rep.gross },
        material: null, material_id: null, naziv: "", mat_text: "", flag: "", length: null, width: null, d_out: null, d_in: null, corr: null, corr_expr: "" });
      if (!ED.lines[i].pos) ED.lines[i].pos = nextPos();
      dirty();
      drawRows([i, "qty"]);
    },
    onCancel: (why) => (why === "blur" ? resolveTyped(i) : restoreLabel(i)),
    onEarlyTab: () => {   // as a pick from the list does: on to KOS of the same row
      const q = $(`#grid tr[data-i="${i}"] input[data-f="qty"]`);
      if (!q) return false;
      q.focus();
      return true;
    },
  };
}
function labelOf(ln) {
  return ln.kind === "sub" && ln.child ? `${ln.child.drawing_no} — ${ln.child.drawing_name || ""}` : ln.material ? ln.material.name : ln.naziv || "";
}
// Text typed into NAZIV and left without picking from the list: recognise it like an imported row
// instead of silently throwing it away.
async function resolveTyped(i) {
  const inp = $(`#grid tr[data-i="${i}"] input[data-f="naziv"]`);
  const ln = ED.lines[i];
  if (!inp || !ln) return;
  const txt = inp.value.trim();
  if (!txt || txt === labelOf(ln).trim()) return restoreLabel(i);
  let r;
  try { r = await App.api("GET", `/api/groups/test?naziv=${encodeURIComponent(txt)}&mat=${encodeURIComponent(ln.mat_text || "")}`, undefined, { quiet: true }); }
  catch { r = null; }
  if (ED.lines[i] !== ln) return;            // rows changed meanwhile
  if (r && r.material) {
    setMaterial(i, r.material);
    const gc = App.company && App.company.rules && App.company.rules.grade_check;
    if (r.status === "ambiguous" || (r.fallback && gc && gc.on)) ln.flag = "ambiguous";
  } else {
    Object.assign(ln, { kind: "mat", material: null, material_id: null, child: null, child_id: null, naziv: (r && r.naziv) || txt.toUpperCase(),
      unit_mass: ln.unit_mass || null, calc: ln.calc || "A", flag: "unknown" });
    if (!ln.pos) ln.pos = nextPos();
    dirty();
  }
  const act = document.activeElement, tr = act && act.closest && act.closest("#grid tr[data-i]");
  if (!(tr && act.dataset.f)) return drawRows();
  // what was already typed in the cell the focus went to stays as typed (no select-all that the next key would replace)
  const at = [Number(tr.dataset.i), act.dataset.f], val = act.value, typing = act.value !== act.defaultValue;
  let s0 = null, s1 = null;
  try { s0 = act.selectionStart; s1 = act.selectionEnd; } catch { /* not a text field */ }
  drawRows(at);
  const el = $(`#grid tr[data-i="${at[0]}"] input[data-f="${at[1]}"]`);
  if (el && typing) { el.value = val; try { if (s0 != null) el.setSelectionRange(s0, s1); } catch { /* ignore */ } }
}
function restoreLabel(i) {
  const inp = $(`#grid tr[data-i="${i}"] input[data-f="naziv"]`);
  const ln = ED.lines[i];
  if (!inp || !ln) return;
  inp.value = labelOf(ln);
}

// a cell holding text that is not a valid value: red, and the line keeps the reason so saving is refused
function badCell(inp, ln, key, why) {
  inp.classList.toggle("err", !!why);
  const f = key.split("_")[0];
  if (why) { ln[key] = why; inp.title = why; (ln.raw || (ln.raw = {}))[f] = inp.value; }
  else { delete ln[key]; if (ln.raw) delete ln.raw[f]; if (inp.title && key !== "corr_bad") inp.title = ""; }
}
// what a cell shows when re-drawn: the typed text while it is invalid, otherwise the value
const cellVal = (ln, f, v) => (ln.raw && ln.raw[f] != null ? ln.raw[f] : v);
const cellErr = (ln, f) => (ln.raw && ln.raw[f] != null ? " err" : "");
const BAD_KEYS = ["qty_bad", "l_bad", "w_bad", "corr_bad"];
function bindCell(inp) {
  const f = inp.dataset.f;
  const i = () => Number(inp.closest("tr").dataset.i);
  if (f === "pos") {
    inp.addEventListener("focus", () => { inp.dataset.old = ED.lines[i()].pos || ""; });
    inp.addEventListener("change", () => posEdited(i(), inp.dataset.old || "", inp.value.trim()));
  }
  inp.addEventListener("focus", () => {
    const k = i();
    if (ED.cur !== k) { $$("#grid tr.cur").forEach((t) => t.classList.remove("cur")); inp.closest("tr").classList.add("cur"); ED.cur = k; showDetail(); }
    if (f === "corr") { const ln = ED.lines[k]; inp.value = ln.corr_expr || fmtIn(ln.corr); }
    if (f !== "naziv") inp.select();
  });
  if (f === "naziv") { acAttach(inp, nazivSource(i())); inp.addEventListener("input", () => growTail(i(), !!inp.value.trim())); }
  else inp.addEventListener("input", () => {
    const k = i(), ln = ED.lines[k], v = inp.value;
    if (f === "pos") ln.pos = v;
    else if (f === "mat") ln.mat_text = v;
    else if (f === "qty") {
      const q = num(v);
      badCell(inp, ln, "qty_bad", v.trim() && (q === null || q < 0) ? (q === null ? `»${v.trim()}« ni število` : "kos ne more biti negativna") : "");
      if (!ln.qty_bad) ln.qty = q ?? 0;
    } else if (f === "l") {
      const m = v.trim().match(/^[dDøØ]\s*([^/]*)(?:\/\s*[dDøØ]?\s*(.*))?$/);   // D320 or D320/D100 (ring: outer / hole)
      if (m && calcOfLine(ln) === "B") {
        const wIn = $('input[data-f="w"]', inp.closest("tr"));
        if (!ln.d_out) { ln.d_in = null; ln.width = null; if (wIn) wIn.value = ""; }   // a plate's width is not a hole: the hole only from D320/D100
        ln.d_out = num(m[1]) || 0.000001; ln.length = null;
        if (m[2] !== undefined) { ln.d_in = num(m[2]); if (wIn) wIn.value = fmtIn(ln.d_in); }
        if (wIn) wIn.placeholder = "d";
      } else {
        if (ln.d_out) { ln.width = ln.d_in; ln.d_in = null; }
        ln.d_out = null; ln.length = num(v);
      }
      const bad = m && calcOfLine(ln) === "B" ? (m[1].trim() && num(m[1]) === null) || (m[2] && m[2].trim() && num(m[2]) === null) : v.trim() && ln.length === null;
      badCell(inp, ln, "l_bad", bad ? `»${v.trim()}« ni mera`
        : ln.d_out && ln.d_in != null && ln.d_in >= ln.d_out ? `notranji premer (${fmtIn(ln.d_in)}) mora biti manjši od zunanjega (${fmtIn(ln.d_out)})` : "");
    } else if (f === "w") {
      if (ln.d_out) ln.d_in = num(v); else ln.width = num(v);
      badCell(inp, ln, "w_bad", v.trim() && num(v) === null ? `»${v.trim()}« ni mera`
        : ln.d_out && ln.d_in != null && ln.d_in >= ln.d_out ? `notranji premer (${fmtIn(ln.d_in)}) mora biti manjši od zunanjega (${fmtIn(ln.d_out)})` : "");
    }
    else if (f === "corr") {
      try {
        const val = evalFormula(v);
        if (val != null && val < 0) throw new Error("korekcija ne more biti negativna – vpiši jo brez minusa");
        ln.corr = val;
        ln.corr_expr = v.trim().startsWith("=") ? v.trim() : "";
        inp.classList.remove("err"); inp.title = ln.corr_expr; delete ln.corr_bad; if (ln.raw) delete ln.raw.corr;
      } catch (err) { inp.classList.add("err"); inp.title = err.message; ln.corr_bad = `korekcija »${v.trim()}« – ${err.message}`; (ln.raw || (ln.raw = {})).corr = v; }
    }
    if (!isEmptyLine(ln) && !ln.pos && f !== "pos") { ln.pos = nextPos(); const pe = $('input[data-f="pos"]', inp.closest("tr")); if (pe) pe.value = ln.pos; }
    dirty();
    updateRow(k);
    growTail(k);
  });
  if (f === "corr") inp.addEventListener("blur", () => {
    const ln = ED.lines[i()];
    if (!inp.classList.contains("err")) {
      inp.value = fmtIn(ln.corr);
      inp.classList.toggle("fx", !!ln.corr_expr);
      const td = inp.parentElement;
      let mk = $(".fxmark", td);
      if (ln.corr_expr && !mk) td.insertAdjacentHTML("afterbegin", '<span class="fxmark" title="formula">ƒ</span>');
      if (!ln.corr_expr && mk) mk.remove();
    }
  });
  // Excel-like: a cell reached with the keyboard is in "enter" mode (arrows move to the next cell); a click
  // into the text, F2 or a double click puts it in "edit" mode (←/→ move the cursor inside the text first)
  inp.addEventListener("focus", () => { inp.dataset.orig = inp.value; });
  inp.addEventListener("mousedown", () => { inp.dataset.edit = "1"; });
  inp.addEventListener("dblclick", () => { inp.dataset.edit = "1"; });
  inp.addEventListener("blur", () => { delete inp.dataset.edit; });
  inp.addEventListener("keydown", (e) => cellKey(e, inp));
}

function cellKey(e, inp) {
  const k = Number(inp.closest("tr").dataset.i), f = inp.dataset.f;
  const ctrl = e.ctrlKey || e.metaKey;
  if (ctrl && e.key.toLowerCase() === "d") { e.preventDefault(); dupRow(k, f); return; }
  if (ctrl && e.key === "Delete") { e.preventDefault(); delSelected(); return; }   // only rows ticked with the checkbox
  if (ctrl && e.key.toLowerCase() === "i") { e.preventDefault(); insertRow(e.shiftKey ? k + 1 : k); return; }
  if (e.key === "Enter") {
    e.preventDefault();
    const nx = nextCell(k, f, e.shiftKey ? -1 : 1);
    if (nx) return focusCell(...(nx[0] !== k && !e.shiftKey ? [nx[0], "naziv"] : nx));
    if (!e.shiftKey) { growTail(k); if (k + 1 < ED.lines.length) focusCell(k + 1, "naziv"); }
    return;
  }
  if (e.key === "Tab" && !ctrl && !e.altKey && !nextCell(k, f, e.shiftKey ? -1 : 1)) {
    // Tab past the last cell goes to the next row instead of leaving the grid for the right panel
    if (e.shiftKey) return;
    e.preventDefault();
    growTail(k);
    if (k + 1 < ED.lines.length) focusCell(k + 1, "naziv");
    return;
  }
  if (e.altKey && !ctrl && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
    e.preventDefault();
    const last = isEmptyLine(ED.lines[ED.lines.length - 1]) ? ED.lines.length - 2 : ED.lines.length - 1;
    if (k > last || (e.key === "ArrowUp" ? k === 0 : k === last)) return;
    const up = e.key === "ArrowUp", ln = ED.lines[k];
    acClose();
    // a name typed but not yet chosen is recognised first (as when leaving the cell), then the row moves
    const go = () => { const at = ED.lines.indexOf(ln); if (at >= 0) moveLines([at], up ? at - 1 : at + 2, f); };
    if (f === "naziv" && inp.value.trim() !== labelOf(ln).trim()) resolveTyped(k).then(go); else go();
    return;
  }
  if (e.altKey || ctrl) return;
  // (while the material list under NAZIV is open, ↑/↓ choose in the list – handled there before this)
  if (e.key === "ArrowDown") { e.preventDefault(); growTail(k); if (k + 1 < ED.lines.length) focusCell(k + 1, f); return; }
  if (e.key === "ArrowUp") { e.preventDefault(); if (k > 0) focusCell(k - 1, f); return; }
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    const dir = e.key === "ArrowRight" ? 1 : -1, len = inp.value.length;
    const a = inp.selectionStart, b = inp.selectionEnd, all = a === 0 && b === len;
    const edge = a === b && (dir < 0 ? a === 0 : a === len);
    if (!inp.dataset.edit || all || edge) {
      const nx = nextCell(k, f, dir);
      e.preventDefault();
      if (nx && nx[0] === k) focusCell(k, nx[1]);   // stays in the row, like Excel at the last column
    }
    return;
  }
  if (e.key === "F2") {   // edit the text: cursor to the end, ←/→ now move inside it
    e.preventDefault();
    inp.dataset.edit = "1";
    inp.setSelectionRange(inp.value.length, inp.value.length);
    return;
  }
  if (e.key === "Escape" && inp.dataset.orig !== undefined && inp.value !== inp.dataset.orig) {
    // undo what was typed in this cell since it was entered
    e.preventDefault();
    inp.value = inp.dataset.orig;
    if (f === "naziv") restoreLabel(k);
    else inp.dispatchEvent(new Event("input"));
    inp.select();
  }
}
// focus a cell; if it can't be used in that row (e.g. ŠIR. for a bar), the nearest usable one in that row
function focusCell(i, f) {
  const usable = (fl) => { const el = $(`#grid tr[data-i="${i}"] input[data-f="${fl}"]`); return el && !el.disabled ? el : null; };
  let el = usable(f);
  if (!el) {
    const at = FIELDS.indexOf(f);
    for (let d = 1; d < FIELDS.length && !el; d++) el = usable(FIELDS[at - d]) || usable(FIELDS[at + d]);
  }
  if (el) { el.focus(); el.select(); delete el.dataset.edit; }
}
function nextCell(i, f, dir) {
  let idx = FIELDS.indexOf(f) + dir;
  while (i >= 0 && i < ED.lines.length) {
    while (idx >= 0 && idx < FIELDS.length) {
      const el = $(`#grid tr[data-i="${i}"] input[data-f="${FIELDS[idx]}"]`);
      if (el && !el.disabled) return [i, FIELDS[idx]];
      idx += dir;
    }
    i += dir; idx = dir > 0 ? 0 : FIELDS.length - 1;
  }
  return null;
}
// ---- position numbers: "3" or split positions "2a", "2b" (one part of the drawing in several rows)
const parsePos = (p) => { const m = String(p || "").trim().match(/^(\d+)\s*([a-zA-Z]?)$/); return m ? { n: parseInt(m[1], 10), x: m[2].toLowerCase() } : null; };
const fmtPos = (n, x) => String(n) + (x || "");
const nextLetter = (x) => String.fromCharCode(x.charCodeAt(0) + 1);
function setPos(j, v) {
  ED.lines[j].pos = v;
  const el = $(`#grid tr[data-i="${j}"] input[data-f="pos"]`);
  if (el && document.activeElement !== el) el.value = v;
}

// insert a forgotten row: it takes the position of the row it is put in front of and everything below moves
// one down (3 → 4, 3a → 4a). Inside a split position (between 2a and 2b) it becomes 2b and 2b → 2c.
function insertRow(at) {
  const here = parsePos((ED.lines[at] || {}).pos), prev = parsePos((ED.lines[at - 1] || {}).pos);
  let newPos, moved = 0;
  if (here && here.x && prev && prev.n === here.n) {
    if (ED.lines.some((l) => { const q = parsePos(l.pos); return q && q.n === here.n && q.x === "z"; })) { toast(`Pozicija ${here.n} ima že vse črke do z.`, true); return; }
    newPos = fmtPos(here.n, here.x);
    ED.lines.forEach((l, j) => { const q = parsePos(l.pos); if (j >= at && q && q.n === here.n && q.x >= here.x) { setPos(j, fmtPos(q.n, nextLetter(q.x))); moved++; } });
  } else {
    const n = here ? here.n : prev ? prev.n + 1 : parseInt(nextPos(), 10);
    newPos = String(n);
    ED.lines.forEach((l, j) => { const q = parsePos(l.pos); if (j >= at && q && q.n >= n) { setPos(j, fmtPos(q.n + 1, q.x)); moved++; } });
  }
  const ln = emptyLine();
  ln.pos = newPos;
  ED.lines.splice(at, 0, ln);
  dirty();
  drawRows([at, "naziv"]);
  if (moved) toast(`Vstavljena poz. ${newPos} · ${moved} pozicij pod njo premaknjenih.`);
}

// position typed by hand. Changing 3 → 2b makes this row part of position 2: the plain "2" becomes "2a",
// and because nothing is left at 3, everything after closes the gap (4 → 3, 5 → 4 …).
function posEdited(k, oldV, newV) {
  let nw = parsePos(newV);
  const od = parsePos(oldV);
  if (nw) { const v = fmtPos(nw.n, nw.x); if (v !== newV) setPos(k, v); ED.lines[k].pos = v; newV = v; }   // "2B" → "2b"
  if (oldV === newV) return;
  const msgs = [];
  const others = () => ED.lines.map((l, j) => [j, parsePos(l.pos)]).filter(([j, q]) => j !== k && q);
  // 1. the old number is left empty → everything after it closes the gap
  if (od && !od.x && (!nw || nw.n !== od.n) && !others().some(([, q]) => q.n === od.n)) {
    let moved = 0;
    others().forEach(([j, q]) => { if (q.n > od.n) { setPos(j, fmtPos(q.n - 1, q.x)); moved++; } });
    if (moved) msgs.push(`${moved} pozicij za ${od.n} pomaknjenih za 1 nazaj`);
  }
  if (nw && nw.x) {
    // 2a. part of a split position: the plain row of that number becomes "a"
    const group = () => others().filter(([, q]) => q.n === nw.n);
    group().filter(([, q]) => !q.x).forEach(([j]) => {
      const used = new Set(group().map(([, q]) => q.x).filter(Boolean));
      let x = "a"; while (used.has(x) && x < "z") x = nextLetter(x);
      setPos(j, fmtPos(nw.n, x)); msgs.push(`${nw.n} → ${nw.n}${x}`);
    });
    // a letter that is already taken: the typed row gets it, the others move one letter on
    if (group().some(([, q]) => q.x === nw.x)) {
      const after = group().filter(([, q]) => q.x >= nw.x);
      if (after.some(([, q]) => q.x === "z")) { toast(`Pozicija ${nw.n} ima že vse črke do z.`, true); }
      else { after.forEach(([j, q]) => setPos(j, fmtPos(nw.n, nextLetter(q.x)))); msgs.push(`${after.length} delov ${nw.n} pomaknjenih za eno črko`); }
    }
  } else if (nw) {
    const group = others().filter(([, q]) => q.n === nw.n);
    if (group.some(([, q]) => q.x)) {
      // 2b. plain number into a split position → next free letter of that position
      const used = new Set(group.map(([, q]) => q.x));
      let x = "a"; while (used.has(x) && x < "z") x = nextLetter(x);
      if (!used.has(x)) { setPos(k, fmtPos(nw.n, x)); msgs.push(`${newV} → ${nw.n}${x}`); }
    } else if (group.length) {
      // 2c. number already used → this row takes it, that one and all after move one down
      let moved = 0;
      others().forEach(([j, q]) => { if (q.n >= nw.n) { setPos(j, fmtPos(q.n + 1, q.x)); moved++; } });
      if (moved) msgs.push(`${moved} pozicij od ${nw.n} naprej pomaknjenih za 1 naprej`);
    }
  }
  dirty();
  if (msgs.length) toast("Pozicije: " + msgs.join(" · "));
}
function addRow(at, f = "naziv") { const ln = emptyLine(); ln.pos = nextPos(); ED.lines.splice(at, 0, ln); dirty(); drawRows([at, f]); }
function dupRow(i, f) { const c = JSON.parse(JSON.stringify(ED.lines[i])); delete c.id; c.pos = nextPos(); ED.lines.splice(i + 1, 0, c); dirty(); drawRows([i + 1, f || "pos"]); }

function updateRow(i) {
  const tr = $(`#grid tr[data-i="${i}"]`);
  if (!tr) return;
  const net = lineMass(ED.lines[i]).net, nc = $("[data-net]", tr);
  nc.textContent = fmt(net, 3);
  nc.classList.toggle("neg", net < 0);
  nc.title = net < 0 ? negWhy(ED.lines[i]) : "";
  const st = $(".ehead .status");
  if (st) st.outerHTML = artStatus();   // "V redu" / "N za preveriti" follows what is typed
  updateTotals();
  if (i === ED.cur) showDetail();
}
function updateTotals() {
  let n = 0, g = 0;
  for (const ln of ED.lines) { const r = lineMass(ln); n += r.net; g += r.gross; }
  $("#t_net").textContent = fmt(n, 2);
  $("#t_gross").textContent = fmt(g, 2);
}
function showDetail() {
  const ln = ED.lines[ED.cur], el = $("#detail");
  if (!el) return;
  if (!ln || (!ln.material && !ln.child && !ln.naziv)) { el.innerHTML = `<span class="muted">Vpiši material: npr. <span class="mono">pl 10 h</span>, <span class="mono">ipe 180</span>, ali številko risbe za podsestav.</span>`; return; }
  const { gross } = lineMass(ln);
  if (ln.kind === "sub" && ln.child) {
    el.innerHTML = `<b>Poz. ${esc(ln.pos)}</b><span>Podsestav <a href="#/artikel/${ln.child.id}">${esc(ln.child.drawing_no)}</a> ${esc(ln.child.drawing_name || "")}</span><span>masa kosa ${fmt(ln.child.net, 2)} kg</span>`;
    return;
  }
  const m = ln.material;
  el.innerHTML = `<b>Poz. ${esc(ln.pos)}</b>
    <span>${esc(m ? m.name : ln.naziv)}${m && m.alt ? ` <span class="mono" style="opacity:.75">(${esc(m.alt)})</span>` : ""}${ln.mat_text ? " · " + esc(ln.mat_text) : m && m.mat_short ? " · " + esc(m.mat_short) : ""}</span>
    ${m ? `<span>IDENT <b class="mono">${esc(m.ident || "—")}</b></span><span>${fmt(m.unit_mass, 3)} ${UNIT[m.calc]}</span><span>izmet ${fmt((m.scrap || 0) * 100, 1)} %</span>` : `<span class="badge bad">ni v bazi</span>`}
    <span>bruto ${fmt(gross, 3)} kg${m && m.calc === "B" && ln.qty && wholeSheetGross(ln, m, lineMass(ln).net / ln.qty * (1 + (m.scrap || 0)), lineMass(ln).net / ln.qty).on ? ` <span class="badge navy" title="kos zasede večino table – bruto je cela tabla (Nastavitve → Posebna pravila)">cela tabla</span>` : ""}</span>
    ${ln.corr_expr ? `<span>korekcija <span class="mono">${esc(ln.corr_expr)}</span> = ${fmt(ln.corr, 0)}</span>` : ""}
    ${ln.note ? `<span class="badge warn wrap">${esc(ln.note)}</span>` : ""}`;
}

// ---------------------------------------------------------------- right panel
async function renderRight() {
  const box = $("#rbody");
  if (!box) return;
  const a = ED.a;
  if (ED.tab === "uvoz") return renderArtImport(box);
  if (ED.tab === "risba") {
    const pdf = (a.attachments || []).find((x) => /\.pdf$/i.test(x.filename));
    box.innerHTML = `
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:10px">
        <b>Priponke</b><span style="flex:1"></span>
        ${a.id ? `<label class="btn sm">+ Dodaj datoteko<input type="file" hidden id="att_f"></label>` : `<span class="small muted">najprej shrani artikel</span>`}
      </div>
      ${(a.attachments || []).length ? `<table class="t">${a.attachments.map((x) => `<tr><td><a href="/api/attachments/${x.id}">${esc(x.filename)}</a></td><td class="small muted">${esc((x.uploaded || "").replace("T", " ").slice(0, 16))} · ${esc(x.who)}</td></tr>`).join("")}</table>` : `<div class="empty-r">Ni priponk.${App.company && App.company.files.keep_imports ? " Uvožena risba ali preglednica se shrani sem samodejno." : " Datoteke iz uvoza se ne shranjujejo (Nastavitve). Sem lahko ročno dodaš npr. novo revizijo ali STEP."}</div>`}
      ${pdf ? `<iframe title="Predogled PDF" src="/api/attachments/${pdf.id}?inline=1" style="width:100%;height:520px;border:1px solid var(--line);border-radius:8px;margin-top:10px"></iframe>`
        : (a.attachments || []).length ? `<p class="small muted">Predogled DWG/DXF bo v naslednji različici – datoteko odpreš s klikom.</p>` : ""}`;
    const f = $("#att_f");
    if (f) f.onchange = async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      try {
        await App.api("POST", `/api/artikli/${a.id}/attachments?filename=${encodeURIComponent(file.name)}`, file);
        // refresh only the attachment list and history; unsaved header and line edits stay as they are
        const fresh = await App.api("GET", "/api/artikli/" + a.id);
        ED.a.attachments = fresh.attachments;
        ED.a.history = fresh.history;
      } catch { /* App.api already showed the error */ }
      renderRight();
    };
    return;
  }
  if (ED.tab === "poraba") {
    if (ED.dirty) { box.innerHTML = `<div class="empty-r"><b>Najprej shrani</b>Poraba se izračuna iz shranjene kosovnice.</div>`; return; }
    box.innerHTML = `<div class="muted">Računam…</div>`;
    const r = await App.api("GET", `/api/artikli/${a.id}/report?n=${ED.count}`);
    box.innerHTML = porabaHtml(r, "Število kosov");
    bindPoraba(box, r, async (n) => { ED.count = n; renderRight(); }, () => download(`/api/artikli/${a.id}/export.xlsx?n=${ED.count}${exportQuery()}`),
      () => window.open(`#/tisk/artikel/${a.id}/poraba/${ED.count}`, "_blank"));
    return;
  }
  // uporaba
  box.innerHTML = `
    <h3 style="margin:0 0 6px;font-size:13px">Uporabljen v naročilih</h3>
    ${a.used_in_nar.length ? `<table class="t">${a.used_in_nar.map((n) => `<tr class="click" onclick="location.hash='#/narocilo/${n.id}'"><td class="mono"><b>${esc(narNo(n))}</b></td><td>${esc(n.name)}</td><td>${isOffer(n) ? '<span class="badge warn">ponudba</span>' : n.status === "potrjeno" ? '<span class="badge navy">potrjeno</span>' : ""}</td><td class="num">${fmt(n.qty, 0)}×</td></tr>`).join("")}</table>` : `<p class="small muted">Še ni v nobenem naročilu.</p>`}
    <h3 style="margin:14px 0 6px;font-size:13px">Uporabljen v drugih artiklih</h3>
    ${a.used_in_art.length ? `<table class="t">${a.used_in_art.map((p) => `<tr class="click" onclick="location.hash='#/artikel/${p.id}'"><td class="mono"><b>${esc(p.drawing_no)}</b></td><td>${esc(p.drawing_name)}</td><td class="num">${fmt(p.qty, 0)}×</td></tr>`).join("")}</table>` : `<p class="small muted">—</p>`}
    <h3 style="margin:14px 0 6px;font-size:13px">Zgodovina</h3>
    <ul style="margin:0;padding-left:18px;font-size:13px;color:var(--ink-2);display:flex;flex-direction:column;gap:3px">
      ${(a.history || []).map((h) => `<li>${esc((h.at || "").replace("T", " ").slice(0, 16))} · ${esc(h.who || "—")} · ${esc(h.text)}</li>`).join("") || "<li>—</li>"}
    </ul>`;
}

function porabaHtml(r, label, extra = "") {
  const noIdent = r.materials.filter((m) => !m.ident).length, C = pcols(), d = kgDec();
  const buy = C.has("buy") && r.materials.some(purchaseRound);
  const head = [C.has("mat") && "<th>Mat.</th>", C.has("ident") && "<th>IDENT</th>", C.has("net") && '<th class="num">Neto kg</th>',
    C.has("gross") && '<th class="num">Bruto kg</th>', C.has("qty") && '<th class="num" title="bruto v enotah nabave">Za nabavo</th>',
    buy && '<th class="num" title="zaokroženo na cele palice / table (Nastavitve → Izračun)">Kupiti</th>',
    C.has("stock") && `<th class="num" title="${r.stock ? `zaloga iz SAOP, datoteka ${esc(fmtWhen(r.stock.file_time))}${r.stock.subtract_other ? " – brez potreb drugih potrjenih naročil" : ""}` : "zaloga iz SAOP (Nastavitve → Zaloga SAOP)"}">${r.stock && r.stock.subtract_other ? "Prosto" : "Zaloga"}${r.stock && r.stock.stale ? ' <span class="badge warn" title="datoteka z zalogo je stara">stara</span>' : ""}</th>`].filter(Boolean).join("");
  return `
    <div class="stats">
      <label class="fl lc">${label}<input class="f num" id="p_n" value="${fmtIn(r.count)}" style="width:80px"></label>
      <div class="stat"><div class="v">${fmt(r.net, d)} kg</div><div class="l">neto</div></div>
      <div class="stat"><div class="v">${fmt(r.gross, d)} kg</div><div class="l">bruto z izmetom</div></div>
      <span style="margin-left:auto;display:flex;gap:6px"><button class="btn sm" id="p_pr">Natisni</button><button class="btn sm" id="p_x">Izvoz</button></span>
    </div>
    ${extra}
    ${r.issues.length ? `<div class="issues"><b>Za preveriti (${r.issues.length})</b><ul>${r.issues.slice(0, 30).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
    <div style="overflow-x:auto"><table class="t ptab">
      <tr><th>Naziv</th>${head}</tr>
      ${r.materials.map((m) => `<tr><td><span style="display:inline-block;width:4px;height:14px;border-radius:2px;vertical-align:middle;margin-right:6px;background:${m.color || "transparent"}"></span>${esc(m.name)}</td>
        ${C.has("mat") ? `<td>${matChip(m.mat, m.color)}</td>` : ""}${C.has("ident") ? `<td class="mono">${m.ident ? esc(m.ident) : '<span class="badge warn">—</span>'}</td>` : ""}
        ${C.has("net") ? `<td class="num">${fmt(m.net, d)}</td>` : ""}${C.has("gross") ? `<td class="num">${fmt(m.gross, d)}</td>` : ""}
        ${C.has("qty") ? `<td class="num"><b>${fmt(m.gross_qty, m.unit === "m²" ? 3 : 2)} ${m.unit}</b></td>` : ""}
        ${buy ? `<td class="num small">${esc(purchaseRound(m))}</td>` : ""}${C.has("stock") ? `<td class="num">${stockCell(m, r.stock)}</td>` : ""}</tr>`).join("")}
    </table></div>
    <div class="small" style="border-top:1px solid var(--line-2);margin-top:10px;padding-top:10px;color:var(--ink-2)">
      Cena zvarjenca: vari <input class="f num" id="w_p" value="${fmtIn(App.company ? App.company.calc.weld_pct : 1.5)}" style="width:50px;padding:2px 6px"> % ·
      <input class="f num" id="w_c" value="${fmtIn(App.company ? App.company.calc.weld_eur : 3.5)}" style="width:58px;padding:2px 6px"> €/kg → <b id="w_out"></b>
      ${noIdent ? ` · <span class="badge warn">${noIdent} materialov brez IDENT</span>` : ""}
    </div>`;
}
function bindPoraba(box, r, onN, onX, onP) {
  let t;
  $("#p_n", box).oninput = (e) => { clearTimeout(t); t = setTimeout(() => onN(num(e.target.value) || 1), 400); };
  $("#p_x", box).onclick = onX;
  $("#p_pr", box).onclick = onP;
  const weld = () => { const p = (num($("#w_p", box).value) || 0) / 100, c = num($("#w_c", box).value) || 0, m = r.net * (1 + p); $("#w_out", box).textContent = `${fmt(m, 2)} kg · ${fmt(m * c, 2)} €`; };
  $("#w_p", box).oninput = $("#w_c", box).oninput = weld;
  weld();
}

// ---------------------------------------------------------------- import review (artikel)
// ---------------------------------------------------------------- laser-part DXF files → exact areas in the kosovnica
const dkey = (s) => String(s || "").toUpperCase().replace(/[\s\-_]+/g, "");
// sheet thickness and material from the folder the part file came from: "5 mm", "PL 5", "INOX 3", "Hardox 8mm"
function folderThick(folder) {
  const f = String(folder || "");
  const m = f.match(/(\d+(?:[.,]\d+)?)\s*mm\b/i) || f.match(/(?:^|[\s_-])(?:PL|PLO[ČC]EVINA|DEB(?:ELINA)?\.?|T)\s*[-_ ]?\s*(\d+(?:[.,]\d+)?)/i) || f.match(/^\s*(\d+(?:[.,]\d+)?)\s*$/)
    || (folderGroup(f) && f.match(/(?:^|[\s_-])(\d+(?:[.,]\d+)?)\s*$/));   // "8 mm", "PL 5", "3", "INOX 3" – not "TRANSPORTER 2" or "1561-12-13"
  return m ? num(m[1]) : null;
}
function folderGroup(folder) {
  const f = " " + String(folder || "").toUpperCase().replace(/[_-]+/g, " ") + " ";
  return ((App.meta && App.meta.groups) || []).find((g) => !g.is_default && (g.words || []).some((w) => String(w).length >= 3 && f.includes(" " + String(w).toUpperCase() + " "))) || null;
}
const plThick = (name) => { const m = String(name || "").match(/^PL\s+(\d+(?:[.,]\d+)?)(.*)$/i); return m ? { t: num(m[1]), rest: m[2] } : null; };
function plName(t, g) {
  const base = "PL " + fmtIn(t), sfx = g && g.suffix ? String(g.suffix).toUpperCase() : "";
  return !sfx ? base : sfx.startsWith("-") ? base + sfx : base + " " + sfx;
}
// thickness / material wanted for one file: typed in the row > folder name > "Debelina za vse"
function partSheet(o, thickOver, r) {
  const over = (thickOver || {})[r.k];
  const t = over != null ? over : folderThick(r.f.folder) ?? o.thick ?? null;
  const g = folderGroup(r.f.folder) || ((App.meta && App.meta.groups) || []).find((x) => x.name === o.group) || null;
  return { t, g };
}

// which drawing a set of part files is for: the artikel's number, or (new artikel) the drawing most files belong to
function partsTarget(parts, drawingNo) {
  let drawing = dkey(drawingNo);
  if (!drawing) {
    const cnt = {};
    parts.forEach((f) => { if (f.name) cnt[dkey(f.name.drawing_no)] = (cnt[dkey(f.name.drawing_no)] || 0) + 1; });
    drawing = Object.keys(cnt).sort((a, b) => cnt[b] - cnt[a])[0] || "";
  }
  return drawing;
}
// what each file will do to a kosovnica (computed on the given lines, nothing changed yet).
// files: [{k, f}] all for one drawing; returns rows with action update / split / copy / new and the line index
function planPartFiles(files, lines, o, thickOver) {
  const used = new Set(), renamed = new Map();
  const rows = files.map(({ k, f }) => {
    const r = { k, f, name: f.name, geo: f.geo, error: f.error || "", action: "", line: -1, warn: [] };
    if (!f.name) r.error = r.error || "Ime ni v obliki RISBA_P1_3KOS";
    return r;
  });
  // exact position first, then split positions (1 → 1a, 1b …), then new lines
  const posOf = (l) => String(l.pos || "").trim().toLowerCase();
  rows.filter((r) => r.geo && r.name).sort((a, b) => a.name.n - b.name.n || a.name.x.localeCompare(b.name.x)).forEach((r) => {
    const want = r.name.pos;
    const i = lines.findIndex((l, j) => !used.has(j) && posOf(l) === want && !isEmptyLine(l));
    if (i >= 0) { r.action = "update"; r.line = i; used.add(i); return; }
    if (r.name.x) {
      const base = lines.findIndex((l) => posOf(l) === String(r.name.n) && !isEmptyLine(l));
      if (base >= 0 && !used.has(base) && !renamed.has(base)) { r.action = "split"; r.line = base; renamed.set(base, want); used.add(base); return; }
      if (base >= 0 || [...renamed.keys()].some((j) => String(parsePos(lines[j].pos)?.n) === String(r.name.n))) {
        const src = base >= 0 ? base : [...renamed.keys()].find((j) => String(parsePos(lines[j].pos)?.n) === String(r.name.n));
        r.action = "copy"; r.line = src; return;
      }
    }
    r.action = "new";
  });
  // the same position twice (e.g. "X_P1.dxf" and its copy "X_P1 (1).dxf"): only the first one is used
  const firstOf = {};
  rows.filter((r) => r.geo && r.name).forEach((r) => {
    if (firstOf[r.name.pos]) { r.error = `pozicija ${r.name.pos} je že v ${firstOf[r.name.pos]} – podvojena datoteka?`; r.action = ""; r.line = -1; }
    else firstOf[r.name.pos] = r.f.filename;
  });
  rows.forEach((r) => {
    if (!r.geo || !r.name || r.error) return;
    r.sheet = partSheet(o, thickOver, r);
    const ln = r.line >= 0 ? lines[r.line] : null;
    const cur = ln && ln.material ? plThick(ln.material.name) : null;
    if (cur && r.sheet.t != null && Math.abs(cur.t - r.sheet.t) > 1e-9)
      r.warn.push(`kosovnica: ${ln.material.name}, mapa: ${fmtIn(r.sheet.t)} mm${o.swap ? ` → zamenjam v PL ${fmtIn(r.sheet.t)}${cur.rest}` : ""}`);
    if (!ln) return;
    const c = calcOfLine(ln);
    if (ln.material && c !== "B") r.warn.push(`${ln.material.name} se ne računa po površini (izračun ${c}) – mere niso vpisane`);
    if (r.name.qty != null && r.action === "update" && Number(ln.qty) !== r.name.qty && !isPlaceholder(ln))
      r.warn.push(`kosovnica ima ${fmtIn(ln.qty)} kos, datoteka ${r.name.qty}${o.qty ? " – vzame datoteko" : " – označi »preveri«"}`);
  });
  return rows;
}
function planParts(p) {
  const o = p.opts || (p.opts = partOpts());
  const drawing = partsTarget(p.parts, ED.a.drawing_no);
  p.target = drawing;
  // a mirrored part (…ZR) is cut from the files of its base drawing (1602-01-08_P1_2KOS for 1602-01-08ZR) – except
  // positions with a file of their own (1602-01-08ZR_P3_1KOS: asymmetric / engraved), where the base file is base-only
  const base = mirrorBase(ED.a.drawing_no), bkey = base ? dkey(base) : "";
  const zkey = base ? dkey(ED.a.drawing_no) : dkey((ED.a.drawing_no || drawing) + "ZR");
  const ownZr = new Set(p.parts.filter((f) => f.name && dkey(f.name.drawing_no) === zkey).map((f) => f.name.pos));
  const mine = [], others = [];
  p.parts.forEach((f, k) => {
    const fk = f.name ? dkey(f.name.drawing_no) : "";
    const isBaseFile = bkey && fk === bkey;
    if (isBaseFile && ownZr.has(f.name.pos)) { others.push({ k, f }); return; }   // this position has its own ZR file
    (f.name && drawing && fk !== drawing && !isBaseFile ? others : mine).push({ k, f });
  });
  const shared = ({ f }) => f.name && (bkey ? dkey(f.name.drawing_no) === bkey : !ownZr.has(f.name.pos));
  p.zrAsk = !!bkey && mine.some(shared) || !!p.zrPair;
  if (o.zrHalf == null) o.zrHalf = p.zrAsk;
  // per file: "half" (shared with the mirrored part) / "full" / "no" (belongs only to the other drawing) – naming differs
  p.zrMode = p.zrMode || {};
  p.zrDefault = (x) => (shared(x) ? "half" : "full");
  const zm = (x) => (p.zrAsk && o.zrHalf ? p.zrMode[x.k] || p.zrDefault(x) : "full");
  const notMine = mine.filter((x) => zm(x) === "no");
  const use = mine.filter((x) => zm(x) !== "no").map((x) => (zm(x) === "half" && x.f.name && x.f.name.qty != null
    ? { k: x.k, f: { ...x.f, name: { ...x.f.name, qty: x.f.name.qty / 2 }, zrOdd: x.f.name.qty % 2 !== 0 } } : x));
  const rows = planPartFiles(use, ED.lines, o, p.thickOver)
    .concat(planPartFiles(notMine, [], o, p.thickOver).map((r) => Object.assign(r, { error: r.error || "samo za drugo risbo (izbira ZR)", action: "", line: -1 })));
  rows.forEach((r) => { if (r.f.zrOdd && o.zrHalf) r.warn.push(`${r.f.name.qty * 2} kos ni deljivo z 2 (osnovna + ZR) – preveri`); });
  return rows.concat(others.map(({ k, f }) => ({ k, f, name: f.name, other: true, warn: [] })));
}
// partActionHtml: what a planned row will do, for the review tables
function partActionHtml(r, lines) {
  if (r.error) return `<span style="color:var(--bad)">${esc(r.error)}</span>`;
  const ln = lines[r.line];
  const nm = ln ? esc(labelOf(ln) || "—") : "";
  return { update: `posodobi poz. <b>${esc(ln && ln.pos)}</b> · ${nm}`, split: `poz. <b>${esc(ln && ln.pos)}</b> → <b>${esc(r.name.pos)}</b> · ${nm}`,
    copy: `nova vrstica <b>${esc(r.name.pos)}</b> · ${nm} (kot poz. ${esc(ln && ln.pos)})`,
    new: `nova vrstica <b>${esc(r.name.pos)}</b> · ${r.sheet && r.sheet.t != null ? `<b>${esc(plName(r.sheet.t, r.sheet.g))}</b>` : `<span style="color:var(--bad)">izberi material (ali vpiši debelino)</span>`}` }[r.action] || "";
}
// write the chosen rows into the lines (areas, split positions, new lines, materials by thickness)
async function applyPartRows(sel, lines, o, found = {}) {
  sel = sel.slice().sort((a, b) => a.name.n - b.name.n || a.name.x.localeCompare(b.name.x));   // 1a, 1b, 1c in order
  const want = new Map();   // line object → material name
  const lookup = async (name) => {
    if (name in found) return found[name];
    let r = null;
    try { r = (await App.api("GET", "/api/materials?limit=20&q=" + encodeURIComponent(name), undefined, { quiet: true })).items.find((m) => m.name.toUpperCase().replace(/\s+/g, " ") === name.toUpperCase()); } catch { r = null; }
    return (found[name] = r || null);
  };
  const add = [], skipped = [];
  let marked = 0;
  for (const r of sel) {
    const v = partValues(r, o), src = r.line >= 0 ? lines[r.line] : null;
    const dims = (ln) => { if (!ln.material || calcOfLine(ln) === "B") { const { area, ...rest } = v; Object.assign(ln, rest); } };
    // the file name goes into the note; a note already written there stays
    const note = (ln) => {
      const t = `DXF ${r.f.filename}`;
      ln.note = !ln.note || /^DXF /.test(ln.note) ? t : ln.note.includes(t) ? ln.note : `${ln.note} · ${t}`.slice(0, 480);
      ln.source = "DXF";
    };
    const sh = r.sheet || {}, swapTo = (ln) => {
      const cur = ln.material && plThick(ln.material.name);
      if (o.swap && cur && sh.t != null && Math.abs(cur.t - sh.t) > 1e-9) want.set(ln, ("PL " + fmtIn(sh.t) + cur.rest).trim());
    };
    if (r.action === "update" || r.action === "split") {
      const ln = lines[r.line];
      if (r.action === "split") ln.pos = r.name.pos;
      if (o.dims !== false) dims(ln);
      note(ln); swapTo(ln);
      if (!ln.material && !ln.child && sh.t != null) want.set(ln, plName(sh.t, sh.g));   // line still without material: the folder's sheet
      else if (!ln.material && !ln.child && !ln.naziv) Object.assign(ln, { naziv: "IZBERI MATERIAL", flag: "unknown", calc: "B" });   // empty position, no thickness known
      if (o.qty && r.name.qty != null) ln.qty = r.name.qty;
      else if (r.name.qty != null && ln.qty != null && Math.abs(Number(ln.qty) - r.name.qty) > 1e-9 && !isPlaceholder(ln)) {
        // pieces not taken from the file: a different count in the file name is pointed out (wrong folder, wrong name?)
        ln.flag = "ambiguous";
        ln.note = `${ln.note} · DXF ${fmtIn(r.name.qty)} kos, kosovnica ${fmtIn(ln.qty)} kos – preveri`.slice(0, 480);
        marked++;
      }
    } else if (o.newPos === false) {
      skipped.push(r.name.pos);      // a position the kosovnica doesn't have: not added (only sizes of the existing ones)
    } else {
      const ln = src ? { ...JSON.parse(JSON.stringify(src)), id: undefined } : emptyLine();
      if (!src) {
        Object.assign(ln, { naziv: "IZBERI MATERIAL", flag: "unknown", calc: "B" });
        if (sh.t != null) want.set(ln, plName(sh.t, sh.g));
      } else {
        swapTo(ln);
        if (!ln.material && !ln.child && sh.t != null) want.set(ln, plName(sh.t, sh.g));
        else if (!ln.material && !ln.child && !ln.naziv) Object.assign(ln, { naziv: "IZBERI MATERIAL", flag: "unknown", calc: "B" });
      }
      ln.pos = r.name.pos;
      ln.qty = r.name.qty != null ? r.name.qty : 1;
      dims(ln); note(ln);
      add.push({ ln, after: src });
    }
  }
  for (const [ln, name] of want) {
    const m = await lookup(name);
    if (m) {
      const g = App.groupOf(m.name) || {};
      Object.assign(ln, { kind: "mat", material: { id: m.id, name: m.name, ident: m.ident, unit_mass: m.unit_mass, calc: m.calc, scrap: m.scrap, mat_short: m.mat_short,
        alt: m.alt || "", category: m.category || "", color: g.color || "" }, material_id: m.id, naziv: m.name, unit_mass: null, calc: null, flag: "" });
    } else Object.assign(ln, { material: null, material_id: null, naziv: name, calc: "B", flag: "unknown" });   // not in the base: red, "+ dodaj"
  }
  // new lines go right after the position they belong to (1a, 1b next to each other), others at the end
  for (const { ln, after } of add) {
    const tail = lines.length && isEmptyLine(lines[lines.length - 1]) ? lines.length - 1 : lines.length;
    let at = tail;
    if (after) {
      const n = parsePos(after.pos)?.n;
      let j = lines.indexOf(after);
      while (j + 1 < tail && parsePos(lines[j + 1].pos)?.n === n) j++;
      at = j + 1;
    }
    lines.splice(at, 0, ln);
  }
  if (o.fill !== false) fillPositions(lines);
  return { n: sel.length - skipped.length, skipped, marked };
}
// positions 1 … the last one all get a row: a missing number becomes a row with only the position (to fill in by hand)
const FILL_MAX = 150;
function isPlaceholder(l) { return l.kind !== "sub" && !l.material && !l.child && !l.naziv && !!String(l.pos || "").trim(); }
function fillPositions(lines) {
  const have = new Set(), nums = lines.map((l) => parsePos(l.pos)).filter(Boolean);
  nums.forEach((p) => have.add(p.n));
  const max = nums.length ? Math.max(...nums.map((p) => p.n)) : 0;
  if (max > FILL_MAX) return 0;
  let added = 0;
  for (let n = 1; n < max; n++) {
    if (have.has(n)) continue;
    const ln = emptyLine(); ln.pos = String(n);
    const tail = lines.length && isEmptyLine(lines[lines.length - 1]) ? lines.length - 1 : lines.length;
    // right after the last row with a smaller position (keeps 1a, 1b … together; works on an unsorted list too)
    let last = -1;
    lines.forEach((l, j) => { const q = parsePos(l.pos); if (j < tail && q && q.n < n) last = j; });
    const first = lines.findIndex((l, j) => j < tail && parsePos(l.pos));
    lines.splice(last >= 0 ? last + 1 : first >= 0 ? first : tail, 0, ln);
    added++;
  }
  return added;
}
// Nastavitve → Posebna pravila → Luknje v DXF pozicijah: subtract on/off and how much of the hole area
const holeRule = () => { const r = App.company && App.company.rules && App.company.rules.dxf_holes; return r || { on: true, pct: 100 }; };
// what a DXF import takes into positions already in the kosovnica (remembered on this computer): sizes (dims, with the
// area correction), pieces from the file name (qty), the sheet's thickness as material (swap), new positions (newPos)
function partOpts() {
  let c = {};
  try { c = JSON.parse(lsGet("kos_impcols_parts", "{}")) || {}; } catch { c = {}; }
  return { holes: holeRule().on, qty: c.qty ?? true, thick: null, group: "", swap: c.swap ?? false, fill: true, dims: c.dims ?? true, newPos: c.newPos ?? true };
}
const savePartCols = (o) => lsSet("kos_impcols_parts", JSON.stringify({ qty: o.qty, swap: o.swap, dims: o.dims, newPos: o.newPos }));
function partValues(r, o) {
  const g = r.geo, L = Math.round(g.length * 10) / 10, W = Math.round(g.width * 10) / 10;
  const area = g.area - (o.holes ? g.holes.reduce((s, h) => s + h, 0) * (holeRule().pct ?? 100) / 100 : 0);
  return { length: L, width: W, d_out: null, d_in: null, corr: Math.round((L * W - area) * 10) / 10, corr_expr: "", area };
}
function renderPartsImport(box) {
  const p = ED.imp, o = p.opts || (p.opts = partOpts());
  if (p.zrPair === undefined && ED.a.drawing_no && !mirrorBase(ED.a.drawing_no)) {
    // is there a mirrored artikel (…ZR) of this drawing? then the file quantities usually cover both
    p.zrPair = false;
    const zr = dkey(ED.a.drawing_no + "ZR");
    App.api("GET", "/api/artikli?limit=10&q=" + encodeURIComponent(ED.a.drawing_no + "ZR"), undefined, { quiet: true })
      .then((r) => { if ((r || []).some((x) => dkey(x.drawing_no) === zr) && ED.imp === p) { p.zrPair = true; if (p.opts) p.opts.zrHalf = null; renderPartsImport(box); } })
      .catch(() => {});
  }
  const all = planParts(p), rows = all.filter((r) => !r.other), others = all.filter((r) => r.other);
  const otherList = Object.entries(others.reduce((m, r) => ((m[r.name.drawing_no] = (m[r.name.drawing_no] || 0) + 1), m), {}));
  const anyHoles = rows.some((r) => r.geo && r.geo.holes.length);
  // what the row does with the choices above: a position the kosovnica doesn't have is not added without »nove pozicije«,
  // a different count of pieces is marked when the pieces are not taken from the file
  const act = (r) => {
    if (!r.error && (r.action === "copy" || r.action === "new") && o.newPos === false)
      return `<span class="badge">ne doda</span> <span class="small muted">poz. <b>${esc(r.name && r.name.pos)}</b> ni v kosovnici – napačna mapa ali ime?</span>`;
    const ln = (r.action === "update" || r.action === "split") && ED.lines[r.line];
    return partActionHtml(r, ED.lines) + (ln && o.dims === false ? ` <span class="small muted">(mere ostanejo)</span>` : "");
  };
  box.innerHTML = `
    <div style="display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;margin-bottom:8px">
      <span class="mono" style="font-weight:600">${esc(p.filename)}</span><span class="small muted">DXF pozicij za laser · ${rows.filter((r) => r.geo).length} kontur</span>
    </div>
    ${others.length ? `<div class="banner" style="border-radius:8px;margin-bottom:8px">Za risbo <b class="mono">${esc(ED.a.drawing_no || (rows.find((r) => r.name) || {}).name?.drawing_no || "")}</b> je ${rows.length} datotek.
      ${others.length} datotek drugih risb je preskočenih: ${otherList.slice(0, 8).map(([d, n]) => `<span class="mono">${esc(d)}</span> (${n})`).join(", ")}${otherList.length > 8 ? " …" : ""}.
      Za te odpri njihov artikel in uvozi isto mapo.</div>` : ""}
    <p class="small muted" style="margin:0 0 8px">Dolžina × širina = očrtani pravokotnik dela, korekcija = pravokotnik − točna površina konture (− luknje in okna). Neto masa je tako točno izrezani del.</p>
    <div class="impcols" style="display:flex;flex-wrap:wrap;gap:4px 14px;align-items:center;font-size:13px;margin-bottom:6px">
      <span class="small muted" title="Kaj DXF prinese v pozicije, ki so že v kosovnici (npr. iz risbe). Drugo ostane, kot je.">Vzemi iz DXF:</span>
      <label style="display:flex;gap:5px;align-items:center" title="dolžina × širina očrtanega pravokotnika in korekcija (točna površina konture)"><input type="checkbox" id="pi_dims" ${o.dims !== false ? "checked" : ""}> mere in korekcijo</label>
      <label style="display:flex;gap:5px;align-items:center" title="sicer se drugačno število v imenu datoteke le označi »preveri«"><input type="checkbox" id="pi_qty" ${o.qty ? "checked" : ""}> število kosov iz imena datoteke</label>
      <label style="display:flex;gap:5px;align-items:center" title="DXF za pozicijo, ki je v kosovnici ni – sicer se ne doda (napačna mapa ali ime?)"><input type="checkbox" id="pi_new" ${o.newPos !== false ? "checked" : ""}> dodaj nove pozicije</label>
    </div>
    <div style="display:flex;flex-wrap:wrap;gap:6px 16px;margin-bottom:8px;font-size:13px">
      <label style="display:flex;gap:6px;align-items:center" title="za datoteke, pri katerih mapa ne pove debeline">Debelina za vse <input class="f num" id="pi_t" value="${o.thick != null ? fmtIn(o.thick) : ""}" placeholder="mm" style="width:56px;padding:2px 6px"> mm</label>
      <label style="display:flex;gap:6px;align-items:center" title="material novih vrstic (če ga ne pove mapa)">Material <select class="f" id="pi_g" style="padding:2px 6px">${((App.meta && App.meta.groups) || []).map((g) => `<option value="${esc(g.name)}" ${(o.group || (g.is_default ? g.name : "")) === g.name ? "selected" : ""}>${esc(g.name)}${g.suffix ? " (" + esc(g.suffix) + ")" : ""}</option>`).join("")}</select></label>
      ${rows.some((r) => r.warn.some((w) => w.startsWith("kosovnica: "))) ? `<label style="display:flex;gap:6px;align-items:center"><input type="checkbox" id="pi_swap" ${o.swap ? "checked" : ""}> zamenjaj debelino v kosovnici po mapi</label>` : ""}
      ${p.zrAsk ? `<label style="display:flex;gap:6px;align-items:center" title="v imenu datoteke je skupna količina za osnovno risbo in zrcaljeni del (ZR)"><input type="checkbox" id="pi_zr" ${o.zrHalf ? "checked" : ""}> količina v datotekah je skupaj z zrcaljenim delom (ZR) – deli z 2</label>` : ""}
      <label style="display:flex;gap:6px;align-items:center" title="npr. uvoz P14 in P20 → vrstice 1 … 20; manjkajoče imajo samo številko pozicije"><input type="checkbox" id="pi_fill" ${o.fill !== false ? "checked" : ""}> dodaj prazne vrstice za manjkajoče pozicije</label>
      ${anyHoles ? `<label style="display:flex;gap:6px;align-items:center" title="notranje zaprte konture (npr. luknje) odštej od površine"><input type="checkbox" id="pi_holes" ${o.holes ? "checked" : ""}> odštej luknje in okna (${fmtIn(holeRule().pct ?? 100)} % njihove površine · Nastavitve → Posebna pravila)</label>` : ""}
    </div>
    <div style="border:1px solid var(--line-2);border-radius:8px;overflow:auto">
    <table class="t" style="font-size:12px">
      <tr><th style="width:18px"><input type="checkbox" id="pi_all" checked aria-label="vse"></th><th>Poz. / datoteka</th><th class="num">Kos</th><th class="num" title="debelina pločevine (iz imena mape)">Deb.</th><th class="num">D × Š mm / m²</th><th style="min-width:170px">V kosovnico</th></tr>
      ${rows.slice().sort((a, b) => (a.name ? a.name.n : 1e9) - (b.name ? b.name.n : 1e9) || String(a.name && a.name.x).localeCompare(String(b.name && b.name.x))).map((r) => {
        const v = r.geo ? partValues(r, o) : null, ok = !r.error && r.geo;
        return `<tr style="background:${!ok ? "var(--bad-bg)" : r.warn.length ? "var(--warn-bg)" : ""}">
        <td><input type="checkbox" data-pi="${r.k}" ${ok ? ((p.off || new Set()).has(r.k) ? "" : "checked") : "disabled"}></td>
        <td><b class="mono">${r.name ? esc(r.name.pos) : "?"}</b><div class="small muted mono" style="max-width:120px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(r.f.filename)}">${esc(r.f.filename)}</div></td>
        <td class="num">${r.name && r.name.qty != null ? r.name.qty : "—"}${p.zrAsk && o.zrHalf && r.name ? `<div><select class="f" data-zm="${r.k}" style="padding:0 2px;font-size:11px" title="kaj velja za ta artikel">${[["half", "÷2"], ["full", "polno"], ["no", "ne"]].map(([v, l]) => `<option value="${v}" ${(p.zrMode[r.k] || p.zrDefault({ k: r.k, f: p.parts[r.k] })) === v ? "selected" : ""}>${l}</option>`).join("")}</select></div>` : ""}</td>
        <td class="num">${ok ? `<input class="f num" data-pt="${r.k}" value="${r.sheet && r.sheet.t != null ? fmtIn(r.sheet.t) : ""}" placeholder="mm" title="${esc(r.f.folder ? "mapa: " + r.f.folder : "")}" style="width:46px;padding:1px 4px;font-size:12px">` : ""}</td>
        <td class="num" style="white-space:nowrap">${v ? `${fmtIn(v.length)} × ${fmtIn(v.width)}<div class="small muted">${fmt(v.area / 1e6, 4)} m²</div>` : ""}${v && r.geo.holes.length ? `<div><span class="badge" title="notranje zaprte konture">lukenj: ${r.geo.holes.length}</span></div>` : ""}</td>
        <td>${act(r)}${r.warn.map((w) => `<div><span class="badge warn" style="margin-top:2px;white-space:normal;display:inline-block">${esc(w)}</span></div>`).join("")}${(r.geo && r.geo.warnings || []).map((w) => /spline \(/.test(w) ? `<div><span class="badge warn" style="white-space:normal;display:inline-block">${esc(w)}</span></div>` : `<div class="small muted">${esc(w)}</div>`).join("")}</td></tr>`;
      }).join("")}
    </table></div>
    <div style="display:flex;gap:8px;align-items:center;margin-top:10px">
      <span class="small muted">Ime datoteke: RISBA_P1_3KOS · razdeljena pozicija: P1A, P1B · ločilo _ - ali presledek</span>
      <span style="flex:1"></span><button class="btn sm" id="ri_drop">Zavrzi</button><button class="btn primary sm" id="pi_ok">Vpiši v kosovnico</button>
    </div>`;
  p.off = p.off || new Set();
  const offSync = () => { $$("[data-pi]:not(:disabled)", box).forEach((c) => (c.checked ? p.off.delete(Number(c.dataset.pi)) : p.off.add(Number(c.dataset.pi)))); };
  $("#pi_all", box).onchange = (e) => { $$("[data-pi]:not(:disabled)", box).forEach((c) => (c.checked = e.target.checked)); offSync(); };
  $$("[data-pi]", box).forEach((c) => (c.onchange = offSync));
  $("#pi_qty", box).onchange = (e) => { o.qty = e.target.checked; savePartCols(o); renderPartsImport(box); };
  $("#pi_dims", box).onchange = (e) => { o.dims = e.target.checked; savePartCols(o); renderPartsImport(box); };
  $("#pi_new", box).onchange = (e) => { o.newPos = e.target.checked; savePartCols(o); renderPartsImport(box); };
  $("#pi_fill", box).onchange = (e) => { o.fill = e.target.checked; };
  if ($("#pi_zr", box)) $("#pi_zr", box).onchange = (e) => { o.zrHalf = e.target.checked; renderPartsImport(box); };
  $$("[data-zm]", box).forEach((sel) => (sel.onchange = () => { p.zrMode[sel.dataset.zm] = sel.value; renderPartsImport(box); }));
  $("#pi_t", box).onchange = (e) => { o.thick = num(e.target.value); renderPartsImport(box); };
  $("#pi_g", box).onchange = (e) => { o.group = e.target.value; renderPartsImport(box); };
  if ($("#pi_swap", box)) $("#pi_swap", box).onchange = (e) => { o.swap = e.target.checked; savePartCols(o); renderPartsImport(box); };
  $$("[data-pt]", box).forEach((inp) => (inp.onchange = () => { (p.thickOver || (p.thickOver = {}))[inp.dataset.pt] = num(inp.value); renderPartsImport(box); }));
  if ($("#pi_holes", box)) $("#pi_holes", box).onchange = (e) => { o.holes = e.target.checked; renderPartsImport(box); };
  $("#ri_drop", box).onclick = () => { ED.imp = null; renderArtikel(); };
  $("#pi_ok", box).onclick = async () => {
    const pick = new Set($$("[data-pi]", box).filter((c) => c.checked).map((c) => Number(c.dataset.pi)));
    const sel = rows.filter((r) => pick.has(r.k) && r.geo && r.name);
    if (!sel.length) { toast("Nič izbranega.", true); return; }
    if (!ED.a.drawing_no) { const dns = [...new Set(sel.map((r) => r.name.drawing_no))]; if (dns.length === 1) ED.a.drawing_no = dns[0]; }
    const a0 = ED.a, lines0 = ED.lines;
    const res = await applyPartRows(sel, lines0, o);
    const more = `${res.skipped.length ? ` · ne dodane (niso v kosovnici): ${res.skipped.join(", ")}` : ""}${res.marked ? ` · ${res.marked} označenih »preveri« (drugo število kosov)` : ""}`;
    if (ED.a !== a0) {
      // another tab is on screen now: the rows went into this artikel's own (put aside) kosovnica
      const d = Docs.list.find((x) => x.state && x.state.a === a0);
      if (d) { Object.assign(d.state, { dirty: true, imp: null }); d.dirty = true; Docs.render(); }
      toast(`DXF: ${res.n} pozicij vpisanih v ${a0.drawing_no}${more} – odpri zavihek in shrani.`);
      return;
    }
    ED.imp = null;
    dirty();
    renderArtikel();
    toast(`DXF: ${res.n} pozicij vpisanih${more} – preveri in shrani.`);
  };
}

// ---------------------------------------------------------------- drawing BOM into a kosovnica that already has rows
// (e.g. made from laser DXF files): match by position, add what is missing, point out what does not fit
const nameKey = (s) => String(s || "").toUpperCase().replace(/\s+/g, " ").trim();
// Columns of an import: which of them are taken (Uvoz → "Vzemi iz uvoza"). In "Dopolni po pozicijah" the ticked
// ones overwrite the same position already in the kosovnica (e.g. sizes from laser DXF stay, the drawing gives the
// names, materials and pieces); in "Dodaj" / "Zamenjaj" the unticked ones are left empty. Remembered per mode.
const IMP_COLS = [["naziv", "Naziv in material"], ["qty", "Kos"], ["dims", "Mere"], ["corr", "Korekcija"], ["note", "Opomba"]];
function impCols(mode) {
  const merge = mode === "merge";
  const def = merge ? { naziv: false, qty: false, dims: false, corr: false, note: false, new: true } : { naziv: true, qty: true, dims: true, corr: true, note: true };
  let saved = {};
  try { saved = JSON.parse(lsGet(merge ? "kos_impcols_merge" : "kos_impcols_add", "{}")) || {}; } catch { saved = {}; }
  const c = { ...def, ...saved };
  if (!merge) c.naziv = true;   // a new line needs its name or material
  return c;
}
const dimTxt = (l) => (l.d_out ? `Ø${fmtIn(l.d_out)}${l.d_in ? "/" + fmtIn(l.d_in) : ""}` : "") + (l.length ? `${l.d_out ? " L" : ""}${fmtIn(l.length)}` : "") + (l.width ? ` × ${fmtIn(l.width)}` : "") || "—";
const dimsDiffer = (e, l) => ["length", "width", "d_out", "d_in"].some((k) => Math.abs((Number(e[k]) || 0) - (Number(l[k]) || 0)) > 1e-6);
const noteOf = (l) => [l.note, l.notice].filter(Boolean).join(" · ");

function planMerge(imp, cols = {}) {
  const ex = ED.lines.map((l, i) => ({ l, i })).filter(({ l }) => !isEmptyLine(l) && (l.material || l.child || l.naziv || isPlaceholder(l)));
  const used = new Set(), seenPos = new Set();
  const plan = imp.map((l) => {
    const pp = parsePos(l.pos);
    if (!pp) return { act: "add" };
    const pk = `${pp.n}${pp.x}`;
    if (seenPos.has(pk)) return { act: "add", text: `pozicija ${l.pos} je na risbi dvakrat` };
    seenPos.add(pk);
    const group = ex.filter(({ l: e }) => { const q = parsePos(e.pos); return q && q.n === pp.n && (pp.x ? q.x === pp.x : true); });
    if (!group.length) return { act: "add" };
    group.forEach(({ i }) => used.add(i));
    const want = l.material ? l.material.name : (l.target || l.naziv_raw || "");
    const empty = group.filter(({ l: e }) => !e.material && !e.child);
    const where = group.map(({ l: e }) => e.pos).join(", ");
    if (group.every(({ l: e }) => isPlaceholder(e))) return { act: "place", group, text: `prazna poz. ${where} dobi vrstico z risbe` };
    // the ticked columns that change this position (only a position that is one line: split 1a/1b keep their own)
    const one = group.length === 1 && !group[0].l.child ? group[0].l : null, upd = [];
    if (one) {
      if (cols.qty && l.qty && Number(one.qty) !== Number(l.qty)) upd.push({ k: "qty", text: `kos ${fmtIn(one.qty)} → ${fmtIn(l.qty)}` });
      if (cols.dims && dimsDiffer(one, l)) upd.push({ k: "dims", text: `mere ${dimTxt(one)} → ${dimTxt(l)}` });
      if (cols.corr && Math.abs((Number(one.corr) || 0) - (Number(l.corr) || 0)) > 1e-6) upd.push({ k: "corr", text: `korekcija ${fmtIn(one.corr || 0)} → ${fmtIn(l.corr || 0)}` });
      if (cols.note && noteOf(l) && noteOf(l) !== (one.note || "")) upd.push({ k: "note", text: "opomba iz uvoza" });
    }
    const ut = upd.length ? " · " + upd.map((u) => u.text).join(" · ") : "";
    if (empty.length === group.length && l.material) return { act: "fill", group, upd, text: `poz. ${where} dobi material ${want}${ut}` };
    // a sub-assembly matches when the drawing row names its drawing number
    const wantKey = dkey([l.drawing_no, l.naziv_raw, l.target].filter(Boolean).join(" "));
    const diff = group.filter(({ l: e }) => e.child ? !wantKey.includes(dkey(e.child.drawing_no)) : e.material && nameKey(e.material.name) !== nameKey(want))
      .map(({ l: e }) => (e.material ? e.material.name : e.child.drawing_no));
    if (diff.length && cols.naziv && l.material && group.every(({ l: e }) => !e.child))
      return { act: "repl", group, upd, text: `poz. ${where}: ${[...new Set(diff)].join(", ")} → ${want} (označeno »preveri«)${ut}` };
    if (diff.length) return { act: "conflict", group, upd, text: `v kosovnici je poz. ${where}: ${[...new Set(diff)].join(", ")} – na risbi ${want}. Napačno ime DXF ali risba?${ut}` };
    const g1 = group.length === 1 && group[0].l;
    if (!cols.qty && g1 && l.qty && Number(g1.qty) !== Number(l.qty)) return { act: "qty", group, upd, text: `poz. ${where}: kosovnica ${fmtIn(g1.qty)} kos, risba ${fmtIn(l.qty)} kos${ut}` };
    if (upd.length) return { act: "upd", group, upd, text: `poz. ${where}${ut}` };
    return { act: "same", group, upd, text: `poz. ${where} že v kosovnici (${want})` };
  });
  const extra = ex.filter(({ i, l }) => !used.has(i) && !isPlaceholder(l)).map(({ l }) => l);
  return { plan, extra };
}

function colsHtml(cols, merge) {
  return `<div class="impcols" style="display:flex;flex-wrap:wrap;gap:4px 14px;align-items:center;font-size:13px;margin-bottom:8px">
    <span class="small muted" title="${merge ? "Izbrani stolpci prepišejo isto pozicijo v kosovnici; neizbrani ostanejo, kot so (razlike v nazivu in kosih so označene »preveri«)." : "Neizbrani stolpci ostanejo prazni (kos = 1)."}">${merge ? "Pri obstoječih pozicijah vzemi iz uvoza:" : "Vzemi iz uvoza:"}</span>
    ${IMP_COLS.map(([k, l]) => `<label style="display:flex;gap:5px;align-items:center"${!merge && k === "naziv" ? ' title="nova vrstica potrebuje naziv ali material"' : ""}><input type="checkbox" data-col="${k}" ${cols[k] ? "checked" : ""} ${!merge && k === "naziv" ? "disabled" : ""}> ${l}</label>`).join("")}
    ${merge ? `<label style="display:flex;gap:5px;align-items:center;margin-left:6px" title="pozicije, ki jih v kosovnici še ni"><input type="checkbox" data-col="new" ${cols.new ? "checked" : ""}> dodaj nove pozicije</label>` : ""}
  </div>`;
}

function renderArtImport(box) {
  const p = ED.imp;
  if (p && p.kind === "parts") return renderPartsImport(box);
  if (!p) {
    box.innerHTML = `<div class="empty-r"><svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M12 15V4M7 9l5-5 5 5"></path><path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"></path></svg>
      <b>Ni odprtega uvoza</b>Klikni <strong>Uvoz ▾</strong> nad kosovnico in spusti risbo (DWG, DXF, PDF) ali preglednico. Vrstice se pokažejo tukaj v pregled.</div>`;
    return;
  }
  const lines = p.lines || [];
  const cnt = { ok: 0, ambiguous: 0, unknown: 0 };
  lines.forEach((l) => cnt[l.status]++);
  const hasRows = ED.lines.some((l) => !isEmptyLine(l) && (l.material || l.child || l.naziv || isPlaceholder(l)));
  if (!ED.impOpts.mode || (ED.impOpts.mode === "merge" && !hasRows)) ED.impOpts.mode = hasRows ? "merge" : "append";
  const merge = ED.impOpts.mode === "merge";
  const cols = ED.impOpts.cols && ED.impOpts.cols._mode === ED.impOpts.mode ? ED.impOpts.cols : (ED.impOpts.cols = { ...impCols(ED.impOpts.mode), _mode: ED.impOpts.mode });
  const mp = merge ? planMerge(lines, cols) : null;
  if (mp && !cols.new) mp.plan.forEach((x) => { if (x.act === "add") { x.act = "skip"; x.text = x.text || "pozicije ni v kosovnici – ne doda (»dodaj nove pozicije« ni izbrano)"; } });
  const mcount = mp ? mp.plan.reduce((m, x) => ((m[x.act] = (m[x.act] || 0) + 1), m), {}) : {};
  const mtag = (x) => ({ add: '<span class="badge ok">doda</span>', fill: '<span class="badge navy">dopolni material</span>', place: '<span class="badge ok">v prazno poz.</span>', same: '<span class="badge">že v kosovnici</span>',
    qty: '<span class="badge warn">količina?</span>', conflict: '<span class="badge bad">ne ujema se</span>', upd: '<span class="badge navy">posodobi</span>',
    repl: '<span class="badge warn">zamenja material</span>', skip: '<span class="badge">ne doda</span>' })[x.act];
  box.innerHTML = `
    <div style="display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;margin-bottom:8px">
      <span class="mono" style="font-weight:600">${esc(p.filename)}</span>
      <span class="small muted">${p.kind === "legacy" ? "stara KOSOVNICA" : "tabela"} · ${nn(lines.length, "vrstic")}</span>
      ${p.title && p.title.drawing_no ? `<span class="badge navy">glava: ${esc(p.title.drawing_no)} ${esc(p.title.drawing_name || "")}</span>` : ""}
      ${p.title && p.title.via ? `<span class="badge" title="${p.title.via === "SRAKA" ? "risba prebrana s SRAKA (Inventorjevi objekti razstavljeni)" : "risba pretvorjena z ODA File Converter"}">${esc(p.title.via)}</span>` : ""}
    </div>
    ${(p.warnings || []).length ? `<div class="issues">${p.warnings.map(esc).join("<br>")}</div>` : ""}
    ${hasRows ? `<div class="seg" style="margin-bottom:8px" role="radiogroup" aria-label="Kako uvozim">
      ${[["merge", "Dopolni po pozicijah"], ["append", "Dodaj vse na konec"], ["replace", "Zamenjaj kosovnico"]].map(([v, l]) => `<button type="button" data-imode="${v}" class="${ED.impOpts.mode === v ? "on" : ""}">${l}</button>`).join("")}</div>` : ""}
    ${colsHtml(cols, merge)}
    ${merge ? `<div class="banner" style="border-radius:8px;margin-bottom:8px">Kosovnica že ima vrstice. Pri pozicijah, ki obstajajo (npr. iz DXF za laser), se vzamejo le
      izbrani stolpci, drugo ostane${cols.new ? "; manjkajoče pozicije se dodajo" : "; manjkajoče pozicije se ne dodajo"}. ${mcount.conflict ? `<b>${mcount.conflict} pozicij se ne ujema</b> – v kosovnici bodo označene »preveri«.` : ""}
      ${mcount.repl ? `<b>${nn(mcount.repl, "pozicij")} dobi drug material</b> – ${mcount.repl === 1 ? "označena bo" : "označene bodo"} »preveri«.` : ""}
      ${mp.extra.length ? `<div style="margin-top:4px">V kosovnici, a ne na risbi: ${mp.extra.map((l) => `<b class="mono">${esc(l.pos || "?")}</b> ${esc(labelOf(l))}`).join(" · ")} – preveri ime DXF.</div>` : ""}</div>` : ""}
    ${Importer.mappingHtml(p)}
    <div style="border:1px solid var(--line-2);border-radius:8px;overflow:hidden">
    <table class="t" style="font-size:12px">
      <tr><th style="width:18px"><input type="checkbox" id="ri_all" checked aria-label="vse"></th><th></th><th>Na risbi</th><th>Predlog iz baze</th>${merge ? "<th>V kosovnici</th>" : ""}</tr>
      ${lines.map((l, k) => `<tr style="background:${merge && mp.plan[k].act === "conflict" ? "var(--bad-bg)" : l.status === "ok" ? "" : l.status === "ambiguous" ? "var(--warn-bg)" : "var(--bad-bg)"}">
        <td><input type="checkbox" data-inc="${k}" ${merge && mp.plan[k].act === "skip" ? "disabled" : (p.sel && k in p.sel ? p.sel[k] : !(merge && mp.plan[k].act === "same")) ? "checked" : ""}></td>
        <td>${Importer.dot(l.status)}</td>
        <td>${esc(l.pos)} · ${esc(l.naziv_raw)} ${l.mat_raw ? `<span class="muted">${esc(l.mat_raw)}</span>` : ""} · ${fmtIn(l.qty)}× ${Importer.dims(l)}${l.corr ? ` · kor. ${fmtIn(l.corr)}` : ""}
          ${l.notice ? `<div class="badge warn" style="margin-top:2px;white-space:normal">${esc(l.notice)}</div>` : ""}
          ${l.fallback ? `<div><span class="badge">privzeto</span> <span class="muted">material ni prepoznan – navadno jeklo</span></div>` : ""}</td>
        <td>${l.candidates.length ? `<select class="f" data-pick="${k}" style="font-size:12px;padding:2px 4px;max-width:220px">
            ${l.candidates.map((c) => `<option value="${c.id}" ${l.material && l.material.id === c.id ? "selected" : ""}>${esc(c.name)} · ${esc(c.mat_short || "")} · ${esc(c.ident || "—")}</option>`).join("")}
            ${l.status === "unknown" ? `<option value="" selected>— ni v bazi (${esc(l.target)}) —</option>` : ""}
          </select>` : `<span style="color:var(--bad)">${esc(l.target)} ni v bazi</span>`}
          ${l.status === "unknown" ? ` <a href="#" data-newmat="${k}">+ dodaj</a>` : ""}</td>
        ${merge ? `<td>${mtag(mp.plan[k])}${mp.plan[k].text ? `<div class="small" style="max-width:220px;white-space:normal">${esc(mp.plan[k].text)}</div>` : ""}</td>` : ""}
      </tr>`).join("")}
    </table></div>
    <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px">
      <span class="small muted">${merge ? `${(mcount.add || 0) + (mcount.place || 0)} novih · ${(mcount.upd || 0) + (mcount.repl || 0)} posodobljenih · ${(mcount.same || 0) + (mcount.qty || 0) + (mcount.fill || 0)} že v kosovnici · ${mcount.conflict || 0} se ne ujema${mcount.skip ? ` · ${mcount.skip} ne doda` : ""}` : `${cnt.ok} ujemanj · ${cnt.ambiguous} izberi · ${cnt.unknown} ni v bazi`}</span>
      <span style="flex:1"></span>
      <button class="btn sm" id="ri_drop">Zavrzi</button>
      <button class="btn primary sm" id="ri_ok">${ED.impOpts.mode === "replace" ? "Zamenjaj kosovnico" : merge ? "Dopolni kosovnico" : "Potrdi v kosovnico"}</button>
    </div>`;
  Importer.bindMapping(box, p, "artikel", (np) => { ED.imp = np; renderArtImport(box); });
  p.sel = p.sel || {};
  $("#ri_all", box).onchange = (e) => $$("[data-inc]", box).forEach((c) => { c.checked = e.target.checked; p.sel[c.dataset.inc] = c.checked; });
  $$("[data-inc]", box).forEach((c) => (c.onchange = () => { p.sel[c.dataset.inc] = c.checked; }));
  $$("[data-pick]", box).forEach((s) => (s.onchange = () => {
    const l = lines[Number(s.dataset.pick)];
    const c = l.candidates.find((x) => String(x.id) === s.value);
    l.material = c || null;
    l.status = c ? "ok" : "unknown";
    l.picked = true;
    if (merge) renderArtImport(box);          // what happens to the row may change (e.g. now it fills a material)
  }));
  $$("[data-newmat]", box).forEach((a) => (a.onclick = (e) => {
    e.preventDefault();
    const l = lines[Number(a.dataset.newmat)];
    materialDialog(l.target, (m) => { l.material = m; l.status = "ok"; l.candidates.unshift(m); renderArtImport(box); });
  }));
  $("#ri_drop", box).onclick = () => { ED.imp = null; renderArtikel(); };
  $$("[data-imode]", box).forEach((b) => (b.onclick = () => { ED.impOpts.mode = b.dataset.imode; p.sel = {}; renderArtImport(box); }));
  $$("[data-col]", box).forEach((c) => (c.onchange = () => {
    cols[c.dataset.col] = c.checked;
    const { _mode, ...keep } = cols;
    lsSet(merge ? "kos_impcols_merge" : "kos_impcols_add", JSON.stringify(keep));
    p.sel = {};          // what is ticked by default follows what the row will do
    renderArtImport(box);
  }));
  $("#ri_ok", box).onclick = () => applyArtImport(box);
}

async function applyArtImport(box) {
  const p = ED.imp;
  const merge = ED.impOpts.mode === "merge";
  const cols = ED.impOpts.cols || impCols(ED.impOpts.mode);
  const mp = merge ? planMerge(p.lines, cols) : null;
  const incK = $$("[data-inc]", box).filter((c) => c.checked && !c.disabled).map((c) => Number(c.dataset.inc));
  let marked = 0, filled = 0, updated = 0;
  if (merge) {
    // positions already in the kosovnica: only the ticked columns are taken (e.g. sizes from laser DXF stay);
    // differences in the others are marked on the line
    for (const k of incK) {
      const x = mp.plan[k], l = p.lines[k];
      if ((x.act === "fill" || x.act === "repl") && l.material) {
        x.group.forEach(({ l: e }) => {
          const was = e.material ? e.material.name : "";
          const g = App.groupOf(l.material.name) || {};
          Object.assign(e, { kind: "mat", material: { ...l.material, color: g.color || "" }, material_id: l.material.id, naziv: l.material.name, flag: "", unit_mass: null, calc: null });
          if (!e.mat_text || x.act === "repl") e.mat_text = l.mat_raw || "";
          if (x.act === "repl") { e.flag = "ambiguous"; e.note = ((e.note ? e.note + " · " : "") + `uvoz: prej ${was}`).slice(0, 480); marked++; }
          else filled++;
        });
      } else if (x.act === "conflict" || x.act === "qty") {
        x.group.forEach(({ l: e }) => { e.flag = "ambiguous"; e.note = ((e.note ? e.note + " · " : "") + "risba: " + x.text).slice(0, 480); marked++; });
      }
      if (x.upd && x.upd.length && x.group && x.group.length === 1) {
        const e = x.group[0].l;
        for (const u of x.upd) {
          if (u.k === "qty") e.qty = l.qty;
          if (u.k === "dims") Object.assign(e, { length: l.length ?? null, width: l.width ?? null, d_out: l.d_out ?? null, d_in: l.d_in ?? null });
          if (u.k === "corr") Object.assign(e, { corr: l.corr ?? null, corr_expr: "" });
          if (u.k === "note") e.note = noteOf(l).slice(0, 480);
        }
        updated++;
      }
    }
    mp.extra.forEach((e) => { if (e.source === "DXF") { e.flag = "ambiguous"; e.note = ((e.note ? e.note + " · " : "") + "pozicije ni na risbi – preveri ime DXF").slice(0, 480); marked++; } });
  }
  const inc = incK.filter((k) => !merge || mp.plan[k].act === "add" || mp.plan[k].act === "place").map((k) => p.lines[k]);
  // new lines: in Dodaj / Zamenjaj the unticked columns stay empty; in Dopolni a new position comes whole
  const take = (k) => merge || cols[k];
  const newLines = inc.map((l) => {
    const ln = emptyLine();
    Object.assign(ln, { pos: l.pos || "", qty: take("qty") ? l.qty || 1 : 1,
      length: take("dims") ? l.length : null, width: take("dims") ? l.width : null, d_out: take("dims") ? l.d_out : null, d_in: take("dims") ? l.d_in : null,
      corr: take("corr") ? l.corr : null, mat_text: l.mat_raw || "", source: p.filename.slice(0, 40),
      note: (take("note") ? noteOf(l) : l.notice || "").slice(0, 480) });
    if (l.material) {
      const g = App.groupOf(l.material.name) || {};
      Object.assign(ln, { material: { ...l.material, color: g.color || "" }, material_id: l.material.id, naziv: l.material.name,
        flag: l.status === "ambiguous" && !l.picked ? "ambiguous" : "" });
    } else Object.assign(ln, { naziv: l.target || l.naziv_raw, unit_mass: l.unit_mass || null, calc: l.calc || (l.width || l.d_out ? "B" : "A"), flag: "unknown" });
    return ln;
  });
  // an empty position (only its number) is replaced by the drawing's row for that position
  const coming = new Set(newLines.map((l) => parsePos(l.pos)?.n).filter((n) => n != null));
  const real = ED.lines.filter((l) => l.material || l.child || l.naziv || (isPlaceholder(l) && !coming.has(parsePos(l.pos)?.n)));
  if (merge) {
    // new rows go after the last row with the same or a lower position; the existing order is kept
    ED.lines = real.slice();
    for (const ln of newLines) {
      const q = parsePos(ln.pos);
      let at = ED.lines.length;
      if (q) {
        let last = -1;
        ED.lines.forEach((e, j) => { const r = parsePos(e.pos); if (r && (r.n < q.n || (r.n === q.n && r.x <= q.x))) last = j; });
        at = last + 1;
      }
      ED.lines.splice(at, 0, ln);
    }
  } else ED.lines = ED.impOpts.mode === "replace" ? newLines : real.concat(newLines);
  if (!ED.lines.length) ED.lines.push(emptyLine());
  if (ED.impOpts.fill_head !== false && p.title) {
    if (!ED.a.drawing_no && p.title.drawing_no) ED.a.drawing_no = p.title.drawing_no;
    if (!ED.a.drawing_name && p.title.drawing_name) ED.a.drawing_name = p.title.drawing_name;
  }
  Importer.saveProfile(p);
  // the imported file is kept with the artikel only if Nastavitve → Tiskanje in imena datotek says so
  const keep = p.filename !== "prilepljeno.csv" && !!(App.company && App.company.files.keep_imports);
  ED.pendingToken = keep ? p.token : null;
  if (keep && ED.a.id) {
    try { await App.api("POST", "/api/import/attach", { token: p.token, artikel_id: ED.a.id }, { quiet: true }); ED.pendingToken = null; }
    catch { toast("Datoteke ni bilo mogoče priložiti – vrstice so vseeno uvožene.", true); }
  }
  ED.imp = null;
  ED.tab = "uvoz";
  dirty();
  renderArtikel();
  toast(merge ? `Dodanih ${newLines.length} vrstic${updated ? ` · ${updated} posodobljenih` : ""}${filled ? ` · ${filled} dopolnjenih` : ""}${marked ? ` · ${marked} označenih »preveri«` : ""} – preveri in shrani.` : `Dodanih ${newLines.length} vrstic – preveri in shrani.`);
}

// ---------------------------------------------------------------- save / copy / delete
function artikelBody(a, lines) {
  return {
    artikel_no: a.artikel_no, drawing_no: a.drawing_no, drawing_name: a.drawing_name, base_updated: a.updated,
    lines: lines.filter((l) => l.material || l.child || l.naziv || isPlaceholder(l)).map((l) => ({
      kind: l.kind, material_id: l.material ? l.material.id : null, child_id: l.child ? l.child.id : null,
      naziv: l.material ? "" : l.naziv, unit_mass: l.unit_mass, calc: l.calc, mat_text: l.mat_text, pos: l.pos, qty: l.qty,
      length: l.length, width: l.width, d_out: l.d_out, d_in: l.d_in, corr: l.corr, corr_expr: l.corr_expr, note: l.note,
      flag: l.flag, source: l.source })),
  };
}
// a name typed into NAZIV but not taken yet (Ctrl+S straight from the cell, or the look-up still running):
// it becomes its material, or a line marked »ni v bazi« – never silently dropped
async function flushTyped() {
  for (const inp of $$('#grid input[data-f="naziv"]')) {
    const i = Number(inp.closest("tr").dataset.i), ln = ED.lines[i];
    if (ln && inp.value.trim() && inp.value.trim() !== labelOf(ln).trim()) { acClose(); await resolveTyped(i); }
  }
}
async function saveArtikel() {
  // taken at once, before anything is awaited – a double click must not start a second save
  if (ED.saving) return;
  ED.saving = true;
  const btn = $("#a_save"); if (btn) btn.disabled = true;
  try { await saveArtikelNow(); }
  finally { ED.saving = false; const b2 = $("#a_save"); if (b2) b2.disabled = false; }
}
async function saveArtikelNow() {
  const a = ED.a;
  await flushTyped();
  if (!String(a.drawing_no || "").trim()) { toast("Vpiši številko risbe.", true); $("#h_drawing").focus(); return; }
  const badI = ED.lines.findIndex((l) => BAD_KEYS.some((k) => l[k]));
  if (badI >= 0) {
    const l = ED.lines[badI], k = BAD_KEYS.find((x) => l[x]);
    toast(`Ni shranjeno – poz. ${l.pos || "?"}: ${l[k]}. Popravi rdečo celico.`, true);
    focusCell(badI, { qty_bad: "qty", l_bad: "l", w_bad: "w", corr_bad: "corr" }[k]);
    return;
  }
  const unknown = ED.lines.filter((l) => l.kind === "mat" && !l.material && l.naziv && !l.unit_mass);
  if (unknown.length) toast(`${unknown.length} vrstic nima materiala iz baze – shranjene so označene.`);
  const body = artikelBody(a, ED.lines), sent = JSON.stringify(body);
  // remember which tab this save belongs to: the user may switch tabs before the answer arrives
  const key = Docs.active, oldId = key ? key.split(":")[1] : null, token = ED.pendingToken, isNew = !a.id;
  let saved;
  try { saved = await App.api(a.id ? "PUT" : "POST", a.id ? `/api/artikli/${a.id}` : "/api/artikli", body); }
  catch { return; }
  if (token) await App.api("POST", "/api/import/attach", { token, artikel_id: saved.id }, { quiet: true }).catch(() => {});
  if (saved.adopted) toast(`Risba ${saved.drawing_no} je že obstajala brez kosovnice${saved.adopted.orders.length ? " (naročilo " + saved.adopted.orders.join(", ") + ")" : ""} – kosovnica je shranjena vanjo.`);
  else toast(`Shranjeno: ${saved.drawing_no}`);
  if (Docs.active !== key || ED.a !== a) {
    // another tab is on screen now: only bring this tab's bookkeeping up to date, leave the screen alone
    const d = isNew && oldId ? Docs.rekey("artikel", oldId, saved.id) : Docs.find(key);
    if (d && d.state && d.state.a === a) {
      if (JSON.stringify(artikelBody(a, d.state.lines)) === sent) Object.assign(d, { state: null, dirty: false });   // nothing typed since: reload saved
      else Object.assign(a, { id: saved.id, updated: saved.updated, drawing_no: saved.drawing_no, author: saved.author, created: saved.created, created_by: saved.created_by });   // typed further: keep it, next save updates this artikel
      Object.assign(d, { label: saved.drawing_no, title: saved.drawing_name || "" });
    }
    Docs.render();
    App.refreshMeta();
    return;
  }
  ED.pendingToken = null;
  ED.a = token ? await App.api("GET", "/api/artikli/" + saved.id) : saved;
  ED.lines = ED.a.lines.map((l) => ({ ...l }));
  if (!ED.lines.length) ED.lines.push(emptyLine());
  ED.dirty = false;
  if (isNew) { setHashSilently(`#/artikel/${saved.id}`); Docs.rekey("artikel", oldId, saved.id); }
  Docs.refresh();
  const pos = ED.cur;
  renderArtikel();
  focusCell(Math.min(pos, ED.lines.length - 1), "naziv");
  App.refreshMeta();
}
function copyArtikel() {
  if (ED.dirty) { toast("Najprej shrani spremembe.", true); return; }
  modal(`<h2>Kopiraj artikel ${esc(ED.a.drawing_no)}</h2>
    <label class="fl lc">Nova številka risbe<input class="f mono" id="c_dn"></label>
    <div class="mactions"><button class="btn" data-close>Prekliči</button><button class="btn primary" id="c_ok">Kopiraj</button></div>`,
  (box, close) => { $("#c_ok", box).onclick = async () => { const r = await App.api("POST", `/api/artikli/${ED.a.id}/copy`, { drawing_no: $("#c_dn", box).value }); close(); location.hash = "#/artikel/" + r.id; }; });
}
async function fromPositions() {
  if (ED.dirty) { toast("Najprej shrani spremembe.", true); return; }
  const pos = ED.lines.filter((l) => ED.sel.has(l)).map((l) => l.pos).filter(Boolean);
  if (!(await ask(`Nov artikel ${ED.a.drawing_no}-POZ-${pos.join("-")} s pozicijami ${pos.join(", ")}.`, { title: "Nov artikel iz pozicij?", ok: "Ustvari artikel" }))) return;
  const r = await App.api("POST", `/api/artikli/${ED.a.id}/from-positions`, { positions: pos });
  toast("Nov artikel ustvarjen.");
  location.hash = "#/artikel/" + r.id;
}
async function deleteArtikel() {
  const a = ED.a, rows = ED.lines.filter((l) => !isEmptyLine(l)).length;
  if (!(await ask(`Izbrisan bo artikel ${a.drawing_no}${a.drawing_name ? " – " + a.drawing_name : ""}${a.artikel_no ? ` (artikel ${a.artikel_no})` : ""} in njegova kosovnica (${nn(rows, "vrstic")}).\n\nArtikla, ki je uporabljen v naročilu ali v drugem artiklu, ni mogoče izbrisati. Brisanja ni mogoče razveljaviti.`,
    { title: "Izbriši artikel?", ok: "Izbriši artikel", danger: true }))) return;
  await App.api("DELETE", `/api/artikli/${ED.a.id}`);
  ED.dirty = false;
  Docs.close(Docs.key("artikel", ED.a.id), true);
}

// came here from an order ("uredi →")? show the way back
function backBanner() {
  let b = null;
  try { b = JSON.parse(lsGet("kos_back", "null")); } catch { b = null; }
  if (!b || !ED.a.id || !b.ids.includes(ED.a.id) || Date.now() - b.at > 12 * 3600e3) return "";
  return `<div class="banner"><a href="${esc(b.hash)}">← Nazaj na naročilo ${esc(b.number)}</a>
    <span>${b.frozen
      ? "Naročilo je potrjeno: shrani spremembe, nato v naročilu pri tej postavki klikni <b>Prevzemi novo</b>."
      : "Naročilo je osnutek: shranjene spremembe veljajo v naročilu takoj."}</span></div>`;
}
