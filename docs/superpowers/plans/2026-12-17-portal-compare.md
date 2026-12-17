# Portal (Home, Compare, Ask, Library) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** filing.io becomes a portal with four sections: Home, Compare, Ask and Library. Compare and Ask compare
companies figure by figure, with every figure cited to its page, and their results can be downloaded. The Quit
button goes.

**Architecture:**
- **Engine.** A new `analyst/compare.py` holds the catalog of figures and ratios, the synonyms in nine languages and
  the comparison table, all built from each analysis' `fin`. A new `analyst/ask.py` holds the two AI calls (the plan
  of a question, the checked answer). A new `analyst/compare_export.py` writes Excel, CSV, PDF and PowerPoint.
- **Library.** The list of analyses and their removal go into `pipeline.py`.
- **Server.** New guarded endpoints in `server.py`.
- **Page.** It stays plain HTML, CSS and JS with no build step. `app.js` keeps the router and the reader. New modules:
  `web/compare.js` (Compare and the shared result view), `web/ask.js` and `web/library.js`. They receive a context
  object with the helpers of `app.js`.

**Tech Stack:** Python 3.12, FastAPI, reportlab, python-pptx, XlsxWriter (all already used); plain ES modules.

**Spec:** `docs/superpowers/specs/2026-12-17-portal-compare-design.md`

## Global Constraints

- **No new dependencies.** No build step for the page. No inline scripts, because the CSP has `script-src 'self'`.
- **Guards.** Every new `/api/*` endpoint goes through `guard`: token, same origin, JSON bodies of at most
  `MAX_JSON` bytes.
- **Limits.** At most 8 companies, at most 20 figures, and a question of at most 1000 characters. Ids match
  `pipeline.ID`.
- **Texts.** Every server text uses `t()` or `ui()`, with its translation in `analyst/locales/{es,fr,de,pt,ru,zh,ja}.json`.
  Every page text goes into `web/i18n.js` in all 9 languages, with the same types as English
  (`tests/test_i18n.py`).
- **Excel.** Cells hold text or numbers, never a formula built from the document's text (`strings_to_formulas: False`).
- **Figures.** Every figure shown comes from an analysis' `fin`, with its pages. Ratios cite the pages of their
  source figures.
- **AI.** The AI gets only the question and the figures, never the document's text. Every number in its answer must
  appear among the figures it was given (`ai.numbers_in`). A sentence that fails is dropped.
- **Quitting.** `/api/quit` stays, for the installer and Update now. Only the Settings button goes.
- **Tests.** The 201 existing tests stay green.

## Review Focus

- **A company whose filing has no statements** (a prospectus with no table, or a failed reading). Its column shows
  "—", a note names it, and the table and the downloads still work.
- **Mixed currencies** (USD and EUR from a 20-F). A note names the currencies. There is no conversion, and no
  best or worst is picked across currencies for amounts. Percentages are still ranked.
- **The same company twice, or 9 companies.** Duplicates are removed. More than 8 are refused, in the page and with a
  400 from the server.
- **A question the AI misunderstands** (no valid figure key, an unknown company). The figure keys fall back to
  `compare.match(question)` and then to the profitability group. An unknown company is skipped, and the answer
  names it under "not found".
- **The AI quotes a number that was not given.** That sentence is dropped. If nothing is left, the job fails with
  "The AI gave no usable answer."

---

### Task 1: Remove Quit filing.io

**Files:**
- Modify: `web/index.html` (delete the `#set-quit` button), `web/app.js` (delete its listener), `web/i18n.js`
  (delete `set_quit` and `quit_done` in 9 languages), `README.md` (drop "You can also close it from Settings → Quit").
- Test: `tests/test_lifecycle.py`

- [ ] **Step 1:** Test `test_settings_have_no_quit_button`. It asserts that `id="set-quit"` is not in
  `web/index.html`, that `set_quit` is not in `web/i18n.js`, and that `page().post("/api/quit", json={})` still
  answers 200. The `QUIT` event is cleared after the test.
- [ ] **Step 2:** Run it and check that it fails.
- [ ] **Step 3:** Remove the button, the listener and the texts.
- [ ] **Step 4:** Run `pytest -q` and check that it passes.
- [ ] **Step 5:** Commit.

### Task 2: The comparison engine (`analyst/compare.py`)

**Interfaces (produces):**
- `CATALOG: dict[str, dict]`. Each entry is `{"it": str, "en": str, "fmt": "money"|"ps"|"shares"|"pct"|"x"|"growth",
  "better": 1|-1|0, "src": tuple[str, ...]}`. The keys are:
  - every key of `F.METRICS` except `cash_hfs`, `fx_effect`, `liab_and_equity` and `temp_equity`;
  - the keys of `derived["cur"]`: `fcf`, `debt`, `gross_margin`, `operating_margin`, `net_margin`, `fcf_margin`,
    `rnd_ratio`, `tax_rate`, `interest_coverage`, `debt_to_assets`, `equity_multiplier`, `current_ratio`,
    `shareholder_return`, `return_pct_fcf`, `sbc_pct_fcf`;
  - `growth_revenue`, `growth_net_income`, `growth_eps_diluted`, `growth_operating_income`, `growth_fcf` and
    `growth_cfo`;
  - the new `roe` (net_income / equity at period end, only when equity > 0), `roa` (net_income / total_assets),
    `net_debt` (debt − cash) and `debt_to_equity` (debt / equity, only when equity > 0).
- `GROUPS: dict[str, tuple[str, str, tuple[str, ...]]]`. The ids are `size`, `growth`, `profitability`, `solidity` and
  `cash`:
  - size = revenue, net_income, total_assets, equity, cfo
  - growth = growth_revenue, growth_operating_income, growth_net_income, growth_eps_diluted, growth_fcf
  - profitability = gross_margin, operating_margin, net_margin, fcf_margin, roe, roa
  - solidity = debt, net_debt, debt_to_equity, debt_to_assets, current_ratio, interest_coverage
  - cash = cfo, capex, fcf, fcf_margin, shareholder_return, return_pct_fcf
- `label(key: str) -> str`: the label in the current report language, through `t(it, en)`.
- `values(a: dict) -> dict[str, dict]`: `key -> {"cur": float|None, "prev": float|None, "pages": list[int]}`, taken
  from `a["fin"]`. It returns `{}` when there is no `fin`.
- `match(text: str) -> list[str]`: the catalog keys named in the text, in the order they appear. It accepts:
  - the labels in the 9 languages, through `tl(code, it, en)`;
  - extra synonyms (sales, fatturato, ventas, chiffre d'affaires, Umsatz, receita, выручка, 营收, 売上高, FCF, EPS,
    ROE, ROA, capex…);
  - matching that ignores case and accents, longest first.
- `suggest(text: str, limit: int = 8) -> list[str]`: the keys whose names contain the last term the user typed (the
  text after the last comma).
- `is_question(text: str) -> bool`: True if the text ends with `?` or `？`, or if it has 4 or more words and `match`
  finds nothing.
- `table(analyses: list[dict], keys: list[str]) -> dict`, which returns
  `{"metrics": [{"key","label","fmt","better"}], "companies": [{"id","title","subtitle","flow","stock","currency","source","comparable"}], "cells": {key: [cell|None]}, "best": {key: int|None}, "worst": {key: int|None}, "notes": [str]}`.
  - A cell is `{"value","display","prev","prev_display","change","change_display","pages"}`.
  - **The change:**
    - money, ps and shares: a % change (none across zero or negatives);
    - pct: a difference in points (`t("{v} pt", "{v} pt")`);
    - x: an absolute difference;
    - growth: none.
  - **Best and worst** only when at least 2 values exist, `better != 0`, and (for money, ps and shares) all the
    currencies are the same.
  - **The notes:**
    - mixed currencies;
    - a company with no statements;
    - "different periods" when the flow period labels differ.

**Files:** create `analyst/compare.py`, `tests/test_compare.py`, and translations in `analyst/locales/*.json`.

- [ ] **Step 1:** Tests:
  - `test_catalog_values_from_a_10k`: on the fixture 10-K, `roe == 100e9/160e9`-style values and pages taken from
    their sources;
  - `test_match_in_nine_languages`: "margine netto, debito" gives `["net_margin", "debt"]`, "Umsatz" gives
    `["revenue"]`, "营收" gives `["revenue"]`, "FCF" gives `["fcf"]`;
  - `test_is_question`;
  - `test_table_best_worst_and_notes`: two synthetic analyses, with best and worst decided by `better`, mixed
    currencies with no rank for money, and a company without `fin` giving None cells and a note;
  - `test_change_kinds`.
- [ ] **Step 2:** Run them and check that they fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run them and check that they pass, together with `tests/test_i18n.py`.
- [ ] **Step 5:** Commit.

### Task 3: Library (`pipeline.library`, `pipeline.remove`) and its endpoints

**Interfaces:**
- `pipeline.library(user: str) -> list[dict]`. Each item is
  `{"id","title","subtitle","kind","lang","private","read": iso8601,"comparable": bool}`, newest first.
  - Only the folders of analyses: not `uploads/` and not `asks/`.
  - A private analysis appears only when it belongs to `owner_tag(user)`.
- `pipeline.remove(aid: str, user: str) -> bool`. It deletes the analysis folder. A private one can be deleted only
  by its owner.
- `pipeline.sweep()` also sweeps `asks/*.json` older than `KEEP_PRIVATE_DAYS`, and never removes the `asks` folder as
  if it were an analysis.
- `GET /api/library` returns `{"items": [...]}`. `POST /api/library/remove {id}` returns `{"ok": true}`, or 404.

- [ ] **Step 1:** Tests in `tests/test_library.py`:
  - list and remove;
  - a private analysis of another owner is hidden and cannot be removed;
  - the sweep keeps `asks/`;
  - the endpoints refuse a stranger (401) and another site (403).
- [ ] **Step 2:** Run them and check that they fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run them and check that they pass.
- [ ] **Step 5:** Commit.

### Task 4: Compare endpoints and exports

**Interfaces:**
- `GET /api/compare/catalog` returns `{"metrics": [{"key","label"}], "groups": [{"id","label","keys"}]}`, with the
  labels in the interface language.
- `GET /api/compare/match?q=` returns `{"keys": [...], "suggest": [{"key","label"}], "question": bool}`.
- `POST /api/compare/table {ids: [aid], metrics: [key], lang}` returns `compare.table(...)` in `lang`. It gives 400
  for more than 8 ids, more than 20 keys, an unknown key or a bad id, and 404 when no analysis is found.
- `GET /api/compare/export?ids=a,b&m=k1,k2&fmt=xlsx|csv|pdf|pptx&lang=&theme=&ask=` returns the file, with
  `attachment()` naming it `comparison-<tickers>-<lang>.<ext>`.
- `analyst/compare_export.py`:
  - `xlsx(tbl, ask=None) -> bytes`: a "Comparison" sheet with numbers and formats, the page column and a link to the
    source document, plus a "Sources" sheet;
  - `csv(tbl) -> bytes`: UTF-8 with a BOM, one row per company, the displayed values plus the raw values;
  - `pdf(tbl, theme, ask=None) -> bytes`: reportlab, reusing `pdfreport.S`, `_table`, `typefaces`, with a new
    `charts.RankBars` (horizontal bars, one per company);
  - `pptx(tbl, theme, ask=None) -> bytes`: reusing `pptx_report.Deck` with a synthetic `a`
    (`{"title": t("Confronto","Comparison"), "lang", "subtitle"}`), one slide per figure with a native bar chart,
    plus a table slide and an AI slide when `ask` is given.

**Files:** `server.py`, `analyst/compare_export.py`, `analyst/charts.py`, `tests/test_compare.py`,
`tests/i18n_tools.py` (exercise the comparison exports, so `MISSING` covers them), locales.

- [ ] **Step 1:** Tests:
  - `test_compare_endpoints` (catalog, match, table, limits);
  - `test_compare_exports_open`: xlsx read back with zipfile and sheet names; csv rows; the pdf starts with `%PDF`;
    the pptx opens with python-pptx and has one slide per figure plus 2;
  - `test_compare_endpoints_are_guarded`.
- [ ] **Step 2:** Run them and check that they fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run them, plus the i18n tests, and check that they pass.
- [ ] **Step 5:** Commit.

### Task 5: Ask (`analyst/ask.py`) and its endpoints

**Interfaces:**
- `ask.PLAN_SCHEMA`: `{"companies": [str], "metrics": [str], "period": "annual"|"quarterly"}`.
- `ask.ANSWER_SCHEMA`: `{"answer": str, "points": [{"text": str, "metrics": [str]}]}`.
- `ask.plan(question: str, known: list[str]) -> dict`: the AI call, with the keys filtered to `CATALOG`, then the
  `match()` fallback, then `GROUPS["profitability"]`.
- `ask.answer(question: str, tbl: dict) -> dict`: the AI call followed by `ask.check(res, tbl)`.
- `ask.check(res: dict, tbl: dict) -> dict`. The allowed numbers are:
  - the numbers of every display, prev_display and change_display;
  - the company titles;
  - the periods;
  - the question.

  A sentence of the answer or a point that fails is dropped. When nothing is left, it raises `SourceError`.
- `ask.run(req: dict, user: str, progress) -> dict`. It runs the plan, resolves the companies with
  `sources.sec_lookup` and reads them with `pipeline.run(kind sec, form "" or "10-Q")`, then builds the table and
  the answer. It saves `DOCS/asks/<id>.json` with
  `{"id","question","ids","metrics","period","lang","answer","points","by","not_found","t"}` and returns
  `{"id": ask_id}`.
- `POST /api/ask {question, ids?, period?, lang}` starts a job of kind `ask`. It gives 409 when no AI is connected.
  The job's `analysis_id` holds the ask id.
- `GET /api/ask/{id}` returns the saved ask, plus `"table"` (recomputed with `compare.table`).

- [ ] **Step 1:** Tests in `tests/test_ask.py`, with `ai.call` monkeypatched:
  - the plan falls back to `match`, then to the group;
  - the check drops a sentence with an invented number and keeps the others;
  - `run` with fixture analyses (no network: `sources.sec_lookup` and `pipeline.run` are monkeypatched) saves and
    reloads the ask;
  - the endpoint gives 409 without an AI, and 400 for a question that is too long.
- [ ] **Step 2:** Run them and check that they fail.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run them and check that they pass.
- [ ] **Step 5:** Commit.

### Task 6: The portal shell (bar, router, Home)

**Files:** `server.py` (`/compare`, `/ask` and `/library` serve the page), `web/index.html`, `web/app.css`,
`web/app.js`, `web/i18n.js`.

- **The bar:**
  - the brand, then `<nav class="tabs">` with links to `/`, `/compare`, `/ask` and `/library` (`data-nav`);
  - then the AI chip, the update chip, a compact `select.sel-ui`, and Settings;
  - below 640 px the tabs show only their icons.
- **Settings** gains an "Appearance" section with the theme and the report language (`#opt-lang` moves there).
- **The home footer** goes.
- **The router:**
  - `navigate(path, {push})` handles `/`, `/a/<id>[?p=N]`, `/compare?...`, `/ask` and `/library`;
  - `show()` sets `aria-current` on the active tab;
  - the `/` key focuses the search of the current screen.
- **Home:**
  - the lead and the search, as today;
  - "Try" chips: AAPL, MSFT and NVDA read the filing; "Apple vs Microsoft" goes to
    `/compare?c=AAPL,MSFT&g=profitability`;
  - four service cards;
  - "Pick up where you left off": recent documents (`filing-recent`, up to 6) and recent comparisons and questions
    (`filing-recent-work`, up to 6);
  - each company in the results gains a "+ Compare" button, which goes to `/compare?c=<current companies>,<ticker>`.
- **Reader deep link:** with `?p=N`, once the reading is ready, the director pauses and goes to page N. On a narrow
  screen, the page's table is scrolled into view.
- [ ] **Step 1:** Test `test_portal_pages_are_served`: `/compare`, `/ask` and `/library` give 200 with the page, and
  `/a/<id>?p=3` serves the page.
- [ ] **Step 2:** Implement, then check with Playwright (scratch script) that every tab opens its screen with no console
  error, in the light and dark themes.
- [ ] **Step 3:** Commit.

### Task 7: The Compare screen (`web/compare.js`)

- `export function initCompare(ctx)` returns `{ open(params: URLSearchParams), add(ref) }`. `ctx` carries `$`, `esc`,
  `tr`, `api`, `postJSON`, `saveFile`, `toast`, `show`, `navigate`, `sleep`, `reportLang()`, `themeId()` and
  `remember(work)`.
- **The companies** are chips holding `{ref: "AAPL" | "id:<aid>", label, state, progress, id}`:
  - each one is read with `POST /api/analyze {kind:"sec", query, form: "" | "10-Q", lang}` and follows `/api/job/<id>`;
  - an `id:` ref is loaded with `/api/doc/<id>`;
  - adding a company goes through `/api/search`, or "From the Library" (a list from `/api/library` where
    `comparable` is true).
- **The figures** are chips:
  - typing calls `/api/compare/match` (debounced 150 ms) and shows the suggestions;
  - Enter adds the matched keys;
  - when `question` is true, the "Ask the AI" button sends the text and the companies' ids to `/ask`;
  - the group buttons come from `/api/compare/catalog`.
- **The result** is drawn by `renderResult(el, tbl, ctx)`, which `ask.js` reuses:
  - one figure: horizontal bars as inline SVG-free div bars, sorted by `better`;
  - several figures: a table with best and worst marked;
  - a "Table | Charts" switch;
  - the notes, the periods row, and "p. N" links to `/a/<id>?p=N`;
  - the Download menu (Excel, PDF, PowerPoint, CSV) calls `/api/compare/export`.
- **The address** keeps `c`, `m` and `p` with `history.replaceState`. Each finished comparison goes to
  `remember()`.
- [ ] **Step 1:** Implement.
- [ ] **Step 2:** Check with Playwright on real SEC data (the dev network shim):
  - AAPL, MSFT and GOOGL with "net margin, debt" show a table with 3 rows and page links;
  - each of the 4 downloads gives a file of the right type.
- [ ] **Step 3:** Commit.

### Task 8: The Ask and Library screens

- **`web/ask.js`**, `initAsk(ctx)` returning `{open(params)}`:
  - the question field and examples;
  - without an AI, a note and buttons to Settings and Compare;
  - the job progress steps;
  - the result: the answer with its points and "p." links, `renderResult`, "Open in Compare" and Download (with
    `ask=<id>`).
- **`web/library.js`**, `initLibrary(ctx)` returning `{open()}`:
  - the filter field;
  - the analyses grouped by company title, with Open, + Compare, Download (an Excel of the analysis, through the
    existing `/api/doc/<id>/data.xlsx`) and Remove (with a confirm);
  - the recent comparisons and questions from localStorage.
- [ ] **Step 1:** Implement.
- [ ] **Step 2:** Check with Playwright that Library lists the analyses read in Task 7, that Remove removes one, and
  that Ask without an AI shows its note.
- [ ] **Step 3:** Commit.

### Task 9: Docs, screenshots, release

- [ ] **Step 1:** README:
  - the new intro (the four services);
  - new sections "Compare" and "Ask";
  - Privacy: what Ask sends;
  - the "For developers" layout, with the new files;
  - no mention of Quit.

  The design doc moves from "7 days" to the 30 days of `KEEP_PRIVATE_DAYS`.
- [ ] **Step 2:** Screenshots with Playwright on real data (`docs/screenshots/home.png`, `compare.png`, `library.png`;
  `search.png` and `statements.png` taken again), at deviceScaleFactor 2.
- [ ] **Step 3:** Full `pytest -q`, then push the branch and wait for green CI on macOS, Windows and Linux.
- [ ] **Step 4:** Merge into `main`, push, and run "Publish a version" with `v0.2.0`. Check that the release exists.
