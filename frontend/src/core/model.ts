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
export interface Inventory {
  name: string;
  floors: { id: string; name: string; level: number }[];
  areas: { id: string; name: string; icon: string; floor?: string }[];
  devices: Device[];
  groups: { id: string; name: string; source: GroupSource; area?: string; icon?: string; members: string[] }[];
  people: { id: string; name: string; phone: "ios" | "android" }[];
  automations: { id: string; name: string; lamp: string }[];
  /** a Hue Bridge is connected to Home Assistant */
  hue: boolean;
  /** what the network looks like, for the guest remote */
  outside: { https: boolean; proxy: boolean };
}

export const PHASES = ["early", "waking", "active", "day", "evening", "winddown", "night"] as const;
export type Phase = (typeof PHASES)[number];
/** Minutes after midnight at which a phase begins. Night may lie after midnight and is then above 1440. */
export type DayPlan = Record<Phase, number>;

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
    modes: { holiday: boolean; away: boolean; guests: boolean; party: boolean };
    /** how long something set by hand wins over the automatic */
    hold: "hour" | "night" | "morning";
  };
  messages: { people: Record<string, Level[]>; quiet: { from: number; to: number } };
  features: Record<Feature, boolean>;
  options: {
    motion: { rooms: string[]; minutes: number };
    wake: { room?: string; at: number; lamps: string[] };
    timer: { devices: string[] };
    climate: { rooms: string[]; from: number; to: number };
    simulation: { lamps: string[] };
    guard: { sensors: string[]; robot: boolean; calm: number };
    guests: { rooms: string[]; shared: string[]; wifi: string };
  };
  /** automations of the person that switch the same lamp: "leave" = TARS keeps its hands off that lamp */
  overlaps: Record<string, "leave" | "mine">;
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

/** Begin of the drawn day: 4 o'clock. Everything before belongs to the evening before. */
export const DAY_START = 240;

/** Moves one phase and pushes its neighbours along, so the order never breaks. */
export function movePhase(plan: DayPlan, phase: Phase, to: number, gap = 15): DayPlan {
  const next = { ...plan }, i = PHASES.indexOf(phase);
  const low = DAY_START + 15 + i * gap, high = DAY_START + 1440 - 15 - (PHASES.length - 1 - i) * gap;
  next[phase] = Math.min(high, Math.max(low, Math.round(to / 5) * 5));
  for (let k = i - 1; k >= 0; k--) next[PHASES[k]] = Math.min(next[PHASES[k]], next[PHASES[k + 1]] - gap);
  for (let k = i + 1; k < PHASES.length; k++) next[PHASES[k]] = Math.max(next[PHASES[k]], next[PHASES[k - 1]] + gap);
  return next;
}
export function phaseAt(plan: DayPlan, minute: number): Phase {
  const m = minute < DAY_START ? minute + 1440 : minute;
  let found: Phase = "night";
  for (const p of PHASES) if (m >= plan[p]) found = p;
  return found;
}

const LAMP_WORDS = /lamp|light|leuchte|licht/i;
/** Rooms that exist already: areas in Home Assistant, and Hue rooms that have no area of their own there. */
export const knownRooms = (inv: Inventory): Inventory["areas"] =>
  [...inv.areas, ...inv.groups.filter((g) => g.source === "hue_room" && !inv.areas.some((a) => a.id === g.area)).map((g) => ({ id: g.id, name: g.name, icon: g.icon ?? "mdi:home-outline" }))];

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
  return {
    version: 1,
    language,
    floors: [...inv.floors].sort((a, b) => b.level - a.level).map(({ id, name }) => ({ id, name })),
    rooms: list,
    devices,
    huePaired: false,
    house: {
      freeDays: [5, 6],
      plan: {
        work: { early: 375, waking: 405, active: 435, day: 480, evening: 1200, winddown: 1305, night: 1380 },
        free: { early: 465, waking: 510, active: 540, day: 600, evening: 1230, winddown: 1350, night: 1440 },
      },
      modes: { holiday: true, away: true, guests: false, party: false },
      hold: "night",
    },
    messages: {
      people: Object.fromEntries(inv.people.map((p) => [p.id, ["danger", "urgent", "normal"] as Level[]])),
      quiet: { from: 1350, to: 420 },
    },
    features: {
      motion: sensors.length > 0, wake: false, timer: inv.devices.some((d) => d.kind === "plug" && !devices[d.id].lamp),
      climate: has("air").length > 0, simulation: false, guard: false, choreo: false, guests: false, sound: false,
    },
    options: {
      motion: { rooms: [...new Set(sensors.map((d) => devices[d.id].room!))], minutes: 3 },
      wake: { room: bedroom?.id, at: 405, lamps: lampsIn(bedroom?.id).map((d) => d.id) },
      timer: { devices: inv.devices.filter((d) => d.kind === "plug" && !devices[d.id].lamp && devices[d.id].room).map((d) => d.id) },
      climate: { rooms: [...new Set(has("air").map((d) => devices[d.id].room!))], from: 40, to: 60 },
      simulation: { lamps: inv.devices.filter((d) => d.kind === "light" && /sofa|bed|pot/.test(list.find((r) => r.id === devices[d.id].room)?.icon ?? "")).slice(0, 6).map((d) => d.id) },
      guard: { sensors: [...sensors, ...has("contact")].map((d) => d.id), robot: inv.devices.some((d) => d.kind === "vacuum"), calm: 10 },
      guests: { rooms: [], shared: [], wifi: "" },
    },
    overlaps: Object.fromEntries(inv.automations.map((a) => [a.id, "leave" as const])),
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
