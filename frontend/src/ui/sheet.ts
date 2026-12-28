// <tars-sheet>: comes up from below on a phone, from the right on a wide screen. Closes with the button, a tap beside it,
// Escape, or by pulling it away. `leaving` is fired when it starts to go, `close` once it is gone. A `wide` one is as high
// as it can be, and from 1000 px on has a second half on the left, for what goes into the slot "side".
import { LitElement, css, html, nothing } from "lit";
import { icon } from "./icons";
import { still } from "./motion";
import { style } from "./style";

export class TarsSheet extends LitElement {
  static properties = { heading: {}, sub: {}, label: {}, back: {}, wide: { type: Boolean, reflect: true }, _out: { state: true } };
  heading = "";
  sub = "";
  /** what the close button says to people who can't see it */
  label = "";
  /** what the button to the page before says. Without it there is none. Fires `back`. */
  back = "";
  wide = false;
  private _out = false;
  private from?: HTMLElement;
  private keys = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.defaultPrevented) { e.preventDefault(); this.shut(); } };
  connectedCallback() {
    super.connectedCallback();
    let on = document.activeElement as HTMLElement | null;
    while (on?.shadowRoot?.activeElement) on = on.shadowRoot.activeElement as HTMLElement;
    this.from = on ?? undefined;
    this.addEventListener("keydown", this.keys);
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(".sheet")?.focus({ preventScroll: true }));
  }
  disconnectedCallback() { super.disconnectedCallback(); this.removeEventListener("keydown", this.keys); this.from?.focus?.({ preventScroll: true }); }
  shut() {
    if (this._out) return;
    this._out = true;
    // who is behind may come forward already
    this.dispatchEvent(new Event("leaving"));
    window.setTimeout(() => this.dispatchEvent(new Event("close")), still() ? 0 : 260);
  }
  /** A new page in the same sheet begins at the top, for everybody. */
  top() { const body = this.renderRoot.querySelector<HTMLElement>(".body"); if (body) body.scrollTop = 0; this.renderRoot.querySelector<HTMLElement>(".sheet")?.focus({ preventScroll: true }); }
  /** What is above grew or shrank by so much: whoever is further down stays where they are. */
  hold(by: number) { const body = this.renderRoot.querySelector<HTMLElement>(".body"); if (body && body.scrollTop > 0 && by) body.scrollTop += by; }
  /** Pull it away. Only from the head, or when the content is at its beginning. */
  private pull(e: PointerEvent) {
    if (e.pointerType === "mouse" || !e.isPrimary) return;
    const sheet = this.renderRoot.querySelector<HTMLElement>(".sheet")!, body = this.renderRoot.querySelector<HTMLElement>(".body")!, veil = this.renderRoot.querySelector<HTMLElement>(".veil")!, wide = matchMedia("(min-width: 900px)").matches;
    if (!wide && body.scrollTop > 0 && !(e.target as HTMLElement).closest(".head")) return;
    if (e.composedPath().some((x) => x instanceof HTMLElement && (x.hasAttribute("data-slide") || x.tagName === "INPUT"))) return;
    const x0 = e.clientX, y0 = e.clientY, t0 = Date.now(); let by = 0, mine = false;
    const move = (m: PointerEvent) => {
      const dx = m.clientX - x0, dy = m.clientY - y0, along = wide ? dx : dy, across = wide ? dy : dx;
      if (!mine) { if (Math.abs(across) > 10 || along < -6) return end(); if (along < 10) return; mine = true; sheet.style.transition = veil.style.transition = "none"; }
      by = Math.max(0, along); sheet.style.transform = wide ? `translateX(${by}px)` : `translateY(${by}px)`; veil.style.opacity = String(1 - Math.min(1, by / (wide ? sheet.offsetWidth : sheet.offsetHeight)));
    };
    const end = () => {
      removeEventListener("pointermove", move); removeEventListener("pointerup", end); removeEventListener("pointercancel", end);
      sheet.style.transition = veil.style.transition = "";
      if (mine && (by > 130 || by / Math.max(1, Date.now() - t0) > .6)) this.shut(); else sheet.style.transform = veil.style.opacity = "";
    };
    addEventListener("pointermove", move); addEventListener("pointerup", end); addEventListener("pointercancel", end);
  }
  render() {
    const content = html`<div class="head">${this.back ? html`<button class="round" aria-label=${this.back} @click=${() => this.dispatchEvent(new Event("back"))}>${icon("back")}</button>` : nothing}<h2>${this.heading}${this.sub ? html`<small>${this.sub}</small>` : nothing}</h2><button class="round" aria-label=${this.label} @click=${this.shut}>${icon("close")}</button></div>
        <div class="body"><slot></slot></div><slot name="foot"></slot>`;
    return html`<div class="veil ${this._out ? "out" : ""}" @click=${this.shut}></div>
      <div class="sheet ${this._out ? "out" : ""}" role="dialog" aria-modal="true" aria-label=${this.heading} tabindex="-1" @pointerdown=${this.pull}>
        ${this.wide ? html`<div class="side"><slot name="side"></slot></div><div class="column">${content}</div>` : content}</div>`;
  }
  static styles = [style, css`
    :host { position: fixed; inset: 0; z-index: 30; display: block; }
    .veil { position: absolute; inset: 0; background: rgba(10, 9, 8, .62); animation: dim .4s var(--out); transition: opacity .3s; } .veil.out { opacity: 0 !important; } @keyframes dim { from { opacity: 0; } }
    .sheet { position: absolute; left: 0; right: 0; bottom: 0; max-height: min(88%, 760px); display: flex; flex-direction: column; background: var(--sheet); box-shadow: var(--edge), 0 -20px 60px rgba(0, 0, 0, .5); border-radius: 28px 28px 0 0; animation: up .56s var(--out); transition: transform .5s var(--out); touch-action: pan-y; }
    .sheet::before { content: ""; position: absolute; top: 8px; left: 50%; width: 38px; height: 4px; margin-left: -19px; border-radius: 2px; background: var(--faint); } .sheet.out { transform: translateY(100%) !important; transition: transform .26s cubic-bezier(.4, 0, 1, 1); } @keyframes up { from { transform: translateY(100%); } }
    .head { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; padding: 26px 16px 14px 22px; } .head > .round:first-child { margin-left: -6px; } h2 { flex: 1; font-size: 24px; font-weight: 450; letter-spacing: -.03em; line-height: 1.15; padding-top: 6px; overflow-wrap: anywhere; } h2 small { display: block; margin-top: 4px; font-size: 13.5px; letter-spacing: 0; color: var(--dim); }
    .body { flex: 1; overflow-y: auto; overscroll-behavior: contain; padding: 4px 20px calc(24px + env(safe-area-inset-bottom)); }
    @media (min-width: 900px) {
      .sheet { left: auto; top: 14px; right: 14px; bottom: 14px; width: min(440px, calc(100% - 28px)); max-height: none; border-radius: 28px; animation-name: side; } .sheet::before { display: none; } .sheet.out { transform: translateX(calc(100% + 20px)) !important; } @keyframes side { from { transform: translateX(calc(100% + 20px)); } }
      .head { padding: 24px 18px 16px 26px; } .body { padding: 4px 26px 26px; }
    }
    /* the wide one: as high as it can be, so that nothing jumps when what is in it changes */
    :host([wide]) .sheet { top: calc(12px + env(safe-area-inset-top)); max-height: none; }
    .column { display: contents; } .side { display: none; }
    @media (min-width: 900px) { :host([wide]) .sheet { top: 14px; } }
    @media (min-width: 1000px) {
      :host([wide]) .sheet { flex-direction: row; width: min(1800px, calc(100% - 56px)); overflow: hidden; }
      :host([wide]) .side { display: block; flex: 1; min-width: 0; overflow-y: auto; overscroll-behavior: contain; background: rgba(0, 0, 0, .18); }
      :host([wide]) .column { display: flex; flex-direction: column; flex: none; width: 430px; min-height: 0; }
    }
  `];
}
customElements.define("tars-sheet", TarsSheet);
declare global { interface HTMLElementTagNameMap { "tars-sheet": TarsSheet } }
