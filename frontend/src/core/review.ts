// What a proposal of an AI changes, in blocks a person can look at. Nothing may go unsaid: a change this file does not know
// is `unseen`, and what is unseen can't be accepted.
import { FEATURES, PHASES, countsAsLamp, forget, isLamp, type Feature, type Inventory, type Moment, type Phase, type Placed, type Room, type RoomMode, type Settings } from "./model";
import { FINER, KNOWN, changes, details, type Changed, type Detail } from "./review-finer";

export const PARTS = ["rooms", "day", "features", "moments", "page"] as const;
export type Part = (typeof PARTS)[number];

/** What happens to the scenes of a room, all by their names: Home Assistant has them, not the settings. `top` and `more`: their new order.
 *  Twin: `scene_changes` in proposal.py */
export interface SceneChange { room: string; name: string; new: string[]; gone: string[]; light: string[]; names: { was: string; is: string }[]; top?: string[]; more?: string[] }
/** Exactly what one choice of parts leads to. The seal names this result: a yes is a yes to it and to nothing else. */
export interface Result { parts: Part[]; settings: Settings; scenes?: SceneChange[]; seal: string }
/** As Home Assistant tells it. `settings`: what it leads to, nothing if it no longer fits · `parts`: the blocks that change something · `fewer`: every other choice of them */
export interface Proposal { id: string; way: "mcp" | "copy"; at: string; say: string; settings: Settings | null; scenes?: SceneChange[]; parts: Part[]; seal: string | null; fewer: Result[] }
/** What a choice of its parts leads to. Nothing for no parts at all. */
export function leads(p: Proposal, parts: Part[]): Result | undefined {
  const all: Result[] = p.settings && p.seal ? [{ parts: p.parts, settings: p.settings, scenes: p.scenes, seal: p.seal }, ...p.fewer] : [];
  return parts.length ? all.find((x) => x.parts.length === parts.length && parts.every((y) => x.parts.includes(y))) : undefined;
}
/** The way in for an AI. `ours`: TARS has opened it, so it can close it as well · `whole`: it may also see and set people, guests and cameras */
export interface Entrance { entrance: "open" | "closed" | "unavailable"; ours: boolean; whole?: boolean }

export interface RoomChange { room: Room; fresh: boolean; /** the name it had */ was?: string; /** it is another kind of room now */ kind?: boolean; /** its new floor */ floor?: string; /** its groups of lamps, all of them as they will be */ groups?: { name: string; devices: string[] }[]; came: { id: string; from?: string }[]; stay: number }
export interface TimeChange { phase: Phase; was?: number; is?: number }
type Options = Settings["options"];
export type Kind = "rooms" | "devices" | "room" | "minutes" | "percent" | "flag" | "when";
export interface OptionChange { feature: keyof Options; option: string; kind: Kind; added: string[]; gone: string[]; /** what it had already and works with as soon as the feature goes on */ stay: string[]; /** the same ones in another order */ order?: boolean; was?: unknown; is?: unknown }
export interface FeatureChange { feature: Feature; /** switched on or off. Missing: it stays as it is */ on?: boolean; options: OptionChange[]; finer: Detail[] }
export interface Review {
  rooms: { changed: RoomChange[]; gone: Room[]; order: boolean; names: { id: string; was?: string; is?: string }[]; homeless: { id: string; from?: string }[]; lamps: string[]; sockets: string[]; hidden: string[]; shown: string[]; /** another place in the picture of their room */ places: string[]; /** what guests can switch only from now on */ guests: string[] };
  day: { plans: { kind: "work" | "free" | "all"; times: TimeChange[] }[]; days?: { was: number[]; is: number[] }; modes: { mode: keyof Settings["house"]["modes"]; on: boolean }[]; quiet?: { was: { from: number; to: number }; is: { from: number; to: number } }; finer: Detail[] };
  features: FeatureChange[];
  moments: { moments: Changed<Moment>[]; modes: Changed<RoomMode>[] };
  page: { finer: Detail[]; scenes: SceneChange[] };
  /** where something changes that can't be shown */
  unseen: string[];
}

// The compiler asks for a decision here whenever the settings get something new. "fixed": no AI may touch it.
const FIELDS: Record<keyof Settings, "shown" | "fixed"> = { version: "fixed", language: "shown", floors: "fixed", rooms: "shown", devices: "shown", huePaired: "fixed", house: "shown", messages: "shown", features: "shown", options: "shown", others: "fixed", look: "shown", roomModes: "shown", backup: "fixed" };
const HOUSE: Record<keyof Settings["house"], "shown" | "fixed"> = { freeDays: "shown", plan: "shown", freeOwn: "shown", curve: "shown", skip: "shown", modes: "shown", hold: "shown", power: "shown", dusk: "shown", up: "shown" };
const MESSAGES: Record<keyof Settings["messages"], "shown" | "fixed"> = { people: "shown", quiet: "shown" };
const PLACED: Record<keyof Placed, "shown" | "fixed"> = { room: "shown", name: "shown", lamp: "shown", at: "shown", hidden: "shown" };
// "finer": a row of its own in review-finer.ts · "apart": shown in a block of its own
type How = Kind | "finer" | "open" | "apart";
const OPTIONS: { [F in keyof Options]: Record<keyof Options[F], How> } = {
  motion: { rooms: "rooms", minutes: "minutes", without: "devices", dark: "rooms", each: "finer" },
  evening: { on: "devices", off: "devices", when: "when", level: "finer", until: "finer", morning: "finer", offAt: "finer" },
  follow: { lamps: "devices" },
  wake: { room: "room", lamps: "devices", each: "finer", before: "finer", stays: "finer", home: "finer" },
  timer: { devices: "devices" },
  climate: { rooms: "rooms", from: "percent", to: "percent" },
  simulation: { lamps: "devices" },
  guard: { sensors: "devices", robot: "flag", calm: "minutes" },
  choreo: { moments: "apart" },
  guests: { rooms: "rooms", shared: "rooms", open: "open", wifi: "finer" },
  camera: { cameras: "finer", watch: "finer", empty: "finer", sound: "finer", people: "finer", months: "finer" },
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

export function review(inv: Inventory, a: Settings, b: Settings, scenes: SceneChange[] = []): Review {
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
    // a device that leaves a room leaves its groups, that goes without saying
    const groups = same(was?.groups.map((g) => ({ ...g, devices: without(g.devices, left) })) ?? [], room.groups) ? undefined : room.groups.map(({ name, devices }) => ({ name, devices }));
    const kind = !!was && was.icon !== room.icon;
    const other = was && was.name !== room.name ? was.name : undefined;
    const floor = room.floor !== was?.floor && room.floor ? room.floor : undefined;
    if (was && was.floor && !room.floor) unseen.push("rooms.floor");
    if (!was || came.length || floor || other || kind || groups) changed.push({ room, fresh: !was, was: other, ...(kind ? { kind } : {}), floor, ...(groups ? { groups } : {}), came, stay: ids.filter((id) => inRoom(b, id, now) === room.id && !at(b, id).hidden).length - came.filter((c) => !at(b, c.id).hidden).length });
  }
  const stay = (list: Room[], other: Map<string, Room>) => list.filter((r) => other.has(r.id)).map((r) => r.id);
  const flag = (k: "hidden", on: boolean) => ids.filter((id) => !!at(b, id)[k] === on && !!at(a, id)[k] !== on);
  // a socket of Hue is a lamp as long as nobody says something else
  const devices = new Map(inv.devices.map((d) => [d.id, d])), lampIn = (s: Settings, id: string) => { const d = devices.get(id); return d ? countsAsLamp(d, at(s, id)) : !!at(s, id).lamp; }, lit = (on: boolean) => ids.filter((id) => lampIn(b, id) === on && lampIn(a, id) !== on);
  const guests = without(reach(inv, b), reach(inv, a));
  // exactly what Home Assistant does to the options when a room goes
  const left = { ...a, house: structuredClone(a.house), options: structuredClone(a.options) }; forget(left, ...a.rooms.filter((r) => !now.has(r.id)).map((r) => r.id));

  const h = a.house, n = b.house; unseen.push(...fixed(HOUSE, h, n).map((k) => `house.${k}`), ...fixed(MESSAGES, a.messages, b.messages).map((k) => `messages.${k}`));
  const times = (kind: "work" | "free") => PHASES.flatMap((phase): TimeChange[] => {
    const was = h.skip[kind].includes(phase) ? undefined : h.plan[kind][phase], is = n.skip[kind].includes(phase) ? undefined : n.plan[kind][phase];
    return was === is ? [] : [{ phase, was, is }];
  });
  const work = times("work"), free = times("free"), plans: Review["day"]["plans"] = !h.freeOwn && !n.freeOwn && same(work, free) ? [{ kind: "all", times: work }] : [{ kind: "work", times: work }, { kind: "free", times: free }];
  const modes = (Object.keys(n.modes) as (keyof typeof n.modes)[]).filter((m) => n.modes[m] !== h.modes[m]).map((mode) => ({ mode, on: n.modes[mode] }));

  // whoever is not among the people of this home is nobody this page could name
  const people = new Set(inv.people.map((p) => p.id)), stranger = (d: Detail) => (d.about?.of === "person" && !people.has(d.about.id)) || (d.unit === "people" && without((d.is ?? []) as string[], (d.was ?? []) as string[]).some((p) => !people.has(p)));
  const fine = (key: string, shape: Parameters<typeof details>[1], was: unknown, is: unknown, all = false) => details(key, shape, was, is, same, all).filter((d) => { if (!d.unit || stranger(d)) unseen.push(d.unit ? `${key}.unknown` : d.key); return !!d.unit; });
  const day = [...(["hold", "power", "dusk", "up", "curve"] as const).flatMap((k) => fine(`house.${k}`, FINER.house[k], left.house[k], n[k])), ...fine("messages.people", FINER.messages.people, a.messages.people, b.messages.people)];

  const features = FEATURES.flatMap((feature): FeatureChange[] => {
    const on = a.features[feature] === b.features[feature] ? undefined : b.features[feature], options: OptionChange[] = [], finer: Detail[] = [];
    if (feature in OPTIONS) {
      const f = feature as keyof Options, table = OPTIONS[f] as Record<string, How>, x = a.options[f] as Record<string, unknown>, y = b.options[f] as Record<string, unknown>, shapes = (FINER as Record<string, Record<string, Parameters<typeof details>[1]>>)[f];
      for (const option of new Set([...Object.keys(table), ...Object.keys(x), ...Object.keys(y)])) {
        const kind = table[option]; let was = x[option], is = y[option];
        if (kind === "apart") continue;
        if (kind === "finer") {
          // what a room takes with it needs no row, but a camera that stops filming does
          const cams = (v: unknown) => Object.fromEntries((v as Options["camera"]["cameras"]).map((c) => [c.id, c.rooms])), before = (left.options[f] as Record<string, unknown>)[option];
          finer.push(...(option === "cameras" ? fine(`${f}.${option}`, shapes[option], cams(was), cams(is), on) : fine(`${f}.${option}`, shapes[option], before, is, on)));
          continue;
        }
        if (kind === "open") { finer.push(...fine("guests.open", FINER.guests.open, left.options.guests.open, is)); was = rests(a); is = rests(b); }
        // a feature that goes on begins to work with everything that was chosen for it before
        if (same(was, is) && (!on || !kind || is === undefined)) continue;
        if (!kind) unseen.push(`${f}.${option}`);
        else if (kind === "rooms" || kind === "devices" || kind === "open") {
          const added = without(is as string[], was as string[]), gone = without(was as string[], is as string[]), order = !added.length && !gone.length && !same(was, is);
          // a room that went long ago does nothing
          const stay = on ? without(is as string[], added).filter((x) => kind === "devices" || now.has(x)) : [];
          if (added.length || gone.length || stay.length || order) options.push({ feature: f, option, kind: kind === "devices" ? kind : "rooms", added, gone, stay, ...(order ? { order } : {}) });
        }
        else options.push({ feature: f, option, kind, added: [], gone: [], stay: [], was, is });
      }
    }
    return on === undefined && !options.length && !finer.length ? [] : [{ feature, on, options, finer }];
  });
  const moments = changes(left.options.choreo.moments, b.options.choreo.moments, KNOWN.moments, same), rooms = changes(left.roomModes, b.roomModes, KNOWN.modes, same);
  // a room that goes takes its modes with it: nothing else may be lost without a word
  const lost = a.roomModes.filter((m) => !left.roomModes.includes(m) && !b.roomModes.some((x) => x.id === m.id)).map((was) => ({ was, what: [] }));
  unseen.push(...moments.unseen.map((k) => `moments.${k}`), ...rooms.unseen.map((k) => `roomModes.${k}`));

  const found: Review = {
    rooms: {
      changed, gone: a.rooms.filter((r) => !now.has(r.id)), order: !same(stay(a.rooms, now), stay(b.rooms, old)),
      names: ids.filter((id) => at(a, id).name !== at(b, id).name).map((id) => ({ id, was: at(a, id).name, is: at(b, id).name })),
      homeless: moved.filter((m) => !m.to).map(({ id, from }) => ({ id, from })), lamps: lit(true), sockets: lit(false), hidden: flag("hidden", true), shown: flag("hidden", false), places: ids.filter((id) => !same(at(a, id).at, at(b, id).at)), guests,
    },
    day: {
      plans: plans.filter((p) => p.times.length), modes, finer: day,
      ...(same([...h.freeDays].sort(), [...n.freeDays].sort()) ? {} : { days: { was: h.freeDays, is: n.freeDays } }),
      ...(same(a.messages.quiet, b.messages.quiet) ? {} : { quiet: { was: a.messages.quiet, is: b.messages.quiet } }),
    },
    features, moments: { moments: moments.list, modes: [...rooms.list, ...lost] },
    page: { finer: [...fine("look.picture", FINER.look.picture, a.look.picture, b.look.picture), ...fine("look.animals", FINER.look.animals, a.look.animals, b.look.animals), ...fine("language", "language", a.language, b.language)], scenes },
    unseen: [],
  };
  // the last net: it is something else, and not a word about it
  if (!unseen.length && !moves(found) && !same(bare(inv, a), bare(inv, b))) unseen.push("anything");
  return { ...found, unseen: [...new Set(unseen)] };
}
/** Whether a block has something to show. */
export function shows(r: Review, part: Part): boolean {
  if (part === "features") return r.features.length > 0;
  if (part === "day") return r.day.plans.length + r.day.modes.length + r.day.finer.length > 0 || !!r.day.days || !!r.day.quiet;
  if (part === "moments") return r.moments.moments.length + r.moments.modes.length > 0;
  if (part === "page") return r.page.finer.length + r.page.scenes.length > 0;
  const { order, ...lists } = r.rooms; return order || Object.values(lists).some((l) => l.length > 0);
}
/** Whether anything changes that can be shown. */
export const moves = (r: Review) => PARTS.some((part) => shows(r, part));
