// <tars-order>: where extras stand on a page, as a small picture of that page. Take one and put it where it belongs, or use
// the arrow keys. `sorted` tells the new order, from top to bottom.
import { LitElement, css, html } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { OURS, type Spot } from "../core/extras";
import type { Lang } from "../core/model";
import { say } from "../core/texts";
import { mdi } from "../extras/kit";
import { icon, type IconName } from "../ui/icons";
import { style } from "../ui/style";

const ROW = 60;
const SIGN: Record<Spot, IconName> = { overview: "home", room: "bulb", climate: "air", tech: "grid" };
/** Where one that was held at `y` comes to stand. */
export const put = (seq: string[], id: string, y: number): string[] => { const rest = seq.filter((x) => x !== id); rest.splice(Math.min(rest.length, Math.max(0, Math.round(y / ROW))), 0, id); return rest; };

export class TarsOrder extends LitElement {
  static properties = { place: {}, current: {}, lang: {}, order: { attribute: false }, names: { attribute: false }, _held: { state: true }, _y: { state: true }, _seq: { state: true } };
  place: Spot = "overview";
  /** the one this is about, if it is about one */
  current = "";
  lang: Lang = "en";
  order: string[] = [];
  names: Record<string, { name: string; icon: string }> = {};
  private _held = "";
  private _y = 0;
  private _seq?: string[];
  private get seq() { return this._seq ?? this.order; }
  willUpdate(c: Map<string, unknown>) { if (c.has("order") && !this._held) this._seq = undefined; }
  private save(seq: string[]) { if (seq.join() !== this.order.join()) { this._seq = seq; this.dispatchEvent(new CustomEvent<string[]>("sorted", { bubbles: true, composed: true, detail: seq })); } else this._seq = undefined; }
  private take(e: PointerEvent, id: string) {
    // a finger takes the handle, so the page still scrolls. A mouse may take the whole row.
    if (e.button || !e.isPrimary || (e.pointerType !== "mouse" && !(e.target as HTMLElement).closest(".grip"))) return;
    const seq = [...this.seq], from = seq.indexOf(id), y0 = e.clientY, row = e.currentTarget as HTMLElement;
    row.setPointerCapture(e.pointerId); this._seq = seq; this._held = id; this._y = from * ROW;
    const move = (m: PointerEvent) => { this._y = Math.min((seq.length - 1) * ROW, Math.max(0, from * ROW + m.clientY - y0)); this._seq = put(seq, id, this._y); };
    const end = (u: PointerEvent) => {
      row.removeEventListener("pointermove", move); row.removeEventListener("pointerup", end); row.removeEventListener("pointercancel", end);
      const done = this._seq!; this._held = "";
      if (u.type === "pointerup") this.save(done); else this._seq = undefined;
    };
    row.addEventListener("pointermove", move); row.addEventListener("pointerup", end); row.addEventListener("pointercancel", end);
  }
  private key(e: KeyboardEvent, id: string) {
    const by = { ArrowUp: -1, ArrowDown: 1 }[e.key];
    if (!by) return;
    e.preventDefault();
    const seq = this.seq, to = seq.indexOf(id) + by;
    if (to >= 0 && to < seq.length) this.save(put(seq, id, to * ROW));
  }
  render() {
    const seq = this.seq, t = say(this.lang);
    return html`<ol style="height:${seq.length * ROW - 8}px">${repeat([...seq].sort(), (id) => id, (id) => {
      const i = seq.indexOf(id), one = this.names[id], held = this._held === id, at = `transform:translateY(${held ? this._y : i * ROW}px)`;
      return id === OURS ? html`<li class="fixed" style=${at}><span>${icon(SIGN[this.place], 18)}${t(`extras.ours.${this.place}`)}</span></li>`
        : html`<li class="row ${held ? "held" : ""} ${id === this.current ? "me" : ""}" style=${at} @pointerdown=${(e: PointerEvent) => this.take(e, id)}><span class="disc">${mdi(one?.icon ?? "", 20)}</span><b>${one?.name ?? id}</b><button class="grip" aria-label=${t("extras.order.move", one?.name ?? id, i + 1, seq.length)} @keydown=${(e: KeyboardEvent) => this.key(e, id)}>${icon("drag")}</button></li>`;
    })}</ol>`;
  }
  static styles = [style, css`
    :host { display: block; } ol { position: relative; } li { position: absolute; inset: 0 0 auto; height: ${ROW - 8}px; transition: transform .42s var(--out); }
    .row { display: flex; align-items: center; gap: 12px; padding: 0 4px 0 8px; border-radius: 18px; background: var(--row); user-select: none; -webkit-user-select: none; cursor: grab; } .row b { flex: 1; min-width: 0; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .row .disc { width: 36px; height: 36px; } .me { box-shadow: inset 0 0 0 2px var(--text); }
    .held { z-index: 2; transition: none; cursor: grabbing; background: var(--row-hi); box-shadow: 0 14px 34px rgba(0, 0, 0, .5), 0 0 0 1px rgba(255, 255, 255, .14); } .held.me { box-shadow: 0 14px 34px rgba(0, 0, 0, .5), inset 0 0 0 2px var(--text); }
    .grip { width: 48px; height: 48px; display: grid; place-items: center; color: var(--dim); touch-action: none; cursor: inherit; border-radius: 16px; }
    .fixed { display: grid; place-items: center; border-radius: 18px; color: var(--dim); font-size: 14px; background: repeating-linear-gradient(135deg, rgba(242, 239, 233, .05) 0 8px, transparent 8px 16px); box-shadow: inset 0 0 0 1px rgba(242, 239, 233, .12); } .fixed span { display: flex; align-items: center; gap: 9px; }
  `];
}
if (!customElements.get("tars-order")) customElements.define("tars-order", TarsOrder);
