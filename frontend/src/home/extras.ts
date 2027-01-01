// <tars-extra>: one extra in one place. Whatever it does wrong stays in here.
import { LitElement, css, html, nothing, render, supportsAdoptingStyleSheets, type CSSResultGroup, type RootPart } from "lit";
import { OURS, type ExtraShown, type Spot } from "../core/extras";
import type { Engine } from "../extras/engine";
import { kitStyle, mdi } from "../extras/kit";
import { notes } from "../extras/notes";
import { makeX } from "../extras/x";
import { icon } from "../ui/icons";
import type { Ctx } from "./ctx";

const broad = () => matchMedia("(min-width: 1000px)");
type Where = Spot | "dialog" | "side" | "start";

/** The text of a `css` from the kit, of several, or a plain text. */
const sheetOf = (styles: unknown) => [styles ?? []].flat(3).map((s) => (typeof s === "string" ? s : ((s as { cssText?: string })?.cssText ?? ""))).join("\n");

export class TarsExtra extends LitElement {
  static properties = { ctx: { attribute: false }, extra: {}, place: {}, room: {}, path: {} };
  ctx!: Ctx;
  extra = "";
  place: Where = "overview";
  room?: string;
  path?: string;
  private readonly sides = broad();
  private box?: HTMLElement;
  /** what is drawn in there, which wants to hear when it is gone */
  private drawn?: RootPart;
  /** the last drawing went wrong. With the next change it gets another try, until it rests. */
  private fell = false;
  /** its styles, after those of TARS, so that they win */
  private look?: { text: string; sheet: CSSStyleSheet };
  /** whose `start` was called */
  private begun?: unknown;
  private stops: (() => void)[] = [];
  private heard = () => this.requestUpdate();
  private asked = (e: Event) => { if ((e as CustomEvent<string>).detail === this.extra) this.requestUpdate(); };
  private known?: Engine;
  private readonly x = makeX(() => ({ ctx: this.ctx, engine: this.ctx.extras!, id: this.extra, wide: this.sides.matches, room: this.room, path: this.path, leave: (stop) => { this.stops.push(stop); } }));
  connectedCallback() { super.connectedCallback(); this.drawn?.setConnected(true); this.sides.addEventListener("change", this.heard); if (this.hasUpdated) this.requestUpdate(); }
  disconnectedCallback() { super.disconnectedCallback(); this.sides.removeEventListener("change", this.heard); this.known?.removeEventListener("draw", this.asked); this.known = undefined; this.drawn?.setConnected(false); this.end(); }
  private end() { this.begun = undefined; for (const stop of this.stops.splice(0)) try { stop(); } catch (error) { notes.error(this.extra, error, "start"); } }

  private get engine() { return this.ctx.extras!; }
  willUpdate(c: Map<string, unknown>) {
    if (c.size) this.fell = false;
    if (this.known !== this.ctx.extras) { this.known?.removeEventListener("draw", this.asked); this.known = this.ctx.extras; this.known?.addEventListener("draw", this.asked); }
  }
  private calm(one: ExtraShown) {
    const { t, settings, told } = this.ctx, name = one.name;
    if (one.missing) return html`<div class="tars-own"><span class="tars-in"><span class="tars-disc">${mdi(one.icon)}</span><span class="tars-t"><b>${name}</b><small>${t("extras.missing")}</small></span></span>${settings ? html`<button class="tars-btn tars-small" @click=${() => settings(`extras/${one.id}`)}>${t("extras.setup")}</button>` : nothing}</div>`;
    // whoever can repair it gets to what went wrong with a tap
    const inside = html`<span class="tars-disc">${icon("addon")}</span><span class="tars-t"><b>${t("extras.rests", name)}</b><small>${t(settings ? "extras.rests.admin" : "extras.rests.sub")}</small></span>`;
    return html`<div class="tars-own tars-lost">${settings ? html`<button class="tars-in" @click=${() => settings(`extras/${one.id}`)}>${inside}</button><button class="tars-btn tars-small" @click=${() => { this.engine.again(one.id); told(t("extras.back", name)); }}>${icon("again", 17)}${t("extras.again")}</button>` : html`<span class="tars-in">${inside}</span>`}</div>`;
  }
  render() {
    const one = this.engine.one(this.extra);
    if (!one) return nothing;
    if (one.missing || this.fell || this.engine.rests(one.id)) return this.calm(one);
    return html`<div id="box"></div>`;
  }
  private dress(text: string) {
    const root = this.renderRoot as ShadowRoot, { sheet } = this.look ?? {};
    if (this.look?.text === text) return;
    if (text) { this.look = { text, sheet: sheet ?? new CSSStyleSheet() }; this.look.sheet.replaceSync(text); } else this.look = undefined;
    root.adoptedStyleSheets = [...root.adoptedStyleSheets.filter((s) => s !== sheet), ...(this.look ? [this.look.sheet] : [])];
  }
  /** Its own drawing happens apart from ours: a mistake in the middle of it leaves ours as it is. */
  updated() {
    const box = this.renderRoot.querySelector<HTMLElement>("#box") ?? undefined, parts = box && this.engine.parts(this.extra);
    this.toggleAttribute("empty", !!box && !parts);
    if (!box || !parts) { if (!box && supportsAdoptingStyleSheets) this.dress(""); return; }
    if (this.place === "start") {
      if (this.begun === parts) return;
      this.end(); this.begun = parts;
      try { const stop = parts.start?.(this.x); if (typeof stop === "function") this.stops.push(stop as () => void); } catch (error) { this.engine.failed(this.extra, error, "start"); }
      return;
    }
    if (!this.box?.isConnected) { this.drawn?.setConnected(false); this.drawn = undefined; this.box = document.createElement("div"); this.box.className = "its"; box.replaceChildren(this.box); }
    try {
      const d = parts.dialog, draw = this.place === "dialog" ? (typeof d === "function" ? d : d?.body?.bind(d)) : this.place === "side" ? (typeof d === "object" ? d.side?.bind(d) : undefined) : parts[this.place]?.bind(parts);
      const styles = sheetOf(parts.styles);
      if (supportsAdoptingStyleSheets) this.dress(styles);
      this.drawn = render(html`${styles && !supportsAdoptingStyleSheets ? html`<style>${styles}</style>` : nothing}${draw?.(this.x) ?? nothing}`, this.box);
      // a part that has nothing to say takes no room
      this.toggleAttribute("empty", ![...this.box.childNodes].some((n) => (n instanceof Element && n.localName !== "style") || (n instanceof Text && n.data.trim())));
    } catch (error) {
      // what was drawn halfway can't be used again
      this.drawn?.setConnected(false); this.drawn = undefined; this.box.remove(); this.box = undefined;
      this.engine.failed(this.extra, error, this.place);
      this.fell = true; this.requestUpdate();
    }
  }
  static styles: CSSResultGroup = [kitStyle, css`
    :host { display: block; height: 100%; } :host([hidden]), :host([empty]) { display: none; } #box, .its { height: 100%; } :host([place="dialog"]) #box, :host([place="dialog"]) .its { height: auto; }
    .tars-lost .tars-disc { background: var(--amber-bg); color: var(--amber); }
  `];
}
if (!customElements.get("tars-extra")) customElements.define("tars-extra", TarsExtra);
declare global { interface HTMLElementTagNameMap { "tars-extra": TarsExtra } }

/** Everything extras show above or below what TARS shows itself, in the order people chose. Cards next to each other share a
 *  row. */
export function extrasAt(ctx: Ctx, spot: Spot, above: boolean, room?: string) {
  const engine = ctx.extras;
  if (!engine) return nothing;
  const seq = engine.sequence(spot, room), at = seq.indexOf(OURS), rows: ExtraShown[][] = [];
  for (const one of (above ? seq.slice(0, at) : seq.slice(at + 1)).map((id) => engine.one(id)!)) {
    const last = rows[rows.length - 1];
    if (one.places[spot] === "card" && last?.[0].places[spot] === "card") last.push(one); else rows.push([one]);
  }
  return rows.map((row) => html`<section class="extras ${row[0].places[spot] === "card" ? "grid" : ""}">${row.map((one) => html`<tars-extra data-k=${`extra:${one.id}`} .ctx=${ctx} .extra=${one.id} place=${spot} .room=${room}></tars-extra>`)}</section>`);
}

/** What a dialog is called, and whether it has a second half. Also this comes from the extra, so it may be wrong. */
export function dialogOf(ctx: Ctx, id: string, path = ""): { title: string; sub: string; wide: boolean; side: boolean } | undefined {
  const engine = ctx.extras, one = engine?.one(id);
  if (!engine || !one?.dialog) return undefined;
  const d = engine.parts(id)?.dialog, x = makeX(() => ({ ctx, engine, id, wide: broad().matches, path, leave: () => {} }));
  const said = (v: unknown) => { try { return String((typeof v === "function" ? (v as (x: unknown) => unknown)(x) : v) ?? ""); } catch (error) { engine.failed(id, error, "dialog"); return ""; } };
  return typeof d === "object" ? { title: said(d.title) || one.name, sub: said(d.sub), wide: one.dialog === "wide", side: one.dialog === "wide" && !!d.side } : { title: one.name, sub: "", wide: one.dialog === "wide", side: false };
}
