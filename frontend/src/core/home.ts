// What TARS tells everybody who is signed in: rooms, devices and what is going on. No settings, no people, nothing about
// other automations. The twin is custom_components/tars/home.py. What the devices are doing comes from `hass.states`.
import type { Can, Goal, Kind, Lang, Level, Phase, Picture } from "./model";
import type { Place } from "./tone";

export interface HomeDevice {
  id: string;
  name: string;
  kind: Kind;
  /** missing: has no room yet */
  room?: string;
  /** a lamp, or a socket with a lamp in it */
  light: boolean;
  can?: Can;
  /** may go off by itself after a while */
  timer?: boolean;
  /** how long a blind takes for the whole way, as soon as TARS has seen it */
  seconds?: number;
  entities: { main: string; power?: string; battery?: string; temperature?: string; humidity?: string; lux?: string; occupancy?: string; /** locks the switch of a blind at the wall */ lock?: string };
  /** the lights of a strip with several colours, in order */
  segments?: string[];
}
/** One of the colours a scene or a light moment makes, white or not. `l`: how bright, in percent */
export type SceneColour = { k: number; l: number } | { h: number; s: number; l: number };
export interface HomeScene {
  /** the entity */
  id: string;
  name: string;
  /** the part of the room it belongs to, such as a Hue zone. Missing: the whole room */
  part?: string;
  /** Hue knows several of this name here. For people they are one, and the last used counts */
  twins?: string[];
  /** other rooms in which it switches something as well */
  also?: string[];
  /** somebody has saved it in TARS, so it can be changed here */
  own?: string;
  /** not on the page of the room, only among all of them */
  more?: boolean;
  /** how it looks, side by side as on the wheel, at most five. Missing: nobody knows, or it makes everything dark */
  colors?: SceneColour[];
}
export interface HomeRoom {
  id: string;
  name: string;
  icon: string;
  floor?: string;
  groups: { id: string; name: string; devices: string[] }[];
  scenes: HomeScene[];
  /** TARS switches something here by itself */
  automatic: boolean;
  /** by hand until then */
  hold?: string;
  /** left alone for as long as this is on. Empty: something this person may not see */
  kept?: string;
  /** the colours used last here, at most eight, each in its place */
  tones: Place[];
}
/** One of the next fourteen mornings. Minutes of the day, null: no light. `usual`: what the plan of the week says. */
export interface WakeDay { date: string; at: number | null; usual: number | null }
/** One evening or morning. `to`: when it usually ends · `most`: how late it can end for once · `light`: because it is light outside then ·
 *  `lamps`: until when each of them stays on, null: not this time · `stays`: those that do not go off by themselves */
export interface EveningTime { is: "evening" | "morning"; from: string; to: string; most: string; light?: boolean; stays?: string[]; lamps: Record<string, string | null> }
/** A blind on its way, in percent closed. `seconds`: for the whole way, `passed`: since it set off */
export interface BlindRun { from: number; to: number; seconds: number; passed: number; stopped?: boolean }
/** `report`: of the cameras, only for who may see them. `open` and `buttons`: of an extra or an automation of the person */
export interface HomeMessage { id: string; level: Level; title: string | null; message: string; at: string; report?: string; open?: string; buttons?: { id: string; title: string }[] }
export type ModeName = "holiday" | "away" | "guests" | "party";
export interface Home {
  name: string;
  language: Lang;
  /** the setup is finished */
  started: boolean;
  /** may open the settings */
  admin: boolean;
  floors: { id: string; name: string }[];
  rooms: HomeRoom[];
  devices: HomeDevice[];
  /** only the modes this home uses. `entity` is the switch behind it. */
  modes: Partial<Record<ModeName, { entity: string; on: boolean }>>;
  /** `turned`: the night, or the day, has begun before its time, and that can be taken back · `may`: what may begin now */
  day: { phase: Phase; off: boolean; next: { phase: Phase; at: string }[]; turned?: "night" | "up"; may?: "night" | "up" } | null;
  /** how the light should be right now. Nothing while everybody is away. */
  light: { level: number; kelvin: number } | null;
  /** why a lamp is on or off, only as long as nobody touched it since */
  why: Record<string, { reason: string; on: boolean; at: string }>;
  messages: HomeMessage[];
  /** light moments, see docs/moments.md: those that are the light of a room first */
  moments: HomeMoment[];
  /** the modes of the rooms, in the order of the settings */
  roomModes: HomeRoomMode[];
  /** when a device goes off by itself, by device */
  timers: Record<string, string>;
  /** the next waking light. `at`: the alarm time · `before`: so many minutes before it begins, see `wakeSpan` · `skip`: it is left out once · `now`: it is getting brighter */
  wake: { room: string; at: string; before: number; skip: boolean; now: boolean; days: WakeDay[] } | null;
  /** the light of the evening, and of the morning if there is one: the next time of each, until it is over */
  evening: EveningTime[] | null;
  /** blinds that somebody has sent somewhere, by device, until they are there */
  blinds: Record<string, BlindRun>;
  /** rooms in which TARS watches the air: the mean of a day, and what is wrong with it */
  air: Record<string, { mean?: number; bad?: "damp" | "dry"; since?: string }>;
  /** good air, in percent of humidity */
  band: { from: number; to: number } | null;
  /** where the air outside is measured: in the garden or by the weather report */
  outside: HomeOutside | null;
  /** in which temperatures are told where nothing else says so, "°C" or "°F" */
  unit?: string;
  /** while everybody is away. `gone`: they have really left · `simulation`: when there is light in between */
  away: { gone: boolean; since: string; simulation?: { from: string; until: string } } | null;
  /** rooms that belong to a visit right now, without any name. Nothing while guest access is off. */
  guests: { room: string; until: string }[] | null;
  /** what waits for an answer of an administrator: the proposal of their AI, or whether Home Assistant should open with TARS */
  offer: "proposal" | "start_page" | null;
  /** the picture behind the large statement, if somebody has chosen one, and the sky it shows */
  picture?: HomePicture | null;
  /** its time zone. Missing: the one of this device */
  zone?: string;
  /** who watches over the house, and what has moved, the newest first */
  guard: { state: "waiting" | "watching"; since: string; seen: HomeSight[] } | null;
}
/** `sky`: how light it is outside · `snow`: falling, or on its way within two days · `sun`: from its rise to its setting while it
 *  is up, otherwise from its setting to its rise. Only told to the picture that shows it. */
export interface HomePicture { is: Exclude<Picture, "none">; animals: boolean; sky: "day" | "dusk" | "dark"; snow: "now" | "soon" | null; sun: { up: boolean; from: string; until: string } | null }
/** Where the air outside is measured, by entity or "entity@attribute". `room`: the garden, if something there measures ·
 *  `report`: then the weather report as well, to reckon with where the garden does not know both */
export interface HomeOutside { room?: string; temperature?: string; humidity?: string; report?: { temperature: string; humidity: string } }
export interface HomeMoment {
  id: string;
  name: string;
  icon: string;
  room: string;
  /** "room": the way the light of the room comes and goes · "button": when somebody taps it */
  plays: "room" | "button";
  /** when each lamp begins, in milliseconds, by device */
  on: Record<string, number>;
  off?: Record<string, number>;
  /** it stands: nobody has changed one of its lamps since */
  now?: boolean;
  /** it takes longer than ten seconds and is running until then */
  until?: string;
  /** how a moment that somebody taps looks at its end, or on the way there if it ends in the dark */
  colors?: SceneColour[];
}
/** For a while a room is different, such as for a bath. Only with the lamps this person may see. */
export interface HomeRoomMode {
  id: string;
  name: string;
  icon: string;
  room: string;
  light: Record<string, Goal>;
  candle: string[];
  motion: "ignore" | "use";
  empty?: number;
  until?: number;
  /** its switch in Home Assistant */
  entity?: string;
  /** it is on, since then */
  on?: string;
}
/** Something moved or opened while everybody was away. */
export interface HomeSight { id: string; device: string; name: string; room?: string; at: string; until: string }

export const modesOf = (home: Home, room: string) => home.roomModes.filter((m) => m.room === room);
export const roomDevices = (home: Home, room: string) => home.devices.filter((d) => d.room === room);
export const lampsOf = (home: Home, room: string) => home.devices.filter((d) => d.light && d.room === room);
export const deviceOf = (home: Home, id: string) => home.devices.find((d) => d.id === id);
/** What comes first right now: a danger, then something urgent. The large statement says it. */
export const hotOf = (home: Home) => home.messages.find((m) => m.level === "danger") ?? home.messages.find((m) => m.level === "urgent");
export const roomNamed = (home: Home, id?: string) => home.rooms.find((r) => r.id === id)?.name ?? "";
