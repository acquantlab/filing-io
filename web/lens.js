// The lens: a 2 px ring that moves over the original pages and frames the figure being read. The figure itself is
// tinted on the page (app.js) and named in the caption under the lens. Positions are in document pixels; (x, y) is the
// centre of the ring.

export const COLORS = { rim: "#0052ff" };

// the ring, centred on the origin; R is the radius of the glass, px the size of a screen pixel in document pixels
function drawLens(ctx, R, px = 1) {
  const w = 2 * px;
  ctx.save();
  ctx.strokeStyle = COLORS.rim; ctx.lineWidth = w;
  ctx.beginPath(); ctx.arc(0, 0, R + w / 2, 0, Math.PI * 2); ctx.stroke();
  ctx.restore();
}

export class Lens {
  constructor(U = 1) {
    this.R = Math.max(13, Math.min(36, 20 * U));   // a little taller than a line of the document's text
    this.x = 0; this.y = 0;
    this.bv = { x: 0, y: 0 };
    this.speed = 1;
  }

  place(x, y) {
    this.x = x; this.y = y;
    this.bv = { x: 0, y: 0 };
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
  }

  // ctx is in document coordinates
  draw(ctx, px) {
    ctx.save();
    ctx.translate(this.x, this.y);
    drawLens(ctx, this.R, px);
    ctx.restore();
  }
}
