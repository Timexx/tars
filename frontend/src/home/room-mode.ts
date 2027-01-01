// A room mode where people live: a tile that is on until the room is done with it, see docs/home.md.
import { LitElement, css, html, type PropertyValues } from "lit";
import { deviceOf, lampsOf, roomNamed, type HomeRoomMode } from "../core/home";
import { endOf, lightOf } from "../core/room-mode";
import { rgbOf, cssOf } from "../core/tone";
import { icon, type IconName } from "../ui/icons";
import { bloom, flow } from "../ui/motion";
import { style } from "../ui/style";
import type { Ctx } from "./ctx";
import { tiles } from "./parts";

/** How long a tap counts more than what the home says. */
const TRUST = 2500;
const wishes = new Map<string, { on: boolean; until: number }>();
export const modeOn = (m: HomeRoomMode): boolean => { const w = wishes.get(m.id); return w && w.until > Date.now() ? w.on : !!m.on; };
/** What is on right now, in the order of the settings. */
export const modesOn = (ctx: Ctx) => ctx.home.roomModes.filter(modeOn);
export const modeIcon = (m: { icon: string }, size = 20) => icon(m.icon as IconName, size) ?? icon("own", size);

/** Switches it, shows it at once, and says so with a way back. */
export async function switchMode(ctx: Ctx, m: HomeRoomMode, on: boolean, draw: () => void = () => {}) {
  const ask = (now: boolean) => ctx.ask({ type: "tars/home/mode", mode: m.id, on: now });
  for (const other of ctx.home.roomModes) if (on && other.room === m.room && other.id !== m.id && modeOn(other)) wishes.set(other.id, { on: false, until: Date.now() + TRUST });
  wishes.set(m.id, { on, until: Date.now() + TRUST });
  // what TARS is about to do with the lamps is not by hand
  ctx.hand.forget(lampsOf(ctx.home, m.room).map((d) => d.entities.main));
  draw();
  try {
    await ask(on);
    ctx.told(ctx.t(on ? "rmode.on" : "rmode.over", m.name), () => { wishes.delete(m.id); return ask(!on); });
  } catch { wishes.delete(m.id); draw(); ctx.told(ctx.t("rmode.failed")); }
}

const coloursOf = (m: HomeRoomMode) => { const lit = Object.values(m.light).flatMap((g) => ("off" in g ? [] : [cssOf(g.rgb ?? rgbOf({ k: g.kelvin ?? 2400 }))])); return lit.length ? lit : ["#ffb774"]; };

export class TarsRoomMode extends LitElement {
  static properties = { ctx: { attribute: false }, mode: { attribute: false }, away: { type: Boolean } };
  ctx!: Ctx;
  mode!: HomeRoomMode;
  /** seen from the overview, so it says where */
  away = false;
  private timer = 0;
  disconnectedCallback() { super.disconnectedCallback(); clearTimeout(this.timer); }
  /** When a wish is over, the home has the last word. */
  updated(_: PropertyValues) { clearTimeout(this.timer); const w = wishes.get(this.mode.id); if (w && w.until > Date.now()) this.timer = window.setTimeout(() => this.requestUpdate(), w.until - Date.now() + 20); }
  private flip = (e: Event) => {
    const on = !modeOn(this.mode);
    if (on) bloom((e.currentTarget as HTMLElement).querySelector(".disc"));
    void switchMode(this.ctx, this.mode, on, () => { this.requestUpdate(); this.dispatchEvent(new Event("redraw", { bubbles: true, composed: true })); });
  };
  render() {
    const { ctx, mode: m } = this, on = modeOn(m), name = (lamp: string) => deviceOf(ctx.home, lamp)?.name ?? "";
    return html`<button class="tile ${on ? "on" : ""} ${on && m.candle.length ? "candle" : ""}" role="switch" aria-checked=${on} style="--k:1;${flow(`mode:${m.id}`, coloursOf(m))}" @click=${this.flip}>
      <i class="fill"></i><span class="disc">${modeIcon(m)}</span><span class="t"><b>${m.name}</b><small class="num">${this.away ? `${roomNamed(ctx.home, m.room)}, ${endOf(m, ctx.t)}` : lightOf(m, name, ctx.t)}</small></span><i class="sw"></i></button>`;
  }
  static styles = [style, tiles, css`
    :host { display: block; }
    .tile { width: 100%; height: 100%; min-height: 72px; border-radius: 22px; padding: 10px 18px 10px 14px; gap: 14px; text-align: left; } .tile .t { padding: 0; } .t small { text-wrap: pretty; } .on .sw { background: rgba(20, 16, 12, .42); } .on .t small { color: rgba(242, 239, 233, .88); }
    /* a candle never burns evenly, and never restless either */
    .candle > .fill { animation: candle 5.2s ease-in-out infinite; } @keyframes candle { 0%, 100% { opacity: .92; } 11% { opacity: .78; } 19% { opacity: .96; } 34% { opacity: .84; } 47% { opacity: 1; } 58% { opacity: .8; } 71% { opacity: .94; } 86% { opacity: .86; } }
    @media (prefers-reduced-motion: reduce) { .candle > .fill { animation: none; } }
  `];
}
if (!customElements.get("tars-room-mode")) customElements.define("tars-room-mode", TarsRoomMode);
declare global { interface HTMLElementTagNameMap { "tars-room-mode": TarsRoomMode } }

export const modeTile = (ctx: Ctx, m: HomeRoomMode, away = false) => html`<tars-room-mode data-k=${`mode:${m.id}`} .ctx=${ctx} .mode=${m} ?away=${away}></tars-room-mode>`;
