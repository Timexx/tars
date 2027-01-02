// The colour of a lamp: either a white of a certain warmth or a real colour. And the row of colours a room used last.
export type Tone = { k: number } | { h: number; s: number };
export const TONES = 8;

const within = (x: number, low: number, high: number) => Math.min(high, Math.max(low, x));
export const isWhite = (t: Tone): t is { k: number } => "k" in t;
/** Close enough that nobody sees a difference. */
export function alike(a: Tone, b: Tone): boolean {
  if (isWhite(a) && isWhite(b)) return Math.abs(1e6 / a.k - 1e6 / b.k) <= 18;
  if (isWhite(a) || isWhite(b)) return false;
  const turn = Math.abs(a.h - b.h) % 360;
  return (Math.min(turn, 360 - turn) <= 10 || Math.max(a.s, b.s) <= 7) && Math.abs(a.s - b.s) <= 14;
}

export type Rgb = [number, number, number];
export function rgbOf(t: Tone): Rgb {
  if (isWhite(t)) {
    // the usual approximation of a glowing body, as it is seen next to a dark wall
    const x = within(t.k, 1000, 12000) / 100;
    return [
      x <= 66 ? 255 : 329.7 * (x - 60) ** -0.1332, x <= 66 ? 99.47 * Math.log(x) - 161.12 : 288.12 * (x - 60) ** -0.0755, x >= 66 ? 255 : x <= 19 ? 0 : 138.52 * Math.log(x - 10) - 305.04,
    ].map((c) => Math.round(within(c, 0, 255))) as Rgb;
  }
  const f = (n: number) => { const k = (n + t.h / 60) % 6; return Math.round(255 * (1 - (t.s / 100) * within(Math.min(k, 4 - k), 0, 1))); };
  return [f(5), f(3), f(1)];
}
/** The colour of a light as the wheel knows it: where around, and how strong */
export const hsOf = ([r, g, b]: Rgb): { h: number; s: number } => { const max = Math.max(r, g, b), d = max - Math.min(r, g, b), h = !d ? 0 : max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4; return { h: Math.round((h * 60 + 360) % 360), s: max ? Math.round((d / max) * 100) : 0 }; };
export const cssOf = (c: Rgb) => `rgb(${c.join(" ")})`;
export const toneCss = (t: Tone) => cssOf(rgbOf(t));
/** The colours of a scene as one sees them on a dark wall: what shines brighter is brighter. `dark`: writing on them is light */
export function shades(colors: readonly (Tone & { l: number })[]): { css: string[]; dark: boolean } {
  const wall: Rgb = [28, 26, 23], all = colors.map((c): Rgb => { const k = .3 + within(c.l, 1, 100) * .007, rgb = rgbOf(c); return [0, 1, 2].map((i) => Math.round(wall[i] + (rgb[i] - wall[i]) * k)) as Rgb; });
  return { css: all.map(cssOf), dark: all.filter((c) => !isBright(c)).length * 2 > all.length };
}
/** Dark or light writing on this colour. */
export const isBright = ([r, g, b]: Rgb) => 0.299 * r + 0.587 * g + 0.114 * b > 140;

/** What a room starts with: warm to neutral, amber and orange. */
export const FIRST: Tone[] = [{ k: 2200 }, { k: 2700 }, { k: 4000 }, { h: 33, s: 62 }, { h: 22, s: 86 }];

/** The row after a colour was used. `row` is in the order of its places, `used` counts up with every use.
 *  A known colour stays where it is. A new one takes a free place, or the one that was not used the longest. */
export type Place = Tone & { used?: number };
export function use(row: Place[], tone: Tone): Place[] {
  const now = Math.max(0, ...row.map((p) => p.used ?? 0)) + 1, next = [...row], known = row.findIndex((p) => alike(p, tone));
  const at = known >= 0 ? known : row.length < TONES ? row.length : row.reduce((old, p, i) => ((p.used ?? 0) < (row[old].used ?? 0) ? i : old), 0);
  next[at] = { ...tone, used: now };
  return next;
}
