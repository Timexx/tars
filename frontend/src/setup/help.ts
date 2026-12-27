// <tars-help>: when something does not work. The report to copy, with everything in sight that is in it, and the way to
// GitHub. Nothing is sent from here. What the report says: docs/report.md.
import { LitElement, css, html } from "lit";
import { Follow } from "../core/follow";
import type { Store } from "../core/store";
import { say, type Key } from "../core/texts";
import { copyText } from "../ui/copy";
import { icon } from "../ui/icons";
import { haptic } from "../ui/motion";
import { style } from "../ui/style";
import { wayStyle } from "../ui/way";

const REPORT = "https://github.com/Timexx/tars/issues/new?template=bug.yml";

export class TarsHelp extends LitElement {
  static properties = { store: { attribute: false }, report: { attribute: false }, _text: { state: true }, _how: { state: true } };
  store!: Store;
  /** Empty: it could not be fetched. */
  report!: () => Promise<string>;
  private _text?: string;
  private _how: "" | "copied" | "nocopy" = "";
  private timer = 0;
  protected follow = new Follow(this, () => this.store, () => this.requestUpdate());

  connectedCallback() { super.connectedCallback(); void this.updateComplete.then(() => this.fetch()); }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); }
  private async fetch() { this._text = undefined; this._text = await this.report().catch(() => ""); }
  private async copy() {
    this._how = (await copyText(this._text!, this.renderRoot as ShadowRoot)) ? "copied" : "nocopy";
    haptic(this, this._how === "copied" ? "success" : "failure");
    clearTimeout(this.timer); this.timer = window.setTimeout(() => (this._how = ""), 2600);
  }
  render() {
    const t = say(this.store.s.language), text = this._text;
    const list = (title: Key, ok: boolean, ...lines: Key[]) => html`<div class="card sees"><span class="lab">${t(title)}</span><ul>${lines.map((l) => html`<li class=${ok ? "ok" : "no"}>${icon(ok ? "check" : "close", 16)}<span>${t(l)}</span></li>`)}</ul></div>`;
    return html`<div class="pg"><header><h1 class="h">${t("help.title")}</h1><p class="lead">${t("help.lead")}</p></header>
      <div class="way"><div class="steps">
        <section><h2><i>1</i>${t("help.copy")}</h2>
          ${text === "" ? html`<p class="hint" role="alert">${icon("alert")}<span>${t("help.none")}</span></p><button class="btn" @click=${this.fetch}>${t("help.again")}</button>`
            : html`${text ? html`<textarea class="field code" readonly rows="9" spellcheck="false" aria-label=${t("help.report")} .value=${text} @focus=${(e: Event) => (e.target as HTMLTextAreaElement).select()}></textarea>` : html`<div class="field code soon" role="status"><i class="spin"></i></div>`}
              <button class="btn ${this._how === "copied" ? "" : "pri"}" ?disabled=${!text} @click=${this.copy}>${icon(this._how === "copied" ? "check" : "copy", 18)}<span aria-live="polite">${t(this._how ? `ai.${this._how}` : "ai.copy")}</span></button>`}</section>
        <section><h2><i>2</i>${t("help.tell")}</h2><p class="note">${t("help.tell.sub")}</p><a class="btn" href=${REPORT} target="_blank" rel="noopener noreferrer">${t("help.open")}${icon("next", 18)}</a></section>
      </div><div class="side"><aside>${list("help.in", true, "help.in.1", "help.in.2", "help.in.3")}${list("help.never", false, "help.never.1", "help.never.2", "help.never.3")}<p class="hint calm only">${icon("guard")}<span>${t("help.only")}</span></p></aside></div></div></div>`;
  }
  static styles = [style, wayStyle, css`header { display: grid; gap: 10px; max-width: 46em; } h2 { font-weight: 500; } a.btn { color: inherit; text-decoration: none; }
    @container (min-width: 500px) and (max-width: 759.98px) { aside { grid-template-columns: repeat(2, minmax(0, 1fr)); } }`];
}
if (!customElements.get("tars-help")) customElements.define("tars-help", TarsHelp);
