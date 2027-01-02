/* NASTAVITVE – personal (this computer) and company (shared) settings. */
"use strict";

const NS = { c: null, sec: lsGet("kos_ns_sec", "osebno"), dirty: false, calcOpen: false };
const NS_SECTIONS = [
  ["osebno", "Osebno", "samo na tem računalniku"],
  ["tisk", "Tiskanje in imena datotek", "skupno"],
  ["izracun", "Izračun", "skupno"],
  ["pravila", "Posebna pravila", "skupno"],
  ["zaloga", "Zaloga SAOP", "skupno · branje datoteke"],
  ["uvoz", "Profili podjetij", "skupno · uvoz, tiskanje risb"],
  ["ponudbe", "Ponudbe", "skupno · številka ponudbe"],
  ["sistem", "Sistem", "skupno"],
  ["dnevnik", "Diagnostični dnevnik", "skupno · za iskanje napak"],
];

App.route(/^\/nastavitve$/, async () => {
  await App.refreshMeta();
  NS.c = JSON.parse(JSON.stringify(App.company));
  NS.dirty = false;
  NS.calcOpen = false;  // Izračun is locked every time the page is opened
  ZS.loaded = false; ZS.probe = null;
  App.leaveGuard = (silent) => !NS.dirty || (!silent && confirm("Neshranjene skupne nastavitve bodo izgubljene. Nadaljujem?"));
  nsRender();
});

function nsRender() {
  const sec = NS.sec, shared = sec !== "osebno";
  $("#view").innerHTML = `
  <div class="ns">
    <nav class="ns-nav" aria-label="Razdelki nastavitev">
      ${NS_SECTIONS.map(([k, l, h]) => `<a href="#" data-sec="${k}" class="${sec === k ? "on" : ""}">${l}<span>${h}</span></a>`).join("")}
    </nav>
    <section class="ns-body">
      ${shared ? `<div class="banner" style="border-radius:8px;margin-bottom:14px">Skupne nastavitve veljajo za vse uporabnike.${Auth.required ? (Auth.isAdmin() ? "" : " Spremeni jih lahko samo skrbnik.") : App.company.has_password ? " Za shranjevanje je potrebno geslo." : ""}</div>` : ""}
      <div id="ns_sec">${({ osebno: nsOsebno, tisk: nsTisk, izracun: nsIzracun, pravila: nsPravila, zaloga: nsZaloga, uvoz: nsUvoz, ponudbe: nsPonudbe, sistem: nsSistem, dnevnik: nsDnevnik })[sec]()}</div>
      ${shared && sec !== "sistem" && sec !== "uvoz" && sec !== "dnevnik" && !((sec === "izracun" || sec === "pravila") && !NS.calcOpen) ? `<div class="mactions" style="justify-content:flex-start"><button class="btn ${NS.dirty ? "primary" : ""}" id="ns_save">Shrani skupne nastavitve</button></div>` : ""}
    </section>
  </div>`;
  $$(".ns-nav a").forEach((a) => (a.onclick = (e) => { e.preventDefault(); NS.sec = a.dataset.sec; lsSet("kos_ns_sec", NS.sec); nsRender(); }));
  if ($("#ns_save")) $("#ns_save").onclick = nsSave;
  ({ osebno: bindOsebno, tisk: bindTisk, izracun: bindIzracun, pravila: bindPravila, zaloga: bindZaloga, uvoz: bindUvoz, ponudbe: bindPonudbe, sistem: bindSistem, dnevnik: bindDnevnik })[sec]();
}
function nsTouch() { NS.dirty = true; const b = $("#ns_save"); if (b) b.classList.add("primary"); }
async function nsSave() {
  App.company = await App.api("PUT", "/api/company", NS.c, { unlock: NS.calcOpen });
  NS.c = JSON.parse(JSON.stringify(App.company));
  NS.dirty = false;
  toast("Skupne nastavitve shranjene.");
  nsRender();
}
const seg = (name, value, opts) => `<div class="seg" data-seg="${name}">${opts.map(([v, l]) => `<button type="button" data-v="${v}" class="${String(value) === String(v) ? "on" : ""}">${l}</button>`).join("")}</div>`;
function bindSeg(name, cb) {
  const el = $(`[data-seg="${name}"]`);
  if (!el) return;
  $$("button", el).forEach((b) => (b.onclick = () => { $$("button", el).forEach((x) => x.classList.toggle("on", x === b)); cb(b.dataset.v); }));
}
const row = (label, ctrl, help = "") => `<div class="ns-row"><div class="ns-l">${label}${help ? `<span>${help}</span>` : ""}</div><div class="ns-c">${ctrl}</div></div>`;

// ================================================================ Osebno
function nsOsebno() {
  const p = PREFS.get(), e = exportPrefs(), sheets = e.sheets.split(",");
  return `<h2>Osebno</h2>
    ${Auth.required ? row("Prijavljen", `<b>${esc(App.user())}</b>${Auth.user && Auth.user.is_admin ? ' <span class="badge navy">skrbnik</span>' : ""} <button class="btn sm" id="o_acc">Geslo / odjava</button>`, "ime se zapiše v zgodovino sprememb; uporabnike ureja skrbnik v KOSOVNICE → Administracija")
      : row("Ime", `<input class="f" id="o_name" value="${esc(App.user())}" style="width:240px">`, "zapiše se v zgodovino sprememb")}
    ${row("Videz", seg("theme", p.theme, [["light", "Svetla"], ["dark", "Temna"], ["auto", "Po sistemu"]]), "»po sistemu« sledi nastavitvi Windows")}
    ${row("Gostota vrstic", seg("density", p.density, [["normal", "Običajna"], ["compact", "Kompaktna"]]), "kompaktna pokaže več pozicij na zaslonu")}
    ${row("Velikost pisave", seg("fs", p.fs, [["normal", "Običajna"], ["large", "Večja"]]))}
    ${row("Stolpec IDENT v kosovnici", seg("ident", p.ident, [["1", "Prikazan"], ["0", "Skrit"]]))}
    ${row("Ob zagonu odpri", seg("start", p.start, [["domov", "Domov (artikli in naročila)"], ["materiali", "Materiali"]]))}
    <h3>Poraba materiala</h3>
    ${row("Stolpci", `<div class="ns-cks">${PCOLS.map(([k, l]) => `<label class="ns-ck"><input type="checkbox" data-pcol="${k}" ${pcols().has(k) ? "checked" : ""}> ${l}</label>`).join("")}</div>`,
      "v zavihku »Poraba materiala« (artikel in naročilo) in na izpisu porabe · Naziv je vedno prikazan")}
    <h3>Izvoz</h3>
    ${row("Oblika datoteke", seg("exp_fmt", e.fmt, [["xlsx", ".xlsx"], ...(App.meta.ods ? [["xls", ".xls (stari Excel)"], ["ods", ".ods (LibreOffice)"]] : []), ["csv", ".csv"]]),
      `.xlsx odpre Excel in LibreOffice · .xls: stara oblika Excel 97–2003, enaki listi in formule${App.meta.ods ? "" : " · .xls in .ods nista na voljo (na strežniku ni LibreOffica)"} · .csv: samo kosovnica, brez formul`)}
    ${row("Listi", `<div class="ns-cks">${["kos:KOSOVNICA", "odpis:ZA ODPIS MATERIALA"].map((x) => { const [k, l] = x.split(":"); return `<label class="ns-ck"><input type="checkbox" data-sheet="${k}" ${sheets.includes(k) ? "checked" : ""}> ${l}</label>`; }).join("")}</div>`, "velja za .xlsx / .xls / .ods")}
    ${row("Vsebina", seg("exp_vals", e.vals, [["0", "Žive formule"], ["1", "Samo vrednosti"]]), "formule se preračunajo, če v Excelu spremeniš kos ali mero; vrednosti so primerne za pošiljanje dobavitelju")}
    ${row("Bruto na listu ZA ODPIS", seg("exp_bruto", e.bruto, [["kos", "Iz KOSOVNICE (kot stara datoteka)"], ["odpis", "Iz neto na istem listu"]]),
      "iz KOSOVNICE: bruto sešteje vrstice kosovnice, ročni popravek neto na listu ZA ODPIS ga ne spremeni · iz neto: bruto = neto količina × masa/enoto × (1 + škart), zato sledi ročnemu popravku neto mase, neto količine ali škarta (stolpec H); pri palicah s korekcijo in pri vibro mrežah se lahko malo razlikuje od KOSOVNICE · velja za žive formule")}
    ${row("Barve materialov", seg("exp_col", e.col, [["1", "Da"], ["0", "Ne"]]))}
    ${row("Datum v imenu datoteke", seg("exp_date", e.date, [["0", "Ne"], ["1", "Da"]]), "npr. BOBEN POGONSKI 1567-52-12, 522674 2026-10-09.xlsx")}
    <p class="small muted">Osebne nastavitve se shranijo takoj in veljajo samo v tem brskalniku na tem računalniku.</p>`;
}
function bindOsebno() {
  if ($("#o_name")) $("#o_name").oninput = (e) => { lsSet("kos_user", e.target.value.trim()); renderUser(); };
  if ($("#o_acc")) $("#o_acc").onclick = () => Auth.menu();
  ["theme", "density", "fs", "ident", "start"].forEach((k) => bindSeg(k, (v) => PREFS.set(k, v)));
  ["fmt", "vals", "bruto", "col", "date"].forEach((k) => bindSeg("exp_" + k, (v) => lsSet("kos_exp_" + k, v)));
  $$("[data-pcol]").forEach((c) => (c.onchange = () => lsSet("kos_pcols", $$("[data-pcol]").filter((x) => x.checked).map((x) => x.dataset.pcol).join(",") || "none")));
  $$("[data-sheet]").forEach((c) => (c.onchange = () => {
    const on = $$("[data-sheet]").filter((x) => x.checked).map((x) => x.dataset.sheet);
    if (!on.length) { c.checked = true; toast("Vsaj en list mora ostati.", true); return; }
    lsSet("kos_exp_sheets", on.join(","));
  }));
}

// ================================================================ Tiskanje
function nsTisk() {
  const p = NS.c.print, cols = p.cols, ft = p.footer;
  const ck = (obj, k, l) => `<label class="ns-ck"><input type="checkbox" data-ck="${obj}.${k}" ${(obj === "cols" ? cols : ft)[k] ? "checked" : ""}> ${l}</label>`;
  return `<h2>Tiskanje</h2>
    ${row("Logotip", `<div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap">
        <div class="ns-logo">${p.logo ? `<img src="${p.logo}" alt="logotip">` : '<span class="muted small">ni logotipa</span>'}</div>
        <label class="btn sm">Naloži sliko…<input type="file" hidden id="t_logo" accept="image/png,image/jpeg,image/svg+xml"></label>
        ${p.logo ? '<button class="btn sm" id="t_logo_rm">Odstrani</button>' : ""}</div>`, "PNG, JPG ali SVG – npr. logotip s spletne strani (desni klik → Shrani sliko)")}
    ${row("Podjetje", `<input class="f" data-p="company" value="${esc(p.company)}" placeholder="ime podjetja na izpisih (prazno = brez)" style="width:100%">`)}
    ${row("Naslov", `<input class="f" data-p="address" value="${esc(p.address)}" placeholder="npr. Ulica 1, 1000 Kraj" style="width:100%">`)}
    ${row("Kontakt", `<input class="f" data-p="contact" value="${esc(p.contact)}" placeholder="npr. telefon · e-pošta" style="width:100%">`)}
    ${row("Papir", seg("orient", p.orientation, [["portrait", "A4 pokončno"], ["landscape", "A4 ležeče"]]))}
    ${row("Velikost pisave", `<input class="f num" data-p="font" value="${fmtIn(p.font)}" style="width:70px"> pt`, "običajno 9–10 pt")}
    ${row("Barve materialov", seg("colors", p.colors ? "1" : "0", [["1", "Natisni barve"], ["0", "Črno-belo"]]), "črno-belo je bolje za tiskalnike brez barve")}
    ${row("Stolpci v kosovnici", `<div class="ns-cks">${ck("cols", "mat", "Mat.")}${ck("cols", "ident", "IDENT")}${ck("cols", "dims", "Mere")}${ck("cols", "corr", "Korekcija")}${ck("cols", "mass", "Mase")}</div>`, "delavniški list nima mas in IDENT")}
    ${row("Noga", `<div class="ns-cks">${ck("footer", "made", "Izdelal + datum")}${ck("footer", "checked", "Pregledal")}${ck("footer", "sign", "Podpis")}</div>`)}
    ${row("Opomba na dnu", `<input class="f" data-p="note" value="${esc(p.note)}" style="width:100%" placeholder="neobvezno, npr. »Vse mere v mm.«">`)}
    ${row("", `<button class="btn" id="t_try">Poskusni izpis…</button>`, "")}
    <h3>Risbe naročila</h3>
    <p class="small muted">NAROČILO → označi postavke ali sklope → <b>Tiskaj risbe</b>. Risbe se poiščejo v mapi naročila (ime se začne s številko naročila)
      v podmapi RISBE; datoteka spada k risbi, če se njeno ime začne s številko risbe. Risbe iz Inventorja se natisnejo po svojih listih;
      starejše risbe AutoCAD, narisane v modelu z okvirjem, na format iz glave risbe (Format A3) ali po velikosti okvirja – za te izklopi »samo risbe iz Inventorja«.
      Podjetje ima lahko svoje nastavitve (Profili podjetij) – veljajo za naročila z njegovim kupcem.</p>
    ${row("Mapa z naročili", `<input class="f mono" data-dr="root" value="${esc(NS.c.drawings.root)}" style="width:100%" placeholder="npr. \\\\streznik\\NAROCILA">`, "pot, kot jo vidi strežnik")}
    ${row("Kaj se natisne", `<div class="ns-cks">
        <label class="ns-ck"><input type="checkbox" data-drc="a4" ${NS.c.drawings.a4 ? "checked" : ""}> A4</label>
        <label class="ns-ck"><input type="checkbox" data-drc="a3" ${NS.c.drawings.a3 ? "checked" : ""}> A3</label>
        <label class="ns-ck"><input type="checkbox" data-drc="other" ${NS.c.drawings.other ? "checked" : ""}> večji formati (A2 …)</label>
        <label class="ns-ck"><input type="checkbox" data-drc="inventor_only" ${NS.c.drawings.inventor_only ? "checked" : ""}> samo risbe iz Inventorja</label>
        <label class="ns-ck"><input type="checkbox" data-drc="subs" ${NS.c.drawings.subs ? "checked" : ""}> privzeto tudi risbe podsestavov</label>
        <label class="ns-ck" title="1602-01-08ZR se izdela po risbi 1602-01-08 – natisne se ta (enkrat); če je ni, risba ZR"><input type="checkbox" data-drc="mirror" ${NS.c.drawings.mirror !== false ? "checked" : ""}> ZR (zrcaljeni del): natisni osnovno risbo</label></div>`,
      "risbe, ki ne ustrezajo, se preskočijo – v pregledu je zapisano zakaj")}
    ${row("Kopij vsake risbe", `<input class="f num" data-dr="copies" value="${fmtIn(NS.c.drawings.copies)}" style="width:60px">`)}
    ${row("Tiskalniki", `<div id="t_prn" class="small muted">nalagam …</div>`,
      "risbe formata gredo naravnost na ta tiskalnik, brez okna za tiskanje; »v brskalniku« = kot doslej")}
    <h3>Mapa za risbe</h3>
    <p class="small muted">Naslovnica mape za vsak sklop naročila (NAROČILO → Sklopi → Natisni mape). Predloga je risba DXF/DWG; zaprti pravokotniki
      v barvah so mesta za podatke in se ne natisnejo: <b style="color:#2b6cb0">modra</b> kupec · <b style="color:#b83280">vijolična</b> naziv naročila ·
      <b style="color:#b7791f">rumena</b> številka naročila · <b style="color:#2f855a">zelena</b> sklop · <b style="color:#c53030">rdeča</b> seznam risb. Ostalo se natisne, kot je narisano.</p>
    ${row("Predloga", `<div id="t_mapa" class="small muted">nalagam …</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
          <label class="btn sm">Naloži predlogo (DXF / DWG)…<input type="file" hidden id="t_mapa_f" accept=".dxf,.dwg"></label>
          <button class="btn sm" id="t_mapa_def" hidden>Privzeta predloga</button>
          <button class="btn sm" id="t_mapa_try">Poskusni izpis…</button></div>`, "velja takoj, za vse")}
    <h3>Imena datotek</h3>
    <p class="small muted">Za izvoz (.xlsx, .xls, .ods, .csv) in za PDF pri tiskanju. Prazni deli izpadejo skupaj z vejico pred njimi.</p>
    ${row("Artikel", `<input class="f mono" data-fn="artikel" value="${esc(NS.c.files.artikel)}" style="width:100%">
        <div class="small muted" style="margin-top:4px">primer: <b id="fn_a1"></b> · brez številke artikla: <b id="fn_a2"></b></div>`,
      "{naziv} {risba} {artikel}")}
    ${row("Naročilo", `<input class="f mono" data-fn="narocilo" value="${esc(NS.c.files.narocilo)}" style="width:100%">
        <div class="small muted" style="margin-top:4px">primer: <b id="fn_n1"></b></div>`, "{stevilka} {naziv} {kupec}")}
    <h3>Uvožene datoteke</h3>
    ${row("Datoteke iz uvoza", seg("keepimp", NS.c.files.keep_imports ? "1" : "0", [["0", "Ne shranjuj"], ["1", "Shrani k artiklu"]]),
      "DWG / DXF / PDF / Excel, iz katere je bila kosovnica uvožena. Privzeto se ne shrani – risbe so že na strežniku.")}`;
}
function bindTisk() {
  const p = NS.c.print;
  $$("[data-p]").forEach((i) => (i.oninput = () => { p[i.dataset.p] = i.dataset.p === "font" ? num(i.value) || 9 : i.value; nsTouch(); }));
  $$("[data-ck]").forEach((c) => (c.onchange = () => { const [o, k] = c.dataset.ck.split("."); (o === "cols" ? p.cols : p.footer)[k] = c.checked; nsTouch(); }));
  bindSeg("orient", (v) => { p.orientation = v; nsTouch(); });
  bindSeg("colors", (v) => { p.colors = v === "1"; nsTouch(); });
  $("#t_logo").onchange = (e) => {
    const f = e.target.files[0];
    if (!f) return;
    const rd = new FileReader();
    rd.onload = () => {
      if (f.type === "image/svg+xml") { p.logo = rd.result; nsTouch(); nsRender(); return; }
      const img = new Image();
      img.onload = () => {  // shrink big pictures so the setting stays small
        const k = Math.min(1, 800 / img.width, 300 / img.height);
        const cv = document.createElement("canvas");
        cv.width = Math.round(img.width * k); cv.height = Math.round(img.height * k);
        cv.getContext("2d").drawImage(img, 0, 0, cv.width, cv.height);
        p.logo = cv.toDataURL(f.type === "image/jpeg" ? "image/jpeg" : "image/png", 0.92);
        nsTouch(); nsRender();
      };
      img.src = rd.result;
    };
    rd.readAsDataURL(f);
  };
  const fnPrev = () => {
    $("#fn_a1").textContent = fileName(NS.c.files.artikel, { naziv: "BOBEN POGONSKI", risba: "1567-52-12", artikel: "522674" }) + ".xlsx";
    $("#fn_a2").textContent = fileName(NS.c.files.artikel, { naziv: "BOBEN POGONSKI", risba: "1567-52-12", artikel: "" }) + ".xlsx";
    $("#fn_n1").textContent = fileName(NS.c.files.narocilo, { stevilka: "N26-658", naziv: "ELEVATOR ET3", kupec: "" }) + ".xlsx";
  };
  bindSeg("keepimp", (v) => { NS.c.files.keep_imports = v === "1"; nsTouch(); });
  $$("[data-fn]").forEach((i) => (i.oninput = () => { NS.c.files[i.dataset.fn] = i.value; nsTouch(); fnPrev(); }));
  fnPrev();
  if ($("#t_logo_rm")) $("#t_logo_rm").onclick = () => { p.logo = ""; nsTouch(); nsRender(); };
  $$("[data-dr]").forEach((i) => (i.oninput = () => { NS.c.drawings[i.dataset.dr] = i.dataset.dr === "copies" ? Math.max(1, Math.min(10, Math.round(num(i.value) || 1))) : i.value.trim(); nsTouch(); }));
  $$("[data-drc]").forEach((c) => (c.onchange = () => { NS.c.drawings[c.dataset.drc] = c.checked; nsTouch(); }));
  App.api("GET", "/api/printers", undefined, { quiet: true }).then((r) => {
    const box = $("#t_prn");
    if (!box) return;
    const cur = NS.c.drawings.printers = NS.c.drawings.printers || {};
    const qs = r.printers || [];
    box.classList.remove("muted");
    box.innerHTML = `<div style="display:grid;grid-template-columns:auto 1fr;gap:6px 10px;align-items:center;max-width:460px">
      ${["A4", "A3", "A2", "A1", "A0"].map((p) => `<b>${p}</b><select class="f" data-prn="${p}" style="font-size:13px">
        <option value="">v brskalniku</option>
        ${qs.map((q) => `<option value="${esc(q.name)}" ${cur[p] === q.name ? "selected" : ""}>${esc(q.name)} – ${esc(q.state)}</option>`).join("")}
        ${cur[p] && !qs.some((q) => q.name === cur[p]) ? `<option value="${esc(cur[p])}" selected>${esc(cur[p])} – ni na strežniku</option>` : ""}</select>`).join("")}</div>
      ${r.error ? `<div class="small" style="margin-top:6px;color:var(--warn,#b7791f)">${esc(r.error)}</div>`
        : !qs.length ? `<div class="small muted" style="margin-top:6px">Na strežniku ni tiskalnikov – doda jih deploy/ubuntu/printers.sh.</div>` : ""}`;
    $$("[data-prn]", box).forEach((sel) => (sel.onchange = () => { cur[sel.dataset.prn] = sel.value; nsTouch(); }));
  }).catch(() => { const b = $("#t_prn"); if (b) b.textContent = "Tiskalnikov ni bilo mogoče prebrati."; });
  const mapaShow = (t) => {
    const box = $("#t_mapa");
    if (!box) return;
    if (!t) { box.innerHTML = "Ni predloge."; return; }
    const miss = Object.keys(MAPA_BOXES).filter((k) => !(t.fields || {})[k]);
    box.innerHTML = `<div class="mapa-thumb">${mapaSvg(t, { kupec: "KUPEC d.o.o.", naziv: "STROJ X100", stevilka: "N26-0001", sklop: "OBLOGE",
      risbe: ["1602-02-01", "1602-02-01ZR", "1602-02-02", "1602-02-02ZR", "1602-02-03", "1602-02-05", "1602-02-10", "1602-02-12"] }, { boxes: MAPA_BOXES })}</div>
      <div class="small muted" style="margin-top:4px">${esc(t.paper)} ${t.w > t.h ? "ležeče" : "pokončno"}${t.scale && t.scale !== 1 ? ` · risba v merilu ${fmtIn(t.scale)}:1` : ""} ·
      ${t.custom ? "naložena predloga" : "privzeta predloga"}${miss.length ? ` · <span style="color:var(--bad)">manjka: ${miss.join(", ")}</span>` : ""}</div>`;
    $("#t_mapa_def").hidden = !t.custom;
  };
  mapaTemplate(true).then(mapaShow).catch(() => mapaShow(null));
  $("#t_mapa_f").onchange = async (e) => {
    const f = e.target.files[0];
    e.target.value = "";
    if (!f) return;
    try {
      MAPA_T = await App.api("POST", "/api/mapa/template?filename=" + encodeURIComponent(f.name), f);
      mapaShow(MAPA_T);
      toast("Predloga mape je shranjena.");
    } catch { /* message shown */ }
  };
  $("#t_mapa_def").onclick = async () => {
    if (!(await ask("Tvoja predloga mape se zamenja s privzeto.", { title: "Vrnem privzeto predlogo mape?", ok: "Vrni privzeto", danger: true }))) return;
    MAPA_T = await App.api("DELETE", "/api/mapa/template");
    mapaShow(MAPA_T);
  };
  $("#t_mapa_try").onclick = async () => {
    const n = await App.api("GET", "/api/narocila?limit=1");
    const list = Array.isArray(n) ? n : n.items || [];
    if (!list.length) { toast("Ni še nobenega naročila za poskus.", true); return; }
    window.open(`#/tisk/mapa/${list[0].id}`, "_blank");
  };
  $("#t_try").onclick = async () => {
    if (NS.dirty) { toast("Najprej shrani – poskusni izpis uporabi shranjene nastavitve.", true); return; }
    const a = await App.api("GET", "/api/artikli?limit=1");
    if (!a.length) { toast("Ni še nobenega artikla za poskus.", true); return; }
    window.open(`#/tisk/artikel/${a[0].id}/kos/1`, "_blank");
  };
}

// ================================================================ Izračun
// Izračun and Posebna pravila share one lock: both change every kosovnica
function lockBanner(what) {
  return NS.calcOpen ? `<div class="banner" style="border-radius:8px;margin-bottom:10px">Odklenjeno – spremembe veljajo za vse kosovnice. Ob odhodu s strani se spet zaklene.</div>`
    : `<div class="warnbox" style="margin-bottom:10px">🔒 Zaklenjeno. ${what} vpliva na vse kosovnice in naročila, zato ga je treba za urejanje namenoma odkleniti.
       <button class="btn sm" id="calc_unlock" style="margin-left:auto">Odkleni…</button></div>`;
}
function lockedSection(what) {
  if (NS.calcOpen) return false;
  $$("#ns_sec input, #ns_sec select, #ns_sec button").forEach((el) => { if (el.id !== "calc_unlock") el.disabled = true; });
  $$("#ns_sec .seg button").forEach((b) => (b.disabled = true));
  $("#calc_unlock").onclick = async () => {
    if (!(await softUnlock(`${what} vpliva na vse kosovnice in naročila. Spremeni samo, če veš, kaj spreminjaš.`))) return;
    NS.calcOpen = true;
    nsRender();
  };
  return true;
}
function nsIzracun() {
  const c = NS.c.calc, cats = (App.meta && App.meta.categories) || [], st = App.meta.cat_stats || {};
  const catSel = (v, i) => `<select class="f" data-rc="${i}" style="max-width:240px">${cats.map((x) => `<option ${x === v ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>`;
  return `<h2>Izračun</h2>
    ${lockBanner("Izračun")}
    ${row("Cena zvarjenca", `vari <input class="f num" data-c="weld_pct" value="${fmtIn(c.weld_pct)}" style="width:64px"> % · <input class="f num" data-c="weld_eur" value="${fmtIn(c.weld_eur)}" style="width:70px"> €/kg`, "privzeti vrednosti v »Poraba materiala«")}
    ${row("Decimalke za kg", seg("kgdec", c.kg_dec, [[0, "0"], [1, "1"], [2, "2"], [3, "3"]]), "na zaslonu in pri tiskanju")}
    <h3>Zaokroževanje za nabavo</h3>
    <p class="small muted">V »Poraba materiala« in na izpisu se doda stolpec <b>Kupiti</b>: koliko celih palic ali tabel je treba kupiti. Pri tablah je to ocena po površini (brez razreza).</p>
    <table class="t" id="rc_tab"><tr><th>Kategorija</th><th>Kupujemo kot</th><th>Mera</th><th></th></tr>
      ${c.rounding.map((r, i) => `<tr><td>${catSel(r.category, i)}</td>
        <td><select class="f" data-rk="${i}"><option value="bar" ${r.kind === "bar" ? "selected" : ""}>palice / cevi (dolžina)</option><option value="sheet" ${r.kind === "sheet" ? "selected" : ""}>table (š × v)</option></select></td>
        <td>${r.kind === "bar" ? `<input class="f num" data-rl="${i}" value="${fmtIn(r.length)}" style="width:70px"> m`
          : `<input class="f num" data-rw="${i}" value="${r.w || ""}" style="width:76px"> × <input class="f num" data-rh="${i}" value="${r.h || ""}" style="width:76px"> mm`}</td>
        <td><button class="rowx" data-rx="${i}" title="odstrani">✕</button></td></tr>`).join("")}
    </table>
    <button class="btn sm" id="rc_add" style="margin-top:8px">+ pravilo</button>
    <h3>Privzeti izmet po kategorijah</h3>
    <p class="small muted">Velja za <b>nove</b> materiale. Obstoječi materiali imajo vsak svoj izmet; z gumbom »za vse v bazi« ga nastaviš vsem v kategoriji.</p>
    <table class="t" id="sc_tab"><tr><th>Kategorija</th><th class="num">Materialov</th><th class="num">Zdaj v bazi (večina)</th><th>Privzeti izmet za nove</th><th></th></tr>
      ${cats.map((k) => { const s = st[k] || {}, v = c.scrap[k]; return `<tr><td>${esc(k)}</td><td class="num">${s.n || 0}</td><td class="num">${fmt((s.scrap_median || 0) * 100, 1)} %</td>
        <td><input class="f num" data-sc="${esc(k)}" value="${v != null ? fmtIn(v * 100) : ""}" placeholder="${fmt((s.scrap_default || 0) * 100, 1)}" style="width:70px"> %</td>
        <td><button class="btn sm" data-scall="${esc(k)}" title="nastavi ta izmet vsem obstoječim materialom v kategoriji">za vse v bazi</button></td></tr>`; }).join("")}
    </table>`;
}
function bindIzracun() {
  const c = NS.c.calc;
  if (lockedSection("Izračun")) return;   // read-only until deliberately unlocked
  $$("[data-c]").forEach((i) => (i.oninput = () => { c[i.dataset.c] = num(i.value) || 0; nsTouch(); }));
  bindSeg("kgdec", (v) => { c.kg_dec = Number(v); nsTouch(); });
  const R = c.rounding;
  $$("[data-rc]").forEach((s) => (s.onchange = () => { R[Number(s.dataset.rc)].category = s.value; nsTouch(); }));
  $$("[data-rk]").forEach((s) => (s.onchange = () => { const r = R[Number(s.dataset.rk)]; r.kind = s.value; if (r.kind === "bar") r.length = r.length || 6; else { r.w = r.w || 2000; r.h = r.h || 1000; } nsTouch(); nsRender(); }));
  $$("[data-rl]").forEach((i) => (i.oninput = () => { R[Number(i.dataset.rl)].length = num(i.value) || 0; nsTouch(); }));
  $$("[data-rw]").forEach((i) => (i.oninput = () => { R[Number(i.dataset.rw)].w = num(i.value) || 0; nsTouch(); }));
  $$("[data-rh]").forEach((i) => (i.oninput = () => { R[Number(i.dataset.rh)].h = num(i.value) || 0; nsTouch(); }));
  $$("[data-rx]").forEach((b) => (b.onclick = () => { R.splice(Number(b.dataset.rx), 1); nsTouch(); nsRender(); }));
  $("#rc_add").onclick = () => { R.push({ category: (App.meta.categories || [""])[0], kind: "bar", length: 6 }); nsTouch(); nsRender(); };
  $$("[data-sc]").forEach((i) => (i.oninput = () => { const v = num(i.value); if (v == null) delete c.scrap[i.dataset.sc]; else c.scrap[i.dataset.sc] = v / 100; nsTouch(); }));
  $$("[data-scall]").forEach((b) => (b.onclick = async () => {
    const k = b.dataset.scall, inp = $(`[data-sc="${CSS.escape(k)}"]`), v = num(inp.value);
    if (v == null) { toast("Najprej vpiši izmet.", true); inp.focus(); return; }
    if (!(await ask(`Izmet ${fmtIn(v)} % dobijo vsi materiali v kategoriji »${k}«.`, { title: "Nastavim izmet?", ok: "Nastavi" }))) return;
    const r = await App.api("POST", "/api/materials/apply-scrap", { category: k, scrap: v / 100 }, { unlock: true });
    toast(`Posodobljenih ${r.count} materialov.`);
    await App.refreshMeta();
    nsRender();
  }));
}

// ================================================================ Posebna pravila
// Each rule is a card with a check mark. New rules are added here over time.
const RULES = [
  { key: "whole_sheet", title: "Cela tabla pri mrežah",
    text: "Za kategorije, ki se kupujejo v celih tablah (pletene mreže MRE). Če kos zasede več kot nastavljeni delež table, je bruto <b>cela tabla</b> namesto neto + izmet. Kos, ki gre na eno tablo, nikoli ne šteje več kot eno tablo. Kosi, večji od table, se računajo navadno.",
    body: (r) => {
      const cats = (App.meta && App.meta.categories) || [];
      return `<table class="t" id="ws_tab"><tr><th>Kategorija</th><th>Tabla</th><th>Cela tabla, ko kos zasede več kot</th><th></th></tr>
        ${r.items.map((it, i) => `<tr><td><select class="f" data-wc="${i}" style="max-width:240px">${cats.map((x) => `<option ${x === it.category ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></td>
          <td><input class="f num" data-ww="${i}" value="${it.w || ""}" style="width:76px"> × <input class="f num" data-wh="${i}" value="${it.h || ""}" style="width:76px"> mm</td>
          <td><input class="f num" data-wo="${i}" value="${fmtIn(it.over)}" style="width:60px"> % table</td>
          <td><button class="rowx" data-wx="${i}" title="odstrani">✕</button></td></tr>`).join("")}
      </table><button class="btn sm" id="ws_add" style="margin-top:8px">+ kategorija</button>`;
    },
    bind: (r) => {
      const W = r.items;
      $$("[data-wc]").forEach((s) => (s.onchange = () => { W[Number(s.dataset.wc)].category = s.value; nsTouch(); }));
      $$("[data-ww]").forEach((i) => (i.oninput = () => { W[Number(i.dataset.ww)].w = num(i.value) || 0; nsTouch(); }));
      $$("[data-wh]").forEach((i) => (i.oninput = () => { W[Number(i.dataset.wh)].h = num(i.value) || 0; nsTouch(); }));
      $$("[data-wo]").forEach((i) => (i.oninput = () => { W[Number(i.dataset.wo)].over = num(i.value) ?? 0; nsTouch(); }));
      $$("[data-wx]").forEach((b) => (b.onclick = () => { W.splice(Number(b.dataset.wx), 1); nsTouch(); nsRender(); }));
      $("#ws_add").onclick = () => { W.push({ category: (App.meta.categories || []).find((x) => /mre/i.test(x)) || (App.meta.categories || [""])[0], w: 2000, h: 1000, over: 60 }); nsTouch(); nsRender(); };
    } },
  { key: "dxf_holes", title: "Luknje in okna v DXF pozicijah",
    text: "Pri uvozu DXF pozicij za laser se zaprte konture znotraj obrisa (luknje, okna) odštejejo od površine. Tukaj nastaviš, kolikšen delež njihove površine se odšteje – npr. 100 % = točno izrezani del, 0 % = kot da lukenj ni. Konture znotraj luknje (otoki, ki padejo ven z njo) so že del luknje.",
    body: (r) => `<label class="small" style="display:flex;gap:8px;align-items:center">Odštej <input class="f num" id="dh_pct" value="${fmtIn(r.pct ?? 100)}" style="width:64px"> % površine lukenj in oken</label>`,
    bind: (r) => { $("#dh_pct").oninput = (e) => { const v = num(e.target.value); r.pct = v == null ? 100 : Math.max(0, Math.min(100, v)); nsTouch(); }; } },
  { key: "grade_check", title: "Neprepoznan material z risbe → preveri",
    text: "Ko je oblika prepoznana, material z risbe pa ne (npr. »PL 8« in »XYZ-500«), se vrstica privzeto zapiše kot navadno jeklo. S tem pravilom ostane oranžna <b>preveri</b>, dokler nekdo ne potrdi materiala. Velja za uvoz risb, preglednic in starih kosovnic ter za ročno vpisan naziv." },
];
function nsPravila() {
  const R = NS.c.rules;
  return `<h2>Posebna pravila</h2>
    ${lockBanner("Pravilo")}
    <p class="small muted">Pravila, ki odstopajo od navadnega izračuna ali uvoza. Vsako vklopiš ali izklopiš s kljukico; nastavitve izklopljenega pravila ostanejo shranjene.</p>
    ${RULES.map((d) => { const r = R[d.key] || { on: false }; return `<div class="rulecard ${r.on ? "on" : ""}">
      <label class="rulehead"><input type="checkbox" data-rule="${d.key}" ${r.on ? "checked" : ""}> <b>${esc(d.title)}</b></label>
      <p class="small">${d.text}</p>
      ${d.body ? `<div class="rulebody">${d.body(r)}</div>` : ""}
    </div>`; }).join("")}`;
}
function bindPravila() {
  const R = NS.c.rules;
  if (lockedSection("Pravilo")) return;
  $$("[data-rule]").forEach((c) => (c.onchange = () => { R[c.dataset.rule].on = c.checked; c.closest(".rulecard").classList.toggle("on", c.checked); nsTouch(); }));
  RULES.forEach((d) => d.bind && d.bind(R[d.key]));
}

// ================================================================ Zaloga SAOP (kos/stock.py)
const ZS = { st: null, probe: null, loaded: false };
const ZCOLS = [["ident", "IDENT", "šifra materiala v SAOP – obvezno"], ["qty", "Količina", "zaloga – obvezno"],
  ["unit", "Enota mere", "KG, M, M2, KOS … – če stolpca ni, velja »enota brez stolpca«"], ["warehouse", "Skladišče", "če jih je več"],
  ["name", "Naziv", "za prikaz neprepoznanih šifer"], ["available", "Razpoložljivo", "če SAOP posebej pove prosto količino"]];
function nsZaloga() {
  const s = NS.c.stock, ro = Auth.required && !Auth.isAdmin() ? "disabled" : "";
  if (!ZS.loaded) return `<h2>Zaloga SAOP</h2><div class="muted">Nalagam…</div>`;
  const heads = ZS.probe ? ZS.probe.headers : [];
  const colSel = (k) => {
    const v = s.cols[k] || "", opts = [...new Set([...heads, v].filter(Boolean))];
    return `<select class="f" data-zcol="${k}" ${ro} style="min-width:220px"><option value="">—</option>${opts.map((h) => `<option ${h === v ? "selected" : ""}>${esc(h)}</option>`).join("")}</select>`
      + (ZS.probe && ZS.probe.suggest[k] && ZS.probe.suggest[k] !== v ? ` <button type="button" class="btn sm" data-zsug="${k}" ${ro}>predlog: ${esc(ZS.probe.suggest[k])}</button>` : "");
  };
  const whs = [...new Set([...(ZS.probe ? ZS.probe.warehouses : []), ...s.warehouses])];
  return `<h2>Zaloga SAOP</h2>
    <p class="muted small" style="margin-top:-6px">SAOP naj zalogo redno izvaža v datoteko CSV (ali Excel). Kosovnice jo preberejo in pokažejo zalogo
      v Poraba materiala (stolpec Zaloga). V SAOP Kosovnice ne pišejo. Datoteko bere <b>strežnik</b> – račun, pod katerim tečejo Kosovnice,
      mora imeti dostop do mape.</p>
    <div id="zs_status">${zsStatusHtml()}</div>
    <h3 class="ns-h3">Datoteka</h3>
    ${row("Branje zaloge", seg("z_on", s.enabled ? "1" : "0", [["1", "Vklopljeno"], ["0", "Izklopljeno"]]), "izklopljeno = stolpec Zaloga je prazen")}
    ${row("Datoteka ali mapa", `<input class="f mono" data-zs="path" ${ro} value="${esc(s.path)}" style="width:100%" placeholder="npr. \\\\streznik\\SAOP\\zaloga.csv ali \\\\streznik\\SAOP\\izvoz">`,
      "pot, kot jo vidi strežnik; pri mapi se uporabi najnovejša datoteka, ki ustreza imenu spodaj")}
    ${row("Ime datoteke v mapi", `<input class="f mono" data-zs="pattern" ${ro} value="${esc(s.pattern)}" style="width:200px" placeholder="*.csv">`, "npr. zaloga*.csv (* = karkoli)")}
    ${row("Preveri vsakih", `<input class="f num" data-zs="interval_min" data-num ${ro} value="${s.interval_min}" style="width:70px"> min`, "nova ali spremenjena datoteka se prebere; ista se ne bere znova")}
    ${row("Opozori, če je starejša od", `<input class="f num" data-zs="max_age_h" data-num ${ro} value="${s.max_age_h}" style="width:70px"> ur`, "zaloga se še vedno pokaže, a z opozorilom")}
    <div class="ns-row"><div class="ns-l"></div><div class="ns-c" style="gap:8px;display:flex;flex-wrap:wrap">
      <button type="button" class="btn" id="zs_probe" ${ro}>Preberi glavo datoteke</button>
      <button type="button" class="btn" id="zs_read" ${ro} title="prebere zalogo s shranjenimi nastavitvami">Preberi zalogo zdaj</button></div></div>
    ${ZS.probe ? `<div class="zs-probe"><b>${esc(ZS.probe.file)}</b> <span class="muted">· ${esc(fmtWhen(ZS.probe.modified))} · ${nn(ZS.probe.rows, "vrstic")} · glava v vrstici ${ZS.probe.header_row}</span>
      <div style="overflow-x:auto;margin-top:6px"><table class="t small"><tr>${ZS.probe.headers.map((h) => `<th>${esc(h)}</th>`).join("")}</tr>
      ${ZS.probe.sample.map((r) => `<tr>${ZS.probe.headers.map((_, i) => `<td>${esc(r[i] || "")}</td>`).join("")}</tr>`).join("")}</table></div></div>` : ""}
    <h3 class="ns-h3">Oblika datoteke</h3>
    ${row("Ločilo", seg("z_sep", s.sep, [["auto", "Samodejno"], [";", ";"], [",", ","], ["tab", "Tab"], ["|", "|"]]))}
    ${row("Kodiranje", seg("z_enc", s.encoding, [["auto", "Samodejno"], ["utf-8", "UTF-8"], ["cp1250", "Windows (cp1250)"], ["latin-1", "Latin-1"]]), "pri samodejnem se šumniki prepoznajo sami")}
    ${row("Vrstica z naslovi stolpcev", `<input class="f num" data-zs="header_row" data-num ${ro} value="${s.header_row || ""}" placeholder="samodejno" style="width:100px">`, "prazno = poišče samo")}
    <h3 class="ns-h3">Stolpci</h3>
    ${ZS.probe ? "" : `<p class="small muted">Klikni <b>Preberi glavo datoteke</b>, da se pokažejo stolpci iz datoteke.</p>`}
    ${ZCOLS.map(([k, l, h]) => row(l, colSel(k), h)).join("")}
    ${row("Šteje", seg("z_av", s.use_available ? "1" : "0", [["0", "Količina"], ["1", "Razpoložljivo"]]), "katera številka je zaloga")}
    ${row("IDENT 00034 = 34", seg("z_zero", s.ident_zeros ? "1" : "0", [["1", "Da"], ["0", "Ne"]]), "vodilne ničle se ne upoštevajo (Excel jih rad pobriše)")}
    <h3 class="ns-h3">Enote</h3>
    ${[["kg", "kg"], ["m", "m (palice, profili)"], ["m2", "m² (pločevina)"], ["kos", "kos"]].map(([k, l]) =>
      row(l, `<input class="f mono" data-zu="${k}" ${ro} value="${esc(s.units[k])}" style="width:260px">`, k === "kg" ? "imena enot v datoteki, ločena z vejico" : "")).join("")}
    ${row("Enota brez stolpca", seg("z_du", s.default_unit, [["own", "Enota materiala (m / m² / kos)"], ["kg", "kg"]]), "če datoteka nima stolpca z enoto")}
    <p class="small muted">Zaloga v kg se pretvori v m, m² ali kos z maso materiala na enoto (in obratno).</p>
    <h3 class="ns-h3">Skladišča</h3>
    ${whs.length ? row("Upoštevaj", `<div class="zs-wh">${whs.map((w) => `<label class="chk"><input type="checkbox" data-zwh="${esc(w)}" ${ro} ${s.warehouses.includes(w) ? "checked" : ""}> ${esc(w)}</label>`).join("")}</div>`,
      "nič označeno = vsa skladišča") : `<p class="small muted">${s.cols.warehouse ? "Klikni Preberi glavo datoteke za seznam skladišč." : "Stolpec za skladišče ni izbran – štejejo vsa."}</p>`}
    <h3 class="ns-h3">Rezervacije</h3>
    ${row("Odštej potrebe drugih potrjenih naročil", seg("subtract", s.subtract_other ? "1" : "0", [["1", "Da"], ["0", "Ne"]]),
      "SAOP pokaže material šele, ko je izdan; z »Da« ena tabla ne šteje dvakrat za dve naročili")}
    ${row("… potrjenih v zadnjih", `<input class="f num" data-zs="reserve_days" data-num ${ro} value="${s.reserve_days}" style="width:70px"> dneh`, "starejša naročila so verjetno že izdana")}`;
}
function zsStatusHtml() {
  const t = ZS.st;
  if (!t) return "";
  const when = (x) => (x ? esc(fmtWhen(x)) : "—");
  if (t.state === "off" && !t.file) return `<div class="zs-st muted">Branje zaloge je izklopljeno.</div>`;
  return `<div class="zs-st ${t.state === "error" ? "bad" : t.stale ? "warn" : "ok"}">
    ${t.error ? `<div><b>${t.state === "error" ? "Napaka" : "Opomba"}:</b> ${esc(t.error)}</div>` : ""}
    ${t.file ? `<div><b>Zaloga iz</b> <span class="mono">${esc(t.file)}</span> · datoteka ${when(t.file_time)}${t.stale ? ` <span class="badge warn">starejša od ${NS.c.stock.max_age_h} ur</span>` : ""} · prebrano ${when(t.read_at)}</div>
      <div>${nn(t.rows, "vrstic")} · ${t.items} šifer · ${t.matched} najdenih v bazi materialov · zaloga znana za ${t.materials_found} od ${t.materials_with_ident} materialov z IDENT
        ${t.bad_rows ? ` · <span class="badge warn">${t.bad_rows} vrstic brez prebrane količine</span>` : ""}</div>
      ${t.units_unknown && t.units_unknown.length ? `<div>Neznane enote: <b>${esc(t.units_unknown.join(", "))}</b> – dodaj jih pod Enote.</div>` : ""}
      ${t.unmatched && t.unmatched.length ? `<details><summary>Šifre, ki jih ni v bazi materialov (${t.items - t.matched})</summary><div class="mono small">${t.unmatched.map(esc).join(", ")}${t.items - t.matched > t.unmatched.length ? " …" : ""}</div></details>` : ""}
      ${t.settings_changed ? `<div class="small">Nastavitve so se spremenile – klikni <b>Preberi zalogo zdaj</b> (po shranjevanju).</div>` : ""}`
      : "<div>Zaloga še ni prebrana.</div>"}
    <div class="small muted">Zadnji pregled: ${when(t.last_check)}</div></div>`;
}
async function zsLoad() {
  const r = await App.api("GET", "/api/stock");
  ZS.st = r.status;
  if (!ZS.loaded) {   // missing settings get their defaults (an older settings record)
    NS.c.stock = Object.assign({}, r.cfg, NS.c.stock || {});
    NS.c.stock.cols = Object.assign({}, r.cfg.cols, (NS.c.stock || {}).cols || {});
    NS.c.stock.units = Object.assign({}, r.cfg.units, (NS.c.stock || {}).units || {});
    if (!Array.isArray(NS.c.stock.warehouses)) NS.c.stock.warehouses = [];
    ZS.loaded = true;
    if (NS.sec === "zaloga") nsRender();
  } else if ($("#zs_status")) $("#zs_status").innerHTML = zsStatusHtml();
}
function bindZaloga() {
  if (!ZS.loaded) { zsLoad(); return; }
  const s = NS.c.stock;
  bindSeg("subtract", (v) => { s.subtract_other = v === "1"; nsTouch(); });
  bindSeg("z_on", (v) => { s.enabled = v === "1"; nsTouch(); });
  bindSeg("z_sep", (v) => { s.sep = v; nsTouch(); });
  bindSeg("z_enc", (v) => { s.encoding = v; nsTouch(); });
  bindSeg("z_av", (v) => { s.use_available = v === "1"; nsTouch(); });
  bindSeg("z_zero", (v) => { s.ident_zeros = v === "1"; nsTouch(); });
  bindSeg("z_du", (v) => { s.default_unit = v; nsTouch(); });
  $$("[data-zs]").forEach((i) => (i.oninput = () => { s[i.dataset.zs] = i.dataset.num !== undefined ? (num(i.value) || 0) : i.value; nsTouch(); }));
  $$("[data-zu]").forEach((i) => (i.oninput = () => { s.units[i.dataset.zu] = i.value; nsTouch(); }));
  $$("[data-zcol]").forEach((i) => (i.onchange = () => { s.cols[i.dataset.zcol] = i.value; nsTouch(); }));
  $$("[data-zsug]").forEach((b) => (b.onclick = () => { s.cols[b.dataset.zsug] = ZS.probe.suggest[b.dataset.zsug]; nsTouch(); nsRender(); }));
  $$("[data-zwh]").forEach((c) => (c.onchange = () => {
    s.warehouses = $$("[data-zwh]").filter((x) => x.checked).map((x) => x.dataset.zwh); nsTouch();
  }));
  if ($("#zs_probe")) $("#zs_probe").onclick = async () => {
    const b = $("#zs_probe"); b.disabled = true;
    try {
      ZS.probe = await App.api("POST", "/api/stock/probe", s);
      let auto = 0;
      for (const [k, v] of Object.entries(ZS.probe.suggest)) if (v && !s.cols[k]) { s.cols[k] = v; auto++; }
      if (auto) { nsTouch(); toast(`Stolpci izbrani po imenih (${auto}) – preveri in shrani.`); }
      nsRender();
    } finally { if ($("#zs_probe")) $("#zs_probe").disabled = false; }
  };
  if ($("#zs_read")) $("#zs_read").onclick = async () => {
    if (NS.dirty) { toast("Najprej shrani skupne nastavitve, nato preberi zalogo.", true); return; }
    const r = await App.api("POST", "/api/stock/read");
    ZS.st = r.status;
    $("#zs_status").innerHTML = zsStatusHtml();
    toast(ZS.st.state === "error" ? "Zaloge ni bilo mogoče prebrati – glej napako zgoraj." : "Zaloga prebrana.", ZS.st.state === "error");
  };
  clearInterval(ZS.timer);
  ZS.timer = setInterval(() => { if (NS.sec === "zaloga" && $("#zs_status")) zsLoad(); else clearInterval(ZS.timer); }, 15000);
}

// ================================================================ Uvoz – profili podjetij
function nsUvoz() {
  return `<h2>Profili podjetij</h2>
    <p class="small muted" style="margin-top:0">Podjetja, ki pošiljajo kosovnice, sezname in risbe: kako jih Kosovnice prepozna in prebere ter kako natisne njihove risbe.
      Pri uvozu se podjetje izbere samo – po glavi tabele (tudi če se je malo spremenila) ali po kupcu naročila – ali ga izbereš sam nad stolpci.
      Pri tiskanju risb odloča kupec naročila. Spremembe se shranijo takoj in veljajo za vse.</p>
    <div style="margin:10px 0;display:flex;gap:8px;flex-wrap:wrap"><button class="btn sm primary" id="u_new">+ Novo podjetje</button>
      <span style="flex:1"></span>
      <button class="btn sm" id="u_exp" title="vsa podjetja in vse oblike tabel v datoteko .json – za drugo Kosovnice ali za shranitev">Izvozi vse…</button>
      <label class="btn sm" title="profile iz datoteke, ki jo je izvozila Kosovnice">Uvozi iz datoteke…<input type="file" hidden id="u_imp" accept=".json,application/json"></label></div>
    <div id="u_co" class="muted small">Nalagam…</div>
    <h3>Predlagani sklopi za vse kupce</h3>
    <p class="small muted">Sklopi, ki jih naročilo ponudi (v stolpcu Sklop in na zavihku Sklopi), ker se ponavljajo med naročili in stroji.
      Vsak v svoji vrstici. Za <b>=</b> lahko dodaš, katere postavke spadajo vanj (ločeno s <b>;</b>): vzorec številke risbe z <b>*</b> ali besede iz naziva ali opombe
      postavke – npr. <span class="mono">POGON = 1561-03-*; ET-2</span>. Podjetje ima lahko še svoje (Uredi podjetje → Naročila); ta veljajo za vse.</p>
    <textarea class="f mono" id="u_sk" rows="6" style="width:100%;max-width:720px" placeholder="TRANSPORTERJI&#10;POGON = 1561-03-*&#10;NAKLADALNIK = nakladalnik">${esc(Importer.skText(NS.c.sklopi))}</textarea>
    <div style="margin:6px 0 16px"><button class="btn sm primary" id="u_sksave">Shrani sklope</button> <span class="small muted">skupna nastavitev${App.company.has_password || Auth.required ? " – shrani jo skrbnik" : ""}</span></div>
    <h3>Shranjene oblike tabel</h3>
    <p class="small muted">Nastanejo same, ko pri uvozu potrdiš stolpce. Če uvoz bere napačne stolpce, obliko izbriši – ali pri uvozu popravi stolpce in potrdi.</p>
    <div id="u_lay" class="muted small">Nalagam…</div>`;
}
async function bindUvoz() {
  const [cos, lays] = await Promise.all([App.api("GET", "/api/import/companies"), App.api("GET", "/api/import/profiles")]);
  if (!$("#u_co")) return;
  const F = { pos: "Poz.", naziv: "Naziv", mat: "Material", qty: "Kos", length: "Dolžina", width: "Širina", dims: "Mere", corr: "Korekcija",
    drawing_no: "Št. risbe", artikel_no: "Artikel", note: "Opomba", mass: "Masa", thick: "Debelina" };
  const sum = (r) => [r.skip.length ? `preskoči: ${r.skip.join(", ")}` : "", r.stop.length ? `konec pri: ${r.stop.join(", ")}` : "",
    r.replace.length ? `${nn(r.replace.length, "besed")} za materiale` : "", r.unit !== "mm" ? `mere v ${r.unit}` : "",
    (r.sklopi || []).length ? `${nn(r.sklopi.length, "sklopov")}` : "",
    r.print && r.print.own ? `tisk: ${["a4", "a3", "other"].filter((k) => r.print[k]).map((k) => (k === "other" ? "večji" : k.toUpperCase())).join("/") || "nič"}${r.print.inventor_only ? "" : ", vse risbe"}${r.print.mirror ? ` · zrcaljeni ${r.print.mirror_suffix}` : ""}${r.print.copies > 1 ? ` · ${r.print.copies}×` : ""}` : ""]
    .filter(Boolean).join(" · ");
  $("#u_co").innerHTML = cos.length ? `<table class="t"><tr><th>Podjetje</th><th>Kupec v naročilih</th><th>Pravila</th><th class="num">Oblik tabel</th><th></th></tr>
    ${cos.map((c, i) => `<tr><td><b>${esc(c.name)}</b></td><td class="small">${esc(c.customer || "—")}</td><td class="small">${esc(sum(c.rules) || "—")}</td>
      <td class="num">${c.layouts}</td><td style="white-space:nowrap"><button class="btn sm" data-cedit="${i}">Uredi</button>
        <button class="btn sm" data-cexp="${c.id}" title="to podjetje in njegove oblike tabel v datoteko">Izvozi</button></td></tr>`).join("")}</table>`
    : `<p>Še ni nobenega podjetja. Dodaj ga tu ali pri uvozu (nad stolpci: Podjetje → + novo podjetje).</p>`;
  $("#u_lay").innerHTML = lays.length ? `<table class="t"><tr><th>Glava tabele</th><th>Stolpci</th><th>Podjetje</th><th>Zadnjič</th><th></th></tr>
    ${lays.map((p, i) => `<tr><td class="mono small" style="max-width:340px;white-space:normal">${esc(p.headers.filter(Boolean).join(" · ").slice(0, 120))}</td>
      <td class="small">${Object.entries(p.mapping).map(([k, v]) => `${esc(String(p.headers[k] || Number(k) + 1).slice(0, 14))}→${esc(F[v] || v)}`).join(", ")}</td>
      <td><select class="f" data-lco="${i}" style="font-size:12px;padding:2px 4px;max-width:180px"><option value="">—</option>
        ${cos.map((c) => `<option value="${c.id}" ${p.company_id === c.id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></td>
      <td class="small muted">${esc((p.updated || "").replace("T", " ").slice(0, 16))}</td>
      <td><button class="rowx" data-pdel="${i}" title="izbriši obliko tabele" aria-label="izbriši obliko tabele">✕</button></td></tr>`).join("")}</table>` : "Ni shranjenih oblik tabel.";
  $("#u_new").onclick = async () => { if (await Importer.editCompany(null)) bindUvoz(); };
  $("#u_sksave").onclick = async () => {
    try { App.company = await App.api("PUT", "/api/company", { sklopi: $("#u_sk").value }); } catch { return; }
    NS.c.sklopi = App.company.sklopi;
    $("#u_sk").value = Importer.skText(App.company.sklopi);
    toast(`Shranjeno: ${nn(App.company.sklopi.length, "sklopov")}.`);
  };
  $("#u_exp").onclick = () => download("/api/import/companies/export");
  $$("[data-cexp]").forEach((b) => (b.onclick = () => download(`/api/import/companies/export?id=${b.dataset.cexp}`)));
  $("#u_imp").onchange = async (e) => {
    const f = e.target.files[0];
    e.target.value = "";
    if (!f) return;
    const body = await f.arrayBuffer();
    const chk = await App.api("POST", "/api/import/companies/import?mode=check", body);
    const nNew = chk.companies_new.length, nOld = chk.companies_existing.length, nL = chk.layouts_new + chk.layouts_changed;
    if (!nNew && !nOld && !nL) { toast("V datoteki ni ničesar novega."); return; }
    const what = [nNew ? `Nova podjetja (${nNew}): ${chk.companies_new.join(", ")}` : "",
      nOld ? `Že obstajajo (${nOld}): ${chk.companies_existing.join(", ")}` : "",
      nL ? `Oblike tabel: ${nL}` : "",
      (chk.rules_dropped || []).length ? `Izpuščeni vzorci (pokvarjeni ali prepočasni): ${chk.rules_dropped.join("; ")}` : ""].filter(Boolean).join("\n");
    const a = nOld && Auth.isAdmin()
      ? await ask(`${what}\n\n»Zamenjaj obstoječe« prepiše pravila in stolpce obstoječih podjetij s tistimi iz datoteke. »Dodaj samo novo« jih pusti in doda, česar še ni.`,
        { title: `Uvozim profile iz ${f.name}?`, ok: "Zamenjaj obstoječe", alt: "Dodaj samo novo" })
      : await ask(nOld ? `${what}\n\nObstoječa podjetja ostanejo, kot so (zamenja jih lahko samo skrbnik); doda se, česar še ni.` : what,
        { title: `Uvozim profile iz ${f.name}?`, ok: "Uvozi" });
    if (!a) return;
    const r = await App.api("POST", `/api/import/companies/import?mode=${a === true && nOld ? "replace" : "new"}`, body);
    toast(`Uvoženo – nova podjetja: ${r.companies_new.length}, nove oblike tabel: ${r.layouts_new}${r.layouts_changed ? `, posodobljene: ${r.layouts_changed}` : ""}.`);
    bindUvoz();
  };
  $$("[data-cedit]").forEach((b) => (b.onclick = async () => { if (await Importer.editCompany(cos[Number(b.dataset.cedit)])) bindUvoz(); }));
  $$("[data-lco]").forEach((s) => (s.onchange = async () => {
    await App.api("POST", "/api/import/profiles/assign", { id: lays[Number(s.dataset.lco)].id, company_id: s.value ? Number(s.value) : null });
    toast("Shranjeno."); bindUvoz();
  }));
  $$("[data-pdel]").forEach((b) => (b.onclick = async () => {
    await App.api("POST", "/api/import/profiles/delete", { id: lays[Number(b.dataset.pdel)].id });
    bindUvoz();
  }));
}

// ================================================================ Sistem
// ------------------------------------------------------------ Ponudbe: the suggested offer number
function offerExample(f) {
  const d = new Date(), z = (x) => String(x).padStart(2, "0");
  return String(f || "").replace("{YYYY}", d.getFullYear()).replace("{YY}", z(d.getFullYear() % 100)).replace("{MM}", z(d.getMonth() + 1)).replace("{DD}", z(d.getDate())).replace("{#}", "1");
}
function nsPonudbe() {
  const f = (NS.c.offers || {}).format || "";
  return `<h2>Ponudbe</h2>
    <p class="small muted" style="max-width:720px">Ponudba je zapis naročila s številko ponudbe in brez številke naročila: v njej izračunaš material,
      v GNEZDU pa dele gnezdiš pod projektom, poimenovanim po številki ponudbe. Ko kupec potrdi, v isti zapis vpišeš številko naročila
      (gumb <b>V naročilo</b>) – obe številki ostaneta, zato se nič ne uvaža ali gnezdi znova. SOVA ponudb ne prikazuje.</p>
    ${row("Oblika številke ponudbe", `<input class="f mono" id="of_fmt" value="${esc(f)}" style="width:260px" spellcheck="false">
      <div class="small muted" style="margin-top:4px">Primer danes: <b class="mono" id="of_ex">${esc(offerExample(f))}</b></div>`,
      "{YYYY} leto, {YY} leto na dve mesti, {MM} mesec, {DD} dan, {#} zaporedna številka tisti dan. Brez presledkov – GNEZDO projekt prepozna po prvi besedi imena.")}`;
}
function bindPonudbe() {
  $("#of_fmt").oninput = (e) => {
    NS.c.offers = { ...(NS.c.offers || {}), format: e.target.value.trim() };
    $("#of_ex").textContent = offerExample(NS.c.offers.format);
    nsTouch();
  };
}

// ------------------------------------------------------------ Diagnostični dnevnik (as in GNEZDO)
function nsDnevnik() {
  return `<h2>Diagnostični dnevnik</h2>
    <p class="small muted" style="max-width:820px">Kosovnice zapisujejo, kaj se dogaja na strežniku in v vsakem brskalniku: shranjevanja, uvozi, potrjena naročila,
      tiskanje, klici AI in vsako napako – kdo in kdaj. Ko gre kaj narobe, to prijavi tukaj, nato prenesi dnevnik in ga pošlji, da se
      lahko pogleda brez opisovanja vseh korakov. Imena naročil, artiklov in uporabnikov so v njem; gesla in vsebina datotek niso.
      Ostane na strežniku največ 30 dni.</p>
    <div id="lg_box"><p class="small muted">Nalagam …</p></div>`;
}

async function bindDnevnik() {
  const box = $("#lg_box");
  const s = await Diag.settings();
  if (!box || !document.body.contains(box)) return;
  if (!s) { box.innerHTML = '<p class="small muted">Dnevnika ni mogoče odpreti (strežnik ni odgovoril).</p>'; return; }
  const days = (n) => (n === 1 ? "dan" : n === 2 ? "dneva" : n < 5 ? "dnevi" : "dni");
  box.innerHTML = `
    ${row("Vodi diagnostični dnevnik", `<label class="chk"><input type="checkbox" id="lg_on" ${s.enabled ? "checked" : ""} ${Auth.isAdmin() ? "" : "disabled"}> vklopljen</label>`,
      `za vse na tem strežniku; izklopljen ne zapiše ničesar več${Auth.isAdmin() ? "" : " · vklopi ali izklopi ga lahko samo skrbnik"}`)}
    <p class="small muted" style="margin:-4px 0 14px">${s.files ? `${s.files} ${days(s.files)} shranjenih, ${s.size_mb < 0.1 ? "pod 0,1" : String(s.size_mb).replace(".", ",")} MB, od ${s.oldest}` : "Zapisanega še ni nič"} · mapa <span class="mono">${esc(s.dir)}</span></p>
    <h3>Prijavi težavo</h3>
    <p class="small muted">Na kratko napiši, kaj je šlo narobe: v dnevnik gre kot označen zapis v tem trenutku, skupaj s tem, kar je ta brskalnik naredil tik pred tem.</p>
    <textarea class="f" id="lg_text" rows="3" style="width:100%;max-width:720px" placeholder="npr. Uvoz naročilnice STEM se ustavi pri 2. strani, naročilo N26-0412" ${s.enabled ? "" : "disabled"}></textarea>
    <div style="margin:6px 0 16px"><button class="btn sm primary" id="lg_send" disabled>Prijavi</button>
      ${s.enabled ? "" : '<span class="small muted">Dnevnik je izklopljen: vklopi ga, da lahko prijaviš.</span>'}</div>
    <h3>Prenesi dnevnik</h3>
    ${Auth.required && !Auth.isAdmin() ? '<p class="small muted">Dnevnik lahko prenese samo skrbnik. Ko prijaviš težavo, mu povej, kdaj je bilo.</p>' : `
    <div style="display:flex;gap:8px;align-items:center"><select class="f" id="lg_days" style="width:auto">
      ${[[1, "Danes"], [3, "Zadnji 3 dnevi"], [7, "Zadnjih 7 dni"], [30, "Zadnjih 30 dni"]].map(([d, l]) => `<option value="${d}" ${d === 3 ? "selected" : ""}>${l}</option>`).join("")}</select>
      <a class="btn sm" id="lg_dl" href="/api/logs/download?days=3" download>Prenesi (zip)</a></div>`}`;
  $("#lg_on").onchange = async (e) => {
    const on = e.target.checked;
    try {
      if (!on) await Diag.flush();          // what was collected until now still goes in
      await App.api("PUT", "/api/logs/settings", { enabled: on, by: App.user() || Diag.browserId });
      toast(on ? "Dnevnik je vklopljen." : "Dnevnik je izklopljen.");
    } catch { e.target.checked = !on; }
    bindDnevnik();
  };
  const t = $("#lg_text"), send = $("#lg_send");
  t.oninput = () => (send.disabled = !t.value.trim() || !s.enabled);
  send.onclick = async () => {
    send.disabled = true;
    await Diag.flush();
    try {
      await App.api("POST", "/api/logs/report", { user: App.user(), browser: Diag.browserId, text: t.value.trim(),
        context: { page: location.hash, screen: `${innerWidth}x${innerHeight}` } });
      toast(`Prijavljeno ob ${new Date().toLocaleTimeString("sl-SI", { hour: "2-digit", minute: "2-digit" })}. ${Auth.required && !Auth.isAdmin() ? "Povej skrbniku, da je zapisano." : "Prenesi dnevnik spodaj in ga pošlji z nekaj besedami."}`, false, 6000);
      t.value = "";
    } catch { send.disabled = false; }
  };
  if ($("#lg_dl")) {
    $("#lg_days").onchange = (e) => ($("#lg_dl").href = `/api/logs/download?days=${e.target.value}`);
    $("#lg_dl").onclick = () => { Diag.flush(); };
  }
}

function nsSistem() {
  return `<h2>Sistem</h2>
    ${row("Najvišji IDENT v SAOP", `<input class="f mono" id="s_floor" value="${esc(App.meta.ident_floor || "")}" style="width:120px"> <button class="btn sm" id="s_floor_ok">Shrani</button>`, "gumb »Predlagaj« pri novem materialu predlaga naslednjo številko")}
    ${Auth.required ? row("Uporabniki in gesla", Auth.isAdmin() ? '<a class="btn sm" href="#/administracija">Odpri Administracijo</a>' : "ureja jih skrbnik",
        "skupne nastavitve in Prepoznavanje lahko spreminjajo samo skrbniki") : row("Geslo za skupne nastavitve", `<input class="f" type="password" id="s_pw" placeholder="${App.company.has_password ? "novo geslo" : "geslo"}" style="width:200px" autocomplete="new-password">
        <button class="btn sm" id="s_pw_ok">${App.company.has_password ? "Zamenjaj" : "Nastavi"}</button>
        ${App.company.has_password ? '<button class="btn sm" id="s_pw_rm">Odstrani geslo</button>' : ""}`,
      "neobvezno – ščiti skupne nastavitve in Prepoznavanje (oblike, pripone). Pozabljeno geslo: na strežniku v mapi aplikacije zaženi ponastavi_geslo.bat (podatki ostanejo)")}
    ${row("Baza", `${dbName(App.meta.dialect)} · ${App.meta.materials} materialov
        ${(App.meta.dialect || "sqlite") === "sqlite" && Auth.isAdmin() ? ' · <a href="/api/backup">prenesi varnostno kopijo</a>' : ""}`)}
    ${!Auth.required || Auth.isAdmin() ? row("ODA File Converter", '<div id="oda_box" class="small muted">…</div>',
      "pretvori DWG za prvi način branja kosovnice, za tiskanje risb in DXF za laser. Posodobi ga IT: nov paket z opendesign.com namesti na strežnik (zahteva sprejem licence, zato tu ni gumba).") : ""}
    ${!Auth.required || Auth.isAdmin() ? row("CADCraft", '<div id="cc_box" class="small muted">…</div>',
      "odpre DWG za pogon SRAKA – drugi način branja kosovnice z risbe. Nova različica se preveri s kontrolno vsoto in preizkusi; prejšnje ostanejo, da se lahko vrneš.") : ""}`;
}

// ---- CADCraft: installed, the newest on GitHub, update, go back
async function ccDraw(rel) {
  const box = $("#cc_box");
  if (!box) return;
  let st;
  try { st = await App.api("GET", "/api/cadcraft", undefined, { quiet: true }); } catch (e) { box.textContent = e.message; return; }
  const a = st.active, j = st.job || {};
  if ($("#oda_box")) {
    $("#oda_box").className = "";
    $("#oda_box").innerHTML = `${st.oda ? `Nameščen${st.oda !== "?" ? `: <b class="mono">${esc(st.oda)}</b>` : ""}` : '<span style="color:var(--bad)">ni nameščen</span>'}
      · <a href="https://www.opendesign.com/guestfiles/oda_file_converter" target="_blank" rel="noopener">najnovejša različica na opendesign.com</a>`;
  }
  const others = (st.versions || []).filter((v) => !a || v.version !== a.version);
  box.className = "";
  box.innerHTML = `
    <div>${a ? `Uporabljen: <b class="mono">${esc(a.version)}</b> <span class="small muted">(${a.where === "sistem" ? "nameščen na strežniku" : "posodobljen iz nastavitev"})</span>`
      : '<span style="color:var(--bad)">ni nameščen</span> – DWG se bere samo z ODA'}
      ${st.fixed ? `<div class="small muted">Določen v config.ini: <span class="mono">${esc(st.fixed_path)}</span> – posodobiš ga tam.</div>` : ""}</div>
    ${others.length ? `<div class="small" style="margin-top:4px">Tudi nameščeno: ${others.map((v) => `<span class="mono">${esc(v.version)}</span> <a href="#" data-ccuse="${esc(v.version)}">uporabi</a>`).join(" · ")}</div>` : ""}
    <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:6px">
      ${j.running ? `<span class="small">Posodabljam: ${esc(j.step || "…")}</span>`
        : st.fixed ? "" : `<button class="btn sm" id="cc_check">Preveri novo različico</button>`}
      ${rel && !j.running ? rel.newer ? `<span class="small">Na voljo: <b class="mono">${esc(rel.version)}</b> (${esc(rel.date)})</span>
          ${rel.url ? `<button class="btn sm primary" id="cc_update">Posodobi na ${esc(rel.version)}</button>` : '<span class="small" style="color:var(--bad)">brez paketa za ta sistem</span>'}`
        : `<span class="small muted">Najnovejša je ${esc(rel.version)} – ${rel.installed ? "že nameščena" : "nič novega"}.</span>` : ""}
    </div>
    ${j.error ? `<div class="small" style="color:var(--bad);margin-top:4px">Posodobitev ni uspela: ${esc(j.error)} Ostaja prejšnja različica.</div>` : ""}
    ${j.done && !j.running ? `<div class="small" style="color:var(--ok);margin-top:4px">Posodobljeno na ${esc(j.done)}. Če risbe DWG berejo slabše, se vrni na prejšnjo (»uporabi«).</div>` : ""}`;
  if ($("#cc_check")) $("#cc_check").onclick = async () => {
    $("#cc_check").disabled = true;
    try { ccDraw(await App.api("POST", "/api/cadcraft/check", {})); } catch { $("#cc_check").disabled = false; }
  };
  if ($("#cc_update")) $("#cc_update").onclick = async () => {
    if (!(await ask(`CADCraft ${rel.version} se prenese z GitHuba (~100 MB), preveri s kontrolno vsoto in preizkusi. Prejšnja različica ostane – nanjo se lahko vrneš.`,
      { title: `Posodobim CADCraft na ${rel.version}?`, ok: "Posodobi" }))) return;
    try { await App.api("POST", "/api/cadcraft/update", {}); } catch { return; }
    ccPoll();
  };
  $$("[data-ccuse]", box).forEach((x) => (x.onclick = async (e) => {
    e.preventDefault();
    await App.api("POST", "/api/cadcraft/use", { version: x.dataset.ccuse });
    toast(`CADCraft ${x.dataset.ccuse} je v uporabi.`);
    ccDraw();
  }));
  if (j.running) setTimeout(ccPoll, 1500);
}
function ccPoll() { if ($("#cc_box")) ccDraw(); }
async function bindSistem() {
  ccDraw();
  $("#s_floor_ok").onclick = async () => { await App.api("PUT", "/api/settings", { ident_floor: $("#s_floor").value }); await App.refreshMeta(); toast("Shranjeno."); };
  if ($("#s_pw_ok")) $("#s_pw_ok").onclick = async () => {
    const pw = $("#s_pw").value;
    if (pw.length < 4) { toast("Geslo naj ima vsaj 4 znake.", true); return; }
    App.company = await App.api("PUT", "/api/company", { new_password: pw });
    App.adminPw = pw;
    toast("Geslo nastavljeno.");
    nsRender();
  };
  if ($("#s_pw_rm")) $("#s_pw_rm").onclick = async () => {
    if (!(await ask("Skupne nastavitve bo lahko spreminjal vsak.", { title: "Odstranim geslo?", ok: "Odstrani geslo", danger: true }))) return;
    App.company = await App.api("PUT", "/api/company", { new_password: "" });
    toast("Geslo odstranjeno.");
    nsRender();
  };
}
