// <tars-wake>: when light wakes somebody, for each of the next fourteen days. One tap on a day, one on the time. What is
// changed here counts for that day only, the plan of the week stays as it is.
import { LitElement, css, html, nothing, svg } from "lit";
import { calendarOf, dayOf, dayWords } from "../core/clock";
import { roomNamed, type WakeDay } from "../core/home";
import { clock, wakeSpan } from "../core/model";
import { icon } from "../ui/icons";
import { motion } from "../ui/motion";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";
import { drag } from "./drag";

/** in minutes of the day: the earliest and the latest, unless somebody usually gets up at another time of the day */
const FIRST = 240, LAST = 720, START = 180, END = 1435, STEP = 15;
const numberOfDay = (date: string) => Date.parse(date) / 86400_000;

/** A button that goes on for as long as it is held. */
export function held(act: () => void) {
  return (e: PointerEvent) => {
    if (e.button) return;
    act();
    let wait = window.setTimeout(function again() { act(); wait = window.setTimeout(again, 110); }, 420);
    const end = () => { clearTimeout(wait); removeEventListener("pointerup", end); removeEventListener("pointercancel", end); };
    addEventListener("pointerup", end); addEventListener("pointercancel", end);
  };
}

const HOUSE = svg`<svg class="land" viewBox="0 0 400 170" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
  <path d="M0 132C70 104 128 116 190 122S330 92 400 112v58H0z" fill="#2c2230"/>
  <g class="pines" fill="#221a27"><path d="M52 124l9-26 9 26zM66 126l7-20 7 20zM330 108l8-24 8 24zM346 108l6-18 6 18z"/></g>
  <path d="M0 148c90-22 170-16 236-10s120-4 164-12v44H0z" fill="#1c1620"/>
  <g transform="translate(176 92)"><path d="M0 24 26 2l26 22v28H0z" fill="#100c12"/><path d="M36 4h6v10l-6-5z" fill="#100c12"/><rect class="window" x="18" y="24" width="16" height="15" rx="1.5"/><path d="M26 24v15M18 31.5h16" stroke="#100c12" stroke-width="1.4"/></g></svg>`;
const STARS = [[8, 16, 2], [19, 34, 1.4], [31, 12, 1.6], [44, 26, 1.2], [57, 10, 1.8], [69, 30, 1.4], [90, 38, 1.7], [95, 12, 1.2], [26, 52, 1.1], [63, 48, 1.1]];

export class TarsWake extends LitElement {
  static properties = { ctx: { attribute: false }, _day: { state: true }, _to: { state: true } };
  ctx!: Ctx;
  private _day?: string;
  /** what was chosen and is not confirmed yet, by day */
  private _to: Record<string, number | null> = {};
  private timer?: number;

  willUpdate() {
    for (const d of this.days) if (d.date in this._to && this._to[d.date] === d.at && this.timer === undefined) { const { [d.date]: _, ...rest } = this._to; this._to = rest; }
  }
  disconnectedCallback() { super.disconnectedCallback(); if (this.timer !== undefined) this.send(); }
  private get days(): WakeDay[] { return this.ctx.home.wake?.days ?? []; }
  private get day(): WakeDay | undefined { return this.days.find((d) => d.date === this._day) ?? this.days[0]; }
  private at(d: WakeDay) { return d.date in this._to ? this._to[d.date] : d.at; }
  /** What somebody gets who wants to be woken on a day without it: the time of the other days. */
  private idea(d: WakeDay) { return d.usual ?? this.days.find((x) => x.usual !== null)?.usual ?? 420; }

  /** How early and how late light may wake somebody here. */
  private get span(): [number, number] {
    const times = this.days.flatMap((d) => [d.at, d.usual]).filter((x) => x !== null);
    return [Math.max(START, Math.min(FIRST, ...times.map((x) => x - 60))), Math.min(END, Math.max(LAST, ...times.map((x) => x + 180)))];
  }
  private put(d: WakeDay, at: number | null, soon = true) {
    const [first, last] = this.span;
    this._to = { ...this._to, [d.date]: at === null ? null : Math.min(last, Math.max(first, at)) };
    clearTimeout(this.timer);
    this.timer = window.setTimeout(() => this.send(), soon ? 450 : 0);
  }
  private send() {
    clearTimeout(this.timer); this.timer = undefined;
    for (const [date, at] of Object.entries(this._to)) {
      const d = this.days.find((x) => x.date === date);
      if (!d || d.at === at) continue;
      this.ctx.ask({ type: "tars/home/wake", date, at: at === d.usual ? "usual" : at }).catch(() => { const { [date]: _, ...rest } = this._to; this._to = rest; this.ctx.told(this.ctx.t("home.failed")); });
    }
  }
  private pull(e: PointerEvent, d: WakeDay) {
    const [first, last] = this.span, set = (_: number, x: number) => this.put(d, Math.round((first + x * (last - first)) / 5) * 5);
    if (this.at(d) !== null) drag(e, { move: set, end: set }, 4);
  }
  private keys(e: KeyboardEvent, d: WakeDay) {
    const at = this.at(d), by = { ArrowLeft: -5, ArrowDown: -5, ArrowRight: 5, ArrowUp: 5, PageDown: -60, PageUp: 60 }[e.key];
    if (at === null || by === undefined) return;
    e.preventDefault();
    this.put(d, at + by);
  }
  private named(date: string) {
    const { t, lang, now } = this.ctx, day = numberOfDay(date), away = day - dayOf(now), week = dayWords(day, lang, { weekday: "long" });
    return away === 0 ? t("wake.today", week) : away === 1 ? t("wake.tomorrow", week) : dayWords(day, lang, { weekday: "long", day: "numeric", month: "long" });
  }
  private cell(d: WakeDay, chosen: boolean) {
    const { t, lang } = this.ctx, at = this.at(d), day = numberOfDay(d.date), other = at !== d.usual;
    return html`<button class="d ${at === null ? "" : "on"}" role="radio" aria-checked=${chosen} aria-label=${[dayWords(day, lang, { weekday: "long", day: "numeric", month: "long" }), at === null ? t("wake.mode.off") : clock(at), other ? t("wake.changed") : ""].filter(Boolean).join(", ")} @click=${() => (this._day = d.date)}>
      <small>${dayWords(day, lang, { weekday: "short" }).replace(".", "")}</small><b class="num">${calendarOf(day).date}</b><span class="num">${at === null ? icon("night", 15) : clock(at)}</span>${other ? html`<i></i>` : nothing}</button>`;
  }
  render() {
    const { t, home } = this.ctx, d = this.day;
    if (!home.wake || !d) return nothing;
    const at = this.at(d), [first, last] = this.span, on = at !== null, k = on ? Math.min(1, Math.max(0, (at - first) / (last - first))) : 0, other = at !== d.usual;
    return html`<section class="card main ${on ? "on" : ""}" style="--k:${k.toFixed(3)};--x:${(8 + k * 84).toFixed(1)}%;--y:${(70 - Math.sin(k * Math.PI * 0.62) * 56).toFixed(1)}%">
        <div class="sky" role="slider" tabindex=${on ? 0 : -1} data-slide aria-label=${t("wake.time")} aria-valuemin=${first} aria-valuemax=${last} aria-valuenow=${at ?? first} aria-valuetext=${on ? clock(at) : t("wake.mode.off")} aria-disabled=${!on} @pointerdown=${(e: PointerEvent) => this.pull(e, d)} @keydown=${(e: KeyboardEvent) => this.keys(e, d)}>
          <div class="stars">${STARS.map(([x, y, r], i) => html`<i style="left:${x}%;top:${y}%;width:${r}px;height:${r}px;animation-delay:${-i * 0.7}s"></i>`)}</div><div class="moon"></div><div class="sun"><i></i></div>${HOUSE}</div>
        <div class="say"><h2>${this.named(d.date)}</h2>
          <div class="time">${on ? html`<button class="round" aria-label=${t("wake.earlier")} ?disabled=${at <= first} @pointerdown=${held(() => this.put(d, this.at(this.day!)! - STEP))} @keydown=${(e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); this.put(d, at - STEP); } }}>${icon("minus")}</button><b class="huge num" aria-live="polite">${clock(at)}</b>
            <button class="round" aria-label=${t("wake.later")} ?disabled=${at >= last} @pointerdown=${held(() => this.put(d, this.at(this.day!)! + STEP))} @keydown=${(e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); this.put(d, at + STEP); } }}>${icon("plus")}</button>` : html`<b class="huge quiet">${t("wake.mode.off")}</b>`}</div>
          <p class="note num">${on ? t("wake.begins", clock(wakeSpan(at, home.wake.before).begins)) : t("wake.dark")}</p></div>
        <div class="seg" role="radiogroup" aria-label=${t("wake.mode")}><button role="radio" aria-checked=${on} @click=${() => { if (!on) this.put(d, this.idea(d), false); }}>${t("wake.mode.on")}</button><button role="radio" aria-checked=${!on} @click=${() => this.put(d, null, false)}>${t("wake.mode.off")}</button></div>
        <div class="back ${other ? "shown" : ""}"><div><button class="chip" tabindex=${other ? 0 : -1} ?inert=${!other} @click=${() => this.put(d, d.usual, false)}>${icon("undo", 16)}${d.usual === null ? t("wake.usual.off") : t("wake.usual", clock(d.usual))}</button></div></div></section>
      <section><h3 class="lab">${t("wake.days")}</h3><div class="days" role="radiogroup" aria-label=${t("wake.days")}>${this.days.map((x) => this.cell(x, x.date === d.date))}</div></section>
      ${this.ctx.settings ? html`<button class="r" @click=${() => this.ctx.settings!("ask:wake")}><span class="disc">${icon("cog")}</span><span class="t"><b>${t("wake.regular")}</b><small>${roomNamed(home, home.wake.room)}</small></span>${icon("chevron", 18)}</button>` : nothing}`;
  }
  static styles = [style, motion, css`
    :host { display: grid; gap: 22px; align-content: start; } :host > * { animation: come .5s var(--out) backwards; } :host > :nth-child(2) { animation-delay: 60ms; } :host > :nth-child(3) { animation-delay: 110ms; }
    .main { padding: 0 0 14px; overflow: hidden; }
    .sky { position: relative; height: 168px; overflow: hidden; touch-action: pan-y; background: #15131f; isolation: isolate; } .on .sky { cursor: ew-resize; } .sky:focus-visible { outline-offset: -3px; border-radius: 22px 22px 0 0; }
    .sky::before { content: ""; position: absolute; z-index: -1; inset: 0; opacity: 0; transition: opacity 1s var(--out); background: linear-gradient(#35304f, #7a4a5c 42%, #e08a52 78%, #ffc183); } .on .sky::before { opacity: calc(.62 + var(--k) * .38); }
    .stars, .moon { transition: opacity 1s, translate 1.1s var(--out); } .on .stars { opacity: calc(.4 - var(--k)); } .stars i { position: absolute; border-radius: 50%; background: #fff; opacity: .75; animation: twinkle 4.6s ease-in-out infinite alternate; } @keyframes twinkle { from { opacity: .2; } to { opacity: .85; } }
    .moon { position: absolute; left: 76%; top: 20%; width: 34px; height: 34px; border-radius: 50%; box-shadow: inset -9px -4px 0 0 #f4e6c8; rotate: -18deg; } .on .moon { opacity: 0; translate: 20px 60px; }
    .sun { position: absolute; left: var(--x); top: var(--y); width: 0; height: 0; transition: left .55s var(--out), top .55s var(--out), opacity .7s; } .main:not(.on) .sun { top: 105%; opacity: 0; } .sun::before { content: ""; position: absolute; inset: -150px; background: radial-gradient(closest-side, rgba(255, 205, 140, .62), rgba(255, 170, 96, .2) 42%, transparent); animation: breathe 6s ease-in-out infinite alternate; } @keyframes breathe { from { scale: .94; opacity: .8; } to { scale: 1.06; opacity: 1; } }
    .sun i { position: absolute; inset: -19px; border-radius: 50%; background: radial-gradient(circle at 40% 36%, #fff3d6, #ffd18a 62%, #ffb865); box-shadow: 0 0 26px rgba(255, 196, 120, .8); transition: scale .4s var(--spring); } .sky:active .sun i { scale: 1.18; }
    .land { position: absolute; inset: auto 0 0; width: 100%; height: 100%; pointer-events: none; } .window { fill: #2a2530; transition: fill 1s; } .on .window { fill: #ffd08a; filter: drop-shadow(0 0 7px #ffb45e); }
    .say { display: grid; gap: 2px; justify-items: center; text-align: center; padding: 14px 16px 14px; } h2 { font-weight: 500; }
    .time { display: flex; align-items: center; justify-content: center; gap: 18px; min-height: 66px; } .huge { font-size: 54px; font-weight: 390; letter-spacing: -.05em; line-height: 1.1; min-width: 2.6em; } .huge.quiet { font-size: 34px; letter-spacing: -.04em; } .time .round { width: 50px; height: 50px; user-select: none; -webkit-user-select: none; touch-action: none; }
    .seg { margin: 0 14px; } .back { display: grid; grid-template-rows: 0fr; opacity: 0; transition: grid-template-rows .4s var(--out), opacity .3s; } .back > div { overflow: hidden; display: grid; justify-items: center; } .back.shown { grid-template-rows: 1fr; opacity: 1; } .back .chip { margin-top: 12px; }
    .days { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 6px; }
    .d { position: relative; isolation: isolate; overflow: hidden; display: grid; justify-items: center; align-content: center; gap: 1px; min-height: 82px; padding: 8px 0; border-radius: 16px; background: var(--card); box-shadow: var(--edge); text-align: center; transition: transform .5s var(--spring), box-shadow .24s; } .d:active { transform: scale(.94); transition-duration: .12s; }
    .d::before { content: ""; position: absolute; z-index: -1; inset: 0; opacity: 0; transition: opacity .6s; background: radial-gradient(120% 90% at 50% 118%, rgba(255, 166, 84, .62), rgba(255, 166, 84, .14) 62%, transparent 86%); } .d.on::before { opacity: 1; }
    .d small { font-size: 12px; color: var(--dim); } .d b { font-size: 17px; font-weight: 450; line-height: 1.25; } .d span { display: grid; place-items: center; height: 20px; font-size: 12.5px; letter-spacing: -.02em; color: var(--dim); } .d.on span { color: #ffd9b3; }
    .d i { position: absolute; right: 7px; top: 7px; width: 7px; height: 7px; border-radius: 50%; background: var(--warm); } .d[aria-checked="true"] { box-shadow: inset 0 0 0 2px var(--text); }
    @media (max-width: 350px) { .days { gap: 4px; } .d span { font-size: 11.5px; } }
  `];
}
if (!customElements.get("tars-wake")) customElements.define("tars-wake", TarsWake);
declare global { interface HTMLElementTagNameMap { "tars-wake": TarsWake } }
