import { Lens, stroke } from "./lens.js";
import { THEMES, PAGE, applyTheme, savedTheme, themeId } from "./themes.js";
import { LANGS, NATIVE, REPORT, UI } from "./i18n.js";
import { initCompare } from "./compare.js";
import { initAsk } from "./ask.js";
import { initLibrary } from "./library.js";

applyTheme(savedTheme());

// ------------------------------------------------------------------ interface language
// chosen in the page (a cookie the server reads), else English

const UI_LANG = LANGS.includes(document.documentElement.lang) ? document.documentElement.lang : "en";
const tr = (k, ...a) => { const v = UI[UI_LANG][k] ?? UI.en[k]; return typeof v === "function" ? v(...a) : v; };

const REPORT_LANG_KEY = "filing-report-lang";
function savedReportLang() {
  let l = null;
  try { l = localStorage.getItem(REPORT_LANG_KEY); } catch {}
  return LANGS.includes(l) ? l : UI_LANG;
}

function applyUI() {
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = tr(el.dataset.i18n);
  for (const el of document.querySelectorAll("[data-i18n-html]")) el.innerHTML = tr(el.dataset.i18nHtml);
  for (const el of document.querySelectorAll("[data-i18n-ph]")) el.placeholder = tr(el.dataset.i18nPh);
  for (const el of document.querySelectorAll("[data-i18n-aria]")) el.setAttribute("aria-label", tr(el.dataset.i18nAria));
  for (const el of document.querySelectorAll("[data-i18n-title]")) el.title = tr(el.dataset.i18nTitle);
  for (const b of document.querySelectorAll(".pill .b[aria-controls]")) b.setAttribute("aria-label", b.textContent.trim());
  const langs = LANGS.map((c) => `<option value="${c}">${NATIVE[c]}</option>`).join("");
  const themes = Object.entries(THEMES).map(([id, th]) => `<option value="${id}">${th.name[UI_LANG] || th.name.en}</option>`).join("");
  for (const el of document.querySelectorAll(".sel-lang")) { el.innerHTML = langs; el.value = savedReportLang(); }   // the report follows the interface unless changed
  for (const el of document.querySelectorAll(".sel-ui")) { el.innerHTML = langs; el.value = UI_LANG; }
  for (const el of document.querySelectorAll(".sel-theme")) { el.innerHTML = themes; el.value = themeId(); }
  document.documentElement.classList.add("ui-ready");
}
applyUI();

document.addEventListener("change", (e) => {
  const t = e.target;
  if (t.matches(".sel-ui")) {
    // remembered for a year, read by the server (its messages follow it), then the page reloads
    const secure = location.protocol === "http:" ? "" : "; Secure";
    document.cookie = `ui_lang=${encodeURIComponent(t.value)}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`;
    location.reload();
  } else if (t.matches("#opt-lang")) {
    try { localStorage.setItem(REPORT_LANG_KEY, t.value); } catch {}
  } else if (t.matches(".sel-theme")) {
    applyTheme(t.value);
    for (const el of document.querySelectorAll(".sel-theme")) el.value = themeId();
    state.director?.redraw();
  }
});

// any unexpected error is shown on screen instead of leaving a still screen
function showError(msg) {
  let bar = document.getElementById("errbar");
  if (!bar) {
    bar = document.createElement("div");
    bar.id = "errbar";
    document.body.append(bar);
  }
  bar.textContent = tr("error", msg);
}
window.addEventListener("error", (e) => showError(e.message || String(e.error)));
window.addEventListener("unhandledrejection", (e) => showError(e.reason?.message || String(e.reason)));

const $ = (s) => document.querySelector(s);
// HTML-escapes text for markup and for attribute values in either kind of quote ('…' holds the JSON of search results)
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
// from 960 px up an analysis is read on the page with the lens; below, it is the statements and the result card
const narrow = matchMedia("(max-width: 959.98px)");

// ------------------------------------------------------------------ the app on this computer

const state = { status: null, settings: null, analysis: null, context: null, director: null };

class HttpError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

// an error response is {detail}; a network error means the app was closed
async function failure(r) {
  let msg = r.statusText || `HTTP ${r.status}`;
  try { msg = (await r.json()).detail || msg; } catch {}
  if (r.status === 401 && !state.locked) {       // no token: the page was not opened from the app's icon
    state.locked = true;
    pageClosed = true;                            // a dead page: it does not keep the app open
    document.body.innerHTML = `<p class="closed">${esc(msg)}</p>`;
  }
  return new HttpError(msg, r.status);
}

async function call(path, opts = {}) {
  try { return await fetch(path, opts); } catch { throw new HttpError(tr("offline"), 0); }
}

async function api(path, opts = {}) {
  const r = await call(path, opts);
  if (!r.ok) throw await failure(r);
  return r.json();
}
const postJSON = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

const TABS = { home: "home", compare: "compare", ask: "ask", library: "library" };
function show(id) {
  if (id !== "reader" && document.body.dataset.screen === "reader") { state.director?.stop(); openSheet(false); closeMenus(); }
  for (const s of document.querySelectorAll(".screen")) s.hidden = s.id !== id;
  document.body.dataset.screen = id;
  $("#bar-reader").hidden = $("#progress").hidden = id !== "reader";
  for (const a of document.querySelectorAll(".tabs a")) {
    if (TABS[id] === a.dataset.nav) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  window.scrollTo(0, 0);
}

// the top right: the AI in use; a click opens the settings
function renderStatus() {
  const on = !!state.status?.ai;
  $("#ai-state").hidden = !state.status;
  $("#ai-state").dataset.on = String(on);
  $("#ai-text").textContent = tr(on ? "ai_on" : "ai_off");
  $("#ai-state").title = on ? state.status.ai_name : "";
}

async function refreshStatus() {
  try { state.status = await api("/api/status"); } catch { state.status = null; }
  if (!state.locked) renderStatus();
}

// the open page tells the app it is there, every minute and with an id of its own, and says goodbye when it is
// closed: the app quits a few seconds after its last page is closed (a reload pings again in time)
const PAGE_ID = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
let pageClosed = false;            // after Update now: this page no longer counts, even once filing.io reopens
function ping() {
  if (pageClosed) return;
  fetch(`/api/ping?page=${PAGE_ID}`).then((r) => (r.ok ? r.json() : null))
    .then((d) => { if (d) showUpdateChip(d.update); }).catch(() => {});
}
ping();
setInterval(ping, 60_000);
addEventListener("pagehide", () => {
  fetch(`/api/bye?page=${PAGE_ID}`, { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" },
    body: "{}" }).catch(() => {});
});
addEventListener("pageshow", (e) => { if (e.persisted) ping(); });             // back from the browser's cache
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") ping(); });

// ------------------------------------------------------------------ updates

// a new version downloaded in the background: a note in the bar, and Update now in Settings
function showUpdateChip(tag) {
  $("#upd-chip").hidden = !tag;
  if (tag) $("#upd-text").textContent = $("#upd-chip").title = tr("upd_chip", tag);
}

let updTimer = 0;
function renderUpdate(u) {
  let msg = tr("upd_version", u.version);
  if (!u.auto) msg += " " + tr("upd_off");
  else if (u.checking) msg = tr("upd_checking");
  else if (u.ready) msg = tr("upd_ready", u.ready);
  else if (u.error) msg = tr("upd_error");
  else if (u.latest === u.version) msg = tr("upd_latest", u.version);
  $("#upd-msg").textContent = msg;
  $("#upd-msg").classList.toggle("error", !!(u.auto && !u.checking && !u.ready && u.error));
  $("#upd-check").hidden = !u.auto;
  $("#upd-check").disabled = !!u.checking;
  $("#upd-install").hidden = !u.ready;
  $("#upd-install").disabled = !!u.checking;
  showUpdateChip(u.ready);
  clearTimeout(updTimer);
  if (u.checking) updTimer = setTimeout(refreshUpdate, 1500);         // until the check (and download) is done
}

async function refreshUpdate() {
  try { renderUpdate(await api("/api/update")); } catch { /* filing.io is closed */ }
}

// ------------------------------------------------------------------ settings

const setBox = $("#settings");
const provider = () => state.settings?.ai.providers.find((p) => p.id === $("#set-provider").value);

function setMessage(text, error = false) {
  $("#set-msg").textContent = text || "";
  $("#set-msg").classList.toggle("error", error);
}

function renderProvider() {
  const p = provider();
  $("#set-help").textContent = p ? tr("help_" + p.id) : "";
  $("#set-help").hidden = !p;
  const st = [];
  if (p?.cli) st.push(tr(p.installed ? "st_found" : "st_missing"));
  if (p?.signed_in) st.push(tr("st_signed_in"));
  if (p?.key_from_env) st.push(tr("st_key_env", p.id === "anthropic" ? "ANTHROPIC_API_KEY" : "OPENROUTER_API_KEY"));
  else if (p?.has_key) st.push(tr("st_key_saved"));
  $("#set-state").textContent = st.join(" ");
  $("#set-state").hidden = !st.length;
  $("#set-key-row").hidden = !p || p.cli || p.key_from_env;
  $("#set-key").value = "";
  $("#set-key").placeholder = tr(p?.has_key ? "set_key_keep" : "set_key_ph");
  $("#set-key-remove").hidden = !p?.has_key || p.key_from_env;
  $("#set-model-row").hidden = !p;
  $("#set-model").value = p?.model || "";
  $("#set-model").placeholder = tr("set_model_ph", p?.default_model || "");
  $("#set-test").hidden = !p;
}

function renderSettings() {
  const s = state.settings;
  $("#set-provider").innerHTML = `<option value="">${esc(tr("prov_none"))}</option>` +
    s.ai.providers.map((p) => `<option value="${esc(p.id)}">${esc(tr("prov_" + p.id))}</option>`).join("");
  $("#set-provider").value = s.ai.chosen || "";
  $("#set-email").value = s.sec_email || "";
  renderProvider();
}

async function openSettings() {
  setMessage("");
  refreshUpdate();
  try { state.settings = await api("/api/settings"); } catch (err) { toast(err.message); return; }
  renderSettings();
  if (!setBox.open) setBox.showModal();
}

async function saveSettings(extra = {}) {
  const p = provider(), body = { provider: p ? p.id : null, sec_email: $("#set-email").value.trim(), ...extra };
  const key = $("#set-key").value.trim();
  if (p && !p.cli && key) body.key = key;
  if (p) body.model = $("#set-model").value.trim();
  state.settings = await postJSON("/api/settings", body);
  renderSettings();
  await refreshStatus();
}

$("#open-settings").addEventListener("click", openSettings);
$("#ai-state").addEventListener("click", openSettings);
$("#set-close").addEventListener("click", () => setBox.close());

// any dialog closes from the empty space around it: a press and a release both on the backdrop (the dialog element
// itself, outside its content), so a text selection dragged past the edge of a field never closes it
for (const d of document.querySelectorAll("dialog")) {
  let downOut = false;
  d.addEventListener("pointerdown", (e) => { downOut = e.target === d; });
  d.addEventListener("click", (e) => { if (downOut && e.target === d) d.close(); downOut = false; });
}
$("#set-provider").addEventListener("change", () => { setMessage(""); renderProvider(); });
$("#set-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try { await saveSettings(); setMessage(tr("set_saved")); } catch (err) { setMessage(err.message, true); }
});
$("#set-key-remove").addEventListener("click", async () => {
  try { await saveSettings({ remove_key: true }); setMessage(tr("set_saved")); } catch (err) { setMessage(err.message, true); }
});
$("#set-test").addEventListener("click", async () => {
  const btn = $("#set-test");
  btn.disabled = true;
  try {
    await saveSettings();
    setMessage(tr("set_testing"));
    const r = await postJSON("/api/settings/test", {});
    setMessage(r.ok ? tr("set_test_ok", r.name) : r.error, !r.ok);
  } catch (err) { setMessage(err.message, true); } finally { btn.disabled = false; }
});
$("#upd-chip").addEventListener("click", async () => {
  await openSettings();
  $("#upd-title").scrollIntoView({ block: "nearest" });
});
$("#upd-check").addEventListener("click", async () => {
  $("#upd-check").disabled = true;
  try { renderUpdate(await postJSON("/api/update/check", {})); } catch (err) {
    $("#upd-msg").textContent = err.message;
    $("#upd-check").disabled = false;
  }
});
$("#upd-install").addEventListener("click", async () => {
  try { await postJSON("/api/update/install", {}); } catch (err) { $("#upd-msg").textContent = err.message; return; }
  pageClosed = true;
  setBox.close();
  document.body.innerHTML = `<p class="closed">${esc(tr("upd_installing"))}</p>`;
});

// ------------------------------------------------------------------ home

// saves a file the server makes (report, slides, workbook, original document): kept as a Blob and saved through a
// temporary link, so an error shows as a message instead of a broken download
async function saveFile(url, fallbackName = "") {
  const res = await call(url);
  if (!res.ok) throw await failure(res);
  const cd = res.headers.get("content-disposition") || "";
  // filename* holds the real name (Greek, Japanese…); filename="…" its ASCII spelling
  const star = (cd.match(/filename\*=UTF-8''([^;]+)/i) || [])[1];
  let name = (cd.match(/filename="([^"]+)"/) || [])[1] || fallbackName || "document";
  try { if (star) name = decodeURIComponent(star); } catch { /* malformed: keep the ASCII name */ }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await res.blob());
  link.download = name;
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 20000);
}

function toast(msg) {
  let el = document.getElementById("toast");
  if (!el) { el = document.createElement("div"); el.id = "toast"; el.setAttribute("role", "status"); document.body.append(el); }
  el.textContent = msg; el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, 5000);
}

// the one field takes a company or the address of a document
let searchSeq = 0;
$("#search-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("#q").value.trim();
  if (!q) return;
  if (/^https?:\/\//i.test(q)) return start({ kind: "url", url: q });
  const seq = ++searchSeq;
  showResults(`<p class="note">${esc(tr("searching", q))}</p>`);
  let res;
  try { res = await api("/api/search?q=" + encodeURIComponent(q)); } catch (err) {
    if (seq === searchSeq) showResults(`<p class="error">${esc(err.message)}</p>`);
    return;
  }
  if (seq === searchSeq) showResults(renderResults(res));
});
$("#q").addEventListener("input", () => { if (!$("#q").value.trim()) { searchSeq++; showResults(""); } });

// the field moves up once there is something under it
function showResults(html) {
  $("#results").innerHTML = html;
  $("#main").classList.toggle("empty", !html);
}

const DL_ICON = `<svg class="i" aria-hidden="true"><use href="#i-dl"/></svg>`;
function origButton(params, label) {
  return `<button class="icon dl" type="button" data-orig="/api/original?${esc(params.toString())}" title="${esc(tr("orig"))}" aria-label="${esc(label)}">${DL_ICON}</button>`;
}

function renderResults(res) {
  if (!res.sec.length) return `<p class="note">${esc(tr("no_results"))}</p>`;
  return res.sec.slice(0, 6).map((c) => {
    const query = c.ticker || String(c.cik);
    return `<div class="group"><ul class="filings"><li>` +
      `<button class="read" type="button" data-req='${esc(JSON.stringify({ kind: "sec", query }))}'><span class="form">${esc(c.ticker || c.form || "")}</span>` +
      `<span class="name">${esc(c.name)}</span><span class="when">${c.ticker ? "" : esc(tr("sec_noticker", c.form))}</span><span class="go">${esc(tr("read_filing"))}</span></button>` +
      origButton(new URLSearchParams({ query }), `${tr("orig")}, ${c.name}`) +
      `<button class="toggle" type="button" aria-expanded="false" data-docs="${esc(query)}">${esc(tr("more_docs"))}<svg class="i" aria-hidden="true"><use href="#i-chev"/></svg></button>` +
      `<button class="toggle add" type="button" data-compare="${esc(query)}" title="${esc(tr("add_compare_t", c.name))}"><svg class="i" aria-hidden="true"><use href="#i-plus"/></svg>${esc(tr("add_compare"))}</button>` +
      `</li></ul><ul class="filings sub" hidden></ul></div>`;
  }).join("");
}

// the other documents of a company: annual and quarterly reports, results releases, prospectuses, earlier years
async function toggleDocs(btn) {
  const box = btn.closest(".group").querySelector(".sub");
  const open = box.hidden;
  box.hidden = !open; btn.setAttribute("aria-expanded", String(open));
  if (!open || box.dataset.loaded) return;
  const query = btn.dataset.docs;
  box.innerHTML = `<li><p class="note">${esc(tr("docs_loading"))}</p></li>`;
  try {
    const res = await api(`/api/documents?query=${encodeURIComponent(query)}`);
    box.innerHTML = res.documents.map((d) => {
      const r = { kind: "sec", query, url: d.url, form: d.form };
      const when = [d.period && tr("doc_period", d.period), d.filed && tr("doc_filed", d.filed)].filter(Boolean).join(" · ");
      return `<li><button class="read" type="button" data-req='${esc(JSON.stringify(r))}'><span class="form">${esc(d.form)}</span><span class="name">${esc(d.what)}</span>` +
        `<span class="when">${esc(when)}</span><span class="go">${esc(tr("read_filing"))}</span></button>` +
        origButton(new URLSearchParams({ query, url: d.url, form: d.form }), `${tr("orig")}, ${d.form} ${d.filed || ""}`) + `</li>`;
    }).join("") || `<li><p class="note">${esc(tr("no_docs"))}</p></li>`;
    box.dataset.loaded = "1";
  } catch (err) {
    box.innerHTML = `<li><p class="error">${esc(err.message)}</p></li>`;
  }
}

// download the original document without leaving the page
async function downloadOriginal(btn) {
  btn.disabled = true;
  try {
    await saveFile(btn.dataset.orig);
  } catch (err) {
    toast(tr("orig_failed") + " " + err.message);
  } finally {
    btn.disabled = false;
  }
}
document.addEventListener("click", (e) => {
  const o = e.target.closest("[data-orig]");
  if (o) return downloadOriginal(o);
  const m = e.target.closest(".toggle[data-docs]");
  if (m) return toggleDocs(m);
  const b = e.target.closest(".read[data-req]");
  if (b) return start(JSON.parse(b.dataset.req));
  const r = e.target.closest("[data-open]");
  if (r && !(e.metaKey || e.ctrlKey || e.shiftKey)) { e.preventDefault(); openAnalysis(r.dataset.open).catch((err) => toast(err.message)); return; }
  if (e.target.closest("#choose")) $("#file").click();
  const tryIt = e.target.closest("[data-try]");
  if (tryIt) return start({ kind: "sec", query: tryIt.dataset.try });
  const add = e.target.closest("[data-compare]");
  if (add) return navigate(compareHref(add.dataset.compare));
  if (e.target.closest(".svc[data-act=read]")) { $("#q").focus(); $("#q").scrollIntoView({ block: "center", behavior: reduced ? "auto" : "smooth" }); }
});

// links inside the app (the tabs, the service cards, a comparison) change the screen without reloading the page
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[data-link], a[data-nav]");
  if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const url = new URL(a.href, location.href);
  if (url.origin !== location.origin) return;
  e.preventDefault();
  closeMenus();
  navigate(url.pathname + url.search + url.hash);
});

// the arrow keys move through the results, Enter reads the one in focus
$("#main").addEventListener("keydown", (e) => {
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  const rows = [$("#q"), ...document.querySelectorAll("#results .read")].filter((el) => el.offsetParent);
  const i = rows.indexOf(document.activeElement);
  if (i < 0) return;
  e.preventDefault();
  rows[Math.max(0, Math.min(rows.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))].focus();
});

// a file dropped anywhere on the page, or chosen
const veil = $("#dropveil"), file = $("#file");
let dragDepth = 0;
const dragging = (e) => !$("#home").hidden && e.dataTransfer?.types.includes("Files");
addEventListener("dragenter", (e) => { if (dragging(e)) { dragDepth++; veil.hidden = false; } });
addEventListener("dragleave", (e) => { if (dragging(e) && --dragDepth <= 0) { dragDepth = 0; veil.hidden = true; } });
addEventListener("dragover", (e) => { if (e.dataTransfer?.types.includes("Files")) e.preventDefault(); });
addEventListener("drop", (e) => {
  if (!e.dataTransfer?.types.includes("Files")) return;
  e.preventDefault(); dragDepth = 0; veil.hidden = true;
  if (!$("#home").hidden && e.dataTransfer.files[0]) upload(e.dataTransfer.files[0]);
});
file.addEventListener("change", () => { if (file.files[0]) upload(file.files[0]); file.value = ""; });

async function upload(f) {
  const fd = new FormData();
  fd.append("file", f);
  fd.append("lang", $("#opt-lang").value);
  show("loading"); loadingReset(tr("uploading", f.name));
  try { const { job } = await api("/api/upload", { method: "POST", body: fd }); await follow(job); } catch (err) { loadingError(err); }
}

async function start(req) {
  req.lang = $("#opt-lang").value;
  show("loading"); loadingReset(tr("preparing"));
  try { const { job } = await postJSON("/api/analyze", req); await follow(job); } catch (err) { loadingError(err); }
}

function loadingReset(step) {
  $("#load-step").textContent = step; $("#load-bar").style.width = "2%";
  $("#load-error").hidden = true; $("#load-back").hidden = true;
}
function loadingError(err) {
  $("#load-error").textContent = err?.message || String(err); $("#load-error").hidden = false; $("#load-back").hidden = false;
  $("#load-step").textContent = tr("not_started");
}
$("#load-back").addEventListener("click", () => goHome());

async function follow(job) {
  for (;;) {
    const j = await api("/api/job/" + job);
    $("#load-step").textContent = j.step;
    $("#load-bar").style.width = Math.round(j.progress * 100) + "%";
    if (j.status === "done") return openAnalysis(j.analysis_id);
    if (j.status === "error") return loadingError(j.error);
    await sleep(250);
  }
}

// what was opened in this browser: documents (filing-recent) and comparisons and questions (filing-recent-work)
const RECENT_KEY = "filing-recent", WORK_KEY = "filing-recent-work", COMPARE_KEY = "filing-compare";
function stored(key) {
  try { const l = JSON.parse(localStorage.getItem(key)); return Array.isArray(l) ? l : []; } catch { return []; }
}
function store(key, list) {
  try { localStorage.setItem(key, JSON.stringify(list)); } catch { /* private window: not remembered */ }
}
const recentList = () => stored(RECENT_KEY);
function remember(a) {
  store(RECENT_KEY, [{ id: a.id, title: a.title, subtitle: a.subtitle, t: Date.now() }, ...recentList().filter((r) => r.id !== a.id)].slice(0, 6));
}
// a comparison or a question: {kind: "compare"|"ask", title, sub, href}
function rememberWork(w) {
  store(WORK_KEY, [{ ...w, t: Date.now() }, ...stored(WORK_KEY).filter((r) => r.href !== w.href)].slice(0, 6));
}

// the companies of the comparison being built, so "+ Compare" anywhere adds to it
const compareList = () => stored(COMPARE_KEY).filter((x) => typeof x === "string").slice(0, 8);
function compareHref(token) {
  const list = [...compareList().filter((x) => x.toUpperCase() !== String(token).toUpperCase()), String(token)].slice(-8);
  return "/compare?c=" + list.map(encodeURIComponent).join(",");
}

function renderRecent() {
  const docs = recentList(), work = stored(WORK_KEY);
  const card = (attrs, kind, title, sub) => `<li><a class="rc" ${attrs}><span class="k">${esc(kind)}</span>` +
    `<span class="t">${esc(title)}</span><span class="s">${esc(sub || "")}</span></a></li>`;
  const items = [
    ...work.map((w) => ({ t: w.t || 1, html: card(`href="${esc(w.href)}" data-link`, tr(w.kind === "ask" ? "kind_ask" : "kind_compare"), w.title, w.sub) })),
    ...docs.map((a, i) => ({ t: a.t || -i, html: card(`href="/a/${esc(a.id)}" data-open="${esc(a.id)}"`, tr("kind_doc"), a.title, a.subtitle) })),
  ];
  // newest first
  items.sort((x, y) => y.t - x.t);
  $("#recent").innerHTML = items.length ? `<h2>${esc(tr("resume"))}</h2><ul>${items.slice(0, 9).map((x) => x.html).join("")}</ul>` : "";
}

// ---- addresses: / (home), /a/<id>[?p=N] (a document), /compare?…, /ask, /library
const ID_PATH = /^\/a\/([0-9a-f]{16})\/?$/;
const SCREENS = {};            // compare, ask and library register here: {show(params)}
function goHome({ push = true } = {}) {
  if (push && location.pathname !== "/") history.pushState(null, "", "/");
  show("home"); renderRecent();
}
async function navigate(path, { push = true } = {}) {
  const url = new URL(path, location.origin);
  if (push && url.pathname + url.search !== location.pathname + location.search) history.pushState(null, "", url.pathname + url.search + url.hash);
  const id = (url.pathname.match(ID_PATH) || [])[1];
  const name = url.pathname.replace(/^\/|\/$/g, "");
  if (id) {
    const page = parseInt(url.searchParams.get("p"), 10) || 0;
    if (id === state.analysis?.id && !$("#reader").hidden && !page) return;   // an in-page link (#ctx-…) of the open analysis
    try { await openAnalysis(id, { push: false, page }); } catch (err) { goHome({ push: false }); toast(err.message); }
  } else if (SCREENS[name]) {
    show(name);
    await SCREENS[name].show(url.searchParams);
  } else {
    goHome({ push: false });
  }
}
const route = () => navigate(location.pathname + location.search, { push: false });
// the browser's Back leaves no dialog open over the screen it goes to
window.addEventListener("popstate", () => { for (const d of document.querySelectorAll("dialog[open]")) d.close(); route(); });

// "/" puts the cursor in the search field of the screen in view
document.addEventListener("keydown", (e) => {
  if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey || e.target.closest("input, select, textarea, dialog, [contenteditable]")) return;
  const f = document.querySelector(".screen:not([hidden]) [data-slash]");
  if (f) { e.preventDefault(); f.focus(); f.select?.(); }
});

// ------------------------------------------------------------------ reader
const iframe = $("#doc"), stage = $("#stage"), layer = $("#doc-layer");
const marksCv = $("#marks"), liveCv = $("#lens"), caption = $("#caption");

// report wording in the language of the analysis (web/i18n.js)
const L = () => REPORT[state.analysis?.lang] || REPORT.en;

// pacing: base seconds per stop, compressed for long documents, never by skipping figures
const BASE = { fig: 0.28, key: 0.7, head: 0.45, walk: 0.034, minHop: 0.12, maxHop: 1.4 };
// about a fifth of a second a figure: slow enough to read each one in the glass
const targetSeconds = (n) => Math.max(12, Math.min(120, 6 + n * 0.2));
const KEY_DWELL = 0.9;    // a headline figure stays in the glass long enough to read, however fast the pace
const HEADLINE = new Set(["revenue", "net_income", "eps_diluted", "cfo"]);
const headline = (s) => s.type === "f" && s.fact.key && s.fact.role === "cur" && HEADLINE.has(s.fact.metric);
const smooth = (u) => u * u * (3 - 2 * u);
const easeOut = (u) => 1 - (1 - u) ** 3;
const SEC_DOC = /^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/\d+\/\d{18}\/[\w.-]+$/;

// ---- the pill, its menus and the keys
$("#play").addEventListener("click", () => state.director?.toggle());
$("#restart").addEventListener("click", () => state.director?.restart());
$("#back").addEventListener("click", () => goHome());
$("#open-sheet").addEventListener("click", () => openSheet(!sheetOpen()));
$("#sheet-close").addEventListener("click", () => openSheet(false));
$("#dl-menu").addEventListener("click", (e) => {
  const b = e.target.closest("[data-fmt]");
  if (b && state.analysis) downloadReport(state.analysis, b.dataset.fmt);
  if (e.target.closest("#dl-orig")) downloadOriginal($("#dl-orig"));
});
$("#pages-pop").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-n]");
  if (b) state.director?.goPage(+b.dataset.n);
});

const MENUS = [["#download", "#dl-menu"], ["#more", "#more-menu"], ["#pagebtn", "#pages-pop"]];
function setMenu(btn, menu, open) {
  $(menu).hidden = !open;
  $(btn).setAttribute("aria-expanded", String(open));
}
function closeMenus() { for (const [b, m] of MENUS) setMenu(b, m, false); }
const menuOpen = () => MENUS.some(([, m]) => !$(m).hidden);
document.addEventListener("click", (e) => {
  const mine = MENUS.find(([b]) => e.target.closest(b));
  if (mine) {
    const open = $(mine[1]).hidden;
    closeMenus(); setMenu(...mine, open);
  } else if (!e.target.closest(".pop") || e.target.closest(".mi, .pages button")) closeMenus();
});

const sheetEl = $("#sheet");
const sheetOpen = () => sheetEl.classList.contains("open");
function openSheet(on, { top = false } = {}) {
  sheetEl.classList.toggle("open", on);
  $("#open-sheet").setAttribute("aria-expanded", String(on));
  if (on && top) $("#sx-body").scrollTop = 0;
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (document.querySelector("dialog[open]")) return;
    if (menuOpen()) closeMenus(); else openSheet(false);
    return;
  }
  if (e.target.closest("input, select, textarea, dialog") || e.metaKey || e.ctrlKey || e.altKey || $("#reader").hidden || narrow.matches) return;
  if (e.key === " " && !e.target.closest("button, a")) { e.preventDefault(); state.director?.toggle(); }   // on a button, Space presses it
  else if (e.key === "s" || e.key === "S") openSheet(!sheetOpen());
});

// ------------------------------------------------------------------ AI context
// The figures are read by rules; on request the AI puts them in context with the user's notes and the latest news.
// The context is the user's own, kept apart from the analysis. It runs while the reading goes on; the sheet shows the result.

async function openContext() {
  await refreshStatus();
  const on = !!state.status?.ai;
  $("#ctx-noai").hidden = on; $("#ctx-form").hidden = !on; $("#ctx-run").hidden = !on;
  $("#ctx-notes").value = state.context?.notes ?? $("#ctx-notes").value;
  if (!$("#ctx").open) $("#ctx").showModal();
}
$("#ctx-open").addEventListener("click", openContext);
$("#ctx-settings").addEventListener("click", () => { $("#ctx").close(); openSettings(); });

// the user's context of this analysis (404: none yet)
async function loadContext(a) {
  let c = null;
  try { c = await api(`/api/doc/${a.id}/context`); } catch (err) { if (err.status !== 404) return; }
  if (state.analysis?.id !== a.id) return;                // another document was opened meanwhile
  state.context = c;
  if (c) showReading(c);
  else { $("#r-reading").hidden = true; $("#r-reading").innerHTML = ""; }
  renderCard();                                           // its footer names the AI now
}

$("#ctx-run").addEventListener("click", async () => {
  const a = state.analysis;
  if (!a) return;
  $("#ctx").close();
  const status = $("#r-ctx-status"), btn = $("#ctx-open");
  status.classList.remove("error"); status.textContent = tr("ctx_wait"); status.hidden = false; btn.disabled = true;
  openSheet(true, { top: true });
  try {
    const { job } = await postJSON("/api/context", { id: a.id, notes: $("#ctx-notes").value.trim(), web: $("#ctx-web").checked });
    for (;;) {
      const j = await api("/api/job/" + job);
      status.textContent = j.step;
      if (j.status === "error") throw new Error(j.error);
      if (j.status === "done") break;
      await sleep(600);
    }
    const c = await api(`/api/doc/${a.id}/context`);
    if (state.analysis?.id !== a.id) return;
    status.hidden = true;
    state.context = c;
    showReading(c);
    renderCard();
    openSheet(true, { top: true });
  } catch (err) {
    status.textContent = err.message; status.classList.add("error");
  } finally { btn.disabled = false; }
});

$("#lang2").addEventListener("change", async () => {
  const a = state.analysis, lang = $("#lang2").value;
  if (!a) return;
  $("#opt-lang").value = lang;
  if (a.lang === lang) return;
  state.director?.stop();
  show("loading"); loadingReset(tr("relang", NATIVE[lang] || lang));
  try { const { job } = await postJSON("/api/relang", { id: a.id, lang }); await follow(job); } catch (err) { loadingError(err); }
});

async function openAnalysis(id, { push = true, page = 0 } = {}) {
  const a = await api("/api/doc/" + id);
  state.director?.dispose(); state.director = null;
  state.analysis = a; state.context = null;
  remember(a);
  const path = `/a/${id}` + (page ? `?p=${page}` : "");
  if (push && location.pathname + location.search !== path) history.pushState({ id }, "", path);
  show("reader");
  openSheet(false);
  $("#lang2").value = a.lang || "en";
  $("#sx-title").textContent = a.title;
  $("#sx-sub").textContent = a.subtitle;
  $("#r-other-title").textContent = L().other;
  $("#r-warn").textContent = (a.warnings || []).join(" ");
  $("#sx-card").hidden = true; $("#sx-card").innerHTML = "";
  $("#r-reading").hidden = true; $("#r-reading").innerHTML = "";
  $("#r-ctx-status").hidden = true; $("#ctx-notes").value = "";
  $("#dl-orig").hidden = !SEC_DOC.test(a.source || "");
  $("#dl-orig").dataset.orig = `/api/original?${new URLSearchParams({ url: a.source || "" })}`;
  loadContext(a);                                         // the user's context, if asked for earlier
  if (narrow.matches) {
    showStatic(a);
    // a page cited elsewhere (a comparison): its table in view
    if (page) requestAnimationFrame(() => $("#sx-tables").querySelector(`[data-page="${page}"]`)?.scrollIntoView({ block: "start" }));
    return;
  }
  await new Promise((res) => { iframe.onload = res; iframe.src = `/api/doc/${id}/view`; });
  if (state.analysis !== a) return;                    // another address was opened meanwhile
  state.director = new Director(a);
  state.director.restart();
  if (page) { state.director.stop(); state.director.goPage(page); }     // a page cited elsewhere: the lens waits on it
}

// a window that crosses 960 px changes how the analysis is shown
narrow.addEventListener("change", () => {
  if (state.analysis && !$("#reader").hidden) openAnalysis(state.analysis.id, { push: false }).catch((err) => toast(err.message));
});

// page numbers as printed in the document ("F-7", "22") when known, else the page's position
function pageLabel(n) {
  return state.analysis?.page_labels?.[n] || state.analysis?.page_labels?.[String(n)] || n;
}

function fmtPages(pages) {
  if (!pages?.length) return "";
  const T = L();
  return esc(T.pg(pages.map(pageLabel).join(", "), pages.length > 1));      // goes into innerHTML
}

// ------------------------------------------------------------------ the statements, in the sheet
// every page with statement lines gets its table; a figure shows as a short grey line until it is read, and "p. 42"
// moves the lens to it. Figures that have no line in a table are listed apart.

class Statements {
  constructor(a, planned, linked) {
    const T = L();
    this.cells = new Map(); this.listed = new Set(); this.cur = null;
    const has = (f) => f !== null && planned.has(String(f));
    $("#sx-tables").innerHTML = a.pages.map((p) => {
      const rows = (a.rows[p.n] || []).filter((r) => r.cells.some(has));
      if (!rows.length) return "";
      const cols = a.cols[p.n] || [T.value], cite = esc(T.pg(pageLabel(p.n)));
      return `<section data-page="${p.n}"><h3>${esc(p.title)} <small>· ${cite}</small></h3><table class="st">` +
        `<thead><tr><th></th>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}<th></th></tr></thead><tbody>` +
        rows.map((r) => {
          const first = r.cells.find(has);
          return `<tr><th scope="row">${esc(r.label)}</th>${r.cells.map((f) => has(f) ? `<td class="wait" data-f="${esc(f)}"></td>` : "<td></td>").join("")}` +
            `<td class="cite">${linked ? `<button type="button" data-fid="${esc(first)}">${cite}</button>` : cite}</td></tr>`;
        }).join("") + `</tbody></table></section>`;
    }).join("");
    for (const td of $("#sx-tables").querySelectorAll("td[data-f]")) this.cells.set(td.dataset.f, td);
    $("#r-other-list").innerHTML = ""; $("#r-other").hidden = true;
  }

  // a figure is read: its value appears on its line, which becomes the current one
  read(id, f, page, hot) {
    const td = this.cells.get(String(id));
    if (td) {
      td.textContent = f.value_fmt; td.classList.remove("wait");
      if (hot) this.mark(td.parentElement);
      return;
    }
    // the same line is often printed in the summary, the MD&A and the statements: list it once
    const k = `${f.label}|${f.period || ""}|${f.value_fmt}`;
    if (this.listed.has(k)) return;
    this.listed.add(k);
    const li = document.createElement("li");
    li.innerHTML = `<span>${esc(f.label)}${f.period ? `<small>${esc(f.period)}</small>` : ""}</span><b>${esc(f.value_fmt)}</b><i>${esc(L().pg(pageLabel(page)))}</i>`;
    const list = $("#r-other-list");
    list.prepend(li);
    $("#r-other").hidden = false;
    while (list.children.length > 400) list.lastChild.remove();
  }

  mark(tr) {
    this.cur?.classList.remove("cur");
    this.cur = tr;
    tr?.classList.add("cur");
  }

  // the sheet opens on the line being read, or on the page's table
  reveal(s) {
    const td = s.type === "f" && this.cells.get(String(s.id));
    if (td) { this.mark(td.parentElement); td.parentElement.scrollIntoView({ block: "center" }); return; }
    $("#sx-tables").querySelector(`[data-page="${s.page}"]`)?.scrollIntoView({ block: "start" });
  }
}

$("#sx-tables").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-fid]");
  if (!b || !state.director) return;
  openSheet(false);
  state.director.stop();
  state.director.goFigure(b.dataset.fid);
});

// a phone, or a narrow window: the statements with their page citations, the result card, no lens
function showStatic(a) {
  const ids = Object.keys(a.facts);
  const st = new Statements(a, new Set(ids), false);
  for (const id of ids.reverse()) st.read(id, a.facts[id], a.facts[id].page, false);
  $("#sx-card").hidden = false;
  renderCard();
}

class Director {
  constructor(a) {
    this.a = a;
    this.doc = iframe.contentDocument;
    this.raf = 0;
    this.playing = false;
    this.measure();
    this.lens = new Lens(this.U);
    this.ro = new ResizeObserver(() => this.relayout());
    this.ro.observe(stage);
    stage.addEventListener("click", this.pick = (e) => this.onPick(e));
    caption.addEventListener("click", this.onCaption = () => this.openCaption());
  }

  dispose() {
    this.stop();
    this.ro.disconnect();
    stage.removeEventListener("click", this.pick);
    caption.removeEventListener("click", this.onCaption);
    caption.hidden = true;
  }

  measure() {
    const d = this.doc, root = d.documentElement;
    const main = d.getElementById("sa-doc");
    this.docW = Math.max(main.scrollWidth, root.scrollWidth);
    iframe.style.width = this.docW + "px";
    this.docH = root.scrollHeight;
    iframe.style.height = this.docH + "px";
    this.docH = root.scrollHeight;
    iframe.style.height = this.docH + "px";
    this.textScale();
    this.buildStops();
  }

  // the size of the document's text (the median line height) sets the size of the lens and of the marks
  textScale() {
    const d = this.doc, root = d.getElementById("sa-doc");
    const walker = d.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => n.parentElement && n.parentElement.closest("style,script,.sa-pnum") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT,
    });
    const range = d.createRange(), hs = [];
    let node;
    while ((node = walker.nextNode()) && hs.length < 4000) {
      if (!node.data.trim()) continue;
      range.selectNodeContents(node);
      const r = range.getClientRects()[0];
      if (r && r.width >= 1 && r.height >= 1) hs.push(r.height);
    }
    hs.sort((p, q) => p - q);
    this.U = Math.max(0.45, Math.min(2.2, (hs.length ? hs[hs.length >> 1] : 16) / 16));
  }

  relayout() {
    const W = stage.clientWidth, H = stage.clientHeight, dpr = devicePixelRatio || 1;
    if (W < 40 || H < 40) return;          // the reader is hidden (another screen): nothing to draw, and no scale below zero
    for (const cv of [marksCv, liveCv]) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
    const pageW = Math.max(...[...this.doc.querySelectorAll(".sa-page")].map((p) => p.getBoundingClientRect().width), 600);
    this.scale = Math.min(1.15, (W - 24) / pageW);
    this.W = W; this.H = H; this.dpr = dpr;
    if (!this.playing && this.timeline) this.frame(performance.now(), true);
  }

  rectOf(el) {
    const r = el.getBoundingClientRect();
    return { x: r.left, y: r.top, w: r.width, h: r.height };
  }

  buildStops() {
    const a = this.a, stops = [];
    this.lanes = {};
    for (const sec of this.doc.querySelectorAll(".sa-page")) {
      const n = +sec.dataset.page;
      const pr = this.rectOf(sec);
      this.lanes[n] = pr.x + pr.w / 2;
      const items = [];
      for (const el of sec.querySelectorAll("[data-h]")) {
        const range = this.doc.createRange();
        range.selectNodeContents(el);
        const rr = range.getBoundingClientRect(), r = { x: rr.left, y: rr.top, w: rr.width, h: rr.height };
        if (r.w > 2 && r.h > 2) items.push({ type: "h", el, r, text: el.textContent.trim(), page: n });
      }
      for (const el of sec.querySelectorAll("[data-f]")) {
        const f = a.facts[el.dataset.f];
        if (!f) continue;
        const r = this.rectOf(el);
        if (r.w < 2 || r.h < 2) continue;
        items.push({ type: "f", el, r, id: el.dataset.f, fact: f, page: n });
      }
      // reading order: rows top to bottom, left to right within a row
      items.sort((p, q) => (Math.abs(p.r.y - q.r.y) < 6 ? p.r.x - q.r.x : p.r.y - q.r.y));
      if (!items.length) items.push({ type: "page", r: this.rectOf(sec), page: n });
      items[0].first = true;
      stops.push(...items);
    }
    this.allStops = stops;
  }

  // every figure is visited; the pace adapts to how many there are
  plan() {
    const stops = this.allStops;
    const pts = stops.map((s) => this.anchor(s));
    const dwell = (s) => s.type === "h" || s.type === "page" ? BASE.head : s.fact.key ? BASE.key : BASE.fig;
    this.start0 = { x: pts[0].x - 40 * this.U, y: pts[0].y - 120 * this.U };
    let prev = this.start0;
    const hops = stops.map((s, i) => {
      const d = Math.hypot(pts[i].x - prev.x, pts[i].y - prev.y);
      prev = pts[i];
      return [Math.min(BASE.maxHop, Math.max(BASE.minHop, BASE.walk * Math.sqrt(d))), dwell(s)];
    });
    const natural = hops.reduce((t, [p, q]) => t + p + q, 0);
    const figures = stops.filter((s) => s.type === "f").length;
    const k = Math.max(0.03, Math.min(1, targetSeconds(figures) / natural));
    let t = 0;
    this.timeline = stops.map((s, i) => {
      const stay = headline(s) ? Math.max(KEY_DWELL, hops[i][1] * k) : hops[i][1] * k;
      const seg = { s, p: pts[i], t0: t, t1: t + hops[i][0] * k, t2: t + hops[i][0] * k + stay };
      t = seg.t2;
      return seg;
    });
    this.planned = new Set(stops.filter((x) => x.type === "f").map((x) => String(x.id)));
    this.total = t;
    const mul = Math.min(5, 1 / Math.sqrt(k));
    this.pace = { k, mul, cam: Math.min(14, 4 * mul) };
    this.lens.speed = mul;
  }

  // the ring is centred on what it reads
  anchor(s) {
    if (s.type === "page") return { x: s.r.x + 90 * this.U, y: s.r.y + 60 * this.U };
    const w = s.type === "h" ? Math.min(s.r.w, 2 * this.lens.R) : s.r.w;      // a long heading: its start
    return { x: s.r.x + w / 2, y: s.r.y + s.r.h / 2 };
  }

  // nothing read yet: the marks, the sheet's tables, the counters, the list of pages
  reset() {
    this.idx = -1; this.marks = []; this.cur = null; this.done = false;
    this.lens.show(null);
    this.count = 0; this.page = null;
    $("#sx-card").hidden = true; $("#sx-card").innerHTML = "";
    this.st = new Statements(this.a, this.planned, true);
    caption.hidden = true;
    $("#pagebtn").textContent = "";
    const withFigures = new Set(this.allStops.filter((s) => s.type === "f").map((s) => s.page));
    $("#pages-pop").innerHTML = `<div class="pages">${this.a.pages.filter((p) => withFigures.has(p.n)).map((p) =>
      `<button type="button" class="wait" data-n="${p.n}">${esc(pageLabel(p.n))}</button>`).join("")}</div>`;
    this.progress();
  }

  progress() {
    const n = this.count, m = this.planned.size;
    $("#r-counter").innerHTML = L().counter(`<b>${n.toLocaleString(L().locale)}</b>`, m.toLocaleString(L().locale));
    $("#progress-fill").style.width = (m ? 100 * n / m : 0) + "%";
  }

  setPlay() {
    const b = $("#play");
    b.dataset.state = this.playing ? "pause" : "play";
    b.setAttribute("aria-label", tr(this.playing ? "pause" : this.done ? "replay" : "play"));
  }

  restart() {
    this.stop();
    openSheet(false);
    this.relayout();
    this.plan();
    this.reset();
    this.clock = 0;
    this.cam = { x: 0, y: Math.max(0, this.start0.y - 200) };
    this.lens.place(this.start0.x, this.start0.y);
    this.playing = true;
    this.setPlay();
    this.last = performance.now();
    this.raf = requestAnimationFrame((t) => this.frame(t));
  }

  // jump to a stop: everything before it is read, the lens stands on it
  jump(i) {
    this.reset();
    for (let k = 0; k <= i; k++) { this.clock = this.timeline[k].t1; this.idx = k; this.arrive(this.timeline[k]); }
    for (const m of this.marks) { m.t -= 10; if (m.t1 !== undefined) m.t1 -= 10; }       // fully drawn, whatever the clock
    const g = this.timeline[i];
    this.lens.place(g.p.x, g.p.y);
    cancelAnimationFrame(this.raf);
    this.frame(performance.now(), true);
    this.setPlay();
  }

  goPage(n) {
    const i = this.timeline.findIndex((g) => g.s.page === n);
    if (i >= 0) this.jump(i);
  }

  goFigure(id) {
    const i = this.timeline.findIndex((g) => g.s.type === "f" && String(g.s.id) === String(id));
    if (i >= 0) this.jump(i);
  }

  // a figure already read, clicked on the page: the lens goes to it
  onPick(e) {
    if (e.target.closest(".caption") || !this.marks) return;
    const b = stage.getBoundingClientRect();
    const x = (e.clientX - b.left) / this.scale + this.cam.x, y = (e.clientY - b.top) / this.scale + this.cam.y;
    const mk = this.marks.find((m) => x >= m.r.x - 2 && x <= m.r.x + m.r.w + 2 && y >= m.r.y && y <= m.r.y + m.r.h);
    if (mk) { this.stop(); this.jump(mk.i); }
  }

  openCaption() {
    openSheet(true);
    if (this.capStop) this.st.reveal(this.capStop);
  }

  // a new theme while paused: draw once more with its colours
  redraw() {
    if (!this.playing && this.timeline) this.frame(performance.now(), true);
  }

  stop() {
    cancelAnimationFrame(this.raf);
    this.playing = false;
    this.setPlay();
  }

  toggle() {
    if (this.done) return this.restart();
    if (this.playing) return this.stop();
    this.playing = true; this.setPlay();
    this.last = performance.now();
    this.raf = requestAnimationFrame((t) => this.frame(t));
  }

  bodyAt(t) {
    const tl = this.timeline;
    let prev = this.start0;
    for (let i = 0; i < tl.length; i++) {
      const g = tl[i];
      if (t < g.t0) return prev;
      if (t < g.t1) {
        const e = smooth((t - g.t0) / (g.t1 - g.t0));
        return { x: prev.x + (g.p.x - prev.x) * e, y: prev.y + (g.p.y - prev.y) * e };
      }
      if (t < g.t2) return g.p;
      prev = g.p;
    }
    return prev;
  }

  frame(now, still = false) {
    const dt = still ? 0 : Math.min(0.05, (now - this.last) / 1000);
    this.last = now;
    if (!still) this.clock += dt;
    const t = this.clock;

    while (this.timeline && this.idx + 1 < this.timeline.length && t >= this.timeline[this.idx + 1].t1) {
      this.idx++;
      this.arrive(this.timeline[this.idx]);
    }
    const goal = this.bodyAt(t);
    if (!still) this.lens.update(goal, dt);

    // the camera follows the lens down the page, and stays on the middle of the page sideways
    const s = this.scale, vw = this.W / s, vh = this.H / s;
    const tx = Math.max(0, Math.min(this.docW - vw, (this.lanes[this.page] ?? this.lens.x) - vw * 0.5));
    const ty = Math.max(0, Math.min(this.docH - vh, this.lens.y - vh * 0.42));
    const k = still || reduced ? 1 : Math.min(1, dt * this.pace.cam);
    this.cam.x += (Math.max(0, tx) - this.cam.x) * k;
    this.cam.y += (ty - this.cam.y) * k;
    if (this.docW * s <= this.W) this.cam.x = -(this.W / s - this.docW) / 2;
    layer.style.transform = `scale(${s}) translate(${-this.cam.x}px, ${-this.cam.y}px)`;

    this.draw();

    if (!this.done && this.timeline && t > this.total + 0.6) {
      this.done = true;
      if (this.cur) { this.cur.t1 = t; this.cur = null; }
      this.finale();
    }
    if (this.playing) this.raf = requestAnimationFrame((tt) => this.frame(tt));
  }

  // a stop is reached: the figure becomes the live selection, the previous one settles into the read tint,
  // and the caption names it
  arrive(g) {
    const s = g.s, now = this.clock;
    if (s.first && s.page !== this.page) this.enterPage(s.page);
    if (this.cur) this.cur.t1 = now;
    this.cur = null;
    this.caption(s);
    if (s.type !== "f") { this.lens.show(null); return; }
    // the figure in its own type; on a scanned or PDF page the words over the picture are transparent: dark ink
    const cs = this.doc.defaultView.getComputedStyle(s.el), clear = /^rgba\(.*,\s*0(\.0+)?\)$|^transparent$/;
    this.lens.show(s.el.textContent.trim(), { fontStyle: cs.fontStyle, fontWeight: cs.fontWeight,
      fontFamily: cs.fontFamily, size: parseFloat(cs.fontSize) || 14, color: clear.test(cs.color) ? "#111" : cs.color });
    this.cur = { r: s.r, t: now, i: this.idx };
    this.marks.push(this.cur);
    this.count++;
    this.progress();
    this.st.read(s.id, s.fact, s.page, true);
  }

  enterPage(n) {
    this.page = n;
    $("#pagebtn").textContent = tr("page_of", pageLabel(n), this.a.total_pages);
    let before = true;
    for (const b of $("#pages-pop").querySelectorAll("button")) {
      const here = +b.dataset.n === n;
      if (here) before = false;
      b.classList.toggle("wait", !here && !before);
      if (here) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    }
  }

  // "Net income, FY2022 · 4,491,924 · p. 42": the figure as printed, and its page
  caption(s) {
    this.capStop = s;
    caption.hidden = s.type === "page";
    if (caption.hidden) return;
    const f = s.fact;
    caption.querySelector(".what").textContent = s.type === "f" ? f.label + (f.period ? `, ${f.period}` : "") : s.text;
    caption.querySelector(".val").textContent = s.type === "f" ? s.el.textContent.trim() : "";
    caption.querySelector(".val").hidden = s.type !== "f";
    caption.querySelector(".pg").textContent = L().pg(pageLabel(s.page));
    this.capSize = { w: caption.offsetWidth, h: caption.offsetHeight };
  }

  // The figures read stay marked on the page: the highlighter's stroke runs under the live one (and under its
  // enlarged copy in the glass), then settles into a lighter tint, so every figure read remains marked.
  draw() {
    const s = this.scale, dpr = this.dpr, now = this.clock;
    const set = (ctx) => { ctx.setTransform(dpr * s, 0, 0, dpr * s, -this.cam.x * s * dpr, -this.cam.y * s * dpr); };
    const sweep = Math.max(0.12, 0.42 / (this.pace?.mul || 1)), settle = 0.55;
    const top = this.cam.y - 60, bottom = this.cam.y + this.H / s + 60;
    const grown = (mk) => reduced ? 1 : easeOut(Math.min(1, (now - mk.t) / sweep));

    // on the page (multiplied, so the print stays black)
    const m = marksCv.getContext("2d");
    m.setTransform(1, 0, 0, 1, 0, 0);
    m.clearRect(0, 0, marksCv.width, marksCv.height);
    set(m);
    for (const mk of this.marks) {
      const r = mk.r;
      if (r.y > bottom || r.y + r.h < top) continue;
      const rest = mk === this.cur ? 0 : smooth(Math.min(1, (now - (mk.t1 ?? mk.t)) / settle));
      m.fillStyle = `rgba(${PAGE.rgb}, ${PAGE.live + (PAGE.read - PAGE.live) * rest})`;
      stroke(m, r.x - 2, r.y + 1, (r.w + 4) * grown(mk), r.h - 1);
    }

    // above the page: the lens
    const c = liveCv.getContext("2d");
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, liveCv.width, liveCv.height);
    set(c);
    this.lens.mark = this.cur ? grown(this.cur) : 1;
    this.lens.draw(c, 1 / s, dpr);

    // the caption hangs under the lens and follows it; near the bottom edge it goes above
    if (!caption.hidden && this.capSize) {
      const { w, h } = this.capSize, R = this.lens.radius() * s + 2;
      const cx = (this.lens.x - this.cam.x) * s, cy = (this.lens.y - this.cam.y) * s;
      const x = Math.max(8, Math.min(this.W - w - 8, cx - w / 2));
      const y = cy + R + 10 + h > this.H - 90 ? cy - R - 10 - h : cy + R + 10;
      caption.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
    }
  }

  // the reading is over: the result card opens in the sheet
  finale() {
    caption.hidden = true;
    this.stop();
    renderCard();
    openSheet(true, { top: true });
  }
}

// the user's AI context, in the sheet: kind of document, summary, key points by theme, the news with its links
function showReading(r) {
  const T = L(), el = $("#r-reading");
  const news = r.news || [];
  const cite = (ids) => (ids || []).filter((i) => news[i]).map((i) => `<sup><a href="#ctx-n${i}">[${i + 1}]</a></sup>`).join("");
  el.innerHTML = `<h3>${esc(T.understood)}${r.doc_type ? ` · <span>${esc(r.doc_type)}</span>` : ""}</h3>` +
    (r.notes ? `<p class="notes"><b>${esc(T.notes)}:</b> ${esc(r.notes)}</p>` : "") +
    (r.summary ? `<p class="sum">${esc(r.summary)}</p>` : "") +
    (r.sections || []).map((s) => `<h4>${esc(s.title)}</h4><ul>${s.points.map((p) =>
      `<li>${esc(p.text)} <span class="pg">${fmtPages(p.pages)}</span>${cite(p.news)}</li>`).join("")}</ul>`).join("") +
    (news.length ? `<h4>${esc(T.news)}</h4><ol class="news">${news.map((n, i) =>
      `<li id="ctx-n${i}"><a href="${esc(n.url)}" target="_blank" rel="noopener noreferrer">${esc(n.title)}</a>` +
      ` <span class="src">${esc([n.source, n.date].filter(Boolean).join(" · "))}</span>` +
      (n.summary ? `<br>${esc(n.summary)}` : "") + `</li>`).join("")}</ol>` : "") +
    (r.web === false ? `<p class="pg">${esc(T.no_news)}</p>` : "");
  el.hidden = false;
}

// the result card: once the reading is over (or at once, with no lens)
function renderCard() {
  const d = state.director, a = state.analysis;
  if (!a || !(narrow.matches || d?.done)) return;
  $("#sx-card").hidden = false;
  $("#sx-card").innerHTML = cardHTML(a, narrow.matches ? Object.keys(a.facts).length : d.count);
}

function cardHTML(a, count) {
  const T = L();
  const passed = (a.checks || []).filter((c) => c.ok).length;
  const tiles = (a.card || []).map((t) => {
    const y = t.yoy_display ? `<div class="y ${t.yoy_display.startsWith("+") ? "up" : "down"}">${esc(t.yoy_display)} <span class="vs">${esc(t.vs ? T.vs(t.vs) : T.yoy)}</span></div>`
      : t.prev_display ? `<div class="was">${esc(T.was(t.prev_display))}${t.vs ? ` (${esc(t.vs)})` : ""}</div>` : "";
    return `<div class="tile"><div class="l">${esc(t.label)}</div><div class="v">${esc(t.display)}</div>` +
      (t.exact ? `<div class="x">${esc(t.exact)}</div>` : "") + y + (t.note ? `<div class="nt">${esc(t.note)}</div>` : "") +
      `<span class="pg">${fmtPages(t.pages)}</span></div>`;
  }).join("");
  const nchk = (a.checks || []).length;
  // the wording is ours (no markup in it); the numbers are wrapped in <b>
  const counts = T.read(`<b>${count.toLocaleString(T.locale)}</b>`) + " · " + (nchk ? T.checks(`<b>${passed}</b>`, nchk) : esc(T.no_checks));
  return `<div class="card"><div class="tiles">${tiles}</div>
    <ul>${(a.card_findings || []).map((f) => `<li>${esc(f.text)} <span class="pg">${fmtPages(f.pages)}</span></li>`).join("")}</ul>
    <div class="foot-note"><span>${counts}</span>
    <span>${esc(T.foot_det)}${state.context ? " · " + esc(T.foot_ai) : ""}</span></div>
    ${narrow.matches ? "" : `<button type="button" class="btn again" data-act="again">${esc(tr("see_page"))}</button>`}</div>`;
}
$("#sx-card").addEventListener("click", (e) => {
  if (e.target.closest("[data-act=again]")) state.director?.restart();
});

// ------------------------------------------------------------------ downloadable report

// the server-made file (PDF report, PowerPoint deck, Excel figures)
function downloadReport(a, fmt = "report.pdf") {
  saveFile(`/api/doc/${a.id}/${fmt}?theme=${encodeURIComponent(themeId())}`).catch((err) => {
    toast(tr("orig_failed") + " " + err.message);
  });
}

// ------------------------------------------------------------------ start

// ------------------------------------------------------------------ the other services

// what compare.js, ask.js and library.js use of this page
const ctx = {
  $, esc, tr, api, postJSON, call, failure, sleep, toast, saveFile, navigate, show, state, refreshStatus, openSettings,
  remember, rememberWork, stored, store, RECENT_KEY, WORK_KEY, COMPARE_KEY, compareList, compareHref, reportLang: () => $("#opt-lang").value,
  themeId, LANGS, NATIVE, reduced,
};
SCREENS.compare = initCompare(ctx);
SCREENS.ask = initAsk(ctx);
SCREENS.library = initLibrary(ctx);

(async () => {
  await refreshStatus();
  if (state.locked) return;
  renderRecent();
  await route();
})();
