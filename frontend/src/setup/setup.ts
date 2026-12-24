// <tars-setup>: the assistant. One question per page, over the full width of the screen.
import { LitElement, css, html, nothing } from "lit";
import { CHAPTERS, chapter, flow, type PageId } from "../core/flow";
import { Follow } from "../core/follow";
import type { Place, Store } from "../core/store";
import { say } from "../core/texts";
import { style } from "../ui/style";
import "./page";
import type { Actions } from "./page";

/** Short pages sit in the middle of the screen */
const SHORT: PageId[] = ["language", "way", "done"];

export class TarsSetup extends LitElement {
  static properties = { store: { attribute: false }, act: { attribute: false }, _start: { state: true } };
  store!: Store;
  act!: Actions;
  /** starting takes a moment when a backup is made first */
  private _start: "" | "busy" | "backup" | "failed" = "";
  protected follow = new Follow(this, () => this.store, () => this.requestUpdate());

  /** after the start there is no way back into the setup, everything is in the settings then */
  private get pages() { return flow(this.store.s, this.store.place, this.store.inv.found.length > 0 || !!this.store.inv.blind, this.store.inv.hue || this.act.can?.hue !== false); }
  private go(place: Partial<Place>) {
    this.store.go(place);
    this.updateComplete.then(() => { const m = this.renderRoot.querySelector("main"); m?.scrollTo(0, 0); m?.focus({ preventScroll: true }); });
  }
  /** Back is on every page. Before the first one lies whatever was open before, the surroundings know what. */
  private back() {
    if (this.pages.indexOf(this.store.place.page) > 0) this.step(-1);
    else this.dispatchEvent(new Event("back"));
  }
  private async start() {
    if (!this.act.start) { this.step(1); return; }
    this._start = "busy";
    const how = await this.act.start();
    this._start = how === "ok" ? "" : how;
    if (how === "ok") this.step(1);
  }
  private step(d: number) {
    this._start = "";
    const pages = this.pages, at = pages.indexOf(this.store.place.page), page = pages[Math.max(0, Math.min(pages.length - 1, at + d))];
    this.go({ page, done: this.store.place.done || page === "done" });
  }
  render() {
    const { s, place } = this.store, t = say(s.language), page = place.page, pages = this.pages, at = pages.indexOf(page), mine = chapter(page);
    const inChapter = pages.filter((p) => chapter(p) === mine), k = CHAPTERS.indexOf(mine), last = page === "done", open = last && !!this.act.front && !!this.store.front && !this.store.front.asked, start = page === "language", asks = page === "way" || (page === "hue" && !this.store.inv.hue) || (page === "ai" && !!this.store.proposal); // answered on the page itself
    const next = page === "overview" ? t("overview.start") : last ? t("done.open") : t("nav.next");
    return html`<div class="frame ${SHORT.includes(page) ? "short" : ""}">
        <nav><span></span>
          <div class="prog" role="progressbar" aria-valuemin="1" aria-valuemax=${pages.length} aria-valuenow=${at + 1} aria-valuetext=${t(`chapter.${mine}`)}><div>${CHAPTERS.map((_, i) => html`<i><b style="width:${i < k || last ? 100 : i > k ? 0 : ((inChapter.indexOf(page) + 1) / inChapter.length) * 100}%"></b></i>`)}</div><span>${t(`chapter.${mine}`)}</span></div>
          ${last || start ? html`<span></span>` : html`<button class="later" @click=${() => this.act.leave()}>${t("nav.pause")}</button>`}</nav>
        <main tabindex="-1"><tars-page .store=${this.store} .act=${this.act} .page=${page} @go=${(e: CustomEvent<Partial<Place>>) => this.go(e.detail)} @next=${() => this.step(1)}></tars-page></main>
        <footer ?hidden=${open}><button class="btn back" @click=${() => this.back()}>${t("nav.back")}</button>${asks || open ? nothing : html`${this._start === "backup" || this._start === "failed" ? html`<p class="oops" role="alert">${t(this._start === "backup" ? "overview.nobackup" : "overview.notstarted")}</p>` : nothing}<button class="btn pri" ?disabled=${this._start === "busy"} @click=${() => (last ? this.dispatchEvent(new Event("finished")) : page === "overview" ? this.start() : this.step(1))}>${this._start === "busy" ? html`<i class="spin"></i>${t(s.backup ? "overview.backingup" : "overview.starting")}` : next}</button>`}</footer>
      </div>`;
  }
  static styles = [style, css`
    :host { position: absolute; inset: 0; display: block; background: radial-gradient(110% 46% at 20% 0, rgba(255, 150, 70, .2), transparent 72%), var(--bg); }
    .frame { height: 100%; display: flex; flex-direction: column; }
    nav { display: grid; grid-template-columns: minmax(56px, 1fr) minmax(0, 640px) minmax(56px, 1fr); grid-auto-rows: minmax(44px, auto); align-items: center; gap: 12px; padding: calc(14px + env(safe-area-inset-top)) 16px 6px; }
    .prog > div { display: flex; gap: 5px; } .prog i { flex: 1; height: 5px; border-radius: 3px; background: var(--faint); overflow: hidden; } .prog b { display: block; height: 100%; border-radius: 3px; background: var(--warm); transition: width .5s var(--out); } .prog span { display: block; margin-top: 6px; font-size: 12.5px; line-height: 1.2; color: var(--dim); text-align: center; }
    .later { justify-self: end; min-height: 40px; padding: 0 6px; color: var(--dim); font-size: 13.5px; } .later:hover { color: var(--text); }
    main { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 18px 20px 36px; display: flex; flex-direction: column; scrollbar-width: thin; scrollbar-color: var(--row-hi) transparent; } main tars-page { width: 100%; max-width: 1240px; margin: 0 auto; }
    footer[hidden] { display: none; } footer { padding: 12px 20px calc(16px + env(safe-area-inset-bottom)); box-shadow: 0 -1px 0 var(--line); display: flex; justify-content: space-between; gap: 10px; } footer { flex-wrap: wrap; } footer .btn { width: auto; } footer .pri { flex: 1; } .oops { flex: 1 0 100%; order: -1; margin: 0 0 4px; padding: 10px 14px; border-radius: 14px; background: var(--amber-bg); font-size: 13.5px; line-height: 1.4; }
    @media (min-width: 800px) {
      nav { padding: 22px 32px 8px; } main { padding: 26px 48px 48px; } .short main tars-page { margin: auto; max-width: 1000px; }
      footer { padding: 16px max(48px, calc((100% - 1240px) / 2)) 24px; } footer .back { min-width: 160px; } footer .pri { flex: none; min-width: 260px; }
    }
  `];
}
if (!customElements.get("tars-setup")) customElements.define("tars-setup", TarsSetup);
