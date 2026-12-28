// <tars-span>: a span in the past, for everything that happened in it. Ready ones with the number of reports in each, and a
// calendar with a dot on the days on which there was something. Days and hours are those of the home.
//   <tars-span .times=${(since, until) => Promise<number[]>} .now=${ms} .t=${t} .lang=${lang} @change=${(e) => e.detail}>
// `change` says {since, until, text}, also once at the start. All times are milliseconds since 1970.
import { LitElement, css, html, nothing, type PropertyValues } from "lit";
import { calendarOf, dayOf, dayWords, instantOf } from "../core/clock";
import type { Lang } from "../core/model";
import type { Key, Say } from "../core/texts";
import { icon } from "./icons";
import { haptic } from "./motion";
import { style } from "./style";

export type SpanKind = "night" | "today" | "yesterday" | "week" | "month" | "calendar";
export interface Span { since: number; until: number; text: string }
const READY: [SpanKind, Key][] = [["night", "cam.span.night"], ["today", "cam.today"], ["yesterday", "cam.yesterday"], ["week", "cam.span.week"], ["month", "cam.span.month"]];

/** From when to when a span goes. `first` and `last`: the days chosen in the calendar, as `dayOf` counts them. */
export function spanBounds(kind: SpanKind, now: number, first = dayOf(now), last = first): [number, number] {
  const day = dayOf(now);
  if (kind === "night") return [instantOf(day - 1, 22 * 60), instantOf(day, 8 * 60)];
  const [from, to] = kind === "today" ? [day, day] : kind === "yesterday" ? [day - 1, day - 1] : kind === "week" ? [day - 6, day] : kind === "month" ? [day - 29, day] : [first, last];
  return [instantOf(from), instantOf(to + 1)];
}
/** The span in words, under the number of reports. */
export function spanWords(t: Say, lang: Lang, kind: SpanKind, now: number, first = dayOf(now), last = first): string {
  const day = dayOf(now), year = calendarOf(day).year;
  const said = (d: number) => dayWords(d, lang, { day: "numeric", month: "long", ...(calendarOf(d).year === year ? {} : { year: "numeric" }) });
  const range = (a: number, b: number) => (a === b ? said(a) : t("cam.span.range", said(a), said(b)));
  if (kind === "night") return t("cam.span.night.text");
  if (kind === "today") return t("cam.span.today.text", said(day));
  if (kind === "yesterday") return t("cam.span.yesterday.text", said(day - 1));
  return kind === "week" ? range(day - 6, day) : kind === "month" ? range(day - 29, day) : range(first, last);
}
/** The first day of the month a day is in. */
export const monthOf = (day: number) => day - calendarOf(day).date + 1;
/** Where a key leads in the calendar. */
export const stepDay = (day: number, key: string): number | undefined =>
  ({ ArrowLeft: day - 1, ArrowRight: day + 1, ArrowUp: day - 7, ArrowDown: day + 7, Home: day - calendarOf(day).weekday, End: day - calendarOf(day).weekday + 6 })[key];

export class TarsSpan extends LitElement {
  static properties = { times: { attribute: false }, now: { attribute: false }, t: { attribute: false }, lang: {}, _kind: { state: true }, _recent: { state: true }, _month: { state: true }, _dots: { state: true }, _first: { state: true }, _last: { state: true }, _at: { state: true } };
  times?: (since: number, until: number) => Promise<number[]>;
  now = Date.now();
  t!: Say;
  lang: Lang = "en";
  private _kind?: SpanKind;
  /** what there was in the last 30 days, for the numbers on the buttons */
  private _recent?: number[];
  private _month = 0;
  private _dots = new Map<number, number>();
  private _first = 0;
  private _last = 0;
  /** the day in the calendar that the keys are on */
  private _at = 0;
  /** the first day was tapped, the next tap says the last */
  private half = false;

  connectedCallback() {
    super.connectedCallback();
    if (this._first) return;
    this._first = this._last = this._at = dayOf(this.now);
    this._month = monthOf(this._first);
  }
  protected firstUpdated() {
    void (this.times?.(...spanBounds("month", this.now)) ?? Promise.resolve([])).catch(() => [] as number[]).then((found) => {
      this._recent = found;
      this._kind ??= READY.find(([kind]) => this.count(kind))?.[0] ?? "week";
    });
  }
  protected updated(changed: PropertyValues) {
    if (this._kind === "calendar" && (changed.has("_kind" as never) || changed.has("_month" as never))) void this.fetch();
    if (this._kind && (changed.has("_kind" as never) || (this._kind === "calendar" && (changed.has("_first" as never) || changed.has("_last" as never))))) {
      const [since, until] = spanBounds(this._kind, this.now, this._first, this._last);
      this.dispatchEvent(new CustomEvent<Span>("change", { detail: { since, until, text: spanWords(this.t, this.lang, this._kind, this.now, this._first, this._last) } }));
    }
  }
  private count(kind: SpanKind) {
    const [since, until] = spanBounds(kind, this.now);
    return this._recent?.filter((at) => at >= since && at < until).length ?? 0;
  }
  private async fetch() {
    const month = this._month, next = monthOf(month + 32);
    const found = await (this.times?.(instantOf(month), instantOf(next)) ?? Promise.resolve([])).catch(() => [] as number[]);
    if (month !== this._month) return;
    const dots = new Map<number, number>();
    for (const at of found) dots.set(dayOf(at), (dots.get(dayOf(at)) ?? 0) + 1);
    this._dots = dots;
  }
  private choose(kind: SpanKind) { haptic(this, "selection"); this._kind = kind; }
  private tap(day: number) {
    haptic(this, "selection");
    this._at = day;
    if (this.half && day !== this._first) { [this._first, this._last] = day < this._first ? [day, this._first] : [this._first, day]; this.half = false; }
    else { this._first = this._last = day; this.half = true; }
  }
  private show(month: number) { this._dots = new Map(); this._month = month; }
  private keys(e: KeyboardEvent, day: number) {
    const to = stepDay(day, e.key);
    if (to === undefined) return;
    e.preventDefault();
    this._at = Math.min(dayOf(this.now), to);
    if (monthOf(this._at) !== this._month) this.show(monthOf(this._at));
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>(`[data-day="${this._at}"]`)?.focus());
  }
  private calendar() {
    const t = this.t, lang = this.lang, month = this._month, today = dayOf(this.now), next = monthOf(month + 32), empty = calendarOf(month).weekday;
    const reachable = monthOf(this._at) === month ? this._at : Math.min(today, next - 1);
    return html`<div class="cal">
      <div class="month"><button class="round" aria-label=${t("cam.cal.prev")} @click=${() => this.show(monthOf(month - 1))}>${icon("back", 18)}</button>
        <b aria-live="polite">${dayWords(month, lang, { month: "long", year: "numeric" })}</b>
        <button class="round" aria-label=${t("cam.cal.next")} ?disabled=${next > today} @click=${() => this.show(next)}>${icon("next", 18)}</button></div>
      <div class="days">${Array.from({ length: 7 }, (_, i) => html`<small aria-hidden="true">${dayWords(4 + i, lang, { weekday: "short" }).replace(".", "")}</small>`)}${Array.from({ length: empty }, () => html`<span></span>`)}
        ${Array.from({ length: next - month }, (_, i) => {
          const day = month + i, n = this._dots.get(day) ?? 0, inside = day >= this._first && day <= this._last, said = dayWords(day, lang, { weekday: "long", day: "numeric", month: "long" });
          return html`<button class="day ${inside ? "inside" : ""} ${day === this._first ? "first" : ""} ${day === this._last ? "last" : ""}" data-day=${day} ?disabled=${day > today} tabindex=${day === reachable ? 0 : -1} aria-pressed=${inside}
            aria-label=${n ? t("cam.cal.day", said, t(n === 1 ? "cam.count.1" : "cam.count.n", n)) : said} @click=${() => this.tap(day)} @keydown=${(e: KeyboardEvent) => this.keys(e, day)}><i class="num">${i + 1}</i>${n ? html`<u></u>` : nothing}</button>`;
        })}</div>
      <p class="note"><u></u>${t("cam.cal.hint")}</p></div>`;
  }
  render() {
    const t = this.t;
    return html`<div class="chips" role="group" aria-label=${t("cam.span.title")}>${READY.map(([kind, key]) => html`<button class="chip" aria-pressed=${this._kind === kind} @click=${() => this.choose(kind)}>${t(key)}${this._recent ? html`<span class="n num">${this.count(kind)}</span>` : nothing}</button>`)}
      <button class="chip" aria-pressed=${this._kind === "calendar"} @click=${() => this.choose("calendar")}>${icon("calendar", 18)}${t("cam.span.calendar")}</button></div>
      ${this._kind === "calendar" ? this.calendar() : nothing}`;
  }
  static styles = [style, css`
    :host { display: grid; gap: 14px; min-width: 0; }
    .chip { min-height: 44px; border-radius: 22px; } .n { font-size: 12px; opacity: .7; }
    /* it reaches to the edges, so that a day is big enough for a finger also on a small phone */
    .cal { display: grid; gap: 8px; margin: 0 -14px; padding: 8px 0 14px; border-radius: 20px; background: var(--card); animation: open .4s var(--out); } @keyframes open { from { opacity: 0; transform: translateY(8px); } }
    .month { display: flex; align-items: center; gap: 8px; padding: 0 8px; } .month b { flex: 1; text-align: center; font-weight: 500; } .month .round { width: 44px; height: 44px; background: none; }
    .days { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); row-gap: 2px; } .days small { text-align: center; font-size: 12px; color: var(--dim); }
    .day { position: relative; height: 46px; text-align: center; }
    .day::before { content: ""; position: absolute; inset: 3px 0; } .day.inside::before { background: rgba(242, 239, 233, .13); } .day.first::before { left: 50%; } .day.last::before { right: 50%; } .day.first.last::before { background: none; }
    .day i { position: relative; display: grid; place-items: center; width: 40px; height: 40px; margin: 0 auto; border-radius: 50%; font-style: normal; transition: background-color .24s var(--out), color .24s; }
    .day.first i, .day.last i { background: var(--text); color: var(--ink); font-weight: 500; }
    u { width: 5px; height: 5px; border-radius: 50%; background: var(--amber); } .day u { position: absolute; left: 50%; bottom: 6px; margin-left: -2.5px; } .day.first u, .day.last u { background: #a85f08; }
    .day:disabled { opacity: .28; cursor: default; } .day:focus-visible { outline: none; } .day:focus-visible i { outline: 2px solid var(--text); outline-offset: 1px; }
    .note { padding: 0 14px; } .note u { display: inline-block; margin-right: 7px; vertical-align: 2px; }
    @media (hover: hover) and (pointer: fine) { .day:not(:disabled, .first, .last):hover i { background: rgba(242, 239, 233, .1); } }
  `];
}
if (!customElements.get("tars-span")) customElements.define("tars-span", TarsSpan);
declare global { interface HTMLElementTagNameMap { "tars-span": TarsSpan } }
