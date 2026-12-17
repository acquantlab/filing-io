// Ask: a question in your own words over one or more companies. The AI plans it (which companies, which figures),
// filing.io reads the filings by rules, and the AI answers from those figures only; every number it writes is checked
// against them on the server. The answer comes with the comparison it rests on, as Compare draws it.

import { renderResult, skeleton } from "./compare.js";
import { REPORT } from "./i18n.js";

const MAX_Q = 1000;

export function initAsk(ctx) {
  const { $, esc, tr, api, postJSON, sleep } = ctx;
  const root = $("#ask");
  const S = { ids: [], titles: {}, period: "", run: 0, rec: null, view: "table" };

  root.innerHTML = `
  <div class="svc-page">
    <header class="pg-head"><h1>${esc(tr("nav_ask"))}</h1><p>${esc(tr("ask_sub"))}</p></header>
    <section class="panel" id="ask-off" hidden>
      <div class="off"><span class="ic"><svg class="i" aria-hidden="true"><use href="#i-ai"/></svg></span>
        <div><h2>${esc(tr("ask_off_h"))}</h2><p>${esc(tr("ask_off"))}</p>
          <div class="acts"><button type="button" class="btn pri" data-act="settings"><svg class="i" aria-hidden="true"><use href="#i-gear"/></svg>${esc(tr("ask_off_set"))}</button>
          <a class="btn" href="/compare" data-link><svg class="i" aria-hidden="true"><use href="#i-compare"/></svg>${esc(tr("ask_off_cmp"))}</a></div></div>
      </div>
    </section>
    <form class="panel askbox" id="ask-form">
      <label class="lbl" for="ask-q">${esc(tr("ask_q"))}</label>
      <textarea id="ask-q" data-slash rows="3" maxlength="${MAX_Q}" spellcheck="true" placeholder="${esc(tr("ask_ph"))}"></textarea>
      <div class="askfoot">
        <div class="with" id="ask-with"></div>
        <span class="count" id="ask-count" aria-live="polite"></span>
        <button type="submit" class="btn pri" id="ask-go"><svg class="i" aria-hidden="true"><use href="#i-ai"/></svg><span>${esc(tr("ask_go"))}</span></button>
      </div>
      <div class="try" id="ask-try">${esc(tr("try"))} ${[1, 2, 3].map((n) =>
        `<button type="button" class="chip" data-example="${n}">${esc(tr("ask_ex" + n))}</button>`).join("")}</div>
    </form>
    <section id="ask-out" class="result" aria-live="polite"></section>
  </div>`;

  const qEl = $("#ask-q"), out = $("#ask-out");
  const aiOn = () => !!ctx.state.status?.ai;

  function drawState() {
    const on = aiOn();
    $("#ask-off").hidden = on;
    qEl.disabled = $("#ask-go").disabled = !on;
    for (const b of root.querySelectorAll("[data-example]")) b.disabled = !on;
  }
  function drawWith() {
    $("#ask-with").innerHTML = S.ids.length ? `<span class="lbl">${esc(tr("ask_with"))}</span>` + S.ids.map((id) =>
      `<span class="fchip soft">${esc(S.titles[id] || id)}<button type="button" class="x" data-unid="${esc(id)}" aria-label="${esc(tr("cmp_remove", S.titles[id] || id))}">` +
      `<svg class="i"><use href="#i-x"/></svg></button></span>`).join("") : "";
  }
  function drawCount() {
    const n = qEl.value.length;
    $("#ask-count").textContent = n > MAX_Q * 0.8 ? `${n}/${MAX_Q}` : "";
  }
  qEl.addEventListener("input", drawCount);
  qEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#ask-form").requestSubmit(); }
  });

  // the titles of the companies passed from Compare (?ids=…), from the library
  async function titles() {
    const need = S.ids.filter((id) => !S.titles[id]);
    if (!need.length) return;
    try {
      const { items } = await api("/api/library");
      for (const x of items) S.titles[x.id] = x.title;
    } catch { /* the ids stay as they are */ }
    S.ids = S.ids.filter((id) => S.titles[id]);
  }

  // ---- asking
  $("#ask-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const q = qEl.value.trim();
    if (!q || !aiOn()) { qEl.focus(); return; }
    ask(q);
  });

  async function ask(question) {
    const run = ++S.run;
    $("#ask-go").disabled = true;
    out.innerHTML = progressHTML(question, tr("ask_starting"), 0.03);
    try {
      const { job } = await postJSON("/api/ask", { question, ids: S.ids, period: S.period, lang: ctx.reportLang() });
      let id;
      for (;;) {
        const j = await api("/api/job/" + job);
        if (run !== S.run) return;
        if (j.status === "error") throw new Error(j.error);
        if (j.status === "done") { id = j.analysis_id; break; }
        out.innerHTML = progressHTML(question, j.step, j.progress);
        await sleep(400);
      }
      // the address now names the answer: a reload shows it again instead of asking again
      history.replaceState(null, "", "/ask?a=" + id);
      await load(id, run);
    } catch (err) {
      if (run !== S.run) return;
      out.innerHTML = `<div class="panel failed"><p class="error">${esc(err.message)}</p>` +
        `<button type="button" class="btn" data-again>${esc(tr("cmp_retry"))}</button></div>`;
    } finally {
      if (run === S.run) drawState();
    }
  }

  function progressHTML(question, step, f) {
    return `<div class="panel asking"><p class="q">${esc(question)}</p>` +
      `<div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(f * 100)}"><i style="width:${Math.round(f * 100)}%"></i></div>` +
      `<p class="step"><i class="spin" aria-hidden="true"></i>${esc(step || "")}</p></div>` + skeleton(4);
  }

  // ---- an answer
  async function load(id, run = ++S.run) {
    out.innerHTML = skeleton(5);
    let rec;
    try { rec = await api("/api/ask/" + encodeURIComponent(id)); } catch (err) {
      if (run === S.run) out.innerHTML = `<p class="error">${esc(err.message)}</p>`;
      return;
    }
    if (run !== S.run) return;
    S.rec = rec;
    if (!qEl.value.trim()) { qEl.value = rec.question; drawCount(); }
    const tbl = rec.table;
    const pg = REPORT[ctx.reportLang()] || REPORT.en;
    // the pages behind a point, one link per company: the pages of all its figures, the link on the first
    const refs = (keys) => tbl.companies.map((c, i) => {
      const cells = keys.map((k) => tbl.cells[k]?.[i]).filter((cell) => cell?.pages?.length);
      if (!cells.length) return "";
      const cites = [...new Set(cells.flatMap((cell) => cell.cites))];
      return `<a class="pg" href="/a/${esc(c.id)}?p=${cells[0].pages[0]}" data-link title="${esc(tr("cmp_open_page", c.title))}">` +
        `${esc(c.title)} ${esc(pg.pg(cites.join(", "), cites.length > 1))}</a>`;
    }).filter(Boolean);
    const cmpHref = "/compare?" + new URLSearchParams({ c: tbl.companies.map((c) => "id:" + c.id).join(","), m: tbl.metrics.map((m) => m.key).join(",") })
      .toString().replace(/%2C/g, ",").replace(/%3A/g, ":") + (rec.period === "quarterly" ? "&p=quarterly" : "");
    const head = `<article class="answer">` +
      `<p class="by"><svg class="i" aria-hidden="true"><use href="#i-ai"/></svg>${esc(tr("ask_by", rec.by))}</p>` +
      (rec.answer ? `<p class="a">${esc(rec.answer)}</p>` : "") +
      (rec.points.length ? `<ul class="points">${rec.points.map((p) => {
        const r = refs(p.metrics);
        return `<li><span>${esc(p.text)}</span>${r.length ? `<span class="refs">${r.join("")}</span>` : ""}</li>`;
      }).join("")}</ul>` : "") +
      (rec.not_found?.length ? `<p class="note">${esc(tr("ask_not_found", rec.not_found.join(", ")))}</p>` : "") +
      `<div class="acts"><a class="btn" href="${esc(cmpHref)}" data-link><svg class="i" aria-hidden="true"><use href="#i-compare"/></svg>${esc(tr("ask_in_compare"))}</a>` +
      `<button type="button" class="btn ghost" data-new><svg class="i" aria-hidden="true"><use href="#i-plus"/></svg>${esc(tr("ask_new"))}</button></div>` +
      `<p class="note fine">${esc(tr("ask_checked"))}</p></article>`;
    renderResult(out, tbl, ctx, {
      head, view: S.view, onView: (v) => { S.view = v; },
      download: (fmt) => "/api/compare/export?" + new URLSearchParams({ ask: rec.id, fmt, lang: ctx.reportLang(), theme: ctx.themeId() }),
    });
    ctx.rememberWork({ kind: "ask", title: rec.question, sub: tbl.companies.map((c) => c.title).join(" · "), href: "/ask?a=" + rec.id });
  }

  // ---- clicks
  root.addEventListener("click", (e) => {
    const t = e.target;
    if (t.closest("[data-act=settings]")) { ctx.openSettings(); return; }
    const ex = t.closest("[data-example]");
    if (ex) { qEl.value = ex.textContent; drawCount(); qEl.focus(); return; }
    const un = t.closest("[data-unid]");
    if (un) { S.ids = S.ids.filter((x) => x !== un.dataset.unid); drawWith(); return; }
    if (t.closest("[data-again]")) { $("#ask-form").requestSubmit(); return; }
    if (t.closest("[data-new]")) { fresh(); history.replaceState(null, "", "/ask"); qEl.focus(); }
  });
  // an AI chosen in the settings opened from here: the question can be asked at once
  $("#settings").addEventListener("close", async () => {
    if (root.hidden) return;
    await ctx.refreshStatus();
    drawState();
  });

  function fresh() {
    S.run++; S.rec = null; S.ids = []; S.period = "";
    qEl.value = ""; out.innerHTML = "";
    drawWith(); drawCount();
  }

  return {
    async show(params) {
      drawState();
      const a = params.get("a"), q = (params.get("q") || "").slice(0, MAX_Q);
      if (a && /^[0-9a-f]{16}$/.test(a)) {
        if (S.rec?.id === a) return;
        fresh();
        await load(a);
        return;
      }
      if (!q && !params.get("ids")) return;     // the last answer, or a question on its way, stays in view
      fresh();
      S.ids = (params.get("ids") || "").split(",").filter((x) => /^[0-9a-f]{16}$/.test(x)).slice(0, 8);
      S.period = params.get("p") === "quarterly" ? "quarterly" : "";
      await titles();
      drawWith();
      qEl.value = q; drawCount();
      // from Compare's "Ask the AI" the question is asked straight away; from an address alone (a link, a reload) it
      // waits for a click, so no page can spend the user's AI by linking here
      const now = q && aiOn() && ctx.state.askNow === q;
      ctx.state.askNow = null;
      if (now) { history.replaceState(null, "", "/ask"); ask(q); } else qEl.focus();
    },
  };
}
