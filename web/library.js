// The Library screen (filled in by the next step of the portal).
export function initLibrary(ctx) {
  const root = ctx.$("#library");
  return { show() { root.innerHTML = ""; } };
}
