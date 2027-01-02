// <tars-overview>: only what matters now. Messages that need somebody, rooms with light on, what is running.
import { LitElement, css, html, nothing } from "lit";
import { repeat } from "lit/directives/repeat.js";
import { hotOf, roomNamed, type HomeDevice, type HomeMessage, type HomeRoom } from "../core/home";
import { busy, roomNow } from "../core/live";
import { artStyle, frontArt } from "../ui/art";
import { icon, type IconName } from "../ui/icons";
import { Glide, Lasting, motion } from "../ui/motion";
import { style } from "../ui/style";
import { cameraPair, pairStyle } from "./camera";
import type { Ctx } from "./ctx";
import { extrasAt } from "./extras";
import { modeTile, modesOn } from "./room-mode";
import { deviceSub, gone } from "./device";
import { dismiss, messageCard, messageStyle } from "./messages";
import { grid } from "./parts";
import "./offer";
import "./rooms";
import { visitRows, visitStyle } from "./visits";
import { eveningRow, eveningStyle } from "./evening";
import { wakeIsNear, wakeRow, wakeStyle } from "./watch";

export class TarsOverview extends LitElement {
  static properties = { ctx: { attribute: false }, _answer: { state: true } };
  ctx!: Ctx;
  /** the answer about the start page, until Home Assistant has taken it */
  private _answer: "" | "yes" | "no" = "";
  private glide = new Glide(this);
  // a room that was just switched off stays for a moment, in case it was the wrong one
  private rooms = new Lasting<HomeRoom>(this, 3200);
  private busy = new Lasting<HomeDevice>(this, 1600);
  private told = new Lasting<HomeMessage>(this, 0);
  private lit: { item: HomeRoom; going: boolean }[] = [];
  private running: { item: HomeDevice; going: boolean }[] = [];
  private news: { item: HomeMessage; going: boolean }[] = [];
  willUpdate() {
    const { home, states } = this.ctx, hot = hotOf(home), place = new Map(home.rooms.map((r, i) => [r.id, i]));
    this.lit = this.rooms.of(home.rooms.filter((r) => roomNow(home, states, r).on)).filter((x) => place.has(x.item.id)).sort((a, b) => place.get(a.item.id)! - place.get(b.item.id)!);
    this.running = this.busy.of(home.devices.filter((d) => busy(d, states) || (home.timers[d.id] && !gone(states[d.entities.main]))));
    this.news = this.told.of(home.messages.filter((m) => m.level !== "quiet" && m !== hot)).sort((a, b) => Date.parse(b.item.at) - Date.parse(a.item.at)).slice(0, 2);
    this.glide.expect([...modesOn(this.ctx).map((m) => `mode:${m.id}`), ...this.news.map((x) => `msg:${x.item.id}`), ...(home.guests ?? []).map((g) => `visit:${g.room}`), ...this.lit.map((x) => `room:${x.item.id}`), ...this.running.map((x) => `dev:${x.item.id}`)]);
  }
  /** Once, for whoever decides: from now on Home Assistant could open with this page. */
  private offer() {
    const { t, ask, told } = this.ctx, set = (on: boolean) => ask({ type: "tars/start_page", on });
    const say = (on: boolean) => { this._answer = on ? "yes" : "no"; set(on).then(() => told(t(on ? "front.told.on" : "front.told.off"), on ? () => set(false) : undefined), () => { this._answer = ""; told(t("home.failed")); }); };
    return html`<section class="card offer"><div class="in"><div class="im">${frontArt(this._answer !== "no", t)}</div><div class="say"><h2>${t("front.ask.title")}</h2><p class="note">${t("front.ask.lead")}</p>
      <div class="two"><button class="btn pri" ?disabled=${!!this._answer} @click=${() => say(true)}>${t("front.ask.yes")}</button><button class="btn" ?disabled=${!!this._answer} @click=${() => say(false)}>${t("front.ask.no")}</button></div></div></div></section>`;
  }
  render() {
    const { home, t, hand } = this.ctx, lit = this.lit, running = this.running, told = this.news, on = modesOn(this.ctx);
    const near = wakeIsNear(this.ctx), dusk = eveningRow(this.ctx), wakes = near && home.wake?.now ? html`<section>${wakeRow(this.ctx)}</section>` : nothing;
    return html`<div class="wrap cascade">${home.wake?.now ? wakes : nothing}${cameraPair(this.ctx)}${home.away ? html`<tars-watch .ctx=${this.ctx}></tars-watch>` : nothing}
      ${on.length ? html`<section class="grid">${repeat(on, (m) => m.id, (m) => modeTile(this.ctx, m, true))}</section>` : nothing}${extrasAt(this.ctx, "overview", true)}
      ${told.length ? html`<section class="grid">${repeat(told, (x) => x.item.id, ({ item: m, going }) => messageCard(this.ctx, m, going, () => dismiss(this.ctx, [m.id])))}</section>` : nothing}
      ${home.guests?.length ? html`<section class="grid">${visitRows(this.ctx)}</section>` : nothing}
      ${this.ctx.desk?.store.proposal ? html`<tars-offer .ctx=${this.ctx} .proposal=${this.ctx.desk.store.proposal}></tars-offer>` : home.offer === "proposal" ? html`<section><button class="r waits" @click=${() => this.ctx.settings?.("ai")}><span class="disc on">${icon("ai")}</span><span class="t"><b>${t("review.waits")}</b><small>${t("review.waits.sub")}</small></span>${icon("chevron", 18)}</button></section>` : home.offer === "start_page" ? this.offer() : nothing}
      ${lit.length ? html`<section><div class="top2"><h2 class="lab">${t("home.light")}</h2><button class="more" @click=${() => this.ctx.go("rooms")}>${t("home.allrooms")}${icon("chevron", 16)}</button></div>
        <div class="grid">${repeat(lit, (x) => x.item.id, ({ item: r, going }) => html`<tars-room-card data-k=${`room:${r.id}`} class=${going ? "going" : ""} .ctx=${this.ctx} .room=${home.rooms.find((x) => x.id === r.id)!}></tars-room-card>`)}</div></section>`
        : home.rooms.length ? html`<button class="r calm" @click=${() => this.ctx.go("rooms")}><span class="disc">${icon("bulb")}</span><span class="t"><b>${t("home.calm")}</b><small>${t("home.calm.sub", home.rooms.length)}</small></span>${icon("chevron", 18)}</button>`
        : html`<div class="none"><h2>${t("home.empty")}</h2><p class="note">${t("home.empty.sub")}</p></div>`}
      ${running.length ? html`<section><h2 class="lab">${t("home.running")}</h2><div class="grid">${repeat(running, (x) => x.item.id, ({ item: d, going }) => html`<div class="r on run ${going ? "going" : ""}" data-k=${`dev:${d.id}`}><button class="open" @click=${() => this.ctx.show(d.id)}><span class="disc">${icon(d.kind as IconName)}</span><span class="t"><b>${d.name}</b><small>${deviceSub(this.ctx, d.id) || roomNamed(home, d.room)}</small></span></button>
        ${d.kind === "media" ? html`<button class="round" aria-label=${t("dev.pause")} @click=${() => void hand.do("media_player.media_pause", [d.entities.main], {}, "paused")}>${icon("pause", 18)}</button>` : icon("chevron", 18)}</div>`)}</div></section>` : nothing}
      ${extrasAt(this.ctx, "overview", false)}${(near && !home.wake?.now) || dusk !== nothing ? html`<section class="grid">${dusk}${near && !home.wake?.now ? wakeRow(this.ctx) : nothing}</section>` : nothing}</div>`;
  }
  static styles = [style, artStyle, grid, messageStyle, motion, wakeStyle, eveningStyle, visitStyle, pairStyle, css`
    :host { display: block; } .wrap { display: grid; gap: 24px; } tars-watch:not([shown]) { display: none; } section > .lab { margin-bottom: 12px; } .top2 { margin-bottom: 4px; }
    .more { display: flex; align-items: center; gap: 2px; min-height: 40px; font-size: 13.5px; color: var(--dim); margin-right: -4px; } .calm { min-height: 68px; background: var(--card); }
    .waits { min-height: 68px; border-radius: 22px; background: linear-gradient(110deg, rgba(255, 183, 101, .24), rgba(255, 170, 90, .1)); box-shadow: var(--edge), 0 0 34px rgba(255, 178, 104, .12); }
    .run { background: var(--card); box-shadow: var(--edge); border-radius: 22px; min-height: 68px; padding-right: 12px; } .run > svg { color: var(--dim); } .open { flex: 1; display: flex; align-items: center; gap: 12px; align-self: stretch; }
    .offer { padding: 0; overflow: hidden; container-type: inline-size; } .offer .in { display: grid; } .offer .im { height: clamp(150px, 44cqw, 236px); overflow: hidden; } .offer .say { display: grid; gap: 8px; padding: 18px; align-content: center; } .offer h2 { font-size: 19px; font-weight: 450; letter-spacing: -.02em; line-height: 1.2; } .offer .two { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; } .offer .btn { flex: 1 1 150px; width: auto; min-height: 46px; padding: 0 14px; white-space: nowrap; }
    @container (min-width: 740px) { .offer .in { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); } .offer .im { height: 100%; min-height: 210px; } .offer .say { padding: 22px 26px; } }
    .none h2 { font-size: 20px; font-weight: 450; margin-bottom: 6px; } @media (hover: hover) and (pointer: fine) { .more:hover { color: var(--text); } }
  `];
}
customElements.define("tars-overview", TarsOverview);
