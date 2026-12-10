// Four minimal marks for filing.io, on a 32-unit grid (crisp at 16 px): each one a filing and a figure of finance.
// node marks.js writes <id>.svg (the bare mark, in currentColor).
const fs = require('fs');
const M = {
  // 1. Candle page: a page with a folded corner, one candlestick cut through it
  candle: `<path fill-rule="evenodd" d="M7 4h12l6 6v18H7zM15 8v4h-2v8h2v4h2v-4h2v-8h-2V8z"/>`,
  // 2. Candle filing: the body of a candlestick is a page with a folded corner, its wicks above and below
  wick: `<path d="M15 2h2v6h-2zM15 24h2v6h-2z"/><path d="M10 8h9l3 3v13H10z"/>`,
  // 3. Pages that rise: three filed pages, overlapping, each taller than the last
  stack: `<path d="M4 15h6l3 3v10H4z"/><path stroke="var(--ground,#140D1F)" stroke-width="2" d="M11 10h6l3 3v15h-9z"/><path stroke="var(--ground,#140D1F)" stroke-width="2" d="M18 4h6l3 3v21h-9z"/>`,
  // 4. Chart page: a page whose top edge is a line of prices, two lines of text across it
  chart: `<path fill-rule="evenodd" d="M6 28V17l7-5 5 3 8-9v22zM9 20v2h14v-2zM9 24v2h10v-2z"/>`,
};
for (const [id, body] of Object.entries(M))
  fs.writeFileSync(`${id}.svg`, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" fill="currentColor">${body}</svg>\n`);
