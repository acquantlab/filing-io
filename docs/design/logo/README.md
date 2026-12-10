# Logo: Chart page

A page whose top edge is a line of prices, with two lines of text across it: the filing and the market it moves, in
one shape. White on blue `#0052FF`; as a bare mark, `#0052FF` on light grounds and `#4C82FF` on dark.

- `mark.svg`: the bare mark (currentColor, even-odd), 32-unit grid: the text lines are 2 units thick, 1 px at 16 px.
- `build.js`: writes `mark.svg`, `web/icon.svg` (favicon: the mark on the whole 32 grid, pixel-aligned at 16 and 32 px),
  `icon.svg` (1024 px icon on the 824/1024 grid, for the iOS app) and renders `icon.png`, `web/icon.png`,
  `logo-sizes.png`.
- `candle.svg`, `wick.svg`, `stack.svg`, `chart.svg`, `marks.js`, `sheet.png`: the four candidates (chart was chosen).
  At small sizes the price line with its rise at the right can read as a factory roof.
