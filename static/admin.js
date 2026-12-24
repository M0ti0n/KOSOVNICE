/* KOSOVNICE → ADMINISTRACIJA (admins only): who may sign in. Like GNEZDO's Administration. */
"use strict";

App.route(/^\/administracija$/, async () => {
  if (!Auth.required) {
    $("#view").innerHTML = `<div class="admpage"><section class="admcard"><h1>Administracija</h1>
      <p>Prijava z uporabniki je izklopljena (v <code>config.ini</code> je <code>[server] prijava = ne</code>), zato program
      lahko odpre vsak v mreži. Vklopiš jo z <code>prijava = da</code> in ponovnim zagonom.</p></section></div>`;
    return;
  }
  if (!Auth.isAdmin()) {
    $("#view").innerHTML = `<div class="admpage"><section class="admcard"><h1>Administracija</h1><p>To stran vidijo samo skrbniki.</p></section></div>`;
    return;
  }
  $("#view").innerHTML = `<div class="admpage">
    <section class="admcard">
      <header class="admhead"><h1>Administracija</h1>
        <p>Kdo se lahko prijavi v Kosovnice na tem strežniku. Brez prijave programa ni mogoče uporabljati.</p></header>
      <h2>Uporabniki</h2>
      <div id="adm_warn"></div>
      <div class="admtable" id="adm_users"></div>
      <form class="admadd" id="adm_add" autocomplete="off">
        <h3>Dodaj uporabnika</h3>
        <input class="f" id="ad_name" placeholder="Ime" maxlength="60" aria-label="Ime novega uporabnika">
        <input class="f" id="ad_pw" type="password" placeholder="Geslo (neobvezno)" autocomplete="new-password" aria-label="Geslo novega uporabnika">
        <label class="chk"><input type="checkbox" id="ad_admin"> Skrbnik</label>
        <button class="btn primary" type="submit">Dodaj</button>
      </form>
      <p class="admhelp">Ime je tisto, ki se zapiše pri artiklih in naročilih (ustvaril / spremenil). Brez gesla se lahko kot ta
        uporabnik prijavi vsak, ki pozna ime – skrbnikom vedno nastavi geslo. Sprememba imena, gesla ali pravice skrbnika
        uporabnika odjavi na vseh računalnikih. Samo skrbnik lahko spreminja skupne nastavitve, prepoznavanje materialov
        in to stran. Pozabljeno geslo: na strežniku zaženi <code>ponastavi_geslo.bat</code> (skrbnikom odstrani geslo, podatki ostanejo).</p>
    </section>
    <section class="admcard" id="adm_mcp"></section>
  </div>`;
  $("#adm_add").onsubmit = async (e) => {
    e.preventDefault();
    const name = $("#ad_name").value.trim();
    if (!name) { $("#ad_name").focus(); return; }
    await App.api("POST", "/api/users", { name, password: $("#ad_pw").value, is_admin: $("#ad_admin").checked });
    $("#ad_name").value = ""; $("#ad_pw").value = ""; $("#ad_admin").checked = false;
    toast(`Uporabnik ${name} je dodan.`);
    admLoad();
  };
  admLoad();
  mcpLoad();
});

const ADM = { pwFor: null, renameFor: null };

async function admLoad() {
  const nav = App.nav;
  const rows = await App.api("GET", "/api/users");
  if (nav !== App.nav || !$("#adm_users")) return;
  const me = Auth.user || {};
  const open = rows.filter((u) => u.is_admin && !u.has_password);
  $("#adm_warn").innerHTML = open.length ? `<p class="admwarn" role="status"><b>${esc(open.map((u) => u.name).join(", "))}</b>
    ${open.length === 1 ? "je skrbnik brez gesla" : "so skrbniki brez gesla"}: kdorkoli odpre Kosovnice, se lahko prijavi kot
    ${open.length === 1 ? esc(open[0].name) : "eden od njih"} in spremeni vse. Nastavi geslo (Geslo → Nastavi).</p>` : "";
  $("#adm_users").innerHTML = `<table class="stab admt"><thead><tr><th>Ime</th><th>Skrbnik</th><th>Geslo</th><th>Zadnja prijava</th><th>Dodan</th><th></th></tr></thead><tbody>
    ${rows.map((u) => `<tr data-id="${u.id}">
      <td>${ADM.renameFor === u.id
        ? `<form class="admin-inl" data-rename><input class="f" value="${esc(u.name)}" maxlength="60" aria-label="Novo ime za ${esc(u.name)}"><button class="btn sm primary">Shrani</button><button type="button" class="btn sm" data-cancel>Prekliči</button></form>`
        : `<span class="admin-inl"><b>${esc(u.name)}</b>${u.id === me.id ? ' <span class="muted small">(ti)</span>' : ""}<button type="button" class="btn sm" data-ren>Preimenuj</button></span>`}</td>
      <td><input type="checkbox" data-adm ${u.is_admin ? "checked" : ""} aria-label="${esc(u.name)} je skrbnik"></td>
      <td>${ADM.pwFor === u.id
        ? `<form class="admin-inl" data-pw><input class="f" type="password" placeholder="Novo geslo" autocomplete="new-password" aria-label="Novo geslo za ${esc(u.name)}"><button class="btn sm primary">Nastavi</button><button type="button" class="btn sm" data-cancel>Prekliči</button></form>`
        : `<span class="admin-inl">${u.has_password ? "Da" : `<span class="${u.is_admin ? "admnopw" : ""}">Ne</span>`}
            <button type="button" class="btn sm" data-setpw>${u.has_password ? "Spremeni" : "Nastavi"}</button>
            ${u.has_password ? '<button type="button" class="btn sm" data-clrpw>Odstrani</button>' : ""}</span>`}</td>
      <td class="d-c">${u.last_signin ? esc(fmtWhen(u.last_signin)) : '<span class="muted">nikoli</span>'}</td>
      <td class="d-c">${esc(fmtWhen(u.created, false))}</td>
      <td><button type="button" class="btn sm danger" data-del ${u.id === me.id ? 'disabled title="Sebe ne moreš odstraniti"' : `title="Odstrani ${esc(u.name)}: odjavljen, ne more se več prijaviti"`}>Odstrani</button></td>
    </tr>`).join("")}</tbody></table>`;
  const patch = async (u, body) => {
    const r = await App.api("PUT", `/api/users/${u.id}`, body);
    if (u.id === me.id) { Auth.user = r; renderUser(); }
    ADM.pwFor = ADM.renameFor = null;
    admLoad();
  };
  $$("#adm_users tr[data-id]").forEach((tr) => {
    const u = rows.find((x) => x.id === Number(tr.dataset.id));
    const on = (sel, ev, fn) => { const el = $(sel, tr); if (el) el[ev] = fn; };
    on("[data-ren]", "onclick", () => { ADM.renameFor = u.id; ADM.pwFor = null; admLoad(); });
    on("[data-setpw]", "onclick", () => { ADM.pwFor = u.id; ADM.renameFor = null; admLoad(); });
    on("[data-cancel]", "onclick", () => { ADM.pwFor = ADM.renameFor = null; admLoad(); });
    on("[data-clrpw]", "onclick", async () => (await ask(`Prijavi se lahko vsak, ki pozna ime ${u.name}.`, { title: "Odstranim geslo?", ok: "Odstrani geslo", danger: true })) && patch(u, { clear_password: true }));
    on("[data-adm]", "onchange", (e) => patch(u, { is_admin: e.target.checked }).catch(() => admLoad()));
    on("[data-rename]", "onsubmit", (e) => { e.preventDefault(); const v = $("input", e.target).value.trim(); if (v && v !== u.name) patch(u, { name: v }); });
    on("[data-pw]", "onsubmit", (e) => { e.preventDefault(); const v = $("input", e.target).value; if (v) patch(u, { password: v }).then(() => toast(`Geslo za ${u.name} je nastavljeno.`)); });
    on("[data-del]", "onclick", async () => {
      if (!(await ask(`${u.name} bo odjavljen in se ne bo več mogel prijaviti. Artikli in naročila, ki jih je shranil, ostanejo.`, { title: `Odstranim uporabnika ${u.name}?`, ok: "Odstrani", danger: true }))) return;
      await App.api("DELETE", `/api/users/${u.id}`);
      toast(`${u.name} je odstranjen.`);
      admLoad();
    });
    const f = $("form input", tr); if (f) f.focus();
  });
}

// ---------------------------------------------------------------- AI dostop (MCP): keys for AI agents
const MCPA = { newKey: null };
async function mcpLoad() {
  const nav = App.nav;
  const [st, users] = await Promise.all([App.api("GET", "/api/mcp"), App.api("GET", "/api/users")]);
  const el = $("#adm_mcp");
  if (nav !== App.nav || !el) return;
  const nk = MCPA.newKey;
  const bridge = `{"mcpServers": {"kosovnice": {
    "command": "py",
    "args": ["C:\\\\Kosovnice\\\\tools\\\\mcp_bridge.py", "${st.url}"],
    "env": {"KOSOVNICE_KEY": "${nk ? nk.token : "kos_…"}"}}}}`;
  el.innerHTML = `
    <h2>AI dostop (MCP)</h2>
    <p class="admhelp" style="margin-top:0">AI pomočnik (npr. Claude Desktop ali lokalni model) se poveže na Kosovnice in <b>bere</b>:
      išče artikle in naročila, odpre kosovnico, sešteje porabo materiala, pove, kaj je treba preveriti, in kako bi
      se prepoznal material; vidi profile podjetij, datoteke in risbe naročila ter prebere risbo ali seznam tako kot uvoz
      (predlaga vrstice kosovnice – shrani se nič). Ničesar ne spreminja. Dela kot uporabnik, ki mu daš ključ; vsak klic se zapiše v dnevnik strežnika.</p>
    <div class="admin-inl" style="gap:12px;margin:10px 0 6px">
      <label class="chk"><input type="checkbox" id="mcp_on" ${st.enabled ? "checked" : ""}> <b>MCP vklopljen</b></label>
      <span class="muted small">Naslov: <code>${esc(st.url)}</code></span>
    </div>
    <div class="admin-inl" style="gap:12px;margin:0 0 14px">
      <label class="chk"><input type="checkbox" id="mcp_print" ${st.print ? "checked" : ""}> <b>AI sme tiskati risbe naročil</b></label>
      <span class="muted small">na tiskalnike strežnika (Nastavitve → Tiskanje → Tiskalniki); AI najprej pove, kaj bi natisnil, in vpraša.
        Vsak tisk se zapiše v zgodovino naročila.</span>
    </div>
    ${nk ? `<div class="mcpnew" role="status">
      <p><b>Nov ključ »${esc(nk.name)}«</b> – kopiraj ga zdaj, pozneje ga ne bo več mogoče videti.</p>
      <div class="admin-inl"><input class="f mono" id="mcp_key" readonly value="${esc(nk.token)}" style="width:520px;max-width:100%">
        <button class="btn sm primary" id="mcp_copy">Kopiraj</button><button class="btn sm" id="mcp_hide">Skrij</button></div>
      <details style="margin-top:10px"><summary>Kako ga uporabim</summary>
        <p class="admhelp"><b>Claude Desktop</b> (Settings → Developer → Edit Config) – most <code>tools\\mcp_bridge.py</code> iz mape Kosovnic,
          potreben je Python:</p><pre class="mcppre">${esc(bridge)}</pre>
        <p class="admhelp"><b>Program, ki se poveže na naslov (HTTP)</b>: naslov <code>${esc(st.url)}</code> in glava
          <code>Authorization: Bearer ${esc(nk.token)}</code>.</p>
      </details></div>` : ""}
    <div class="admtable">${st.tokens.length ? `<table class="stab admt"><thead><tr><th>Ključ</th><th>Uporabnik</th><th>Ustvaril</th><th>Zadnja uporaba</th><th></th></tr></thead><tbody>
      ${st.tokens.map((t) => `<tr data-tid="${t.id}"><td><b>${esc(t.name)}</b> <span class="muted mono small">${esc(t.prefix)}…</span></td>
        <td>${t.user_name ? esc(t.user_name) : '<span class="muted">odstranjen</span>'}</td>
        <td class="d-c">${esc(t.created_by || "")} · ${esc(fmtWhen(t.created, false))}</td>
        <td class="d-c">${t.last_used ? esc(fmtWhen(t.last_used)) : '<span class="muted">nikoli</span>'}</td>
        <td><button class="btn sm danger" data-revoke>Prekliči</button></td></tr>`).join("")}</tbody></table>`
      : '<p class="muted small">Ni ključev.</p>'}</div>
    <form class="admadd" id="mcp_add" autocomplete="off">
      <h3>Nov ključ</h3>
      <input class="f" id="mcp_name" placeholder="Za kaj (npr. Claude – Miha)" maxlength="60" aria-label="Ime ključa">
      <select class="f" id="mcp_user" aria-label="Uporabnik">${users.map((u) => `<option value="${u.id}" ${u.id === (Auth.user || {}).id ? "selected" : ""}>${esc(u.name)}</option>`).join("")}</select>
      <button class="btn primary" type="submit">Ustvari ključ</button>
    </form>
    <p class="admhelp">Ključ je kot geslo: kdor ga ima, lahko bere vse podatke Kosovnic (in tiska, če je to dovoljeno). Daj ga samo za en program in ga
      prekliči, ko ga ne potrebuješ več. Če odstraniš uporabnika, se odstranijo tudi njegovi ključi. Spletni AI (npr. Claude)
      pošlje vprašanja in prebrane podatke ponudniku – preveri, kaj to pomeni za vaše podatke.</p>`;
  $("#mcp_on").onchange = async (e) => {
    try { await App.api("PUT", "/api/mcp", { enabled: e.target.checked }); toast(e.target.checked ? "MCP je vklopljen." : "MCP je izklopljen – AI se ne more povezati."); }
    finally { mcpLoad(); }
  };
  $("#mcp_print").onchange = async (e) => {
    try { await App.api("PUT", "/api/mcp", { print: e.target.checked }); toast(e.target.checked ? "AI sme tiskati risbe." : "AI ne sme več tiskati."); }
    finally { mcpLoad(); }
  };
  $("#mcp_add").onsubmit = async (e) => {
    e.preventDefault();
    const name = $("#mcp_name").value.trim() || "AI";
    const r = await App.api("POST", "/api/mcp/tokens", { name, user_id: Number($("#mcp_user").value) });
    MCPA.newKey = { name, token: r.token };
    mcpLoad();
  };
  if ($("#mcp_copy")) $("#mcp_copy").onclick = async () => {
    const k = $("#mcp_key");
    k.select();
    try { await navigator.clipboard.writeText(k.value); } catch { document.execCommand("copy"); }
    toast("Ključ je kopiran.");
  };
  if ($("#mcp_hide")) $("#mcp_hide").onclick = () => { MCPA.newKey = null; mcpLoad(); };
  $$("#adm_mcp tr[data-tid]").forEach((tr) => {
    const t = st.tokens.find((x) => x.id === Number(tr.dataset.tid));
    $("[data-revoke]", tr).onclick = async () => {
      if (!(await ask("Program, ki ga uporablja, se ne bo več mogel povezati.", { title: `Prekličem ključ »${t.name}«?`, ok: "Prekliči ključ", cancel: "Ne", danger: true }))) return;
      await App.api("DELETE", `/api/mcp/tokens/${t.id}`);
      toast(`Ključ »${t.name}« je preklican.`);
      mcpLoad();
    };
  });
}
