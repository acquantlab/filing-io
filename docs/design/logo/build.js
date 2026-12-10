// The chosen mark (4 · Chart page): a page whose top edge is a line of prices, two lines of text across it.
// node build.js <repo>  writes mark.svg and icon.svg here (1024 px icon, for the iOS app), web/icon.svg, and renders the PNGs.
const { chromium } = require('playwright'); const fs = require('fs'); const path = require('path');
const repo = process.argv[2];
// 32-unit grid: the text lines 2 units thick (1 px at 16 px), cut out of the page (even-odd)
const D = 'M6 28V17l7-5 5 3 8-9v22zM9 20v2h14v-2zM9 24v2h10v-2z';
const GROUND = '#0052FF', LILAC = '#FFFFFF';   // blue tile, white mark
const mark = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" fill="currentColor"><path fill-rule="evenodd" d="${D}"/></svg>\n`;
// favicon and small sizes: the mark on the whole 32 grid, pixel-aligned at 16 and 32 px
const small = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <!-- filing.io: a page whose top edge is a line of prices. Favicon, 16-32 px -->
  <rect width="32" height="32" rx="7" fill="${GROUND}"/><path fill="${LILAC}" fill-rule="evenodd" d="${D}"/>
</svg>\n`;
// the app icon on the macOS grid: an 824 px tile with a 186 px corner on a 1024 canvas, the mark at 17 px a unit
const big = `<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
  <!-- filing.io: a page whose top edge is a line of prices, two lines of text across it; white on blue.
       macOS icon grid: an 824 px tile with a 186 px corner on a 1024 px canvas, the mark centred on it.
       Rendered to icon.png (1024 px, transparent outside the tile). -->
<defs><filter id="tile-shadow" x="-10%" y="-10%" width="120%" height="125%"><feGaussianBlur in="SourceAlpha" stdDeviation="9"/><feOffset dy="9"/><feComponentTransfer><feFuncA type="linear" slope=".30"/></feComponentTransfer><feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>
<g filter="url(#tile-shadow)"><rect x="100" y="100" width="824" height="824" rx="186" fill="${GROUND}"/></g>
<path fill="${LILAC}" fill-rule="evenodd" transform="translate(240 223) scale(17)" d="${D}"/>
</svg>\n`;
fs.writeFileSync('mark.svg', mark);
fs.writeFileSync(path.join(repo, 'web/icon.svg'), small);
fs.writeFileSync('icon.svg', big);
(async () => {
  const b = await chromium.launch();
  const shoot = async (svg, size, out) => {
    const p = await b.newPage({ viewport: { width: size, height: size } });
    await p.setContent(`<style>html,body{margin:0;background:transparent}svg{display:block;width:${size}px;height:${size}px}</style>${svg}`);
    await p.screenshot({ path: out, omitBackground: true }); await p.close();
  };
  await shoot(big, 1024, 'icon.png');
  const tmp = process.env.TMPDIR || '/tmp';
  for (const s of [16, 24, 32]) await shoot(small, s, path.join(tmp, `ico-${s}.png`));
  // web/icon.png (the slides' cover): the app icon cut to its tile
  await shoot(big.replace('viewBox="0 0 1024 1024"', 'viewBox="100 100 824 824"').replace(/<g filter[^\n]*\n/, `<rect x="100" y="100" width="824" height="824" rx="186" fill="${GROUND}"/>\n`), 256, path.join(repo, 'web/icon.png'));
  // the sizes sheet: tile 128/32/16, bare mark on light and dark
  const tile = (s) => `<div style="width:${s}px;height:${s}px">${small}</div>`;
  const bare = (s, c) => `<div style="width:${s}px;height:${s}px;color:${c}">${mark}</div>`;
  const p = await b.newPage({ viewport: { width: 900, height: 230 }, deviceScaleFactor: 2 });
  await p.setContent(`<style>body{margin:0;background:#16181D;font:600 17px system-ui;color:#EEE8F7;display:flex;gap:28px;align-items:center;padding:24px}
    svg{width:100%;height:100%;display:block}.l,.d{display:flex;gap:16px;align-items:center;padding:14px 18px;border-radius:8px}
    .l{background:#FFFFFF;color:#0A0B0D}.d{background:#0A0B0D}</style>
    <div style="width:160px;height:160px">${big.replace('viewBox="0 0 1024 1024"', 'viewBox="90 90 844 860"')}</div>${tile(32)}${tile(16)}
    <div class="l">${bare(32, '#0052FF')}${bare(16, '#0052FF')}<span>filing.io</span></div>
    <div class="d">${bare(32, '#4C82FF')}${bare(16, '#4C82FF')}<span>filing.io</span></div>`);
  await p.screenshot({ path: 'logo-sizes.png', fullPage: true });
  await b.close();
})();
