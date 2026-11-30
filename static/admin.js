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
    on("[data-clrpw]", "onclick", () => confirm(`Odstranim geslo uporabniku ${u.name}? Prijavi se lahko vsak, ki pozna ime.`) && patch(u, { clear_password: true }));
    on("[data-adm]", "onchange", (e) => patch(u, { is_admin: e.target.checked }).catch(() => admLoad()));
    on("[data-rename]", "onsubmit", (e) => { e.preventDefault(); const v = $("input", e.target).value.trim(); if (v && v !== u.name) patch(u, { name: v }); });
    on("[data-pw]", "onsubmit", (e) => { e.preventDefault(); const v = $("input", e.target).value; if (v) patch(u, { password: v }).then(() => toast(`Geslo za ${u.name} je nastavljeno.`)); });
    on("[data-del]", "onclick", async () => {
      if (!confirm(`Odstranim uporabnika ${u.name}? Odjavljen bo in se ne bo več mogel prijaviti. Artikli in naročila, ki jih je shranil, ostanejo.`)) return;
      await App.api("DELETE", `/api/users/${u.id}`);
      toast(`${u.name} je odstranjen.`);
      admLoad();
    });
    const f = $("form input", tr); if (f) f.focus();
  });
}
