// The Compare screen (filled in by the next step of the portal).
export function initCompare(ctx) {
  const root = ctx.$("#compare");
  return { show() { root.innerHTML = ""; } };
}
