// <tars-stretch>: a stretch of time in the past, without fields of the browser. Three questions below each other: which day,
// from when (turned like the wheels of an alarm clock, or tapped on a report of that day), and how long. Days and hours are
// those of the home, and what is still to come can't be chosen.
//   <tars-stretch .start=${ms} .marks=${(since, until) => Promise<Mark[]>} .now=${ms} .t=${t} .lang=${lang} @change=${(e) => e.detail}>
// `change` says {since, until} in milliseconds since 1970, also once at the start.
import { LitElement, css, html, nothing, type PropertyValues } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { dayOf, dayWords, hm, hourOf, instantOf } from "../core/clock";
import type { Lang } from "../core/model";
import type { Say } from "../core/texts";
import { haptic } from "./motion";
import { style } from "./style";

export interface Mark { at: number; place: string }
export interface Stretch { since: number; until: number }
const LENGTHS = [5, 10, 30, 60], DAYS = 31, ROW = 44;

/** The latest minute of a day at which a stretch may begin: at least a minute of it has to be over. */
export function latestMinute(day: number, now: number): number {
  const at = now - 120_000;
  if (day !== dayOf(at)) return day < dayOf(at) ? 1439 : -1;
  const [h, m] = hourOf(at);
  return h * 60 + m;
}
export function stretchBounds(day: number, minute: number, long: number, now: number): Stretch {
  const since = instantOf(day, minute);
  return { since, until: Math.max(since, Math.min(since + long * 60_000, Math.floor(now / 60_000 - 1) * 60_000)) };
}
/** The minute to begin with for a report: always a few seconds before it. */
export function minuteOf(at: number): number {
  const [h, m] = hourOf(at - 10_000);
  return dayOf(at - 10_000) === dayOf(at) ? h * 60 + m : 0;
}

export class TarsStretch extends LitElement {
  static properties = { start: { attribute: false }, marks: { attribute: false }, now: { attribute: false }, t: { attribute: false }, lang: {}, _day: { state: true }, _minute: { state: true }, _long: { state: true }, _marks: { state: true } };
  /** the suggested beginning */
  start = 0;
  marks?: (since: number, until: number) => Promise<Mark[]>;
  now = Date.now();
  t!: Say;
  lang: Lang = "en";
  private _day = 0;
  private _minute = 0;
  private _long = 10;
  /** the reports of a day, once they are there */
  private _marks: { day: number; list: Mark[] } = { day: 0, list: [] };

  protected willUpdate(changed: PropertyValues) {
    if (!changed.has("start") && this._day) return;
    const at = this.start || this.now - 660_000, [h, m] = hourOf(at);
    this._day = dayOf(at); this._minute = h * 60 + m;
  }
  protected updated(changed: PropertyValues) {
    const day = changed.has("_day" as never), minute = changed.has("_minute" as never);
    if (day) { void this.fetch(); this.centre(); }
    if (day || minute) this.place();
    if (day || minute || changed.has("_long" as never)) this.dispatchEvent(new CustomEvent<Stretch>("change", { detail: stretchBounds(this._day, this._minute, this._long, this.now) }));
  }
  private async fetch() {
    const day = this._day;
    const list = await (this.marks?.(instantOf(day), instantOf(day + 1)) ?? Promise.resolve([])).catch(() => [] as Mark[]);
    if (day === this._day) this._marks = { day, list };
  }
  /** The chosen day into sight, without moving anything but its row. */
  private centre() {
    const row = this.renderRoot.querySelector<HTMLElement>(".dates"), on = row?.querySelector<HTMLElement>('[aria-checked="true"]');
    if (row && on) row.scrollLeft = on.offsetLeft - row.offsetLeft - (row.clientWidth - on.offsetWidth) / 2;
  }
  private set(minute: number) { this._minute = Math.max(0, Math.min(latestMinute(this._day, this.now), minute)); }
  private pick(day: number) { haptic(this, "selection"); this._day = day; this.set(this._minute); }
  private dayKeys(e: KeyboardEvent, day: number) {
    const today = dayOf(this.now), to = { ArrowRight: day - 1, ArrowDown: day - 1, ArrowLeft: day + 1, ArrowUp: day + 1, Home: today, End: today - DAYS + 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    const next = Math.max(today - DAYS + 1, Math.min(today, to));
    this.pick(next);
    void this.updateComplete.then(() => this.renderRoot.querySelector<HTMLElement>('.dates [aria-checked="true"]')?.focus());
  }

  // the turning is done by the browser (scroll snapping), here it is only read
  private place() {
    for (const wheel of this.renderRoot.querySelectorAll<HTMLElement>(".wheel")) {
      const want = wheel.dataset.part === "h" ? Math.floor(this._minute / 60) : this._minute % 60;
      if (Math.round(wheel.scrollTop / ROW) !== want) wheel.scrollTop = want * ROW;
    }
  }
  private turned(e: Event, hours: boolean) {
    const n = Math.round((e.currentTarget as HTMLElement).scrollTop / ROW), before = this._minute;
    this.set(hours ? n * 60 + (before % 60) : Math.floor(before / 60) * 60 + n);
    if (this._minute !== before) haptic(this, "selection");
  }
  private wheel(hours: boolean) {
    const latest = Math.max(0, latestMinute(this._day, this.now)), hour = Math.floor(this._minute / 60), value = hours ? hour : this._minute % 60;
    const max = hours ? Math.floor(latest / 60) : hour === Math.floor(latest / 60) ? latest % 60 : 59, two = (n: number) => String(n).padStart(2, "0");
    const to = (n: number) => { if (n >= 0 && n <= max) this.set(hours ? n * 60 + (this._minute % 60) : hour * 60 + n); };
    const keys = (e: KeyboardEvent) => {
      const step = { ArrowUp: -1, ArrowDown: 1, PageUp: -5, PageDown: 5, Home: -value, End: max - value }[e.key];
      if (step === undefined) return;
      e.preventDefault();
      to(Math.max(0, Math.min(max, value + step)));
    };
    return html`<div class="wheel" data-part=${hours ? "h" : "m"} role="spinbutton" tabindex="0" aria-label=${this.t(hours ? "cam.stretch.hour" : "cam.stretch.minute")} aria-valuemin="0" aria-valuemax=${max} aria-valuenow=${value} aria-valuetext=${two(value)}
      @scroll=${(e: Event) => this.turned(e, hours)} @keydown=${keys}>${Array.from({ length: max + 1 }, (_, n) => html`<span class=${n === value ? "on" : ""} @click=${() => to(n)}>${two(n)}</span>`)}</div>`;
  }
  render() {
    const t = this.t, lang = this.lang, today = dayOf(this.now), { since, until } = stretchBounds(this._day, this._minute, this._long, this.now);
    const days = Array.from({ length: DAYS }, (_, i) => today - i), marks = this._marks.day === this._day ? this._marks.list : [];
    if (!days.includes(this._day)) days.push(this._day);
    const name = (day: number, how: Intl.DateTimeFormatOptions) => (day === today ? t("cam.today") : day === today - 1 ? t("cam.yesterday") : dayWords(day, lang, how));
    return html`
      <div class="q"><h4 id="day">${t("cam.stretch.day")}</h4><div class="row dates" role="radiogroup" aria-labelledby="day" data-slide>${repeat(days, (d) => d, (day) => html`<button class="date" role="radio" aria-checked=${day === this._day} tabindex=${day === this._day ? 0 : -1} aria-label=${dayWords(day, lang, { weekday: "long", day: "numeric", month: "long" })} @click=${() => this.pick(day)} @keydown=${(e: KeyboardEvent) => this.dayKeys(e, day)}>
        <b>${name(day, { weekday: "short" }).replace(".", "")}</b><small class="num">${dayWords(day, lang, { day: "numeric", month: "numeric" })}</small></button>`)}</div></div>
      <div class="q"><h4>${t("cam.stretch.from")}</h4>
        <div class="clock" data-slide>${this.wheel(true)}<i aria-hidden="true">:</i>${this.wheel(false)}</div>
        ${marks.length ? html`<p class="note">${t("cam.stretch.marks")}</p><div class="row marks" data-slide>${marks.map((m) => html`<button class="chip" aria-pressed=${minuteOf(m.at) === this._minute} @click=${() => { haptic(this, "selection"); this.set(minuteOf(m.at)); }}><span class="num">${hm(m.at, lang)}</span>${m.place}</button>`)}</div>` : nothing}</div>
      <div class="q"><h4 id="long">${t("cam.stretch.long")}</h4><div class="lengths" role="radiogroup" aria-labelledby="long">${LENGTHS.map((n) => html`<button class="chip" role="radio" aria-checked=${this._long === n} @click=${() => { haptic(this, "selection"); this._long = n; }}>${n < 60 ? t("cam.stretch.minutes", n) : t("cam.stretch.hours", n / 60)}</button>`)}</div></div>
      <p class="said num" aria-live="polite">${t("cam.stretch.sentence", name(this._day, { weekday: "long", day: "numeric", month: "long" }), hm(since, lang), hm(until, lang))}</p>`;
  }
  static styles = [style, css`
    :host { display: grid; gap: 20px; min-width: 0; }
    .q { display: grid; gap: 10px; min-width: 0; } h4 { margin: 0; font-size: 14.5px; font-weight: 500; }
    .row { display: grid; grid-auto-flow: column; grid-auto-columns: max-content; gap: 8px; margin: 0 -20px; padding: 3px 20px; overflow-x: auto; overscroll-behavior-x: contain; scroll-snap-type: x proximity; scroll-padding: 0 20px; scrollbar-width: none; } .row::-webkit-scrollbar { display: none; } .row > * { scroll-snap-align: start; }
    .dates { grid-auto-columns: 74px; }
    .date { display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 10px 2px 9px; border-radius: 16px; background: var(--card); box-shadow: var(--edge); transition: transform .5s var(--spring), background-color .24s var(--out), color .24s; }
    .date b { font-weight: 500; font-size: 13.5px; line-height: 1.2; white-space: nowrap; } .date small { font-size: 12px; opacity: .72; } .date[aria-checked="true"] { background: var(--text); color: var(--ink); } .date:active { transform: scale(.96); transition-duration: .12s; }
    /* three rows high, the middle one counts */
    .clock { position: relative; display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; height: 132px; border-radius: 20px; background: var(--card); overflow: hidden; }
    .clock::before { content: ""; position: absolute; left: 8px; right: 8px; top: 44px; height: 44px; border-radius: 14px; background: rgba(242, 239, 233, .1); pointer-events: none; }
    .clock i { position: relative; font-style: normal; font-size: 26px; margin-top: -4px; }
    .wheel { position: relative; height: 132px; padding: 44px 0; overflow-y: auto; scroll-snap-type: y mandatory; overscroll-behavior: contain; scrollbar-width: none; cursor: pointer; touch-action: pan-y; mask: linear-gradient(transparent, #000 38%, #000 62%, transparent); } .wheel::-webkit-scrollbar { display: none; }
    .wheel span { display: grid; align-items: center; height: 44px; scroll-snap-align: center; font-size: 22px; color: var(--dim); font-variant-numeric: tabular-nums; user-select: none; -webkit-user-select: none; } .wheel span.on { font-size: 28px; color: var(--text); }
    .wheel[data-part="h"] span { justify-content: end; padding-right: 22px; } .wheel[data-part="m"] span { justify-content: start; padding-left: 22px; }
    .wheel:focus-visible { outline: 2px solid var(--text); outline-offset: -4px; border-radius: 20px; }
    .chip { min-height: 44px; border-radius: 22px; } .lengths { display: flex; flex-wrap: wrap; gap: 8px; }
    .said { color: var(--dim); font-size: 15.5px; }
  `];
}
if (!customElements.get("tars-stretch")) customElements.define("tars-stretch", TarsStretch);
declare global { interface HTMLElementTagNameMap { "tars-stretch": TarsStretch } }
