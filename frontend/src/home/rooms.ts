// <tars-room-card>: one room as a tile, filled with its light. <tars-rooms>: all of them, by floor.
import { LitElement, css, html, nothing } from "lit";
import { modesOf, type HomeRoom } from "../core/home";
import { roomNow } from "../core/live";
import { icon, roomIcon } from "../ui/icons";
import { bloom, flow, motion } from "../ui/motion";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";
import { modeOn } from "./room-mode";
import { drag, stepOf } from "./drag";
import { dimmer, grid, isLit, percent, tiles, toggleRoom } from "./parts";

export class TarsRoomCard extends LitElement {
  static properties = { ctx: { attribute: false }, room: { attribute: false } };
  ctx!: Ctx;
  room!: HomeRoom;
  private now() { return roomNow(this.ctx.home, this.ctx.states, this.room); }
  private down(e: PointerEvent) {
    const dim = dimmer(() => this.ctx, `room:${this.room.id}`, this.now().lamps);
    if (!dim.none) drag(e, { move: (by) => dim.to(dim.start + by * 100), end: (by) => dim.to(dim.start + by * 100, true) });
  }
  private key(e: KeyboardEvent) {
    const by = stepOf(e);
    if (by) { const dim = dimmer(() => this.ctx, `room:${this.room.id}`, this.now().lamps); if (!dim.none) dim.to(dim.start + by, true); }
  }
  render() {
    const { t } = this.ctx, r = this.room, now = this.now(), on = now.on > 0, gone = now.lamps.length > 0 && !now.reach;
    // the switch is where the room is on its way to, the tile shows what is really lit
    const lit = now.lamps.some((l) => isLit(this.ctx, l.d));
    const sub = !now.lamps.length ? t("room.nolamp") : gone ? t("room.gone") : on ? `${t(now.on === 1 ? "room.on.1" : "room.on.n", now.on)}${now.dims ? ` · ${percent(now.level)}` : ""}` : t("room.off");
    return html`<div class="tile ${on ? "on" : ""} ${now.dims ? "dims" : ""}" style="--k:${now.level / 100};${flow(`room:${r.id}`, now.colors)}" @pointerdown=${this.down} @click=${() => this.ctx.go(`room/${r.id}`, this)}>
      <i class="fill"></i><i class="grip"></i>
      ${now.dims ? html`<span class="cover" role="slider" tabindex="0" aria-label=${t("room.dim", r.name)} aria-valuemin="0" aria-valuemax="100" aria-valuenow=${now.level} aria-valuetext=${sub} @keydown=${this.key}></span>` : nothing}
      <span class="disc">${roomIcon(r.icon)}</span><button class="t" @click=${(e: Event) => { e.stopPropagation(); this.ctx.go(`room/${r.id}`, this); }}><b>${r.name}</b><small class="num">${modesOf(this.ctx.home, r.id).filter(modeOn).map((m) => `${m.name} · `)}${sub}</small></button>
      ${r.hold ? html`<span class="held" title=${t("room.auto.paused")}>${icon("hand", 16)}</span>` : nothing}
      ${now.reach ? html`<button class="swb" role="switch" aria-checked=${lit} aria-label=${t("room.switch", r.name)} @pointerdown=${(e: Event) => e.stopPropagation()} @click=${(e: Event) => { e.stopPropagation(); if (!lit) bloom(this.renderRoot.querySelector(".disc")); toggleRoom(this.ctx, r); }}><i class="sw"></i></button>` : nothing}</div>`;
  }
  static styles = [style, tiles, css`
    :host { display: grid; } .tile { min-height: 68px; border-radius: 22px; } .cover, .disc { pointer-events: none; } button.t { position: relative; padding: 6px 0; } .held { color: var(--dim); position: relative; }
    .swb { position: relative; display: grid; place-items: center; width: 56px; height: 52px; margin: 0 -4px 0 0; border-radius: 18px; } .swb .sw { display: block; } /* on its own light, like the symbol */ .on .swb .sw { background: rgba(20, 16, 12, .42); box-shadow: inset 0 0 0 1px rgba(255, 197, 143, .16); }
  `];
}
customElements.define("tars-room-card", TarsRoomCard);

export class TarsRooms extends LitElement {
  static properties = { ctx: { attribute: false } };
  ctx!: Ctx;
  render() {
    const { home, t } = this.ctx, floors = home.floors.filter((f) => home.rooms.some((r) => r.floor === f.id)), rest = home.rooms.filter((r) => !floors.some((f) => f.id === r.floor));
    if (!home.rooms.length) return html`<div class="none"><h2>${t("home.empty")}</h2><p class="note">${t("home.empty.sub")}</p></div>`;
    const list = (rooms: HomeRoom[], name?: string) => (rooms.length ? html`<section>${name ? html`<h2 class="lab">${name}</h2>` : nothing}<div class="grid">${rooms.map((r) => html`<tars-room-card .ctx=${this.ctx} .room=${r}></tars-room-card>`)}</div></section>` : nothing);
    return html`<div class="wrap cascade">${floors.map((f) => list(home.rooms.filter((r) => r.floor === f.id), f.name))}${list(rest, floors.length ? t("room.others") : undefined)}</div>`;
  }
  static styles = [style, grid, motion, css`:host { display: block; } .wrap { display: grid; gap: 26px; } .wrap .lab { margin-bottom: 12px; } .none { padding: 20px 0; } .none h2 { font-size: 20px; font-weight: 450; margin-bottom: 6px; }`];
}
customElements.define("tars-rooms", TarsRooms);
