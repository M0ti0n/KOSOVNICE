/* Kosovnice – shared helpers, router, calculation, autocomplete. No libraries, no internet. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const UNIT = { A: "kg/m", B: "kg/m²", C: "kg/kos" };
const QUNIT = { A: "m", B: "m²", C: "kos" };

function fmt(n, d = 2) {
  if (n === null || n === undefined || n === "" || isNaN(n)) return "";
  return Number(n).toLocaleString("sl-SI", { minimumFractionDigits: d, maximumFractionDigits: d });
}
function fmtIn(n) {
  if (n === null || n === undefined || n === "") return "";
  return String(Math.round(n * 10000) / 10000).replace(".", ",");
}
// "1 postavka", "2 postavki", "3 postavke", "5 postavk": Slovenian has four forms after a number
const SL_FORMS = {
  postavk: ["postavka", "postavki", "postavke", "postavk"], listov: ["list", "lista", "listi", "listov"], besed: ["beseda", "besedi", "besede", "besed"], artiklov: ["artikel", "artikla", "artikli", "artiklov"],
  vrstic: ["vrstica", "vrstici", "vrstice", "vrstic"], risb: ["risba", "risbi", "risbe", "risb"],
  naročil: ["naročilo", "naročili", "naročila", "naročil"], materialov: ["material", "materiala", "materiali", "materialov"],
  datotek: ["datoteka", "datoteki", "datoteke", "datotek"], pozicij: ["pozicija", "poziciji", "pozicije", "pozicij"],
  kosovnic: ["kosovnica", "kosovnici", "kosovnice", "kosovnic"], sklopov: ["sklop", "sklopa", "sklopi", "sklopov"],
};
function nn(n, word, shown) {
  const f = SL_FORMS[word], k = Math.abs(Math.round(Number(n) || 0)) % 100;
  return `${shown ?? n} ${f ? f[k === 1 ? 0 : k === 2 ? 1 : k === 3 || k === 4 ? 2 : 3] : word}`;
}
function num(v) {
  if (v === null || v === undefined) return null;
  let s = String(v).trim().replace(/[\s\u00a0\u202f']/g, "");
  if (s === "") return null;
  s = s.replace(/^[x×]/i, "").replace(/(mm|kos\.?|kom\.?|pcs\.?|x|×)$/i, "");   // '1250 mm', '2 kos', '4x'
  // "1.250,5" (Slovene) and "1,250.5" (English): the last separator is the decimal one
  if (s.includes(",") && s.includes(".")) s = s.lastIndexOf(",") > s.lastIndexOf(".") ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
  else if (/^-?[1-9]\d{0,2}(\.\d{3})+$/.test(s)) s = s.replace(/\./g, "");   // "1.250" = 1250 (Slovene thousands)
  else s = s.replace(",", ".");
  if (!/^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(s)) return null;   // Number() would take "0x10", "Infinity", "1e999"
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}
// "2026-11-29T20:13:05" → "29. 11. 2026 20:13" (date only with time=false)
function fmtWhen(iso, time = true) {
  const m = String(iso || "").match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/);
  if (!m) return "";
  return `${+m[3]}. ${+m[2]}. ${m[1]}` + (time && m[4] ? ` ${m[4]}:${m[5]}` : "");
}
// who made and who last saved an artikel / order (fields created_by, created, author, updated)
// an order is named by its order number; an offer (PONUDBA – no order number yet) by its offer number
const narNo = (n) => String((n && (String(n.number || "").trim() || n.offer_no)) || "").trim();
const isOffer = (n) => !!(n && String(n.offer_no || "").trim() && !String(n.number || "").trim());
function whoInfo(o, long = false) {
  if (!o || !(o.created_by || o.author)) return "";
  const made = o.created_by || o.author, ed = o.author || made;
  const same = made === ed && (!o.updated || !o.created || o.updated === o.created);
  const t = `Ustvaril: ${made}${o.created ? ", " + fmtWhen(o.created) : ""}` + (same ? "" : ` · zadnji uredil: ${ed}${o.updated ? ", " + fmtWhen(o.updated) : ""}`);
  const html = same
    ? `<span class="wi">ustvaril <b>${esc(made)}</b>${o.created ? " · " + esc(fmtWhen(o.created, long)) : ""}</span>`
    : `<span class="wi">ustvaril <b>${esc(made)}</b>${o.created ? " · " + esc(fmtWhen(o.created, false)) : ""}</span><span class="wi">uredil <b>${esc(ed)}</b>${o.updated ? " · " + esc(fmtWhen(o.updated, long)) : ""}</span>`;
  return `<span class="who" title="${esc(t)}">${html}</span>`;
}
function lsGet(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch { return d; } }
function lsSet(k, v) { try { localStorage.setItem(k, v); } catch { /* ignore */ } }

// ---------------------------------------------------------------- row clipboard
// "Kopiraj" in one artikel (or order) and "Prilepi" in another: the rows wait in the browser's storage, so
// they can be pasted in another tab of Kosovnice too (also in another browser window on the same PC)
const RowClip = {
  put(kind, from, rows) {
    lsSet("kos_clip", JSON.stringify({ kind, from, rows, at: Date.now() }));
    RowClip.changed();
  },
  get(kind) {
    try {
      const c = JSON.parse(lsGet("kos_clip", "null"));
      return c && c.kind === kind && Array.isArray(c.rows) && c.rows.length ? c : null;
    } catch { return null; }
  },
  // the pasted rows get the next free positions after what is there; "2a"/"2b" stay a pair (→ "16a"/"16b")
  renumber(rows, existing) {
    let next = Math.max(0, ...existing.map((p) => parseInt(p, 10)).filter((x) => !isNaN(x))) + 1;
    const map = new Map();
    rows.forEach((r) => {
      const m = String(r.pos || "").trim().match(/^(\d+)(.*)$/);
      const base = m ? m[1] : "#" + Math.random(), rest = m ? m[2] : "";
      if (!map.has(base)) map.set(base, next++);
      r.pos = map.get(base) + rest;
    });
    return rows;
  },
  changed() {
    if (typeof selChanged === "function" && $("#grid")) selChanged();
    if (typeof Nar !== "undefined" && $("#ngrid")) Nar.selChanged();
  },
};
window.addEventListener("storage", (e) => { if (e.key === "kos_clip") RowClip.changed(); });

// a row's place in a list moves from one index to another: either the whole row with its position number
// (posLocked false) or only its content, while the numbers 1, 2, 3 … stay where they are (posLocked true)
// lines: the list (changed in place) · from: indexes of the rows that move (in order) · to: index to put them before
function moveRows(lines, from, to, posLocked, keepLast) {
  const end = keepLast ? lines.length - 1 : lines.length;   // the empty row at the bottom stays at the bottom
  const pos = lines.slice(0, end).map((l) => l.pos);
  const moving = from.map((i) => lines[i]);
  const before = from.filter((i) => i < to).length;
  for (let k = from.length - 1; k >= 0; k--) lines.splice(from[k], 1);
  const at = Math.max(0, Math.min(to - before, end - from.length));
  lines.splice(at, 0, ...moving);
  if (posLocked) pos.forEach((p, k) => (lines[k].pos = p));
  return at;
}
// lock at POZ.: the artikel grid and the order grid each remember their own
const posLocked = (key = "kos_poslock") => lsGet(key, "0") === "1";
const LOCK_SVG = (on) => `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><rect x="4.5" y="11" width="15" height="10" rx="2"/><path d="${on ? "M8 11V7a4 4 0 0 1 8 0v4" : "M8 11V7a4 4 0 0 1 7.5-1.9"}"/></svg>`;
// the drag handle: an open hand with an up/down arrow
const GRIP_SVG = '<svg width="20" height="15" viewBox="0 0 32 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 3v18M1 6l3-3 3 3M1 18l3 3 3-3"/><g transform="translate(8 0)"><path d="M18 11V6a2 2 0 0 0-4 0"/><path d="M14 10V4a2 2 0 0 0-4 0v2"/><path d="M10 10.5V6a2 2 0 0 0-4 0v8"/><path d="M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15"/></g></svg>';
const POSLOCK_TITLE = (on) => on
  ? "Pozicije zaklenjene: z ročko premikaš vsebino vrstic, številke 1, 2, 3 … ostanejo na mestu (preštevilčenje). Klik = odkleni."
  : "Pozicije odklenjene: z ročko premikaš celo vrstico skupaj s številko pozicije. Klik = zakleni številke na mestu.";

// dragging rows by the hand handle ([data-drag] in a row tr[data-i]); a line shows where the rows will go
// o.from(i): row indexes that move when row i's handle is dragged · o.drop(from, i, below): dropped above/below row i
function bindRowDrag(tb, o) {
  let from = null;
  const clear = () => $$("tr.drop-above, tr.drop-below", tb).forEach((t) => t.classList.remove("drop-above", "drop-below"));
  $$("[data-drag]", tb).forEach((g) => {
    g.ondragstart = (e) => {
      from = o.from(Number(g.dataset.drag));
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", "kos-row");
      const tr = g.closest("tr");
      if (e.dataTransfer.setDragImage) e.dataTransfer.setDragImage(tr, 20, 14);
      tr.classList.add("dragging");
    };
    g.ondragend = () => { clear(); $$("tr.dragging", tb).forEach((t) => t.classList.remove("dragging")); from = null; };
  });
  const target = (e) => {
    const tr = e.target.closest && e.target.closest("tr[data-i]");
    if (!tr) return null;
    const r = tr.getBoundingClientRect();
    return { tr, i: Number(tr.dataset.i), below: e.clientY > r.top + r.height / 2 };
  };
  tb.ondragover = (e) => {
    if (!from) return;
    const t = target(e);
    if (!t) return;
    e.preventDefault();
    clear();
    t.tr.classList.add(t.below ? "drop-below" : "drop-above");
  };
  tb.ondragleave = (e) => { if (!tb.contains(e.relatedTarget)) clear(); };
  tb.ondrop = (e) => {
    if (!from) return;
    e.preventDefault();
    const t = target(e), f = from;
    clear();
    from = null;
    if (t) o.drop(f, t.i, t.below);
  };
}
// ------------------------------------------------------------ personal preferences (this computer only)
const PREFS = {
  get() {
    return { theme: lsGet("kos_theme", "light"), density: lsGet("kos_density", "normal"), fs: lsGet("kos_fs", "normal"),
      ident: lsGet("kos_ident", "1"), start: lsGet("kos_start", "domov") === "materiali" ? "materiali" : "domov" };   // old "artikel"/"narocilo" = home
  },
  set(k, v) { lsSet({ theme: "kos_theme", density: "kos_density", fs: "kos_fs", ident: "kos_ident", start: "kos_start" }[k], v); PREFS.apply(); },
  apply() {
    const p = PREFS.get(), d = document.documentElement;
    const dark = p.theme === "dark" || (p.theme === "auto" && window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches);
    d.dataset.theme = dark ? "dark" : "light";
    d.dataset.density = p.density;
    d.dataset.fs = p.fs;
  },
};
PREFS.apply();
try { matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { PREFS.apply(); }); } catch { /* old browser */ }
// columns of the "Poraba materiala" table (screen and print) – Nastavitve → Osebno
const PCOLS = [["mat", "Mat."], ["ident", "IDENT"], ["net", "Neto kg"], ["gross", "Bruto kg"], ["qty", "Za nabavo (m / m² / kos)"], ["buy", "Kupiti (cele palice / table)"], ["stock", "Zaloga (SAOP)"]];
const pcols = () => new Set(lsGet("kos_pcols", "mat,ident,net,gross,qty,buy,stock").split(",").filter(Boolean));
// Zaloga column: stock from the SAOP file in the material's unit; red when it is less than needed
const stockCell = (m, st) => {
  if (m.stock == null) return `<span class="muted" title="${st ? "material nima IDENT" : "Zaloga SAOP: branje datoteke ni vklopljeno (Nastavitve → Zaloga SAOP)"}">—</span>`;
  const u = m.unit === "m²" ? "m²" : m.unit, d = m.unit === "kos" ? 0 : m.unit === "m²" ? 3 : 2;
  const have = st && st.subtract_other && m.stock_free != null ? m.stock_free : m.stock;
  const short = have + 1e-9 < (m.gross_qty || 0);
  const tip = [m.stock_note, m.stock_raw && `v datoteki: ${m.stock_raw}`, st && st.subtract_other && m.stock_reserved
    ? `zaloga ${fmt(m.stock, d)} ${u} − ${fmt(m.stock_reserved, d)} ${u} za naročila ${(m.stock_reserved_by || []).join(", ")}` : "",
    short ? `manjka ${fmt((m.gross_qty || 0) - have, d)} ${u}` : ""].filter(Boolean).join(" · ");
  return `<span class="${short ? "stock-short" : "stock-ok"}" title="${esc(tip)}">${fmt(have, d)} ${u}</span>`;
};
const isDark = () => document.documentElement.dataset.theme === "dark";

// material colour chips: pale background + dark text (light theme), dark background + light text (dark theme)
function mix(hex, to, a) {
  const h = (hex || "").replace("#", "");
  if (h.length !== 6) return "";
  const c = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)).map((v, k) => Math.round(v + (to[k] - v) * a));
  return `rgb(${c.join(",")})`;
}
function tint(hex, a = 0.85) { return isDark() ? mix(hex, [27, 34, 42], 0.62) : mix(hex, [255, 255, 255], a); }
function shade(hex, a = 0.45) { return isDark() ? mix(hex, [255, 255, 255], 0.55) : mix(hex, [0, 0, 0], a); }
function matChip(text, color) {
  if (!text) return "";
  const st = color ? `background:${tint(color)};color:${shade(color)}` : "";
  return `<span class="matchip" style="${st}">${esc(text)}</span>`;
}

// ------------------------------------------------------------ API
const App = {
  routes: [],
  leaveGuard: null,
  meta: null,
  user() { return Auth.required ? (Auth.user && Auth.user.name) || "" : lsGet("kos_user", ""); },
  async api(method, url, body, opts = {}) {
    const headers = { "X-User": encodeURIComponent(App.user()), "X-Kos-Browser": Diag.browserId };
    if (App.adminPw) headers["X-Admin"] = encodeURIComponent(App.adminPw);
    if (opts.unlock) headers["X-Unlock"] = "1";
    let payload = body;
    if (body === null) body = undefined;
    if (body !== undefined && !(body instanceof Blob) && !(body instanceof ArrayBuffer)) {
      headers["Content-Type"] = "application/json";
      payload = JSON.stringify(body);
    }
    let r;
    try { r = await fetch(url, { method, headers, body: payload }); }
    catch (e) {
      const msg = "Strežnik ni dosegljiv. Preveri povezavo in poskusi znova.";
      if (!opts.quiet) toast(msg, true);
      throw Object.assign(new Error(msg), { status: 0 });
    }
    const ct = r.headers.get("Content-Type") || "";
    const data = ct.includes("json") ? await r.json() : await r.blob();
    if (!r.ok && r.status === 401 && data && data.need_signin && !opts.retried) {
      // the sign-in ended (expired, or the admin changed this user): sign in again, then carry on
      await Auth.signIn(data.error);
      return App.api(method, url, body, { ...opts, retried: true });
    }
    if (!r.ok && r.status === 403 && data && data.need_password && !opts.retried) {
      const pw = await askPassword(data.error);
      if (pw !== null) { App.adminPw = pw; return App.api(method, url, body, { ...opts, retried: true }); }
    }
    if (!r.ok) {
      const msg = (data && data.error) || `Napaka ${r.status}`;
      if (r.status >= 500) Diag.log("error", `${method} ${url.split("?")[0]}: ${msg}`);
      if (!opts.quiet) toast(msg, true);
      throw Object.assign(new Error(msg), { status: r.status });
    }
    return data;
  },
  route(pattern, fn) { App.routes.push([pattern, fn]); },
  go(hash) { location.hash = hash; },
  company: null,
  adminPw: "",
  async refreshMeta() {
    [App.meta, App.company] = await Promise.all([App.api("GET", "/api/meta"), App.api("GET", "/api/company")]);
    return App.meta;
  },
  groupOf(name) {
    const n = String(name || "").toUpperCase().replace(/\s+/g, " ").trim();
    let best = null;
    for (const g of (App.meta && App.meta.groups) || []) {
      const s = (g.suffix || "").toUpperCase();
      if (!s) continue;
      const hit = s.startsWith("-") ? (n.endsWith(s) || n.endsWith(" " + s.slice(1))) : (n.endsWith(" " + s) || n.endsWith("-" + s));
      if (hit && (!best || s.length > best.suffix.length)) best = g;
    }
    return best || ((App.meta && App.meta.groups) || []).find((g) => g.is_default) || null;
  },
  async start() {
    await Auth.init();
    Diag.start();
    $("#btnUser").onclick = () => (Auth.required ? Auth.menu() : (location.hash = "#/nastavitve"));
    renderUser();
    if (!Auth.required && !App.user()) setTimeout(() => { const u = prompt("Dobrodošel! Vpiši svoje ime:"); if (u) { lsSet("kos_user", u.trim()); renderUser(); } }, 300);
    window.addEventListener("hashchange", onHash);
    window.addEventListener("beforeunload", (e) => {
      if ((App.leaveGuard && !App.leaveGuard(true)) || Docs.anyDirty()) { e.preventDefault(); e.returnValue = ""; }
    });
    Docs.load();
    const nav = $("#doctabs");
    nav.addEventListener("wheel", (e) => { if (nav.scrollWidth > nav.clientWidth && Math.abs(e.deltaY) > Math.abs(e.deltaX)) { e.preventDefault(); nav.scrollLeft += e.deltaY; } }, { passive: false });
    nav.addEventListener("scroll", () => Docs.overflow());
    window.addEventListener("resize", () => { const on = $("#doctabs a.on"); if (on) on.scrollIntoView({ block: "nearest", inline: "nearest" }); Docs.overflow(); });
    document.addEventListener("click", (e) => { const l = $("#docmore_l"); if (l && !l.hidden && !e.target.closest("#docmore")) l.hidden = true; });
    App.refreshMeta().then(dispatch);
  },
};
let lastHash = location.hash;
function onHash() {
  if (App.leaveGuard && !App.leaveGuard()) { history.replaceState(null, "", lastHash); return; }
  lastHash = location.hash;
  Diag.log("nav", location.hash || "#/");
  dispatch();
}
async function dispatch() {
  App.leaveGuard = null;
  App.nav = (App.nav || 0) + 1;          // routes that load data check this after every await
  hideAC();
  Docs.stashActive();                     // the open artikel/order keeps its unsaved state in its tab
  const h = location.hash.replace(/^#/, "") || "/" + PREFS.get().start;
  if (h === "/" || h === "/artikel" || h === "/narocilo") { setHashSilently("#/domov"); return dispatch(); }   // the old start pages are the home screen now
  const top = h.split("/")[1];
  const isDoc = /^\/(artikel|narocilo)\/./.test(h);
  $$(".maintabs a").forEach((a) => a.classList.toggle("on", a.dataset.tab === top && !isDoc));
  const bb = $("#brandBtn"); if (bb) bb.classList.toggle("on", top === "materiali" || top === "nastavitve" || top === "iskanje");   // pages of the KOSOVNICE menu
  Docs.render();
  const g = $("#btnGear"); if (g) g.classList.toggle("on", top === "nastavitve");
  document.body.classList.toggle("printmode", top === "tisk");
  for (const [rx, fn] of App.routes) {
    const m = h.match(rx);
    if (m) {
      window.scrollTo(0, 0);
      try { return await fn(...m.slice(1)); }
      catch (e) {
        // a page that could not load (deleted artikel, server down …) shows a message instead of staying blank
        const v = $("#view");
        if (v) v.innerHTML = `<div class="empty-r"><b>Strani ni mogoče odpreti</b>${esc(e.message || String(e))} · <a href="#/domov">Nazaj</a></div>`;
        return;
      }
    }
  }
  location.hash = "#/domov";
}
// ------------------------------------------------------------ home: new / existing artikel and order on one page
App.route(/^\/domov$/, async () => {
  $("#view").innerHTML = `<div class="home">
    <div class="homecol" id="home_a"></div>
    <div class="homecol" id="home_n"></div>
  </div>`;
  homeArtikel($("#home_a"));
  homeNarocilo($("#home_n"));
  $("#as_q").focus();
});
function setHashSilently(h) { history.replaceState(null, "", h); lastHash = location.hash; }

function renderUser() {
  const b = $("#btnUser");
  b.textContent = App.user() || (Auth.required ? "Prijava" : "Vpiši ime");
  b.title = Auth.required ? "Prijavljen uporabnik – geslo, odjava" : "Tvoje ime in nastavitve";
  b.classList.toggle("isadmin", !!(Auth.user && Auth.user.is_admin));
}

// ------------------------------------------------------------ sign-in (users are added in KOSOVNICE → Administracija)
const Auth = {
  required: false, user: null, defaultAdmin: false,
  async init() {
    let st;
    try { st = await (await fetch("/api/auth/state", { headers: { "X-User": "" } })).json(); } catch { st = { required: false }; }
    Auth.required = !!st.required; Auth.user = st.user || null; Auth.defaultAdmin = !!st.default_admin;
    if (Auth.required && !Auth.user) await Auth.signIn();
  },
  isAdmin() { return !Auth.required || !!(Auth.user && Auth.user.is_admin); },
  // full-screen sign-in; resolves once signed in
  signIn(reason) {
    // several requests can hit an ended session at once (home screen: artikli + orders): one sign-in for all
    if (Auth.pending) return Auth.pending;
    Auth.pending = new Promise((resolve) => {
      let el = $("#signin");
      if (!el) { el = document.createElement("div"); el.id = "signin"; document.body.appendChild(el); }
      el.innerHTML = `<form class="si-card" autocomplete="on">
        <div class="si-brand"><img class="brand-ic" src="/static/icon.svg" width="34" height="34" alt="" aria-hidden="true">KOSOVNICE</div>
        <h1>Prijava</h1>
        ${reason && Auth.user ? `<p class="si-note">${esc(reason)}</p>` : ""}
        <label class="fl">Ime<input class="f" id="si_name" name="username" autocomplete="username" value="${esc((Auth.user && Auth.user.name) || lsGet("kos_last_user", ""))}" required></label>
        <label class="fl">Geslo<input class="f" id="si_pw" name="password" type="password" autocomplete="current-password" placeholder="(prazno, če ga nimaš)"></label>
        <div class="si-err" id="si_err" role="alert"></div>
        <button class="btn primary si-go" type="submit">Prijava</button>
        ${Auth.defaultAdmin ? `<p class="si-hint">Prva prijava: ime <b>Admin</b>, brez gesla. Nato v <b>KOSOVNICE → Administracija</b>
          dodaj uporabnike in Adminu nastavi geslo.</p>` : `<p class="si-hint">Uporabnike doda skrbnik v KOSOVNICE → Administracija.</p>`}
      </form>`;
      el.hidden = false;
      const name = $("#si_name", el), pw = $("#si_pw", el);
      (name.value ? pw : name).focus();
      $("form", el).onsubmit = async (e) => {
        e.preventDefault();
        $("#si_err", el).textContent = "";
        const go = $(".si-go", el);
        go.disabled = true;
        let r, d;
        try {
          r = await fetch("/api/auth/signin", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name: name.value.trim(), password: pw.value }) });
          d = await r.json().catch(() => ({}));
        } catch {
          $("#si_err", el).textContent = "Strežnik se ne odziva – preveri, ali Kosovnice tečejo, in poskusi znova.";
          return;
        } finally { go.disabled = false; }
        if (!r.ok) { $("#si_err", el).textContent = d.error || "Prijava ni uspela."; pw.select(); return; }
        Auth.user = d; Auth.defaultAdmin = Auth.defaultAdmin && !(d.name === "Admin" && d.has_password);
        lsSet("kos_last_user", d.name);
        el.hidden = true; el.innerHTML = "";
        if (typeof renderUser === "function" && $("#btnUser")) renderUser();
        Auth.pending = null;
        resolve(d);
      };
    });
    return Auth.pending;
  },
  async signOut() {
    if (Docs.anyDirty() && !(await ask("Nekateri zavihki imajo neshranjene spremembe – ob odjavi se izgubijo.", { title: "Se vseeno odjavim?", ok: "Odjava", danger: true }))) return;
    await fetch("/api/auth/signout", { method: "POST" });
    location.hash = "#/domov";
    location.reload();
  },
  menu() {
    const u = Auth.user || {};
    modal(`<h2>${esc(u.name || "")}${u.is_admin ? ' <span class="badge navy">skrbnik</span>' : ""}</h2>
      <p class="small muted" style="margin-top:0">${u.has_password ? "Imaš geslo." : "Nimaš gesla – kdorkoli pozna tvoje ime, se lahko prijavi kot ti."}</p>
      <div class="form2">
        ${u.has_password ? '<label class="fl lc w2">Trenutno geslo<input class="f" type="password" id="pw_cur" autocomplete="current-password"></label>' : ""}
        <label class="fl lc">Novo geslo<input class="f" type="password" id="pw_new" autocomplete="new-password"></label>
        <label class="fl lc">Ponovi novo geslo<input class="f" type="password" id="pw_new2" autocomplete="new-password"></label>
      </div>
      <div class="mactions"><button class="btn" id="pw_out">Odjava</button><span style="flex:1"></span>
        ${u.has_password ? '<button class="btn" id="pw_rm" title="Brez gesla">Odstrani geslo</button>' : ""}
        <button class="btn" data-close>Zapri</button><button class="btn primary" id="pw_ok">Shrani geslo</button></div>`,
    (box, close) => {
      const send = async (password) => {
        const r = await App.api("POST", "/api/auth/password", { current: ($("#pw_cur", box) || {}).value || "", password });
        Auth.user = r; renderUser(); close(); toast(password ? "Geslo je shranjeno." : "Geslo je odstranjeno.");
      };
      $("#pw_ok", box).onclick = () => {
        const a = $("#pw_new", box).value, b = $("#pw_new2", box).value;
        if (!a) return toast("Vpiši novo geslo.", true);
        if (a !== b) return toast("Gesli se ne ujemata.", true);
        send(a);
      };
      if ($("#pw_rm", box)) $("#pw_rm", box).onclick = async () => (await ask("Prijavil se bo lahko vsak, ki pozna tvoje ime.", { title: "Odstranim tvoje geslo?", ok: "Odstrani geslo", danger: true })) && send("");
      $("#pw_out", box).onclick = () => { close(); Auth.signOut(); };
    });
  },
};
function userMenu() {
  modal(`<h2>Uporabnik in nastavitve</h2>
    <div class="form2">
      <label class="fl lc w2">Tvoje ime (shrani se ob spremembah)<input class="f" id="u_name" value="${esc(App.user())}"></label>
      <label class="fl lc w2">Najvišji IDENT, ki je že v SAOP (predlogi gredo od tu naprej)<input class="f mono" id="u_floor" value="${esc((App.meta && App.meta.ident_floor) || "")}" placeholder="npr. 04500"></label>
      <div class="w2 small muted">Baza: ${esc(dbName(App.meta && App.meta.dialect))}${((App.meta && App.meta.dialect) || "sqlite") === "sqlite" ? ' · <a href="/api/backup">prenesi varnostno kopijo</a>' : ""}</div>
    </div>
    <div class="mactions"><button class="btn" data-close>Prekliči</button><button class="btn primary" id="u_ok">Shrani</button></div>`,
  (box, close) => {
    $("#u_ok", box).onclick = async () => {
      lsSet("kos_user", $("#u_name", box).value.trim());
      renderUser();
      await App.api("PUT", "/api/settings", { ident_floor: $("#u_floor", box).value });
      await App.refreshMeta();
      close();
      toast("Shranjeno.");
    };
  });
}

let toastT;
function toast(msg, err = false, ms = 0) {
  if (err && typeof Diag !== "undefined") Diag.log("msg", msg);    // what the user was told went wrong
  const t = $("#toast");
  t.textContent = msg;
  t.className = "on" + (err ? " err" : "");
  clearTimeout(toastT);
  toastT = setTimeout(() => (t.className = ""), ms || (err ? 6000 : 2400));
}

// A question in the app's own dialog, above everything (also above an open modal). The browser's confirm() looks
// like a message from the browser itself – people take it for "leave this page?". Resolves true / false;
// Esc, a click outside and Prekliči = false. o: { title, ok, cancel, danger }
// ROK DOBAVE: "2026-12-31" → "31. 12. 2026"; late = the date has passed
// the page fills the window exactly (no needless page scroll bar): CSS uses the real top-bar height
(function trackTopbar() {
  const set = () => { const t = document.querySelector(".topbar"); if (t) document.documentElement.style.setProperty("--tb", t.offsetHeight + "px"); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", set); else set();
  window.addEventListener("resize", set);
  try { new ResizeObserver(set).observe(document.querySelector(".topbar") || document.documentElement); } catch { /* old browser */ }
})();

// database kind for »O programu« and the menus; only the SQLite file can be downloaded from the app
function dbName(d) { return { mssql: "SQL Server", pg: "PostgreSQL" }[d] || "SQLite datoteka"; }

function fmtDue(d) { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(d || ""); return m ? `${+m[3]}. ${+m[2]}. ${m[1]}` : ""; }
function dueLate(n) { const t = new Date(); const today = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`; return !!(n && n.due_date && n.due_date < today); }

function ask(text, o = {}) {
  return new Promise((resolve) => {
    const prev = document.activeElement, el = document.createElement("div");
    el.className = "askbox";
    el.innerHTML = `<div class="askbox-in" role="alertdialog" aria-modal="true" aria-labelledby="ask_t" aria-describedby="ask_x">
      <h2 id="ask_t">${o.danger ? '<span class="ask-ic" aria-hidden="true">!</span>' : ""}${esc(o.title || "Potrdi")}</h2>
      <div id="ask_x" class="ask-x">${String(text).split("\n\n").map((p) => `<p>${esc(p).replace(/\n/g, "<br>")}</p>`).join("")}</div>
      <div class="ask-b"><button type="button" class="btn" data-no>${esc(o.cancel || "Prekliči")}</button>
        ${o.alt ? `<button type="button" class="btn" data-alt>${esc(o.alt)}</button>` : ""}
        <button type="button" class="btn ${o.danger ? "danger-solid" : "primary"}" data-yes>${esc(o.ok || "V redu")}</button></div></div>`;
    document.body.appendChild(el);
    const done = (v) => {
      document.removeEventListener("keydown", key, true);
      el.remove();
      if (prev && prev.isConnected && prev.focus) prev.focus({ preventScroll: true });
      resolve(v);
    };
    const key = (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(false); }
      else if (e.key === "Tab") {   // keep the focus inside the question
        const b = $$("button", el), i = b.indexOf(document.activeElement);
        e.preventDefault();
        b[(i + (e.shiftKey ? -1 : 1) + b.length) % b.length].focus();
      }
    };
    document.addEventListener("keydown", key, true);
    $("[data-yes]", el).onclick = () => done(true);
    $("[data-no]", el).onclick = () => done(false);
    if (o.alt) $("[data-alt]", el).onclick = () => done("alt");   // a third answer (resolves "alt")
    el.onmousedown = (e) => { if (e.target === el) done(false); };
    $(o.danger ? "[data-no]" : "[data-yes]", el).focus();   // Enter on a delete question = Prekliči (the safe answer)
  });
}

function modal(html, onMount) {
  const m = $("#modal");
  $(".modal-box", m).innerHTML = html;
  m.hidden = false;
  const close = () => { m.hidden = true; document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onKey);
  m.onmousedown = (e) => { if (e.target === m) close(); };
  $$("[data-close]", m).forEach((b) => (b.onclick = close));
  if (onMount) onMount($(".modal-box", m), close);
  const first = $("input:not([type=checkbox]),select,textarea", m);
  if (first) first.focus();
  return close;
}

function download(url) {
  const a = document.createElement("a");
  a.href = url;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

// ------------------------------------------------------------ calculation (same as kos/calc.py)
function evalFormula(text) {
  let s = String(text ?? "").trim();
  if (!s) return null;
  if (s[0] === "=") s = s.slice(1);
  const toks = [];
  const rx = /\s*(?:(\d+(?:[.,]\d+)?)|([+\-*/()xX×]))/y;
  let pos = 0;
  while (pos < s.length) {
    rx.lastIndex = pos;
    const m = rx.exec(s);
    if (!m) { if (!s.slice(pos).trim()) break; throw new Error("Neznan znak »" + s.slice(pos).trim()[0] + "«"); }
    if (m[1]) toks.push(["n", parseFloat(m[1].replace(",", "."))]);
    else toks.push(["o", "xX×".includes(m[2]) ? "*" : m[2]]);
    pos = rx.lastIndex;
  }
  toks.push(["end"]);
  let i = 0;
  const peek = () => toks[i], take = () => toks[i++];
  const is = (t, o) => t[0] === "o" && t[1] === o;
  function expr() { let v = term(); while (is(peek(), "+") || is(peek(), "-")) { const o = take()[1]; const r = term(); v = o === "+" ? v + r : v - r; } return v; }
  function term() { let v = factor(); while (is(peek(), "*") || is(peek(), "/")) { const o = take()[1]; const r = factor(); if (o === "/" && r === 0) throw new Error("Deljenje z 0"); v = o === "*" ? v * r : v / r; } return v; }
  function factor() {
    const t = take();
    if (is(t, "-")) return -factor();
    if (is(t, "+")) return factor();
    if (t[0] === "n") return t[1];
    if (is(t, "(")) { const v = expr(); if (!is(take(), ")")) throw new Error("Manjka zaklepaj »)«"); return v; }
    throw new Error("Nepopolna formula");
  }
  const v = expr();
  if (peek()[0] !== "end") throw new Error("Odvečen znak v formuli");
  return v;
}

function lineMass(ln, mult = 1) {
  if (ln.kind === "sub") {
    const c = ln.child || {};
    const q = (ln.qty || 0) * mult;
    return { net: q * (c.net || 0), gross: q * (c.gross || 0) };
  }
  const m = ln.material || { unit_mass: ln.unit_mass || 0, calc: ln.calc || "C", scrap: 0 };
  const q = (ln.qty || 0) * mult, um = m.unit_mass || 0, s = m.scrap || 0, corr = ln.corr || 0;
  let net, gross;
  if (m.calc === "A") { const L = ln.length || 0; net = q * um * (L - corr) / 1000; gross = q * um * L * (1 + s) / 1000; }
  else if (m.calc === "B") {
    const area = ln.d_out ? Math.PI / 4 * (ln.d_out ** 2 - (ln.d_in || 0) ** 2) : (ln.length || 0) * (ln.width || 0);
    net = q * um * (area - corr) / 1e6; gross = net * (1 + s);
    if (q) gross = wholeSheetGross(ln, m, gross / q, net / q).gross * q;
  } else { net = q * um; gross = net * (1 + s); }
  return { net, gross };
}
// same rule as kos/calc.py: woven mesh is bought in whole sheets (Nastavitve → Posebna pravila)
function wholeSheetRule(m) {
  const cat = String((m && m.category) || "").trim().toLowerCase();
  if (!cat || !m || m.calc !== "B") return null;
  const ws = App.company && App.company.rules && App.company.rules.whole_sheet;
  const rules = ws && ws.on ? ws.items || [] : [];
  return rules.find((r) => String(r.category || "").trim().toLowerCase() === cat && r.w > 0 && r.h > 0) || null;
}
function wholeSheetGross(ln, m, grossPiece, netPiece = 0) {
  const r = wholeSheetRule(m);
  if (!r) return { gross: grossPiece, on: false };
  const sheet = r.w * r.h, a = ln.d_out ? ln.d_out ** 2 : (ln.length || 0) * (ln.width || 0);
  if (a <= 0 || a > sheet) return { gross: grossPiece, on: false };
  const full = (m.unit_mass || 0) * sheet / 1e6;
  if (a > sheet * (r.over || 0) / 100 || grossPiece > full) { const g = Math.max(full, netPiece || 0); return { gross: g, on: Math.abs(g - grossPiece) > 1e-12 }; }
  return { gross: grossPiece, on: false };
}

// ------------------------------------------------------------ autocomplete
const AC = { input: null, items: [], sel: 0, seq: 0, opts: null, timer: null };
function hideAC() { const a = $("#ac"); if (a) a.hidden = true; AC.items = []; AC.input = null; }
// before rows are moved or redrawn: no list left open over the old row and no search still on its way
function acClose() { clearTimeout(AC.timer); AC.seq++; hideAC(); }
// before a grid is redrawn with its rows in a new order: let the cell being edited finish (its blur/change handlers
// still see the old row numbers), so nothing typed lands on the wrong row
function leaveCell(grid) {
  const a = document.activeElement;
  if (a && a.closest && a.closest(grid)) a.blur();
}
function acAttach(input, opts) {
  input.setAttribute("autocomplete", "off");
  input.addEventListener("input", () => { input.dataset.acTyped = "1"; acQuery(input, opts); });
  input.addEventListener("keydown", (e) => {
    // Tab before the list has come (pasted and Tab, a fast typist): go where Tab with the list open would go;
    // leaving the field then takes the typed text (blur below)
    if (e.key === "Tab" && !e.shiftKey && !e.altKey && !e.ctrlKey && AC.input !== input && input.dataset.acTyped && input.value.trim()
        && opts.onEarlyTab && opts.onEarlyTab(input)) { e.preventDefault(); e.stopImmediatePropagation(); return; }
    if ($("#ac").hidden || AC.input !== input) return;
    if (e.altKey) return;   // Alt+↑/↓ moves the row (the grid closes the list and keeps what was typed)
    if (e.key === "ArrowDown") { e.preventDefault(); e.stopImmediatePropagation(); acMove(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); e.stopImmediatePropagation(); acMove(-1); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); delete input.dataset.acTyped; hideAC(); opts.onCancel && opts.onCancel("esc"); }
    else if ((e.key === "Enter" || e.key === "Tab") && AC.items.length) { e.preventDefault(); e.stopImmediatePropagation(); acPick(AC.sel); }
  }, true);
  input.addEventListener("blur", () => setTimeout(() => {
    if (AC.picking) return;
    const typed = input.dataset.acTyped;
    delete input.dataset.acTyped;
    if (AC.input === input) { hideAC(); if (input.isConnected) opts.onCancel && opts.onCancel("blur"); }
    // left (Tab, a click) before the list came: the typed text is not dropped, it is handled as if left with the list open
    else if (typed && input.isConnected && opts.onCancel) { clearTimeout(AC.timer); AC.seq++; opts.onCancel("blur"); }
  }, 160));
}
function acQuery(input, opts, now = false) {
  clearTimeout(AC.timer);
  AC.timer = setTimeout(async () => {
    const q = input.value.trim();
    if (!q) { hideAC(); return; }
    const seq = ++AC.seq;
    const items = await opts.source(q);
    if (seq !== AC.seq || document.activeElement !== input) return;
    AC.input = input; AC.opts = opts; AC.items = items; AC.sel = 0;
    const box = $("#ac");
    let html = "", lastG = null;
    items.forEach((it, k) => {
      if (it.group && it.group !== lastG) { html += `<div class="grp">${esc(it.group)}</div>`; lastG = it.group; }
      html += it.add ? `<div class="add" data-k="${k}">${it.html}</div>` : `<div class="it" data-k="${k}">${it.html}</div>`;
    });
    if (!items.length) html = `<div class="add" style="cursor:default;color:var(--ink-3)">Ni zadetkov.</div>`;
    box.innerHTML = html;
    box.hidden = false;
    placeAC(input);
    $$("[data-k]", box).forEach((el) => {
      el.onmousedown = (e) => { e.preventDefault(); AC.picking = true; acPick(Number(el.dataset.k)); AC.picking = false; };
    });
    acMove(0);
  }, now ? 0 : 110);
}
function acMove(d) {
  if (!AC.items.length) return;
  AC.sel = Math.max(0, Math.min(AC.items.length - 1, AC.sel + d));
  $$("#ac [data-k]").forEach((el) => el.classList.toggle("sel", Number(el.dataset.k) === AC.sel));
  const s = $("#ac .sel");
  if (s) s.scrollIntoView({ block: "nearest" });
}
function acPick(k) {
  const it = AC.items[k], opts = AC.opts, input = AC.input;
  if (input) delete input.dataset.acTyped;
  hideAC();
  if (it && opts) opts.onPick(it, input);
}
// the list opens below the field, or above it when the field is near the bottom of the screen (last BOM rows)
function placeAC(input) {
  const box = $("#ac"), rc = input.getBoundingClientRect();
  box.style.maxHeight = "";
  const h = Math.min(box.scrollHeight, 380), below = window.innerHeight - rc.bottom - 8, above = rc.top - 8;
  box.style.left = Math.max(4, Math.min(rc.left, window.innerWidth - box.offsetWidth - 8)) + window.scrollX + "px";
  if (h > below && above > below) {
    const hh = Math.min(h, above);
    box.style.maxHeight = hh + "px";
    box.style.top = rc.top + window.scrollY - hh - 2 + "px";
  } else {
    if (h > below) box.style.maxHeight = Math.max(120, below) + "px";
    box.style.top = rc.bottom + window.scrollY + 2 + "px";
  }
}
window.addEventListener("scroll", (e) => { if (!$("#ac").hidden && AC.input && !(e.target && e.target.id === "ac")) placeAC(AC.input); }, true);
window.addEventListener("resize", () => { if (!$("#ac").hidden && AC.input) placeAC(AC.input); });

function materialItemHtml(m) {
  return `<span class="sw" style="background:${m.color || "transparent"}"></span>
    <span class="nm">${esc(m.name)}</span>${m.mat_short ? matChip(m.mat_short, m.color) : ""}
    <span class="meta">${m.alt ? `<span class="mono">${esc(m.alt)}</span> · ` : ""}${m.ident ? "IDENT " + esc(m.ident) : "brez IDENT"} · ${esc(m.category || "")}</span>
    <span class="um">${fmt(m.unit_mass, 3)} ${UNIT[m.calc]}</span>`;
}

// ------------------------------------------------------------ new / edit material dialog (used from grid and MATERIALI)
async function materialDialog(prefillName, onSaved) {
  const p = await App.api("GET", "/api/materials/propose?name=" + encodeURIComponent(prefillName || ""));
  modal(`<h2>Nov material</h2>
    <div class="form2">
      <label class="fl lc w2">Naziv *<input class="f mono" name="name" value="${esc(p.name)}"></label>
      <div class="w2 small" id="nm_info"></div>
      <label class="fl lc">IDENT (šifra v SAOP)<span style="display:flex;gap:6px"><input class="f mono" name="ident" style="flex:1" placeholder="lahko kasneje"><button class="btn sm" type="button" id="nm_sug">Predlagaj</button></span></label>
      <label class="fl lc">Mat. (za prikaz)<input class="f" name="mat_short" value="${esc(p.mat_short)}"></label>
      <label class="fl lc">Masa na enoto *<input class="f num" name="unit_mass" value="${fmtIn(p.unit_mass)}"></label>
      <label class="fl lc">Izračun<select class="f" name="calc">${["A", "B", "C"].map((c) => `<option value="${c}" ${p.calc === c ? "selected" : ""}>${c} — ${{ A: "po dolžini (kg/m)", B: "po površini (kg/m²)", C: "po kosu (kg/kos)" }[c]}</option>`).join("")}</select></label>
      <label class="fl lc">Izmet / škart [%]<input class="f num" name="scrap" value="${fmtIn(p.scrap * 100)}"></label>
      <label class="fl lc">Kategorija<input class="f" name="category" value="${esc(p.category)}" list="catlist"><datalist id="catlist">${((App.meta && App.meta.categories) || []).map((c) => `<option>${esc(c)}</option>`).join("")}</datalist></label>
      <label class="fl lc" style="flex-direction:row;align-items:center;gap:8px;grid-column:1/-1"><input type="checkbox" name="sap_pending" checked> še ni v SAOP (opomnik v Opozorilih, dokler ga ne ustvariš v SAOP)</label>
    </div>
    <div class="mactions"><button class="btn" data-close>Prekliči</button><button class="btn primary" id="nm_ok">Shrani material</button></div>`,
  (box, close) => {
    const f = (n) => $(`[name="${n}"]`, box);
    const info = async () => {
      const q = await App.api("GET", "/api/materials/propose?name=" + encodeURIComponent(f("name").value));
      const typed = f("name").value.trim().toUpperCase().replace(/\s+/g, " ");
      $("#nm_info", box).innerHTML = (q.name && q.name !== typed ? `naziv po naših pravilih: <a href="#" id="nm_use" class="mono"><b>${esc(q.name)}</b></a> (klikni za uporabo) · ` : "") + `${q.color ? `<span class="matchip" style="background:${tint(q.color)};color:${shade(q.color)}">${esc(q.group)}</span>` : `<span class="matchip">${esc(q.group || "")}</span>`}
        ${q.unit_mass ? ` · izračunana masa <b>${fmt(q.unit_mass, 3)} ${UNIT[q.calc]}</b>${q.exact ? "" : " (približno – preveri v tabeli dobavitelja)"}` : " · maso vpiši iz tabele dobavitelja"}
        ${q.exists.length ? ` · <span class="badge bad">naziv že obstaja (${q.exists.length}×)</span>` : ""}`;
      const u = $("#nm_use", box);
      if (u) u.onclick = (e) => { e.preventDefault(); f("name").value = q.name; f("name").dispatchEvent(new Event("input")); };
      return q;
    };
    // fields the user has typed into are theirs: a new proposal for the name fills only the untouched ones
    const touched = new Set();
    ["unit_mass", "calc", "category", "scrap", "mat_short"].forEach((n) => { f(n).addEventListener("input", () => touched.add(n)); f(n).addEventListener("change", () => touched.add(n)); });
    const put = (n, v) => { if (!touched.has(n)) f(n).value = v; };
    let t, seq = 0;
    const refill = async () => {
      const my = ++seq;
      const q = await info();
      if (my !== seq) return;              // an older answer arriving late
      if (q.unit_mass) put("unit_mass", fmtIn(q.unit_mass));
      put("calc", q.calc);
      put("category", q.category);
      put("scrap", fmtIn(q.scrap * 100));
      put("mat_short", q.mat_short);
    };
    f("name").addEventListener("input", () => { clearTimeout(t); t = setTimeout(refill, 250); });
    info();
    $("#nm_sug", box).onclick = async () => { f("ident").value = (await App.api("POST", "/api/materials/suggest-ident")).ident; f("sap_pending").checked = true; };
    $("#nm_ok", box).onclick = async () => {
      const body = { name: f("name").value, ident: f("ident").value, mat_short: f("mat_short").value, unit_mass: num(f("unit_mass").value),
        calc: f("calc").value, scrap: (num(f("scrap").value) || 0) / 100, category: f("category").value, sap_pending: f("sap_pending").checked ? 1 : 0 };
      const btn = $("#nm_ok", box);
      if (btn.disabled) return;
      btn.disabled = true;                 // a double click must not add the material twice
      let m;
      try { m = await App.api("POST", "/api/materials", body); } catch { btn.disabled = false; return; }
      close();
      toast("Material dodan: " + m.name);
      App.refreshMeta();
      onSaved && onSaved(m);
    };
  });
}

// generic dropdown (Uvoz ▾)
function closeDropdowns(except) { $$(".ddp").forEach((p) => { if (p !== except) p.hidden = true; }); }
document.addEventListener("mousedown", (e) => { if (!e.target.closest(".dd")) closeDropdowns(); });

// password for company settings (asked once, kept until the page is closed)
function askPassword(reason) {
  return new Promise((resolve) => {
    let done = false;
    const close = modal(`<h2>Geslo za skupne nastavitve</h2>
      <p class="small muted" style="margin-top:0">${esc(reason || "")}</p>
      <label class="fl lc">Geslo<input class="f" type="password" id="pw_in" autocomplete="current-password"></label>
      <div class="mactions"><button class="btn" data-close>Prekliči</button><button class="btn primary" id="pw_ok">Potrdi</button></div>`,
    (box, cl) => {
      const ok = () => { done = true; cl(); resolve($("#pw_in", box).value); };
      $("#pw_ok", box).onclick = ok;
      $("#pw_in", box).onkeydown = (e) => { if (e.key === "Enter") ok(); };
    });
    const m = $("#modal");
    const obs = new MutationObserver(() => { if (m.hidden) { obs.disconnect(); if (!done) resolve(null); } });
    obs.observe(m, { attributes: true, attributeFilter: ["hidden"] });
  });
}

// purchase rounding from company settings: whole bars / sheets
function purchaseRound(m) {
  const rules = (App.company && App.company.calc.rounding) || [];
  const r = rules.find((x) => x.category === m.category);
  if (!r) return "";
  if (r.kind === "bar" && m.calc === "A" && r.length > 0) {
    const n = Math.ceil((m.gross_qty - 1e-9) / r.length);
    return `${n} × ${fmtIn(r.length)} m`;
  }
  if (r.kind === "sheet" && m.calc === "B" && r.w > 0 && r.h > 0) {
    const area = (r.w * r.h) / 1e6, n = Math.ceil((m.gross_qty - 1e-9) / area);
    return `≈ ${n} × ${r.w}×${r.h}`;
  }
  return "";
}
const kgDec = () => (App.company ? App.company.calc.kg_dec : 2);

// personal export options (Nastavitve → Osebno → Izvoz), sent with every export
const EXPORT_DEFAULTS = { fmt: "xlsx", sheets: "kos,odpis", vals: "0", bruto: "kos", col: "1", date: "0" };
function exportPrefs() {
  const o = {};
  for (const k of Object.keys(EXPORT_DEFAULTS)) o[k] = lsGet("kos_exp_" + k, EXPORT_DEFAULTS[k]);
  return o;
}
function exportQuery() {
  const o = exportPrefs();
  return "&" + new URLSearchParams(o).toString();
}

// same rule as the server's file_name(): used for the PDF name when printing
function fileName(pattern, values) {
  let out = String(pattern || "").replace(/\{(\w+)\}/g, (_, k) => "\u0000" + String(values[k] || "").trim() + "\u0000");
  out = out.replace(/[,;\-_ ]*\u0000\u0000/g, "").replace(/\u0000/g, "");
  out = out.replace(/[\\/:*?"<>|\r\n\t]+/g, "-").replace(/\s+/g, " ").replace(/^[ ,;\-_.]+|[ ,;\-_.]+$/g, "");
  return out.slice(0, 150) || "izvoz";
}

// soft lock: a deliberate action (small sum + confirm) before changing values that affect every kosovnica
function softUnlock(reason) {
  return new Promise((resolve) => {
    const a = 11 + Math.floor(Math.random() * 68);           // 11 … 78
    const b = 11 + Math.floor(Math.random() * (89 - a));   // result always under 100
    let done = false;
    modal(`<h2>🔒 Odkleni za urejanje</h2>
      <p style="margin-top:0">${esc(reason || "")}</p>
      <label class="fl lc">Za potrditev izračunaj: <b style="font-size:18px">${a} + ${b} =</b>
        <input class="f num" id="su_in" inputmode="numeric" autocomplete="off" style="width:100px"></label>
      <div class="mactions"><button class="btn" data-close>Prekliči</button><button class="btn primary" id="su_ok">Potrdi</button></div>`,
    (box, close) => {
      const ok = () => {
        if (num($("#su_in", box).value) !== a + b) { toast("Napačen rezultat – ostane zaklenjeno.", true); $("#su_in", box).select(); return; }
        done = true; close(); resolve(true);
      };
      $("#su_ok", box).onclick = ok;
      $("#su_in", box).onkeydown = (e) => { if (e.key === "Enter") ok(); };
    });
    const m = $("#modal");
    const obs = new MutationObserver(() => { if (m.hidden) { obs.disconnect(); if (!done) resolve(false); } });
    obs.observe(m, { attributes: true, attributeFilter: ["hidden"] });
  });
}

// API errors are already shown as a toast; do not also leave them as uncaught errors in the console
window.addEventListener("unhandledrejection", (e) => {
  if (e.reason && typeof e.reason.status === "number") { e.preventDefault(); return; }
  const r = e.reason || {};
  Diag.log("error", `Neobravnavana napaka: ${r.message || String(e.reason)}`, { stack: String(r.stack || "").slice(0, 3000) });
});

// ------------------------------------------------------------ diagnostic log (Nastavitve → Diagnostični dnevnik)
// What was done in this browser and what went wrong, sent to the server's log: at once after an error, else every
// two minutes and when the page is closed. Nothing is kept or sent while the log is switched off on the server.
// Only what is needed to follow what happened: pages, actions, messages – no file contents, no passwords.
const Diag = {
  MAX: 400, EVERY: 120000, buf: [], on: false, started: false,
  browserId: (() => {
    const n = () => "b-" + Math.random().toString(36).slice(2, 10);
    try { let v = localStorage.getItem("kos_browser"); if (!v) { v = n(); localStorage.setItem("kos_browser", v); } return v; }
    catch { return n(); }
  })(),
  headers() { return { "Content-Type": "application/json", "X-User": encodeURIComponent(App.user()), "X-Kos-Browser": Diag.browserId }; },
  // something happened here. kind: a short word (nav, save, import, print, error …); msg: what, readable
  log(kind, msg, data) {
    if (!Diag.on) return;
    Diag.buf.push({ t: new Date().toISOString(), kind, msg: String(msg).slice(0, 2000), data });
    if (Diag.buf.length > Diag.MAX) Diag.buf = Diag.buf.slice(-Diag.MAX);
    if (kind === "error") Diag.flush();
  },
  async flush() {
    if (!Diag.on || !Diag.buf.length) return;
    const events = Diag.buf; Diag.buf = [];
    try {
      const r = await fetch("/api/logs/client", { method: "POST", keepalive: true, headers: Diag.headers(),
        body: JSON.stringify({ user: App.user(), browser: Diag.browserId, events }) });
      if (!r.ok && r.status !== 204) throw new Error(String(r.status));
    } catch { Diag.buf = [...events, ...Diag.buf].slice(-Diag.MAX); }    // server away: next time
  },
  async settings() {
    try {
      const r = await fetch("/api/logs/settings", { headers: Diag.headers() });
      if (!r.ok) return null;
      const s = await r.json();
      Diag.on = !!s.enabled;
      if (!Diag.on) Diag.buf = [];
      return s;
    } catch { return null; }
  },
  start() {
    if (Diag.started) return;
    Diag.started = true;
    window.addEventListener("error", (e) => Diag.log("error", `Napaka na strani: ${e.message}`, { at: `${e.filename}:${e.lineno}:${e.colno}`, stack: String((e.error && e.error.stack) || "").slice(0, 3000) }));
    setInterval(() => Diag.flush(), Diag.EVERY);
    window.addEventListener("pagehide", () => Diag.flush());
    Diag.settings().then((s) => { if (s && s.enabled) Diag.log("open", `Kosovnice odprte (${navigator.userAgent})`, { screen: `${innerWidth}x${innerHeight}` }); });
  },
};

// BOM / order panel fills the screen down to the bottom edge; only the table inside it scrolls,
// so the header fields, the totals line and Shrani stay in view however long the list is
function fitBom() {
  $$(".pane-l.bom").forEach((el) => {
    const top = el.getBoundingClientRect().top + window.scrollY;
    const h = Math.max(320, window.innerHeight - top - 24) + "px";
    el.style.maxHeight = h;
    const r = el.parentElement && $(".pane-r", el.parentElement);   // the right panel ends at the same line
    if (r) r.style.maxHeight = window.innerWidth > 1180 ? h : "";      // narrow: panels stacked, the right one below
  });
}
window.addEventListener("resize", fitBom);
(() => {
  const start = () => { const v = $("#view"); if (!v) return; let t; new ResizeObserver(() => { clearTimeout(t); t = setTimeout(fitBom, 30); }).observe(v); fitBom(); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();

// ------------------------------------------------------------ open documents
// Every opened artikel and order gets its own tab next to ARTIKEL / NAROČILO (labelled with the drawing or
// order number). Switching tabs keeps unsaved work: the editor's state is put aside and brought back.
// The editors register hooks: stash() → state, info() → {label, title, dirty}.
const Docs = {
  list: [], active: null, seq: 0, MAX: 15, hooks: {},
  key: (kind, id) => kind + ":" + id,
  find(key) { return Docs.list.find((d) => d.key === key); },
  activeDoc() { return Docs.active ? Docs.find(Docs.active) : null; },
  // called by the editor's route: returns the doc (with any state put aside earlier)
  open(kind, id) {
    const key = Docs.key(kind, id);
    let d = Docs.find(key);
    if (!d) {
      d = { key, kind, id: String(id), label: "", title: "", dirty: false, state: null };
      Docs.list.push(d);
      // too many tabs: the oldest one without unsaved work closes by itself
      while (Docs.list.length > Docs.MAX) {
        const old = Docs.list.find((x) => x !== d && !x.dirty);
        if (!old) break;
        Docs.list.splice(Docs.list.indexOf(old), 1);
      }
    }
    d.state = null;                       // the editor now holds it; a later switch stashes it anew
    Docs.active = key;
    return d;
  },
  newId(kind) {
    let id;
    do id = "new-" + (++Docs.seq); while (Docs.find(Docs.key(kind, id)));
    return id;
  },
  stashActive() {
    const d = Docs.activeDoc();
    if (!d) return;
    const h = Docs.hooks[d.kind];
    if (h) { if (h.beforeStash) h.beforeStash(); d.state = h.stash(); Object.assign(d, h.info()); }
    Docs.active = null;
  },
  // the editor saved a new document: its tab now belongs to the real id
  // returns this document's tab after the change (null if it was dropped in favour of another tab)
  rekey(kind, oldId, newId) {
    const d = Docs.find(Docs.key(kind, oldId));
    if (!d) return Docs.find(Docs.key(kind, newId)) || null;
    const nk = Docs.key(kind, newId), other = Docs.find(nk);
    if (other && other !== d) {
      // the new kosovnica went into an artikel that is open in another tab (e.g. the empty one from an order)
      if (other.dirty && !confirm(`${other.label || "Artikel"} je odprt tudi v drugem zavihku z neshranjenimi spremembami. Zaprem tisti zavihek in spremembe zavržem?\n\nPrekliči = obdrži tisti zavihek (ob shranjevanju te bo opozoril, da se je artikel medtem spremenil).`)) {
        Docs.list.splice(Docs.list.indexOf(d), 1);
        if (Docs.active === d.key) { Docs.active = null; setTimeout(dispatch, 0); }
        Docs.save();
        return null;
      }
      Docs.list.splice(Docs.list.indexOf(other), 1);
    }
    d.key = nk; d.id = String(newId);
    if (Docs.active === Docs.key(kind, oldId)) Docs.active = nk;
    Docs.save();
    return d;
  },
  async close(key, force) {
    const d = Docs.find(key);
    if (!d) return;
    const live = Docs.active === key && Docs.hooks[d.kind] ? Docs.hooks[d.kind].info() : d;
    if (!force && live.dirty && !(await ask("Neshranjene spremembe bodo zavržene.", { title: `Zaprem ${live.label || "zavihek"}?`, ok: "Zapri in zavrzi", danger: true }))) return;
    const i = Docs.list.indexOf(d);
    Docs.list.splice(i, 1);
    Docs.save();
    if (Docs.active === key) {
      Docs.active = null;
      const nb = Docs.list[i] || Docs.list[i - 1];
      location.hash = nb ? `#/${nb.kind}/${nb.id}` : "#/domov";
    } else Docs.render();
  },
  anyDirty() {
    return Docs.list.some((d) => (Docs.active === d.key && Docs.hooks[d.kind] ? Docs.hooks[d.kind].info().dirty : d.dirty));
  },
  // only saved documents are remembered for the next visit (unsaved new ones are warned about on closing the browser)
  save() { lsSet("kos_docs", JSON.stringify(Docs.list.filter((d) => /^\d+$/.test(d.id)).map((d) => ({ kind: d.kind, id: d.id, label: d.label, title: d.title })))); },
  load() {
    try { Docs.list = (JSON.parse(lsGet("kos_docs", "[]")) || []).map((d) => ({ ...d, key: Docs.key(d.kind, d.id), dirty: false, state: null })); }
    catch { Docs.list = []; }
  },
  _raf: 0,
  refresh() { cancelAnimationFrame(Docs._raf); Docs._raf = requestAnimationFrame(Docs.render); },
  render() {
    const nav = $("#doctabs");
    if (!nav) return;
    const a = Docs.activeDoc();
    if (a && Docs.hooks[a.kind]) Object.assign(a, Docs.hooks[a.kind].info());
    nav.innerHTML = Docs.list.map((d) => `<a href="#/${d.kind}/${d.id}" class="${d.key === Docs.active ? "on" : ""} ${d.dirty ? "dirty" : ""}" title="${esc((d.kind === "artikel" ? "Artikel " : "Naročilo ") + (d.label || "") + (d.title ? " – " + d.title : "") + (d.dirty ? " · neshranjeno" : ""))}">
        <span class="dk">${d.kind === "artikel" ? "A" : "N"}</span><span class="dl">${esc(d.label || (d.kind === "artikel" ? "Nov artikel" : "Novo naročilo"))}</span>${d.dirty ? '<span class="dd" aria-label="neshranjeno">●</span>' : ""}
        <button type="button" class="dx" data-close="${esc(d.key)}" title="Zapri zavihek" aria-label="Zapri">×</button></a>`).join("");
    $$("[data-close]", nav).forEach((b) => (b.onclick = (e) => { e.preventDefault(); e.stopPropagation(); Docs.close(b.dataset.close); }));
    $$("a", nav).forEach((x) => (x.onauxclick = (e) => { if (e.button === 1) { e.preventDefault(); Docs.close(x.querySelector("[data-close]").dataset.close); } }));
    const on = $("a.on", nav);
    if (on) on.scrollIntoView({ block: "nearest", inline: "nearest" });
    Docs.overflow();
    Docs.save();
  },
  // more tabs than fit: they shrink first, then the strip scrolls (mouse wheel works on it) and a
  // "▾ all" button at the end lists every open tab, the hidden ones too
  overflow() {
    const nav = $("#doctabs"), more = $("#docmore"), btn = $("#docmore_b"), list = $("#docmore_l");
    if (!nav || !more) return;
    const r = nav.getBoundingClientRect();
    const hidden = $$("a", nav).filter((a) => { const b = a.getBoundingClientRect(); return b.right > r.right + 1 || b.left < r.left - 1; }).length;
    more.hidden = !hidden;
    if (!hidden) { list.hidden = true; return; }
    btn.textContent = `▾ vsi (${Docs.list.length})`;
    btn.title = "Seznam vseh odprtih artiklov in naročil";
    list.innerHTML = Docs.list.map((d) => `<a href="#/${d.kind}/${d.id}" class="${d.key === Docs.active ? "on" : ""}"><span class="dk">${d.kind === "artikel" ? "A" : "N"}</span>
        <span class="dl">${esc(d.label || (d.kind === "artikel" ? "Nov artikel" : "Novo naročilo"))}</span><span class="dt">${esc(d.title || "")}</span>
        ${d.dirty ? '<span class="dd" title="neshranjeno">●</span>' : ""}<button type="button" class="dx" data-close="${esc(d.key)}" title="Zapri">×</button></a>`).join("");
    $$("[data-close]", list).forEach((b) => (b.onclick = (e) => { e.preventDefault(); e.stopPropagation(); Docs.close(b.dataset.close); }));
    $$("a", list).forEach((a) => a.addEventListener("click", () => (list.hidden = true)));
    btn.onclick = (e) => { e.stopPropagation(); list.hidden = !list.hidden; };
  },
};

// ------------------------------------------------------------ main menu (the KOSOVNICE logo)
const ICONS = {
  gear: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
  print: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9V2h12v7"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/></svg>',
  users: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.6-3.6 3.2-5.5 6.5-5.5s5.9 1.9 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18.5 14.8c1.6.8 2.7 2.5 3 5.2"/></svg>',
  search: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>',
  home: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20a1 1 0 0 0 1 1h4v-6h4v6h4a1 1 0 0 0 1-1V9.5"/></svg>',
  box: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="M3 8l9 5 9-5M12 13v8"/></svg>',
  info: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>',
};
const MainMenu = {
  // what "Natisni" prints: the artikel / order in the active tab, as it is saved
  printTarget() {
    const d = Docs.activeDoc();
    if (!d) return { why: "Odpri artikel ali naročilo." };
    if (!/^\d+$/.test(d.id)) return { why: "Najprej shrani." };
    const live = Docs.hooks[d.kind] ? Docs.hooks[d.kind].info() : d;
    const count = d.kind === "artikel" ? (typeof ED !== "undefined" && ED.count) || 1 : (typeof Nar !== "undefined" && Nar.count) || 1;
    return { d, label: live.label, dirty: live.dirty, count };
  },
  open() {
    const m = $("#brandMenu"), b = $("#brandBtn");
    const t = MainMenu.printTarget();
    m.innerHTML = `
      <a class="mi" role="menuitem" href="#/iskanje" data-mm>${ICONS.search} Artikli in naročila<span class="sub">iskanje</span></a>
      <a class="mi" role="menuitem" href="#/materiali" data-mm>${ICONS.box} Materiali${App.meta && App.meta.problems ? `<span class="sub"><span class="tabbadge" title="opozorila v bazi materialov">${App.meta.problems}</span></span>` : ""}</a>
      <a class="mi" role="menuitem" href="#/nastavitve" data-mm>${ICONS.gear} Nastavitve</a>
      <button class="mi" role="menuitem" id="mm_print" ${t.d ? "" : "disabled"}>${ICONS.print} Tiskanje${t.d ? `<span class="sub">${t.d.kind === "artikel" ? "artikel" : "naročilo"} ${esc(t.label)}</span>` : ""}</button>
      ${t.d ? (t.dirty ? `<div class="hint">Natisne se shranjena različica – neshranjene spremembe niso vključene.</div>` : "") : `<div class="hint">${esc(t.why)}</div>`}
      <div class="sep"></div>
      ${Auth.required && Auth.isAdmin() ? `<a class="mi" role="menuitem" href="#/administracija" data-mm>${ICONS.users} Administracija<span class="sub">uporabniki</span></a>` : ""}
      <button class="mi" role="menuitem" id="mm_about">${ICONS.info} O programu</button>`;
    m.hidden = false;
    b.setAttribute("aria-expanded", "true");
    $$("[data-mm]", m).forEach((a) => (a.onclick = () => MainMenu.close()));
    const p = $("#mm_print", m);
    if (p) p.onclick = () => { MainMenu.close(); window.open(`#/tisk/${t.d.kind}/${t.d.id}/kos/${t.count}`, "_blank"); };
    $("#mm_about", m).onclick = () => { MainMenu.close(); MainMenu.about(); };
    const first = $(".mi:not(:disabled)", m); if (first) first.focus();
  },
  close() { const m = $("#brandMenu"); if (m) m.hidden = true; const b = $("#brandBtn"); if (b) b.setAttribute("aria-expanded", "false"); },
  async about() {
    try { App.meta = await App.api("GET", "/api/meta", undefined, { quiet: true }); } catch { /* show what we have */ }
    const mt = App.meta || {}, c = App.company || {}, p = c.print || {};
    modal(`<h2>O programu</h2>
      <p style="margin:0 0 6px"><b>Kosovnice</b> – kosovnice iz tehničnih risb, naročila in baza materialov.</p>
      <dl class="about">
        <dt>Različica</dt><dd>${esc(mt.version || "—")}${mt.version_date ? ` · ${esc(mt.version_date)}` : ""}</dd>
        <dt>Podjetje</dt><dd>${esc(p.company || "—")}</dd>
        <dt>Baza</dt><dd>${dbName(mt.dialect)}${mt.schema ? ` · različica ${mt.schema}` : ""} · ${nn(mt.artikli || 0, "artiklov", fmt(mt.artikli || 0, 0))} · ${nn(mt.narocila || 0, "naročil", fmt(mt.narocila || 0, 0))} · ${nn(mt.materials || 0, "materialov", fmt(mt.materials || 0, 0))}</dd>
        <dt>Strežnik</dt><dd>${esc(location.host)} · Python ${esc(mt.python || "—")}</dd>
        <dt>Uvoz DWG</dt><dd>${[mt.dwg ? "ODA File Converter" : "", mt.sraka && mt.cadcraft ? "pogon SRAKA (CADCraft)" : ""].filter(Boolean).join(" + ") || "ne – risbe shrani kot DXF"}${mt.dwg && !mt.cadcraft ? " · za drugi način branja (SRAKA) namesti CADCraft" : ""}</dd>
        <dt>Kosovnica z risbe</dt><dd>${mt.sraka ? "prebrana na dva načina (neposredno / ODA in pogon SRAKA) – uporabi se boljši" : "en način (za pogon SRAKA manjka ezdxf)"}</dd>
        <dt>Izvoz .xls / .ods</dt><dd>${mt.ods ? "da (LibreOffice)" : "ne – LibreOffice ni nameščen"}</dd>
        <dt>Uporabnik</dt><dd>${esc(App.user() || "—")}</dd>
      </dl>
      <p class="small muted" style="margin:10px 0 0">V bazo SAOP program ne piše. Navodila za namestitev in uporabo so v datoteki NAVODILA.md v mapi programa.</p>
      <div class="mactions"><button class="btn primary" data-close>Zapri</button></div>`, () => {});
  },
};
(() => {
  const init = () => {
    const b = $("#brandBtn");
    if (!b) return;
    b.onclick = (e) => { e.stopPropagation(); $("#brandMenu").hidden ? MainMenu.open() : MainMenu.close(); };
    document.addEventListener("click", (e) => { if (!e.target.closest(".brandwrap")) MainMenu.close(); });
    document.addEventListener("keydown", (e) => {
      const m = $("#brandMenu");
      if (!m || m.hidden) return;
      if (e.key === "Escape") { MainMenu.close(); b.focus(); }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const it = $$(".mi:not(:disabled)", m), i = it.indexOf(document.activeElement);
        it[(i + (e.key === "ArrowDown" ? 1 : -1) + it.length) % it.length].focus();
      }
    });
    window.addEventListener("hashchange", () => MainMenu.close());
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();

// '1602-01-08ZR' -> '1602-01-08': ZR = mirrored part, made from the same drawing / DXF files (null when not a ZR number)
function mirrorBase(dn) {
  const m = String(dn || "").trim().match(/^(.*?\d[0-9A-Z]*?)[\s_\-]*ZR$/i);
  return m ? m[1].replace(/^[\s_-]+|[\s_-]+$/g, "") : null;
}
