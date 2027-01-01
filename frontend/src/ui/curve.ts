// <tars-curve>: the light through the day as one glowing line. Height is brightness, colour is warmth.
import { LitElement, css, html, svg, type PropertyValues } from "lit";
import { lightAt, type Mode } from "../core/curve";
import { PHASES, clock, type Curve, type DayPlan, type Phase } from "../core/model";
import { minuteAt, xOf } from "../core/ribbon";

const N = 160;
/** [kelvin, colour on the screen]: what warm and cool white look like, not what they measure */
const TONES: [number, number[]][] = [[1800, [255, 126, 48]], [2000, [255, 138, 60]], [2200, [255, 157, 82]], [2700, [255, 190, 118]], [3000, [255, 207, 149]], [3500, [255, 228, 192]], [4500, [255, 244, 229]], [6500, [214, 228, 255]]];
export function tone(kelvin: number): string {
  const i = Math.max(1, TONES.findIndex((t) => t[0] >= kelvin)), a = TONES[i - 1], b = TONES[i], k = Math.min(1, Math.max(0, (kelvin - a[0]) / (b[0] - a[0])));
  return `rgb(${a[1].map((v, c) => Math.round(v + (b[1][c] - v) * k)).join(" ")})`;
}
interface Dot { level: number; kelvin: number }

export class TarsCurve extends LitElement {
  static properties = { plan: { attribute: false }, skip: { attribute: false }, curve: { attribute: false }, sunset: { type: Number }, mode: { type: String }, label: { type: String }, _dots: { state: true }, _wide: { state: true } };
  plan!: DayPlan;
  skip: Phase[] = [];
  curve!: Curve;
  /** the light goes by it as well */
  sunset?: number;
  mode: Mode = "normal";
  label = "";
  private _dots: Dot[] = [];
  private frame = 0;
  private _wide = 0;
  private sizes = new ResizeObserver(() => (this._wide = this.clientWidth));

  connectedCallback() { super.connectedCallback(); this.sizes.observe(this); }
  disconnectedCallback() { super.disconnectedCallback(); cancelAnimationFrame(this.frame); this.sizes.disconnect(); }
  willUpdate(c: PropertyValues) {
    if (!["plan", "skip", "curve", "mode", "sunset"].some((k) => c.has(k))) return;
    const to = Array.from({ length: N + 1 }, (_, i): Dot => lightAt(this.plan, this.skip, this.curve, minuteAt(i / N), this.mode, this.sunset) ?? { level: 0, kelvin: 2000 });
    cancelAnimationFrame(this.frame);
    if (!this._dots.length || !(c.has("mode") || c.has("sunset")) || matchMedia("(prefers-reduced-motion: reduce)").matches) { this._dots = to; return; }
    const from = this._dots, begin = performance.now();
    const step = (t: number) => {
      const k = Math.min(1, (t - begin) / 520), e = 1 - (1 - k) ** 3;
      this._dots = k < 1 ? to.map((d, i) => ({ level: from[i].level + (d.level - from[i].level) * e, kelvin: from[i].kelvin + (d.kelvin - from[i].kelvin) * e })) : to;
      if (k < 1) this.frame = requestAnimationFrame(step);
    };
    this.frame = requestAnimationFrame(step);
  }
  render() {
    const at = (d: Dot, i: number) => `${((i / N) * 1000).toFixed(1)} ${(196 - d.level * 1.76).toFixed(1)}`, line = this._dots.map(at).join("L");
    const used = PHASES.filter((p) => !this.skip.includes(p)), marks: Phase[] = [];
    for (const p of used) if (!marks.length || (xOf(this.plan[p]) - xOf(this.plan[marks.at(-1)!])) * this._wide > 46) marks.push(p); // only times that have room
    return html`<svg viewBox="0 0 1000 200" preserveAspectRatio="none" role="img" aria-label=${this.label}><defs><linearGradient id="g">${this._dots.filter((_, i) => i % 4 === 0).map((d, i) => svg`<stop offset=${(i * 4) / N} stop-color=${tone(d.kelvin)}/>`)}</linearGradient><linearGradient id="f" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".62"/><stop offset="1" stop-color="#fff" stop-opacity=".1"/></linearGradient><mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="1000" height="200"><path d="M${line}L1000 200L0 200z" fill="url(#f)"/></mask></defs>
      <path d="M0 196h1000" class="base"/>${used.map((p) => svg`<path d="M${xOf(this.plan[p]) * 1000} 12V196" class="tick"/>`)}<rect width="1000" height="200" fill="url(#g)" mask="url(#m)"/><path d="M${line}" class="line" stroke="url(#g)"/></svg>
      <div class="times" aria-hidden="true">${marks.map((p) => html`<span style="left:${xOf(this.plan[p]) * 100}%">${clock(this.plan[p])}</span>`)}</div>`;
  }
  static styles = css`
    :host { display: block; } svg { display: block; width: 100%; height: var(--curve, 150px); overflow: visible; } .line { fill: none; stroke-width: 3.5; stroke-linejoin: round; vector-effect: non-scaling-stroke; } .base, .tick { stroke: currentColor; stroke-opacity: .16; vector-effect: non-scaling-stroke; } .tick { stroke-dasharray: 2 5; }
    .times { position: relative; height: 22px; margin-top: 6px; font-size: 12px; opacity: .7; font-variant-numeric: tabular-nums; } .times span { position: absolute; transform: translateX(-50%); }
  `;
}
if (!customElements.get("tars-curve")) customElements.define("tars-curve", TarsCurve);
