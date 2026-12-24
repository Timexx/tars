// <tars-timer>: when a device goes off by itself. One tap for the usual times, a slider for every other.
import { LitElement, css, html, nothing } from "lit";
import { keyed } from "lit/directives/keyed.js";
import type { HomeDevice } from "../core/home";
import type { Say } from "../core/texts";
import { motion } from "../ui/motion";
import "../ui/slide";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";
import { hm } from "./parts";

const USUAL = [30, 60, 120], LONGEST = 720;
/** How long each running timer was when this page saw it first, for the line that runs out. */
const whole = new Map<string, number>();

export const lasting = (t: Say, min: number) => {
  const h = Math.floor(min / 60), m = min % 60;
  return !h ? t("timer.min", m) : m ? t("timer.hm", h, m) : t("timer.h", h);
};
/** As the two clocks on the page say it: at 07:51 it is 95 minutes until 09:26, whatever the seconds are. */
export const minutesTo = (end: string, now: Date) => Math.max(0, Math.floor(Date.parse(end) / 60_000) - Math.floor(now.getTime() / 60_000));

export class TarsTimer extends LitElement {
  static properties = { ctx: { attribute: false }, device: { attribute: false }, _own: { state: true }, _busy: { state: true } };
  ctx!: Ctx;
  device!: HomeDevice;
  /** the time on the slider, while it is open */
  private _own?: number;
  private _busy = false;

  private get on() { const s = this.ctx.states[this.device.entities.main]?.state ?? "off"; return !["off", "standby", "unavailable", "unknown"].includes(s); }
  private async set(minutes: number | null) {
    if (this._busy) return;
    const { ctx, device: d } = this, { t } = ctx;
    this._busy = true;
    try {
      // a time for something that is off switches it on first, in the name of the person
      if (minutes && !this.on && !(d.kind === "media" ? await ctx.hand.do("media_player.turn_on", [d.entities.main], {}, "on") : await ctx.hand.turn([d.entities.main], true))) return;
      await ctx.ask({ type: "tars/home/timer", device: d.id, minutes });
      this._own = undefined;
      ctx.told(minutes ? t("timer.done", d.name, hm(new Date(Date.now() + minutes * 60_000), ctx.lang)) : t("timer.stopped", d.name));
    } catch { ctx.told(t("home.failed")); } finally { this._busy = false; }
  }
  private running(end: string) {
    const { t, now, lang } = this.ctx, left = minutesTo(end, now), first = whole.get(end) ?? Math.max(left, 1);
    whole.set(end, first);
    return html`<div class="card run"><p><b class="num">${t("timer.off", hm(end, lang))}</b><span class="num">${t("timer.left", lasting(t, Math.max(1, left)))}</span></p>
      <i class="drain" style="--k:${Math.min(1, left / first).toFixed(3)}"></i>
      <div class="acts"><button class="btn small" ?disabled=${this._busy || left > LONGEST - 15} @click=${() => this.set(left + 15)}>${t("timer.more")}</button><button class="btn small" ?disabled=${this._busy} @click=${() => this.set(null)}>${t("timer.stop")}</button></div></div>`;
  }
  private choose() {
    const { t } = this.ctx, on = this.on, own = this._own, title = t(on ? "timer.after" : "timer.start");
    return html`<div class="choose"><span class="lab">${title}</span><div class="chips" role="group" aria-label=${title}>${USUAL.map((m) => html`<button class="chip num" ?disabled=${this._busy} @click=${() => this.set(m)}>${lasting(t, m)}</button>`)}
        <button class="chip" aria-expanded=${own !== undefined} aria-pressed=${own !== undefined} @click=${() => (this._own = own === undefined ? 90 : undefined)}>${t("timer.other")}</button></div>
      ${own === undefined ? nothing : html`<div class="own"><tars-slide data-slide .min=${5} .max=${480} .step=${5} .value=${own} label=${t("timer.slide")} text=${lasting(t, own)} track="linear-gradient(90deg, var(--warm-bg), rgba(255, 190, 122, .55))" @slide=${(e: CustomEvent<number>) => (this._own = e.detail)}></tars-slide>
        <button class="btn pri num" ?disabled=${this._busy} @click=${() => this.set(own)}>${t(on ? "timer.set" : "timer.set.on", lasting(t, own))}</button></div>`}</div>`;
  }
  render() {
    const end = this.ctx.home.timers[this.device.id];
    return keyed(!!end, end ? this.running(end) : this.choose());
  }
  static styles = [style, motion, css`
    :host { display: block; } .run, .choose, .own { animation: come .5s var(--out) backwards; }
    .run { display: grid; gap: 14px; padding: 18px 20px; } p { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 2px 14px; } p b { font-size: 22px; font-weight: 450; letter-spacing: -.03em; } p span { color: var(--dim); }
    /* the time runs out like light that ebbs away */
    .drain { display: block; height: 4px; border-radius: 2px; background: rgba(255, 255, 255, .1); overflow: hidden; } .drain::before { content: ""; display: block; height: 100%; border-radius: inherit; background: linear-gradient(90deg, rgba(255, 190, 122, .35), var(--warm)); transform-origin: 0 50%; transform: scaleX(var(--k)); transition: transform 1.4s var(--out); }
    .acts { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; } .chips { margin-top: 8px; } .own { display: grid; gap: 12px; margin-top: 14px; }
  `];
}
if (!customElements.get("tars-timer")) customElements.define("tars-timer", TarsTimer);
declare global { interface HTMLElementTagNameMap { "tars-timer": TarsTimer } }
