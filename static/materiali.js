/* MATERIALI – Baza materialov · Prepoznavanje in barve · Opozorila */
"use strict";

function matSubtabs(on) {
  const n = (App.meta && App.meta.problems) || 0;
  return `<nav class="subtabs" aria-label="Materiali">
    <a href="#/materiali" class="${on === "baza" ? "on" : ""}">Baza materialov</a>
    <a href="#/materiali/prep" class="${on === "prep" ? "on" : ""}">Prepoznavanje</a>
    <a href="#/materiali/opozorila" class="${on === "opo" ? "on" : ""}">Opozorila ${n ? `<span class="badge warn">${n}</span>` : ""}</a>
    <span class="sp"></span>
    <span class="small muted">${(App.meta && App.meta.materials) || 0} materialov</span>
  </nav>`;
}

// ================================================================ Baza
const MB = { q: "", cat: "", group: "", noident: false, pending: false, issues: false, sel: null, items: [], total: 0, open: null };

App.route(/^\/materiali(?:\/(\d+))?$/, async (id) => {
  if (id) MB.sel = Number(id);
  $("#view").innerHTML = matSubtabs("baza") + `
  <div class="split">
    <section class="pane-l" aria-label="Seznam materialov">
      <div class="ptool">
        <input class="f" id="mb_q" placeholder="Išči: pl 10 mn, 00834, cev p…" value="${esc(MB.q)}" style="flex:1 1 220px">
        <button class="btn primary sm" id="mb_new">+ Nov material</button>
        <div class="dd" id="mb_more"><button class="btn sm" data-dd>Več ▾</button>
          <div class="ddp" hidden style="width:300px">
            <button class="btn" id="mb_exp">Izvoz baze (.xlsx)</button>
            <label class="btn">Uvoz sprememb (.xlsx / .csv)<input type="file" hidden id="mb_imp" accept=".xlsx,.xls,.csv"></label>
            <div class="small muted">Uvoz: stolpci kot pri izvozu. Vrstice z id se posodobijo, brez id se dodajo. Pred zapisom vidiš spremembe.</div>
          </div></div>
      </div>
      <div class="ptool" style="gap:6px">
        ${((App.meta && App.meta.groups) || []).map((g) => `<button class="chip ${MB.group === g.name ? "on" : ""}" data-grp="${esc(g.name)}" title="${esc(g.name)}"><span style="width:8px;height:8px;border-radius:2px;background:${g.color || "var(--bd)"}"></span>${esc(App.meta.groups.filter((x) => x.suffix && x.suffix === g.suffix).length > 1 || !g.suffix ? g.name : g.suffix)}</button>`).join("")}
        <span style="width:10px"></span>
        <button class="chip ${MB.noident ? "on" : ""}" data-flt="noident">brez IDENT</button>
        <button class="chip ${MB.pending ? "on" : ""}" data-flt="pending">še ni v SAOP</button>
        <button class="chip ${MB.issues ? "on" : ""}" data-flt="issues">z opozorili</button>
      </div>
      <div class="mb-body">
        <nav class="mb-cats" id="mb_cats" aria-label="Kategorije" title="Ctrl+↑ / Ctrl+↓ prejšnja / naslednja kategorija">
          ${[["", "Vse kategorije", App.meta.materials]].concat((App.meta.categories_ordered || App.meta.categories || []).map((c) => [c, c, (App.meta.cat_stats[c] || {}).n || 0]))
            .map(([k, l, n]) => `<a href="#" data-cat="${esc(k)}" class="${k === MB.cat ? "on" : ""}"><span>${esc(l)}</span><span class="n">${n}</span></a>`).join("")}
        </nav>
        <div class="gridwrap mb-listwrap"><table class="t" id="mb_list"></table></div>
      </div>
      <div class="pfoot"><span id="mb_count" class="small"></span></div>
    </section>
    <aside class="pane-r" aria-label="Material"><div class="rbody" id="mb_det"></div></aside>
  </div>`;
  let t;
  $("#mb_q").oninput = (e) => { MB.q = e.target.value; clearTimeout(t); t = setTimeout(mbLoad, 200); };
  const pickCat = (c, scroll) => {
    MB.cat = c;
    $$("#mb_cats a").forEach((a) => a.classList.toggle("on", a.dataset.cat === c));
    if (scroll) { const on = $("#mb_cats a.on"); if (on) on.scrollIntoView({ block: "nearest" }); }
    $(".mb-listwrap").scrollTop = 0;
    mbLoad();
  };
  $$("#mb_cats a").forEach((a) => (a.onclick = (e) => { e.preventDefault(); pickCat(a.dataset.cat); }));
  // Ctrl+↑ / Ctrl+↓: previous / next category from anywhere on this screen
  document.onkeydown = (e) => {
    if (!location.hash.match(/^#\/materiali(\/\d+)?$/) || !(e.ctrlKey || e.metaKey) || !["ArrowUp", "ArrowDown"].includes(e.key)) return;
    e.preventDefault();
    const all = $$("#mb_cats a").map((a) => a.dataset.cat), i = all.indexOf(MB.cat);
    pickCat(all[Math.max(0, Math.min(all.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))], true);
  };
  $$("[data-grp]").forEach((b) => (b.onclick = () => { MB.group = MB.group === b.dataset.grp ? "" : b.dataset.grp; $$("[data-grp]").forEach((x) => x.classList.toggle("on", x.dataset.grp === MB.group)); mbLoad(); }));
  $$("[data-flt]").forEach((b) => (b.onclick = () => { MB[b.dataset.flt] = !MB[b.dataset.flt]; b.classList.toggle("on", MB[b.dataset.flt]); mbLoad(); }));
  $("#mb_new").onclick = () => materialDialog($("#mb_q").value, (m) => { MB.sel = m.id; mbLoad(); });
  const more = $("#mb_more");
  $("[data-dd]", more).onclick = () => { const p = $(".ddp", more); closeDropdowns(p); p.hidden = !p.hidden; };
  $("#mb_exp").onclick = () => download("/api/materials/export.xlsx");
  $("#mb_imp").onchange = (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) mbImport(f); };
  $("#mb_q").focus();
  await mbLoad();
});

async function mbLoad() {
  const qs = new URLSearchParams({ q: MB.q, cat: MB.cat, group: MB.group, limit: MB.cat ? 3000 : 400 });  // a whole category is shown
  if (MB.noident) qs.set("noident", "1");
  if (MB.pending) qs.set("pending", "1");
  if (MB.issues) qs.set("issues", "1");
  const r = await App.api("GET", "/api/materials?" + qs);
  MB.items = r.items; MB.total = r.total;
  $("#mb_list").innerHTML = `<tr><th style="width:6px"></th><th>Naziv</th><th>Mat.</th><th>IDENT</th><th class="num">Masa</th><th>Kategorija</th><th></th></tr>` +
    r.items.map((m) => `<tr class="click ${m.id === MB.sel ? "sel" : ""} ${m.active ? "" : "muted"}" data-id="${m.id}">
      <td style="padding:0 0 0 6px"><span style="display:block;width:4px;height:18px;border-radius:2px;background:${m.color || "transparent"}"></span></td>
      <td><b>${esc(m.name)}</b>${m.alt ? ` <span class="small muted mono" title="samo informacija">${esc(m.alt)}</span>` : ""}${m.active ? "" : ' <span class="badge">neaktiven</span>'}</td>
      <td>${matChip(m.mat_short, m.color)}</td>
      <td class="mono">${m.ident ? esc(m.ident) : '<span class="badge warn">—</span>'}${m.sap_pending ? ' <span class="badge navy" title="še ni v SAOP">SAOP?</span>' : ""}</td>
      <td class="num">${fmt(m.unit_mass, 3)} <span class="muted small">${UNIT[m.calc]}</span></td>
      <td class="small muted">${esc(m.category || "")}</td>
      <td>${m.problems.length ? `<span class="badge warn" title="${esc(m.problems.join(", "))}">!</span>` : ""}</td></tr>`).join("");
  $("#mb_count").textContent = r.total > r.items.length ? `prikazanih ${r.items.length} od ${r.total} – zoži iskanje` : `${r.total} materialov`;
  $$("#mb_list tr[data-id]").forEach((tr) => (tr.onclick = () => {
    if (MB.detDirty && MB.shown !== Number(tr.dataset.id) && !confirm("Neshranjene spremembe materiala bodo izgubljene. Nadaljujem?")) return;
    MB.open = null; MB.sel = Number(tr.dataset.id); $$("#mb_list tr.sel").forEach((x) => x.classList.remove("sel")); tr.classList.add("sel"); mbDetail();
  }));
  // searching or switching category must not wipe what is being typed in the open material
  if (MB.shown !== MB.sel || !MB.detDirty) mbDetail();
}

async function mbDetail() {
  const box = $("#mb_det");
  if (!box) return;
  MB.detDirty = false;
  MB.shown = MB.sel;
  if (!MB.sel) { box.innerHTML = `<div class="empty-r"><b>Izberi material</b>Klikni vrstico na levi za urejanje, ali dodaj nov material.</div>`; return; }
  let m;
  try { m = await App.api("GET", "/api/materials/" + MB.sel, undefined, { quiet: true }); } catch { MB.sel = null; return mbDetail(); }
  const f = (k, label, cls = "", extra = "") => `<label class="fl lc ${cls}">${label}<input class="f ${extra}" name="${k}" value="${esc(k === "scrap" ? fmtIn((m.scrap || 0) * 100) : k === "unit_mass" ? fmtIn(m.unit_mass) : m[k] ?? "")}"></label>`;
  box.innerHTML = `
    <div style="display:flex;gap:8px;align-items:center;margin-bottom:10px">
      <span style="width:6px;height:28px;border-radius:3px;background:${m.color || "var(--bd)"}"></span>
      <h2 style="margin:0;font-size:17px" class="mono">${esc(m.name)}</h2>${matChip(m.group, m.color)}
    </div>
    ${m.problems.map((p) => `<div class="warnbox" style="margin-bottom:6px">${esc(p.title)} <span class="muted">${esc(p.detail)}</span>
      ${p.rename_to ? `<button class="btn sm" data-ren="${esc(p.rename_to)}">Preimenuj v ${esc(p.rename_to)}</button>` : ""}</div>`).join("")}
    <form class="form2" id="mb_form" autocomplete="off">
      ${f("name", "Naziv *", "w2", "mono")}
      ${f("alt", "Dodatna oznaka – samo informacija (npr. metrična mera colske cevi)", "w2", "mono")}
      <label class="fl lc">IDENT (šifra v SAOP)<span style="display:flex;gap:6px"><input class="f mono" name="ident" value="${esc(m.ident || "")}" style="flex:1"><button class="btn sm" type="button" id="mb_sug">Predlagaj</button></span></label>
      ${f("mat_short", "Mat. (prikaz)")}
      <div class="w2 lockrow">${MB.open === m.id
        ? `<span class="small">🔓 Masa, izračun in izmet so odklenjeni – sprememba vpliva na vse kosovnice s tem materialom (${m.usage.length}).</span>`
        : `<span class="small muted">🔒 Masa, izračun in izmet so zaklenjeni – vplivajo na vse kosovnice s tem materialom (${m.usage.length}).</span>
           <button class="btn sm" type="button" id="mb_unlock">Odkleni…</button>`}</div>
      ${f("unit_mass", "Masa na enoto *", "", "num")}
      <label class="fl lc">Izračun<select class="f" name="calc">${["A", "B", "C"].map((c) => `<option value="${c}" ${m.calc === c ? "selected" : ""}>${c} — ${UNIT[c]}</option>`).join("")}</select></label>
      ${f("scrap", "Izmet [%]", "", "num")}
      ${f("category", "Kategorija")}
      ${f("grade", "Kvaliteta")}${f("en", "EN")}${f("din", "DIN")}${f("wnr", "W.Nr.")}
      <label class="fl lc w2">Opomba<textarea class="f" name="note" rows="2">${esc(m.note || "")}</textarea></label>
      <label class="fl lc" style="flex-direction:row;gap:8px;align-items:center"><input type="checkbox" name="sap_pending" ${m.sap_pending ? "checked" : ""}> še ni v SAOP</label>
      <label class="fl lc" style="flex-direction:row;gap:8px;align-items:center"><input type="checkbox" name="active" ${m.active ? "checked" : ""}> aktiven (ponuja se pri vnosu)</label>
    </form>
    <div class="mactions" style="justify-content:space-between">
      <span class="small muted">${m.updated ? `spremenjeno ${esc(m.updated.replace("T", " ").slice(0, 16))} · ${esc(m.updated_by || "—")}` : ""}</span>
      <button class="btn primary" id="mb_save">Shrani</button>
    </div>
    ${m.same_name.length ? `<h3 style="font-size:13px;margin:16px 0 6px">Isti naziv v bazi</h3><table class="t">${m.same_name.map((x) => `<tr class="click" data-goto="${x.id}"><td class="mono">${esc(x.ident || "—")}</td><td>${esc(x.mat_short || x.grade || "")}</td><td class="num">${fmt(x.unit_mass, 3)} ${UNIT[x.calc]}</td></tr>`).join("")}</table>` : ""}
    <h3 style="font-size:13px;margin:16px 0 6px">Uporabljen v artiklih (${m.usage.length})</h3>
    ${m.usage.length ? `<table class="t">${m.usage.slice(0, 40).map((a) => `<tr class="click" onclick="location.hash='#/artikel/${a.id}'"><td class="mono"><b>${esc(a.drawing_no)}</b></td><td>${esc(a.drawing_name)}</td></tr>`).join("")}</table>` : `<p class="small muted">—</p>`}
    <h3 style="font-size:13px;margin:16px 0 6px">Zgodovina</h3>
    <ul style="margin:0;padding-left:18px;font-size:12px;color:var(--ink-2)">${m.history.map((h) => `<li>${esc((h.at || "").replace("T", " ").slice(0, 16))} · ${esc(h.who || "—")} · ${esc(h.text)}</li>`).join("") || "<li>—</li>"}</ul>`;
  const form = $("#mb_form", box);
  form.addEventListener("input", () => (MB.detDirty = true));
  form.addEventListener("change", () => (MB.detDirty = true));
  const save = async (over = {}) => {
    const g = (k) => form.elements[k];
    const body = { name: g("name").value, ident: g("ident").value, mat_short: g("mat_short").value, unit_mass: num(g("unit_mass").value), calc: g("calc").value,
      scrap: (num(g("scrap").value) || 0) / 100, category: g("category").value, grade: g("grade").value, en: g("en").value, din: g("din").value, wnr: g("wnr").value,
      note: g("note").value, alt: g("alt").value, sap_pending: g("sap_pending").checked ? 1 : 0, active: g("active").checked ? 1 : 0, ...over };
    // while locked send the stored values back unchanged (the shown, rounded mass would count as a change)
    if (MB.open !== m.id) Object.assign(body, { unit_mass: m.unit_mass, calc: m.calc, scrap: m.scrap });
    await App.api("PUT", "/api/materials/" + m.id, body, { unlock: MB.open === m.id });
    MB.detDirty = false;
    MB.shown = null;   // reload the detail with the saved values
    toast("Shranjeno.");
    await App.refreshMeta();
    mbLoad();
  };
  if (MB.open !== m.id) ["unit_mass", "calc", "scrap"].forEach((k) => (form.elements[k].disabled = true));
  if ($("#mb_unlock", box)) $("#mb_unlock", box).onclick = async () => {
    if (!(await softUnlock(`Masa, izračun in izmet materiala ${m.name} vplivajo na vse kosovnice, kjer je uporabljen (${m.usage.length}${m.usage.length >= 40 ? "+" : ""}).`))) return;
    MB.open = m.id;
    ["unit_mass", "calc", "scrap"].forEach((k) => (form.elements[k].disabled = false));
    const lr = $(".lockrow", box);
    lr.innerHTML = `<span class="small">🔓 Odklenjeno za ta material – shrani, ko končaš.</span>`;
    form.elements.unit_mass.focus();
  };
  $("#mb_save", box).onclick = () => save();
  form.onsubmit = (e) => { e.preventDefault(); save(); };
  $("#mb_sug", box).onclick = async () => { form.elements.ident.value = (await App.api("POST", "/api/materials/suggest-ident")).ident; form.elements.sap_pending.checked = true; };
  $$("[data-ren]", box).forEach((b) => (b.onclick = () => save({ name: b.dataset.ren })));
  $$("[data-goto]", box).forEach((tr) => (tr.onclick = () => { MB.sel = Number(tr.dataset.goto); mbDetail(); }));
}

async function mbImport(file) {
  const r = await App.api("POST", "/api/materials/import?filename=" + encodeURIComponent(file.name), file);
  modal(`<h2>Uvoz materialov – ${esc(file.name)}</h2>
    ${r.errors.length ? `<div class="issues"><b>Napake</b><ul>${r.errors.map((e) => `<li>${esc(e)}</li>`).join("")}</ul></div>` : ""}
    <p><b>${r.new.length}</b> novih · <b>${r.changed.length}</b> spremenjenih</p>
    ${r.new.length ? `<details><summary>Novi</summary><div class="small mono">${r.new.map(esc).join("<br>")}</div></details>` : ""}
    ${r.changed.length ? `<table class="t" style="font-size:12px"><tr><th>Material</th><th>Spremembe</th></tr>${r.changed.slice(0, 200).map((c) => `<tr><td class="mono">${esc(c.name)}</td><td>${Object.entries(c.diff).map(([k, v]) => `${k}: <s>${esc(v[0])}</s> → <b>${esc(v[1])}</b>`).join("<br>")}</td></tr>`).join("")}</table>` : ""}
    <div class="mactions"><button class="btn" data-close>Prekliči</button><button class="btn primary" id="mi_ok" ${r.errors.length || !(r.new.length + r.changed.length) ? "disabled" : ""}>Zapiši v bazo</button></div>`,
  (box, close) => {
    $("#mi_ok", box).onclick = async () => {
      const heavy = r.changed.filter((c) => ["unit_mass", "calc", "scrap"].some((k) => k in c.diff)).length;
      let unlock = false;
      if (heavy) {
        close();
        if (!(await softUnlock(`Uvoz spremeni maso, izračun ali izmet pri ${heavy} materialih – to vpliva na vse kosovnice z njimi.`))) return;
        unlock = true;
      }
      await App.api("POST", "/api/materials/import?apply=1&filename=" + encodeURIComponent(file.name), file, { unlock });
      close(); toast("Uvoz zapisan."); await App.refreshMeta(); mbLoad();
    };
  });
}

// ================================================================ Prepoznavanje (oblike + material)
const PR = { rows: [], shapes: [], dirty: false, mode: lsGet("kos_pr_mode", "obl") };

App.route(/^\/materiali\/prep$/, async () => {
  const [g, sh] = await Promise.all([App.api("GET", "/api/groups"), App.api("GET", "/api/shapes")]);
  PR.rows = g.map((x) => ({ ...x, words: [...x.words], rules: [...x.rules] }));
  PR.shapes = sh.map((x) => ({ ...x, words: [...x.words], extra_words: [...(x.extra_words || [])], extra_off_words: [...(x.extra_off_words || [])], marks: [...(x.marks || [])] }));
  PR.dirty = false;
  App.leaveGuard = (silent) => !PR.dirty || (!silent && confirm("Neshranjene spremembe prepoznavanja bodo izgubljene. Nadaljujem?"));
  prRender();
});

function prRender() {
  const obl = PR.mode === "obl";
  $("#view").innerHTML = matSubtabs("prep") + `
  <div class="split">
    <section class="pane-l" aria-label="Prepoznavanje">
      <div class="ptool">
        <div class="seg" role="tablist">
          <button role="tab" data-mode="obl" class="${obl ? "on" : ""}">1 · Oblike <span class="small">(PL, D, lama…)</span></button>
          <button role="tab" data-mode="mat" class="${obl ? "" : "on"}">2 · Material <span class="small">(pripone, barve)</span></button>
        </div>
        <span class="sp"></span>
        ${obl ? `<button class="btn sm" id="sh_reset" title="vrni privzeto tabelo oblik">Privzeto</button><button class="btn sm" id="pr_add">+ oblika</button>` : `<button class="btn sm" id="pr_add">+ skupina</button>`}
        <button class="btn sm ${PR.dirty ? "primary" : ""}" id="pr_save">Shrani</button>
      </div>
      <div class="small muted" style="padding:8px 14px 0">${obl
        ? "Kako risbe pišejo obliko → naš naziv. Mere z risbe gredo v vzorec na mesto {1}, {2}, {3}; {1in} je colska mera (1/2\", 1 1/4\", DN25). Med merami je lahko x, * ali × (pri vzorcu z / pa poševnica). Dodatek (SV, B) se doda, če risba v nazivu ali materialu vsebuje katero od njegovih besed; če naziva z dodatkom ali brez njega ni v bazi, se predlaga drugi in označi za preveriti. Če se ujema več vrstic, velja tista z ujemajočim številom mer, sicer višja v tabeli."
        : "Material z risbe → pripona, ki se doda nazivu (PL 10 + Hardox → PL 10 H). Preverjajo se od zgoraj navzdol – velja prvo ujemanje."}</div>
      <div class="gridwrap">${obl ? shapesTable() : groupsTable()}</div>
      <div class="pfoot small muted">${obl ? "Besede ne ločijo velikih/malih črk in šumnikov (PLOČEVINA = PLOCEVINA). Za besedo je lahko pika (JEKLO OKR. 30)." : 'Besedo s * ali # vpišeš kot pravilo, npr. <span class="mono">1.4###</span>, <span class="mono">CuSn*</span>. Primerjava ne loči velikih/malih črk, presledkov in pomišljajev.'}</div>
    </section>
    <aside class="pane-r" aria-label="Preizkus">
      <div class="rbody">
        <h3 style="margin:0 0 8px;font-size:14px">Preizkus prepoznavanja</h3>
        <p class="small muted" style="margin-top:0">Kot na risbi: naziv in material v ločenih stolpcih (material je lahko tudi na koncu naziva). Preizkus uporablja <b>shranjeni</b> tabeli.</p>
        <div class="form2">
          <label class="fl lc">Naziv na risbi<input class="f mono" id="pt_n" value="${esc(lsGet("kos_pt_n", "jeklo okroglo 40"))}"></label>
          <label class="fl lc">Material na risbi<input class="f mono" id="pt_m" value="${esc(lsGet("kos_pt_m", "MN12"))}"></label>
        </div>
        <div id="pt_out" style="margin-top:12px"></div>
        <h3 style="margin:18px 0 6px;font-size:13px">Hitri primeri – naziv</h3>
        <div style="display:flex;flex-wrap:wrap;gap:6px">${["pločevina 8", "Plate 12", "Blech 3 gelocht", "rebrasta pločevina 5", "Tränenblech 4", "Streckmetall 62x23", "lama 8x50", "jeklo okr. 30 h9", "Ø 40/20", "RHS 40x80x4", "Rohr 60,3x6,3", "Rohr 89x6", "Rohr nahtlos 33,7x4", "cev 1/2\"x2,65 Zn", "cev 1 1/4\"x3,25", "DN25x3,25", "L-profil 50x50x5", "IPBl 200", "IPN 200", "UPN 100", "SW 22"].map((x) => `<button class="chip" data-exn="${esc(x)}">${esc(x)}</button>`).join("")}</div>
        <h3 style="margin:14px 0 6px;font-size:13px">Hitri primeri – material</h3>
        <div style="display:flex;flex-wrap:wrap;gap:6px">${["", "MN12", "S355", "1.4404", "AISI 304", "CuSn12", "ROSSFREI", "Hardox 400", "neznano"].map((x) => `<button class="chip" data-ex="${esc(x)}">${esc(x || "(prazno)")}</button>`).join("")}</div>
      </div>
    </aside>
  </div>`;
  const touch = () => { PR.dirty = true; $("#pr_save").classList.add("primary"); };
  $$("[data-mode]").forEach((b) => (b.onclick = () => { PR.mode = b.dataset.mode; lsSet("kos_pr_mode", PR.mode); prRender(); }));
  if (obl) bindShapes(touch); else bindGroups(touch);
  $("#pr_save").onclick = async () => {
    const [g, sh] = await Promise.all([App.api("PUT", "/api/groups", PR.rows), App.api("PUT", "/api/shapes", PR.shapes)]);
    PR.rows = g.map((x) => ({ ...x, words: [...x.words], rules: [...x.rules] }));
    PR.shapes = sh.map((x) => ({ ...x, words: [...x.words], extra_words: [...(x.extra_words || [])], extra_off_words: [...(x.extra_off_words || [])], marks: [...(x.marks || [])] }));
    PR.dirty = false;
    await App.refreshMeta();
    toast("Prepoznavanje shranjeno.");
    prRender();
  };
  const test = async () => {
    lsSet("kos_pt_n", $("#pt_n").value); lsSet("kos_pt_m", $("#pt_m").value);
    const r = await App.api("GET", `/api/groups/test?naziv=${encodeURIComponent($("#pt_n").value)}&mat=${encodeURIComponent($("#pt_m").value)}`);
    const m = r.material;
    $("#pt_out").innerHTML = `<div style="padding:12px;border:1px solid var(--line-2);border-radius:8px;border-left:5px solid ${r.color || "var(--bd)"}">
      <div class="small muted">Naziv za izračun</div>
      <div class="mono" style="font-size:20px;font-weight:600">${esc(r.naziv || "—")}</div>
      <table class="t" style="margin-top:8px;font-size:12px">
        <tr><td class="muted" style="width:90px">Oblika</td><td>${r.shape ? `<b>${esc(r.shape)}</b>` : '<span class="badge warn">ni prepoznana</span> <span class="muted">naziv ostane, kot je napisan – dodaj besedo v tabelo Oblike</span>'}</td></tr>
        <tr><td class="muted">Material</td><td>${matChip(r.group, r.color)} ${r.suffix ? `pripona <b class="mono">${esc(r.suffix)}</b>` : "brez pripone"}
          ${r.fallback ? ' <span class="badge">privzeto</span> <span class="small muted">material ni prepoznan</span>' : ""}</td></tr>
        <tr><td class="muted">V bazi</td><td>${m ? `<b>${esc(m.name)}</b> · IDENT <span class="mono">${esc(m.ident || "—")}</span> · ${fmt(m.unit_mass, 3)} ${UNIT[m.calc]}${r.status === "ambiguous" ? ' <span class="badge warn">več možnosti</span>' : ""}` : `<span class="badge bad">ni v bazi</span>${r.candidates.length ? ` <span class="small muted">podobni: ${r.candidates.map((c) => esc(c.name)).join(", ")}</span>` : ""}`}</td></tr>
      </table>
      ${r.notice ? `<div class="warnbox" style="margin-top:8px">${esc(r.notice)}</div>` : ""}</div>`;
  };
  let t;
  $("#pt_n").oninput = $("#pt_m").oninput = () => { clearTimeout(t); t = setTimeout(test, 200); };
  $$("[data-ex]").forEach((b) => (b.onclick = () => { $("#pt_m").value = b.dataset.ex === "neznano" ? "XYZ 123" : b.dataset.ex; test(); }));
  $$("[data-exn]").forEach((b) => (b.onclick = () => { $("#pt_n").value = b.dataset.exn; test(); }));
  test();
}

// ---- table 1: shapes
function shapeExample(r) {
  let ex = r.template.replace(/\{1in\}/g, '1 1/4').replace(/\{(\d)\}/g, (_, n) => ["", "50", "8", "4"][n] || "1");
  if (r.extra_add) ex += ` (${r.extra_add})`;
  return ex;
}
function shapesTable() {
  return `<table class="t" id="sh_tab">
    <tr><th></th><th>Oblika</th><th>Kako piše na risbi</th><th>Naš naziv (vzorec)</th><th>Dodatek k nazivu</th><th>Izračun</th><th></th></tr>
    ${PR.shapes.map((r, i) => `<tr data-i="${i}" style="vertical-align:top">
      <td style="white-space:nowrap"><button class="rowx" data-up="${i}" title="gor" ${i ? "" : "disabled"}>▲</button><button class="rowx" data-dn="${i}" title="dol" ${i < PR.shapes.length - 1 ? "" : "disabled"}>▼</button></td>
      <td><input class="f" data-k="name" value="${esc(r.name)}" style="width:150px;padding:3px 6px"></td>
      <td style="min-width:230px"><div style="display:flex;flex-wrap:wrap;gap:4px">
        ${r.words.map((w, k) => `<span class="wchip" style="background:var(--navy-bg);color:var(--navy)">${esc(w)}<button data-rmw="${i}:${k}" title="odstrani">✕</button></span>`).join("")}
        <input class="addw" data-addw="${i}" placeholder="+ beseda" style="width:100px">
      </div>
      <div class="small muted" style="margin-top:5px" title="npr. 'Blech 3 gelocht' ali 'rebrasta pločevina 5' – beseda je lahko kjerkoli v nazivu">ali kjerkoli v nazivu:</div>
      <div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:3px">
        ${(r.marks || []).map((w, k) => `<span class="wchip rule" style="border-color:var(--navy-2);color:var(--navy)">${esc(w)}<button data-rmm="${i}:${k}" title="odstrani">✕</button></span>`).join("")}
        <input class="addw" data-addm="${i}" placeholder="+ beseda" style="width:100px">
      </div></td>
      <td><input class="f mono" data-k="template" value="${esc(r.template)}" style="width:140px;padding:3px 6px" title="{1}, {2}, {3} = mere z risbe po vrsti · {1in} = colska mera (1/2&quot;, 1 1/4&quot;, DN25)">
        ${(r.template.match(/\{\d\}/g) || []).length >= 2 ? `<label class="small" style="display:flex;gap:4px;align-items:center;margin-top:4px" title="npr. lama 8x50 → _50x8"><input type="checkbox" data-sort="${i}" ${r.sort ? "checked" : ""}> večja mera prva</label>` : ""}
        <label class="small" style="display:flex;gap:4px;align-items:center;margin-top:4px" title="risbe redko napišejo celo oznako – vedno ponudi vse iz baze, ki se začnejo tako (npr. PL PER …)"><input type="checkbox" data-fam="${i}" ${r.family ? "checked" : ""}> vedno izberi iz družine</label>
        <div class="small muted mono" style="margin-top:2px">→ ${esc(shapeExample(r))}</div></td>
      <td style="min-width:180px"><input class="f mono" data-k="extra_add" value="${esc(r.extra_add || "")}" placeholder="—" style="width:60px;padding:3px 6px" title="doda se nazivu, če risba vsebuje katero od besed (npr. SV, B)">
        ${r.extra_add ? `<span class="small muted">ko risba piše:</span><div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:4px">
          ${(r.extra_words || []).map((w, k) => `<span class="wchip" style="background:var(--warn-chip);color:var(--warn-ink)">${esc(w)}<button data-rmx="${i}:${k}" title="odstrani">✕</button></span>`).join("")}
          <input class="addw" data-addx="${i}" placeholder="+ beseda" style="width:90px"></div>
          <span class="small muted">ne, če piše:</span><div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:4px">
          ${(r.extra_off_words || []).map((w, k) => `<span class="wchip" style="background:var(--line-3)">${esc(w)}<button data-rmo="${i}:${k}" title="odstrani">✕</button></span>`).join("")}
          <input class="addw" data-addo="${i}" placeholder="+ beseda" style="width:90px"></div>
          <label class="small" style="display:flex;gap:4px;align-items:center;margin-top:5px">sam, če je zadnja mera &gt; <input class="f num" data-k="extra_over" value="${r.extra_over ?? ""}" placeholder="—" style="width:46px;padding:1px 4px"> mm</label>` : ""}</td>
      <td><select class="f" data-k="calc" style="padding:3px 6px">${["A", "B", "C"].map((c) => `<option value="${c}" ${r.calc === c ? "selected" : ""}>${c} · ${UNIT[c]}</option>`).join("")}</select></td>
      <td><button class="rowx" data-rm="${i}" title="briši obliko">✕</button></td></tr>`).join("")}
  </table>`;
}
function bindShapes(touch) {
  const tab = $("#sh_tab");
  $$("[data-k]", tab).forEach((inp) => {
    inp.oninput = () => { PR.shapes[Number(inp.closest("tr").dataset.i)][inp.dataset.k] = inp.dataset.k === "extra_add" ? inp.value.toUpperCase() : inp.dataset.k === "extra_over" ? num(inp.value) : inp.value; touch(); };
    inp.onchange = () => { if (inp.dataset.k !== "name") prRender(); };
  });
  $$("[data-sort]", tab).forEach((c) => (c.onchange = () => { PR.shapes[Number(c.dataset.sort)].sort = c.checked; touch(); prRender(); }));
  const mv = (i, d) => { const [g] = PR.shapes.splice(i, 1); PR.shapes.splice(i + d, 0, g); touch(); prRender(); };
  $$("[data-up]", tab).forEach((b) => (b.onclick = () => mv(Number(b.dataset.up), -1)));
  $$("[data-dn]", tab).forEach((b) => (b.onclick = () => mv(Number(b.dataset.dn), 1)));
  $$("[data-rm]", tab).forEach((b) => (b.onclick = async () => { const r = PR.shapes[Number(b.dataset.rm)]; if (await ask(`Oblika ${r.name} bo odstranjena iz prepoznavanja.`, { title: "Briši obliko?", ok: "Briši", danger: true })) { PR.shapes.splice(Number(b.dataset.rm), 1); touch(); prRender(); } }));
  $$("[data-rmw]", tab).forEach((b) => (b.onclick = () => { const [i, k] = b.dataset.rmw.split(":").map(Number); PR.shapes[i].words.splice(k, 1); touch(); prRender(); }));
  $$("[data-fam]", tab).forEach((c) => (c.onchange = () => { PR.shapes[Number(c.dataset.fam)].family = c.checked; touch(); }));
  $$("[data-rmm]", tab).forEach((b) => (b.onclick = () => { const [i, k] = b.dataset.rmm.split(":").map(Number); PR.shapes[i].marks.splice(k, 1); touch(); prRender(); }));
  $$("[data-rmo]", tab).forEach((b) => (b.onclick = () => { const [i, k] = b.dataset.rmo.split(":").map(Number); PR.shapes[i].extra_off_words.splice(k, 1); touch(); prRender(); }));
  $$("[data-rmx]", tab).forEach((b) => (b.onclick = () => { const [i, k] = b.dataset.rmx.split(":").map(Number); PR.shapes[i].extra_words.splice(k, 1); touch(); prRender(); }));
  const adder = (sel, list, warnOther) => $$(sel, tab).forEach((inp) => (inp.onkeydown = (e) => {
    if (e.key !== "Enter" && e.key !== ",") return;
    e.preventDefault();
    const i = Number(inp.dataset.addw ?? inp.dataset.addx ?? inp.dataset.addo ?? inp.dataset.addm), w = inp.value.trim().replace(/\s+/g, " ").toUpperCase();
    if (!w) return;
    const arr = list(PR.shapes[i]);
    if (arr.includes(w)) { toast(`${w} je že dodana.`, true); return; }
    if (warnOther) {
      const other = PR.shapes.find((r, k) => k !== i && r.words.includes(w));
      if (other) toast(`Pozor: ${w} je tudi pri obliki ${other.name} – velja tista z ujemajočim številom mer, sicer višja v tabeli.`);
    }
    arr.push(w);
    touch(); prRender();
    $(`${sel.replace("]", `="${i}"]`)}`).focus();
  }));
  adder("[data-addw]", (r) => r.words, true);
  adder("[data-addx]", (r) => (r.extra_words = r.extra_words || []), false);
  adder("[data-addo]", (r) => (r.extra_off_words = r.extra_off_words || []), false);
  adder("[data-addm]", (r) => (r.marks = r.marks || []), false);
  $("#pr_add").onclick = () => { PR.shapes.push({ name: "Nova oblika", words: [], template: "XX {1}", calc: "A", sort: false }); touch(); prRender(); };
  $("#sh_reset").onclick = async () => {
    if (!(await ask("Tvoje dodane besede se izgubijo.", { title: "Vrnem tabelo oblik na privzeto?", ok: "Vrni privzeto", danger: true }))) return;
    PR.shapes = (await App.api("POST", "/api/shapes/reset")).map((x) => ({ ...x, words: [...x.words], extra_words: [...(x.extra_words || [])], extra_off_words: [...(x.extra_off_words || [])], marks: [...(x.marks || [])] }));
    prRender();
  };
}

// ---- table 2: material groups
function groupsTable() {
  return `<table class="t" id="pr_tab">
    <tr><th></th><th>Skupina</th><th>Pripona</th><th>Barva</th><th>Besede na risbi</th><th>Gostota</th><th></th></tr>
    ${PR.rows.map((g, i) => `<tr data-i="${i}" style="vertical-align:top">
      <td style="white-space:nowrap"><button class="rowx" data-up="${i}" title="gor" ${i ? "" : "disabled"}>▲</button><button class="rowx" data-dn="${i}" title="dol" ${i < PR.rows.length - 1 ? "" : "disabled"}>▼</button></td>
      <td><input class="f" data-k="name" value="${esc(g.name)}" style="width:170px;padding:3px 6px">
        <label class="small" style="display:flex;gap:4px;align-items:center;margin-top:4px"><input type="radio" name="pr_def" data-def="${i}" ${g.is_default ? "checked" : ""}> privzeta (ni pripone)</label></td>
      <td><input class="f mono" data-k="suffix" value="${esc(g.suffix)}" style="width:72px;padding:3px 6px" placeholder="—"></td>
      <td><input type="color" data-k="color" value="${g.color || "#ffffff"}" style="width:36px;height:28px;border:0;background:none;padding:0"> ${g.color ? `<button class="rowx" data-nocol="${i}" title="brez barve">✕</button>` : ""}</td>
      <td style="min-width:240px">
        <div style="display:flex;flex-wrap:wrap;gap:4px">
          ${g.words.map((w, k) => `<span class="wchip" style="background:${g.color ? tint(g.color) : "var(--line-3)"};color:${g.color ? shade(g.color) : "inherit"}">${esc(w)}<button data-rmw="${i}:${k}" title="odstrani">✕</button></span>`).join("")}
          ${g.rules.map((w, k) => `<span class="wchip rule" style="border-color:${g.color || "#b9c3cc"};color:${g.color ? shade(g.color) : "inherit"}" title="pravilo: # = številka, * = karkoli">${esc(w)}<button data-rmr="${i}:${k}">✕</button></span>`).join("")}
          <input class="addw" data-addw="${i}" placeholder="+ beseda">
        </div>
        <input class="f small" data-k="notice" value="${esc(g.notice || "")}" placeholder="opozorilo ob ujemanju (neobvezno), {w} = beseda z risbe" style="width:100%;margin-top:5px;padding:3px 6px;font-size:12px">
      </td>
      <td><input class="f num" data-k="density" value="${fmtIn(g.density)}" style="width:62px;padding:3px 6px" title="kg/dm³ za izračun mase novih materialov"></td>
      <td><button class="rowx" data-rm="${i}" title="briši skupino">✕</button></td>
    </tr>`).join("")}
  </table>`;
}
function bindGroups(touch) {
  const tab = $("#pr_tab");
  $$("[data-k]", tab).forEach((inp) => (inp.oninput = () => {
    const g = PR.rows[Number(inp.closest("tr").dataset.i)];
    const k = inp.dataset.k;
    g[k] = k === "density" ? num(inp.value) : k === "suffix" ? inp.value.toUpperCase() : inp.value;
    touch();
  }));
  // re-render only when the colour picker is closed; re-rendering on every "input" closes it mid-drag
  $$('[data-k="color"]', tab).forEach((inp) => (inp.onchange = () => prRender()));
  $$("[data-def]", tab).forEach((r) => (r.onchange = () => { PR.rows.forEach((g, i) => (g.is_default = i === Number(r.dataset.def) ? 1 : 0)); touch(); }));
  $$("[data-nocol]", tab).forEach((b) => (b.onclick = () => { PR.rows[Number(b.dataset.nocol)].color = ""; touch(); prRender(); }));
  const mv = (i, d) => { const [g] = PR.rows.splice(i, 1); PR.rows.splice(i + d, 0, g); touch(); prRender(); };
  $$("[data-up]", tab).forEach((b) => (b.onclick = () => mv(Number(b.dataset.up), -1)));
  $$("[data-dn]", tab).forEach((b) => (b.onclick = () => mv(Number(b.dataset.dn), 1)));
  $$("[data-rm]", tab).forEach((b) => (b.onclick = async () => { const g = PR.rows[Number(b.dataset.rm)]; if (await ask(`Skupina ${g.name} bo odstranjena.`, { title: "Briši skupino?", ok: "Briši", danger: true })) { PR.rows.splice(Number(b.dataset.rm), 1); touch(); prRender(); } }));
  $$("[data-rmw]", tab).forEach((b) => (b.onclick = () => { const [i, k] = b.dataset.rmw.split(":").map(Number); PR.rows[i].words.splice(k, 1); touch(); prRender(); }));
  $$("[data-rmr]", tab).forEach((b) => (b.onclick = () => { const [i, k] = b.dataset.rmr.split(":").map(Number); PR.rows[i].rules.splice(k, 1); touch(); prRender(); }));
  $$("[data-addw]", tab).forEach((inp) => (inp.onkeydown = (e) => {
    if (e.key !== "Enter" && e.key !== ",") return;
    e.preventDefault();
    const i = Number(inp.dataset.addw), w = inp.value.trim().toUpperCase();
    if (!w) return;
    const dupe = PR.rows.find((g) => g.words.includes(w) || g.rules.includes(w));
    if (dupe) { toast(`${w} je že v skupini ${dupe.name}.`, true); return; }
    (/[#*]/.test(w) ? PR.rows[i].rules : PR.rows[i].words).push(w);
    touch(); prRender();
    $(`[data-addw="${i}"]`).focus();
  }));
  $("#pr_add").onclick = () => { PR.rows.splice(PR.rows.length - 1, 0, { name: "Nova skupina", suffix: "", color: "#7b3fb5", words: [], rules: [], notice: "", density: 7.85, is_default: 0 }); touch(); prRender(); };
}

// ================================================================ Opozorila
const OPO_TYPES = {
  dup_ident: ["IDENT uporabljen večkrat", "En IDENT v SAOP pomeni en material – eden od teh je napačen."],
  suffix: ["Manjka pripona v nazivu", "Material je poseben (MN, IN, H…), naziv pa ga ne pove – izračun bi ga obravnaval kot navadno jeklo."],
  dup_name: ["Isti naziv večkrat", "NAZIV mora biti enoličen. Pri navadnem jeklu se izbere po kvaliteti z risbe; ostale preimenuj ali deaktiviraj."],
  no_ident_used: ["V kosovnicah, brez IDENT", "Brez IDENT ne gre v SAOP."],
  sap_pending: ["Še ni v SAOP", "Ustvari material v SAOP z navedenim IDENT in odkljukaj."],
  note: ["Opombe ob pretvorbi", "Zapiski iz stare baze – preglej in pobriši, ko je urejeno."],
};

App.route(/^\/materiali\/opozorila$/, async () => {
  $("#view").innerHTML = matSubtabs("opo") + `<div style="padding:16px 20px;max-width:1150px;margin:0 auto" id="opo"><div class="muted">Nalagam…</div></div>`;
  const [probs, att] = await Promise.all([App.api("GET", "/api/problems"), App.api("GET", "/api/artikli/attention")]);
  const flagged = att.flagged, empty = att.empty;
  const by = {};
  probs.forEach((p) => (by[p.type] = by[p.type] || []).push(p));
  const open = new Set(JSON.parse(lsGet("kos_opo_open", '["dup_ident","suffix"]')));
  const sec = (key, title, help, n, body) => `<details class="opo" data-key="${key}" ${open.has(key) ? "open" : ""} style="background:var(--card);border:1px solid var(--line);border-radius:10px;margin-bottom:10px">
    <summary style="padding:12px 16px;cursor:pointer;display:flex;gap:10px;align-items:center"><b>${esc(title)}</b><span class="badge ${n ? "warn" : "ok"}">${n}</span><span class="small muted" style="flex:1">${esc(help)}</span></summary>
    <div style="padding:0 16px 12px">${body}</div></details>`;
  let html = "";
  html += sec("art_flags", "Artikli s pozicijami za preveriti", "uvožene vrstice z negotovim ali neznanim materialom" + (att.flagged_total > flagged.length ? ` · prikazanih ${flagged.length} od ${att.flagged_total}` : ""), att.flagged_total,
    `<table class="t">${flagged.map((a) => `<tr class="click" onclick="location.hash='#/artikel/${a.id}'"><td class="mono"><b>${esc(a.drawing_no)}</b></td><td>${esc(a.drawing_name)}</td><td><span class="badge warn">${a.n_flags} preveri</span></td></tr>`).join("") || "<tr><td class='muted'>—</td></tr>"}</table>`);
  html += sec("art_empty", "Artikli brez kosovnice", "v naročilih, kosovnica še ni vnesena" + (att.empty_total > empty.length ? ` · prikazanih ${empty.length} od ${att.empty_total}` : ""), att.empty_total,
    `<table class="t">${empty.map((a) => `<tr class="click" onclick="location.hash='#/artikel/${a.id}'"><td class="mono"><b>${esc(a.drawing_no)}</b></td><td>${esc(a.drawing_name)}</td><td class="small muted mono">${esc((a.orders || []).slice(0, 3).join(", "))}</td><td class="small muted">${esc((a.created || "").slice(0, 10))}</td></tr>`).join("") || "<tr><td class='muted'>—</td></tr>"}</table>`);
  // only in offers (not confirmed yet, many never won): apart and without the warning colour
  const inOff = att.in_offers || [];
  html += `<details class="opo" data-key="art_offers" ${open.has("art_offers") ? "open" : ""} style="background:var(--card);border:1px solid var(--line);border-radius:10px;margin-bottom:10px">
    <summary style="padding:12px 16px;cursor:pointer;display:flex;gap:10px;align-items:center"><b>Artikli brez kosovnice v ponudbah</b><span class="badge">${att.in_offers_total || 0}</span>
      <span class="small muted" style="flex:1">samo v ponudbah, ki še niso naročilo – ko ponudbo potrdiš, se prestavijo v seznam zgoraj; izgubljeno ponudbo izbriši</span></summary>
    <div style="padding:0 16px 12px"><table class="t">${inOff.map((a) => `<tr class="click" onclick="location.hash='#/artikel/${a.id}'"><td class="mono"><b>${esc(a.drawing_no)}</b></td><td>${esc(a.drawing_name)}</td><td class="small muted mono">${esc((a.offers || []).slice(0, 3).join(", "))}</td><td class="small muted">${esc((a.created || "").slice(0, 10))}</td></tr>`).join("") || "<tr><td class='muted'>—</td></tr>"}</table></div></details>`;
  for (const [type, [title, help]] of Object.entries(OPO_TYPES)) {
    const list = by[type] || [];
    html += sec(type, title, help, list.length, `<table class="t">${list.map((p) => `<tr>
      <td style="width:8px">${p.severity >= 3 ? '<span class="badge bad">!</span>' : ""}</td>
      <td><b>${esc(p.title)}</b><div class="small muted">${esc(p.detail)}</div></td>
      <td style="white-space:nowrap;text-align:right">
        ${p.rename_to ? `<button class="btn sm" data-ren="${p.ids[0]}" data-to="${esc(p.rename_to)}">Preimenuj</button>` : ""}
        ${type === "sap_pending" ? `<button class="btn sm" data-sap="${p.ids[0]}">Je v SAOP ✓</button>` : ""}
        ${type === "note" ? `<button class="btn sm" data-clrnote="${p.ids[0]}">Pobriši opombo</button>` : ""}
        ${p.ids.map((id) => `<a class="btn sm" href="#/materiali/${id}">Odpri${p.ids.length > 1 ? " " + (p.ids.indexOf(id) + 1) : ""}</a>`).join(" ")}
      </td></tr>`).join("") || "<tr><td class='muted'>—</td></tr>"}</table>`);
  }
  $("#opo").innerHTML = html;
  $$("details.opo").forEach((d) => d.addEventListener("toggle", () => {
    d.open ? open.add(d.dataset.key) : open.delete(d.dataset.key);
    lsSet("kos_opo_open", JSON.stringify([...open]));
  }));
  const patch = async (id, over) => {
    const m = await App.api("GET", "/api/materials/" + id);
    await App.api("PUT", "/api/materials/" + id, { ...m, ...over });
    await App.refreshMeta();
    dispatch();
  };
  $$("[data-ren]").forEach((b) => (b.onclick = () => patch(b.dataset.ren, { name: b.dataset.to }).then(() => toast("Preimenovano v " + b.dataset.to))));
  $$("[data-sap]").forEach((b) => (b.onclick = () => patch(b.dataset.sap, { sap_pending: 0 })));
  $$("[data-clrnote]").forEach((b) => (b.onclick = () => patch(b.dataset.clrnote, { note: "" })));
});
