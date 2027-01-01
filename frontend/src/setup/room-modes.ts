// <tars-room-modes>: the page "Room modes" in the settings. All of them as pictures, a new one from an idea, and one to change.
// Every change is saved at once.
import { LitElement, css, html, nothing, type PropertyValues } from "lit";
import { fitting } from "../core/compose";
import { clock, nameOf, type Device, type Goal, type Inventory, type RoomMode } from "../core/model";
import { MODE_ICONS, WARMTHS, asMoment, endOf, ideas, lampsIn, levelOf, lightOf, senses, upper } from "../core/room-mode";
import type { Store } from "../core/store";
import { say } from "../core/texts";
import { cssOf, hsOf, rgbOf, type Rgb } from "../core/tone";
import { drag, stepOf } from "../home/drag";
import { tiles } from "../home/parts";
import { modeIcon } from "../home/room-mode";
import type { Live } from "../moments/editor";
import "../moments/pic";
import { icon, roomIcon } from "../ui/icons";
import { flow, motion } from "../ui/motion";
import { style } from "../ui/style";
import "../ui/wheel";
import type { Pick } from "../ui/wheel";

/** The light of a mode with the real lamps, saved or not, and the lamps as they were before. */
export interface TryMode { play(mode: RoomMode): Promise<boolean>; back(): Promise<boolean> }
const kelvinOf = (g?: Goal) => (g && !("off" in g) ? g.kelvin : undefined), rgbIn = (g?: Goal) => (g && !("off" in g) ? g.rgb : undefined);
const cssFor = (g: Goal) => cssOf(rgbIn(g) ?? rgbOf({ k: kelvinOf(g) ?? 2400 }));
const AMBER: Rgb = [255, 140, 58];

export class TarsRoomModes extends LitElement {
  static properties = { store: { attribute: false }, live: { attribute: false }, real: { attribute: false }, open: {}, _room: { state: true }, _lamp: { state: true }, _wheel: { state: true }, _tries: { state: true } };
  store!: Store;
  live?: Live;
  real?: TryMode;
  /** the one that is being worked on, or "new". The page around it knows, for its way back. */
  open = "";
  private _room = "";
  private _lamp = "";
  private _wheel = false;
  /** the real lamps show what is set here */
  private _tries = false;
  private timer = 0;

  private get s() { return this.store.s; }
  private get t() { return say(this.s.language); }
  private get inv(): Inventory { return this.store.inv; }
  private name = (id: string) => { const d = this.inv.devices.find((x) => x.id === id); return d ? nameOf(this.s, d) : ""; };
  private room(id: string) { return this.s.rooms.find((r) => r.id === id)?.name ?? ""; }
  private get rooms() { return this.s.rooms.filter((r) => lampsIn(this.inv, this.s, r.id).length); }
  private go(id: string) { this.dispatchEvent(new CustomEvent("open", { detail: id })); }
  private told(text: string) { this.dispatchEvent(new CustomEvent("told", { detail: text })); }
  willUpdate(c: PropertyValues) {
    if (!c.has("open")) return;
    this._lamp = ""; this._wheel = false; this.restore();
    // where a mode is missed most: where people take a bath, otherwise the first room
    if (this.open === "new" && !this.rooms.some((r) => r.id === this._room)) this._room = (this.rooms.find((r) => /shower|bath/.test(r.icon)) ?? this.rooms[0])?.id ?? "";
  }
  disconnectedCallback() { super.disconnectedCallback(); this.restore(); }
  /** Nobody is left with lamps that only tried something. */
  private restore() { clearTimeout(this.timer); if (this._tries) { this._tries = false; void this.real?.back(); } }

  // ------------------------------------------------------------------ changing

  private edit(id: string, fn: (m: RoomMode) => void) {
    this.store.change((s) => { const m = s.roomModes.find((x) => x.id === id); if (m) fn(m); });
    if (!this._tries) return;
    clearTimeout(this.timer);
    this.timer = window.setTimeout(() => { const m = this.s.roomModes.find((x) => x.id === id); if (m && this._tries) void this.real?.play(m); }, 250);
  }
  private add(m: RoomMode) {
    const same = this.s.roomModes.filter((x) => x.room === m.room && x.name.replace(/ \d+$/, "") === m.name).length;
    if (same) m.name = `${m.name} ${same + 1}`;
    this.store.change((s) => s.roomModes.push(m), this.t("rmode.added", m.name));
    this.go(m.id);
  }
  private drop(m: RoomMode) {
    this.go("");
    this.store.change((s) => { s.roomModes = s.roomModes.filter((x) => x.id !== m.id); }, this.t("rmode.removed", m.name));
  }
  private put(m: RoomMode, lamp: string, goal: Goal) { this.edit(m.id, (x) => { x.light[lamp] = goal; if ("off" in goal) x.candle = x.candle.filter((c) => c !== lamp); }); }
  private async take(m: RoomMode) {
    const look = await this.live!.look(lampsIn(this.inv, this.s, m.room).map((d) => d.id)).catch(() => undefined);
    if (!look || !Object.keys(look).length) { this.told(this.t("rmode.failed")); return; }
    this.edit(m.id, (x) => { Object.assign(x.light, look); x.candle = []; });
    this.told(this.t("rmode.now.taken"));
  }

  // ------------------------------------------------------------------ all of them, and a new one

  private picture(m: RoomMode, big = false) { return html`<tars-moment-pic ?small=${!big} .inv=${this.inv} .s=${this.s} .moment=${asMoment(m)} .marked=${big && this._lamp ? [this._lamp] : []} @lamp=${(e: CustomEvent<{ id: string }>) => (this._lamp = this._lamp === e.detail.id ? "" : e.detail.id)}></tars-moment-pic>`; }
  private card(m: RoomMode, sub: string, tap: () => void) {
    return html`<button class="pic tap" @click=${tap}><span class="im">${this.picture(m)}</span><span class="tx"><span class="disc">${modeIcon(m)}</span><span class="t"><b>${m.name}</b><small class="num">${sub}</small></span></span></button>`;
  }
  private list() {
    const t = this.t, sorted = this.s.rooms.flatMap((r) => this.s.roomModes.filter((m) => m.room === r.id));
    return html`<div class="wrap cascade"><header><h1 class="h">${t("rmode.title")}</h1><p class="lead">${t(this.rooms.length ? "rmode.lead" : "rmode.nolamps")}</p></header>
      ${this.rooms.length ? html`<div class="pics">${sorted.map((m) => this.card(m, `${this.room(m.room)}, ${endOf(m, t)}`, () => this.go(m.id)))}<button class="pic tap new" @click=${() => this.go("new")}><span class="round">${icon("plus")}</span><b>${t("rmode.new")}</b></button></div>` : nothing}</div>`;
  }
  private fresh() {
    const t = this.t;
    return html`<div class="wrap inner cascade"><header><h1 class="h">${t("rmode.new.title")}</h1><p class="lead">${t("rmode.new.lead")}</p></header>
      <section><h2 class="lab">${t("rmode.new.room")}</h2><div class="chips" role="radiogroup" aria-label=${t("rmode.new.room")}>${this.rooms.map((r) => html`<button class="chip" role="radio" aria-checked=${r.id === this._room} @click=${() => (this._room = r.id)}>${roomIcon(r.icon, 18)}${r.name}</button>`)}</div></section>
      <section><h2 class="lab">${t("rmode.new.ideas", this.room(this._room))}</h2><div class="pics">${ideas(this.inv, this.s, this._room, t).map((m) => this.card(m, upper(endOf(m, t)), () => this.add(m)))}</div></section></div>`;
  }

  // ------------------------------------------------------------------ one of them

  private lamp(m: RoomMode, d: Device) {
    const t = this.t, id = d.id, goal = m.light[id] ?? { off: true }, level = levelOf(goal), on = level > 0, open = this._lamp === id, colour = d.can === "color" || d.can === "gradient", white = colour || d.can === "temp", candle = m.candle.includes(id);
    const shade = "off" in goal ? {} : { ...(goal.kelvin ? { kelvin: goal.kelvin } : {}), ...(goal.rgb ? { rgb: goal.rgb } : {}) };
    const set = (v: number) => this.put(m, id, v < 1 ? { off: true } : fitting({ bri: Math.round(Math.min(100, v)), ...(Object.keys(shade).length ? shade : { kelvin: 2400 }) }, d.can));
    const paint = (to: { kelvin: number } | { rgb: Rgb }) => { this._wheel = this._wheel && "rgb" in to; this.edit(m.id, (x) => { x.light[id] = fitting({ bri: level || 40, ...to }, d.can); x.candle = x.candle.filter((c) => c !== id); }); };
    const rgb = rgbIn(goal), wheel = rgb ? hsOf(rgb) : { h: 28, s: 60 };
    return html`<div class="lampe ${open ? "open" : ""}"><div class="tile ${d.can ? "dims" : ""} ${on ? "on" : ""}" style="--k:${d.can ? level / 100 : 1};${flow(`set:${m.id}:${id}`, [cssFor(goal)])}"
        @pointerdown=${(e: PointerEvent) => d.can && drag(e, { move: (by) => set(level + by * 100), end: (by) => set(level + by * 100) })} @click=${() => { this._lamp = open ? "" : id; this._wheel = false; }}>
        <i class="fill"></i>${d.can ? html`<i class="grip"></i><span class="cover" role="slider" tabindex="0" aria-label=${t("rmode.lamp.level", nameOf(this.s, d))} aria-valuemin="0" aria-valuemax="100" aria-valuenow=${level} @keydown=${(e: KeyboardEvent) => { const by = stepOf(e); if (by) set(level + by); }}></span>` : nothing}
        <button class="ic" role="switch" aria-checked=${on} aria-label=${nameOf(this.s, d)} @click=${(e: Event) => { e.stopPropagation(); set(on ? 0 : d.can ? 40 : 100); }}><span class="disc">${icon(candle ? "candle" : "bulb")}</span></button>
        <span class="t"><b>${nameOf(this.s, d)}</b><small class="num">${!on ? t("rmode.lamp.off") : !d.can ? t("rmode.lamp.on") : candle ? t("rmode.lamp.candle", level) : `${level} %`}</small></span></div>
      ${open && on && white ? html`<div class="more"><div class="tones" role="radiogroup" aria-label=${t("rmode.tone")}>${WARMTHS.map(([k, name]) => html`<button role="radio" aria-checked=${!candle && !rgb && kelvinOf(goal) === k} style="--c:${cssOf(rgbOf({ k }))}" @click=${() => paint({ kelvin: k })}><i></i>${t(`rmode.tone.${name}`)}</button>`)}</div>
        ${d.candle || colour ? html`<div class="chips">${d.candle ? html`<button class="chip" aria-pressed=${candle} @click=${() => this.edit(m.id, (x) => { x.candle = candle ? x.candle.filter((c) => c !== id) : [...x.candle, id]; })}>${icon("candle", 17)}${t("rmode.candle")}</button>` : nothing}
          ${colour ? html`<button class="chip any" aria-expanded=${this._wheel} aria-pressed=${!!rgb} @click=${() => { this._wheel = !this._wheel; if (this._wheel && !rgb) paint({ rgb: AMBER }); }}>${rgb ? html`<i style="--c:${cssFor(goal)}"></i>` : icon("plus", 17)}${t("rmode.tone.any")}</button>` : nothing}</div>` : nothing}
        ${colour && this._wheel ? html`<tars-wheel .spots=${[wheel]} .names=${[t("rmode.tone.any")]} @pick=${(e: CustomEvent<Pick>) => paint({ rgb: rgbOf({ h: e.detail.h, s: e.detail.s }) })}></tars-wheel>` : nothing}</div>` : nothing}</div>`;
  }
  private stepper(text: string, less: () => void, more: () => void) { const t = this.t; return html`<span class="time"><button class="round" aria-label=${t("rmode.less")} @click=${less}>${icon("minus")}</button><b class="num" aria-live="polite">${text}</b><button class="round" aria-label=${t("rmode.more")} @click=${more}>${icon("plus")}</button></span>`; }
  private rule(on: boolean, title: string, sub: string, flip: () => void, more: unknown) {
    return html`<div class="card rule"><button class="r" role="switch" aria-checked=${on} @click=${flip}><span class="t"><b>${title}</b><small>${on ? sub : this.t("rmode.off")}</small></span><i class="sw"></i></button>${on ? more : nothing}</div>`;
  }
  private one(m: RoomMode) {
    const t = this.t, id = m.id, lamps = lampsIn(this.inv, this.s, m.room), sense = senses(this.inv, this.s, m.room), step = (v: number, by: number) => Math.min(240, Math.max(1, v + by * ((by < 0 ? v > 5 : v >= 5) ? 5 : 1)));
    return html`<div class="wrap inner edit">
      <div class="see"><div class="shot">${this.picture(m, true)}</div>
        <div class="so"><span class="disc on">${modeIcon(m)}</span><p><b>${m.name}</b>${this.room(m.room)}: ${lightOf(m, this.name, t)}. ${sense ? t(m.motion === "ignore" ? "rmode.still" : "rmode.comes") : nothing} <span class="num">${upper(endOf(m, t))}.</span></p></div>
        <div class="two">${this.real ? html`<button class="btn" aria-pressed=${this._tries} @click=${() => { if (this._tries) { this.restore(); return; } void this.real!.play(m).then((ok) => { if (ok) this._tries = true; else this.told(t("rmode.failed")); }); }}>${icon(this._tries ? "undo" : "play", 18)}${t(this._tries ? "rmode.try.back" : "rmode.try")}</button>` : nothing}<button class="btn" @click=${() => this.drop(m)}>${icon("trash", 18)}${t("rmode.remove")}</button></div></div>
      <div class="ask cascade">
        <section><label><span class="lab">${t("rmode.name")}</span><input class="field" maxlength="80" autocomplete="off" .value=${m.name} @input=${(e: Event) => { const v = (e.target as HTMLInputElement).value.trim(); if (v) this.edit(id, (x) => { x.name = v; }); }} @blur=${(e: Event) => { (e.target as HTMLInputElement).value = this.s.roomModes.find((x) => x.id === id)?.name ?? ""; }}></label>
          <div class="signs" role="radiogroup" aria-label=${t("rmode.icon")}>${MODE_ICONS.map((i, n) => html`<button class="round" role="radio" aria-checked=${m.icon === i} aria-label=${`${t("rmode.icon")} ${n + 1}`} @click=${() => this.edit(id, (x) => { x.icon = i; })}>${icon(i)}</button>`)}</div></section>
        <section><h2 class="q">${t("rmode.ask.light")}</h2><div class="lampen">${lamps.map((d) => this.lamp(m, d))}</div>${this.live ? html`<button class="btn small auto" @click=${() => void this.take(m)}>${icon("bulb", 17)}${t("rmode.now")}</button>` : nothing}</section>
        ${sense ? html`<section><h2 class="q">${t("rmode.ask.motion")}</h2><div class="seg" role="radiogroup" aria-label=${t("rmode.ask.motion")}>${(["ignore", "use"] as const).map((v) => html`<button role="radio" aria-checked=${m.motion === v} @click=${() => this.edit(id, (x) => { x.motion = v; })}>${t(`rmode.motion.${v}`)}</button>`)}</div><p class="note">${t(`rmode.motion.${m.motion}.note`)}</p></section>` : nothing}
        <section><h2 class="q">${t("rmode.ask.end")}</h2><div class="stack">
          ${sense ? this.rule(!!m.empty, t("rmode.empty"), t("rmode.empty.sub"), () => this.edit(id, (x) => { if (x.empty) delete x.empty; else x.empty = sense === "presence" ? 5 : 20; }), this.stepper(t("rmode.minutes", m.empty ?? 0), () => this.edit(id, (x) => { x.empty = step(x.empty ?? 5, -1); }), () => this.edit(id, (x) => { x.empty = step(x.empty ?? 5, 1); }))) : nothing}
          ${this.rule(m.until !== undefined, t("rmode.until"), t("rmode.until.sub"), () => this.edit(id, (x) => { if (x.until === undefined) x.until = 360; else delete x.until; }), this.stepper(clock(m.until ?? 0), () => this.edit(id, (x) => { x.until = ((x.until ?? 0) + 1410) % 1440; }), () => this.edit(id, (x) => { x.until = ((x.until ?? 0) + 30) % 1440; })))}</div>
          <p class="note">${sense === "motion" && m.motion === "ignore" && m.empty && m.empty < 15 ? t("rmode.still.note") : t("rmode.end.note")}</p></section>
        <p class="hint calm">${icon("button")}<span><b>${t("rmode.switch")}</b> ${t("rmode.switch.sub", m.name)}</span></p>
      </div></div>`;
  }
  render() {
    const m = this.s.roomModes.find((x) => x.id === this.open);
    return m ? this.one(m) : this.open === "new" && this.rooms.length ? this.fresh() : this.list();
  }
  static styles = [style, motion, tiles, css`
    :host { display: block; container-type: inline-size; } .wrap { display: grid; gap: 22px; align-content: start; } .inner { margin-top: 14px; } header { display: grid; gap: 12px; max-width: 46em; }
    .pics { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 250px), 1fr)); gap: 14px; } .pic { display: grid; grid-template-rows: auto 1fr; border-radius: 26px; overflow: hidden; background: var(--row); box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .2); text-align: left; transition: transform .5s var(--spring), background-color .24s; } /* the picture is a window in the card, as with extras, so the card is seen all the way round it */ .im { display: block; margin: 8px 8px 0; border-radius: 19px; overflow: hidden; } .im tars-moment-pic { height: 150px; pointer-events: none; } .tx { display: flex; align-items: center; gap: 12px; padding: 13px 14px 14px; } .tx .t { flex: 1; line-height: 1.3; } .tx b { display: block; font-weight: 500; font-size: 15.5px; overflow-wrap: anywhere; } .tx small { display: block; margin-top: 2px; font-size: 13px; color: var(--dim); text-wrap: pretty; }
    .new { grid-template-rows: none; place-content: center; justify-items: center; gap: 12px; min-height: 226px; background: rgba(255, 255, 255, .03); box-shadow: inset 0 0 0 1.5px rgba(242, 239, 233, .3); } .new b { font-weight: 500; font-size: 15.5px; } .new .round { width: 52px; height: 52px; }
    .edit { gap: 26px; } .see { display: grid; gap: 14px; align-content: start; } .shot { border-radius: 26px; overflow: hidden; height: clamp(210px, 44cqw, 330px); box-shadow: 0 0 0 1px rgba(255, 255, 255, .09); } .shot tars-moment-pic { height: 100%; } .so { display: flex; gap: 14px; align-items: flex-start; } .so p { line-height: 1.5; color: var(--dim); text-wrap: pretty; overflow-wrap: anywhere; } .so b { display: block; color: var(--text); font-weight: 500; font-size: 17px; } .two { display: flex; gap: 8px; } .two .btn { min-height: 46px; padding: 0 14px; } .two [aria-pressed="true"] { background: var(--text); color: var(--ink); }
    .ask { display: grid; gap: 30px; align-content: start; } .ask section { display: grid; gap: 12px; } .q { font-size: 20px; font-weight: 450; letter-spacing: -.02em; line-height: 1.2; } .signs { display: grid; grid-template-columns: repeat(5, 44px); gap: 8px; } .signs .round { width: auto; height: auto; aspect-ratio: 1; } .signs [aria-checked="true"] { background: var(--text); color: var(--ink); } .auto { justify-self: start; gap: 8px; }
    .lampen { display: grid; gap: 8px; } .lampe .tile { padding: 9px 14px 9px 5px; gap: 6px; } .ic { position: relative; width: 44px; height: 44px; display: grid; place-items: center; border-radius: 50%; flex: none; } .tile .cover { pointer-events: none; } .lampe.open .tile { box-shadow: inset 0 0 0 2px var(--text); }
    .more { display: grid; gap: 12px; padding: 12px 6px 8px; animation: rise .4s var(--out); } .tones { display: flex; justify-content: space-between; max-width: 340px; } .tones button { display: grid; justify-items: center; gap: 5px; width: 56px; padding: 4px 0; font-size: 12px; color: var(--dim); border-radius: 12px; } .tones i { width: 32px; height: 32px; border-radius: 50%; background: var(--c); transition: box-shadow .3s; } .tones [aria-checked="true"] { color: var(--text); } .tones [aria-checked="true"] i { box-shadow: 0 0 0 3px var(--bg), 0 0 0 5px var(--text); } .any i { width: 16px; height: 16px; border-radius: 50%; background: var(--c); } .more tars-wheel { width: min(100%, 300px); justify-self: center; }
    .rule { padding: 5px; border-radius: 20px; display: flex; flex-wrap: wrap; align-items: center; } .rule .r { background: none !important; flex: 1 1 240px; padding: 8px 12px; } .rule .time { margin: 0 8px 6px auto; } .time { display: flex; align-items: center; gap: 4px; } .time b { min-width: 76px; text-align: center; font-size: 18px; font-weight: 450; letter-spacing: -.02em; } .time .round { background: var(--row-hi); }
    @container (min-width: 520px) { .signs { grid-template-columns: repeat(10, minmax(0, 44px)); } }
    @container (min-width: 860px) { .edit { grid-template-columns: minmax(0, 1.08fr) minmax(0, 1fr); gap: 40px; } .see { position: sticky; top: 14px; } .pics { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
    @media (hover: hover) and (pointer: fine) { .pic:hover { background: var(--row-hi); } .new:hover { background: rgba(255, 255, 255, .07); } }
  `];
}
if (!customElements.get("tars-room-modes")) customElements.define("tars-room-modes", TarsRoomModes);
