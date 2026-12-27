// <tars-dock>: one place for everything about light in a room. It works on the marked lamps, or on the whole room.
import { LitElement, css, html, nothing } from "lit";
import { keyed } from "lit/directives/keyed.js";
import { lampsOf, type HomeDevice, type HomeRoom } from "../core/home";
import { lampNow, type Lamp } from "../core/live";
import type { Say } from "../core/texts";
import { FIRST, alike, isWhite, toneCss, use, type Place, type Tone } from "../core/tone";
import { icon } from "../ui/icons";
import { flow, flows, motion, move, painted } from "../ui/motion";
import "../ui/sheet";
import "../ui/slide";
import { style } from "../ui/style";
import "../ui/wheel";
import type { Pick, Spot } from "../ui/wheel";
import type { Ctx } from "./ctx";
import { drag, stepOf } from "./drag";
import { dimmer, isLit, lightOff, lightOn, mains, percent, switchRooms, whole } from "./parts";

export const toneName = (tone: Tone, t: Say) => isWhite(tone) ? t(tone.k < 2400 ? "tone.warm" : tone.k < 3300 ? "tone.cosy" : tone.k < 4800 ? "tone.neutral" : "tone.cool")
  : t(tone.h < 14 || tone.h >= 345 ? "tone.red" : tone.h < 42 ? "tone.orange" : tone.h < 70 ? "tone.yellow" : tone.h < 155 ? "tone.green" : tone.h < 195 ? "tone.turquoise" : tone.h < 255 ? "tone.blue" : tone.h < 290 ? "tone.violet" : "tone.pink");
const takes = (l: Lamp, tone: Tone) => l.reach && (isWhite(tone) ? !!l.whites || l.colored : l.colored);
const spotOf = (l: Lamp): Spot => (l.tone && !isWhite(l.tone) ? { h: l.tone.h, s: l.tone.s } : { h: 32, s: l.tone ? Math.max(8, Math.min(70, (6500 - l.tone.k) / 60)) : 30 });

export class TarsDock extends LitElement {
  static properties = { ctx: { attribute: false }, room: { attribute: false }, marked: { attribute: false }, _new: { state: true }, _row: { state: true }, _tone: { state: true } };
  ctx!: Ctx;
  room!: HomeRoom;
  marked: string[] = [];
  private _new = false;
  private _tone?: Tone;
  private _row?: Place[];
  private back?: () => Promise<void>;
  private timer = 0;

  private get lamps(): { d: HomeDevice; now: Lamp }[] {
    const all = lampsOf(this.ctx.home, this.room.id);
    return (this.marked.length ? all.filter((d) => this.marked.includes(d.id)) : all).map((d) => ({ d, now: lampNow(d, this.ctx.states) }));
  }
  private get name() { const { t } = this.ctx, l = this.lamps; return !this.marked.length ? t("dock.room") : l.length === 1 ? l[0].d.name : t("dock.n", l.length); }
  willUpdate(changed: Map<string, unknown>) {
    if (changed.has("room") && (changed.get("room") as HomeRoom | undefined)?.tones !== this.room.tones) this._row = undefined;
    // the last mark is gone: everything that was changed is one step to take back
    const before = changed.get("marked") as string[] | undefined;
    if (before?.length && !this.marked.length) this.finish();
  }
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); this.finish(); }

  /** Remember how it was, before the first change. */
  private begin() { clearTimeout(this.timer); this.back ??= this.ctx.hand.before(whole(this.lamps.map((l) => l.d))); }
  /** With marks the way back is offered at the end, without at once. What follows quickly belongs together. */
  private did() {
    if (this.marked.length) return;
    this.ctx.told(this.ctx.t("dock.changed", this.room.name), this.back);
    this.timer = window.setTimeout(() => (this.back = undefined), 4000);
  }
  private finish() {
    if (this.back && this.ctx) { const n = this.past.length; this.ctx.told(this.ctx.t("dock.changed", n === 1 ? this.past[0] : this.ctx.t("dock.n", n)), this.back); }
    this.back = undefined;
  }
  private past: string[] = [];
  private height = 0;
  updated() {
    if (this.marked.length) this.past = this.lamps.map((l) => l.d.name);
    // the wheel comes and goes: the dock grows and shrinks to its new size
    const el = this.renderRoot.querySelector<HTMLElement>(".dock")!, to = el.offsetHeight, from = this.height;
    this.height = to;
    if (from && Math.abs(from - to) > 40) {
      move(el, [{ height: `${from}px`, overflow: "hidden" }, { height: `${to}px`, overflow: "hidden" }]);
      move(this.renderRoot.querySelector(".wheel"), [{ opacity: 0, transform: "scale(.7) rotate(-24deg)" }, { opacity: 1, transform: "none" }], { duration: 560 });
    }
  }

  private power(on: boolean) {
    const lamps = this.lamps.map((l) => l.d);
    if (!this.marked.length) { if (on) lightOff(this.ctx, lamps, this.ctx.t("room.off.done", this.room.name)); else void switchRooms(this.ctx, lamps, true); return; }
    this.begin();
    if (on) void this.ctx.hand.turn(mains(this.lamps.filter((l) => l.now.on).map((l) => l.d)), false); else void lightOn(this.ctx, lamps);
  }
  private grab(e: PointerEvent) {
    const dim = dimmer(() => this.ctx, `dock:${this.room.id}`, this.lamps);
    if (dim.none) return;
    this.begin();
    drag(e, { move: (by) => dim.to(dim.start + by * 100), end: (by) => { dim.to(dim.start + by * 100, true); this.did(); } }, 3);
  }
  private key(e: KeyboardEvent) {
    const by = stepOf(e), dim = dimmer(() => this.ctx, `dock:${this.room.id}`, this.lamps);
    if (by && !dim.none) { this.begin(); dim.to(dim.start + by, true); this.did(); }
  }
  private paint(tone: Tone, end = true) {
    // who is on gets the colour. If all are off, all of them go on.
    const can = this.lamps.filter((l) => takes(l.now, tone)), lit = can.filter((l) => l.now.on), ids = mains((lit.length ? lit : can).map((l) => l.d));
    if (!ids.length) return;
    this.begin(); this.ctx.hand.slide(`tone:${this.room.id}`, ids, { tone }, end);
    if (end) this.did();
  }
  private keep(tone: Tone) {
    const row = use(this._row ?? this.row, tone);
    this._row = row;
    this.ctx.ask({ type: "tars/home/tones", room: this.room.id, tones: row }).catch(() => {});
  }
  private get row(): Place[] { return this.room.tones.length ? this.room.tones : FIRST; }
  private strip(e: CustomEvent<Pick>, d: HomeDevice) {
    const { i, h, s, end } = e.detail;
    this.begin(); this.ctx.hand.slide(`part:${d.segments![i]}`, [d.segments![i]], { tone: { h, s } }, end);
  }

  render() {
    const { t, states } = this.ctx, lamps = this.lamps, live = lamps.filter((l) => l.now.reach), on = live.filter((l) => l.now.on), dims = on.filter((l) => l.now.dims);
    const level = dims.length ? Math.round(dims.reduce((a, l) => a + l.now.level, 0) / dims.length) : on.length ? 100 : 0, colors = on.flatMap((l) => l.now.colors);
    const everyone = lampsOf(this.ctx.home, this.room.id).map((d) => lampNow(d, states)), row = (this._row ?? this.row).filter((x) => everyone.some((l) => takes(l, x))), tones = live.some((l) => l.now.colored || l.now.whites), one = lamps.length === 1 && this.marked.length ? lamps[0] : undefined, parts = one?.now.on ? one.d.segments : undefined;
    const current = on.length && on.every((l) => l.now.colors.length < 2 && l.now.tone && on[0].now.tone && alike(l.now.tone, on[0].now.tone)) ? on[0].now.tone : undefined;
    // for the whole room the button is where the room is on its way to
    const lit = this.marked.length ? on.length > 0 : lamps.some((l) => isLit(this.ctx, l.d));
    return html`<div part="dock" class="dock ${parts?.length ? "strip" : ""}">
      <div class="who">${keyed(this.name, html`<b class="swap">${this.name}</b>`)}${one && (one.now.effects.length || this.ctx.home.why[one.d.id]) ? html`<button class="round more" aria-label=${t("dock.more", one.d.name)} title=${t("dock.more", one.d.name)} @click=${() => this.ctx.show(one.d.id)}>${icon("tune", 18)}</button>` : nothing}${this.marked.length ? html`<button class="chip" @click=${() => this.dispatchEvent(new Event("done"))}>${t("dock.done")}</button>` : nothing}</div>
      <div class="main"><button class="pw ${lit ? "on" : ""}" ?disabled=${!live.length} aria-label=${t(lit ? "dock.off" : "dock.on")} @click=${() => this.power(lit)}>${icon("power", 22)}</button>
        ${live.some((l) => l.now.dims) ? html`<div class="bar ${on.length ? "on" : ""} ${level >= 64 ? "high" : ""}" data-slide role="slider" tabindex="0" aria-label=${`${t("dock.level")}: ${this.name}`} aria-valuemin="0" aria-valuemax="100" aria-valuenow=${level} aria-valuetext=${percent(level)} style="--k:${level / 100};${flow(`dock:${this.room.id}`, colors)}" @pointerdown=${this.grab} @keydown=${this.key}><i class="f"></i><i class="g"></i><span class="num">${on.length ? percent(level) : t("room.off")}</span></div>` : nothing}</div>
      ${parts?.length ? html`<div class="wheel"><tars-wheel .spots=${parts.map((id) => spotOf(lampNow({ ...one!.d, segments: undefined, entities: { main: id } }, states)))} .names=${parts.map((_, i) => t("tone.part", i + 1))} @pick=${(e: CustomEvent<Pick>) => this.strip(e, one!.d)}></tars-wheel></div>` : nothing}
      ${tones ? html`<div class="tones" role="group" aria-label=${t("dock.tones")}>${row.map((x) => html`<button class="tone ${current && alike(current, x) ? "is" : ""}" style="--c:${toneCss(x)}" aria-label=${toneName(x, t)} ?disabled=${!live.some((l) => takes(l.now, x))} @click=${() => { this.paint(x); this.keep(x); }}></button>`)}
        <button class="tone plus" aria-label=${t("dock.new")} @click=${() => { this._tone = current; this._new = true; }}>${icon("plus", 18)}</button></div>` : nothing}
    </div>${this._new ? this.fresh(live) : nothing}`;
  }
  /** A new colour. It shows on the lamps at once and gets its place in the row when the sheet is closed. */
  private fresh(live: { now: Lamp }[]) {
    const { t } = this.ctx, whites = live.flatMap((l) => (l.now.whites ? [l.now.whites] : [])), low = Math.min(...whites.map((w) => w[0])), high = Math.max(...whites.map((w) => w[1])), tone = this._tone;
    const set = (x: Tone, end: boolean) => { this._tone = x; this.paint(x, end); };
    return html`<tars-sheet .heading=${t("dock.new")} .sub=${this.name} .label=${t("nav.close")} @close=${() => { this._new = false; if (this._tone && !this.row.some((x) => alike(x, this._tone!))) this.keep(this._tone); }}><div class="new">
      ${live.some((l) => l.now.colored) ? html`<tars-wheel .spots=${tone && !isWhite(tone) ? [tone] : [{ h: 32, s: 0 }]} .names=${[t("tone.wheel")]} @pick=${(e: CustomEvent<Pick>) => set({ h: e.detail.h, s: e.detail.s }, e.detail.end)}></tars-wheel>` : nothing}
      ${whites.length ? html`<section><h3 class="lab">${t("tone.white")}</h3><tars-slide data-slide .min=${Math.round(low / 100) * 100} .max=${Math.round(high / 100) * 100} .step=${100} .value=${tone && isWhite(tone) ? tone.k : 2700} label=${t("tone.white")} text=${tone && isWhite(tone) ? toneName(tone, t) : ""} track=${`linear-gradient(90deg, ${[0, .33, .66, 1].map((x) => toneCss({ k: low + (high - low) * x })).join(", ")})`} @slide=${(e: CustomEvent<number>) => set({ k: e.detail }, true)}></tars-slide></section>` : nothing}</div></tars-sheet>`;
  }
  static styles = [style, motion, css`
    :host { display: block; container-type: inline-size; } .swap { animation: focus .4s var(--out); } .who .chip, .who .round { animation: come .4s var(--out) backwards; }
    .dock { display: grid; gap: 12px; padding: 14px; border-radius: 26px; background: #2a2825; box-shadow: var(--edge), 0 -8px 40px rgba(0, 0, 0, .4); }
    .who { display: flex; align-items: center; justify-content: space-between; gap: 10px; min-height: 28px; padding: 0 4px; } .who b { font-weight: 500; overflow-wrap: anywhere; line-height: 1.25; } .who b { flex: 1; } .who .chip { margin: -4px -4px -4px 0; } .more { width: 40px; height: 40px; margin: -6px 0; }
    .main { display: flex; gap: 10px; } .pw { width: 52px; height: 52px; border-radius: 50%; display: grid; place-items: center; background: var(--row); flex: none; transition: transform .5s var(--spring), background-color .4s, color .4s; } .pw:active { transform: scale(.92); transition-duration: .12s; } .pw.on { background: var(--warm-bg); color: var(--warm); } .pw:disabled { opacity: .4; }
    .bar { position: relative; flex: 1; height: 52px; border-radius: 28px; background: var(--row); overflow: hidden; isolation: isolate; touch-action: pan-y; cursor: ew-resize; transition: ${flows}; display: flex; align-items: center; } .bar .num { position: absolute; left: calc(100% - 70px); width: 52px; text-align: right; transition: left .6s var(--spring); font-size: 14.5px; font-weight: 500; text-shadow: 0 1px 6px rgba(0, 0, 0, .5); }
    .high .num { left: 20px; text-align: left; } .f { position: absolute; z-index: -1; inset: 0 auto 0 0; width: calc(var(--k) * 100%); opacity: 0; transition: width .75s var(--out), opacity .5s; } .f::before { content: ""; position: absolute; inset: 0; background: ${painted}; opacity: .62; } .on > .f { opacity: 1; } .g { position: absolute; top: 16px; bottom: 16px; left: max(10px, calc(var(--k) * 100% - 12px)); width: 4px; border-radius: 2px; background: rgba(255, 255, 255, .85); transition: left .75s var(--out), scale .4s var(--spring); } .bar:not(.on) .g { opacity: .35; } .drags .f, .drags .g { transition: none; } .drags .g { scale: 1.3 1.25; }
    .tones { display: flex; justify-content: space-between; gap: 6px; } .tone { --out: 3px; position: relative; flex: 0 1 calc(40px + 2 * var(--out)); height: 44px; margin: -2px calc(-1 * var(--out)); display: grid; place-items: center; } .tone:focus-visible { outline-offset: 0; } .tone::before { content: ""; position: absolute; width: min(34px, calc(100% - 2 * var(--out))); aspect-ratio: 1; border-radius: 50%; background: var(--c, var(--row)); box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .16); transition: scale .5s var(--spring), background-color .5s; } .tone:active::before { scale: .82; transition-duration: .12s; } .tone.is::after { content: ""; position: absolute; width: min(42px, calc(100% + 6px - 2 * var(--out))); aspect-ratio: 1; border-radius: 50%; border: 2px solid var(--text); animation: ring .5s var(--spring); } @keyframes ring { from { opacity: 0; scale: .7; } } .tone:disabled { opacity: .25; cursor: default; } .tone svg { position: relative; }
    .wheel { padding: 4px 0; } .wheel tars-wheel { max-width: 228px; margin: 0 auto; } .new { display: grid; gap: 26px; padding-top: 6px; }
    /* the row of colours never gives way: beside the rest only where all of it fits, else below */
    @container (min-width: 480px) { .dock:not(.strip) { grid-template-columns: fit-content(200px) minmax(0, 1fr); align-items: center; column-gap: 18px; } .dock:not(.strip) .tones { grid-column: 1 / -1; } }
    @container (min-width: 620px) { .dock { gap: 18px; padding: 14px 18px; } .strip { grid-template-columns: minmax(0, 1fr) 220px; align-items: center; } .strip .wheel { grid-column: 2; grid-row: 1 / 4; } }
    @container (min-width: 840px) { .dock:not(.strip) { grid-template-columns: fit-content(200px) minmax(180px, 1fr) max-content; } .dock:not(.strip) .tones { grid-column: auto; gap: 4px; } .dock:not(.strip) .tone { --out: 2px; flex: 0 0 calc(38px + 2 * var(--out)); } }
  `];
}
customElements.define("tars-dock", TarsDock);
