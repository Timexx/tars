// <tars-settings>: full screen. The list of topics on the left, the page beside it over the whole remaining width.
// On a phone first the list, then the page.
import { LitElement, css, html, nothing } from "lit";
import { SECTIONS, type PageId } from "../core/flow";
import { Follow } from "../core/follow";
import type { Place, Store } from "../core/store";
import { say, type Key } from "../core/texts";
import { icon, type IconName } from "../ui/icons";
import { WORK, style } from "../ui/style";
import "./page";
import type { Actions } from "./page";

/** Home Assistant builds the page anew when its name in the sidebar changes, for example with the language.
 *  Whoever was in the middle of something is then taken back there. */
let left: { page: PageId; moment: string; at: number } | undefined;

export class TarsSettings extends LitElement {
  static properties = { store: { attribute: false }, act: { attribute: false }, _page: { state: true }, _open: { state: true }, _moment: { state: true } };
  store!: Store;
  act!: Actions;
  private _page: PageId = "rooms";
  private _open = false;
  /** the light moment that is being worked on, or "new" */
  private _moment = "";
  protected follow = new Follow(this, () => this.store, () => this.requestUpdate());
  private _keys = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.defaultPrevented) this.close(); };
  connectedCallback() {
    super.connectedCallback();
    if (left && Date.now() - left.at < 3000) { this._page = left.page; this._moment = left.moment; this._open = true; this.classList.add("back"); }
    left = undefined; this.addEventListener("keydown", this._keys); this.addEventListener("show", (e) => { const d = (e as CustomEvent<{ page: PageId; moment?: string }>).detail; this.go(d.page, d.moment); }); this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(".all")?.focus());
  }
  disconnectedCallback() { super.disconnectedCallback(); this.removeEventListener("keydown", this._keys); if (this._open) left = { page: this._page, moment: this._moment, at: Date.now() }; }
  private close() { this._open = false; this.dispatchEvent(new Event("close")); }
  private go(p: PageId, moment = "") {
    this._page = p; this._moment = moment; this._open = true; this.classList.remove("back");
    this.updateComplete.then(() => this.renderRoot.querySelector("main")?.scrollTo(0, 0));
  }
  render() {
    const t = say(this.store.s.language), here = this._page.startsWith("ask:") ? "features" : this._page;
    // where the way back leads from inside a page
    const up = this._page.startsWith("ask:") ? { page: "features" as const, name: t("settings.features") } : this._moment ? { page: "moments" as const, name: t("settings.moments") } : undefined;
    // the editor for light moments needs the width: the list of topics becomes a narrow one with only the icons
    const slim = !!this._moment && this._moment !== "new";
    return html`<div class="all ${this._open ? "open" : ""} ${slim ? "slim" : ""}" role="dialog" aria-modal="true" aria-label=${t("settings.title")} tabindex="-1">
      <aside><div class="top"><h1>${t("settings.title")}</h1><button class="round x" aria-label=${t("nav.close")} @click=${this.close}>${icon("close")}</button></div>
        <div class="list">${SECTIONS.filter((x) => (x.id !== "hue" || this.store.inv.hue || this.act.can?.hue !== false) && (x.id !== "moments" || this.store.s.features.choreo) && (x.id !== "cameras" || this.store.s.features.camera) && (x.id !== "front" || !!this.store.front) && (x.id !== "ai" || !!this.act.ai) && (x.id !== "help" || !!this.act.report)).map((x) => html`<button class="r" aria-current=${here === x.id} title=${slim ? t(`settings.${x.id}` as Key) : nothing} @click=${() => this.go(x.pages[0])}><span class="disc">${icon(x.icon as IconName)}</span><span class="t"><b>${t(`settings.${x.id}` as Key)}</b></span><span class="ch">${icon("chevron")}</span></button>`)}</div></aside>
      <section><nav><button class="round bk" aria-label=${t("nav.back")} @click=${() => { if (up) this.go(up.page); else this._open = false; }}>${icon("back")}</button>${up ? html`<button class="chip up" @click=${() => this.go(up.page)}>${icon("back", 16)}${up.name}</button>` : nothing}<span></span><button class="round x" aria-label=${t("nav.close")} @click=${this.close}>${icon("close")}</button></nav>
        <main><tars-page ?fill=${slim} .inSettings=${true} @up=${() => up && this.go(up.page)} @quit=${this.close} .store=${this.store} .act=${this.act} .page=${this._page} .moment=${this._moment} @moment=${(e: CustomEvent<string>) => this.go("moments", e.detail)} @go=${(e: CustomEvent<Partial<Place>>) => e.detail.page && this.go(e.detail.page)}></tars-page></main></section></div>`;
  }
  static styles = [style, css`
    :host { position: absolute; inset: 0; z-index: 5; display: block; }
    .all { position: absolute; inset: 0; background: var(--bg); overflow: hidden; animation: in .5s var(--out); } @keyframes in { from { transform: translateY(40px); opacity: 0; } } :host(.back) .all, :host(.back) section, :host(.back) aside { animation: none; transition: none; }
    aside, section { position: absolute; inset: 0; overflow-y: auto; background: var(--bg); transition: transform .42s var(--out), opacity .42s; }
    section { transform: translateX(100%); visibility: hidden; display: flex; flex-direction: column; } .open section { transform: none; visibility: visible; } .open aside { transform: translateX(-20%); opacity: .4; }
    .top { display: flex; align-items: center; justify-content: space-between; padding: calc(22px + env(safe-area-inset-top)) 16px 18px 20px; } h1 { font-size: 31px; font-weight: 420; letter-spacing: -.045em; line-height: 1.1; } .list { display: grid; gap: 8px; padding: 0 16px 30px; } .ch { color: var(--dim); }
    nav { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; gap: 10px; padding: calc(14px + env(safe-area-inset-top)) 16px 10px; background: linear-gradient(var(--bg) 70%, transparent); } nav span { flex: 1; }
    main { flex: 1; padding: 8px 20px 60px; } main tars-page { max-width: 1240px; }
    .up { display: none; }
    @media (min-width: 900px) {
      .all { display: grid; grid-template-columns: 290px minmax(0, 1fr); transition: grid-template-columns .5s var(--out); } .slim { grid-template-columns: 88px minmax(0, 1fr); } aside { overflow-x: hidden; } h1, .list .t { white-space: nowrap; transition: opacity .3s var(--out); } .slim h1, .slim .list .t { opacity: 0; } .list .r { overflow: hidden; transition: border-radius .5s var(--out), background-color .24s; } .slim .list .r { border-radius: 30px; } aside, section { position: relative; inset: auto; transform: none !important; opacity: 1 !important; visibility: visible; }
      aside { background: var(--bg2); box-shadow: 1px 0 0 var(--line); } .top { padding: 34px 24px 22px; } .list { padding: 0 14px 26px; gap: 4px; } .list .ch, .bk, .top .x { display: none; } .list .r { min-height: 52px; background: none; } .list .r:hover { background: var(--row); }
      .list .r[aria-current="true"] { background: var(--text); color: var(--ink); } .r[aria-current="true"] .disc { background: rgba(20, 19, 17, .1); } .up { display: inline-flex; }
      nav { padding: 22px 28px 0 44px; } main { padding: 4px 44px 70px; }
    }
    /* the editor brings its own way back and fills what is left of the window */
    @media ${WORK} { .slim section { overflow: hidden; } .slim nav { display: none; } .slim main { min-height: 0; padding: 14px 18px 16px 20px; } .slim main tars-page { max-width: none; } }
  `];
}
if (!customElements.get("tars-settings")) customElements.define("tars-settings", TarsSettings);
