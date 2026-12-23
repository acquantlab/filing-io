// Compare: 2 to 8 companies side by side, on the figures the user names or picks. Every figure comes from a filing
// read by rules and links to its page. renderResult() draws a comparison; ask.js uses it for its answers too.

import { REPORT } from "./i18n.js";

const MAX = 8;

export function initCompare(ctx) {
  const { $, esc, tr, api, postJSON, sleep, toast } = ctx;
  const root = $("#compare");
  const S = { companies: [], keys: [], period: "annual", catalog: null, seq: 0, view: "table", table: null };

  root.innerHTML = `
  <div class="svc-page">
    <header class="pg-head"><h1>${esc(tr("nav_compare"))}</h1><p>${esc(tr("cmp_sub"))}</p></header>
    <section class="panel builder">
      <div class="bline">
        <h2 class="lbl">${esc(tr("cmp_companies"))}</h2>
        <div class="bcell">
          <div class="cchips" id="cmp-chips"></div>
          <div class="adder" id="cmp-adder" hidden>
            <div class="adder-field"><svg class="i" aria-hidden="true"><use href="#i-search"/></svg>
              <input id="cmp-find" type="search" autocomplete="off" spellcheck="false" placeholder="${esc(tr("cmp_add_ph"))}" aria-label="${esc(tr("cmp_add"))}"></div>
            <div class="adder-cols"><ul id="cmp-found" class="picks"></ul>
              <div><h3 class="lbl">${esc(tr("cmp_from_lib"))}</h3><ul id="cmp-lib" class="picks"></ul></div></div>
          </div>
        </div>
        <div class="seg" role="group" aria-label="${esc(tr("cmp_period"))}">
          <button type="button" data-period="annual" aria-pressed="true">${esc(tr("cmp_annual"))}</button>
          <button type="button" data-period="quarterly" aria-pressed="false">${esc(tr("cmp_quarterly"))}</button>
        </div>
      </div>
      <div class="bline">
        <h2 class="lbl">${esc(tr("cmp_figures"))}</h2>
        <div class="bcell wide">
          <div class="qfield"><svg class="i mark" aria-hidden="true"><use href="#i-search"/></svg>
            <input id="cmp-q" type="search" data-slash autocomplete="off" spellcheck="false" placeholder="${esc(tr("cmp_q_ph"))}" aria-label="${esc(tr("cmp_figures"))}" aria-controls="cmp-sugg">
            <button id="cmp-ask" type="button" class="btn pri" hidden><svg class="i" aria-hidden="true"><use href="#i-ai"/></svg><span>${esc(tr("cmp_ask_ai"))}</span></button>
          </div>
          <div id="cmp-sugg" class="sugg" hidden></div>
          <div class="groups" id="cmp-groups"></div>
          <div class="fchips" id="cmp-keys"></div>
        </div>
      </div>
    </section>
    <section id="cmp-result" class="result" aria-live="polite"></section>
  </div>`;

  const chipsEl = $("#cmp-chips"), keysEl = $("#cmp-keys"), resEl = $("#cmp-result"), qEl = $("#cmp-q");
  const label = (k) => S.catalog?.metrics.find((m) => m.key === k)?.label || k;

  async function catalog() {
    if (!S.catalog) S.catalog = await api("/api/compare/catalog");
    $("#cmp-groups").innerHTML = `<span class="lbl">${esc(tr("cmp_groups"))}</span>` + S.catalog.groups.map((g) =>
      `<button type="button" class="chip" data-group="${esc(g.id)}">${esc(g.label)}</button>`).join("");
    return S.catalog;
  }

  // ---- the companies
  function chipHTML(c, i) {
    const state = c.state === "ready" ? "" : c.state === "error" ? `<span class="st err">${esc(c.error || "")}</span>` :
      `<span class="st"><i class="spin" aria-hidden="true"></i>${esc(tr("cmp_reading", Math.round((c.progress || 0) * 100)))}</span>`;
    return `<span class="cchip ${c.state}" title="${esc(c.state === "error" ? c.error : c.title || c.ref)}">` +
      `<b>${esc(c.title || c.ref.replace(/^id:/, ""))}</b>${state}` +
      (c.state === "error" ? `<button type="button" class="link" data-retry="${i}">${esc(tr("cmp_retry"))}</button>` : "") +
      `<button type="button" class="x" data-drop="${i}" aria-label="${esc(tr("cmp_remove", c.title || c.ref))}"><svg class="i"><use href="#i-x"/></svg></button></span>`;
  }
  function drawChips() {
    chipsEl.innerHTML = S.companies.map(chipHTML).join("") +
      (S.companies.length < MAX ? `<button type="button" class="addc" id="cmp-add" aria-expanded="${!$("#cmp-adder").hidden}">` +
        `<svg class="i" aria-hidden="true"><use href="#i-plus"/></svg>${esc(tr("cmp_add"))}</button>` : `<span class="note">${esc(tr("cmp_max"))}</span>`);
  }

  function addCompany(ref) {
    ref = String(ref).trim();
    if (!ref) return;
    const same = (c) => c.ref.toUpperCase() === ref.toUpperCase();
    if (S.companies.some(same)) return;
    if (S.companies.length >= MAX) { toast(tr("cmp_max")); return; }
    const c = { ref, state: "reading", progress: 0.02 };
    S.companies.push(c);
    read(c);
    changed();
  }

  async function read(c) {
    const seq = (c.seq = (c.seq || 0) + 1);
    c.state = "reading"; c.progress = 0.02; c.error = ""; c.id = null;
    drawChips();
    try {
      if (c.ref.startsWith("id:")) {
        c.id = c.ref.slice(3);
      } else {
        const { job } = await postJSON("/api/analyze", { kind: "sec", query: c.ref, form: S.period === "quarterly" ? "10-Q" : "", lang: ctx.reportLang() });
        for (;;) {
          const j = await api("/api/job/" + job);
          if (c.seq !== seq || !S.companies.includes(c)) return;
          c.progress = j.progress;
          if (j.status === "error") throw new Error(j.error);
          if (j.status === "done") { c.id = j.analysis_id; break; }
          drawChips();
          await sleep(400);
        }
      }
      c.state = "ready";
    } catch (err) {
      if (c.seq !== seq) return;
      c.state = "error"; c.error = err.message;
    }
    drawChips();
    refresh();
  }

  // ---- the figures
  function drawKeys() {
    keysEl.innerHTML = S.keys.map((k) => `<span class="fchip">${esc(label(k))}<button type="button" class="x" data-unkey="${esc(k)}" ` +
      `aria-label="${esc(tr("cmp_remove", label(k)))}"><svg class="i"><use href="#i-x"/></svg></button></span>`).join("") +
      (S.keys.length > 1 ? `<button type="button" class="link" id="cmp-clear">${esc(tr("cmp_clear"))}</button>` : "");
  }
  function addKeys(keys) {
    for (const k of keys) if (!S.keys.includes(k) && S.keys.length < 20) S.keys.push(k);
    changed();
  }

  let matchTimer = 0, lastMatch = null;
  qEl.addEventListener("input", () => {
    clearTimeout(matchTimer);
    matchTimer = setTimeout(suggest, 150);
  });
  async function suggest() {
    const q = qEl.value.trim();
    if (!q) { lastMatch = null; $("#cmp-sugg").hidden = true; $("#cmp-ask").hidden = true; return; }
    const m = await api("/api/compare/match?q=" + encodeURIComponent(q));
    if (q !== qEl.value.trim()) return;
    lastMatch = m;
    const opts = [...m.keys.map((k) => ({ key: k, label: label(k), hit: true })), ...m.suggest.filter((s) => !m.keys.includes(s.key))];
    $("#cmp-sugg").innerHTML = opts.length ? opts.map((o) => `<button type="button" class="${o.hit ? "hit" : ""}" data-key="${esc(o.key)}">` +
      `<svg class="i" aria-hidden="true"><use href="#i-plus"/></svg>${esc(o.label)}</button>`).join("") :
      `<p class="note">${esc(m.question ? tr("cmp_is_q") : tr("cmp_no_match"))}</p>`;
    $("#cmp-sugg").hidden = false;
    $("#cmp-ask").hidden = !(m.question || !m.keys.length);
  }
  qEl.addEventListener("keydown", async (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); $("#cmp-sugg button")?.focus(); return; }
    if (e.key === "Escape") { $("#cmp-sugg").hidden = true; return; }
    if (e.key !== "Enter") return;
    e.preventDefault();
    clearTimeout(matchTimer);
    await suggest();
    if (lastMatch?.keys.length && !lastMatch.question) { addKeys(lastMatch.keys); qEl.value = ""; $("#cmp-sugg").hidden = true; $("#cmp-ask").hidden = true; }
    else if (lastMatch?.question) askAI();
  });
  $("#cmp-sugg").addEventListener("keydown", (e) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const bs = [...$("#cmp-sugg").querySelectorAll("button")], i = bs.indexOf(document.activeElement);
    (i + (e.key === "ArrowDown" ? 1 : -1) < 0 ? qEl : bs[Math.min(bs.length - 1, i + (e.key === "ArrowDown" ? 1 : -1))]).focus();
  });

  function askAI() {
    const ids = S.companies.filter((c) => c.state === "ready").map((c) => c.id);
    const q = new URLSearchParams({ q: qEl.value.trim() });
    if (ids.length) q.set("ids", ids.join(","));
    if (S.period === "quarterly") q.set("p", "quarterly");
    ctx.state.askNow = q.get("q");     // asked from here, so Ask asks it at once (a link alone never spends the AI)
    ctx.navigate("/ask?" + q);
  }
  $("#cmp-ask").addEventListener("click", askAI);

  // ---- adding a company: SEC search, or a document already read
  let findTimer = 0, findSeq = 0;
  async function openAdder(open) {
    $("#cmp-adder").hidden = !open;
    drawChips();
    if (!open) return;
    $("#cmp-find").value = ""; $("#cmp-found").innerHTML = "";
    $("#cmp-find").focus();
    try {
      const { items } = await api("/api/library");
      const have = new Set(S.companies.map((c) => c.id).filter(Boolean));
      const ok = items.filter((x) => x.comparable && !have.has(x.id)).slice(0, 12);
      $("#cmp-lib").innerHTML = ok.length ? ok.map((x) => `<li><button type="button" data-ref="id:${esc(x.id)}"><b>${esc(x.title)}</b>` +
        `<span>${esc(x.subtitle)}</span></button></li>`).join("") : `<li class="note">${esc(tr("cmp_lib_empty"))}</li>`;
    } catch (err) { $("#cmp-lib").innerHTML = `<li class="error">${esc(err.message)}</li>`; }
  }
  $("#cmp-find").addEventListener("input", () => { clearTimeout(findTimer); findTimer = setTimeout(find, 300); });
  $("#cmp-find").addEventListener("keydown", (e) => {
    if (e.key === "Escape") openAdder(false);
    if (e.key === "Enter") { e.preventDefault(); clearTimeout(findTimer); find(); }
  });
  async function find() {
    const q = $("#cmp-find").value.trim(), seq = ++findSeq;
    if (!q) { $("#cmp-found").innerHTML = ""; return; }
    $("#cmp-found").innerHTML = `<li class="note">${esc(tr("searching", q))}</li>`;
    try {
      const res = await api("/api/search?q=" + encodeURIComponent(q));
      if (seq !== findSeq) return;
      $("#cmp-found").innerHTML = res.sec.slice(0, 8).map((c) => `<li><button type="button" data-ref="${esc(c.ticker || String(c.cik))}">` +
        `<b>${esc(c.ticker || c.form || "")}</b><span>${esc(c.name)}</span></button></li>`).join("") || `<li class="note">${esc(tr("no_results"))}</li>`;
    } catch (err) { if (seq === findSeq) $("#cmp-found").innerHTML = `<li class="error">${esc(err.message)}</li>`; }
  }

  // ---- clicks
  root.addEventListener("click", (e) => {
    const t = e.target;
    const drop = t.closest("[data-drop]");
    if (drop) { S.companies.splice(+drop.dataset.drop, 1); drawChips(); changed(); return; }
    const retry = t.closest("[data-retry]");
    if (retry) { read(S.companies[+retry.dataset.retry]); return; }
    if (t.closest("#cmp-add")) { openAdder($("#cmp-adder").hidden); return; }
    const pick = t.closest("[data-ref]");
    if (pick) { addCompany(pick.dataset.ref); openAdder(S.companies.length < MAX); return; }
    const per = t.closest("[data-period]");
    if (per && per.dataset.period !== S.period) {
      S.period = per.dataset.period;
      for (const b of root.querySelectorAll("[data-period]")) b.setAttribute("aria-pressed", String(b.dataset.period === S.period));
      for (const c of S.companies) if (!c.ref.startsWith("id:")) read(c);
      changed();
      return;
    }
    const g = t.closest("[data-group]");
    if (g) { addKeys(S.catalog.groups.find((x) => x.id === g.dataset.group).keys); return; }
    const k = t.closest("[data-key]");
    if (k) { addKeys([k.dataset.key]); qEl.value = ""; $("#cmp-sugg").hidden = true; $("#cmp-ask").hidden = true; qEl.focus(); return; }
    const un = t.closest("[data-unkey]");
    if (un) { S.keys = S.keys.filter((x) => x !== un.dataset.unkey); changed(); return; }
    if (t.closest("#cmp-clear")) { S.keys = []; changed(); $("#cmp-groups [data-group]")?.focus(); return; }
    const tryIt = t.closest("[data-try-set]");
    if (tryIt) { for (const r of tryIt.dataset.trySet.split(",")) addCompany(r); return; }
  });
  document.addEventListener("click", (e) => {
    if (!root.contains(e.target) || (!e.target.closest(".qfield") && !e.target.closest("#cmp-sugg"))) $("#cmp-sugg").hidden = true;
  });

  // ---- the address and the result
  function changed() {
    drawKeys();
    const q = new URLSearchParams();
    if (S.companies.length) q.set("c", S.companies.map((c) => c.ref).join(","));
    if (S.keys.length) q.set("m", S.keys.join(","));
    if (S.period !== "annual") q.set("p", S.period);
    const url = "/compare" + (q.toString() ? "?" + q.toString().replace(/%2C/g, ",") : "");
    if (location.pathname === "/compare" && location.pathname + location.search !== url) history.replaceState(null, "", url);
    ctx.store(ctx.COMPARE_KEY, S.companies.map((c) => c.ref));
    refresh();
  }

  async function refresh() {
    const seq = ++S.seq;
    const ready = S.companies.filter((c) => c.state === "ready");
    const waiting = S.companies.filter((c) => c.state === "reading").length;
    if (!S.companies.length) return empty("cmp_empty_c", true);
    if (!S.keys.length) return empty("cmp_empty_f", false);
    if (!ready.length) { resEl.innerHTML = skeleton(); return; }
    let tbl;
    try {
      tbl = await postJSON("/api/compare/table", { ids: ready.map((c) => c.id), metrics: S.keys, lang: ctx.reportLang() });
    } catch (err) {
      if (seq === S.seq) resEl.innerHTML = `<p class="error">${esc(err.message)}</p>`;
      return;
    }
    if (seq !== S.seq) return;
    tbl.companies.forEach((tc, i) => { ready[i].title = tc.title; });
    drawChips();
    S.table = tbl;
    renderResult(resEl, tbl, ctx, {
      view: S.view, onView: (v) => { S.view = v; }, waiting,
      download: (fmt) => exportURL(tbl, fmt),
    });
    if (tbl.companies.length >= 2) {
      ctx.rememberWork({ kind: "compare", title: tbl.companies.map((c) => c.title).join(" · "), sub: tbl.metrics.map((m) => m.label).join(", "),
        href: location.pathname + location.search });
    }
  }

  function exportURL(tbl, fmt) {
    return "/api/compare/export?" + new URLSearchParams({ ids: tbl.companies.map((c) => c.id).join(","), m: tbl.metrics.map((m) => m.key).join(","),
      fmt, lang: ctx.reportLang(), theme: ctx.themeId() });
  }

  function empty(key, sets) {
    resEl.innerHTML = `<div class="empty-state"><p>${esc(tr(key))}</p>` + (sets ? `<p class="try"><span>${esc(tr("try"))}</span>` +
      [["AAPL,MSFT,GOOGL", "Apple, Microsoft, Alphabet"], ["F,GM", "Ford, GM"], ["NVDA,AMD,INTC", "NVIDIA, AMD, Intel"]].map(([r, l]) =>
        `<button type="button" class="eg" data-try-set="${r}">${esc(l)}</button>`).join("") + `</p>` : "") + `</div>`;
  }

  return {
    async show(params) {
      await catalog();
      const want = (params.get("c") || "").split(",").map((x) => x.trim()).filter(Boolean).slice(0, MAX);
      const period = params.get("p") === "quarterly" ? "quarterly" : "annual";
      const keys = (params.get("m") || "").split(",").filter((k) => S.catalog.metrics.some((m) => m.key === k));
      const group = S.catalog.groups.find((g) => g.id === params.get("g"));
      if (period !== S.period) {
        S.period = period;
        for (const b of root.querySelectorAll("[data-period]")) b.setAttribute("aria-pressed", String(b.dataset.period === S.period));
        for (const c of S.companies) if (!c.ref.startsWith("id:")) read(c);
      }
      if (want.length) {
        // the companies named in the address, keeping those already read
        const keep = S.companies.filter((c) => want.some((w) => w.toUpperCase() === c.ref.toUpperCase()));
        S.companies = keep;
        for (const w of want) addCompany(w);
        S.companies.sort((x, y) => want.findIndex((w) => w.toUpperCase() === x.ref.toUpperCase()) - want.findIndex((w) => w.toUpperCase() === y.ref.toUpperCase()));
      }
      if (keys.length || group) S.keys = [...new Set([...keys, ...(group ? group.keys : [])])].slice(0, 20);
      drawChips();
      changed();
    },
  };
}

// ------------------------------------------------------------------ a comparison, drawn

// tbl: what /api/compare/table answers; opts: {view: "table"|"charts", onView(v), download(fmt) -> url, waiting, head}
export function renderResult(el, tbl, ctx, opts = {}) {
  const { esc, tr } = ctx;
  const many = tbl.companies.length > 2;
  const one = tbl.metrics.length === 1;
  let view = one ? "charts" : opts.view || "table";
  const mark = (k, i) => (tbl.best[k] === i ? "best" : many && tbl.worst[k] === i ? "worst" : "");
  const cite = (c, cell) => cell?.pages?.length ? `<a class="pg" href="/a/${esc(c.id)}?p=${cell.pages[0]}" data-link ` +
    `title="${esc(tr("cmp_open_page", c.title))}">${esc((REPORT[ctx.reportLang()] || REPORT.en).pg(cell.cites.join(", "), cell.cites.length > 1))}</a>` : "";
  const ch = (cell) => cell?.change_display ? `<span class="chg ${cell.change > 0 ? "up" : cell.change < 0 ? "down" : ""}">${esc(cell.change_display)}</span>` : "";

  function bars(m) {
    const rows = tbl.companies.map((c, i) => ({ c, i, cell: tbl.cells[m.key][i] })).filter((r) => r.cell);
    rows.sort((x, y) => (y.cell.value - x.cell.value) * (m.better || 1));
    const vals = rows.map((r) => r.cell.value), lo = Math.min(0, ...vals), hi = Math.max(0, ...vals), span = hi - lo || 1;
    const missing = tbl.companies.filter((c, i) => !tbl.cells[m.key][i]);
    return `<div class="bars">` + rows.map(({ c, i, cell }) => {
      const a = (Math.min(0, cell.value) - lo) / span * 100, w = Math.abs(cell.value) / span * 100;
      return `<div class="brow ${mark(m.key, i)}"><span class="who">${esc(c.title)}</span>` +
        `<span class="track"><i style="left:${a.toFixed(2)}%;width:${Math.max(w, 0.6).toFixed(2)}%"></i></span>` +
        `<span class="val">${esc(cell.display)}</span>${ch(cell)}${cite(c, cell)}</div>`;
    }).join("") + (missing.length ? `<p class="note">${esc(tr("cmp_missing", missing.map((c) => c.title).join(", ")))}</p>` : "") + `</div>`;
  }

  function table() {
    return `<div class="tscroll"><table class="ctable"><thead><tr><th></th>${tbl.companies.map((c) =>
      `<th scope="col"><span>${esc(c.title)}</span><small>${esc(c.flow)}</small></th>`).join("")}</tr></thead><tbody>` +
      tbl.metrics.map((m) => `<tr><th scope="row">${esc(m.label)}</th>${tbl.companies.map((c, i) => {
        const cell = tbl.cells[m.key][i];
        return cell ? `<td class="${mark(m.key, i)}"><b>${esc(cell.display)}</b>${ch(cell)}${cite(c, cell)}</td>` : `<td class="na" title="${esc(tr("cmp_na"))}">—</td>`;
      }).join("")}</tr>`).join("") + `</tbody></table></div>`;
  }

  function draw() {
    const periods = tbl.companies.map((c) => `<span><b>${esc(c.title)}</b> ${esc(c.flow)}${c.currency ? " · " + esc(c.currency) : ""}</span>`).join("");
    el.innerHTML = (opts.head || "") +
      `<div class="rbar">` +
      (one ? `<h2>${esc(tbl.metrics[0].label)}</h2>` : `<div class="seg" role="group"><button type="button" data-view="table" aria-pressed="${view === "table"}">${esc(tr("cmp_table"))}</button>` +
        `<button type="button" data-view="charts" aria-pressed="${view === "charts"}">${esc(tr("cmp_charts"))}</button></div>`) +
      (opts.download ? `<span class="wrap"><button type="button" class="btn" data-dl-open aria-haspopup="menu" aria-expanded="false"><svg class="i" aria-hidden="true"><use href="#i-dl"/></svg>` +
        `${esc(tr("download"))}<svg class="i chev" aria-hidden="true"><use href="#i-chev"/></svg></button><div class="pop right dl-pop" role="menu" hidden>` +
        [["xlsx", "cmp_dl_xlsx"], ["pdf", "cmp_dl_pdf"], ["pptx", "cmp_dl_pptx"], ["csv", "cmp_dl_csv"]].map(([f, k]) =>
          `<button type="button" class="mi" role="menuitem" data-dl="${f}">${esc(tr(k))}</button>`).join("") + `</div></span>` : "") +
      `</div>` +
      (tbl.notes.length ? `<div class="notes"><svg class="i" aria-hidden="true"><use href="#i-info"/></svg><div>${tbl.notes.map((n) => `<p>${esc(n)}</p>`).join("")}</div></div>` : "") +
      (opts.waiting ? `<p class="note wait"><i class="spin" aria-hidden="true"></i>${esc(tr("cmp_waiting", opts.waiting))}</p>` : "") +
      (one ? bars(tbl.metrics[0]) : view === "table" ? table() :
        `<div class="cgrid">${tbl.metrics.map((m) => `<section class="ccard"><h3>${esc(m.label)}</h3>${bars(m)}</section>`).join("")}</div>`) +
      `<div class="periods"><span class="lbl">${esc(tr("cmp_periods"))}</span>${periods}</div>` +
      `<p class="note legend">${esc(tr(many ? "cmp_legend3" : "cmp_legend2"))}</p>`;
  }
  draw();

  el.onclick = (e) => {
    const v = e.target.closest("[data-view]");
    if (v) { view = v.dataset.view; opts.onView?.(view); draw(); return; }
    const open = e.target.closest("[data-dl-open]");
    if (open) {
      const pop = el.querySelector(".dl-pop"), on = pop.hidden;
      pop.hidden = !on; open.setAttribute("aria-expanded", String(on));
      return;
    }
    const d = e.target.closest("[data-dl]");
    if (d) {
      el.querySelector(".dl-pop").hidden = true;
      d.disabled = true;
      ctx.saveFile(opts.download(d.dataset.dl)).catch((err) => ctx.toast(tr("orig_failed") + " " + err.message)).finally(() => { d.disabled = false; });
      return;
    }
    if (!e.target.closest(".dl-pop")) { const pop = el.querySelector(".dl-pop"); if (pop) pop.hidden = true; }
  };
}

// grey lines while a result is on its way
export function skeleton(n = 6) {
  return `<div class="skel" aria-hidden="true">${"<i></i>".repeat(n)}</div>`;
}
