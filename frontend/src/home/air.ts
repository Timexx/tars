// <tars-air>: the content of the sheet about the air of one room, or of outside: both values with their past, what would
// help, what is open, what heats, and who measured it. Also what the climate page shares with it.
import { LitElement, css, html, nothing } from "lit";
import { airOf, outsideOf, tipOf, type Air, type Source, type Tip } from "../core/air";
import { DAY, WEEK, coming, past } from "../core/history";
import { roomNamed, type HomeDevice } from "../core/home";
import type { Key } from "../core/texts";
import "../ui/duo";
import { icon, type IconName } from "../ui/icons";
import { motion } from "../ui/motion";
import { style } from "../ui/style";
import { band, bandStyle } from "./band";
import type { Ctx } from "./ctx";
import { climateOf, controls, degrees, deviceSub, stateWords, switchOn, target, when } from "./device";
import { percent } from "./parts";

export const damp = (v: number) => percent(Math.round(v));
export const keysOf = (at: Source) => [at.temperature, at.humidity].filter((k): k is string => !!k);

const upper = (s: string, lang: string) => s.charAt(0).toLocaleUpperCase(lang) + s.slice(1);
const MARK: Record<Tip["is"], IconName> = { heat: "open", cold: "open", damp: "open", wet: "contact", cool: "open", shut: "contact", dry: "water" };
/** What would help, and why. `bare`: without the name of the room, where it stands above. */
export function tipWords(ctx: Ctx, tip: Tip, out?: Air, bare = false): { mark: IconName; title: string; why: string } {
  const { t, lang } = ctx, { is, air, open } = tip, name = air.room.name, cold = out?.warm === undefined ? "" : degrees(lang, out.warm), wet = air.damp === undefined ? "" : damp(air.damp);
  const say = { heat: [open?.d.name ?? "", open ? when(ctx, open.since) : ""], cold: [open?.d.name ?? "", open ? when(ctx, open.since) : "", cold], damp: [wet], wet: [], cool: [air.warm === undefined ? "" : degrees(lang, air.warm), cold], shut: [cold], dry: [wet] }[is];
  return { mark: MARK[is], title: bare ? upper(t(`climate.tip.${is}`, "").replace(/^:\s*/, ""), lang) : t(`climate.tip.${is}`, name), why: t(is === "damp" && (out?.damp === undefined || out.warm === undefined) ? "climate.tip.damp.only" : (`climate.tip.${is}.why` as Key), ...say) };
}
/** One that heats or cools, with its target. A touch beside the buttons opens it. */
export function heatCard(ctx: Ctx, d: HomeDevice, withRoom = true) {
  const { home, t } = ctx, c = climateOf(ctx, d);
  return html`<article class="card heat"><button class="all" aria-label=${d.name} @click=${() => ctx.show(d.id)}></button>
    <div class="who"><span class="disc ${c.on ? "on" : ""}">${icon("climate")}</span><span><b>${d.name}</b><small>${[withRoom ? roomNamed(home, d.room) : "", stateWords(ctx, d)].filter(Boolean).join(" · ")}</small></span></div>
    ${!c.reach ? nothing : c.on ? target(ctx, d) : html`<div class="start"><button class="btn small" aria-label=${`${t("climate.on")}: ${d.name}`} @click=${() => void switchOn(ctx, d)}>${icon("power", 18)}${t("climate.on")}</button></div>`}</article>`;
}
export const heatStyle = css`
  .heat { position: relative; display: flex; flex-wrap: wrap; align-content: space-between; align-items: center; gap: 14px; }
  .all { position: absolute; inset: 0; border-radius: inherit; } .all:focus-visible { outline-offset: -3px; }
  /* a touch beside the buttons opens the sheet */
  .who, .target, .start { position: relative; pointer-events: none; } .target button, .start button { pointer-events: auto; }
  .who { display: flex; align-items: center; gap: 12px; flex: 1 1 150px; line-height: 1.3; } .target, .start { margin: 0 auto; } .who b { display: block; font-weight: 500; overflow-wrap: anywhere; } .who small { display: block; font-size: 12.5px; color: var(--dim); }
  .start { display: flex; justify-content: center; align-items: center; min-height: 44px; } .start .btn { gap: 8px; }
`;
/** Heading and the line below it. */
export function airHead(ctx: Ctx, room: string): [string, string] {
  const { home, t } = ctx;
  if (room) return [roomNamed(home, room), t("home.tab.climate")];
  return [t("climate.outside"), home.outside?.room ? roomNamed(home, home.outside.room) : t("climate.report")];
}

export class TarsAir extends LitElement {
  static properties = { ctx: { attribute: false }, room: {}, _span: { state: true } };
  ctx!: Ctx;
  /** "" is outside */
  room = "";
  private _span = DAY;
  private draw = () => this.requestUpdate();

  private row(d: HomeDevice, sub: string, mark: IconName) {
    return html`<button class="r" @click=${() => this.ctx.show(d.id)}><span class="disc">${icon(mark)}</span><span class="t"><b>${d.name}</b><small>${sub}</small></span>${icon("chevron", 18)}</button>`;
  }
  render() {
    const { ctx } = this, { home, states, t, lang, ask, now } = ctx, out = outsideOf(home, states), place = home.rooms.find((r) => r.id === this.room);
    const here = place ? airOf(home, states, place) : undefined, air: Air | undefined = here ?? (place ? undefined : out);
    if (!air) return html`<p class="note">${t("dev.lost.hint")}</p>`;
    const keys = keysOf(air), line = past(ask, keys, now.getTime(), this.draw, this._span), tip = here && tipOf(home, states, here, out, now.getTime()), words = tip && tipWords(ctx, tip, out, true);
    const day = place && home.band ? home.air[place.id] : undefined, garden = !place && home.outside?.room ? home.devices.filter((d) => d.room === home.outside!.room && (d.entities.temperature || d.entities.humidity)) : [];
    const by = (here?.by ?? garden).filter((d) => d.kind !== "climate"), drawn = keys.some((k) => line(k)), waits = coming(keys, this._span);
    return html`
      <tars-duo .wish=${{ t, lang, waits, degrees: (v: number) => degrees(lang, v), percent: damp, warm: air.temperature ? { now: air.warm, line: line(air.temperature) } : undefined, damp: air.humidity ? { now: air.damp, line: line(air.humidity) } : undefined }}></tars-duo>
      ${drawn || waits || this._span !== DAY ? html`<div class="chips two" role="radiogroup" aria-label=${t("climate.stretch")}>${([[DAY, "climate.day"], [WEEK, "climate.week"]] as const).map(([span, key]) => html`<button class="chip" role="radio" aria-checked=${this._span === span} @click=${() => (this._span = span)}>${t(key)}</button>`)}</div>` : nothing}
      ${words ? html`<div class="card tip"><span class="disc on">${icon(words.mark)}</span><p><b>${words.title}</b><small>${words.why}</small></p></div>` : nothing}
      ${day?.mean === undefined || !home.band ? nothing : html`<div class="day">${band(home.band, day)}<p class="note">${t("air.mean", percent(Math.round(day.mean)), home.band.from, percent(home.band.to))}</p></div>`}
      ${here?.heaters.length ? html`<div class="stack">${here.heaters.map((d) => heatCard(ctx, d, false))}</div>` : nothing}
      ${here?.open.length ? html`<div class="stack">${here.open.map(({ d }) => this.row(d, deviceSub(ctx, d.id, false), "open"))}</div>` : nothing}
      ${here && out ? html`<button class="r" @click=${() => ctx.air("")}><span class="disc">${icon("weather")}</span><span class="t"><b>${t("climate.outside")}</b><small class="num">${[out.warm === undefined ? "" : degrees(lang, out.warm), out.damp === undefined ? "" : damp(out.damp)].filter(Boolean).join(" · ")}</small></span>${icon("chevron", 18)}</button>` : nothing}
      ${by.length ? html`<div><h3 class="lab">${t("climate.by")}</h3><div class="stack">${by.map((d) => this.row(d, deviceSub(ctx, d.id, false), "air"))}</div></div>` : nothing}`;
  }
  static styles = [style, controls, motion, bandStyle, heatStyle, css`
    :host { display: grid; grid-template-columns: minmax(0, 1fr); gap: 18px; align-content: start; }
    :host > * { animation: come .5s var(--out) backwards; } :host > :nth-child(2) { animation-delay: 50ms; } :host > :nth-child(n + 3) { animation-delay: 95ms; }
    .two { display: grid; grid-template-columns: 1fr 1fr; margin-top: -4px; } .two .chip { justify-content: center; } h3.lab { font-weight: 400; margin: 0 0 10px; }
    .tip { display: flex; gap: 14px; align-items: center; background: var(--amber-bg); } .tip p { margin: 0; line-height: 1.35; } .tip b { display: block; font-weight: 500; } .tip small { display: block; margin-top: 2px; font-size: 13.5px; color: var(--dim); text-wrap: pretty; }
    .day { padding: 0 7px; } .day .note { margin-top: 10px; }
  `];
}
if (!customElements.get("tars-air")) customElements.define("tars-air", TarsAir);
declare global { interface HTMLElementTagNameMap { "tars-air": TarsAir } }
