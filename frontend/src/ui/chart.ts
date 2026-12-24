// The last 24 hours as a line. `spark` is the small quiet one on a card, `chart` the one in a sheet: with the hours
// below, lowest and highest in words, and the value wherever a finger or the pointer is.
import { LitElement, css, html, nothing, svg } from "lit";
import { hm, hourOf } from "../core/clock";
import type { Line } from "../core/history";
import type { Lang } from "../core/model";
import type { Say } from "../core/texts";

/** The scale: at least `span` high, so that a tenth of a degree does not look like a storm. */
export function scale(min: number, max: number, span: number): [number, number] {
  const mid = (min + max) / 2, half = (Math.max(max - min, span) || 1) / 2;
  return [mid - half, mid + half];
}
export const height = (v: number, [low, high]: [number, number]) => 29 - ((v - low) / (high - low)) * 26;
const drawn = (line: Line, range: [number, number], width: number) =>
  html`<svg viewBox="0 0 100 32" preserveAspectRatio="none" width="100%" height="100%" aria-hidden="true">${svg`<path d=${soft(line.points, range)} fill="none" stroke="currentColor" stroke-width=${width} stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"></path>`}</svg>`;

/** A line without corners that never leaves what was measured: it runs through the middle between two points. */
export function soft(points: (number | null)[], range: [number, number], close = false): string {
  const x = (i: number) => ((i + 0.5) / points.length) * 100, runs: [number, number][][] = [];
  points.forEach((v, i) => { if (v === null) return; if (i === 0 || points[i - 1] === null) runs.push([]); runs.at(-1)!.push([x(i), height(v, range)]); });
  const n = (v: number) => v.toFixed(2);
  return runs.map((run) => {
    const [first, last] = [run[0], run.at(-1)!];
    let d = `M${n(first[0])} ${n(first[1])}`;
    for (let i = 1; i < run.length - 1; i++) d += `Q${n(run[i][0])} ${n(run[i][1])} ${n((run[i][0] + run[i + 1][0]) / 2)} ${n((run[i][1] + run[i + 1][1]) / 2)}`;
    d += run.length > 1 ? `L${n(last[0])} ${n(last[1])}` : close ? "" : "h.01";
    return close ? `${d}V32H${n(first[0])}Z` : d;
  }).join("");
}
/** For a card. The surroundings give it its size and colour. Nothing without a line. */
export const spark = (line: Line | undefined, span = 0) => (line ? drawn(line, scale(line.min, line.max, span), 1.75) : nothing);

export interface ChartWish {
  t: Say;
  lang: Lang;
  /** what is shown, such as "Temperature" */
  label: string;
  /** a value with its unit */
  format: (value: number) => string;
  /** the scale is at least this high */
  span?: number;
  /** the value right now, shown while nothing is pointed at */
  now?: string;
}
export const chart = (line: Line | undefined, wish: ChartWish) => (line ? html`<tars-chart .line=${line} .wish=${wish}></tars-chart>` : nothing);

const clock = (lang: Lang, at: number) => hm(at, lang);

/** Every so many hours of the clock, not too close to the edges. */
export function hoursOf({ from, to }: Pick<Line, "from" | "to">, every = 6) {
  const found: { at: number; x: number }[] = [], minute = Math.ceil(from / 60_000) * 60_000;
  // the first full hour of the home, which is not everywhere a full one of the world
  for (let at = minute + ((60 - hourOf(minute)[1]) % 60) * 60_000; at < to; at += 3600_000) {
    const x = (at - from) / (to - from);
    if (hourOf(at)[0] % every === 0 && x > 0.06 && x < 0.94) found.push({ at, x });
  }
  return found;
}

export class TarsChart extends LitElement {
  static properties = { line: { attribute: false }, wish: { attribute: false }, _at: { state: true } };
  line!: Line;
  wish!: ChartWish;
  private _at?: number;
  private point(e: PointerEvent) {
    const box = (e.currentTarget as HTMLElement).getBoundingClientRect(), n = this.line.points.length;
    this._at = Math.min(n - 1, Math.max(0, Math.floor(((e.clientX - box.left) / box.width) * n)));
  }
  private keys(e: KeyboardEvent) {
    const n = this.line.points.length, now = this._at ?? n - 1;
    const to = { ArrowLeft: now - 1, ArrowDown: now - 1, ArrowRight: now + 1, ArrowUp: now + 1, PageDown: now - 10, PageUp: now + 10, Home: 0, End: n - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    this._at = Math.min(n - 1, Math.max(0, to));
  }
  render() {
    const { line, wish: { t, lang, label, format, span, now = "" } } = this, n = line.points.length, range = scale(line.min, line.max, span ?? 0);
    const last = line.points.findLastIndex((v) => v !== null), i = this._at ?? last, v = line.points[i] ?? null;
    const said = `${clock(lang, line.from + ((i + 0.5) / n) * (line.to - line.from))} · ${v === null ? t("dev.chart.gap") : format(v)}`, ends = t("dev.chart.range", format(line.min), format(line.max));
    return html`<p class="top"><span>${label}</span><b class="num">${this._at === undefined ? now : said}</b></p>
      <div class="plot" role="slider" tabindex="0" data-slide aria-label=${`${t("dev.chart.day", label)}. ${ends}`} aria-valuemin="0" aria-valuemax=${n - 1} aria-valuenow=${i} aria-valuetext=${said}
        @pointerdown=${this.point} @pointermove=${this.point} @pointerleave=${(e: PointerEvent) => { if (e.pointerType === "mouse") this._at = undefined; }} @blur=${() => (this._at = undefined)} @keydown=${this.keys}>
        ${drawn(line, range, 2)}
        ${this._at === undefined ? nothing : html`<i style="left:${((i + 0.5) / n) * 100}%">${v === null ? nothing : html`<u style="top:${(height(v, range) / 32) * 100}%"></u>`}</i>`}</div>
      <div class="hours num" aria-hidden="true">${hoursOf(line).map((h) => html`<span style="left:${h.x * 100}%">${clock(lang, h.at)}</span>`)}</div>
      <p class="ends num" aria-hidden="true">${ends}</p>`;
  }
  static styles = css`
    :host { display: block; }
    p { margin: 0; font-size: 14px; color: var(--dim); } .top { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 12px; min-height: 21px; } b { font-weight: 500; color: var(--text); }
    .plot { position: relative; height: 96px; margin-top: 6px; color: var(--text); touch-action: pan-y; cursor: crosshair; border-bottom: 1px solid var(--line); -webkit-tap-highlight-color: transparent; }
    .plot:focus { outline: none; } .plot:focus-visible { outline: 2px solid var(--text); outline-offset: 4px; }
    svg { display: block; animation: draw 1s cubic-bezier(.4, 0, .1, 1) backwards; } @keyframes draw { from { clip-path: inset(0 100% 0 0); } } @media (prefers-reduced-motion: reduce) { svg { animation: none; } }
    i { position: absolute; top: 0; bottom: 0; width: 1px; background: var(--faint); pointer-events: none; }
    u { position: absolute; left: -4px; width: 9px; height: 9px; margin-top: -4.5px; border-radius: 50%; background: var(--text); }
    .hours { position: relative; height: 20px; font-size: 12.5px; color: var(--dim); } .hours span { position: absolute; top: 3px; transform: translateX(-50%); white-space: nowrap; }
    .ends { margin-top: 4px; }
  `;
}
if (!customElements.get("tars-chart")) customElements.define("tars-chart", TarsChart);
declare global { interface HTMLElementTagNameMap { "tars-chart": TarsChart } }
