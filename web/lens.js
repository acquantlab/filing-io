// The lens: a magnifying glass that moves over the original pages. On a figure it opens to a white glass with the
// figure enlarged in the document's own type, and the highlighter's stroke running under it; the same stroke stays on
// the page (app.js). On a heading it closes to a 2 px ring. Positions are in document pixels; (x, y) is the centre.

export const COLORS = { rim: "#0052ff", mark: "rgba(0, 82, 255, .32)" };

const easeInOut = (u) => u * u * (3 - 2 * u);

// the highlighter's stroke: a rectangle with uneven corners, like a marker's tip
export function stroke(ctx, x, y, w, h) {
  const r = [h * 0.16, h * 0.42, h * 0.2, h * 0.48].map((v) => Math.max(0, Math.min(v, w / 2)));
  ctx.beginPath();
  if (ctx.roundRect) ctx.roundRect(x, y, w, h, r); else ctx.rect(x, y, w, h);
  ctx.fill();
}

export class Lens {
  constructor(U = 1) {
    this.R = Math.max(13, Math.min(36, 20 * U));   // the ring: a little taller than a line of the document's text
    this.G = Math.max(34, Math.min(100, 52 * U));  // the glass; wider, up to 1.8 times, for a long figure
    this.wide = this.G; this.fit = { text: null };
    this.x = 0; this.y = 0;
    this.bv = { x: 0, y: 0 };
    this.speed = 1;
    this.glass = 0; this.open = 0; this.snap = false;   // how open the glass is, and how open it is going
    this.text = ""; this.font = null; this.ink = "#000"; this.mark = 1;
  }

  place(x, y) {
    this.x = x; this.y = y;
    this.bv = { x: 0, y: 0 };
    this.glass = this.open;
    this.snap = true;
  }

  // what the glass shows: a figure as printed, in the font of the page (size in document pixels), or nothing
  show(text, font) {
    this.open = text ? 1 : 0;
    if (!text) return;
    this.text = text;
    this.font = font;
    this.ink = font.color || "#000";
  }

  radius() {
    return this.R + (this.wide - this.R) * easeInOut(this.glass);
  }

  // follow a moving goal with a critically damped spring: it glides, and never bounces. The spring is stepped at
  // most 1/120 s at a time: in one step of a slow frame (from about 1/30 s) it would swing wider at every frame
  update(goal, dt) {
    dt = Math.max(1e-4, Math.min(dt, 0.05));
    const k = 360, c = 2 * Math.sqrt(k), n = Math.ceil(dt * 120), h = dt / n;
    for (let i = 0; i < n; i++) {
      this.bv.x += (k * (goal.x - this.x) - c * this.bv.x) * h;
      this.bv.y += (k * (goal.y - this.y) - c * this.bv.y) * h;
      this.x += this.bv.x * h; this.y += this.bv.y * h;
    }
    const e = Math.min(1, dt * 9);
    this.glass += (this.open - this.glass) * e;
    this.wide += ((this.fit.G || this.G) - this.wide) * e;
  }

  // the figure's type in the glass: 1.7 times its size on a glass wide enough for it, up to 1.8 times the usual
  // width; past that the type is smaller
  sizeText(ctx) {
    const f = this.font, font = (size) => `${f.fontStyle} ${f.fontWeight} ${size}px ${f.fontFamily}`;
    let size = f.size * 1.7;
    ctx.font = font(size);
    const w = ctx.measureText(this.text).width, G = Math.max(this.G, Math.min(1.8 * this.G, w / 1.56));
    if (w > 1.56 * G) size *= 1.56 * G / w;
    this.fit = { text: this.text, base: f, font: font(size), size, G };
  }

  // ctx is in document coordinates; px is a screen pixel in document pixels, dev a screen pixel in canvas pixels
  draw(ctx, px, dev = 1) {
    const g = easeInOut(this.glass), r = this.radius(), w = 2 * px;
    ctx.save();
    ctx.translate(this.x, this.y);
    if (g > 0.01) {
      ctx.save();                                  // the glass, lifted off the page by its shadow
      ctx.shadowColor = `rgba(0, 40, 140, ${0.24 * g})`;
      ctx.shadowBlur = 22 * dev; ctx.shadowOffsetY = 8 * dev;
      ctx.fillStyle = `rgba(255, 255, 255, ${g})`;
      ctx.beginPath(); ctx.arc(0, 0, r, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
      if (this.text && this.font) {
        ctx.save();
        ctx.beginPath(); ctx.arc(0, 0, r, 0, Math.PI * 2); ctx.clip();
        ctx.globalAlpha = g;
        if (this.fit.text !== this.text || this.fit.base !== this.font) this.sizeText(ctx);
        if (this.snap) { this.wide = this.fit.G; this.snap = false; }      // placed: no growing into place
        const { size } = this.fit;
        ctx.font = this.fit.font;
        const tw = ctx.measureText(this.text).width, h = size * 1.05;
        ctx.fillStyle = COLORS.mark;
        if (this.mark > 0) stroke(ctx, -tw / 2 - size * 0.18, -h / 2, (tw + size * 0.36) * this.mark, h);
        ctx.fillStyle = this.ink;
        ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.fillText(this.text, 0, size * 0.04);
        ctx.restore();
      }
      ctx.strokeStyle = `rgba(0, 82, 255, ${0.1 * g})`;        // a faint halo round the rim
      ctx.lineWidth = 6 * px;
      ctx.beginPath(); ctx.arc(0, 0, r + w + 3 * px, 0, Math.PI * 2); ctx.stroke();
    }
    ctx.strokeStyle = COLORS.rim; ctx.lineWidth = w;
    ctx.beginPath(); ctx.arc(0, 0, r + w / 2, 0, Math.PI * 2); ctx.stroke();
    ctx.restore();
  }
}
