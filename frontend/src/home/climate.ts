// <tars-climate>: what heats or cools, and temperature and humidity of every room with the last 24 hours.
import { LitElement, css, html, nothing } from "lit";
import { past } from "../core/history";
import { roomDevices, roomNamed, type HomeDevice, type HomeRoom } from "../core/home";
import { numberOf } from "../core/live";
import { spark } from "../ui/chart";
import { icon } from "../ui/icons";
import { motion } from "../ui/motion";
import { style } from "../ui/style";
import { band, bandStyle } from "./band";
import type { Ctx } from "./ctx";
import { climateOf, controls, degrees, stateWords, switchOn, target } from "./device";
import { grid, percent } from "./parts";

export class TarsClimate extends LitElement {
  static properties = { ctx: { attribute: false } };
  ctx!: Ctx;
  private draw = () => this.requestUpdate();

  private heat(d: HomeDevice) {
    const { home, t } = this.ctx, c = climateOf(this.ctx, d);
    return html`<article class="card heat"><button class="all" aria-label=${d.name} @click=${() => this.ctx.show(d.id)}></button>
      <div class="who"><span class="disc ${c.on ? "on" : ""}">${icon("climate")}</span><span><b>${d.name}</b><small>${[roomNamed(home, d.room), stateWords(this.ctx, d)].filter(Boolean).join(" · ")}</small></span></div>
      ${!c.reach ? nothing : c.on ? target(this.ctx, d) : html`<div class="start"><button class="btn small" aria-label=${`${t("climate.on")}: ${d.name}`} @click=${() => void switchOn(this.ctx, d)}>${icon("power", 20)}${t("climate.on")}</button></div>`}</article>`;
  }
  /** Who measures in this room: a climate sensor knows better than a motion sensor that is warm from itself. */
  private measuring(room: HomeRoom) {
    const devices = roomDevices(this.ctx.home, room.id).sort((a, b) => +(b.kind === "air") - +(a.kind === "air"));
    const of = (role: "temperature" | "humidity") => devices.find((d) => numberOf(this.ctx.states[d.entities[role] ?? ""]) !== undefined) ?? devices.find((d) => d.entities[role]);
    const warm = of("temperature"), damp = of("humidity"), first = warm ?? damp;
    return first ? [{ room, device: first.id, temperature: warm?.entities.temperature, humidity: damp?.entities.humidity, key: (warm?.entities.temperature ?? damp!.entities.humidity)! }] : [];
  }
  render() {
    const { home, states, t, lang, ask, now } = this.ctx;
    const order = (d: HomeDevice) => { const i = home.rooms.findIndex((r) => r.id === d.room); return i < 0 ? home.rooms.length : i; };
    const heats = home.devices.filter((d) => d.kind === "climate").sort((a, b) => order(a) - order(b)), rooms = home.rooms.flatMap((r) => this.measuring(r));
    if (!heats.length && !rooms.length) return html`<div class="none"><h2>${t("climate.empty.title")}</h2><p class="note">${t("climate.empty.lead")}</p></div>`;
    const line = past(ask, rooms.map((r) => r.key), now.getTime(), this.draw);
    return html`<div class="wrap cascade">
      ${heats.length ? html`<section><h2 class="lab">${t("climate.devices")}</h2><div class="grid">${heats.map((d) => this.heat(d))}</div></section>` : nothing}
      ${rooms.length ? html`<section><h2 class="lab">${t("climate.rooms")}</h2><div class="grid">${rooms.map((r) => {
        const warm = numberOf(states[r.temperature ?? ""]), h = numberOf(states[r.humidity ?? ""]), air = home.band ? home.air[r.room.id] : undefined;
        // where TARS watches the air, a whole day counts and not the shower a moment ago
        const wet = air ? (air.bad ? (`air.${air.bad}` as const) : undefined) : h === undefined ? undefined : Math.round(h) >= 65 ? "climate.humid" : Math.round(h) < 35 ? "climate.dry" : undefined;
        const big = warm !== undefined ? degrees(lang, warm) : h !== undefined ? percent(Math.round(h)) : undefined;
        return html`<button class="card room tap" @click=${() => this.ctx.show(r.device)}><span class="name">${r.room.name}</span>
          <span class="now">${big === undefined ? html`<span class="side">${t("dev.lost")}</span>` : html`<b class="big num">${big}</b>${warm !== undefined && h !== undefined ? html`<span class="side num">${percent(Math.round(h))}</span>` : nothing}${wet ? html`<span class="pill amber">${t(wet)}</span>` : nothing}`}</span>
          ${air?.mean === undefined ? nothing : band(home.band!, air)}<span class="line">${spark(line(r.key), r.temperature ? 2 : 10)}</span></button>`;
      })}</div></section>` : nothing}</div>`;
  }
  static styles = [style, grid, controls, motion, bandStyle, css`
    :host { display: block; } .wrap { display: grid; gap: 26px; } .wrap .lab { margin-bottom: 12px; } .none { padding: 20px 0; } .none h2 { font-size: 22px; font-weight: 450; margin-bottom: 6px; }
    .heat { position: relative; display: flex; flex-wrap: wrap; align-content: space-between; align-items: center; gap: 14px; }
    .all { position: absolute; inset: 0; border-radius: inherit; } .all:focus-visible { outline-offset: -3px; }
    /* a touch beside the buttons opens the sheet */
    .who, .target, .start { position: relative; pointer-events: none; } .target button, .start button { pointer-events: auto; }
    .who { display: flex; align-items: center; gap: 12px; flex: 1 1 210px; line-height: 1.3; } .target, .start { margin: 0 auto; } .who b { display: block; font-weight: 500; overflow-wrap: anywhere; } .who small { display: block; font-size: 14px; color: var(--dim); }
    .start { display: flex; justify-content: center; align-items: center; min-height: 48px; } .start .btn { gap: 8px; }
    .room { display: flex; flex-direction: column; gap: 6px; text-align: left; transition: transform .5s var(--spring); }
    .name { font-weight: 500; line-height: 1.3; overflow-wrap: anywhere; }
    .now { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; } .big { font-size: 40px; font-weight: 400; letter-spacing: -.045em; line-height: 1.1; } .side { color: var(--dim); }
    .now .pill { align-self: center; } .band { --ground: var(--card); margin: 10px 7px 4px; }
    .line { display: block; height: 32px; margin-top: auto; color: var(--dim); } .line svg { animation: draw 1.3s .2s cubic-bezier(.4, 0, .1, 1) backwards; } @keyframes draw { from { clip-path: inset(0 100% 0 0); } }
  `];
}
if (!customElements.get("tars-climate")) customElements.define("tars-climate", TarsClimate);
declare global { interface HTMLElementTagNameMap { "tars-climate": TarsClimate } }
