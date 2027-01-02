/* Uvoz ▾ dropdown and the review panel ("Pregled uvoza") shared by ARTIKEL and NAROČILO. */
"use strict";

const Importer = {
  /* Returns html for the button + dropdown. Call bind() after inserting. */
  html(id, purpose, extraOptions = "") {
    const fm = purpose === "artikel"
      ? `<span>DWG</span><span>DXF</span><span>PDF</span><span>XLSX / XLS / CSV</span><span class="off">STEP · kasneje</span>`
      : `<span>PDF</span><span>XLSX / XLS / CSV</span><span>stara KOSOVNICA</span><span>mapa DXF (laser)</span>`;
    const what = purpose === "artikel" ? "risbo ali kosovnico" : "seznam artiklov s količinami";
    return `<div class="dd" id="${id}">
      <button type="button" class="btn primary sm" data-dd>Uvoz ▾</button>
      <div class="ddp" hidden>
        <div class="drop">
          <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" style="color:var(--link)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 15V4M7 9l5-5 5 5"></path><path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"></path></svg>
          <div style="font-weight:600;margin:4px 0">Povleci ${what} sem</div>
          <div style="font-size:13px">ali <label style="color:var(--link);text-decoration:underline;cursor:pointer">izberi…<input type="file" hidden data-file multiple accept=".dwg,.dxf,.pdf,.xlsx,.xlsm,.xls,.csv,.txt"></label></div>
          <div class="fmts">${fm}</div>
          ${purpose === "narocilo" ? `<div class="small muted" style="margin-top:6px">DXF pozicij za laser za celo naročilo: povleci mapo (npr. LASER) ali
            <label style="color:var(--link);text-decoration:underline;cursor:pointer">izberi mapo…<input type="file" hidden data-dir webkitdirectory multiple></label>
            – podmape so sklopi (npr. POGON), v njih mape debelin (npr. PL 5).</div>` : ""}
          ${purpose === "artikel" ? `<div class="small muted" style="margin-top:6px">DXF pozicij za laser (npr. <span class="mono">1561-12-13_P1_3KOS</span>): izberi ali povleci vse naenkrat – ali cele mape
            (<label style="color:var(--link);text-decoration:underline;cursor:pointer">izberi mapo…<input type="file" hidden data-dir webkitdirectory multiple></label>); ime mape, npr. »5 mm« ali »PL 5«, da debelino.</div>` : ""}
        </div>
        <label class="fl lc">ali prilepi tabelo (Ctrl+V iz Excela)<textarea class="f" rows="2" data-paste placeholder="prilepi vrstice z glavo…" style="font-family:var(--mono);font-size:12px"></textarea></label>
        ${extraOptions}
        <div class="small muted">Po uvozu se vrstice pokažejo desno v »Pregled uvoza«, kjer jih potrdiš.</div>
      </div>
    </div>`;
  },
  /* Mouse resting on »Uvoz ▾« for 2 s opens the menu (a bar fills the button meanwhile). A menu opened like that
     closes again when the mouse leaves it, unless it was used (click, typing, choosing a file) – then it stays like
     a clicked one. Dragging a file onto the button opens it at once, so the file can be dropped in the drop area. */
  HOVER_MS: 2000,
  hoverOpen(root, btn, panel) {
    let wait = 0, leave = 0;
    const stopWait = () => { clearTimeout(wait); wait = 0; btn.classList.remove("dd-wait"); };
    const open = () => {
      stopWait();
      if (!panel.hidden || !root.isConnected) return;
      closeDropdowns(panel); panel.hidden = false; panel.dataset.hover = "1";
    };
    btn.addEventListener("pointerenter", (e) => {
      if (e.pointerType !== "mouse" || !panel.hidden || btn.disabled) return;
      stopWait();
      btn.style.setProperty("--dd-wait", Importer.HOVER_MS + "ms");
      void btn.offsetWidth;   // restart the bar animation
      btn.classList.add("dd-wait");
      wait = setTimeout(open, Importer.HOVER_MS);
    });
    btn.addEventListener("pointerleave", stopWait);
    btn.addEventListener("pointerdown", stopWait);
    btn.addEventListener("dragenter", (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) open(); });
    root.addEventListener("pointerenter", () => clearTimeout(leave));
    root.addEventListener("pointerleave", (e) => {
      if (e.pointerType !== "mouse" || panel.hidden || !panel.dataset.hover) return;
      leave = setTimeout(() => { if (panel.dataset.hover) { panel.hidden = true; delete panel.dataset.hover; } }, 600);
    });
    const keep = () => { clearTimeout(leave); delete panel.dataset.hover; };
    ["pointerdown", "focusin", "input", "dragenter"].forEach((ev) => panel.addEventListener(ev, keep));
  },
  isPart(name) { return /[\s_-](P|POZ|POS)\.?\s*\d+[A-Za-z]?([\s_-]+\d+\s*(KOS|KOSA|KOSI|KOM|PCS|X)?\.?)?(\s*\(\d+\))?\.(dxf|dwg)$/i.test(name); },
  /* ctx(): {customer} of the order the import goes into – an order's customer can pick the company profile */
  bind(root, purpose, onPreview, ctx) {
    const btn = $("[data-dd]", root), panel = $(".ddp", root), drop = $(".drop", root);
    btn.onclick = () => {
      if (!panel.hidden && panel.dataset.hover) { delete panel.dataset.hover; return; }   // opened by hovering: a click keeps it open
      closeDropdowns(panel); panel.hidden = !panel.hidden; delete panel.dataset.hover;
    };
    Importer.hoverOpen(root, btn, panel);
    const send = async (name, blob) => {
      panel.hidden = true;
      toast("Berem " + name + " …");
      const nav = App.nav;
      const cust = (ctx && ctx().customer) || "";
      const prev = await App.api("POST", `/api/import/preview?purpose=${purpose}&filename=${encodeURIComponent(name)}&customer=${encodeURIComponent(cust)}`, blob);
      if (nav !== App.nav) { toast(`Uvoz ${name} prekinjen – med branjem si odprl drug zavihek. Uvozi znova.`, true); return; }
      onPreview(prev, Importer.options(root));
    };
    // laser parts: one DXF per position, named "1561-12-13_P1_3KOS" – several files at once
    const sendParts = async (files) => {
      panel.hidden = true;
      toast(`Berem ${files.length} DXF …`);
      const nav = App.nav;
      const parts = [];
      for (const f of files) {
        // the folder a part is stored in says the sheet thickness (e.g. "PL 5", "5 mm", "INOX 3")
        const path = f._path || f.webkitRelativePath || "", folder = path.split("/").slice(-2, -1)[0] || "";
        let r;
        try { r = await App.api("POST", `/api/import/part?filename=${encodeURIComponent(f.name)}`, f, { quiet: true }); }
        catch (e) { r = { filename: f.name, name: null, geo: null, error: e.message }; }
        r.folder = folder;
        r.path = path;
        parts.push(r);
        if (nav !== App.nav) { toast("Uvoz DXF prekinjen – med branjem si odprl drug zavihek. Uvozi znova.", true); return; }
        if (parts.length % 20 === 0) toast(`Berem DXF … ${parts.length}/${files.length}`);
      }
      onPreview({ kind: "parts", filename: files.length === 1 ? files[0].name : `${files.length} DXF datotek`, parts }, Importer.options(root));
    };
    const take = (list) => {
      const files = [...list];
      if (!files.length) return;
      if (files.every((f) => /\.(dxf|dwg)$/i.test(f.name)) && (purpose === "narocilo" || files.length > 1 || Importer.isPart(files[0].name))) return sendParts(files);
      if (files.length > 1) toast("Več datotek hkrati gre samo za DXF pozicij (npr. 1561-12-13_P1_3KOS.dxf). Berem prvo.", true);
      send(files[0].name, files[0]);
    };
    $("[data-file]", root).onchange = (e) => { take(e.target.files); e.target.value = ""; };
    drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
    drop.ondragleave = () => drop.classList.remove("over");
    drop.ondrop = async (e) => {
      e.preventDefault(); drop.classList.remove("over");
      // folders dropped: read all DXF inside them (and remember each file's folder – it holds the thickness)
      const entries = [...(e.dataTransfer.items || [])].map((it) => it.webkitGetAsEntry && it.webkitGetAsEntry()).filter(Boolean);
      if (entries.some((en) => en.isDirectory)) {
        const out = [];
        const walk = (en) => new Promise((res) => {
          if (en.isFile) return en.file((f) => { f._path = en.fullPath.replace(/^\//, ""); if (/\.(dxf|dwg)$/i.test(f.name)) out.push(f); res(); }, () => res());
          const rd = en.createReader(), all = [];
          const more = () => rd.readEntries(async (batch) => { if (!batch.length) { for (const c of all) await walk(c); return res(); } all.push(...batch); more(); }, () => res());
          more();
        });
        for (const en of entries) await walk(en);
        if (!out.length) { toast("V mapi ni DXF datotek.", true); return; }
        return sendParts(out);
      }
      take(e.dataTransfer.files);
    };
    const dirIn = $("[data-dir]", root);
    if (dirIn) dirIn.onchange = (e) => { const fs = [...e.target.files].filter((f) => /\.(dxf|dwg)$/i.test(f.name)); e.target.value = ""; if (fs.length) sendParts(fs); else toast("V mapi ni DXF datotek.", true); };
    $("[data-paste]", root).addEventListener("paste", (e) => {
      const text = (e.clipboardData || window.clipboardData).getData("text");
      if (!text || !text.includes("\n")) return;
      e.preventDefault();
      send("prilepljeno.csv", new Blob([text], { type: "text/csv" }));
    });
  },
  options(root) {
    const o = {};
    $$("[data-opt]", root).forEach((el) => { o[el.dataset.opt] = el.type === "checkbox" ? el.checked : (el.type === "radio" ? (el.checked ? el.value : o[el.dataset.opt]) : el.value); });
    return o;
  },

  /* ---------- mapping bar (table imports): company profile + columns */
  // suggested sklopi as text, one per line: 'POGON = 1561-03-*; ET-2'
  skText(list) { return (list || []).map((s) => s.name + (s.match && s.match.length ? " = " + s.match.join("; ") : "")).join("\n"); },
  // does an order line belong to a suggested sklop? * or ? = drawing number pattern; other text = whole words of name or note
  skMatches(s, l) {
    const norm = (t) => String(t || "").toUpperCase().replace(/\s+/g, " ").trim();
    return (s.match || []).some((p) => {
      if (/[*?]/.test(p)) return new RegExp("^" + p.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".") + "$", "i").test(String(l.drawing_no || "").trim());
      const w = norm(p), hay = ` ${norm(l.note)} | ${norm(l.name)} `.replace(/[^0-9A-ZČŠŽĆĐ\-]+/g, " ");
      return w && ` ${hay} `.includes(` ${w.replace(/[^0-9A-ZČŠŽĆĐ\-]+/g, " ").trim()} `);
    });
  },
  REASON: { glava: "po glavi tabele", "podobna glava": "po podobni glavi tabele", kupec: "po kupcu naročila", dokument: "po imenu v dokumentu", izbrano: "izbrano" },
  mappingHtml(prev) {
    if (prev.kind !== "table" || !prev.headers || !prev.headers.length) return "";
    const opts = Object.entries(prev.fields || {});
    const co = prev.company, sel = String(prev.company_sel == null ? "auto" : prev.company_sel), r = co && co.rules;
    const rules = r ? [r.skip.length ? `preskoči ${r.skip.length}` : "", r.stop.length ? "konec seznama" : "", r.replace.length ? nn(r.replace.length, "besed") : "",
      r.unit && r.unit !== "mm" ? `mere v ${r.unit}` : ""].filter(Boolean).join(" · ") : "";
    return `<div style="margin-bottom:10px">
      <div class="impco" style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:6px;font-size:12px">
        <span class="small muted" style="text-transform:uppercase;letter-spacing:.05em">Podjetje</span>
        <select class="f" data-co style="padding:1px 4px;font-size:12px;max-width:240px" aria-label="Profil podjetja">
          <option value="auto" ${sel === "auto" ? "selected" : ""}>samodejno${sel === "auto" && co ? ` – ${esc(co.name)}` : ""}</option>
          ${(prev.companies || []).map((c) => `<option value="${c.id}" ${sel === String(c.id) ? "selected" : ""}>${esc(c.name)}</option>`).join("")}
          <option value="0" ${sel === "0" ? "selected" : ""}>— brez profila —</option>
          <option value="new">+ novo podjetje…</option>
        </select>
        ${co ? `<span class="muted">${esc(Importer.REASON[co.reason] || "")}${rules ? " · " + esc(rules) : " · brez posebnih pravil"}</span>
          <a href="#" data-coedit role="button">uredi</a>`
        : `<span class="muted">${sel === "0" ? "brez pravil podjetja" : "ni prepoznano – izberi podjetje ali dodaj novo"}</span>`}
      </div>
      <div class="small muted" style="text-transform:uppercase;letter-spacing:.05em;margin-bottom:6px">Stolpci → polja ${prev.profile_used ? '<span class="badge navy">shranjen profil</span>' : ""}
        ${prev.sheets && prev.sheets.length > 1 ? ` · list <select class="f" data-sheet style="padding:1px 4px;font-size:12px">${prev.sheets.map((s) => `<option ${s === prev.sheet ? "selected" : ""}>${esc(s)}</option>`).join("")}</select>` : ""}</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;font-size:12px">
      ${prev.headers.map((h, k) => h ? `<label style="display:inline-flex;gap:4px;align-items:center;padding:2px 4px 2px 8px;border:1px solid var(--line);border-radius:5px">
        <span class="mono">${esc(h.slice(0, 24))}</span> →
        <select data-map="${k}" style="font-size:12px;border:0;background:transparent">${opts.map(([v, l]) => `<option value="${v}" ${(prev.mapping[k] || "") === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>` : "").join("")}
      </div></div>`;
  },
  // a drawing is read two ways (ODA or directly / SRAKA's engine): which one is used, what the other gave, switch
  waysHtml(prev) {
    const t = prev.title || {}, ws = t.ways || [];
    if (!t.via) return "";
    const cur = ws.find((w) => w.way === t.way) || {}, other = ws.find((w) => w.way !== t.way);
    const gave = (w) => (w.list ? nn(w.rows, "vrstic") : "brez kosovnice");
    const tip = { SRAKA: "prebrano s pogonom SRAKA (Inventorjevi pogledi in objekti razstavljeni)", ODA: "DWG pretvorjen z ODA File Converter", DXF: "DXF prebran neposredno" }[t.via] || "";
    return `<span class="badge navy" title="${esc(tip)}">${esc(t.via)}</span>${other ? other.ok
      ? ` <span class="small muted">na dva načina: ${esc(t.via)} ${gave(cur)} · ${esc(other.label)} ${gave(other)}</span> <a href="#" class="small" data-way="${other.way}">uporabi ${esc(other.label)}</a>`
      : ` <span class="small muted" title="${esc(other.error || "")}">· ${esc(other.label)} ni uspel</span>` : ""}`;
  },
  bindMapping(box, prev, purpose, rerender) {
    const remap = async (o = {}) => {
      const mapping = {};
      $$("[data-map]", box).forEach((s) => { if (s.value) mapping[s.dataset.map] = s.value; });
      const p = await App.api("POST", "/api/import/remap", { token: prev.token, purpose, customer: prev.customer || "",
        company: "company" in o ? o.company : prev.company_sel, way: "way" in o ? o.way : prev.way || null,
        mapping: o.sheet || "company" in o || "way" in o ? null : mapping, sheet: o.sheet || prev.sheet });
      rerender(p);
    };
    $$("[data-way]", box).forEach((a) => (a.onclick = (e) => { e.preventDefault(); remap({ way: a.dataset.way }); }));
    $$("[data-map]", box).forEach((s) => (s.onchange = () => remap()));
    const sh = $("[data-sheet]", box);
    if (sh) sh.onchange = () => remap({ sheet: sh.value });
    const cs = $("[data-co]", box);
    if (cs) cs.onchange = async () => {
      if (cs.value !== "new") return remap({ company: cs.value === "auto" ? "auto" : Number(cs.value) });
      cs.value = String(prev.company_sel == null ? "auto" : prev.company_sel);
      await Importer.saveProfile(prev, true);   // the table on screen becomes the new company's first layout
      const c = await Importer.editCompany(null, { customer: prev.customer || "", signature: prev.signature });
      if (c) remap({ company: c.id });
    };
    const ce = $("[data-coedit]", box);
    if (ce) ce.onclick = async (e) => {
      e.preventDefault();
      const all = await App.api("GET", "/api/import/companies");
      const c = all.find((x) => x.id === prev.company.id);
      if (!c) { toast("Tega podjetja ni več.", true); return remap({ company: "auto" }); }
      const r = await Importer.editCompany(c);
      if (r === "deleted") return remap({ company: "auto" });
      if (r) remap({});
    };
  },
  /* confirmed import: remember the table layout (and which company it belongs to) */
  saveProfile(prev, keepCompany) {
    if (prev.kind === "table" && prev.signature && prev.mapping && Object.keys(prev.mapping).length) {
      const body = { signature: prev.signature, mapping: prev.mapping, headers: prev.headers };
      if (!keepCompany && prev.company) body.company_id = prev.company.id;       // learnt: this layout is theirs
      else if (!keepCompany && String(prev.company_sel) === "0") body.company_id = null;   // chosen: no company
      return App.api("POST", "/api/import/profile", body, { quiet: true }).catch(() => {});
    }
  },
  /* company profile editor (import panel and Nastavitve → Uvoz). -> saved company, "deleted" or null */
  async editCompany(c, o = {}) {
    const r = (c && c.rules) || { skip: [], stop: [], replace: [], unit: "mm" };
    // own print settings start from the shared ones (Nastavitve → Tiskanje → Risbe naročila)
    let dr = {};
    try { dr = (App.company || (await App.api("GET", "/api/company", undefined, { quiet: true }))).drawings || {}; } catch { /* shared defaults below */ }
    const pr = r.print && r.print.own ? r.print : { own: false, a4: dr.a4 !== false, a3: dr.a3 !== false, other: !!dr.other, inventor_only: dr.inventor_only !== false,
      mirror: dr.mirror !== false, mirror_suffix: "ZR", copies: dr.copies || 1 };
    const pck = (k, l, t) => `<label class="ns-ck"${t ? ` title="${esc(t)}"` : ""}><input type="checkbox" data-pk="${k}" ${pr[k] ? "checked" : ""}> ${l}</label>`;
    return new Promise((resolve) => {
      let done = false;
      modal(`<h2>${c ? "Profil podjetja" : "Novo podjetje"}</h2>
        <p class="small muted" style="margin-top:0">Kako Kosovnice bere tabele tega podjetja. Oblike tabel (stolpci) se dodajo same, ko uvoz s tem podjetjem potrdiš.</p>
        <label class="fl lc">Ime podjetja<input class="f" id="co_name" maxlength="80" value="${esc(c ? c.name : "")}"></label>
        <label class="fl lc">Kupec v naročilih <span class="muted">– neobvezno; uvoz v naročilo s tem kupcem izbere to podjetje; več imen loči s podpičjem</span>
          <input class="f" id="co_cust" maxlength="400" value="${esc(c ? c.customer : o.customer || "")}"></label>
        <div style="display:flex;gap:10px;flex-wrap:wrap">
          <label class="fl lc" style="flex:1 1 200px">Preskoči vrstice, ki vsebujejo <span class="muted">– ena beseda v vrsti</span>
            <textarea class="f" id="co_skip" rows="3" placeholder="npr.&#10;Skupaj&#10;Normalije">${esc(r.skip.join("\n"))}</textarea></label>
          <label class="fl lc" style="flex:1 1 200px">Seznam se konča pri vrstici z <span class="muted">– ta in vse pod njo se preskočijo</span>
            <textarea class="f" id="co_stop" rows="3" placeholder="npr.&#10;Kaufteile">${esc(r.stop.join("\n"))}</textarea></label>
        </div>
        <label class="fl lc">Njihove besede za materiale <span class="muted">– »njihovo = naše«, ena v vrsti; velja za naziv in material pri uvozu kosovnice;
          za cele zapise vzorec <span class="mono">re:</span> (npr. <span class="mono">re:Kotnik enak\\. 0*(\\d+)x(\\d+) = L \\1x\\1x\\2</span>)</span>
          <textarea class="f mono" id="co_rep" rows="4" placeholder="npr.&#10;Flachstahl = lama&#10;Bl. = PL&#10;Vierkantrohr = CEV K">${esc(r.replace.map(([a, b]) => `${a} = ${b}`).join("\n"))}</textarea></label>
        <div class="fl lc">Dolžine in širine v tabeli so v
          <div class="seg" id="co_unit" style="margin-top:4px">${[["mm", "mm"], ["cm", "cm"], ["m", "m"]].map(([v, l]) => `<button type="button" data-v="${v}" class="${(r.unit || "mm") === v ? "on" : ""}">${l}</button>`).join("")}</div></div>
        <h3 style="margin:14px 0 4px">Naročila</h3>
        <div class="fl lc">Druga vrstica pod nazivom postavke <span class="muted">– npr. ime stroja ali dodatek k nazivu v vrstici pod nazivom</span>
          <div class="seg" id="co_onote" style="margin-top:4px">${[["note", "v opombo"], ["name", "k nazivu"], ["sklop", "v sklop"]].map(([v, l]) => `<button type="button" data-v="${v}" class="${(r.order_note || "note") === v ? "on" : ""}">${l}</button>`).join("")}</div></div>
        <label class="fl lc" style="margin-top:8px">Predlagani sklopi <span class="muted">– vsak v svoji vrstici; za = vzorec risbe (1561-03-*) ali besede iz naziva/opombe, ločeno s ;</span>
          <textarea class="f mono" id="co_sk" rows="4" placeholder="ELEVATOR = ET-1; ET-2&#10;POLŽ = polž&#10;OKVIR = 1663-01-*">${esc(Importer.skText(r.sklopi))}</textarea></label>
        <h3 style="margin:14px 0 4px">Tiskanje risb</h3>
        <label class="ns-ck"><input type="checkbox" id="co_pown" ${pr.own ? "checked" : ""}> lastne nastavitve za risbe tega podjetja
          <span class="muted small">– velja za naročila s kupcem tega podjetja; sicer skupne (Nastavitve → Tiskanje)</span></label>
        <div id="co_print" style="margin:6px 0 0 22px" ${pr.own ? "" : "hidden"}>
          <div class="ns-cks">${pck("a4", "A4")}${pck("a3", "A3")}${pck("other", "večji formati (A2 …)")}${pck("inventor_only", "samo risbe iz Inventorja")}</div>
          <div style="display:flex;gap:14px;flex-wrap:wrap;align-items:center;margin-top:6px">
            ${pck("mirror", "zrcaljeni del: natisni osnovno risbo", "npr. 1602-01-08ZR se izdela po risbi 1602-01-08 – natisne se ta, enkrat")}
            <label class="small">končnica zrcaljenega dela <input class="f mono" id="co_msuf" value="${esc(pr.mirror_suffix || "ZR")}" style="width:110px" title="več končnic loči s podpičjem, npr. ZR; SP"></label>
            <label class="small">kopij vsake risbe <input class="f num" id="co_copies" value="${pr.copies || 1}" style="width:50px"></label>
          </div></div>
        <div class="mactions">${c && Auth.isAdmin() ? '<button class="btn danger" id="co_del" style="margin-right:auto">Izbriši podjetje</button>' : ""}
          <button class="btn" data-close>Prekliči</button><button class="btn primary" id="co_ok">Shrani</button></div>`,
      (box, close) => {
        let unit = r.unit || "mm", onote = r.order_note || "note";
        $$("#co_unit button", box).forEach((b) => (b.onclick = () => { unit = b.dataset.v; $$("#co_unit button", box).forEach((x) => x.classList.toggle("on", x === b)); }));
        $$("#co_onote button", box).forEach((b) => (b.onclick = () => { onote = b.dataset.v; $$("#co_onote button", box).forEach((x) => x.classList.toggle("on", x === b)); }));
        $("#co_pown", box).onchange = (e) => ($("#co_print", box).hidden = !e.target.checked);
        const printRules = () => {
          if (!$("#co_pown", box).checked) return { own: false };
          const p = { own: true, mirror_suffix: $("#co_msuf", box).value, copies: num($("#co_copies", box).value) || 1 };
          $$("[data-pk]", box).forEach((x) => (p[x.dataset.pk] = x.checked));
          return p;
        };
        const lines = (id) => $(id, box).value.split("\n").map((x) => x.trim()).filter(Boolean);
        $("#co_ok", box).onclick = async () => {
          const bad = lines("#co_rep").filter((x) => !x.includes("="));
          if (bad.length) { toast(`Vrstica »${bad[0]}« nima znaka = (njihovo = naše).`, true); return; }
          const cut = (x) => { const i = x.includes(" = ") ? x.indexOf(" = ") : x.indexOf("="); return [x.slice(0, i).trim(), x.slice(i + (x.includes(" = ") ? 3 : 1)).trim()]; };
          try {
            const saved = await App.api("POST", "/api/import/companies", { id: c ? c.id : null, name: $("#co_name", box).value, customer: $("#co_cust", box).value,
              layout_signature: o.signature || "",
              rules: { skip: lines("#co_skip"), stop: lines("#co_stop"), unit, order_note: onote, sklopi: $("#co_sk", box).value, print: printRules(), replace: lines("#co_rep").map(cut) } });
            done = true; close(); toast(`Podjetje ${saved.name} shranjeno.`); resolve(saved);
          } catch (e) { /* message shown by App.api */ }
        };
        if ($("#co_del", box)) $("#co_del", box).onclick = async () => {
          done = true; close();
          if (!(await ask(`Oblike tabel tega podjetja ostanejo shranjene, le brez podjetja.`, { title: `Izbrišem podjetje ${c.name}?`, ok: "Izbriši", danger: true }))) { resolve(null); return; }
          try {
            await App.api("POST", "/api/import/companies/delete", { id: c.id });
          } catch (e) { resolve(null); return; }   // message shown by App.api (only an admin deletes)
          toast(`Podjetje ${c.name} izbrisano.`);
          resolve("deleted");
        };
      });
      const m = $("#modal");
      const obs = new MutationObserver(() => { if (m.hidden) { obs.disconnect(); if (!done) setTimeout(() => { if (!done) resolve(null); }, 0); } });
      obs.observe(m, { attributes: true, attributeFilter: ["hidden"] });
    });
  },
  dims(l) {
    if (l.d_out) return `Ø${fmtIn(l.d_out)}/${fmtIn(l.d_in || 0)}`;
    return [l.length, l.width].filter((x) => x != null).map(fmtIn).join(" × ");
  },
  dot(st) {
    if (st === "ok") return `<span title="ujemanje" style="display:inline-block;width:10px;height:10px;border-radius:50%;background:#2f7a4b"></span>`;
    if (st === "ambiguous") return `<span title="izberi različico" style="display:inline-block;width:10px;height:10px;border-radius:2px;background:#c26a00"></span>`;
    return `<span title="ni v bazi" style="display:inline-block;width:0;height:0;border-left:6px solid transparent;border-right:6px solid transparent;border-bottom:10px solid #b3261e"></span>`;
  },
};
