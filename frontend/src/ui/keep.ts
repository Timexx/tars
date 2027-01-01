// <tars-keep>: how full the disk is, and how long recordings stay. Set in one place only, the settings. It knows nothing of
// the home or of a connection: what it shows comes in as `keep`, and it asks before something would be deleted.
//   <tars-keep .keep=${cameras.keep} .lang=${lang} .older=${(months) => Promise<number>} .choose=${(months) => …}></tars-keep>
// `older`: how many recordings a shorter time would delete right away. `choose`: sets it. 0 months: they are never deleted.
import { LitElement, css, html, nothing, type PropertyValues } from "lit";
import { repeat } from "lit/directives/repeat.js";
import type { Cameras } from "../core/camera";
import { dated, place } from "../core/clock";
import type { Lang } from "../core/model";
import { say } from "../core/texts";
import { icon } from "./icons";
import { haptic } from "./motion";
import { style } from "./style";

export type Keep = NonNullable<Cameras["keep"]>;
/** The times one can choose, the longest first. */
export const MONTHS = [0, 12, 6, 3, 1] as const;
/** Only a shorter time deletes something, and that is asked first. */
export const asksFirst = (months: number, now: number) => months > 0 && (now === 0 || months < now);
/** A size as it is said: "480 MB", "3,4 GB" */
export function sizeOf(bytes: number, lang: Lang) {
  const [value, unit] = bytes >= 1e12 ? [bytes / 1e12, "terabyte"] : bytes >= 1e9 ? [bytes / 1e9, "gigabyte"] : bytes >= 1e6 ? [bytes / 1e6, "megabyte"] : [bytes / 1e3, "kilobyte"];
  // number and unit stay on one line
  return new Intl.NumberFormat(place(lang), { style: "unit", unit, maximumFractionDigits: value < 10 ? 1 : 0 }).format(value).replace(/ /g, "\u00a0");
}

export class TarsKeep extends LitElement {
  static properties = { keep: { attribute: false }, lang: {}, older: { attribute: false }, choose: { attribute: false }, _months: { state: true }, _question: { state: true }, _failed: { state: true } };
  keep?: Keep;
  lang: Lang = "en";
  older?: (months: number) => Promise<number>;
  choose?: (months: number) => Promise<void> | void;
  /** chosen here, until `keep` says so too */
  private _months?: number;
  private _question?: { months: number; count: number };
  private _failed = false;
  /** the last tap, so that a slow answer to an earlier one is not acted on */
  private asked = 0;

  protected willUpdate(changed: PropertyValues) {
    if (!changed.has("keep" as never) || !this.keep) return;
    if (this.keep.months === this._months) this._months = undefined;
    if (this._question?.months === this.keep.months) this._question = undefined;
  }
  private get months() { return this._months ?? this.keep?.months ?? 0; }
  private set(months: number) {
    haptic(this, "success");
    this._months = months; this._failed = false;
    new Promise<void>((done) => done(this.choose?.(months))).catch(() => { this._months = undefined; this._failed = true; });
  }
  private async tap(months: number) {
    const round = ++this.asked;
    this._question = undefined; this._failed = false;
    if (months === this.months) return;
    haptic(this, "selection");
    if (!asksFirst(months, this.months)) return this.set(months);
    try {
      const count = await this.older!(months);
      if (round !== this.asked) return;
      if (!count) return this.set(months);
      this._question = { months, count };
      await this.updateComplete;
      this.renderRoot.querySelector<HTMLElement>(".ask .btn")?.focus();
    } catch { if (round === this.asked) this._failed = true; }
  }
  private close() {
    const months = this._question?.months;
    this.asked++; this._question = undefined;
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(`[data-months="${months}"]`)?.focus());
  }
  private question(q: { months: number; count: number }) {
    const t = say(this.lang), time = t(q.months === 1 ? "cam.months.1" : "cam.months.n", q.months);
    return html`<div class="ask" role="alertdialog" aria-label=${t("cam.ask")} aria-describedby="ask" @keydown=${(e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); this.close(); } }}>
      <p id="ask">${t(q.count === 1 ? "cam.ask.older.1" : "cam.ask.older.n", q.count, time)}</p>
      <div class="two"><button class="btn" @click=${() => this.close()}>${t("nav.cancel")}</button><button class="btn danger" @click=${() => { this._question = undefined; this.set(q.months); }}>${t("cam.ask.older.yes")}</button></div></div>`;
  }
  render() {
    const keep = this.keep;
    if (!keep) return nothing;
    const t = say(this.lang), lang = this.lang, s = keep.space, o = keep.outlook, known = !!s.total, months = this.months, q = this._question;
    const recordings = (n: number) => t(n === 1 ? "cam.recordings.1" : "cam.recordings.n", n), label = (m: number) => (m === 0 ? t("cam.never") : t(m === 1 ? "cam.after.1" : "cam.after.n", m));
    const share = (n: number) => (known ? Math.min(100, Math.max(0, (n / s.total) * 100)) : 0), used = Math.max(0, s.total - s.free - s.bytes);
    const when = (at: string) => dated(at, lang, { month: "long", year: "numeric" });
    const chosen = o.steps.find((x) => x.months === months);
    return html`
      ${known ? html`<section><div class="top"><h3>${t("cam.storage")}</h3>${s.low ? html`<span class="pill amber">${t("cam.storage.low")}</span>` : nothing}</div>
        <p class="note num">${t("cam.storage.sub", recordings(s.takes), sizeOf(s.bytes, lang), sizeOf(s.free, lang))}</p>
        <div class="disk" role="img" aria-label="${t("cam.legend.ha")} ${sizeOf(used, lang)}, ${t("cam.legend.rec")} ${sizeOf(s.bytes, lang)}, ${t("cam.legend.free")} ${sizeOf(s.free, lang)}"><i class="ha" style="width:${share(used)}%"></i><i class="rec" style="width:${s.bytes ? Math.max(1, share(s.bytes)) : 0}%"></i></div>
        <div class="legend" aria-hidden="true"><span><i class="ha"></i>${t("cam.legend.ha")}</span><span><i class="rec"></i>${t("cam.legend.rec")}</span><span><i></i>${t("cam.legend.free")}</span></div></section>` : nothing}
      <section><h3 id="auto">${t("cam.storage.auto")}</h3>${known ? html`<p class="note">${t("cam.storage.auto.sub")}</p>` : nothing}
        <div class="rows" role="radiogroup" aria-labelledby="auto">${repeat(MONTHS, (m) => m, (m) => {
          const step = known ? o.steps.find((x) => x.months === m) : undefined;
          return html`<button class="r row" role="radio" data-months=${m} aria-checked=${m === months} @click=${() => void this.tap(m)}><i class="radio" aria-hidden="true"></i>
            <span class="t"><b>${label(m)}</b>${step ? html`<span class="bar" aria-hidden="true"><span style="width:${share(s.total - step.free)}%"></span></span>${step.full ? html`<small class="full">${t("cam.full.around", when(step.full))}</small>` : nothing}` : nothing}</span>
            ${step ? html`<small class="free num">${t("cam.free", sizeOf(step.free, lang))}</small>` : nothing}</button>${q?.months === m ? this.question(q) : nothing}`;
        })}</div>
        ${this._failed ? html`<p class="hint" role="alert">${icon("alert", 18)}<span>${t("home.failed")}</span></p>` : nothing}
        ${known && chosen?.full ? html`<p class="hint">${icon("alert", 18)}<span>${t("cam.full.after")}</span></p>` : nothing}
        ${known ? html`<p class="note num">${t("cam.outlook", recordings(Math.round(o.week)), sizeOf(o.size, lang))}${o.rough ? ` ${t("cam.outlook.rough")}` : ""}</p>` : nothing}
        <p class="note">${t("cam.storage.note")}</p></section>`;
  }
  static styles = [style, css`
    :host { display: grid; grid-template-columns: minmax(0, 1fr); gap: 22px; container-type: inline-size; }
    section { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; } h3 { margin: 0; font-size: 17px; font-weight: 500; letter-spacing: -.015em; line-height: 1.28; }
    .top { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
    .disk { display: flex; height: 14px; border-radius: 7px; overflow: hidden; background: rgba(242, 239, 233, .12); } .disk i { display: block; height: 100%; transition: width .6s var(--out); } .ha { background: #8d8981; } .rec { background: var(--warm); }
    .legend { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 12.5px; color: var(--dim); } .legend span { display: inline-flex; align-items: center; gap: 6px; } .legend i { width: 10px; height: 10px; border-radius: 3px; } .legend i:not([class]) { background: rgba(242, 239, 233, .12); }
    .rows { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
    .row { text-align: left; padding-left: 12px; } .row .t { display: grid; gap: 0; }
    .radio { flex: none; width: 20px; height: 20px; border-radius: 50%; box-shadow: inset 0 0 0 1.5px rgba(242, 239, 233, .45); transition: box-shadow .24s var(--out); } [aria-checked="true"] .radio { box-shadow: inset 0 0 0 6px var(--warm); }
    .bar { display: block; height: 4px; margin-top: 7px; border-radius: 2px; background: rgba(242, 239, 233, .12); overflow: hidden; } .bar span { display: block; height: 100%; border-radius: 2px; background: rgba(242, 239, 233, .5); transition: width .5s var(--out); }
    .row .full { margin-top: 5px; color: var(--amber); } .free { flex: none; font-size: 12.5px; color: var(--dim); white-space: nowrap; }
    .ask { display: grid; gap: 12px; padding: 16px; border-radius: 18px; background: var(--card); box-shadow: var(--edge); animation: ask .4s var(--out); } @keyframes ask { from { opacity: 0; transform: translateY(-6px); } }
    .two { display: flex; flex-wrap: wrap; gap: 8px; } .two .btn { flex: 1 1 auto; width: auto; min-height: 44px; padding: 0 16px; white-space: nowrap; } .btn.danger { background: var(--red-bg); color: var(--red); }
    /* narrow: what is free stands below, so that the bar keeps its length */
    @container (max-width: 339px) { .row { flex-wrap: wrap; row-gap: 4px; } .row .t { flex: 1 1 calc(100% - 40px); } .free { padding-left: 32px; } }
  `];
}
if (!customElements.get("tars-keep")) customElements.define("tars-keep", TarsKeep);
declare global { interface HTMLElementTagNameMap { "tars-keep": TarsKeep } }
