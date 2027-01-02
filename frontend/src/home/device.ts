// One device: what it does in words, and the content of its sheet (<tars-device>; the sheet with its heading is drawn
// around it). Also the blind as a tile that is its own slider (<tars-cover>), which the room page uses too.
import { LitElement, css, html, nothing } from "lit";
import { past, type Line } from "../core/history";
import { deviceOf, roomNamed, type HomeDevice } from "../core/home";
import { moves, place, sets, stops, USUAL } from "../core/travel";
import { LOW, lampNow, numberOf, there, type Ent } from "../core/live";
import type { Lang } from "../core/model";
import type { Key } from "../core/texts";
import { chart } from "../ui/chart";
import { icon, type IconName } from "../ui/icons";
import { motion } from "../ui/motion";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";
import { drag } from "./drag";
import "./blind";
import { band, bandStyle } from "./band";
import { dated, dayOf, hm } from "../core/clock";
import { percent } from "./parts";
import "./timer";

export const num = (lang: Lang, v: number, digits = 1) => new Intl.NumberFormat(lang, { maximumFractionDigits: digits }).format(v);
export const degrees = (lang: Lang, v: number) => `${num(lang, v)}°`;
export const watts = (lang: Lang, v: number) => `${num(lang, v, v < 10 ? 1 : 0)}\u202fW`;
const lux = (lang: Lang, v: number) => `${num(lang, v, 0)}\u202flx`;
/** A time of today, with the day for something older. */
export function when(ctx: Ctx, at: string | number): string {
  const days = dayOf(ctx.now) - dayOf(at);
  if (!days) return hm(at, ctx.lang);
  return days < 6 ? `${dated(at, ctx.lang, { weekday: "short" })} ${hm(at, ctx.lang)}` : dated(at, ctx.lang, { day: "numeric", month: "short" });
}
/** What a socket takes right now, in watt. */
export function powerOf(ctx: Ctx, d: HomeDevice): number | undefined {
  const e = ctx.states[d.entities.power ?? ""], n = numberOf(e);
  return n === undefined ? undefined : e!.attributes.unit_of_measurement === "kW" ? n * 1000 : n;
}
export const gone = (e?: Ent) => !e || e.state === "unavailable";

// ---- heating and cooling

/** the mode each one ran in last, to switch it on that way again */
const ran = new Map<string, string>();
const real = (x: unknown) => (typeof x === "number" ? x : undefined);

export function climateOf(ctx: Ctx, d: HomeDevice) {
  const e = ctx.states[d.entities.main], a = e?.attributes ?? {}, on = there(e) && e.state !== "off";
  if (on) ran.set(d.entities.main, e.state);
  const target = real(a.temperature), low = real(a.target_temp_low), high = real(a.target_temp_high);
  return {
    e, a, on, reach: !gone(e), mode: e?.state ?? "off", modes: (a.hvac_modes ?? []) as string[], target,
    range: target === undefined && low !== undefined && high !== undefined ? ([low, high] as const) : undefined,
    room: numberOf(ctx.states[d.entities.temperature ?? ""]) ?? real(a.current_temperature),
  };
}
type Climate = ReturnType<typeof climateOf>;
const goal = (lang: Lang, c: Climate) => (c.target !== undefined ? degrees(lang, c.target) : c.range ? `${num(lang, c.range[0])}–${degrees(lang, c.range[1])}` : undefined);

function onMode(d: HomeDevice, c: Climate): string | undefined {
  const can = c.modes.filter((m) => m !== "off"), before = ran.get(d.entities.main);
  if (before && can.includes(before)) return before;
  const warm = c.room !== undefined && c.target !== undefined && c.room > c.target;
  return [...(warm ? ["cool"] : []), "heat_cool", "auto", "heat", "cool"].find((m) => can.includes(m)) ?? can[0];
}
export function switchOn(ctx: Ctx, d: HomeDevice) {
  const mode = onMode(d, climateOf(ctx, d));
  return mode ? ctx.hand.do("climate.set_hvac_mode", [d.entities.main], { hvac_mode: mode }, mode) : ctx.hand.do("climate.turn_on", [d.entities.main]);
}
function aim(ctx: Ctx, d: HomeDevice, way: -1 | 1) {
  const c = climateOf(ctx, d), step = real(c.a.target_temp_step) || 0.5;
  const move = (v: number) => Math.round(Math.min(real(c.a.max_temp) ?? Infinity, Math.max(real(c.a.min_temp) ?? -Infinity, v + way * step)) * 100) / 100;
  const to = c.range ? { target_temp_low: move(c.range[0]), target_temp_high: move(c.range[1]) } : { temperature: move(c.target!) };
  void ctx.hand.do("climate.set_temperature", [d.entities.main], to, undefined, to);
}
/** The target with minus and plus. */
export function target(ctx: Ctx, d: HomeDevice) {
  const value = goal(ctx.lang, climateOf(ctx, d));
  if (value === undefined) return nothing;
  return html`<div class="target"><button class="round" aria-label=${`${ctx.t("climate.cooler")}: ${d.name}`} @click=${() => aim(ctx, d, -1)}>${icon("minus")}</button><b class="huge num" aria-live="polite">${value}</b><button class="round" aria-label=${`${ctx.t("climate.warmer")}: ${d.name}`} @click=${() => aim(ctx, d, 1)}>${icon("plus")}</button></div>`;
}
export const controls = css`
  .target { display: flex; align-items: center; justify-content: center; gap: 16px; }
  .huge { font-size: 40px; font-weight: 390; letter-spacing: -.045em; line-height: 1.1; text-align: center; min-width: 2.4em; }
`;

// ---- blinds

/** Whether it is dark outside, as far as the page can tell: by the sky of the picture, by the light of the evening, else by the time. */
function isDark({ home, now }: Ctx): boolean {
  const dusk = home.evening?.find((e) => e.is === "evening");
  return home.picture ? home.picture.sky === "dark" : ["winddown", "night", "early"].includes(home.day?.phase ?? "") || (!!dusk && home.day?.phase === "evening" && Date.parse(dusk.from) <= now.getTime());
}
/** What a blind says itself, closed in percent. */
export function toldOf(e: Ctx["states"][string] | undefined) { const position = real(e?.attributes.current_position); return position === undefined ? undefined : 100 - position; }
export function coverOf(ctx: Ctx, d: HomeDevice) {
  const e = ctx.states[d.entities.main], features: number = e?.attributes.supported_features ?? 15, told = toldOf(e), s = e?.state;
  const own = told === undefined ? undefined : place(d.entities.main, told, s === "opening" || s === "closing");
  // whoever is at the wall switch moves it as well. Then the blind itself has to know
  const way = own?.way ?? (moves(d.entities.main) ? undefined : s === "opening" ? "up" : s === "closing" ? "down" : undefined);
  return { e, reach: !gone(e), open: !!(features & 1), close: !!(features & 2), sets: !!(features & 4), stop: !!(features & 8), closed: own?.closed, way, left: own?.left, to: own?.to };
}
/** Sends a blind somewhere, and remembers from where. `to`: closed in percent */
export function send(ctx: Ctx, d: HomeDevice, what: "open" | "stop" | "close" | number) {
  const main = d.entities.main, told = toldOf(ctx.states[main]);
  if (told !== undefined) { if (what === "stop") stops(main, told); else sets(main, told, what === "open" ? 0 : what === "close" ? 100 : what, d.seconds ?? USUAL); }
  return typeof what === "number" ? ctx.hand.do("cover.set_cover_position", [main], { position: 100 - what }) : ctx.hand.do(`cover.${what}_cover`, [main]);
}
const closedWords = (ctx: Ctx, closed: number) => (closed <= 0 ? ctx.t("dev.cover.full") : closed >= 100 ? ctx.t("dev.cover.shut") : ctx.t("dev.cover.part", percent(Math.round(closed))));
function coverWords(ctx: Ctx, c: ReturnType<typeof coverOf>): string {
  const s = c.e?.state;
  if (!c.reach) return ctx.t("dev.lost");
  if (c.way) return c.left === undefined ? ctx.t(c.way === "up" ? "dev.cover.opening" : "dev.cover.closing") : c.left <= 1 ? ctx.t("blind.left.1") : ctx.t(`blind.going.${c.way}`, c.left);
  return c.closed !== undefined ? closedWords(ctx, c.closed) : s === "closed" ? ctx.t("dev.cover.shut") : s === "open" ? ctx.t("dev.cover.opened") : "";
}
function coverButtons(ctx: Ctx, d: HomeDevice, redraw: () => void = () => {}) {
  const c = coverOf(ctx, d);
  const one = (what: "open" | "stop" | "close", name: IconName, can: boolean) => (can ? html`<button class="btn ${what === "stop" && c.way ? "pri" : ""} ${c.way === (what === "open" ? "up" : what === "close" ? "down" : "") ? "goes" : ""}" ?disabled=${!c.reach} @click=${() => { void send(ctx, d, what); redraw(); }}>${icon(name, 18)}${ctx.t(`dev.cover.${what}`)}</button>` : nothing);
  return html`<div class="acts">${one("open", "up", c.open)}${one("stop", "stop", c.stop)}${one("close", "down", c.close)}</div>`;
}
const acts = css`
  .acts { display: grid; grid-template-columns: repeat(auto-fit, minmax(92px, 1fr)); gap: 8px; } .acts .btn { flex-direction: column; gap: 4px; min-height: 60px; padding: 10px 6px; border-radius: 20px; font-size: 13.5px; line-height: 1.2; text-align: center; }
  .acts .goes svg { animation: goes 1.1s ease-in-out infinite; } .acts .goes { color: var(--warm); } @keyframes goes { 50% { translate: 0 var(--goes, 3px); } } .acts .btn.pri { box-shadow: 0 0 24px rgba(255, 255, 255, .16); }
`;

/** A tile that is its own slider, filled from the left. Sends `set` when let go. */
export class TarsFill extends LitElement {
  static properties = { value: { type: Number }, name: {}, label: {}, words: { attribute: false }, off: { type: Boolean }, moves: { type: Boolean }, step: { type: Number }, symbol: {}, tap: { attribute: false }, _to: { state: true } };
  value = 0;
  name = "";
  label = "";
  words: (value: number) => string = String;
  off = false;
  /** it is on its way, and says now and then how far it is */
  moves = false;
  step = 10;
  symbol?: IconName;
  /** a touch that moved nothing */
  tap?: () => void;
  private _to?: number;
  private timer?: number;
  disconnectedCallback() { super.disconnectedCallback(); if (this.timer !== undefined) this.send(this._to!); }
  private send(to: number) {
    clearTimeout(this.timer); this.timer = undefined;
    this.dispatchEvent(new CustomEvent<number>("set", { detail: to }));
    this._to = undefined;
  }
  private down(e: PointerEvent) {
    if (!this.off) drag(e, { move: (_, x) => (this._to = Math.round(x * 100)), end: (_, x) => this.send(Math.round(x * 100)) }, 6);
  }
  private keys(e: KeyboardEvent) {
    if (e.key === "Enter" && this.tap) return this.tap();
    const now = this._to ?? this.value, to = { ArrowLeft: now - this.step, ArrowDown: now - this.step, ArrowRight: now + this.step, ArrowUp: now + this.step, PageDown: now - 2 * this.step, PageUp: now + 2 * this.step, Home: 0, End: 100 }[e.key];
    if (to === undefined || this.off) return;
    e.preventDefault();
    this._to = Math.min(100, Math.max(0, to));
    // several presses in a row are one wish
    clearTimeout(this.timer);
    this.timer = window.setTimeout(() => this.send(this._to!), 450);
  }
  render() {
    const v = this._to ?? this.value, said = this.words(v);
    return html`<div role="slider" tabindex=${this.off && !this.tap ? -1 : 0} aria-label=${this.label} aria-valuemin="0" aria-valuemax="100" aria-valuenow=${Math.round(v)} aria-valuetext=${said} aria-disabled=${this.off} data-slide style="--k:${v / 100}" class="f ${this.moves ? "moves" : ""}" @pointerdown=${this.down} @click=${() => this.tap?.()} @keydown=${this.keys}>
      <i></i><u></u>${this.symbol ? html`<em class="disc">${icon(this.symbol)}</em>` : nothing}<span>${this.name ? html`<b>${this.name}</b><small class="num">${said}</small>` : html`<b class="num">${said}</b>`}</span></div>`;
  }
  static styles = [style, css`
    :host { display: grid; }
    .f { position: relative; display: flex; align-items: center; gap: 12px; min-height: 62px; padding: 10px 16px 10px 10px; border-radius: 20px; background: var(--card); box-shadow: var(--edge); overflow: hidden; isolation: isolate; touch-action: pan-y; user-select: none; -webkit-user-select: none; cursor: pointer; }
    .f.drags { cursor: ew-resize; } .f:focus-visible { outline-offset: -3px; } .f[aria-disabled="true"] { opacity: .55; cursor: default; }
    i { position: absolute; z-index: -1; inset: 0 auto 0 0; width: calc(var(--k) * 100%); background: var(--row-hi); transition: width .6s var(--out); } .moves i { transition: width .9s linear; } .drags i { transition: none; }
    em { font-style: normal; } span { line-height: 1.3; } u + span { padding-left: 8px; } b { display: block; font-weight: 500; overflow-wrap: anywhere; } small { display: block; font-size: 12.5px; color: var(--dim); }
    u { position: absolute; z-index: -1; top: 26%; bottom: 26%; left: clamp(6px, calc(var(--k) * 100% - 9px), calc(100% - 9px)); width: 3px; border-radius: 2px; background: rgba(255, 255, 255, .6); transition: left .6s var(--out), scale .4s var(--spring); } .moves u { transition: left .9s linear; } .drags u { transition: scale .4s var(--spring); scale: 1.5 1.12; background: #fff; }
  `];
}
if (!customElements.get("tars-fill")) customElements.define("tars-fill", TarsFill);

export class TarsCover extends LitElement {
  static properties = { ctx: { attribute: false }, device: {}, bare: { type: Boolean, reflect: true } };
  ctx!: Ctx;
  device = "";
  /** in the sheet, where the name stands above */
  bare = false;
  private tick?: number;
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.tick); }
  /** While it moves, it is drawn again and again: nobody else says where it is. */
  private again = () => { this.requestUpdate(); };
  updated() {
    clearTimeout(this.tick);
    const d = deviceOf(this.ctx.home, this.device);
    if (d && moves(d.entities.main)) this.tick = window.setTimeout(this.again, 200);
  }
  render() {
    const d = deviceOf(this.ctx.home, this.device);
    if (!d) return nothing;
    const c = coverOf(this.ctx, d), words = coverWords(this.ctx, c);
    if (this.bare && c.sets) return html`<tars-blind .closed=${c.closed ?? (c.e?.state === "closed" ? 100 : 0)} .way=${c.way} .goal=${c.to} .off=${!c.reach} .dark=${isDark(this.ctx)} label=${d.name} .words=${(v: number) => closedWords(this.ctx, v)} .state=${!c.reach ? words : c.way ? this.ctx.t(c.way === "up" ? "dev.cover.opening" : "dev.cover.closing") : words}
      .note=${c.way ? (c.left === undefined ? "" : c.left <= 1 ? this.ctx.t("blind.left.1") : this.ctx.t("blind.left", c.left)) : this.ctx.t("blind.hint")} .aim=${(v: number) => this.ctx.t("blind.to", closedWords(this.ctx, v))} @set=${(e: CustomEvent<number>) => { void send(this.ctx, d, e.detail); this.again(); }}></tars-blind>${coverButtons(this.ctx, d, this.again)}${this.lock(d)}`;
    // a blind that can't go to a position has only its buttons
    if (!c.sets) return html`${this.bare ? nothing : html`<button class="head" @click=${() => this.ctx.show(d.id)}><b>${d.name}</b><small>${words}</small></button>`}${coverButtons(this.ctx, d)}`;
    const closed = c.closed ?? (c.e?.state === "closed" ? 100 : 0);
    return html`<tars-fill name=${this.bare ? "" : d.name} symbol=${this.bare ? "" : "cover"} label=${d.name} .value=${closed} .off=${!c.reach} .moves=${!!c.way} .words=${(v: number) => (v === closed ? words : closedWords(this.ctx, v))}
      .tap=${this.bare ? undefined : () => this.ctx.show(d.id)} @set=${(e: CustomEvent<number>) => { void send(this.ctx, d, e.detail); this.again(); }}></tars-fill>`;
  }
  /** The switch at the wall, where the blind can lock it. The wish is shown at once, until the blind has answered. */
  private lock(d: HomeDevice) {
    const { t, states, hand } = this.ctx, id = d.entities.lock, e = id ? states[id] : undefined;
    if (!id || gone(e)) return nothing;
    const on = e!.state === "on";
    return html`<button class="r lock ${on ? "on" : ""}" role="switch" aria-checked=${on} aria-label=${t("blind.lock")} @click=${() => void hand.turn([id], !on)}><span class="disc">${icon(on ? "lock" : "unlock")}</span><span class="t"><b>${t(on ? "blind.lock.on" : "blind.lock.off")}</b><small>${t(on ? "blind.lock.on.sub" : "blind.lock.off.sub")}</small></span><i class="sw"></i></button>`;
  }
  static styles = [style, acts, css`
    :host { display: grid; gap: 8px; align-content: start; }
    .head { min-height: 40px; line-height: 1.3; } .head b { display: block; font-weight: 500; overflow-wrap: anywhere; } .head small { display: block; font-size: 12.5px; color: var(--dim); }
    :host([bare]) { gap: 14px; } .lock { min-height: 64px; border-radius: 20px; background: var(--card); box-shadow: var(--edge); padding-right: 16px; }
  `];
}
if (!customElements.get("tars-cover")) customElements.define("tars-cover", TarsCover);

// ---- in words

const VACUUM = ["cleaning", "docked", "returning", "paused", "idle", "error"];
const MEDIA = ["playing", "paused", "idle", "buffering"];
/** What a sensor for the air measures, such as "21.4° · 44 %". */
function air(ctx: Ctx, d: HomeDevice): string {
  const t = numberOf(ctx.states[d.entities.temperature ?? ""]), h = numberOf(ctx.states[d.entities.humidity ?? ""]);
  return [t === undefined ? "" : degrees(ctx.lang, t), h === undefined ? "" : percent(Math.round(h))].filter(Boolean).join(" · ");
}
/** What it is doing, in a word or two. */
export function stateWords(ctx: Ctx, d: HomeDevice): string {
  const { t } = ctx, e = ctx.states[d.entities.main], s = e?.state ?? "";
  if (gone(e)) return t("dev.lost");
  if (d.light || d.kind === "plug") return s === "on" ? t("dev.on") : t("dev.off");
  if (d.kind === "climate") {
    const c = climateOf(ctx, d), value = goal(ctx.lang, c);
    if (!c.on) return t("dev.off");
    if (s === "dry" || s === "fan_only") return t(`dev.climate.${s}`);
    if (value === undefined) return s === "heat" || s === "cool" ? t(`dev.hvac.${s}`) : t("dev.on");
    return t(s === "cool" ? "dev.climate.cool" : s === "heat" ? "dev.climate.heat" : "dev.climate.hold", value);
  }
  if (d.kind === "cover") return coverWords(ctx, coverOf(ctx, d));
  if (d.kind === "media") return MEDIA.includes(s) ? t(`dev.media.${s}` as Key) : s === "on" ? t("dev.on") : t("dev.off");
  if (d.kind === "vacuum") return VACUUM.includes(s) ? t(`dev.vac.${s}` as Key) : s === "on" ? t("dev.on") : t("dev.off");
  if (d.kind === "contact" || d.kind === "motion" || d.kind === "presence") return s === "on" || s === "off" ? t(`dev.${d.kind}.${s}`) : "";
  if (d.kind === "air") return air(ctx, d);
  return "";
}
/** The line below a name or the heading of the sheet, such as "Bedroom · opened 14:05". Without the room on its own page. */
export function deviceSub(ctx: Ctx, device: string, withRoom = true): string {
  const d = deviceOf(ctx.home, device);
  if (!d) return "";
  const e = ctx.states[d.entities.main], s = e?.state ?? "";
  let detail = "";
  if (gone(e)) detail = ctx.t("dev.sub.lost");
  else if (!d.light && (d.kind === "contact" || d.kind === "motion" || d.kind === "presence" || d.kind === "plug")) {
    if (s === "on" || s === "off") detail = ctx.t(`dev.sub.${d.kind}.${s}`, when(ctx, e!.last_changed));
  } else if (d.kind === "button") {
    detail = Number.isNaN(Date.parse(s)) ? "" : ctx.t("dev.sub.button", when(ctx, s));
  } else detail = stateWords(ctx, d);
  const end = ctx.home.timers[d.id];
  // the most important thing about something that goes off soon
  if (end && !gone(e)) { const off = ctx.t("timer.off", hm(end, ctx.lang)); detail = off.charAt(0).toLocaleLowerCase(ctx.lang) + off.slice(1); }
  const room = withRoom ? roomNamed(ctx.home, d.room) : "";
  // standing alone it begins the line
  return room ? [room, detail].filter(Boolean).join(" · ") : detail.charAt(0).toLocaleUpperCase(ctx.lang) + detail.slice(1);
}

/** Switching a socket off can stop a freezer, so it says so and offers the way back. */
export async function switchPlug(ctx: Ctx, d: HomeDevice, on: boolean) {
  const ids = [d.entities.main];
  if ((await ctx.hand.turn(ids, on)) && !on) ctx.told(ctx.t("dev.plug.off", d.name), () => ctx.hand.turn(ids, true));
}

// ---- the sheet

const FANS: Record<string, Key> = { auto: "dev.fan.auto", low: "dev.fan.low", medium: "dev.fan.medium", mid: "dev.fan.medium", middle: "dev.fan.medium", high: "dev.fan.high", quiet: "dev.fan.quiet", silent: "dev.fan.quiet", turbo: "dev.fan.turbo", off: "dev.fan.off" };
const HVAC = ["off", "heat", "cool", "heat_cool", "auto", "dry", "fan_only"];
/** what TARS can say about why, by the feature that switched */
const WHY: Record<string, Key> = {
  "motion.on": "dev.why.motion.on", "motion.off": "dev.why.motion.off", "wake.on": "dev.why.wake", "timer.off": "dev.why.timer",
  "evening.on": "dev.why.evening.on", "morning.on": "dev.why.morning", "night.off": "dev.why.evening.off", "away.off": "dev.why.away",
  "simulation.on": "dev.why.simulation", "simulation.off": "dev.why.simulation", "mood.on": "dev.why.mood", "mood.off": "dev.why.mood", "choreo.on": "dev.why.choreo.on", "choreo.off": "dev.why.choreo.off",
};

/** What lamps call their effects, in words. Names nobody knows stay as they are, only written like a name. */
const FX = ["candle", "fire", "prism", "sparkle", "opal", "glisten", "underwater", "cosmos", "sunbeam", "enchant", "sunrise", "sunset", "colorloop", "rainbow"];
export function effectName(t: Ctx["t"], name: string): string {
  const key = name.toLowerCase().replace(/[^a-z]/g, "");
  return FX.includes(key) ? t(`dev.fx.${key}` as Key) : name.charAt(0).toLocaleUpperCase() + name.slice(1).replaceAll("_", " ");
}

type Role = "temperature" | "humidity" | "lux" | "power";
type Lines = Partial<Record<Role, Line>>;

export class TarsDevice extends LitElement {
  static properties = { ctx: { attribute: false }, device: {} };
  ctx!: Ctx;
  device = "";
  private draw = () => this.requestUpdate();

  /** The last day of everything here that can be drawn, asked in one go. */
  private lines(d: HomeDevice): Lines {
    const { states } = this.ctx;
    const roles: Role[] = d.kind === "plug" ? ["power"] : d.kind === "climate" ? ["temperature"] : d.kind === "air" || d.kind === "motion" || d.kind === "presence" || d.kind === "contact" ? ["temperature", "humidity", "lux"] : [];
    const keys: [Role, string][] = roles.flatMap((role): [Role, string][] => {
      const id = d.entities[role];
      // a thermostat without a sensor of its own knows the room's temperature only as an attribute
      if (d.kind === "climate" && numberOf(states[id ?? ""]) === undefined) return real(states[d.entities.main]?.attributes.current_temperature) === undefined ? [] : [[role, `${d.entities.main}@current_temperature`]];
      return id && states[id] ? [[role, id]] : [];
    });
    if (!keys.length) return {};
    const line = past(this.ctx.ask, keys.map(([, key]) => key), this.ctx.now.getTime(), this.draw);
    return Object.fromEntries(keys.map(([role, key]) => [role, line(key)]));
  }
  private fact(name: string, value: unknown) {
    return html`<p class="fact"><span>${name}</span><b class="num">${value}</b></p>`;
  }
  /** A value with its last day, or alone if there is nothing to draw. `factor` turns what was measured into the unit shown. */
  private value(name: string, now: number | undefined, line: Line | undefined, format: (v: number) => string, span: number, extra = "", factor = 1) {
    const text = now === undefined ? "" : `${format(now)}${extra}`;
    if (line) return chart(line, { t: this.ctx.t, lang: this.ctx.lang, label: name, format: (v) => format(v * factor), span: span / factor, now: text });
    return text ? this.fact(name, text) : nothing;
  }
  private battery(d: HomeDevice) {
    const e = this.ctx.states[d.entities.main], left = numberOf(this.ctx.states[d.entities.battery ?? ""]) ?? real(e?.attributes.battery_level);
    return left === undefined ? nothing : this.fact(this.ctx.t("dev.battery"), left <= LOW ? html`<span class="pill amber">${percent(Math.round(left))}</span>` : percent(Math.round(left)));
  }
  /** What a whole day in this room was like, where TARS watches the air. */
  private day(d: HomeDevice) {
    const { t, home } = this.ctx, air = d.room && d.entities.humidity ? home.air[d.room] : undefined;
    return air?.mean === undefined || !home.band ? nothing : html`<div>${band(home.band, air)}<p class="note">${t("air.mean", percent(Math.round(air.mean)), home.band.from, percent(home.band.to))}</p></div>`;
  }
  private measured(d: HomeDevice, lines: Lines) {
    const { t, lang, states } = this.ctx, at = (role: "temperature" | "humidity" | "lux") => numberOf(states[d.entities[role] ?? ""]);
    const h = at("humidity"), damp = h === undefined ? "" : Math.round(h) >= 65 ? ` · ${t("climate.humid")}` : Math.round(h) < 35 ? ` · ${t("climate.dry")}` : "";
    return html`${this.value(t("dev.temperature"), at("temperature"), lines.temperature, (v) => degrees(lang, v), 2)}
      ${this.value(t("dev.humidity"), h, lines.humidity, (v) => percent(Math.round(v)), 10, damp)}${this.day(d)}
      ${this.value(t("dev.lux"), at("lux"), lines.lux, (v) => lux(lang, v), 20)}`;
  }
  private chips(label: string, list: string[], current: unknown, name: (x: string) => string, pick: (x: string) => void) {
    return html`<div><span class="lab">${label}</span><div class="chips" role="radiogroup" aria-label=${label}>${list.map((x) => html`<button class="chip" role="radio" aria-checked=${current === x} @click=${() => pick(x)}>${name(x)}</button>`)}</div></div>`;
  }
  private climate(d: HomeDevice, lines: Lines) {
    const { t, lang, hand } = this.ctx, c = climateOf(this.ctx, d), fans: string[] = c.a.fan_modes ?? [], id = [d.entities.main];
    return html`${c.on ? target(this.ctx, d) : html`<button class="btn pri" @click=${() => void switchOn(this.ctx, d)}>${icon("power", 18)}${t("climate.on")}</button>`}
      ${c.modes.length > 1 ? this.chips(t("dev.hvac"), c.modes, c.mode, (m) => (HVAC.includes(m) ? t(`dev.hvac.${m}` as Key) : m), (m) => void hand.do("climate.set_hvac_mode", id, { hvac_mode: m }, m)) : nothing}
      ${c.on && fans.length ? this.chips(t("dev.fan"), fans, c.a.fan_mode, (m) => { const key = FANS[m.toLowerCase()]; return key ? t(key) : m; }, (m) => void hand.do("climate.set_fan_mode", id, { fan_mode: m }, undefined, { fan_mode: m })) : nothing}
      ${this.value(t("dev.climate.room"), c.room, lines.temperature, (v) => degrees(lang, v), 2)}`;
  }
  private media(d: HomeDevice) {
    const { t, hand, states } = this.ctx, e = states[d.entities.main]!, a = e.attributes, f: number = a.supported_features ?? 0, id = [d.entities.main];
    const on = !["off", "standby", "unknown"].includes(e.state), playing = e.state === "playing", volume = real(a.volume_level);
    const key = (label: Key, name: IconName, service: string, state?: string, main = false) => html`<button class="round ${main ? "main" : ""}" aria-label=${t(label)} @click=${() => void hand.do(`media_player.${service}`, id, {}, state)}>${icon(name, main ? 27 : 22)}</button>`;
    const level = (v: number) => t("dev.media.level", percent(Math.round(v)));
    const by = [a.media_artist, a.app_name].filter(Boolean).join(" · ");
    return html`${on && (a.media_title || by) ? html`<div>${a.media_title ? html`<p class="title">${a.media_title}</p>` : nothing}${by ? html`<p class="note">${by}</p>` : nothing}</div>` : nothing}
      ${on && f & (16 | 32 | 1 | 16384) ? html`<div class="keys">${f & 16 ? key("dev.media.previous", "previousTrack", "media_previous_track") : nothing}
        ${playing && f & 1 ? key("dev.pause", "pause", "media_pause", "paused", true) : !playing && f & 16384 ? key("dev.media.play", "play", "media_play", "playing", true) : nothing}
        ${f & 32 ? key("dev.media.next", "nextTrack", "media_next_track") : nothing}</div>` : nothing}
      ${on && f & 4 && volume !== undefined ? html`<tars-fill label=${t("dev.media.volume")} .step=${5} .value=${Math.round(volume * 100)} .words=${level} @set=${(x: CustomEvent<number>) => void hand.do("media_player.volume_set", id, { volume_level: x.detail / 100 }, undefined, { volume_level: x.detail / 100 })}></tars-fill>` : nothing}
      ${on && f & 256 ? html`<button class="btn" @click=${() => void hand.do("media_player.turn_off", id, {}, "off")}>${icon("power", 18)}${t("dev.switch.off")}</button>` : !on && f & 128 ? html`<button class="btn pri" @click=${() => void hand.do("media_player.turn_on", id, {}, "on")}>${icon("power", 18)}${t("dev.switch.on")}</button>` : nothing}`;
  }
  private vacuum(d: HomeDevice) {
    const { t, hand, states } = this.ctx, e = states[d.entities.main]!, f: number = e.attributes.supported_features ?? 8192 | 4 | 16, id = [d.entities.main];
    const key = (label: Key, name: IconName, service: string, state: string) => html`<button class="btn" ?disabled=${e.state === state} @click=${() => void hand.do(`vacuum.${service}`, id, {}, state)}>${icon(name, 18)}${t(label)}</button>`;
    return html`<div class="acts">${f & (8192 | 1) ? key("dev.vac.start", "play", f & 8192 ? "start" : "turn_on", "cleaning") : nothing}${f & 4 ? key("dev.vac.pause", "pause", "pause", "paused") : nothing}${f & 16 ? key("dev.vac.dock", "dock", "return_to_base", "returning") : nothing}</div>
      ${this.battery(d)}`;
  }
  private plug(d: HomeDevice, lines: Lines) {
    const { t, lang, states } = this.ctx, on = states[d.entities.main]!.state === "on", e = states[d.entities.power ?? ""];
    return html`<button class="big" role="switch" aria-checked=${on} aria-label=${d.name} @click=${() => void switchPlug(this.ctx, d, !on)}><b>${on ? t("dev.on") : t("dev.off")}</b><i class="sw"></i></button>
      ${this.value(t("dev.power"), powerOf(this.ctx, d), lines.power, (v) => watts(lang, v), 5, "", e?.attributes.unit_of_measurement === "kW" ? 1000 : 1)}${this.battery(d)}`;
  }
  /** The colours and brightness of a lamp are elsewhere. Here: its effects, and why it is on or off. */
  private light(d: HomeDevice) {
    const { t, hand, states, home } = this.ctx, e = states[d.entities.main], now = lampNow(d, states), why = home.why[d.id] ?? home.why[d.entities.main];
    const none = ((e?.attributes.effect_list ?? []) as string[]).find((x) => x.toLowerCase() === "off"), list = [...(none && now.effects.length ? [none] : []), ...now.effects];
    return html`${now.reach && now.effects.length ? this.chips(t("dev.effects"), list, now.on ? (e!.attributes.effect ?? none) : undefined, (x) => (x === none ? t("dev.effects.none") : effectName(t, x)), (x) => void hand.do("light.turn_on", [d.entities.main], { effect: x }, "on", { effect: x })) : nothing}
      ${why ? html`<p class="note">${t("dev.why.at", t(WHY[`${why.reason}.${why.on ? "on" : "off"}`] ?? (why.on ? "dev.why.on" : "dev.why.off")), when(this.ctx, why.at))}</p>` : nothing}`;
  }
  private content(d: HomeDevice) {
    const { t, states } = this.ctx, e = states[d.entities.main];
    if (gone(e)) return html`<p class="hint">${icon("alert")}<span>${t("dev.lost.hint")}</span></p>${this.battery(d)}`;
    if (d.light) return this.light(d);
    switch (d.kind) {
      case "cover": return html`<tars-cover bare .ctx=${this.ctx} .device=${d.id}></tars-cover>`;
      case "media": return this.media(d);
      case "vacuum": return this.vacuum(d);
      case "climate": return this.climate(d, this.lines(d));
      case "plug": return this.plug(d, this.lines(d));
      case "button": return html`${Number.isNaN(Date.parse(e!.state)) ? nothing : this.fact(t("dev.button.last"), when(this.ctx, e!.state))}${this.battery(d)}`;
      default: {
        // the values of the air speak for themselves below
        const word = d.kind === "air" ? "" : stateWords(this.ctx, d);
        return html`${word ? html`<p class="say">${word}</p>` : nothing}${this.measured(d, this.lines(d))}${this.battery(d)}`;
      }
    }
  }
  render() {
    const d = deviceOf(this.ctx.home, this.device);
    return d ? html`${this.content(d)}${d.timer && !gone(this.ctx.states[d.entities.main]) ? html`<tars-timer .ctx=${this.ctx} .device=${d}></tars-timer>` : nothing}` : nothing;
  }
  static styles = [style, controls, acts, motion, bandStyle, css`
    :host > * { animation: come .5s var(--out) backwards; } :host > :nth-child(2) { animation-delay: 50ms; } :host > :nth-child(n + 3) { animation-delay: 95ms; }
    :host { display: grid; grid-template-columns: minmax(0, 1fr); gap: 18px; align-content: start; }
    .huge { font-size: 54px; } .target .round { width: 50px; height: 50px; }
    .say { font-size: 27px; font-weight: 420; letter-spacing: -.035em; line-height: 1.15; }
    .fact { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 4px 14px; min-height: 40px; border-bottom: 1px solid var(--line); } .fact span:first-child { color: var(--dim); } .fact b { font-weight: 500; }
    .title { font-size: 20px; font-weight: 450; letter-spacing: -.02em; line-height: 1.25; overflow-wrap: anywhere; }
    .keys { display: flex; justify-content: center; align-items: center; gap: 18px; } .keys .round { width: 50px; height: 50px; } .keys .main { width: 62px; height: 62px; background: var(--text); color: var(--ink); }
    .big { display: flex; align-items: center; justify-content: space-between; gap: 14px; min-height: 68px; padding: 0 24px; border-radius: 24px; background: var(--card); box-shadow: var(--edge); transition: background-color .4s, color .4s, transform .5s var(--spring); } .big:active { transform: scale(.98); transition-duration: .12s; }
    .big b { font-size: 22px; font-weight: 450; letter-spacing: -.03em; } .big[aria-checked="true"] { background: var(--warm-bg); color: var(--warm); }
  `];
}
if (!customElements.get("tars-device")) customElements.define("tars-device", TarsDevice);
declare global { interface HTMLElementTagNameMap { "tars-device": TarsDevice; "tars-cover": TarsCover; "tars-fill": TarsFill } }
