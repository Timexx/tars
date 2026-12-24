// What several parts of the home share: tiles that are filled with light, times, switching a whole room, and light moments.
import { css } from "lit";
import { lampsOf, type Home, type HomeDevice, type HomeMoment, type HomeRoom } from "../core/home";
import { dimmed, lampNow, type Lamp } from "../core/live";
import type { Lang } from "../core/model";
import { icon, type IconName } from "../ui/icons";
import { flows, painted } from "../ui/motion";
import type { Ctx } from "./ctx";

export const hm = (d: Date | string, lang: Lang) => new Date(d).toLocaleTimeString(lang === "de" ? "de-DE" : "en-GB", { hour: "2-digit", minute: "2-digit" });
export const percent = (n: number) => `${n}\u202f%`;

export const mains = (lamps: HomeDevice[]) => lamps.map((d) => d.entities.main);
/** Everything that belongs to these lamps, also the parts of strips, so that undo brings back all colours. */
export const whole = (lamps: HomeDevice[]) => lamps.flatMap((d) => [d.entities.main, ...(d.segments ?? [])]);
export const reachable = (ctx: Ctx, lamps: HomeDevice[]) => lamps.filter((d) => lampNow(d, ctx.states).reach);

/** These lamps on, the way it fits this time of the day. */
export function lightOn(ctx: Ctx, lamps: HomeDevice[]) {
  const now = ctx.home.light;
  return ctx.hand.turn(mains(reachable(ctx, lamps)), true, now ? { level: now.level, tone: { k: now.kelvin } } : {});
}
/** On, or on its way there. */
export const isLit = (ctx: Ctx, d: HomeDevice) => { const coming = ctx.hand.coming(d.entities.main); return coming ? coming === "on" : lampNow(d, ctx.states).on; };

/** Switches whole rooms, given with their lamps. A room that has a light moment for its light does it that way, the screen
 *  playing along. Parts of a room are not for this, they are switched directly. */
export async function switchRooms(ctx: Ctx, lamps: HomeDevice[], on: boolean): Promise<boolean> {
  const direct: HomeDevice[] = [], done: Promise<boolean>[] = [];
  ctx.hand.forget(mains(lamps));
  for (const [room, here] of Map.groupBy(lamps, (d) => d.room)) {
    const way = ctx.home.moments.find((m) => m.plays === "room" && m.room === room);
    if (way) done.push(playWay(ctx, way, here, on)); else direct.push(...here);
  }
  if (direct.length) done.push(on ? lightOn(ctx, direct) : ctx.hand.turn(mains(direct), false));
  return (await Promise.all(done)).every(Boolean);
}
async function playWay(ctx: Ctx, way: HomeMoment, lamps: HomeDevice[], on: boolean): Promise<boolean> {
  const mine = reachable(ctx, lamps), starts = (on ? way.on : way.off) ?? {}, inside = (d: HomeDevice) => d.id in way.on || d.id in (way.off ?? {});
  // on: who lights up, and when. Off: everything of the moment, and what it does not know of goes off the usual way.
  const plan = mine.filter((d) => (on ? d.id in starts : inside(d))), rest = on ? [] : mine.filter((d) => !inside(d)), light = ctx.home.light;
  const takeBack = ctx.hand.expect(Object.fromEntries(plan.map((d) => [d.entities.main, starts[d.id] ?? 0])), on ? "on" : "off", on && light ? { level: light.level, tone: { k: light.kelvin } } : {});
  const others = rest.length ? ctx.hand.turn(mains(rest), false) : true;
  try {
    await ctx.ask({ type: "tars/home/moment", room: way.room, on });
    return await others;
  } catch {
    // the moment did not play: the lamps the old way, and only if that fails too the person hears of it
    takeBack();
    const old = on ? lightOn(ctx, mine) : ctx.hand.turn(mains(plan), false);
    return (await Promise.all([old, others])).every(Boolean);
  }
}
/** Whole rooms off, with a way back. */
export function lightOff(ctx: Ctx, lamps: HomeDevice[], text: string) {
  const on = lamps.filter((d) => isLit(ctx, d)), back = ctx.hand.before(whole(on));
  if (!on.length) return;
  void switchRooms(ctx, on, false).then((ok) => { if (ok) ctx.told(text, back); });
}
export function toggleRoom(ctx: Ctx, room: HomeRoom) {
  const lamps = lampsOf(ctx.home, room.id);
  if (lamps.some((d) => isLit(ctx, d))) lightOff(ctx, lamps, ctx.t("room.off.done", room.name)); else void switchRooms(ctx, lamps, true);
}

// ---------------------------------------------------------------- light moments

/** The lamps a moment moves. */
export const momentLamps = (home: Home, m: HomeMoment) => home.devices.filter((d) => d.id in m.on || d.id in (m.off ?? {}));

/** The icon of a moment is a name from ui/icons. An unknown one would draw nothing, so it shows the one for moments. */
export function momentIcon(name: string, size = 20) {
  const drawn = icon(name as IconName, size), path = (drawn.values.at(-1) as { values: unknown[] }).values[0];
  return typeof path === "string" ? drawn : icon("moment", size);
}

const heard = new Map<string, number>();
/** When this page first heard that a moment runs until then. There its line begins. */
export function began(m: HomeMoment): number {
  const key = `${m.id}|${m.until}`, at = heard.get(key) ?? Date.now();
  heard.set(key, at);
  return at;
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
