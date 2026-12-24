// <tars-slide>: a slider in the look of TARS. `track` is any CSS background, so it can show what it changes.
import { LitElement, css, html } from "lit";

export class TarsSlide extends LitElement {
  static properties = { value: { type: Number }, min: { type: Number }, max: { type: Number }, step: { type: Number }, label: { type: String }, text: { type: String }, track: { type: String }, off: { type: Boolean } };
  value = 0; min = 0; max = 100; step = 5;
  label = ""; text = ""; track = ""; off = false;
  private set(v: number) {
    const next = Math.min(this.max, Math.max(this.min, Math.round(v / this.step) * this.step));
    if (next !== this.value) this.dispatchEvent(new CustomEvent<number>("slide", { detail: next }));
  }
  private grab(e: PointerEvent) {
    if (e.button || this.off) return;
    const el = e.currentTarget as HTMLElement, box = el.getBoundingClientRect(), h = box.height, to = (m: PointerEvent) => this.set(this.min + ((m.clientX - box.left - h / 2) / (box.width - h)) * (this.max - this.min));
    el.setPointerCapture(e.pointerId); el.focus({ preventScroll: true }); to(e);
    const end = () => { el.removeEventListener("pointermove", to); el.removeEventListener("pointerup", end); el.removeEventListener("pointercancel", end); };
    el.addEventListener("pointermove", to); el.addEventListener("pointerup", end); el.addEventListener("pointercancel", end);
  }
  private keys(e: KeyboardEvent) {
    const d = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -4, PageUp: 4 }[e.key];
    if (d && !this.off) { e.preventDefault(); this.set(this.value + d * this.step); }
  }
  render() {
    const k = (this.value - this.min) / (this.max - this.min);
    return html`<div class="s" role="slider" tabindex=${this.off ? -1 : 0} aria-label=${this.label} aria-valuemin=${this.min} aria-valuemax=${this.max} aria-valuenow=${this.value} aria-valuetext=${this.text} aria-disabled=${this.off} style="--k:${k};--track:${this.track}" @pointerdown=${this.grab} @keydown=${this.keys}><i></i></div>`;
  }
  static styles = css`
    :host { display: block; } .s { --h: var(--slide, 44px); position: relative; height: var(--h); border-radius: 22px; background: var(--track); box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .12); touch-action: pan-y; cursor: pointer; -webkit-tap-highlight-color: transparent; } .s:focus-visible { outline: 2px solid #fff; outline-offset: 2px; } [aria-disabled="true"] { opacity: .4; cursor: default; }
    i { position: absolute; top: 4px; left: calc(4px + var(--k) * (100% - var(--h))); width: calc(var(--h) - 8px); height: calc(var(--h) - 8px); border-radius: 50%; background: #fff; box-shadow: 0 2px 8px rgba(0, 0, 0, .45); }
  `;
}
if (!customElements.get("tars-slide")) customElements.define("tars-slide", TarsSlide);
