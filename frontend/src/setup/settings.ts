// <tars-settings>: full screen. The list of topics on the left, the page beside it over the whole remaining width.
// On a phone first the list, then the page.
import { LitElement, css, html, nothing } from "lit";
import { SECTIONS, type PageId } from "../core/flow";
import { Follow } from "../core/follow";
import type { Place, Store } from "../core/store";
import { say, type Key } from "../core/texts";
import { icon, type IconName } from "../ui/icons";
import { style } from "../ui/style";
import "./page";
import type { Actions } from "./page";

/** Home Assistant builds the page anew when its name in the sidebar changes, for example with the language.
 *  Whoever was in the middle of something is then taken back there. */
let left: { page: PageId; at: number } | undefined;

export class TarsSettings extends LitElement {
  static properties = { store: { attribute: false }, act: { attribute: false }, _page: { state: true }, _open: { state: true } };
  store!: Store;
  act!: Actions;
  private _page: PageId = "rooms";
  private _open = false;
  protected follow = new Follow(this, () => this.store, () => this.requestUpdate());
  private _keys = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.defaultPrevented) this.close(); };
  connectedCallback() {
    super.connectedCallback();
    if (left && Date.now() - left.at < 3000) { this._page = left.page; this._open = true; this.classList.add("back"); }
    left = undefined; this.addEventListener("keydown", this._keys); this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(".all")?.focus());
  }
  disconnectedCallback() { super.disconnectedCallback(); this.removeEventListener("keydown", this._keys); if (this._open) left = { page: this._page, at: Date.now() }; }
  private close() { this._open = false; this.dispatchEvent(new Event("close")); }
  private go(p: PageId) {
    this._page = p; this._open = true; this.classList.remove("back");
    this.updateComplete.then(() => this.renderRoot.querySelector("main")?.scrollTo(0, 0));
  }
  render() {
    const t = say(this.store.s.language), here = this._page.startsWith("ask:") ? "features" : this._page;
    return html`<div class="all ${this._open ? "open" : ""}" role="dialog" aria-modal="true" aria-label=${t("settings.title")} tabindex="-1">
      <aside><div class="top"><h1>${t("settings.title")}</h1><button class="round x" aria-label=${t("nav.close")} @click=${this.close}>${icon("close")}</button></div>
        <div class="list">${SECTIONS.filter((x) => (x.id !== "hue" || this.store.inv.hue || this.act.can?.hue !== false)).map((x) => html`<button class="r" aria-current=${here === x.id} @click=${() => this.go(x.pages[0])}><span class="disc">${icon(x.icon as IconName)}</span><span class="t"><b>${t(`settings.${x.id}` as Key)}</b></span><span class="ch">${icon("chevron")}</span></button>`)}</div></aside>
      <section><nav><button class="round bk" aria-label=${t("nav.back")} @click=${() => { if (this._page.startsWith("ask:")) this.go("features"); else this._open = false; }}>${icon("back")}</button>${this._page.startsWith("ask:") ? html`<button class="chip up" @click=${() => this.go("features")}>${icon("back", 18)}${t("settings.features")}</button>` : nothing}<span></span><button class="round x" aria-label=${t("nav.close")} @click=${this.close}>${icon("close")}</button></nav>
        <main><tars-page .inSettings=${true} .store=${this.store} .act=${this.act} .page=${this._page} @go=${(e: CustomEvent<Partial<Place>>) => e.detail.page && this.go(e.detail.page)}></tars-page></main></section></div>`;
  }
  static styles = [style, css`
    :host { position: absolute; inset: 0; z-index: 5; display: block; }
    .all { position: absolute; inset: 0; background: var(--bg); overflow: hidden; animation: in .5s var(--out); } @keyframes in { from { transform: translateY(40px); opacity: 0; } } :host(.back) .all, :host(.back) section, :host(.back) aside { animation: none; transition: none; }
    aside, section { position: absolute; inset: 0; overflow-y: auto; background: var(--bg); transition: transform .42s var(--out), opacity .42s; }
    section { transform: translateX(100%); visibility: hidden; display: flex; flex-direction: column; } .open section { transform: none; visibility: visible; } .open aside { transform: translateX(-20%); opacity: .4; }
    .top { display: flex; align-items: center; justify-content: space-between; padding: calc(22px + env(safe-area-inset-top)) 16px 18px 20px; } h1 { font-size: 34px; font-weight: 420; letter-spacing: -.045em; line-height: 1.1; } .list { display: grid; gap: 8px; padding: 0 16px 30px; } .ch { color: var(--dim); }
    nav { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; gap: 10px; padding: calc(14px + env(safe-area-inset-top)) 16px 10px; background: linear-gradient(var(--bg) 70%, transparent); } nav span { flex: 1; }
    main { flex: 1; padding: 8px 20px 60px; } main tars-page { max-width: 1240px; }
    .up { display: none; }
    @media (min-width: 900px) {
      .all { display: grid; grid-template-columns: 290px minmax(0, 1fr); } aside, section { position: relative; inset: auto; transform: none !important; opacity: 1 !important; visibility: visible; }
      aside { background: var(--bg2); box-shadow: 1px 0 0 var(--line); } .top { padding: 34px 24px 22px; } .list { padding: 0 14px 26px; gap: 4px; } .list .ch, .bk, .top .x { display: none; } .list .r { min-height: 56px; background: none; } .list .r:hover { background: var(--row); }
      .list .r[aria-current="true"] { background: var(--text); color: var(--ink); } .r[aria-current="true"] .disc { background: rgba(20, 19, 17, .1); } .up { display: inline-flex; }
      nav { padding: 22px 28px 0 44px; } main { padding: 4px 44px 70px; }
    }
  `];
}
if (!customElements.get("tars-settings")) customElements.define("tars-settings", TarsSettings);
