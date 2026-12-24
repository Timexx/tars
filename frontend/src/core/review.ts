// What a proposal of an AI changes, in blocks a person can look at. Nothing may go unsaid: a change this file does not know
// is `unseen`, and what is unseen can't be accepted.
import { FEATURES, PHASES, isLamp, type Feature, type Inventory, type Phase, type Placed, type Room, type Settings } from "./model";

export const PARTS = ["rooms", "day", "features"] as const;
export type Part = (typeof PARTS)[number];

/** As Home Assistant tells it. `settings`: what it leads to, nothing if it no longer fits · `parts`: the blocks that change something */
export interface Proposal { id: string; way: "mcp" | "copy"; at: string; say: string; settings: Settings | null; parts: Part[] }
/** The way in for an AI. `ours`: TARS has opened it, so it can close it as well */
export interface Entrance { entrance: "open" | "closed" | "unavailable"; ours: boolean }

export interface RoomChange { room: Room; fresh: boolean; /** the name it had */ was?: string; /** its new floor */ floor?: string; came: { id: string; from?: string }[]; stay: number }
export interface TimeChange { phase: Phase; was?: number; is?: number }
type Options = Settings["options"];
export type Kind = "rooms" | "devices" | "room" | "minutes" | "percent" | "flag" | "when";
export interface OptionChange { feature: keyof Options; option: string; kind: Kind; added: string[]; gone: string[]; /** what it had already and works with as soon as the feature goes on */ stay: string[]; was?: unknown; is?: unknown }
export interface FeatureChange { feature: Feature; /** switched on or off. Missing: it stays as it is */ on?: boolean; options: OptionChange[] }
export interface Review {
  rooms: { changed: RoomChange[]; gone: Room[]; order: boolean; names: { id: string; was?: string; is?: string }[]; homeless: { id: string; from?: string }[]; lamps: string[]; sockets: string[]; hidden: string[]; shown: string[]; /** what guests can switch only from now on */ guests: string[] };
  day: { plans: { kind: "work" | "free" | "all"; times: TimeChange[] }[]; days?: { was: number[]; is: number[] }; modes: { mode: keyof Settings["house"]["modes"]; on: boolean }[]; quiet?: { was: { from: number; to: number }; is: { from: number; to: number } } };
  features: FeatureChange[];
  /** where something changes that can't be shown */
  unseen: string[];
}

// The compiler asks for a decision here whenever the settings get something new. "fixed": no AI may touch it.
const FIELDS: Record<keyof Settings, "shown" | "fixed"> = { version: "fixed", language: "fixed", floors: "fixed", rooms: "shown", devices: "shown", huePaired: "fixed", house: "shown", messages: "shown", features: "shown", options: "shown", others: "fixed", backup: "fixed" };
const HOUSE: Record<keyof Settings["house"], "shown" | "fixed"> = { freeDays: "shown", plan: "shown", freeOwn: "shown", curve: "fixed", skip: "shown", modes: "shown", hold: "fixed" };
const MESSAGES: Record<keyof Settings["messages"], "shown" | "fixed"> = { people: "fixed", quiet: "shown" };
const PLACED: Record<keyof Placed, "shown" | "fixed"> = { room: "shown", name: "shown", lamp: "shown", at: "fixed", hidden: "shown" };
const OPTIONS: { [F in keyof Options]: Record<keyof Options[F], Kind | "fixed" | "open"> } = {
  motion: { rooms: "rooms", minutes: "minutes", without: "devices", dark: "rooms" },
  evening: { on: "devices", off: "devices", when: "when" },
  follow: { lamps: "devices" },
  wake: { room: "room", lamps: "devices" },
  timer: { devices: "devices" },
  climate: { rooms: "rooms", from: "percent", to: "percent" },
  simulation: { lamps: "devices" },
  guard: { sensors: "devices", robot: "flag", calm: "minutes" },
  choreo: { moments: "fixed" },
  guests: { rooms: "rooms", shared: "rooms", open: "open", wifi: "fixed" },
};

/** The same, no matter in which order an object names its fields. What is missing is the same as undefined. */
export function same(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (typeof a !== "object" || typeof b !== "object" || !a || !b || Array.isArray(a) !== Array.isArray(b)) return false;
  if (Array.isArray(a) && a.length !== (b as unknown[]).length) return false;
  return [...new Set([...Object.keys(a), ...Object.keys(b)])].every((k) => same((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k]));
}
const without = <T,>(a: T[], b: T[]) => a.filter((x) => !b.includes(x));
const fixed = <T extends object>(table: Record<keyof T, string>, a: T, b: T) => ([...new Set([...Object.keys(a), ...Object.keys(b)])] as (keyof T)[]).filter((k) => table[k] !== "shown" && !same(a[k], b[k])) as string[];

/** Every lamp a visit may be given: in the rooms for guests, and in those that are shared with them. */
function reach(inv: Inventory, s: Settings): string[] {
  const g = s.options.guests, rooms = new Set([...g.rooms, ...g.shared, ...Object.values(g.open).flat()]);
  return inv.devices.filter((d) => isLamp(d, s) && !s.devices[d.id]?.hidden && rooms.has(s.devices[d.id]?.room ?? "")).map((d) => d.id);
}

export function review(inv: Inventory, a: Settings, b: Settings): Review {
  const unseen = fixed(FIELDS, a, b), old = new Map(a.rooms.map((r) => [r.id, r])), now = new Map(b.rooms.map((r) => [r.id, r]));
  const ids = [...new Set([...Object.keys(a.devices), ...Object.keys(b.devices)])], at = (s: Settings, id: string): Placed => s.devices[id] ?? {};
  const inRoom = (s: Settings, id: string, rooms: Map<string, Room>) => (rooms.has(at(s, id).room ?? "") ? at(s, id).room : undefined);

  const moved = ids.flatMap((id) => { const from = inRoom(a, id, old), to = inRoom(b, id, now); return from === to ? [] : [{ id, from, to }]; });
  for (const id of ids) unseen.push(...fixed(PLACED, at(a, id), at(b, id)).map((k) => `devices.${k}`));
  const changed: RoomChange[] = [];
  for (const room of b.rooms) {
    const was = old.get(room.id), came = moved.filter((m) => m.to === room.id).map(({ id, from }) => ({ id, from }));
    const left = moved.filter((m) => m.from === room.id).map((m) => m.id);
    // a device that leaves a room leaves its groups, anything else about a room that stays is not for an AI
    if (!same(was?.groups.map((g) => ({ ...g, devices: without(g.devices, left) })) ?? [], room.groups)) unseen.push("rooms.groups");
    if (was && was.icon !== room.icon) unseen.push("rooms.icon");
    const other = was && was.name !== room.name ? was.name : undefined;
    const floor = room.floor !== was?.floor && room.floor ? room.floor : undefined;
    if (was && was.floor && !room.floor) unseen.push("rooms.floor");
    if (!was || came.length || floor || other) changed.push({ room, fresh: !was, was: other, floor, came, stay: ids.filter((id) => inRoom(b, id, now) === room.id && !at(b, id).hidden).length - came.filter((c) => !at(b, c.id).hidden).length });
  }
  const stay = (list: Room[], other: Map<string, Room>) => list.filter((r) => other.has(r.id)).map((r) => r.id);
  const flag = (k: "lamp" | "hidden", on: boolean) => ids.filter((id) => !!at(b, id)[k] === on && !!at(a, id)[k] !== on);
  const guests = a.features.guests && b.features.guests ? without(reach(inv, b), reach(inv, a)) : [];

  const h = a.house, n = b.house; unseen.push(...fixed(HOUSE, h, n).map((k) => `house.${k}`), ...fixed(MESSAGES, a.messages, b.messages).map((k) => `messages.${k}`));
  const times = (kind: "work" | "free") => PHASES.flatMap((phase): TimeChange[] => {
    const was = h.skip[kind].includes(phase) ? undefined : h.plan[kind][phase], is = n.skip[kind].includes(phase) ? undefined : n.plan[kind][phase];
    return was === is ? [] : [{ phase, was, is }];
  });
  const work = times("work"), free = times("free"), plans: Review["day"]["plans"] = !h.freeOwn && !n.freeOwn && same(work, free) ? [{ kind: "all", times: work }] : [{ kind: "work", times: work }, { kind: "free", times: free }];
  const modes = (Object.keys(n.modes) as (keyof typeof n.modes)[]).filter((m) => n.modes[m] !== h.modes[m]).map((mode) => ({ mode, on: n.modes[mode] }));

  const features = FEATURES.flatMap((feature): FeatureChange[] => {
    const on = a.features[feature] === b.features[feature] ? undefined : b.features[feature], options: OptionChange[] = [];
    if (feature in OPTIONS) {
      const f = feature as keyof Options, table = OPTIONS[f] as Record<string, Kind | "fixed" | "open">, x = a.options[f] as Record<string, unknown>, y = b.options[f] as Record<string, unknown>;
      for (const option of new Set([...Object.keys(table), ...Object.keys(x), ...Object.keys(y)])) {
        const kind = table[option] ?? "fixed", was = x[option], is = y[option];
        // a feature that goes on begins to work with everything that was chosen for it before
        if (same(was, is) && (!on || kind === "fixed" || kind === "open" || is === undefined)) continue;
        if (kind === "fixed") unseen.push(`${f}.${option}`);
        else if (kind === "open") { if (!same(is, Object.fromEntries(Object.entries(was as Options["guests"]["open"]).filter(([r]) => now.has(r)).map(([r, o]) => [r, o.filter((y2) => now.has(y2))])))) unseen.push(`${f}.${option}`); }
        else if (kind === "rooms" || kind === "devices") { const added = without(is as string[], was as string[]), gone = without(was as string[], is as string[]); const stay = on ? without(is as string[], added) : []; if (added.length || gone.length || stay.length) options.push({ feature: f, option, kind, added, gone, stay }); }
        else options.push({ feature: f, option, kind, added: [], gone: [], stay: [], was, is });
      }
    }
    return on === undefined && !options.length ? [] : [{ feature, on, options }];
  });

  return {
    rooms: {
      changed, gone: a.rooms.filter((r) => !now.has(r.id)), order: !same(stay(a.rooms, now), stay(b.rooms, old)),
      names: ids.filter((id) => at(a, id).name !== at(b, id).name).map((id) => ({ id, was: at(a, id).name, is: at(b, id).name })),
      homeless: moved.filter((m) => !m.to).map(({ id, from }) => ({ id, from })), lamps: flag("lamp", true), sockets: flag("lamp", false), hidden: flag("hidden", true), shown: flag("hidden", false), guests,
    },
    day: {
      plans: plans.filter((p) => p.times.length), modes,
      ...(same([...h.freeDays].sort(), [...n.freeDays].sort()) ? {} : { days: { was: h.freeDays, is: n.freeDays } }),
      ...(same(a.messages.quiet, b.messages.quiet) ? {} : { quiet: { was: a.messages.quiet, is: b.messages.quiet } }),
    },
    features, unseen: [...new Set(unseen)],
  };
}
/** Whether a block has something to show. */
export function shows(r: Review, part: Part): boolean {
  if (part === "features") return r.features.length > 0;
  if (part === "day") return r.day.plans.length + r.day.modes.length > 0 || !!r.day.days || !!r.day.quiet;
  const { order, ...lists } = r.rooms; return order || Object.values(lists).some((l) => l.length > 0);
}
