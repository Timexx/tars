// <tars-blind>: the window with its blind, as big as a hand. It is pulled to where it should be, and then it goes there by
// itself: what is drawn is where it really is, the dashed line is where it is going.
import { LitElement, css, html, nothing } from "lit";
import { icon } from "../ui/icons";
import { style } from "../ui/style";

export class TarsBlind extends LitElement {
  static properties = { closed: { type: Number }, way: {}, goal: { type: Number }, off: { type: Boolean }, dark: { type: Boolean }, label: {}, state: {}, note: {}, words: { attribute: false }, aim: { attribute: false }, _to: { state: true }, _held: { state: true } };
  /** in percent */
  closed = 0;
  way?: "up" | "down";
  goal?: number;
  off = false;
  /** it is dark outside */
  dark = false;
  label = "";
  /** what it is doing, and a line below */
  state = "";
  note = "";
  words: (v: number) => string = String;
  aim: (v: number) => string = String;
  /** where the finger is */
  private _to?: number;
  private _held = false;
  private timer?: number;
  disconnectedCallback() { super.disconnectedCallback(); if (this.timer !== undefined) this.send(); }
  private send() { clearTimeout(this.timer); this.timer = undefined; const to = this._to; this._to = undefined; if (to !== undefined) this.dispatchEvent(new CustomEvent<number>("set", { detail: to })); }

  private down(e: PointerEvent) {
    if (this.off || e.button) return;
    const pane = this.renderRoot.querySelector(".pane")!.getBoundingClientRect(), from = this.closed, y0 = e.clientY, grabbed = Math.abs(e.clientY - (pane.top + (from / 100) * pane.height)) < 44;
    let far = false;
    // the blind follows the finger: taken at its edge it does not jump, and a tap sends it there
    const at = (y: number) => { const v = grabbed ? from + ((y - y0) / pane.height) * 100 : ((y - pane.top) / pane.height) * 100, r = Math.round(Math.min(100, Math.max(0, v))); return r < 3 ? 0 : r > 97 ? 100 : r; };
    const move = (m: PointerEvent) => { if (!far && Math.abs(m.clientY - y0) < 5) return; far = true; this._held = true; this._to = at(m.clientY); m.preventDefault(); };
    const end = (m: PointerEvent) => { stop(); if (!far && !grabbed) this._to = at(m.clientY); this._held = false; this.send(); };
    const lost = () => { stop(); this._held = false; this._to = undefined; };
    const stop = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", end); removeEventListener("pointercancel", lost); };
    addEventListener("pointermove", move); addEventListener("pointerup", end); addEventListener("pointercancel", lost);
  }
  private keys(e: KeyboardEvent) {
    const now = this._to ?? this.goal ?? this.closed, to = { ArrowDown: now + 10, ArrowRight: now + 10, ArrowUp: now - 10, ArrowLeft: now - 10, Home: 0, End: 100 }[e.key];
    if (to === undefined || this.off) return;
    e.preventDefault();
    this._to = Math.min(100, Math.max(0, Math.round(to)));
    clearTimeout(this.timer); this.timer = window.setTimeout(() => this.send(), 450);
  }
  render() {
    const v = this.closed, goal = this._to ?? (this.way ? this.goal : undefined), pulled = this._to !== undefined;
    return html`<div class="say"><p class="now" aria-live="polite">${this.way && !pulled ? html`<span class="arrow ${this.way}">${icon(this.way, 26)}</span>` : nothing}<b>${pulled ? this.aim(this._to!) : this.state}</b></p><p class="note num">${pulled ? "\u00a0" : this.note || "\u00a0"}</p></div>
      <div class="window ${this.dark ? "dark" : ""} ${this.off ? "off" : ""} ${this.way && !pulled ? `moves ${this.way}` : ""} ${this._held ? "held" : ""}" style="--k:${(v / 100).toFixed(4)};--g:${((goal ?? v) / 100).toFixed(4)}" data-slide role="slider" tabindex=${this.off ? -1 : 0} aria-label=${this.label} aria-orientation="vertical" aria-valuemin="0" aria-valuemax="100" aria-valuenow=${Math.round(goal ?? v)} aria-valuetext=${this.words(Math.round(goal ?? v))} aria-disabled=${this.off} @pointerdown=${this.down} @keydown=${this.keys}>
        <div class="pane"><svg viewBox="-170 0 660 200" preserveAspectRatio="xMidYMax slice" aria-hidden="true"><circle cx="232" cy="84" r="21" fill="#ffe3b0"/><path d="M-170 138C-110 120-60 158 0 150c60-34 112-30 166-12s104-8 154-22 110 10 170-6v90h-660z" fill="#5d6a5c"/><path d="M-170 166c70-18 110 14 170 6 76-24 130-14 190-6s92-10 130-12 100 14 170 2v44h-660z" fill="#3e4a42"/><g fill="#2e3932"><path d="M54 168l13-44 13 44zM78 172l10-32 10 32zM258 164l11-36 11 36zM-96 168l12-40 12 40zM-120 170l9-28 9 28zM398 164l13-42 13 42zM424 166l9-28 9 28z"/></g></svg><span class="bar v"></span><span class="bar h"></span></div>
        <div class="slats"><i></i></div>${goal === undefined ? nothing : html`<s></s><u></u>`}</div>`;
  }
  static styles = [style, css`
    :host { display: grid; gap: 14px; } .say { display: grid; gap: 2px; min-height: 58px; } .now { display: flex; align-items: center; gap: 8px; } .now b { font-size: 27px; font-weight: 420; letter-spacing: -.035em; line-height: 1.2; }
    .arrow { width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; overflow: hidden; color: var(--warm); } .arrow svg { animation: fly 1.15s cubic-bezier(.4, 0, .3, 1) infinite; } .arrow.up { --d: -24px; } .arrow.down { --d: 24px; } @keyframes fly { from { translate: 0 calc(var(--d) * -1); opacity: 0; } 35%, 60% { translate: 0 0; opacity: 1; } to { translate: 0 var(--d); opacity: 0; } }
    .window { position: relative; height: clamp(210px, 34vh, 300px); border-radius: 24px; overflow: hidden; touch-action: none; cursor: grab; user-select: none; -webkit-user-select: none; background: #14120f; padding: 10px; box-shadow: var(--edge); isolation: isolate; } .window:active { cursor: grabbing; } .off { opacity: .5; cursor: default; }
    .pane { position: absolute; inset: 10px; border-radius: 15px; overflow: hidden; background: linear-gradient(#7fa3bb, #d8cfbd 62%, #f0c793); } .pane svg { width: 100%; height: 100%; } .dark .pane { background: linear-gradient(#10131f, #232a42 62%, #3d3a55); } .dark .pane svg { filter: brightness(.34) saturate(.8); } .dark circle { fill: #fff; filter: brightness(2.6); } .dark .slats i { filter: brightness(.72); } .bar { position: absolute; background: #14120f; } .v { left: calc(50% - 3px); top: 0; bottom: 0; width: 6px; } .h { left: 0; right: 0; top: 38%; height: 5px; }
    .slats { position: absolute; inset: 10px; border-radius: 15px; overflow: hidden; } .slats i { position: absolute; left: 0; right: 0; bottom: 100%; height: 100%; translate: 0 calc(var(--k) * 100%); transition: translate .22s linear; background: linear-gradient(90deg, rgba(0, 0, 0, .16), transparent 14% 86%, rgba(0, 0, 0, .16)), repeating-linear-gradient(0deg, #6d6558 0 1px, #a39a88 1px 4px, #8d8473 4px 12px, #5f584c 12px 13px); border-bottom: 9px solid #c9bfaa; box-shadow: 0 12px 26px rgba(0, 0, 0, .42); } .window:not(.moves) .slats i { transition: translate .5s var(--out); }
    .slats i::after { content: ""; position: absolute; left: 50%; bottom: -7px; width: 54px; height: 5px; margin-left: -27px; border-radius: 3px; background: rgba(20, 18, 15, .5); }
    s { position: absolute; inset: 10px 10px auto; height: calc(var(--g) * (100% - 20px)); border-radius: 15px 15px 0 0; background: rgba(255, 255, 255, .2); } .up s { display: none; }
    u { position: absolute; left: 10px; right: 10px; top: calc(10px + var(--g) * (100% - 20px)); height: 0; margin-top: -1.5px; border-top: 3px dashed #fff; filter: drop-shadow(0 0 4px rgba(0, 0, 0, .7)); animation: appear .3s; } @keyframes appear { from { opacity: 0; } } .held u { border-top-style: solid; }
    @media (max-height: 620px) { .window { height: 180px; } }
  `];
}
if (!customElements.get("tars-blind")) customElements.define("tars-blind", TarsBlind);
declare global { interface HTMLElementTagNameMap { "tars-blind": TarsBlind } }
