// What a proposal of an AI changes, in blocks a person can look at. Nothing may go unsaid: a change this file does not know
// is `unseen`, and what is unseen can't be accepted.
import { FEATURES, PHASES, countsAsLamp, forget, isLamp, type Feature, type Inventory, type Phase, type Placed, type Room, type Settings } from "./model";

export const PARTS = ["rooms", "day", "features"] as const;
export type Part = (typeof PARTS)[number];

/** Exactly what one choice of parts leads to. The seal names this result: a yes is a yes to it and to nothing else. */
export interface Result { parts: Part[]; settings: Settings; seal: string }
/** As Home Assistant tells it. `settings`: what it leads to, nothing if it no longer fits · `parts`: the blocks that change something · `fewer`: every other choice of them */
export interface Proposal { id: string; way: "mcp" | "copy"; at: string; say: string; settings: Settings | null; parts: Part[]; seal: string | null; fewer: Result[] }
/** What a choice of its parts leads to. Nothing for no parts at all. */
export function leads(p: Proposal, parts: Part[]): Result | undefined {
  const all: Result[] = p.settings && p.seal ? [{ parts: p.parts, settings: p.settings, seal: p.seal }, ...p.fewer] : [];
  return parts.length ? all.find((x) => x.parts.length === parts.length && parts.every((y) => x.parts.includes(y))) : undefined;
}
/** The way in for an AI. `ours`: TARS has opened it, so it can close it as well */
export interface Entrance { entrance: "open" | "closed" | "unavailable"; ours: boolean }

export interface RoomChange { room: Room; fresh: boolean; /** the name it had */ was?: string; /** it is another kind of room now */ kind?: boolean; /** its new floor */ floor?: string; came: { id: string; from?: string }[]; stay: number }
export interface TimeChange { phase: Phase; was?: number; is?: number }
type Options = Settings["options"];
export type Kind = "rooms" | "devices" | "room" | "minutes" | "percent" | "flag" | "when";
export interface OptionChange { feature: keyof Options; option: string; kind: Kind; added: string[]; gone: string[]; /** what it had already and works with as soon as the feature goes on */ stay: string[]; /** the same ones in another order */ order?: boolean; was?: unknown; is?: unknown }
export interface FeatureChange { feature: Feature; /** switched on or off. Missing: it stays as it is */ on?: boolean; options: OptionChange[] }
export interface Review {
  rooms: { changed: RoomChange[]; gone: Room[]; order: boolean; names: { id: string; was?: string; is?: string }[]; homeless: { id: string; from?: string }[]; lamps: string[]; sockets: string[]; hidden: string[]; shown: string[]; /** what guests can switch only from now on */ guests: string[] };
  day: { plans: { kind: "work" | "free" | "all"; times: TimeChange[] }[]; days?: { was: number[]; is: number[] }; modes: { mode: keyof Settings["house"]["modes"]; on: boolean }[]; quiet?: { was: { from: number; to: number }; is: { from: number; to: number } } };
  features: FeatureChange[];
  /** where something changes that can't be shown */
  unseen: string[];
}

// The compiler asks for a decision here whenever the settings get something new. "fixed": no AI may touch it.
const FIELDS: Record<keyof Settings, "shown" | "fixed"> = { version: "fixed", language: "fixed", floors: "fixed", rooms: "shown", devices: "shown", huePaired: "fixed", house: "shown", messages: "shown", features: "shown", options: "shown", others: "fixed", look: "fixed", roomModes: "fixed", backup: "fixed" };
const HOUSE: Record<keyof Settings["house"], "shown" | "fixed"> = { freeDays: "shown", plan: "shown", freeOwn: "shown", curve: "fixed", skip: "shown", modes: "shown", hold: "fixed", power: "fixed", dusk: "fixed" };
const MESSAGES: Record<keyof Settings["messages"], "shown" | "fixed"> = { people: "fixed", quiet: "shown" };
const PLACED: Record<keyof Placed, "shown" | "fixed"> = { room: "shown", name: "shown", lamp: "shown", at: "fixed", hidden: "shown" };
const OPTIONS: { [F in keyof Options]: Record<keyof Options[F], Kind | "fixed" | "open"> } = {
  motion: { rooms: "rooms", minutes: "minutes", without: "devices", dark: "rooms" },
  evening: { on: "devices", off: "devices", when: "when", level: "fixed", until: "fixed", morning: "fixed" },
  follow: { lamps: "devices" },
  wake: { room: "room", lamps: "devices" },
  timer: { devices: "devices" },
  climate: { rooms: "rooms", from: "percent", to: "percent" },
  simulation: { lamps: "devices" },
  guard: { sensors: "devices", robot: "flag", calm: "minutes" },
  choreo: { moments: "fixed" },
  guests: { rooms: "rooms", shared: "rooms", open: "open", wifi: "fixed" },
  camera: { cameras: "fixed", watch: "fixed", empty: "fixed", sound: "fixed", people: "fixed", months: "fixed" },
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

/** Every lamp a visit may switch: in the rooms for guests, and in those that are shared with them. Nothing without guest access. */
function reach(inv: Inventory, s: Settings): string[] {
  const g = s.options.guests, rooms = new Set([...g.rooms, ...g.shared]);
  return s.features.guests ? inv.devices.filter((d) => isLamp(d, s) && !s.devices[d.id]?.hidden && rooms.has(s.devices[d.id]?.room ?? "")).map((d) => d.id) : [];
}
/** The rooms that stay dark while guests sleep, because there is no door in between. */
function rests({ rooms, options: { guests: g } }: Settings): string[] {
  const there = (id: string) => rooms.some((r) => r.id === id);
  return [...new Set(g.rooms.filter(there).flatMap((r) => g.open[r] ?? []))].filter(there);
}
/** Without what makes no difference to anybody: a mark that says no, and the time of a phase this home does without. */
function bare(inv: Inventory, s: Settings) {
  // what a socket is as long as nobody has said something
  const usual = new Map(inv.devices.map((d) => [d.id, countsAsLamp(d)]));
  const mark = (id: string, { lamp, hidden, ...p }: Placed) => ({ ...p, ...((lamp ?? usual.get(id) ?? false) === (usual.get(id) ?? false) ? {} : { lamp }), ...(hidden ? { hidden } : {}) }), h = s.house;
  const plan = (k: "work" | "free") => Object.fromEntries(PHASES.filter((p) => !h.skip[k].includes(p)).map((p) => [p, h.plan[k][p]]));
  return { ...s, devices: Object.fromEntries(Object.entries(s.devices).map(([id, p]) => [id, mark(id, p)] as const).filter(([, p]) => Object.keys(p).length)), house: { ...h, plan: { work: plan("work"), free: plan("free") }, freeDays: [...h.freeDays].sort(), skip: { work: [...h.skip.work].sort(), free: [...h.skip.free].sort() } } };
}

export function review(inv: Inventory, a: Settings, b: Settings): Review {
  const unseen = fixed(FIELDS, a, b), old = new Map(a.rooms.map((r) => [r.id, r])), now = new Map(b.rooms.map((r) => [r.id, r]));
  const ids = [...new Set([...Object.keys(a.devices), ...Object.keys(b.devices)])], at = (s: Settings, id: string): Placed => s.devices[id] ?? {};
  const inRoom = (s: Settings, id: string, rooms: Map<string, Room>) => (rooms.has(at(s, id).room ?? "") ? at(s, id).room : undefined);

  const moved = ids.flatMap((id) => { const from = inRoom(a, id, old), to = inRoom(b, id, now); return from === to ? [] : [{ id, from, to }]; });
  for (const id of ids) unseen.push(...fixed(PLACED, at(a, id), at(b, id)).map((k) => `devices.${k}`));
  // it can lose its room, but whoever gives something to a device this page does not know speaks of another home than the one that is shown
  const known = new Set(inv.devices.map((d) => d.id)), given = (x: Placed, y: Placed) => (!!y.room && y.room !== x.room) || y.name !== x.name || (y.lamp ?? null) !== (x.lamp ?? null) || !!y.hidden !== !!x.hidden;
  if (ids.some((id) => !known.has(id) && given(at(a, id), at(b, id)))) unseen.push("devices.unknown");
  const changed: RoomChange[] = [];
  for (const room of b.rooms) {
    const was = old.get(room.id), came = moved.filter((m) => m.to === room.id).map(({ id, from }) => ({ id, from }));
    const left = moved.filter((m) => m.from === room.id).map((m) => m.id);
    // a device that leaves a room leaves its groups, anything else about a room that stays is not for an AI
    if (!same(was?.groups.map((g) => ({ ...g, devices: without(g.devices, left) })) ?? [], room.groups)) unseen.push("rooms.groups");
    const kind = !!was && was.icon !== room.icon;
    const other = was && was.name !== room.name ? was.name : undefined;
    const floor = room.floor !== was?.floor && room.floor ? room.floor : undefined;
    if (was && was.floor && !room.floor) unseen.push("rooms.floor");
    if (!was || came.length || floor || other || kind) changed.push({ room, fresh: !was, was: other, ...(kind ? { kind } : {}), floor, came, stay: ids.filter((id) => inRoom(b, id, now) === room.id && !at(b, id).hidden).length - came.filter((c) => !at(b, c.id).hidden).length });
  }
  const stay = (list: Room[], other: Map<string, Room>) => list.filter((r) => other.has(r.id)).map((r) => r.id);
  const flag = (k: "hidden", on: boolean) => ids.filter((id) => !!at(b, id)[k] === on && !!at(a, id)[k] !== on);
  // a socket of Hue is a lamp as long as nobody says something else
  const devices = new Map(inv.devices.map((d) => [d.id, d])), lampIn = (s: Settings, id: string) => { const d = devices.get(id); return d ? countsAsLamp(d, at(s, id)) : !!at(s, id).lamp; }, lit = (on: boolean) => ids.filter((id) => lampIn(b, id) === on && lampIn(a, id) !== on);
  const guests = without(reach(inv, b), reach(inv, a));
  // exactly what Home Assistant does to the options when a room goes
  const left = { ...a, options: structuredClone(a.options) }; forget(left, ...a.rooms.filter((r) => !now.has(r.id)).map((r) => r.id));

  const h = a.house, n = b.house; unseen.push(...fixed(HOUSE, h, n).map((k) => `house.${k}`), ...fixed(MESSAGES, a.messages, b.messages).map((k) => `messages.${k}`));
  const times = (kind: "work" | "free") => PHASES.flatMap((phase): TimeChange[] => {
    const was = h.skip[kind].includes(phase) ? undefined : h.plan[kind][phase], is = n.skip[kind].includes(phase) ? undefined : n.plan[kind][phase];
    return was === is ? [] : [{ phase, was, is }];
  });
  const work = times("work"), free = times("free"), plans: Review["day"]["plans"] = !h.freeOwn && !n.freeOwn && same(work, free) ? [{ kind: "all", times: work }] : [{ kind: "work", times: work }, { kind: "free", times: free }];
  const modes = (Object.keys(n.modes) as (keyof typeof n.modes)[]).filter((m) => n.modes[m] !== h.modes[m]).map((mode) => ({ mode, on: n.modes[mode] }));

  const features = FEATURES.flatMap((feature): FeatureChange[] => {
    const on = a.features[feature] === b.features[feature] ? undefined : b.features[feature], options: OptionChange[] = [];
    if (feature === "camera") {
      // nobody films a home because an AI said so, and what belongs to it is the person's alone. Only a room that goes may take a camera with it.
      if (on) unseen.push("features.camera");
      for (const k of Object.keys(OPTIONS.camera) as (keyof Options["camera"])[]) if (!same(left.options.camera[k], b.options.camera[k])) unseen.push(`camera.${k}`);
      const gone = without(a.options.camera.cameras.map((c) => c.id), b.options.camera.cameras.map((c) => c.id));
      if (gone.length) options.push({ feature, option: "cameras", kind: "devices", added: [], gone, stay: [] });
    } else if (feature in OPTIONS) {
      const f = feature as keyof Options, table = OPTIONS[f] as Record<string, Kind | "fixed" | "open">, x = a.options[f] as Record<string, unknown>, y = b.options[f] as Record<string, unknown>;
      for (const option of new Set([...Object.keys(table), ...Object.keys(x), ...Object.keys(y)])) {
        const kind = table[option] ?? "fixed"; let was = x[option], is = y[option];
        if (kind === "open") { if (!same(is, left.options.guests.open)) unseen.push(`${f}.${option}`); was = rests(a); is = rests(b); }
        // a feature that goes on begins to work with everything that was chosen for it before
        if (same(was, is) && (!on || kind === "fixed" || is === undefined)) continue;
        if (kind === "fixed") unseen.push(`${f}.${option}`);
        else if (kind === "rooms" || kind === "devices" || kind === "open") {
          const added = without(is as string[], was as string[]), gone = without(was as string[], is as string[]), order = !added.length && !gone.length && !same(was, is);
          // a room that went long ago does nothing
          const stay = on ? without(is as string[], added).filter((x) => kind === "devices" || now.has(x)) : [];
          if (added.length || gone.length || stay.length || order) options.push({ feature: f, option, kind: kind === "devices" ? kind : "rooms", added, gone, stay, ...(order ? { order } : {}) });
        }
        else options.push({ feature: f, option, kind, added: [], gone: [], stay: [], was, is });
      }
    }
    return on === undefined && !options.length ? [] : [{ feature, on, options }];
  });

  const found: Review = {
    rooms: {
      changed, gone: a.rooms.filter((r) => !now.has(r.id)), order: !same(stay(a.rooms, now), stay(b.rooms, old)),
      names: ids.filter((id) => at(a, id).name !== at(b, id).name).map((id) => ({ id, was: at(a, id).name, is: at(b, id).name })),
      homeless: moved.filter((m) => !m.to).map(({ id, from }) => ({ id, from })), lamps: lit(true), sockets: lit(false), hidden: flag("hidden", true), shown: flag("hidden", false), guests,
    },
    day: {
      plans: plans.filter((p) => p.times.length), modes,
      ...(same([...h.freeDays].sort(), [...n.freeDays].sort()) ? {} : { days: { was: h.freeDays, is: n.freeDays } }),
      ...(same(a.messages.quiet, b.messages.quiet) ? {} : { quiet: { was: a.messages.quiet, is: b.messages.quiet } }),
    },
    features, unseen: [],
  };
  // the last net: it is something else, and not a word about it
  if (!unseen.length && !moves(found) && !same(bare(inv, a), bare(inv, b))) unseen.push("anything");
  return { ...found, unseen: [...new Set(unseen)] };
}
/** Whether a block has something to show. */
export function shows(r: Review, part: Part): boolean {
  if (part === "features") return r.features.length > 0;
  if (part === "day") return r.day.plans.length + r.day.modes.length > 0 || !!r.day.days || !!r.day.quiet;
  const { order, ...lists } = r.rooms; return order || Object.values(lists).some((l) => l.length > 0);
}
/** Whether anything changes that can be shown. */
export const moves = (r: Review) => PARTS.some((part) => shows(r, part));
