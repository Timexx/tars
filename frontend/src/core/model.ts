// What Home Assistant has (Inventory) and what the person decided (Settings).
// The assistant, the settings page and the AI tools all work on the same Settings.

export type Lang = "en" | "de";

export type Kind =
  | "light" | "plug" | "cover" | "motion" | "presence" | "contact" | "air" | "climate" | "vacuum" | "media" | "button";
export type Can = "dim" | "temp" | "color" | "gradient";

export interface Device {
  id: string;
  name: string;
  kind: Kind;
  area?: string;
  can?: Can;
  hue?: boolean;
  /** measures its power use */
  power?: boolean;
}
export type GroupSource = "hue_room" | "hue_zone" | "light_group";
/**
 * What TARS makes of something that already switches light, see docs/takeover.md.
 * clash: only light, every lamp certain · more: does other things as well · unsure: can't be read for certain ·
 * hand, safety, off: stay as they are · other: something outside Home Assistant
 */
export type Verdict = "clash" | "more" | "unsure" | "hand" | "safety" | "off" | "other";
/** `until`: it also switches off, at the beginning of that one */
export type Match = { by: "motion" } | { by: "wake" } | { by: "phase"; phase: Phase; until?: Phase };
export interface Found {
  id: string;
  name: string;
  verdict: Verdict;
  from: "ha" | "hue" | "outside";
  icon: string;
  /** what it does today, one sentence in the person's language */
  does: string;
  lamps: string[];
  /** what would stop as well */
  also?: string[];
  /** the part of TARS that does the same */
  match?: Match;
  /** how often it ran in the last ten days */
  runs?: number;
  /** is on again after every restart */
  returns?: boolean;
  /** changes with every change of the automation */
  fingerprint?: string;
}
/** What this home already does, taken over as a suggestion. `from` is the name people know it by. */
export type Learned = { from: string } & (
  | { what: "time"; phase: Phase; at: number; days: "all" | "work" }
  | { what: "after"; minutes: number }
  | { what: "wake"; lamps: string[] }
  | { what: "quiet"; start: number; end: number }
);
export interface Inventory {
  name: string;
  floors: { id: string; name: string; level: number }[];
  areas: { id: string; name: string; icon: string; floor?: string }[];
  devices: Device[];
  groups: { id: string; name: string; source: GroupSource; area?: string; icon?: string; members: string[] }[];
  /** `phone` only if one with the Home Assistant app belongs to them */
  people: { id: string; name: string; phone?: "ios" | "android" }[];
  found: Found[];
  learned: Learned[];
  /** TARS couldn't read what else switches the light. That must never look like "nothing". */
  blind?: boolean;
  /** a Hue Bridge is connected to Home Assistant */
  hue: boolean;
  /** what the network looks like, for the secure guest access */
  outside: { https: boolean; proxy: boolean };
}

export const PHASES = ["early", "waking", "active", "day", "evening", "winddown", "night"] as const;
export type Phase = (typeof PHASES)[number];
/** Minutes after midnight at which a phase begins. Night may lie after midnight and is then above 1440. */
export type DayPlan = Record<Phase, number>;

/** brightness in percent, warmth in kelvin */
export interface Glow { level: number; kelvin: number }
export type Curve = Record<Phase, Glow>;

export const FEATURES = ["motion", "wake", "timer", "climate", "simulation", "guard", "choreo", "guests", "sound"] as const;
export type Feature = (typeof FEATURES)[number];

export interface Room {
  id: string;
  name: string;
  icon: string;
  floor?: string;
  /** groups of lamps inside the room, such as "Sofa corner" */
  groups: { id: string; name: string; devices: string[] }[];
}
export interface Placed {
  room?: string;
  name?: string;
  /** a socket with a lamp in it: treated as a light */
  lamp?: boolean;
  hidden?: boolean;
}
export const LEVELS = ["danger", "urgent", "normal", "quiet"] as const;
export type Level = (typeof LEVELS)[number];

/** How far a replacement really is, told by Home Assistant. Nothing here: it has not begun. */
export type Standing = { now: "switching" | "replaced" | "restoring" | "on_again" | "changed" | "gone" | "failed"; problem?: string };
export interface Decision {
  do: "keep" | "replace";
  /** confirmed although TARS has nothing that does the same */
  alone?: boolean;
  /** the fingerprint of what the person saw. If it is another one by now, nothing is switched off. */
  seen?: string;
  /** lamps the person named because TARS couldn't read them */
  lamps?: string[];
  /** what was switched on in TARS for this, so that it can be taken back */
  brought?: { feature?: Feature; rooms?: string[]; lamps?: string[] };
}
export interface Settings {
  version: 1;
  language: Lang;
  floors: { id: string; name: string }[];
  rooms: Room[];
  devices: Record<string, Placed>;
  huePaired: boolean;
  house: {
    /** 0 = Monday */
    freeDays: number[];
    plan: { work: DayPlan; free: DayPlan };
    /** days off have times of their own. Until then they are the same as on workdays. */
    freeOwn: boolean;
    /** how bright and how warm the light is at each time, see curve.ts */
    curve: Curve;
    /** times of the day this home does without. The one before simply goes on. */
    skip: { work: Phase[]; free: Phase[] };
    modes: { holiday: boolean; away: boolean; guests: boolean; party: boolean };
    /** how long something set by hand wins over the automatic */
    hold: "hour" | "night" | "morning";
  };
  messages: { people: Record<string, Level[]>; quiet: { from: number; to: number } };
  features: Record<Feature, boolean>;
  options: {
    motion: { rooms: string[]; minutes: number };
    /** the time is that of "waking", on every kind of day that has it */
    wake: { room?: string; lamps: string[] };
    timer: { devices: string[] };
    climate: { rooms: string[]; from: number; to: number };
    simulation: { lamps: string[] };
    guard: { sensors: string[]; robot: boolean; calm: number };
    guests: { rooms: string[]; shared: string[]; wifi: string };
  };
  /** what the person decided about things that already switch light. Without an entry they stay on. */
  others: Record<string, Decision>;
  backup: boolean;
}

export const isLamp = (d: Device, s: Settings) => d.kind === "light" || (d.kind === "plug" && !!s.devices[d.id]?.lamp);
export const roomOf = (s: Settings, id: string) => s.devices[id]?.room;
export const nameOf = (s: Settings, d: Device) => s.devices[d.id]?.name ?? d.name;
export const devicesIn = (inv: Inventory, s: Settings, room: string) =>
  inv.devices.filter((d) => s.devices[d.id]?.room === room && !s.devices[d.id]?.hidden);
export const homeless = (inv: Inventory, s: Settings) =>
  inv.devices.filter((d) => !s.devices[d.id]?.hidden && !s.rooms.some((r) => r.id === s.devices[d.id]?.room));

export const clock = (min: number) => {
  const m = ((Math.round(min) % 1440) + 1440) % 1440;
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
};

/** Begin of the drawn day: 3 o'clock. Everything before belongs to the evening before. */
export const DAY_START = 180;
const DAY_END = DAY_START + 1440;

export interface Move { phase: Phase; to: number }
const GAP = 15;

/** How early and how late a time can be, so that the others still fit beside it. */
export function limits(phase: Phase): [number, number] {
  const i = PHASES.indexOf(phase);
  return [DAY_START + (i + 1) * GAP, DAY_END - (PHASES.length - i) * GAP];
}
/** Moves one time. Neighbours only make room when it reaches them, everything else stays. */
export function movePhase(plan: DayPlan, { phase, to }: Move): DayPlan {
  const next = { ...plan }, i = PHASES.indexOf(phase), [low, high] = limits(phase);
  // two times that already sit closer together may stay that close
  const room = (k: number) => Math.min(GAP, plan[PHASES[k + 1]] - plan[PHASES[k]]);
  next[phase] = Math.min(high, Math.max(low, Math.round(to / 5) * 5));
  for (let k = i - 1; k >= 0 && next[PHASES[k]] > next[PHASES[k + 1]] - room(k); k--) next[PHASES[k]] = next[PHASES[k + 1]] - room(k);
  for (let k = i + 1; k < PHASES.length && next[PHASES[k]] < next[PHASES[k - 1]] + room(k - 1); k++) next[PHASES[k]] = next[PHASES[k - 1]] + room(k - 1);
  return next;
}
/**
 * The plan after a row of moves. Each time counts with its last move only, always starting from the same plan:
 * whoever had to make room goes back to its place as soon as there is space again.
 */
export const replay = (start: DayPlan, moves: Move[]): DayPlan => moves.reduce(movePhase, start);

const LAMP_WORDS = /lamp|light|leuchte|licht/i;
/** Rooms that exist already: areas in Home Assistant, and Hue rooms that have no area of their own there. */
export const knownRooms = (inv: Inventory): Inventory["areas"] =>
  [...inv.areas, ...inv.groups.filter((g) => g.source === "hue_room" && !inv.areas.some((a) => a.id === g.area)).map((g) => ({ id: g.id, name: g.name, icon: g.icon ?? "mdi:home-outline" }))];

/** Fits most people: surveys see most of them get up between 6 and 8 and go to bed around 11 on workdays. */
const DAY: DayPlan = { early: 330, waking: 390, active: 420, day: 510, evening: 1080, winddown: 1290, night: 1380 };

/** Warm all day. Many people find cold light unpleasant at home, in the morning most of all. */
export const CURVE: Curve = {
  early: { level: 15, kelvin: 2000 }, waking: { level: 60, kelvin: 2200 }, active: { level: 100, kelvin: 3000 }, day: { level: 100, kelvin: 3500 },
  evening: { level: 70, kelvin: 2700 }, winddown: { level: 35, kelvin: 2200 }, night: { level: 5, kelvin: 2000 },
};

/** Which time of the day it is. Before the first one of the day, the last one still goes on. */
export function phaseAt(plan: DayPlan, minute: number, skip: Phase[] = []): Phase {
  const used = PHASES.filter((p) => !skip.includes(p));
  return used.filter((p) => minute >= plan[p]).at(-1) ?? used.at(-1) ?? "night";
}

/** The first proposal: everything that is already known, nothing invented. */
export function suggest(inv: Inventory, language: Lang): Settings {
  const devices: Record<string, Placed> = {};
  for (const d of inv.devices) {
    // a device without an area may still sit in a Hue room
    const hue = inv.groups.find((g) => g.source === "hue_room" && g.members.includes(d.id)), area = d.area ?? (inv.areas.some((a) => a.id === hue?.area) ? hue!.area : hue?.id);
    devices[d.id] = { ...(area ? { room: area } : {}), ...(d.kind === "plug" && LAMP_WORDS.test(d.name) ? { lamp: true } : {}) };
  }
  const list: Room[] = knownRooms(inv).map((a) => ({ id: a.id, name: a.name, icon: a.icon, floor: a.floor, groups: [] }));
  // zones and light groups that lie within one room become a group there, never an extra lamp
  for (const g of inv.groups) {
    if (g.source === "hue_room") continue;
    for (const room of list) {
      const inside = g.members.filter((m) => devices[m]?.room === room.id);
      const lamps = inv.devices.filter((d) => d.kind === "light" && devices[d.id]?.room === room.id).length;
      if (inside.length > 1 && inside.length === g.members.length && inside.length < lamps) room.groups.push({ id: `${g.id}_${room.id}`, name: g.name, devices: inside });
    }
  }
  const has = (...k: Kind[]) => inv.devices.filter((d) => k.includes(d.kind) && devices[d.id]?.room);
  const sensors = has("motion", "presence");
  const bedroom = list.find((r) => /bed/.test(r.icon));
  const lampsIn = (room?: string) => inv.devices.filter((d) => d.kind === "light" && room && devices[d.id]?.room === room);
  // what the home already does comes before what suits most people
  const learned = <W extends Learned["what"]>(what: W) => inv.learned.filter((l): l is Extract<Learned, { what: W }> => l.what === what);
  const times = learned("time"), wake = learned("wake")[0], quiet = learned("quiet")[0], after = learned("after").map((l) => l.minutes);
  const plan = times.reduce((p, l) => movePhase(p, { phase: l.phase, to: l.at }), { ...DAY } as DayPlan);
  const wakeLamps = wake?.lamps.filter((id) => devices[id]?.room) ?? [], wakeRoom = (wakeLamps.length && devices[wakeLamps[0]].room) || bedroom?.id;
  return {
    version: 1,
    language,
    floors: [...inv.floors].sort((a, b) => b.level - a.level).map(({ id, name }) => ({ id, name })),
    rooms: list,
    devices,
    huePaired: false,
    house: {
      freeDays: [5, 6],
      plan: { work: plan, free: { ...plan } },
      freeOwn: false,
      curve: structuredClone(CURVE),
      skip: { work: [], free: times.filter((l) => l.phase === "waking" && l.days === "work").map((l) => l.phase) },
      modes: { holiday: true, away: true, guests: false, party: false },
      hold: "night",
    },
    messages: {
      people: Object.fromEntries(inv.people.map((p) => [p.id, ["danger", "urgent", "normal"] as Level[]])),
      quiet: { from: quiet?.start ?? 1350, to: quiet?.end ?? 420 },
    },
    features: {
      motion: sensors.length > 0, wake: wakeLamps.length > 0, timer: inv.devices.some((d) => d.kind === "plug" && !devices[d.id].lamp),
      climate: has("air").length > 0, simulation: false, guard: false, choreo: false, guests: false, sound: false,
    },
    options: {
      motion: { rooms: [...new Set(sensors.map((d) => devices[d.id].room!))], minutes: after.length ? Math.max(...after) : 3 },
      wake: { room: wakeRoom, lamps: wakeLamps.length ? wakeLamps : lampsIn(wakeRoom).map((d) => d.id) },
      timer: { devices: inv.devices.filter((d) => d.kind === "plug" && !devices[d.id].lamp && devices[d.id].room).map((d) => d.id) },
      climate: { rooms: [...new Set(has("air").map((d) => devices[d.id].room!))], from: 40, to: 60 },
      simulation: { lamps: inv.devices.filter((d) => d.kind === "light" && /sofa|bed|pot/.test(list.find((r) => r.id === devices[d.id].room)?.icon ?? "")).slice(0, 6).map((d) => d.id) },
      guard: { sensors: [...sensors, ...has("contact")].map((d) => d.id), robot: inv.devices.some((d) => d.kind === "vacuum"), calm: 10 },
      guests: { rooms: [], shared: [], wifi: "" },
    },
    others: {},
    backup: true,
  };
}

/** Takes in what has turned up since, such as the lamps of a bridge. What the person arranged stays as it is. */
export function adopt(inv: Inventory, s: Settings) {
  const fresh = suggest(inv, s.language);
  for (const d of inv.devices) {
    if (s.devices[d.id]) continue;
    const place = fresh.devices[d.id], room = fresh.rooms.find((r) => r.id === place.room);
    if (room && !s.rooms.some((r) => r.id === room.id)) s.rooms.push({ ...room, groups: [] });
    s.devices[d.id] = place;
  }
}

/** Why a feature cannot be switched on yet, if so. */
export function missing(f: Feature, inv: Inventory): "sensors" | "air" | "plug" | "phone" | "lamps" | undefined {
  const any = (...k: Kind[]) => inv.devices.some((d) => k.includes(d.kind));
  if (f === "motion" && !any("motion", "presence")) return "sensors";
  if (f === "guard" && !any("motion", "presence", "contact")) return "sensors";
  if (f === "climate" && !any("air", "climate")) return "air";
  if (f === "timer" && !any("plug", "media")) return "plug";
  if (f === "sound" && !inv.people.some((p) => p.phone === "ios")) return "phone";
  if (["wake", "simulation", "choreo"].includes(f) && !any("light")) return "lamps";
  return undefined;
}

// ------------------------------------------------------------------ what already switches

/** Only these can be decided about. By hand, safety and what is off already are never touched. */
export const canDecide = (f: Found) => f.verdict === "clash" || f.verdict === "more" || f.verdict === "unsure" || f.verdict === "other";
/** The time of the day it would need, if that was left out */
export const leftOut = (s: Settings, m: { phase: Phase; until?: Phase }) =>
  [m.phase, m.until].find((p) => p && (s.house.skip.work.includes(p) || s.house.skip.free.includes(p)));
/** Whether TARS does the same right now: "off" = it could, but is switched off · "skipped" = the time of the day was left out */
export type Cover = "yes" | "off" | "skipped" | "none";
export function cover(inv: Inventory, s: Settings, f: Found): Cover {
  if (!f.match || f.verdict === "unsure" || f.verdict === "other") return "none";
  if (f.match.by === "phase") return leftOut(s, f.match) ? "skipped" : "yes";
  const rooms = f.lamps.map((id) => roomOf(s, id));
  if (!rooms.length || rooms.some((r) => !r || !s.rooms.some((x) => x.id === r))) return "none";
  if (f.match.by === "motion") {
    if (rooms.some((r) => !devicesIn(inv, s, r!).some((d) => d.kind === "motion" || d.kind === "presence"))) return "none";
    return s.features.motion && rooms.every((r) => s.options.motion.rooms.includes(r!)) ? "yes" : "off";
  }
  if (s.house.skip.work.includes("waking")) return "skipped";
  return s.features.wake && f.lamps.every((id) => s.options.wake.lamps.includes(id)) ? "yes" : "off";
}
/** Whether a second question is needed before it can be switched off. */
export const needsSecond = (inv: Inventory, s: Settings, f: Found) =>
  f.verdict === "more" || f.verdict === "unsure" || (f.verdict !== "other" && ["none", "skipped"].includes(cover(inv, s, f)));

/** Says yes to exactly this one. What TARS needs for it is switched on along with it. */
export function takeOver(inv: Inventory, s: Settings, f: Found, alone = false) {
  if (!canDecide(f)) return;
  const d: Decision = { do: "replace", seen: f.fingerprint, lamps: s.others[f.id]?.lamps };
  if (cover(inv, s, f) === "off") {
    const by = f.match!.by as "motion" | "wake", rooms = [...new Set(f.lamps.map((id) => roomOf(s, id)!))];
    d.brought = { feature: s.features[by] ? undefined : by };
    s.features[by] = true;
    if (by === "motion") { d.brought.rooms = rooms.filter((r) => !s.options.motion.rooms.includes(r)); s.options.motion.rooms.push(...d.brought.rooms); }
    else { d.brought.lamps = f.lamps.filter((id) => !s.options.wake.lamps.includes(id)); s.options.wake.lamps.push(...d.brought.lamps); s.options.wake.room ??= rooms[0]; }
  }
  if (alone && cover(inv, s, f) !== "yes") d.alone = true;
  s.others[f.id] = d;
}
/** Keeps it after all, and takes back what was switched on only for it. */
export function keep(s: Settings, f: Found) {
  const { brought, lamps } = s.others[f.id] ?? {};
  if (brought) {
    s.options.motion.rooms = s.options.motion.rooms.filter((r) => !brought.rooms?.includes(r));
    s.options.wake.lamps = s.options.wake.lamps.filter((id) => !brought.lamps?.includes(id));
    if (brought.feature) s.features[brought.feature] = false;
  }
  s.others[f.id] = { do: "keep", lamps };
}
/** What really happens at the start. "waiting": confirmed, but TARS doesn't do the same any more, so it stays on.
 *  "changed": it is not what the person said yes to any more. */
export function outcome(inv: Inventory, s: Settings, f: Found): "keep" | "replace" | "waiting" | "changed" {
  const d = s.others[f.id];
  if (!d || d.do === "keep" || !canDecide(f)) return "keep";
  if (f.verdict === "other") return "replace";
  if (d.seen !== f.fingerprint) return "changed";
  return d.alone || cover(inv, s, f) === "yes" ? "replace" : "waiting";
}
/** Others that stay on and switch some of the same lamps. There TARS stays out, even if this one is replaced. */
export const rivals = (inv: Inventory, s: Settings, f: Found) => {
  const mine = [...f.lamps, ...(s.others[f.id]?.lamps ?? [])];
  return inv.found.filter((o) => o.id !== f.id && canDecide(o) && outcome(inv, s, o) !== "replace").map((by) => ({ by, lamps: mine.filter((id) => by.lamps.includes(id) || s.others[by.id]?.lamps?.includes(id)) })).filter((x) => x.lamps.length);
};
/** Lamps that TARS never switches by itself, because something else stays in charge of them. */
export const keptLamps = (inv: Inventory, s: Settings) =>
  new Set(inv.found.filter((f) => canDecide(f) && outcome(inv, s, f) !== "replace").flatMap((f) => [...f.lamps, ...(s.others[f.id]?.lamps ?? [])]));
