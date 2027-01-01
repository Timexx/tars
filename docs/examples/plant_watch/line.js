// A line through what was measured, as wide as there is room.
export function draw(svg, points) {
  const all = points.map((p) => ({ at: p.at, v: Number(p.state) })).filter((p) => Number.isFinite(p.v));
  if (all.length < 2) return undefined;
  const from = all[0].at, span = all[all.length - 1].at - from || 1, low = Math.min(...all.map((p) => p.v)), high = Math.max(...all.map((p) => p.v)), tall = high - low || 1;
  const path = all.map((p, i) => `${i ? "L" : "M"}${(((p.at - from) / span) * 300).toFixed(1)} ${(85 - ((p.v - low) / tall) * 80).toFixed(1)}`).join("");
  return svg`<svg class="line" viewBox="0 0 300 90" preserveAspectRatio="none" aria-hidden="true"><path d=${path} fill="none" stroke="var(--warm)" stroke-width="2.5" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>`;
}
