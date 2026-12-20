# The reader without the lens — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every figure on screen as soon as an analysis opens; the page kept, marked, and reached from the statements;
the loading screen shows the real steps.

**Architecture:** Plain ES modules, no build. The `Director` (timeline, lens, canvases) is replaced by a small
`PageView` that scales the same-origin iframe in a scrolling stage, tints `[data-f]` inside it with injected CSS, and
scrolls to a figure. The statements and the card are built at once, as on phones today.

**Tech Stack:** FastAPI page server, vanilla JS/CSS, pytest (static checks), Playwright scripts for the browser.

**Spec:** `docs/superpowers/specs/2026-12-20-reader-without-lens-design.md`

## Global Constraints
- Values shown are `facts[id].value_fmt` (statements) and the card's `display` fields, unchanged.
- No animation delays anything; nothing waits for a transition.
- Below 960 px the layout is unchanged.
- Every UI string removed is removed in all 9 languages (`tests/test_i18n.py` compares keys).
- Colours and fonts unchanged; tint `PAGE` from `web/themes.js` (read 0.14, live 0.32 of `0, 82, 255`).

## Review Focus
- A figure in the statements with no place on the page (`[data-f]` missing): its link goes to its page, no error.
- Opening another document while the page is still loading: the old view is not attached to the new analysis.
- Sheet opened/closed or window resized: the page rescales and stays on the same place.
- `?p=n` from Compare or Ask: the page opens there.
- A failed reading: the step list shows the error and "Back to search", as before.

---

### Task 1: The reader without the lens

**Files:** Modify `web/index.html`, `web/app.js`, `web/app.css`, `web/themes.js`, `web/i18n.js`;
Delete `web/lens.js`; Test `tests/test_portal.py`.

**Interfaces:** Produces `class PageView { constructor(a); goFigure(id: string); goPage(n: number); dispose() }`,
held in `state.view` (replaces `state.director`).

- [ ] Step 1: failing test `test_reader_has_no_lens_and_shows_every_figure_at_once` in `tests/test_portal.py`:
  `web/lens.js` does not exist; `index.html` has no `id="lens"`, `id="marks"`, `id="caption"`, `id="play"`,
  `id="restart"`, `id="r-counter"`, `id="pagebtn"`; `app.js` has no `targetSeconds`, `Director`, `lens.js`.
- [ ] Step 2: run it, expect FAIL.
- [ ] Step 3: implement.
  - HTML: stage = `#stage > #doc-size > #doc-layer > iframe#doc`; drop the two canvases, the caption, `#bar-reader`,
    `#progress`, Play, Restart and the separator; `lens-only` becomes `wide-only`.
  - JS: delete `BASE`, `targetSeconds`, `KEY_DWELL`, `HEADLINE`, `headline`, `smooth`, `easeOut`, `Director`, the
    play/restart/pages handlers, Space as a key, `state.director?.redraw()`; `renderCard()` needs only an analysis;
    the card loses "See the page". `Statements` is built full (`showAll(a, linked)` used by both layouts).
    `openAnalysis` builds statements and card first, opens the sheet without its slide-in, then loads the page.
    A cite button calls `state.view.goFigure(fid)`; a click on a figure on the page reveals its line.
  - CSS: stage scrolls; `#reader:has(.sheet.open) #stage` stops at the sheet; remove lens, caption, play, pages,
    counter and progress rules.
  - Page tint (injected `<style>` in the iframe): `.fm { background: rgba(PAGE.rgb, PAGE.read); mix-blend-mode:
    multiply }`, flash `.fl` 0.6 s from `PAGE.live`.
  - i18n: drop UI `play`, `pause`, `replay`, `restart`, `see_page`, `pages_list`, `page_of` and REPORT `counter`.
- [ ] Step 4: pytest passes; browser check `dev/nolens.js` (scratchpad): on a 1440×900 window each `td[data-f]` text
  equals `facts[id].value_fmt`, marks count = `[data-f]` with a fact, a cite click scrolls the stage and flashes;
  no page errors; phone layout unchanged.
- [ ] Step 5: commit.

### Task 2: The loading steps

**Files:** Modify `web/index.html`, `web/app.js`, `web/app.css`; Test `tests/test_portal.py`.

- [ ] Step 1: failing test `test_loading_lists_the_steps_and_polls_every_100_ms`: `index.html` has `id="load-steps"`;
  `follow()` sleeps 100.
- [ ] Step 2: run it, expect FAIL.
- [ ] Step 3: implement `stepTo(text)`: a step whose text differs only in digits updates the last row; else the last
  row gets `done` and a row is added. Rows: check icon (new `#i-check`) when done, pulsing dot when current, `err` on
  failure. Poll 100 ms. Done → `openAnalysis` at once.
- [ ] Step 4: pytest passes; browser check: reading a new filing shows ≥ 3 rows, then the reader, with no wait after
  the job is done.
- [ ] Step 5: commit.

### Task 3: README and pictures

- [ ] README "Read" bullet, step 2, GIF alt: no lens.
- [ ] Remake `reading.gif` (loading steps → marked page and statements → a line clicked); remake `statements.png`
  and `social-preview.png` if they show the lens.
- [ ] Full suite; commit; push the branch.
