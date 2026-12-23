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
// from 960 px up an analysis shows its pages beside the statements; below, the statements and the result card alone
const narrow = matchMedia("(max-width: 959.98px)");

// ------------------------------------------------------------------ the app on this computer

const state = { status: null, settings: null, analysis: null, context: null, view: null, st: null };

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
  if (id !== "reader" && document.body.dataset.screen === "reader") { openSheet(false); closeMenus(); }
  for (const s of document.querySelectorAll(".screen")) s.hidden = s.id !== id;
  document.body.dataset.screen = id;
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
  $("#ai-state").title = tr(on ? "ai_on" : "ai_off") + (on && state.status.ai_name ? ` (${state.status.ai_name})` : "");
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

// The top bar keeps the words that fit, whatever the language: when it is too narrow the AI's state goes first, then
// Settings, then the tabs, each down to its icon (app.css, data-tight). Measured again whenever a part changes size.
function fitBar() {
  const bar = $("header.bar"), end = bar.querySelector(".end");
  for (const level of ["", "1", "1 2", "1 2 3"]) {
    bar.dataset.tight = level;
    if (end.scrollWidth <= end.clientWidth) break;
  }
}
const barSize = new ResizeObserver(() => requestAnimationFrame(fitBar));
for (const el of [$("header.bar"), ...$("header.bar").children]) barSize.observe(el);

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

// the steps of the reading, as the server takes them: a step whose text changes only in its numbers (OCR "page 3 of
// 40") is the same step, updated in place. Nothing waits for them: the reader opens as soon as the reading is done.
function stepTo(text) {
  if (!text) return;
  const list = $("#load-steps"), last = list.lastElementChild, key = String(text).replace(/\d+/g, "#");
  if (last?.dataset.key === key) { last.querySelector("span").textContent = text; return; }
  last?.classList.add("done");
  const li = document.createElement("li");
  li.dataset.key = key;
  li.innerHTML = `<svg class="i" aria-hidden="true"><use href="#i-check"/></svg><i class="dot" aria-hidden="true"></i><span></span>`;
  li.querySelector("span").textContent = text;
  list.append(li);
}
function loadingReset(step) {
  $("#load-steps").replaceChildren(); stepTo(step);
  $("#load-bar").style.width = "2%";
  $("#load-error").hidden = true; $("#load-back").hidden = true;
}
function loadingError(err) {
  $("#load-error").textContent = err?.message || String(err); $("#load-error").hidden = false; $("#load-back").hidden = false;
  $("#load-steps").lastElementChild?.classList.add("err");
}
$("#load-back").addEventListener("click", () => goHome());

async function follow(job) {
  for (;;) {
    const j = await api("/api/job/" + job);
    stepTo(j.step);
    $("#load-bar").style.width = Math.round(j.progress * 100) + "%";
    if (j.status === "done") return openAnalysis(j.analysis_id);
    if (j.status === "error") return loadingError(j.error);
    await sleep(100);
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
const iframe = $("#doc"), stage = $("#stage"), sizer = $("#doc-size"), layer = $("#doc-layer");

// report wording in the language of the analysis (web/i18n.js)
const L = () => REPORT[state.analysis?.lang] || REPORT.en;
const SEC_DOC = /^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/\d+\/\d{18}\/[\w.-]+$/;

// ---- the pill, its menus and the keys
$("#back").addEventListener("click", () => goHome());
$("#open-sheet").addEventListener("click", () => openSheet(!sheetOpen()));
$("#sheet-close").addEventListener("click", () => openSheet(false));
$("#dl-menu").addEventListener("click", (e) => {
  const b = e.target.closest("[data-fmt]");
  if (b && state.analysis) downloadReport(state.analysis, b.dataset.fmt);
  if (e.target.closest("#dl-orig")) downloadOriginal($("#dl-orig"));
});

const MENUS = [["#download", "#dl-menu"], ["#more", "#more-menu"]];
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
  } else if (!e.target.closest(".pop") || e.target.closest(".mi")) closeMenus();
});

const sheetEl = $("#sheet");
const sheetOpen = () => sheetEl.classList.contains("open");
// instant: no slide-in, when the reader opens with it
function openSheet(on, { top = false, instant = false } = {}) {
  sheetEl.classList.toggle("instant", instant);
  sheetEl.classList.toggle("open", on);
  if (instant) { void sheetEl.offsetWidth; sheetEl.classList.remove("instant"); }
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
  if (e.key === "s" || e.key === "S") openSheet(!sheetOpen());
});

// ------------------------------------------------------------------ AI context
// The figures are read by rules; on request the AI puts them in context with the user's notes and the latest news.
// The context is the user's own, kept apart from the analysis; the sheet shows the result.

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
  show("loading"); loadingReset(tr("relang", NATIVE[lang] || lang));
  try { const { job } = await postJSON("/api/relang", { id: a.id, lang }); await follow(job); } catch (err) { loadingError(err); }
});

async function openAnalysis(id, { push = true, page = 0 } = {}) {
  const a = await api("/api/doc/" + id);
  state.view?.dispose(); state.view = null;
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
  $("#r-reading").hidden = true; $("#r-reading").innerHTML = "";
  $("#r-ctx-status").hidden = true; $("#ctx-notes").value = "";
  $("#dl-orig").hidden = !SEC_DOC.test(a.source || "");
  $("#dl-orig").dataset.orig = `/api/original?${new URLSearchParams({ url: a.source || "" })}`;
  loadContext(a);                                         // the user's context, if asked for earlier
  showAll(a, !narrow.matches);                            // every figure, the statements and the result, at once
  if (narrow.matches) {
    // a page cited elsewhere (a comparison): its table in view
    if (page) requestAnimationFrame(() => $("#sx-tables").querySelector(`[data-page="${page}"]`)?.scrollIntoView({ block: "start" }));
    return;
  }
  openSheet(true, { top: true, instant: true });
  await new Promise((res) => { iframe.onload = res; iframe.src = `/api/doc/${id}/view`; });
  if (state.analysis !== a) return;                    // another address was opened meanwhile
  state.view = new PageView(a);
  if (page) state.view.goPage(page, false);             // a page cited elsewhere (a comparison, an answer)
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
// every page with statement lines gets its table, each figure on its line as printed; on a wide screen "p. 42" takes
// the page to the figure. Figures that have no line in a table are listed apart.

class Statements {
  constructor(a, linked) {
    const T = L(), ids = new Set(Object.keys(a.facts));
    this.cells = new Map(); this.listed = new Set(); this.cur = null;
    const has = (f) => f !== null && ids.has(String(f));
    $("#sx-tables").innerHTML = a.pages.map((p) => {
      const rows = (a.rows[p.n] || []).filter((r) => r.cells.some(has));
      if (!rows.length) return "";
      const cols = a.cols[p.n] || [T.value], cite = esc(T.pg(pageLabel(p.n)));
      return `<section data-page="${p.n}"><h3>${esc(p.title)} <small>· ${cite}</small></h3><table class="st">` +
        `<thead><tr><th></th>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}<th></th></tr></thead><tbody>` +
        rows.map((r) => {
          const first = r.cells.find(has);
          return `<tr><th scope="row">${esc(r.label)}</th>${r.cells.map((f) => has(f) ? `<td data-f="${esc(f)}"></td>` : "<td></td>").join("")}` +
            `<td class="cite">${linked ? `<button type="button" data-fid="${esc(first)}">${cite}</button>` : cite}</td></tr>`;
        }).join("") + `</tbody></table></section>`;
    }).join("");
    for (const td of $("#sx-tables").querySelectorAll("td[data-f]")) this.cells.set(td.dataset.f, td);
    $("#r-other-list").innerHTML = ""; $("#r-other").hidden = true;
  }

  // a figure: its value as printed on its line, else in the list of other figures
  put(id, f, page) {
    const td = this.cells.get(String(id));
    if (td) { td.textContent = f.value_fmt; return; }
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

  // a figure clicked on the page: its line, in view
  reveal(id) {
    const td = this.cells.get(String(id));
    if (!td) return;
    this.mark(td.parentElement);
    td.parentElement.scrollIntoView({ block: "center" });
  }
}

$("#sx-tables").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-fid]");
  if (!b || !state.view) return;
  state.st?.mark(b.closest("tr"));
  state.view.goFigure(b.dataset.fid);
});

// every figure, the statements and the result card, as soon as the analysis opens
function showAll(a, linked) {
  const ids = Object.keys(a.facts);
  const st = state.st = new Statements(a, linked);
  for (const id of ids.reverse()) st.put(id, a.facts[id], a.facts[id].page);
  renderCard();
}

// ------------------------------------------------------------------ the page
// The original pages, scaled to the space left of the sheet, and scrolled by the reader. Every figure read is tinted on
// the page at once; a line of the statements scrolls the page to its figure, which flashes; a figure clicked on the
// page shows its line. The tint is the page's own CSS (the document is same-origin), so it needs no drawing.

const PAGE_CSS = `[data-f].fm{background-color:rgba(${PAGE.rgb},${PAGE.read});mix-blend-mode:multiply;border-radius:2px}
[data-f].fm.fl{animation:fl .6s ease-out}
@keyframes fl{from{background-color:rgba(${PAGE.rgb},${PAGE.live});box-shadow:0 0 0 4px rgba(${PAGE.rgb},.25)}}`;

class PageView {
  constructor(a) {
    this.a = a; this.doc = iframe.contentDocument; this.s = 0;
    const css = this.doc.createElement("style");
    css.textContent = PAGE_CSS;
    (this.doc.head || this.doc.documentElement).append(css);
    this.els = []; this.figs = new Map();
    for (const el of this.doc.querySelectorAll("[data-f]")) {
      if (!a.facts[el.dataset.f]) continue;
      el.classList.add("fm");
      this.els.push(el);
      if (!this.figs.has(el.dataset.f)) this.figs.set(el.dataset.f, el);
    }
    this.measure();
    this.relayout();
    this.ro = new ResizeObserver(() => this.relayout());
    this.ro.observe(stage);
    stage.addEventListener("click", this.pick = (e) => this.onPick(e));
  }

  dispose() {
    this.ro.disconnect();
    stage.removeEventListener("click", this.pick);
  }

  // the document at its own size; the frame is as large as the document, so it never scrolls inside
  measure() {
    const root = this.doc.documentElement, main = this.doc.getElementById("sa-doc");
    this.docW = Math.max(main.scrollWidth, root.scrollWidth);
    iframe.style.width = this.docW + "px";
    for (let i = 0; i < 2; i++) { this.docH = root.scrollHeight; iframe.style.height = this.docH + "px"; }
    this.pageW = Math.max(600, ...[...this.doc.querySelectorAll(".sa-page")].map((p) => p.getBoundingClientRect().width));
  }

  // the pages fit the stage (the sheet open or not); the reader stays at the same place in the document
  relayout() {
    const W = stage.clientWidth;
    if (W < 40) return;                    // the reader is hidden (another screen)
    const first = !this.s, at = first ? 0 : stage.scrollTop / this.s;
    const s = this.s = Math.min(1.15, (W - 24) / this.pageW);
    layer.style.transform = `scale(${s})`;
    sizer.style.width = this.docW * s + "px";
    sizer.style.height = this.docH * s + "px";
    stage.scrollTop = at * s;
    if (first) stage.scrollLeft = Math.max(0, (sizer.offsetWidth - W) / 2);
  }

  goFigure(id) {
    const el = this.figs.get(String(id));
    if (!el) return this.goPage(this.a.facts[id]?.page);       // a figure with no place of its own: its page
    const r = el.getBoundingClientRect(), s = this.s;
    const moved = this.scroll((r.left + r.width / 2) * s - stage.clientWidth / 2, (r.top + r.height / 2) * s - stage.clientHeight * 0.4);
    const flash = () => { el.classList.remove("fl"); void el.offsetWidth; el.classList.add("fl"); };
    // the flash once the figure is in view: at the end of a smooth scroll
    if (moved && !reduced && "onscrollend" in window) stage.addEventListener("scrollend", flash, { once: true }); else flash();
  }

  goPage(n, smooth = true) {
    const p = this.doc.querySelector(`.sa-page[data-page="${Number(n)}"]`);
    if (p) this.scroll(stage.scrollLeft, p.getBoundingClientRect().top * this.s - 16, smooth);
  }

  // true when the stage has to move
  scroll(left, top, smooth = true) {
    left = Math.max(0, Math.min(left, stage.scrollWidth - stage.clientWidth));
    top = Math.max(0, Math.min(top, stage.scrollHeight - stage.clientHeight));
    if (Math.abs(left - stage.scrollLeft) < 1 && Math.abs(top - stage.scrollTop) < 1) return false;
    stage.scrollTo({ left, top, behavior: smooth && !reduced ? "smooth" : "auto" });
    return true;
  }

  // a figure clicked on the page: its line in the statements
  onPick(e) {
    const b = sizer.getBoundingClientRect(), x = (e.clientX - b.left) / this.s, y = (e.clientY - b.top) / this.s;
    const el = this.els.find((el) => {
      const r = el.getBoundingClientRect();
      return x >= r.left - 2 && x <= r.right + 2 && y >= r.top - 1 && y <= r.bottom + 1;
    });
    if (!el) return;
    openSheet(true);
    state.st?.reveal(el.dataset.f);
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

// the result card, with the analysis
function renderCard() {
  const a = state.analysis;
  if (!a) return;
  $("#sx-card").hidden = false;
  $("#sx-card").innerHTML = cardHTML(a, Object.keys(a.facts).length);
}

function cardHTML(a, count) {
  const T = L();
  const passed = (a.checks || []).filter((c) => c.ok).length;
  const tiles = (a.card || []).map((t) => {
    const y = t.yoy_display ? `<div class="y ${t.yoy_display.startsWith("+") ? "up" : "down"}">${esc(t.yoy_display)} <span class="vs">${esc(t.vs ? T.vs(t.vs) : T.yoy)}</span></div>`
      : t.prev_display ? `<div class="was">${esc(T.was(t.prev_display))}${t.vs ? ` (${esc(t.vs)})` : ""}</div>` : "";
    return `<div class="tile"><div class="l">${esc(t.label)}</div><div class="v">${esc(t.display)}</div>` +
      (t.exact ? `<div class="exact">${esc(t.exact)}</div>` : "") + y + (t.note ? `<div class="nt">${esc(t.note)}</div>` : "") +
      `<span class="pg">${fmtPages(t.pages)}</span></div>`;
  }).join("");
  const nchk = (a.checks || []).length;
  // the wording is ours (no markup in it); the numbers are wrapped in <b>
  const counts = T.read(`<b>${count.toLocaleString(T.locale)}</b>`) + " · " + (nchk ? T.checks(`<b>${passed}</b>`, nchk) : esc(T.no_checks));
  return `<div class="card"><div class="tiles">${tiles}</div>
    <ul>${(a.card_findings || []).map((f) => `<li>${esc(f.text)} <span class="pg">${fmtPages(f.pages)}</span></li>`).join("")}</ul>
    <div class="foot-note"><span>${counts}</span>
    <span>${esc(T.foot_det)}${state.context ? " · " + esc(T.foot_ai) : ""}</span></div></div>`;
}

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
