// What Home Assistant has (Inventory) and what the person decided (Settings).
// The assistant, the settings page and the AI tools all work on the same Settings.
import { compose } from "./compose";
import { say } from "./texts";

export type Lang = "en" | "de";

export type Kind =
  | "light" | "plug" | "cover" | "motion" | "presence" | "contact" | "air" | "climate" | "vacuum" | "media" | "button" | "camera";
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
  /** the entities behind it. Only whether it can see how bright it is matters here, and the picture of a camera. */
  entities?: { main?: string; lux?: string };
  /** for cameras: a recorder has older videos as well, TARS films by itself, or there are only photos. `by`: the
   *  maker of the recorder. `saves`: battery or cloud, so it is only started when something happens. */
  /** it can burn like a candle by itself */
  candle?: boolean;
  camera?: { how: "recorder" | "video" | "photos"; by?: string; saves: boolean };
}
export type GroupSource = "hue_room" | "hue_zone" | "light_group";
/**
 * What TARS makes of something that already switches light, see docs/takeover.md.
 * clash: only light, every lamp certain · more: does other things as well · unsure: can't be read for certain ·
 * hand, safety, off: stay as they are · other: something outside Home Assistant
 */
export type Verdict = "clash" | "more" | "unsure" | "hand" | "safety" | "off" | "other";
/** `until`: it also switches off, at the beginning of that one · `sun`: it goes by the sunset · `curve`: it only changes how lamps look that are on */
export type Match = { by: "motion" } | { by: "wake" } | { by: "curve" } | { by: "phase"; phase: Phase; until?: Phase; sun?: boolean };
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
  /** `phone` only if one with the Home Assistant app belongs to them. `tracked`: Home Assistant can know whether they are at home */
  people: { id: string; name: string; phone?: "ios" | "android"; tracked?: boolean }[];
  found: Found[];
  learned: Learned[];
  /** TARS couldn't read what else switches the light. That must never look like "nothing". */
  blind?: boolean;
  /** a Hue Bridge is connected to Home Assistant */
  hue: boolean;
  /** what the network looks like, for the secure guest access */
  outside: { https: boolean; proxy: boolean };
  /** when the sun rises and sets today, in minutes of the day. null where it does not */
  sun?: { rise: number | null; set: number | null };
}

export const PHASES = ["early", "waking", "active", "day", "evening", "winddown", "night"] as const;
export type Phase = (typeof PHASES)[number];
/** Minutes after midnight at which a phase begins. Night may lie after midnight and is then above 1440. */
export type DayPlan = Record<Phase, number>;

/** brightness in percent, warmth in kelvin */
export interface Glow { level: number; kelvin: number }
export type Curve = Record<Phase, Glow>;

export const FEATURES = ["motion", "evening", "follow", "wake", "timer", "climate", "simulation", "guard", "choreo", "guests", "sound", "camera"] as const;
export type Feature = (typeof FEATURES)[number];
/** What people can choose. A sound of its own (`sound`) has its place in the settings, but does nothing yet: nobody is offered it. */
export const OFFERED = FEATURES.filter((f) => f !== "sound");

/** How a lamp looks when a step of a light moment is done, see docs/moments.md. `day`: as many percent of the brightness the
 *  light of the day has, in its warmth unless a colour is named. `bri`: exactly this bright. */
export type Goal = { off: true } | ({ day: number } | { bri: number }) & { kelvin?: number; rgb?: [number, number, number] };
/** Times in milliseconds. `look`: how each lamp looks at this time of the day */
export interface Step { id: string; track: string; at: number; len: number; to: "look" | "off" | Goal; /** only if somebody is still there by then */ stay?: true }
export interface Moment {
  id: string;
  name: string;
  icon: string;
  room: string;
  /** "room": the way the light of the room comes and goes · "button": when somebody asks for it */
  plays: "room" | "button";
  /** lamps that move together. A lamp is in one of them at most. */
  tracks: { id: string; name: string; lamps: string[] }[];
  on: Step[];
  /** only for "room". Missing: the way back, by itself */
  off?: Step[];
  /** `all` always holds, a time of the day only names the lamps that are different then */
  looks: { all: Record<string, Goal> } & Partial<Record<Phase, Record<string, Goal>>>;
}

/** For a while a room is different, such as for a bath, see "Room modes" in docs/features.md. */
export interface RoomMode {
  id: string;
  name: string;
  icon: string;
  room: string;
  /** what each lamp does while it is on. A lamp that is not in here stays as it is. */
  light: Record<string, Goal>;
  /** those that burn like a candle */
  candle: string[];
  /** somebody moves. "ignore": the light stays as it is · "use": who comes in gets this light, and it goes off behind them */
  motion: "ignore" | "use";
  /** it ends once the room has been empty for so many minutes */
  empty?: number;
  /** and at this time of the day at the latest */
  until?: number;
}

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
  /** where a lamp is in the picture of its room, in percent from the left and from above. Missing: as its name suggests */
  at?: [number, number];
  hidden?: boolean;
}
/** What light on motion does differently in one room. Without a field it is as everywhere.
 *  `after`: seconds until the light goes off behind somebody · `lux`: below it is dark · `bright`: above, the light goes off again although
 *  somebody is there · `empty`: what somebody set by hand ends as soon as the room is empty · `back`: light somebody has chosen gives way
 *  to the normal one while somebody is there, and comes back afterwards: not after more than `minutes`, and only while there is light in
 *  the room `with` · `away`: also while nobody is at home */
export interface MotionRoom { after?: number; lux?: number; bright?: number; empty?: true; back?: { minutes: number; with?: string }; away?: true }
/** When the waking light begins and when it is fully bright, for an alarm time: until then, or from then on if there is no time before. As in features/wake.py. */
export const WAKE_BEFORE = 20, WAKE_RISE = 20;
export const wakeSpan = (at: number, before = WAKE_BEFORE) => ({ begins: at - before, full: before ? at : at + WAKE_RISE, rise: before || WAKE_RISE });
/** One of the lamps that wake: it begins so many minutes later, and never gets brighter than `most` percent */
export interface WakeLamp { after?: number; most?: number }
/** Darker than this is dark, in lux, in a room without a point of its own */
export const DARK_LUX = 40;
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
  brought?: { feature?: Feature; /** what had been set there while it was off */ before?: Settings["options"]["motion" | "evening" | "follow" | "wake"]; rooms?: string[]; without?: string[]; within?: string[]; lamps?: string[]; on?: string[]; off?: string[]; follow?: string[] };
}
/** The cover pictures of the home page. "none" is the light alone, as from the beginning. */
export const PICTURES = ["none", "mountains", "sea", "forest", "dunes", "aurora", "door", "flow", "arc", "lights"] as const;
export type Picture = (typeof PICTURES)[number];
/** These know the snow and the time of day outside. */
export const NATURE = ["mountains", "sea", "forest", "dunes", "aurora"] as const satisfies readonly Picture[];
export type Nature = (typeof NATURE)[number];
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
    /** a lamp that has power again. `usual`: in rooms with a sensor TARS goes on as before · `stay`: its light stays on everywhere */
    power: "usual" | "stay";
    /** the light is that of the evening as soon as the sun sets, also if the evening begins later */
    dusk: boolean;
    /** whoever stays in one of these rooms in the morning, from this minute on, is up: the day begins */
    up?: { rooms: string[]; from: number };
  };
  messages: { people: Record<string, Level[]>; quiet: { from: number; to: number } };
  features: Record<Feature, boolean>;
  options: {
    /** `without`: lamps of these rooms that stay out of it · `dark`: rooms without a light sensor that are dark in daytime as well ·
     *  `each`: what is different in one room */
    motion: { rooms: string[]; minutes: number; without: string[]; dark: string[]; each: Record<string, MotionRoom> };
    /** `on` in the evening, `off` when the night begins. `when`: at sunset, or when the evening of the day begins · `level`: always this
     *  bright, missing: as the evening of the day · `until`: an end of its own for `on`, on evenings before a workday and before a day off ·
     *  `morning`: the same light before the day begins, until a time or until it is light outside · `offAt`: everything in `off` goes off
     *  then, and not when the night begins */
    evening: { on: string[]; off: string[]; when: "dark" | "evening"; level?: number; until?: { work: number; free: number }; morning?: { from: number; until: "light" | number; lamps: string[] }; offAt?: { work: number; free: number } };
    /** lamps that go with the light of the day, no matter who switched them on */
    follow: { lamps: string[] };
    /** the time is that of "waking", on every kind of day that has it */
    /** `each`: how a lamp is different · `stays`: minutes after the alarm time until it goes off, missing: an hour · `home`: not while
     *  nobody is at home */
    /** `before`: minutes before the alarm time at which it begins, 20 if missing, see `wakeSpan` */
    wake: { room?: string; lamps: string[]; each?: Record<string, WakeLamp>; before?: number; stays?: number; home?: true };
    timer: { devices: string[] };
    climate: { rooms: string[]; from: number; to: number };
    simulation: { lamps: string[] };
    guard: { sensors: string[]; robot: boolean; calm: number };
    choreo: { moments: Moment[] };
    /** `rooms` where they sleep · `shared`: rooms whose light a visit may be given · `open`: rooms without a door in between, by the room for guests */
    guests: { rooms: string[]; shared: string[]; open: Record<string, string[]>; wifi: string };
    /** `cameras` that film, with `rooms`: only what moves there, empty: everything · `watch`: while the guard watches ·
     *  `empty`: when nobody is at home · `people`: may see it besides administrators · `months`: 0 keeps everything */
    camera: { cameras: { id: string; rooms: string[] }[]; watch: boolean; empty: boolean; sound: boolean; people: string[]; months: 0 | 1 | 3 | 6 | 12 };
  };
  /** the picture behind the large statement, for everybody at home, and whether animals live in it */
  look: { picture: Picture; animals: boolean };
  /** for a while a room is different */
  roomModes: RoomMode[];
  /** what the person decided about things that already switch light. Without an entry they stay on. */
  others: Record<string, Decision>;
  backup: boolean;
}

/** What the person said about a socket counts first. Otherwise one of Hue is a lamp, as it is for Hue itself, and any other is
 *  not. The same as `counts_as_lamp` in layers/automatic.py. */
export const countsAsLamp = (d: Device, p?: Placed) => d.kind === "light" || (d.kind === "plug" && (p?.lamp ?? (d.entities?.main ? d.entities.main.startsWith("light.") : !!d.hue)));
export const isLamp = (d: Device, s: Settings) => countsAsLamp(d, s.devices[d.id]);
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

const LAMP_WORDS = /lamp|light|leuchte|licht|christmas|xmas|weihnacht|tannenbaum|christbaum|girlande|garland/i;
/** What nobody would call a lamp, in the name of a socket of Hue */
const NO_LAMP_WORDS = /\btv\b|fernseh|television|\bbox\b|media|stream|receiver|verstärker|amplifier|speaker|lautsprecher|subwoofer|radio|konsole|console|playstation|xbox|\bpc\b|computer|laptop|monitor|drucker|printer|server|\bnas\b|router|ladeger|charger|kaffee|coffee|espresso|wasserkocher|kettle|toaster|heiz|heater|ventilator|\bfan\b|kühl|fridge|freezer|gefrier|wasch|washer|trockner|dryer|pumpe|pump|aquarium|luftreiniger|purifier|befeuchter|humidifier/i;
/** Lights for the eye, which many people have on every evening */
const DECO_WORDS = /string|fairy|garland|star|tree|candle|lichterkette|deko|stern|baum|kerze/i;
/** Rooms without a window, more often than not */
const WINDOWLESS = /shower|bath|toilet|door|stairs|coat|hanger|garage|washing|package|archive/;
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

/** Nobody films where people sleep or wash without saying so. Areas often have no icon, so the name counts as well. */
const PRIVATE_ICONS = /bed|baby|shower|bath|toilet/;
const PRIVATE_NAMES = /bed ?room|bath|shower|toilet|nursery|\bwc\b|\bbad\b|badezimmer|schlafzimmer|kinderzimmer|dusche/i;

/** Which cameras film, as docs/cameras.md suggests it: one alone everything, several each their own room if a sensor is there. */
export function filming(inv: Inventory, devices: Record<string, Placed>, rooms: Room[]): { id: string; rooms: string[] }[] {
  const open = inv.devices.filter((d) => {
    const room = rooms.find((r) => r.id === devices[d.id]?.room);
    return d.kind === "camera" && !devices[d.id]?.hidden && !(room && (PRIVATE_ICONS.test(room.icon) || PRIVATE_NAMES.test(room.name)));
  }).slice(0, 50);
  const sensed = new Set(inv.devices.filter((d) => ["motion", "presence", "contact"].includes(d.kind)).map((d) => devices[d.id]?.room));
  return open.map((d) => { const room = devices[d.id]?.room; return { id: d.id, rooms: open.length > 1 && room && sensed.has(room) ? [room] : [] }; });
}

/** The first proposal: everything that is already known, nothing invented. */
export function suggest(inv: Inventory, language: Lang): Settings {
  const devices: Record<string, Placed> = {};
  for (const d of inv.devices) {
    // a device without an area may still sit in a Hue room
    const hue = inv.groups.find((g) => g.source === "hue_room" && g.members.includes(d.id)), area = d.area ?? (inv.areas.some((a) => a.id === hue?.area) ? hue!.area : hue?.id);
    devices[d.id] = { ...(area ? { room: area } : {}), ...(d.kind === "plug" && LAMP_WORDS.test(d.name) ? { lamp: true } : d.kind === "plug" && countsAsLamp(d) && NO_LAMP_WORDS.test(d.name) ? { lamp: false } : {}) };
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
  // whoever turns over in bed must not be dazzled
  const moving = [...new Set(sensors.map((d) => devices[d.id].room!))].filter((id) => !/bed/.test(list.find((r) => r.id === id)?.icon ?? ""));
  const lamps = inv.devices.filter((d) => devices[d.id]?.room && countsAsLamp(d, devices[d.id])), named = lamps.filter((d) => DECO_WORDS.test(d.name)), sofa = (d: Device) => /sofa/.test(list.find((r) => r.id === devices[d.id].room)?.icon ?? "");
  // no string lights: then the coloured strips behind the sofa are what makes an evening
  const deco = (named.length ? named : lamps.filter((d) => d.can === "gradient" && sofa(d))).map((d) => d.id);
  const lampsIn = (room?: string) => inv.devices.filter((d) => d.kind === "light" && room && devices[d.id]?.room === room);
  // what the home already does comes before what suits most people
  const learned = <W extends Learned["what"]>(what: W) => inv.learned.filter((l): l is Extract<Learned, { what: W }> => l.what === what);
  const times = learned("time"), wake = learned("wake")[0], quiet = learned("quiet")[0], after = learned("after").map((l) => l.minutes);
  const plan = times.reduce((p, l) => movePhase(p, { phase: l.phase, to: l.at }), { ...DAY } as DayPlan);
  const wakeLamps = wake?.lamps.filter((id) => devices[id]?.room) ?? [], wakeRoom = (wakeLamps.length && devices[wakeLamps[0]].room) || bedroom?.id;
  const s: Settings = {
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
      power: "usual",
      dusk: true,
    },
    messages: {
      people: Object.fromEntries(inv.people.map((p) => [p.id, ["danger", "urgent", "normal"] as Level[]])),
      quiet: { from: quiet?.start ?? 1350, to: quiet?.end ?? 420 },
    },
    features: {
      motion: moving.length > 0, evening: false, follow: false, wake: wakeLamps.length > 0, timer: inv.devices.some((d) => d.kind === "plug" && !countsAsLamp(d, devices[d.id])),
      climate: has("air").length > 0, simulation: false, guard: false, choreo: false, guests: false, sound: false, camera: false,
    },
    options: {
      motion: { rooms: moving, minutes: after.length ? Math.max(...after) : 3, without: [], dark: moving.filter((id) => WINDOWLESS.test(list.find((r) => r.id === id)?.icon ?? "")), each: {} },
      evening: { on: deco, off: [...deco], when: "dark" },
      follow: { lamps: lamps.filter((d) => d.can).map((d) => d.id) },
      // an automation that wakes begins at its time, and so does TARS when it goes on with it
      wake: { room: wakeRoom, lamps: wakeLamps.length ? wakeLamps : lampsIn(wakeRoom).map((d) => d.id), ...(wakeLamps.length ? { before: 0 } : {}), home: true },
      timer: { devices: inv.devices.filter((d) => d.kind === "plug" && !countsAsLamp(d, devices[d.id]) && devices[d.id].room).map((d) => d.id) },
      climate: { rooms: [...new Set(has("air").map((d) => devices[d.id].room!))], from: 40, to: 60 },
      // a few of each room in which people live: a home with light in one room only looks forgotten, not lived in
      simulation: { lamps: list.filter((r) => /sofa|bed|pot/.test(r.icon)).flatMap((r) => lampsIn(r.id).slice(0, /sofa/.test(r.icon) ? 3 : 2).map((d) => d.id)) },
      guard: { sensors: [...sensors, ...has("contact")].map((d) => d.id), robot: inv.devices.some((d) => d.kind === "vacuum"), calm: 10 },
      choreo: { moments: [] },
      guests: { rooms: [], shared: [], open: {}, wifi: "" },
      camera: { cameras: filming(inv, devices, list), watch: true, empty: true, sound: false, people: [], months: 0 },
    },
    others: {},
    look: { picture: "none", animals: true },
    roomModes: [],
    backup: true,
  };
  // where people sit in the evening it is worth most
  const living = list.find((r) => /sofa/.test(r.icon));
  if (living && lampsIn(living.id).length > 2) s.options.choreo.moments.push(compose("arrive", inv, s, living.id, say(language)));
  return s;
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

/** A room that goes takes its place in the options with it, as `_forget()` in proposal.py does. Light moments stay, they are the person's work. */
export function forget(s: Settings, ...gone: string[]) {
  // a mode is nothing without its room
  s.roomModes = s.roomModes.filter((m) => !gone.includes(m.room));
  const { motion, climate, guests, wake } = s.options, rest = (list: string[]) => list.filter((r) => !gone.includes(r));
  motion.rooms = rest(motion.rooms); motion.dark = rest(motion.dark); climate.rooms = rest(climate.rooms);
  motion.each = Object.fromEntries(Object.entries(motion.each).filter(([r]) => !gone.includes(r)));
  for (const { back } of Object.values(motion.each)) if (back?.with && gone.includes(back.with)) delete back.with;
  if (s.house.up && !(s.house.up.rooms = rest(s.house.up.rooms)).length) delete s.house.up;
  guests.rooms = rest(guests.rooms); guests.shared = rest(guests.shared);
  guests.open = Object.fromEntries(Object.entries(guests.open).filter(([r]) => !gone.includes(r)).map(([r, others]) => [r, rest(others)]));
  if (wake.room && gone.includes(wake.room)) delete wake.room;
  // no rooms means everything: a camera that loses its last one stops filming instead
  s.options.camera.cameras = s.options.camera.cameras.flatMap((c) => { const left = rest(c.rooms); return left.length || !c.rooms.length ? [{ ...c, rooms: left }] : []; });
}
/** Takes a room away, or lets another one take in what is in it. */
export function dropRoom(s: Settings, id: string, into?: string) {
  const room = s.rooms.find((r) => r.id === id), other = s.rooms.find((r) => r.id === into);
  if (!room) return;
  other?.groups.push(...room.groups);
  // what a camera looks out for moves with the sensors
  if (other) for (const c of s.options.camera.cameras) if (c.rooms.includes(id)) c.rooms = [...new Set(c.rooms.map((r) => (r === id ? other.id : r)))];
  if (other) for (const m of s.roomModes) if (m.room === id) m.room = other.id;
  s.rooms = s.rooms.filter((r) => r !== room);
  for (const d of Object.values(s.devices)) if (d.room === id) { if (other) d.room = other.id; else delete d.room; }
  forget(s, id);
}

/** Why a feature cannot be switched on yet, if so. */
export function missing(f: Feature, inv: Inventory): "sensors" | "air" | "plug" | "phone" | "lamps" | "camera" | undefined {
  const any = (...k: Kind[]) => inv.devices.some((d) => k.includes(d.kind));
  if (f === "motion" && !any("motion", "presence")) return "sensors";
  if (f === "guard" && !any("motion", "presence", "contact")) return "sensors";
  if (f === "climate" && !any("air", "climate")) return "air";
  if (f === "timer" && !any("plug", "media")) return "plug";
  if (f === "sound" && !inv.people.some((p) => p.phone === "ios")) return "phone";
  if (f === "camera" && !any("camera")) return "camera";
  if (["evening", "follow", "wake", "simulation", "choreo"].includes(f) && !any("light")) return "lamps";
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
  if (f.match.by === "phase" && leftOut(s, f.match)) return "skipped";
  const rooms = f.lamps.map((id) => roomOf(s, id)), all = (list: string[]) => f.lamps.every((id) => list.includes(id)), o = s.options;
  if (!rooms.length || rooms.some((r) => !r || !s.rooms.some((x) => x.id === r))) return "none";
  if (f.match.by === "phase") return s.features.evening && (!lights(f.match) || all(o.evening.on)) && (!darkens(f.match) || all(o.evening.off)) ? "yes" : "off";
  if (f.match.by === "curve") return s.features.follow && all(o.follow.lamps) ? "yes" : "off";
  if (f.match.by === "motion") {
    if (rooms.some((r) => !devicesIn(inv, s, r!).some((d) => d.kind === "motion" || d.kind === "presence"))) return "none";
    return s.features.motion && rooms.every((r) => o.motion.rooms.includes(r!)) && !f.lamps.some((id) => o.motion.without.includes(id)) ? "yes" : "off";
  }
  if (s.house.skip.work.includes("waking")) return "skipped";
  return s.features.wake && all(o.wake.lamps) ? "yes" : "off";
}
/** Whether it switches on at that time, and whether it switches off. "Night" means going off. */
const lights = (m: { phase: Phase }) => m.phase !== "night";
const darkens = (m: { phase: Phase; until?: Phase }) => m.phase === "night" || !!m.until;
/** Whether a second question is needed before it can be switched off. */
export const needsSecond = (inv: Inventory, s: Settings, f: Found) =>
  f.verdict === "more" || f.verdict === "unsure" || (f.verdict !== "other" && ["none", "skipped"].includes(cover(inv, s, f)));

/** Says yes to exactly this one. What TARS needs for it is switched on along with it. */
export function takeOver(inv: Inventory, s: Settings, f: Found, alone = false) {
  if (!canDecide(f)) return;
  const d: Decision = { do: "replace", seen: f.fingerprint, lamps: s.others[f.id]?.lamps };
  if (cover(inv, s, f) === "off") {
    const m = f.match!, by = m.by === "phase" ? "evening" : m.by === "curve" ? "follow" : m.by, o = s.options;
    /** what is missing in a list goes in, and is remembered */
    const add = (list: string[], ids: string[]) => { const fresh = [...new Set(ids)].filter((id) => !list.includes(id)); list.push(...fresh); return fresh; };
    // said yes once more: what the first yes brought is not forgotten
    const first = s.others[f.id]?.do === "replace" ? s.others[f.id]?.brought : undefined;
    const got: NonNullable<Decision["brought"]> = (d.brought = {});
    if (!s.features[by]) {
      // it begins with exactly this one. What was suggested there before does not come along unasked.
      Object.assign(got, { feature: by, before: structuredClone(o[by]) });
      s.features[by] = true;
      if (m.by === "motion") { o.motion.rooms = []; o.motion.without = []; }
      else if (m.by === "wake") o.wake = { lamps: [], before: 0 };
      else if (m.by === "curve") o.follow = { lamps: [] };
      else o.evening = { on: [], off: [], when: m.sun ? "dark" : "evening" };
    }
    if (m.by === "motion") {
      const q = o.motion;
      got.rooms = add(q.rooms, f.lamps.map((id) => roomOf(s, id)!));
      // in a room that is new to it, TARS lights exactly what was lit before
      got.without = add(q.without, got.rooms.flatMap((r) => devicesIn(inv, s, r)).filter((x) => isLamp(x, s) && !f.lamps.includes(x.id)).map((x) => x.id));
      got.within = q.without.filter((id) => f.lamps.includes(id));
      q.without = q.without.filter((id) => !f.lamps.includes(id));
    } else if (m.by === "wake") { got.lamps = add(o.wake.lamps, f.lamps); o.wake.room ??= roomOf(s, f.lamps[0]); }
    else if (m.by === "curve") got.follow = add(o.follow.lamps, f.lamps);
    else {
      if (lights(m)) got.on = add(o.evening.on, f.lamps);
      if (darkens(m)) got.off = add(o.evening.off, f.lamps);
    }
    if (first) for (const [key, was] of Object.entries(first) as [keyof typeof got, unknown][]) {
      if (Array.isArray(was)) Object.assign(got, { [key]: [...new Set([...was, ...((got[key] as string[] | undefined) ?? [])])] });
      else if (got[key] === undefined) Object.assign(got, { [key]: was });
    }
  } else if (s.others[f.id]?.do === "replace" && s.others[f.id]!.brought) d.brought = s.others[f.id]!.brought;
  if (alone && cover(inv, s, f) !== "yes") d.alone = true;
  s.others[f.id] = d;
}
/** The lists a yes can put something into, by where they are in the settings */
const LISTS = [["rooms", "motion", "rooms"], ["without", "motion", "without"], ["lamps", "wake", "lamps"], ["on", "evening", "on"], ["off", "evening", "off"], ["follow", "follow", "lamps"]] as const;
/** Keeps it after all, and takes back what was switched on only for it. What others need, and what the person has set up since, stays. */
export function keep(inv: Inventory, s: Settings, f: Found) {
  const { brought, lamps } = s.others[f.id] ?? {};
  s.others[f.id] = { do: "keep", lamps };
  if (!brought) return;
  const o = s.options, rest = inv.found.filter((x) => x.id !== f.id && canDecide(x) && s.others[x.id]?.do === "replace" && cover(inv, s, x) === "yes");
  /** what another yes needs as well stays, and from now on belongs to that one: it takes it back when it is kept */
  const heir = (key: (typeof LISTS)[number][0] | "within", id: string): boolean => {
    const next = rest.find((x) => {
      const by = x.match!.by, own = x.lamps.includes(id), m = x.match as { phase: Phase; until?: Phase };
      if (key === "rooms") return by === "motion" && x.lamps.some((l) => roomOf(s, l) === id);
      // the room stays because of that one, so what was dark there stays dark
      if (key === "without") return by === "motion" && !own && x.lamps.some((l) => roomOf(s, l) === roomOf(s, id));
      if (key === "within") return by === "motion" && own;
      return own && (key === "lamps" ? by === "wake" : key === "follow" ? by === "curve" : by === "phase" && (key === "on" ? lights(m) : darkens(m)));
    });
    if (next) { const b = (s.others[next.id]!.brought ??= {}); b[key] = [...new Set([...(b[key] ?? []), id])]; }
    return !!next;
  };
  for (const [key, feature, list] of LISTS) {
    const all = o[feature] as unknown as Record<string, string[]>, gone = (brought[key] ?? []).filter((id) => !heir(key, id));
    if (gone.length) all[list] = all[list].filter((id) => !gone.includes(id));
  }
  const back = (brought.within ?? []).filter((id) => !heir("within", id));
  if (back.length) o.motion.without = [...new Set([...o.motion.without, ...back])];
  const feature = brought.feature;
  if (!feature) return;
  const by = { motion: "motion", wake: "wake", evening: "phase", follow: "curve" }[feature as "motion"], next = rest.find((x) => x.match!.by === by);
  // somebody else relies on it now, and takes it back when they are kept
  if (next) { const d = s.others[next.id]!; d.brought = { ...d.brought, feature, before: brought.before }; return; }
  const own = LISTS.some(([, x, list]) => x === feature && list !== "without" && (o[x] as unknown as Record<string, string[]>)[list].length > 0);
  if (own) return; // the person has added something of their own since
  s.features[feature] = false;
  if (brought.before) Object.assign(o, { [feature]: brought.before });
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
