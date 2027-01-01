// <tars-climate>: what would help right now, temperature and humidity of every room and of outside with their last 24
// hours, and what heats or cools.
import { LitElement, css, html, nothing } from "lit";
import { airOf, allGood, outsideOf, tipsOf, wordOf, type Air, type RoomAir } from "../core/air";
import { past, type Line } from "../core/history";
import type { HomeDevice } from "../core/home";
import { busy } from "../core/live";
import { height, scale, spark } from "../ui/chart";
import { icon } from "../ui/icons";
import { motion } from "../ui/motion";
import { style } from "../ui/style";
import { airHead, damp, heatCard, heatStyle, tipWords } from "./air";
import type { Ctx } from "./ctx";
import { extrasAt } from "./extras";
import { controls, degrees, stateWords, when } from "./device";
import { grid } from "./parts";

/** Where the line ends, in percent of its height. */
const ending = (line: Line, span: number) => { const last = line.points.findLast((v) => v !== null); return last == null ? 50 : (height(last, scale(line.min, line.max, span)) / 32) * 100; };
/** More than these don't help any more. They stand beside their rooms as well. */
const MOST = 3;

export class TarsClimate extends LitElement {
  static properties = { ctx: { attribute: false } };
  ctx!: Ctx;
  private draw = () => this.requestUpdate();

  /** One line of the list. The small line says the most important thing about this room, else how the day was. */
  private row(id: string, name: string, air: Air, line: Line | undefined, sub: unknown) {
    const { t, lang } = this.ctx, lost = air.warm === undefined && air.damp === undefined;
    return html`<button class="row ${id ? "" : "out"}" @click=${() => this.ctx.air(id)}><span class="name"><b>${name}</b><small>${lost ? t("dev.lost") : sub}</small></span>
      <span class="line">${spark(line, air.temperature ? 2 : 10)}${line ? html`<i style="top:${ending(line, air.temperature ? 2 : 10)}%"></i>` : nothing}</span>
      <span class="warm num">${air.warm === undefined ? "" : degrees(lang, air.warm)}</span><span class="damp num">${air.damp === undefined ? "" : damp(air.damp)}</span></button>`;
  }
  private about(r: RoomAir, line: Line | undefined) {
    const { ctx } = this, { t, home, states, lang } = ctx, word = wordOf(home, r), open = r.open[0], runs = r.heaters.find((d) => busy(d, states));
    const parts = [word ? html`<em>${t(word === "damp" ? "climate.humid" : "climate.dry")}</em>` : "", open ? t("tech.since", when(ctx, open.since)) : runs ? stateWords(ctx, runs) : ""].filter(Boolean);
    if (!parts.length && line && r.warm !== undefined) parts.push(t("climate.span", degrees(lang, line.min), degrees(lang, line.max)));
    return parts.map((p, i) => html`${i ? " · " : ""}${p}`);
  }
  render() {
    const { ctx } = this, { home, states, t, lang, ask, now } = ctx, out = outsideOf(home, states);
    const order = (d: HomeDevice) => { const i = home.rooms.findIndex((r) => r.id === d.room); return i < 0 ? home.rooms.length : i; };
    const heats = home.devices.filter((d) => d.kind === "climate").sort((a, b) => order(a) - order(b)), rooms = home.rooms.flatMap((r) => (r.id === home.outside?.room ? [] : airOf(home, states, r) ?? []));
    if (!heats.length && !rooms.length && !out) return html`<div class="none"><h2>${t("climate.empty.title")}</h2><p class="note">${t("climate.empty.lead")}</p></div>`;
    const key = (a: Air) => a.temperature ?? a.humidity!, line = past(ask, [...rooms, ...(out ? [out] : [])].map(key), now.getTime(), this.draw), tips = tipsOf(home, states, rooms, out, now.getTime()).slice(0, MOST);
    const outside = out && line(key(out)), [name, where] = airHead(ctx, "");
    return html`<div class="wrap cascade">${extrasAt(ctx, "climate", true)}
      ${tips.length ? html`<section class="stack">${tips.map((tip) => { const w = tipWords(ctx, tip, out); return html`<button class="tip" @click=${() => ctx.air(tip.air.room.id)}><span class="disc on">${icon(w.mark)}</span><span class="t"><b>${w.title}</b><small>${w.why}</small></span>${icon("chevron", 18)}</button>`; })}</section>`
        : allGood(home, rooms) ? html`<p class="good"><i></i>${t("climate.good")}</p>` : nothing}
      ${rooms.length || out ? html`<section class="rows">
        ${out ? this.row("", name, out, outside, outside && out.warm !== undefined ? t("climate.span", degrees(lang, outside.min), degrees(lang, outside.max)) : where) : nothing}
        ${rooms.map((r) => this.row(r.room.id, r.room.name, r, line(key(r)), this.about(r, line(key(r)))))}</section>` : nothing}
      ${heats.length ? html`<section><h2 class="lab">${t("climate.devices")}</h2><div class="grid">${heats.map((d) => heatCard(ctx, d))}</div></section>` : nothing}${extrasAt(ctx, "climate", false)}</div>`;
  }
  static styles = [style, grid, controls, motion, heatStyle, css`
    :host { display: block; } .wrap { display: grid; gap: 26px; grid-template-columns: minmax(0, 1fr); } .wrap .lab { margin-bottom: 12px; } .none { padding: 20px 0; } .none h2 { font-size: 20px; font-weight: 450; margin-bottom: 6px; }
    .good { display: flex; align-items: center; gap: 12px; margin: 0 4px; font-size: 17px; letter-spacing: -.015em; } .good i { width: 10px; height: 10px; border-radius: 50%; background: var(--green); box-shadow: 0 0 0 5px var(--green-bg); }
    .tip { display: flex; align-items: center; gap: 14px; width: 100%; padding: 14px 16px 14px 14px; border-radius: 22px; background: var(--amber-bg); box-shadow: var(--edge); text-align: left; transition: transform .5s var(--spring); } .tip:active { transform: scale(.985); transition-duration: .12s; }
    .tip .t { flex: 1; line-height: 1.35; } .tip b { display: block; font-weight: 500; overflow-wrap: anywhere; } .tip small { display: block; margin-top: 2px; font-size: 13.5px; color: var(--dim); text-wrap: pretty; } .tip > svg { flex: none; color: var(--dim); }
    .rows { border-radius: 22px; background: var(--card); box-shadow: var(--edge); overflow: hidden; }
    .row { display: grid; grid-template-columns: minmax(0, 1fr) 56px 3.1em 3em; align-items: center; column-gap: 10px; width: 100%; min-height: 62px; padding: 11px 16px; text-align: left; transition: background-color .24s var(--out); } .row + .row { border-top: 1px solid var(--line); }
    .row:active { background: var(--row); } .row:focus-visible { outline-offset: -3px; } @media (hover: hover) and (pointer: fine) { .row:hover { background: var(--row); } }
    .name { line-height: 1.3; } .name b { display: block; font-weight: 500; overflow-wrap: anywhere; hyphens: auto; } .name small { display: block; margin-top: 1px; font-size: 12.5px; color: var(--dim); text-wrap: pretty; } em { font-style: normal; color: var(--amber); }
    .line { position: relative; display: block; height: 30px; color: var(--amber); opacity: .85; } .line i { position: absolute; left: 99.6%; width: 6px; height: 6px; margin: -3px 0 0 -3px; border-radius: 50%; background: currentColor; } .line svg { overflow: visible; animation: draw 1.3s .2s cubic-bezier(.4, 0, .1, 1) backwards; } @keyframes draw { from { clip-path: inset(-4px 100% -4px 0); } to { clip-path: inset(-4px); } }
    .warm, .damp { font-size: 17px; letter-spacing: -.02em; text-align: right; white-space: nowrap; } .warm { color: var(--amber); } .damp { color: var(--blue); }
    @container (max-width: 320px) { .row { grid-template-columns: minmax(0, 1fr) 40px 2.9em 2.8em; column-gap: 8px; padding: 11px 14px; } }
    @container (min-width: 480px) { .row { grid-template-columns: minmax(0, 1fr) minmax(90px, 30%) 3.4em 3.2em; column-gap: 20px; padding: 12px 20px; } .warm, .damp { font-size: 19px; } }
    @media (prefers-reduced-motion: reduce) { .line svg { animation: none; } }
  `];
}
if (!customElements.get("tars-climate")) customElements.define("tars-climate", TarsClimate);
declare global { interface HTMLElementTagNameMap { "tars-climate": TarsClimate } }
