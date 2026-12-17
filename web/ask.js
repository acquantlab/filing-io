// The Ask screen (filled in by the next step of the portal).
export function initAsk(ctx) {
  const root = ctx.$("#ask");
  return { show() { root.innerHTML = ""; } };
}
