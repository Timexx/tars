// Room modes: ideas for a new one, and what one means in words. What it does is in custom_components/tars/features/modes.py.
import { fitting, newId } from "./compose";
import { clock, isLamp, nameOf, type Device, type Goal, type Inventory, type Moment, type RoomMode, type Settings } from "./model";
import type { Say } from "./texts";

export const MODE_ICONS = ["bath", "party", "read", "cook", "active", "winddown", "film", "dinner", "sleep", "own"] as const;
export type Idea = "bath" | "cook" | "read" | "active" | "party" | "winddown" | "own";
/** Warmth in kelvin, and what people call it */
export const WARMTHS = [[2000, "glow"], [2200, "warm"], [2700, "evening"], [4000, "bright"], [6000, "day"]] as const;
const OFF: Goal = { off: true };
/** A light that somebody forgot goes out while everybody is asleep. */
const LATE = 180;

export const levelOf = (g?: Goal) => (!g || "off" in g ? 0 : "bri" in g ? g.bri : g.day);
export const lampsIn = (inv: Inventory, s: Settings, room: string): Device[] => inv.devices.filter((d) => s.devices[d.id]?.room === room && !s.devices[d.id]?.hidden && isLamp(d, s));
/** What can notice that somebody is there. "motion" does not see who keeps still. */
export function senses(inv: Inventory, s: Settings, room: string): "presence" | "motion" | undefined {
  const kinds = inv.devices.filter((d) => s.devices[d.id]?.room === room && !s.devices[d.id]?.hidden).map((d) => d.kind);
  return kinds.includes("presence") ? "presence" : kinds.includes("motion") ? "motion" : undefined;
}

type Ending = Pick<RoomMode, "empty" | "until">;
/** When it ends, as a part of a sentence: "until 06:00". */
export const endOf = (m: Ending, t: Say) =>
  m.empty && m.until !== undefined ? t("rmode.until.both", m.empty, clock(m.until)) : m.empty ? t("rmode.until.empty", m.empty) : m.until !== undefined ? t("rmode.until.clock", clock(m.until)) : t("rmode.until.hand");
export const upper = (s: string) => s.charAt(0).toLocaleUpperCase() + s.slice(1);

/** What the light is like, in a few words. */
export function lightOf(m: Pick<RoomMode, "light" | "candle">, name: (lamp: string) => string, t: Say): string {
  const lit = Object.entries(m.light).map(([lamp, goal]) => ({ lamp, level: levelOf(goal) })).filter((x) => x.level > 0).sort((a, b) => b.level - a.level);
  if (!lit.length) return t("rmode.light.dark");
  if (lit.length > 2) return t("rmode.light.more", lit.length, Math.round(lit.reduce((sum, x) => sum + x.level, 0) / lit.length));
  return lit.map(({ lamp, level }) => (m.candle.includes(lamp) ? t("rmode.light.candle", name(lamp)) : level < 10 ? t("rmode.light.low", name(lamp)) : name(lamp))).join(", ");
}

/** The picture of a room knows light moments: here one in which every lamp comes on at once. */
export const asMoment = (m: RoomMode): Moment => ({ id: m.id, name: m.name, icon: m.icon, room: m.room, plays: "button", tracks: [{ id: "all", name: "", lamps: Object.keys(m.light) }], on: [{ id: "all", track: "all", at: 0, len: 900, to: "look" }], looks: { all: m.light } });

/** What a room could be used for, going by what it is. The last one is for everything else. */
export function ideas(inv: Inventory, s: Settings, room: string, t: Say): RoomMode[] {
  const lamps = lampsIn(inv, s, room), icon = s.rooms.find((r) => r.id === room)?.icon ?? "", sense = senses(inv, s, room);
  if (!lamps.length) return [];
  const light = (goal: (d: Device, n: number) => Goal) => Object.fromEntries(lamps.map((d, n) => [d.id, fitting(goal(d, n), d.can)]));
  /** the lamp it is about, by what people call it, and the others */
  const one = (word: RegExp, lit: Goal, rest: Goal) => { const at = Math.max(0, lamps.findIndex((d) => word.test(nameOf(s, d)))); return light((_, n) => (n === at ? lit : rest)); };
  const ends = (minutes: number): Ending => (sense ? { empty: sense === "presence" ? minutes : Math.max(minutes, 20) } : { until: LATE });
  const make = (kind: Idea, looks: Record<string, Goal>, more: Partial<RoomMode> = {}): RoomMode => ({ id: newId(kind), name: t(`rmode.kind.${kind}`), icon: kind, room, light: looks, candle: [], motion: "ignore", ...ends(30), ...more });
  const list: RoomMode[] = [];
  if (/shower|bath/.test(icon)) {
    const looks = one(/tub|bath|wanne|bade/i, { bri: 15, kelvin: 2200 }, { bri: 3, kelvin: 2200 }), lit = lamps.find((d) => levelOf(looks[d.id]) === 15);
    list.push(make("bath", looks, { candle: lit?.candle ? [lit.id] : [], ...ends(5) }));
  }
  if (/pot|silverware/.test(icon)) list.push(make("cook", light(() => ({ bri: 100, kelvin: 4000 })), ends(10)));
  if (/bed/.test(icon)) list.push(make("read", one(/bed(side)?|night|read|nacht|lese/i, { bri: 35, kelvin: 2400 }, OFF), ends(15)));
  if (/desk/.test(icon)) list.push(make("active", light(() => ({ bri: 90, kelvin: 4600 }))));
  if (/sofa|pot|silverware|flower/.test(icon)) list.push(make("party", light((_, n) => ({ bri: n % 2 ? 45 : 70, kelvin: 2500 })), { motion: sense ? "use" : "ignore", empty: undefined, until: 360 }));
  list.push(make("winddown", light((_, n) => ({ bri: n % 2 ? 6 : 14, kelvin: 2200 }))), make("own", light(() => ({ bri: 50, kelvin: 2700 })), { empty: undefined, until: undefined }));
  // what is undefined is not there at all
  return list.map((m) => JSON.parse(JSON.stringify(m)) as RoomMode);
}
