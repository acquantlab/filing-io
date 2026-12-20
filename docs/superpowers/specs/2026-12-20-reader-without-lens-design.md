# The reader without the lens — design

Approved 2026-12-20 (option B).

## Why
The figures are read and checked on the server in 1.4–3.9 s (AAPL, MSFT, JPM 10-Ks). The lens then plays them back one
by one for 60–99 s, and the statements and the result card stay empty until it passes. The playback reads nothing: it
only adds time. What is worth keeping is the proof of the source: where each figure is printed.

## Goals
- Every figure, the statements and the result card are on screen as soon as the analysis opens.
- The original pages stay on wide screens, with every figure read already marked on them.
- A line of the statements takes the page to its figure, which flashes once.
- While a document is read, the loading screen shows the real steps, as they happen.

## Non-goals and anti-goals
- No change to how figures are read, rounded or formatted: what is shown is `facts[*].value_fmt` / `display`, as now.
- No animation that delays anything: no minimum duration, nothing waits for a transition to end.
- Phones and narrow windows (< 960 px) keep their layout.

## Approaches
- A. Statements and result card only, everywhere (the phone layout). Simplest; loses the page, the proof of the source.
- **B. (chosen)** The page on the left, scrollable, every figure marked; the sheet on the right, open and full.
- Keep the lens as an option: rejected by the user (remove it entirely).

## Design
Reader, from 960 px:
- The stage scrolls; the document is scaled to fit the space left of the sheet. Figures are marked with a tint inside
  the page (CSS injected in the same-origin iframe), all at once; no canvas.
- The sheet (statements, result card, AI context) opens with the reader, without its slide-in.
- A line's page link scrolls the page to the figure (smooth; instant with reduced motion) and flashes it for 0.6 s.
  A figure clicked on the page puts its line in view in the sheet.
- `?p=n` (a page cited by Compare or Ask) opens the reader on that page.
- The bottom bar keeps Statements, AI context, Download and More. Gone: Play/Pause, Restart, the counter of figures
  read, the page picker, the top progress line, the caption under the lens, the "See the page" button, Space as a key.

Loading screen: under the bar, the steps of the reading as a ruled list. Done steps carry a check and go grey; the
step in progress is in ink with a pulsing blue dot. A step whose text changes only in its numbers (OCR "page 3 of
40") is updated in place. With reduced motion nothing moves. The job is polled every 100 ms (was 250 ms).

Timing removed: `BASE`, `targetSeconds`, `KEY_DWELL`, `HEADLINE` and the lens' spring (`web/app.js`, `web/lens.js`).

## Assets
- `docs/screenshots/reading.gif`: new — the loading steps in real time, then the page marked with the statements, then
  a line clicked and the page going to its figure. README text and alt describe it.
- `statements.png`, `social-preview.png`: remade if they show the lens.

## Checks
- Browser: on opening, every cell of the statements and every tile of the card equals the analysis' own value, and
  there are as many marks on the page as figures with a place on it.
- The whole suite.
