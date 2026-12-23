// What several parts of the home share: tiles that are filled with light, times, and switching a whole room.
import { css } from "lit";
import { lampsOf, type HomeDevice, type HomeRoom } from "../core/home";
import { dimmed, lampNow, type Lamp } from "../core/live";
import type { Lang } from "../core/model";
import { flows, painted } from "../ui/motion";
import type { Ctx } from "./ctx";

export const hm = (d: Date | string, lang: Lang) => new Date(d).toLocaleTimeString(lang === "de" ? "de-DE" : "en-GB", { hour: "2-digit", minute: "2-digit" });
export const percent = (n: number) => `${n}\u202f%`;

export const mains = (lamps: HomeDevice[]) => lamps.map((d) => d.entities.main);
/** Everything that belongs to these lamps, also the parts of strips, so that undo brings back all colours. */
export const whole = (lamps: HomeDevice[]) => lamps.flatMap((d) => [d.entities.main, ...(d.segments ?? [])]);
export const reachable = (ctx: Ctx, lamps: HomeDevice[]) => lamps.filter((d) => lampNow(d, ctx.states).reach);

/** Light on, the way it fits this time of the day. */
export function lightOn(ctx: Ctx, lamps: HomeDevice[]) {
  const now = ctx.home.light;
  return ctx.hand.turn(mains(reachable(ctx, lamps)), true, now ? { level: now.level, tone: { k: now.kelvin } } : {});
}
export function lightOff(ctx: Ctx, lamps: HomeDevice[], text: string) {
  const on = lamps.filter((d) => lampNow(d, ctx.states).on), back = ctx.hand.before(whole(on));
  if (!on.length) return;
  void ctx.hand.turn(mains(on), false).then((ok) => { if (ok) ctx.told(text, back); });
}
export function toggleRoom(ctx: Ctx, room: HomeRoom) {
  const lamps = lampsOf(ctx.home, room.id);
  if (lamps.some((d) => lampNow(d, ctx.states).on)) lightOff(ctx, lamps, ctx.t("room.off.done", room.name)); else void lightOn(ctx, lamps);
}

/** Dims these lamps together. Call it once when a finger goes down, then with where it is. */
export function dimmer(ctx: () => Ctx, key: string, lamps: { d: HomeDevice; now: Lamp }[]) {
  const can = lamps.filter((l) => l.now.reach && l.now.dims), lit = can.filter((l) => l.now.on), mine = lit.length ? lit : can;
  const levels = mine.map((l) => l.now.level), start = levels.length ? levels.reduce((a, b) => a + b, 0) / levels.length : 0;
  return {
    start, none: !mine.length,
    to(level: number, end = false) {
      const next = dimmed(levels, level);
      ctx().hand.levels(key, Object.fromEntries(mine.map((l, i) => [l.d.entities.main, next[i]])), end);
    },
  };
}

/** A tile that is filled with its own light. Used by rooms and lamps. */
export const tiles = css`
  .tile { position: relative; display: flex; align-items: center; gap: 12px; width: 100%; min-height: 68px; padding: 10px 12px 10px 10px; border-radius: 20px; background: var(--card); box-shadow: var(--edge); overflow: hidden; isolation: isolate; touch-action: pan-y; user-select: none; -webkit-user-select: none; cursor: pointer; transition: transform .5s var(--spring), box-shadow .24s, ${flows}; }
  .tile:active { transform: scale(.98); transition-duration: .12s, .24s, .9s, .9s, .9s, .9s, .9s; }
  .tile.drags { transform: none; cursor: ew-resize; }
  .fill { position: absolute; z-index: -1; inset: 0 auto 0 0; width: calc(var(--k, 0) * 100%); opacity: 0; transition: width .75s var(--out), opacity .55s; }
  .fill::before { content: ""; position: absolute; inset: 0; background: ${painted}; opacity: .4; }
  .on > .fill { opacity: 1; } .drags > .fill, .drags > .grip { transition: none; }
  .grip { position: absolute; z-index: -1; top: 26%; bottom: 26%; left: calc(var(--k, 0) * 100% - 9px); width: 3px; border-radius: 2px; background: rgba(255, 255, 255, .75); opacity: 0; transition: left .75s var(--out), opacity .3s, scale .4s var(--spring); pointer-events: none; }
  .drags > .grip { scale: 1.5 1.12; } .drags > .grip, .tile.dims.on:has(> .cover:focus-visible) > .grip { opacity: 1; }
  .tile .t { flex: 1; line-height: 1.25; } .tile .t b { display: block; font-weight: 500; overflow-wrap: anywhere; hyphens: auto; -webkit-hyphenate-limit-after: 4; hyphenate-limit-chars: 8 4 4; } .tile .t small { display: block; margin-top: 2px; font-size: 14px; color: var(--dim); }
  .tile .disc { transition: background-color .4s, color .4s; } .tile.on .disc { background: var(--warm-bg); color: var(--warm); } .tile.on > .fill ~ .disc { background: rgba(20, 16, 12, .42); }
  .tile.gone { opacity: .55; cursor: default; }
  .cover { position: absolute; inset: 0; border-radius: inherit; } .cover:focus-visible { outline-offset: -3px; }
  @media (hover: hover) and (pointer: fine) { .tile:not(.gone, .marked):hover { box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .22); } .tile.dims.on:hover > .grip { opacity: .7; } }
`;
/** Cards beside each other start at the same height and are equally high. A single one left over fills its row. */
export const grid = css`
  .wrap { container-type: inline-size; }
  .grid { display: grid; gap: 10px; grid-template-columns: minmax(0, 1fr); grid-auto-rows: 1fr; }
  .top2 { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 44px; } h2.lab, h3.lab, .top2 .lab { margin: 0; }
  @container (min-width: 640px) { .grid { gap: 12px; grid-template-columns: repeat(2, minmax(0, 1fr)); } .grid > :last-child:nth-child(2n + 1) { grid-column: 1 / -1; } }
  @container (min-width: 1040px) { .grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } .grid > :last-child:nth-child(n) { grid-column: auto; } .grid > :last-child:nth-child(3n + 1) { grid-column: 1 / -1; } .grid > :last-child:nth-child(3n + 2) { grid-column: span 2; } }
  @container (min-width: 1440px) { .grid { grid-template-columns: repeat(4, minmax(0, 1fr)); } .grid > :last-child:nth-child(n) { grid-column: auto; } }
`;
