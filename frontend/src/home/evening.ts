// The light of the evening, today: a row on the overview, and <tars-evening>, where it stays on for longer or off for once.
// The string of lights is the time itself: what shines on it is when the lamps shine.
import { LitElement, css, html, nothing } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { dayOf, hm } from "../core/clock";
import { deviceOf, roomNamed, type EveningTime } from "../core/home";
import { icon } from "../ui/icons";
import { motion } from "../ui/motion";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";
import { drag } from "./drag";
import { held } from "./wake";

const MIN = 60_000, STEP = 15 * MIN, HOUR = 60 * MIN;
/** The row is there from the early afternoon on. */
const NEAR = 5 * HOUR;
const ms = (iso: string) => Date.parse(iso);

const running = (ctx: Ctx, e: EveningTime) => ms(e.from) <= ctx.now.getTime();
/** When the last of these lamps goes off, null if none of them comes on. */
const last = (lamps: Record<string, string | null>) => Object.values(lamps).reduce<string | null>((a, b) => (b && (!a || ms(b) > ms(a)) ? b : a), null);

/** The same point in time, however it is written. */
const same = (a: string | null | undefined, b: string | null | undefined) => a === b || (!!a && !!b && ms(a) === ms(b));
const isOn = (ctx: Ctx, id: string) => { const d = deviceOf(ctx.home, id); return !!d && ctx.states[d.entities.main]?.state === "on"; };

/** What comes next of it, as long as it is worth a place on the overview. */
export function eveningRow(ctx: Ctx) {
  const { t, lang, home, now } = ctx, e = home.evening?.find((x) => x.is === "evening" && Object.keys(x.lamps).length);
  if (!e || home.away || ms(e.from) - now.getTime() > NEAR) return nothing;
  // some may be there to stay, they have no end that could be named
  const ids = Object.keys(e.lamps), timed = last(Object.fromEntries(Object.entries(e.lamps).filter(([id]) => !e.stays?.includes(id)))), end = timed ?? last(e.lamps), on = running(ctx, e), longer = timed !== null && ms(timed) > ms(e.to);
  const count = ids.filter((id) => (on ? isOn(ctx, id) : e.lamps[id])).length;
  const title = end === null ? t("eve.off") : !on ? t("eve.soon", hm(e.from, lang)) : timed ? t("eve.on", hm(timed, lang)) : t("eve.on.open");
  const sub = end === null ? t("eve.off.sub") : longer ? t("eve.longer.sub", hm(e.to, lang)) : on ? (count === 0 ? t("eve.lamps.none") : count === 1 ? t("eve.lamp.on") : t("eve.lamps.on", count)) : count === 1 ? t("eve.lamp", hm(end, lang)) : t("eve.lamps", count, hm(end, lang));
  const set = (to: string | null | "usual") => ctx.ask({ type: "tars/home/evening", is: e.is, lamps: ids, to });
  const was = e.lamps, back = () => Promise.all(Object.entries(was).map(([id, to]) => ctx.ask({ type: "tars/home/evening", is: e.is, lamps: [id], to })));
  return html`<div class="r eve ${end ? "on" : ""}"><button class="open" @click=${() => ctx.today("evening")}><span class="disc ${end ? "on" : ""}">${icon("garland")}</span><span class="t">${keyed(title, html`<b class="swap num">${title}</b>`)}<small class="num">${sub}</small></span></button>
    <button class="swb" role="switch" aria-checked=${end !== null} aria-label=${t("eve.title")} @click=${() => void set(end ? null : "usual").then(() => (end ? ctx.told(t("eve.off"), back) : undefined), () => ctx.told(t("home.failed")))}><i class="sw"></i></button></div>`;
}
export const eveningStyle = css`
  .eve { background: var(--card); box-shadow: var(--edge); border-radius: 22px; min-height: 68px; padding-right: 8px; } .eve .open { flex: 1; display: flex; align-items: center; gap: 12px; align-self: stretch; } .eve .swap { display: inline-block; animation: focus .45s var(--out); }
  .eve .swb { display: grid; place-items: center; width: 60px; height: 52px; border-radius: 18px; flex: none; } .eve .swb .sw { display: block; }
`;

const BULBS = ["#ffd08a", "#ffb877", "#ffe0b0", "#ffc27d"], SPANS = 4;

export class TarsEvening extends LitElement {
  static properties = { ctx: { attribute: false }, _own: { state: true }, _open: { state: true } };
  ctx!: Ctx;
  /** what was chosen and is not confirmed yet, by "evening lamp" */
  private _own: Record<string, string | null> = {};
  /** the lamp whose time is open */
  private _open = "";
  private timer?: number;

  willUpdate() {
    if (this.timer !== undefined) return;
    const left = Object.entries(this._own).filter(([key, to]) => { const [is, id] = key.split(" "); return !same(this.times.find((e) => e.is === is)?.lamps[id], to); });
    if (left.length !== Object.keys(this._own).length) this._own = Object.fromEntries(left);
  }
  disconnectedCallback() { super.disconnectedCallback(); if (this.timer !== undefined) this.send(); }
  private get times(): EveningTime[] { return this.ctx.home.evening ?? []; }
  private to(e: EveningTime, id: string) { const key = `${e.is} ${id}`; return key in this._own ? this._own[key] : e.lamps[id]; }
  private all(e: EveningTime) { return Object.fromEntries(Object.keys(e.lamps).map((id) => [id, this.to(e, id)])); }

  private put(e: EveningTime, ids: string[], to: string | null, soon = true) {
    this._own = { ...this._own, ...Object.fromEntries(ids.map((id) => [`${e.is} ${id}`, to])) };
    clearTimeout(this.timer);
    this.timer = window.setTimeout(() => this.send(), soon ? 450 : 0);
  }
  private send() {
    clearTimeout(this.timer); this.timer = undefined;
    for (const e of this.times) {
      const changed = Object.keys(e.lamps).filter((id) => !same(this.to(e, id), e.lamps[id]));
      for (const [to, ids] of Map.groupBy(changed, (id) => this.to(e, id))) this.ctx.ask({ type: "tars/home/evening", is: e.is, lamps: ids, to: same(to, e.to) ? "usual" : to }).catch(() => { this._own = {}; this.ctx.told(this.ctx.t("home.failed")); });
    }
  }
  /** Never earlier than usual, and never too late. */
  private within(e: EveningTime, to: number) { return new Date(Math.min(ms(e.most), Math.max(ms(e.to), to))).toISOString(); }
  private later(e: EveningTime, ids: string[], by: number) {
    const now = last(Object.fromEntries(ids.map((id) => [id, this.to(e, id)]))) ?? e.to;
    this.put(e, ids, this.within(e, ms(now) + by));
  }

  // ---- the string of lights

  private garland(evening: EveningTime, morning?: EveningTime) {
    const { lang, now, t } = this.ctx, start = ms(evening.from) - 70 * MIN, over = Math.max(morning ? ms(morning.to) + 50 * MIN : 0, ms(evening.most) + 30 * MIN), at = (x: number) => ((x - start) / (over - start)) * 100;
    const ends = last(this.all(evening)), mornings = morning ? last(this.all(morning)) : null, first = ms(evening.from);
    const count = 34, hang = (k: number) => { const u = (k * SPANS) % 1; return 26 + 38 * (1 - (2 * u - 1) ** 2); };
    const lit = (x: number) => (ends !== null && x >= first && x < ms(ends)) || (morning && mornings !== null && x >= ms(morning.from) && x < ms(mornings));
    const wire = Array.from({ length: 101 }, (_, i) => `${i ? "L" : "M"}${i} ${hang(Math.min(0.9999, i / 100)).toFixed(1)}`).join("");
    const mark = (x: number, text: string, kind = "") => html`<span class="num ${kind} ${at(x) > 92 ? "right" : at(x) < 8 ? "left" : ""}" style="left:${at(x).toFixed(2)}%">${text}</span>`;
    const pull = (e: PointerEvent) => { if (ends === null) return; const set = (_: number, x: number) => { const to = Math.round((start + x * (over - start)) / STEP) * STEP, lamps = Object.keys(evening.lamps).filter((id) => this.to(evening, id)); this.put(evening, lamps, this.within(evening, to)); }; drag(e, { move: set, end: set }, 4); };
    return html`<div class="night" role="slider" tabindex=${ends ? 0 : -1} data-slide aria-label=${t("eve.end")} aria-valuemin="0" aria-valuemax=${(ms(evening.most) - ms(evening.to)) / MIN} aria-valuenow=${ends ? (ms(ends) - ms(evening.to)) / MIN : 0} aria-valuetext=${ends ? hm(ends, lang) : t("eve.none")} @pointerdown=${pull}
        @keydown=${(e: KeyboardEvent) => { const by = { ArrowRight: STEP, ArrowUp: STEP, ArrowLeft: -STEP, ArrowDown: -STEP }[e.key]; if (by && ends) { e.preventDefault(); this.later(evening, Object.keys(evening.lamps).filter((id) => this.to(evening, id)), by); } }}>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d=${wire} fill="none" stroke="#0c0a12" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg>
        ${Array.from({ length: count }, (_, i) => { const k = (i + 0.5) / count, x = start + k * (over - start); return html`<i class="bulb ${lit(x) ? "lit" : ""}" style="left:${(k * 100).toFixed(2)}%;top:${hang(k).toFixed(1)}%;--b:${BULBS[i % BULBS.length]};transition-delay:${(i % 7) * 30}ms;animation-delay:${-(i * 37) % 50 / 10}s"></i>`; })}
        ${ends ? html`<u style="left:${at(ms(ends)).toFixed(2)}%"></u>` : nothing}${now.getTime() > start && now.getTime() < over ? html`<em style="left:${at(now.getTime()).toFixed(2)}%"></em>` : nothing}</div>
      <div class="axis">${mark(first, hm(first, lang))}${ends ? mark(ms(ends), hm(ends, lang), "end") : nothing}${morning && mornings ? html`${mark(ms(morning.from), hm(morning.from, lang))}${at(ms(morning.to)) - at(ms(morning.from)) > 13 ? mark(ms(mornings), hm(mornings, lang)) : nothing}` : nothing}</div>`;
  }

  // ---- what people choose

  private choice(e: EveningTime, ids: string[], label: string) {
    const { t, lang } = this.ctx, end = last(Object.fromEntries(ids.map((id) => [id, this.to(e, id)]))), is = end === null ? "not" : ms(end) > ms(e.to) ? "longer" : ids.every((id) => this.to(e, id)) ? "usual" : "part";
    const set = (to: string) => { const mine = ids.filter((id) => this.to(e, id)); if (to === "not") this.put(e, ids, null, false); else if (to === "usual") this.put(e, ids, e.to, false); else if (is !== "longer") this.put(e, mine.length ? mine : ids, this.within(e, ms(e.to) + HOUR), false); };
    const extra = is === "longer" ? Math.round((ms(end!) - ms(e.to)) / MIN) : 60, h = Math.floor(extra / 60), m = extra % 60, more = !h ? t("eve.more.min", m) : m ? t("eve.more.both", h, m) : t("eve.more.hour", h);
    const key = (way: -1 | 1) => (x: KeyboardEvent) => { if (x.key === "Enter" || x.key === " ") { x.preventDefault(); this.later(e, ids.filter((id) => this.to(e, id)), way * STEP); } };
    const turn = (way: -1 | 1) => held(() => { const now = last(this.all(e)); if (now) this.later(e, ids.filter((id) => this.to(e, id)), way * STEP); });
    return html`<div class="seg" role="radiogroup" aria-label=${label}>${(["usual", "longer", "not"] as const).map((x) => html`<button role="radio" aria-checked=${is === x} ?disabled=${x === "longer" && ms(e.most) <= ms(e.to)} @click=${() => set(x)}>${x === "not" && running(this.ctx, e) ? t("eve.now") : t(`eve.${x}`)}</button>`)}</div>
      <div class="more ${is === "longer" ? "shown" : ""}" ?inert=${is !== "longer"}><div><div class="time"><button class="round" aria-label=${t("wake.earlier")} @pointerdown=${turn(-1)} @keydown=${key(-1)}>${icon("minus")}</button><span><b class="huge num" aria-live="polite">${more}</b><small class="num">${t("eve.instead", hm(e.to, lang))}</small></span><button class="round" aria-label=${t("wake.later")} @pointerdown=${turn(1)} @keydown=${key(1)}>${icon("plus")}</button></div></div></div>`;
  }
  private lamp(e: EveningTime, id: string) {
    const { t, lang, home } = this.ctx, d = deviceOf(home, id), to = this.to(e, id);
    if (!d) return nothing;
    const room = roomNamed(home, d.room), open = this._open === id && to !== null;
    return html`<div class="lamp ${open ? "opened" : ""}"><div class="r ${to ? "on" : ""}"><button class="open" aria-expanded=${open} @click=${() => { if (to) this._open = open ? "" : id; else this.put(e, [id], e.to, false); }}><span class="disc ${to ? "on" : ""}">${icon("bulb")}</span><span class="t"><b>${d.name}</b><small class="num">${to ? (e.stays?.includes(id) && same(to, e.to) ? t("eve.stays", room) : t("eve.until", room, hm(to, lang))) : t("eve.rest", room)}</small></span></button>
      <button class="swb" role="switch" aria-checked=${to !== null} aria-label=${d.name} @click=${() => this.put(e, [id], to ? null : e.to, false)}><i class="sw"></i></button></div>
      <div class="more ${open ? "shown" : ""}" ?inert=${!open}><div><div class="own">${this.choice(e, [id], d.name)}</div></div></div></div>`;
  }
  render() {
    const { t, lang, now } = this.ctx, evening = this.times.find((e) => e.is === "evening"), morning = this.times.find((e) => e.is === "morning");
    if (!evening) return nothing;
    const ids = Object.keys(evening.lamps), end = last(this.all(evening)), dawn = morning ? last(this.all(morning)) : null;
    return html`<section class="card main">${this.garland(evening, morning)}
        <div class="say"><h2>${t("eve.tonight")}</h2><p class="span num">${end ? t("eve.span", hm(evening.from, lang), hm(end, lang)) : t("eve.none")}</p></div><div class="in">${this.choice(evening, ids, t("eve.tonight"))}</div></section>
      ${morning ? html`<button class="r wide ${dawn ? "on" : ""}" role="switch" aria-checked=${dawn !== null} @click=${() => this.put(morning, Object.keys(morning.lamps), dawn ? null : morning.to, false)}><span class="disc ${dawn ? "on" : ""}">${icon("early")}</span><span class="t"><b>${t(dayOf(morning.from) === dayOf(now) ? "eve.morning.today" : "eve.morning")}</b><small class="num">${dawn ? t(morning.light ? "eve.span.light" : "eve.span", hm(morning.from, lang), hm(morning.to, lang)) : t("eve.none")}</small></span><i class="sw"></i></button>` : nothing}
      <section><h3 class="lab">${t("eve.each")}</h3><div class="stack">${ids.map((id) => this.lamp(evening, id))}</div></section>
      ${this.ctx.settings ? html`<button class="r wide" @click=${() => this.ctx.settings!("ask:evening")}><span class="disc">${icon("cog")}</span><span class="t"><b>${t("eve.regular")}</b><small>${t("eve.regular.sub")}</small></span>${icon("chevron", 18)}</button>` : nothing}`;
  }
  static styles = [style, motion, css`
    :host { display: grid; gap: 18px; align-content: start; } :host > * { animation: come .5s var(--out) backwards; } :host > :nth-child(2) { animation-delay: 60ms; } :host > :nth-child(n + 3) { animation-delay: 110ms; }
    .main { padding: 0 0 14px; overflow: hidden; }
    .night { position: relative; height: 118px; overflow: hidden; touch-action: pan-y; cursor: ew-resize; background: linear-gradient(90deg, #6d465c, #2b2540 16%, #15131f 40% 66%, #2f2942 84%, #a8655c); } .night:focus-visible { outline-offset: -3px; border-radius: 22px 22px 0 0; } .night svg { position: absolute; inset: 0; width: 100%; height: 100%; }
    .bulb { position: absolute; width: 8px; height: 10px; margin: 1px 0 0 -4px; border-radius: 50% 50% 46% 46%; background: #4b4556; transition: background-color .5s, box-shadow .5s; } .bulb::before { content: ""; position: absolute; left: 2.5px; top: -2px; width: 3px; height: 3px; background: #0c0a12; border-radius: 1px; }
    .lit { background: var(--b); box-shadow: 0 0 7px 1px var(--b), 0 0 20px 5px color-mix(in srgb, var(--b) 42%, transparent); animation: glimmer 5s ease-in-out infinite alternate; } @keyframes glimmer { from { filter: brightness(.86); } 50% { filter: brightness(1.06); } to { filter: brightness(.94); } }
    u { position: absolute; top: 10%; bottom: 0; width: 2px; margin-left: -1px; border-radius: 1px; background: rgba(255, 255, 255, .6); transition: left .5s var(--out), background-color .2s; } u::after { content: ""; position: absolute; left: -7px; bottom: 8px; width: 16px; height: 16px; border-radius: 50%; background: #fff; box-shadow: 0 1px 8px rgba(0, 0, 0, .5); transition: scale .4s var(--spring); } .night:active u { background: #fff; } .night:active u::after { scale: 1.3; }
    em { position: absolute; bottom: 0; width: 0; } em::after { content: ""; position: absolute; left: -4px; bottom: 0; border: 4px solid transparent; border-bottom: 6px solid var(--warm); border-top: 0; }
    .axis { position: relative; height: 24px; font-size: 12px; color: var(--dim); } .axis span { position: absolute; top: 5px; translate: -50% 0; transition: left .5s var(--out); } .axis .right { translate: calc(-100% + 9px) 0; } .axis .left { translate: -9px 0; } .axis .end { color: var(--text); font-weight: 500; }
    .say { display: grid; gap: 2px; justify-items: center; text-align: center; padding: 10px 16px 14px; } h2 { font-weight: 500; } .span { font-size: 26px; font-weight: 420; letter-spacing: -.035em; line-height: 1.2; } .in { padding: 0 14px; }
    .more { display: grid; grid-template-rows: 0fr; opacity: 0; transition: grid-template-rows .4s var(--out), opacity .3s; } .more > div { overflow: hidden; } .more.shown { grid-template-rows: 1fr; opacity: 1; }
    .time { display: flex; align-items: center; justify-content: center; gap: 18px; padding-top: 14px; text-align: center; } .time .round { width: 48px; height: 48px; user-select: none; -webkit-user-select: none; touch-action: none; } .time small { display: block; font-size: 12.5px; color: var(--dim); } .time > span { flex: 0 1 190px; } .huge { display: block; font-size: 19px; font-weight: 450; letter-spacing: -.02em; line-height: 1.3; }
    @media (max-width: 350px) { .axis .right { display: none; } }
    .wide { min-height: 62px; border-radius: 20px; background: var(--card); box-shadow: var(--edge); padding-right: 16px; } .wide > svg { color: var(--dim); }
    .lamp { border-radius: 20px; background: var(--card); box-shadow: var(--edge); } .lamp .r { background: none; min-height: 60px; padding-right: 4px; } .lamp .open { flex: 1; display: flex; align-items: center; gap: 12px; align-self: stretch; } .swb { display: grid; place-items: center; width: 60px; height: 48px; border-radius: 18px; flex: none; } .swb .sw { display: block; } .own { padding: 2px 12px 14px; } .own .seg { background: var(--row-hi); }
  `];
}
if (!customElements.get("tars-evening")) customElements.define("tars-evening", TarsEvening);
declare global { interface HTMLElementTagNameMap { "tars-evening": TarsEvening } }
