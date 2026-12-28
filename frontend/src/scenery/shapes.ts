// What the cover pictures are made of: trees, rock, mountains, grass and clouds. Reckoned from a few numbers, always the same
// ones, and handed back as the text of an SVG. Nothing here knows anything about a home.

/** Numbers that look random and are the same on every device. */
export const rnd = (s: number) => () => (s = (s * 16807) % 2147483647) / 2147483647;
export const f = (n: number) => +n.toFixed(1);


// ------------------------------------------------------------------ trees: 100 high, their foot is at 0/0

interface Tree { d: string; hi: string; snow: string }
/** A spruce: floor by floor of hanging branches, each of another length, with twigs that hang down. */
function spruce(seed: number, wide: number, n: number, droop: number, rag = 1): Tree {
  const r = rnd(seed), lean = (r() - .5) * 3.4, cx = (y: number) => lean * Math.pow(Math.max(0, -y) / 100, 1.6);
  let d = `M${f(cx(-101))} -102L${f(cx(-92) + .9)} -91 ${f(cx(-55) + 1)} -55 1.9 4H-1.9L${f(cx(-55) - 1)} -55 ${f(cx(-92) - .9)} -91Z`, hi = "", snow = "";
  for (let i = 0; i < n; i++) {
    const t = (i + .3 + r() * .55) / n, y = -98 + t * 90;
    for (const side of r() < .5 ? [-1, 1] : [1, -1]) {
      let L = (wide / 2) * Math.pow(t, .8) * (.68 + r() * .5); if (r() < .12) L *= .5; L = Math.max(1.3, L);
      const dr = droop * (.45 + t * .75) * (.75 + r() * .5), x0 = cx(y), yy = y + (r() - .5) * 2, th = 1 + L * .155, ex = x0 + side * L, ey = yy + L * dr;
      const at = (u: number) => [x0 + side * L * u, yy + L * dr * Math.pow(u, 1.55)], mx = x0 + side * L * .52, my = yy + L * dr * .22 - th * .5;
      const k = L > 11 ? 5 : L > 6 ? 4 : L > 3 ? 3 : 2; let low = "";
      for (let j = 1; j <= k; j++) { const [bx, by] = at(1 - j / (k + .7)), hang = th * (.8 + r() * 1.7) * rag; low += ` ${f(bx + side * L * .07)} ${f(by + th * .3)} ${f(bx + side * (r() - .3) * 1.2)} ${f(by + hang + th * .4)}`; }
      d += `M${f(x0)} ${f(yy - th)}Q${f(mx)} ${f(my)} ${f(ex)} ${f(ey - L * .04)}L${low} ${f(x0)} ${f(yy + th * 1.7)}Z`;
      const edge = (from: number, thick: number) => { const [ax, ay] = at(from); return `M${f(ax)} ${f(ay - th * .75)}Q${f(x0 + side * L * .7)} ${f(yy + L * dr * .42 - th * .3)} ${f(ex)} ${f(ey - L * .04)}Q${f(x0 + side * L * .7)} ${f(yy + L * dr * .42 + th * thick)} ${f(ax)} ${f(ay + th * thick * .6)}Z`; };
      if (side > 0 ? r() < .85 : r() < .18) hi += edge(.18 + r() * .3, .35);
      if (r() < .82) snow += edge(.08 + r() * .3, .5);
    }
  }
  return { d, hi, snow: snow + `M${f(cx(-101))} -102l1.2 7-1.4 1.5-1-1.7Z` };
}
/** A pine: a high, bent trunk with flat tufts at the top. */
function pine(seed: number): Tree {
  const r = rnd(seed), b = (r() - .5) * 12, tx = (y: number) => b * Math.sin((-y / 100) * Math.PI) * .7 + (r() - .5) * .4;
  const w = (y: number) => .75 + 1.7 * (1 + y / 100); let d = "", hi = "", snow = "";
  const ys = [4, -20, -42, -62, -80, -92], L = ys.map((y) => [tx(y), y, w(Math.min(0, y))]);
  d += `M${L.map(([x, y, q]) => `${f(x + q)} ${y}`).join("L")}L${L.reverse().map(([x, y, q]) => `${f(x - q)} ${y}`).join("L")}Z`; L.reverse();
  const stub = (y: number, s: number, l: number) => { const x = tx(y); d += `M${f(x)} ${y}l${f(s * l)} ${f(-l * .35)} ${f(-s * .3)} 1.1 ${f(-s * l)} ${f(l * .35 + .3)}Z`; };
  stub(-38, 1, 6 + r() * 4); stub(-46, -1, 7 + r() * 4); stub(-30, -1, 4);
  const blob = (x: number, y: number, a: number, h: number) => {
    const n = 15, p = Array.from({ length: n }, (_, i) => { const g = (i / n) * Math.PI * 2, q = .8 + r() * .36, s = Math.sin(g); return [x + Math.cos(g) * a * q, y + s * h * (s > 0 ? .55 : 1.05) * q]; });
    const mid = (m: number[], o: number[]) => [(m[0] + o[0]) / 2, (m[1] + o[1]) / 2], s0 = mid(p[n - 1], p[0]);
    d += `M${f(s0[0])} ${f(s0[1])}` + p.map((q, i) => { const m = mid(q, p[(i + 1) % n]); return `Q${f(q[0])} ${f(q[1])} ${f(m[0])} ${f(m[1])}`; }).join("") + "Z";
    hi += `M${f(x + a * .05)} ${f(y - h * .85)}Q${f(x + a * .75)} ${f(y - h * .95)} ${f(x + a * .92)} ${f(y - h * .05)}Q${f(x + a * .55)} ${f(y - h * .5)} ${f(x + a * .05)} ${f(y - h * .85)}Z`;
    snow += `M${f(x - a * .85)} ${f(y - h * .25)}Q${f(x - a * .5)} ${f(y - h * 1.15)} ${f(x + a * .1)} ${f(y - h)}T${f(x + a * .9)} ${f(y - h * .2)}Q${f(x + a * .4)} ${f(y - h * .55)} ${f(x)} ${f(y - h * .5)}T${f(x - a * .85)} ${f(y - h * .25)}Z`;
  };
  const top = tx(-92);
  for (const [x, y, a, h] of [[0, -94, 11, 6], [11, -86, 13, 5.5], [-12, -83, 13, 5.5], [3, -77, 16, 6.5], [17, -72, 11, 4.6], [-17, -70, 12, 4.8], [-6, -62, 10, 4], [11, -60, 9, 3.6]]) {
    const X = top + x + (r() - .5) * 5, Y = y + (r() - .5) * 4, bx = tx(Y + 9); d += `M${f(bx - .6)} ${f(Y + 10)}Q${f((bx + X) / 2)} ${f(Y + 6)} ${f(X)} ${f(Y)}l.8 1Q${f((bx + X) / 2 + 1)} ${f(Y + 8)} ${f(bx + .6)} ${f(Y + 12)}Z`; blob(X, Y, a * (.85 + r() * .3), h * (.85 + r() * .3));
  }
  return { d, hi, snow };
}
let trees = "";
/** The trees as templates for `row`. They have to be in the same document as what uses them. Reckoned once, when a picture needs them. */
export const treeDefs = () => (trees ||= `<defs>${Object.entries({
  a: spruce(11, 30, 24, .42), b: spruce(29, 42, 23, .5, 1.15), c: spruce(47, 35, 26, .36, .9), d: spruce(83, 25, 22, .6, 1.3), e: spruce(101, 50, 17, .34, 1.2), f: pine(31), g: pine(67), s: spruce(7, 34, 12, .42), t: spruce(19, 26, 11, .5), u: spruce(23, 42, 12, .4),
}).map(([k, v]) => `<path id="tr-${k}" d="${v.d}"/><path id="trh-${k}" d="${v.hi}"/><path id="trs-${k}" d="${v.snow}"/>`).join("")}</defs>`);

let count = 0;
/** A name for a gradient that no other one has, also when something is added to it. */
export const name = () => `c${++count}-`;

/** `at`: how high the ground is · `tall`: how high the trees are · `kinds`: which ones · `top` and `foot`: above the colour of the forest, below it disappears in the mist */
interface Row { seed: number; step: number; at: (x: number) => number; tall: (x: number) => number; kinds: string; top: string; foot: string; hi?: number; snow?: number; ground?: boolean; mist?: number }
/** A row of trees. */
export function row({ seed, step, at, tall, kinds, top, foot, hi = 0, snow = 0, ground = true, mist = .9 }: Row): string {
  const r = rnd(seed), id = name(), put: [number, number, number, string, number, number][] = [];
  for (let x = -20; x < 925; x += step * (.45 + r() * 1.1)) { const h = tall(x) * (.62 + r() * .62); if (h < 5) { r(); continue; } put.push([x, at(x) + 1 + r() * 3, h, kinds[Math.floor(r() * kinds.length)], r() < .5 ? -1 : 1, .88 + r() * .26]); }
  put.sort((a, b) => a[1] - b[1]);
  const use = (pre: string) => put.map(([x, y, h, k, s, w]) => `<use href="#${pre}-${k}" transform="translate(${f(x)} ${f(y)}) scale(${(h / 100 * w * (pre === "trh" ? 1 : s)).toFixed(3)} ${(h / 100).toFixed(3)})"/>`).join("");
  let g = "M0 245"; for (let x = 0; x <= 900; x += 15) g += `L${x} ${f(at(x))}`;
  return `<defs><linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="-100" y2="6"><stop offset="0" stop-color="${top}"/><stop offset=".45" stop-color="${top}"/><stop offset="1" stop-color="color-mix(in oklab, ${top} ${Math.round(100 - mist * 100)}%, ${foot})"/></linearGradient></defs>
    ${ground ? `<path fill="color-mix(in oklab, ${top} ${Math.round(100 - mist * 100)}%, ${foot})" d="${g}L900 245Z"/>` : ""}<g fill="url(#${id})">${use("tr")}</g>${snow ? `<g class="snowy" opacity="${snow}">${use("trs")}</g>` : hi ? `<g class="lit" opacity="${hi}">${use("trh")}</g>` : ""}`;
}

/** Grass: many bent blades. [x, y, how high, how many, how wide] */
export const grass = (seed: number, list: number[][]) => { const r = rnd(seed); return list.map(([x, y, h, n, wide]) => Array.from({ length: n }, () => { const a = x + (r() - .5) * wide, k = h * (.45 + r() * .7), b = (r() - .5) * k * .95; return `M${f(a - .6)} ${f(y + 2)}Q${f(a + b * .2)} ${f(y - k * .6)} ${f(a + b)} ${f(y - k)}Q${f(a + b * .3 + .8)} ${f(y - k * .5)} ${f(a + .7)} ${f(y + 2)}Z`; }).join("")).join(""); };
/** Mountains with a ridge, a side in the shade and a field of snow. The light comes from `sun`. */
export function peaks(seed: number, list: number[][], base: number, fill: string, shade: string, sun = 566, snow = .5): string {
  const r = rnd(seed), P = (l: number[][]) => l.map((p) => `${f(p[0])} ${f(p[1])}`).join(" ");
  return list.map(([x, y, w]) => {
    const h = base - y, V = [0, .12, .26, .4, .55, .72, 1], side = (s: number) => V.map((v, i) => [x + s * w / 2 * (i && i < 6 ? Math.pow(v, 1.18) + (r() - .5) * .07 : v), y + h * v]);
    const a = side(-1), b = side(1), lit = x < sun ? 1 : -1, L = lit > 0 ? b : a, D = lit > 0 ? a : b, spine = V.map((v, i) => [x + (i && i < 6 ? (i % 2 ? 1 : -1) * w * .018 * (1 + v) : 0) + lit * w * .05 * v, y + h * v]);
    const on = (e: number[][], v: number) => { let i = 1; while (i < 6 && V[i] < v) i++; const u = (v - V[i - 1]) / (V[i] - V[i - 1]); return [e[i - 1][0] + (e[i][0] - e[i - 1][0]) * u, y + h * v]; };
    // snow between the edge and the ridge, frayed below
    const cap = (e: number[][], deep: number, n: number) => { const o: number[][] = []; for (let i = 0; i <= n; i++) { const u = i / n, v = deep * (i % 2 ? .62 + r() * .16 : .92 + r() * .22) * (1 - Math.abs(u - .35) * .3), p = on(e, v), q = on(spine, v); o.push([p[0] + (q[0] - p[0]) * u, y + h * v]); } return `M${f(x)} ${f(y)}L${P(V.slice(1).filter((v) => v < deep * .7).map((v) => on(e, v)))} ${P(o)} ${P(V.slice(1).filter((v) => v < deep * .6).reverse().map((v) => on(spine, v)))}Z`; };
    return `<path fill="${fill}" d="M${P(a)}L${P([...b].reverse())}Z"/><path fill="${shade}" d="M${P(D)}L${P([...spine].reverse())}Z"/><path class="lit" opacity="${snow * .22}" d="M${P(L)}L${P([...spine].reverse())}Z"/><path class="lit" opacity="${snow}" d="${cap(L, .44, 8)}"/><path class="lit" opacity="${snow * .4}" d="${cap(D, .3, 6)}"/>`;
  }).join("");
}
/** Rock of many small faces, one path for each brightness. `right(y)`: its edge. The light comes from above on the right. */
export function rock(seed: number, x0: number, right: (y: number) => number, top: (x: number) => number, y1: number, nx: number, ny: number): string {
  const r = rnd(seed), pt = (i: number, j: number) => { const y = top(0) + (y1 - top(0)) * (j / ny), R = right(y), u = i / nx, x = x0 + (R - x0) * u, inside = i > 0 && i < nx, step = (R - x0) / nx; return [x + (inside ? (r() - .5) * step * .95 : 0), j === 0 ? top(x) : y + (j < ny ? (r() - .5) * (y1 - top(0)) / ny * .85 : 0)]; };
  const G = Array.from({ length: ny + 1 }, (_, j) => Array.from({ length: nx + 1 }, (_, i) => pt(i, j))), tone: Record<string, string[]> = {};
  const put = (a: number[], b: number[], c: number[], u: number) => { const slant = (c[0] - a[0]) * .035 + (b[1] - a[1]) * .02, k = Math.max(-3, Math.min(3, Math.round((u - .62) * 3.4 + slant + (r() - .5) * 3.2))); (tone[k] ??= []).push(`M${f(a[0])} ${f(a[1])}L${f(b[0])} ${f(b[1])} ${f(c[0])} ${f(c[1])}Z`); };
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) { const [a, b, c, d] = [G[j][i], G[j][i + 1], G[j + 1][i + 1], G[j + 1][i]], u = i / nx; if (r() < .5) { put(a, b, c, u); put(a, c, d, u); } else { put(a, b, d, u); put(b, c, d, u); } }
  return Object.entries(tone).map(([k, d]) => +k === 0 ? "" : `<path ${+k > 0 ? 'class="lit"' : 'fill="#0d0b11"'} opacity="${f((+k > 0 ? .065 : .11) * Math.abs(+k) * 100) / 100}" d="${d.join("")}"/>`).join("");
}
/** Flat banks of clouds, straight below and soft above. [x, y, how wide, how high] */
export const clouds = (seed: number, list: number[][]) => { const r = rnd(seed), id = name(); return `<defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="var(--lit)" stop-opacity=".5"/><stop offset="1" stop-color="var(--lit)" stop-opacity=".05"/></linearGradient></defs>` + list.map(([x, y, w, h], i) => {
  const n = Math.max(4, Math.round(w / 26)); let d = `M${x} ${y}`; for (let k = 0; k < n; k++) { const s = w / n, up = h * Math.sin(((k + .5) / n) * Math.PI) * (.6 + r() * .7), px = x + (k + 1) * s, down = k === n - 1 ? 0 : h * Math.sin(((k + 1) / n) * Math.PI) * .42; d += `C${f(px - s * .95)} ${f(y - up * 1.25)} ${f(px - s * .1)} ${f(y - up * 1.2)} ${f(px)} ${f(y - down)}`; }
  return `<path class="cloud" style="--i:${i}" fill="url(#${id})" d="${d}Q${f(x + w * .7)} ${f(y + h * .16)} ${f(x + w * .45)} ${f(y + h * .06)}T${x} ${y}Z"/>`; }).join(""); };
