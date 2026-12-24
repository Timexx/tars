// <tars-gather>: why TARS is worth it, in one picture. What is scattered today flies into one place and is there with its value.
import { LitElement, css, html, nothing } from "lit";
import { icon, type IconName } from "./icons";
import { style } from "./style";

/** something that exists today, and where it is kept */
export interface Loose { icon: IconName; name: string; place: string }
/** the same thing in TARS. Rows without a counterpart are what TARS brings along. */
export interface Row { icon: IconName; name: string; value: string }

export class TarsGather extends LitElement {
  static properties = { loose: { attribute: false }, rows: { attribute: false }, words: { attribute: false }, _at: { state: true } };
  /** loose[i] becomes rows[i] */
  loose: Loose[] = [];
  rows: Row[] = [];
  words = { today: "", with: "", fresh: "" };
  /** how many rows have arrived */
  private _at = 0;
  private timer = 0;
  private flight?: Animation;

  connectedCallback() {
    super.connectedCallback();
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) this._at = 99;
    else { this._at = 0; this.timer = window.setTimeout(this.next, 900); }
  }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); this.flight?.cancel(); this.renderRoot.querySelector(".air")?.replaceChildren(); }
  private next = () => {
    const i = this._at;
    if (i >= this.rows.length) return;
    const land = () => { this._at = Math.max(this._at, i + 1); this.timer = window.setTimeout(this.next, i < this.loose.length ? 320 : 170); };
    const from = this.renderRoot.querySelectorAll<HTMLElement>(".loose > div")[i], to = this.renderRoot.querySelectorAll<HTMLElement>(".row")[i], air = this.renderRoot.querySelector<HTMLElement>(".air");
    if (!from || !to || !air) { land(); return; }
    const a = from.getBoundingClientRect(), b = to.getBoundingClientRect(), o = air.getBoundingClientRect(), fly = from.cloneNode(true) as HTMLElement;
    Object.assign(fly.style, { position: "absolute", left: `${a.left - o.left}px`, top: `${a.top - o.top}px`, width: `${a.width}px`, transform: "none" });
    air.replaceChildren(fly);
    this.flight = fly.animate([{ transform: "none", opacity: 1 }, { transform: `translate(${b.left - a.left}px, ${b.top - a.top}px) scale(.92)`, opacity: 0.1 }], { duration: 620, easing: "cubic-bezier(.4, 0, .2, 1)" });
    this.flight.onfinish = () => { air.replaceChildren(); land(); };
  };
  render() {
    return html`<div class="stage ${this.loose.length ? "" : "alone"}">
      ${this.loose.length ? html`<div class="side"><span class="cap">${this.words.today}</span><div class="loose">${this.loose.map((l, i) => html`<div class=${i < this._at ? "gone" : ""}><span class="disc">${icon(l.icon, 18)}</span><span class="t"><b>${l.name}</b><small>${l.place}</small></span></div>`)}</div></div>` : nothing}
      <div class="side"><span class="cap">${this.words.with}</span><div class="screen">${this.rows.map((r, i) => html`<div class="row ${i < this._at ? "in" : ""}"><span class="disc on">${icon(r.icon, 18)}</span><span class="t"><b>${r.name}</b>${i >= this.loose.length ? html`<small>${this.words.fresh}</small>` : nothing}</span><span class="num">${r.value}</span></div>`)}</div></div>
      <div class="air" aria-hidden="true"></div></div>`;
  }
  static styles = [style, css`
    :host { display: block; container-type: inline-size; }
    .stage { position: relative; display: grid; gap: 20px; padding: 18px; border-radius: 26px; overflow: hidden; background: radial-gradient(70% 90% at 78% 40%, #8a5128, transparent 75%), #46290f; }
    .air { position: absolute; inset: 0; pointer-events: none; }
    .cap { display: block; font-size: 13.5px; color: #f3dfc4; margin-bottom: 12px; } .side { min-width: 0; display: flex; flex-direction: column; }
    .loose { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; flex: 1; align-content: center; } .loose > div, .air > div { display: flex; align-items: center; gap: 10px; padding: 9px 12px 9px 9px; border-radius: 16px; background: #2c1b0e; box-shadow: 0 6px 18px rgba(0, 0, 0, .28); min-width: 0; transition: opacity .5s; } .gone { opacity: .5; }
    .loose:has(> :only-child) { grid-template-columns: minmax(0, 300px); justify-content: center; }
    .loose > :nth-child(1) { transform: rotate(-3deg); } .loose > :nth-child(2) { transform: translateY(9px) rotate(2.4deg); } .loose > :nth-child(3) { transform: translate(5px, 2px) rotate(1.8deg); } .loose > :nth-child(4) { transform: translateY(8px) rotate(-2.2deg); }
    .t { min-width: 0; line-height: 1.25; } .t b { display: block; font-weight: 500; font-size: 13.5px; overflow-wrap: anywhere; } .t small { font-size: 12px; color: #d9c1a3; }
    .loose .disc, .air .disc { width: 34px; height: 34px; background: #4a2f19; color: #f3dfc4; }
    .screen { flex: 1; display: grid; gap: 7px; align-content: center; padding: 11px; border-radius: 22px; background: #171310; box-shadow: 0 0 0 5px #0c0a08, 0 18px 40px rgba(0, 0, 0, .4); }
    .row { display: flex; align-items: center; gap: 11px; min-height: 44px; padding: 6px 14px 6px 7px; border-radius: 15px; background: #2a2622; opacity: 0; transform: translateY(6px); transition: opacity .35s, transform .35s var(--out); } .row.in { opacity: 1; transform: none; }
    .row .disc { width: 36px; height: 36px; } .row .t { flex: 1; } .row b { font-size: 14px; line-height: 1.2; overflow-wrap: normal; } .row small { color: var(--green); } .row .num { font-size: 15.5px; white-space: nowrap; }
    @container (max-width: 330px) { .loose .disc, .air .disc { display: none; } }
    @container (min-width: 700px) { .stage { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 44px; padding: 20px 30px 28px; } .stage.alone { grid-template-columns: minmax(0, 560px); justify-content: center; } .loose { gap: 22px 16px; } .loose > div, .air > div { padding: 13px 16px 13px 12px; } .t b { font-size: 15px; } .row { min-height: 50px; } .row b { font-size: 15.5px; } .row .num { font-size: 17px; } }
    @media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
  `];
}
if (!customElements.get("tars-gather")) customElements.define("tars-gather", TarsGather);
