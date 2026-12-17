// Library: everything read on this computer, grouped by company, with the comparisons and questions opened in this
// browser. From here a document opens, joins a comparison, downloads as Excel or is removed.

export function initLibrary(ctx) {
  const { $, esc, tr, api, postJSON, toast } = ctx;
  const root = $("#library");
  const S = { items: null, filter: "", asking: null };

  root.innerHTML = `
  <div class="svc-page">
    <header class="pg-head"><h1>${esc(tr("nav_library"))}</h1><p>${esc(tr("lib_sub"))}</p></header>
    <div class="lib-tools">
      <div class="qfield"><svg class="i mark" aria-hidden="true"><use href="#i-search"/></svg>
        <input id="lib-q" type="search" data-slash autocomplete="off" spellcheck="false" placeholder="${esc(tr("lib_ph"))}" aria-label="${esc(tr("lib_ph"))}"></div>
      <span class="count" id="lib-count" aria-live="polite"></span>
    </div>
    <section id="lib-docs" aria-live="polite"></section>
    <section id="lib-work" class="resume"></section>
  </div>`;

  const docsEl = $("#lib-docs");
  const day = (iso) => { try { return new Date(iso).toLocaleDateString(document.documentElement.lang || undefined, { day: "numeric", month: "short", year: "numeric" }); } catch { return ""; } };

  function drawWork() {
    const work = ctx.stored(ctx.WORK_KEY).filter((w) => w && w.href);
    $("#lib-work").innerHTML = work.length ? `<h2>${esc(tr("lib_work"))}</h2><ul>` + work.map((w) =>
      `<li><a class="rc" href="${esc(w.href)}" data-link><span class="k">${esc(tr(w.kind === "ask" ? "kind_ask" : "kind_compare"))}</span>` +
      `<span class="t">${esc(w.title)}</span><span class="s">${esc(w.sub || "")}</span></a></li>`).join("") + `</ul>` : "";
  }

  function itemHTML(x) {
    const tags = [x.lang.toUpperCase(), day(x.read) && tr("lib_read_on", day(x.read))].filter(Boolean);
    const acts = S.asking === x.id ?
      `<span class="ask-rm">${esc(tr("lib_rm_q"))}</span><button type="button" class="btn danger" data-rm-yes="${esc(x.id)}">${esc(tr("lib_rm"))}</button>` +
      `<button type="button" class="btn ghost" data-rm-no>${esc(tr("cancel"))}</button>` :
      `<a class="btn" href="/a/${esc(x.id)}" data-open="${esc(x.id)}"><svg class="i" aria-hidden="true"><use href="#i-doc"/></svg>${esc(tr("lib_open"))}</a>` +
      (x.comparable ? `<button type="button" class="btn" data-cmp="${esc(x.id)}"><svg class="i" aria-hidden="true"><use href="#i-plus"/></svg>${esc(tr("add_compare"))}</button>` : "") +
      `<button type="button" class="icon" data-xlsx="${esc(x.id)}" title="${esc(tr("lib_xlsx"))}" aria-label="${esc(tr("lib_xlsx"))}"><svg class="i"><use href="#i-dl"/></svg></button>` +
      `<button type="button" class="icon" data-rm="${esc(x.id)}" title="${esc(tr("lib_rm"))}" aria-label="${esc(tr("lib_rm_t", x.title))}"><svg class="i"><use href="#i-x"/></svg></button>`;
    return `<li class="litem" data-id="${esc(x.id)}"><div class="meta"><a class="t" href="/a/${esc(x.id)}" data-open="${esc(x.id)}">${esc(x.subtitle || x.title)}</a>` +
      `<span class="tags">${tags.map((t) => `<span>${esc(t)}</span>`).join("")}${x.private ? `<span class="priv">${esc(tr("lib_private"))}</span>` : ""}</span></div>` +
      `<div class="acts">${acts}</div></li>`;
  }

  function drawDocs() {
    if (!S.items) { docsEl.innerHTML = `<div class="skel" aria-hidden="true">${"<i></i>".repeat(5)}</div>`; return; }
    if (!S.items.length) {
      $("#lib-count").textContent = "";
      docsEl.innerHTML = `<div class="empty-state"><span class="ic"><svg class="i" aria-hidden="true"><use href="#i-lib"/></svg></span>` +
        `<p>${esc(tr("lib_empty"))}</p><a class="btn pri" href="/" data-link>${esc(tr("lib_empty_go"))}</a></div>`;
      return;
    }
    const f = S.filter.toLowerCase();
    const shown = S.items.filter((x) => !f || (x.title + " " + x.subtitle).toLowerCase().includes(f));
    $("#lib-count").textContent = tr("lib_count", shown.length, S.items.length);
    // by company: the companies in the order of their latest reading
    const groups = new Map();
    for (const x of shown) {
      const k = x.title.trim().toLowerCase() || x.id;
      if (!groups.has(k)) groups.set(k, { title: x.title || x.id, items: [] });
      groups.get(k).items.push(x);
    }
    docsEl.innerHTML = shown.length ? [...groups.values()].map((g) =>
      `<section class="lgroup"><h3>${esc(g.title)}</h3><ul>${g.items.map(itemHTML).join("")}</ul></section>`).join("") :
      `<p class="note">${esc(tr("no_results"))}</p>`;
  }

  async function load() {
    try {
      S.items = (await api("/api/library")).items;
    } catch (err) {
      docsEl.innerHTML = `<p class="error">${esc(err.message)}</p>`;
      return;
    }
    drawDocs();
  }

  $("#lib-q").addEventListener("input", (e) => { S.filter = e.target.value.trim(); drawDocs(); });

  root.addEventListener("click", async (e) => {
    const t = e.target;
    const cmp = t.closest("[data-cmp]");
    if (cmp) { ctx.navigate(ctx.compareHref("id:" + cmp.dataset.cmp)); return; }
    const xl = t.closest("[data-xlsx]");
    if (xl) {
      xl.disabled = true;
      ctx.saveFile(`/api/doc/${xl.dataset.xlsx}/data.xlsx`).catch((err) => toast(tr("orig_failed") + " " + err.message)).finally(() => { xl.disabled = false; });
      return;
    }
    const rm = t.closest("[data-rm]");
    if (rm) { S.asking = rm.dataset.rm; drawDocs(); root.querySelector("[data-rm-yes]")?.focus(); return; }
    if (t.closest("[data-rm-no]")) { const id = S.asking; S.asking = null; drawDocs(); root.querySelector(`[data-rm="${id}"]`)?.focus(); return; }
    const yes = t.closest("[data-rm-yes]");
    if (yes) {
      const id = yes.dataset.rmYes;
      yes.disabled = true;
      try {
        await postJSON("/api/library/remove", { id });
      } catch (err) { toast(err.message); yes.disabled = false; return; }
      S.asking = null;
      S.items = S.items.filter((x) => x.id !== id);
      // gone from this computer: gone from what this browser remembers too
      ctx.store(ctx.RECENT_KEY, ctx.stored(ctx.RECENT_KEY).filter((r) => r.id !== id));
      ctx.store(ctx.COMPARE_KEY, ctx.compareList().filter((r) => r !== "id:" + id));
      drawDocs();
      toast(tr("lib_removed"));
    }
  });
  root.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && S.asking) { S.asking = null; drawDocs(); }
  });

  return {
    async show() {
      S.asking = null;
      drawWork();
      drawDocs();
      await load();
    },
  };
}
