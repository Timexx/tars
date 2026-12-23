// <tars-wheel>: all colours in a circle, white in the middle. One point per part of a lamp, joined by a line in their order.
// The nearest point follows the finger. `pick` tells where it is, with `end` once it is let go.
import { LitElement, css, html, nothing, svg } from "lit";
import { cssOf, rgbOf } from "../core/tone";

export interface Spot { h: number; s: number }
export type Pick = Spot & { i: number; end: boolean };
const place = ({ h, s }: Spot): [number, number] => { const a = (h * Math.PI) / 180, r = (Math.min(100, s) / 100) * 46; return [50 + Math.cos(a) * r, 50 + Math.sin(a) * r]; };

export class TarsWheel extends LitElement {
  static properties = { spots: { attribute: false }, names: { attribute: false }, _held: { state: true } };
  spots: Spot[] = [];
  names: string[] = [];
  private _held = -1;
  private tell(i: number, spot: Spot, end: boolean) { this.dispatchEvent(new CustomEvent<Pick>("pick", { detail: { i, ...spot, end } })); }
  private down(e: PointerEvent) {
    if (e.button) return;
    const el = e.currentTarget as HTMLElement, box = el.getBoundingClientRect(), R = box.width / 2;
    const spot = (m: PointerEvent): Spot => {
      const x = m.clientX - box.left - R, y = m.clientY - box.top - R;
      return { h: Math.round(((Math.atan2(y, x) * 180) / Math.PI + 360) % 360), s: Math.round(Math.min(1, Math.hypot(x, y) / (R * .92)) * 100) };
    };
    const x = ((e.clientX - box.left) / box.width) * 100, y = ((e.clientY - box.top) / box.height) * 100, far = this.spots.map((s) => { const [a, b] = place(s); return Math.hypot(a - x, b - y); });
    const i = far.length ? far.indexOf(Math.min(...far)) : 0;
    let last = spot(e);
    e.preventDefault(); el.setPointerCapture(e.pointerId); this._held = i; this.tell(i, last, false);
    const move = (m: PointerEvent) => { last = spot(m); this.tell(i, last, false); };
    const end = () => { el.removeEventListener("pointermove", move); el.removeEventListener("pointerup", end); el.removeEventListener("pointercancel", end); this._held = -1; this.tell(i, last, true); };
    el.addEventListener("pointermove", move); el.addEventListener("pointerup", end); el.addEventListener("pointercancel", end);
  }
  private key(e: KeyboardEvent, i: number) {
    const d = { ArrowLeft: [-6, 0], ArrowRight: [6, 0], ArrowUp: [0, 6], ArrowDown: [0, -6] }[e.key];
    if (!d) return;
    e.preventDefault();
    const s = this.spots[i];
    this.tell(i, { h: (s.h + d[0] + 360) % 360, s: Math.min(100, Math.max(0, s.s + d[1])) }, true);
  }
  render() {
    const at = this.spots.map(place);
    return html`<div class="w" data-slide @pointerdown=${this.down}>
      ${at.length > 1 ? svg`<svg viewBox="0 0 100 100" aria-hidden="true"><polyline points=${at.map((p) => p.join()).join(" ")}></polyline></svg>` : nothing}
      ${this.spots.map((s, i) => html`<i role="slider" tabindex="0" aria-label=${this.names[i] ?? ""} aria-valuemin="0" aria-valuemax="360" aria-valuenow=${s.h} class=${this._held === i ? "held" : ""} style="left:${at[i][0]}%;top:${at[i][1]}%;background:${cssOf(rgbOf(s))}" @keydown=${(e: KeyboardEvent) => this.key(e, i)}></i>`)}</div>`;
  }
  static styles = css`
    :host { display: block; } .w { position: relative; width: 100%; max-width: 300px; margin: 0 auto; aspect-ratio: 1; border-radius: 50%; touch-action: none; cursor: crosshair; background: radial-gradient(closest-side, #fff 0, rgba(255, 255, 255, .55) 45%, transparent 94%), conic-gradient(from 90deg, #f00, #ff0, #0f0, #0ff, #00f, #f0f, #f00); box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .2), 0 10px 30px rgba(0, 0, 0, .35); }
    svg { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; } polyline { fill: none; stroke: rgba(20, 16, 12, .55); stroke-width: .9; stroke-linejoin: round; }
    i { position: absolute; width: 28px; height: 28px; margin: -14px 0 0 -14px; border-radius: 50%; border: 3px solid #fff; box-sizing: border-box; box-shadow: 0 2px 8px rgba(0, 0, 0, .5); transition: scale .2s; } i.held { scale: 1.35; z-index: 1; } i:focus-visible { outline: 2px solid #141311; outline-offset: 2px; }
    @media (prefers-reduced-motion: reduce) { i { transition: none; } }
  `;
}
if (!customElements.get("tars-wheel")) customElements.define("tars-wheel", TarsWheel);
