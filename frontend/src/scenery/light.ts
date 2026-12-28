// The two cover pictures that are painted anew all the time: the northern lights and the flow. Both are reckoned small and
// then enlarged softly, so that an old tablet on the wall can keep up.
import { rnd } from "./shapes";

// ------------------------------------------------------------------ northern lights
// Three curtains fold, wander and are mirrored in the lake. In the world of the pictures the sky reaches from y -340 to the
// shore at 144.

const W = 360, UNIT = 2.5, TOP = -340, SHORE = 144, H = Math.round((SHORE - TOP) / UNIT);
const smooth = (a: number, b: number, x: number) => { const u = Math.min(1, Math.max(0, (x - a) / (b - a))); return u * u * (3 - 2 * u); };
/** `y` where it hangs, `a` how much it swings, `h` how high it reaches, `k` how often it folds, `s` its own beginning, `i` how bright */
const CURTAINS = [
  { y: 84, a: 19, h: 150, k: 5.4, s: 3, i: 1.05, low: [70, 250, 165], up: [60, 150, 225] },
  { y: 34, a: 24, h: 200, k: 3.9, s: 91, i: .62, low: [60, 225, 190], up: [130, 110, 235] },
  { y: 112, a: 11, h: 84, k: 6.6, s: 47, i: .5, low: [140, 250, 150], up: [180, 110, 225] },
];
interface Sky { canvas: HTMLCanvasElement; g: CanvasRenderingContext2D; image: ImageData; sum: Float32Array; noise: number[]; fade: Float32Array; at: number }
let sky: Sky | undefined;
function begin(): Sky | undefined {
  const canvas = document.createElement("canvas");
  canvas.width = W; canvas.height = H;
  const g = canvas.getContext("2d"), r = rnd(4242);
  return g ? { canvas, g, image: g.createImageData(W, H), sum: new Float32Array(W * H * 3), noise: Array.from({ length: 512 }, () => r()), fade: Float32Array.from({ length: 1024 }, (_, i) => Math.exp(-i / 128)), at: NaN } : undefined;
}
/** The sky at this moment. Several pictures share it. */
function paint(t: number): Sky | undefined {
  sky ??= begin();
  if (!sky || sky.at === t) return sky;
  const { noise, fade, sum, image, g } = sky;
  const no = (x: number) => { const i = Math.floor(x), u = x - i, k = u * u * (3 - 2 * u); return noise[i & 511] * (1 - k) + noise[(i + 1) & 511] * k; }, ex = (v: number) => (v >= 7.99 ? 0 : fade[(v * 128) | 0]);
  sky.at = t; sum.fill(0);
  for (const c of CURTAINS) for (let x = 0; x < W; x++) {
    const u = x / W, fold = no(u * 2.6 + t * .021 + c.s) * 2.1, p = u * c.k + fold;
    const base = (c.y + c.a * Math.sin(p * 1.9 + t * .09) + c.a * .5 * Math.sin(p * 4.3 - t * .13 + c.s) - TOP) / UNIT;
    // where the curtain folds it is denser and shines brighter
    const dense = .5 + .85 * Math.pow(Math.abs(Math.cos(p * 1.9 + t * .09)), 5), patch = smooth(.08, .72, no(u * 3.4 - t * .034 + c.s * 7));
    const rays = .52 + .3 * no(u * 24 + t * .16 + fold * 3) + .22 * no(u * 58 - t * .21 + fold * 5) + .08 * no(u * 110 + t * .3), high = (c.h / UNIT) * (.45 + .8 * no(u * 7 + t * .07 + c.s * 3)) * (.75 + .45 * rays);
    const bright = c.i * dense * (.2 + .8 * patch) * rays, to = Math.min(H - 1, Math.ceil(base + 6));
    for (let y = 0; y <= to; y++) {
      const v = (base - y) / high, q = (base - y) / 2.1, k = (v < 0 ? ex(q * q) : ex(v * 2.7) * (1 - .22 * ex(v * 16))) * bright * smooth(0, 26, y);
      if (k < .004) continue;
      const m = smooth(.06, .9, v), rim = Math.abs(v) < .06 ? .26 * ex(Math.abs(v) * 30) : 0, o = (y * W + x) * 3;
      sum[o] += k * (c.low[0] * (1 - m) + c.up[0] * m + 190 * rim); sum[o + 1] += k * (c.low[1] * (1 - m) + c.up[1] * m); sum[o + 2] += k * (c.low[2] * (1 - m) + c.up[2] * m + 90 * rim);
    }
  }
  const D = image.data;
  for (let i = 0; i < W * H; i++) {
    const R = sum[i * 3], G = sum[i * 3 + 1], B = sum[i * 3 + 2], M = Math.max(R, G, B, 1), o = i * 4;
    D[o] = (R / M) * 255; D[o + 1] = (G / M) * 255; D[o + 2] = (B / M) * 255;
    // half a step up or down, or the dark sky would show rings
    D[o + 3] = (1 - Math.exp(-M / 118)) * 236 + (noise[(i * 7) & 511] - .5) * 3;
  }
  g.putImageData(image, 0, 0);
  return sky;
}
/** The northern lights in the part of the world that `box` shows: x, y, width, height. */
export function aurora(canvas: HTMLCanvasElement, t: number, [bx, by, bw, bh]: number[]) {
  const g = canvas.getContext("2d"), from = paint(t);
  if (!g || !from) return;
  const w = canvas.width, h = canvas.height, k = h / bh, sea = (SHORE - by) * k, sx = Math.max(0, bx / UNIT), sw = Math.min(W - sx, bw / UNIT);
  g.clearRect(0, 0, w, h); g.imageSmoothingQuality = "high"; g.globalAlpha = 1;
  g.drawImage(from.canvas, sx, (by - TOP) / UNIT, sw, (SHORE - by) / UNIT, 0, 0, w, sea);
  // in the water: mirrored, stretched a little and moved by small waves
  for (let y = Math.ceil(sea); y < h; y++) {
    const d = (y - sea) / k, row = H - 1 - (d * 1.1 + Math.sin(d * .9 + t * 1.1) * .9) / UNIT;
    if (row < 1) break;
    g.globalAlpha = Math.max(0, .66 * (1 - d / 120));
    g.drawImage(from.canvas, sx, row, sw, 1, Math.sin(d * .55 + t * .9) * (.5 + d * .05), y, w, 1.3);
  }
}

// ------------------------------------------------------------------ flow: waves that think
// Fine lines swing together. At one place they gather, like attention, and that place moves on after a while, the way eyes do.
// From there thoughts run outwards as soft brightness: some alone, some one after the other, and each line a little later than
// the one beside it. No sparks, nothing that glitters. Everything follows from the time, so several pictures show the same.

export type View = "tall" | "phone" | "wide" | "tile";
export type Rgb3 = [number, number, number];
/** `y`: how far down the lines are · `swing`: how high the waves are · `open`: how far the lines spread, all as a part of the height */
const PLACE: Record<View, { y: number; swing: number; open: number; lines: number }> = {
  tall: { y: .7, swing: .066, open: .28, lines: 46 }, phone: { y: .46, swing: .11, open: .48, lines: 46 }, wide: { y: .47, swing: .11, open: .52, lines: 60 }, tile: { y: .5, swing: .11, open: .5, lines: 20 },
};
/** How long the attention stays, and how long it takes to move on, in seconds */
const STAY = 6.4, MOVE = 2.1;
const chance = (k: number, n: number) => { const x = Math.sin(k * 127.1 + n * 311.7) * 43758.5453; return x - Math.floor(x); };
const spot = (k: number) => .2 + .6 * ((k * .618034) % 1);
/** Where the attention is at this moment, 0 is left and 1 is right. */
export function focusAt(s: number): number { const k = Math.floor(s / STAY), e = smooth(0, MOVE, s - k * STAY); return spot(k - 1) + (spot(k) - spot(k - 1)) * e; }
interface Thought { from: number; age: number; at: number; wide: number; strong: number }
/** The thoughts that are under way: where each began, how old it is and among which lines it runs. */
export function thoughtsAt(s: number): Thought[] {
  const list: Thought[] = [], now = Math.floor(s / STAY);
  for (let k = now - 1; k <= now; k++) for (let i = 0, n = 2 + Math.floor(chance(k, 1) * 3); i < n; i++) {
    // the first one comes when the attention has arrived, the others answer it
    const age = s - k * STAY - (MOVE * .8 + i * (.34 + chance(k, 10 + i) * .8));
    if (age > 0 && age < 6) list.push({ from: spot(k), age, at: chance(k, 20 + i), wide: .16 + chance(k, 30 + i) * .3, strong: i ? .55 + chance(k, 40 + i) * .3 : 1 });
  }
  return list;
}
const small: HTMLCanvasElement[] = [];
/** `colors`: of the lamps that are on, as numbers · `calm`: 0 to 1, how high the waves are · `strength`: how bright · `dots`: of the screen for each px */
export function stream(canvas: HTMLCanvasElement, s: number, view: View, colors: Rgb3[], calm: number, strength = 1, dots = 1) {
  const g = canvas.getContext("2d");
  if (!g) return;
  const w = canvas.width, h = canvas.height, p = PLACE[view], long = view === "wide" ? 1.5 : 1, eye = focusAt(s), thoughts = thoughtsAt(s), breath = .5 + .5 * Math.sin(s * .9);
  const swing = p.swing * h * calm * (.86 + .22 * breath), STOPS = view === "tile" ? 14 : 30, STEPS = STOPS * 3;
  const spine = (x: number) => Math.sin(x * 4.1 * long - s * .34) * .75 + Math.sin(x * 7.3 * long + s * .23 + 1.4) * .35;
  // the lines meet where the attention is and open again on both sides of it, in the other order
  const Y = (x: number, u: number, back: number) => {
    const d = (x - (back ? 1 - eye : eye) - (u - .5) * .11) * long, lens = d / Math.sqrt(d * d + (back ? .12 : .045)), own = Math.sin(x * 5.2 * long - s * .42 + u * 2.6) * .55 + Math.sin(x * 9.1 * long + s * .31 - u * 3.4) * .22;
    return p.y * h + spine(x) * swing + (u - .5) * p.open * h * lens * (.62 + .3 * Math.sin(x * 3.4 * long + s * .19 + back)) + own * swing * (.35 + .65 * Math.min(1, Math.abs(d) * 4));
  };
  const at = (x: number, u: number): Rgb3 => { const v = (((x * .7 + u * .5 + s * .012) % 1) + 1) % 1 * colors.length, i = Math.floor(v), k = v - i, a = colors[i % colors.length], b = colors[(i + 1) % colors.length], e = k * k * (3 - 2 * k); return [0, 1, 2].map((c) => a[c] + (b[c] - a[c]) * e) as Rgb3; };
  g.globalCompositeOperation = "source-over"; g.globalAlpha = 1; g.clearRect(0, 0, w, h); g.globalCompositeOperation = "lighter"; g.lineJoin = "round";
  for (const back of [1, 0]) {
    const n = back ? Math.round(p.lines * .4) : p.lines, even = (p.open * h * .5) / n;
    // not quite evenly, as if drawn by hand: equal distances make patterns that flicker
    const us = Array.from({ length: n }, (_, j) => (j + .3 * Math.sin(j * 12.9)) / (n - 1)), lines = us.map((u) => Float32Array.from({ length: STEPS + 1 }, (_, i) => Y(-.02 + (i / STEPS) * 1.04, u, back)));
    us.forEach((u, j) => {
      const line = lines[j], next = lines[Math.min(n - 1, j + 1)], last = lines[Math.max(0, j - 1)], rim = Math.pow(Math.abs(u - .5) * 2, 3), base = (back ? .07 : .15 + .17 * rim) * (.8 + .4 * breath) * strength, fill = g.createLinearGradient(-.02 * w, 0, 1.02 * w, 0);
      for (let i = 0; i <= STOPS; i++) {
        const x = -.02 + (i / STOPS) * 1.04, near = Math.exp(-Math.pow((x - eye) * long / .2, 2)), own = .55 + .45 * Math.sin(x * 6 + u * 9 + s * .21);
        // where lines come together each one gives less, so that the light stays warm and never burns out
        const room = Math.min(1, Math.abs(next[i * 3] - last[i * 3]) / (j && j < n - 1 ? 2 : 1) / even);
        let glow = 0;
        if (!back) for (const t of thoughts) {
          // it gets wider and fainter on its way, and each line hears of it a little later
          const front = (t.age - Math.abs(u - t.at) * 1.1) * .17, away = Math.abs(x - t.from) - front, size = .055 + t.age * .02;
          if (front > 0) glow += t.strong * Math.exp(-Math.pow(away * long / size, 2)) * Math.exp(-Math.pow((u - t.at) / t.wide, 2)) * Math.max(0, 1 - t.age / 6);
        }
        const c = at(x, u), light = Math.min(.7, glow * .45 + near * .1), alpha = Math.min(1, base * own * (.16 + .84 * room) + glow * .85 * strength * (.07 + .93 * room));
        fill.addColorStop(i / STOPS, `rgb(${c.map((v, k) => Math.round(v + ([255, 244, 228][k] - v) * light)).join(" ")} / ${alpha.toFixed(3)})`);
      }
      g.strokeStyle = fill; g.lineWidth = Math.max(1, (rim > .8 ? 1.3 : .85) * dots);
      // round from middle to middle, no corners however large the picture is
      const X = (i: number) => (-.02 + (i / STEPS) * 1.04) * w;
      g.beginPath(); g.moveTo(X(0), line[0]); for (let i = 1; i < STEPS; i++) g.quadraticCurveTo(X(i), line[i], (X(i) + X(i + 1)) / 2, (line[i] + line[i + 1]) / 2); g.lineTo(X(STEPS), line[STEPS]); g.stroke();
    });
  }
  // where the attention is there is a soft light. It breathes, and swells a little with every thought that sets out
  const beat = thoughts.reduce((a, t) => a + t.strong * Math.exp(-t.age * 1.5), 0), size = h * p.open * (.5 + .05 * breath), core = g.createRadialGradient(0, 0, 0, 0, 0, size), tone = at(eye, .5).map(Math.round).join(" ");
  for (let i = 0; i <= 10; i++) { const q = i / 10; core.addColorStop(q, `rgb(${tone} / ${((Math.exp(-q * q * 5) - Math.exp(-5) * q) * (.1 + .05 * breath + .1 * Math.min(1.4, beat)) * strength).toFixed(4)})`); }
  g.save(); g.globalAlpha = 1; g.translate(eye * w, Y(eye, .5, 0)); g.scale(3.2 * (w / h) * (view === "tall" ? 1 : .5), 1); g.fillStyle = core; g.fillRect(-size, -size, size * 2, size * 2); g.restore();
  // the shine: halved again and again, so that no line is left out, and doubled again on the way back. What is still fine enough
  // to show the lines is only on the way: a second, blurred line beside each one would take away how fine they are
  const steps = Math.max(5, Math.round(5 + Math.log2(dots))), soft = steps - 3, brush: CanvasRenderingContext2D[] = [];
  for (let i = 0; i < steps; i++) {
    const e = (small[i] ??= document.createElement("canvas")), sw = Math.ceil(w / 2 ** (i + 1)), sh = Math.ceil(h / 2 ** (i + 1)), x = e.getContext("2d");
    if (!x) return;
    if (e.width !== sw || e.height !== sh) { e.width = sw; e.height = sh; }
    x.globalCompositeOperation = "copy"; x.globalAlpha = 1; x.imageSmoothingQuality = "low"; x.drawImage(i ? small[i - 1] : canvas, 0, 0, sw, sh); brush.push(x);
  }
  for (let i = steps - 2; i >= 1; i--) { const x = brush[i]; x.globalCompositeOperation = i >= soft ? "lighter" : "copy"; x.globalAlpha = i >= soft ? .8 : 1; x.drawImage(small[i + 1], 0, 0, small[i].width, small[i].height); }
  g.globalAlpha = .62; g.imageSmoothingQuality = "low"; g.drawImage(small[1], 0, 0, w, h);
}
