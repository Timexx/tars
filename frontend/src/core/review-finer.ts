// The finer settings of a proposal, as rows a person can read: what it is about, what it was, what it will be. Every field
// has a unit here, and the compiler asks for one whenever the settings get something new.
import type { Curve, Moment, MotionRoom, RoomMode, Settings, WakeLamp } from "./model";

export type Unit = "seconds" | "minutes" | "percent" | "kelvin" | "lux" | "clock" | "flag" | "months" | "text" | "hold" | "power" | "picture" | "language" | "room" | "rooms" | "devices" | "people" | "levels" | /** rooms of a camera, none: everywhere */ "where";
/** Whom or what a row is about, if there is more than one. `evening`: before a workday or a day off */
export interface About { of: "room" | "device" | "person" | "phase" | "evening"; id: string }
/** `key`: the setting, its name is the text `fine.<key>`. `unit` is missing for something nobody here knows */
export interface Detail { key: string; unit?: Unit; about?: About; was?: unknown; is?: unknown }
export type Shape = Unit | Each | { [field: string]: Shape };
interface Each { each: About["of"]; is: Shape }
type Shapes<T> = { [K in keyof Required<T>]: Shape };
const each = (of: About["of"], is: Shape): Each => ({ each: of, is });
type Options = Settings["options"];

const MOTION_ROOM: Shapes<MotionRoom> = { after: "seconds", lux: "lux", bright: "lux", empty: "flag", back: { minutes: "minutes", with: "room" }, away: "flag" };
const WAKE_LAMP: Shapes<WakeLamp> = { after: "minutes", most: "percent" };
const GLOW: Shapes<Curve["night"]> = { level: "percent", kelvin: "kelvin" };
const MORNING: Shapes<NonNullable<Options["evening"]["morning"]>> = { from: "clock", until: "clock", lamps: "devices" };
const UP: Shapes<NonNullable<Settings["house"]["up"]>> = { rooms: "rooms", from: "clock" };
export const FINER = {
  motion: { each: each("room", MOTION_ROOM) },
  evening: { level: "percent", until: each("evening", "clock"), morning: MORNING, offAt: each("evening", "clock") },
  wake: { each: each("device", WAKE_LAMP), before: "minutes", stays: "minutes", home: "flag" },
  guests: { open: each("room", "rooms"), wifi: "text" },
  camera: { cameras: each("device", "where"), watch: "flag", empty: "flag", sound: "flag", people: "people", months: "months" },
  house: { curve: each("phase", GLOW), hold: "hold", power: "power", dusk: "flag", up: UP },
  messages: { people: each("person", "levels") },
  look: { picture: "picture", animals: "flag" } satisfies Shapes<Settings["look"]>,
} as const satisfies Record<string, Record<string, Shape>>;

const LISTS: Unit[] = ["rooms", "devices", "people", "levels"];
const empty = (unit: Unit, v: unknown) => v === undefined || v === null || v === "" || (unit === "flag" && v === false) || (LISTS.includes(unit) && !(v as unknown[]).length);
type Same = (a: unknown, b: unknown) => boolean;
const fields = (a: unknown, b: unknown) => [...new Set([...Object.keys(a ?? {}), ...Object.keys(b ?? {})])];
const of = (x: unknown, k: string) => (x as Record<string, unknown> | undefined)?.[k];

/** Every row where the two differ. `all`: what stays as well, for a feature that begins to work with it. */
export function details(key: string, shape: Shape, was: unknown, is: unknown, same: Same, all = false, about?: About): Detail[] {
  if (same(was, is) && (!all || is === undefined)) return [];
  const row = (unit?: Unit): Detail => ({ key, ...(unit ? { unit } : {}), ...(about ? { about } : {}), was, is });
  if (typeof shape === "string") return empty(shape, was) && empty(shape, is) ? [] : [row(shape)];
  if (typeof shape.each === "string") { const x = shape as Each; return fields(was, is).flatMap((id) => details(key, x.is, of(was, id), of(is, id), same, all, { of: x.each, id })); }
  // a field without a unit is one nobody here can show
  return fields(was, is).flatMap((k) => (k in shape ? details(`${key}.${k}`, (shape as Record<string, Shape>)[k], of(was, k), of(is, k), same, all, about) : same(of(was, k), of(is, k)) ? [] : [{ key: `${key}.${k}` }]));
}

/** Something with a name of its own that is new, changed, or goes away. `what`: the fields that are others now */
export interface Changed<T> { was?: T; is?: T; what: string[] }
// what the page can say about them. Everything else is something nobody here knows.
const MOMENT: Record<keyof Moment, true> = { id: true, name: true, icon: true, room: true, plays: true, tracks: true, on: true, off: true, looks: true };
const MODE: Record<keyof RoomMode, true> = { id: true, name: true, icon: true, room: true, light: true, candle: true, motion: true, empty: true, until: true };
export const KNOWN = { moments: MOMENT, modes: MODE };
export function changes<T extends { id: string }>(a: T[], b: T[], known: Record<string, true>, same: Same): { list: Changed<T>[]; unseen: string[] } {
  const old = new Map(a.map((x) => [x.id, x])), now = new Set(b.map((x) => x.id)), unseen: string[] = [];
  const stay = (x: T[], other: Set<string>) => x.map((y) => y.id).filter((id) => other.has(id));
  if (!same(stay(a, now), stay(b, new Set(old.keys())))) unseen.push("order");
  const list = b.flatMap((is): Changed<T>[] => {
    const was = old.get(is.id), what = fields(was, is).filter((k) => !same(of(was, k), of(is, k)));
    unseen.push(...fields(is, undefined).filter((k) => !(k in known)), ...what.filter((k) => !(k in known)));
    return !was ? [{ is, what: [] }] : what.length ? [{ was, is, what }] : [];
  });
  return { list: [...list, ...a.filter((x) => !now.has(x.id)).map((was) => ({ was, what: [] }))], unseen: [...new Set(unseen)] };
}
