// <tars-extra-log>: what went wrong in an extra, to read and to hand on. It draws itself anew, never the extra beside it.
import { LitElement, css, html, nothing } from "lit";
import { dated } from "../core/clock";
import { SPOTS, type Spot } from "../core/extras";
import type { Lang } from "../core/model";
import { say } from "../core/texts";
import { asText, notes, type Note } from "../extras/notes";
import { icon } from "../ui/icons";
import { style } from "../ui/style";

export class TarsExtraLog extends LitElement {
  static properties = { extra: {}, detail: {}, lang: {}, guide: {} };
  extra = "";
  /** what the server found */
  detail = "";
  lang: Lang = "en";
  guide = "";
  private heard = () => this.requestUpdate();
  connectedCallback() { super.connectedCallback(); notes.addEventListener("change", this.heard); }
  disconnectedCallback() { super.disconnectedCallback(); notes.removeEventListener("change", this.heard); }
  private doing(n: Note) { const t = say(this.lang); return SPOTS.includes(n.doing as Spot) ? t(`extras.place.${n.doing as Spot}`) : n.doing === "dialog" || n.doing === "side" ? t("extras.log.dialog") : n.doing === "start" || n.doing === "load" ? t("extras.log.start") : n.doing; }
  private copy() { this.dispatchEvent(new CustomEvent("copy-text", { bubbles: true, composed: true, detail: `${asText(this.extra, this.detail, notes.of(this.extra))}\n${this.guide}` })); }
  render() {
    const t = say(this.lang), list = notes.of(this.extra);
    if (!list.length && !this.detail) return nothing;
    return html`<section><h2 class="lab">${t("extras.log")}</h2><ol class="card">${this.detail ? html`<li><code>${this.detail}</code></li>` : nothing}
      ${list.map((n) => html`<li class=${n.kind}><p><b class="num">${dated(n.at, this.lang, { hour: "2-digit", minute: "2-digit", second: "2-digit" }).split(", ").pop()}</b>${[this.doing(n), n.file ? (n.line ? t("extras.log.line", n.file, n.line) : n.file) : "", n.times > 1 ? t("extras.log.times", n.times) : ""].filter(Boolean).map((x) => html`<span>${x}</span>`)}</p><code>${n.text}</code>${n.way.length > 1 ? html`<code class="way">${n.way.join("\n")}</code>` : nothing}</li>`)}</ol>
      <button class="btn small" @click=${this.copy}>${icon("copy", 17)}${t("extras.copy")}</button></section>`;
  }
  static styles = [style, css`
    :host { display: block; } :host(:empty) { display: block; } section { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; justify-items: start; } ol { width: 100%; max-height: 440px; overflow-y: auto; padding: 4px 18px; border-radius: 24px; }
    li { display: grid; gap: 7px; padding: 14px 0; } li + li { border-top: 1px solid var(--line); } p { display: flex; flex-wrap: wrap; gap: 2px 12px; font-size: 13.5px; color: var(--dim); } p b { font-weight: 500; color: var(--text); } p span { overflow-wrap: anywhere; }
    code { font: 13px/1.5 ui-monospace, Menlo, monospace; overflow-wrap: anywhere; white-space: pre-wrap; } .error code:not(.way) { color: var(--amber); } .way { color: var(--dim); font-size: 12px; } .btn { width: auto; gap: 8px; }
  `];
}
if (!customElements.get("tars-extra-log")) customElements.define("tars-extra-log", TarsExtraLog);
